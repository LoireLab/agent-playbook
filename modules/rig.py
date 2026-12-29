"""Validate skeletons and weights. Track pose discontinuities and declared contact windows."""
import argparse
import math
from .common import output, report, load, require


def inspect(data, sliding=None, jump=None, floor=None):
    rows = []
    parents = data["parents"]
    require(parents and isinstance(parents,dict), "Нужны кости и родители")
    for joint in parents:
        seen, x = set(), joint
        while x is not None:
            require(x in parents and x not in seen, "Цикл или неизвестный родитель у "+joint)
            seen.add(x)
            x = parents[x]
    for i, weights in enumerate(data.get("weights", [])):
        valid = all(k in parents and math.isfinite(v) and 0<=v<=1 for k,v in weights.items())
        if not valid or not math.isclose(sum(weights.values()),1,abs_tol=.001):
            rows.append(dict(vertex=i,status="WEIGHTS"))
    frames = data["frames"]
    require(len(frames)>=2,"Нужны соседние позы")
    last, planted = {}, {}
    for i, pose in enumerate(frames):
        coords, contacts = pose["points"], set(pose.get("contact",[]))
        require(set(coords)==set(parents) and contacts<=coords.keys(),"Неполная поза или неизвестный контакт")
        for joint, pos in coords.items():
            require(len(pos)==3 and all(map(math.isfinite,pos)),"Нужна точка XYZ")
            step = math.dist(pos,last[joint]) if i else None
            drift = height = None
            issues = []
            if jump is not None and i and step > jump:
                issues.append("JUMP")
            if joint in contacts:
                start = planted.setdefault(joint,pos)
                drift = math.dist(start[:2],pos[:2])
                height = pos[2]-data.get("floor",0)
                if sliding is not None and drift>sliding:
                    issues.append("SLIDE")
                if floor is not None and abs(height)>floor:
                    issues.append("HEIGHT")
            else:
                planted.pop(joint,None)
            parent = parents[joint]
            rows.append(dict(frame=pose.get("frame",i),joint=joint,step=step,drift=drift,height=height,
                             length=math.dist(coords[parent],pos) if parent is not None else None,
                             status=" ".join(issues) or "MEASURED"))
        last = coords
    return rows


def main(args):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("json")
    for key in ("sliding","jump","floor"):
        p.add_argument("--max-"+key,type=float)
    a = p.parse_args(args)
    data = load(a.json)
    require(all(x is None or math.isfinite(x) and x>=0 for x in (a.max_floor,a.max_sliding,a.max_jump)),
            "Допуски должны быть конечными и неотрицательными")
    rows = inspect(data,a.max_sliding,a.max_jump,a.max_floor)
    issues = sum(r["status"]!="MEASURED" for r in rows)
    contacts = sum(bool(f.get("contact")) for f in data["frames"])
    missing = a.max_floor is not None and not contacts
    if a.max_sliding is not None:
        windows = [set(f.get("contact",[])) for f in data["frames"]]
        missing = missing or not any(x & y for x,y in zip(windows,windows[1:]))
    report(output("rig"),"Скелет и движение",rows,
           f"Замечаний {issues}. Вершин с данными {len(data.get('weights',[]))}. Кадров контакта {contacts}. " +
           ("Недостаточно данных для порога." if missing else "Сверьте контакт с исходной сценой."),
           ["step","length","drift","height"])
    return 2 if missing else int(bool(issues))
