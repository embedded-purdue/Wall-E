"""
appearance.py - a different look every run, so the RGB camera never sees the same room twice.

Used by gen_scene.py (runs inside Isaac Sim). Per run it picks:
  - a floor material and a wall material (from materials.json if it exists, else plain random colours)
  - a colour for every placeholder box/cylinder (crates, bins, backpacks, pillars, wall features)
  - light brightness, colour temperature and sun direction

Real furniture keeps its own materials. Nothing here changes the shell files: the materials are made
in this run's stage only (/World/Looks) and saved with the run's scene.usd.

materials.json is made once by find_materials.py (lists NVIDIA's material library and test-renders
each one). Without it, everything still works, just with flat colours instead of textures.
"""
import colorsys
import json
import os

from pxr import Gf, Sdf, UsdLux, UsdShade

HERE = os.path.dirname(os.path.abspath(__file__))
LIB_FILE = os.path.join(HERE, "materials.json")
LOOKS = "/World/Looks"
TEXTURED_CHANCE = 0.85          # with a library: share of runs that use a textured floor/wall


def load_library(path=LIB_FILE):
    """{"floor": [url, ...], "wall": [url, ...]} or None if find_materials.py hasn't been run."""
    if not os.path.exists(path):
        return None
    with open(path) as f:
        lib = json.load(f)
    return lib if lib.get("floor") or lib.get("wall") else None


def _shader_material(stage, path, url, sub_id):
    """A material prim that points at an MDL file (url) and the material inside it (sub_id)."""
    mat = UsdShade.Material.Define(stage, path)
    sh = UsdShade.Shader.Define(stage, f"{path}/Shader")
    sh.SetSourceAsset(Sdf.AssetPath(url), "mdl")
    sh.SetSourceAssetSubIdentifier(sub_id, "mdl")
    out = sh.CreateOutput("out", Sdf.ValueTypeNames.Token)
    mat.CreateSurfaceOutput("mdl").ConnectToSource(out)
    mat.CreateVolumeOutput("mdl").ConnectToSource(out)
    mat.CreateDisplacementOutput("mdl").ConnectToSource(out)
    return mat, sh


def mdl_material(stage, name, url):
    """A material from the library. NVIDIA's files name the material after the file (Oak.mdl -> Oak)."""
    sub_id = os.path.splitext(os.path.basename(url))[0]
    mat, _ = _shader_material(stage, f"{LOOKS}/{name}", url, sub_id)
    return mat


def flat_material(stage, name, color, roughness=0.6, metallic=0.0):
    """Plain colour (OmniPBR ships with Isaac, so this always works offline)."""
    mat, sh = _shader_material(stage, f"{LOOKS}/{name}", "OmniPBR.mdl", "OmniPBR")
    sh.CreateInput("diffuse_color_constant", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(*color))
    sh.CreateInput("reflection_roughness_constant", Sdf.ValueTypeNames.Float).Set(float(roughness))
    sh.CreateInput("metallic_constant", Sdf.ValueTypeNames.Float).Set(float(metallic))
    return mat


# Colour ranges (hue, saturation, value) - believable interior colours, not neon
PALETTE = {
    "floor":   dict(h=(0.04, 0.14), s=(0.05, 0.45), v=(0.25, 0.75)),   # browns, greys, beiges
    "wall":    dict(h=(0.0, 1.0),   s=(0.0, 0.25),  v=(0.6, 0.95)),    # light, mostly muted
    "feature": dict(h=(0.0, 1.0),   s=(0.0, 0.12),  v=(0.15, 0.95)),   # AC units, boxes: white..black
    "object":  dict(h=(0.0, 1.0),   s=(0.1, 0.75),  v=(0.2, 0.9)),     # crates, bins, bags: anything
}


def random_color(rng, kind="object"):
    p = PALETTE[kind]
    h, s, v = (rng.uniform(*p["h"]), rng.uniform(*p["s"]), rng.uniform(*p["v"]))
    return [round(c, 3) for c in colorsys.hsv_to_rgb(h, s, v)]


def object_color(rng, obstacle):
    """Colour for a placeholder obstacle (wall features stay neutral like real fixtures)."""
    return random_color(rng, "feature" if obstacle.get("feature") else "object")


def _pick_surface(stage, rng, lib, role):
    """Library material (most runs) or a flat colour. Returns (material, description)."""
    urls = (lib or {}).get(role) or []
    if urls and rng.random() < TEXTURED_CHANCE:
        url = rng.choice(urls)
        return mdl_material(stage, f"{role}_mat", url), os.path.basename(url)
    color = random_color(rng, role)
    rough = rng.uniform(0.4, 0.9)
    return flat_material(stage, f"{role}_mat", color, rough), f"flat {color}"


def _bind(prim, mat):
    if prim and prim.IsValid():
        UsdShade.MaterialBindingAPI.Apply(prim).Bind(mat, UsdShade.Tokens.strongerThanDescendants)


def style_room(stage, rng, env="/World/Environment", lib=None):
    """Random floor + walls + lighting for a shell from build_shell.py. Returns what was picked."""
    look = {}
    floor_mat, look["floor"] = _pick_surface(stage, rng, lib, "floor")
    wall_mat, look["wall"] = _pick_surface(stage, rng, lib, "wall")
    _bind(stage.GetPrimAtPath(f"{env}/Shell/Floor"), floor_mat)
    _bind(stage.GetPrimAtPath(f"{env}/Shell/Walls"), wall_mat)

    sky = stage.GetPrimAtPath(f"{env}/Lights/Sky")
    if sky and sky.IsValid():
        dome = UsdLux.DomeLight(sky)
        look["sky_intensity"] = round(rng.uniform(300, 1200))
        look["sky_kelvin"] = round(rng.uniform(4000, 7500))
        dome.GetIntensityAttr().Set(float(look["sky_intensity"]))
        dome.CreateEnableColorTemperatureAttr().Set(True)
        dome.CreateColorTemperatureAttr().Set(float(look["sky_kelvin"]))
    sun = stage.GetPrimAtPath(f"{env}/Lights/Sun")
    if sun and sun.IsValid():
        light = UsdLux.DistantLight(sun)
        look["sun_intensity"] = round(rng.uniform(800, 3500))
        look["sun_kelvin"] = round(rng.uniform(3000, 6500))
        look["sun_tilt_yaw"] = [round(rng.uniform(20, 60)), round(rng.uniform(0, 360))]
        light.GetIntensityAttr().Set(float(look["sun_intensity"]))
        light.CreateEnableColorTemperatureAttr().Set(True)
        light.CreateColorTemperatureAttr().Set(float(look["sun_kelvin"]))
        rot = sun.GetAttribute("xformOp:rotateXYZ")
        if rot:
            rot.Set(Gf.Vec3f(look["sun_tilt_yaw"][0], 0.0, look["sun_tilt_yaw"][1]))
    return look