from contextlib import nullcontext
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from qa.slot import locked

BASE = Path(__file__).resolve().parents[1]
OUT = Path.cwd() / ".qa"
CREATE = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def stamp():
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")


def read(path):
    return Path(path).read_text("utf-8-sig")


def load(path):
    return json.loads(read(path))


def dump(data):
    return json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)


def save(path, data, *, new=False):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = data if isinstance(data, str) else dump(data) + "\n"
    if new:
        with path.open("x", encoding="utf8", newline="\n") as f:
            f.write(raw)
    else:
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(raw, encoding="utf8", newline="\n")
        tmp.replace(path)
    return path


def output(name):
    require(OUT.resolve() == OUT, "Redirected .qa")
    OUT.mkdir(exist_ok=True)
    if not (OUT / ".gitignore").exists():
        save(OUT / ".gitignore", "*\n", new=True)
    directory = OUT / "tools" / (stamp() + "-" + name)
    require(directory.resolve() == directory, "Redirected output")
    directory.mkdir(parents=True)
    return directory


def worker_folder():
    # Only leaf tools can share a slot with the QA or matrix worker that invoked them.
    value = os.environ.get("PB_WORKER_OUT")
    if not value or value not in (os.environ.get("QA_OUT"), os.environ.get("PB_OUT")):
        return None
    folder = Path(value)
    require(folder.resolve() == folder and folder.is_dir(), "Invalid worker output")
    return folder


def worker_slot():
    return nullcontext() if worker_folder() else locked()


def worker_output(name):
    return worker_folder() or output(name)


def argv(cmd):
    require(isinstance(cmd, list) and cmd and all(isinstance(x, str) for x in cmd), "Use an argument array")
    return [sys.executable if cmd[0] == "{python}" else cmd[0], *cmd[1:]]


def git(*args, cwd=None):
    p = subprocess.run(["git", *args], cwd=cwd, text=True, encoding="utf8", errors="replace",
                       capture_output=True, creationflags=CREATE)
    require(p.returncode == 0, p.stderr or "Git failed")
    return p.stdout.strip()


def report(folder, title, rows, summary="", plots=None):
    data = dict(title=title, rows=rows, summary=summary, plots=plots or [])
    save(folder / "results.json", data)
    page = read(BASE / "modules" / "table.html").replace("/*DATA*/", dump(data).replace("<", "\\u003c"))
    print(save(folder / "report.html", page))
