"""Action templates: the step-by-step recipes for pick, place, hand over, crush and stow.

No ROS imports. A template fixes the ORDER of the steps (open, reach above, go down
slowly, close, check, lift, ...); the kinematics fills in the NUMBERS for the object in
front of the robot; saved poses (config/arm_poses.yaml) give the fixed spots such as
`carry` and `stow`.

SequenceRunner plays one template without blocking: call step() every control tick
until it returns SUCCEEDED or FAILED. It only talks to the arm through the small ArmIO
interface below, so the same templates run inside arm_node (on an ArmCore) or in a skill
process, and in tests on a fake.

The `stage` string while running matches the skills' feedback: reaching, closing,
checking, lifting, moving, opening, dropping, crushing.
"""

import time
from abc import ABC, abstractmethod
from dataclasses import dataclass

from .arm_kinematics import ArmGeometry, reachable

RUNNING, SUCCEEDED, FAILED = 'running', 'succeeded', 'failed'

# Failure reasons (on top of the ArmCore move reasons such as unreachable, blocked).
GRASP_FAILED = 'grasp_failed'        # closed on nothing, after every retry
GRIPPER_FAILED = 'gripper_failed'    # the gripper command itself failed
NOT_STOWED = 'arm_not_stowed'        # the crusher would run with an arm out
CRUSHER_UNSAFE = 'crusher_unsafe'    # the crusher's interlocks refused to start
CRUSHER_ABORTED = 'crusher_aborted'  # a switch opened mid-cycle, or it was stopped
TIMEOUT = 'timeout'
CANCELED = 'canceled'


class ArmIO(ABC):
  """What a template needs from the arm. ArmCore has all of these."""

  @abstractmethod
  def move_pose(self, name: str, sides=None, speed_scale: float = 1.0) -> tuple[bool, str]: ...

  @abstractmethod
  def move_tip(self, side: str, x: float, z: float, roll=None,
               speed_scale: float = 1.0) -> tuple[bool, str]: ...

  @abstractmethod
  def moving(self) -> bool: ...

  @abstractmethod
  def move_result(self) -> str:
    """'' after a good move, otherwise why it ended."""

  @abstractmethod
  def set_gripper(self, side: str, closed: bool) -> bool: ...

  @abstractmethod
  def holding(self, side: str) -> bool | None:
    """True/False if the gripper can sense an object, None if it cannot tell."""

  @abstractmethod
  def is_stowed(self) -> bool: ...

  @abstractmethod
  def hold(self) -> None: ...


class CrusherIO(ABC):
  """What the crush template needs from the crusher (the skills' HardwareClient fits)."""

  @abstractmethod
  def run_crusher(self) -> tuple[bool, str]: ...

  @abstractmethod
  def crusher_status(self) -> tuple[bool, str]:
    """(running, result): result is complete, aborted: ..., refused: ..., running."""

  @abstractmethod
  def stop_crusher(self) -> None: ...


# ---- steps ----------------------------------------------------------------------------
# Each step has start(run) and poll(run). poll returns None to keep going, '' when done,
# or a failure reason.


@dataclass
class MovePose:
  name: str
  sides: object = None  # one side, a list, or None for both arms
  speed: float = 1.0
  stage: str = 'moving'

  def start(self, run):
    ok, why = run.arm.move_pose(self.name, self.sides, self.speed)
    return None if ok else why

  def poll(self, run):
    return None if run.arm.moving() else run.arm.move_result()


@dataclass
class MoveTip:
  side: str
  x: float
  z: float
  speed: float = 1.0
  stage: str = 'reaching'

  def start(self, run):
    ok, why = run.arm.move_tip(self.side, self.x, self.z, None, self.speed)
    return None if ok else why

  def poll(self, run):
    return None if run.arm.moving() else run.arm.move_result()


@dataclass
class Gripper:
  side: str
  closed: bool
  settle_s: float = 0.0
  stage: str = 'closing'

  def start(self, run):
    return None if run.arm.set_gripper(self.side, self.closed) else GRIPPER_FAILED

  def poll(self, run):
    return None if run.elapsed() < self.settle_s else ''


@dataclass
class Wait:
  seconds: float
  stage: str = 'waiting'

  def start(self, run):
    return None

  def poll(self, run):
    return None if run.elapsed() < self.seconds else ''


@dataclass
class CheckHolding:
  """Did the gripper close on something? If not, jump to `fail_goto` (or fail)."""

  side: str
  fail_goto: str = ''
  stage: str = 'checking'

  def start(self, run):
    return None

  def poll(self, run):
    held = run.arm.holding(self.side)
    record = getattr(run.arm, 'record_grasp', None)
    if record is not None:  # log the grasp result for training (ArmCore)
      record(self.side, held)
    if held is None:   # no finger switch fitted: we cannot tell, so carry on
      run.notes.append(f'{self.side} gripper cannot sense objects; assumed held')
      return ''
    if held:
      return ''
    if self.fail_goto:
      run.jump(self.fail_goto)
      return ''
    return GRASP_FAILED


@dataclass
class Label:
  name: str
  stage: str = ''

  def start(self, run):
    return None

  def poll(self, run):
    return ''


@dataclass
class Goto:
  """Jump back to a Label, at most max_times; after that, fail with fail_reason."""

  label: str
  max_times: int
  fail_reason: str
  stage: str = ''

  def start(self, run):
    return None

  def poll(self, run):
    key = id(self)
    if run.counts.get(key, 0) >= self.max_times:
      return self.fail_reason
    run.counts[key] = run.counts.get(key, 0) + 1
    run.jump(self.label)
    return ''


@dataclass
class End:
  """Finish the template successfully here (steps after it are only reached by a jump)."""

  stage: str = ''

  def start(self, run):
    return None

  def poll(self, run):
    run.finish()
    return ''


@dataclass
class RequireStowed:
  stage: str = 'checking'

  def start(self, run):
    return None

  def poll(self, run):
    return '' if run.arm.is_stowed() else NOT_STOWED


@dataclass
class RunCrusher:
  stage: str = 'crushing'

  def start(self, run):
    if run.crusher is None:
      return CRUSHER_UNSAFE
    if not run.arm.is_stowed():   # checked again right before the motor can start
      return NOT_STOWED
    ok, _ = run.crusher.run_crusher()
    return None if ok else CRUSHER_UNSAFE

  def poll(self, run):
    running, result = run.crusher.crusher_status()
    if running:
      return None
    return '' if result == 'complete' else CRUSHER_ABORTED


# ---- runner ---------------------------------------------------------------------------


class SequenceRunner:
  """Plays one template. step() at the control rate; done when status != RUNNING."""

  def __init__(self, arm: ArmIO, steps: list, crusher: CrusherIO | None = None,
               timeout_s: float = 0.0, clock=time.monotonic):
    self.arm = arm
    self.crusher = crusher
    self.steps = list(steps)
    self.status = RUNNING
    self.reason = ''
    self.notes: list[str] = []
    self.counts: dict[int, int] = {}
    self._clock = clock
    self._timeout = timeout_s
    self._began = clock()
    self._index = 0
    self._started = False
    self._step_t0 = 0.0
    self._jumped = False

  @property
  def stage(self) -> str:
    if self.status != RUNNING or self._index >= len(self.steps):
      return ''
    return self.steps[self._index].stage

  def elapsed(self) -> float:
    """Seconds since the current step started."""
    return self._clock() - self._step_t0

  def jump(self, label: str) -> None:
    for i, s in enumerate(self.steps):
      if isinstance(s, Label) and s.name == label:
        self._index, self._started, self._jumped = i, False, True
        return
    raise KeyError(f'no label {label}')

  def finish(self) -> None:
    self._index, self._jumped = len(self.steps), True

  def cancel(self) -> None:
    if self.status == RUNNING:
      self._fail(CANCELED)

  def _fail(self, reason: str) -> None:
    self.arm.hold()
    if self.crusher is not None and isinstance(self.steps[min(self._index, len(self.steps) - 1)], RunCrusher):
      self.crusher.stop_crusher()
    self.status, self.reason = FAILED, reason

  def step(self) -> str:
    """Advance as far as possible this tick. Returns the status."""
    for _ in range(len(self.steps) + 2):  # several instant steps can finish in one tick
      if self.status != RUNNING:
        return self.status
      if self._timeout > 0.0 and self._clock() - self._began > self._timeout:
        self._fail(TIMEOUT)
        return self.status
      if self._index >= len(self.steps):
        self.status = SUCCEEDED
        return self.status
      current = self.steps[self._index]
      if not self._started:
        self._started, self._step_t0 = True, self._clock()
        why = current.start(self)
        if why:
          self._fail(why)
          return self.status
      self._jumped = False
      result = current.poll(self)
      if result is None:
        return self.status
      if result:
        self._fail(result)
        return self.status
      if not self._jumped:
        self._index += 1
        self._started = False
    return self.status


# ---- templates ------------------------------------------------------------------------


class TemplateError(ValueError):
  """The template cannot be built (e.g. the object is out of reach). .reason is the code."""

  def __init__(self, reason: str, message: str):
    super().__init__(message)
    self.reason = reason


def _need(geo: ArmGeometry, x: float, z: float, what: str) -> None:
  if not reachable(geo, x, z):
    raise TemplateError('unreachable', f'{what} at x={x:.3f}, z={z:.3f} m is out of reach')


def pick(side: str, x: float, z: float, geo: ArmGeometry, settings: dict) -> list:
  """Pick up the object whose grasp point is (x, z) in this arm's side plane.

  Open, go above it, go down slowly, close, check the grip. On a miss: open, back up and
  try again (grasp_retries times). Then lift straight up and go to `carry`.
  """
  above = z + settings['approach_height']
  gz = max(z, settings['grasp_min_z'])
  _need(geo, x, above, 'pre-grasp point')
  _need(geo, x, gz, 'grasp point')
  slow = settings['grasp_speed_scale']
  return [
    Gripper(side, False, settings['open_settle_s'], stage='reaching'),
    MoveTip(side, x, above, stage='reaching'),
    Label('descend'),
    MoveTip(side, x, gz, speed=slow, stage='reaching'),
    Gripper(side, True, settings['close_settle_s'], stage='closing'),
    CheckHolding(side, fail_goto='retry'),
    MoveTip(side, x, above, speed=slow, stage='lifting'),
    MovePose('carry', side, stage='lifting'),
    End(),
    Label('retry'),
    Gripper(side, False, settings['open_settle_s'], stage='reaching'),
    MoveTip(side, x, above, speed=slow, stage='reaching'),
    Goto('descend', int(settings['grasp_retries']), GRASP_FAILED),
  ]


def place(side: str, x: float, z: float, geo: ArmGeometry, settings: dict) -> list:
  """Put the held object down with its bottom at (x, z), then stow."""
  low = z + settings['place_height']
  above = low + settings['approach_height']
  _need(geo, x, above, 'point above the spot')
  _need(geo, x, low, 'place point')
  slow = settings['grasp_speed_scale']
  return [
    MoveTip(side, x, above, stage='moving'),
    MoveTip(side, x, low, speed=slow, stage='moving'),
    Gripper(side, False, settings['open_settle_s'], stage='opening'),
    MoveTip(side, x, above, speed=slow, stage='moving'),
    MovePose('stow', side, stage='moving'),
  ]


def handoff(side: str, settings: dict, wait_s: float = 1.0) -> list:
  """Hold the object out to a person, let go after wait_s, then stow."""
  return [
    MovePose('handoff', side, stage='moving'),
    Wait(wait_s, stage='moving'),
    Gripper(side, False, settings['open_settle_s'], stage='opening'),
    MovePose('stow', side, stage='moving'),
  ]


def crush(side: str, settings: dict, run_crusher: bool = True) -> list:
  """Drop the held object into the crusher, stow BOTH arms, then run one crush cycle.

  The crusher only starts once every arm is stowed (checked twice: as a step, and again
  right before the motor starts). Its own interlocks (door, lock, contents) still apply.
  """
  steps = [
    MovePose('crusher_drop', side, stage='dropping'),
    Gripper(side, False, settings['open_settle_s'], stage='dropping'),
    MovePose('stow', None, stage='dropping'),
    RequireStowed(stage='dropping'),
  ]
  if run_crusher:
    steps.append(RunCrusher())
  return steps


def stow() -> list:
  return [MovePose('stow', None, stage='moving')]


TEMPLATES = ('pick', 'place', 'handoff', 'crush', 'stow')
