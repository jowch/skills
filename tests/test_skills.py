#!/usr/bin/env python3
"""Tests for the scripts these skills ship.

Every check in this repo must fail on a known-bad input, so every test here
asserts both directions: the good case passes and the bad case fails. A check
that cannot fail proves nothing, which is the rule `verify_audit.py` enforces on
project checks and this file enforces on the skills themselves.

    python3 -m unittest discover -s tests -v
"""
import hashlib
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILLS = ROOT / "skills"
AUDIT = SKILLS / "verification-strategy" / "scripts" / "verify_audit.py"
SHEET = SKILLS / "verification-strategy" / "scripts" / "figure_sheet.py"
CLAIMS = SKILLS / "claim-ledger" / "scripts" / "claims.py"
UNSLOP = SKILLS / "unslop" / "scripts" / "unslop.py"

COLS = ["id", "claim", "kind", "predicted", "evidence", "n", "replicates",
        "rivals", "falsifier", "status", "supersedes"]
HEADER = "\t".join(COLS)

DEFAULTS = {
    "id": "c1",
    "claim": "Low tethrium triggers the crashes",
    "kind": "causal",
    "predicted": "expected supplemented tanks to stop crashing",
    "evidence": "run3",
    "n": "18",
    "replicates": "3",
    "rivals": "temperature daily, crowding per 3 d",
    "falsifier": "A heat pulse at high tethrium that still crashes",
    "status": "supported",
    "supersedes": "-",
}


def row(**kw):
    r = dict(DEFAULTS, **kw)
    return [r[c] for c in COLS]


def run(args, **kw):
    """Run a script under this interpreter. `env=` overrides the environment."""
    return subprocess.run([sys.executable, *[str(a) for a in args]],
                          capture_output=True, text=True, **kw)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:12]


class TestClaims(unittest.TestCase):
    def ledger(self, rows):
        d = Path(tempfile.mkdtemp())
        p = d / "claims.tsv"
        p.write_text(HEADER + "\n" + "\n".join("\t".join(r) for r in rows) + "\n")
        return p

    def test_init_then_check_passes(self):
        p = Path(tempfile.mkdtemp()) / "claims.tsv"
        self.assertEqual(run([CLAIMS, "init", p]).returncode, 0)
        r = run([CLAIMS, "check", p])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("PASS", r.stdout)

    def test_init_ships_the_example_commented_out(self):
        p = Path(tempfile.mkdtemp()) / "claims.tsv"
        run([CLAIMS, "init", p])
        rows = [l for l in p.read_text().splitlines()[1:]
                if l.strip() and not l.lstrip().startswith("#")]
        self.assertEqual(rows, [], "a fresh ledger must hold no live rows")
        self.assertIn("tethrium-trigger", p.read_text())

    def test_init_refuses_to_clobber(self):
        p = Path(tempfile.mkdtemp()) / "claims.tsv"
        run([CLAIMS, "init", p])
        self.assertNotEqual(run([CLAIMS, "init", p]).returncode, 0)

    def test_missing_ledger_fails(self):
        r = run([CLAIMS, "check", Path(tempfile.mkdtemp()) / "nope.tsv"])
        self.assertNotEqual(r.returncode, 0)

    def test_good_row_passes(self):
        r = run([CLAIMS, "check", self.ledger([row()])])
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_causal_claim_on_one_replicate_cannot_be_supported(self):
        r = run([CLAIMS, "check", self.ledger([row(replicates="1")])])
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("replicate", r.stdout)

    def test_same_claim_passes_when_labelled_unreplicated(self):
        r = run([CLAIMS, "check",
                 self.ledger([row(replicates="1", status="unreplicated")])])
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_causal_claim_without_rivals_fails(self):
        r = run([CLAIMS, "check", self.ledger([row(rivals="-")])])
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("rival", r.stdout)

    def test_none_is_not_a_rival(self):
        for word in ("none", "None", "n/a", "nothing"):
            with self.subTest(rivals=word):
                r = run([CLAIMS, "check", self.ledger([row(rivals=word)])])
                self.assertNotEqual(r.returncode, 0, r.stdout)
                self.assertIn("rival", r.stdout)

    def test_descriptive_claim_needs_no_replicate(self):
        r = run([CLAIMS, "check", self.ledger([
            row(kind="descriptive", claim="The cohort holds 18 donors",
                replicates="1", rivals="none")])])
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_predictive_claim_on_one_replicate_cannot_be_supported(self):
        r = run([CLAIMS, "check", self.ledger([
            row(kind="predictive", replicates="1", rivals="none")])])
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("replicate", r.stdout)

    def test_evidence_that_looks_like_a_file_must_exist(self):
        r = run([CLAIMS, "check", self.ledger([row(evidence="results_v2.tsv")])])
        self.assertNotEqual(r.returncode, 0, r.stdout)
        self.assertIn("does not resolve", r.stdout)

    def test_existing_file_and_explicit_run_id_both_resolve(self):
        p = self.ledger([row(evidence="run:exp3,claims.tsv")])
        r = run([CLAIMS, "check", p])
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_promoting_a_post_hoc_claim_needs_new_evidence(self):
        old = row(id="c1", predicted="post-hoc", status="exploratory")
        new = row(id="c2", status="supported", supersedes="c1")  # same evidence
        r = run([CLAIMS, "check", self.ledger([old, new])])
        self.assertNotEqual(r.returncode, 0, r.stdout)
        self.assertIn("same evidence", r.stdout)

    def test_promoting_a_post_hoc_claim_passes_with_an_independent_test(self):
        old = row(id="c1", predicted="post-hoc", status="exploratory")
        new = row(id="c2", evidence="run3,run:holdout7", status="supported",
                  supersedes="c1")
        r = run([CLAIMS, "check", self.ledger([old, new])])
        self.assertEqual(r.returncode, 0, r.stdout)

    def git_ledger(self):
        d = Path(tempfile.mkdtemp())
        subprocess.run(["git", "init", "-q", str(d)], check=True)
        for k, v in (("user.email", "t@example.com"), ("user.name", "t")):
            subprocess.run(["git", "-C", str(d), "config", k, v], check=True)
        p = d / "claims.tsv"
        p.write_text(HEADER + "\n" + "\t".join(row()) + "\n")
        subprocess.run(["git", "-C", str(d), "add", "claims.tsv"], check=True)
        subprocess.run(["git", "-C", str(d), "commit", "-qm", "ledger"], check=True)
        return p

    def test_appending_to_a_committed_ledger_passes(self):
        p = self.git_ledger()
        with open(p, "a") as fh:
            fh.write("\t".join(row(id="c2", supersedes="c1")) + "\n")
        r = run([CLAIMS, "check", p])
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_check_works_without_git_on_path(self):
        """The history check is a bonus; its absence must not break validation."""
        p = self.git_ledger()
        env = dict(os.environ, PATH="/nonexistent")
        r = run([CLAIMS, "check", p], env=env)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("PASS", r.stdout)
        # ... and with git present the same ledger is still history-checked
        p.write_text(p.read_text().replace("causal", "descriptive", 1))
        self.assertNotEqual(run([CLAIMS, "check", p]).returncode, 0)

    def test_editing_a_committed_row_in_place_fails(self):
        p = self.git_ledger()
        p.write_text(p.read_text().replace("expected supplemented tanks to stop crashing",
                                           "post-hoc"))
        r = run([CLAIMS, "check", p])
        self.assertNotEqual(r.returncode, 0, r.stdout)
        self.assertIn("history rewritten", r.stdout)

    def test_deleting_a_committed_row_fails(self):
        p = self.git_ledger()
        p.write_text(HEADER + "\n")
        r = run([CLAIMS, "check", p])
        self.assertNotEqual(r.returncode, 0, r.stdout)
        self.assertIn("history", r.stdout)

    def test_claim_without_falsifier_fails(self):
        r = run([CLAIMS, "check", self.ledger([row(falsifier="none")])])
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("falsifier", r.stdout)

    def test_claim_without_a_prediction_fails(self):
        r = run([CLAIMS, "check", self.ledger([row(predicted="-")])])
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("prediction", r.stdout)

    def test_post_hoc_claim_cannot_be_supported(self):
        r = run([CLAIMS, "check", self.ledger([row(predicted="post-hoc")])])
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("post-hoc", r.stdout)

    def test_post_hoc_claim_cannot_be_unreplicated(self):
        r = run([CLAIMS, "check",
                 self.ledger([row(predicted="post-hoc", status="unreplicated")])])
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("post-hoc", r.stdout)

    def test_post_hoc_claim_passes_as_exploratory(self):
        r = run([CLAIMS, "check",
                 self.ledger([row(predicted="post-hoc", status="exploratory")])])
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_unresolvable_evidence_fails(self):
        r = run([CLAIMS, "check", self.ledger([row(evidence="the analysis")])])
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("evidence", r.stdout)

    def test_duplicate_id_fails(self):
        r = run([CLAIMS, "check", self.ledger([row(), row()])])
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("duplicate", r.stdout)

    def test_superseded_row_is_kept_but_not_validated(self):
        """History stays as written; only the live row is held to the rules."""
        bad = row(id="c1", replicates="1", status="supported")
        fix = row(id="c2", status="unreplicated", replicates="1", supersedes="c1")
        p = self.ledger([bad, fix])
        r = run([CLAIMS, "check", p])
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("2 rows, 1 live", r.stdout)
        self.assertIn("c1", p.read_text(), "the superseded row must not be removed")

    def test_superseding_an_unknown_id_fails(self):
        r = run([CLAIMS, "check", self.ledger([row(supersedes="ghost")])])
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("unknown id", r.stdout)

    def test_formula_cell_is_rejected_on_read(self):
        r = run([CLAIMS, "check",
                 self.ledger([row(falsifier="=0 after washout")])])
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("formula", r.stdout)

    def test_log_escapes_a_formula_cell(self):
        p = Path(tempfile.mkdtemp()) / "claims.tsv"
        run([CLAIMS, "init", p])
        fields = row(falsifier="=0 after washout")
        r = run([CLAIMS, "log", p, *fields])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("'=0 after washout", p.read_text())
        self.assertEqual(run([CLAIMS, "check", p]).returncode, 0)

    def test_log_requires_an_explicit_path(self):
        r = run([CLAIMS, "log", *row()])
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("usage", r.stdout + r.stderr)

    def test_log_refuses_the_wrong_field_count(self):
        p = Path(tempfile.mkdtemp()) / "claims.tsv"
        run([CLAIMS, "init", p])
        self.assertNotEqual(run([CLAIMS, "log", p, "c9", "too few"]).returncode, 0)

    def test_bad_header_fails(self):
        p = Path(tempfile.mkdtemp()) / "claims.tsv"
        p.write_text("claim\tevidence\nsomething\tsomewhere\n")
        self.assertNotEqual(run([CLAIMS, "check", p]).returncode, 0)

    def test_report_lists_live_claims_and_counts_the_rest(self):
        p = self.ledger([
            row(id="c1", claim="Crashes follow the tidal cycle", kind="descriptive"),
            row(id="c2", claim="Filtration lowers crash depth", supersedes="c1"),
        ])
        r = run([CLAIMS, "report", p])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Filtration lowers crash depth", r.stdout)
        self.assertNotIn("| Crashes follow the tidal cycle |", r.stdout)
        self.assertIn("1 superseded row", r.stdout)


class TestVerifyAudit(unittest.TestCase):
    def project(self, *, inspect=True, fixture=True, stale=False, check_passes=True,
                inputs=True, input_changed=False, inconclusive=False):
        """Build a throwaway project with a verification suite."""
        d = Path(tempfile.mkdtemp())
        (d / "verify" / "checks" / "fixtures").mkdir(parents=True)
        (d / "data").mkdir()
        raw = d / "data" / "raw.csv"
        raw.write_text("x\n1\n2\n3\n")
        out = d / "summary.csv"
        out.write_text("n\n3\n" if check_passes else "n\n99\n")

        chk = d / "verify" / "checks" / "rowcount.py"
        if inconclusive:
            chk.write_text(
                "#!/usr/bin/env python3\n"
                "import sys\nprint('reference data not available')\nsys.exit(2)\n")
        else:
            chk.write_text(
                "#!/usr/bin/env python3\n"
                "import sys, csv, pathlib\n"
                "rows = list(csv.DictReader(open(sys.argv[1])))\n"
                "total = sum(int(r['n']) for r in rows)\n"
                "src = len(open(pathlib.Path(__file__).parents[2] / 'data' / 'raw.csv'"
                ").read().strip().splitlines()) - 1\n"
                "sys.exit(0) if total == src else (print(f'{total} != {src}'), sys.exit(1))\n"
            )
        chk.chmod(0o755)
        if fixture:
            (d / "verify" / "checks" / "fixtures" / "rowcount.bad.csv").write_text("n\n7\n")

        if inputs:
            digest = sha(raw)
            (d / "verify" / "inputs.tsv").write_text(
                "input\tsha256\tnote\n"
                f"data/raw.csv\tsha256:{digest}\tthe source table\n")
        if input_changed:
            raw.write_text("x\n1\n2\n3\n4\n")

        (d / "verify" / "outputs.tsv").write_text(
            "output\tproduced_by\treference\tcheck\n"
            "summary.csv\tmake summary\trecomputation from data/raw.csv\t"
            "verify/checks/rowcount.py\n"
        )
        digest = "deadbeefcafe" if stale else sha(out)
        body = "output\tsha256\tdate\tfinding\n"
        if inspect:
            body += f"summary.csv\tsha256:{digest}\t2026-12-02\tthree rows, totals match\n"
        (d / "verify" / "inspections.tsv").write_text(body)
        return d

    def test_good_suite_passes(self):
        d = self.project()
        r = run([AUDIT, d / "verify"], cwd=d)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("PASS", r.stdout)

    def test_uninspected_output_fails(self):
        d = self.project(inspect=False)
        r = run([AUDIT, d / "verify"], cwd=d)
        self.assertEqual(r.returncode, 1)
        self.assertIn("uninspected", r.stdout)

    def test_stale_inspection_fails(self):
        d = self.project(stale=True)
        r = run([AUDIT, d / "verify"], cwd=d)
        self.assertEqual(r.returncode, 1)
        self.assertIn("stale inspection", r.stdout)

    def test_check_without_known_bad_fixture_fails(self):
        d = self.project(fixture=False)
        r = run([AUDIT, d / "verify"], cwd=d)
        self.assertEqual(r.returncode, 1)
        self.assertIn("known-bad fixture", r.stdout)

    def test_check_that_cannot_fail_is_caught(self):
        d = self.project()
        # a check that always passes, with a fixture it should have rejected
        chk = d / "verify" / "checks" / "rowcount.py"
        chk.write_text("#!/usr/bin/env python3\nimport sys\nsys.exit(0)\n")
        chk.chmod(0o755)
        r = run([AUDIT, d / "verify"], cwd=d)
        self.assertEqual(r.returncode, 1)
        self.assertIn("cannot fail", r.stdout)

    def test_failing_check_is_reported(self):
        d = self.project(check_passes=False)
        r = run([AUDIT, d / "verify"], cwd=d)
        self.assertEqual(r.returncode, 1)
        self.assertIn("check failed", r.stdout)

    def test_inconclusive_check_is_neither_pass_nor_failure(self):
        d = self.project(inconclusive=True)
        r = run([AUDIT, d / "verify"], cwd=d)
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertIn("INCONCLUSIVE", r.stdout)
        self.assertNotIn("PASS", r.stdout)
        self.assertNotIn("FAIL", r.stdout)

    def test_changed_input_fails_even_when_every_check_passes(self):
        d = self.project(input_changed=True)
        r = run([AUDIT, d / "verify"], cwd=d)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("input changed", r.stdout)

    def test_missing_input_is_inconclusive(self):
        d = self.project()
        (d / "data" / "raw.csv").unlink()
        r = run([AUDIT, d / "verify"], cwd=d)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("input missing", r.stdout)

    def test_suite_without_input_hashes_fails(self):
        d = self.project(inputs=False)
        r = run([AUDIT, d / "verify"], cwd=d)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("inputs.tsv", r.stdout + r.stderr)

    def test_unhashed_input_fails(self):
        d = self.project()
        (d / "verify" / "inputs.tsv").write_text(
            "input\tsha256\tnote\ndata/raw.csv\t-\tthe source table\n")
        r = run([AUDIT, d / "verify"], cwd=d)
        self.assertEqual(r.returncode, 1)
        self.assertIn("unhashed", r.stdout)

    def test_missing_output_fails(self):
        d = self.project()
        (d / "summary.csv").unlink()
        r = run([AUDIT, d / "verify"], cwd=d)
        self.assertEqual(r.returncode, 1)
        self.assertIn("missing output", r.stdout)

    def test_non_executable_check_fails(self):
        d = self.project()
        (d / "verify" / "checks" / "rowcount.py").chmod(0o644)
        r = run([AUDIT, d / "verify"], cwd=d)
        self.assertEqual(r.returncode, 1)
        self.assertIn("not executable", r.stdout)

    def test_non_eye_reference_without_check_fails(self):
        d = self.project()
        (d / "verify" / "outputs.tsv").write_text(
            "output\tproduced_by\treference\tcheck\n"
            "summary.csv\tmake summary\trecomputation\t-\n"
        )
        r = run([AUDIT, d / "verify"], cwd=d)
        self.assertEqual(r.returncode, 1)
        self.assertIn("no check", r.stdout)

    def test_eye_reference_needs_only_an_inspection(self):
        d = self.project()
        (d / "verify" / "outputs.tsv").write_text(
            "output\tproduced_by\treference\tcheck\n"
            "summary.csv\tmake summary\teye\t-\n"
        )
        r = run([AUDIT, d / "verify"], cwd=d)
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_checks_run_from_the_project_root_whatever_the_cwd(self):
        """A check may use paths relative to the project root, as the SKILL's does."""
        d = self.project()
        chk = d / "verify" / "checks" / "rowcount.py"
        chk.write_text(
            "#!/usr/bin/env python3\n"
            "import sys, csv\n"
            "rows = list(csv.DictReader(open(sys.argv[1])))\n"
            "total = sum(int(r['n']) for r in rows)\n"
            "src = len(open('data/raw.csv').read().strip().splitlines()) - 1\n"
            "sys.exit(0) if total == src else (print(f'{total} != {src}'), sys.exit(1))\n")
        chk.chmod(0o755)
        for cwd in (str(d), os.sep):
            with self.subTest(cwd=cwd):
                r = run([AUDIT, d / "verify"], cwd=cwd)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_every_known_bad_fixture_is_run_not_just_the_first(self):
        d = self.project()
        # a second fixture this check wrongly accepts
        (d / "verify" / "checks" / "fixtures" / "rowcount.bad.2.csv").write_text("n\n3\n")
        r = run([AUDIT, d / "verify"], cwd=d)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("cannot fail", r.stdout)
        self.assertIn("rowcount.bad.2.csv", r.stdout)

    def test_missing_suite_fails(self):
        r = run([AUDIT, Path(tempfile.mkdtemp()) / "verify"])
        self.assertNotEqual(r.returncode, 0)


class TestFigureSheet(unittest.TestCase):
    def setUp(self):
        try:
            import PIL  # noqa: F401
        except ImportError:
            self.skipTest("Pillow not installed")

    def pngs(self, n=3):
        from PIL import Image
        d = Path(tempfile.mkdtemp())
        paths = []
        for i in range(n):
            p = d / f"fig{i}.png"
            Image.new("RGB", (240, 180), (240 - 40 * i, 240, 250)).save(p)
            paths.append(p)
        return d, paths

    def test_tiles_rasters_and_prints_hashes(self):
        d, paths = self.pngs(3)
        out = d / "sheet.png"
        r = run([SHEET, out, *paths, "--width-mm", "89"])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(out.exists())
        for p in paths:
            self.assertIn(f"sha256:{sha(p)}", r.stdout)

    def test_splits_into_several_sheets(self):
        d, paths = self.pngs(5)
        out = d / "sheet.png"
        r = run([SHEET, out, *paths, "--per-sheet", "2"])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue((d / "sheet_2.png").exists())
        self.assertEqual(len(re.findall(r"^sheet\t", r.stdout, re.M)), 3)

    def test_rasters_are_scaled_to_the_print_width(self):
        from PIL import Image
        d, paths = self.pngs(1)
        out = d / "sheet.png"
        r = run([SHEET, out, *paths, "--width-mm", "89", "--per-sheet", "1"])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        px = round(89 / 25.4 * 300)
        self.assertIn(f"{px}x", r.stdout, "raster not scaled to 300dpi at 89mm")
        self.assertGreaterEqual(Image.open(out).width, px)

    def test_per_sheet_must_be_at_least_one(self):
        d, paths = self.pngs(1)
        r = run([SHEET, d / "sheet.png", *paths, "--per-sheet", "0"])
        self.assertNotEqual(r.returncode, 0)
        self.assertNotIn("ZeroDivisionError", r.stderr)

    def test_unrenderable_figure_is_a_failure(self):
        d, paths = self.pngs(1)
        bad = d / "fig.xyz"
        bad.write_text("not a figure")
        r = run([SHEET, d / "sheet.png", *paths, bad])
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("FAILED", r.stderr)

    def test_all_figures_unrenderable_exits_nonzero(self):
        d = Path(tempfile.mkdtemp())
        bad = d / "fig.xyz"
        bad.write_text("not a figure")
        self.assertNotEqual(run([SHEET, d / "sheet.png", bad]).returncode, 0)

    @unittest.skipUnless(subprocess.run(["which", "pdftoppm"], capture_output=True).returncode == 0,
                         "pdftoppm not installed")
    def test_renders_pdf(self):
        try:
            import matplotlib
        except ImportError:
            self.skipTest("matplotlib not installed")
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        d = Path(tempfile.mkdtemp())
        pdf = d / "fig.pdf"
        fig, ax = plt.subplots(figsize=(3.5, 2.6))
        ax.plot([0, 1, 2], [0, 1, 0.5])
        fig.savefig(pdf)
        plt.close(fig)
        out = d / "sheet.png"
        r = run([SHEET, out, pdf, "--width-mm", "89"])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(out.exists())
        self.assertIn("300dpi", r.stdout)


class TestUnslop(unittest.TestCase):
    """Each linted rule fires on slop and stays quiet on the legitimate look-alike."""

    def lint(self, text):
        return run([UNSLOP, "-"], input=text)

    def rules(self, text):
        return sorted({int(m) for m in re.findall(r": rule (\d+):", self.lint(text).stdout)})

    def test_clean_text_passes(self):
        r = self.lint("Treated wells grew 2.1-fold more (95% CI 1.6 to 2.8, n = 6 donors).\n")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertEqual(r.stdout, "")

    def test_each_rule_fires(self):
        cases = {
            7: "This result is crucial.",
            8: "Donor 3 serves as the control.",
            9: "It is not just faster, but also cheaper.",
            13: "The drug works \u2014 in mice.",
            18: "Done \U0001F389",
            19: "The \u201ccontrol\u201d arm.",
            20: "Let me know if you want more.",
            22: "Great question. The answer is no.",
            23: "We filtered cells in order to remove doublets.",
            24: "This may possibly explain the shift.",
            31: "We utilized a mixed model.",
            34: "Expression was significantly higher.",
        }
        uppercase_and_base_forms = [
            (24, "Perhaps this may explain it."),
            (31, "We leverage the existing atlas."),
            (7, "We foster growth."),
            (34, "Expression was significantly\nhigher than baseline."),
            (34, "## Significant genes\nWe tested 200 genes (Wilcoxon, p < 0.05)."),
        ]
        for rule, text in cases.items():
            with self.subTest(rule=rule):
                r = self.lint(text + "\n")
                self.assertEqual(r.returncode, 1, f"rule {rule} did not fire on {text!r}")
                self.assertIn(rule, self.rules(text + "\n"))
        for rule, text in uppercase_and_base_forms:
            with self.subTest(rule=rule, text=text):
                self.assertIn(rule, self.rules(text + "\n"))

    def test_scientific_look_alikes_pass(self):
        for text in [
            "Doses of 10\u201320 uM follow Michaelis\u2013Menten kinetics.",
            "The enzyme binds its substrate on the cell surface.",
            "A viral vector delivered the scaffold protein.",
            "High-leverage points were removed.",
            "Expression was significantly higher (Wilcoxon, p = 0.003).",
            "Expression was significantly higher (FDR < 0.05).",
            "Cells may cycle faster.",
            "- a list item\n* another",
            "Values are reported to three significant figures.",
            "Expression was significantly higher\n(Wilcoxon, p = 0.003).",
            "The P value was 0.01, a significant result.",
            "Foster et al. (2019) found the same.",
            "Name files with an underscore.",
            "ΔCt = Ct(target) - Ct(reference)",
            "Females (♀) and males (♂) passed QC ✓.",
            "The 12 features were selected by variance.",
            "- Batch may explain the shift\n- Donor age might matter too",
            "| IL6 | may rise |\n| TNF | might fall |",
        ]:
            with self.subTest(text=text):
                r = self.lint(text + "\n")
                self.assertEqual(r.returncode, 0, r.stdout)

    def test_code_math_and_urls_are_skipped(self):
        text = ("Run `utilize --crucial`.\n"
                "The bound is $a - b$.\n"
                "See https://example.org/in-order-to.\n"
                "```\nIt is crucial \u2014 in order to.\n```\n")
        r = self.lint(text)
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_finding_names_file_line_and_rule(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "report.md"
            f.write_text("Fine line.\nWe utilized it.\n")
            r = run([UNSLOP, f])
            self.assertEqual(r.returncode, 1)
            self.assertIn(f"{f}:2:4: rule 31:", r.stdout)

    def test_prose_between_two_prices_is_linted(self):
        self.assertIn(7, self.rules("It costs $5 and is crucial, or $10.\n"))

    def test_off_and_on_markers_skip_quoted_slop(self):
        text = "<!-- unslop: off -->\nWrite use, not utilize.\n<!-- unslop: on -->\nFine.\n"
        self.assertEqual(self.lint(text).returncode, 0)
        self.assertIn(31, self.rules(text + "We utilized it.\n"))

    def test_non_utf8_file_is_a_usage_error_not_a_finding(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "bad.txt"
            f.write_bytes(b"\xff")
            self.assertEqual(run([UNSLOP, f]).returncode, 2)

    def test_missing_file_is_a_usage_error(self):
        r = run([UNSLOP, "/nonexistent/report.md"])
        self.assertEqual(r.returncode, 2)

    def test_no_arguments_is_a_usage_error(self):
        self.assertEqual(run([UNSLOP]).returncode, 2)


class TestSkillMetadata(unittest.TestCase):
    """Every skill needs frontmatter that registers it, and executable scripts."""

    def skill_dirs(self):
        return sorted(p for p in SKILLS.iterdir() if p.is_dir())

    def test_at_least_one_skill(self):
        self.assertTrue(self.skill_dirs())

    def test_frontmatter(self):
        for d in self.skill_dirs():
            with self.subTest(skill=d.name):
                md = d / "SKILL.md"
                self.assertTrue(md.exists(), f"{d.name} has no SKILL.md")
                text = md.read_text()
                self.assertTrue(text.startswith("---\n"), f"{d.name}: no frontmatter")
                fm = text.split("---", 2)[1]
                name = re.search(r"^name:\s*(.+)$", fm, re.M)
                desc = re.search(r"^description:\s*(.+)$", fm, re.M | re.S)
                self.assertIsNotNone(name, f"{d.name}: no name:")
                self.assertIsNotNone(desc, f"{d.name}: no description:")
                self.assertEqual(name.group(1).strip().strip('"'), d.name,
                                 f"{d.name}: name does not match directory")
                self.assertGreater(len(desc.group(1).strip()), 40,
                                   f"{d.name}: description too short to trigger reliably")

    def test_scripts_are_executable_and_compile(self):
        for py in SKILLS.glob("*/scripts/*.py"):
            with self.subTest(script=str(py.relative_to(ROOT))):
                self.assertTrue(os.access(py, os.X_OK), f"{py.name} is not executable")
                self.assertEqual(
                    subprocess.run([sys.executable, "-m", "py_compile", str(py)],
                                   capture_output=True).returncode, 0)

    def test_scripts_referenced_by_their_skill(self):
        for py in SKILLS.glob("*/scripts/*.py"):
            with self.subTest(script=py.name):
                self.assertIn(py.name, (py.parents[1] / "SKILL.md").read_text(),
                              f"{py.name} is not mentioned in its SKILL.md")

    PERMISSION = ("The above copyright notice and this permission notice shall be "
                  "included in all\ncopies or substantial portions of the Software.")

    def derived_skills(self):
        return [d for d in self.skill_dirs() if "pstack" in (d / "SKILL.md").read_text()]

    def test_every_skill_derived_from_pstack_carries_the_upstream_license(self):
        """Attribution is a check, not a good intention.

        A skill is installed one directory at a time, so a notice at the repo
        root does not travel with it. MIT requires the permission notice to
        accompany substantial portions, which means a copy in each directory.
        """
        derived = self.derived_skills()
        self.assertTrue(derived, "no skill mentions pstack; this test would prove nothing")
        for d in derived:
            with self.subTest(skill=d.name):
                lic = d / "LICENSE.pstack"
                self.assertTrue(lic.exists(),
                                f"{d.name} derives from pstack but ships no LICENSE.pstack")
                text = lic.read_text()
                self.assertIn("Copyright (c) 2026 Lauren Tan", text)
                self.assertIn(self.PERMISSION, text,
                              f"{d.name}: LICENSE.pstack is missing the permission notice")

    def test_every_skill_derived_from_pstack_is_listed_in_notice(self):
        notice = (ROOT / "NOTICE").read_text()
        self.assertIn(self.PERMISSION, notice,
                      "NOTICE must reproduce the upstream permission notice, not link to it")
        for d in self.derived_skills():
            with self.subTest(skill=d.name):
                self.assertIn(d.name, notice,
                              f"{d.name} derives from pstack but is not listed in NOTICE")

    def test_top_level_license_stays_ours_and_points_at_the_notice(self):
        lic = (ROOT / "LICENSE").read_text()
        self.assertIn("Copyright (c) 2026 Jonathan Chen", lic)
        self.assertNotIn("Lauren Tan", lic,
                         "third-party text belongs in NOTICE and LICENSE.pstack, not here")
        self.assertIn("NOTICE", lic)


if __name__ == "__main__":
    unittest.main(verbosity=2)
