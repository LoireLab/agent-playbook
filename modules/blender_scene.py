"""Executed only inside a fresh background Blender process."""
import json
import math
from pathlib import Path
import sys
import struct
import zlib

import bpy
import numpy as np
from mathutils import Vector


def mask_png(path, mask):
    def chunk(tag, data):
        return struct.pack(">I",len(data))+tag+data+struct.pack(">I",zlib.crc32(tag+data))
    h,w = mask.shape
    rows = b"".join(b"\0"+row.tobytes() for row in mask)
    path.write_bytes(b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">2I5B",w,h,8,0,0,0,0))
                     +chunk(b"IDAT",zlib.compress(rows))+chunk(b"IEND",b""))


def fields(scene, camera, width, size, prefix):
    graph = bpy.context.evaluated_depsgraph_get()
    rot = camera.matrix_world.to_3x3()
    direction = rot @ Vector((0,0,-1))
    right, up = rot @ Vector((1,0,0)), rot @ Vector((0,1,0))
    z = np.full((size,size), np.nan, dtype=np.float32)
    normals = np.zeros((size,size,3),dtype=np.float32)
    for y in range(size):
        row = camera.location + up*((.5-(y+.5)/size)*width)
        for x in range(size):
            origin = row + right*(((x+.5)/size-.5)*width)
            hit, pos, n, _, _, _ = scene.ray_cast(graph, origin, direction, distance=width*10)
            if hit:
                z[y,x] = (pos-origin).length
                normals[y,x] = n[:]
    mask = np.isfinite(z)
    mask_png(out/(prefix+".png"),mask.astype("uint8")*255)
    np.save(out/(prefix+"-depth.npy"),z)
    np.save(out/(prefix+"-normals.npy"),normals)
    return int(mask.sum()), bool(mask[[0,-1]].any() or mask[:,[0,-1]].any())


def save_pose(scene, arm, frames):
    parents = {b.name:b.parent.name if b.parent else None for b in arm.data.bones}
    weights = []
    for mesh in scene.objects:
        if mesh.type == "MESH" and mesh.find_armature() == arm:
            for v in mesh.data.vertices:
                weights.append({mesh.vertex_groups[g.group].name:g.weight for g in v.groups if g.weight>0})
    poses = []
    for frame in frames:
        scene.frame_set(frame)
        poses.append(dict(frame=frame,points={b.name:list(arm.matrix_world @ b.head) for b in arm.pose.bones}))
    (out/"rig.json").write_text(json.dumps(dict(parents=parents,weights=weights,frames=poses)),encoding="utf8")


out = Path(sys.argv[sys.argv.index("--")+1])
cfg = json.loads((out/"capture.json").read_text("utf8"))
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=sys.argv[-1])
scene = bpy.context.scene
meshes = [o for o in scene.objects if o.type=="MESH"]
if not meshes:
    raise ValueError("No meshes")
arms = [o for o in scene.objects if o.type=="ARMATURE"]
if len(arms)==1 and len(cfg["frames"])>1:
    save_pose(scene,arms[0],cfg["frames"])
for o in list(scene.objects):
    if o.type in ("LIGHT","CAMERA"):
        bpy.data.objects.remove(o,do_unlink=True)
size, width = cfg["size"], cfg["width"]
center = Vector(cfg["center"])
bpy.ops.object.camera_add()
cam = scene.camera = bpy.context.object
cam.data.type = "ORTHO"
cam.data.ortho_scale = width
cam.data.clip_start, cam.data.clip_end = .0001*width,10*width
bpy.ops.object.light_add(type="SUN")
sun = bpy.context.object
sun.data.energy = 3
scene.render.engine = "CYCLES"
scene.cycles.samples = cfg["samples"]
scene.cycles.use_denoising = False
scene.render.film_transparent = True
scene.render.resolution_percentage = 100
scene.render.resolution_x = scene.render.resolution_y = size
scene.render.image_settings.file_format = "PNG"
rows = []
for frame in cfg["frames"]:
    scene.frame_set(frame)
    for angle in cfg["angles"]:
        t = math.radians(angle)
        axis = Vector((math.sin(t),-math.cos(t),.25)).normalized()
        cam.location = center + axis*(4*width)
        cam.rotation_euler = (-axis).to_track_quat("-Z","Y").to_euler()
        bpy.context.view_layer.update()
        name = "view-%04d" % len(rows)
        pixels, clipped = fields(scene,cam,width,size,name)
        images = []
        for light in range(2 if cfg["final"] else 1):
            sun.rotation_euler = (.65, (-1 if light else 1)*.55, t)
            file = name+"-light%d.png" % light
            scene.render.filepath = str(out/file)
            bpy.ops.render.render(write_still=True)
            images.append(file)
        rows.append(dict(view=name, frame=frame, angle=angle, pixels=pixels, border=clipped, images=images))
(out/"views.json").write_text(json.dumps(rows),encoding="utf8")
