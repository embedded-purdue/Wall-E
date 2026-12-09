"""The arm's motion core: plans smooth moves and plays them out safely. No ROS imports.

arm_node.py and bench_arm.py both wrap one ArmCore. Each control tick (step()) it:

  1. reads where the current trajectory says every joint should be right now,
  2. hands that to the JointController, which clamps it to the joint limits, caps the
     jump per tick at the joint's max speed, and refuses any step that would take the
     arm into the ground (the ground guard),
  3. sends the result to the backend (ESP32 `A`/`P` messages, or the mock), and
  4. every few ticks reads the real encoders (`J`) and stops the arm if any joint is
     further from the plan than its tracking tolerance (a jam, a stall, a slipping belt).

Moves can be given as joint values, a gripper-tip point (the kinematics picks the joints)
or a saved pose name (config/arm_poses.yaml). Before a move starts, the whole path is
checked against the ground guard; if the straight path dips too low, it tries moving the
shoulders first or the slides first instead.

Safety gate: with require_enable (the real robot), nothing moves until enable() is called,
which an operator does after checking the arm is at its home pose. A tracking fault also
stops everything until enable() is called again.
"""

import time

from .arm_kinematics import (
  ArmGeometry,
  ArmJoints,
  Unreachable,
  forward,
  from_positions,
  inverse,
  is_safe,
  to_targets,
)
from .arm_poses import PoseBook
from .arm_trajectory import JointLimits, Trajectory, plan_safe
from .gripper import GripperBackend, GripperState
from .joints import JointBackend, JointController, JointSpec

# Reasons a move is refused or ends badly. The skills pass these on.
NOT_ENABLED = 'not_enabled'        # require_enable and enable() not called yet
FAULTED = 'faulted'                # a tracking fault is latched; call enable() to clear
UNREACHABLE = 'unreachable'        # no joint values put the tip there
UNSAFE_PATH = 'unsafe_path'        # every path tried would touch the ground
BLOCKED = 'blocked'                # the ground guard stopped the arm mid-move
TRACKING_ERROR = 'tracking_error'  # the real arm fell too far behind the plan
STOPPED = 'stopped'                # hold() during a move
INVALID = 'invalid_goal'           # unknown joint, side or pose


class ArmCore:
  """Everything the arms can do, with no ROS. Call step() at the control rate."""

  def __init__(self, backend: JointBackend, specs: list[JointSpec],
               geometries: dict[str, ArmGeometry], accels: dict[str, float],
               poses: PoseBook, grippers: dict[str, GripperBackend] | None = None,
               gripper_senses: dict[str, bool] | None = None, clock=time.monotonic,
               profile: str = 'trapezoid', require_enable: bool = False,
               track_tolerance: dict[str, float] | None = None, measure=None,
               track_every: int = 5, track_fault_reads: int = 3,
               correction=None, move_log=None):
    self._backend = backend
    self._clock = clock
    self.geometries = dict(geometries)
    self.sides = list(geometries)
    self.poses = poses
    self.profile = profile
    self.grippers = dict(grippers or {})
    self._gripper_senses = dict(gripper_senses or {})
    self.limits = {s.name: JointLimits(s.max_speed, accels[s.name]) for s in specs}
    self._specs = {s.name: s for s in specs}
    self.controller = JointController(backend, specs, clock=clock, guard=self.is_safe)
    self._groups = [[n for n in self._specs if n.endswith('_shoulder')],
                    [n for n in self._specs if n.endswith('_slide')]]
    self.enabled = not require_enable
    self.fault = ''
    self.last_result = ''
    self._traj: Trajectory | None = None
    self._t0 = 0.0
    self._tolerance = {n: t for n, t in (track_tolerance or {}).items() if t > 0.0}
    self._measure = measure or backend.read_positions
    self._track_every = max(1, track_every)
    self._track_fault_reads = max(1, track_fault_reads)
    self._ticks = 0
    self._next_kind, self._next_tips = '', {}
    self._misses: dict[str, int] = {}
    self.last_measured: dict[str, float] = {}
    # The trainable layer (arm_learning.py): a learned tip correction (off unless its
    # .enabled is set) and a dataset log of every finished move.
    self.correction = correction
    self.move_log = move_log
    self.defer_log = False      # bench_arm's grid sets this to add the measured tip first
    self.last_records: list = []
    self._move_meta: dict = {}

  # ---- state ----------------------------------------------------------------------

  def is_safe(self, positions: dict[str, float]) -> bool:
    """Every arm inside its limits and off the ground (the guard for every step)."""
    for side, geo in self.geometries.items():
      j = from_positions(side, positions)
      if not is_safe(geo, j.slide, j.shoulder):
        return False
    return True

  def positions(self) -> dict[str, float]:
    """Where every joint is being told to be right now."""
    return self.controller.commanded()

  def joints(self, side: str) -> ArmJoints:
    return from_positions(side, self.positions())

  def tip(self, side: str) -> tuple[float, float]:
    pose = forward(self.geometries[side], self.joints(side))
    return pose.x, pose.z

  def moving(self) -> bool:
    return self._traj is not None

  def move_result(self) -> str:
    """'' while moving or after a good move; otherwise why the last move ended badly."""
    return '' if self.last_result == 'done' else self.last_result

  def is_stowed(self) -> bool:
    """Every arm at the `stow` pose (within the stowed tolerances) and not moving."""
    if self.moving() or 'stow' not in self.poses.names:
      return False
    return all(self.poses.is_at('stow', side, geo, self.joints(side))
               for side, geo in self.geometries.items())

  # ---- safety gate ----------------------------------------------------------------

  def enable(self) -> tuple[bool, str]:
    """Operator says the arm is at home and clear: allow motion and clear any fault."""
    self.fault = ''
    self.enabled = True
    self._misses.clear()
    self.last_result = ''
    return True, 'arm enabled'

  def _refusal(self) -> str:
    if self.fault:
      return FAULTED
    if not self.enabled:
      return NOT_ENABLED
    return ''

  # ---- moves ----------------------------------------------------------------------

  def move_to(self, targets: dict[str, float], speed_scale: float = 1.0) -> tuple[bool, str]:
    """Plan and start a smooth move to these joint values (partial dicts are fine)."""
    refusal = self._refusal()
    if refusal:
      return False, refusal
    unknown = [n for n in targets if n not in self._specs]
    if unknown:
      return False, f'{INVALID}: unknown joint(s) {unknown}'
    goal = {n: self._specs[n].clamp(v) for n, v in targets.items()}
    start = self.positions()
    traj = plan_safe(start, goal, self.limits, guard=self.is_safe, groups=self._groups,
                     profile=self.profile, speed_scale=speed_scale)
    if traj is None:
      return False, UNSAFE_PATH
    self._traj, self._t0 = traj, self._clock()
    self.last_result = 'moving'
    moved = {side for side in self.sides if any(n.startswith(f'{side}_') for n in goal)}
    self._move_meta = {'sides': moved, 'kind': self._next_kind or 'joints', 'tips': self._next_tips}
    self._next_kind, self._next_tips = '', {}
    return True, f'moving, {traj.duration:.2f} s'

  def move_tip(self, side: str, x: float, z: float, roll: float | None = None,
               speed_scale: float = 1.0) -> tuple[bool, str]:
    """Put one gripper tip at (x, z) m in the side plane (x forward, z up from base_link)."""
    if side not in self.geometries:
      return False, f'{INVALID}: unknown side {side}'
    current = self.joints(side)
    aim_x, aim_z = x, z
    if self.correction is not None:  # learned shift, capped; IK and every safety check still run
      aim_x, aim_z = self.correction.corrected_target(side, x, z)
    try:
      j = inverse(self.geometries[side], aim_x, aim_z, roll=current.roll if roll is None else roll,
                  current=current)
    except Unreachable as exc:
      return False, f'{UNREACHABLE}: {exc}'
    self._next_kind, self._next_tips = 'tip', {side: ([x, z], [aim_x, aim_z])}
    return self.move_to(to_targets(side, j), speed_scale)

  def move_pose(self, name: str, sides: list[str] | str | None = None,
                speed_scale: float = 1.0) -> tuple[bool, str]:
    """Move one arm, a list of arms, or (None) every arm to a saved pose."""
    sides = self.sides if sides is None else ([sides] if isinstance(sides, str) else list(sides))
    targets = {}
    for side in sides:
      if side not in self.geometries:
        return False, f'{INVALID}: unknown side {side}'
      try:
        j = self.poses.resolve(name, side, self.geometries[side], current=self.joints(side))
      except KeyError as exc:
        return False, f'{INVALID}: {exc}'
      except Unreachable as exc:
        return False, f'{UNREACHABLE}: {side} {name}: {exc}'
      targets.update(to_targets(side, j))
    self._next_kind = f'pose:{name}'
    return self.move_to(targets, speed_scale)

  def jog(self, targets: dict[str, float]) -> tuple[bool, str]:
    """Old-style direct command (/arm/cmd): slew straight to the targets at max speed.

    Cancels any planned move. The ground guard still applies every tick.
    """
    refusal = self._refusal()
    if refusal:
      return False, refusal
    try:
      self.controller.command(targets)
    except KeyError as exc:
      return False, f'{INVALID}: {exc}'
    self._traj = None
    self.last_result = ''
    return True, 'jogging'

  def hold(self) -> None:
    """Stop where it is now. The RoboClaws keep holding that position."""
    if self._traj is not None:
      self.last_result = STOPPED
      self._end_move(STOPPED)
    self._traj = None
    self.controller.hold()

  # ---- grippers -------------------------------------------------------------------

  def set_gripper(self, side: str, closed: bool) -> bool:
    if side not in self.grippers:
      return False
    self.grippers[side].set_closed(closed)
    return True

  def gripper_state(self, side: str) -> GripperState | None:
    return self.grippers[side].read_state() if side in self.grippers else None

  def holding(self, side: str) -> bool | None:
    """True/False if this gripper can sense an object, None if it cannot tell."""
    if side not in self.grippers or not self._gripper_senses.get(side, False):
      return None
    return self.grippers[side].read_state().holding

  # ---- the control tick -----------------------------------------------------------

  def step(self) -> dict[str, float]:
    """One control tick. Returns the joint values sent to the backend."""
    now = self._clock()
    if self._traj is not None:
      self.controller.command(self._traj.sample(now - self._t0))
    positions = self.controller.step()
    if self._traj is not None:
      if self.controller.blocked:
        self._traj = None
        self.last_result = BLOCKED
        self._end_move(BLOCKED)
      elif now - self._t0 >= self._traj.duration and self.controller.at_target():
        self._traj = None
        self.last_result = 'done'
        self._end_move('done')
    self._ticks += 1
    if self._tolerance and self._ticks % self._track_every == 0:
      self._check_tracking(positions)
    return positions

  def _check_tracking(self, planned: dict[str, float]) -> None:
    measured = self._measure()
    self.last_measured = dict(measured)
    for name, tol in self._tolerance.items():
      if name not in measured or name not in planned:
        continue
      error = abs(measured[name] - planned[name])
      self._misses[name] = self._misses.get(name, 0) + 1 if error > tol else 0
      if self._misses[name] >= self._track_fault_reads:
        self.fault = f'{TRACKING_ERROR}: {name} is {error:.3f} off the plan (limit {tol})'
        self.last_result = TRACKING_ERROR
        if self._traj is not None:
          self._end_move(TRACKING_ERROR)
        self._traj = None
        # Stop where the arm really is, so the motors stop pushing toward the plan.
        self.controller.reset_to({n: measured[n] for n in self._tolerance if n in measured})
        return

  # ---- dataset logging --------------------------------------------------------------

  def _end_move(self, result: str) -> None:
    """Build a MoveRecord per arm that moved; write them unless defer_log is set."""
    meta, self._move_meta = self._move_meta, {}
    if self.move_log is None and not self.defer_log:
      return
    from .arm_learning import make_record
    try:
      measured_all = self._measure()
    except Exception:  # a failed encoder read must not stop the arm logic
      measured_all = {}
    self.last_records = []
    for side in sorted(meta.get('sides', ())):
      target, aim = meta.get('tips', {}).get(side, (None, None))
      measured = None
      if any(n.startswith(f'{side}_') for n in measured_all):
        merged = {**self.positions(), **measured_all}
        measured = from_positions(side, merged)
      record = make_record(self.geometries[side], side, meta.get('kind', 'joints'), result,
                           self.joints(side), measured, target, aim)
      record.corrected = bool(target and self.correction is not None and self.correction.enabled)
      self.last_records.append(record)
    if self.move_log is not None and not self.defer_log:
      for record in self.last_records:
        self.move_log.write(record)

  def record_grasp(self, side: str, held: bool | None) -> None:
    """Called by the pick template's grip check, so picks log whether they worked."""
    if self.move_log is None:
      return
    from .arm_learning import make_record
    record = make_record(self.geometries[side], side, 'grasp', 'done', self.joints(side))
    record.grasp = 'unknown' if held is None else ('held' if held else 'missed')
    self.move_log.write(record)
