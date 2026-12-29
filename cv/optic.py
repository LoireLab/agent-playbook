"""Local Lucas–Kanade motion, background fit and matched-sequence review."""
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from modules.cv import main
    sys.exit(main(["flow", *sys.argv[1:]]))

import math
from tempfile import TemporaryDirectory
import cv2
import numpy as np

from modules.common import require
from .media import image, rectangle, report, sequence, write_image


def track(a, b, area):
    """Round-trip validation. Coordinates remain in the original viewport."""
    mask = np.zeros(a.shape, np.uint8)
    mask[area] = 255
    p = cv2.goodFeaturesToTrack(a, 500, .01, 8, mask=mask)
    if p is None:
        return np.empty((0,2)), np.empty((0,2))
    q, ok, _ = cv2.calcOpticalFlowPyrLK(a, b, p, None)
    back, valid, _ = cv2.calcOpticalFlowPyrLK(b, a, q, None)
    keep = (ok & valid).ravel().astype(bool)
    keep &= np.linalg.norm((p-back)[:,0], axis=1) <= 1
    keep &= ((q[:,0] >= 0) & (q[:,0] < a.shape[::-1])).all(axis=1)
    for axis,sl in enumerate(reversed(area)):
        keep &= (q[:,0,axis] >= sl.start) & (q[:,0,axis] < sl.stop)
    return p[keep,0],q[keep,0]


def p90(v):
    return round(float(np.percentile(np.linalg.norm(v,axis=1),90)),3)


def measure(a, b, roi, background, subject=None):
    area = rectangle(roi,a.shape)
    diff = cv2.absdiff(a[area],b[area])
    p,q = track(a,b,area)
    row = dict(tracks=len(p), residual_p90_px=None, luma=round(cv2.mean(diff)[0],3),
               brightness_step=round(cv2.mean(b[area])[0]-cv2.mean(a[area])[0],3),
               duplicate=cv2.countNonZero(diff)==0, flags=[])
    if len(p)>=10:
        delta = q-p
        shift = np.median(delta,axis=0)
        row.update(median_xy_px=[round(float(x),3) for x in shift],
                   residual_p90_px=p90(delta-shift))
    row["vectors"] = np.stack((p,q),axis=1).astype(float).round(1).tolist()
    # A separate background region prevents a moving control from becoming the camera model.
    if roi and not background:
        # An isolated UI crop does not provide an independent background.
        u,v = p[:0],q[:0]
    elif background:
        u,v = track(a,b,rectangle(background,a.shape))
    else:
        u,v = p,q
        if subject and not roi:
            coords = np.array([pt[:2] for pt in subject.values() if visible(pt,a.shape)])
            if len(coords):
                outside = ((p < coords.min(0)-20) | (p > coords.max(0)+20)).any(axis=1)
                u,v = p[outside],q[outside]
    row["candidates"] = len(u)
    if len(u)>=10:
        m, mask = cv2.estimateAffinePartial2D(u, v, method=cv2.RANSAC)
        if m is not None and mask is not None and mask.sum() >= max(10,len(u)*.5):
            residual = q - (p @ m[:,:2].T + m[:,2])
            center = np.array(a.shape[::-1])/2
            row["fit"] = dict(inliers=int(mask.sum()),candidates=len(u),
                angle_deg=round(math.degrees(math.atan2(m[1,0],m[0,0])),4),
                scale=round(math.hypot(*m[:,0]),5),xy=m[:,2].round(3).tolist(),
                center_xy=(m[:,:2]@center + m[:,2]-center).round(3).tolist(),
                p90_px=p90(residual) if len(p)>=10 else None)
            row["fit_px"] = row["fit"]["p90_px"]
    return row


def visible(pt, shape):
    return pt is not None and 0<=pt[0]<shape[1] and 0<=pt[1]<shape[0]


def landmarks(row, poses, shape, times, watch):
    i = row["frame"]
    dt = times[i]-times[i-1]
    row["points"] = {}
    for name,pt in poses[i].items():
        prev = poses[i-1][name]
        item = {"px_s":None,"px_s2":None}
        if visible(pt,shape) and visible(prev,shape):
            vel = np.subtract(pt[:2],prev[:2])/dt
            item["px_s"] = round(float(np.linalg.norm(vel)),3)
            if i>=row["shot"]+2 and visible(poses[i-2][name],shape):
                dt0 = times[i-1]-times[i-2]
                v0 = np.subtract(prev[:2],poses[i-2][name][:2])/dt0
                item["px_s2"] = round(float(np.linalg.norm(vel-v0))*2/(dt0+dt),3)
        if pt and prev and len(pt)==5:
            item["world_step"] = round(math.dist(pt[2:],prev[2:]),6)
        row["points"][name] = item
    if watch:
        item = row["points"][watch]
        row.update(speed=item["px_s"],acceleration=item["px_s2"])


def summarize(rows, roi):
    if roi and all("median_xy_px" in r for r in rows):
        travel = np.cumsum([r["median_xy_px"] for r in rows],axis=0)
        net = travel[-1]
        if np.linalg.norm(net)>=2:
            for row,ratio in zip(rows,travel@net/(net@net)):
                row["progress"] = round(float(ratio),5)
    for j,r in enumerate(rows):
        if r["duplicate"]:
            r["flags"].append("повтор яркости")
        if j:
            a,b = rows[j-1]["brightness_step"],r["brightness_step"]
            if a*b<0 and min(abs(a),abs(b))>=25 and abs(a+b)<10:
                rows[j-1]["flags"].append("возможная вспышка")
        neighbors = rows[max(0,j-4):j]+rows[j+1:j+5]
        near = [n["luma"] for n in neighbors]
        if len(near)>=3 and r["luma"]>max(12,4*np.median(near)):
            r["flags"].append("резкая смена")
        acc = [n["acceleration"] for n in neighbors if n.get("acceleration") is not None]
        if len(acc)>=4 and (r.get("acceleration") or 0)>max(2/r["dt_s"]**2,5*np.median(acc)):
            r["flags"].append("скачок ускорения")
    peaks = {}
    for k in ("luma","residual_p90_px","fit_px","speed","acceleration","baseline_luma"):
        valid = [r for r in rows if r.get(k) is not None]
        if valid:
            best = max(valid,key=lambda r:r[k])
            peaks[k] = {"frame":best["frame"],"value":best[k]}
    return peaks


def analyze(folder, source, *, fps=None, before=None, loop=False, roi=None, background=None,
            watch=None, embed=False):
    source = Path(source)
    before = Path(before) if before else None
    require(not before or source.resolve()!=before.resolve(),"Нужен отдельный эталон")
    with TemporaryDirectory(prefix="cv-") as temp:
        seq = sequence(source,Path(temp)/"current",fps)
        ref = sequence(before,Path(temp)/"baseline",fps) if before else None
        files,times,cuts,poses = (seq[k] for k in ("files","times","cuts","points"))
        if ref:
            require(ref["cuts"]==cuts and ref["scene"]==seq["scene"] and len(ref["files"])==len(files)
                    and all(abs(a-b)<.00001 for a,b in zip(times,ref["times"])),
                    "У эталона отличаются сцена, время, число кадров или монтаж")
        require(not loop or len(cuts)==1,"Для петли нужен один непрерывный план")
        require(not watch or poses and watch in poses[0],"Нет указанной точки в landmarks.json")
        starts = {c["frame"] for c in cuts}
        data = dict(kind="flow",opencv=cv2.__version__,fps=seq["fps"],frames=len(files),times=times,
                    cuts=cuts,roi=roi,background=background,watch=watch,samples=[],peaks={})
        if poses:
            data["landmarks"] = poses
        rows = data["samples"]
        pictures = []
        differences = []
        world = {}
        for i,path in enumerate(files):
            color = image(path)
            gray = cv2.cvtColor(color,cv2.COLOR_BGRA2GRAY)
            if i==0:
                shape = gray.shape
                region = rectangle(roi,shape)
                data["size"] = list(shape[::-1])
                first = gray
            require(shape==gray.shape,f"Изменился размер кадра {i}")
            pic = {"current":write_image(folder,f"frame-{i:04d}.png",color,embed)}
            if ref:
                old = image(ref["files"][i])
                require(old.shape==color.shape,f"Размер эталона не совпадает в кадре {i}")
                prevgray = cv2.cvtColor(old,cv2.COLOR_BGRA2GRAY)
                delta = cv2.absdiff(prevgray[region],gray[region])
                differences.append(round(cv2.mean(delta)[0],4))
                heat = np.zeros((*shape,3),np.uint8)
                heat[region] = cv2.applyColorMap(delta,cv2.COLORMAP_INFERNO)
                pic.update(before=write_image(folder,f"before-{i:04d}.png",old,embed),
                           heat=write_image(folder,f"diff-{i:04d}.png",heat,embed))
                if poses and ref["points"]:
                    other = ref["points"][i]
                    require(poses[i].keys()==other.keys(),"Точки эталона отличаются")
                    for key,pt in poses[i].items():
                        if pt and other[key] and len(pt)==len(other[key])==5:
                            world[key] = max(world.get(key,0),round(math.dist(pt[2:],other[key][2:]),6))
            pictures.append(pic)
            if i in starts:
                start = i
            else:
                row = measure(previous,gray,roi,background,poses[i-1] if poses else None)
                row.update(frame=i,prev=i-1,shot=start,playback_s=times[i],dt_s=times[i]-times[i-1])
                if poses:
                    landmarks(row,poses,shape,times,watch)
                if ref:
                    row["baseline_luma"] = differences[i]
                rows.append(row)
            previous = gray
        require(rows,"Нет смежных кадров внутри плана")
        for start in sorted(starts):
            shot = [r for r in rows if r["shot"]==start]
            if shot:
                data["peaks"][start] = summarize(shot,roi)
        if loop:
            seam = measure(previous,first,roi,background,poses[-1] if poses else None)
            seam.update(frame=0,prev=len(files)-1,shot=0,playback_s=0,
                        typical_luma=round(float(np.median([r["luma"] for r in rows])),3))
            data["loop"] = seam
        if ref:
            data["comparison"] = dict(peak_frame=int(np.argmax(differences)),peak_luma=max(differences),
                mean_luma=round(float(np.mean(differences)),4),values=differences,max_world_delta=world)
        report(folder,"flow",data,pictures)
        return data
