"""Measure a code change, record explicit shortcuts and produce a short handoff."""
import argparse
import ast
import hashlib
import re
import math
from pathlib import Path
from .common import read, load, report, save, output, locked, require


def complexity(path):
    text = read(path)
    lines = text.splitlines()
    values = dict(lines=len(lines),nonblank=sum(bool(s.strip()) for s in lines),
                  characters=len(text),max_line=max(map(len,lines),default=0))
    if Path(path).suffix==".py":
        nodes = list(ast.walk(ast.parse(text)))
        values.update(branches=sum(isinstance(n,(ast.If,ast.IfExp,ast.For,ast.While,ast.ExceptHandler,ast.match_case,ast.comprehension)) for n in nodes),
                      functions=sum(isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) for n in nodes))
    return values


def main(args):
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="op",required=True)
    s = sub.add_parser("audit")
    s.add_argument("files",nargs="+")
    s.add_argument("--sync",action="store_true")
    s.add_argument("--ledger",type=Path,default=Path("agent-debt.json"))
    g = sub.add_parser("gain")
    g.add_argument("before")
    g.add_argument("after")
    g.add_argument("--metric",nargs=3,action="append",metavar=("UNIT","OLD","NEW"))
    g.add_argument("--proof",required=True)
    b = sub.add_parser("brief")
    b.add_argument("record")
    b.add_argument("--mode",choices=["short","full"],default="short")
    a = p.parse_args(args)
    rows = []
    if a.op=="brief":
        obj = load(a.record)
        fields = ["result","evidence","checks","uncertainty","risk"]
        if a.mode=="full":
            fields.extend(["reason","alternatives","next"])
        for key in fields:
            require(isinstance(obj.get(key),str) and obj[key].strip(),"Заполните поле "+key)
            print("- "+obj[key].strip())
        return
    if a.op=="gain":
        old, new = complexity(a.before),complexity(a.after)
        values = [(k,v,new[k]) for k,v in old.items() if k in new]
        values.extend((k,float(x),float(y)) for k,x,y in a.metric or [])
        for k,x,y in values:
            require(math.isfinite(x) and math.isfinite(y),"Нужны конечные значения")
            rows.append(dict(metric=k,before=x,after=y,delta=y-x,percent=100*(y-x)/abs(x) if x else None))
        summary = a.proof
    else:
        pending = {}
        for f in a.files:
            rows.append(dict(file=f,**complexity(f)))
            for i,line in enumerate(read(f).splitlines(),1):
                m = re.search(r"(?:#|//|--)\s*(?:shortcut|ponytail):\s*(.*)",line,re.I)
                if not m:
                    continue
                parts = [x.strip() for x in m[1].split("|")]
                complete = len(parts)==4 and all(parts)
                rows.append(dict(file=f,line=i,marker=m[1],complete=bool(complete)))
                if complete:
                    ident = "code-"+hashlib.sha256((Path(f).as_posix()+"\n"+m[1]).encode()).hexdigest()[:20]
                    pending[ident] = {"id":ident,"Решение":parts[0],"Предел":parts[1],"Вернуться":parts[2],
                                      "Владелец":parts[3],"Статус":"open","source":f,"line":i}
        summary = f"Полных маркеров {len(pending)}. Закрытие долга требует проверки."
        if a.sync:
            require(a.ledger.absolute()==a.ledger.resolve() and a.ledger.resolve().is_relative_to(Path.cwd()),
                    "Используйте локальный реестр без перенаправлений")
            with locked(Path(".qa")/"debt.lock"):
                ledger = load(a.ledger) if a.ledger.exists() else []
                require(isinstance(ledger,list),"Проверьте реестр")
                for r in ledger:
                    pending.pop(r["id"],None)
                require(a.ledger.resolve()!=Path.cwd() and a.ledger.suffix==".json","Укажите JSON реестра")
                if pending:
                    save(a.ledger,ledger+list(pending.values()))
            summary += f" Добавлено {len(pending)}."
    report(output("efficiency"),"Стоимость изменения",rows,summary)
