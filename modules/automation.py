"""Opt-in session and build guards, diff advice, failure guidance and offline UI tests."""
import argparse
import fnmatch
from pathlib import Path
import re
import subprocess as sp
import sys
from .common import BASE, git, load, output, require, report, worker_slot, argv, CREATE, worker_output


def risk(base=None, rules=None):
    require(not git("rev-parse","--show-prefix"),"Запустите из корня")
    refs = [git("rev-parse","--verify","--end-of-options",base+"^{commit}")] if base else ["--cached"]
    cmd = ["diff","--no-ext-diff","--no-textconv","--no-renames",*refs]
    def names(*opts):
        raw = sp.check_output(["git",*opts],creationflags=CREATE)
        return set(raw.decode("utf8").split("\0"))-{""}
    paths = names(*cmd,"--name-only","-z","--")
    new = set()
    if base:
        new = names("ls-files","-oz","--exclude-standard")
    cfg = load("qa.json") if Path("qa.json").exists() else {}
    cases = cfg.get("cases",{})
    checks, rows = set(cfg.get("quick",[])),[]
    for name in sorted(paths|new):
        diff = git(*cmd,"-U0","--",":(literal)"+name) if name in paths else ""
        edits = "\n".join(x[1:] for x in diff.splitlines() if x.startswith(("+","-")) and not x.startswith(("+++","---")))
        hits = {k for k,c in cases.items() if any(fnmatch.fnmatchcase(name,p) for p in c.get("paths",[]))}
        checks.update(hits)
        flags = []
        for entry in rules:
            try:
                rule = re.compile(entry.get("pattern",""),re.I)
            except re.error as exc:
                raise ValueError("Проверьте правила риска") from exc
            if fnmatch.fnmatchcase(name,entry.get("path","*")) and rule.search(name+"\n"+edits):
                flags.append(entry["reason"])
                checks.update(entry.get("cases",[]))
        if flags or not hits or name in new or "Binary files" in diff:
            checks.update(cfg.get("full",[]))
            flags.extend(["NEW"] if name in new else [])
        rows.append(dict(path=name,risks=", ".join(flags) or ("unmapped" if not hits else "mapped"),
                         lines=len(edits.splitlines()),cases=", ".join(sorted(hits))))
    require(checks<=cases.keys(),"Неизвестная проверка в правилах или qa.json")
    return rows,sorted(checks) if rows else []


def guidance(runs):
    history, rows = {},[]
    for path in runs:
        data = load(path)
        for row in data["results"]:
            status = row["status"]
            key = (data.get("project"),row["case"])
            count = 0 if status=="PASS" else history.get(key,0)+1
            history[key] = count
            if not count:
                continue
            hint = {"BLOCKED":"Проверьте зависимости и предыдущие шаги.",
                    "TIMEOUT":"Отделите очередь и нагрузку от времени самого сценария.",
                    "FAIL":"Сверьте ожидание с первым расхождением и повторите на базе."}
            rows.append(dict(case=row["case"],status=status,run=data.get("id"),consecutive=count,
                             next="Сравните причины повторов перед новой правкой." if count>=2 else
                             hint.get(status,"Проверьте исходный журнал.")))
    return rows


def browser(page_file, plan, out, channel=None):
    try:
        from playwright.sync_api import sync_playwright, Error
    except ImportError:
        return [dict(step=0,status="BLOCKED",error="Установите Playwright в текущую среду Python")]
    rows = []
    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(headless=True,channel=channel)
        except Error as exc:
            return [dict(step=0,status="BLOCKED",error=str(exc).splitlines()[0],
                         next="Проверьте выбранный браузер. Для Chromium выполните python -m playwright install chromium")]
        errors = []
        try:
            context = browser.new_context(offline=True,accept_downloads=True)
            page = context.new_page()
            page.on("pageerror",lambda err:errors.append(str(err)))
            page.set_default_timeout(6000)
            page.goto(page_file.resolve(strict=True).as_uri())
            for i,step in enumerate(plan):
                action,selector,*args = step
                el = page.locator(selector).first
                if action=="click":
                    el.click()
                elif action=="fill":
                    el.fill(args[0])
                elif action=="select":
                    el.select_option(args[0])
                elif action=="visible":
                    el.wait_for(state="visible")
                elif action=="contains":
                    require(args[0] in el.inner_text(),"Нет ожидаемого текста")
                elif action=="download":
                    with page.expect_download() as waiting:
                        el.click()
                    dest = out/f"export-{i}.json"
                    waiting.value.save_as(dest)
                    obj = load(dest)
                    require(obj and all(k in obj for k in args),"Пустой JSON или нет ожидаемого ключа")
                else:
                    raise ValueError("Неизвестный шаг "+action)
                rows.append(dict(step=i,action=action,selector=selector,status="OK"))
        except (Error,ValueError,OSError) as e:
            errors.append(str(e))
        finally:
            browser.close()
        rows.extend(dict(step=len(rows),status="FAIL",error=e) for e in errors)
    return rows


def main(args):
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="op",required=True)
    s = sub.add_parser("risk")
    group = s.add_mutually_exclusive_group()
    group.add_argument("--base")
    group.add_argument("--staged",action="store_true")
    s.add_argument("--rules",type=Path,default=BASE/"examples/risk.json")
    s.add_argument("--run",action="store_true")
    h = sub.add_parser("session")
    h.add_argument("--branch")
    h.add_argument("--read",type=Path)
    h.add_argument("--max-bytes",type=int,default=48000)
    b = sub.add_parser("build")
    b.add_argument("--busy-file",type=Path)
    b.add_argument("--cmd",nargs=argparse.REMAINDER,required=True)
    g = sub.add_parser("guide")
    g.add_argument("runs",nargs="+")
    u = sub.add_parser("ui")
    u.add_argument("page",type=Path)
    u.add_argument("plan")
    u.add_argument("--channel",choices=("chrome","msedge"),help="Использовать установленный браузер")
    a = p.parse_args(args)
    if a.op=="build":
        with worker_slot():
            if a.busy_file and a.busy_file.exists():
                print("Ресурс занят. Проверьте владельца маркера.")
                return 2
            return sp.call(argv(a.cmd),stdout=sys.stdout,stderr=sys.stderr,creationflags=CREATE)
    if a.op=="session":
        info = git("status","--branch","--porcelain=v2","--untracked-files=no")
        print("\n".join(x for x in info.splitlines() if x.startswith("# branch.")))
        warnings = []
        if a.branch and git("branch","--show-current")!=a.branch:
            warnings.append("Проверьте рабочую ветку")
        if re.search(r"^# branch\.ab \+\d+ -[1-9]",info,re.M):
            warnings.append("Есть отставание по локальным данным")
        if a.read and a.read.stat().st_size>a.max_bytes:
            warnings.append("Сначала найдите нужный раздел и прочитайте ограниченный диапазон")
        for warning in warnings:
            print(warning)
        return int(bool(warnings))
    folder = worker_output(a.op) if a.op=="ui" else output(a.op)
    if a.op=="risk":
        rows, checks = risk(a.base,load(a.rules))
        summary = "Рекомендованы проверки " + (", ".join(checks) or "—")
        print(summary)
        report(folder,"Риск изменений",rows,summary)
        if a.run:
            require(checks and (BASE/"qa/qa.py").exists(),"Нужны выбранные проверки и модуль QA")
            return sp.call([sys.executable,str(BASE/"playbook.py"),"qa","run",*checks],
                           stdout=sys.stdout,stderr=sys.stderr,creationflags=CREATE)
    if a.op=="guide":
        report(folder,"Дальнейшие проверки",guidance(a.runs),"Порядок от старого запуска к новому. Сравните версии и условия.")
    if a.op=="ui":
        with worker_slot():
            rows = browser(a.page,load(a.plan),folder,a.channel)
        report(folder,"Проверка страницы",rows)
        if any(r["status"]=="BLOCKED" for r in rows):
            print(rows[0]["error"],file=sys.stderr)
            return 2
        return int(not rows or any(r["status"]!="OK" for r in rows))
