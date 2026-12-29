"""Search selected public text, group logs or maintain the project debt ledger."""
import argparse
import collections
import html
import math
from pathlib import Path
import re
import subprocess
import sys
import json
from .common import CREATE, load, read, dump, output, save, report, locked, stamp, require


def search(a):
    rows = []
    for item in a.files:
        f = Path(item)
        require(f.is_file() and f.suffix.lower() in {".md",".rst",".txt",".py",".cs",".js",".ts",".go",".cpp",".rs",".html"},
                "Select individual text or source files: " + item)
        lines = read(f).splitlines()
        for i in range(0, len(lines), 12):
            chunk = "\n".join(lines[i:i+12]).strip()
            if chunk:
                rows.append({"Источник": f"{item}:{i+1}-{min(i+12,len(lines))}", "Текст": chunk})
    require(rows and a.query.strip(), "No text or query")
    texts = [a.query, *[r["Текст"] for r in rows]]
    mode = "По словам"
    scores = None
    if a.embed:
        try:
            result = subprocess.run([sys.executable, a.embed], input=dump(texts).encode(), capture_output=True,
                                    timeout=60, check=True, creationflags=CREATE)
            vectors = json.loads(result.stdout)
            require(len(vectors) == len(texts) and len(vectors[0]) > 0, "Missing vectors")
            unit = []
            for v in vectors:
                norm = math.hypot(*v)
                require(len(v)==len(vectors[0]) and math.isfinite(norm) and norm>0, "Bad embedding")
                unit.append([x/norm for x in v])
            scores = [round(sum(a*b for a,b in zip(unit[0], v)), 6) for v in unit[1:]]
            mode = "Косинусное сходство"
        except (TypeError, ValueError, IndexError, KeyError, OSError, subprocess.SubprocessError):
            print("Embedding provider unavailable. Using local text search.")
    if scores is None:
        words = set(re.findall(r"\w+", a.query.casefold()))
        scores = [sum(w in text.casefold() for w in words) + 3 * (a.query.casefold() in text.casefold()) for text in texts[1:]]
    for row, score in zip(rows, scores):
        row["Оценка"] = score
    rows = sorted((row for row in rows if row["Оценка"]>0 or mode!="По словам"), key=lambda r:-r["Оценка"])[:a.top]
    for row in rows:
        print(row["Источник"], row["Оценка"])
    report(output("search"), "Поиск по проекту", rows, mode + ". Сверьте строки по оригиналу.", ["Оценка"])


def logs(a):
    require(0 <= a.context <= 100, "Use 0–100 lines of context")
    try:
        pattern = re.compile(a.pattern, re.I)
    except re.error as error:
        raise ValueError(str(error)) from error
    folder = output("logs")
    groups, lines = {}, collections.deque(maxlen=a.context)
    count = 0
    with Path(a.file).open(encoding="utf-8-sig",errors="replace") as f, (folder/"lines.html").open("x",encoding="utf8") as page:
        page.write('<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
                   '<title>Строки журнала</title><style>body{max-width:1100px;margin:4%;background:#f9f8f2;color:#172f2a}'
                   'pre{white-space:pre-wrap;overflow-wrap:anywhere;padding:12px}pre:target{background:#ffdfb5}</style>'
                   '<h1>Строки с совпадениями</h1><a href="report.html">Вернуться к группам</a>')
        for number, line in enumerate(f, 1):
            if pattern.search(line):
                page.write(f'<pre id="L{number}">{number} · {html.escape(line.rstrip())}</pre>\n')
                key = re.sub(r"\b(?:0x[0-9a-f]+|\d+)\b", "#", line.strip(), flags=re.I)
                group = groups.setdefault(key, {"Первая строка":number, "Последняя":number,"Число":0,
                    "Пример":"".join(lines)+line.rstrip()})
                group["Число"] += 1
                group["Последняя"] = number
                count += 1
            lines.append(line)
    print("Matched lines:", count, "Groups:",len(groups))
    report(folder, "Группы сообщений", sorted(groups.values(),key=lambda r:-r["Число"]),
           f"Строк с совпадениями: {count}. Нажмите на номер строки, чтобы открыть совпадение в lines.html. Числа объединены для поиска повторов. Сверьте причины отдельно.", ["Число"])


def ledger(a):
    path = Path(a.file)
    folder = output("debt")
    with locked(Path(".qa") / "debt.lock"):
        records = load(path) if path.exists() else []
        if a.op == "add":
            require(a.limit.strip() and a.trigger.strip(), "State the limit and review trigger")
            records.append({"id": stamp(),"Решение":a.decision,"Предел":a.limit,"Вернуться":a.trigger,
                            "Владелец":a.owner,"Статус":"open"})
        if a.op == "close":
            match = [r for r in records if r["id"] == a.id and r["Статус"] == "open"]
            require(len(match)==1 and a.reason.strip(),"No open item or reason")
            match[0].update({"Статус":"closed","Основание":a.reason})
        if a.op != "list":
            save(path, records)
        report(folder, "Технический долг", records)


def main(args):
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="command", required=True)
    s=sub.add_parser("find")
    s.add_argument("query")
    s.add_argument("files",nargs="+")
    s.add_argument("--embed", help="Trusted local Python JSON vector provider")
    s.add_argument("--top",type=int,default=8)
    g=sub.add_parser("logs")
    g.add_argument("file")
    g.add_argument("--pattern",default="error|fail|warn|exception|ошиб|сбой|отказ")
    g.add_argument("--context",type=int,default=1)
    d=sub.add_parser("debt")
    d.add_argument("--file",default="agent-debt.json")
    actions=d.add_subparsers(dest="op",required=True)
    new=actions.add_parser("add")
    new.add_argument("decision")
    for field in ("owner","limit","trigger"):
        new.add_argument("--"+field,required=True)
    end=actions.add_parser("close")
    end.add_argument("id")
    end.add_argument("reason")
    actions.add_parser("list")
    a=p.parse_args(args)
    if a.command=="find":
        require(a.top>0,"--top must be positive")
        return search(a)
    if a.command=="logs":
        return logs(a)
    return ledger(a)
