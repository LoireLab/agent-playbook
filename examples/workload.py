"""Synthetic workload. A shared directory connects clients of one test only."""
import json
import os
import time
from pathlib import Path

folder = Path(os.environ["PB_OUT"])
request = json.loads(Path(os.environ["PB_INPUT"]).read_text("utf8"))
n = request["params"]["size"]
role = request["role"]
start = time.monotonic()
Path(os.environ["PB_PROFILE"], "identity.txt").write_text(role, encoding="utf8")
shared = Path(os.environ["PB_GROUP"])
(shared / ("ready-" + folder.name)).touch()
while len(list(shared.glob("ready-*"))) != 2:
    if time.monotonic()-start>5:
        raise TimeoutError("Second client did not join")
    time.sleep(.02)
with (folder / "events.jsonl").open("w", encoding="utf8") as events:
    for i in range(4):
        count = (i + 1) * n // 4
        value = sum(range(count))
        print(json.dumps({"сек":round(time.monotonic()-start,4),"rows":count,"sum":value}),file=events,flush=True)
        time.sleep(.04)
if value != n * (n - 1) // 2:
    raise ValueError("Unexpected sum")
(folder / "result.json").write_text(json.dumps({"answer":value,"metrics":{"rows":n}}),encoding="utf8")
print("DONE")
