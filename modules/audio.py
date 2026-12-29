"""Inspect a source, compare a delivery or encode a local copy and verify the result."""
import argparse
from pathlib import Path
import subprocess as sp
from .audio_lib import measure
from .common import worker_output, worker_slot, report, require, CREATE


def main(args):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--export", choices=("wav","flac","ogg"))
    mode.add_argument("--compare", type=Path)
    p.add_argument("--rate", type=int)
    p.add_argument("--frames", type=int)
    p.add_argument("--max-step", type=float)
    p.add_argument("--max-true-peak", type=float)
    a = p.parse_args(args)
    require(a.rate is None or a.export and a.rate>0, "--rate используется с --export")
    out = worker_output("audio")
    with worker_slot():
        rows = [measure(a.source)]
        if a.export:
            a.compare = out/("delivery."+a.export)
            codec = {"wav":"pcm_s24le", "flac":"flac", "ogg":"libvorbis"}[a.export]
            sp.run(["ffmpeg","-nostdin","-v","error","-n","-i",str(a.source.resolve()),"-map","0:a:0",
                    "-map_metadata","-1","-c:a",codec,"-threads","1",
                    *(["-ar",str(a.rate)] if a.rate else []),str(a.compare)], check=True, creationflags=CREATE)
        if a.compare:
            rows.append(measure(a.compare))
    last = rows[-1]
    failures = []
    for key, bound, test in (("frames",a.frames,lambda x,y:x==y), ("seam_step",a.max_step,lambda x,y:x<=y),
                             ("true_dBTP",a.max_true_peak,lambda x,y:x<=y)):
        if bound is not None and (last[key] is None or not test(last[key], bound)):
            failures.append(key)
    delta = round((last["seconds"]-rows[0]["seconds"])*1000, 4)
    report(out,"Проверка поставки",rows, f"Разница длительности {delta} мс. Нарушенные условия " +
           (", ".join(failures) or "отсутствуют. Проверьте повтор на слух."),
           ["seam_step","frames","tail_ms","true_dBTP"])
    return int(bool(failures))
