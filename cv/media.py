"""Inputs, timestamps and self-contained or sidecar reports."""
import base64
import json
import math
from pathlib import Path
import subprocess

import cv2
import numpy as np

from modules.common import CREATE, dump, load, read, require, save


def image(path):
    raw = Path(path).read_bytes()
    require(raw, "Пустой кадр")
    a = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_UNCHANGED)
    require(a is not None and a.dtype == np.uint8, "Нужен читаемый 8-битный кадр")
    if a.ndim == 2:
        return cv2.cvtColor(a, cv2.COLOR_GRAY2BGRA)
    if a.shape[2] == 3:
        return cv2.cvtColor(a, cv2.COLOR_BGR2BGRA)
    require(a.shape[2] == 4, "Нужны серый, RGB или RGBA")
    return a


def rectangle(roi, shape):
    h, w = shape[:2]
    x, y, rw, rh = roi or (0, 0, w, h)
    require(x >= 0 and y >= 0 and rw >= 1 and rh >= 1 and x+rw <= w and y+rh <= h,
            "Прямоугольник за пределами кадра")
    return np.s_[y:y+rh, x:x+rw]


def write_image(folder, name, pixels, embed):
    ok, data = cv2.imencode(".png", pixels)
    require(ok, "Ошибка кодирования PNG")
    if embed:
        return "data:image/png;base64," + base64.b64encode(data).decode("ascii")
    target = folder / "images"
    target.mkdir(exist_ok=True)
    require(target.resolve() == target, "Перенаправленный каталог изображений")
    with (target/name).open("xb") as f:
        f.write(data)
    return "images/" + name


def report(folder, name, data, pictures):
    save(folder / (name + ".json"), data, new=True)
    template = read(Path(__file__).with_name("viewer.html"))
    payload = dump({"data":data,"media":pictures}).replace("<", "\\u003c")
    page = template.replace("/*CV_DATA*/", payload)
    print(save(folder / (name + ".html"), page, new=True))


def extract(video, target):
    path = video.resolve(strict=True)
    require(path.is_file() and path.suffix.lower() in {".mp4",".mkv",".mov",".webm",".avi",".m4v"},
            "Укажите локальный видеофайл")
    base = ["-v","error","-protocol_whitelist","file,pipe"]
    def run(args):
        try:
            return subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  check=True, creationflags=CREATE, timeout=300).stdout
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
            raise ValueError(f"{args[0]} не смог обработать видео. Проверьте формат и длительность") from exc
    probe = run(["ffprobe", *base, "-select_streams","v:0","-show_entries",
                 "frame=best_effort_timestamp_time","-of","json",str(path)])
    frames = json.loads(probe).get("frames", [])
    require(len(frames) >= 2 and all("best_effort_timestamp_time" in f for f in frames),
            "Не удалось определить время всех кадров")
    pts = [float(f["best_effort_timestamp_time"]) for f in frames]
    times = [round(t-pts[0], 9) for t in pts]
    validate_times(times, len(frames))
    target.mkdir()
    run(["ffmpeg","-nostdin","-n",*base,"-threads","1","-i",str(path),"-map","0:v:0","-threads","1","-fps_mode","passthrough",
         "-start_number","0",str(target/"frame-%04d.png")])
    require(len(list(target.glob("frame-*.png"))) == len(times), "Число кадров и временных меток различается")
    save(target/"cuts.json", {"times":times,"cuts":[{"frame":0,"title":"Клип"}]}, new=True)
    return target


def validate_times(times, n):
    require(isinstance(times,list) and len(times)==n and times[0]==0 and
            all(type(t) in (int,float) and math.isfinite(t) for t in times) and
            all(x < y for x,y in zip(times,times[1:])), "Нужны возрастающие метки от 0 в секундах")


def sequence(path, temp, fps):
    if path.is_file():
        require(fps is None, "Для видео используются исходные временные метки. Уберите --fps")
        path = extract(path, temp)
    require(path.is_dir(), "Нет папки с кадрами")
    info = load(path/"cuts.json") if (path/"cuts.json").exists() else {}
    require(isinstance(info,dict), "Ожидался объект cuts.json")
    frames = path/"shots" if (path/"shots").is_dir() else path
    files = list(frames.glob("frame-*.png"))
    n = len(files)
    require(n>=2, "Нужно минимум два кадра")
    files = [frames/f"frame-{i:04d}.png" for i in range(n)]
    require(all(p.is_file() for p in files), "Ожидались кадры frame-0000.png и далее без пропусков")
    cuts = info.get("cuts",[{"frame":0,"title":"Клип"}])
    require(isinstance(cuts,list) and cuts and all(isinstance(c,dict) and type(c.get("frame")) is int
            and isinstance(c.get("title"),str) for c in cuts), "Проверьте cuts.json")
    starts = [c["frame"] for c in cuts]
    require(starts==sorted(set(starts)) and starts[0]==0 and starts[-1]<n,"Проверьте начало и порядок планов")
    rate = info.get("fps",fps)
    if "times" in info:
        require(fps is None and "fps" not in info, "Используйте только times или fps")
        times = info["times"]
    else:
        require(type(rate) in (int,float) and math.isfinite(rate) and rate>0 and
                (fps is None or fps==rate), "Укажите фактическую частоту --fps или проверьте cuts.json")
        times = [i/rate for i in range(n)]
    validate_times(times,n)
    poses = None
    if (path/"landmarks.json").is_file():
        poses = load(path/"landmarks.json")
        require(isinstance(poses,list) and len(poses)==n, "Нужна запись для каждого кадра")
        dims = {}
        for i,pose in enumerate(poses):
            require(isinstance(pose,dict) and pose and pose.keys()==poses[0].keys(), f"Неполные точки кадра {i}")
            for key,point in pose.items():
                if point is None:
                    continue
                require(isinstance(point,list) and len(point) in (2,5) and
                        all(type(v) in (int,float) and math.isfinite(v) for v in point) and
                        dims.setdefault(key,len(point))==len(point), f"Некорректная точка кадра {i}")
    return dict(files=files,times=times,fps=rate,cuts=cuts,points=poses,scene=info.get("scene"))
