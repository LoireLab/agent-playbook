"""Create a synthetic click, a minimal triangle and a short silent clip in a new directory."""
import argparse
import json
from pathlib import Path
import struct
import subprocess
import wave


def triangle():
    xyz = struct.pack("<9f",-1,0,0,1,0,0,0,1,0)
    data = dict(asset={"version":"2.0"}, scene=0, scenes=[dict(nodes=[0])], nodes=[dict(mesh=0)],
                meshes=[dict(primitives=[dict(attributes={"POSITION":0})])],
                buffers=[dict(byteLength=len(xyz))], bufferViews=[dict(buffer=0,byteLength=len(xyz))],
                accessors=[dict(bufferView=0,componentType=5126,count=3,type="VEC3",min=[-1,0,0],max=[1,1,0])])
    block = json.dumps(data).encode()
    block += b" "*(-len(block)%4)
    return (struct.pack("<4sIII4s",b"glTF",2,28+len(block)+len(xyz),len(block),b"JSON")+block+
            struct.pack("<I4s",len(xyz),b"BIN\0")+xyz)


def click(file):
    with wave.open(str(file),"wb") as w:
        w.setparams((2,2,48000,0,"NONE",""))
        w.writeframes(b"\0"*4800*4 + struct.pack("<hhhh",12000,10000,-9000,-7000)+b"\0"*19198*4)


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("kind",choices=("audio","model","video"))
    p.add_argument("folder",type=Path)
    a = p.parse_args()
    a.folder.mkdir()
    if a.kind=="model":
        (a.folder/"triangle.glb").write_bytes(triangle())
    elif a.kind=="audio":
        click(a.folder/"click.wav")
    else:
        subprocess.run(["ffmpeg","-nostdin","-n","-v","error","-f","lavfi","-i","testsrc2=size=160x96:rate=12",
                        "-t","2","-threads","1","-c:v","libx264",str(a.folder/"clip.mp4")],check=True)
