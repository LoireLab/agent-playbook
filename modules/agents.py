"""One local worktree per task. No automatic merging, publishing or deletion."""
import argparse
from pathlib import Path
import re
from .common import git, require, load, save, locked, stamp


def overlap(a, b):
    return any(x == y or x in y.parents or y in x.parents for x in a for y in b)


def packet(folder, data):
    intro = f"""# {data['goal']}

База Git — {data['base']}. Область работы — {', '.join(data['paths'])}.
Условие приёмки — {data['accept']}.
"""
    prompts = {
        "author": "Проверь вход и потребителей. Внеси минимальную полную правку в своём рабочем дереве. Верни SHA и команды проверок.",
        "reviewer": "Только чтение. Самостоятельно выведи ожидаемое поведение из требований. Проверь diff и соседние пути. Для каждой находки укажи вход, место, последствие и контрпример.",
        "tester": "До чтения решения получи ожидаемый ответ для контрольного входа. Проверь результат на точном SHA, старую версию и соседний сценарий. Запиши пропуски.",
        "judge": "Отдельно получи отчёты рецензента и тестировщика. Проверь каждую претензию по фактам. Верни подтверждено, было раньше, опровергнуто или мало данных. Код не меняй.",
    }
    for role, text in prompts.items():
        save(folder / (role + ".md"), intro + "\n" + text + "\n", new=True)


def main(args):
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="op", required=True)
    add = sub.add_parser("start")
    add.add_argument("name")
    for option in ("owner", "goal", "accept"):
        add.add_argument("--" + option, required=True)
    add.add_argument("--paths", nargs="+", required=True)
    add.add_argument("--after", nargs="*", default=[])
    add.add_argument("--base", default="HEAD")
    sub.add_parser("status")
    done = sub.add_parser("finish")
    done.add_argument("name")
    done.add_argument("--evidence", required=True)
    done.add_argument("--review", required=True)
    a = p.parse_args(args)
    root = Path(git("rev-parse", "--show-toplevel")).resolve()
    state = Path(git("rev-parse", "--git-common-dir")).resolve() / "playbook-tasks"
    with locked(state / "tasks.lock"):
        tasks = {f.parent.name: load(f) for f in state.glob("*/task.json")}
        if a.op == "status":
            if not tasks:
                print("Нет задач")
            for name, row in tasks.items():
                print(name, row["status"], row["owner"], *row["paths"], row["tree"])
            return
        require(re.fullmatch("[a-z][a-z0-9-]{0,48}", a.name), "Use a short lowercase task name")
        folder = state / a.name
        if a.op == "start":
            require(all(s.strip() for s in (a.owner,a.goal,a.accept)), "Describe the owner, goal and acceptance")
            require(not folder.exists(), "Name already taken")
            paths = [Path(x) for x in a.paths]
            require(all(not f.drive and not f.is_absolute() and ".." not in f.parts and f.parts and ".git" not in f.parts for f in paths),
                    "Use project-relative paths")
            base = git("rev-parse", "--verify", "--end-of-options", a.base + "^{commit}")
            for dep in a.after:
                require(dep in tasks and tasks[dep]["status"] == "ready", "Dependency not ready: " + dep)
                sha = tasks[dep]["tested"]
                require(git("merge-base", sha, base) == sha, "Base lacks dependency: " + dep)
            for name, row in tasks.items():
                require(row["status"] == "ready" or not overlap(paths, list(map(Path, row["paths"]))),
                        "Overlapping active task: " + name)
            tree = root.parent / (root.name + "-task-" + a.name)
            require(not tree.exists(), "Working directory already exists")
            git("worktree", "add", "-b", "playbook/" + a.name, str(tree), base)
            row = dict(name=a.name, owner=a.owner, goal=a.goal, accept=a.accept, after=a.after,
                       paths=[f.as_posix() for f in paths], status="working", base=base,
                       tree=str(tree), started=stamp())
            save(folder / "task.json", row, new=True)
            packet(folder, row)
            print("Worktree:", tree)
            print("Briefs:", folder)
        else:
            require(a.name in tasks, "No task")
            row = tasks[a.name]
            tree = Path(row["tree"])
            require(row["status"] == "working" and git("branch", "--show-current", cwd=tree) == "playbook/" + a.name,
                    "Not the assigned working branch")
            require(not git("status", "--porcelain", cwd=tree), "Commit the task changes first")
            sha = git("rev-parse", "HEAD", cwd=tree)
            require(git("merge-base", row["base"], sha, cwd=tree) == row["base"], "Base changed")
            files = git("diff", "--name-only", "--no-renames", "-z", row["base"], sha, cwd=tree).strip("\0").split("\0")
            outside = [f for f in files if f and not any(Path(f) == Path(x) or Path(x) in Path(f).parents for x in row["paths"])]
            require(not outside, "Files outside scope: " + str(outside))
            require(a.evidence.strip() and a.review.strip(), "Record actual evidence and review status")
            row.update(status="ready", tested=sha, evidence=a.evidence, review=a.review, finished=stamp())
            save(folder / "task.json", row)
            print("Ready for integration, not merged:", sha)
