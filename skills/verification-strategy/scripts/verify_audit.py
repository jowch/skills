#!/usr/bin/env python3
"""Audit a project's verification suite. Exits non-zero when verification is incomplete.

Run from the project root, or pass the directory holding the suite:

    verify_audit.py [verify/]

It enforces five things that prose cannot:

0. **Doctor.** Every input in `inputs.tsv` exists and still hashes to the value
   recorded when the outputs were built. An input that changed without the
   outputs being regenerated makes every downstream output unverified, however
   well its checks pass. A stale output that still passes is the quietest way a
   verification suite lies, so this runs first and nothing else is trusted
   after it fires.
1. Every output listed in `outputs.tsv` exists.
2. Every output has an inspection row in `inspections.tsv` whose hash matches the
   file as it stands now. Editing an output invalidates its inspection.
3. Every check named in `outputs.tsv` exists, is executable, and FAILS on the
   known-bad fixture beside it. A check that cannot fail proves nothing.
4. Every check passes on the output it covers.

File formats (tab-separated, `#` comments, header row required):

  inputs.tsv       input   sha256       note
  outputs.tsv      output  produced_by  reference  check
  inspections.tsv  output  sha256       date       finding

`reference` is what the output is checked against, and is free text for a human:
a published value, an invariant, an orthogonal measurement, a simulation with
known ground truth, or `eye` for a figure that only inspection can check.
`check` is a path to an executable, or `-` when the reference is `eye`.

A check is called as `<check> <absolute output path>` **with the project root as
its working directory**, so a check may use paths relative to the root, and exits
`0` verified, `1` failed, `2`
inconclusive — it could not run, because reference data is missing, a fit did not
converge, or the sample is too small. **Inconclusive is not a pass.** This script
reports it separately and exits `2` when inconclusive findings are the only ones,
`1` when anything actually failed. A check that does not finish within
`TIMEOUT` seconds is inconclusive too.
"""
import hashlib
import os
import subprocess
import sys
from pathlib import Path


TIMEOUT = 600


def runcheck(cp, target, base):
    """Run a check from the project root. Returns (returncode, last line of output)."""
    try:
        r = subprocess.run([str(cp.resolve()), str(Path(target).resolve())],
                           capture_output=True, text=True, cwd=str(base.resolve()),
                           timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        return 2, f"no verdict within {TIMEOUT}s"
    tail = (r.stdout + r.stderr).strip().splitlines()
    return r.returncode, tail[-1] if tail else f"exit {r.returncode}"


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 16), b""):
            h.update(block)
    return h.hexdigest()[:12]


def read_tsv(path, cols):
    if not path.exists():
        raise SystemExit(f"FAIL\tmissing {path}. Run the verification-strategy interview first.")
    rows, header = [], None
    for n, line in enumerate(path.read_text().splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        parts = [p.strip() for p in line.split("\t")]
        if header is None:
            header = parts
            if header[:len(cols)] != cols:
                raise SystemExit(f"FAIL\t{path} header is {header}, expected {cols}")
            continue
        if len(parts) < len(cols):
            raise SystemExit(f"FAIL\t{path}:{n} has {len(parts)} fields, expected {len(cols)}")
        rows.append(dict(zip(cols, parts)))
    return rows


def resolve(base, p):
    return Path(p) if Path(p).is_absolute() else base / p


def doctor(root, base):
    """Step 0. Returns (problems, inconclusive)."""
    problems, inconclusive = [], []
    for row in read_tsv(root / "inputs.tsv", ["input", "sha256", "note"]):
        src, recorded = row["input"], row["sha256"].replace("sha256:", "")[:12]
        p = resolve(base, src)
        if not p.exists():
            inconclusive.append(
                f"input missing\t{src}\tnothing downstream can be verified without it"
                f" ({row['note']})")
            continue
        if not recorded or recorded == "-":
            problems.append(f"input unhashed\t{src}\trecord its sha256 in inputs.tsv")
            continue
        digest = sha256(p)
        if digest != recorded:
            problems.append(
                f"input changed\t{src}\tis sha256:{digest}, outputs were built from "
                f"sha256:{recorded}. Regenerate before trusting any check")
    return problems, inconclusive


def main(argv):
    root = Path(argv[1]) if len(argv) > 1 else Path("verify")
    if not root.is_dir():
        raise SystemExit(f"FAIL\tno verification suite at {root}/")
    base = root.parent

    problems, inconclusive = doctor(root, base)

    outputs = read_tsv(root / "outputs.tsv", ["output", "produced_by", "reference", "check"])
    inspections = read_tsv(root / "inspections.tsv", ["output", "sha256", "date", "finding"])
    seen = {}
    for row in inspections:
        seen.setdefault(row["output"], []).append(row)

    for row in outputs:
        out = row["output"]
        p = resolve(base, out)
        if not p.exists():
            problems.append(f"missing output\t{out}\tproduced_by: {row['produced_by']}")
            continue
        digest = sha256(p)

        # 2. inspection must exist and match the current bytes
        recs = seen.get(out, [])
        if not recs:
            problems.append(f"uninspected\t{out}\tno row in inspections.tsv")
        elif not any(r["sha256"].replace("sha256:", "")[:12] == digest for r in recs):
            problems.append(
                f"stale inspection\t{out}\tfile is sha256:{digest}, "
                f"inspected {', '.join(r['sha256'] for r in recs)}")
        elif not any(r["finding"].strip() for r in recs):
            problems.append(f"empty finding\t{out}\tan inspection with no finding is not one")

        # 3 and 4. the check must exist, fail on the bad fixture, and pass on the output
        check = row["check"]
        if check in ("-", ""):
            if row["reference"].strip().lower() != "eye":
                problems.append(f"no check\t{out}\treference '{row['reference']}' needs a check")
            continue
        cp = resolve(base, check)
        if not cp.exists():
            problems.append(f"missing check\t{out}\t{check}")
            continue
        if not os.access(cp, os.X_OK):
            problems.append(f"check not executable\t{check}\tchmod +x it")
            continue
        fixtures = sorted((cp.parent / "fixtures").glob(cp.stem + ".bad.*"))
        if not fixtures:
            problems.append(
                f"no known-bad fixture\t{check}\texpected "
                f"{cp.parent / 'fixtures' / (cp.stem + '.bad.*')}")
        for bad in fixtures:
            # every known-bad fixture must be rejected, not just the first
            code, why = runcheck(cp, bad, base)
            if code == 0:
                problems.append(f"check cannot fail\t{check}\tpassed its known-bad {bad.name}")
            elif code == 2:
                inconclusive.append(
                    f"fixture inconclusive\t{check}\tcould not run on its known-bad "
                    f"{bad.name} ({why}), so it is unproven")
        code, why = runcheck(cp, p, base)
        if code == 2:
            inconclusive.append(f"inconclusive\t{out}\t{check}: {why}")
        elif code != 0:
            problems.append(f"check failed\t{out}\t{check}: {why}")

    extra = set(seen) - {r["output"] for r in outputs}
    for out in sorted(extra):
        problems.append(f"inspected but unmapped\t{out}\tadd it to outputs.tsv or delete the row")

    print(f"{len(outputs)} outputs, {len(inspections)} inspections, "
          f"{len(problems)} problems, {len(inconclusive)} inconclusive")
    for line in problems:
        print("FAIL\t" + line)
    for line in inconclusive:
        print("INCONCLUSIVE\t" + line)
    if not problems and not inconclusive:
        print("PASS\tevery output is built from the recorded inputs, checked against a "
              "reference and inspected at its current hash")
    if problems:
        return 1
    return 2 if inconclusive else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
