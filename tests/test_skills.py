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

GOOD_LEDGER = "\t".join(
    ["id", "claim", "kind", "evidence", "n", "replicates", "rivals", "falsifier", "status"]
)


def run(args, **kw):
    return subprocess.run([sys.executable, *[str(a) for a in args]],
                          capture_output=True, text=True, **kw)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:12]


class TestClaims(unittest.TestCase):
    def ledger(self, rows):
        d = Path(tempfile.mkdtemp())
        p = d / "claims.tsv"
        p.write_text(GOOD_LEDGER + "\n" + "\n".join("\t".join(r) for r in rows) + "\n")
        return p

    def test_init_then_check_passes(self):
        d = Path(tempfile.mkdtemp())
        p = d / "claims.tsv"
        self.assertEqual(run([CLAIMS, "init", p]).returncode, 0)
        r = run([CLAIMS, "check", p])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("PASS", r.stdout)

    def test_init_ships_the_example_commented_out(self):
        d = Path(tempfile.mkdtemp())
        p = d / "claims.tsv"
        run([CLAIMS, "init", p])
        rows = [l for l in p.read_text().splitlines()[1:]
                if l.strip() and not l.lstrip().startswith("#")]
        self.assertEqual(rows, [], "a fresh ledger must hold no live rows")
        self.assertIn("tethrium-trigger", p.read_text())

    def test_init_refuses_to_clobber(self):
        d = Path(tempfile.mkdtemp())
        p = d / "claims.tsv"
        run([CLAIMS, "init", p])
        self.assertNotEqual(run([CLAIMS, "init", p]).returncode, 0)

    def test_missing_ledger_fails(self):
        r = run([CLAIMS, "check", Path(tempfile.mkdtemp()) / "nope.tsv"])
        self.assertNotEqual(r.returncode, 0)

    def test_causal_claim_on_one_replicate_cannot_be_supported(self):
        p = self.ledger([[
            "c1", "Low tethrium triggers the crashes", "causal", "run3",
            "18", "1", "temperature daily, crowding per 3 d",
            "A heat pulse at high tethrium that still crashes", "supported",
        ]])
        r = run([CLAIMS, "check", p])
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("replicate", r.stdout)

    def test_same_claim_passes_when_labelled_unreplicated(self):
        p = self.ledger([[
            "c1", "Low tethrium triggers the crashes", "causal", "run3",
            "18", "1", "temperature daily, crowding per 3 d",
            "A heat pulse at high tethrium that still crashes", "unreplicated",
        ]])
        r = run([CLAIMS, "check", p])
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_causal_claim_without_rivals_fails(self):
        p = self.ledger([[
            "c1", "Low tethrium triggers the crashes", "causal", "run3",
            "18", "3", "-", "A heat pulse at high tethrium that still crashes", "supported",
        ]])
        r = run([CLAIMS, "check", p])
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("rival", r.stdout)

    def test_claim_without_falsifier_fails(self):
        p = self.ledger([[
            "c1", "Crashes follow the tidal cycle", "descriptive", "run3",
            "18", "3", "none", "none", "supported",
        ]])
        r = run([CLAIMS, "check", p])
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("falsifier", r.stdout)

    def test_unresolvable_evidence_fails(self):
        p = self.ledger([[
            "c1", "Crashes follow the tidal cycle", "descriptive", "the analysis",
            "18", "3", "none", "A cohort with no tidal clustering", "supported",
        ]])
        r = run([CLAIMS, "check", p])
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("evidence", r.stdout)

    def test_duplicate_id_fails(self):
        row = ["c1", "Crashes follow the tidal cycle", "descriptive", "run3",
               "18", "3", "none", "A cohort with no tidal clustering", "supported"]
        r = run([CLAIMS, "check", self.ledger([row, row])])
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("duplicate", r.stdout)

    def test_bad_header_fails(self):
        d = Path(tempfile.mkdtemp())
        p = d / "claims.tsv"
        p.write_text("claim\tevidence\nsomething\tsomewhere\n")
        self.assertNotEqual(run([CLAIMS, "check", p]).returncode, 0)

    def test_report_lists_every_claim(self):
        p = self.ledger([
            ["c1", "Crashes follow the tidal cycle", "descriptive", "run3",
             "18", "3", "none", "A cohort with no tidal clustering", "supported"],
            ["c2", "Filtration lowers crash depth", "causal", "run4",
             "6", "3", "antiviral per 3 d", "A filtered tank crashing as deep", "exploratory"],
        ])
        r = run([CLAIMS, "report", p])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Crashes follow the tidal cycle", r.stdout)
        self.assertIn("Filtration lowers crash depth", r.stdout)


class TestVerifyAudit(unittest.TestCase):
    def project(self, *, inspect=True, fixture=True, stale=False, check_passes=True):
        """Build a throwaway project with a verification suite."""
        d = Path(tempfile.mkdtemp())
        (d / "verify" / "checks" / "fixtures").mkdir(parents=True)
        (d / "data").mkdir()
        (d / "data" / "raw.csv").write_text("x\n1\n2\n3\n")
        out = d / "summary.csv"
        out.write_text("n\n3\n" if check_passes else "n\n99\n")

        chk = d / "verify" / "checks" / "rowcount.py"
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
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("uninspected", r.stdout)

    def test_stale_inspection_fails(self):
        d = self.project(stale=True)
        r = run([AUDIT, d / "verify"], cwd=d)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("stale inspection", r.stdout)

    def test_check_without_known_bad_fixture_fails(self):
        d = self.project(fixture=False)
        r = run([AUDIT, d / "verify"], cwd=d)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("known-bad fixture", r.stdout)

    def test_check_that_cannot_fail_is_caught(self):
        d = self.project()
        # a check that always passes, with a fixture it should have rejected
        chk = d / "verify" / "checks" / "rowcount.py"
        chk.write_text("#!/usr/bin/env python3\nimport sys\nsys.exit(0)\n")
        chk.chmod(0o755)
        r = run([AUDIT, d / "verify"], cwd=d)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("cannot fail", r.stdout)

    def test_failing_check_is_reported(self):
        d = self.project(check_passes=False)
        r = run([AUDIT, d / "verify"], cwd=d)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("check failed", r.stdout)

    def test_missing_output_fails(self):
        d = self.project()
        (d / "summary.csv").unlink()
        r = run([AUDIT, d / "verify"], cwd=d)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("missing output", r.stdout)

    def test_non_executable_check_fails(self):
        d = self.project()
        (d / "verify" / "checks" / "rowcount.py").chmod(0o644)
        r = run([AUDIT, d / "verify"], cwd=d)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("not executable", r.stdout)

    def test_non_eye_reference_without_check_fails(self):
        d = self.project()
        (d / "verify" / "outputs.tsv").write_text(
            "output\tproduced_by\treference\tcheck\n"
            "summary.csv\tmake summary\trecomputation\t-\n"
        )
        r = run([AUDIT, d / "verify"], cwd=d)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("no check", r.stdout)

    def test_eye_reference_needs_only_an_inspection(self):
        d = self.project()
        (d / "verify" / "outputs.tsv").write_text(
            "output\tproduced_by\treference\tcheck\n"
            "summary.csv\tmake summary\teye\t-\n"
        )
        r = run([AUDIT, d / "verify"], cwd=d)
        self.assertEqual(r.returncode, 0, r.stdout)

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

    def test_vendored_skill_keeps_its_license(self):
        correct = SKILLS / "correct"
        if correct.exists():
            self.assertTrue((correct / "LICENSE.pstack").exists(),
                            "vendored skill must keep its upstream license")


if __name__ == "__main__":
    unittest.main(verbosity=2)
