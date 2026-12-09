"""Read urdf/wall_e.urdf and work out where any frame is. No ROS imports.

A small stand-in for TF (ROS's frame tracker) so plain Python code and tests can ask
"where is camera_optical_frame in base_link, with the head turned this much?" straight
from the robot model file. It handles fixed, revolute, continuous and prismatic joints,
which is everything wall_e.urdf uses.

A transform here is a 4x4 matrix (rotation plus offset) stored as nested lists.
"""

import math
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

DEFAULT_URDF = Path(__file__).resolve().parents[1] / 'urdf' / 'wall_e.urdf'

Matrix = list[list[float]]


def _identity() -> Matrix:
  return [[1.0 if r == c else 0.0 for c in range(4)] for r in range(4)]


def _matmul(a: Matrix, b: Matrix) -> Matrix:
  return [[sum(a[r][k] * b[k][c] for k in range(4)) for c in range(4)] for r in range(4)]


def _rpy(roll: float, pitch: float, yaw: float) -> Matrix:
  """URDF rpy: rotate about fixed x, then y, then z (R = Rz * Ry * Rx)."""
  cr, sr = math.cos(roll), math.sin(roll)
  cp, sp = math.cos(pitch), math.sin(pitch)
  cy, sy = math.cos(yaw), math.sin(yaw)
  return [
    [cy * cp, cy * sp * sr - sy * cr, cy * sp * cr + sy * sr, 0.0],
    [sy * cp, sy * sp * sr + cy * cr, sy * sp * cr - cy * sr, 0.0],
    [-sp, cp * sr, cp * cr, 0.0],
    [0.0, 0.0, 0.0, 1.0],
  ]


def _axis_angle(axis: tuple[float, float, float], angle: float) -> Matrix:
  x, y, z = axis
  n = math.sqrt(x * x + y * y + z * z)
  x, y, z = x / n, y / n, z / n
  c, s, t = math.cos(angle), math.sin(angle), 1.0 - math.cos(angle)
  return [
    [t * x * x + c, t * x * y - s * z, t * x * z + s * y, 0.0],
    [t * x * y + s * z, t * y * y + c, t * y * z - s * x, 0.0],
    [t * x * z - s * y, t * y * z + s * x, t * z * z + c, 0.0],
    [0.0, 0.0, 0.0, 1.0],
  ]


def _translate(x: float, y: float, z: float) -> Matrix:
  m = _identity()
  m[0][3], m[1][3], m[2][3] = x, y, z
  return m


def apply(m: Matrix, point: tuple[float, float, float]) -> tuple[float, float, float]:
  """Move a point by transform m."""
  x, y, z = point
  return tuple(m[r][0] * x + m[r][1] * y + m[r][2] * z + m[r][3] for r in range(3))


def _floats(text: str | None, default: str) -> tuple[float, ...]:
  return tuple(float(v) for v in (text or default).split())


@dataclass(frozen=True)
class UrdfJoint:
  name: str
  kind: str          # fixed, revolute, continuous, prismatic
  parent: str
  child: str
  origin: Matrix
  axis: tuple[float, float, float]
  lower: float
  upper: float


class UrdfModel:
  """The joints of one URDF and forward kinematics over them."""

  def __init__(self, path: Path | str = DEFAULT_URDF):
    root = ET.parse(path).getroot()
    self.joints: dict[str, UrdfJoint] = {}
    self._by_child: dict[str, UrdfJoint] = {}
    for el in root.findall('joint'):
      origin = el.find('origin')
      xyz = _floats(origin.get('xyz') if origin is not None else None, '0 0 0')
      rpy = _floats(origin.get('rpy') if origin is not None else None, '0 0 0')
      axis_el = el.find('axis')
      axis = _floats(axis_el.get('xyz') if axis_el is not None else None, '1 0 0')
      limit = el.find('limit')
      lower = float(limit.get('lower', '0')) if limit is not None else 0.0
      upper = float(limit.get('upper', '0')) if limit is not None else 0.0
      joint = UrdfJoint(el.get('name'), el.get('type'), el.find('parent').get('link'),
                        el.find('child').get('link'), _matmul(_translate(*xyz), _rpy(*rpy)),
                        axis, lower, upper)
      self.joints[joint.name] = joint
      self._by_child[joint.child] = joint

  def chain(self, link: str) -> list[UrdfJoint]:
    """Joints from the root down to `link`, root first."""
    out = []
    while link in self._by_child:
      joint = self._by_child[link]
      out.append(joint)
      link = joint.parent
    return list(reversed(out))

  def transform(self, target: str, positions: dict[str, float] | None = None,
                base: str = 'base_link') -> Matrix:
    """Pose of frame `target` in frame `base`, for these joint values (missing = 0)."""
    positions = positions or {}
    m = _identity()
    if target == base:
      return m
    chain = self.chain(target)
    starts = [i for i, joint in enumerate(chain) if joint.parent == base]
    if not starts:
      raise ValueError(f'{target} is not below {base} in the URDF')
    for joint in chain[starts[0]:]:
      m = _matmul(m, joint.origin)
      value = positions.get(joint.name, 0.0)
      if joint.kind in ('revolute', 'continuous'):
        m = _matmul(m, _axis_angle(joint.axis, value))
      elif joint.kind == 'prismatic':
        ax = joint.axis
        n = math.sqrt(sum(a * a for a in ax))
        m = _matmul(m, _translate(*(a / n * value for a in ax)))
    return m

  def point(self, target: str, positions: dict[str, float] | None = None,
            base: str = 'base_link') -> tuple[float, float, float]:
    """Origin of frame `target`, in frame `base`."""
    return apply(self.transform(target, positions, base), (0.0, 0.0, 0.0))
