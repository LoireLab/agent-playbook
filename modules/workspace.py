"""Run project QA sequentially or audit and synchronize selected skills from a trusted release."""
import argparse
import hashlib
from pathlib import Path
import subprocess as sp
import sys
from .common import load, save, output, report, require, BASE, CREATE, locked


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def target(root, rel):
    path = root/rel
    require(path.resolve()==path and path.is_relative_to(root) and ".." not in path.parts,"Небезопасный путь")
    return path


def sync(root, release, a, rows):
    manifest = load(release/"modules.json")
    receipt = target(root,".agent-playbook/installed.json")
    previous = load(receipt) if receipt.is_file() else {"files":{},"modules":[]}
    chosen = a.modules or previous["modules"]
    require(chosen,"Для первой установки укажите --modules")
    ids = list(manifest["modules"]) if chosen==["all"] else sorted(set(previous["modules"]+chosen))
    names = set(manifest["shared"])
    for k in ids:
        names.update(manifest["modules"][k]["files"])
    stamp = target(root,".agent-playbook/mirrors.json")
    mirrors = load(stamp) if stamp.exists() else {}
    copies, checks = [], []
    for rel in sorted(names):
        source = target(release,rel)
        digest = manifest["checksums"][rel]
        require(sha(source)==digest,"Повреждён дистрибутив "+rel)
        skill = rel.startswith("skills/")
        paths = [(".agents/" if skill else ".agent-playbook/")+rel]
        if skill:
            paths += ["."+name+"/"+rel for name in set(a.mirror)]
        for i,name in enumerate(paths):
            dest = target(root,name)
            current = sha(dest)
            recorded = (mirrors if i else previous["files"]).get(name)
            if current==digest:
                continue
            state = "NEW" if current is None else "UPDATE" if current==recorded else "CONFLICT"
            checks.append(dict(project=root.name,path=name,status=state))
            if i:
                copies.append((source,dest,name,current,digest))
    if previous.get("version")!=manifest["version"] and not checks:
        checks.append(dict(project=root.name,status="VERSION",version=manifest["version"]))
    rows.extend(checks)
    if any(r["status"]=="CONFLICT" for r in checks):
        return 2
    if not a.apply:
        if not checks:
            rows.append(dict(project=root.name,status="OK"))
        return int(bool(checks))
    sp.run([sys.executable,str(release/"install.py"),"--target",str(root),"--modules",*ids,"--apply"],
           check=True,creationflags=CREATE)
    for source,dest,name,old,digest in copies:
        require(sha(dest)==old and sha(source)==digest,"Файл изменился во время синхронизации")
        dest.parent.mkdir(parents=True,exist_ok=True)
        with dest.open("xb" if old is None else "wb") as stream:
            stream.write(source.read_bytes())
        mirrors[name] = digest
        save(stamp,mirrors)
    rows.append(dict(project=root.name,status="APPLIED",version=manifest["version"]))
    return 0


def main(args):
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="op",required=True)
    for op in ("qa","sync","status"):
        s = sub.add_parser(op)
        s.add_argument("projects",nargs="+",type=Path)
        if op=="qa":
            s.add_argument("--suite",default="quick")
        elif op=="sync":
            s.add_argument("--release",type=Path,default=BASE)
            s.add_argument("--modules",nargs="+")
            s.add_argument("--mirror",choices=["claude","cursor"],nargs="+",default=[])
            s.add_argument("--apply",action="store_true")
    a = p.parse_args(args)
    rows, code = [],0
    for root in dict.fromkeys(x.resolve() for x in a.projects):
        try:
            require(root.is_dir(),"Нет проекта")
            if a.op=="sync":
                with locked():
                    code = max(code,sync(root,a.release.resolve(),a,rows))
            elif a.op=="status":
                receipt = load(target(root,".agent-playbook/installed.json"))
                drift = [name for name,h in receipt["files"].items() if sha(target(root,name))!=h]
                rows.append(dict(project=root.name,version=receipt["version"],modules=", ".join(receipt["modules"]),
                                 drift=len(drift),status="DRIFT" if drift else "OK"))
                code = max(code,int(bool(drift)))
            else:
                require((BASE/"qa/qa.py").is_file() and (root/"qa.json").is_file(),"Нужны модуль QA и qa.json")
                rc = sp.call([sys.executable,str(BASE/"playbook.py"),"qa","run",a.suite],cwd=root,creationflags=CREATE)
                rows.append(dict(project=root.name,suite=a.suite,code=rc,status="OK" if not rc else "CHECK"))
                code = max(code,int(bool(rc)))
        except (OSError,ValueError,KeyError,sp.SubprocessError) as e:
            rows.append(dict(project=root.name,status="BLOCKED",reason=str(e)))
            code = 2
    report(output("workspace"),"Рабочие проекты",rows,"Проекты проверяются по очереди. Код 2 требует внимания.")
    return code
