"""Matched RGBA diff, connected regions and screen-space surface evidence."""
import numpy as np
import cv2
from .media import image, rectangle, report, write_image
from modules.common import require


def binary(path):
    a = image(path)
    return (cv2.cvtColor(a, cv2.COLOR_BGRA2GRAY)>127) & (a[:,:,3]>0)


def selection(shape, roi, mask):
    keep = np.zeros(shape,bool)
    keep[rectangle(roi,shape)] = True
    if mask:
        domain = binary(mask)
        require(domain.shape==shape,"Размер маски не совпадает")
        keep &= domain
    require(keep.any(),"Область проверки пуста")
    return keep


def still(folder, before, after, roi=None, mask=None, tolerance=0, max_percent=None, embed=False):
    require(0<=tolerance<=255 and (max_percent is None or 0<=max_percent<=100),"Проверьте допуск и порог")
    a,b = image(before),image(after)
    require(a.shape==b.shape,"Сначала выровняйте размер кадров")
    keep = selection(a.shape[:2],roi,mask)
    delta = cv2.absdiff(a,b).max(axis=2)
    delta[~keep] = 0
    changed = (delta>tolerance).astype(np.uint8)
    count = int(changed.sum())
    checked = int(keep.sum())
    percent = 100*count/checked
    _,_,stats,_ = cv2.connectedComponentsWithStats(changed,connectivity=8)
    regions = sorted(stats[1:].tolist(),key=lambda v:-v[4])
    result = None if max_percent is None else percent<=max_percent
    data = dict(kind="still",size=[a.shape[1],a.shape[0]],roi=roi,masked=bool(mask),
                opencv=cv2.__version__,tolerance=tolerance,limit=max_percent,passed=result,
                changed=count,checked=checked,percent=percent,peak=int(delta.max()),regions=regions)
    heat = cv2.applyColorMap(delta,cv2.COLORMAP_INFERNO)
    heat[changed==0] = 0
    pics = [write_image(folder,n+".png",im,embed) for n,im in
            (("before",a),("after",b),("diff",heat),("selection",keep.astype(np.uint8)*255))]
    report(folder,"still",data,pics)
    print(f"RGBA {count}/{checked} ({percent:.6f}%)", "REVIEW" if result is None else "PASS" if result else "FAIL")
    return int(result is False)


def stats(values):
    if values.size==0:
        return None
    return dict(mean=round(float(values.mean()),6),p95=round(float(np.percentile(values,95)),6),
                maximum=round(float(values.max()),6),count=int(values.size))


def contour_distance(a,b):
    if not a.any() or not b.any():
        return None
    def edge(m):
        return m & ~cv2.erode(m.astype(np.uint8),np.ones((3,3),np.uint8),borderValue=0).astype(bool)
    ea,eb = edge(a),edge(b)
    def distances(src,dst):
        return cv2.distanceTransform((~dst).astype(np.uint8),cv2.DIST_L2,cv2.DIST_MASK_PRECISE)[src]
    return stats(np.concatenate([distances(ea,eb),distances(eb,ea)]))


def fields(paths, shape):
    result=[]
    for path in paths:
        require(path.suffix.lower()==".npy","Нужны массивы .npy")
        a=np.load(path,allow_pickle=False)
        require(isinstance(a,np.ndarray) and a.shape==shape and a.dtype.kind in "fiu",
                "Размер или тип массива не совпадает")
        result.append(a.astype(np.float64))
    return result


def surface(folder, before, after, roi=None, mask=None, depth=None, normals=None, embed=False):
    a,b = binary(before),binary(after)
    require(a.shape==b.shape,"Силуэты разного размера")
    keep = selection(a.shape,roi,mask)
    a &= keep
    b &= keep
    both = a & b
    union = int((a|b).sum())
    require(union,"Оба силуэта пусты")
    data = dict(kind="surface",size=list(a.shape[::-1]),roi=roi,masked=bool(mask),
                opencv=cv2.__version__,iou=round(int(both.sum())/union,7),
                overlap=int(both.sum()),union=union,contour_px=contour_distance(a,b))
    if depth:
        x,y=fields(depth,a.shape)
        valid = both & np.isfinite(x) & np.isfinite(y)
        data["depth_delta"] = stats(np.abs(x[valid]-y[valid]))
    if normals:
        x,y=fields(normals,(*a.shape,3))
        valid = both & np.isfinite(x).all(axis=2) & np.isfinite(y).all(axis=2)
        lengths = np.linalg.norm(x,axis=2)*np.linalg.norm(y,axis=2)
        valid &= (lengths>0) & np.isfinite(lengths)
        cosine = (x[valid]*y[valid]).sum(axis=1)/lengths[valid]
        data["normal_deg"] = stats(np.degrees(np.arccos(np.clip(cosine,-1,1))))
    overlay = np.zeros((*a.shape,3),np.uint8)
    overlay[both] = (170,186,180)
    overlay[a & ~b] = (55,110,255)
    overlay[b & ~a] = (175,220,35)
    pics = [write_image(folder,n+".png",im,embed) for n,im in
            (("before",a.astype(np.uint8)*255),("after",b.astype(np.uint8)*255),
             ("diff",overlay),("selection",keep.astype(np.uint8)*255))]
    report(folder,"surface",data,pics)
    return data
