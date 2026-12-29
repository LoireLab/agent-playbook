import csv
import json
import os
from pathlib import Path
import sys
from orders import export

case = sys.argv[1]
if case == "labels":
    labels = json.loads(Path("demo/labels.json").read_text(encoding="utf-8-sig"))
    for key in ["export", "clear", "paid", "cancelled"]:
        if not labels[key].strip():
            sys.exit("Empty label: " + key)
        print(key, labels[key])
    if labels["export"] == labels["clear"]:
        sys.exit("Ambiguous actions")
else:
    status, expected = {"filtered": ("paid", [1, 2]), "empty": ("pending", []), "all": (None, [1, 2, 3])}[case]
    path = Path(os.environ["QA_OUT"]) / "orders.csv"
    export(path, status)
    with path.open(encoding="utf8", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != ["id", "status"]:
            sys.exit("Unexpected columns")
        actual = [int(row["id"]) for row in reader]
    print(f"Expected {expected}, got {actual}")
    if expected != actual:
        sys.exit("Unexpected order IDs")
print("OK", case)
