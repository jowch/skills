#!/usr/bin/env python3
"""A claim ledger: every claim keeps its prediction, evidence, n, replicates and falsifier.

    claims.py init   [claims.tsv]          write the header and a commented example
    claims.py log    claims.tsv F1 .. F11   append one well-formed row
    claims.py check  [claims.tsv]            validate live rows; non-zero on any problem
    claims.py report [claims.tsv]            markdown table, strongest claims first

Columns (tab-separated):

  id          short slug, unique across the whole ledger
  claim       one sentence, the thing being asserted
  kind        causal | descriptive | predictive
  predicted   what you expected BEFORE you looked, and the result that would
              have changed your mind. `post-hoc` when the claim came after the
              data, which is honest and forces status `exploratory`.
  evidence    comma-separated paths, `run:<id>` run ids or URLs that back it.
              A token holding a `/` or a file extension must exist on disk
  n           sample size the claim rests on, or `-`
  replicates  independent repeats of the key condition
  rivals      rival explanations measured, with the sampling density of each.
              Required on a causal claim: `none` is not a rival
  falsifier   the observation that would overturn this claim
  status      supported | exploratory | unreplicated | retired
  supersedes  id of the row this replaces, or `-`

The ledger is append-only. A claim that turns out wrong gets a NEW row whose
`supersedes` names the old id; the old row is never edited or deleted. Only live
rows (those no other row supersedes) are validated.

Rules enforced by `check` on live rows:

  * every field present; id unique; kind and status from the lists above
  * evidence resolves: an existing path, a `run:<id>`, a bare run id, or an
    http(s) URL. A token that looks like a file must exist
  * a falsifier is stated; "none" is not a falsifier
  * a prediction is stated; `post-hoc` forces status `exploratory`
  * a causal claim must name the rivals it measured, and how densely
  * a causal or predictive claim with fewer than two replicates cannot be
    `supported`
  * `supersedes` names a row that exists
  * a `supported` row superseding a `post-hoc` or `exploratory` one must cite
    evidence the superseded row did not: the data that suggested a hypothesis
    cannot confirm it
  * the committed ledger is a prefix of the working one: history is appended to,
    never edited (skipped where git is unavailable or does not track the file)
  * no cell starts with a spreadsheet formula character

Adapted from pstack's `show-me-your-work`, whose append-only TSV, supersede rule
and formula escaping this follows.
"""
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

COLS = ["id", "claim", "kind", "predicted", "evidence", "n", "replicates",
        "rivals", "falsifier", "status", "supersedes"]
KINDS = {"causal", "descriptive", "predictive"}
STATUSES = {"supported", "exploratory", "unreplicated", "retired"}
RANK = {"supported": 0, "unreplicated": 1, "exploratory": 2, "retired": 3}
FORMULA = re.compile(r"^(?:[=+@]|-(?![\d\s]|$))")

EXAMPLE = "\t".join([
    "tethrium-trigger",
    "Low brine tethrium, not temperature, triggers the crashes",
    "causal",
    "predicted supplemented tanks would still crash; a crash under supplement would have refuted it",
    "verify/checks/tethrium.py,exp3",
    "18",
    "3",
    "temperature (daily, 420 d) and crowding (per 3 d) both measured; tethrium monthly in logs, per 3 d in tanks",
    "A heat pulse at high tethrium that still crashes",
    "supported",
    "-",
])

TEMPLATE = (
    "\t".join(COLS) + "\n"
    "# Append-only: one row per claim, tab-separated. A claim that turns out\n"
    "# wrong gets a NEW row whose `supersedes` names the old id. Never edit or\n"
    "# delete a row. Uncomment and replace the example below.\n"
    "# kind: causal | descriptive | predictive.\n"
    "# status: supported | exploratory | unreplicated | retired.\n"
    "# predicted: what you expected before you looked, or `post-hoc`.\n"
    "# rivals: for a causal claim, the rivals you measured AND how densely.\n"
    "# " + EXAMPLE + "\n"
)


def escape(cell):
    """Neutralize a cell a spreadsheet would execute. See show-me-your-work."""
    cell = re.sub(r"[\t\r\n]", " ", cell).strip()
    return "'" + cell if FORMULA.match(cell) else cell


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
            raise SystemExit(
                f"FAIL\t{path}:{n} has {len(parts)} fields, expected {len(COLS)}. "
                "Use: claims.py log")
        row = dict(zip(COLS, parts))
        row["_line"] = n
        rows.append(row)
    return rows


def evidence_ok(token, base):
    """A path that exists, an explicit run id, a bare run id, or a URL."""
    token = token.strip()
    if not token:
        return False
    if token.startswith(("http://", "https://")):
        return True
    if token.startswith("run:"):
        return bool(token[4:].strip())
    if (base / token).exists() or Path(token).exists():
        return True
    # Anything shaped like a file must exist. A bare token is a run id; a token
    # holding a separator or an extension is a path, and a typo in one is the
    # most common unresolvable evidence there is.
    if "/" in token or os.sep in token or re.search(r"\.[A-Za-z0-9]{1,6}$", token):
        return False
    return bool(re.fullmatch(r"[A-Za-z][A-Za-z0-9._-]*\d[A-Za-z0-9._-]*", token))


def git_history_problem(path):
    """Return a problem string if the committed ledger is not a prefix of this one.

    No git, or a ledger git does not track, means there is nothing to compare
    against, so the history check is skipped rather than failed.
    """
    if not shutil.which("git"):
        return None
    d = str(path.parent) or "."
    try:
        tracked = subprocess.run(["git", "-C", d, "ls-files", "--error-unmatch", path.name],
                                 capture_output=True, text=True)
    except OSError:
        return None
    if tracked.returncode != 0:
        return None  # untracked, or not a git repo: nothing to compare against
    rel = subprocess.run(["git", "-C", d, "ls-files", "--full-name", path.name],
                         capture_output=True, text=True).stdout.strip()
    show = subprocess.run(["git", "-C", d, "show", f"HEAD:{rel}"],
                          capture_output=True, text=True)
    if show.returncode != 0:
        return None  # added but not yet committed
    was = show.stdout.splitlines()
    now = path.read_text().splitlines()
    if now[:len(was)] == was:
        return None
    for i, (a, b) in enumerate(zip(was, now), 1):
        if a != b:
            return (f"{path.name}:{i}\thistory rewritten. The ledger is append-only: "
                    f"HEAD has {a[:60]!r}. Append a row that supersedes it instead")
    return (f"{path.name}\thistory truncated: HEAD has {len(was)} lines, "
            f"the file now has {len(now)}")


def check(path):
    rows = read(path)
    base = path.parent
    superseded = {r["supersedes"] for r in rows if r["supersedes"] not in ("-", "")}
    by_id = {r["id"]: r for r in rows}
    all_ids = set(by_id)
    problems, ids = [], {}
    rewritten = git_history_problem(path)
    if rewritten:
        problems.append(rewritten)

    for r in rows:
        where = f"{path.name}:{r['_line']} [{r['id'] or '?'}]"
        if not r["id"]:
            problems.append(f"{where}\tno id")
        elif r["id"] in ids:
            problems.append(f"{where}\tduplicate id, first seen on line {ids[r['id']]}")
        else:
            ids[r["id"]] = r["_line"]
        if r["supersedes"] not in ("-", "") and r["supersedes"] not in all_ids:
            problems.append(f"{where}\tsupersedes unknown id {r['supersedes']!r}")
        for col in COLS:
            if FORMULA.match(r[col]):
                problems.append(
                    f"{where}\t{col} starts with a spreadsheet formula character: "
                    f"{r[col][:20]!r}. Use claims.py log, which escapes it")

        # history is kept as written; only live rows are held to the rules
        if r["id"] in superseded or r["status"] == "retired":
            continue

        if len(r["claim"].split()) < 3:
            problems.append(f"{where}\tclaim is not a sentence: {r['claim']!r}")
        if r["kind"] not in KINDS:
            problems.append(f"{where}\tkind {r['kind']!r} not in {sorted(KINDS)}")
        if r["status"] not in STATUSES:
            problems.append(f"{where}\tstatus {r['status']!r} not in {sorted(STATUSES)}")

        toks = [t for t in r["evidence"].split(",") if t.strip()]
        if not toks:
            problems.append(f"{where}\tno evidence")
        for t in toks:
            if not evidence_ok(t, base):
                problems.append(f"{where}\tevidence does not resolve: {t.strip()!r}")

        if r["falsifier"].strip().lower() in ("", "-", "none", "n/a", "nothing"):
            problems.append(
                f"{where}\tno falsifier. A claim nothing could overturn is not a result")

        pred = r["predicted"].strip().lower()
        if pred in ("", "-"):
            problems.append(
                f"{where}\tno prediction. State what you expected before you looked, "
                "or `post-hoc`")
        elif pred.startswith("post-hoc") and r["status"] != "exploratory":
            problems.append(
                f"{where}\ta post-hoc claim is 'exploratory', not {r['status']!r}: the "
                "data that suggested it cannot confirm it. Name the independent test")

        reps = r["replicates"]
        if not re.fullmatch(r"\d+", reps):
            problems.append(f"{where}\treplicates {reps!r} is not a count")
            reps = None
        else:
            reps = int(reps)
        if r["n"] != "-" and not re.fullmatch(r"\d+", r["n"]):
            problems.append(f"{where}\tn {r['n']!r} is not a count (use '-' if not applicable)")

        if r["kind"] == "causal" and r["rivals"].strip().lower() in (
                "", "-", "none", "n/a", "nothing"):
            problems.append(
                f"{where}\tcausal claim must name the rival explanations it measured, "
                "and how densely each was sampled. 'none' is not a rival")
        if (reps is not None and reps < 2 and r["status"] == "supported"
                and r["kind"] in ("causal", "predictive")):
            problems.append(
                f"{where}\t{reps} replicate(s) cannot support a {r['kind']} claim with "
                "status 'supported'; use 'unreplicated' or repeat the condition")

        # the data that suggested a hypothesis cannot confirm it
        old = by_id.get(r["supersedes"])
        if old is not None and r["status"] == "supported" and (
                old["predicted"].strip().lower().startswith("post-hoc")
                or old["status"] == "exploratory"):
            fresh = ({t.strip() for t in r["evidence"].split(",") if t.strip()}
                     - {t.strip() for t in old["evidence"].split(",") if t.strip()})
            if not fresh:
                problems.append(
                    f"{where}\tsupersedes {old['id']} ({old['status']}) with status "
                    "'supported' on the same evidence. Cite an independent test: the "
                    "data that suggested a hypothesis cannot confirm it")

    live = [r for r in rows if r["id"] not in superseded and r["status"] != "retired"]
    print(f"{len(rows)} rows, {len(live)} live, {len(problems)} problems")
    for p in problems:
        print("FAIL\t" + p)
    if not problems:
        print("PASS\tevery live claim carries a prediction, evidence, counts and a falsifier")
    return 1 if problems else 0


def log(path, fields):
    if len(fields) != len(COLS):
        raise SystemExit(
            f"FAIL\tusage: claims.py log claims.tsv F1 .. F{len(COLS)} — the ledger "
            f"path is required, then {len(COLS)} fields in this order:\n\t"
            + "  ".join(COLS))
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(TEMPLATE)
    with open(path, "a") as fh:
        fh.write("\t".join(escape(f) for f in fields) + "\n")
    print(f"appended {fields[0]} to {path}")
    return 0


def report(path):
    rows = read(path)
    superseded = {r["supersedes"] for r in rows if r["supersedes"] not in ("-", "")}
    live = [r for r in rows if r["id"] not in superseded]
    print("| claim | kind | status | n | reps | predicted | evidence | overturned by |")
    print("|---|---|---|---|---|---|---|---|")
    for r in sorted(live, key=lambda r: (RANK.get(r["status"], 9), r["id"])):
        print(f"| {r['claim']} | {r['kind']} | {r['status']} | {r['n']} | {r['replicates']} "
              f"| {r['predicted']} | {r['evidence']} | {r['falsifier']} |")
    if len(live) < len(rows):
        print(f"\n{len(rows) - len(live)} superseded row(s) kept in the ledger.")
    return 0


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "check"
    rest = argv[2:]
    path = Path(rest[0]) if rest and not rest[0].startswith("-") else Path("claims.tsv")
    if rest and path == Path(rest[0]):
        rest = rest[1:]
    if cmd == "init":
        if path.exists():
            raise SystemExit(f"FAIL\t{path} already exists")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(TEMPLATE)
        print(f"wrote {path}. Replace the commented example.")
        return 0
    if cmd == "log":
        return log(path, rest)
    if cmd == "check":
        return check(path)
    if cmd == "report":
        return report(path)
    raise SystemExit(__doc__)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
