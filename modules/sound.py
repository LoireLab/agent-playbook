"""Measure and audition event sounds in context."""
import argparse
import html
import math
import shutil
from pathlib import Path
from .audio_lib import measure
from .common import worker_slot, worker_output, report, save, require, load, read


def main(args):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("files", nargs="+", type=Path)
    p.add_argument("--mono", action="store_true")
    p.add_argument("--listen", action="store_true", help="Copy audio into the private report")
    p.add_argument("--silence-db", type=float, default=-60)
    p.add_argument("--cues", type=Path, help="JSON list of expected and observed events")
    a = p.parse_args(args)
    folder = worker_output("sound")
    rows, players = [], []
    with worker_slot():
        for i, f in enumerate(a.files):
            rows.append(measure(f, silence_db=a.silence_db))
            if a.mono and rows[-1]["channels"] == 2:
                mono = measure(f, True, a.silence_db)
                mono["file"] += " · mono"
                rows.append(mono)
            if a.listen:
                require(f.suffix.lower() in {".wav",".mp3",".flac",".ogg",".m4a"}, "Используйте аудиофайл")
                name = f"take-{i}" + f.suffix.lower()
                shutil.copyfile(f, folder/name)
                players.append(f'<label>{html.escape(f.name)} <audio controls preload="none" src="{name}"></audio></label>')
    if a.cues:
        cues = []
        for item in load(a.cues):
            hits = item["heard_ms"]
            require(isinstance(hits,list) and all(type(t) in (int,float) and math.isfinite(t)
                    for t in [*hits,item["trigger_ms"]]),"Укажите время числом, а heard_ms списком")
            hits = sorted(hits)
            status = "missing" if not hits else "repeated" if len(hits)>1 else "heard"
            if item.get("silence"):
                status = "unexpected" if hits else "quiet"
            cues.append(dict(event=item["event"], status=status, count=len(hits),
                             offset_ms=hits[0]-item["trigger_ms"] if hits else None,
                             priority=item.get("priority"), note=item.get("note")))
        require(cues, "Нет событий")
        sub = folder/"events"
        report(sub,"События и слышимость",cues,"Ручная разметка. Проверьте маскировку на слух.",["offset_ms"])
        players.append('<a href="events/report.html">Разметка событий</a>')
    report(folder, "Звук · сравнение", rows, f"Порог {a.silence_db} dBFS. Пустая ячейка означает отсутствие измерения.",
           ["peak_dBFS","rms_dBFS","true_dBTP","LUFS_I","attack_ms","onset_ms"])
    if players:
        page = folder/"report.html"
        save(page, read(page).replace("<h1></h1>", "<h1></h1><section style='display:grid;gap:1em'>" +
             "".join(players) + "</section>", 1))
