"""Computer Vision · измерения на локальных кадрах, без отправки в сеть."""
import argparse
from contextlib import nullcontext
import os
from pathlib import Path
import shutil
import sys
from .common import locked, output, require


def main(args):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("doctor", help="Проверить окружение CV")
    sub.add_parser("demo", help="Создать учебные данные и три отчёта")
    extract = sub.add_parser("extract", help="Извлечь нативные кадры и временные метки")
    extract.add_argument("video", type=Path)
    flow = sub.add_parser("flow", help="Посчитать движение в папке PNG или видео")
    flow.add_argument("source", type=Path)
    flow.add_argument("--fps", type=float, help="Частота последовательности PNG без меток времени")
    flow.add_argument("--before", type=Path, help="Та же сцена и время до изменения")
    flow.add_argument("--loop", action="store_true", help="Измерить стык конца с началом")
    flow.add_argument("--watch", help="Имя точки из landmarks.json")
    flow.add_argument("--background", type=int, nargs=4, metavar=("X","Y","W","H"),
                      help="Участок фона для оценки общего движения")
    still = sub.add_parser("still", help="Разница RGBA и связные области")
    surface = sub.add_parser("surface", help="Силуэт, глубина, нормали")
    for p in (still, surface):
        p.add_argument("before", type=Path)
        p.add_argument("after", type=Path)
        p.add_argument("--mask", type=Path, help="Белым отмечена область измерения")
    still.add_argument("--tolerance", type=int, default=0, help="Допуск на канал 0–255")
    still.add_argument("--max-percent", type=float, help="Явный порог отказа для QA")
    for name in ("depth", "normals"):
        surface.add_argument("--"+name, type=Path, nargs=2, metavar=("BEFORE_NPY", "AFTER_NPY"))
    for p in (flow, still, surface):
        p.add_argument("--roi", nargs=4, type=int, metavar=("X","Y","W","H"))
        p.add_argument("--embed", action="store_true", help="Встроить кадры в HTML для передачи")
    a = parser.parse_args(args)
    try:
        import cv2
        import numpy
    except (ImportError, OSError) as exc:
        print("CV требует NumPy и OpenCV. В чистом окружении выполните:", file=sys.stderr)
        print("python -m pip install numpy opencv-python-headless", file=sys.stderr)
        print(exc, file=sys.stderr)
        return 2
    if a.command == "doctor":
        print("OpenCV", cv2.__version__, "· NumPy", numpy.__version__)
        for tool in ("ffmpeg", "ffprobe"):
            print(tool, "OK" if shutil.which(tool) else "не найден, нужен для видео")
        return 0
    cv2.setNumThreads(1)
    from cv import optic, compare, media
    # QA and experiment workers already hold the shared execution lock.
    parent = os.environ.get("QA_OUT") or os.environ.get("PB_OUT")
    if parent:
        folder = Path(parent).resolve()
        require(folder.is_dir(), "Нет каталога результатов")
    else:
        folder = output("cv-" + a.command)
    try:
        with (nullcontext() if parent else locked()):
            if a.command == "demo":
                from cv.demo import demo
                demo(folder)
                return 0
            if a.command == "extract":
                print(media.extract(a.video, folder / "frames"))
                return 0
            if a.command == "flow":
                optic.analyze(folder, a.source, fps=a.fps, before=a.before, loop=a.loop,
                              roi=a.roi, background=a.background, watch=a.watch, embed=a.embed)
                return 0
            if a.command == "still":
                return compare.still(folder, a.before, a.after, a.roi, a.mask,
                                     a.tolerance, a.max_percent, a.embed)
            compare.surface(folder, a.before, a.after, a.roi, a.mask, a.depth, a.normals, a.embed)
    except (cv2.error, ValueError, KeyError, TypeError, IndexError, OSError, OverflowError, EOFError) as exc:
        print("CV:", exc, file=sys.stderr)
        return 2
    return 0
