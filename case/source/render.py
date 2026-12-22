"""Preview renders from blend/mfd_case.blend: blender -b blend/mfd_case.blend --python render.py"""
import bpy, math, os, sys
from pathlib import Path
from mathutils import Vector, Matrix
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE)); sys.argv = sys.argv[:1]
import build_mfd as B
S = bpy.context.scene
def mat(name, rgb, rough=.55, emit=None, img=None):
    m = bpy.data.materials.new(name); m.use_nodes = True; n = m.node_tree; b = n.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*rgb, 1); b.inputs["Roughness"].default_value = rough
    if img:
        t = n.nodes.new("ShaderNodeTexImage"); t.image = bpy.data.images.load(str(img)); n.links.new(t.outputs[0], b.inputs["Emission Color"])
        b.inputs["Emission Strength"].default_value = 1.1
    return m
for n in ("bezel_body", "bezel_keys", "bezel_marks", "tub_body"): bpy.data.objects[n].data.transform(B.P2W)
for n, c in (("bezel_body", B.DARK), ("tub_body", B.DARK), ("stand_body", B.DARK), ("tray_body", B.DARK), ("bezel_keys", B.GREY), ("bezel_marks", B.WHITE)):
    o = bpy.data.objects[n]; o.data.materials.clear(); o.data.materials.append(mat(n, c))
glass = B.box(-103.9, 106.8, -65.75, 60.75, .5, 2.0, B.P2W); glass.name = "glass"; glass.data.materials.append(mat("glass", (.004, .004, .005), .12))
me = bpy.data.meshes.new("scr"); x, u = B.AA; me.from_pydata([B.P2W @ Vector(v) for v in ((-x, -u, 2.03), (x, -u, 2.03), (x, u, 2.03), (-x, u, 2.03))], [], [(0, 1, 2, 3)])
uv = me.uv_layers.new(); [setattr(uv.data[i], "uv", c) for i, c in enumerate(((0, 0), (1, 0), (1, 1), (0, 1)))]
scr = bpy.data.objects.new("scr", me); S.collection.objects.link(scr)
me.materials.append(mat("scr", (0, 0, 0), .25, img=HERE.parents[2] / "sc-cockpit/panel/shots/flight.png"))
for q, u in B.four(B.BEZEL_SCREW):
    o = B.cyl(q, u, 2.3, 5.4, 7.2, B.P2W); o.data.materials.append(mat("screw", (.5, .5, .5), .3)); o.data.materials[0].node_tree.nodes["Principled BSDF"].inputs["Metallic"].default_value = 1
desk = B.box(-1500, 1500, -900, 1500, -20, -1.2); desk.data.materials.append(mat("desk", (.16, .10, .065), .5))
wall = B.box(-3000, 3000, 1500, 1520, -20, 3000); wall.data.materials.append(mat("wall", (.10, .11, .13), .9))
def light(loc, size, power, col=(1, 1, 1)):
    l = bpy.data.lights.new("l", "AREA"); l.size, l.energy, l.color = size, power, col; o = bpy.data.objects.new("l", l); o.location = loc
    o.rotation_euler = (Vector((0, 0, 90)) - o.location).to_track_quat("-Z", "Y").to_euler(); S.collection.objects.link(o)
S.unit_settings.scale_length = 1.0
if os.environ.get("SHOT") == "exploded":
    n = (B.P2W.to_3x3() @ Vector((0, 0, 1)))
    grp = {90: ["bezel_body", "bezel_keys", "bezel_marks"] + [o.name for o in bpy.data.objects if o.name.startswith("p") and o.data.materials and o.data.materials[0].name.startswith("screw")], 45: ["glass", "scr"]}
    pcb = mat("pcb", (.01, .09, .05), .5)
    for nm, o in B.board_boxes():
        if nm in ("LCD-9CUN", "TP-9CUN"): bpy.data.objects.remove(o); continue
        o.data.transform(B.P2W); o.data.materials.append(pcb); grp[45].append(o.name)
    for d, names in grp.items():
        for q in names: bpy.data.objects[q].location = n * d + Vector((0, 0, 75))
    for q in ("tub_body", "stand_body"): bpy.data.objects[q].location.z = 75
light((-500, -450, 700), 350, 9e6, (1, .96, .9)); light((600, -250, 450), 300, 4e6, (.75, .87, 1)); light((150, 650, 600), 300, 6e6)
w = bpy.data.worlds.new("w"); S.world = w; w.use_nodes = True; w.node_tree.nodes["Background"].inputs[0].default_value = (.05, .055, .065, 1)
S.render.engine = "CYCLES"; S.cycles.device = "CPU"; S.cycles.samples = 40; S.cycles.use_denoising = True
S.render.resolution_x, S.render.resolution_y = 1500, 1050; S.view_settings.view_transform = "AgX"; S.view_settings.exposure = .3
cam = bpy.data.objects.new("c", bpy.data.cameras.new("c")); S.collection.objects.link(cam); S.camera = cam; cam.data.clip_end = 9000
(HERE / "renders").mkdir(exist_ok=True)
SHOTS = {"front": ((-250, -560, 330), (0, 5, 82), 62), "back": ((-360, 470, 330), (0, 15, 82), 55), "face": ((0, -640, 380), (0, -5, 88), 74),
         "exploded": ((-700, -470, 400), (0, -45, 118), 48)}
for n in os.environ.get("SHOT", "front,back,face").split(","):
    loc, tgt, lens = SHOTS[n]
    cam.location = loc; cam.data.lens = lens; cam.rotation_euler = (Vector(tgt) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    S.render.filepath = str(HERE / f"renders/{n}.png"); bpy.ops.render.render(write_still=True)
