"""SC Cockpit MFD case. blender -b --python build_mfd.py [-- render]
Panel axes P: X right, U up, F toward the viewer, F=0 at the LCD front; the origin is the middle of the ACTIVE picture.
STEP -> P: X = x + 1.45, U = -(y + 2.5), F = -z."""
import sys, math, json, bpy, bmesh
from pathlib import Path
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "tools")]      # printkit.py sits beside this file in the public repo
import printkit as pk
ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
NAME = "mfd"

# ---------------- dimensions (mm) ----------------
DX, DY = 1.45, 2.5                 # active area's offset from the board's centre
AA = (98.3, 57.08)                 # half the picture
WIN_GAP = 1.2                      # window edge outside the picture
BEZEL = (123.0, 82.5)              # half size
BEZEL_CORNER, BEZEL_EDGE = 10.0, 2.0
F_RIM = 2.4                        # tub rim / bezel back; the glass front is at 2.0
F_FACE = F_RIM + 6.0
LIP = 1.6
KEY_H, FENCE_H, MARK_D = 2.4, 3.0, 0.6
TUB = (118.0, 77.5); TUB_CORNER, WALL = 4.0, 1.7        # four lines of plastic, nothing left over to fill
FLOOR_IN, FLOOR_T = -18.5, 1.6
F_BACK = FLOOR_IN - FLOOR_T
BAY_U, BAY_X = (-20.6, 15.6), -113.6     # the left edge steps in here so the USB plugs go all the way in
SWITCH = (-105.1, 24.94, -12.35)         # the power switch's lever: it points out of the back and slides along U (ON is up)
# The dish it sits in, on the back: x0, x1, u0, u1, corner. Its sides slope 45 degrees or steeper, so it prints without support.
DISH_OUT, DISH_IN = (-114.4, -92.0, 13.9, 38.2, 6.5), (-111.6, -98.8, 16.7, 32.2, 3.0)
DISH_F, DISH_LIP = -11.8, 1.2            # where the slope ends (the lever stands 0.5 out of it), and the straight edge after it
PORT_PC, PORT_2 = 7.97, -12.97           # the two USB-C ports, along U
BEZEL_SCREW = (112.0, 72.3)
BOARD_HOLES = [(s * 108.35 + DX, -(t * 62.25 + DY)) for s in (-1, 1) for t in (-1, 1)]
PCB_BACK = -7.2
PILOT, FREE, HEAD = 2.5, 3.0, 6.4        # M2.6 x 10 self-tapping pan head, as on the Retro Dabs case
LEAN = math.radians(25)
BASE_X, BASE_D, BASE_CORNER = 90.0, (-47.0, 85.0), 10.0
TRAY_H, TRAY_FLOOR, LID_T = 17.0, 2.4, 8.0
LID_TOP = TRAY_H + LID_T
BATT = (110.0, 60.0, 12.0)
BATT_POCKET = (-56.5, 56.5, -20.0, 43.0)
WIRE_X = -79.3 + DX
SLAB_T, SLAB_X, SLAB_TOP = 9.0, 60.0, 32.0
GUSSET = (50.5, 59.5)
MOUNT_SCREWS = [(s * 55.0, u) for s in (-1, 1) for u in (-60.0, -20.0, 20.0)]
BASE_SCREWS = [(-77, -39), (77, -39), (-77, 73), (77, 73), (0, -39), (0, 73)]
H0 = LID_TOP + 2.0 + TUB[1] * math.cos(LEAN) - F_BACK * math.sin(LEAN)
P2W = Matrix.Translation((0, 0, H0)) @ Matrix.Rotation(math.pi / 2 - LEAN, 4, "X")   # panel -> desk (X, D back, H up)
DARK, GREY, WHITE = (0.095, 0.10, 0.11), (0.012, 0.012, 0.014), (0.85, 0.85, 0.82)      # space gray body, black keys, white marks
COL = {"body": DARK, "keys": GREY, "marks": WHITE}
SLOT = {"body": 1, "keys": 2, "marks": 3}

# ---------------- helpers ----------------
def mesh(name, verts, faces, M=None):
    me = bpy.data.meshes.new(name); me.from_pydata([tuple(v) for v in verts], [], faces)
    bm = bmesh.new(); bm.from_mesh(me); bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:]); bm.to_mesh(me); bm.free()
    o = bpy.data.objects.new(name, me); bpy.context.scene.collection.objects.link(o)
    if M is not None: me.transform(M)
    return o
def loft(rings, M=None, name="p"):
    """rings = [(polygon, height), ...], all with the same number of points"""
    n = len(rings[0][0]); v = [(x, y, z) for poly, z in rings for x, y in poly]
    f = [list(range(n)), list(range(len(v) - n, len(v)))]
    for r in range(len(rings) - 1):
        f += [(r * n + i, r * n + (i + 1) % n, (r + 1) * n + (i + 1) % n, (r + 1) * n + i) for i in range(n)]
    return mesh(name, v, f, M)
def prism(poly, z0, z1, M=None): return loft([(poly, z0), (poly, z1)], M)
def rect(hx, hy, cx=0, cy=0, c=0):
    if not c: return [(cx - hx, cy - hy), (cx + hx, cy - hy), (cx + hx, cy + hy), (cx - hx, cy + hy)]
    return [(cx - hx + c, cy - hy), (cx + hx - c, cy - hy), (cx + hx, cy - hy + c), (cx + hx, cy + hy - c),
            (cx + hx - c, cy + hy), (cx - hx + c, cy + hy), (cx - hx, cy + hy - c), (cx - hx, cy - hy + c)]
def box(x0, x1, y0, y1, z0, z1, M=None): return prism([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], z0, z1, M)
def circle(cx, cy, r, n=48): return [(cx + r * math.cos(2 * math.pi * i / n), cy + r * math.sin(2 * math.pi * i / n)) for i in range(n)]
def cyl(cx, cy, r, z0, z1, M=None, n=48): return prism(circle(cx, cy, r, n), z0, z1, M)
def inset(poly, d):
    """move every edge of a counter-clockwise polygon inward by d"""
    out, n = [], len(poly)
    for i in range(n):
        a, b, c = (Vector(poly[(i + k) % n]) for k in (-1, 0, 1))
        e1, e2 = (b - a).normalized(), (c - b).normalized()
        n1, n2 = Vector((-e1.y, e1.x)), Vector((-e2.y, e2.x))
        out.append(tuple(b + (n1 + n2) * (d / (1 + n1.dot(n2)))))
    return out
AXIS_X = Matrix(((0, 0, 1, 0), (1, 0, 0, 0), (0, 1, 0, 0), (0, 0, 0, 1)))    # prism (D, H) drawn flat, extruded along X
def boolean(target, tools, op):
    if not tools: return target
    c = bpy.data.collections.new("tools"); bpy.context.scene.collection.children.link(c)
    for t in tools:
        bpy.context.scene.collection.objects.unlink(t); c.objects.link(t)
    m = target.modifiers.new("b", "BOOLEAN"); m.operation, m.operand_type, m.collection, m.solver = op, "COLLECTION", c, "MANIFOLD"
    pk.apply_all(target)
    for t in list(c.objects): bpy.data.objects.remove(t)
    bpy.data.collections.remove(c)
    if not len(target.data.polygons): raise RuntimeError(f"{target.name}: boolean {op} gave nothing")
    return target
def add(t, *tools): 
    for x in tools: boolean(t, [x], "UNION")
    return t
def cut(t, *tools): return boolean(t, list(tools), "DIFFERENCE")
def text(s, size, x, y, z0, z1, M=None, back=False, font="C:/Windows/Fonts/arialbd.ttf"):
    cu = bpy.data.curves.new("t", "FONT"); cu.body, cu.size, cu.align_x, cu.align_y = s, size, "CENTER", "CENTER"
    cu.font = bpy.data.fonts.load(font, check_existing=True); cu.resolution_u = 3; cu.extrude = (z1 - z0) / 2
    o = bpy.data.objects.new("t", cu); bpy.context.scene.collection.objects.link(o)
    me = bpy.data.meshes.new_from_object(o.evaluated_get(bpy.context.evaluated_depsgraph_get())); bpy.data.objects.remove(o)
    T = Matrix.Translation((x, y, (z0 + z1) / 2)) @ Matrix.Scale(-1 if back else 1, 4, (1, 0, 0))
    me.transform(T if M is None else M @ T)
    bm = bmesh.new(); bm.from_mesh(me); bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=1e-4)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:]); bm.to_mesh(me); bm.free()
    o = bpy.data.objects.new("t", me); bpy.context.scene.collection.objects.link(o); return o
def stroke(line, w):
    """a polyline drawn w wide: mitred corners, square ends that reach w/2 past the last point"""
    P = [Vector(p) for p in line]; n = len(P); L, R = [], []
    P[0] += (P[0] - P[1]).normalized() * w / 2; P[-1] += (P[-1] - P[-2]).normalized() * w / 2
    d = [(P[i + 1] - P[i]).normalized() for i in range(n - 1)]; N = [Vector((-e.y, e.x)) for e in d]
    for i, p in enumerate(P):
        a, b = N[max(i - 1, 0)], N[min(i, n - 2)]; m = (a + b) * (w / 2 / (1 + a.dot(b)))
        L.append(tuple(p + m)); R.append(tuple(p - m))
    return R + L[::-1]
def glyph(ch, a, b, k):
    """stroke centre lines of a letter: a wide, b tall, corners cut by k"""
    m = b / 2; top = [(0, 0), (0, b), (a - k, b), (a, b - k), (a, m + k), (a - k, m), (0, m)]; tr = [(0, m), (a - k, m), (a, m - k)]
    ring = [(a, b), (k, b), (0, b - k), (0, k), (k, 0), (a, 0)]
    return {"A": [[(0, 0), (0, b - k), (k, b), (a - k, b), (a, b - k), (a, 0)], [(0, m * .8), (a, m * .8)]],
            "B": [top, tr + [(a, k), (a - k, 0), (0, 0)]], "C": [ring], "E": [[(a, b), (0, b), (0, 0), (a, 0)], [(0, m), (a * .85, m)]],
            "F": [[(0, 0), (0, b), (a, b)], [(0, m), (a * .85, m)]], "G": [ring + [(a, m * .95), (a * .85, m * .95)]], "I": [[(0, 0), (0, b)]],
            "M": [[(0, 0), (0, b), (a - k, b), (a, b - k), (a, 0)], [(a / 2, b), (a / 2, b * .3)]],
            "N": [[(0, 0), (0, b), (a - k, b), (a, b - k), (a, 0)]] if a < 4 else [[(0, 0), (0, b)], [(a, 0), (a, b)], [(k * .3, b - k * .4), (a - k * .3, k * .4)]],
            "O": [[(a / 2, b), (k, b), (0, b - k), (0, k), (k, 0), (a / 2, 0)], [(a / 2, 0), (a - k, 0), (a, k), (a, b - k), (a - k, b), (a / 2, b)]],
            "P": [top], "R": [top, tr + [(a, 0)]], "S": [[(a, b), (k, b), (0, b - k), (0, m + k), (k, m), (a - k, m), (a, m - k), (a, k), (a - k, 0), (0, 0)]],
            "T": [[(0, b), (a, b)], [(a / 2, b), (a / 2, 0)]], "U": [[(0, b), (0, k), (k, 0), (a - k, 0), (a, k), (a, b)]],
            "Y": [[(0, b), (0, m + k), (k, m), (a - k, m), (a, m + k), (a, b)], [(a / 2, m), (a / 2, 0)]],
            "2": [[(0, b), (a - k, b), (a, b - k), (a, m + k), (a - k, m), (k, m), (0, m - k), (0, 0), (a, 0)]], "/": [[(0, 0), (a, b)]]}[ch]
def label(s, x, y, z0, z1, wide, cap, w, gap, bridge=0, back=False):
    """Block letters for a 0.4 mm nozzle: every stroke is w wide and the space around it is never thinner than two lines, so the
    slicer can't drop any. wide/cap = size of a letter; bridge = stencil gap that keeps the middle of B, O, P, R attached, for letters cut into the first layer."""
    a0 = wide - w; W = {"I": 0, "M": 2 * w + 2 * gap, "/": a0 * .7, "N": a0 + (1.5 if bridge else 0), " ": a0 * .25}; ws = [W.get(c, a0) + w for c in s]
    q = -(sum(ws) + gap * (len(s) - 1)) / 2; f = -1 if back else 1; out = []
    for c, cw in zip(s, ws):
        if c != " ":
            polys = [stroke([(px + q + w / 2, py - (cap - w) / 2) for px, py in l], w) for l in glyph(c, cw - w, cap - w, w * .7)]
            t = [prism([(x + f * px, y + py) for px, py in p][::f], z0, z1) for p in polys]; o = t[0]; add(o, *t[1:])
            if bridge and c in "BOPR":
                m = x + f * (q + (cw / 2 if c == "O" else w + bridge / 2))
                cut(o, box(m - bridge / 2, m + bridge / 2, y - (w * .55 if c in "PR" else cap), y + (cap if c == "O" else w * .55), z0 - 1, z1 + 1))
            out.append(o)
        q += cw + gap
    return out
def tidy(o):
    bm = bmesh.new(); bm.from_mesh(o.data)
    bmesh.ops.dissolve_limit(bm, angle_limit=.001, verts=bm.verts[:], edges=bm.edges[:]); bmesh.ops.triangulate(bm, faces=bm.faces[:], ngon_method="BEAUTY"); bmesh.ops.dissolve_degenerate(bm, dist=1e-6, edges=bm.edges[:])
    bm.to_mesh(o.data); bm.free(); return o
def dup(o, M=None):
    c = o.copy(); c.data = o.data.copy(); bpy.context.scene.collection.objects.link(c)
    if M is not None: c.data.transform(M)
    return c
four = lambda p: [(s * p[0], t * p[1]) for s in (-1, 1) for t in (-1, 1)]

# ---------------- bezel (P axes) ----------------
def build_bezel():
    o = rect(*BEZEL, c=BEZEL_CORNER)
    b = loft([(o, F_RIM), (o, F_FACE - BEZEL_EDGE), (inset(o, BEZEL_EDGE), F_FACE)])
    w = lambda g: rect(AA[0] + WIN_GAP + g, AA[1] + WIN_GAP + g, c=1.5)
    z = F_RIM + LIP; run = F_FACE - z + 0.5
    cut(b, loft([(w(0), F_RIM - 1), (w(0), z), (w(run), z + run)]))
    keys, marks, fences = [], [], []
    top = F_FACE + KEY_H
    def key(x, u, hx, hy):
        a = rect(hx, hy, x, u, c=1.2); return loft([(a, F_FACE), (a, top - 0.8), (inset(a, 0.8), top)])
    def fence(x, u, hx, hy):
        a = rect(hx, hy, x, u); fences.append(loft([(a, F_FACE - 0.5), (a, F_FACE + FENCE_H - 0.6), (inset(a, 0.6), F_FACE + FENCE_H)]))
    m0, m1 = top - MARK_D, top
    cols = [s * AA[0] * (2 * i + 1) / 8 for s in (-1, 1) for i in range(4)]        # over and under the screen's 8 buttons
    bx, bu = 112.5, 71.7
    for s in (-1, 1):
        for x in cols:
            keys.append(key(x, s * bu, 6.5, 5.5)); marks.append(box(x - .75, x + .75, s * bu - 2.6, s * bu + 2.6, m0, m1))
        for x in [AA[0] * i / 4 for i in range(-4, 5)]: fence(x, s * bu, 1.2, 6.0)
        for i in range(-2, 3):
            keys.append(key(s * bx, i * 19.0, 6.0, 5.5)); marks.append(box(s * bx - 2.8, s * bx + 2.8, i * 19 - .75, i * 19 + .75, m0, m1))
        for u in (-46.5, -28.5, -9.5, 9.5, 28.5, 46.5): fence(s * bx, u, 6.5, 1.1)
        for t in (-1, 1):
            x, u = s * 112.6, t * 57.0
            keys.append(key(x, u, 7.2, 8.0))
            for q in (-1, 1): marks.append(prism([(x - 2.6, u + q * 3.6), (x + 2.6, u + q * 3.6), (x, u + q * 6.3)][::q], m0, m1))
            marks += label({(-1, 1): "GAIN", (1, 1): "SYM", (-1, -1): "BRT", (1, -1): "CON"}[s, t], x, u, m0, m1, 2.7, 4.8, .86, .85)
    add(b, *fences)
    cut(b, *[cyl(x, u, FREE / 2, F_RIM - 1, F_FACE + 1) for x, u in four(BEZEL_SCREW)])
    cut(b, *[cyl(x, u, HEAD / 2, F_RIM + 3.0, F_FACE + 1) for x, u in four(BEZEL_SCREW)])
    K, M = keys[0], marks[0]
    for lst, tgt in ((keys, K), (marks, M)):
        bpy.ops.object.select_all(action="DESELECT")
        for x in lst: x.select_set(True)
        bpy.context.view_layer.objects.active = tgt; bpy.ops.object.join()
    cut(K, dup(M))
    b.name, K.name, M.name = "bezel_body", "bezel_keys", "bezel_marks"
    return [b, K, M]

# ---------------- tub (P axes) ----------------
# Printed with its back on the bed. Everything that goes through the back goes straight through, and every opening in a side wall
# ends in a 45 degree peak, so there is no flat ceiling anywhere and nothing to support.
def stencil(s, x, u, cap=8.4, wide=6.0, w=1.5, gap=1.9, tie=1.4):
    """Stencil letters to cut through the back, read from behind: the first letter starts at x and the word runs toward -X.
    No stroke closes a loop: tie is the strip that holds the middle of a B, O, P or R. Returns (shapes, x at the end of the word)."""
    b, k = cap - w, .9; m = b / 2; out = []
    for c in s:
        a = (wide + {"N": .8, "O": 1.0}.get(c, 0)) - w; i = w + tie; h = a / 2 - (tie + w) / 2
        stem, bowl = [(0, 0), (0, b)], [(i, b), (a - k, b), (a, b - k), (a, m + k), (a - k, m), (i, m)]
        L = {"B": [stem, bowl, [(i, m), (a - k, m), (a, m - k), (a, k), (a - k, 0), (i, 0)]], "R": [stem, bowl, [(a - k, m), (a, m - k), (a, 0)]], "P": [stem, bowl],
             "O": [[(h, b), (.6, b), (0, b - .6), (0, .6), (.6, 0), (h, 0)], [(a - h, b), (a - .6, b), (a, b - .6), (a, .6), (a - .6, 0), (a - h, 0)]],
             "C": [[(a, b), (k, b), (0, b - k), (0, k), (k, 0), (a, 0)]], "E": [[(a, b), (0, b), (0, 0), (a, 0)], [(0, m), (a - .5, m)]],
             "F": [[(0, 0), (0, b), (a, b)], [(0, m), (a - .5, m)]], "N": [stem, [(a, 0), (a, b)], [(.3, b - .5), (a - .3, .5)]],
             "S": [[(a, b), (k, b), (0, b - k), (0, m + k), (k, m), (a - k, m), (a, m - k), (a, k), (a - k, 0), (0, 0)]],
             "T": [[(0, b), (a, b)], [(a / 2, b), (a / 2, 0)]], "U": [[(0, b), (0, k), (k, 0), (a - k, 0), (a, k), (a, b)]],
             "2": [[(0, b), (a - k, b), (a, b - k), (a, m + k), (a - k, m), (k, m), (0, m - k), (0, 0), (a, 0)]]}[c]
        t = [prism([(x - w / 2 - q, u + v - b / 2) for q, v in stroke(l, w)][::-1], F_BACK - 1, FLOOR_IN + 1) for l in L]
        add(t[0], *t[1:]); out.append(t[0]); x -= a + w + gap
    return out, x + gap
THRU_U = Matrix(((1, 0, 0, 0), (0, 0, -1, 0), (0, 1, 0, 0), (0, 0, 0, 1)))      # prism (X, F) drawn flat, extruded along -U (a turn, never a mirror: that flips the cut inside out)
def peak(c, h, f0, f1): return [(c - h, f0), (c + h, f0), (c + h, f1), (c, f1 + h), (c - h, f1)]      # a window with a 45 degree roof
def build_tub():
    X, U = TUB; c = TUB_CORNER; d = X + BAY_X
    o = [(-X + c, -U), (X - c, -U), (X, -U + c), (X, U - c), (X - c, U), (-X + c, U), (-X, U - c),
         (-X, BAY_U[1] + d), (BAY_X, BAY_U[1]), (BAY_X, BAY_U[0]), (-X, BAY_U[0] - d), (-X, -U + c)]
    t = loft([(inset(o, 1.2), F_BACK), (o, F_BACK + 1.2), (o, F_RIM)])
    cut(t, prism(inset(o, WALL), FLOOR_IN, F_RIM + 1))
    for x, u in four(BEZEL_SCREW):                                   # posts for the bezel, tied to the side wall
        x1 = math.copysign(X - 1.2, x); add(t, cyl(x, u, 3.9, FLOOR_IN - .3, F_RIM), box(min(x, x1), max(x, x1), u - 2, u + 2, FLOOR_IN - .3, F_RIM))
    add(t, *[cyl(x, u, 3.6, FLOOR_IN - 1, PCB_BACK) for x, u in BOARD_HOLES], *[cyl(x, u, 6.0, FLOOR_IN - 1, F_BACK + 2.6) for x, u in MOUNT_SCREWS])
    def dish(f, g=0):
        k = max(0, (DISH_F - f) / (DISH_F - F_BACK)); x0, x1, u0, u1, c = (a + (b - a) * k for a, b in zip(DISH_IN, DISH_OUT))
        return rect((x1 - x0) / 2 + g, (u1 - u0) / 2 + g, (x0 + x1) / 2, (u0 + u1) / 2, c=c), f
    end = DISH_F + DISH_LIP
    add(t, boolean(loft([dish(FLOOR_IN - .5, 2.2), dish(DISH_F, 2.2), dish(end, 2.2)]), [prism(inset(o, .8), F_BACK, F_RIM)], "INTERSECT"))     # its wall, kept inside the shell's
    cuts = [loft([dish(F_BACK - 1), dish(DISH_F), dish(end + 1)])]
    cuts += [cyl(x, u, PILOT / 2, F_RIM - 9, F_RIM + 1) for x, u in four(BEZEL_SCREW)]
    cuts += [cyl(x, u, PILOT / 2, PCB_BACK - 10, PCB_BACK + 1) for x, u in BOARD_HOLES]
    cuts += [cyl(x, u, FREE / 2, F_BACK - 1, FLOOR_IN + 2) for x, u in MOUNT_SCREWS]
    # side: two USB plugs, and the charge / power lights between them
    side = lambda u, h, f0, f1: prism(peak(u, h, f0, f1), -X - 1, -109.5, AXIS_X)
    # room for a plug: 13.8 x 8 mm like the first shell, whose cables fit; its roof slopes in to a 3 mm bridge
    plug = lambda u, h=6.9, f=-5.0: prism([(u - h, -12.8), (u + h, -12.8), (u + h, f), (u + 1.5, f + h - 1.5), (u - 1.5, f + h - 1.5), (u - h, f)], -X - 1, -109.5, AXIS_X)
    cuts += [plug(PORT_PC), plug(PORT_2), side(-2.5, 1.6, -9.2, -7.0)]
    # top and bottom edge: air, and the battery's lead
    edge = lambda x, h, f0, f1, u: prism(peak(x, h, f0, f1), -u - 3, -u + 3, THRU_U)
    cuts += [edge(i * 13.0, 2.6, -14, -7, U) for i in range(-7, 8)] + [edge(i * 13.0, 2.6, -14, -7, -U) for i in range(-4, 8)]
    cuts.append(prism([(WIRE_X - 8, -15), (WIRE_X + 8, -15), (WIRE_X + 8, -8), (WIRE_X + 2, -2), (WIRE_X - 2, -2), (WIRE_X - 8, -8)], U - 3, U + 3, THRU_U))
    # back: slanted vents, mirrored about the middle like the stripes on the base
    vent = lambda x, q, u0, u1, dx: prism([(q * (x - 2.3), u0), (q * (x + 2.3), u0), (q * (x + 2.3 + dx), u1), (q * (x - 2.3 + dx), u1)][::q], F_BACK - 1, FLOOR_IN + 1)
    cuts += [vent(8 + 11 * i, q, 43, 68, 10) for q in (-1, 1) for i in range(8)] + [vent(8 + 11 * i, q, -50, -24, 7) for q in (-1, 1) for i in range(3)]
    # back: BOOT and RESET pinholes, and every label. ON / OFF end beside the dish; PC and USB2 end at an arrow to their own port,
    # so they do not read as part of the switch. The stand's slab covers everything inside x = +-SLAB_X.
    for word, u in (("BOOT", -36.0), ("RESET", -50.4)): cuts += [cyl(108.55, u, 1.7, F_BACK - 1, FLOOR_IN + 1)] + stencil(word, 103.0, u)[0]
    for word, u, end, cap in (("ON", 32.0, -88.8, 8.4), ("OFF", 20.6, -88.8, 8.4), ("PC", PORT_PC - .3, -97.8, 7.6), ("USB2", PORT_2, -97.8, 7.6)):
        t0, x1 = stencil(word, 0, u, cap=cap); assert abs(end - x1) > SLAB_X + 2, word
        for q in t0: q.data.transform(Matrix.Translation((end - x1, 0, 0)))
        cuts += t0
        if cap < 8: cuts.append(prism([(-107.8, u), (-102.8, u - 3.4), (-102.8, u + 3.4)], F_BACK - 1, FLOOR_IN + 1))
    for q in cuts: cut(t, q)
    t.name = "tub_body"; return t

# ---------------- base (desk axes: X, D back, H up) ----------------
def dh(u, f): v = P2W @ Vector((0, u, f)); return (v.y, v.z)
BASE = [(x, d) for x, d in rect(BASE_X, (BASE_D[1] - BASE_D[0]) / 2, 0, sum(BASE_D) / 2, c=BASE_CORNER)]
def build_stand():
    s = loft([(inset(BASE, 0.8), TRAY_H), (BASE, TRAY_H + 0.8), (BASE, LID_TOP - 4), (inset(BASE, 4), LID_TOP)])
    fr, bk = F_BACK - 0.1, F_BACK - 0.1 - SLAB_T
    low = -(H0 - TRAY_H - 4) / math.cos(LEAN)
    a, b = dh(SLAB_TOP, fr), dh(SLAB_TOP, bk)
    def at(f, h): u = (h - H0 - f * math.sin(LEAN)) / math.cos(LEAN); return dh(u, f)
    h = LID_TOP - 2
    slab = prism([at(fr, h), at(bk, h), b, a], -SLAB_X, SLAB_X, AXIS_X)
    add(s, slab)
    for q in (-1, 1):
        x0, x1 = sorted((q * GUSSET[0], q * GUSSET[1]))
        g = prism([at(bk + 3, h), (79, h), (79, LID_TOP + 6), (b[0] + 4, b[1]), (b[0] - 3, b[1])], x0, x1, AXIS_X)
        cut(g, prism([(at(bk, 39)[0] + 9, 39), (64, 39), (at(bk, 86)[0] + 19, 86), (at(bk, 86)[0] + 9, 86)], x0 - 1, x1 + 1, AXIS_X))
        add(s, g)
    # collar that hides the battery lead between base and panel
    w = lambda d: H0 - TUB[1] * math.cos(LEAN) - math.sin(LEAN) * (d + TUB[1] * math.sin(LEAN)) / math.cos(LEAN) - 0.8
    add(s, prism([(-30.4, h), (-17.0, h), (-17.0, w(-17.0)), (-30.4, w(-30.4))], WIRE_X - 10.2, WIRE_X + 10.2, AXIS_X))
    cuts = [box(WIRE_X - 8, WIRE_X + 8, -28.2, -19.2, TRAY_H - 1, 60)]
    cuts.append(prism([(-41, -60), (41, -60), (41, -20), (6, 15), (-6, 15), (-41, -20)], bk - 6, fr + 1, P2W))
    cuts += [cyl(x, u, PILOT / 2, fr - 9.5, fr + 1, P2W) for x, u in MOUNT_SCREWS]
    cuts += [cyl(x, d, PILOT / 2, TRAY_H - 1, TRAY_H + 7.3) for x, d in BASE_SCREWS]
    cuts += [box(q * 64 - 2.6, q * 64 + 2.6, 76, 90, TRAY_H - 1, LID_TOP + 1) for q in (-1, 1)]      # cable notches
    for q in cuts: cut(s, q)
    s.name = "stand_body"; return s
def build_tray():
    t = loft([(inset(BASE, 1.2), 0), (BASE, 1.2), (BASE, TRAY_H - 0.8), (inset(BASE, 0.8), TRAY_H)])
    x0, x1, d0, d1 = BATT_POCKET
    cuts = [box(x0, x1, d0, d1, TRAY_FLOOR, TRAY_H + 1), box(WIRE_X - 9.5, x0 + 1, -32, 0, TRAY_FLOOR, TRAY_H + 1)]
    for x, d in BASE_SCREWS:      # head well from below; its roof steps in so it bridges without support
        cuts += [cyl(x, d, FREE / 2, 10, TRAY_H + 1), cyl(x, d, HEAD / 2, -1, TRAY_H - 3.0),
                 box(x - 1.5, x + 1.5, d - 2.7, d + 2.7, TRAY_H - 4, TRAY_H - 2.8), box(x - 1.5, x + 1.5, d - 1.5, d + 1.5, TRAY_H - 4, TRAY_H - 2.6)]
    cuts += [cyl(x, d, 6.5, -1, 0.8) for x in (-62, 62) for d in (-37, 75)]       # stick-on feet, 12 mm
    F = Matrix.Translation((0, BASE_D[0], 0)) @ Matrix.Rotation(math.pi / 2, 4, "X")
    cuts.append(text("SC COCKPIT", 8.0, -44.5, 9.0, -0.8, 1.0, F))
    cuts += [prism([(x, 5.6), (x + 5, 5.6), (x + 11, 12.4), (x + 6, 12.4)], -0.8, 1.0, F) for x in (20, 30, 40, 50, 60)]
    for q in cuts: cut(t, q)
    t.name = "tray_body"; return t

def board_boxes(g=-0.05):
    """every part on the board as a box, grown sideways by g"""
    L = []
    for n, b in json.load(open(HERE / "ref/board_boxes.json")):
        (x0, x1), (y0, y1), (z0, z1) = b
        L.append((n, box(x0 + DX - g, x1 + DX + g, -(y1 + DY) - g, -(y0 + DY) + g, -z1 + .05, -z0 - .05)))
    return L
def bvh(o, M=None):
    bm = bmesh.new(); bm.from_mesh(o.data)
    if M is not None: bm.transform(M)
    bmesh.ops.triangulate(bm, faces=bm.faces[:]); t = BVHTree.FromBMesh(bm); bm.free(); return t

SRC = HERE.parent / "dabboy/carbcap/deps/project_settings_source.3mf"
SET = {"wall_loops": "3", "sparse_infill_density": "15%", "sparse_infill_pattern": "grid", "bottom_shell_layers": "5", "enable_support": "0",
       "inner_wall_speed": "150",      # the saved profile this is copied from has 15, a lost 0
       "filament_colour": ["#55585C", "#161618", "#F2F2EC", "#F6C21C"], "wipe_tower_x": ["115"], "wipe_tower_y": ["115"]}
if __name__ == "__main__":
    pk.reset_scene()
    bez, tub, stand, tray = build_bezel(), build_tub(), build_stand(), build_tray()
    for o in bez + [tub, stand, tray]:
        tidy(o); pk.tag_colour(o, o.name.split("_")[1], COL[o.name.split("_")[1]])
    parts = bez + [tub, stand, tray]
    # ---- fit: nothing may touch anything it shouldn't, in the assembled position
    bad = 0
    P = {o.name: bvh(o, P2W if o in bez + [tub] else None) for o in parts}
    names = [n for n in P if n not in ("bezel_keys", "bezel_marks")]
    for n, b in board_boxes():
        tb = bvh(b, P2W); hit = [q for q in names if P[q].overlap(tb)]
        if hit: print("[fit] BOARD PART TOUCHES", n, hit); bad += 1
        bpy.data.objects.remove(b)
    for n, b in board_boxes(0.5):
        tb = bvh(b, P2W); hit = [q for q in names if P[q].overlap(tb)]
        if hit: print("[fit] under 0.5 mm of side room:", n, hit)
        bpy.data.objects.remove(b)
    bx = box(-55, 55, -18.5, 41.5, TRAY_FLOOR + .1, TRAY_FLOOR + .1 + BATT[2]); tb = bvh(bx); bpy.data.objects.remove(bx)
    print("[fit] battery touches", [q for q in names if P[q].overlap(tb)])
    for a, b in (("stand_body", "bezel_body"), ("stand_body", "tub_body"), ("tray_body", "tub_body")): print("[fit]", a, b, len(P[a].overlap(P[b])))
    for r in (7.0, 8.0, 9.0, 10.0):         # a fingertip poked straight into the dish onto the lever, at both ends of its travel
        for du in (-1.5, 1.5):
            f = SWITCH[2] + .3 - r; x = SWITCH[0] + (r - 7) * .5; ring = lambda a: (circle(x, SWITCH[1] + du, r * math.cos(a)), f + r * math.sin(a))
            tip = loft([(circle(x, SWITCH[1] + du, r), -80)] + [ring(math.pi / 2 * i / 12) for i in range(12)])
            tb = bvh(tip, P2W); print("[fit] finger", 2 * r, "mm wide at", du, "touches", [q for q in names if P[q].overlap(tb)]); bpy.data.objects.remove(tip)
    allz = [(P2W @ v.co).z for v in bez[1].data.vertices]
    print("[fit] height on the desk", round(max(allz), 1), "board clashes", bad)
    exp, stl, blend = HERE / "export", HERE / "stl", HERE / "blend"
    for d in (exp, stl, blend): d.mkdir(exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(blend / "mfd_case.blend"))
    good = True
    for n, objs in (("1_bezel", bez), ("2_tub", [tub]), ("3_stand", [stand]), ("4_base_tray", [tray])):
        ok, _, _ = pk.check_all(min_wall=1.0, objs=objs); good &= bool(ok)
        pk.export_per_colour(stl, f"{NAME}_{n}", objs=objs)
        path = exp / f"{NAME}_{n}.3mf"
        pk.export_project_3mf(path, [(n, objs, (128, 128))], SLOT)
        if SRC.exists(): pk.add_project_settings(path, dict(SET, enable_prime_tower="1" if len(objs) > 1 else "0"), SRC)
        else: path.unlink()                # no slicer project to copy settings from: the STL files are the result
    print("[mfd] ALL OK" if good and not bad else "[mfd] PROBLEMS", "H0", round(H0, 2))
