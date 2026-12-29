"""Synthetic repeated allocation inside ONE process. Compares release and retention."""
import json
import os
from pathlib import Path
import time
import tracemalloc

params = json.loads(Path(os.environ["PB_INPUT"]).read_text("utf8"))["params"]
out = Path(os.environ["PB_OUT"])
held = []
samples = []
start = time.monotonic()
tracemalloc.start()
with (out / "events.jsonl").open("w", encoding="utf8") as stream:
    for i in range(1, 21):
        tracemalloc.reset_peak()
        buf = bytearray(256 * 1024)
        if params["retain"]:
            held.append(buf)
        del buf
        current, peak = tracemalloc.get_traced_memory()
        samples.append(current)
        print(json.dumps({"сек":round(time.monotonic()-start,5), "Цикл":i, "Остаток, КиБ":current/1024,
                          "Пик, КиБ":peak/1024, "Объекты":len(held)}),file=stream,flush=True)
        time.sleep(.015)
(out / "result.json").write_text(json.dumps({"answer":len(held),"metrics":{
    "KiB per cycle after cycle 5":(samples[-1]-samples[4])/15/1024}}),encoding="utf8")
print("DONE")
