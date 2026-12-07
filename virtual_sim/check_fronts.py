"""
check_fronts.py - render every furniture model in models.json with two markers so we can tell which
way each one faces.

  RED cube   = the model's +X side
  GREEN cube = the model's +Y side
The camera looks from the front-right (-Y, +X side), slightly above.

Usage (inside a GPU job):
    isaac-run check_fronts.py                      # chair, seating, storage, decor
    isaac-run check_fronts.py --groups chair       # one group
Output: /output/front_check/<group>.png (= scratch isaac/output/front_check/), one labelled tile per
model. Send the sheets back so each model's "front" can be filled in in models.json.
"""
import argparse
import json
import os

parser = argparse.ArgumentParser()
parser.add_argument("--groups", nargs="*", default=["chair", "seating", "storage", "decor"])
parser.add_argument("--models", default="/project/models.json")
args, _ = parser.parse_known_args()

from isaacsim import SimulationApp
app = SimulationApp({"headless": True, "width": 640, "height": 480})

import omni.replicator.core as rep
import omni.usd
from isaacsim.core.utils.stage import add_reference_to_stage, is_stage_loading
from PIL import Image, ImageDraw
from pxr import Gf, UsdGeom, UsdLux

with open(args.models) as f:
    catalog = json.load(f)

stage = omni.usd.get_context().get_stage()
UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
UsdGeom.SetStageMetersPerUnit(stage, 1.0)
UsdGeom.Xform.Define(stage, "/World")
UsdLux.DomeLight.Define(stage, "/World/Dome").CreateIntensityAttr(900)
sun = UsdLux.DistantLight.Define(stage, "/World/Sun")
sun.CreateIntensityAttr(2500)
UsdGeom.Xformable(sun).AddRotateXYZOp().Set(Gf.Vec3f(45, 0, 30))


def cube(path, color, size):
    c = UsdGeom.Cube.Define(stage, path)
    c.CreateSizeAttr(1.0)
    c.CreateDisplayColorAttr([Gf.Vec3f(*color)])
    x = UsdGeom.Xformable(c)
    t = x.AddTranslateOp()
    x.AddScaleOp().Set(Gf.Vec3f(*size))
    return t


cube("/World/Ground", (0.55, 0.55, 0.55), (30, 30, 0.01)).Set(Gf.Vec3d(0, 0, -0.005))
red = cube("/World/MarkerX", (0.9, 0.1, 0.1), (0.14, 0.14, 0.14))
green = cube("/World/MarkerY", (0.1, 0.8, 0.2), (0.14, 0.14, 0.14))


def wait_loaded():
    for _ in range(5):
        app.update()
    while is_stage_loading():
        app.update()


def render(model):
    w, d, h = model["size_m"]
    cx, cy = model["center_xy"]
    prim = add_reference_to_stage(usd_path=model["path"], prim_path="/World/M")
    xf = UsdGeom.Xformable(prim)
    xf.ClearXformOpOrder()
    xf.AddTranslateOp().Set(Gf.Vec3d(-cx, -cy, -model["base_z"]))   # centre it, base on floor
    red.Set(Gf.Vec3d(w / 2 + 0.15, 0, 0.07))
    green.Set(Gf.Vec3d(0, d / 2 + 0.15, 0.07))
    wait_loaded()

    s = max(w, d, h, 0.4)
    cam = rep.create.camera(position=(0.9 * s + 0.4, -1.5 * s - 0.6, 1.2 * s + 0.5),
                            look_at=(0, 0, 0.35 * h))
    rp = rep.create.render_product(cam, (480, 360))
    rgb = rep.AnnotatorRegistry.get_annotator("rgb")
    rgb.attach([rp])
    for _ in range(3):
        rep.orchestrator.step(rt_subframes=16)
    data = rgb.get_data()
    rgb.detach()
    rp.destroy()
    stage.RemovePrim("/World/M")
    app.update()
    return Image.fromarray(data[:, :, :3]) if data is not None and data.size else None


out_dir = "/output/front_check"
os.makedirs(out_dir, exist_ok=True)
for group in args.groups:
    models = catalog["categories"][group]
    tiles = []
    for k, m in enumerate(models):
        print(f"  {group} {k + 1}/{len(models)}: {m['name']}", flush=True)
        img = render(m) or Image.new("RGB", (480, 360), (40, 40, 40))
        draw = ImageDraw.Draw(img)
        draw.rectangle([0, 0, 480, 22], fill=(0, 0, 0))
        w, d, h = m["size_m"]
        draw.text((6, 5), f"{k + 1}. {m['name']}   {w:.2f} x {d:.2f} x {h:.2f} m", fill=(255, 255, 255))
        tiles.append(img)
    cols = 4
    rows = (len(tiles) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * 480, rows * 360), (20, 20, 20))
    for k, t in enumerate(tiles):
        sheet.paste(t, ((k % cols) * 480, (k // cols) * 360))
    path = f"{out_dir}/{group}.png"
    sheet.save(path)
    print(f"{group}: {len(tiles)} models -> {path}")

print("\nRED = +X side, GREEN = +Y side. Send the sheets back to fill in each model's front.")
app.close()