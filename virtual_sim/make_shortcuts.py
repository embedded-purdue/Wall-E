"""
make_shortcuts.py - create a clickable .usd shortcut for every scene in scenes.json.

Each shortcut is a tiny file that just points at the real scene (NVIDIA's library or
your own file), so you can open any library scene from the GUI with File -> Open.

Usage (inside a GPU job):   isaac-run make_shortcuts.py
Shortcuts go to:            /project/scenes/library/<name>.usda  (= ~/isaac-projects/scenes/library/)
Re-run it whenever you add entries to scenes.json.
"""
import json
import os

from isaacsim import SimulationApp
app = SimulationApp({"headless": True})

from pxr import Usd, UsdGeom
from isaacsim.storage.native import get_assets_root_path

assets = get_assets_root_path()
with open("/project/scenes.json") as f:
    library = json.load(f)

out_dir = "/project/scenes/library"
os.makedirs(out_dir, exist_ok=True)

for name, entry in library.items():
    path = entry["path"]
    target = assets + path if path.startswith("/Isaac") else path

    shortcut = f"{out_dir}/{name}.usda"
    stage = Usd.Stage.CreateNew(shortcut)
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)       # Isaac Sim is Z-up
    UsdGeom.SetStageMetersPerUnit(stage, 1.0)
    world = UsdGeom.Xform.Define(stage, "/World")
    stage.SetDefaultPrim(world.GetPrim())
    env = stage.DefinePrim("/World/Environment")
    env.GetReferences().AddReference(target)              # point at the real scene
    stage.GetRootLayer().Save()
    print(f"  {name:15s} -> {shortcut}")

print(f"\nDone. In the GUI: File -> Open -> {out_dir}/")
app.close()