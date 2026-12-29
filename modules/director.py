"""Record with a trusted project command or trim an existing clip. Export a timed storyboard."""
import argparse
import json
import math
from pathlib import Path
import subprocess as sp
from .common import worker_output, save, read, dump, worker_slot, require, argv, CREATE


def duration(file):
    info = sp.check_output(["ffprobe","-v","error","-select_streams","v:0","-show_entries",
                            "format=duration:stream=width,height","-of","json",str(file)],creationflags=CREATE)
    data = json.loads(info)
    require(data.get("streams"),"Видео отсутствует")
    return float(data["format"]["duration"])


def main(args):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--start",type=float,default=0)
    p.add_argument("--seconds",type=float,default=10)
    p.add_argument("--shots",type=int,default=8)
    p.add_argument("--gif",action="store_true")
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--video",type=Path)
    mode.add_argument("--capture",nargs=argparse.REMAINDER,help="Trusted command with {output} as a file argument")
    a = p.parse_args(args)
    require(math.isfinite(a.start) and a.start>=0 and 0<a.seconds<=600 and 1<=a.shots<=48,"Проверьте интервал")
    out = worker_output("director")
    with worker_slot():
        if a.capture is not None:
            require("{output}" in a.capture,"Передайте {output} отдельным аргументом")
            a.video = out/"recording.mp4"
            sp.run([str(a.video) if x=="{output}" else x for x in argv(a.capture)],creationflags=CREATE,
                   timeout=1200,check=True)
        file = a.video.resolve(strict=True)
        require(duration(file)>a.start,"Начало вне записи")
        def convert(source,dest,at,*opts):
            sp.run(["ffmpeg","-nostdin","-n","-v","error","-threads","1","-filter_threads","1",
                    "-ss",str(at),"-i",str(source),"-map","0:v:0","-an","-map_metadata","-1",*opts,
                    "-threads","1",str(out/dest)],check=True,timeout=900,creationflags=CREATE)
            require((out/dest).stat().st_size>0,"Нет кадра. Сократите раскадровку.")
        convert(file,"clip.mp4",a.start,"-t",str(a.seconds),"-c:v","libx264","-vf",
                "pad=ceil(iw/2)*2:ceil(ih/2)*2","-pix_fmt","yuv420p")
        clip = out/"clip.mp4"
        length = duration(clip)
        shots = []
        for i in range(a.shots):
            t = i*length/a.shots
            name = f"s{i}.jpg"
            convert(clip,name,t,"-frames:v","1","-vf","scale=320:-2")
            shots.append(dict(file=name,time=t))
        if a.gif:
            convert(clip,"clip.gif",0,"-vf","fps=8,scale=480:-2")
    data = dict(start=a.start,duration=length,shots=shots)
    save(out/"timeline.json",data)
    print(save(out/"index.html",read(Path(__file__).with_name("director.html")).replace("/*DATA*/",dump(data))))
