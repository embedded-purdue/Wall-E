"""
furnish.py - place obstacles in a room shell so the room stays walkable.

Plain Python (no Isaac Sim needed). gen_scene.py imports it to furnish each run; you can also run it
directly to preview layouts as top-down images in seconds.

How a layout is built:
  1. A fill target is rolled: the share of floor covered by obstacle footprints (default 8-25%).
  2. Obstacles are placed biggest-space-first:
       table groups (table + chairs) -> wall items (storage, sofas/benches, crates)
       -> small tables and pillars -> small items (bins, backpacks, planters/vases, cones).
     Categories with real models in models.json use them (sized from the model itself, turned by
     its recorded front); crates, bins, backpacks and pillars stay placeholder shapes for now.
  3. Every obstacle has a CLEARANCE ZONE that nothing else may occupy (the robot may drive through it):
       0.9 m in front of shelves and crates, 0.9 m around table edges (chairs sit inside it), 0.5 m around pillars.
  4. After each placement a REACHABILITY CHECK runs on a 10 cm grid. Obstacles are grown by half the
     robot's width and the floor is flooded from the spawn point. The placement is undone unless:
       - no open floor is sealed off,
       - every shelf, crate and table zone can still be reached,
       - the comfortable-width walkways (robot x comfort_factor) stay connected: no open area is
         reachable only through a pinch point.
  5. Placement stops when the fill target is reached or nothing more fits legally.
  Before any furniture, WALL FEATURES (radiators, electrical boxes, speakers, AC units, pipes, half
  columns, round fixtures) are fixed to the walls so walls are uneven. Low ones are obstacles; ones
  mounted above the robot are only seen by the camera. They don't count toward the fill target.

Standalone use (front-end or node, plain python3):
  python3 furnish.py l_room                       # one layout, random seed -> preview PNG
  python3 furnish.py l_room --seed 5              # repeat a layout
  python3 furnish.py maze_large --count 12        # 12 layouts on one contact sheet
  python3 furnish.py l_room --fill 0.25           # force a fill target
  python3 furnish.py maze_small --profile full    # try another obstacle profile
Previews go to /scratch/gilbreth/$USER/isaac/output/furnish_previews/ (or /output/... inside Isaac).
"""
import argparse
import json
import math
import os
import random
from collections import deque

HERE = os.path.dirname(os.path.abspath(__file__))

# ---------------------------------------------------------------------------
# Robot and categories. Sizes are metres: w = along the object's front, d = depth, h = height.
# "models" will later hold real USD files per category; for now every object is a placeholder shape.
# ---------------------------------------------------------------------------
ROBOT = {"size": [0.806, 0.806, 0.900], "margin": 0.03, "comfort_factor": 2.0}

CATEGORIES = {
    "shelf":    {"shape": "box", "w": (0.8, 1.8),   "d": (0.35, 0.5), "h": (1.2, 2.0),
                 "rule": "wall",   "front_zone": 0.9, "color": (0.25, 0.45, 0.75)},
    "crate":    {"shape": "box", "w": (0.5, 1.2),   "d": (0.5, 1.2),  "h": (0.5, 1.2),
                 "rule": "wall_or_corner", "front_zone": 0.9, "color": (0.72, 0.58, 0.38)},
    "table":    {"shape": "box", "w": (1.0, 1.6),   "d": (0.6, 0.9),  "h": (0.75, 0.75),
                 "rule": "open", "group_zone": 0.9, "color": (0.50, 0.32, 0.20)},
    "chair":    {"shape": "box", "w": (0.45, 0.55), "d": (0.45, 0.55), "h": (0.9, 0.9),
                 "rule": "at_table", "color": (0.90, 0.55, 0.15)},
    "pillar":   {"shape": "cyl", "w": (0.25, 0.4),  "d": None,        "h": None,
                 "rule": "open_away", "ring_zone": 0.5, "color": (0.60, 0.60, 0.62)},
    "bin":      {"shape": "cyl", "w": (0.3, 0.45),  "d": None,        "h": (0.6, 0.9),
                 "rule": "corner", "color": (0.20, 0.60, 0.35)},
    "backpack": {"shape": "box", "w": (0.3, 0.3),   "d": (0.2, 0.2),  "h": (0.45, 0.45),
                 "rule": "anywhere", "dynamic": True, "color": (0.85, 0.20, 0.25)},
    "seating":  {"shape": "box", "w": (0.8, 2.2),   "d": (0.7, 1.0),  "h": (0.8, 0.8),
                 "rule": "wall", "front_zone": 0.9, "color": (0.55, 0.35, 0.65)},
    "small_table": {"shape": "box", "w": (0.5, 1.3), "d": (0.5, 0.8), "h": (0.45, 0.45),
                 "rule": "open", "ring_zone": 0.6, "color": (0.62, 0.45, 0.30)},
    "decor":    {"shape": "cyl", "w": (0.3, 0.6),   "d": None,        "h": (0.3, 0.9),
                 "rule": "corner", "color": (0.35, 0.65, 0.55)},
    "cone":     {"shape": "cyl", "w": (0.3, 0.4),   "d": None,        "h": (0.45, 0.7),
                 "rule": "anywhere", "color": (0.95, 0.45, 0.10)},
}

# ---------------------------------------------------------------------------
# Real models (models.json, made from the SimReady Furniture & Misc pack). A furnish category uses
# real models when its group has any; otherwise it stays a placeholder box/cylinder (crate, bin,
# backpack, pillar for now). Each model's "front" is the side of the model that faces out:
# chairs face their table, storage and sofas face away from the wall.
# ---------------------------------------------------------------------------
MODEL_GROUP = {"shelf": "storage", "table": "table", "chair": "chair", "seating": "seating",
               "small_table": "small_table", "decor": "decor", "cone": "cone"}
FRONT_ROT = {"+y": 0.0, "-y": math.pi, "+x": math.pi / 2, "-x": -math.pi / 2}
_MODELS = None


def load_models(path=None):
    """models.json next to this script; {} if there is none (everything stays placeholders)."""
    global _MODELS
    if _MODELS is None:
        path = path or os.path.join(HERE, "models.json")
        _MODELS = json.load(open(path))["categories"] if os.path.exists(path) else {}
    return _MODELS


def model_dims(m, extra_rot=0.0):
    """Footprint of a model in furnish's object frame (local +y = the object's front).
    Returns (w along local x, d along local y, h, rot): rot turns the model so its front is +y."""
    sx, sy, h = m["size_m"]
    rot = FRONT_ROT[m.get("front") or "+y"] + extra_rot
    turned = round(abs(math.sin(rot))) == 1          # a quarter turn swaps width and depth
    return (sy, sx, h, rot) if turned else (sx, sy, h, rot)

# Wall features: small fixtures fixed to the walls that make them uneven. They stay simple boxes and
# cylinders even when furniture gets real models. z0 = height of the underside above the floor.
# Anything whose underside is below the robot's height (+ margin) is an obstacle and goes through the
# reachability check; anything mounted higher is only seen by the camera (the robot passes under it).
#   kind box: a box flush against the wall        pipe: a thin floor-to-ceiling cylinder
#   half_column: a floor-to-ceiling cylinder half sunk into the wall
#   disc: a short cylinder pointing out of the wall (round speaker, light, vent)
WALL_FEATURES = {
    "radiator":       {"kind": "box", "w": (0.6, 1.2), "d": (0.1, 0.2), "h": (0.4, 0.7),
                       "z0": (0.08, 0.15), "weight": 2, "color": (0.92, 0.92, 0.90)},
    "electrical_box": {"kind": "box", "w": (0.2, 0.5), "d": (0.08, 0.2), "h": (0.2, 0.5),
                       "z0": (0.2, 1.3), "weight": 3, "color": (0.55, 0.57, 0.60)},
    "speaker":        {"kind": "box", "w": (0.15, 0.35), "d": (0.1, 0.2), "h": (0.2, 0.4),
                       "z0": (1.3, 2.0), "weight": 2, "color": (0.15, 0.15, 0.17)},
    "ac_unit":        {"kind": "box", "w": (0.7, 1.0), "d": (0.2, 0.3), "h": (0.25, 0.35),
                       "z0": (1.9, 2.1), "weight": 1, "color": (0.96, 0.96, 0.96)},
    "pipe":           {"kind": "pipe", "w": (0.06, 0.18), "weight": 2, "color": (0.70, 0.70, 0.72)},
    "half_column":    {"kind": "half_column", "w": (0.2, 0.45), "weight": 1,
                       "color": (0.82, 0.82, 0.80)},
    "round_fixture":  {"kind": "disc", "w": (0.15, 0.35), "d": (0.05, 0.12), "z0": (0.8, 2.0),
                       "weight": 2, "color": (0.85, 0.85, 0.80)},
}
WALL_FEATURE_DENSITY = (0.12, 0.3)   # features per metre of wall, rolled per run (max 25 per room)

# Obstacle profiles. Sizes are decided PER PLACEMENT from the space at that spot (see
# place_wall_item and the openness cap in run), so one room can get a table in its open part and
# only shallow shelves in its corridors. Profiles are just manual overrides set in floorplans.json:
#   full  - default: everything may be tried; the clearance and reachability checks decide
#   small - never tables or pillars; shallow shelves and small crates only
#   none  - leave the room empty
PROFILES = {
    "full":  {"fill": (0.08, 0.25), "tables": True, "pillars": True, "sizes": {}},
    "small": {"fill": (0.04, 0.12), "tables": False, "pillars": False,
              "sizes": {"shelf": {"w": (0.6, 1.0), "d": (0.3, 0.35), "h": (1.0, 1.6)},
                        "crate": {"w": (0.4, 0.7), "d": (0.4, 0.6), "h": (0.4, 0.8)}}},
    "none":  {"fill": (0.0, 0.0), "tables": False, "pillars": False, "sizes": {}},
}

RES = 0.1            # reachability grid cell (m)
GAP = 0.02           # air gap between objects and walls (m)


def robot_sizes(robot=ROBOT):
    w, l, h = robot["size"]
    fit = max(w, l) + robot["margin"]
    return {"fit": fit, "r_fit": fit / 2, "r_comfort": robot["comfort_factor"] * fit / 2,
            "spawn_clear": fit / 2 + 0.6, "fit_h": h + robot["margin"]}


# ---------------------------------------------------------------------------
# Geometry: a rect is (cx, cy, w, d, yaw). A circle footprint uses its bounding square for overlap
# tests and the true circle for the reachability grid.
# ---------------------------------------------------------------------------

def corners(r):
    cx, cy, w, d, a = r
    c, s = math.cos(a), math.sin(a)
    return [(cx + c * x - s * y, cy + s * x + c * y)
            for x, y in ((-w / 2, -d / 2), (w / 2, -d / 2), (w / 2, d / 2), (-w / 2, d / 2))]


def overlap(r1, r2, gap=0.0):
    """Separating-axis test for two oriented rectangles, grown by gap/2 each."""
    if gap:
        r1 = (r1[0], r1[1], r1[2] + gap, r1[3] + gap, r1[4])
        r2 = (r2[0], r2[1], r2[2] + gap, r2[3] + gap, r2[4])
    p1, p2 = corners(r1), corners(r2)
    for poly in (p1, p2):
        for i in range(4):
            x1, y1 = poly[i]
            x2, y2 = poly[(i + 1) % 4]
            nx, ny = y1 - y2, x2 - x1
            a = [nx * x + ny * y for x, y in p1]
            b = [nx * x + ny * y for x, y in p2]
            if max(a) <= min(b) or max(b) <= min(a):
                return False
    return True


def dist_rect(px, py, r):
    cx, cy, w, d, a = r
    dx, dy = px - cx, py - cy
    c, s = math.cos(-a), math.sin(-a)
    lx, ly = dx * c - dy * s, dx * s + dy * c
    return math.hypot(max(abs(lx) - w / 2, 0.0), max(abs(ly) - d / 2, 0.0))


def inside_rect(px, py, r):
    return dist_rect(px, py, r) == 0.0


def point_in_polygon(x, y, poly):
    inside = False
    n = len(poly)
    for i in range(n):
        (x1, y1), (x2, y2) = poly[i], poly[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


# ---------------------------------------------------------------------------
# Room
# ---------------------------------------------------------------------------

class Room:
    def __init__(self, layout, spawn=None, robot=ROBOT):
        self.name = layout.get("name", "room")
        self.walls = [tuple(w) for w in layout["walls"]]          # (cx, cy, length, thick, angle)
        self.wall_rects = [(cx, cy, l, t, a) for cx, cy, l, t, a in self.walls]
        self.wall_height = layout.get("wall_height", 2.5)
        self.floor = layout["floor"]
        self.bounds = layout["bounds"]
        self.spawn = tuple(spawn[:2]) if spawn else tuple(layout["spawn"])
        self.sz = robot_sizes(robot)

        x0, y0, x1, y1 = self.bounds
        self.nx = int(math.ceil((x1 - x0) / RES))
        self.ny = int(math.ceil((y1 - y0) / RES))
        self.cells = [(x0 + (i + 0.5) * RES, y0 + (j + 0.5) * RES)
                      for j in range(self.ny) for i in range(self.nx)]
        self.floor_mask = bytearray(1 if self.is_floor(x, y) else 0 for x, y in self.cells)
        self.floor_area = sum(self.floor_mask) * RES * RES
        dwall = [min((dist_rect(x, y, w) for w in self.wall_rects), default=99.0) if f else 0.0
                 for (x, y), f in zip(self.cells, self.floor_mask)]
        self.dwall = dwall
        # free = robot centre can stand here (1) for the fit radius and the comfort radius
        self.base_fit = bytearray(1 if d > self.sz["r_fit"] else 0 for d in dwall)
        self.base_comf = bytearray(1 if d > self.sz["r_comfort"] else 0 for d in dwall)

    def is_floor(self, x, y):
        f = self.floor
        if f["kind"] == "polygon":
            return point_in_polygon(x, y, f["points"])
        if f["kind"] == "rect":
            x0, y0, x1, y1 = f["bounds"]
            return x0 < x < x1 and y0 < y < y1
        cell, rows = f["cell"], f["rows"]
        c, r = int(x // cell), len(rows) - 1 - int(y // cell)
        return 0 <= r < len(rows) and 0 <= c < len(rows[r]) and rows[r][c] in ".S"

    def idx(self, x, y):
        i = int((x - self.bounds[0]) / RES)
        j = int((y - self.bounds[1]) / RES)
        if 0 <= i < self.nx and 0 <= j < self.ny:
            return j * self.nx + i
        return None

    def hits_wall(self, rect):
        return any(overlap(rect, w, GAP) for w in self.wall_rects)

    def stamp(self, mask, obj, r):
        """Block every cell whose centre is within r of the object's footprint."""
        cx, cy = obj["rect"][0], obj["rect"][1]
        reach = math.hypot(obj["rect"][2], obj["rect"][3]) / 2 + r
        i0 = max(0, int((cx - reach - self.bounds[0]) / RES))
        i1 = min(self.nx - 1, int((cx + reach - self.bounds[0]) / RES))
        j0 = max(0, int((cy - reach - self.bounds[1]) / RES))
        j1 = min(self.ny - 1, int((cy + reach - self.bounds[1]) / RES))
        for j in range(j0, j1 + 1):
            for i in range(i0, i1 + 1):
                k = j * self.nx + i
                if not mask[k]:
                    continue
                x, y = self.cells[k]
                if obj["shape"] == "cyl":
                    d = max(0.0, math.hypot(x - cx, y - cy) - obj["rect"][2] / 2)
                else:
                    d = dist_rect(x, y, obj["rect"])
                if d <= r:
                    mask[k] = 0

    def flood(self, mask):
        """Cells reachable from the spawn (or the nearest free cell to it)."""
        start = self.idx(*self.spawn)
        if start is None or not mask[start]:
            best = None
            for k, m in enumerate(mask):
                if m:
                    x, y = self.cells[k]
                    dd = (x - self.spawn[0]) ** 2 + (y - self.spawn[1]) ** 2
                    if best is None or dd < best[0]:
                        best = (dd, k)
            if best is None or best[0] > 1.0:
                return bytearray(len(mask))
            start = best[1]
        seen = bytearray(len(mask))
        seen[start] = 1
        q = deque([start])
        nx = self.nx
        while q:
            k = q.popleft()
            i = k % nx
            for n in (k - nx, k + nx, k - 1 if i > 0 else -1, k + 1 if i < nx - 1 else -1):
                if 0 <= n < len(mask) and mask[n] and not seen[n]:
                    seen[n] = 1
                    q.append(n)
        return seen


# ---------------------------------------------------------------------------
# Furnishing
# ---------------------------------------------------------------------------

class Furnisher:
    def __init__(self, room, rng, fill, profile="full", wall_features=True):
        self.room, self.rng, self.fill = room, rng, fill
        self.wall_features = wall_features
        self.models = load_models()
        self.profile = PROFILES[profile]
        self.objects = []          # placed objects
        self.zones = []            # (rect, owner_index, must_reach)
        self.fit = bytearray(room.base_fit)
        self.comf = bytearray(room.base_comf)
        self.comf_empty = sum(room.flood(room.base_comf))
        self.counts = {}
        self.rejected = 0

    # --- making objects -----------------------------------------------------
    def spec(self, cat):
        """Category spec with this room's profile size overrides applied."""
        return {**CATEGORIES[cat], **self.profile["sizes"].get(cat, {})}

    def roll(self, rng_range):
        lo, hi = rng_range
        return round(self.rng.uniform(lo, hi), 2)

    def make(self, cat, cx, cy, yaw, w=None, d=None):
        spec = self.spec(cat)
        w = w if w is not None else self.roll(spec["w"])
        if spec["shape"] == "cyl":
            d = w
            h = self.room.wall_height if spec["h"] is None else self.roll(spec["h"])
        else:
            d = d if d is not None else self.roll(spec["d"])
            h = self.roll(spec["h"])
        return {"category": cat, "shape": spec["shape"], "rect": (cx, cy, w, d, yaw), "h": h,
                "z0": 0.0, "feature": False,
                "dynamic": spec.get("dynamic", False), "color": spec["color"]}

    def models_for(self, cat):
        return self.models.get(MODEL_GROUP.get(cat, ""), [])

    def pick_model(self, cat, max_w=99.0, max_d=99.0, extra_rot=0.0):
        """A random model of this category whose footprint fits, or None."""
        fits = [m for m in self.models_for(cat)
                if model_dims(m, extra_rot)[0] <= max_w and model_dims(m, extra_rot)[1] <= max_d]
        return self.rng.choice(fits) if fits else None

    def make_model(self, cat, m, cx, cy, yaw, extra_rot=0.0):
        w, d, h, rot = model_dims(m, extra_rot)
        return {"category": cat, "shape": "box", "rect": (cx, cy, w, d, yaw), "h": h,
                "z0": 0.0, "feature": False, "dynamic": False,
                "color": CATEGORIES[cat]["color"], "model": m, "model_rot": rot}

    def blocks(self, o):
        """True if the robot cannot pass under it (underside below robot height + margin)."""
        return o["z0"] < self.room.sz["fit_h"]

    @staticmethod
    def z_overlap(a, b):
        return a["z0"] < b["z0"] + b["h"] and b["z0"] < a["z0"] + a["h"]

    def coverage(self):
        """Share of the floor covered by furniture footprints (wall features don't count)."""
        a = 0.0
        for o in self.objects:
            if o["feature"]:
                continue
            _, _, w, d, _ = o["rect"]
            a += math.pi * (w / 2) ** 2 if o["shape"] == "cyl" else w * d
        return a / self.room.floor_area

    # --- legality ---------------------------------------------------------------
    def legal(self, objs, zones):
        room = self.room
        for o in objs:
            r = o["rect"]
            blocking = self.blocks(o)
            if not room.is_floor(r[0], r[1]) or room.hits_wall(r):
                return False
            if blocking and dist_rect(room.spawn[0], room.spawn[1], r) < room.sz["spawn_clear"]:
                return False
            # objects may only share floor space if they are at different heights
            # (an AC unit above a shelf is fine, a radiator behind it is not)
            if any(overlap(r, p["rect"], GAP) and self.z_overlap(o, p) for p in self.objects):
                return False
            if blocking and any(overlap(r, z[0]) for z in self.zones):
                return False
            # every corner on the floor too (catches rects poking through a gap in the outline)
            if not all(room.is_floor(x, y) for x, y in corners(r)):
                return False
        for z, _ in zones:
            if not room.is_floor(z[0], z[1]) or room.hits_wall(z):
                return False
            if any(overlap(z, p["rect"]) for p in self.objects if self.blocks(p)):
                return False
        return True

    def reachable_ok(self, fit, comf, zones):
        room = self.room
        reach = room.flood(fit)
        free = sum(fit)
        if free - sum(reach) > 30:                       # > 0.3 m2 of open floor sealed off
            return False
        for z, must in zones:                            # every access zone still reachable
            if not must:
                continue
            cx, cy, w, d, a = z
            span = math.hypot(w, d) / 2
            ok = False
            for k, x, y in self._cells_near(cx, cy, span):
                if reach[k] and inside_rect(x, y, z):
                    ok = True
                    break
            if not ok:
                return False
        # comfortable walkways stay connected: almost all floor where the robot has comfortable
        # room must still be reachable through comfortable-width paths (no area cut off by a pinch)
        comf_free = sum(comf)
        return comf_free == 0 or sum(room.flood(comf)) >= 0.85 * comf_free

    def _cells_near(self, cx, cy, span):
        room = self.room
        i0 = max(0, int((cx - span - room.bounds[0]) / RES))
        i1 = min(room.nx - 1, int((cx + span - room.bounds[0]) / RES))
        j0 = max(0, int((cy - span - room.bounds[1]) / RES))
        j1 = min(room.ny - 1, int((cy + span - room.bounds[1]) / RES))
        for j in range(j0, j1 + 1):
            for i in range(i0, i1 + 1):
                k = j * room.nx + i
                yield (k,) + room.cells[k]

    def try_place(self, objs, zones):
        """zones: list of (rect, must_reach). Returns True and commits if everything passes."""
        if not self.legal(objs, [(z, m) for z, m in zones]):
            self.rejected += 1
            return False
        fit, comf = bytearray(self.fit), bytearray(self.comf)
        blocking = [o for o in objs if self.blocks(o)]
        for o in blocking:                       # only obstacles the robot can't pass under
            self.room.stamp(fit, o, self.room.sz["r_fit"])
            self.room.stamp(comf, o, self.room.sz["r_comfort"])
        all_zones = [(z[0], z[1]) for z in self.zones] + list(zones)
        if (blocking or zones) and not self.reachable_ok(fit, comf, all_zones):
            self.rejected += 1
            return False
        self.fit, self.comf = fit, comf
        for o in objs:
            n = self.counts.get(o["category"], 0)
            self.counts[o["category"]] = n + 1
            o["name"] = f"{o['category']}_{n}"
            self.objects.append(o)
        self.zones += [(z, m) for z, m in zones]
        return True

    # --- candidate generators -------------------------------------------------
    def wall_spot(self, w, d, corner=False):
        """Back of the object against a random wall face, front facing into the room."""
        room = self.room
        cx, cy, L, t, a = self.rng.choice(room.walls)
        if L < w + 0.1:
            return None
        ux, uy = math.cos(a), math.sin(a)
        nx, ny = -uy, ux
        side = self.rng.choice((1, -1))
        nx, ny = nx * side, ny * side
        if not room.is_floor(cx + nx * (t / 2 + 0.15), cy + ny * (t / 2 + 0.15)):
            nx, ny = -nx, -ny
            if not room.is_floor(cx + nx * (t / 2 + 0.15), cy + ny * (t / 2 + 0.15)):
                return None
        if corner:
            s = self.rng.choice((1, -1)) * (L / 2 - t - w / 2 - 2 * GAP)
        else:
            s = self.rng.uniform(-(L / 2 - w / 2 - 0.05), L / 2 - w / 2 - 0.05)
        off = t / 2 + d / 2 + 2 * GAP
        px, py = cx + ux * s + nx * off, cy + uy * s + ny * off
        yaw = math.atan2(ny, nx) - math.pi / 2          # local +y (front) points along the normal
        return px, py, yaw, (nx, ny)

    def free_depth(self, x, y, nx, ny, cap=10.0, step=0.05):
        """Free distance from a wall face point (x, y) along the normal into the room, up to the
        next wall, object or the edge of the floor."""
        room, d = self.room, 0.0
        while d < cap:
            px, py = x + nx * (d + step), y + ny * (d + step)
            if not room.is_floor(px, py):
                break
            if any(dist_rect(px, py, w) == 0.0 for w in room.wall_rects):
                break
            if any(inside_rect(px, py, o["rect"]) for o in self.objects if self.blocks(o)):
                break
            d += step
        return d

    def open_spot(self, margin=0.0, avoid_spawn=0.0):
        """A random floor point at least `margin` from walls and `avoid_spawn` from the spawn,
        not inside an existing object or clearance zone."""
        room = self.room
        x0, y0, x1, y1 = room.bounds
        for _ in range(60):
            x, y = self.rng.uniform(x0, x1), self.rng.uniform(y0, y1)
            k = room.idx(x, y)
            if k is None or not room.floor_mask[k] or room.dwall[k] <= margin:
                continue
            if math.hypot(x - room.spawn[0], y - room.spawn[1]) < avoid_spawn:
                continue
            if any(inside_rect(x, y, o["rect"]) for o in self.objects if self.blocks(o)):
                continue
            if any(inside_rect(x, y, z) for z, _ in self.zones):
                continue
            return x, y
        return None

    def room_yaw(self):
        a = self.rng.choice(self.room.walls)[4]
        return a + self.rng.choice((0.0, math.pi / 2))

    # --- placing each kind ---------------------------------------------------------
    def place_wall_item(self, cat, corner=False, tries=30):
        spec = self.spec(cat)
        use_models = bool(self.models_for(cat)) and not self.profile["sizes"].get(cat)
        for _ in range(tries):
            model = self.pick_model(cat) if use_models else None
            if use_models and not model:
                return False
            if model:
                w, d, _, _ = model_dims(model)
            else:
                w, d = self.roll(spec["w"]), self.roll(spec["d"]) if spec["d"] else None
                d = d if d is not None else w
            spot = self.wall_spot(w, d, corner=corner)
            if not spot:
                continue
            px, py, yaw, (nx, ny) = spot
            # Size to the local space: the object must leave the robot's fit width + 0.6 m free
            # in front of it. Open room -> no limit; 1.8 m corridor -> shallow shelf / small crate.
            fx, fy = px - nx * (d / 2 + 2 * GAP), py - ny * (d / 2 + 2 * GAP)   # wall face point
            max_d = self.free_depth(fx, fy, nx, ny) - (self.room.sz["fit"] + 0.6)
            if max_d < 0.25:
                continue
            if d > max_d:
                if model:                                    # swap for a model shallow enough
                    model = self.pick_model(cat, max_w=w + 0.3, max_d=max_d)
                    if not model:
                        continue
                    w, d, _, _ = model_dims(model)
                else:
                    d = round(max_d, 2)
                    if cat == "crate":
                        w = min(w, round(max(0.4, 2 * d), 2))   # keep small crates crate-shaped
                px, py = fx + nx * (d / 2 + 2 * GAP), fy + ny * (d / 2 + 2 * GAP)
            obj = (self.make_model(cat, model, px, py, yaw) if model
                   else self.make(cat, px, py, yaw, w, d))
            if cat == "crate":                               # small crates are not tall towers
                obj["h"] = min(obj["h"], round(max(0.4, 1.5 * max(w, d)), 2))
            zones = []
            fz = spec.get("front_zone")
            if fz:
                zx, zy = px + nx * (d / 2 + fz / 2), py + ny * (d / 2 + fz / 2)
                zones.append(((zx, zy, w, fz, yaw), True))
            if self.try_place([obj], zones):
                return True
        return False

    def place_table_group(self, tries=40):
        tspec, cspec = CATEGORIES["table"], CATEGORIES["chair"]
        gz = tspec["group_zone"]
        for _ in range(tries):
            # the whole group (table + chairs) must stay clear of the spawn
            spot = self.open_spot(margin=gz, avoid_spawn=self.room.sz["spawn_clear"] + 1.0)
            if not spot:
                continue
            x, y = spot
            yaw = self.room_yaw()
            tmodel = self.pick_model("table")
            if tmodel:
                sx, sy = tmodel["size_m"][:2]
                # turn the model so its long side runs along local x (chairs go on the long sides)
                table = self.make_model("table", tmodel, x, y, yaw,
                                        extra_rot=math.pi / 2 if sy > sx else 0.0)
            else:
                table = self.make("table", x, y, yaw)
            _, _, tw, td, _ = table["rect"]
            c, s = math.cos(yaw), math.sin(yaw)

            def world(lx, ly):
                return x + c * lx - s * ly, y + s * lx + c * ly

            # one chair model for the whole group, like a real dining set
            cmodel = self.pick_model("chair", max_w=0.72)
            if cmodel:
                cw, cd, _, _ = model_dims(cmodel)
            else:
                cw = cd = self.roll(cspec["w"])
            # seats: (local x, local y, chair yaw). A chair's local +y is its front, so each yaw
            # points the chair's front at the table.
            seats = []
            per_side = max(1, int(tw // max(0.6, cw + 0.08)))
            for side in (1, -1):
                for k in range(per_side):
                    lx = -tw / 2 + tw * (k + 0.5) / per_side
                    ly = side * (td / 2 + 0.05 + cd / 2)
                    seats.append((lx, ly, yaw + (math.pi if side > 0 else 0.0)))
            if tw >= 1.3:
                for side in (1, -1):
                    lx = side * (tw / 2 + 0.05 + cd / 2)
                    seats.append((lx, 0.0, yaw + (math.pi / 2 if side > 0 else -math.pi / 2)))
            self.rng.shuffle(seats)
            n = self.rng.randint(2, min(6, len(seats)))
            chairs = []
            for lx, ly, cyaw in seats[:n]:
                wx, wy = world(lx, ly)
                chairs.append(self.make_model("chair", cmodel, wx, wy, cyaw) if cmodel
                              else self.make("chair", wx, wy, cyaw, cw, cd))
            zone = (x, y, tw + 2 * gz, td + 2 * gz, yaw)
            # the group zone holds the chairs, so check it against OTHER objects only
            if self.try_place([table] + chairs, [(zone, True)]):
                return True
        return False

    def place_pillar(self, tries=30):
        spec = CATEGORIES["pillar"]
        for _ in range(tries):
            spot = self.open_spot(margin=1.0, avoid_spawn=self.room.sz["spawn_clear"] + 0.3)
            if not spot:
                continue
            w = self.roll(spec["w"])
            obj = self.make("pillar", spot[0], spot[1], 0.0, w, w)
            ring = (spot[0], spot[1], w + 2 * spec["ring_zone"], w + 2 * spec["ring_zone"], 0.0)
            if self.try_place([obj], [(ring, False)]):
                return True
        return False

    def place_open_item(self, cat, tries=30):
        """A free-standing piece in the open (small tables): random facing, ring zone around it."""
        spec = self.spec(cat)
        for _ in range(tries):
            spot = self.open_spot(margin=0.6, avoid_spawn=self.room.sz["spawn_clear"] + 0.5)
            if not spot:
                continue
            yaw = self.room_yaw()
            model = self.pick_model(cat)
            obj = (self.make_model(cat, model, spot[0], spot[1], yaw) if model
                   else self.make(cat, spot[0], spot[1], yaw))
            _, _, w, d, _ = obj["rect"]
            rz = spec.get("ring_zone", 0.0)
            ring = (spot[0], spot[1], w + 2 * rz, d + 2 * rz, yaw)
            if self.try_place([obj], [(ring, False)]):
                return True
        return False

    def place_small(self, cat, tries=30):
        spec = self.spec(cat)
        for _ in range(tries):
            model = self.pick_model(cat)
            if spec["rule"] == "corner":
                if model:
                    w, d, _, _ = model_dims(model)
                else:
                    w = d = self.roll(spec["w"])
                spot = self.wall_spot(w, d, corner=True)
                if not spot:
                    continue
                obj = (self.make_model(cat, model, spot[0], spot[1], spot[2]) if model
                       else self.make(cat, spot[0], spot[1], spot[2], w, d))
            else:
                spot = self.open_spot(margin=0.1, avoid_spawn=self.room.sz["spawn_clear"] + 0.2)
                if not spot:
                    continue
                yaw = self.rng.uniform(0, 2 * math.pi)
                obj = (self.make_model(cat, model, spot[0], spot[1], yaw) if model
                       else self.make(cat, spot[0], spot[1], yaw))
            if self.try_place([obj], []):
                return True
        return False

    def place_wall_feature(self, cat, tries=15):
        spec = WALL_FEATURES[cat]
        kind, H = spec["kind"], self.room.wall_height
        for _ in range(tries):
            w = self.roll(spec["w"])
            solid = None
            if kind == "box":
                d, h = self.roll(spec["d"]), self.roll(spec["h"])
                z0 = min(self.roll(spec["z0"]), H - 0.05 - h)
                spot = self.wall_spot(w, d)
                shape = "box"
            elif kind == "pipe":
                d, h, z0 = w, H, 0.0
                spot = self.wall_spot(w, w)
                shape = "cyl"
            elif kind == "half_column":
                d, h, z0 = w / 2, H, 0.0             # footprint = the half that sticks out
                spot = self.wall_spot(w, d)
                shape = "box"
            else:                                    # disc: axis points out of the wall
                d = self.roll(spec["d"])
                h = w                                # vertical extent = its diameter
                z0 = min(self.roll(spec["z0"]), H - 0.05 - h)
                spot = self.wall_spot(w, d)
                shape = "box"
            if not spot:
                continue
            px, py, yaw, (nx, ny) = spot
            if kind == "half_column":                # cylinder centred on the wall face
                solid = {"shape": "cyl", "position": [px - nx * d / 2, py - ny * d / 2, H / 2],
                         "size": [w, w, H], "roll_deg": 0.0}
            elif kind == "disc":
                solid = {"shape": "cyl", "position": [px, py, z0 + w / 2],
                         "size": [w, w, d], "roll_deg": 90.0}
            obj = {"category": cat, "shape": shape, "rect": (px, py, w, d, yaw), "h": h,
                   "z0": z0, "feature": True, "dynamic": False, "color": spec["color"],
                   "solid": solid}
            if self.try_place([obj], []):
                return True
        return False

    def place_wall_features(self):
        perimeter = sum(w[2] for w in self.room.walls)
        n = min(25, round(perimeter * self.rng.uniform(*WALL_FEATURE_DENSITY)))
        cats = list(WALL_FEATURES)
        weights = [WALL_FEATURES[c]["weight"] for c in cats]
        for _ in range(n):
            self.place_wall_feature(self.rng.choices(cats, weights)[0])

    # --- the whole room -------------------------------------------------------
    def run(self):
        area = self.room.floor_area
        # Cap the target by how open the room is: the share of floor more than 1 m from any wall.
        # Open rooms keep their target; mazes and corridors (openness ~0) get a few small items.
        floor = [d for d, f in zip(self.room.dwall, self.room.floor_mask) if f]
        openness = sum(1 for d in floor if d > 1.0) / max(1, len(floor))
        self.fill = target = min(self.fill, 0.06 + 0.3 * openness)
        # 0. wall features first: they are part of the room itself
        if self.wall_features:
            self.place_wall_features()
        if target <= 0:
            return self.objects
        # 1. table groups first: they need the biggest open area. One per ~25 m2.
        for _ in range(max(1, int(area // 25)) if self.profile["tables"] else 0):
            if self.coverage() >= 0.5 * target:
                break
            self.place_table_group()
        # 2. wall items: storage, seating (sofas, benches) and crates along the walls
        for _ in range(int(area // 6) + 2):
            if self.coverage() >= 0.85 * target:
                break
            r = self.rng.random()
            if r < 0.45:
                self.place_wall_item("shelf")
            elif r < 0.7 and self.profile["tables"]:     # no sofas in "small" rooms
                self.place_wall_item("seating")
            else:
                self.place_wall_item("crate", corner=self.rng.random() < 0.4)
        # 3. free-standing pieces: small tables, and sometimes pillars in bigger open rooms
        if self.profile["tables"]:
            for _ in range(self.rng.randint(0, 1 + int(area // 20))):
                if self.coverage() >= 0.95 * target:
                    break
                self.place_open_item("small_table")
        if self.profile["pillars"] and area > 20 and self.rng.random() < 0.4:
            for _ in range(self.rng.randint(1, 2)):
                self.place_pillar()
        # 4. small items until the target is met, capped so they never pile up
        caps = {"bin": min(3, 1 + int(area // 20)), "backpack": min(3, 1 + int(area // 25)),
                "decor": min(3, 1 + int(area // 20)), "cone": 1 if self.rng.random() < 0.3 else 0}
        for _ in range(12):
            if self.coverage() >= target:
                break
            options = [c for c, cap in caps.items() if self.counts.get(c, 0) < cap]
            if not options:
                break
            self.place_small(self.rng.choice(options))
        return self.objects


def furnish(layout, spawn=None, seed=None, fill=None, profile=None, wall_features=None):
    """Returns (objects, stats, room, furnisher). Each object: name, category, shape,
    size [w, d, h], position [x, y, z] (centre), yaw_deg, dynamic, color.
    profile: full / small / none; default = the room's own (set by build_shell.py)."""
    rng = random.Random(seed)
    room = Room(layout, spawn)
    profile = profile or layout.get("obstacles") or "full"
    target = fill if fill is not None else rng.uniform(*PROFILES[profile]["fill"])
    if wall_features is None:
        wall_features = layout.get("wall_features", True)
    f = Furnisher(room, rng, target, profile, wall_features)
    f.run()
    objs = []
    for o in f.objects:
        cx, cy, w, d, yaw = o["rect"]
        solid = o.get("solid")
        if solid:                                # shape to build differs from the footprint
            shape, size, pos, roll = solid["shape"], solid["size"], solid["position"], solid["roll_deg"]
        else:
            shape, size, roll = o["shape"], [w, d, o["h"]], 0.0
            pos = [cx, cy, o["z0"] + o["h"] / 2]
        rec = {"name": o["name"], "category": o["category"], "shape": shape,
               "size": [round(v, 3) for v in size],
               "position": [round(v, 3) for v in pos],
               "yaw_deg": round(math.degrees(yaw) % 360, 1), "roll_deg": roll,
               "wall_feature": o["feature"], "blocks_robot": f.blocks(o),
               "dynamic": o["dynamic"], "color": list(o["color"])}
        m = o.get("model")
        if m:
            # where to put the model file's origin so its bounding box lands on the footprint
            myaw = yaw + o["model_rot"]
            mcx, mcy = m["center_xy"]
            c, s_ = math.cos(myaw), math.sin(myaw)
            rec.update({"model": m["path"], "model_name": m["name"],
                        "model_yaw_deg": round(math.degrees(myaw) % 360, 2),
                        "model_origin": [round(cx - (c * mcx - s_ * mcy), 4),
                                         round(cy - (s_ * mcx + c * mcy), 4),
                                         round(-m["base_z"], 4)]})
        objs.append(rec)
    stats = {"fill_target": round(f.fill, 3), "fill_reached": round(f.coverage(), 3),
             "objects": len(objs), "counts": dict(f.counts),
             "wall_features": sum(1 for o in f.objects if o["feature"]), "rejected_candidates": f.rejected,
             "floor_area_m2": round(room.floor_area, 1), "profile": profile,
             "models_used": sum(1 for o in f.objects if o.get("model"))}
    return objs, stats, room, f


# ---------------------------------------------------------------------------
# Previews
# ---------------------------------------------------------------------------

def draw(ax, room, furnisher, title):
    from matplotlib.patches import Polygon, Circle
    reach = room.flood(furnisher.fit)
    xs = [room.cells[k][0] for k in range(len(reach)) if reach[k]]
    ys = [room.cells[k][1] for k in range(len(reach)) if reach[k]]
    ax.scatter(xs, ys, s=1, c="#c8e6c9", marker="s", linewidths=0)
    for z, _ in furnisher.zones:
        ax.add_patch(Polygon(corners(z), closed=True, fill=False, ls=":", lw=0.8, ec="#90a4ae"))
    for o in furnisher.objects:
        # wall features mounted above the robot are drawn faint: the robot passes under them
        alpha = 1.0 if furnisher.blocks(o) else 0.35
        ec = "#263238" if o["feature"] else None
        solid = o.get("solid")
        if solid and solid["roll_deg"] == 0.0:           # half column: circle centred on the wall face
            ax.add_patch(Circle(solid["position"][:2], solid["size"][0] / 2, fc=o["color"],
                                ec=ec, lw=0.5, alpha=alpha))
        elif o["shape"] == "cyl":
            ax.add_patch(Circle(o["rect"][:2], o["rect"][2] / 2, fc=o["color"], ec=ec, lw=0.5,
                                alpha=alpha))
        else:
            ax.add_patch(Polygon(corners(o["rect"]), closed=True, fc=o["color"], ec=ec, lw=0.5,
                                 alpha=alpha))
    for w in room.wall_rects:
        ax.add_patch(Polygon(corners(w), closed=True, color="#37474f"))
    ax.plot(*room.spawn, "o", color="#e53935", ms=6)
    x0, y0, x1, y1 = room.bounds
    ax.set_xlim(x0 - 0.3, x1 + 0.3)
    ax.set_ylim(y0 - 0.3, y1 + 0.3)
    ax.set_aspect("equal")
    ax.set_title(title, fontsize=9)
    ax.tick_params(labelsize=7)


def preview_dir():
    if os.path.isdir("/output"):
        d = "/output/furnish_previews"
    else:
        d = f"/scratch/gilbreth/{os.environ.get('USER', 'user')}/isaac/output/furnish_previews"
        if not os.path.isdir(os.path.dirname(d)):
            d = os.path.join(HERE, "furnish_previews")
    os.makedirs(d, exist_ok=True)
    return d


def save_preview(path, panels):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    n = len(panels)
    cols = min(4, n)
    rows = (n + cols - 1) // cols
    fig, axes = plt.subplots(rows, cols, figsize=(4.2 * cols, 4.2 * rows), squeeze=False)
    for ax in axes.flat:
        ax.axis("off")
    for ax, (room, f, title) in zip(axes.flat, panels):
        ax.axis("on")
        draw(ax, room, f, title)
    fig.tight_layout()
    fig.savefig(path, dpi=80)
    plt.close(fig)


def load_layout(name_or_path):
    """A scenes.json key, a layout path inside Isaac (/project/...), or a file path."""
    if not name_or_path.endswith(".json"):
        with open(os.path.join(HERE, "scenes.json")) as f:
            entry = json.load(f)[name_or_path]
        if "layout" not in entry:
            raise SystemExit(f"'{name_or_path}' has no layout (only build_shell.py shells do)")
        name_or_path = entry["layout"]
        spawn = entry.get("spawn")
    else:
        spawn = None
    path = name_or_path
    if path.startswith("/project/") and not os.path.exists(path):
        path = os.path.join(HERE, path[len("/project/"):])
    with open(path) as f:
        return json.load(f), spawn


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("scene", help="scenes.json key of a shell, or a .layout.json path")
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--count", type=int, default=1, help="make this many layouts (seed, seed+1, ...)")
    ap.add_argument("--fill", type=float, default=None, help="fill target, e.g. 0.2 = 20%% of floor")
    ap.add_argument("--profile", choices=list(PROFILES), default=None,
                    help="override the room's obstacle profile (full / small / none)")
    args = ap.parse_args()

    layout, spawn = load_layout(args.scene)
    base = args.seed if args.seed is not None else random.randrange(1_000_000)
    panels = []
    for k in range(args.count):
        seed = base + k
        objs, stats, room, f = furnish(layout, spawn, seed=seed, fill=args.fill, profile=args.profile)
        counts = ", ".join(f"{v} {c}" for c, v in sorted(stats["counts"].items()))
        print(f"seed {seed} [{stats['profile']}]: fill {stats['fill_reached']:.0%} of target {stats['fill_target']:.0%}, "
              f"{stats['objects']} objects ({counts or 'none'})")
        panels.append((room, f, f"seed {seed}  fill {stats['fill_reached']:.0%}"))
    try:
        out = os.path.join(preview_dir(), f"{layout.get('name', 'room')}_{base}"
                                          f"{'x' + str(args.count) if args.count > 1 else ''}.png")
        save_preview(out, panels)
        print(f"preview -> {out}")
    except ImportError:
        print("(matplotlib not available - no preview image)")


if __name__ == "__main__":
    main()