"""Inspect plain GLB 2.0 geometry, local dependencies and declarative JSON rules."""
import argparse
import json
import math
from pathlib import Path
import struct
from urllib.parse import unquote, urlsplit
from .common import require, report, output, load


def glb(path, rows):
    blob = path.read_bytes()
    require(len(blob)>=20 and blob[:8]==b"glTF\x02\x00\x00\x00" and
            int.from_bytes(blob[8:12],"little")==len(blob),"Неверный заголовок GLB")
    pos, chunks = 12, {}
    while pos<len(blob):
        length, kind = struct.unpack_from("<I4s",blob,pos)
        pos += 8
        require(length%4==0 and pos+length<=len(blob) and kind not in chunks,"Неверный блок GLB")
        chunks[kind] = memoryview(blob)[pos:pos+length]
        pos += length
    doc = json.loads(bytes(chunks[b"JSON"]))
    require(isinstance(doc,dict),"Нужен объект GLB")
    require(not any(ext in doc.get("extensionsUsed",[]) for ext in
                    ("KHR_draco_mesh_compression","EXT_meshopt_compression","KHR_meshopt_compression")),
            "Сжатие не поддерживается")
    require(doc["asset"]["version"]=="2.0","Нужен GLB 2.0")
    binary = chunks.get(b"BIN\0",b"")
    for entry in doc.get("images",[])+doc.get("buffers",[]):
        if "uri" in entry and not entry["uri"].startswith("data:"):
            ref = unquote(entry["uri"])
            dest = (path.parent/ref).resolve()
            ok = not urlsplit(ref).scheme and not ref.startswith(("/","\\")) and dest.is_relative_to(path.parent.resolve()) and dest.is_file()
            rows.append(dict(file=str(path),dependency=ref,status="OK" if ok else "MISSING_OR_EXTERNAL"))

    def accessor(index, kind):
        require(isinstance(index,int) and index>=0,"Индекс accessor")
        acc = doc["accessors"][index]
        dim = {"VEC3":3,"VEC4":4,"SCALAR":1}[kind]
        require("sparse" not in acc and acc["type"]==kind and acc["bufferView"]>=0,"Нужен плотный accessor "+kind)
        view = doc["bufferViews"][acc["bufferView"]]
        require(view["buffer"]==0 and "uri" not in doc["buffers"][0],"Геометрия должна быть внутри GLB")
        fmt = {5121:"B",5123:"H",5125:"I",5126:"f"}[acc["componentType"]]
        reader = struct.Struct("<"+str(dim)+fmt)
        stride = view.get("byteStride",reader.size)
        count = acc["count"]
        base, offset = view.get("byteOffset",0),acc.get("byteOffset",0)
        require(stride>=reader.size and min(base,offset)>=0 and count>0 and
                offset+(count-1)*stride+reader.size<=view["byteLength"] and
                base+view["byteLength"]<=doc["buffers"][0]["byteLength"]<=len(binary),"Выход за границу буфера")
        def values():
            for i in range(count):
                yield reader.unpack_from(binary,base+offset+i*stride)
        return count,fmt,acc.get("normalized",False),values()

    total = 0
    for mi, mesh in enumerate(doc.get("meshes",[])):
        for pi, primitive in enumerate(mesh["primitives"]):
            attrs = primitive["attributes"]
            n,fmt,_,xyz = accessor(attrs["POSITION"],"VEC3")
            require(fmt=="f" and all(math.isfinite(x) for point in xyz for x in point),"Неверные координаты")
            indices = n
            if "indices" in primitive:
                indices,fmt,_,ids = accessor(primitive["indices"],"SCALAR")
                require(fmt!="f" and all(i<n for i, in ids),"Индекс вне геометрии")
            triangles = primitive.get("mode",4)==4
            require(not triangles or indices%3==0,"Неполный треугольник")
            weighted = "WEIGHTS_0" in attrs or "JOINTS_0" in attrs
            if weighted:
                require("WEIGHTS_1" not in attrs and "JOINTS_1" not in attrs,"Более четырёх влияний вне проверки")
                nw,fmt,norm,weights = accessor(attrs["WEIGHTS_0"],"VEC4")
                nj,ft,_,joints = accessor(attrs["JOINTS_0"],"VEC4")
                require(nw==nj==n and ft in ("B","H") and (fmt=="f" or norm and fmt in ("B","H")),"Формат весов")
                scale = {"B":255,"H":65535,"f":1}[fmt]
                sizes = [len(doc["skins"][node["skin"]]["joints"]) for node in doc["nodes"] if node.get("mesh")==mi and "skin" in node]
                require(sizes and min(sizes)>0,"Нет привязки скелета")
                for w,j in zip(weights,joints):
                    require(min(w)>=0 and abs(sum(w)/scale-1)<=.002 and max(j)<min(sizes),"Сумма весов или индекс кости")
            rows.append(dict(file=str(path),mesh=mi,part=pi,vertices=n,indices=indices,
                             triangles=indices//3 if triangles else None,skin=weighted,status="OK"))
            total += n
    require(total,"Нет геометрии")


def validate(config, schema):
    rows = []
    require(isinstance(config,dict) and isinstance(schema.get("fields"),dict),"Нужны объекты JSON")
    for field, rule in schema["fields"].items():
        val = config.get(field)
        issues = []
        if field not in config:
            if rule.get("required",True):
                issues.append("required")
        else:
            if "type" in rule and type(val) is not {"number":float,"integer":int,"string":str,"list":list,"bool":bool,"object":dict}[rule["type"]]:
                if not (rule["type"]=="number" and type(val) is int):
                    issues.append("type")
            if "enum" in rule and val not in rule["enum"]:
                issues.append("enum")
            if any(k in rule for k in ("min","max")) and not (type(val) in (int,float) and
                    math.isfinite(val) and rule.get("min",-math.inf)<=val<=rule.get("max",math.inf)):
                issues.append("range")
            if "ref" in rule and (not isinstance(config.get(rule["ref"]),list) or val not in config[rule["ref"]]):
                issues.append("reference")
            if rule.get("unique") and (not isinstance(val,list) or len(val)!=len(set(val))):
                issues.append("duplicate")
        rows.append(dict(field=field,reference=rule.get("ref"),status=", ".join(issues) or "OK"))
    for low,high in schema.get("ordered",[]):
        rows.append(dict(field=low+" <= "+high,status="OK" if all(type(config.get(k)) in (int,float) for k in (low,high)) and config[low]<=config[high] else "ORDER"))
    require(rows,"Нет правил")
    return rows


def main(args):
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="op",required=True)
    g = sub.add_parser("glb")
    g.add_argument("paths",type=Path,nargs="+")
    g.add_argument("--max-triangles",type=int)
    c = sub.add_parser("config")
    c.add_argument("data")
    c.add_argument("rules")
    r = sub.add_parser("refs")
    r.add_argument("manifest",type=Path)
    rows = []
    a = p.parse_args(args)
    if a.op=="config":
        rows = validate(load(a.data),load(a.rules))
    elif a.op=="refs":
        root = a.manifest.resolve().parent
        refs = load(a.manifest)
        for item in sorted(set(refs)|{f for files in refs.values() for f in files}):
            path = (root/item).resolve()
            ok = path.is_relative_to(root) and path.is_file()
            rows.append(dict(asset=item,used_by=", ".join(k for k,v in refs.items() if item in v),
                             status="OK" if ok else "MISSING_OR_EXTERNAL"))
        require(rows,"Пустой граф")
    else:
        for path in a.paths:
            start = len(rows)
            try:
                glb(path,rows)
                count = sum(row.get("triangles") or 0 for row in rows[start:])
                if a.max_triangles is not None and count>a.max_triangles:
                    rows.append(dict(file=str(path),status="BUDGET",triangles=count))
            except (OSError,ValueError,IndexError,KeyError,TypeError,AttributeError,struct.error) as e:
                rows.append(dict(file=str(path),status="INVALID_OR_UNSUPPORTED",reason=str(e)))
    report(output("inspect"),"Ресурсы и настройки",rows)
    return int(any(row["status"]!="OK" for row in rows))
