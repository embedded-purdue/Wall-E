"""Load a scene + Franka arm, move it, save screenshots, a GIF, and the scene file.
Usage:  isaac-run gen_scene.py --scene warehouse        (any name in scenes.json)
        isaac-run gen_scene.py --scene /project/scenes/my_scene.usd   (your own file)
        isaac-run gen_scene.py --scene hospital --steps 120 --cam 8 8 5
        isaac-run gen_scene.py --scene random            (random pick; add --seed N to repeat one)
        isaac-run gen_scene.py --scene random --props 15 --radius 3   (more random objects, spread wider)
        isaac-run gen_scene.py --scene random --stream    (watch it live in the WebRTC client)
        isaac-run gen_scene.py --scene l_room --fill 0.2  (shells: obstacles cover ~20% of the floor)
        isaac-run gen_scene.py --scene l_room --no-obstacles   (empty shell)
        isaac-run gen_scene.py --scene l_room --plain     (shells: no random floor/wall/colours/lighting)

Shells made by build_shell.py get furnished every run by furnish.py (placeholder boxes/cylinders with
clearance zones and a reachability check). Each run folder then also holds obstacles.json (what was
placed where) and layout.png (top-down view, if matplotlib is available).

Shells also get a random look every run (appearance.py): floor + wall material (from materials.json,
made once by find_materials.py), placeholder colours, light brightness/colour/sun direction. The
picks are saved in look.json. Same --seed = same look.
"""
import argparse, json, os, time
parser = argparse.ArgumentParser()
parser.add_argument("--scene", default="warehouse")
parser.add_argument("--steps", type=int, default=600)                   # 600 steps = 10 sim-seconds
parser.add_argument("--cam", type=float, nargs=3, default=None)         # camera position x y z (overrides scenes.json)
parser.add_argument("--look", type=float, nargs=3, default=None)        # where the camera looks (default: robot)
parser.add_argument("--seed", type=int, default=None)                   # same seed = same random pick
parser.add_argument("--props", type=int, default=None)                  # loose random props (default 8; 0 in shells)
parser.add_argument("--fill", type=float, default=None)                 # shells: obstacle floor coverage (default random 8-25%)
parser.add_argument("--no-obstacles", action="store_true")              # shells: leave the room empty
parser.add_argument("--plain", action="store_true")                     # shells: skip the random look
parser.add_argument("--radius", type=float, default=2.5)                # how far from the robot they can land (m)
parser.add_argument("--stream", action="store_true")                    # watch live in the WebRTC client
args, _ = parser.parse_known_args()

# 1. Start Isaac Sim with no window. This MUST come before other isaacsim/omni imports.
#    With --stream, the full editor UI is drawn and sent to your streaming client instead.
from isaacsim import SimulationApp
if args.stream:
    # Start with the SAME app setup isaac-sim.streaming.sh (isaac-stream) uses, so the
    # stream works exactly like it does there. Same ports: 49100 / 47998.
    exp_dir = os.environ.get("EXP_PATH", "/isaac-sim/apps")
    experience = f"{exp_dir}/isaacsim.exp.full.streaming.kit"
    print("STREAM EXPERIENCE:", experience, "(exists)" if os.path.exists(experience) else "(NOT FOUND)")
    simulation_app = SimulationApp({"headless": True, "hide_ui": False,
                                    "width": 1280, "height": 720,
                                    "window_width": 1920, "window_height": 1080},
                                   experience=experience)
    simulation_app.set_setting("/app/window/drawMouse", True)
else:
    simulation_app = SimulationApp({"headless": True, "width": 1280, "height": 720})

import numpy as np
from PIL import Image
import omni.usd
import omni.replicator.core as rep
from isaacsim.core.api import World
from isaacsim.core.prims import SingleArticulation
from isaacsim.core.utils.stage import add_reference_to_stage, is_stage_loading
from isaacsim.core.utils.types import ArticulationAction
from isaacsim.storage.native import get_assets_root_path

# 2. Where NVIDIA's built-in assets live (downloaded on demand, needs internet)
assets = get_assets_root_path()
print("ASSET ROOT:", assets)
if assets is None:
    raise RuntimeError("Could not reach Isaac Sim assets (no internet on this node?)")

# 3. Look the scene up in the library file (~/isaac-projects/scenes.json)
with open("/project/scenes.json") as f:
    LIBRARY = json.load(f)

# --scene random: pick any library entry (keys starting with "_" are skipped)
import random
seed = args.seed if args.seed is not None else random.randrange(1_000_000)
random.seed(seed)
print(f"SEED: {seed}   (re-run with --seed {seed} to get this exact run again)")
if args.scene == "random":
    args.scene = random.choice([k for k in LIBRARY if not k.startswith("_")])
    print(f"RANDOM PICK: {args.scene}")

if args.scene in LIBRARY:
    entry = LIBRARY[args.scene]
    name = args.scene
else:                                   # not in the library: treat it as a file path
    entry = {"path": args.scene, "spawn": [0, 0, 0], "cam": [2.0, 2.0, 1.5]}
    name = os.path.splitext(os.path.basename(args.scene))[0]

path = entry["path"]
scene_usd = assets + path if path.startswith("/Isaac") else path   # /Isaac/... = NVIDIA library
spawn = np.array(entry["spawn"], dtype=float)
cam_pos = tuple(args.cam) if args.cam else tuple(entry["cam"])
look_at = tuple(args.look) if args.look else tuple(spawn + [0, 0, 0.4])
print("LOADING SCENE:", name, "->", scene_usd)

# Every run gets its own output folder, e.g. gen_scene_warehouse_20261110_160512
stamp = time.strftime("%Y%m%d_%H%M%S")
out_dir = f"/output/gen_scene_{name}_{stamp}"
os.makedirs(out_dir, exist_ok=True)

# 4. Build the world: environment + robot
world = World(stage_units_in_meters=1.0)
add_reference_to_stage(usd_path=scene_usd, prim_path="/World/Environment")
add_reference_to_stage(
    usd_path=assets + "/Isaac/Robots/FrankaRobotics/FrankaPanda/franka.usd",
    prim_path="/World/Franka",
)
robot = world.scene.add(SingleArticulation(prim_path="/World/Franka", name="franka",
                                           position=spawn))

# 4a. Obstacles for THIS run (shells from build_shell.py only). Placed by furnish.py with clearance
#     zones and a reachability check, so the room stays walkable. Like the props, they live only in
#     this run's stage (/World/Obstacles); the shell file is never edited.
from isaacsim.core.api.objects import DynamicCuboid, FixedCuboid, FixedCylinder
from isaacsim.core.utils.rotations import euler_angles_to_quat
random_look = bool(entry.get("layout")) and not args.plain
look_rng = random.Random(seed + 1)          # own random stream: same seed -> same look
if random_look:
    import appearance                           # ~/isaac-projects/appearance.py
    mat_lib = appearance.load_library()
    look = appearance.style_room(omni.usd.get_context().get_stage(), look_rng, lib=mat_lib)
    print(f"LOOK: floor {look['floor']}, walls {look['wall']}"
          + ("" if mat_lib else "   (no materials.json yet: flat colours; run find_materials.py once)"))
    with open(f"{out_dir}/look.json", "w") as f:
        json.dump({"seed": seed, **look}, f, indent=1)
if entry.get("layout") and not args.no_obstacles:
    import furnish                              # ~/isaac-projects/furnish.py
    with open(entry["layout"]) as f:
        layout = json.load(f)
    obstacles, stats, f_room, f_state = furnish.furnish(layout, spawn=list(spawn[:2]), seed=seed,
                                                        fill=args.fill)
    print(f"OBSTACLES: {stats['objects']} placed ({stats['wall_features']} wall features, "
          f"{stats['models_used']} real models), "
          f"fill {stats['fill_reached']:.0%} "
          f"(target {stats['fill_target']:.0%}): {stats['counts']}")
    from pxr import Gf, Usd, UsdGeom, UsdPhysics
    stage = omni.usd.get_context().get_stage()
    missing_models = set()

    def add_model(prim_path, o):
        """Real furniture: a parent Xform carries our placement; the model file is referenced
        under it so its own internal transforms stay untouched. Kept fixed in place."""
        holder = UsdGeom.Xform.Define(stage, prim_path)
        holder.AddTranslateOp().Set(Gf.Vec3d(*o["model_origin"]))
        holder.AddRotateZOp().Set(float(o["model_yaw_deg"]))
        add_reference_to_stage(usd_path=o["model"], prim_path=f"{prim_path}/model")
        has_collider = False
        for p in Usd.PrimRange(stage.GetPrimAtPath(prim_path), Usd.TraverseInstanceProxies()):
            if p.HasAPI(UsdPhysics.RigidBodyAPI) and not p.IsInstanceProxy():
                UsdPhysics.RigidBodyAPI(p).CreateRigidBodyEnabledAttr(False)   # furniture stays put
            if p.HasAPI(UsdPhysics.CollisionAPI):
                has_collider = True
        if not has_collider:                     # no colliders in the file: give the meshes some
            for p in Usd.PrimRange(stage.GetPrimAtPath(prim_path)):
                if p.IsA(UsdGeom.Mesh) and not p.IsInstanceProxy():
                    UsdPhysics.CollisionAPI.Apply(p)
                    UsdPhysics.MeshCollisionAPI.Apply(p).CreateApproximationAttr("convexHull")

    for o in obstacles:
        prim = f"/World/Obstacles/{o['name']}"
        if o.get("model"):
            if os.path.exists(o["model"]):
                add_model(prim, o)
                continue
            missing_models.add(o["model"])       # file not there: fall back to its footprint box
        pos = np.array(o["position"])
        # roll_deg 90 = a cylinder lying along the wall normal (round fixtures)
        quat = euler_angles_to_quat(np.array([np.radians(o.get("roll_deg", 0.0)), 0.0,
                                              np.radians(o["yaw_deg"])]))
        if random_look:                          # random colour per placeholder (saved in obstacles.json)
            o["color"] = appearance.object_color(look_rng, o)
        color = np.array(o["color"])
        if o["shape"] == "cyl":
            world.scene.add(FixedCylinder(prim_path=prim, name=o["name"], position=pos,
                                          orientation=quat, radius=o["size"][0] / 2,
                                          height=o["size"][2], color=color))
        elif o["dynamic"]:                       # loose items (backpacks) can be pushed
            world.scene.add(DynamicCuboid(prim_path=prim, name=o["name"], position=pos + [0, 0, 0.02],
                                          orientation=quat, scale=np.array(o["size"]), color=color))
        else:
            world.scene.add(FixedCuboid(prim_path=prim, name=o["name"], position=pos,
                                        orientation=quat, scale=np.array(o["size"]), color=color))
    if missing_models:
        print(f"  WARNING: {len(missing_models)} model file(s) not found (is /assets bound in the "
              f"launcher?); used boxes instead, e.g. {sorted(missing_models)[0]}")
    with open(f"{out_dir}/obstacles.json", "w") as f:
        json.dump({"scene": name, "seed": seed, "stats": stats, "objects": obstacles}, f, indent=1)
    try:
        furnish.save_preview(f"{out_dir}/layout.png",
                             [(f_room, f_state, f"{name}  seed {seed}  fill {stats['fill_reached']:.0%}")])
    except ImportError:
        print("  (matplotlib not available - no layout.png)")
    default_props = 0
else:
    default_props = 8
if args.props is None:
    args.props = default_props

# 4b. Random props for THIS run only. They live in this run's stage (/World/Props);
#     the library scene file is only referenced, never edited.
from isaacsim.core.prims import SingleXFormPrim

ITEMS = [                                   # NVIDIA household objects with physics
    "/Isaac/Props/YCB/Axis_Aligned_Physics/003_cracker_box.usd",
    "/Isaac/Props/YCB/Axis_Aligned_Physics/004_sugar_box.usd",
    "/Isaac/Props/YCB/Axis_Aligned_Physics/005_tomato_soup_can.usd",
    "/Isaac/Props/YCB/Axis_Aligned_Physics/006_mustard_bottle.usd",
]
# Skip any item that isn't in this version's library instead of crashing
import omni.client
missing = [p for p in ITEMS if omni.client.stat(assets + p)[0] != omni.client.Result.OK]
for p in missing:
    print(f"  WARNING: prop not found in library, skipping: {p}")
ITEMS = [p for p in ITEMS if p not in missing]
rng = np.random.default_rng(seed)
placed = []                                 # x,y of props so far, to avoid overlaps
for k in range(args.props):
    for _ in range(100):                    # try random spots until one is clear
        r = rng.uniform(0.8, args.radius)   # keep at least 0.8 m from the robot
        a = rng.uniform(0, 2 * np.pi)
        xy = spawn[:2] + r * np.array([np.cos(a), np.sin(a)])
        if all(np.linalg.norm(xy - p) > 0.5 for p in placed):
            break
    placed.append(xy)
    pos = np.array([xy[0], xy[1], spawn[2] + rng.uniform(0.3, 0.8)])   # drop from a little height
    quat = euler_angles_to_quat(np.array([0.0, 0.0, rng.uniform(0, 2 * np.pi)]))  # random spin

    if rng.random() < 0.5 or not ITEMS:     # a box with random size + color
        size = rng.uniform(0.15, 0.5, 3)
        world.scene.add(DynamicCuboid(prim_path=f"/World/Props/box_{k}", name=f"box_{k}",
                                      position=pos, orientation=quat, scale=size,
                                      color=rng.random(3)))
        print(f"  prop {k}: box {np.round(size, 2)} at {np.round(pos, 2)}")
    else:                                   # a real object from NVIDIA's library
        item = ITEMS[rng.integers(len(ITEMS))]
        add_reference_to_stage(usd_path=assets + item, prim_path=f"/World/Props/item_{k}")
        SingleXFormPrim(f"/World/Props/item_{k}", position=pos, orientation=quat)
        print(f"  prop {k}: {os.path.basename(item)} at {np.round(pos, 2)}")

# Wait until everything has finished streaming in before rendering
while is_stage_loading():
    simulation_app.update()
print("Stage finished loading")

# With --stream: hold everything still until you've connected, so you see the props fall.
if args.stream:
    print("\n" + "=" * 70)
    print("STREAMING: connect the WebRTC client now (127.0.0.1 through your tunnel).")
    print("When you can see the scene, come back here and press Enter to start.")
    print("=" * 70)
    import threading
    started = threading.Event()
    threading.Thread(target=lambda: (input(), started.set()), daemon=True).start()
    while not started.is_set():
        simulation_app.update()              # keep the stream alive while waiting

# 5. A camera that renders to images (works headless)
cam = rep.create.camera(position=cam_pos, look_at=look_at)
render_product = rep.create.render_product(cam, (1280, 720))
rgb = rep.AnnotatorRegistry.get_annotator("rgb")
rgb.attach([render_product])

# 6. Start physics and read the robot's joints
world.reset()
controller = robot.get_articulation_controller()
home = robot.get_joint_positions()
print("Robot joints:", robot.dof_names)

# 7. Simulation loop: move two joints in a wave, grab a frame every 10 steps
frames = []
for i in range(args.steps):
    t = i / 60.0
    target = home.copy()
    target[0] = home[0] + 0.8 * np.sin(t)        # base rotates side to side
    target[3] = home[3] + 0.4 * np.sin(2 * t)    # elbow bends
    controller.apply_action(ArticulationAction(joint_positions=target))
    world.step(render=True)

    if i >= 20 and i % 10 == 0:                  # skip warm-up frames
        rep.orchestrator.step(rt_subframes=4, pause_timeline=False)
        data = rgb.get_data()
        print("frame", i, "shape:", getattr(data, "shape", None))
        if data is not None and data.size:
            img = Image.fromarray(data[:, :, :3])
            frames.append(img.resize((640, 360)))
            if i % 100 == 0:
                img.save(f"{out_dir}/frame_{i:04d}.png")

# 8. Save a GIF you can open on any computer
if frames:
    frames[0].save(f"{out_dir}/robot.gif", save_all=True,
                   append_images=frames[1:], duration=100, loop=0)

# 9. Save the whole scene (environment + robot + camera) for later
scene_file = f"{out_dir}/scene.usd"          # snapshot lives with this run's GIF + PNGs
omni.usd.get_context().save_as_stage(scene_file)

print(f"Images + GIF + scene.usd -> {out_dir}  (= scratch/isaac/output)")

# 10. With --stream: keep the simulation running so you can look around. Ctrl+C to quit.
if args.stream:
    print("\nLIVE: orbit around in the client. Press Ctrl+C here to quit.")
    i = args.steps
    try:
        while simulation_app.is_running():
            t = i / 60.0
            target = home.copy()
            target[0] = home[0] + 0.8 * np.sin(t)
            target[3] = home[3] + 0.4 * np.sin(2 * t)
            controller.apply_action(ArticulationAction(joint_positions=target))
            world.step(render=True)
            i += 1
    except KeyboardInterrupt:
        print("Stopping.")

simulation_app.close()