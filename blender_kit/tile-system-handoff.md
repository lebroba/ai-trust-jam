# Tile system handoff: modular dungeon kit

Source session: the "Modular interior kit" conversation (Claude Code, 2026-12-07).
Everything below was decided in that conversation or exists in its files. Anything that wasn't is marked **NOT DECIDED**.

**Read first:**
- **Three documents were never read here.** `docs/dungeon_sockets.py`, `docs/matrix-dungeon-crawl-design.md` and `docs/dungeon_wfc_blueprint.md` are not in this repository, and the session never saw them.
- **Several concepts never came up.** NODES, MATRIX, Q30, Q42, Q45, WFC, Rust, seeds, "samples per edge" and "ports" were never discussed. Where a section asks about them, the answer is NOT DECIDED or "not discussed".
- **The tile system was designed as a checked kit, not a generator.** Layouts are composed by someone else: a hand-built layout, or an import from watabou's One Page Dungeon. They are then checked by six rules.
- **No generation algorithm was chosen.** Nothing here specifies WFC behaviour beyond the connector rule.

**Who decided what:** "Decided by the user" means the user asked for it or said yes to it. "Proposed, not confirmed" means it appears on the proposal page as a starting point or recommendation that the user never confirmed.

---

## 1. Summary

- **Grid:** one tile cell = one **5 ft** D&D square (decided by the user: "if everything is in meters it doesn't lineup with the D&D 5 foot grid"). This replaced 2 m cells, which had replaced 4 m cells.
- **Connectors:** every outside cell edge of a piece carries exactly one connector: `open`, `wall`, `door` or `exit`. Touching edges must match. `wall` and `exit` may face empty space; `open` and `door` may not.
- **Rotation:** pieces are authored once at rotation 0 and placed with `rot` 0–3, each step a clockwise quarter-turn. Mirroring was never discussed.
- **Catalogue:** 14 architectural pieces (13 one-cell, one 3 × 2), plus door assemblies, pillars and props. Door assemblies, pillars and props are separate from the architecture.
- **Door passages:** a door square between two rooms is a one-cell passage, `door_neck`. Its single socket takes one of seven assembly kinds: `door`, `locked`, `secret`, `arch`, `portcullis`, `bars`, `steps`.
- **Pillars** stand on grid points (where four cells meet), never on a cell.
- **Six checks define a valid layout:** Joins, Gaps, Overlaps, Clearance, Route, Placement. The route check follows key/lock chains and lever/portcullis pairs, and accepts rooms sealed on purpose.
- **One Page Dungeon import:** exports (watabou, version 1.2.7) are imported. Each room rectangle becomes kit pieces, each door square a passage, each column a pillar.
- **Battle maps** (decided by the user: "not in a hand drawn style but as a textured image") are made by assembling the whole layout in Blender and rendering it once, top-down and orthographic, at 140 px per square, with walls cut at 5 ft.
- **Target** (decided by the user): the maps are for the user's own proprietary VTT / AI DM project.

## 2. Geometry

| Item | Value | Source |
|---|---|---|
| Tile size in squares | 1 × 1 for 13 pieces; `apse_3x2` is 3 × 2 | `build_kit.py` `PIECES` |
| Square size | 5 ft (`CELL = 5.0`) | `build_kit.py` |
| Samples per edge | **One connector per cell edge.** Width, offset or multiple samples along an edge were never discussed: **NOT DECIDED.** A 3-wide edge of a multi-cell piece is 3 connectors, one per cell. | `PIECES`, manifest `"edges"` |
| Wall height | 10 ft (`WALL_H = 10.0`) | `build_kit.py` |
| Wall thickness | 0.5 ft (6 in), built **inside** the cell, so cell edges stay clean | `build_kit.py` |
| Floor thickness | 0.25 ft, below z = 0 | `build_kit.py` |

**Plan (layout) coordinates**
- `cell: [x, y]` with x increasing east and **y increasing south** (plan y runs down).
- Directions are indexed `0 N, 1 E, 2 S, 3 W`, with `DX=[0,1,0,-1], DY=[-1,0,1,0]`.

**3D (Blender) coordinates**
- North is +Y, east is +X, up is +Z. Plan cell (x, y) has its centre at Blender (x·5 ft, −y·5 ft).
- Each piece's origin is the **centre of its first cell at floor level** (`"origin": "first-cell-centre-floor"`). Multi-cell pieces extend east (+X) and south (−Y) from there.
- Units: sizes are set in feet. Meshes are written at true size with 1 Blender unit = 1 m (`FT = 0.3048`, so 5 ft = 1.524). The scene displays imperial feet. This replaced metres-only.

**Rotation**
- `rot` r ∈ {0, 1, 2, 3}. Each step is a clockwise 90° turn in plan view, about the piece's first cell.
- In Blender: `rotation_euler.z = -r * pi/2`.
- Side lookup for a placed cell: `side(c, D) = sides[(D - r + 4) % 4]`. For multi-cell pieces, the per-cell edge function is evaluated at the local cell (u, v) with the local direction `(D - r + 4) % 4`.
- All four rotations are allowed for every piece. **Mirrors: NOT DECIDED** (never discussed; no piece is authored mirrored).

**Addressing a placed tile**
- Format: `{ "piece": "<id>", "cell": [x, y], "rot": r }`, plus `"assembly": "<kind>"` on `door_neck`.
- For multi-cell pieces on the proposal page, `cell` is the **north-west cell of the rotated footprint**. Each local cell (u, v) maps to `cell + rot(u, v, w, h, r)`:
  ```js
  const rot=(u,v,w,h,r)=>r===0?[u,v]:r===1?[h-1-v,u]:r===2?[w-1-u,h-1-v]:[v,w-1-u];
  ```
- Blender pivots multi-cell pieces on the first cell's centre (u = 0, v = 0). Both conventions turn clockwise.
- Which anchor (rotated-footprint NW corner, or first cell) the generator should use: **NOT DECIDED.**

## 3. Edge sockets

**Fields per edge.** Exactly one value: `open` (o), `wall` (w), `door` (d) or `exit` (x).
- In code the sides are a 4-character string `N E S W`, e.g. `"owow"`. In the manifest they are `"sides": { "N": "open", ... }`.
- No width, offset, elevation, port or other per-edge field exists: **NOT DECIDED.** Elevation in particular is listed as open (§12, steps and floor heights).

**Matching rule** (proposal page, Rules section, quoted):

| This edge | Faces | Result |
|---|---|---|
| `open` | `open` | Joins |
| `door` | `door` | Joins if one side has a door socket |
| `wall` | `wall` or empty | Thick wall, or outer wall |
| `exit` | empty | Leads to another level |
| `open` or `door` | empty | Gap |
| Two walls ending at an inside corner | | Gap unless a corner post fills it |
| Any other pair | | Bad join |

Manifest wording: `"touching edges must match; wall and exit may face empty space"`.

**Door sockets and ownership**
- `"door edge: at least one side has a door socket; if both, the north or west piece holds it"`.
- Pieces with a socket on a `door` edge: `room_door`. `corr_door` has a `door` edge but no socket.
- `door_neck` has a socket in its middle (`"door_at": "middle"`), and its edges are `open`.
- Known gap: the checker code enforces "at least one side has a socket" but never applies the north/west tie-break.

**Asymmetric connectors.** `exit` is the only one: it may face empty space and joins nothing. "Ports" were never discussed: **NOT DECIDED.**

**Edges that match but can't be walked**
- `wall`–`wall` matches (a thick wall) and is not walkable.
- `exit` edges are never walkable in the route search: `pass()` rejects `w` and `x`.
- Inside a `door_neck`, walking depends on the assembly kind (§4).

**`docs/dungeon_sockets.py`:** not available in this session, so it was never compared. Whether this matches or changes it: **NOT DECIDED** (unknown).

## 4. Tile interior

**Internal walls**
- Walls sit inside the cell on `wall` edges, 0.5 ft thick.
- Corridor-family pieces (`corridor`, `stair`, `alcove`) also get **corner posts** (0.5 × 0.5 ft, full height) at any cell corner where both adjacent edges are not walls. This closes the joint between corridor walls.
- `room_inner_corner` has one post at its rotation-0 **NE** corner. The rotated corner index = r, with corners indexed `0 NE, 1 SE, 2 SW, 3 NW`.

**When an inner-corner post is required.** A room cell with all four sides `open` needs a post at corner k when:
- the neighbour in direction k and the neighbour in direction k+1 are both `room` family and are different pieces, and
- the first has a `wall` on side k+1 and the second a `wall` on side k.

```js
function needPost(C,c,k){const a=k,b=(k+1)%4,nA=C.get((c.x+DX[a])+','+(c.y+DY[a])),nB=C.get((c.x+DX[b])+','+(c.y+DY[b]));return !!(nA&&nB&&fam(nA)==='room'&&fam(nB)==='room'&&nA.p!==c.p&&nB.p!==c.p&&side(nA,b)==='w'&&side(nB,a)==='w')}
```

A post where none is needed is a Placement error ("Corner post ... stands in open floor").

**Filled squares**
- **Pillars** sit on grid points, never cells.
  - Address: `[vx, vy]` is the **north-west corner of cell (vx, vy)**.
  - Rule: the four surrounding cells are room pieces, mutually walkable: `"pillar: on a grid point, open floor of one room on all four sides"`.
  - Size: 2 ft diameter shaft, round 2.4 ft capital and base.
- **Rubble: NOT DECIDED.** The page proposes props "Placed by rules (columns, rubble, furniture)"; no rule was written.
- **Floor props** (`crate`) block walking and must not stand in doorways, door passages or in front of a cubby (Clearance check).
- **Slotted props** (`console` with `slot: true`) sit in a `room_wall_recess` and block nothing.

**Per-edge `{move, sight, cover}` record:** not used. **NOT DECIDED.**
- Closest existing data: the battle-map JSON gives each door `"blocks_sight"`, and the route check's movement rules below.
- Cover was never discussed.

**Door kinds** (`door_neck` assembly `k`):

| Kind | Route check (movement) | Battle-map JSON `state` / `blocks_sight` | Blender assembly |
|---|---|---|---|
| `door` | walkable | `closed` / true | frame + two sliding leaves |
| `locked` | walkable once **all keys that open it** are reachable; chains followed iteratively | `closed` / true, `needs_key: true` | as door, plus a lock block |
| `secret` | walkable; flagged hidden | `hidden` / true | wall-material panel, hinged at its west edge |
| `arch` | walkable | `open` / false | two posts (no arch top when walls are cut) |
| `portcullis` | walkable once any lever for it is reachable; else sealed | `closed` / false, `opens_with_lever: true` | frame + gate, `moves: up` |
| `bars` | always sealed | `sealed` / false | frame + fixed gate |
| `steps` | walkable; height change reported, not modelled | `closed` / true (no special case in `map_data`) | step blocks, no frame |
| open connection (OPD type 0) | walkable | not a door | `corr_straight`, no assembly |

**Double doors.** Every `door` and `locked` assembly has two sliding leaves, so "double" is the only leaf arrangement. Single-leaf and swinging doors are **NOT DECIDED** (offered, never requested).
- Manifest: `"door_assembly": { "frame": 1, "leaves": 2, "motion": "slide", "clearance_cells": 1 }`.

**Sealed rooms.** Rooms that can be reached only by ignoring bars or an unopened portcullis are reported as "sealed off ... on purpose", not failed. An unreachable exit is always a failure.

**Light sources: NOT DECIDED.** The page's export step mentions "wall lines, doors and lights", but no light data exists.

**Features and markers that exist**
- `keys`: `{ "cell": [x, y], "opens": [[x, y], ...] }`, or `"opens": "any"` / `null` for imports, meaning the key counts for every lock.
- `levers`: same shape; they open portcullises.
- `route`: `{ "from": [x, y], "goals": [[x, y], ...], "exits": "every exit edge is a goal" }`.
- `water`: `[[x, y], ...]`, treated as floor decoration.
- `props`: `{ "prop": "crate", "cell": [x, y], "placement": "floor" | "slot" }`.
- `socket_door` and `socket_prop_slot` are Blender empties on pieces.

**Spawn points, NODES slots, trigger spots: NOT DECIDED** (never discussed).

## 5. Multi-cell pieces

- **How they're expressed:** a footprint `[w, h]` in cells, plus one connector **per outside cell edge**, listed per side.
  - Manifest: `"apse_3x2": { "family": "room", "footprint": [3, 2], "edges": { "N": ["wall", "open", "wall"], "E": ["open", "open"], "S": ["open", "open", "open"], "W": ["open", "open"] }, "decor": "half-round step" }`.
  - Python: `edges=lambda u, v, d: ("o" if u == 1 else "w") if (d == 0 and v == 0) else "o"`.
- **Internal edges** between cells of the same piece are never checked; they are part of the piece.
- **Anchor:** see §2. The page anchors on the rotated footprint's NW cell; Blender pivots on the first cell's centre.
- **Internal sockets:** none on the apse. `apse_3x2` carries a two-step half-round dais (radii 6.5 ft and 5 ft, heights 0.5 ft and 1 ft) centred on its north edge.
- **Large rooms are not multi-cell pieces.** They are tiled from one-cell `room_floor` / `room_wall` / `room_corner` / `room_door`. The importer picks, for each room cell, the first piece and rotation whose sides match the wanted `NESW` pattern.
  - Wanted side = `open` if the neighbour is the same room, or a door square on the matching axis; otherwise `wall`.
  - Search order: `room_floor, room_wall, room_corner, room_door, corr_straight, corr_corner, corr_tee, alcove`.
- **Halls:** the same tiling. One-cell-wide rooms fit corridor pieces.
- **Chamfered rooms: NOT DECIDED** (never discussed). Non-rectangular rooms exist only in the hand-built test hall, as unions of rectangles with `room_inner_corner` posts.
- **Round rooms: NOT DECIDED.** A rotunda piece was proposed, not built (§12).

## 6. Catalogue format

There are two machine-readable forms. Neither is a standalone file yet:

1. **Manifest JSON** (`"kit": "interior-blockout"`, `"version": 2`). The proposal page generates it, and its "Copy JSON" button exports it. The planned file name is `kit.json` ("Write `kit.json` and every layout"), but no such file exists yet.
2. **`PIECES` dict in `blender_kit/build_kit.py`.** This is what the 3D geometry is built from.

**Manifest header and catalogue, exactly as the page emits it** (pieces abbreviated after the first two; the full list is in §7):

```json
{
  "kit": "interior-blockout",
  "version": 2,
  "grid": { "cell_ft": 5, "wall_h_ft": 10, "wall_t_ft": 0.5, "units": "ft", "file_units": "m", "ft_to_m": 0.3048, "up": "Z", "origin": "first-cell-centre-floor" },
  "connectors": ["open", "wall", "door", "exit"],
  "rules": [
    "touching edges must match; wall and exit may face empty space",
    "door edge: at least one side has a door socket; if both, the north or west piece holds it",
    "inside corner where two room walls meet: needs a corner post",
    "recess: cell behind is empty",
    "alcove: mouth opens onto a room piece",
    "slotted prop: cell holds a recess piece",
    "pillar: on a grid point, open floor of one room on all four sides"
  ],
  "pieces": {
    "room_floor": { "family": "room", "footprint": [1, 1], "sides": { "N": "open", "E": "open", "S": "open", "W": "open" } },
    "room_wall_recess": { "family": "room", "footprint": [1, 1], "sides": { "N": "wall", "E": "open", "S": "open", "W": "open" }, "recess": { "side": "N", "width_m": 1.2, "depth_m": 0.6, "needs_empty_behind": true }, "sockets": ["prop_slot"] }
  },
  "parts": {
    "door_assembly": { "frame": 1, "leaves": 2, "motion": "slide", "clearance_cells": 1 },
    "pillar": { "diameter_m": 0.6, "placement": "grid point" }
  },
  "props": {
    "crate": { "placement": ["floor"] },
    "console": { "placement": ["floor", "slot"] }
  },
  "layout": { "size": [11, 6], "modules": [ { "piece": "room_corner", "cell": [0, 0], "rot": 0 } ], "props": [], "pillars": [], "route": { "from": [1,1], "goals": [[9,2]], "exits": "every exit edge is a goal" } }
}
```

**Known inconsistency.** The page's manifest still carries **stale metric fields** from the 2 m grid: `post_m: 0.3`, recess `width_m: 1.2` / `depth_m: 0.6`, alcove `mouth_w_m: 1.6` / `depth_m: 1.9`, pillar `diameter_m: 0.6`. Only `grid` was converted to feet. The final values are the feet values in `build_kit.py`: recess 3 ft × 1.5 ft deep (6 ft high), alcove mouth 4 ft × 4.5 ft deep, pillar 2 ft, corner post 0.5 ft. How these fields should be named in feet: **NOT DECIDED.**

**Worked example tile, complete** (`door_neck`)

Manifest entry:
```json
"door_neck": { "family": "corridor", "footprint": [1, 1], "sides": { "N": "open", "E": "wall", "S": "open", "W": "wall" }, "sockets": ["door_assembly"], "door_at": "middle", "assemblies": ["door", "locked", "secret", "arch", "portcullis", "bars", "steps"] }
```
`build_kit.py` entry:
```python
"door_neck": dict(fam="corridor", sides="owow", neck=True),
```
A placement in a layout:
```json
{ "piece": "door_neck", "cell": [3, 5], "rot": 0, "assembly": "locked" }
```
- The page's internal form is `{m:'door_neck', x, y, r, k:'locked'}`.
- In Blender the mesh gets 4 ft clear between walls, corner posts at all four corners, and an empty `door_neck.socket_door` at the cell centre, oriented so the door spans local X.
- Custom properties: `kit_piece`, `family`, `footprint_squares: [1, 1]`, `square_ft: 5`, `sides_NESW: "owow"`.

**ID scheme.** `family_variant` in snake_case (`room_wall`, `corr_tee`). Multi-cell pieces append their size (`apse_3x2`). Door assemblies are named by kind (`door.locked`). A formal scheme: **NOT DECIDED.**

**Tags.** Only `family` (`room`, `corridor`, `alcove`, `stair`) exists. It drives the placement rules:
- alcoves must open onto a `room`;
- inner-corner posts are checked only between `room` cells;
- pillars need `room` cells.

**Theme, NODES role, MATRIX weights: NOT DECIDED.**

**Frequency weights: NOT DECIDED.** The page proposes, but nobody confirmed, "Two to four variants of each floor and wall tile, chosen and rotated at random" for render variety.

**Rotations:** **generated, not authored.** Each piece is authored once at rot 0, and placements carry `rot`.

## 7. The catalogue

There are 14 architectural pieces. Provenance for all of them: **generated in this session** (procedural blockout written by Claude for the owner's project, in `build_kit.py`). No third-party meshes or textures are used.

| ID | Size | Family | Sides N·E·S·W (rot 0) | Description (page "Job" column) |
|---|---|---|---|---|
| `room_floor` | 1×1 | room | open·open·open·open | Open room floor |
| `room_wall` | 1×1 | room | wall·open·open·open | Room edge |
| `room_corner` | 1×1 | room | wall·open·open·wall | Outer room corner |
| `room_inner_corner` | 1×1 | room | open·open·open·open | Floor with a corner post where two walls meet at an inside corner |
| `room_door` | 1×1 | room | door·open·open·open | Room edge with doorway and door socket |
| `room_wall_recess` | 1×1 | room | wall·open·open·open | Room edge with a cubby; needs an empty cell behind |
| `corr_straight` | 1×1 | corridor | open·wall·open·wall | Straight corridor, or an open archway between rooms |
| `corr_corner` | 1×1 | corridor | open·open·wall·wall | Corridor bend |
| `corr_tee` | 1×1 | corridor | wall·open·open·open | Corridor T‑junction |
| `corr_door` | 1×1 | corridor | door·wall·open·wall | Corridor end meeting a room door |
| `door_neck` | 1×1 | corridor | open·wall·open·wall | One‑cell passage whose socket holds a door, locked door, secret door, archway, portcullis or bars |
| `alcove` | 1×1 | alcove | open·wall·wall·wall | Walk‑in nook; must open onto a room |
| `stair` | 1×1 | stair | exit·wall·open·wall | Stair to another level; its far edge is an exit |
| `apse_3x2` | 3×2 | room | N wall/open/wall · E open/open · S open/open/open · W open/open | Half‑round apse; its back wall opens to a stair at the centre |

**Non-architectural parts** (also generated in this session):
- Door assemblies `door`, `locked`, `secret`, `arch`, `portcullis`, `bars`, `steps`.
- `pillar`.
- Props `crate` (2 × 2 × 2 ft, floor) and `console` (2.5 × 1.2 ft, floor or slot).

**Sizes (final, feet)**
- Doorway 4 × 7 ft, 3.5 ft clear inside the frame. This replaced 1.6 × 2.4 m.
- Corridor clear width 4 ft (replaced 1.6 m).
- Cubby 3 ft wide × 1.5 ft deep × 6 ft high, reaching into the cell behind. This replaced 1.2 × 0.6 m, which had replaced 0.8 m deep.
- Alcove 4 ft mouth × 4.5 ft deep. This replaced 1.6 × 1.9 m, which had replaced a 2 m deep half-cell on 4 m cells.
- Pillar 2 ft (replaced 0.6 m).
- Stair: six 7 in steps, 3.5 ft down toward the exit (replaced a 1.4 m drop).
- Apse 15 × 10 ft (replaced 6 × 4 m).

**Where the catalogue lives:** `blender_kit/build_kit.py` (`PIECES`, `DOOR_KINDS`, `pillar`, `crate`, `console`) and the proposal page's `P` object (`kit/index.html`, see §13).

**Third-party data**
- `blender_kit/maps/basilica_of_the_void.source.json` is a layout **generated by watabou's One Page Dungeon** and exported by the user.
- Terms, per the user's findings file citing watabou's FAQ and comments: "generated maps may be copied, modified and used in commercial projects. Attribution is appreciated but not required. He also says he strongly disapproves of people selling the generated maps themselves. These terms come from his FAQ and comments. They are not a formal licence."
- The page credits watabou.

**Design principles.** These were taken (ideas only; nothing copied) from the Epic Developer Community tutorial "Building modular science fiction interiors". Its dimensions were explicitly not used.

**Known gaps**
- No rotunda (round room).
- No single-leaf or swinging door.
- No floor-height or steps geometry change.
- No chamfered or diagonal pieces.
- No variants per piece.
- Blockout only: no art pass, no glTF exports.
- The `corr_door` socket question (§3).

## 8. Generation rules decided

- **Adjacency.** Pieces may touch when their touching edges carry the same connector (§3), plus the placement rules (§4, §10).
  - Pre-compiling these into a WFC adjacency table: **NOT DECIDED** (WFC never discussed).
  - The page's own design note: "That one rule covers corners, junctions and doors, so you don't need a separate table of allowed combinations."
- **Outer boundary / empty cells.**
  - Empty cells are allowed and are solid rock.
  - `wall` and `exit` may face empty; `open` and `door` facing empty is a Gap.
  - In the battle map, every cell with no piece inside the layout plus a 1-square margin (`MARGIN = 1`) is filled with a rock block.
- **Pinning.**
  - Route start (`from`): the entrance stair (OPD door type 3). Without one, the first room's centre, with a log line "No entrance stairs; the route starts in the first room".
  - Goals: each room's centre cell (`floor(x + w/2), floor(y + h/2)`) and every cell with an `exit` edge. Exits must be reachable.
  - NODES pinning: **NOT DECIDED.**
- **Route order.**
  1. Breadth-first search from `from`.
  2. Repeat until nothing changes: open each lock whose required keys are all reached, and each portcullis with a reached lever.
  3. Report the remaining locks, unreachable goals and sealed rooms.
- **Region size: NOT DECIDED.** The page importer rejects exports wider than 60 squares ("too big to draw here"). That is a page display limit, not a generator rule.
- **Contradiction handling, retry budget, RNG consumption order: NOT DECIDED** (never discussed).
- **Stairs between levels.**
  - `stair` has an `exit` edge that "leads to another level".
  - Linking levels, holes, and floor heights within a level are **NOT DECIDED.**
  - OPD type 9 steps import as walkable passages with "height change not modelled".

**OPD import mapping** (decided; implemented in `build_map.py` `import_opd` and the page's `opd()`):
- Rooms are the `rects` that are **not** a 1 × 1 rect at a door position. Walls are one square thick, and rooms sit one square apart.
- Each door square with floor on both sides becomes:
  - type 0: `corr_straight`, `rot = dir % 2`;
  - any other type: `door_neck`, `rot = dir % 2`, `assembly = KIND[type]`.
- With floor on one side only:
  - types 3 and 8 become `stair`, `rot = (rd + 2) % 4`, where rd is the direction from the door square to the room;
  - other types: a `door_neck` and the log line "has a room on one side only".
- `KIND={1:'door',2:'arch',4:'portcullis',5:'locked',6:'secret',7:'bars',9:'steps'}`. 3 = entrance stairs (route start), 8 = exit stairs (goal).
- `columns` become pillars (grid points, same coordinates).
- `water` squares inside rooms are kept. Squares outside rooms are dropped and logged.
- `notes` matching `/\bkeys?\b/i` become keys and `/\blevers?\b/i` become levers, with `opens: null`, meaning any lock. With more than one lock in an export, this logs a warning.
- The importer checks `version` starts with `1.`; otherwise it logs "untested".
- The planned Python importer would also rename the notes' `ref` field (clashes with a C# keyword in Unity). This rename is **not implemented**.

## 9. Drawing

**Decided by the user:** battle maps are **textured renders of 3D tiles, not hand-drawn/ink style**: "create the tiles in blender, render them topdown orthographic, and then use those images to create the battle maps not in a hand drawn style but as a textured image".

**Implemented in `build_map.py`** (built and rendered for the Basilica)
- The whole layout is assembled from kit pieces and rendered **once**, not as per-tile images.
  - Proposed and implemented, not separately confirmed; the user then asked for exactly this build.
- Walls are cut at **5 ft** (`CUT_H = 5.0`; replaced "about 1.5 m"). Lintels and arch tops are omitted (`LINTELS = False`). Door leaves are 0.35 ft thick so they read from above.
- **Rock fill** (`kit_rock`, dark procedural stone) fills every empty cell, from z −4 ft to 5 ft.
- **Floors** are world-space procedural flagstones, 2.5 ft slabs (four per square), so texture runs across pieces. Wall tops, trim, wood and water are also procedural.
- Camera: orthographic, straight down, framed to `cols × rows` squares.
- **140 px per square** (Basilica: 27 × 25 squares including margin = 3780 × 3500 px).
- Lighting: sun slightly off vertical (shadows fall south-east) plus world light.
- Rendered in Cycles: 64 samples, denoised, AgX "Medium High Contrast".
- Two images: `<out>.png` with **no grid**, and `<out>_grid.png` with a 5 ft grid overlay.

**Proposed on the page, not implemented and not confirmed**
- Separate layers for floors and walls, each door kind open and closed, props, and water.
- Two to four variants per floor and wall tile.
- 300 px per square for print.
- Eevee for drafts.
- A Universal VTT (`.dd2vtt`) export. Since the target is the user's own VTT, the output format is **NOT DECIDED**.

**What the renderer needs from tile data**
- Per placement: `piece`, `cell`, `rot`, and `assembly` for `door_neck`.
- Pillars as grid points and water squares.
- Layout `cols × rows`.
- Per piece, its 4-letter sides string, used to derive wall segments for the VTT data.

**VTT data written next to the image** (`format: "kit-battlemap/1"`; produced in this session, format not confirmed by the user):
```json
"format": "kit-battlemap/1",
"square_ft": 5,
"px_per_square": 140,
"size_squares": [27, 25],
"size_px": [3780, 3500],
"coordinates": "grid squares from the image's top-left corner; x east, y south",
"source_offset": {"note": "image square = export square + offset", "offset": [13, 10]},
"walls": [[[7, 2], [9, 2]], [[10, 2], [12, 2]], ...],
"doors": [{"kind": "locked", "square": [9, 6], "line": [[9, 6.5], [10, 6.5]], "state": "closed", "blocks_sight": true, "needs_key": true, "opens_with_lever": false}, ...],
"stairs": [{"kind": "entrance", "square": [13, 10], "edge": [[13, 10], [14, 10]]}, {"kind": "exit", "square": [9, 1], "edge": [[9, 1], [10, 1]]}],
"pillars": [{"point": [13, 12], "diameter_ft": 2}, ...],
"water": [[x, y], ...],
"notes": [{"ref": "5", "text": "A stuffed elf with a key in their hands.", "at": [24.5, 22]}, ...],
"import_log": [...]
```
- Walls are every `wall` cell edge, merged into straight runs (120 for the Basilica, from 248 unit edges).
- Door lines run across the middle of the `door_neck` square.
- The file also carries `title` and `story`.

**The proposal page's 2D plan drawing** is a schematic only: room walls inset 0.05 cell, corridor walls 0.1 cell, doors as frame posts plus two leaf strokes. It is not the map style.

## 10. Tests

**Connector pairs**
| Edge A | Edge B | Result |
|---|---|---|
| `open` | `open` | match |
| `wall` | `wall` | match: thick wall, not walkable |
| `wall` | empty | allowed: outer wall |
| `exit` | empty | allowed: leads to another level |
| `door` | `door`, one side `room_door` | match |
| `door` | `door`, neither side has a socket (e.g. `corr_door`–`corr_door`) | Joins error: "has no door socket on either side" |
| `open` / `door` | empty | Gaps error |
| `open` | `wall` (any mismatch) | Joins error |
| `exit` | any other connector | Joins error (mismatch) |
| `exit` | `exit` | no error raised by the checker (edges are equal); never walkable. Not otherwise decided |

**The six checks** (page names and descriptions, quoted)
- Joins: "Touching edges match; every doorway has a door socket"
- Gaps: "No open edge or door faces empty space; inside corners have posts"
- Overlaps: "At most one piece per cell"
- Clearance: "Doorways, door passages and cubby fronts are free of floor props"
- Route: "Every exit is reachable; every room is reachable or deliberately sealed; every lock and portcullis can be opened in some order"
- Placement: "Cubbies have space behind, alcoves open onto rooms, slots hold cubbies, pillars stand clear of walls"

**22 fixture layouts**
- Each broken layout is a valid one with one change. It must fail exactly the listed checks, no more and no fewer.
- All 22 pass as expected (verified in a headless browser via `window._fx`).
- Cell letters are column letters A, B, … with 1-based rows. Basilica coordinates are the export's own.

| Layout | Change | Must fail |
|---|---|---|
| Two‑room: Valid | Two rooms, a corridor with a T‑junction and a bend, three doors, a cubby with a console in its slot, and a walk‑in alcove. | Nothing |
| Two‑room: Missing piece | Corridor piece G2 removed. | Gaps |
| Two‑room: Overlap | A room floor also placed on F3. | Overlaps |
| Two‑room: Wrong rotation | Corridor E2 rotated to run north–south. | Joins, Gaps, Route |
| Two‑room: Door into wall | Room piece I4 swapped from doorway to plain wall. | Joins |
| Two‑room: Door blocked | A crate placed on I2, just inside a door. | Clearance |
| Two‑room: Route cut | A crate placed in corridor E2. | Route |
| Two‑room: Alcove behind cubby | An alcove placed on H3, in the space the cubby needs, facing its back. | Joins, Placement |
| Two‑room: Cubby blocked | A crate placed on the floor in front of the cubby at I3. | Clearance |
| Two‑room: Slot with no cubby | A console placed in a slot on J1, a plain wall. | Placement |
| Basilica: As exported | The full export: 15 rooms, 19 door squares of six types, 22 columns, water, two keys and a locked door. | Nothing |
| Basilica: Missing passage | The open passage at (2, 3), between the nave and the east hall, removed. | Gaps |
| Basilica: Key behind a lock | The archway at (-11, 9), into the room with key 4, changed to a locked door. | Route |
| Basilica: Portcullis seals the exit | The door at (-5, 1), the only way to room 3, the final room and the exit, changed to a portcullis with no lever anywhere. | Route |
| Basilica: Portcullis with a lever | The same portcullis at (-5, 1), plus a lever in hall 1 that opens it. | Nothing |
| Basilica: Room 6 barred | The secret door at (11, -3) changed to bars. Room 6 is sealed off on purpose: reported, but not a failure. | Nothing |
| Test hall: Valid | A pillared hall with an inner‑cornered nave, a 3 × 2 apse, two stairs, and a chain of two locks: room 3 holds the key to room 2, and room 2 holds the key to the apse room. | Nothing |
| Test hall: Missing inner corner | The corner post at G15, where the nave widens, swapped for plain floor. | Gaps |
| Test hall: Pillar on a wall | Hall 1's first pillar moved one point west, onto the hall's outer wall. | Placement |
| Test hall: Apse turned around | The 3 × 2 apse rotated 180°, so its back wall faces the room. | Joins, Gaps |
| Test hall: Key behind its own lock | The two keys swapped: the key to room 2 now lies inside room 2. | Route |
| Test hall: Door passage blocked | A crate dropped in the door passage between hall 1 and room 2. | Clearance, Route |

- Example expected message (Key behind its own lock): "Locked door at C15 never opens: its key at C18 is only reachable through a locked door."
- Note from the page: "In the missing‑piece layout, the corridor still joins both rooms through its south branch, so the route check passes. That is why gaps need their own check."

**Geometry test** (`build_kit.py` `check_piece`). Rays are cast against each piece's mesh, per outside edge:
- `wall`: a hit at 5 ft high at offsets −1.75, 0, +1.75 ft.
- `open` / `exit`: no hit at offsets −1.25, 0, +1.25 ft.
- `door`: no hit at 4 ft at the centre, and (room doors, lintels on) a hit at 8.5 ft.
- The mesh must stay inside its footprint, except the recess.
- Current result: "Modular kit check: 14 of 14 pieces match their connectors."

**Import test (Basilica).** Expected: "Imported 15 rooms, 19 door squares, 22 columns, 5 water squares; 269 kit pieces placed." and "Water square (13, 0) lies outside every room; dropped". All six checks pass.

**Known edge cases**
- Doors that open off a room's **corner cell** need no special piece, because the door owns its square. Five occur in the Basilica, e.g. (2, 6). This corrects an earlier claim that a corner-with-doorway piece was missing.
- Imports never need inner corners: every OPD room is one rectangle.
- Water may lie outside rooms. It is dropped, not failed.
- With several locks and note-derived keys, "each lock is assumed to need every key; this can report false problems".
- The page's door-type table says "1 plain door … 10" for the Basilica. The export has **9** type-1 doors, so the page count is wrong; the import itself is correct.

**How to verify a generated map:** run the six checks. Valid means no Joins, Gaps, Overlaps, Clearance, Route or Placement errors; sealed-room notes are allowed.
- The checker exists only as JavaScript inside the proposal page.
- The Python port ("a test run confirms every valid layout passes and every broken one fails exactly as expected") is planned but **not written**.

## 11. Changes to the design docs

- `docs/matrix-dungeon-crawl-design.md` (Q30, Q42, Q45) and `docs/dungeon_wfc_blueprint.md` were **not available in this session** and were never discussed.
- No decision here was made against them, so no old rule can be quoted.
- Which of the decisions in §1–§10 change those documents: **NOT DECIDED.** The next session must compare them.

## 12. Still open

| Question | What depends on it |
|---|---|
| Socket fields beyond the one connector (width, offset, elevation, ports, samples per edge) | WFC adjacency compilation; steps and stairs; matching against `docs/dungeon_sockets.py` |
| Mirrors allowed? | Tile count, adjacency table size |
| Multi-cell anchor: rotated-footprint NW cell (page) or first cell (Blender) | Layout format, placement code |
| WFC specifics: region size, contradiction handling, retry budget, RNG order, pinning, NODES and MATRIX tags, frequency weights | The whole generator plan |
| Which key opens which lock in imports (page recommends recording it in our format; imports assume any key) | False Route failures on multi-lock exports |
| Battle-map / VTT export format (target = user's own VTT; `kit-battlemap/1` is provisional; `.dd2vtt` not chosen) | VTT import, door state, lighting |
| Door and prop layers (open and closed doors, props, water) | Doors changing state at the table |
| Does water slow or block movement? (page recommends decoration for now) | Route check costs, VTT movement |
| Steps between floor levels (type 9) and floor heights | Elevation fields, stair geometry, route |
| Linking stairs and exits between levels | Multi-level generation |
| Round rooms (rotunda piece proposed) | Importing OPD round rooms (they import as square) |
| Single-leaf and swinging doors (swinging needs a sweep clearance check) | Door assemblies, Clearance check |
| Arch appearance from above (currently two posts) | Players telling arches from open doorways |
| Light sources | VTT lighting data |
| Props and rubble placement rules | Rendered maps, Clearance |
| Tile variants and art pass (blockout only so far) | Map look, repetition |
| Target game engine | Export axes and scale only; the manifest is unchanged |
| Where the kit lives (page recommended a new private repo; the files are now in `ai-trust-jam/blender_kit/`, and the user plans to copy them to dungeon-matrix-game) | Paths in this list |
| Feet field names in the manifest (stale `_m` fields) | `kit.json` schema |
| Link to the dungeon generator (page recommends generators emit this manifest's layout format and run the checker) | Whether the WFC output uses `layout.modules` |
| Python port of importer and checker | Automated tests |
| Door ownership tie-break ("north or west piece holds it") not enforced in code | Double-socket doorways |

## 13. Files

All files are on branch `ccr-1046904f-prpfa0` of `lebroba/ai-trust-jam`, under `blender_kit/`, except where noted.

| Path | What it is |
|---|---|
| `blender_kit/build_kit.py` | Kit definition (`PIECES`, sizes in feet, door kinds, materials) and Blender blockout builder with the per-piece ray-cast connector check |
| `blender_kit/build_map.py` | OPD importer (Python port of `opd()`), Blender battle-map assembly, render, grid overlay and `kit-battlemap/1` JSON writer |
| `blender_kit/kit_blockout.blend` | The 14 pieces, 7 door assemblies, pillar and props built by `build_kit.py` |
| `blender_kit/kit_blockout.blend1` | Blender's automatic backup of the above (not needed) |
| `blender_kit/preview.png` | Angled preview render of the kit (from the 5 ft version; predates the round pillar base) |
| `blender_kit/maps/basilica_of_the_void.source.json` | The user's One Page Dungeon export (third-party generated, watabou terms in §7) |
| `blender_kit/maps/basilica_of_the_void.png` | Battle map, 3780 × 3500 px, no grid |
| `blender_kit/maps/basilica_of_the_void_grid.png` | Same with a 5 ft grid |
| `blender_kit/maps/basilica_of_the_void.json` | VTT data (`kit-battlemap/1`) |
| `blender_kit/maps/basilica_of_the_void.blend` | Assembled Basilica scene |
| `blender_kit/proposal/index.html` | Copy of the proposal page: pieces `P`, manifest generator, JS importer `opd()`, the six checks, the 22 fixtures. Published privately as https://claude.ai/artifact/B2tamYVCC3T69tMjPkdBMA |
| `blender_kit/tile-system-handoff.md` | This document |
| User upload (not in repo): `One_Page_Dungeon_structure_findings.md` | The user's research on OPD's structure, export format and licence terms; source of the OPD facts above |
