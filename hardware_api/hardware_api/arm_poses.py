"""Saved arm poses ("keyframes") from config/arm_poses.yaml. No ROS imports.

A keyframe is a named pose such as `stow` or `carry`, written either as exact joint values
or as a gripper-tip point that the kinematics turns into joint values when it is used.
"""

from dataclasses import dataclass
from pathlib import Path

import yaml

from .arm_kinematics import ArmGeometry, ArmJoints, Unreachable, inverse, is_safe, solutions

DEFAULT_POSES = Path(__file__).resolve().parents[1] / 'config' / 'arm_poses.yaml'

DEFAULT_SETTINGS = {
  'approach_height': 0.09,
  'grasp_min_z': 0.03,
  'grasp_speed_scale': 0.3,
  'place_height': 0.03,
  'place_default': [0.60, 0.0],
  'close_settle_s': 0.5,
  'open_settle_s': 0.4,
  'grasp_retries': 1,
  'stowed_slide_tolerance': 0.01,
  'stowed_shoulder_tolerance': 0.05,
}


@dataclass(frozen=True)
class Keyframe:
  """One pose for one arm: exact joints, or a tip point (x, z) to solve for."""

  joints: ArmJoints | None = None
  tip: tuple[float, float] | None = None
  roll: float = 0.0

  @classmethod
  def from_dict(cls, name: str, d: dict) -> 'Keyframe':
    if ('joints' in d) == ('tip' in d):
      raise ValueError(f"pose {name}: give exactly one of 'joints' or 'tip'")
    if 'joints' in d:
      values = list(d['joints'])
      if len(values) != 3:
        raise ValueError(f'pose {name}: joints needs [slide, shoulder, wrist_roll]')
      return cls(joints=ArmJoints(*map(float, values)))
    x, z = map(float, d['tip'])
    return cls(tip=(x, z), roll=float(d.get('roll', 0.0)))

  def resolve(self, geo: ArmGeometry, current: ArmJoints | None = None) -> ArmJoints:
    """Joint values for this pose (the IK solution closest to `current` for a tip pose)."""
    if self.joints is not None:
      if not is_safe(geo, self.joints.slide, self.joints.shoulder):
        raise Unreachable('pose joints break a limit or touch the ground')
      return self.joints
    return inverse(geo, self.tip[0], self.tip[1], roll=self.roll, current=current)


class PoseBook:
  """All keyframes, per arm side, plus the template settings."""

  def __init__(self, data: dict, sides: list[str]):
    self.sides = list(sides)
    self.settings = {**DEFAULT_SETTINGS, **(data.get('settings') or {})}
    self._poses: dict[str, dict[str, Keyframe]] = {}
    for name, entry in (data.get('poses') or {}).items():
      shared = {k: v for k, v in entry.items() if k not in self.sides}
      per_side = {}
      for side in self.sides:
        d = entry.get(side) or shared
        if not d:
          raise ValueError(f'pose {name} has nothing for the {side} arm')
        per_side[side] = Keyframe.from_dict(name, d)
      self._poses[name] = per_side

  @classmethod
  def load(cls, path: Path | str = DEFAULT_POSES, sides=('left', 'right')) -> 'PoseBook':
    return cls(yaml.safe_load(Path(path).read_text()) or {}, list(sides))

  @property
  def names(self) -> list[str]:
    return list(self._poses)

  def keyframe(self, name: str, side: str) -> Keyframe:
    if name not in self._poses:
      raise KeyError(f"no pose named '{name}' (have {', '.join(self._poses)})")
    return self._poses[name][side]

  def resolve(self, name: str, side: str, geo: ArmGeometry,
              current: ArmJoints | None = None) -> ArmJoints:
    return self.keyframe(name, side).resolve(geo, current)

  def problems(self, geometries: dict[str, ArmGeometry]) -> list[str]:
    """Poses that a given arm cannot reach safely (empty when every pose is fine)."""
    out = []
    for name in self._poses:
      for side, geo in geometries.items():
        kf = self.keyframe(name, side)
        if kf.joints is not None:
          ok = is_safe(geo, kf.joints.slide, kf.joints.shoulder)
        else:
          ok = bool(solutions(geo, *kf.tip))
        if not ok:
          out.append(f'{side} {name}')
    return out

  def is_at(self, name: str, side: str, geo: ArmGeometry, joints: ArmJoints) -> bool:
    """True if `joints` is within the stowed tolerances of pose `name`."""
    try:
      want = self.resolve(name, side, geo, current=joints)
    except Unreachable:
      return False
    return (abs(want.slide - joints.slide) <= self.settings['stowed_slide_tolerance']
            and abs(want.shoulder - joints.shoulder) <= self.settings['stowed_shoulder_tolerance'])
