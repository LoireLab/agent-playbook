"""Interprocess file lock. OS releases on exit, even after an interrupted run."""
from contextlib import contextmanager
from pathlib import Path
import os


@contextmanager
def locked(path=None):
    path = path or (Path(os.environ.get("PLAYBOOK_LOCK_DIR", Path.home() / ".agent-playbook-locks")) / "heavy.lock")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as stream:
        stream.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as e:
            raise BlockingIOError("Занято другой проверкой: " + str(path)) from e
        yield
