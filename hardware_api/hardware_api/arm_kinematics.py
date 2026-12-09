"""Arm kinematics: where the gripper tip is for given joint values, and the reverse. No ROS imports.

Each arm moves in one flat plane on the side of the body (the "side plane"). Coordinates
are in meters in that plane: x forward and z up, measured from base_link (on the ground
between the treads), so z = 0 is the ground. Both arms use the same numbers; the right
arm is a mirror image, which only flips motor directions (config/arm.yaml).

An arm has three joints that move the tip:

  slide     The shoulder rides in an upside-down L-shaped slot. slide = 0 is the rear end
            of the top (horizontal) leg; it grows going forward along the top leg to the
            corner, then keeps growing going down the front (vertical) leg. Meters.
  shoulder  The arm swings up and down about the shoulder pivot. 0 = pointing straight
            forward, positive = tip up, -pi/2 = straight down. Radians.
  roll      The gripper turns about the arm's own long axis. It does not move the tip
            in the side plane, so it only passes through. Radians.

The forearm and the gripper are taken to point along one straight line, so the tip is
arm_length + gripper_length from the shoulder pivot along the shoulder angle.

Every size here comes from config/arm.yaml, where the unconfirmed ones are marked.
"""

import math
from dataclasses import dataclass

EPS = 1e-9


class Unreachable(ValueError):
  """No allowed joint values put the gripper tip at that point."""


@dataclass(frozen=True)
class ArmGeometry:
  """Sizes (m) and joint limits for one arm, all in the side plane."""

  slot_rear_x: float      # x of the rear end of the slot's top leg
  slot_height: float      # z of the slot's top leg
  slot_length: float      # length of the top (horizontal) leg
  slot_drop: float        # length of the front (vertical) leg, going down from the corner
  arm_length: float       # shoulder pivot to wrist
  gripper_length: float   # wrist to fingertips
  slide_min: float        # slide joint limits (m along the L)
  slide_max: float
  shoulder_min: float     # shoulder joint limits (rad)
  shoulder_max: float
  min_height: float = 0.0  # no part of the arm may go lower than this (ground clearance)

  def __post_init__(self):
    for name in ('slot_length', 'slot_drop', 'arm_length', 'gripper_length'):
      if getattr(self, name) < 0.0:
        raise ValueError(f'{name} must be >= 0')
    if not 0.0 <= self.slide_min < self.slide_max <= self.slot_length + self.slot_drop + EPS:
      raise ValueError('slide limits must lie within the slot (0 to slot_length + slot_drop)')
    if not self.shoulder_min < self.shoulder_max:
      raise ValueError('shoulder_min must be < shoulder_max')

  @property
  def reach(self) -> float:
    """Shoulder pivot to gripper tip."""
    return self.arm_length + self.gripper_length


@dataclass(frozen=True)
class ArmJoints:
  slide: float     # m along the L slot
  shoulder: float  # rad
  roll: float = 0.0


@dataclass(frozen=True)
class TipPose:
  x: float      # m forward
  z: float      # m up from the ground
  pitch: float  # rad, direction the gripper points (same as the shoulder angle)
  roll: float   # rad, gripper turn about its own axis


def shoulder_position(geo: ArmGeometry, slide: float) -> tuple[float, float]:
  """(x, z) of the shoulder pivot at this slide position (clamped to the slot)."""
  s = max(0.0, min(geo.slot_length + geo.slot_drop, slide))
  if s <= geo.slot_length:
    return geo.slot_rear_x + s, geo.slot_height
  return geo.slot_rear_x + geo.slot_length, geo.slot_height - (s - geo.slot_length)


def forward(geo: ArmGeometry, joints: ArmJoints) -> TipPose:
  """Where the gripper tip is for these joint values."""
  sx, sz = shoulder_position(geo, joints.slide)
  return TipPose(sx + geo.reach * math.cos(joints.shoulder),
                 sz + geo.reach * math.sin(joints.shoulder),
                 joints.shoulder, joints.roll)


def within_limits(geo: ArmGeometry, slide: float, shoulder: float) -> bool:
  return (geo.slide_min - EPS <= slide <= geo.slide_max + EPS
          and geo.shoulder_min - EPS <= shoulder <= geo.shoulder_max + EPS)


def clear_of_ground(geo: ArmGeometry, slide: float, shoulder: float) -> bool:
  """True if the whole arm (a straight line from shoulder to tip) is above min_height.

  The lowest point of a straight line is one of its ends, so checking both is enough.
  """
  _, sz = shoulder_position(geo, slide)
  tip_z = sz + geo.reach * math.sin(shoulder)
  return min(sz, tip_z) >= geo.min_height - EPS


def is_safe(geo: ArmGeometry, slide: float, shoulder: float) -> bool:
  """Joint values are inside their limits and keep the arm off the ground."""
  return within_limits(geo, slide, shoulder) and clear_of_ground(geo, slide, shoulder)


def solutions(geo: ArmGeometry, x: float, z: float) -> list[ArmJoints]:
  """Every safe (slide, shoulder) that puts the tip at (x, z). Roll is left at 0.

  The shoulder must sit exactly `reach` away from the target, so it is where a circle of
  that radius around the target crosses the L slot: up to two points on each leg.
  """
  r = geo.reach
  found: list[ArmJoints] = []

  # Top leg: shoulder at z = slot_height, x anywhere along the leg.
  dz = z - geo.slot_height
  if r * r - dz * dz >= -EPS:
    half = math.sqrt(max(0.0, r * r - dz * dz))
    for dx in (half, -half):
      slide = (x - dx) - geo.slot_rear_x
      if -EPS <= slide <= geo.slot_length + EPS:
        found.append(ArmJoints(min(max(slide, 0.0), geo.slot_length), math.atan2(dz, dx)))

  # Front leg: shoulder at x = front end of the top leg, going down.
  corner_x = geo.slot_rear_x + geo.slot_length
  dx = x - corner_x
  if r * r - dx * dx >= -EPS:
    half = math.sqrt(max(0.0, r * r - dx * dx))
    for up in (half, -half):
      drop = geo.slot_height - (z - up)
      if -EPS <= drop <= geo.slot_drop + EPS:
        slide = geo.slot_length + min(max(drop, 0.0), geo.slot_drop)
        found.append(ArmJoints(slide, math.atan2(up, dx)))

  unique: list[ArmJoints] = []
  for sol in found:
    if is_safe(geo, sol.slide, sol.shoulder) and not any(
        abs(sol.slide - u.slide) < 1e-6 and abs(sol.shoulder - u.shoulder) < 1e-6 for u in unique):
      unique.append(sol)
  return unique


def inverse(geo: ArmGeometry, x: float, z: float, roll: float = 0.0,
            current: ArmJoints | None = None) -> ArmJoints:
  """Joint values that put the gripper tip at (x, z). Raises Unreachable if there are none.

  When more than one works, picks the one closest to `current` (default: slide 0,
  shoulder 0), so the arm moves as little as it can.
  """
  if not (math.isfinite(x) and math.isfinite(z) and math.isfinite(roll)):
    raise Unreachable(f'target must be finite, got ({x}, {z}), roll {roll}')
  options = solutions(geo, x, z)
  if not options:
    raise Unreachable(f'gripper tip cannot reach x={x:.3f} m, z={z:.3f} m')
  cur = current or ArmJoints(0.0, 0.0)
  span = max(geo.slide_max - geo.slide_min, EPS)

  def cost(sol: ArmJoints) -> float:
    return abs(sol.slide - cur.slide) / span + abs(sol.shoulder - cur.shoulder) / math.pi

  best = min(options, key=cost)
  return ArmJoints(best.slide, best.shoulder, roll)


def reachable(geo: ArmGeometry, x: float, z: float) -> bool:
  """Can the gripper tip get to (x, z) without breaking a limit or touching the ground?"""
  return bool(solutions(geo, x, z))


def joint_names(side: str) -> tuple[str, str, str]:
  """The /arm/cmd joint names for one arm: slide, shoulder, wrist roll."""
  return f'{side}_slide', f'{side}_shoulder', f'{side}_wrist_roll'


def to_targets(side: str, joints: ArmJoints) -> dict[str, float]:
  slide, shoulder, roll = joint_names(side)
  return {slide: joints.slide, shoulder: joints.shoulder, roll: joints.roll}


def from_positions(side: str, positions: dict[str, float]) -> ArmJoints:
  slide, shoulder, roll = joint_names(side)
  return ArmJoints(positions[slide], positions[shoulder], positions.get(roll, 0.0))


GEOMETRY_KEYS = ('slot_rear_x', 'slot_height', 'slot_length', 'slot_drop', 'arm_length',
                 'gripper_length', 'arm_min_height')


def geometry_from_config(params: dict, side: str) -> ArmGeometry:
  """Build one arm's ArmGeometry from config/arm.yaml's arm_node parameters.

  The slide and shoulder limits are that side's entries in arm_min / arm_max, so each
  limit is written down once.
  """
  names = list(params['arm_joint_names'])
  slide, shoulder, _ = joint_names(side)
  for name in (slide, shoulder):
    if name not in names:
      raise ValueError(f'arm_joint_names has no {name}')
  lo = dict(zip(names, params['arm_min']))
  hi = dict(zip(names, params['arm_max']))
  return ArmGeometry(params['slot_rear_x'], params['slot_height'], params['slot_length'],
                     params['slot_drop'], params['arm_length'], params['gripper_length'],
                     lo[slide], hi[slide], lo[shoulder], hi[shoulder], params['arm_min_height'])


def urdf_joint_values(geo: ArmGeometry, side: str, joints: ArmJoints) -> dict[str, float]:
  """The URDF's joint values for one arm (for /joint_states and the robot model).

  The URDF cannot bend a joint around the L's corner, so it draws <side>_slide as two
  straight joints: <side>_slide_x along the top leg, then <side>_slide_drop down the front
  leg. Shoulder and wrist roll keep their names.
  """
  s = max(0.0, min(geo.slot_length + geo.slot_drop, joints.slide))
  _, shoulder, roll = joint_names(side)
  return {f'{side}_slide_x': min(s, geo.slot_length),
          f'{side}_slide_drop': max(0.0, s - geo.slot_length),
          shoulder: joints.shoulder, roll: joints.roll}
