import csv

ORDERS = [(1, "paid"), (2, "paid"), (3, "cancelled")]


def export(path, status):
    with path.open("w", encoding="utf8", newline="") as f:
        out = csv.writer(f)
        out.writerow(["id", "status"])
        for number, state in ORDERS:
            if status is None or status == state:
                out.writerow([number, state])
