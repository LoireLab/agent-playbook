"""Exercise the queue in a disposable local Git repository. No network."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

KIT = Path(__file__).resolve().parents[1]


def exercise(folder):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, PYTHONUTF8="1")

    def command(*argv, code=0):
        p = subprocess.run(argv, cwd=folder, env=env, encoding="utf8", errors="replace",
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if code != p.returncode:
            raise RuntimeError(f"{argv} returned {p.returncode}, expected {code}\n{p.stdout}")
        return p.stdout.strip()

    def git(*args):
        return command("git", *args)

    def qa(*args, code=0):
        answer = command(sys.executable, "qa/qa.py", "queue", *args, code=code)
        print("queue", *args, "→", answer.splitlines()[-1], flush=True)

    def state():
        return json.loads(command(sys.executable, "qa/qa.py", "queue", "status"))

    def commit(msg):
        git("add", "--", "demo", "qa.json", "qa")
        git("commit", "-q", "-m", msg)
        return git("rev-parse", "HEAD")

    for name in ["qa/qa.py", "qa/slot.py", "qa/report.html", "qa.json", "demo/orders.py", "demo/labels.json", "demo/check.py"]:
        (folder / name).parent.mkdir(exist_ok=True)
        shutil.copyfile(KIT / name, folder / name)
    git("init", "-q", "-b", "stable")
    git("config", "user.name", "Demo")
    git("config", "user.email", "demo@example.invalid")
    start = commit("Baseline")
    git("switch", "-q", "-c", "work")
    labels = folder / "demo/labels.json"
    labels.write_text(labels.read_text("utf8").replace("Скачать файл", "Скачать CSV"), encoding="utf8")
    commit("Adopt the approved label")
    qa("add")
    qa("tick")
    assert len(state()["pending"]) == 1 and not state()["verified"]
    qa("flush")
    first = state()["verified"]
    assert first == git("rev-parse", "HEAD") and git("rev-parse", "stable") == start
    orders = folder / "demo/orders.py"
    original = orders.read_text("utf8")
    orders.write_text(original.replace("status is None or status == state", "True"), encoding="utf8")
    commit("Intentional regression")
    qa("add")
    qa("flush", code=1)
    failed = state()
    assert failed["verified"] == first and failed["last"]["status"] == "FAIL"
    qa("tick", code=1)
    assert state() == failed
    qa("promote", "work", code=2)
    orders.write_text(original, encoding="utf8")
    commit("Restore filtering")
    qa("add")
    labels.write_text(labels.read_text("utf8").replace("Очистить", "Сбросить фильтр"), encoding="utf8")
    fixed = commit("Explain reset")
    qa("add")
    assert len(state()["pending"]) == 3
    qa("tick")
    assert state()["verified"] == fixed and not state()["pending"]
    git("switch", "-q", "stable")
    qa("promote", "stable")
    assert git("rev-parse", "HEAD") == fixed
    return folder / ".qa/runs" / failed["last"]["run"], folder / ".qa/runs" / state()["last"]["run"]


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="queue demo ") as tmp:
        exercise(Path(tmp))
        print("OK. The failure was intentional. Only the disposable repository was used.")
