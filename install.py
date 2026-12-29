#!/usr/bin/env python3
"""Install selected modules from a trusted unpacked Agent Playbook release."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
HOME = ".agent-playbook"


def read(path):
    return json.loads(path.read_text("utf-8-sig"))


def digest(data):
    return hashlib.sha256(data).hexdigest()


def safe(root, name):
    p = Path(name)
    if p.is_absolute() or p.drive or ".." in p.parts or not p.parts:
        raise ValueError(f"Недопустимый путь {name}")
    out = root / p
    if out.resolve() != out or not out.resolve().is_relative_to(root):
        raise ValueError(f"Перенаправление пути {name}")
    return out


def location(rel):
    if rel.startswith("skills/"):
        return ".agents/" + rel
    return HOME + "/" + rel


def replace(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        tmp = Path(out.name)
        out.write(data)
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", type=Path)
    select = parser.add_mutually_exclusive_group()
    select.add_argument("--modules", nargs="+")
    select.add_argument("--profile", type=Path)
    parser.add_argument("--apply", action="store_true", help="Apply a clean plan")
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--doctor", action="store_true")
    args = parser.parse_args()
    release = read(HERE / "modules.json")
    catalog = release["modules"]
    interactive = not any([args.modules, args.profile, args.doctor, args.list])
    if interactive or args.list:
        for i, (k, item) in enumerate(catalog.items(), 1):
            print(f"{i}. {k:12} {item['title']} ({len(item['skills'])})")
            if item.get("requires"):
                print(" "*6 + item["requires"])
        if args.list:
            return 0
    dest = args.target or input("Корень проекта (существующая папка): ").strip().strip('"')
    if not dest:
        raise ValueError("Нет папки проекта")
    root = Path(dest).expanduser().resolve()
    if not root.is_dir() or root == HERE:
        raise ValueError("Выберите существующий проект, отдельно от распакованного набора")
    receipt = safe(root, HOME + "/installed.json")
    previous = read(receipt) if receipt.exists() else {"modules": [], "files": {}}
    if args.doctor:
        if not receipt.is_file():
            raise ValueError("Набор ещё не установлен")
        changed = []
        for name, checksum in previous["files"].items():
            path = safe(root, name)
            if not path.is_file() or digest(path.read_bytes()) != checksum:
                changed.append(name)
        print("Модули:", ", ".join(previous["modules"]))
        print("Изменено или отсутствует:", len(changed), *changed)
        return int(bool(changed))
    if interactive:
        chosen = input("Номера или имена через пробел, all — все: ").replace(",", " ").split()
    elif args.profile:
        chosen = read(args.profile)["modules"]
    else:
        chosen = args.modules
    if not isinstance(chosen, list) or not chosen:
        raise ValueError("Выберите хотя бы один модуль")
    def module(k):
        if not isinstance(k, str):
            raise ValueError("Ожидалось имя модуля")
        k = k.lower()
        if k.isdigit() and 1 <= int(k) <= len(catalog):
            k = list(catalog)[int(k) - 1]
        if k not in catalog:
            raise ValueError("Нет модуля " + k)
        return k
    selected = set(catalog if chosen == ["all"] else map(module, chosen))
    # Keep previously installed modules on the same release as their shared runtime.
    selected.update(module(k) for k in previous["modules"])
    print("Agent Playbook",release["version"])
    for key in catalog:
        if key in selected and catalog[key].get("requires"):
            print(key, "·",catalog[key]["requires"])
    if "cv" in selected:
        print("CV · Для измерений нужны NumPy и OpenCV. Для чтения видео нужны FFmpeg и ffprobe.")
        print("Проверка после установки: python .agent-playbook/playbook.py cv doctor")
        print("Инструкция: .agent-playbook/modules/cv.md. Зависимости не устанавливаются автоматически.")
    pending, conflicts, files = [], [], dict(previous["files"])
    names = list(release["shared"])
    for key in selected:
        names += catalog[key]["files"]
    print("Состав:", ", ".join(k for k in catalog if k in selected))
    for rel in sorted(set(names)):
        data = safe(HERE, rel).read_bytes()
        if digest(data) != release["checksums"][rel]:
            raise ValueError("Файл в дистрибутиве изменён: " + rel)
        name = location(rel)
        path = safe(root, name)
        current = path.read_bytes() if path.exists() else None
        if current != data:
            if current is not None and digest(current) != files.get(name):
                conflicts.append(name)
                continue
            print("+" if current is None else "~", name)
            pending.append((path, current, data))
        files[name] = digest(data)
    if conflicts:
        print("Конфликт. Запись отменена. Сравните вручную:", *conflicts, sep="\n")
        return 2
    record = {"version": release["version"], "modules": [k for k in catalog if k in selected], "files": files}
    raw = (json.dumps(record, ensure_ascii=False, indent=2, sort_keys=False) + "\n").encode()
    old = receipt.read_bytes() if receipt.exists() else None
    if raw != old:
        pending.append((receipt, old, raw))
    print("Файлов к записи:", len(pending))
    if not pending:
        return 0
    if not args.apply and not (interactive and input("Установить? [да/y] ").lower().strip() in {"да","y","yes"}):
        print("Предпросмотр. Для записи повторите с --apply.")
        return 0
    done = []
    try:
        for path, original, new in pending:
            safe(root, str(path.relative_to(root)))
            if (path.read_bytes() if path.exists() else None) != original:
                raise ValueError("Изменилось во время установки: " + str(path))
            replace(path, new)
            done.append((path, original, new))
    except (Exception, KeyboardInterrupt):
        for path, original, new in reversed(done):
            if path.is_file() and path.read_bytes() == new:
                if original is None:
                    path.unlink()
                else:
                    replace(path, original)
        raise
    print("Готово. Из корня проекта: python .agent-playbook/playbook.py")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, EOFError, KeyError, ValueError, TypeError) as e:
        print("Installer:", e, file=sys.stderr)
        sys.exit(2)
