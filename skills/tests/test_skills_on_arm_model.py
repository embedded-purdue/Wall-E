"""Sneha's mock skills with the REAL arm model behind get_object / put_object / crush.

ModelHardware plays arm_node's part in-process: it runs hardware_api's ArmCore and
templates (mock joints and grippers) and the real CrusherController with its arm-stowed
interlock, all on a fake clock. Only ROS is left out.
"""

import pytest

import hardware_api.arm_sequences as seq
from hardware_api.crusher import CrusherController, MockCrusherBackend
from skills import arm_skills as a
from skills.arm_skills import ArmModel, ArmSkills
from skills.fake_hardware import FakeHardware
from skills.hardware import ArmSequence, CrusherStatus
from skills.mock_skills import MockConfig, MockWorld

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'hardware_api' / 'tests'))
from arm_fixtures import FakeClock, mock_core  # noqa: E402

MODEL = ArmModel.from_config()
LEFT_CAN = (0.55, 0.27, 0.05)


class ModelHardware(FakeHardware):
  """FakeHardware whose arm and crusher are hardware_api's real model on a fake clock."""

  def __init__(self, clock, object_there=True):
    super().__init__()
    self.clock = clock
    self.core, _, self.grippers = mock_core(clock)
    for g in self.grippers.values():
      g.object_present = object_there
    self.runner = None
    self.name = ''
    self._id = 0
    self.crusher_backend = MockCrusherBackend()
    b = self.crusher_backend
    b.chamber_closed = b.hardware_lock_engaged = b.contents_ok = True
    self.crusher_ctl = CrusherController(
      b, cycle_time=2.0, clock=clock,
      extra_check=lambda: [] if self.core.is_stowed() else ['arm_not_stowed'])

  def start_arm_template(self, name, side='', x=0.0, z=0.0):   # what arm_node does
    self.calls.append(('start_arm_template', name, side, x, z))
    self._id += 1
    s = self.core.poses.settings
    geo = self.core.geometries.get(side)
    build = {'pick': lambda: seq.pick(side, x, z, geo, s), 'place': lambda: seq.place(side, x, z, geo, s),
             'handoff': lambda: seq.handoff(side, s),
             'drop_in_crusher': lambda: seq.crush(side, s, run_crusher=False), 'stow': seq.stow}[name]
    self.name = name
    self.runner = seq.SequenceRunner(self.core, build(), clock=self.clock)
    return True, 'started'

  def arm_sequence(self):
    if self.runner is None:
      return None
    r = self.runner
    return ArmSequence(self._id, self.name, r.status, r.stage, r.reason)

  def hold_arm(self):
    super().hold_arm()
    if self.runner is not None:
      self.runner.cancel()
    self.core.hold()

  def run_crusher(self):
    self.calls.append(('run_crusher',))
    return self.crusher_ctl.run()

  def stop_crusher(self):
    self.crusher_ctl.stop()

  def crusher(self):
    return CrusherStatus(self.crusher_ctl.running, self.crusher_ctl.last_result)

  def tick(self, dt=0.02):
    self.clock.t += dt
    self.core.step()
    if self.runner is not None and self.runner.status == seq.RUNNING:
      self.runner.step()
    self.crusher_ctl.step()


@pytest.fixture
def clock():
  return FakeClock()


def run_skill(world, arm, hw, skill, start, **kwargs):
  """What mock_skills_node does in arm_mode: model."""
  check = world.run(skill, dry_run=True, **kwargs)
  if not check.success:
    return check, []
  stages = []
  outcome = start()
  for _ in range(5000):
    if outcome is not None:
      break
    hw.tick()
    outcome = arm.poll()
    if arm.stage and (not stages or stages[-1] != arm.stage):
      stages.append(arm.stage)
  assert outcome is not None, 'skill never finished'
  if outcome.success:
    world.run(skill, **kwargs)
  return outcome, stages


def test_find_get_crush_tree_moves_the_real_arm(clock):
  hw = ModelHardware(clock)
  arm = ArmSkills(hw, MODEL, clock=clock)
  world = MockWorld(MockConfig(object_location=LEFT_CAN))
  assert world.run('search_for', object='can').success
  assert world.run('navigate_to', target='can', has_location=True).success

  out, stages = run_skill(world, arm, hw, 'get_object',
                          lambda: arm.start_get_object(LEFT_CAN, 'odom'), object='can', has_location=True)
  assert out.success, arm.detail
  assert stages[:3] == ['reaching', 'closing', 'lifting']
  assert world.holding == 'can' and arm.held_side == 'left'
  assert hw.core.holding('left') is True
  assert hw.core.tip('left') == pytest.approx(hw.core.poses.keyframe('carry', 'left').tip, abs=1e-6)

  out, stages = run_skill(world, arm, hw, 'crush', arm.start_crush, object='can')
  assert out.success, arm.detail
  assert stages == ['dropping', 'crushing']
  assert world.holding is None and hw.crusher_ctl.last_result == 'complete'
  assert hw.core.is_stowed()


def test_fetch_to_bin_tree(clock):
  hw = ModelHardware(clock)
  arm = ArmSkills(hw, MODEL, clock=clock)
  world = MockWorld(MockConfig(object_location=(0.55, -0.27, 0.05)))
  world.run('search_for', object='can')
  out, _ = run_skill(world, arm, hw, 'get_object', lambda: arm.start_get_object((0.55, -0.27, 0.05), 'odom'),
                     object='can', has_location=True)
  assert out.success and arm.held_side == 'right'
  world.run('navigate_to', target='bin')
  out, stages = run_skill(world, arm, hw, 'put_object', lambda: arm.start_put_object('bin', None, ''),
                          location='bin', object='can')
  assert out.success and 'opening' in stages
  assert not hw.grippers['right'].read_state().closed_command and world.holding is None


def test_grab_on_nothing_fails_and_the_tree_is_told_why(clock):
  hw = ModelHardware(clock, object_there=False)
  arm = ArmSkills(hw, MODEL, clock=clock)
  world = MockWorld(MockConfig(object_location=LEFT_CAN))
  world.run('search_for', object='can')
  out, _ = run_skill(world, arm, hw, 'get_object', lambda: arm.start_get_object(LEFT_CAN, 'odom'),
                     object='can', has_location=True)
  assert out.reason == a.GRASP_FAILED and world.holding is None


def test_mock_world_checks_still_come_first(clock):
  hw = ModelHardware(clock)
  arm = ArmSkills(hw, MODEL, clock=clock)
  world = MockWorld()
  out, _ = run_skill(world, arm, hw, 'crush', arm.start_crush, object='can')
  assert out.reason == 'not_holding'
  assert not any(c[0] == 'start_arm_template' for c in hw.calls)  # the arm never moved


def test_crusher_interlock_refuses_when_its_lock_is_open(clock):
  hw = ModelHardware(clock)
  hw.crusher_backend.hardware_lock_engaged = False
  arm = ArmSkills(hw, MODEL, clock=clock)
  arm.held_side = 'left'
  world = MockWorld()
  world.holding = 'can'
  out, _ = run_skill(world, arm, hw, 'crush', arm.start_crush, object='can')
  assert out.reason == 'crusher_unsafe' and 'hardware_lock_engaged' in arm.detail
  assert not hw.crusher_backend.running and world.holding == 'can'
