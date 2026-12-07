"""
catalog_assets.py - list every model in a downloaded asset pack with its real size, so furnish.py
can pick real furniture instead of placeholder boxes.

For each model it records: path, units (metersPerUnit), up axis, size in metres as width x depth x
height (Z-up), its offset from the origin, any semantic label, and a guessed furnish category
(chair, table, shelf, crate, bin, backpack...) from its name and label.

Usage (inside a GPU job; the pack must be under /assets, see the setup steps):
    isaac-run catalog_assets.py                                  # default: /assets/simready_furniture
    isaac-run catalog_assets.py /assets/simready_furniture --limit 20   # quick test on 20 files
Writes ~/isaac-projects/models_catalog.json and prints a summary per category.
"""
import argparse
import json
import os
import re
import time

parser = argparse.ArgumentParser()
parser.add_argument("root", nargs="?", default="/assets/simready_furniture")
parser.add_argument("--limit", type=int, default=0, help="only catalog this many files (testing)")
parser.add_argument("--out", default="/project/models_catalog.json")
args, _ = parser.parse_known_args()

from isaacsim import SimulationApp
app = SimulationApp({"headless": True})

from pxr import Usd, UsdGeom

# Words in a file/folder name or semantic label -> furnish category. First match wins.
KEYWORDS = [
    ("chair",    r"chair|stool|seat(?!ing_area)|armchair|bench"),
    ("table",    r"table|desk|workbench"),
    ("shelf",    r"shel(f|v)|bookcase|cabinet|rack|cupboard|locker|dresser|wardrobe|drawer"),
    ("bin",      r"trash|garbage|waste|bin\b|_bin|recycl|bucket"),
    ("crate",    r"crate|box|carton|case|container|tote|pallet|barrel|drum"),
    ("backpack", r"backpack|bag\b|_bag|duffel|suitcase|luggage"),
    ("pillar",   r"pillar|column|post\b|bollard|cone"),
]
SKIP_DIRS = {"materials", "textures", "texture", "mdl", "payloads", "payload", ".thumbs", "thumbs",
             "configuration", "config", "physics", "looks"}


def guess_category(text):
    t = text.lower()
    for cat, pattern in KEYWORDS:
        if re.search(pattern, t):
            return cat
    return None


def semantic_label(prim):
    """SimReady assets usually carry a class label such as semantics:labels:class or
    semantic:Semantics:params:semanticData."""
    labels = []
    for attr in prim.GetAttributes():
        name = attr.GetName().lower()
        if "semantic" in name and ("data" in name or "label" in name or "class" in name):
            v = attr.Get()
            if v is None:
                continue
            if isinstance(v, str):
                labels.append(v)
            else:
                try:
                    labels += [str(x) for x in v]      # token/string arrays
                except TypeError:
                    labels.append(str(v))
    return ", ".join(dict.fromkeys(labels))


def candidates(root):
    """Top-level model files: .usd/.usda/.usdc/.usdz not inside material/texture/payload folders."""
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d.lower() not in SKIP_DIRS]
        for fn in sorted(filenames):
            if fn.lower().endswith((".usd", ".usda", ".usdc", ".usdz")):
                yield os.path.join(dirpath, fn)


files = list(candidates(args.root))
print(f"\nFound {len(files)} USD files under {args.root}")
if args.limit:
    files = files[:args.limit]

models, failed = [], []
t0 = time.time()
bbox_cache_purposes = [UsdGeom.Tokens.default_, UsdGeom.Tokens.render]
for k, path in enumerate(files):
    try:
        stage = Usd.Stage.Open(path, Usd.Stage.LoadAll)
        mpu = UsdGeom.GetStageMetersPerUnit(stage) or 1.0
        up = UsdGeom.GetStageUpAxis(stage)
        root_prim = stage.GetDefaultPrim() or stage.GetPseudoRoot()
        cache = UsdGeom.BBoxCache(Usd.TimeCode.Default(), bbox_cache_purposes, useExtentsHint=True)
        rng = cache.ComputeWorldBound(root_prim).ComputeAlignedRange()
        if rng.IsEmpty():
            failed.append((path, "empty bounding box"))
            continue
        lo, hi = rng.GetMin(), rng.GetMax()
        lo = [v * mpu for v in lo]
        hi = [v * mpu for v in hi]
        if up == UsdGeom.Tokens.y:               # convert Y-up (x, y, z) to Z-up (x, -z, y)
            lo, hi = [lo[0], -hi[2], lo[1]], [hi[0], -lo[2], hi[1]]
        size = [round(h - l, 3) for l, h in zip(lo, hi)]
        rel = os.path.relpath(path, args.root)
        label = semantic_label(root_prim) if root_prim.IsValid() else ""
        models.append({
            "path": path,                         # path inside Isaac (/assets/...)
            "name": os.path.splitext(os.path.basename(path))[0],
            "folder": os.path.dirname(rel),
            "meters_per_unit": mpu,
            "up_axis": str(up),
            "size_m": size,                       # width (x), depth (y), height (z), Z-up metres
            "min_m": [round(v, 3) for v in lo],   # where the model's bounding box starts
            "label": label,
            "category": guess_category(f"{rel} {label}"),
        })
    except Exception as e:                        # noqa: BLE001 - keep cataloguing the rest
        failed.append((path, str(e).splitlines()[0][:120]))
    if (k + 1) % 25 == 0:
        print(f"  {k + 1}/{len(files)} files  ({time.time() - t0:.0f} s)", flush=True)

with open(args.out, "w") as f:
    json.dump({"root": args.root, "models": models}, f, indent=1)

# ---- summary ----
print("\n" + "=" * 78)
print(f"Catalogued {len(models)} models ({len(failed)} failed) -> {args.out}")
print("=" * 78)
by_cat = {}
for m in models:
    by_cat.setdefault(m["category"] or "(unmatched)", []).append(m)
for cat in sorted(by_cat, key=lambda c: (c == "(unmatched)", c)):
    ms = by_cat[cat]
    print(f"\n{cat}: {len(ms)} models")
    for m in ms[:12]:
        w, d, h = m["size_m"]
        print(f"   {m['name'][:48]:48s} {w:5.2f} x {d:5.2f} x {h:5.2f} m  "
              f"up={m['up_axis']} mpu={m['meters_per_unit']}  {m['label'][:30]}")
    if len(ms) > 12:
        print(f"   ... and {len(ms) - 12} more")
if failed:
    print(f"\nFailed ({len(failed)}), first 10:")
    for p, e in failed[:10]:
        print(f"   {os.path.relpath(p, args.root)}: {e}")
units = sorted({(m['up_axis'], m['meters_per_unit']) for m in models})
print(f"\nUnits/axes seen: {units}")
print()
app.close()