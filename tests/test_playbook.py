"""Smoke and conflict checks. Operates only in fresh temporary projects."""
import json
import os
from pathlib import Path
import subprocess
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
CATALOG = json.loads((ROOT / "modules.json").read_text("utf8"))


class Playbook(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="playbook test ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.target = self.root / "my project"
        self.target.mkdir()

    def call(self, *args, code=0, answer=None):
        proc = subprocess.run([sys.executable, "-X", "utf8", *args], cwd=self.target,
                         input=answer, capture_output=True, encoding="utf8", errors="replace",
                         env=dict(os.environ, PLAYBOOK_LOCK_DIR=str(self.root / "locks")), timeout=45)
        self.assertEqual(proc.returncode, code, (args, proc.stdout[-800:], proc.stderr[-800:]))
        return proc.stdout

    def install(self, *args, **kwargs):
        return self.call(ROOT / "install.py", "--target", self.target, *args, **kwargs)

    def cli(self, *args, **kwargs):
        return self.call(".agent-playbook/playbook.py", *args, **kwargs)

    def test_individual_modules(self):
        for name, spec in CATALOG["modules"].items():
            with self.subTest(name=name):
                self.target = self.root / name
                self.target.mkdir()
                self.install("--modules", name, "--apply")
                installed = {p.parent.name for p in self.target.glob(".agents/skills/*/SKILL.md")}
                self.assertEqual(installed, set(spec["skills"]))
                cli = dict(installer="doctor", performance="perf").get(name, name)
                self.assertIn(cli, self.cli().split())
                if name != "review" or shutil.which("node"):
                    self.cli(cli, "--help")
                if name == "qa":
                    self.cli("lab", "--help")
                self.install("--doctor")
                self.install("--modules", "installer", "--apply")
                self.cli("doctor")

    def test_profile_preview_merge_and_conflict(self):
        source = self.target / "AGENTS.md"
        source.write_bytes(b"local rules")
        profile = self.root / "choices.json"
        profile.write_text('{"modules":["qa","core"]}', "utf8")
        self.install("--profile", profile)
        self.assertEqual(list(self.target.iterdir()), [source])
        self.install("--profile", profile, "--apply")
        self.assertIn("Файлов к записи: 0", self.install("--profile", profile, "--apply"))
        self.install("--modules", "installer", "--apply")
        self.cli("doctor")
        self.assertEqual(source.read_bytes(), b"local rules")
        self.assertFalse((self.target / "qa.json").exists())
        changed = self.target / ".agents/skills/trace-bug/SKILL.md"
        changed.write_bytes(b"my edits")
        self.install("--doctor", code=1)
        self.install("--modules", "all", "--apply", code=2)
        self.assertEqual(changed.read_bytes(), b"my edits")
        self.assertFalse((self.target / ".agent-playbook/visual").exists())

    def test_interactive_and_existing_content(self):
        self.install(answer="1 2\nn\n")
        self.assertEqual(list(self.target.iterdir()), [])
        self.install(answer="1 2\ny\n")
        self.assertIn("agents", self.cli())
        existing = self.target / ".agent-playbook/visual/studio.html"
        existing.parent.mkdir()
        existing.write_bytes(b"owned")
        self.install("--modules", "visual", "--apply", code=2)
        self.assertEqual(existing.read_bytes(), b"owned")
        self.install("--modules", "unknown", "--apply", code=2)

    def test_full_release(self):
        self.install("--modules", "all", "--apply")
        self.install("--doctor")
        self.cli("doctor")
        self.cli("core", "onboard")
        self.cli("dashboard", "record", "example", "--iterations", "2", "--minutes", "12")
        self.cli("dashboard", "show")
        self.cli("knowledge", "debt", "add", "one", "--owner", "team", "--limit", "10", "--trigger", "8")
        entry = json.loads((self.target / "agent-debt.json").read_text("utf8"))[0]
        self.cli("knowledge", "debt", "close", entry["id"], "tested")
        self.cli("knowledge", "find", "setup", ".agent-playbook/INSTALL.md", "--embed", "missing.py")
        (self.target / "test.log").write_text("Error 301 <b>\nError 302 <b>\n", "utf8")
        self.assertIn("Matched lines: 2 Groups: 1", self.cli("knowledge", "logs", "test.log"))
        content = next(self.target.glob(".qa/tools/*-logs/lines.html")).read_text("utf8")
        self.assertIn('id="L2"', content)
        self.assertIn("&lt;b&gt;", content)
        self.cli("lab", "known", ".agent-playbook/demo/before.json", ".agent-playbook/examples/known.json", code=1)
        path = Path(self.cli("visual", "studio").strip())
        self.assertTrue(path.is_file())
        self.cli("visual", "assets", ".agent-playbook/examples")
        (self.target / "qa.json").write_text("{}", "utf8")
        self.assertIn("CONFIG", self.cli("doctor", code=1))


if __name__ == "__main__":
    unittest.main(verbosity=2)
