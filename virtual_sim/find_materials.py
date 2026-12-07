"""
find_materials.py - run ONCE: find floor/wall materials in NVIDIA's library and test-render each one.

    isaac-run find_materials.py                # search, test, write /project/materials.json
    isaac-run find_materials.py --no-test      # just list (faster, but broken ones aren't caught)
    isaac-run find_materials.py --limit 40     # test at most 40 per role

What it does:
  1. Lists the .mdl files in NVIDIA's material library (streamed, nothing downloaded to disk).
  2. Sorts them into "floor" (wood, tile, carpet, stone, concrete...) and "wall" (plaster, paint,
     brick, concrete...) by their folder/file names.
  3. Renders each one on a small test square. Any that come out error-red or black (didn't load)
     are dropped, so a broken material can never end up on a training floor.
  4. Writes ~/isaac-projects/materials.json, which gen_scene.py reads every run (no searching then),
     and a contact sheet /output/materials_check/sheet.png so you can see what you got.

Edit materials.json by hand to drop any you don't like; re-run this only to refresh the list.
"""
import argparse
import json
import os

ap = argparse.ArgumentParser()
ap.add_argument("--no-test", action="store_true")
ap.add_argument("--limit", type=int, default=80, help="max materials tested per role")
args, _ = ap.parse_known_args()

from isaacsim import SimulationApp
app = SimulationApp({"headless": True, "width": 256, "height": 256})

import numpy as np
import omni.client
import omni.usd
from isaacsim.storage.native import get_assets_root_path

root = get_assets_root_path()
CANDIDATE_DIRS = [
    f"{root}/NVIDIA/Materials",                                              # 6.x asset layout
    "https://omniverse-content-production.s3-us-west-2.amazonaws.com/Materials",   # older layout
]
SKIP_DIRS = {"textures", ".thumbs", "thumbs", "previews", "preview"}

FLOOR_KW = ["wood", "oak", "ash", "beech", "birch", "cherry", "mahogany", "walnut", "maple", "parquet",
            "floor", "tile", "carpet", "rug", "concrete", "marble", "granite", "slate", "terrazzo",
            "laminate", "linoleum", "vinyl", "stone", "cork", "bamboo"]
WALL_KW = ["plaster", "paint", "stucco", "drywall", "wall", "brick", "concrete", "cinder", "render",
           "wallpaper", "ceramic", "tile", "marble", "stone", "wood_panel", "panel"]
EXCLUDE_KW = ["glass", "mirror", "emissive", "light", "liquid", "water", "translucent", "clear",
              "chrome", "gold", "silver", "copper", "brass", "leaf", "grass", "sky", "fur", "hair",
              "car_paint", "carpaint", "tire", "rubber", "plastic", "metal", "steel", "aluminum",
              "iron", "foliage", "bark", "soil", "sand", "snow", "ice", "mud", "asphalt", "road"]


def list_dir(url):
    res, entries = omni.client.list(url)
    if res != omni.client.Result.OK:
        return [], []
    dirs, files = [], []
    for e in entries:
        is_dir = bool(e.flags & omni.client.ItemFlags.CAN_HAVE_CHILDREN)
        (dirs if is_dir else files).append(e.relative_path.rstrip("/"))
    return dirs, files


def find_mdls(base, depth=4, budget=[600]):
    found = []
    dirs, files = list_dir(base)
    budget[0] -= 1
    found += [f"{base}/{f}" for f in files if f.lower().endswith(".mdl")]
    if depth > 0:
        for d in dirs:
            if d.lower() in SKIP_DIRS or budget[0] <= 0:
                continue
            found += find_mdls(f"{base}/{d}", depth - 1, budget)
    return found


source, mdls = None, []
for base in CANDIDATE_DIRS:
    print("Looking in", base, flush=True)
    mdls = find_mdls(base)
    if mdls:
        source = base
        break
if not mdls:
    raise SystemExit("No .mdl files found in NVIDIA's library. Paste this output to Claude.")
print(f"Found {len(mdls)} .mdl files under {source}")


def role_of(url):
    key = url[len(source):].lower()
    if any(k in key for k in EXCLUDE_KW):
        return set()
    roles = set()
    if any(k in key for k in FLOOR_KW):
        roles.add("floor")
    if any(k in key for k in WALL_KW) and not any(k in key for k in ("textile", "fabric", "carpet", "rug")):
        roles.add("wall")          # ("textile" contains "tile": keep fabrics/carpets off the walls)
    return roles


cands = {"floor": [u for u in mdls if "floor" in role_of(u)],
         "wall": [u for u in mdls if "wall" in role_of(u)]}
for r, us in cands.items():
    print(f"  {r}: {len(us)} candidates, e.g. {[os.path.basename(u) for u in us[:6]]}")

result = {"source": source, "floor": cands["floor"], "wall": cands["wall"], "rejected": []}

if not args.no_test:
    # A 2 m test square with metre UVs, a camera above it and a plain dome light.
    import omni.replicator.core as rep
    from PIL import Image
    from pxr import Sdf, UsdGeom, UsdLux, UsdShade
    import appearance

    stage = omni.usd.get_context().get_stage()
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
    sq = UsdGeom.Mesh.Define(stage, "/World/Test")
    sq.CreatePointsAttr([(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)])
    sq.CreateFaceVertexCountsAttr([4])
    sq.CreateFaceVertexIndicesAttr([0, 1, 2, 3])
    sq.CreateSubdivisionSchemeAttr("none")
    UsdGeom.PrimvarsAPI(sq).CreatePrimvar("st", Sdf.ValueTypeNames.TexCoord2fArray,
                                          UsdGeom.Tokens.faceVarying).Set([(0, 0), (2, 0), (2, 2), (0, 2)])
    UsdLux.DomeLight.Define(stage, "/World/Dome").CreateIntensityAttr(1000.0)
    cam = rep.create.camera(position=(0, -0.01, 2.2), look_at=(0, 0, 0))
    rp = rep.create.render_product(cam, (128, 128))
    rgb = rep.AnnotatorRegistry.get_annotator("rgb")
    rgb.attach([rp])
    for _ in range(5):
        app.update()

    def looks_broken(img):
        m = img[16:112, 16:112, :3].reshape(-1, 3).astype(float) / 255
        r, g, b = m.mean(0)
        error_red = r > 0.45 and g < 0.12 and b < 0.12
        black = m.max() < 0.03
        return error_red or black, (round(r, 2), round(g, 2), round(b, 2))

    tiles, ok = [], {"floor": [], "wall": []}
    tested = {}
    for role in ("floor", "wall"):
        for url in cands[role][:args.limit]:
            if url not in tested:
                mat = appearance.mdl_material(stage, f"test_{len(tested)}", url)
                UsdShade.MaterialBindingAPI.Apply(sq.GetPrim()).Bind(mat)
                for _ in range(3):
                    rep.orchestrator.step(rt_subframes=8, pause_timeline=False)
                img = rgb.get_data()
                broken, mean = looks_broken(img) if img is not None and img.size else (True, None)
                tested[url] = broken
                tiles.append((os.path.basename(url), img, broken))
                print(f"  {'BROKEN' if broken else 'ok    '} {role:5s} {os.path.basename(url):40s} mean {mean}",
                      flush=True)
            (result["rejected"] if tested[url] else ok[role]).append(url)
    result["floor"], result["wall"] = ok["floor"], ok["wall"]
    result["rejected"] = sorted(set(result["rejected"]))

    # contact sheet
    out_dir = "/output/materials_check"
    os.makedirs(out_dir, exist_ok=True)
    from PIL import ImageDraw
    cols = 8
    sheet = Image.new("RGB", (cols * 128, ((len(tiles) + cols - 1) // cols) * 144), (20, 20, 20))
    dr = ImageDraw.Draw(sheet)
    for k, (n, img, broken) in enumerate(tiles):
        x, y = (k % cols) * 128, (k // cols) * 144
        if img is not None and img.size:
            sheet.paste(Image.fromarray(img[:, :, :3]), (x, y + 16))
        dr.text((x + 2, y + 2), ("X " if broken else "") + n[:20], fill=(255, 80, 80) if broken else (230, 230, 230))
    sheet.save(f"{out_dir}/sheet.png")
    print(f"Contact sheet: {out_dir}/sheet.png")

with open("/project/materials.json", "w") as f:
    json.dump(result, f, indent=1)
print(f"\nWrote /project/materials.json: {len(result['floor'])} floor, {len(result['wall'])} wall, "
      f"{len(result['rejected'])} rejected")
app.close()