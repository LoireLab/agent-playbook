"""Portable negative tests. Run with python qa/test_qa.py."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

QA = Path(__file__).with_name("qa.py").resolve()


def python_case(code, **options):
    return {"cmd": ["{python}", "-c", code], **options}


class Checks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="qa checks ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def configure(self, **cases):
        config = {"project": "Test", "cases": cases, "quick": list(cases)[:1], "full": list(cases)}
        (self.root / "qa.json").write_text(json.dumps(config), encoding="utf8")

    def invoke(self, *args, code=0):
        job = subprocess.run([sys.executable, "-X", "utf8", QA, *args], cwd=self.root,
                             capture_output=True, encoding="utf8", timeout=30)
        self.assertEqual(job.returncode, code, job.stdout + job.stderr)
        return job

    def latest(self):
        return json.loads(max(self.root.glob(".qa/runs/*/run.json")).read_text("utf8"))

    def test_requirements(self):
        self.configure(
            missing=python_case("print('0 tests')", expect="DONE"),
            blocked=python_case("raise SystemExit('must not run')", needs=["missing"]),
            file=python_case("print(1)", artifacts=["missing.txt"]),
            tool={"cmd": ["not-a-real-program-qa-x95"]},
            timeout=python_case("import time; time.sleep(10)", timeout=1),
            red=python_case("raise SystemExit(3)"),
        )
        self.invoke("run", "full", code=1)
        data = self.latest()
        self.assertEqual(data["status"], "FAIL")
        self.assertEqual([x["status"] for x in data["results"]],
                         ["FAIL", "BLOCKED", "FAIL", "BLOCKED", "TIMEOUT", "FAIL"])
        self.assertEqual(data["results"][-1]["exit"], 3)

    def test_replay_uses_local_commands(self):
        self.configure(setup=python_case("print('ok')"),
                       render=python_case("print('</script><b>')", needs=["setup"]))
        self.invoke("run", "render", "--repeat", "2")
        data = self.latest()
        self.assertEqual(data["cases"], ["setup", "render"])
        self.assertEqual(len(data["results"]), 4)
        page = max(self.root.glob(".qa/runs/*/report.html")).read_text("utf8")
        self.assertNotIn("</script><b>", page)
        data["checks"]["render"] = python_case("raise SystemExit(4)")
        (self.root / "input.json").write_text(json.dumps(data), encoding="utf8")
        output = self.invoke("replay", "input.json")
        self.assertIn("WARNING", output.stdout)
        self.assertEqual(self.latest()["status"], "PASS")
        self.assertEqual(self.latest()["replay"], data["id"])
        self.assertEqual((self.root / ".qa/index.html").read_text("utf8").count("<li>"), 2)

    def test_no_false_pass(self):
        self.configure(one=python_case("pass", needs=["one"]))
        self.invoke("list", code=2)
        self.configure(one=python_case("pass"))
        self.invoke("run", "typo", code=2)
        self.invoke("run", "full", "--repeat", "0", code=2)
        self.assertFalse(list(self.root.glob(".qa/runs/*/run.json")))


if __name__ == "__main__":
    unittest.main(verbosity=2)
