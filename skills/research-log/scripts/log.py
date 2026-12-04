#!/usr/bin/env python3
"""A research log: claims and the decisions behind them, append-only, validated.

    log.py init   [research-log.tsv]               write the header and commented examples
    log.py log    research-log.tsv key=value ...   append one row; unset columns become `-`
    log.py check  [research-log.tsv]               validate live rows; non-zero on any problem
    log.py report [research-log.tsv]               markdown: live claims first, then decisions

Columns (tab-separated):

  id            short slug, unique across the whole log
  kind          causal | descriptive | predictive for a claim; decision for a decision
  text          one sentence: the claim asserted, or the choice made
  why           decision: why this was chosen. `-` on a claim
  predicted     claim: what you expected BEFORE you looked, or `post-hoc`. `-` on a decision
  evidence      comma-separated paths, `run:<id>` run ids or URLs. A token holding a
                `/` or a file extension must exist on disk. Optional on a decision
  n             claim: sample size the claim rests on, or `-`
  rivals        claim: rival explanations measured, with the sampling density of each.
                Required on a causal claim: `none` is not a rival
  would_change  claim: the observation that would overturn it. Decision: the result of
                the step it starts that would change the claim or decision it serves,
                and what would be done instead
  status        claim: supported | unreplicated | exploratory | retired.
                Decision: `-`, or retired
  supersedes    id of the row this replaces, or `-`

The log is append-only. A row that turns out wrong gets a NEW row whose
`supersedes` names the old id; the old row is never edited or deleted. Only live
rows (those no other row supersedes and that are not retired) are validated.

Replicates are counted, not typed. A `supported` causal or predictive claim must
cite `run:<id>` evidence from at least two distinct runs, and the project must
declare what one replicate is: a `replicate_unit` line in verify/replication.tsv,
found in the log's directory or the nearest parent that has one. Without the
declaration `check` says so instead of applying a default.

Adapted from pstack's `show-me-your-work`, whose append-only TSV, supersede rule
and formula escaping this follows.
"""
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

COLS = ["id", "kind", "text", "why", "predicted", "evidence", "n", "rivals",
        "would_change", "status", "supersedes"]
CLAIM_KINDS = {"causal", "descriptive", "predictive"}
KINDS = CLAIM_KINDS | {"decision"}
CLAIM_STATUSES = {"supported", "unreplicated", "exploratory", "retired"}
DECISION_STATUSES = {"-", "retired"}
RANK = {"supported": 0, "unreplicated": 1, "exploratory": 2, "retired": 3}
EMPTY = ("", "-", "none", "n/a", "nothing")
FORMULA = re.compile(r"^(?:[=+@]|-(?![\d\s]|$))")
REPLICATION = Path("verify") / "replication.tsv"

EXAMPLES = [
    {"id": "exposure-plan", "kind": "decision",
     "text": "Measure crash rate under tethrium supplement before any heat series",
     "why": "the decision is whether to dose the tanks; heat cannot be changed on site. "
            "No user present to confirm",
     "would_change": "crashes under supplement would drop dosing and move the budget to heat",
     "evidence": "-"},
    {"id": "tethrium-trigger", "kind": "causal",
     "text": "Low brine tethrium, not temperature, triggers the crashes",
     "predicted": "supplemented tanks would stop crashing; a crash under supplement "
                  "would have refuted it",
     "evidence": "verify/checks/tethrium.py,run:tankA,run:tankB,run:tankC", "n": "18",
     "rivals": "temperature (daily, 420 d) and crowding (per 3 d) both measured",
     "would_change": "A heat pulse at high tethrium that still crashes",
     "status": "supported"},
]


def as_row(fields):
    return [fields.get(c, "-") for c in COLS]


TEMPLATE = (
    "\t".join(COLS) + "\n"
    "# Append-only, tab-separated. A row that turns out wrong gets a NEW row\n"
    "# whose `supersedes` names the old id. Never edit or delete a row.\n"
    "# Append with: log.py log research-log.tsv id=... kind=... text=... ...\n"
    "# kind: causal | descriptive | predictive (claims), decision.\n"
    "# One example of each kind, to replace:\n"
    + "".join("# " + "\t".join(as_row(e)) + "\n" for e in EXAMPLES)
)


def escape(cell):
    """Neutralize a cell a spreadsheet would execute. See show-me-your-work."""
    cell = re.sub(r"[\t\r\n]", " ", cell).strip()
    return "'" + cell if FORMULA.match(cell) else cell


def read(path):
    if not path.exists():
        raise SystemExit(f"FAIL\tno log at {path}. Run: log.py init {path}")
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
                "Use: log.py log")
        row = dict(zip(COLS, parts))
        row["_line"] = n
        rows.append(row)
    return rows


def tokens(cell):
    return {t.strip() for t in cell.split(",") if t.strip() and t.strip() != "-"}


def run_ids(cell):
    return {t[4:].strip() for t in tokens(cell) if t.startswith("run:") and t[4:].strip()}


def looks_like_path(token):
    return "/" in token or os.sep in token or bool(re.search(r"\.[A-Za-z0-9]{1,6}$", token))


def evidence_ok(token, base):
    """A path that exists, an explicit run id, a bare run id, or a URL."""
    if token.startswith(("http://", "https://")):
        return True
    if token.startswith("run:"):
        return bool(token[4:].strip())
    if (base / token).exists() or Path(token).exists():
        return True
    if looks_like_path(token):
        return False
    return bool(re.fullmatch(r"[A-Za-z][A-Za-z0-9._-]*\d[A-Za-z0-9._-]*", token))


def search_dirs(log_path):
    """The log's directory and its parents, stopping at the git toplevel if there is one."""
    start = log_path.resolve().parent
    top = None
    if shutil.which("git"):
        r = subprocess.run(["git", "-C", str(start), "rev-parse", "--show-toplevel"],
                           capture_output=True, text=True)
        if r.returncode == 0 and r.stdout.strip():
            top = Path(r.stdout.strip()).resolve()
    dirs = [start, *start.parents]
    return dirs[:dirs.index(top) + 1] if top in dirs else dirs


def replicate_unit(log_path):
    """The declared replicate unit and the file it came from, or (None, None)."""
    for d in search_dirs(log_path):
        decl = d / REPLICATION
        if not decl.is_file():
            continue
        for line in decl.read_text().splitlines():
            parts = [p.strip() for p in line.split("\t")]
            if len(parts) >= 2 and parts[0] == "replicate_unit" and parts[1] not in EMPTY:
                return parts[1], decl
        return None, decl
    return None, None


def git_history_problem(path):
    """Return a problem string if the committed log is not a prefix of this one.

    No git, or a log git does not track, means there is nothing to compare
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
        return None
    rel = subprocess.run(["git", "-C", d, "ls-files", "--full-name", path.name],
                         capture_output=True, text=True).stdout.strip()
    show = subprocess.run(["git", "-C", d, "show", f"HEAD:{rel}"],
                          capture_output=True, text=True)
    if show.returncode != 0:
        return None
    was = show.stdout.splitlines()
    now = path.read_text().splitlines()
    if now[:len(was)] == was:
        return None
    for i, (a, b) in enumerate(zip(was, now), 1):
        if a != b:
            return (f"{path.name}:{i}\thistory rewritten. The log is append-only: "
                    f"HEAD has {a[:60]!r}. Append a row that supersedes it instead")
    return (f"{path.name}\thistory truncated: HEAD has {len(was)} lines, "
            f"the file now has {len(now)}")


def live_rows(rows):
    superseded = {r["supersedes"] for r in rows if r["supersedes"] not in ("-", "")}
    return [r for r in rows if r["id"] not in superseded and r["status"] != "retired"]


def check_claim(r, where, by_id, unit, decl):
    problems = []
    if r["status"] not in CLAIM_STATUSES:
        problems.append(f"{where}\tstatus {r['status']!r} not in {sorted(CLAIM_STATUSES)}")
    if not tokens(r["evidence"]):
        problems.append(f"{where}\tno evidence")
    if r["would_change"].strip().lower() in EMPTY:
        problems.append(
            f"{where}\tno would_change. A claim nothing could overturn is not a result")

    pred = r["predicted"].strip().lower()
    if pred in ("", "-"):
        problems.append(
            f"{where}\tno prediction. State what you expected before you looked, "
            "or `post-hoc`")
    elif pred.startswith("post-hoc") and r["status"] != "exploratory":
        problems.append(
            f"{where}\ta post-hoc claim is 'exploratory', not {r['status']!r}: the "
            "data that suggested it cannot confirm it. Name the independent test")

    if r["n"] != "-" and not re.fullmatch(r"\d+", r["n"]):
        problems.append(f"{where}\tn {r['n']!r} is not a count (use '-' if not applicable)")
    if r["kind"] == "causal" and r["rivals"].strip().lower() in EMPTY:
        problems.append(
            f"{where}\tcausal claim must name the rival explanations it measured, "
            "and how densely each was sampled. 'none' is not a rival")

    if r["status"] == "supported" and r["kind"] in ("causal", "predictive"):
        runs = run_ids(r["evidence"])
        if unit is None:
            where_decl = decl or REPLICATION
            problems.append(
                f"{where}\ta supported {r['kind']} claim needs replicates, and no "
                f"replicate unit is declared: add a `replicate_unit<TAB><unit>` line "
                f"to {where_decl}. Until then use 'unreplicated'")
        elif len(runs) < 2:
            problems.append(
                f"{where}\tcites {len(runs)} run id(s); a supported {r['kind']} claim "
                f"needs `run:<id>` evidence from at least two independent {unit}s. "
                "Model variants and fit restarts are not replicates. Use "
                "'unreplicated' or repeat the condition")

    old = by_id.get(r["supersedes"])
    if old is not None and r["status"] == "supported" and (
            old["predicted"].strip().lower().startswith("post-hoc")
            or old["status"] == "exploratory"):
        if not tokens(r["evidence"]) - tokens(old["evidence"]):
            problems.append(
                f"{where}\tsupersedes {old['id']} ({old['status']}) with status "
                "'supported' on the same evidence. Cite an independent test: the "
                "data that suggested a hypothesis cannot confirm it")
    return problems


def check_decision(r, where):
    problems = []
    if r["status"] not in DECISION_STATUSES:
        problems.append(f"{where}\ta decision's status is '-' or 'retired', not "
                        f"{r['status']!r}")
    if r["why"].strip().lower() in EMPTY:
        problems.append(f"{where}\tno why. Say why this was chosen; if no user was "
                        "present to confirm it, say so")
    if r["would_change"].strip().lower() in EMPTY:
        problems.append(
            f"{where}\tno would_change. Name the result of this step that would change "
            "the claim or decision it serves, and what you would do instead")
    return problems


def check(path):
    rows = read(path)
    base = path.parent
    by_id = {r["id"]: r for r in rows}
    unit, decl = replicate_unit(path)
    problems, ids = [], {}
    rewritten = git_history_problem(path)
    if rewritten:
        problems.append(rewritten)

    live = live_rows(rows)
    live_ids = {id(r) for r in live}
    for r in rows:
        where = f"{path.name}:{r['_line']} [{r['id'] or '?'}]"
        if not r["id"]:
            problems.append(f"{where}\tno id")
        elif r["id"] in ids:
            problems.append(f"{where}\tduplicate id, first seen on line {ids[r['id']]}")
        else:
            ids[r["id"]] = r["_line"]
        if r["supersedes"] not in ("-", "") and r["supersedes"] not in by_id:
            problems.append(f"{where}\tsupersedes unknown id {r['supersedes']!r}")
        for col in COLS:
            if FORMULA.match(r[col]):
                problems.append(
                    f"{where}\t{col} starts with a spreadsheet formula character: "
                    f"{r[col][:20]!r}. Use log.py log, which escapes it")

        if id(r) not in live_ids:
            continue
        if r["kind"] not in KINDS:
            problems.append(f"{where}\tkind {r['kind']!r} not in {sorted(KINDS)}")
            continue
        if len(r["text"].split()) < 3:
            problems.append(f"{where}\ttext is not a sentence: {r['text']!r}")
        for t in tokens(r["evidence"]):
            if not evidence_ok(t, base):
                problems.append(f"{where}\tevidence does not resolve: {t!r}")
        if r["kind"] == "decision":
            problems += check_decision(r, where)
        else:
            problems += check_claim(r, where, by_id, unit, decl)

    print(f"{len(rows)} rows, {len(live)} live, {len(problems)} problems")
    print(f"replicate unit: {unit} ({decl})" if unit else
          f"replicate unit: not declared ({decl or REPLICATION} not found)")
    for p in problems:
        print("FAIL\t" + p)
    if not problems:
        print("PASS\tevery live claim and decision carries what would change it")
    return 1 if problems else 0


def log(path, args):
    usage = (f"FAIL\tusage: log.py log research-log.tsv key=value ... — the log path is "
             f"required, then key=value pairs. Keys: {'  '.join(COLS)}. "
             "id and kind are required; unset columns become '-'")
    if not args:
        raise SystemExit(usage)
    fields = {}
    for a in args:
        key, sep, value = a.partition("=")
        if not sep or key not in COLS:
            raise SystemExit(f"{usage}\n\tnot a known key=value: {a!r}")
        fields[key] = value
    if not fields.get("id") or not fields.get("kind"):
        raise SystemExit(usage)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(TEMPLATE)
    with open(path, "a") as fh:
        fh.write("\t".join(escape(f) for f in as_row(fields)) + "\n")
    print(f"appended {fields['id']} to {path}")
    return 0


def report(path):
    rows = read(path)
    superseded = {r["supersedes"] for r in rows if r["supersedes"] not in ("-", "")}
    current = [r for r in rows if r["id"] not in superseded]
    claims = [r for r in current if r["kind"] in CLAIM_KINDS]
    decisions = [r for r in current if r["kind"] == "decision" and r["status"] != "retired"]
    print("| claim | kind | status | n | runs | predicted | evidence | overturned by |")
    print("|---|---|---|---|---|---|---|---|")
    for r in sorted(claims, key=lambda r: (RANK.get(r["status"], 9), r["id"])):
        print(f"| {r['text']} | {r['kind']} | {r['status']} | {r['n']} "
              f"| {len(run_ids(r['evidence']))} | {r['predicted']} | {r['evidence']} "
              f"| {r['would_change']} |")
    if decisions:
        print("\n| decision | why | would change | evidence |")
        print("|---|---|---|---|")
        for r in decisions:
            print(f"| {r['text']} | {r['why']} | {r['would_change']} | {r['evidence']} |")
    open_work = [r["id"] for r in claims if r["status"] == "unreplicated"]
    if open_work:
        print(f"\nOpen: {len(open_work)} unreplicated claim(s) still need an independent "
              f"repeat: {', '.join(open_work)}.")
    if len(current) < len(rows):
        print(f"\n{len(rows) - len(current)} superseded row(s) kept in the log.")
    return 0


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "check"
    rest = argv[2:]
    path = Path(rest[0]) if rest and "=" not in rest[0] else Path("research-log.tsv")
    if rest and path == Path(rest[0]):
        rest = rest[1:]
    if cmd == "init":
        if path.exists():
            raise SystemExit(f"FAIL\t{path} already exists")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(TEMPLATE)
        print(f"wrote {path}. Replace the commented examples.")
        return 0
    if cmd == "log":
        if not argv[2:] or "=" in argv[2]:
            raise SystemExit("FAIL\tusage: log.py log research-log.tsv key=value ... — "
                             "the log path is required")
        return log(path, rest)
    if cmd == "check":
        return check(path)
    if cmd == "report":
        return report(path)
    raise SystemExit(__doc__)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
