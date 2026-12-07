"""
detect_fronts.py - work out which way each seat faces from its geometry, record it in models.json,
and draw a top-down check sheet.

How: a seat's backrest is its tallest part. The script collects the model's mesh points, takes the
ones in the top 35% of its height, and finds where they sit relative to the model's centre. The
front is the opposite side (backrest on +X -> front is -X). Storage was checked visually (all +X)
and decor is mostly round, so only the chair and seating groups are detected by default.

Usage (inside a GPU job):
    isaac-run detect_fronts.py                   # chair + seating: detect, save, draw
    isaac-run detect_fronts.py --dry-run         # detect and draw, don't change models.json
Check sheet: /output/front_check/fronts_topdown.png
  Each tile is the model seen from above (+X right, +Y up), brighter = taller. The arrow is the
  detected front. "?" marks a weak result worth a look.
"""
import argparse
import json
import math
import os
import random

parser = argparse.ArgumentParser()
parser.add_argument("--groups", nargs="*", default=["chair", "seating"])
parser.add_argument("--models", default="/project/models.json")
parser.add_argument("--dry-run", action="store_true")
args, _ = parser.parse_known_args()

from isaacsim import SimulationApp
app = SimulationApp({"headless": True})

from PIL import Image, ImageDraw
from pxr import Gf, Usd, UsdGeom

with open(args.models) as f:
    catalog = json.load(f)

TOP_SHARE = 0.35        # "tall part" = top 35% of the model's height
WEAK = 0.12             # offset / half-size below this -> flag as unsure


def mesh_points(path, limit=60000):
    """World-space mesh points of a model file, in metres, Z-up."""
    stage = Usd.Stage.Open(path, Usd.Stage.LoadAll)
    mpu = UsdGeom.GetStageMetersPerUnit(stage) or 1.0
    yup = UsdGeom.GetStageUpAxis(stage) == UsdGeom.Tokens.y
    cache = UsdGeom.XformCache(Usd.TimeCode.Default())
    pts = []
    for prim in stage.Traverse(Usd.TraverseInstanceProxies()):
        if not prim.IsA(UsdGeom.Mesh):
            continue
        img = UsdGeom.Imageable(prim)
        if img.ComputeVisibility() == UsdGeom.Tokens.invisible:
            continue
        if img.ComputePurpose() not in (UsdGeom.Tokens.default_, UsdGeom.Tokens.render):
            continue
        raw = UsdGeom.Mesh(prim).GetPointsAttr().Get()
        if not raw:
            continue
        m = cache.GetLocalToWorldTransform(prim)
        step = max(1, len(raw) // 4000)
        for p in raw[::step]:
            q = m.Transform(Gf.Vec3d(p))
            x, y, z = q[0] * mpu, q[1] * mpu, q[2] * mpu
            if yup:
                x, y, z = x, -z, y
            pts.append((x, y, z))
    if len(pts) > limit:
        pts = random.Random(0).sample(pts, limit)
    return pts


def detect(model):
    pts = mesh_points(model["path"])
    if not pts:
        return None, 0.0, pts
    w, d, h = model["size_m"]
    cx, cy = model["center_xy"]
    z0 = model["base_z"]
    tall = [(x, y) for x, y, z in pts if z - z0 > (1 - TOP_SHARE) * h]
    if not tall:
        return None, 0.0, pts
    ox = sum(x for x, _ in tall) / len(tall) - cx
    oy = sum(y for _, y in tall) / len(tall) - cy
    rx, ry = ox / (w / 2), oy / (d / 2)            # offset as a share of the half-size
    if abs(rx) >= abs(ry):
        front, strength = ("-x" if rx > 0 else "+x"), abs(rx)
    else:
        front, strength = ("-y" if ry > 0 else "+y"), abs(ry)
    return front, strength, pts


ARROW = {"+x": (1, 0), "-x": (-1, 0), "+y": (0, 1), "-y": (0, -1)}


def tile(model, pts, front, strength, size=300):
    img = Image.new("RGB", (size, size), (28, 28, 30))
    dr = ImageDraw.Draw(img)
    w, d, h = model["size_m"]
    cx, cy = model["center_xy"]
    z0 = model["base_z"]
    span = max(w, d) * 1.25
    sc = (size - 40) / span

    def px(x, y):
        return (size / 2 + (x - cx) * sc, size / 2 + 10 - (y - cy) * sc)

    for x, y, z in sorted(pts, key=lambda p: p[2]):          # draw low first, tall on top
        t = max(0.0, min(1.0, (z - z0) / max(h, 1e-6)))
        c = int(60 + 195 * t)
        u, v = px(x, y)
        dr.point((u, v), fill=(c, c, int(c * 0.85)))
    if front:
        ax, ay = ARROW[front]
        u0, v0 = px(cx, cy)
        L = 0.45 * (size - 40)
        u1, v1 = u0 + ax * L, v0 - ay * L
        dr.line([u0, v0, u1, v1], fill=(240, 60, 60), width=5)
        ang = math.atan2(v1 - v0, u1 - u0)
        for s in (2.6, -2.6):
            dr.line([u1, v1, u1 + 18 * math.cos(ang + s), v1 + 18 * math.sin(ang + s)],
                    fill=(240, 60, 60), width=5)
    dr.rectangle([0, 0, size, 20], fill=(0, 0, 0))
    flag = "  ?" if strength < WEAK else ""
    dr.text((5, 4), f"{model['name'][:26]}  front {front or '-'}{flag}", fill=(255, 255, 255))
    return img


results, tiles = [], []
for group in args.groups:
    for m in catalog["categories"][group]:
        front, strength, pts = detect(m)
        results.append((group, m["name"], front, strength, m.get("front")))
        if front and not args.dry_run:
            m["front"] = front
            m["front_source"] = f"backrest {strength:.2f}"
        tiles.append(tile(m, pts, front, strength))
        print(f"  {group:8s} {m['name']:30s} front {front or '?':3s}  strength {strength:.2f}"
              f"{'  <- weak, check the sheet' if strength < WEAK else ''}", flush=True)

out_dir = "/output/front_check"
os.makedirs(out_dir, exist_ok=True)
cols = 6
rows = (len(tiles) + cols - 1) // cols
sheet = Image.new("RGB", (cols * 300, rows * 300), (10, 10, 10))
for k, t in enumerate(tiles):
    sheet.paste(t, ((k % cols) * 300, (k // cols) * 300))
sheet.save(f"{out_dir}/fronts_topdown.png")

if not args.dry_run:
    with open(args.models, "w") as f:
        json.dump(catalog, f, indent=1)
print(f"\n{'Detected (not saved, dry run)' if args.dry_run else 'Saved fronts to ' + args.models}")
print(f"Check sheet: {out_dir}/fronts_topdown.png  (top view, +X right, +Y up, arrow = front)")
app.close()