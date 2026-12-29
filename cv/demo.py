"""Synthetic controls for motion, RGBA and surface analysis. No downloaded assets."""
import cv2
import numpy as np
from modules.common import save
from . import optic, compare


def png(path, frame):
    path.write_bytes(cv2.imencode(".png",frame)[1].tobytes())


def fixtures(root):
    old,new = root/"baseline",root/"candidate"
    old.mkdir()
    new.mkdir()
    # Structured corners with irregular spacing. The background is constant.
    rng = np.random.default_rng(123)
    base = np.full((218,400,3),(54,44,21),np.uint8)
    for x,y in rng.integers((6,6),(393,211),size=(170,2)):
        cv2.circle(base,(int(x),int(y)),2,(115,98,66),-1)
    tile = np.full((84,112,3),(170,220,91),np.uint8)
    cv2.rectangle(tile,(4,4),(107,79),(55,71,30),2)
    for x,y in rng.integers((10,10),(101,72),size=(62,2)):
        cv2.circle(tile,(int(x),int(y)),3,(70,61,28),-1)
    cv2.rectangle(tile,(41,27),(71,57),(37,50,15),-1)
    cv2.fillConvexPoly(tile,np.array([[52,34],[65,42],[52,50]]),(238,253,220))
    for folder in (old,new):
        save(folder/"cuts.json",{"fps":24,"scene":"demo","cuts":[{"frame":0,"title":"Движение карточки"}]})
        points=[]
        for i in range(15):
            j = 6 if folder==new and i==7 else i
            x,y=38+5*j,67
            frame=base.copy()
            frame[y:y+84,x:x+112]=tile
            if folder==new and i==10:
                frame=cv2.add(frame,np.full_like(frame,40))
            png(folder/f"frame-{i:04d}.png",frame)
            points.append({"anchor":[x+56,y+42,x/100,0,0]})
        save(folder/"landmarks.json",points)
    for name,dx in (("a",0),("b",6)):
        mask=np.zeros((218,400),np.uint8)
        cv2.ellipse(mask,(196+dx,113),(94,64),0,0,360,255,-1)
        cv2.circle(mask,(261+dx,71),42,255,-1)
        if dx:
            cv2.circle(mask,(277,43),21,255,-1)
        png(root/(name+".png"),mask)
        np.save(root/(name+"-depth.npy"),np.full(mask.shape,2+dx/100))
        normals=np.zeros((*mask.shape,3),np.float32)
        normals[:]=[dx/60,0,1]
        np.save(root/(name+"-normals.npy"),normals)
    return old,new


def demo(folder):
    source=folder/"inputs"
    source.mkdir()
    old,new=fixtures(source)
    for kind in ("flow","still","surface"):
        (folder/kind).mkdir()
    optic.analyze(folder/"flow",new,before=old,watch="anchor",roi=[28,58,204,104],
                  background=[0,0,400,56],loop=True,embed=True)
    compare.still(folder/"still",old/"frame-0007.png",new/"frame-0007.png",embed=True)
    def pair(suffix):
        return [source/(name+suffix) for name in ("a","b")]
    compare.surface(folder/"surface",*pair(".png"),depth=pair("-depth.npy"),
                    normals=pair("-normals.npy"),embed=True)
    print("Исходники:",source)
