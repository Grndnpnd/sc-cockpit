"""Shared print helpers for Blender 5.2 build scripts (print3d/).

Use from a build script run headless:
    import sys; sys.path.insert(0, "folder of this file")
    import printkit as pk
    pk.reset_scene()
    ... build objects, give each one a colour with pk.tag_colour(obj, "red", (r, g, b)) ...
    report = pk.check_all(min_wall=1.2)        # manifold, normals, bounds, wall thickness
    pk.export_per_colour(out_dir, "name")      # one STL per colour
    pk.export_3mf(out_dir / "name.3mf")        # one multi-part 3MF, one object per colour

Blender 5.2.2 has no 3MF exporter and no 3D-Print Toolbox, so both are implemented here.
All units are millimetres: reset_scene() sets scale_length 0.001 so 1 Blender unit = 1 mm.
"""
import math
import zipfile
from pathlib import Path

import bmesh
import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

BUILD_VOLUME = (250.0, 250.0, 250.0)
COLOUR_PROP = "print_colour"


# ---------- scene ----------
def reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s = bpy.context.scene
    s.unit_settings.system = "METRIC"
    s.unit_settings.scale_length = 0.001
    s.unit_settings.length_unit = "MILLIMETERS"
    return s


def tag_colour(obj, name, rgb=(0.8, 0.8, 0.8)):
    """Mark an object as belonging to a colour part and give it a viewport/render material."""
    obj[COLOUR_PROP] = name
    mat = bpy.data.materials.get(f"pc_{name}") or bpy.data.materials.new(f"pc_{name}")
    mat.diffuse_color = (*rgb, 1.0)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = (*rgb, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.45
    obj.data.materials.clear()
    obj.data.materials.append(mat)
    return obj


def colour_parts(objs=None):
    """{colour: [objects]} for every mesh object tagged with tag_colour() (or only those in objs)."""
    parts = {}
    for o in (objs if objs is not None else bpy.context.scene.objects):
        if o.type == "MESH" and COLOUR_PROP in o:
            parts.setdefault(o[COLOUR_PROP], []).append(o)
    return parts


def evaluated_bmesh(obj):
    """World-space bmesh of an object with modifiers applied."""
    dg = bpy.context.evaluated_depsgraph_get()
    ev = obj.evaluated_get(dg)
    me = ev.to_mesh()
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.transform(obj.matrix_world)
    ev.to_mesh_clear()
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    return bm


def clean_mesh(obj, dist=1e-4):
    """Tidy boolean leftovers in place: merge near-duplicate vertices, dissolve zero-area faces and zero-length
    edges, and make normals consistent. Returns (degenerate faces, non-manifold edges) left afterwards."""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=dist)
    bmesh.ops.dissolve_degenerate(bm, dist=dist, edges=bm.edges[:])
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bmesh.ops.dissolve_degenerate(bm, dist=dist, edges=bm.edges[:])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    deg = sum(1 for f in bm.faces if f.calc_area() < 1e-8)
    nm = sum(1 for e in bm.edges if not e.is_manifold)
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.update()
    return deg, nm


def apply_all(obj):
    """Apply every modifier on obj (booleans etc.) so the mesh is final."""
    bpy.context.view_layer.objects.active = obj
    for m in list(obj.modifiers):
        bpy.ops.object.modifier_apply(modifier=m.name)


# ---------- checks ----------
def check_mesh(obj, min_wall=1.2, wall_samples=4000):
    bm = evaluated_bmesh(obj)
    non_manifold = [e for e in bm.edges if not e.is_manifold]
    boundary = [e for e in bm.edges if e.is_boundary]
    loose_v = [v for v in bm.verts if not v.link_faces]
    zero_faces = [f for f in bm.faces if f.calc_area() < 1e-8]
    vol = bm.calc_volume(signed=True)  # negative => normals point inward
    xs = [v.co for v in bm.verts]
    lo = Vector((min(c.x for c in xs), min(c.y for c in xs), min(c.z for c in xs))) if xs else Vector()
    hi = Vector((max(c.x for c in xs), max(c.y for c in xs), max(c.z for c in xs))) if xs else Vector()
    thin = wall_thickness(bm, min_wall, wall_samples)
    bm.free()
    return {
        "object": obj.name,
        "colour": obj.get(COLOUR_PROP, "?"),
        "verts": len(xs),
        "non_manifold_edges": len(non_manifold),
        "boundary_edges": len(boundary),
        "loose_verts": len(loose_v),
        "degenerate_faces": len(zero_faces),
        "volume_mm3": round(vol, 2),
        "normals_ok": vol > 0,
        "bbox_min": tuple(round(v, 3) for v in lo),
        "bbox_max": tuple(round(v, 3) for v in hi),
        "size": tuple(round(h - l, 3) for h, l in zip(hi, lo)),
        "thin_wall_fraction": thin["fraction"],
        "min_wall_seen": thin["min"],
    }


def wall_thickness(bm, min_wall, samples):
    """Ray-cast inward from face centres; report the share of sampled faces thinner than min_wall.
    Rays start just inside the surface along -normal and stop at the first opposite wall."""
    bvh = BVHTree.FromBMesh(bm)
    faces = bm.faces[:]
    if not faces:
        return {"fraction": 0.0, "min": None}
    step = max(1, len(faces) // samples)
    thin = n = 0
    seen = math.inf
    for f in faces[::step]:
        no = f.normal
        if no.length < 0.5:
            continue
        origin = f.calc_center_median() - no * 1e-3
        hit, _, idx, dist = bvh.ray_cast(origin, -no, min_wall * 4)
        n += 1
        if hit is not None and idx != f.index:
            seen = min(seen, dist)
            if dist < min_wall - 0.05:
                thin += 1
    return {"fraction": round(thin / n, 4) if n else 0.0, "min": None if seen is math.inf else round(seen, 3)}


def check_all(min_wall=1.2, verbose=True, objs=None):
    """Check every colour part (or only objs); returns (ok, reports, summary). Also checks the model fits the bed."""
    reports, ok = [], True
    objs = [o for parts in colour_parts(objs).values() for o in parts]
    for o in objs:
        r = check_mesh(o, min_wall)
        bad = r["non_manifold_edges"] or r["boundary_edges"] or not r["normals_ok"] or r["degenerate_faces"]
        r["ok"] = not bad
        ok &= r["ok"]
        reports.append(r)
    if objs:
        lo = [min(r["bbox_min"][i] for r in reports) for i in range(3)]
        hi = [max(r["bbox_max"][i] for r in reports) for i in range(3)]
        size = [h - l for h, l in zip(hi, lo)]
        fits = all(s <= b for s, b in zip(size, BUILD_VOLUME))
        on_bed = abs(lo[2]) < 1e-3
        ok &= fits
        summary = {"model_size": tuple(round(s, 3) for s in size), "fits_build_volume": fits, "sits_on_z0": on_bed}
    else:
        summary = {"model_size": None, "fits_build_volume": False, "sits_on_z0": False}
        ok = False
    if verbose:
        for r in reports:
            print("[check]", r)
        print("[check] summary", summary, "OK" if ok else "PROBLEMS")
    return ok, reports, summary


def drop_to_bed(objs=None):
    """Move objects together so the lowest point sits on Z=0 and the model is centred on X/Y origin."""
    objs = objs or [o for parts in colour_parts().values() for o in parts]
    pts = []
    for o in objs:
        bm = evaluated_bmesh(o)
        pts += [v.co.copy() for v in bm.verts]
        bm.free()
    lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    shift = Vector((-(lo.x + hi.x) / 2, -(lo.y + hi.y) / 2, -lo.z))
    for o in objs:
        o.location += shift


# ---------- export ----------
def _select_only(objs):
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]


def export_per_colour(out_dir, name, objs=None):
    """One STL per colour part: <out_dir>/<name>_<colour>.stl, millimetres, shared origin so they re-align."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for colour, objs in colour_parts(objs).items():
        p = out_dir / f"{name}_{colour}.stl"
        _select_only(objs)
        bpy.ops.wm.stl_export(filepath=str(p), export_selected_objects=True, apply_modifiers=True,
                              global_scale=1.0, use_scene_unit=False, ascii_format=False)
        paths.append(p)
        print("[export]", p)
    return paths


def _mesh_xml(objs, offset=(0.0, 0.0, 0.0)):
    """Vertices + triangles XML for the evaluated, world-space meshes of objs, shifted by offset (mm)."""
    ox, oy, oz = offset
    verts, tris = [], []
    for o in objs:
        bm = evaluated_bmesh(o)
        base = len(verts)
        verts += [(v.co.x + ox, v.co.y + oy, v.co.z + oz) for v in bm.verts]
        bm.verts.index_update()
        tris += [tuple(base + v.index for v in f.verts) for f in bm.faces]
        bm.free()
    vx = "".join(f'<vertex x="{x:.5f}" y="{y:.5f}" z="{z:.5f}"/>' for x, y, z in verts)
    tx = "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in tris)
    return f"<mesh><vertices>{vx}</vertices><triangles>{tx}</triangles></mesh>"


def _write_3mf(path, resources, items):
    model = ('<?xml version="1.0" encoding="UTF-8"?>'
             '<model unit="millimeter" xml:lang="en-US" '
             'xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">'
             f'<resources>{"".join(resources)}</resources><build>{"".join(items)}</build></model>')
    ctypes = ('<?xml version="1.0" encoding="UTF-8"?>'
              '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
              '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
              '<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>'
              '</Types>')
    rels = ('<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Target="/3D/3dmodel.model" Id="rel0" '
            'Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", ctypes)
        z.writestr("_rels/.rels", rels)
        z.writestr("3D/3dmodel.model", model)


def export_3mf_plate(path, groups):
    """Write a 3MF plate with several separate objects. groups = [(name, objs, (dx, dy, dz)), ...]. Each group
    becomes its own object (one build item) made of one part per colour, so ElegooSlicer shows the objects
    separately and lets you assign a filament to every colour part. Coordinates in millimetres."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    res, items, oid, names = [], [], 1, []
    for name, objs, offset in groups:
        comps = []
        for colour, cobjs in colour_parts(objs).items():
            res.append(f'<object id="{oid}" name="{name}_{colour}" type="model">{_mesh_xml(cobjs, offset)}</object>')
            comps.append(f'<component objectid="{oid}"/>')
            names.append((oid, f"{name}_{colour}"))
            oid += 1
        res.append(f'<object id="{oid}" name="{name}" type="model"><components>{"".join(comps)}</components></object>')
        items.append(f'<item objectid="{oid}"/>')
        oid += 1
    _write_3mf(path, res, items)
    print("[export]", path, names)
    return path


def export_project_3mf(path, groups, extruders, app="ElegooSlicer-1.5.3.5"):
    """Write an ElegooSlicer/Orca-style project 3MF: one plate, one object per group placed at its bed position,
    each made of one part per colour with its filament slot pre-assigned.
    groups = [(name, objs, (bed_x, bed_y)), ...]  centre of the object's footprint on the bed (mm)
    extruders = {colour: slot (1-based)}"""
    import uuid
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    ns = ('xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" '
          'xmlns:BambuStudio="http://schemas.bambulab.com/package/2021" '
          'xmlns:p="http://schemas.microsoft.com/3dmanufacturing/production/2015/06" requiredextensions="p"')
    files, res, items, rels, cfg_objs, inst = {}, [], [], [], [], []
    oid = 1
    for gi, (name, objs, (bx, by)) in enumerate(groups):
        parts = colour_parts(objs)
        pts = []
        for o in objs:
            bm = evaluated_bmesh(o)
            pts += [v.co.copy() for v in bm.verts]
            bm.free()
        cx = (min(q.x for q in pts) + max(q.x for q in pts)) / 2
        cy = (min(q.y for q in pts) + max(q.y for q in pts)) / 2
        cz = min(q.z for q in pts)
        fname = f"/3D/Objects/{name}.model"
        sub, comps, cparts = [], [], []
        for colour, cobjs in parts.items():
            sub.append(f'<object id="{oid}" p:UUID="{uuid.uuid4()}" type="model">{_mesh_xml(cobjs, (-cx, -cy, -cz))}</object>')
            comps.append(f'<component p:path="{fname}" objectid="{oid}" p:UUID="{uuid.uuid4()}" '
                         f'transform="1 0 0 0 1 0 0 0 1 0 0 0"/>')
            slot = extruders.get(colour, 1)
            cparts.append(f'<part id="{oid}" subtype="normal_part"><metadata key="name" value="{name}_{colour}"/>'
                          f'<metadata key="matrix" value="1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1"/>'
                          f'<metadata key="extruder" value="{slot}"/></part>')
            oid += 1
        files[fname] = (f'<?xml version="1.0" encoding="UTF-8"?><model unit="millimeter" xml:lang="en-US" {ns}>'
                        f'<metadata name="BambuStudio:3mfVersion">1</metadata><resources>{"".join(sub)}</resources>'
                        f'<build/></model>')
        parent = oid
        oid += 1
        res.append(f'<object id="{parent}" p:UUID="{uuid.uuid4()}" type="model"><components>{"".join(comps)}</components></object>')
        items.append(f'<item objectid="{parent}" p:UUID="{uuid.uuid4()}" transform="1 0 0 0 1 0 0 0 1 {bx:.4f} {by:.4f} 0" printable="1"/>')
        rels.append(f'<Relationship Target="{fname}" Id="rel-{gi + 1}" '
                    f'Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>')
        first = min(extruders.get(c, 1) for c in parts)
        cfg_objs.append(f'<object id="{parent}"><metadata key="name" value="{name}"/>'
                        f'<metadata key="extruder" value="{first}"/>{"".join(cparts)}</object>')
        inst.append(f'<model_instance><metadata key="object_id" value="{parent}"/>'
                    f'<metadata key="instance_id" value="0"/></model_instance>')
    model = (f'<?xml version="1.0" encoding="UTF-8"?><model unit="millimeter" xml:lang="en-US" {ns}>'
             f'<metadata name="Application">{app}</metadata><metadata name="BambuStudio:3mfVersion">1</metadata>'
             f'<resources>{"".join(res)}</resources><build>{"".join(items)}</build></model>')
    cfg = ('<?xml version="1.0" encoding="UTF-8"?><config>' + "".join(cfg_objs) +
           '<plate><metadata key="plater_id" value="1"/><metadata key="plater_name" value=""/>'
           '<metadata key="locked" value="false"/>' + "".join(inst) + '</plate></config>')
    ctypes = ('<?xml version="1.0" encoding="UTF-8"?>'
              '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
              '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
              '<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>'
              '<Default Extension="png" ContentType="image/png"/>'
              '<Default Extension="config" ContentType="text/xml"/></Types>')
    root_rels = ('<?xml version="1.0" encoding="UTF-8"?>'
                 '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                 '<Relationship Target="/3D/3dmodel.model" Id="rel0" '
                 'Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')
    model_rels = ('<?xml version="1.0" encoding="UTF-8"?>'
                  '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                  + "".join(rels) + '</Relationships>')
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", ctypes)
        z.writestr("_rels/.rels", root_rels)
        z.writestr("3D/3dmodel.model", model)
        z.writestr("3D/_rels/3dmodel.model.rels", model_rels)
        for fname, xml in files.items():
            z.writestr(fname.lstrip("/"), xml)
        z.writestr("Metadata/model_settings.config", cfg)
    print("[export]", path, [g[0] for g in groups])
    return path


def add_project_settings(path, overrides, source):
    """Put print/printer/filament settings into a project 3MF, which ElegooSlicer needs to open it as a project
    (without them its CLI crashes): copy them from source, a project ElegooSlicer saved, and apply overrides."""
    import json
    import os
    path = Path(path)
    ps = json.loads(zipfile.ZipFile(source).read("Metadata/project_settings.config").decode())
    ps.update(overrides)
    tmp = path.with_suffix(".tmp")
    with zipfile.ZipFile(path) as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        for it in zin.infolist():
            if it.filename != "Metadata/project_settings.config":
                zout.writestr(it, zin.read(it.filename))
        zout.writestr("Metadata/project_settings.config", json.dumps(ps, indent=4))
    os.replace(tmp, path)


def export_3mf(path, name="model", objs=None):
    """Write a 3MF with one object per colour part, grouped as one build item so ElegooSlicer loads it as a
    single multi-part model and lets you assign a filament per part. Coordinates in millimetres."""
    return export_3mf_plate(path, [(name, objs if objs is not None else
                                    [o for ps in colour_parts().values() for o in ps], (0.0, 0.0, 0.0))])


# ---------- preview ----------
def render_preview(path, res=(1400, 1000), samples=48, objs=None, view=(1.0, -1.3, 0.9), dist=3.2):
    """Quick Eevee render from a 3/4 view, framed on objs (default: every colour part)."""
    s = bpy.context.scene
    objs = objs or [o for parts in colour_parts().values() for o in parts]
    pts = []
    for o in objs:
        pts += [o.matrix_world @ Vector(c) for c in o.bound_box]
    lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    ctr, rad = (lo + hi) / 2, (hi - lo).length / 2
    cam_data = bpy.data.cameras.new("PreviewCam")
    cam_data.lens = 50
    cam_data.clip_end = rad * 50
    cam = bpy.data.objects.new("PreviewCam", cam_data)
    s.collection.objects.link(cam)
    d = Vector(view).normalized()
    cam.location = ctr + d * rad * dist
    cam.rotation_euler = (ctr - cam.location).to_track_quat("-Z", "Y").to_euler()
    s.camera = cam
    for rot, energy in (((0.9, 0.2, 0.6), 4.0), ((1.2, 0.0, -2.2), 1.5)):
        ld = bpy.data.lights.new("Sun", "SUN")
        ld.energy = energy
        lo_ = bpy.data.objects.new("Sun", ld)
        lo_.rotation_euler = rot
        s.collection.objects.link(lo_)
    world = s.world or bpy.data.worlds.new("World")
    s.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.82, 0.84, 0.88, 1)
        bg.inputs[1].default_value = 0.6
    s.render.engine = "BLENDER_EEVEE"
    s.render.resolution_x, s.render.resolution_y = res
    try:
        s.eevee.taa_render_samples = samples
    except AttributeError:
        pass
    s.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)
    print("[preview]", path)
