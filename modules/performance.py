"""Isolated experiment inputs, concurrent test clients, timing and resource sampling."""
import argparse
import concurrent.futures
import itertools
import json
import math
import os
from pathlib import Path
import signal
import statistics
import subprocess
import sys
import time
import threading
from .common import CREATE, argv, dump, load, locked, output, read, report, require, save

try:
    import psutil
except ImportError:
    psutil = None


def stop(p):
    if os.name == "nt":
        subprocess.run(["taskkill","/PID",str(p.pid),"/T","/F"],capture_output=True,creationflags=CREATE)
    else:
        try:
            os.killpg(p.pid,signal.SIGKILL)
        except ProcessLookupError:
            pass
    if p.poll() is None:
        p.kill()
    p.wait()


def client(c, base, case, role, iteration, index, cancel):
    directory = base / f"client-{index}"
    directory.mkdir()
    profile = directory/"profile"
    profile.mkdir()
    context = {"params":case, "role":role, "iteration":iteration,"group":base.name}
    save(directory/"input.json",context)
    env = dict(os.environ, PB_INPUT=str(directory/"input.json"), PB_OUT=str(directory), PB_WORKER_OUT=str(directory),
               PB_PROFILE=str(profile), PB_GROUP=str(base), PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
    start = last = notice = time.monotonic()
    size = 0
    samples=[]
    status = "FAIL"
    reason=""
    log = directory/"output.log"
    with log.open("wb") as stream:
        p = subprocess.Popen(argv(c["cmd"]),stdout=stream,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL,
                             env=env,creationflags=CREATE,start_new_session=os.name!="nt")
        try:
            while p.poll() is None:
                now = time.monotonic()
                elapsed=now-start
                if cancel.is_set():
                    reason="interrupted"
                    stop(p)
                    break
                if elapsed>c.get("timeout",120):
                    reason="timeout"
                    stop(p)
                    break
                current=sum(f.stat().st_size for f in (log,directory/"events.jsonl") if f.exists())
                if current!=size:
                    last=now
                    size=current
                if c.get("idle") and now-last>c["idle"]:
                    reason="no heartbeat"
                    stop(p)
                    break
                rss=None
                if psutil is not None:
                    try:
                        rss=round(psutil.Process(p.pid).memory_info().rss/1048576,3)
                    except psutil.Error:
                        pass
                samples.append({"сек":round(elapsed,3),"RSS МБ":rss,"байты":current})
                if now-notice>10:
                    print(base.name,role,round(elapsed),"seconds,",current,"bytes,",rss,"MiB",flush=True)
                    notice=now
                try:
                    p.wait(timeout=min(c.get("sample",0.25),max(0.01,c.get("timeout",120)-elapsed)))
                except subprocess.TimeoutExpired:
                    pass
        finally:
            if p.poll() is None:
                stop(p)
    seconds = round(time.monotonic()-start,5)
    metrics={}
    answer=None
    if not reason:
        if p.returncode:
            reason="exit "+str(p.returncode)
        elif c.get("expect") and c["expect"] not in log.read_text("utf8",errors="replace"):
            reason="missing marker"
        else:
            status="PASS"
    try:
        if (directory/"result.json").exists():
            result=load(directory/"result.json")
            metrics=result.get("metrics",{})
            answer=result.get("answer")
            require(isinstance(metrics,dict) and all(type(x) in (int,float) and math.isfinite(x) for x in metrics.values()),"Invalid metrics")
        if c.get("requireAnswer"):
            require(answer is not None,reason or "Missing answer")
        events=directory/"events.jsonl"
        if events.exists():
            for line in events.read_text("utf8").splitlines():
                event=json.loads(line)
                require(isinstance(event,dict) and isinstance(event.get("сек"),(int,float)), "Event needs numeric сек")
                samples.append(event)
    except (ValueError,TypeError,AttributeError) as e:
        status="FAIL"
        reason=str(e)
        metrics={}
        answer=None
    samples.sort(key=lambda x:x["сек"])
    peak=max([s["RSS МБ"] for s in samples if isinstance(s.get("RSS МБ"),(int,float))],default=None)
    return ({"Прогон":base.name,"Роль":role,"Условия":case,"Повтор":iteration,"Статус":status,
             "Время, с":seconds,"Пик RSS, МБ":peak,"Итог":answer,"Причина":reason,
             **{"метрика "+k:v for k,v in metrics.items()}},samples)


def summary(rows):
    groups={}
    for r in rows:
        key=(r["Роль"],json.dumps(r["Условия"],sort_keys=True))
        groups.setdefault(key,[]).append(r)
    result=[]
    for (role,params),group in groups.items():
        good=[r for r in group if r["Статус"]=="PASS"]
        times=sorted(r["Время, с"] for r in good)
        answers=[dump(r["Итог"]) for r in good if r["Итог"] is not None]
        result.append({"Роль":role,"Параметры":json.loads(params),"Успех":len(good),"Всего":len(group),
                       "Медиана":statistics.median(times) if times else None,
                       "p95":times[math.ceil(.95*len(times))-1] if times else None,
                       "Разброс":round(max(times)-min(times),5) if times else None,
                       "Совпали ответы":len(set(answers))==1 if len(answers)>1 and len(answers)==len(group) else None})
    return result


def compare(a):
    before,after=[load(x) for x in [a.before,a.after]]
    def index(data):
        indexed={(r["Роль"],json.dumps(r["Условия"],sort_keys=True),r["Повтор"]):r for r in data["rows"]}
        require(indexed and len(indexed)==len(data["rows"]),"Missing or duplicate samples")
        return indexed
    left,right=index(before),index(after)
    rows=[]
    for k in sorted(left.keys() | right.keys()):
        x,y=left.get(k),right.get(k)
        paired=x and y and x["Статус"]==y["Статус"]=="PASS"
        same=bool(paired and x["Итог"] is not None and x["Итог"]==y["Итог"])
        rows.append({"Роль":k[0],"Условия":json.loads(k[1]),"Повтор":k[2],"Было":x and x["Время, с"],
                     "Стало":y and y["Время, с"],"Результат":"совпал" if same else "изменён или неизвестен" if paired else "нет успешной пары",
                     "Разница, с":round(y["Время, с"]-x["Время, с"],5) if same else None})
    report(output("compare"),"Сравнение запусков",rows,"Пары по параметрам, роли и номеру. Отрицательная разница означает ускорение. Сверьте оборудование и нагрузку.",["Разница, с"])
    return int(any(r["Разница, с"] is None for r in rows))


def main(args):
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="op",required=True)
    start=sub.add_parser("matrix")
    start.add_argument("file")
    comp=sub.add_parser("compare")
    comp.add_argument("before")
    comp.add_argument("after")
    limit=sub.add_parser("budget")
    limit.add_argument("file")
    limit.add_argument("--metric",required=True)
    limit.add_argument("--max",required=True,type=float)
    a=p.parse_args(args)
    if a.op=="budget":
        rows = load(a.file)["rows"]
        require(rows and math.isfinite(a.max),"Нужны измерения и конечный порог")
        values = []
        for i,r in enumerate(rows):
            v = r.get(a.metric)
            valid = type(v) in (int,float) and math.isfinite(v) and r.get("Статус","PASS")=="PASS"
            state = "MISSING" if not valid else "OK" if v<=a.max else "OVER"
            values.append(dict(row=i+1,value=v if valid else None,limit=a.max,status=state))
        report(output("budget"),"Бюджет · "+a.metric,values,"Проверены все строки исходного отчёта.",["value"])
        return int(any(v["status"]!="OK" for v in values))
    if a.op=="compare":
        return compare(a)
    c=load(a.file)
    require(not set(c)-{"cmd","axes","roles","repeat","warmup","timeout","idle","sample","expect","requireAnswer","deterministic"},
            "Unknown matrix parameter")
    argv(c["cmd"])
    axes=c.get("axes",{})
    roles=c.get("roles",["default"])
    n,w=c.get("repeat",3),c.get("warmup",0)
    require(isinstance(axes,dict) and all(isinstance(v,list) and v for v in axes.values()),"Bad axes")
    require(all(len({json.dumps(x,sort_keys=True) for x in v})==len(v) for v in axes.values()),"Duplicate axis value")
    require(isinstance(roles,list) and 1<=len(roles)<=8 and all(isinstance(x,str) and x.strip() for x in roles)
            and len(set(roles))==len(roles),"Use 1–8 unique roles")
    require(type(n) is int and n>0 and type(w) is int and w>=0 and
            math.prod(map(len,axes.values()))*(n+w)*len(roles)<=500,"Use 1–500 samples including warm-ups")
    require(0<c.get("timeout",120)<=86400 and 0<=c.get("idle",0)<=86400 and 0.02<=c.get("sample",.25)<=5,"Invalid timing")
    if c.get("deterministic"):
        require(n>=2,"Need two repeats")
        c["requireAnswer"]=True
    folder=output("matrix")
    save(folder/"matrix.json",c)
    rows,events=[],[]
    cases=[dict(zip(axes,values)) for values in itertools.product(*axes.values())]
    cancel=threading.Event()
    with locked(), concurrent.futures.ThreadPoolExecutor(max_workers=len(roles)) as pool:
        batch=0
        for iteration in range(1-w,n+1):
            for case in cases if iteration%2 else reversed(cases):
                batch+=1
                base=folder/f"group-{batch}"
                base.mkdir()
                clients=[pool.submit(client,c,base,case,role,iteration,i,cancel) for i,role in enumerate(roles)]
                for job in clients:
                    try:
                        row,samples=job.result()
                    except BaseException:
                        cancel.set()
                        raise
                    print(row["Прогон"],row["Роль"],row["Статус"],flush=True)
                    if iteration<=0:
                        require(row["Статус"]=="PASS","Warm-up failed, see "+str(base))
                        continue
                    rows.append(row)
                    events.extend({**s,"Прогон":base.name,"Роль":row["Роль"]} for s in samples)
                    save(folder/"partial.json",rows)
    groups=summary(rows)
    for path,title,data,desc in [(folder,"Эксперимент",rows,"Прогрев исключён. Неудачные прогоны сохранены."),
                                  (folder/"summary","Сводка",groups,"Время в секундах по успешным пробам. p95 по ближайшему рангу."),
                                  (folder/"timeline","События",events,"Найдите группу и роль, затем выберите точку. RSS относится к процессу команды.")]:
        columns=list(dict.fromkeys(k for r in data for k,v in r.items() if type(v) in (int,float)))
        report(path,title,data,desc,columns)
    return int(any(r["Статус"]!="PASS" for r in rows) or
               (c.get("deterministic",False) and any(r["Совпали ответы"] is not True for r in groups)))
