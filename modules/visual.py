"""Offline image and video reviews, resource checks and UI snapshots."""
import argparse
import base64
from pathlib import Path
import hashlib
import re
import subprocess
from .common import BASE, CREATE, read, save, load, output, report, worker_slot, require, dump, worker_output

TYPES={".png":"image/png",".jpg":"image/jpeg",".jpeg":"image/jpeg",".webp":"image/webp",
       ".mp4":"video/mp4",".webm":"video/webm"}


def blind(a):
    file=Path(a.media)
    require(file.suffix.lower() in TYPES and 0<file.stat().st_size<=60_000_000,"Use PNG, JPEG, WebP, MP4 or WebM under 60 MB")
    obj=load(a.questions)
    questions=obj["questions"]
    require(set(obj)=={"id","questions"} and isinstance(questions,list) and questions and
            all(type(q)==str and q.strip() for q in questions),"Only id and plain questions")
    obj["content"]="data:"+TYPES[file.suffix.lower()]+";base64,"+base64.b64encode(file.read_bytes()).decode()
    template=read(BASE/"visual/blind.html")
    print(save(output("blind")/"screen.html",template.replace("/*BLIND*/",dump(obj).replace("<","\\u003c"))))


def score(a):
    key,answers=load(a.key),load(a.answers)
    require(key["id"]==answers["id"] and len(key["expected"])==len(answers["answers"])==len(answers["questions"]),
            "Different questionnaire")
    rows=[]
    for q,given,expected in zip(answers["questions"],answers["answers"],key["expected"]):
        require(isinstance(expected,list) and expected, "List acceptable phrases per question")
        value=given["text"].casefold().strip()
        status="нет ответа" if not value else "совпало" if value in [x.casefold().strip() for x in expected] else "проверить"
        rows.append({"Вопрос":q,"Ответ":given["text"],"Время":given["time"],"Эталон":expected,"Сверка":status})
    report(output("score"),"Первый просмотр",rows,"Точное текстовое совпадение. Перефразированные ответы проверьте вручную.")


def assets(a):
    require(a.max_bytes > 0, "Use a positive byte limit")
    folder=Path(a.directory).resolve()
    require(folder.is_dir(),"Select an asset folder")
    try:
        from PIL import Image
    except ImportError:
        Image=None
    seen,rows={},[]
    for f in sorted(folder.rglob("*")):
        if not f.is_file() or f.resolve()!=f or set(f.relative_to(folder).parts)&{".git",".qa","node_modules",".venv"}:
            continue
        name=f.relative_to(folder).as_posix()
        size=f.stat().st_size
        with f.open("rb") as src:
            key=hashlib.file_digest(src,"sha256").hexdigest()
        issues=[]
        info=""
        if not size or size>a.max_bytes:
            issues.append("размер вне бюджета")
        ext=f.suffix.lower()
        if ext in (".png",".jpg",".jpeg",".webp",".gif"):
            if Image:
                try:
                    with Image.open(f) as im:
                        info=f"{im.format} {im.width}×{im.height}"
                        if im.format.lower()!=ext[1:].replace("jpg","jpeg"):
                            issues.append("формат отличается")
                        im.verify()
                except (OSError,SyntaxError,ValueError,Image.DecompressionBombError):
                    issues.append("ошибка декодирования")
            else:
                info="Без Pillow формат не проверен"
        if ext in (".md",".css",".html") and size<=4_000_000:
            for ref in re.findall(r"""(?:src=["']|href=["']|\]\(|url\(["']?)([^"'\s)]+)""", f.read_text("utf8",errors="replace"),re.I):
                ref=ref.split("#")[0].split("?")[0]
                if not ref or re.match(r"^[a-zA-Z]+:|^[/\\]",ref):
                    continue
                target=(f.parent/ref).resolve()
                if not target.is_relative_to(folder) or not target.exists():
                    issues.append("проверить ссылку "+ref[:160])
        rows.append({"Файл":name,"Байты":size,"Описание":info,"Дубликат":seen.get(key),"Сигналы":issues})
        seen.setdefault(key,name)
    require(rows,"No files")
    report(output("assets"),"Проверка ресурсов",rows,"Локальные ссылки без динамической подстановки. Совпадение содержимого не разрешает удаление.",["Байты"])
    return int(any(r["Сигналы"] for r in rows))


def ui(a):
    data=load(a.snapshot)
    rows=[]
    looks={}
    for e in data["elements"]:
        hits=[]
        if e["x"]<0 or e["x"]+e["w"]>data["width"]+1:
            hits.append("за краем")
        if e.get("overflow"):
            hits.append("переполнение")
        if e.get("occluded"):
            hits.append("центр перекрыт")
        if not e.get("label","").strip():
            hits.append("нет подписи")
        looks.setdefault(e["role"],set()).add(e["style"])
        rows.append({"Элемент":e["label"],"Роль":e["role"],"Стиль":e["style"],"Ширина":e["w"],
                     "Координаты":[e["x"],e["y"]],"Сигналы":hits})
    for row in rows:
        row["Стилей у роли"]=len(looks[row["Роль"]])
    require(rows,"No visible controls")
    report(output("ui"),"Аудит интерфейса",rows,"Сверьте сигналы с кадром. Разные состояния одной роли могут отличаться.",["Ширина","Стилей у роли"])


def motion(a):
    require(0<a.fps<=60 and 0<a.seconds<=120 and a.fps*a.seconds<=900,"Use 1–900 samples, at most 60 fps")
    folder=worker_output("motion")
    source=Path(a.video).resolve(strict=True)
    require(source.suffix.lower() in {".mp4",".webm",".mov",".avi",".mkv"},"Use a local video")
    with worker_slot():
        raw=subprocess.check_output(["ffmpeg","-nostdin","-v","error","-i",str(source),"-t",str(a.seconds),
            "-vf",f"fps={a.fps},scale=96:54:flags=area,format=gray","-f","rawvideo","pipe:1"],
            creationflags=CREATE,timeout=120)
    size=96*54
    rows=[]
    prev=None
    for i in range(len(raw)//size):
        frame=raw[i*size:(i+1)*size]
        delta=sum(abs(x-y) for x,y in zip(prev,frame))/size if prev else 0
        rows.append({"Кадр":i,"сек":round(i/a.fps,4),"Разница":round(delta,3),"Яркость":round(sum(frame)/size,2)})
        prev=frame
    require(len(rows)>1,"Not enough samples")
    largest=max(rows,key=lambda r:r["Разница"])
    report(folder,"Движение и свет",rows,"Максимальная разница на "+str(largest["сек"])+" с. Сверьте исходник и соседние кадры. Размер анализа 96×54.",["Разница","Яркость"])
    print("Peak:",largest["сек"])


def main(args):
    p=argparse.ArgumentParser(description=__doc__)
    s=p.add_subparsers(dest="op",required=True)
    b=s.add_parser("blind")
    b.add_argument("media")
    b.add_argument("questions")
    c=s.add_parser("score")
    c.add_argument("key")
    c.add_argument("answers")
    f=s.add_parser("assets")
    f.add_argument("directory")
    f.add_argument("--max-bytes",type=int,default=10000000)
    s.add_parser("ui").add_argument("snapshot")
    m=s.add_parser("motion")
    m.add_argument("video")
    m.add_argument("--fps",type=float,default=12)
    m.add_argument("--seconds",type=float,default=12)
    s.add_parser("studio")
    a=p.parse_args(args)
    if a.op=="studio":
        print(BASE/"visual/studio.html")
        return
    return {"blind":blind,"score":score,"assets":assets,"ui":ui,"motion":motion}[a.op](a)
