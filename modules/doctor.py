"""Check selected files, local links, configuration and available runtimes."""
import argparse
import hashlib
import importlib.util
from pathlib import Path
import re
import shutil
import subprocess
import sys
from .common import BASE, CREATE, load, read, report, output


def main(args):
    argparse.ArgumentParser(description=__doc__).parse_args(args)
    installed = BASE / "installed.json"
    checks = []
    if installed.exists():
        receipt = load(installed)
        root, files = BASE.parent, receipt["files"]
        modules = receipt["modules"]
    else:
        receipt = load(BASE / "modules.json")
        root, files = BASE, receipt["checksums"]
        modules = list(receipt["modules"])
    for name, sha in files.items():
        path = root / name
        valid = path.resolve().is_relative_to(root) and path.is_file()
        result = "OK" if valid and hashlib.sha256(path.read_bytes()).hexdigest() == sha else "DRIFT"
        if valid and path.suffix == ".md":
            text = read(path)
            if name.endswith("SKILL.md") and (not text.startswith("---\nname: " + path.parent.name +
                    "\ndescription: ") or "\n---\n" not in text):
                result = "HEADER"
            for dest in re.findall(r"\]\(([^)#\s]+)", text):
                if re.match(r"\w+:", dest):
                    continue
                link = (path.parent / dest).resolve()
                if not link.is_relative_to(root) or not link.exists():
                    checks.append({"Файл": name, "Статус": "LINK", "Детали": dest})
        checks.append({"Файл": name, "Статус": result})
    checks.append({"Файл": "Python", "Статус": "OK" if sys.version_info >= (3, 11) else "VERSION",
                   "Детали": sys.version.split()[0]})
    for tool, need, use in [("git", (2,30), "ветки и очередь"), ("node", (20,0), "сборка карточек"),
                            ("ffmpeg", (0,0), "видео"), ("PIL", None, "декодирование изображений"),
                            ("psutil", None, "RSS"), *([("cv2", None, "CV · OpenCV"), ("numpy", None, "CV · NumPy"),
                             ("ffprobe", (0,0), "CV · метки видео")] if "cv" in modules else [])]:
        info, result = use, "OPTIONAL"
        if need is None:
            if importlib.util.find_spec(tool):
                result = "OK"
        elif exe := shutil.which(tool):
            try:
                line = subprocess.check_output([exe, "-version" if tool in ("ffmpeg", "ffprobe") else "--version"],
                        stderr=subprocess.STDOUT, timeout=8, creationflags=CREATE).decode(errors="replace").splitlines()[0]
                info = use + " · " + line[:100]
                match = re.search(r"(\d+)\.(\d+)", line)
                if tool in ("ffmpeg", "ffprobe") or match and tuple(map(int, match.groups())) >= need:
                    result = "OK"
                else:
                    info += " · требуется %s.%s+" % need
            except (OSError, subprocess.SubprocessError, IndexError):
                info += " · не удалось прочесть версию"
        checks.append({"Файл": tool, "Статус": result, "Детали": info})
    for mod, tool, purpose in [
            ("blender", "blender", "Съёмка GLB, можно задать --exe"),
            ("automation","playwright","Для проверки страницы нужен также Chromium или --channel chrome / msedge"),
            ("director","ffprobe","Длительность записи"), ("sound","ffprobe","Параметры аудио"),
            ("audio","ffprobe","Параметры экспорта")]:
        if mod in modules:
            found = importlib.util.find_spec(tool) if tool=="playwright" else shutil.which(tool)
            checks.append({"Файл":mod+" · "+tool,"Статус":"OK" if found else "OPTIONAL","Детали":purpose})
    if "qa" in modules:
        result, info = "OPTIONAL", "Создайте конфигурацию в корне проекта"
        if Path("qa.json").is_file():
            try:
                from qa.qa import config
                c = config(Path.cwd())
                result, info = "OK", c["project"]
            except (OSError, ValueError, KeyError, TypeError) as e:
                result, info = "CONFIG", str(e)
        checks.append({"Файл":"qa.json", "Статус":result, "Детали":info})
    broken = [c for c in checks if c["Статус"] not in ("OK", "OPTIONAL")]
    for row in broken:
        print(row)
    report(output("doctor"), "Диагностика установки", checks,
           f"Версия {receipt['version']} · {', '.join(modules)}. Проблемы: {len(broken)}. OPTIONAL — проверьте доступность для своих сценариев.")
    return int(bool(broken))
