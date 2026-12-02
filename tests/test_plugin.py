#!/usr/bin/env python3
"""Checks that the Claude Code plugin marketplace exposes every skill in skills/.

The marketplace lists one plugin whose source is the repo root. Claude Code finds
that plugin's skills by walking skills/<name>/SKILL.md, so a new skill directory
ships without touching any manifest. What can still go wrong is a manifest that
stops resolving, a plugin.json that pins an explicit skill list or a version
(Claude Code caches an install under its version, so a pin hides new skills from
existing installs), or a skill directory the walk silently skips. `plugin_problems` catches each of those, and
each test also runs it on a broken copy to prove it can fail.

When the `claude` CLI is on PATH, the CLI's own validator must report no errors,
no warnings other than the deliberate missing version, and exactly one skill per
skill directory.

    python3 -m unittest discover -s tests -v
"""
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KEBAB = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")


def frontmatter_name(skill_md):
    text = skill_md.read_text()
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    if not m:
        return None
    for line in m.group(1).splitlines():
        if line.startswith("name:"):
            return line.split(":", 1)[1].strip().strip("'\"")
    return None


def skill_dirs(root):
    return sorted(p.name for p in (root / "skills").iterdir() if p.is_dir())


def plugin_problems(root):
    """Every reason the marketplace would not expose exactly skills/*."""
    problems = []
    mp_path = root / ".claude-plugin" / "marketplace.json"
    try:
        mp = json.loads(mp_path.read_text())
    except (OSError, ValueError) as e:
        return [f"marketplace.json unreadable: {e}"]

    for key in ("name", "owner", "plugins"):
        if key not in mp:
            problems.append(f"marketplace.json missing '{key}'")
    if not KEBAB.match(str(mp.get("name", ""))):
        problems.append(f"marketplace name {mp.get('name')!r} is not kebab-case")
    if not isinstance(mp.get("owner"), dict) or not mp["owner"].get("name"):
        problems.append("marketplace.json owner needs a name")
    plugins = mp.get("plugins") or []
    if len(plugins) != 1:
        problems.append(f"expected one plugin, found {len(plugins)}")
        return problems

    entry = plugins[0]
    source = entry.get("source")
    if not isinstance(source, str) or not source.startswith("./"):
        return problems + [f"plugin source {source!r} must be a ./ relative path"]
    plugin_root = (root / source).resolve()
    if not plugin_root.is_relative_to(root.resolve()):
        return problems + [f"plugin source {source!r} leaves the repository"]
    pj_path = plugin_root / ".claude-plugin" / "plugin.json"
    try:
        pj = json.loads(pj_path.read_text())
    except (OSError, ValueError) as e:
        return problems + [f"plugin.json unreadable: {e}"]

    if not KEBAB.match(str(pj.get("name", ""))):
        problems.append(f"plugin name {pj.get('name')!r} is not kebab-case")
    if entry.get("name") != pj.get("name"):
        problems.append(f"marketplace lists {entry.get('name')!r} but "
                        f"plugin.json names {pj.get('name')!r}")
    if "version" in entry or "version" in pj:
        problems.append("a pinned 'version' keys installs to it, so existing installs "
                        "never see new skills until someone bumps it; remove it so "
                        "installs track the commit")
    if "skills" in pj or "skills" in entry:
        problems.append("an explicit 'skills' list overrides discovery of skills/; "
                        "remove it so new skill directories ship automatically")

    for name in skill_dirs(plugin_root):
        md = plugin_root / "skills" / name / "SKILL.md"
        if not md.is_file():
            problems.append(f"skills/{name} has no SKILL.md, so it is not loaded")
            continue
        fm = frontmatter_name(md)
        if fm != name:
            problems.append(f"skills/{name}/SKILL.md frontmatter name is {fm!r}; "
                            f"it must match the directory")
    return problems


def broken_copy(test, mutate):
    d = Path(tempfile.mkdtemp())
    test.addCleanup(shutil.rmtree, d, ignore_errors=True)
    shutil.copytree(ROOT / ".claude-plugin", d / ".claude-plugin")
    shutil.copytree(ROOT / "skills", d / "skills")
    mutate(d)
    return d


def edit_json(path, fn):
    data = json.loads(path.read_text())
    fn(data)
    path.write_text(json.dumps(data))


def write(rel, text):
    return lambda d: (d / rel).write_text(text)


def mp(fn):
    return lambda d: edit_json(d / ".claude-plugin" / "marketplace.json", fn)


def pj(fn):
    return lambda d: edit_json(d / ".claude-plugin" / "plugin.json", fn)


def rename_skill(d):
    md = d / "skills" / skill_dirs(ROOT)[0] / "SKILL.md"
    md.write_text(re.sub(r"^name: .*$", "name: renamed", md.read_text(),
                         count=1, flags=re.M))


# One mutation per check in plugin_problems, with a fragment of the message it
# must produce. A check missing from this table can be broken without notice.
KNOWN_BAD = {
    "marketplace json invalid": (write(".claude-plugin/marketplace.json", "{"),
                                 "marketplace.json unreadable"),
    "missing name": (mp(lambda j: j.pop("name")), "missing 'name'"),
    "missing owner": (mp(lambda j: j.pop("owner")), "missing 'owner'"),
    "missing plugins": (mp(lambda j: j.pop("plugins")), "missing 'plugins'"),
    "marketplace name not kebab": (mp(lambda j: j.update(name="Jowch_Skills")),
                                   "marketplace name 'Jowch_Skills'"),
    "owner without name": (mp(lambda j: j.update(owner={})), "owner needs a name"),
    "two plugins": (mp(lambda j: j["plugins"].append(dict(j["plugins"][0]))),
                    "expected one plugin, found 2"),
    "absolute source": (mp(lambda j: j["plugins"][0].update(source="/tmp")),
                        "must be a ./ relative path"),
    "source escapes repo": (mp(lambda j: j["plugins"][0].update(source="./../x")),
                            "leaves the repository"),
    "plugin json invalid": (write(".claude-plugin/plugin.json", "{"),
                            "plugin.json unreadable"),
    "plugin name not kebab": (pj(lambda j: j.update(name="Research Skills")),
                              "plugin name 'Research Skills'"),
    "plugin name mismatch": (mp(lambda j: j["plugins"][0].update(name="other-name")),
                             "'other-name'"),
    "version in plugin.json": (pj(lambda j: j.update(version="0.1.0")),
                               "pinned 'version'"),
    "version in marketplace": (mp(lambda j: j["plugins"][0].update(version="0.1.0")),
                               "pinned 'version'"),
    "explicit skill list": (pj(lambda j: j.update(skills=["./skills/correct"])),
                            "explicit 'skills'"),
    "skill dir without SKILL.md": (lambda d: (d / "skills" / "orphan").mkdir(),
                                   "skills/orphan has no SKILL.md"),
    "frontmatter name mismatch": (rename_skill, "'renamed'"),
}


class TestPluginManifest(unittest.TestCase):
    def test_repo_exposes_every_skill(self):
        self.assertEqual(plugin_problems(ROOT), [])

    def test_each_check_fails_on_known_bad_input(self):
        for case, (mutate, expected) in KNOWN_BAD.items():
            with self.subTest(case):
                problems = plugin_problems(broken_copy(self, mutate))
                self.assertTrue(any(expected in p for p in problems),
                                f"expected {expected!r} in {problems}")


def validator_findings(report, kind):
    """Every warning or error in a `claude plugin validate --json` report."""
    found = list(report["manifest"][kind] if report.get("manifest") else [])
    for c in report.get("contents") or []:
        found += c.get(kind) or []
    return found


def is_missing_version(w):
    # The validator suggests a semver pin. This repo leaves version out on
    # purpose (see the 'version' check above), so that one warning is expected.
    return w["path"].endswith("version") and "No version specified" in w["message"]


@unittest.skipUnless(shutil.which("claude"), "claude CLI not installed")
class TestClaudeValidator(unittest.TestCase):
    def validate(self, root):
        r = subprocess.run(["claude", "plugin", "validate", "--json", str(root)],
                           capture_output=True, text=True, timeout=120)
        try:
            return r.returncode, json.loads(r.stdout)
        except ValueError:
            self.fail(f"validate printed non-JSON (rc={r.returncode}):\n"
                      f"{r.stdout}\n{r.stderr}")

    def test_cli_provides_every_skill_dir(self):
        rc, report = self.validate(ROOT)
        self.assertEqual(rc, 0, json.dumps(report, indent=1))
        self.assertEqual(validator_findings(report, "errors"), [])
        other = [w for w in validator_findings(report, "warnings")
                 if not is_missing_version(w)]
        self.assertEqual(other, [], "validator warnings beyond the expected "
                                    "missing-version one")
        plugin = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text())["name"]
        self.assertEqual(sorted(report["provides"]["skills"]),
                         [f"{plugin}:{n}" for n in skill_dirs(ROOT)])

    def test_cli_rejects_a_broken_manifest(self):
        rc, _ = self.validate(broken_copy(self, mp(lambda j: j.pop("owner"))))
        self.assertNotEqual(rc, 0)

    def test_warning_filter_only_excuses_missing_version(self):
        rc, report = self.validate(broken_copy(self, mp(
            lambda j: j["plugins"][0].update(unknownField=1))))
        other = [w for w in validator_findings(report, "warnings")
                 if not is_missing_version(w)]
        self.assertNotEqual(other, [], json.dumps(report, indent=1))


if __name__ == "__main__":
    unittest.main()
