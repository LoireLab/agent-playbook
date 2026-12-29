"""Call from an existing pre-commit hook. Advisory only."""
from pathlib import Path
import subprocess
import sys

cli = Path(__file__).resolve().parents[1]/"playbook.py"
result = subprocess.call([sys.executable,str(cli),"automation","risk","--staged"])
if result:
    print("Не удалось получить подсказку. Проверьте diff вручную.",file=sys.stderr)
