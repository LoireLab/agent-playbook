#!/usr/bin/env python3
"""Local checks. Run from a trusted project root containing qa.json."""
import argparse
import base64
import fnmatch
import hashlib
import html
import json
import os
import platform
import re
import signal
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

sys.dont_write_bytecode = True
if __package__:
    from .slot import locked
else:
    from slot import locked

ROOT = Path.cwd()
OUT = ROOT / ".qa"
HERE = Path(__file__).resolve().parent
SCRIPT = Path(__file__).read_bytes()
RUNNER = hashlib.sha256(SCRIPT).hexdigest()
CREATE = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write(path, text):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    tmp.replace(path)


def dump(obj):
    return json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n"


def config(root):
    c = read(root / "qa.json")
    require(isinstance(c, dict) and isinstance(c.get("project"), str) and c["project"].strip(), "Missing project")
    require(not set(c) - {"project", "cases", "quick", "full", "queue"}, "Unknown qa.json setting")
    cases = c.get("cases")
    require(isinstance(cases, dict) and cases, "No cases")
    for name, case in cases.items():
        require(re.fullmatch(r"[a-z][a-z0-9_-]{0,48}", name) and name not in ("full", "quick", "changed"), "Bad case name: " + name)
        require(isinstance(case, dict) and not set(case) - {"cmd", "expect", "paths", "timeout", "artifacts", "title", "needs"}, "Bad case: " + name)
        cmd = case.get("cmd")
        require(isinstance(cmd, list) and cmd and all(isinstance(a, str) and a and "\0" not in a for a in cmd), "Expected argv list: " + name)
        for key in ("title", "expect"):
            require(key not in case or isinstance(case[key], str) and case[key].strip(), "Empty " + key)
        for key in ("paths", "artifacts", "needs"):
            arr = case.get(key, [])
            require(isinstance(arr, list) and all(isinstance(x, str) and x.strip() for x in arr), "Bad " + key)
        for f in case.get("artifacts", []):
            require(re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9._-]{0,100}", f) and f != "output.log", "Use a simple artifact filename")
        timeout = case.get("timeout", 180)
        require(type(timeout) is int and 1 <= timeout <= 86400, "Bad timeout")
    for name in ("quick", "full"):
        items = c.get(name)
        require(isinstance(items, list) and items and all(isinstance(x, str) and x in cases for x in items)
                and len(items) == len(set(items)), "Empty, repeated or unknown case in " + name)
    require(set(c["quick"]) <= set(c["full"]), "full must include every quick check")
    order(c, list(cases))
    q = c.get("queue", {})
    require(isinstance(q, dict) and not set(q) - {"count", "minutes"} and
            all(type(x) is int and x > 0 for x in q.values()), "Invalid queue thresholds")
    return c


def order(c, names):
    result, active = [], set()

    def include(name):
        require(name in c["cases"] and name not in active, "Unknown or cyclic dependency: " + name)
        if name in result:
            return
        active.add(name)
        for dep in c["cases"][name].get("needs", []):
            include(dep)
        active.remove(name)
        result.append(name)

    for name in names:
        include(name)
    return result


def git(*args, root=ROOT, optional=False):
    try:
        p = subprocess.run(["git", *args], cwd=root, capture_output=True, creationflags=CREATE)
    except FileNotFoundError:
        if optional:
            return ""
        raise
    if p.returncode:
        if optional:
            return ""
        raise ValueError(p.stderr.decode("utf8", "replace").strip() or "git " + args[0] + " failed")
    return p.stdout.decode("utf8", "replace").rstrip("\n")


def changed(c, base):
    require(git("rev-parse", "--show-prefix") == "", "Start at the repository root")
    sha = git("rev-parse", "--verify", "--end-of-options", base + "^{commit}")
    files = set((git("diff", "--no-renames", "--name-only", "-z", sha, "--") +
                 git("ls-files", "-oz", "--exclude-standard")).split("\0")) - {""}
    require(files, "No changed files. Select a named check instead.")
    picked = set()
    for path in files:
        hits = {n for n, spec in c["cases"].items()
                if any(fnmatch.fnmatchcase(path, p) for p in spec.get("paths", []))}
        if not hits:
            print("Unmapped file, using full suite:", path)
            return c["full"]
        picked.update(hits)
    return [n for n in c["cases"] if n in picked or n in c["quick"]]


@contextmanager
def exclusive():
    require(OUT.resolve() == OUT, "Redirected .qa directory")
    OUT.mkdir(exist_ok=True)
    if not (OUT / ".gitignore").exists():
        (OUT / ".gitignore").write_text("*\n", encoding="utf8")
    with locked(OUT / "worker.lock"), locked():
        yield


def execute(cmd, cwd, folder, timeout):
    env = dict(os.environ, QA_OUT=str(folder), PB_WORKER_OUT=str(folder), PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1")
    with (folder / "output.log").open("wb") as log:
        process = subprocess.Popen(cmd, cwd=cwd, stdout=log, stderr=subprocess.STDOUT,
                                   stdin=subprocess.DEVNULL, env=env, creationflags=CREATE,
                                   start_new_session=os.name != "nt")
        try:
            return process.wait(timeout=timeout)
        except (subprocess.TimeoutExpired, KeyboardInterrupt):
            if os.name == "nt":
                subprocess.run(["taskkill", "/pid", str(process.pid), "/T", "/F"],
                               capture_output=True, creationflags=CREATE)
            else:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            if process.poll() is None:
                process.kill()
            process.wait()
            raise


def test(root, folder, name, spec, iteration, blocked):
    dest = folder / f"{iteration}-{name}"
    dest.mkdir()
    cmd = list(spec["cmd"])
    if cmd[0] == "{python}":
        cmd[0] = sys.executable
    row = dict(case=name, iteration=iteration, title=spec.get("title", name), status="FAIL",
               log=dest.name + "/output.log", artifacts=[], reason="", exit=None)
    if blocked:
        row.update(status="BLOCKED", seconds=0, reason="Не прошла предпосылка: " + ", ".join(blocked))
        return row
    start = time.monotonic()
    try:
        row["exit"] = execute(cmd, root, dest, spec.get("timeout", 180))
        if row["exit"] != 0:
            row["reason"] = "Код возврата " + str(row["exit"])
        else:
            expected = spec.get("expect")
            if expected and expected not in (dest / "output.log").read_text("utf8", errors="replace"):
                row["reason"] = "Нет маркера " + expected
            else:
                row["status"] = "PASS"
    except subprocess.TimeoutExpired:
        row.update(status="TIMEOUT", reason="Истекло время проверки")
    except OSError as e:
        row.update(status="BLOCKED", reason=str(e))
    row["seconds"] = round(time.monotonic() - start, 4)
    for filename in spec.get("artifacts", []):
        item = dest / filename
        if item.is_symlink() or not item.is_file() or item.resolve().parent != dest or not item.stat().st_size:
            if row["status"] == "PASS":
                row.update(status="FAIL", reason="Нет нового файла " + filename)
        else:
            row["artifacts"].append(dest.name + "/" + filename)
    return row


def report(folder, data):
    write(folder / "run.json", dump(data))
    embed = {}
    types = {".png": "png", ".jpg": "jpeg", ".jpeg": "jpeg", ".webp": "webp"}
    for row in data["results"]:
        for name in [row["log"], *row["artifacts"]]:
            path = folder / name
            if not path.is_file() or path.is_symlink() or path.resolve().parent.parent != folder:
                continue
            suffix = path.suffix.lower()
            if suffix in types and path.stat().st_size <= 2_000_000:
                embed[name] = {"image": "data:image/" + types[suffix] + ";base64," +
                               base64.b64encode(path.read_bytes()).decode()}
            elif suffix in (".log", ".txt", ".csv", ".json", ".md"):
                with path.open("rb") as f:
                    size = path.stat().st_size
                    f.seek(max(0, size - 16000))
                    embed[name] = {"text": ("… последние 16 КБ\n" if size > 16000 else "") +
                                   f.read().decode("utf8", "replace")}
    template = (HERE / "report.html").read_text("utf8")
    payload = dump({"run": data, "files": embed}).replace("<", "\\u003c")
    write(folder / "report.html", template.replace("/*PAYLOAD*/", payload))


def run(root, c, names, repeat=1, mode="run", pinned=None, replay=None):
    require(1 <= repeat <= 10 and names and len(set(names)) == len(names)
            and all(n in c["cases"] for n in names), "Choose distinct known cases, repeat 1..10")
    names = order(c, names)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    folder = OUT / "runs" / stamp
    folder.mkdir(parents=True)
    head = git("rev-parse", "--verify", "HEAD", root=root, optional=True)
    dirty = bool(git("status", "--porcelain", root=root)) if head else None
    require(not pinned or head == pinned and not dirty, "Snapshot changed before checks")
    data = dict(schema=1, project=c["project"], id=stamp, head=head, dirty=dirty, mode=mode,
                platform=platform.system(), python=platform.python_version(), runner=RUNNER,
                cases=names, repeat=repeat, replay=replay, checks={n: c["cases"][n] for n in names},
                results=[], status="RUNNING", reason="")
    write(folder / "run.json", dump(data))
    print(folder / "report.html", flush=True)
    for iteration in range(1, repeat + 1):
        success = set()
        for name in names:
            spec = c["cases"][name]
            blocked = [dep for dep in spec.get("needs", []) if dep not in success]
            row = test(root, folder, name, spec, iteration, blocked)
            if row["status"] == "PASS":
                success.add(name)
            data["results"].append(row)
            print(row["status"], name, row["reason"], flush=True)
            write(folder / "run.json", dump(data))
    passed = all(r["status"] == "PASS" for r in data["results"])
    if pinned and (git("rev-parse", "HEAD", root=root) != pinned or git("status", "--porcelain", root=root)):
        passed = False
        data["reason"] = "Снимок изменился во время проверки"
    data["status"] = "PASS" if passed else "FAIL"
    report(folder, data)
    history()
    return data


def history():
    items = []
    for file in sorted((OUT / "runs").glob("*/run.json"), reverse=True):
        name = file.parent.name
        if not re.fullmatch(r"\d{8}T\d{12}Z", name):
            continue
        try:
            data = read(file)
            label = " · ".join([data["project"], data["mode"], data["status"], data["head"][:12] or "без Git"])
            passed = sum(r["status"] == "PASS" for r in data["results"])
            text = html.escape(f"{name} · {label} · {passed}/{len(data['results'])}")
            if (file.parent / "report.html").exists():
                text = f'<a href="runs/{name}/report.html">{text}</a>'
            items.append("<li>" + text + "</li>")
        except (OSError, ValueError, KeyError, TypeError):
            items.append(f"<li>{name} · Невозможно прочитать run.json</li>")
    write(OUT / "index.html", """<!doctype html><html lang="ru"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>История QA</title>
<style>body{background:#f8f8f3;color:#152f29;font:16px/1.6 system-ui;margin:5%;max-width:1100px}
a{color:#116353}input,li{font:inherit;padding:12px;background:white;border-radius:10px;margin:8px 0;overflow-wrap:anywhere}
input{border:1px solid #bbb}ul{padding:0;list-style:none}</style>
<h1>История QA</h1><p>Время UTC · проект · режим · статус · версия · успешные проверки</p>
<input type="search" aria-label="Фильтр" placeholder="Статус, версия или режим">
<ul>""" + "".join(items) + """</ul><script>
document.querySelector('input').oninput=e=>document.querySelectorAll('li').forEach(li=>{
 li.hidden=!li.textContent.toLowerCase().includes(e.target.value.toLowerCase())})
</script></html>""")


def ancestor(a, b):
    return git("merge-base", a, b) == a


@contextmanager
def snapshot(head):
    require(re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", head), "Bad commit")
    with tempfile.TemporaryDirectory(prefix="qa-test-") as tmp:
        work = Path(tmp) / "checkout"
        git("clone", "--quiet", "--shared", "--no-checkout", "--", str(ROOT), str(work))
        git("checkout", "--quiet", "--detach", head, root=work)
        git("remote", "remove", "origin", root=work)
        require(not (work / ".gitmodules").exists(), "Submodules require a project-specific checkout")
        yield work, config(work)


def queue(action, target=None):
    require(git("rev-parse", "--show-prefix") == "", "Use the Git project root")
    require(not git("ls-files", "--", ".qa"), "Remove .qa from tracking before using the queue")
    path = OUT / "queue.json"
    state = read(path) if path.exists() else {"pending": [], "verified": None, "last": None}
    pending = state["pending"]
    last = state["last"]
    verified = state["verified"]
    tip = pending[-1]["head"] if pending else verified
    if action == "status":
        print(dump(state), end="")
        return 0
    if action == "promote":
        require(target and verified and not pending and last and last["status"] == "PASS"
                and last["head"] == verified, "No current verified batch")
        require(git("branch", "--show-current") == target and not git("status", "--porcelain"),
                "Check out the requested clean local target first")
        receipt = read(OUT / "runs" / last["run"] / "run.json")
        require(receipt["mode"] == "batch" and receipt["status"] == "PASS" and receipt["head"] == verified
                and receipt["runner"] == RUNNER and ancestor(git("rev-parse", "HEAD"), verified),
                "Missing receipt, changed runner or divergent target")
        print(git("merge", "--ff-only", "--no-overwrite-ignore", verified))
        return 0
    if action == "add":
        require(not git("status", "--porcelain"), "Commit all changes in this checkout before queue add")
        head = git("rev-parse", "--verify", "HEAD")
        require(not tip or ancestor(tip, head), "Diverged history. Integrate the last queued revision first.")
        if pending and tip == head and pending[-1]["runner"] == RUNNER:
            print("Already queued", head)
            return 0
        with snapshot(head) as (work, c):
            require(not state.get("project") or state["project"] == c["project"], "Wrong project")
            result = run(work, c, c["quick"], mode="admission", pinned=head)
        if result["status"] != "PASS":
            print("Admission failed. Queue unchanged.")
            return 1
        if pending and tip == head:
            pending.pop()
        state["project"] = c["project"]
        state["thresholds"] = c.get("queue", {})
        pending.append(dict(head=head, added=time.time(), admission=result["id"], runner=RUNNER))
        write(path, dump(state))
        print("Queued", head, "pending:", len(pending))
        return 0
    if not pending:
        print("Queue empty")
        return 0
    require(pending[-1]["runner"] == RUNNER, "Runner changed. Re-admit current tip with queue add.")
    if action == "tick":
        if last and last["head"] == tip and last["status"] != "PASS":
            print("Batch stopped. Review evidence and use queue flush for an explicit retry.")
            return 1
        q = state["thresholds"]
        if len(pending) < q.get("count", 3) and time.time() - pending[0]["added"] < 60 * q.get("minutes", 30):
            print("Waiting for more submissions or age threshold")
            return 0
    state["last"] = dict(head=tip, status="RUNNING")
    write(path, dump(state))
    try:
        with snapshot(tip) as (work, c):
            require(c["project"] == state["project"], "Wrong snapshot project")
            result = run(work, c, c["full"], mode="batch", pinned=tip)
        state["last"].update(status=result["status"], run=result["id"])
    except (Exception, KeyboardInterrupt):
        state["last"]["status"] = "BLOCKED"
        write(path, dump(state))
        raise
    if result["status"] == "PASS":
        state.update(verified=tip, pending=[])
    write(path, dump(state))
    print(result["status"], tip)
    return 0 if result["status"] == "PASS" else 1


def main():
    p = argparse.ArgumentParser(description=__doc__)
    subs = p.add_subparsers(dest="action", required=True)
    subs.add_parser("list", help="Validate and list configured cases")
    r = subs.add_parser("run")
    r.add_argument("cases", nargs="+", help="quick | full | changed | case names")
    r.add_argument("--repeat", type=int, default=1)
    r.add_argument("--base", default="HEAD")
    subs.add_parser("replay").add_argument("report", type=Path)
    q = subs.add_parser("queue").add_subparsers(dest="operation", required=True)
    for cmd in ("add", "status", "tick", "flush"):
        q.add_parser(cmd)
    q.add_parser("promote").add_argument("target", help="Explicitly fast-forward this checked-out local branch")
    q.add_parser("watch").add_argument("--interval", type=int, default=60, help="Seconds between ticks")
    args = p.parse_args()
    if args.action == "queue":
        if args.operation == "watch":
            require(args.interval > 0, "Interval must be positive")
            while True:
                try:
                    with exclusive():
                        if queue("tick"):
                            return 1
                except BlockingIOError:
                    print("Busy, waiting")
                time.sleep(args.interval)
        with exclusive():
            return queue(args.operation, getattr(args, "target", None))
    c = config(ROOT)
    if args.action == "list":
        for name, spec in c["cases"].items():
            print(name, "-", spec.get("title", name), "|", *spec.get("paths", []))
        print("quick:", *c["quick"], "\nfull:", *c["full"])
        return 0
    with exclusive():
        if args.action == "replay":
            old = read(args.report)
            require(old.get("schema") == 1 and old.get("project") == c["project"], "Wrong project or schema")
            names, count = old["cases"], old["repeat"]
            require(isinstance(names, list) and all(isinstance(n, str) and n in c["cases"] for n in names)
                    and type(count) is int, "Invalid case list")
            if old.get("runner") != RUNNER or any(old.get("checks", {}).get(n) != c["cases"][n] for n in names):
                print("WARNING: runner or check definitions changed. Using local qa.json.")
            data = run(ROOT, c, names, count, "replay", replay=old["id"])
        else:
            names = args.cases
            if names in (["quick"], ["full"]):
                names = c[names[0]]
            elif names == ["changed"]:
                names = changed(c, args.base)
            data = run(ROOT, c, names, args.repeat)
        return 0 if data["status"] == "PASS" else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        print("QA:", exc, file=sys.stderr)
        sys.exit(2)
    except KeyboardInterrupt:
        print("Interrupted", file=sys.stderr)
        sys.exit(130)
