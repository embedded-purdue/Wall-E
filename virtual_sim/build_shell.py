"""
build_shell.py - turn floor plans in floorplans.json into empty room shells (.usda).

A shell = floor + walls (with colliders) + lights. No furniture: gen_scene.py adds that per run.

Three plan formats (see floorplans.json for examples):
  outline  list of corner points [x, y] in metres, walls along every edge, optional door gaps.
           Best for rooms and hallways of any shape (L-shapes, angled walls, corridors).
  maze     a random maze generated from a seed: size in cells, corridor width, wall thickness.
  grid     text map, '#' = wall, '.' = floor, 'S' = robot spawn (optional). Quick to sketch, but
           walls are a whole cell thick.

Size checks: "_settings" in floorplans.json sets the robot size, the narrowest allowed passage and
the narrowest allowed door. Anything tighter is reported as a WARNING (the shell is still built).

Usage (plain Python works - no GPU or Isaac Sim needed, it just writes text files):
  python3 build_shell.py                      # build every plan
  python3 build_shell.py l_room maze_small    # build only these
  python3 build_shell.py --register           # also add/update each shell in scenes.json
  python3 build_shell.py --register --reset   # same, but also overwrite hand-tuned spawn/cam
  python3 build_shell.py --preview            # also save a top-down PNG of each plan (needs matplotlib)

Output: ~/isaac-projects/scenes/shells/<name>.usda  (= /project/scenes/shells/<name>.usda in Isaac)
"""
import argparse
import json
import math
import os

HERE = os.path.dirname(os.path.abspath(__file__))          # ~/isaac-projects (or /project in Isaac)
PLANS_FILE = os.path.join(HERE, "floorplans.json")
SCENES_FILE = os.path.join(HERE, "scenes.json")
OUT_DIR = os.path.join(HERE, "scenes", "shells")
ISAAC_OUT_DIR = "/project/scenes/shells"                   # same folder, as Isaac sees it

DEFAULT_HEIGHT = 2.5        # wall height (m)
DEFAULT_THICK = 0.15        # wall thickness for outline and maze plans (m)
DEFAULT_SETTINGS = {
    "robot_size_m": [0.806, 0.806, 0.900],   # width, length, height of the robot (m)
    "margin_m": 0.03,                         # added to every dimension for build/measurement error
    "comfort_factor": 2.0,                    # hallways = this x the robot's fit width
}


def derived_sizes(settings):
    """fit = robot + margin (the absolute squeeze); passage = comfortable hallway width."""
    w, l, h = settings["robot_size_m"]
    fit = round(max(w, l) + settings["margin_m"], 3)
    return {
        "fit_width": fit,                                         # doors / tight spots: never narrower
        "min_passage": round(settings["comfort_factor"] * fit, 3),  # hallways, maze corridors
        "fit_height": round(h + settings["margin_m"], 3),
    }
FLOOR_COLOR = (0.55, 0.55, 0.52)
WALL_COLOR = (0.85, 0.85, 0.82)


# ---------------------------------------------------------------------------
# Geometry: every wall becomes a box = (center_x, center_y, length, thickness, angle_rad)
# ---------------------------------------------------------------------------

def grid_walls(plan):
    """Merge '#' cells into as few rectangles as possible (fewer prims = faster sim)."""
    rows = plan["grid"]
    cell = plan.get("cell", 0.5)
    n_rows = len(rows)
    width = max(len(r) for r in rows)
    rows = [r.ljust(width, ".") for r in rows]

    # 1) horizontal runs of '#' in each row
    rects = []                       # (col0, col1, row0, row1), inclusive
    open_runs = {}                   # (col0, col1) -> row0 of a run still growing downward
    for r in range(n_rows + 1):
        runs = set()
        if r < n_rows:
            c = 0
            while c < width:
                if rows[r][c] == "#":
                    c0 = c
                    while c < width and rows[r][c] == "#":
                        c += 1
                    runs.add((c0, c - 1))
                else:
                    c += 1
        # 2) a run identical to the one above extends it; otherwise close the old one
        for key in list(open_runs):
            if key not in runs:
                rects.append((key[0], key[1], open_runs.pop(key), r - 1))
        for key in runs:
            open_runs.setdefault(key, r)

    walls = []
    for c0, c1, r0, r1 in rects:
        x0, x1 = c0 * cell, (c1 + 1) * cell
        # row 0 is the TOP of the map -> highest y
        y1, y0 = (n_rows - r0) * cell, (n_rows - r1 - 1) * cell
        walls.append(((x0 + x1) / 2, (y0 + y1) / 2, x1 - x0, y1 - y0, 0.0))
    return walls


def grid_floor_points(plan):
    """Centres of every walkable cell, plus an explicit spawn if 'S' is in the map."""
    rows = plan["grid"]
    cell = plan.get("cell", 0.5)
    n_rows = len(rows)
    pts, spawn = [], None
    for r, line in enumerate(rows):
        for c, ch in enumerate(line):
            if ch in ".S":
                p = ((c + 0.5) * cell, (n_rows - r - 0.5) * cell)
                pts.append(p)
                if ch == "S":
                    spawn = p
    return pts, spawn


def outline_walls(plan):
    pts = plan["outline"]
    t = plan.get("thickness", DEFAULT_THICK)
    doors = {}
    for d in plan.get("doors", []):
        doors.setdefault(d["wall"], []).append((d["at"], d["at"] + d["width"]))

    walls = []
    n = len(pts)
    for i in range(n):
        (ax, ay), (bx, by) = pts[i], pts[(i + 1) % n]
        length = math.hypot(bx - ax, by - ay)
        ang = math.atan2(by - ay, bx - ax)
        ux, uy = (bx - ax) / length, (by - ay) / length

        # pieces of this edge that are solid wall (door gaps removed)
        pieces, start = [], 0.0
        for g0, g1 in sorted(doors.get(i, [])):
            if not (0 <= g0 < g1 <= length):
                raise ValueError(f"door on wall {i} ({g0}-{g1} m) doesn't fit a {length:.2f} m wall")
            pieces.append((start, g0))
            start = g1
        pieces.append((start, length))

        for s0, s1 in pieces:
            if s1 - s0 < 1e-6:
                continue
            # extend ends that sit on a corner by t/2 so corners close up
            e0 = s0 - t / 2 if s0 == 0.0 else s0
            e1 = s1 + t / 2 if s1 == length else s1
            mid = (e0 + e1) / 2
            walls.append((ax + ux * mid, ay + uy * mid, e1 - e0, t, ang))
    return walls


def maze_walls(plan):
    """Random maze (seeded depth-first search). Corridors are exactly `corridor` m wide between
    wall surfaces; walls are `thickness` m thick."""
    import random
    nx, ny = plan["size"]
    t = plan.get("thickness", DEFAULT_THICK)
    p = plan["corridor"] + t                         # distance between wall centre lines
    rng = random.Random(plan.get("seed", 0))

    # vwall[i][j]: wall on the line x = i*p in row j (i = 0..nx); hwall[i][j]: line y = j*p, column i
    vwall = [[True] * ny for _ in range(nx + 1)]
    hwall = [[True] * (ny + 1) for _ in range(nx)]
    seen = {(0, 0)}
    stack = [(0, 0)]
    while stack:
        i, j = stack[-1]
        nbrs = [(i + di, j + dj) for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1))
                if 0 <= i + di < nx and 0 <= j + dj < ny and (i + di, j + dj) not in seen]
        if not nbrs:
            stack.pop()
            continue
        a, b = rng.choice(nbrs)
        if a != i:
            vwall[max(i, a)][j] = False              # knock down the wall between the two cells
        else:
            hwall[i][max(j, b)] = False
        seen.add((a, b))
        stack.append((a, b))

    walls = []

    def runs(flags):
        k, out = 0, []
        while k < len(flags):
            if flags[k]:
                k0 = k
                while k < len(flags) and flags[k]:
                    k += 1
                out.append((k0, k - 1))
            else:
                k += 1
        return out

    for i in range(nx + 1):                          # vertical lines, merged into long walls
        for j0, j1 in runs(vwall[i]):
            y0, y1 = j0 * p - t / 2, (j1 + 1) * p + t / 2
            walls.append((i * p, (y0 + y1) / 2, y1 - y0, t, math.pi / 2))
    for j in range(ny + 1):                          # horizontal lines
        for i0, i1 in runs([hwall[i][j] for i in range(nx)]):
            x0, x1 = i0 * p - t / 2, (i1 + 1) * p + t / 2
            walls.append(((x0 + x1) / 2, j * p, x1 - x0, t, 0.0))

    centres = [((i + 0.5) * p, (j + 0.5) * p) for i in range(nx) for j in range(ny)]
    bounds = (-t / 2, -t / 2, nx * p + t / 2, ny * p + t / 2)
    return walls, centres, bounds


def narrowest_passage(floor_pts, walls, is_floor, step=0.05, cap=30.0):
    """Smallest free width found at any floor point, measured along x and along y (the smaller of
    the two at each point). A quick check, not exact for diagonal corridors."""
    def free(x, y):
        return is_floor(x, y) and all(dist_to_wall(x, y, w) > 0 for w in walls)

    def span(x, y, dx, dy):
        d = 0.0
        while d < cap and free(x + dx * (d + step), y + dy * (d + step)):
            d += step
        return d

    worst, where = cap, None
    for x, y in floor_pts:
        # start only from points clearly off the walls: points touching a wall face give
        # meaningless zero-width readings
        if not is_floor(x, y) or clearance((x, y), walls) < 0.1:
            continue
        width = min(span(x, y, 1, 0) + span(x, y, -1, 0), span(x, y, 0, 1) + span(x, y, 0, -1))
        if width < worst:
            worst, where = width, (x, y)
    return worst + step, where


def point_in_polygon(x, y, poly):
    inside = False
    n = len(poly)
    for i in range(n):
        (x1, y1), (x2, y2) = poly[i], poly[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def outline_floor_points(plan, step=0.25):
    poly = plan["outline"]
    xs, ys = [p[0] for p in poly], [p[1] for p in poly]
    pts = []
    x = min(xs) + step / 2
    while x < max(xs):
        y = min(ys) + step / 2
        while y < max(ys):
            if point_in_polygon(x, y, poly):
                pts.append((x, y))
            y += step
        x += step
    spawn = tuple(plan["spawn"][:2]) if "spawn" in plan else None
    return pts, spawn


def dist_to_wall(px, py, wall):
    """Distance from a point to a wall box's surface (0 if inside it)."""
    cx, cy, length, thick, ang = wall
    dx, dy = px - cx, py - cy
    c, s = math.cos(-ang), math.sin(-ang)
    lx, ly = dx * c - dy * s, dx * s + dy * c          # point in the wall's own frame
    ex = max(abs(lx) - length / 2, 0.0)
    ey = max(abs(ly) - thick / 2, 0.0)
    return math.hypot(ex, ey)


def clearance(p, walls):
    return min(dist_to_wall(p[0], p[1], w) for w in walls) if walls else 99.0


# ---------------------------------------------------------------------------
# USD writing (plain .usda text - no Isaac Sim needed)
# ---------------------------------------------------------------------------

def usda(name, walls, bounds, height):
    x0, y0, x1, y1 = bounds
    pad = 1.0
    fx, fy = (x0 + x1) / 2, (y0 + y1) / 2
    fw, fl = (x1 - x0) + 2 * pad, (y1 - y0) + 2 * pad

    def box(prim, cx, cy, cz, sx, sy, sz, ang_deg, color):
        # A box as a Mesh (not a Cube) so it can carry texture coordinates. UVs are in metres
        # (1 UV unit = 1 m on every face), so floor and wall materials tile at real-world size
        # no matter how long the wall is. Collision uses the box's convex hull.
        hx, hy, hz = sx / 2, sy / 2, sz / 2
        faces = [  # (4 corners counter-clockwise seen from outside, which 2 axes map to u,v)
            ([(hx, -hy, -hz), (hx, hy, -hz), (hx, hy, hz), (hx, -hy, hz)], (1, 2)),       # +x
            ([(-hx, hy, -hz), (-hx, -hy, -hz), (-hx, -hy, hz), (-hx, hy, hz)], (1, 2)),   # -x
            ([(hx, hy, -hz), (-hx, hy, -hz), (-hx, hy, hz), (hx, hy, hz)], (0, 2)),       # +y
            ([(-hx, -hy, -hz), (hx, -hy, -hz), (hx, -hy, hz), (-hx, -hy, hz)], (0, 2)),   # -y
            ([(-hx, -hy, hz), (hx, -hy, hz), (hx, hy, hz), (-hx, hy, hz)], (0, 1)),       # +z
            ([(-hx, hy, -hz), (hx, hy, -hz), (hx, -hy, -hz), (-hx, -hy, -hz)], (0, 1)),   # -z
        ]
        pts, uvs = [], []
        for corners, (a, b) in faces:
            for p in corners:
                pts.append(p)
                uvs.append((p[a] + (hx, hy, hz)[a], p[b] + (hx, hy, hz)[b]))
        pts_s = ", ".join(f"({x:.4f}, {y:.4f}, {z:.4f})" for x, y, z in pts)
        uvs_s = ", ".join(f"({u:.4f}, {v:.4f})" for u, v in uvs)
        return f'''
        def Mesh "{prim}" (
            prepend apiSchemas = ["PhysicsCollisionAPI", "PhysicsMeshCollisionAPI"]
        )
        {{
            int[] faceVertexCounts = [4, 4, 4, 4, 4, 4]
            int[] faceVertexIndices = [{", ".join(str(i) for i in range(24))}]
            point3f[] points = [{pts_s}]
            float3[] extent = [({-hx:.4f}, {-hy:.4f}, {-hz:.4f}), ({hx:.4f}, {hy:.4f}, {hz:.4f})]
            texCoord2f[] primvars:st = [{uvs_s}] (
                interpolation = "faceVarying"
            )
            color3f[] primvars:displayColor = [({color[0]}, {color[1]}, {color[2]})]
            uniform token subdivisionScheme = "none"
            uniform token physics:approximation = "convexHull"
            double3 xformOp:translate = ({cx:.4f}, {cy:.4f}, {cz:.4f})
            float xformOp:rotateZ = {ang_deg:.4f}
            uniform token[] xformOpOrder = ["xformOp:translate", "xformOp:rotateZ"]
        }}'''

    wall_prims = "".join(
        box(f"wall_{i}", cx, cy, height / 2, length, thick, height, math.degrees(ang), WALL_COLOR)
        for i, (cx, cy, length, thick, ang) in enumerate(walls)
    )
    floor = box("Floor", fx, fy, -0.05, fw, fl, 0.1, 0.0, FLOOR_COLOR)

    return f'''#usda 1.0
(
    defaultPrim = "World"
    metersPerUnit = 1
    upAxis = "Z"
    doc = "Room shell '{name}' generated by build_shell.py"
)

def Xform "World"
{{
    def Xform "Shell"
    {{{floor}

        def Xform "Walls"
        {{{wall_prims}
        }}
    }}

    def Xform "Lights"
    {{
        def DomeLight "Sky"
        {{
            float inputs:intensity = 600
        }}

        def DistantLight "Sun"
        {{
            float inputs:angle = 1
            float inputs:intensity = 2500
            float3 xformOp:rotateXYZ = (40, 0, 30)
            uniform token[] xformOpOrder = ["xformOp:rotateXYZ"]
        }}
    }}
}}
'''


# ---------------------------------------------------------------------------

def build(name, plan, sizes):
    kind = plan.get("type") or ("grid" if "grid" in plan else "outline")
    height = plan.get("wall_height", DEFAULT_HEIGHT)
    warnings = []
    if kind == "grid":
        walls = grid_walls(plan)
        floor_pts, spawn = grid_floor_points(plan)
        cell = plan.get("cell", 0.5)
        rows = plan["grid"]
        bounds = (0.0, 0.0, max(len(r) for r in rows) * cell, len(rows) * cell)

        def is_floor(x, y):
            c, r = int(x // cell), len(rows) - 1 - int(y // cell)
            return 0 <= r < len(rows) and 0 <= c < len(rows[r]) and rows[r][c] in ".S"

        # Enclosure check: a floor cell next to the map edge or a blank space is an opening
        def cell_at(r, c):
            return rows[r][c] if 0 <= r < len(rows) and 0 <= c < len(rows[r]) else " "
        leaks = [(r, c) for r, line in enumerate(rows) for c, ch in enumerate(line) if ch in ".S"
                 and any(cell_at(r + dr, c + dc) == " " for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)))]
        if leaks:
            r, c = leaks[0]
            warnings.append(f"{len(leaks)} floor cell(s) open to the outside (first at row {r}, "
                            f"column {c}): the robot can leave the room")
    elif kind == "outline":
        walls = outline_walls(plan)
        floor_pts, spawn = outline_floor_points(plan)
        xs, ys = [p[0] for p in plan["outline"]], [p[1] for p in plan["outline"]]
        bounds = (min(xs), min(ys), max(xs), max(ys))

        def is_floor(x, y):
            return point_in_polygon(x, y, plan["outline"])

        if plan.get("doors"):
            warnings.append(f"{len(plan['doors'])} door gap(s) open to the outside: "
                            f"the robot can leave the room")
        for d in plan.get("doors", []):
            if d["width"] < sizes["fit_width"] - 1e-6:
                warnings.append(f"door on wall {d['wall']} is {d['width']:.2f} m; "
                                f"the robot needs at least {sizes['fit_width']:.2f} m")
    elif kind == "maze":
        walls, floor_pts, bounds = maze_walls(plan)
        spawn = None

        def is_floor(x, y):
            return bounds[0] < x < bounds[2] and bounds[1] < y < bounds[3]
    else:
        raise ValueError(f"{name}: unknown plan type '{kind}' (use outline, maze or grid)")

    if not floor_pts:
        raise ValueError(f"{name}: plan has no floor")
    if spawn is None:                                   # most open spot = farthest from any wall
        spawn = max(floor_pts, key=lambda p: clearance(p, walls))
    clear = clearance(spawn, walls)

    # Size check: narrowest free width anywhere on the floor
    narrow, where = narrowest_passage(floor_pts, walls, is_floor)
    if narrow < sizes["min_passage"] - 0.06:
        at = f" near ({where[0]:.1f}, {where[1]:.1f})" if where else ""
        warnings.append(f"narrowest passage is about {narrow:.2f} m{at}; "
                        f"comfortable minimum is {sizes['min_passage']:.2f} m")
    if clear < sizes["fit_width"] / 2:
        warnings.append(f"spawn has only {clear:.2f} m to the nearest wall; the robot needs "
                        f"{sizes['fit_width'] / 2:.2f} m")

    os.makedirs(OUT_DIR, exist_ok=True)
    out = os.path.join(OUT_DIR, f"{name}.usda")
    with open(out, "w") as f:
        f.write(usda(name, walls, bounds, height))

    # Layout file: what furnish.py needs to place obstacles (walls, where the floor is, spawn)
    if kind == "outline":
        floor = {"kind": "polygon", "points": plan["outline"]}
    elif kind == "grid":
        floor = {"kind": "cells", "cell": plan.get("cell", 0.5), "rows": plan["grid"]}
    else:
        floor = {"kind": "rect", "bounds": list(bounds)}
    layout = {
        "name": name,
        "walls": [[round(v, 4) for v in w] for w in walls],   # cx, cy, length, thickness, angle(rad)
        "wall_height": height,
        "floor": floor,
        "bounds": [round(v, 4) for v in bounds],
        "spawn": [round(spawn[0], 3), round(spawn[1], 3)],
        # obstacle profile for furnish.py: full (size-aware, default), small, or none
        "obstacles": plan.get("obstacles", "full"),
        # wall features (radiators, pipes, AC units...) on by default; "wall_features": false to skip
        "wall_features": plan.get("wall_features", True),
    }
    with open(os.path.join(OUT_DIR, f"{name}.layout.json"), "w") as f:
        json.dump(layout, f, indent=1)

    # Camera: no ceiling, so look down into the room from above and to one side
    x0, y0, x1, y1 = bounds
    size = max(x1 - x0, y1 - y0)
    cam = [round(spawn[0] + 0.3 * size, 2), round(spawn[1] - 0.3 * size, 2), round(max(4.0, 0.9 * size), 2)]

    entry = {
        "path": f"{ISAAC_OUT_DIR}/{name}.usda",
        "layout": f"{ISAAC_OUT_DIR}/{name}.layout.json",
        "spawn": [round(spawn[0], 2), round(spawn[1], 2), 0],
        "cam": cam,
        "floor": [round(v, 2) for v in bounds],     # x0, y0, x1, y1 - used later for furniture placement
        "split": plan.get("split", "train"),
    }
    print(f"  {name:15s} {kind:8s} {len(walls):3d} walls   narrowest {narrow:4.2f} m   "
          f"obstacles {layout['obstacles']:5s}  -> {out}")
    for w in warnings:
        print(f"    WARNING: {w}")
    return entry, walls, floor_pts, bounds, kind, plan


def preview(name, walls, floor_pts, bounds, entry):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib.patches import Rectangle
        from matplotlib.transforms import Affine2D
    except ImportError:
        print("    (matplotlib not available - skipping preview)")
        return
    fig, ax = plt.subplots(figsize=(6, 6))
    ax.scatter([p[0] for p in floor_pts], [p[1] for p in floor_pts], s=2, c="#cfd8dc")
    for cx, cy, length, thick, ang in walls:
        r = Rectangle((-length / 2, -thick / 2), length, thick, color="#37474f")
        r.set_transform(Affine2D().rotate(ang).translate(cx, cy) + ax.transData)
        ax.add_patch(r)
    sx, sy = entry["spawn"][:2]
    ax.plot(sx, sy, "o", color="#e53935", ms=8, label="spawn")
    x0, y0, x1, y1 = bounds
    ax.set_xlim(x0 - 0.5, x1 + 0.5)
    ax.set_ylim(y0 - 0.5, y1 + 0.5)
    ax.set_aspect("equal")
    ax.set_title(name)
    ax.set_xlabel("x (m)")
    ax.set_ylabel("y (m)")
    ax.legend(loc="upper right")
    out = os.path.join(OUT_DIR, f"{name}_plan.png")
    fig.savefig(out, dpi=90, bbox_inches="tight")
    plt.close(fig)
    print(f"    preview -> {out}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("names", nargs="*", help="plans to build (default: all)")
    ap.add_argument("--register", action="store_true", help="add/update the shells in scenes.json")
    ap.add_argument("--preview", action="store_true", help="save a top-down PNG of each plan")
    ap.add_argument("--reset", action="store_true",
                    help="with --register: overwrite hand-tuned spawn/cam too (use after changing a plan's shape)")
    args, _ = ap.parse_known_args()

    with open(PLANS_FILE) as f:
        plans = json.load(f)
    settings = {**DEFAULT_SETTINGS, **plans.get("_settings", {})}
    sizes = derived_sizes(settings)
    plans = {k: v for k, v in plans.items() if not k.startswith("_")}   # "_" keys are settings, not plans
    names = args.names or list(plans)
    missing = [n for n in names if n not in plans]
    if missing:
        raise SystemExit(f"Not in floorplans.json: {missing}")

    w, l, h = settings["robot_size_m"]
    print(f"Robot {w:.2f} x {l:.2f} x {h:.2f} m + {settings['margin_m']:.2f} m margin -> "
          f"fits through {sizes['fit_width']:.2f} m, comfortable passage {sizes['min_passage']:.2f} m")
    print(f"Building {len(names)} shell(s) from {PLANS_FILE}")
    entries = {}
    for n in names:
        entry, walls, floor_pts, bounds, kind, plan = build(n, plans[n], sizes)
        entries[n] = entry
        if args.preview:
            preview(n, walls, floor_pts, bounds, entry)

    if args.register:
        scenes = {}
        if os.path.exists(SCENES_FILE):
            with open(SCENES_FILE) as f:
                scenes = json.load(f)
        for n, e in entries.items():
            old = {} if args.reset else scenes.get(n, {})
            # keep spawn/cam you tuned by hand (unless --reset); refresh path/floor
            scenes[n] = {**e, **{k: old[k] for k in ("spawn", "cam", "split") if k in old}}
        with open(SCENES_FILE, "w") as f:
            json.dump(scenes, f, indent=2)
        print(f"Registered {len(entries)} shell(s) in {SCENES_FILE}")
    else:
        print("\nAdd these to scenes.json (or re-run with --register):")
        print(json.dumps(entries, indent=2))


if __name__ == "__main__":
    main()