"""Capture matched GLB views in a disposable background process. Compare with CV if selected."""
import argparse
import hashlib
import math
from pathlib import Path
import subprocess as sp
from .common import worker_slot, BASE, worker_output, report, require, load, save, CREATE


def main(args):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("glb",type=Path)
    p.add_argument("--exe",default="blender")
    p.add_argument("--size",type=int,default=256)
    p.add_argument("--samples",type=int,default=4)
    p.add_argument("--width",type=float,default=4)
    p.add_argument("--center",type=float,nargs=3,default=[0,0,0])
    p.add_argument("--frames",type=int,nargs="+",default=[1])
    p.add_argument("--views",type=int,default=16)
    p.add_argument("--final",action="store_true")
    p.add_argument("--before",type=Path)
    a = p.parse_args(args)
    require(a.glb.suffix.lower()==".glb" and a.glb.is_file(),"Нужен локальный GLB")
    require(0<a.views<=72 and 16<=a.size<=2048 and a.width>0 and math.isfinite(a.width) and a.samples>0,
            "Проверьте число ракурсов, ширину, разрешение и сэмплы")
    angles = [360*i/a.views for i in range(a.views)]
    if a.final:
        offset = 11.25
        while any(abs((v-offset+45)%90-45)<1e-6 for v in angles):
            offset /= 2
        angles.extend(offset+90*i for i in range(4))
    cfg = dict(angles=angles,frames=a.frames,width=a.width,size=a.size,center=a.center,final=a.final,samples=a.samples)
    if a.before:
        require(load(a.before/"capture.json")==cfg,"Не совпадают параметры съёмки")
        require((BASE/"cv/compare.py").is_file(),"Для --before установите модуль CV")
        from cv.compare import surface
    out = worker_output("blender")
    save(out/"capture.json",cfg)
    links, seen, problems = [], set(), 0
    with worker_slot():
        with (out/"capture.log").open("wb") as log:
            print("Blender ·",out/"capture.log",flush=True)
            sp.run([a.exe,"--background","--factory-startup","--disable-autoexec","--threads","1",
                    "--python-exit-code","1","--python",str(BASE/"modules/blender_scene.py"),"--",str(out),
                    str(a.glb.resolve())],stdout=log,stderr=sp.STDOUT,check=True,creationflags=CREATE)
        rows = load(out/"views.json")
        require(len(rows)==len(angles)*len(a.frames),"Неполная серия")
        for i,r in enumerate(rows):
            key = "view-%04d"%i
            require(r["view"]==key,"Неверный порядок")
            pictures = []
            for j in range(2 if a.final else 1):
                img = key+"-light%d.png"%j
                digest = hashlib.sha256((out/img).read_bytes()).digest()
                r["repeat"] = r.get("repeat",False) or digest in seen
                seen.add(digest)
                pictures.append(f'<img loading="lazy" alt="{key}" width="240" src="{img}">')
            problems += int(not r["pixels"] or r["border"])
            if a.before:
                def pair(suffix):
                    return [d/(key+suffix) for d in (a.before,out)]
                folder = out/key
                folder.mkdir()
                surface(folder,*pair(".png"),depth=pair("-depth.npy"),normals=pair("-normals.npy"))
                pictures.append(f'<a href="{key}/surface.html">CV</a>')
            links.append(f'<figure><figcaption>{key} · {int(r["frame"])} · {float(r["angle"]):g}°</figcaption>'+
                         "".join(pictures)+"</figure>")
    print(save(out/"index.html",'<!doctype html><meta charset="utf-8"><title>3D</title><style>body{background:#203938;color:white;font:16px system-ui}a{color:#acf}main{display:flex;flex-wrap:wrap}figure{margin:10px}</style><a href="report.html">Сводка</a><main>'+"".join(links)+"</main>"))
    report(out,"Ракурсы GLB",rows,"Повтор PNG может быть следствием симметрии. Проверьте пустые кадры и касания края.",["pixels"])
    return int(bool(problems))
