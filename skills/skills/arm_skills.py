"""get_object, put_object and crush on the real arm model. No ROS imports.

Sneha's mock skills (mock_skills.py) decide whether a goal makes sense (an object name,
a location, something held, the right object). When mock_skills_node runs with
arm_mode: model, these three skills then do the real work here instead of pretending:

  get_object  turn the object's location into this robot's frame, pick the arm whose
              side plane it is in (hardware_api/arm_vision.plan_reach), and run the arm's
              `pick` template at that spot.
  put_object  `handoff` for location "user", `drop_in_crusher` for "crusher", otherwise
              `place` at the given point (or, for a named spot with no point, on the
              floor in front of the holding arm).
  crush       `drop_in_crusher` (drop it, stow both arms), then one crusher cycle.

The arm templates are planned and played by arm_node (hardware_api); this file only
asks for them through the HardwareClient and follows their progress. Call poll() every
tick until it returns an Outcome.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import yaml

from .hardware import HardwareClient
from .mock_skills import CANCELED, CRUSHER_UNSAFE, INVALID_GOAL, Outcome

# Extra failure reasons for the arm-backed skills (also in docs/wall-e-skills.txt).
OUT_OF_REACH = 'out_of_reach'    # the object is not beside an arm; drive/turn closer first
GRASP_FAILED = 'grasp_failed'    # closed on nothing, after the retry
ARM_ERROR = 'arm_error'          # anything else the arm reported (see ArmSkills.detail)

ARM_SKILLS = ('get_object', 'put_object', 'crush')
BASE_FRAME = 'base_link'
ODOM_FRAME = 'odom'


def _hardware_api_config() -> Path:
  try:
    from ament_index_python.packages import get_package_share_directory
    return Path(get_package_share_directory('hardware_api')) / 'config'
  except Exception:  # running from the source tree (tests)
    return Path(__file__).resolve().parents[2] / 'hardware_api' / 'config'


@dataclass
class ArmModel:
  """What the skills need to know about the arms (all from hardware_api's config)."""

  geometries: Dict[str, object]
  side_y: Dict[str, float]
  settings: Dict[str, float]
  lateral_tolerance: float = 0.02
  sides: List[str] = field(default_factory=list)

  @classmethod
  def from_config(cls, config_dir: Optional[Path] = None) -> 'ArmModel':
    from hardware_api.arm_kinematics import geometry_from_config
    from hardware_api.arm_poses import PoseBook
    config_dir = Path(config_dir) if config_dir else _hardware_api_config()
    p = yaml.safe_load((config_dir / 'arm.yaml').read_text())['arm_node']['ros__parameters']
    sides = list(p['arm_sides'])
    poses = PoseBook.load(config_dir / 'arm_poses.yaml', sides)
    return cls({s: geometry_from_config(p, s) for s in sides}, dict(zip(sides, p['arm_side_y'])),
               poses.settings, p.get('arm_lateral_tolerance', 0.02), sides)


class ArmSkills:
  """Runs one arm-backed skill at a time over a HardwareClient."""

  def __init__(self, hw: HardwareClient, model: ArmModel, clock=time.monotonic,
               answer_timeout_s: float = 3.0):
    self._hw = hw
    self._model = model
    self._clock = clock
    self._answer_timeout = answer_timeout_s
    self.held_side: Optional[str] = None
    self.detail = ''           # the arm's own words for the last failure, for the log
    self._phases: List[tuple] = []
    self._skill = ''
    self._waiting_since = 0.0
    self._last_id = 0
    self._crusher_before = ''
    self._crusher_seen_running = False
    self._stage = ''

  @property
  def busy(self) -> bool:
    return bool(self._phases)

  # ---- helpers ------------------------------------------------------------------

  def _to_base(self, xyz: Tuple[float, float, float], frame: str):
    """A point in base_link, or an Outcome saying why not."""
    from hardware_api.arm_vision import odom_to_base
    if frame in ('', BASE_FRAME):
      return tuple(xyz)
    if frame != ODOM_FRAME:
      self.detail = f'cannot use frame {frame!r} (only {ODOM_FRAME} or {BASE_FRAME})'
      return Outcome(False, INVALID_GOAL)
    pose = self._hw.odometry()
    if pose is None:
      self.detail = 'no odometry yet'
      return Outcome(False, ARM_ERROR)
    return odom_to_base(tuple(xyz), pose.x, pose.y, pose.yaw)

  def _reach(self, point, sides):
    from hardware_api.arm_vision import plan_reach
    m = self._model
    return plan_reach(point, {s: m.geometries[s] for s in sides}, {s: m.side_y[s] for s in sides},
                      lateral_tolerance=m.lateral_tolerance, grasp_min_z=m.settings['grasp_min_z'])

  def _out_of_reach(self, r) -> Outcome:
    self.detail = (f'{r.reason}: {r.side} arm, object {r.lateral:+.3f} m off its plane; '
                   f'turn {math.degrees(r.turn):+.0f} deg then drive {r.drive:+.2f} m and try again')
    return Outcome(False, OUT_OF_REACH)

  def _begin(self, skill: str, phases: List[tuple]) -> Optional[Outcome]:
    self._skill, self._phases, self.detail = skill, phases, ''
    return self._start_phase()

  def _start_phase(self) -> Optional[Outcome]:
    kind = self._phases[0]
    self._waiting_since = self._clock()
    if kind[0] == 'crusher':
      self._stage = 'crushing'
      status = self._hw.crusher()
      self._crusher_before = status.result if status else ''
      self._crusher_seen_running = False
      ok, why = self._hw.run_crusher()
      if not ok:
        self.detail = why
        return self._finish(Outcome(False, CRUSHER_UNSAFE))
      return None
    _, name, side, x, z, stage = kind
    self._stage = stage
    seq = self._hw.arm_sequence()
    self._last_id = seq.id if seq else 0
    ok, why = self._hw.start_arm_template(name, side, x, z)
    if not ok:
      self.detail = why
      return self._finish(Outcome(False, ARM_ERROR))
    return None

  def _finish(self, outcome: Outcome) -> Outcome:
    self._phases = []
    self._stage = ''
    return outcome

  # ---- the three skills -----------------------------------------------------------

  def start_get_object(self, location: Tuple[float, float, float], frame: str) -> Optional[Outcome]:
    """Start picking up the object at `location`. None = started; else why not."""
    point = self._to_base(location, frame)
    if isinstance(point, Outcome):
      return point
    r = self._reach(point, self._model.sides)
    if not r.ready:
      return self._out_of_reach(r)
    self._side = r.side
    return self._begin('get_object', [('template', 'pick', r.side, r.x, r.z, 'reaching')])

  def start_put_object(self, location: str, target: Optional[Tuple[float, float, float]],
                       frame: str) -> Optional[Outcome]:
    side = self.held_side or self._model.sides[0]
    self._side = side
    name = location.strip().lower()
    if name == 'user':
      return self._begin('put_object', [('template', 'handoff', side, 0.0, 0.0, 'moving')])
    if name == 'crusher':
      return self._begin('put_object', [('template', 'drop_in_crusher', side, 0.0, 0.0, 'moving')])
    if target is None:
      # A named spot with no point (bin, home): navigate_to brought us there, so set it
      # down on the floor in front of the holding arm.
      x, z = self._model.settings['place_default']
      return self._begin('put_object', [('template', 'place', side, x, z, 'moving')])
    point = self._to_base(target, frame)
    if isinstance(point, Outcome):
      return point
    r = self._reach(point, [side])
    if not r.ready:
      return self._out_of_reach(r)
    return self._begin('put_object', [('template', 'place', side, r.x, point[2], 'moving')])

  def start_crush(self) -> Optional[Outcome]:
    side = self.held_side or self._model.sides[0]
    self._side = side
    return self._begin('crush', [('template', 'drop_in_crusher', side, 0.0, 0.0, 'dropping'),
                                 ('crusher',)])

  # ---- follow ---------------------------------------------------------------------

  @property
  def stage(self) -> str:
    return self._stage

  def poll(self) -> Optional[Outcome]:
    """None while running; the Outcome once the skill is done."""
    if not self._phases:
      return None
    kind = self._phases[0]
    if kind[0] == 'crusher':
      status = self._hw.crusher()
      if status is None:
        return None
      if status.running:
        self._crusher_seen_running = True
        return None
      if not self._crusher_seen_running and status.result == self._crusher_before:
        return None  # our cycle has not shown up yet
      if status.result == 'complete':
        return self._phase_done()
      self.detail = status.result
      return self._finish(Outcome(False, CRUSHER_UNSAFE))

    seq = self._hw.arm_sequence()
    if seq is None or seq.id <= self._last_id:
      if self._clock() - self._waiting_since > self._answer_timeout:
        self.detail = 'arm_node did not answer (is it running?)'
        return self._finish(Outcome(False, ARM_ERROR))
      return None
    if seq.status == 'running':
      if seq.stage:
        self._stage = seq.stage
      return None
    if seq.status == 'succeeded':
      return self._phase_done()
    self.detail = f'{seq.template} failed: {seq.reason}'
    reason = {'grasp_failed': GRASP_FAILED, 'unreachable': OUT_OF_REACH,
              'canceled': CANCELED}.get(seq.reason, ARM_ERROR)
    return self._finish(Outcome(False, reason))

  def _phase_done(self) -> Optional[Outcome]:
    self._phases.pop(0)
    if self._phases:
      return self._start_phase()
    if self._skill == 'get_object':
      self.held_side = self._side
    else:
      self.held_side = None
    return self._finish(Outcome(True))

  def cancel(self) -> None:
    """Stop the arm (and the crusher, if this skill started it)."""
    if not self._phases:
      return
    if self._phases[0][0] == 'crusher':
      self._hw.stop_crusher()
    self._hw.hold_arm()
    self._finish(Outcome(False, CANCELED))

