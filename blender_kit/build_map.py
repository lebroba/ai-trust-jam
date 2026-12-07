"""Battle map builder: One Page Dungeon export -> kit layout -> Blender scene -> top-down render.

Usage (Blender's Scripting workspace: set JSON_PATH below, then Run Script), or headless:
    blender --background --python build_map.py -- basilica_of_the_void.json --out maps/basilica --px 140

Writes, next to --out:
    <out>.png          battle map, no grid (most VTTs draw their own)
    <out>_grid.png     the same with a 5 ft grid drawn on (needs Pillow; skipped without it)
    <out>.json         map data for a VTT: walls, doors, pillars, water, notes, in grid squares
    <out>.blend        the assembled scene (with --save)

Needs build_kit.py in the same folder. The scene is built from the kit pieces at 5 ft
per square, with walls cut at 5 ft like a plan section and rock filling everything
between rooms.
"""
import json
import math
import os
import sys

import bpy
import bmesh
from mathutils import Vector

HERE = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else bpy.path.abspath("//")
sys.path.insert(0, HERE)
import build_kit as kit  # noqa: E402

JSON_PATH = ""            # set this when running from the Scripting workspace
CUT_H = 5.0               # plan-section height for walls, feet
MARGIN = 1                # rock border around the layout, squares
DX, DY = [0, 1, 0, -1], [-1, 0, 1, 0]  # N E S W, plan y runs south
KIND = {1: "door", 2: "arch", 4: "portcullis", 5: "locked", 6: "secret", 7: "bars", 9: "steps"}
FIT = ["room_floor", "room_wall", "room_corner", "room_door",
       "corr_straight", "corr_corner", "corr_tee", "alcove"]


# ---- import: port of the proposal page's opd() ---------------------------------------
def fit_in(want):
    for m in FIT:
        s = kit.PIECES[m]["sides"]
        for r in range(4):
            if all(s[(d - r + 4) % 4] == want[d] for d in range(4)):
                return m, r
    return None


def import_opd(J):
    log, D = [], J["doors"]
    dk = {(d["x"], d["y"]): d for d in D}
    rooms = [r for r in J["rects"] if not (r["w"] == 1 and r["h"] == 1 and (r["x"], r["y"]) in dk)]
    cells = [(r["x"] + i, r["y"] + j) for r in J["rects"] for i in range(r["w"]) for j in range(r["h"])]
    cells += list(dk)
    min_x, min_y = min(c[0] for c in cells), min(c[1] for c in cells)
    max_x, max_y = max(c[0] for c in cells), max(c[1] for c in cells)
    ox, oy = MARGIN - min_x, MARGIN - min_y
    L = dict(cols=max_x - min_x + 1 + 2 * MARGIN, rows=max_y - min_y + 1 + 2 * MARGIN, offset=[ox, oy],
             mods=[], pillars=[], water=[], notes=[], log=log)
    floor = {}
    for i, r in enumerate(rooms):
        for y in range(r["y"], r["y"] + r["h"]):
            for x in range(r["x"], r["x"] + r["w"]):
                floor[(x, y)] = i
    di_of = lambda v: 0 if v["y"] < 0 else 1 if v["x"] > 0 else 2 if v["y"] > 0 else 3
    for (x, y), i in floor.items():
        want = []
        for d in range(4):
            k = (x + DX[d], y + DY[d])
            dd = dk.get(k)
            want.append("o" if floor.get(k) == i or (dd and di_of(dd["dir"]) % 2 == d % 2) else "w")
        f = fit_in(want)
        if f:
            L["mods"].append(dict(m=f[0], r=f[1], x=x + ox, y=y + oy))
        else:
            log.append(f"No kit piece fits ({x}, {y}); left as rock")
    for d in D:
        di = di_of(d["dir"])
        a = (d["x"] + DX[di], d["y"] + DY[di]) in floor
        b = (d["x"] - DX[di], d["y"] - DY[di]) in floor
        x, y = d["x"] + ox, d["y"] + oy
        if a and b:
            if d["type"] == 0:
                L["mods"].append(dict(m="corr_straight", r=di % 2, x=x, y=y))
            else:
                L["mods"].append(dict(m="door_neck", r=di % 2, x=x, y=y, k=KIND.get(d["type"], "door")))
        elif a or b:
            rd = di if a else (di + 2) % 4
            if d["type"] in (3, 8):
                L["mods"].append(dict(m="stair", r=(rd + 2) % 4, x=x, y=y,
                                      k="entrance" if d["type"] == 3 else "exit"))
            else:
                log.append(f"Door at ({d['x']}, {d['y']}) has a room on one side only")
                L["mods"].append(dict(m="door_neck", r=di % 2, x=x, y=y, k=KIND.get(d["type"], "door")))
        else:
            log.append(f"Door at ({d['x']}, {d['y']}) touches no room; skipped")
    L["pillars"] = [[c["x"] + ox, c["y"] + oy] for c in J.get("columns", [])]
    for w in J.get("water", []):
        if (w["x"], w["y"]) in floor:
            L["water"].append([w["x"] + ox, w["y"] + oy])
        else:
            log.append(f"Water square ({w['x']}, {w['y']}) lies outside every room; dropped")
    for n in J.get("notes", []):
        if n.get("pos"):
            L["notes"].append(dict(ref=str(n.get("ref", "")), text=n.get("text", ""),
                                   at=[n["pos"]["x"] + ox, n["pos"]["y"] + oy]))
    log.insert(0, f"Imported {len(rooms)} rooms, {len(D)} door squares, {len(L['pillars'])} columns, "
                  f"{len(L['water'])} water squares; {len(L['mods'])} kit pieces placed.")
    return L


def side(mod, D):
    return kit.PIECES[mod["m"]]["sides"][(D - mod["r"] + 4) % 4]


# ---- materials ------------------------------------------------------------------------
def nodes_for(mat):
    if bpy.app.version < (5, 0, 0):
        mat.use_nodes = True
    nt = mat.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bsdf.outputs[0], out.inputs["Surface"])
    pos = nt.nodes.new("ShaderNodeNewGeometry")  # world-space position: textures run across pieces
    return nt, bsdf, pos.outputs["Position"]


def noise(nt, vec, scale, detail=6.0, rough=0.6):
    n = nt.nodes.new("ShaderNodeTexNoise")
    n.inputs["Scale"].default_value = scale
    n.inputs["Detail"].default_value = detail
    n.inputs["Roughness"].default_value = rough
    nt.links.new(vec, n.inputs["Vector"])
    return n.outputs["Fac"]


def ramp(nt, fac, c0, c1):
    r = nt.nodes.new("ShaderNodeValToRGB")
    r.color_ramp.elements[0].color = (*c0, 1)
    r.color_ramp.elements[1].color = (*c1, 1)
    nt.links.new(fac, r.inputs["Fac"])
    return r.outputs["Color"]


def mix(nt, a, b, fac):
    m = nt.nodes.new("ShaderNodeMix")
    m.data_type = "RGBA"
    m.blend_type = "MULTIPLY"
    m.inputs["Factor"].default_value = fac
    nt.links.new(a, m.inputs[6])
    nt.links.new(b, m.inputs[7])
    return m.outputs[2]


def bump(nt, bsdf, height, strength):
    b = nt.nodes.new("ShaderNodeBump")
    b.inputs["Strength"].default_value = strength
    nt.links.new(height, b.inputs["Height"])
    nt.links.new(b.outputs["Normal"], bsdf.inputs["Normal"])


def setup_materials():
    slab = 2.5 * kit.FT  # flagstones: four per grid square

    m = kit.material("kit_floor")
    nt, bsdf, pos = nodes_for(m)
    br = nt.nodes.new("ShaderNodeTexBrick")
    br.offset = 0.5
    br.inputs["Scale"].default_value = 1.0
    br.inputs["Brick Width"].default_value = slab
    br.inputs["Row Height"].default_value = slab / 2
    br.inputs["Mortar Size"].default_value = 0.012
    br.inputs["Mortar Smooth"].default_value = 0.3
    br.inputs["Color1"].default_value = (0.42, 0.39, 0.34, 1)
    br.inputs["Color2"].default_value = (0.33, 0.31, 0.28, 1)
    br.inputs["Mortar"].default_value = (0.09, 0.085, 0.08, 1)
    nt.links.new(pos, br.inputs["Vector"])
    grime = ramp(nt, noise(nt, pos, 1.3), (0.55, 0.52, 0.48), (1.0, 1.0, 1.0))
    speck = ramp(nt, noise(nt, pos, 18.0, 8, 0.7), (0.8, 0.8, 0.8), (1.0, 1.0, 1.0))
    col = mix(nt, mix(nt, br.outputs["Color"], grime, 1.0), speck, 1.0)
    nt.links.new(col, bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.8
    bump(nt, bsdf, br.outputs["Fac"], 0.35)

    for name, c0, c1, sc in (("kit_wall", (0.12, 0.11, 0.10), (0.24, 0.22, 0.20), 6.0),
                             ("kit_rock", (0.018, 0.017, 0.016), (0.06, 0.055, 0.05), 2.5),
                             ("kit_trim", (0.30, 0.29, 0.27), (0.52, 0.50, 0.46), 4.0)):
        if name not in kit.MATS:
            kit.MATS[name] = c1
        m = kit.material(name)
        nt, bsdf, pos = nodes_for(m)
        f = noise(nt, pos, sc, 10, 0.65)
        nt.links.new(ramp(nt, f, c0, c1), bsdf.inputs["Base Color"])
        bsdf.inputs["Roughness"].default_value = 0.9
        bump(nt, bsdf, f, 0.6)

    m = kit.material("kit_wood")
    nt, bsdf, pos = nodes_for(m)
    wave = nt.nodes.new("ShaderNodeTexWave")
    wave.wave_type = "BANDS"
    wave.inputs["Scale"].default_value = 6.0
    wave.inputs["Distortion"].default_value = 6.0
    nt.links.new(pos, wave.inputs["Vector"])
    nt.links.new(ramp(nt, wave.outputs["Fac"], (0.16, 0.08, 0.035), (0.34, 0.19, 0.08)), bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.7

    kit.MATS["kit_water"] = (0.05, 0.16, 0.18)
    m = kit.material("kit_water")
    nt, bsdf, pos = nodes_for(m)
    f = noise(nt, pos, 3.0, 4, 0.5)
    nt.links.new(ramp(nt, f, (0.02, 0.07, 0.08), (0.06, 0.20, 0.21)), bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.08
    bump(nt, bsdf, noise(nt, pos, 9.0, 3, 0.5), 0.15)


# ---- assembly ------------------------------------------------------------------------
def cell_xy(x, y):
    """Layout square -> Blender location of its centre (feet)."""
    return x * kit.CELL, -y * kit.CELL


def block_object(name, coll, rects, z0, z1, mat):
    """One mesh of axis-aligned boxes; rects in feet (x0, x1, y0, y1)."""
    bm = bmesh.new()
    for x0, x1, y0, y1 in rects:
        kit.box(bm, x0, x1, y0, y1, z0, z1, mat)
    ob = kit.new_object(name, bm, coll, kit.MATS)
    return ob


def build_scene(L):
    kit.clear_previous()
    kit.WALL_H = CUT_H
    kit.LINTELS = False
    kit.LEAF_T = 0.35  # reads as a door from above
    kit.MATS.setdefault("kit_rock", (0.15, 0.14, 0.13))
    kit.MATS.setdefault("kit_water", (0.05, 0.16, 0.18))
    kit.MI.clear()
    kit.MI.update({n: i for i, n in enumerate(kit.MATS)})
    scene = bpy.context.scene
    scene.unit_settings.system = "IMPERIAL"
    scene.unit_settings.length_unit = "FEET"
    setup_materials()

    root = kit.collection("Battle map", scene.collection)
    c_src = kit.collection("Map piece meshes", root)
    c_arch = kit.collection("Map architecture", root)
    c_doors = kit.collection("Map doors", root)
    c_props = kit.collection("Map pillars and water", root)
    c_src.hide_render = True
    c_src.hide_viewport = True

    meshes = {}
    for name in sorted({p["m"] for p in L["mods"]}):
        bm, _ = kit.build_piece_mesh(kit.PIECES[name])
        meshes[name] = kit.new_object("src." + name, bm, c_src, kit.MATS).data

    used = set()
    for p in L["mods"]:
        ob = bpy.data.objects.new(f"{p['m']}.{p['x']}_{p['y']}", meshes[p["m"]])
        ob[kit.TAG] = True
        ob.location = kit.m((*cell_xy(p["x"], p["y"]), 0))
        ob.rotation_euler.z = -p["r"] * math.pi / 2
        ob["kit_piece"], ob["cell"], ob["rotation"] = p["m"], [p["x"], p["y"]], p["r"]
        c_arch.objects.link(ob)
        used.add((p["x"], p["y"]))
        if p["m"] == "door_neck":
            fr = kit.door_assembly(p["k"], c_doors, (*cell_xy(p["x"], p["y"]), 0))
            fr.rotation_euler.z = -p["r"] * math.pi / 2
            fr.name = f"door.{p['k']}.{p['x']}_{p['y']}"

    H = kit.H
    rock = []
    for y in range(L["rows"]):
        for x in range(L["cols"]):
            if (x, y) not in used:
                cx, cy = cell_xy(x, y)
                rock.append((cx - H, cx + H, cy - H, cy + H))
    block_object("rock_fill", c_arch, rock, -kit.STAIR_DROP - 0.5, CUT_H, "kit_rock")

    for vx, vy in L["pillars"]:
        cx, cy = cell_xy(vx, vy)
        kit.pillar(c_props, (cx - H, cy + H, 0)).name = f"pillar.{vx}_{vy}"
    if L["water"]:
        bm = bmesh.new()
        for x, y in L["water"]:
            cx, cy = cell_xy(x, y)
            kit.box(bm, cx - H, cx + H, cy - H, cy + H, 0, 0.08, "kit_water")
        kit.new_object("water", bm, c_props, kit.MATS)
    return root


def merge_walls(segs):
    """Join unit edges that continue in a straight line into one wall each."""
    out = []
    for horiz in (True, False):
        lines = {}
        for (a, b) in segs:
            if (a[1] == b[1]) == horiz:
                key, lo = (a[1], a[0]) if horiz else (a[0], a[1])
                lines.setdefault(key, []).append(lo)
        for key, los in sorted(lines.items()):
            los.sort()
            start = prev = los[0]
            for lo in los[1:] + [None]:
                if lo is not None and lo == prev + 1:
                    prev = lo
                    continue
                out.append([[start, key], [prev + 1, key]] if horiz else [[key, start], [key, prev + 1]])
                if lo is not None:
                    start = prev = lo
    return out


# ---- VTT data --------------------------------------------------------------------------
def map_data(L, J, image, px):
    """Walls and doors on square edges, in image squares (0,0 = top-left of the image)."""
    walls, doors, exits = set(), [], []
    corners = [(0, 0), (1, 0), (1, 1), (0, 1)]  # NW NE SE SW offsets
    edge = lambda x, y, d: tuple(sorted([(x + corners[d][0], y + corners[d][1]),
                                         (x + corners[(d + 1) % 4][0], y + corners[(d + 1) % 4][1])]))
    for p in L["mods"]:
        for d in range(4):
            s = side(p, d)
            if s == "w":
                walls.add(edge(p["x"], p["y"], d))
            elif s == "x":
                exits.append(dict(kind=p.get("k", "exit"), square=[p["x"], p["y"]], edge=list(map(list, edge(p["x"], p["y"], d)))))
        if p["m"] == "door_neck":
            x, y = p["x"], p["y"]
            seg = [[x, y + 0.5], [x + 1, y + 0.5]] if p["r"] % 2 == 0 else [[x + 0.5, y], [x + 0.5, y + 1]]
            kind = p["k"]
            doors.append(dict(kind=kind, square=[x, y], line=seg,
                              state={"arch": "open", "secret": "hidden", "bars": "sealed"}.get(kind, "closed"),
                              blocks_sight=kind not in ("arch", "portcullis", "bars"),
                              needs_key=kind == "locked", opens_with_lever=kind == "portcullis"))
    ox, oy = L["offset"]
    return {
        "format": "kit-battlemap/1",
        "title": J.get("title", ""),
        "story": J.get("story", ""),
        "image": os.path.basename(image),
        "square_ft": 5,
        "px_per_square": px,
        "size_squares": [L["cols"], L["rows"]],
        "size_px": [L["cols"] * px, L["rows"] * px],
        "coordinates": "grid squares from the image's top-left corner; x east, y south",
        "source_offset": {"note": "image square = export square + offset", "offset": [ox, oy]},
        "walls": merge_walls(walls),
        "doors": doors,
        "stairs": exits,
        "pillars": [{"point": p, "diameter_ft": 2} for p in L["pillars"]],
        "water": L["water"],
        "notes": L["notes"],
        "import_log": L["log"],
    }


# ---- render ----------------------------------------------------------------------------
def render(L, root, out_png, px, samples):
    coll = kit.collection("Map camera and light", root)
    cam_data = bpy.data.cameras.new("map_camera")
    cam_data.type = "ORTHO"
    w, h = L["cols"] * kit.CELL * kit.FT, L["rows"] * kit.CELL * kit.FT
    cam_data.ortho_scale = max(w, h)
    cam_data.clip_end = 200
    cam = bpy.data.objects.new("map_camera", cam_data)
    x0, y0 = -kit.H * kit.FT, kit.H * kit.FT  # top-left corner of square (0, 0)
    cam.location = (x0 + w / 2, y0 - h / 2, 50)
    cam[kit.TAG] = True
    coll.objects.link(cam)

    sun_data = bpy.data.lights.new("map_sun", "SUN")
    sun_data.energy = 3.2
    sun_data.angle = math.radians(4)
    sun = bpy.data.objects.new("map_sun", sun_data)
    sun.rotation_euler = (math.radians(-12), math.radians(-9), 0)  # slightly off vertical; shadows fall south-east
    sun[kit.TAG] = True
    coll.objects.link(sun)

    scene = bpy.context.scene
    scene.camera = cam
    if scene.world is None:
        scene.world = bpy.data.worlds.new("map_world")
    world = scene.world
    if bpy.app.version < (5, 0, 0):
        world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.32, 0.33, 0.36, 1)
        bg.inputs["Strength"].default_value = 0.9
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_denoising = True
    scene.render.resolution_x = L["cols"] * px
    scene.render.resolution_y = L["rows"] * px
    scene.render.resolution_percentage = 100
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    scene.render.filepath = out_png
    scene.render.image_settings.file_format = "PNG"
    bpy.ops.render.render(write_still=True)


def grid_overlay(src, dst, px):
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        print("Pillow not installed; skipping the gridded copy")
        return False
    im = Image.open(src).convert("RGBA")
    ov = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    for x in range(0, im.width + 1, px):
        d.line([(x, 0), (x, im.height)], fill=(0, 0, 0, 70), width=2)
    for y in range(0, im.height + 1, px):
        d.line([(0, y), (im.width, y)], fill=(0, 0, 0, 70), width=2)
    Image.alpha_composite(im, ov).convert("RGB").save(dst)
    return True


def main(json_path, out, px=140, samples=64, save=False):
    with open(json_path, encoding="utf-8") as f:
        J = json.load(f)
    L = import_opd(J)
    print("\n".join(L["log"]))
    root = build_scene(L)
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    png = os.path.abspath(out + ".png")
    data = map_data(L, J, png, px)
    with open(out + ".json", "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)
    render(L, root, png, px, samples)
    grid_overlay(png, os.path.abspath(out + "_grid.png"), px)
    if save:
        bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(out + ".blend"))
    print(f"Battle map: {png} ({L['cols']} x {L['rows']} squares, {L['cols'] * px} x {L['rows'] * px} px)")


if __name__ == "__main__":
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    path = args[0] if args else JSON_PATH
    opt = lambda k, d: args[args.index(k) + 1] if k in args else d
    main(path, opt("--out", os.path.join(HERE, "maps", "battlemap")),
         int(opt("--px", 140)), int(opt("--samples", 64)), "--save" in args)
