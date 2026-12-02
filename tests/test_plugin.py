#!/usr/bin/env python3
"""Checks that the Claude Code plugin marketplace exposes every skill in skills/.

The marketplace lists one plugin whose source is the repo root. Claude Code finds
that plugin's skills by walking skills/<name>/SKILL.md, so a new skill directory
ships without touching any manifest. What can still go wrong is a manifest that
stops resolving, a plugin.json that pins an explicit skill list, or a skill
directory the walk silently skips. `plugin_problems` catches each of those, and
each test also runs it on a broken copy to prove it can fail.

When the `claude` CLI is on PATH, the CLI's own validator must agree with the
set of skill directories too.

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
    if "version" in entry and "version" in pj:
        problems.append("version is set in both manifests; keep it in plugin.json")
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


def broken_copy(mutate):
    d = Path(tempfile.mkdtemp())
    shutil.copytree(ROOT / ".claude-plugin", d / ".claude-plugin")
    shutil.copytree(ROOT / "skills", d / "skills")
    mutate(d)
    return d


def edit_json(path, fn):
    data = json.loads(path.read_text())
    fn(data)
    path.write_text(json.dumps(data))


class TestPluginManifest(unittest.TestCase):
    def test_repo_exposes_every_skill(self):
        self.assertEqual(plugin_problems(ROOT), [])

    def test_fails_on_skill_dir_without_skill_md(self):
        d = broken_copy(lambda d: (d / "skills" / "orphan").mkdir())
        self.assertTrue(any("orphan" in p for p in plugin_problems(d)))

    def test_fails_on_frontmatter_name_mismatch(self):
        name = skill_dirs(ROOT)[0]

        def mutate(d):
            md = d / "skills" / name / "SKILL.md"
            md.write_text(re.sub(r"^name: .*$", "name: renamed", md.read_text(),
                                 count=1, flags=re.M))
        self.assertTrue(any("renamed" in p for p in plugin_problems(broken_copy(mutate))))

    def test_fails_on_explicit_skill_list(self):
        d = broken_copy(lambda d: edit_json(
            d / ".claude-plugin" / "plugin.json",
            lambda j: j.update(skills=["./skills/correct"])))
        self.assertTrue(any("explicit 'skills'" in p for p in plugin_problems(d)))

    def test_fails_on_plugin_name_mismatch(self):
        d = broken_copy(lambda d: edit_json(
            d / ".claude-plugin" / "marketplace.json",
            lambda j: j["plugins"][0].update(name="other-name")))
        self.assertTrue(any("other-name" in p for p in plugin_problems(d)))

    def test_fails_on_invalid_json(self):
        d = broken_copy(lambda d: (d / ".claude-plugin" / "marketplace.json")
                        .write_text("{"))
        self.assertTrue(any("unreadable" in p for p in plugin_problems(d)))


@unittest.skipUnless(shutil.which("claude"), "claude CLI not installed")
class TestClaudeValidator(unittest.TestCase):
    def validate(self, root):
        r = subprocess.run(["claude", "plugin", "validate", "--strict", "--json",
                            str(root)], capture_output=True, text=True)
        return r.returncode, json.loads(r.stdout)

    def test_cli_provides_every_skill_dir(self):
        rc, report = self.validate(ROOT)
        self.assertEqual(rc, 0, json.dumps(report, indent=1))
        plugin = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text())["name"]
        self.assertEqual(sorted(report["provides"]["skills"]),
                         [f"{plugin}:{n}" for n in skill_dirs(ROOT)])

    def test_cli_rejects_a_broken_manifest(self):
        d = broken_copy(lambda d: edit_json(
            d / ".claude-plugin" / "marketplace.json",
            lambda j: j.pop("owner")))
        rc, _ = self.validate(d)
        self.assertNotEqual(rc, 0)


if __name__ == "__main__":
    unittest.main()
