"""Project-neutral entry point. Run from the target project root."""
import importlib
import json
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
base = Path(__file__).resolve().parent
tools = {"core": "core", "agents": "agents", "review": "review-deck/deck.mjs",
         "qa": "qa/qa.py", "lab": "lab", "visual": "visual", "perf": "performance",
         "knowledge": "knowledge", "dashboard": "dashboard", "doctor": "doctor", "cv": "cv",
         "sound": "sound", "audio": "audio", "blender": "blender", "rig": "rig", "ai": "ai",
         "efficiency": "efficiency", "inspect": "inspect", "director": "director", "workspace": "workspace", "automation": "automation"}


def main(args):
    installed = {k: v for k, v in tools.items()
                 if (base / (v if "/" in v else "modules/" + v + ".py")).is_file()}
    if not args or args[0] in ["-h", "--help"]:
        print("Agent Playbook ·", " | ".join(installed))
        print("python playbook.py <command> --help")
        if (base / "installed.json").exists():
            print("Установлено:", *json.loads((base / "installed.json").read_text("utf8"))["modules"])
        return 0
    if args[0] not in installed:
        raise ValueError("Нет команды или модуля: " + args[0])
    entry = installed[args[0]]
    if "/" in entry:
        return subprocess.call([sys.executable if entry.endswith(".py") else "node", str(base / entry), *args[1:]])
    return importlib.import_module("modules." + entry).main(args[1:]) or 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError, ImportError) as e:
        sys.exit("Playbook: " + str(e))
    except KeyboardInterrupt:
        sys.exit(130)
