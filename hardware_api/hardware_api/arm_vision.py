"""Vision to arm: turn "the can is at this pixel" into "reach with this arm to here". No ROS imports.

The chain, step by step:

  1. pixel_to_camera: the detector gives a pixel (u, v); the depth image gives how far
     away that pixel is (median_depth looks at a small window so one bad reading does not
     matter). The camera's intrinsics (fx, fy, cx, cy: its zoom and image center) turn
     that into a 3D point in the camera's optical frame (x right, y down, z forward).
  2. camera_to_base: the robot model (urdf/wall_e.urdf, read by urdf_model.UrdfModel)
     says where the camera is for the current head pan and tilt, which moves the point
     into base_link (x forward, y left, z up, on the ground between the treads).
     odom_to_base does the same for a point the skills give in the odom frame.
  3. plan_reach: each arm only moves in its own flat side plane (y = arm_side_y). It picks
     the arm whose plane is closest, and says whether the object is ready to grab as is.
     If not, it says how far to turn and drive so the object ends up in that plane and
     inside the arm's reach (navigation then does the moving and we look again).
"""

import math
import statistics
from dataclasses import dataclass

from .arm_kinematics import ArmGeometry, reachable
from .urdf_model import UrdfModel, apply

OPTICAL_FRAME = 'camera_optical_frame'


def median_depth(depth_at, u: int, v: int, half: int = 2) -> float:
  """Median of the valid depths in a (2*half+1) square around pixel (u, v). NaN if none.

  depth_at(x, y) returns meters or NaN (the skills' Frame.depth_at fits); pixels outside
  the image should raise IndexError and are skipped.
  """
  values = []
  for y in range(v - half, v + half + 1):
    for x in range(u - half, u + half + 1):
      try:
        d = depth_at(x, y)
      except IndexError:
        continue
      if math.isfinite(d) and d > 0.0:
        values.append(d)
  return statistics.median(values) if values else math.nan


def pixel_to_camera(u: float, v: float, depth: float, fx: float, fy: float, cx: float,
                    cy: float) -> tuple[float, float, float]:
  """Pixel + depth (m) to a 3D point in the camera optical frame (x right, y down, z forward)."""
  if not (math.isfinite(depth) and depth > 0.0):
    raise ValueError('depth must be a positive finite number')
  return ((u - cx) * depth / fx, (v - cy) * depth / fy, depth)


def camera_to_base(point: tuple[float, float, float], model: UrdfModel, head_pan: float = 0.0,
                   head_tilt: float = 0.0) -> tuple[float, float, float]:
  """A camera-optical-frame point, in base_link, for this head pose."""
  m = model.transform(OPTICAL_FRAME, {'head_pan': head_pan, 'head_tilt': head_tilt})
  return apply(m, point)


def odom_to_base(point: tuple[float, float, float], x: float, y: float,
                 yaw: float) -> tuple[float, float, float]:
  """An odom-frame point, in base_link, given the robot's odom pose (x, y, yaw)."""
  dx, dy = point[0] - x, point[1] - y
  c, s = math.cos(yaw), math.sin(yaw)
  return (c * dx + s * dy, -s * dx + c * dy, point[2])


@dataclass(frozen=True)
class Reach:
  side: str          # which arm
  x: float           # grasp point in that arm's side plane (m, from base_link)
  z: float
  lateral: float     # how far the object is from the arm's plane, + = to the left (m)
  ready: bool        # true: call pick(side, x, z) now
  turn: float = 0.0  # otherwise: turn this much first (rad, + = left) ...
  drive: float = 0.0  # ... then drive this far (m, + = forward), then look again
  reason: str = ''   # '' when ready, else 'off_plane', 'too_close', 'too_far' or 'unreachable'


def reach_window(geo: ArmGeometry, z: float, step: float = 0.005) -> tuple[float, float] | None:
  """Nearest and farthest x the tip can reach at height z (None if no x works)."""
  xs = [i * step for i in range(int(1.5 / step)) if reachable(geo, i * step, z)]
  return (xs[0], xs[-1]) if xs else None


def plan_reach(point: tuple[float, float, float], geometries: dict[str, ArmGeometry],
               side_y: dict[str, float], lateral_tolerance: float = 0.02,
               grasp_min_z: float = 0.03) -> Reach:
  """Which arm should take the object at `point` (base_link), and what to do first.

  lateral_tolerance is how far off the arm's plane the object may be and still be
  grabbed (half the free room inside the open gripper is a good start).
  """
  x, y, z = point
  gz = max(z, grasp_min_z)
  side = min(side_y, key=lambda s: abs(y - side_y[s]))
  geo, plane_y = geometries[side], side_y[side]
  lateral = y - plane_y
  window = reach_window(geo, gz)
  if window is None:
    return Reach(side, x, gz, lateral, False, reason='unreachable')
  near, far = window
  if abs(lateral) <= lateral_tolerance and near <= x <= far:
    return Reach(side, x, gz, lateral, True)

  # Turn so the object lands in the arm's plane, then drive so it is mid-reach.
  r = math.hypot(x, y)
  if r <= abs(plane_y):
    return Reach(side, x, gz, lateral, False, reason='too_close', drive=-(near + far) / 2.0)
  turn = math.atan2(y, x) - math.asin(plane_y / r)
  ahead = r * math.cos(math.atan2(y, x) - turn)   # object's x after the turn
  drive = ahead - (near + far) / 2.0
  if abs(lateral) > lateral_tolerance:
    reason = 'off_plane'
  else:
    reason = 'too_close' if x < near else 'too_far'
    turn = 0.0
    drive = x - (near + far) / 2.0
  return Reach(side, x, gz, lateral, False, turn=turn, drive=drive, reason=reason)
