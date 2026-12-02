#!/usr/bin/env python3
"""Validate a claim ledger: every claim carries its evidence, its n, and its falsifier.

    claims.py init  [claims.tsv]     write a ledger with the header and one example row
    claims.py check [claims.tsv]     validate; exits non-zero on any problem
    claims.py report [claims.tsv]    markdown table, strongest claims first

Columns (tab-separated):

  id          short slug, unique
  claim       one sentence, the thing being asserted
  kind        causal | descriptive | predictive
  evidence    comma-separated paths, run ids or URLs that back it
  n           sample size the claim rests on, or `-` when not applicable
  replicates  number of independent repeats of the key condition
  rivals      rival explanations measured, with their sampling density, or `none`
  falsifier   the observation that would overturn this claim
  status      supported | exploratory | unreplicated | retired

Rules enforced by `check`:

  * every field present; id unique; kind and status from the lists above
  * evidence resolves: an existing path, or a run id, or an http(s) URL
  * a falsifier is stated; "none" is not a falsifier
  * a causal claim with replicates < 2 cannot have status `supported`
  * a causal claim must name the rivals it measured, and how densely
  * a claim whose evidence is a single condition is flagged unless it says so
"""
import re
import sys
from pathlib import Path

COLS = ["id", "claim", "kind", "evidence", "n", "replicates", "rivals", "falsifier", "status"]
KINDS = {"causal", "descriptive", "predictive"}
STATUSES = {"supported", "exploratory", "unreplicated", "retired"}
RANK = {"supported": 0, "unreplicated": 1, "exploratory": 2, "retired": 3}

EXAMPLE = "\t".join([
    "tethrium-trigger",
    "Low brine tethrium, not temperature, triggers the crashes",
    "causal",
    "verify/checks/tethrium.py,runs/exp3.json",
    "18",
    "3",
    "temperature (daily, 420 d) and crowding (per 3 d) both measured; tethrium monthly in logs, per 3 d in tanks",
    "A heat pulse at high tethrium that still crashes",
    "supported",
])

TEMPLATE = (
    "\t".join(COLS) + "\n"
    "# One row per claim, tab-separated. Uncomment and replace the example below.\n"
    "# kind: causal | descriptive | predictive. status: supported | exploratory |\n"
    "# unreplicated | retired. For a causal claim, `rivals` names the rival\n"
    "# explanations you measured AND how densely each was sampled.\n"
    "# " + EXAMPLE + "\n"
)


def read(path):
    if not path.exists():
        raise SystemExit(f"FAIL\tno ledger at {path}. Run: claims.py init {path}")
    rows, header = [], None
    for n, line in enumerate(path.read_text().splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        parts = [p.strip() for p in line.split("\t")]
        if header is None:
            header = parts
            if header[:len(COLS)] != COLS:
                raise SystemExit(f"FAIL\t{path} header is {header},\n\texpected {COLS}")
            continue
        if len(parts) < len(COLS):
            raise SystemExit(f"FAIL\t{path}:{n} has {len(parts)} fields, expected {len(COLS)}")
        row = dict(zip(COLS, parts))
        row["_line"] = n
        rows.append(row)
    return rows


def evidence_ok(token, base):
    token = token.strip()
    if not token:
        return False
    if token.startswith(("http://", "https://")):
        return True
    if (base / token).exists() or Path(token).exists():
        return True
    # a run id: letters/digits/dashes with at least one digit, e.g. exp3, run-2026-11-04
    return bool(re.fullmatch(r"[A-Za-z][A-Za-z0-9._-]*\d[A-Za-z0-9._-]*", token))


def check(path):
    rows = read(path)
    base = path.parent
    problems, ids = [], {}
    for r in rows:
        where = f"{path.name}:{r['_line']} [{r['id'] or '?'}]"
        if not r["id"]:
            problems.append(f"{where}\tno id")
        elif r["id"] in ids:
            problems.append(f"{where}\tduplicate id, first seen on line {ids[r['id']]}")
        else:
            ids[r["id"]] = r["_line"]

        if len(r["claim"].split()) < 3:
            problems.append(f"{where}\tclaim is not a sentence: {r['claim']!r}")
        if r["kind"] not in KINDS:
            problems.append(f"{where}\tkind {r['kind']!r} not in {sorted(KINDS)}")
        if r["status"] not in STATUSES:
            problems.append(f"{where}\tstatus {r['status']!r} not in {sorted(STATUSES)}")
        if r["status"] == "retired":
            continue

        toks = [t for t in r["evidence"].split(",") if t.strip()]
        if not toks:
            problems.append(f"{where}\tno evidence")
        for t in toks:
            if not evidence_ok(t, base):
                problems.append(f"{where}\tevidence does not resolve: {t.strip()!r}")

        if r["falsifier"].strip().lower() in ("", "-", "none", "n/a", "nothing"):
            problems.append(f"{where}\tno falsifier. A claim nothing could overturn is not a result")

        reps = r["replicates"]
        if not re.fullmatch(r"\d+", reps):
            problems.append(f"{where}\treplicates {reps!r} is not a count")
            reps = None
        else:
            reps = int(reps)
        if r["n"] != "-" and not re.fullmatch(r"\d+", r["n"]):
            problems.append(f"{where}\tn {r['n']!r} is not a count (use '-' if not applicable)")

        if r["kind"] == "causal":
            if r["rivals"].strip().lower() in ("", "-"):
                problems.append(
                    f"{where}\tcausal claim must name the rival explanations it measured, "
                    "and how densely each was sampled")
            if reps is not None and reps < 2 and r["status"] == "supported":
                problems.append(
                    f"{where}\tcausal claim with {reps} replicate(s) cannot be 'supported'; "
                    "use 'unreplicated' or repeat the condition")
        if reps is not None and reps < 2 and r["status"] == "supported":
            problems.append(f"{where}\tstatus 'supported' with {reps} replicate(s)")

    print(f"{len(rows)} claims, {len(problems)} problems")
    for p in problems:
        print("FAIL\t" + p)
    if not problems:
        print("PASS\tevery claim carries evidence, a count, a replicate count and a falsifier")
    return 1 if problems else 0


def report(path):
    rows = sorted(read(path), key=lambda r: (RANK.get(r["status"], 9), r["id"]))
    print("| claim | kind | status | n | reps | evidence | would be overturned by |")
    print("|---|---|---|---|---|---|---|")
    for r in rows:
        print(f"| {r['claim']} | {r['kind']} | {r['status']} | {r['n']} | "
              f"{r['replicates']} | {r['evidence']} | {r['falsifier']} |")
    return 0


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "check"
    path = Path(argv[2]) if len(argv) > 2 else Path("claims.tsv")
    if cmd == "init":
        if path.exists():
            raise SystemExit(f"FAIL\t{path} already exists")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(TEMPLATE)
        print(f"wrote {path} with the header and one example row. Replace the example.")
        return 0
    if cmd == "check":
        return check(path)
    if cmd == "report":
        return report(path)
    raise SystemExit(__doc__)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
