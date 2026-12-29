"""Collect QA and actual agent usage for local projects."""
import argparse
from pathlib import Path
import math
from .common import git, output, save, stamp, load, require, report


def project_roots(paths):
    found=set()
    for value in paths:
        root=Path(value).resolve()
        require(root.is_dir(),"Unknown folder " + value)
        for path in [root,*root.iterdir()]:
            if path.is_dir() and not path.is_symlink() and ((path/".qa").is_dir() or (path/"qa.json").is_file() or (path/".agent-playbook/installed.json").is_file()):
                found.add(path)
    return sorted(found)


def project(path):
    folder=path/".qa"
    runs=sorted((folder/"runs").glob("*/run.json"))
    jobs=[load(r) for r in runs]
    current=jobs[-1] if jobs else {}
    row={"Проект":path.name,"Запуски":len(runs),"Итог":current.get("status","—"),
         "Режим":current.get("mode"),"Версия":current.get("head","")[:12],
         "Сбои":sum(j["status"]=="FAIL" for j in jobs),
         "Команды, с":round(sum(r["seconds"] for j in jobs for r in j["results"]),3)}
    if (folder/"queue.json").is_file():
        q=load(folder/"queue.json")
        row.update({"Заявки":len(q["pending"]),"Проверено":(q["verified"] or "")[:12]})
    if (path/".git").exists():
        directory=(path / git("rev-parse","--git-common-dir",cwd=path)).resolve()/"playbook-tasks"
        tasks=[load(f) for f in directory.glob("*/task.json")]
        row["Задачи"]=", ".join(t["name"]+" · "+t["status"] for t in tasks)
    usage=[load(f) for f in (folder/"usage").glob("*.json")]
    row["Записи работы"]=len(usage)
    row["Принято"]=sum(r.get("outcome")=="accepted" for r in usage)
    for key,title in zip(["minutes","tokens","usd","iterations","reworks"],["Работа, мин","Токены","USD","Итерации","Переделки"]):
        vals=[r[key] for r in usage if key in r]
        row[title]=round(sum(vals),5) if vals else None
        if vals and len(vals)!=len(usage):
            row["Неполные данные"]=row.get("Неполные данные","")+title+" "
    return row


def main(args):
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="op",required=True)
    add=sub.add_parser("record")
    add.add_argument("task")
    for k,kind in (("minutes",float),("tokens",int),("usd",float),("iterations",int),("reworks",int)):
        add.add_argument("--"+k,type=kind)
    add.add_argument("--outcome",choices=["accepted","rejected","pending"],default="pending")
    show=sub.add_parser("show")
    show.add_argument("roots",nargs="*",default=["."])
    a=p.parse_args(args)
    if a.op=="record":
        vals={k:v for k,v in vars(a).items() if k not in ("task","op","outcome") and v is not None}
        require(vals and all(math.isfinite(v) and v>=0 for v in vals.values()),"Provide measured non-negative values")
        folder=output("usage").parents[1]/"usage"
        print(save(folder/(stamp()+".json"),dict(task=a.task,outcome=a.outcome,**vals),new=True))
        return
    roots=project_roots(a.roots)
    require(roots,"No projects found. Pass a project or its parent folder.")
    rows=[]
    for path in roots:
        try:
            rows.append(project(path))
        except (OSError, ValueError, KeyError, TypeError) as exc:
            rows.append({"Проект":path.name,"Итог":"ERROR","Причина":str(exc)})
    report(output("dashboard"),"Проекты и проверки",rows,
           "Обнаружено проектов: "+str(len(rows))+". Команды и ручной учёт времени разделены. Прочерк означает отсутствие данных.",
           ["Запуски","Сбои","Команды, с","Работа, мин","Токены","USD","Итерации","Переделки"])
