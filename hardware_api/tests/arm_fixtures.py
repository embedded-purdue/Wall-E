"""Shared helpers for the arm model tests: config, a fake clock, and ArmCore builders."""

from pathlib import Path

import yaml

from hardware_api.arm import arm_specs
from hardware_api.arm_core import ArmCore
from hardware_api.arm_kinematics import geometry_from_config
from hardware_api.arm_poses import DEFAULT_POSES, PoseBook
from hardware_api.gripper import MockGripperBackend
from hardware_api.joints import MockJointBackend

ROOT = Path(__file__).resolve().parents[1]
PARAMS = yaml.safe_load((ROOT / 'config' / 'arm.yaml').read_text())['arm_node']['ros__parameters']
SIDES = PARAMS['arm_sides']
GEOS = {side: geometry_from_config(PARAMS, side) for side in SIDES}
POSES = PoseBook.load(DEFAULT_POSES, SIDES)


class FakeClock:
  def __init__(self, t: float = 0.0):
    self.t = t

  def __call__(self):
    return self.t

  def sleep(self, dt: float) -> None:
    self.t += dt


def specs():
  p = PARAMS
  return arm_specs(p['arm_joint_names'], p['arm_min'], p['arm_max'], p['arm_max_speed'], p['arm_home'])


def accels():
  return dict(zip(PARAMS['arm_joint_names'], PARAMS['arm_max_accel']))


def mock_core(clock, backend=None, **kwargs):
  """An ArmCore on the mock backend with mock grippers (which can sense objects)."""
  backend = backend or MockJointBackend({s.name: s.home for s in specs()})
  grippers = {s: MockGripperBackend(close_time=0.2, clock=clock) for s in SIDES}
  core = ArmCore(backend, specs(), GEOS, accels(), POSES, grippers, {s: True for s in SIDES},
                 clock=clock, **kwargs)
  return core, backend, grippers


def run(core, clock, seconds, dt=0.02, runner=None):
  """Tick the core (and a runner) for `seconds` of fake time."""
  for _ in range(round(seconds / dt)):
    clock.t += dt
    core.step()
    if runner is not None:
      runner.step()


def run_until_still(core, clock, limit=30.0, dt=0.02):
  t_end = clock.t + limit
  while clock.t < t_end:
    clock.t += dt
    core.step()
    if not core.moving():
      return core.last_result
  raise AssertionError('arm never stopped moving')
