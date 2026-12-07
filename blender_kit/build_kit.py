"""Modular interior kit: blockout builder.

Builds every kit piece, door assembly, the pillar and the props from the
manifest values below, each in its own collection, then checks every piece's
connectors by casting rays against its geometry.

Run it in Blender's Scripting workspace (open this file, then Run Script), or:
    blender --background --python build_kit.py -- --save kit_blockout.blend --render preview.png

Re-running replaces only the collections this script made; nothing else in
the scene is touched. Tested with Blender 5.2 LTS.

Conventions (match kit.json):
  - 1 cell = one 5 ft square of the D&D grid. Every size below is in feet;
    meshes are written at true size (1 Blender unit = 1 m, so 5 ft = 1.524)
    and the scene displays feet. Plan north is Blender +Y, east +X, up +Z.
  - Each piece's origin is the centre of its first cell at floor level.
    Multi-cell pieces extend east (+X) and south (-Y) from there.
  - A plan rotation of r clockwise quarter-turns is rotation_euler.z = -r * pi/2.
  - Walls are 6 in thick and sit inside their cell, so cell edges stay clean
    and a corridor square has 4 ft of clear floor.
  - Door assemblies mount on the empty named "<piece>.socket_door"; the
    opening runs along the socket's local X axis.
"""
import math
import sys

import bpy  # import bpy first: bmesh is only importable after it
import bmesh
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

# ---- manifest values --------------------------------------------------------
# All lengths in feet. FT converts to Blender units (metres) when meshes are written.
FT = 0.3048
CELL = 5.0                 # one D&D grid square
H = CELL / 2
WALL_H = 10.0
WALL_T = 0.5
FLOOR_T = 0.25
DOOR_W, DOOR_H = 4.0, 7.0  # opening; 3.5 ft clear inside the frame
RECESS_W, RECESS_D, RECESS_H = 3.0, 1.5, 6.0
PILLAR_R = 1.0             # 2 ft column, 2.4 ft round capital, set on a grid point
STAIR_DROP = 3.5           # six 7 in risers down toward the exit
LINTELS = True             # build_map turns these off: a cut plan shows no lintels
LEAF_T = 0.16              # door leaf thickness
TAG = "kit_generated"

# Connector per side, N E S W, at rotation 0: o open, w wall, d door, x exit.
PIECES = {
    "room_floor": dict(fam="room", sides="oooo"),
    "room_wall": dict(fam="room", sides="wooo"),
    "room_corner": dict(fam="room", sides="woow"),
    "room_inner_corner": dict(fam="room", sides="oooo", post=0),
    "room_door": dict(fam="room", sides="dooo"),
    "room_wall_recess": dict(fam="room", sides="wooo", recess=0),
    "corr_straight": dict(fam="corridor", sides="owow"),
    "corr_corner": dict(fam="corridor", sides="ooww"),
    "corr_tee": dict(fam="corridor", sides="wooo"),
    "corr_door": dict(fam="corridor", sides="dwow"),
    "door_neck": dict(fam="corridor", sides="owow", neck=True),
    "alcove": dict(fam="alcove", sides="owww"),
    "stair": dict(fam="stair", sides="xwow"),
    "apse_3x2": dict(fam="room", w=3, h=2, dais=True,
                     edges=lambda u, v, d: ("o" if u == 1 else "w") if (d == 0 and v == 0) else "o"),
}
DOOR_KINDS = ["door", "locked", "secret", "arch", "portcullis", "bars", "steps"]
DIRS = [Vector((0, 1)), Vector((1, 0)), Vector((0, -1)), Vector((-1, 0))]  # N E S W

MATS = {
    "kit_floor": (0.55, 0.52, 0.47),
    "kit_wall": (0.36, 0.35, 0.34),
    "kit_trim": (0.66, 0.61, 0.52),
    "kit_wood": (0.36, 0.22, 0.12),
    "kit_metal": (0.13, 0.13, 0.15),
    "kit_prop": (0.52, 0.37, 0.22),
}
MI = {name: i for i, name in enumerate(MATS)}


# ---- helpers ----------------------------------------------------------------
def material(name):
    m = bpy.data.materials.get(name)
    if m is None:
        m = bpy.data.materials.new(name)
        m[TAG] = True
    col = MATS[name]
    m.diffuse_color = (*col, 1.0)
    if bpy.app.version < (5, 0, 0):
        m.use_nodes = True
    if m.node_tree:
        bsdf = m.node_tree.nodes.get("Principled BSDF")
        if bsdf:
            bsdf.inputs["Base Color"].default_value = (*col, 1.0)
            bsdf.inputs["Roughness"].default_value = 0.85
    return m


def box(bm, x0, x1, y0, y1, z0, z1, mat="kit_wall"):
    x0, x1 = sorted((x0, x1))
    y0, y1 = sorted((y0, y1))
    z0, z1 = sorted((z0, z1))
    v = [bm.verts.new(p) for p in [
        (x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
        (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]]
    for f in [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]:
        face = bm.faces.new([v[i] for i in f])
        face.material_index = MI[mat]


def prism(bm, pts, z0, z1, mat="kit_trim"):
    """Convex polygon pts (x, y) in counter-clockwise order, extruded z0..z1."""
    lo = [bm.verts.new((x, y, z0)) for x, y in pts]
    hi = [bm.verts.new((x, y, z1)) for x, y in pts]
    faces = [list(reversed(lo)), hi]
    n = len(pts)
    faces += [[lo[i], lo[(i + 1) % n], hi[(i + 1) % n], hi[i]] for i in range(n)]
    for f in faces:
        bm.faces.new(f).material_index = MI[mat]


def prism_xz(bm, pts, y0, y1, mat="kit_trim"):
    """Convex polygon pts (x, z) counter-clockwise seen from -Y, extruded y0..y1."""
    a = [bm.verts.new((x, y0, z)) for x, z in pts]
    b = [bm.verts.new((x, y1, z)) for x, z in pts]
    n = len(pts)
    faces = [a, list(reversed(b))]
    faces += [[a[(i + 1) % n], a[i], b[i], b[(i + 1) % n]] for i in range(n)]
    for f in faces:
        bm.faces.new(f).material_index = MI[mat]


def cylinder(bm, r, z0, z1, segments=20, mat="kit_trim", at=(0, 0)):
    ret = bmesh.ops.create_cone(bm, cap_ends=True, segments=segments, radius1=r, radius2=r,
                                depth=z1 - z0,
                                matrix=Matrix.Translation((at[0], at[1], (z0 + z1) / 2)))
    for f in {f for v in ret["verts"] for f in v.link_faces}:
        f.material_index = MI[mat]


def to_xy(cx, cy, d, a, dep):
    """Point on side d of the cell centred (cx, cy): a runs along the edge
    (-1..1, clockwise), dep is the distance in from the edge (negative = outside)."""
    if d == 0:
        return cx + a, cy + H - dep
    if d == 1:
        return cx + H - dep, cy - a
    if d == 2:
        return cx - a, cy - H + dep
    return cx - H + dep, cy + a


def side_box(bm, cx, cy, d, a0, a1, dep0, dep1, z0, z1, mat="kit_wall"):
    p, q = to_xy(cx, cy, d, a0, dep0), to_xy(cx, cy, d, a1, dep1)
    box(bm, p[0], q[0], p[1], q[1], z0, z1, mat)


def side_of(spec, u, v, d):
    return spec["edges"](u, v, d) if "edges" in spec else spec["sides"][d]


def builds_corner(spec, t):
    return t == "w" or (t == "d" and spec["fam"] == "room")


def new_object(name, bm, coll, mats):
    me = bpy.data.meshes.new(name)
    bmesh.ops.scale(bm, vec=(FT, FT, FT), verts=bm.verts)
    bm.to_mesh(me)
    bm.free()
    me[TAG] = True
    for m in mats:
        me.materials.append(material(m))
    ob = bpy.data.objects.new(name, me)
    ob[TAG] = True
    coll.objects.link(ob)
    return ob


def m(v):
    """Feet to Blender units."""
    return tuple(c * FT for c in v)


def empty(name, coll, parent, loc, rot_z=0.0, size=1.0):
    e = bpy.data.objects.new(name, None)
    e.empty_display_type = "ARROWS"
    e.empty_display_size = size * FT
    e.location = m(loc)
    e.rotation_euler.z = rot_z
    e.parent = parent
    e[TAG] = True
    coll.objects.link(e)
    return e


def label(text, coll, loc, size=0.9):
    cu = bpy.data.curves.new(text, "FONT")
    cu.body = text
    cu.size = size * FT
    cu[TAG] = True
    ob = bpy.data.objects.new("label." + text, cu)
    ob.location = m(loc)
    ob[TAG] = True
    coll.objects.link(ob)
    return ob


def collection(name, parent):
    c = bpy.data.collections.new(name)
    c[TAG] = True
    parent.children.link(c)
    return c


def clear_previous():
    for c in [c for c in bpy.data.collections if c.get(TAG)]:
        for ob in list(c.objects):
            bpy.data.objects.remove(ob, do_unlink=True)
        bpy.data.collections.remove(c)
    for ob in [o for o in bpy.data.objects if o.get(TAG)]:
        bpy.data.objects.remove(ob, do_unlink=True)
    for store in (bpy.data.meshes, bpy.data.curves):
        for d in [d for d in store if d.get(TAG) and d.users == 0]:
            store.remove(d)


# ---- pieces -------------------------------------------------------------------
def build_piece_mesh(spec):
    """Return (bmesh, sockets) for one piece in its local frame."""
    bm = bmesh.new()
    w, h = spec.get("w", 1), spec.get("h", 1)
    inside = lambda u, v: 0 <= u < w and 0 <= v < h
    sockets = []
    for v in range(h):
        for u in range(w):
            cx, cy = u * CELL, -v * CELL
            sides = [side_of(spec, u, v, d) if not inside(u + DIRS[d].x, v - DIRS[d].y) else "o"
                     for d in range(4)]
            # floor (stairs build their own)
            if spec["fam"] != "stair":
                box(bm, cx - H, cx + H, cy - H, cy + H, -FLOOR_T, 0, "kit_floor")
            for d, t in enumerate(sides):
                prev_t, next_t = sides[(d + 3) % 4], sides[(d + 1) % 4]
                a0 = -H + (WALL_T if d % 2 and builds_corner(spec, prev_t) else 0)
                a1 = H - (WALL_T if d % 2 and builds_corner(spec, next_t) else 0)
                if t == "w" and spec.get("recess") == d:
                    rw = RECESS_W / 2
                    side_box(bm, cx, cy, d, a0, -rw, 0, WALL_T, 0, WALL_H)
                    side_box(bm, cx, cy, d, rw, a1, 0, WALL_T, 0, WALL_H)
                    side_box(bm, cx, cy, d, -rw, rw, 0, WALL_T, RECESS_H, WALL_H)
                    # the niche reaches into the cell behind the wall
                    side_box(bm, cx, cy, d, -rw - WALL_T, rw + WALL_T, -RECESS_D - WALL_T, -RECESS_D, 0, RECESS_H + WALL_T)
                    side_box(bm, cx, cy, d, -rw - WALL_T, -rw, -RECESS_D, 0, 0, RECESS_H + WALL_T)
                    side_box(bm, cx, cy, d, rw, rw + WALL_T, -RECESS_D, 0, 0, RECESS_H + WALL_T)
                    side_box(bm, cx, cy, d, -rw, rw, -RECESS_D, 0, RECESS_H, RECESS_H + WALL_T)
                    side_box(bm, cx, cy, d, -rw, rw, -RECESS_D, 0, -FLOOR_T, 0, "kit_floor")
                    sx, sy = to_xy(cx, cy, d, 0, -RECESS_D / 2)
                    sockets.append(("socket_prop_slot", (sx, sy, 0), -d * math.pi / 2))
                elif t == "w":
                    zlo = -STAIR_DROP if spec["fam"] == "stair" else 0  # line the stairwell
                    side_box(bm, cx, cy, d, a0, a1, 0, WALL_T, zlo, WALL_H)
                elif t == "d" and spec["fam"] == "room":
                    dw = DOOR_W / 2
                    side_box(bm, cx, cy, d, a0, -dw, 0, WALL_T, 0, WALL_H)
                    side_box(bm, cx, cy, d, dw, a1, 0, WALL_T, 0, WALL_H)
                    if LINTELS:
                        side_box(bm, cx, cy, d, -dw, dw, 0, WALL_T, DOOR_H, WALL_H)
                    sx, sy = to_xy(cx, cy, d, 0, WALL_T / 2)
                    sockets.append(("socket_door", (sx, sy, 0), -d * math.pi / 2))
            # corner posts close corridor-style junctions and inner room corners
            corners = []
            if spec["fam"] in ("corridor", "stair", "alcove"):
                corners = [k for k in range(4) if sides[k] != "w" and sides[(k + 1) % 4] != "w"]
            if spec.get("post") is not None:
                corners.append(spec["post"])
            for k in corners:
                sx = 1 if k in (0, 1) else -1
                sy = 1 if k in (0, 3) else -1
                box(bm, cx + sx * H, cx + sx * (H - WALL_T), cy + sy * H, cy + sy * (H - WALL_T), 0, WALL_H)
            if spec.get("neck"):
                sockets.append(("socket_door", (cx, cy, 0), 0.0))
            if spec["fam"] == "stair":
                box(bm, cx - H, cx + H, cy - H, cy - 1.0, -FLOOR_T, 0, "kit_floor")
                steps, top, bottom = 6, -1.0, H
                depth = (bottom - top) / steps
                for i in range(steps):
                    y0 = cy + top + i * depth
                    box(bm, cx - H + WALL_T, cx + H - WALL_T, y0, y0 + depth, -STAIR_DROP, -(i + 1) * STAIR_DROP / steps, "kit_trim")
    if spec.get("dais"):
        # half-round two-step platform against the middle of the north edge
        c = Vector((CELL * (w - 1) / 2, H))
        for r, z in ((6.5, 0.5), (5.0, 1.0)):
            pts = [(c.x + r * math.cos(a), c.y - r * math.sin(a))
                   for a in [math.pi * i / 24 for i in range(25)]]
            prism(bm, list(reversed(pts)), 0, z)
    return bm, sockets


def check_piece(spec, bm):
    """Ray-test every outside edge against its declared connector."""
    tree = BVHTree.FromBMesh(bm)
    w, h = spec.get("w", 1), spec.get("h", 1)
    inside = lambda u, v: 0 <= u < w and 0 <= v < h
    problems = []

    def hit(origin, d, z):
        o = Vector((origin.x, origin.y, z))
        loc, *_ = tree.ray_cast(o, Vector((DIRS[d].x, DIRS[d].y, 0)), H + 0.05)
        return loc is not None

    for v in range(h):
        for u in range(w):
            centre = Vector((u * CELL, -v * CELL))
            for d in range(4):
                if inside(u + DIRS[d].x, v - DIRS[d].y):
                    continue
                t = side_of(spec, u, v, d)
                along = Vector((DIRS[d].y, -DIRS[d].x))  # clockwise along the edge
                at = lambda a: centre + along * a
                name = "NESW"[d]
                if t == "w" and not any(hit(at(a), d, 5.0) for a in (-1.75, 0, 1.75)):
                    problems.append(f"cell ({u},{v}) {name}: declared wall, no wall found")
                elif t in "ox" and any(hit(at(a), d, 5.0) for a in (-1.25, 0, 1.25)):
                    problems.append(f"cell ({u},{v}) {name}: declared {t}, but something blocks it")
                elif t == "d":
                    if hit(at(0), d, 4.0):
                        problems.append(f"cell ({u},{v}) {name}: doorway is blocked")
                    if spec["fam"] == "room" and not hit(at(0), d, 8.5):
                        problems.append(f"cell ({u},{v}) {name}: no lintel above the doorway")
    # geometry must stay inside the footprint, except a recess reaching behind its wall
    xs = [v.co.x for v in bm.verts]
    ys = [v.co.y for v in bm.verts]
    slack = RECESS_D + WALL_T + 1e-4 if spec.get("recess") is not None else 1e-4
    if min(xs) < -H - 1e-4 or max(xs) > CELL * w - H + 1e-4 or min(ys) < -CELL * h + H - 1e-4 or max(ys) > H + slack:
        problems.append("geometry leaves the footprint")
    return problems


# ---- door assemblies, pillar, props ----------------------------------------------
def door_assembly(kind, coll, loc):
    """Frame plus moving parts as separate objects; opening runs along local X."""
    dw, fw, fd = DOOR_W / 2, 0.25, 0.3
    bm = bmesh.new()
    if kind != "secret":
        box(bm, -dw, -dw + fw, -fd, fd, 0, DOOR_H, "kit_wood")
        box(bm, dw - fw, dw, -fd, fd, 0, DOOR_H, "kit_wood")
    if kind in ("door", "locked", "portcullis") and LINTELS:
        box(bm, -dw, dw, -fd, fd, DOOR_H - fw, DOOR_H, "kit_wood")
    if kind == "arch" and LINTELS:
        r0, r1, zc, n = dw - fw, dw, DOOR_H - dw, 10
        for i in range(n):
            a0, a1 = math.pi * i / n, math.pi * (i + 1) / n
            pts = [(r1 * math.cos(a0), zc + r1 * math.sin(a0)), (r1 * math.cos(a1), zc + r1 * math.sin(a1)),
                   (r0 * math.cos(a1), zc + r0 * math.sin(a1)), (r0 * math.cos(a0), zc + r0 * math.sin(a0))]
            prism_xz(bm, list(reversed(pts)), -fd, fd, "kit_trim")
    if kind == "steps":
        bm.free()
        bm = bmesh.new()
        box(bm, -dw, dw, 0, H, 0, 0.5, "kit_trim")
        box(bm, -dw, dw, -0.8, 0, 0, 0.25, "kit_trim")
    frame = new_object(f"door.{kind}", bm, coll, MATS)
    frame.location = m(loc)
    frame["door_kind"] = kind
    inner = dw - fw
    if kind in ("door", "locked"):
        for side, sgn in (("L", -1), ("R", 1)):
            bm = bmesh.new()
            box(bm, 0, -sgn * inner, -LEAF_T / 2, LEAF_T / 2, 0, DOOR_H - fw, "kit_wood")
            if kind == "locked" and side == "L":
                box(bm, inner - 0.4, inner - 0.1, -LEAF_T / 2 - 0.17, -LEAF_T / 2, 3.0, 3.6, "kit_metal")
            leaf = new_object(f"door.{kind}.leaf_{side}", bm, coll, MATS)
            leaf.parent = frame
            leaf.location = m((sgn * inner, 0, 0))  # pivots at the jamb; slides along X
    elif kind == "secret":
        bm = bmesh.new()
        box(bm, 0, 2 * dw, -WALL_T / 2, WALL_T / 2, 0, DOOR_H, "kit_wall")
        panel = new_object("door.secret.panel", bm, coll, MATS)
        panel.parent = frame
        panel.location = m((-dw, 0, 0))  # hinged at its west edge
    elif kind in ("portcullis", "bars"):
        bm = bmesh.new()
        n = 8
        for i in range(n):
            x = -inner + (2 * inner) * (i + 0.5) / n
            box(bm, x - 0.07, x + 0.07, -0.07, 0.07, 0, DOOR_H - fw, "kit_metal")
        for z in (1.5, 3.8, 6.1):
            box(bm, -inner, inner, -0.12, 0.12, z, z + 0.15, "kit_metal")
        gate = new_object(f"door.{kind}.gate", bm, coll, MATS)
        gate.parent = frame
        gate["moves"] = "up" if kind == "portcullis" else "fixed"
    return frame


def pillar(coll, loc):
    bm = bmesh.new()
    cylinder(bm, 1.15, 0, 0.6, segments=24)
    cylinder(bm, PILLAR_R, 0.6, WALL_H - 0.6)
    cylinder(bm, 1.2, WALL_H - 0.6, WALL_H, segments=24)  # round capital reads as a column from above
    ob = new_object("pillar", bm, coll, MATS)
    ob.location = m(loc)
    ob["placement"] = "grid point"
    return ob


def crate(coll, loc):
    bm = bmesh.new()
    box(bm, -1.0, 1.0, -1.0, 1.0, 0, 2.0, "kit_prop")
    ob = new_object("prop.crate", bm, coll, MATS)
    ob.location = m(loc)
    ob["placement"] = "floor"
    return ob


def console(coll, loc):
    bm = bmesh.new()
    box(bm, -1.25, 1.25, -0.6, 0.6, 0, 2.5, "kit_metal")
    prism_xz(bm, [(-1.25, 2.5), (1.25, 2.5), (1.25, 3.25), (-1.25, 3.25)], -0.6, 0.25, "kit_metal")
    ob = new_object("prop.console", bm, coll, MATS)
    ob.location = m(loc)
    ob["placement"] = "floor or slot"
    return ob


# ---- build ---------------------------------------------------------------------
def build():
    clear_previous()
    scene = bpy.context.scene
    scene.unit_settings.system = "IMPERIAL"
    scene.unit_settings.length_unit = "FEET"
    scene.unit_settings.scale_length = 1.0
    root = collection("Modular kit", scene.collection)
    c_pieces = collection("Kit pieces", root)
    c_doors = collection("Door assemblies", root)
    c_props = collection("Pillar and props", root)
    c_labels = collection("Kit labels", root)

    report, x = [], 0.0
    for name, spec in PIECES.items():
        w, h = spec.get("w", 1), spec.get("h", 1)
        bm, sockets = build_piece_mesh(spec)
        problems = check_piece(spec, bm)
        ob = new_object(name, bm, c_pieces, MATS)
        ob.location = m((x + H, 0, 0))
        ob["kit_piece"] = name
        ob["family"] = spec["fam"]
        ob["footprint_squares"] = [w, h]
        ob["square_ft"] = CELL
        if "sides" in spec:
            ob["sides_NESW"] = spec["sides"]
        for sname, loc, rz in sockets:
            empty(f"{name}.{sname}", c_pieces, ob, loc, rz)
        label(name, c_labels, (x, -CELL * h + H - 2.0, 0))
        report.append((name, problems))
        x += CELL * w + 4.0

    x = 0.0
    for kind in DOOR_KINDS:
        door_assembly(kind, c_doors, (x + 2.5, -16, 0))
        label(f"door: {kind}", c_labels, (x, -19, 0))
        x += 9
    pillar(c_props, (2.5, -33, 0))
    label("pillar", c_labels, (0, -36.5, 0))
    crate(c_props, (11.5, -33, 0))
    label("crate", c_labels, (9, -36.5, 0))
    console(c_props, (20.5, -33, 0))
    label("console", c_labels, (18, -36.5, 0))

    failed = [(n, p) for n, p in report if p]
    lines = [f"Modular kit check: {len(report) - len(failed)} of {len(report)} pieces match their connectors."]
    for n, p in failed:
        lines += [f"  {n}: {msg}" for msg in p]
    txt = bpy.data.texts.get("kit_check_report") or bpy.data.texts.new("kit_check_report")
    txt.clear()
    txt.write("\n".join(lines) + "\n")
    print("\n".join(lines))
    return root, x


def preview_camera(root, render_path):
    coll = collection("Kit preview", root)
    cam_data = bpy.data.cameras.new("kit_topdown")
    cam_data.type = "ORTHO"
    # three-quarter view so wall faces read; frame every generated object
    bpy.context.view_layer.update()
    pts = [o.matrix_world @ Vector(c) for o in bpy.data.objects
           if o.get(TAG) and o.type in ("MESH", "FONT") for c in o.bound_box]
    cam = bpy.data.objects.new("kit_topdown", cam_data)
    cam.rotation_euler = (math.radians(45), 0, math.radians(12))
    bpy.context.view_layer.update()
    inv = cam.rotation_euler.to_matrix().transposed()
    local = [inv @ p for p in pts]
    xs, ys = [p.x for p in local], [p.y for p in local]
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    width, height = max(xs) - min(xs), max(ys) - min(ys)
    cam_data.ortho_scale = max(width, height * 2400 / 1100) * 1.06
    cam.location = cam.rotation_euler.to_matrix() @ Vector((cx, cy, 60))
    cam[TAG] = True
    coll.objects.link(cam)
    sun_data = bpy.data.lights.new("kit_sun", "SUN")
    sun_data.energy = 3.5
    sun_data.angle = math.radians(3)
    sun = bpy.data.objects.new("kit_sun", sun_data)
    sun.rotation_euler = (math.radians(28), math.radians(-18), 0)
    sun[TAG] = True
    coll.objects.link(sun)
    scene = bpy.context.scene
    scene.camera = cam
    if scene.world is None:
        scene.world = bpy.data.worlds.new("kit_world")
    scene.world.color = (0.08, 0.08, 0.09)
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 24
    scene.cycles.device = "CPU"
    scene.render.resolution_x, scene.render.resolution_y = 2400, 1100
    scene.render.filepath = render_path
    scene.render.image_settings.file_format = "PNG"
    bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    root, _ = build()
    if "--render" in args:
        preview_camera(root, args[args.index("--render") + 1])
    if "--save" in args:
        bpy.ops.wm.save_as_mainfile(filepath=args[args.index("--save") + 1])
