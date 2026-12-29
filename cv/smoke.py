"""One deterministic, single-threaded synthetic control. Run as python -m cv.smoke."""
from pathlib import Path
from tempfile import TemporaryDirectory
import cv2
import numpy as np
from .demo import demo
from .optic import measure
from modules.common import load


def check(root):
    flow = load(root/"flow/flow.json")
    rows = {r["frame"]:r for r in flow["samples"]}
    assert len(rows)==14 and len(flow["loop"]["vectors"])>0
    assert abs(rows[1]["median_xy_px"][0]-5)<.35
    assert abs(rows[1]["fit"]["center_xy"][0])<.3
    assert rows[7]["duplicate"] and rows[7]["speed"]==0
    assert "возможная вспышка" in rows[10]["flags"]
    assert rows[14]["progress"]==1 and rows[8]["speed"]==240
    assert flow["comparison"]["peak_frame"]==10
    assert flow["comparison"]["max_world_delta"]["anchor"]==.05
    assert load(root/"still/still.json")["changed"]>0
    surface = load(root/"surface/surface.json")
    assert 0<surface["iou"]<1 and surface["contour_px"]["p95"]>0
    assert abs(surface["depth_delta"]["mean"]-.06)<.001
    assert 5<surface["normal_deg"]["mean"]<6
    for name in ("flow","still","surface"):
        content=(root/name/(name+".html")).read_text("utf8")
        assert "data:image/png;base64," in content and "/*CV_DATA*/" not in content
    flat = np.zeros((24,32),np.uint8)
    weak = measure(flat,flat,None,None)
    assert weak["tracks"]==0 and weak["residual_p90_px"] is None and "fit" not in weak
    print("CV smoke OK")


def main():
    cv2.setNumThreads(1)
    with TemporaryDirectory() as tmp:
        root=Path(tmp)
        demo(root)
        check(root)


if __name__=="__main__":
    main()
