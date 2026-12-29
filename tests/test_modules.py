"""Synthetic checks for optional tools. Does not start a model, browser or renderer."""
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
sys.dont_write_bytecode = True
from examples.fixture import triangle
from modules import ai, automation, common, inspect, rig, sound, efficiency, performance, workspace
from playbook import main


class Modules(unittest.TestCase):
    def setUp(self):
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        self.base = Path(stack.enter_context(tempfile.TemporaryDirectory())).resolve()
        stack.enter_context(contextlib.chdir(self.base))
        stack.enter_context(patch.object(common,"OUT",self.base/".qa"))
        key = "PLAYBOOK_LOCK_DIR"
        if key in os.environ:
            stack.callback(os.environ.__setitem__,key,os.environ[key])
        else:
            stack.callback(os.environ.pop,key,None)
        os.environ[key] = str(self.base/"slots")
        stack.enter_context(contextlib.redirect_stdout(io.StringIO()))

    def test_motion(self):
        data = common.load(ROOT/"examples/rig.json")
        self.assertEqual([r["frame"] for r in rig.inspect(data,.05) if r["status"]=="SLIDE"],[2])
        data["weights"][0] = {"ghost":1}
        self.assertEqual(rig.inspect(data)[0]["status"],"WEIGHTS")
        data["parents"]["root"] = "tip"
        self.assertRaises(ValueError,rig.inspect,data)

    def test_glb(self):
        path = self.base/"shape.glb"
        path.write_bytes(triangle())
        rows = []
        inspect.glb(path,rows)
        self.assertEqual(rows[0]["triangles"],1)
        path.write_bytes(triangle()[:-1])
        self.assertRaises(ValueError,inspect.glb,path,[])

    def test_contract(self):
        rules = common.load(ROOT/"examples/rules.json")
        data = common.load(ROOT/"examples/settings.json")
        self.assertTrue(all(r["status"]=="OK" for r in inspect.validate(data,rules)))
        data["active"]="unknown"
        data["end"]=0
        self.assertEqual([x["status"] for x in inspect.validate(data,rules) if x["status"]!="OK"],["reference","ORDER"])

    def test_search(self):
        fixture = str(ROOT/"examples/search.md")
        main(["ai","miss","Выгрузка",fixture,"5","5"])
        main(["ai","eval",fixture])
        self.assertEqual(common.load(next(self.base.rglob("results.json")))["rows"][0]["rank"],1)
        def mock(a,path,body):
            if path.endswith("rerank"):
                return {"results":[{"index":i,"relevance_score":i} for i in range(len(body["documents"]))]}
            return {"data":[{"index":i,"embedding":[1,0]} for i in range(len(body["input"]))]}
        with patch.object(ai,"post",side_effect=mock) as post:
            args = ["ai","route","query","--map",fixture,"--model","mock","--reranker","rank","--force"]
            main(args)
            main(args)
            self.assertEqual(post.call_count,3)
        self.assertRaises(ValueError,ai.post,type("Options",(),{"server":"file:invalid"}),"/",{})

    def test_budget_and_shortcuts(self):
        path = str(ROOT/"examples/budget.json")
        self.assertEqual(performance.main(["budget",path,"--metric","frame_ms","--max","13"]),1)
        self.assertEqual(performance.main(["budget",path,"--metric","frame_ms","--max","14"]),0)
        for _ in range(2):
            efficiency.main(["audit",str(ROOT/"examples/limit.py"),"--sync"])
        self.assertEqual(len(common.load("agent-debt.json")),1)

    def test_events_and_guidance(self):
        with patch.object(sound,"measure",return_value={"channels":1}):
            sound.main(["test.wav","--cues",str(ROOT/"examples/cues.json")])
        rows = common.load(next(self.base.rglob("events/results.json")))["rows"]
        self.assertEqual([r["status"] for r in rows],["heard","missing","quiet"])
        row = automation.guidance([ROOT/"demo/before.json"]*2)[-1]
        self.assertEqual(row["consecutive"],2)

    def test_risk(self):
        subprocess.run(["git","init","-q"],check=True)
        common.save("note.txt","schema\n")
        subprocess.run(["git","add","note.txt"],check=True)
        common.save("qa.json",dict(quick=["a"],full=["a","b"],cases={"a":{"paths":["*.txt"]},"b":{}}))
        rows,cases = automation.risk(rules=common.load(ROOT/"examples/risk.json"))
        self.assertEqual(cases,["a","b"])
        self.assertIn("совместимость",rows[0]["risks"])

    def test_browser_not_installed(self):
        with patch.dict(sys.modules,{"playwright.sync_api":None}), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(["automation","ui","sample.html",str(ROOT/"examples/ui-qa.json")]),2)
        result = common.load(next(self.base.rglob("results.json")))
        self.assertEqual(result["rows"][0]["status"],"BLOCKED")

    def test_nested_qa_slot_and_artifacts(self):
        cli = [sys.executable,str(ROOT/"playbook.py")]
        checks = {
            "guard":dict(cmd=cli+["automation","build","--cmd",sys.executable,"-c","import sys; print('READY'); print('NOTE',file=sys.stderr)"],expect="READY"),
            "find":dict(cmd=cli+["ai","find","Выгрузка",str(ROOT/"examples/search.md")],
                        artifacts=["results.json","report.html"])
        }
        common.save("qa.json",dict(project="nested",quick=list(checks),full=list(checks),cases=checks))
        subprocess.run(cli+["qa","run","full"],check=True,capture_output=True,timeout=25)
        run = common.load(next(self.base.glob(".qa/runs/*/run.json")))
        self.assertEqual([row["status"] for row in run["results"]],["PASS","PASS"])
        self.assertIn("NOTE",common.read(next(self.base.glob(".qa/runs/*/1-guard/output.log"))))
        with common.locked():
            other = subprocess.run(checks["guard"]["cmd"],capture_output=True,timeout=10)
            self.assertNotEqual(other.returncode,0)
            self.assertNotIn(b"READY",other.stdout)

    def test_sync_guard(self):
        dest = self.base/"project"
        dest.mkdir()
        args = ["sync",str(dest),"--modules","rig","--mirror","claude","cursor"]
        self.assertEqual(workspace.main(args),1)
        self.assertFalse(list(dest.iterdir()))
        self.assertEqual(workspace.main(args+["--apply"]),0)
        self.assertEqual(workspace.main(args),0)
        file = dest/".cursor/skills/contact-drift/SKILL.md"
        file.write_text("local",encoding="utf8")
        self.assertEqual(workspace.main(args+["--apply"]),2)
        self.assertEqual(file.read_text(),"local")


if __name__=="__main__":
    unittest.main()
