"""Build a short, local onboarding inventory. No project command is executed."""
import argparse
from pathlib import Path
from .common import report, output, save


def main(args):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("command", choices=["onboard"])
    p.parse_args(args)
    names = ["AGENTS.md","README*","CONTRIBUTING*","docs/*","*.sln*","*.csproj","*.toml",
             "package.json","Makefile","qa.json","go.mod","Cargo.toml","tests/*","src/*"]
    paths = {f for name in names for f in Path(".").glob(name) if not f.is_symlink() and not f.name.startswith(".")}
    folder = output("onboard")
    rows = [{"Путь": f.as_posix(), "Тип": "каталог" if f.is_dir() else "файл"} for f in sorted(paths)]
    save(folder / "BRIEF.md", "# Ориентиры\n\n" + "\n".join("- " + r["Путь"] for r in rows) +
         "\n\nУточните одну цепочку «запрос → требование → реализация → проверка». Сверьте команды по файлам и отдельно укажите, что действительно запускали.\n")
    report(folder, "Первое знакомство", rows, "Обнаруженные входы. Поведение и команды требуют проверки.")
