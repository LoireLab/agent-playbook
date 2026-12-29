"""Investigate recorded QA runs. Use only trusted commits and checks."""
import argparse
from pathlib import Path
import random
import re
import tempfile
import zipfile
from qa import qa
from .common import load, output, report, git, require, OUT, read


def signature(r):
    return {k: r.get(k) for k in ["case","status","reason","exit"]}


def known(a):
    data = load(a.run)
    records = load(a.registry)
    require(data["project"] == records["project"], "Other project")
    rows = []
    for item in data["results"]:
        if item["status"] == "PASS":
            continue
        matches = [r for r in records["failures"] if r["signature"] == signature(item)]
        row = {"Сценарий":item["case"], "Итог":item["status"], "Причина":item["reason"]}
        row["Регистрация"] = matches[0]["ticket"] if matches else "NEW"
        rows.append(row)
    for item in records["failures"]:
        name=item["signature"]["case"]
        results=[r for r in data["results"] if r["case"]==name]
        if not any(signature(r)==item["signature"] for r in results):
            rows.append({"Сценарий":name,"Итог":"Проверить исправление" if results and all(r["status"]=="PASS" for r in results)
                         else "Другая ошибка или нет данных","Регистрация":item["ticket"]})
    report(output("known"),"Известные сбои",rows,"Совпадение подписи требует сверки причины. Статус исходного теста сохранён.")
    return int(data["status"]!="PASS")


def exact(revision):
    return git("rev-parse","--verify","--end-of-options",revision+"^{commit}")


def check_revision(head, cases, expected=None, count=1):
    with qa.snapshot(head) as (work,c):
        names=c["full"] if not cases else cases
        if expected:
            require(c["project"]==expected["project"] and all(c["cases"].get(n)==expected["checks"].get(n) for n in names),
                    "Recorded case or project changed")
        return qa.run(work,c,names,repeat=count,pinned=head,mode="snapshot")


def bisect(a):
    good,bad=exact(a.good),exact(a.bad)
    require(git("merge-base",good,bad)==good and good!=bad,"Use distinct successive endpoints")
    steps=[]
    reference=None
    def probe(head):
        nonlocal reference
        data=check_revision(head,[a.case],reference)
        reference=reference or data
        row=data["results"][-1]
        require(data["checks"]==reference["checks"] and row["case"]==a.case and row["status"] in ("PASS","FAIL")
                and all(r["status"]=="PASS" for r in data["results"][:-1])
                and (row["status"]=="FAIL" or data["status"]=="PASS"),"Changed checks, snapshot or blocked probe")
        failed=row["status"]=="FAIL"
        if failed:
            require(a.marker in read(OUT/"runs"/data["id"]/row["log"]), "Unrelated failure, investigate manually")
        steps.append({"Коммит":head,"Статус":row["status"],"Прогон":data["id"]})
        return failed
    require(not probe(good) and probe(bad),"Endpoints did not reproduce")
    with tempfile.TemporaryDirectory(prefix="qa-bisect-") as tmp:
        git("clone","--shared","--quiet","--no-checkout","--",str(Path.cwd()),tmp)
        git("bisect","start","--no-checkout",bad,good,cwd=tmp)
        seen={good,bad}
        while True:
            bad_tip=git("rev-parse","refs/bisect/bad",cwd=tmp)
            # The first bad commit is proven only when no undecided ancestor remains.
            good_refs=git("for-each-ref","--format=%(objectname)","refs/bisect/good-*",cwd=tmp).splitlines()
            require(good_refs,"Missing good endpoint")
            if git("rev-list","--count",bad_tip,"--not",*good_refs,cwd=tmp)=="1":
                break
            head=git("rev-parse","BISECT_HEAD",cwd=tmp)
            require(head not in seen, "Ambiguous history")
            seen.add(head)
            git("bisect","bad" if probe(head) else "good",head,cwd=tmp)
    print("First bad:",bad_tip)
    report(output("bisect"),"Поиск регрессии",steps,"Первый плохой коммит: "+bad_tip)


def archive(a):
    require(a.keep>=1,"Keep at least the latest run")
    root=OUT/"runs"
    require(root.resolve()==root,"Redirected runs directory")
    queue=read(OUT/"queue.json") if (OUT/"queue.json").exists() else ""
    runs=sorted((d for d in root.glob("*") if re.fullmatch(r"\d{8}T\d{12}Z",d.name)),reverse=True)
    for folder in runs[a.keep:]:
        require(folder.is_dir() and folder.resolve()==folder,"Unsafe path")
        data=load(folder/"run.json")
        if data["id"]!=folder.name or data["status"] not in ("FAIL","PASS") or folder.name in queue:
            continue
        files=list(folder.rglob("*"))
        require(all(x.resolve()==x and not x.is_symlink() and (x.is_dir() or x.is_file()) for x in files),
                "Archive would contain a redirected path")
        print("Archive",folder.name)
        if not a.apply:
            continue
        target=OUT/"archives"/(folder.name+".zip")
        require(target.resolve()==target, "Unsafe archive path")
        target.parent.mkdir(exist_ok=True)
        if not target.exists():
            with zipfile.ZipFile(target,"x",compression=zipfile.ZIP_DEFLATED) as z:
                for f in files:
                    z.write(f,f.relative_to(root).as_posix())
        with zipfile.ZipFile(target) as z:
            require(not z.testzip() and all(z.read(f.relative_to(root).as_posix())==f.read_bytes()
                                           for f in files if f.is_file()),"Archive differs")
        if a.prune:
            require(set(folder.rglob("*"))==set(files),"Directory changed")
            for f in sorted(files,key=lambda x:len(x.parts),reverse=True):
                if f.is_file():
                    f.unlink()
                else:
                    f.rmdir()
            folder.rmdir()
    if a.apply:
        qa.history()


def main(args):
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="op", required=True)
    k=sub.add_parser("known")
    k.add_argument("run")
    k.add_argument("registry")
    r=sub.add_parser("reproduce")
    r.add_argument("run")
    b=sub.add_parser("bisect")
    for f in ("case","good","bad","marker"):
        b.add_argument(f)
    t=sub.add_parser("stability")
    t.add_argument("--rounds",type=int,default=3)
    t.add_argument("--seed",type=int,default=1)
    d=sub.add_parser("archive")
    d.add_argument("--keep",type=int,default=20)
    d.add_argument("--apply",action="store_true")
    d.add_argument("--prune",action="store_true")
    a=p.parse_args(args)
    if a.op=="known":
        return known(a)
    with qa.exclusive():
        if a.op=="archive":
            return archive(a)
        if a.op=="bisect":
            require(a.marker.strip(),"Give a distinctive failure marker")
            return bisect(a)
        if a.op=="reproduce":
            data=load(a.run)
            require(data.get("dirty") is False and data.get("runner")==qa.RUNNER and data.get("head")
                    and data.get("status") in ("PASS","FAIL"),"Need a finished clean Git run and same runner")
            require(data["platform"]==qa.platform.system() and data["python"]==qa.platform.python_version(),
                    "Different OS or Python version")
            record=check_revision(data["head"],data["cases"],data,data["repeat"])
            require(record["checks"]==data["checks"],"Check definitions differ")
            return int(record["status"]!="PASS")
        require(2<=a.rounds<=20,"Use 2–20 rounds")
        c=qa.config(Path.cwd())
        runs=[]
        rng=random.Random(a.seed)
        names=c["full"][:]
        for i in range(a.rounds):
            if i==1:
                names.reverse()
            elif i:
                rng.shuffle(names)
            runs.append(qa.run(Path.cwd(),c,names,mode="stability"))
        rows=[]
        for case in runs[0]["cases"]:
            states=[next(r["status"] for r in run["results"] if r["case"]==case) for run in runs]
            rows.append({"Сценарий":case,"Менялся итог":len(set(states))>1,"Статусы":states,
                         "Место в запуске":[run["cases"].index(case)+1 for run in runs]})
        report(output("stability"),"Устойчивость проверок",rows,"Порядок меняется с учётом зависимостей. Seed "+str(a.seed))
        return int(any(r["status"]!="PASS" for r in runs))
