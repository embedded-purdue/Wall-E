"""arm_skills.py on FakeHardware: which arm template each skill asks for, and the reasons."""

import pytest

from skills import arm_skills as a
from skills.arm_skills import ArmModel, ArmSkills
from skills.fake_hardware import FakeHardware
from skills.hardware import ArmSequence, CrusherStatus, Pose2D
from skills.mock_skills import CANCELED, CRUSHER_UNSAFE, INVALID_GOAL, Outcome

MODEL = ArmModel.from_config()
LEFT_CAN = (0.55, 0.27, 0.05)   # beside the left arm, in base_link (= odom at the origin)


class Clock:
  def __init__(self):
    self.t = 0.0

  def __call__(self):
    return self.t


def make(**fake):
  hw = FakeHardware()
  for k, v in fake.items():
    setattr(hw, k, v)
  clock = Clock()
  return hw, ArmSkills(hw, MODEL, clock=clock), clock


def finish(arm, clock, limit=100):
  for _ in range(limit):
    out = arm.poll()
    if out is not None:
      return out
    clock.t += 0.1
  raise AssertionError('never finished')


def templates(hw):
  return [c[1:] for c in hw.calls if c[0] == 'start_arm_template']


def test_get_object_picks_with_the_arm_beside_the_object():
  hw, arm, clock = make()
  assert arm.start_get_object(LEFT_CAN, 'odom') is None
  assert finish(arm, clock) == Outcome(True)
  (name, side, x, z), = templates(hw)
  assert (name, side) == ('pick', 'left') and (x, z) == pytest.approx((0.55, 0.05))
  assert arm.held_side == 'left'


def test_get_object_uses_odometry():
  # robot 1 m along x and turned to face +y: a can at odom (0.73, 1.55) is 0.55 ahead, 0.27 right
  hw, arm, clock = make(pose=Pose2D(1.0, 1.0, 1.5707963))
  assert arm.start_get_object((1.27, 1.55, 0.05), 'odom') is None
  assert finish(arm, clock).success
  assert templates(hw)[0][:2] == ('pick', 'right')


def test_get_object_out_of_reach_says_how_to_fix_it():
  hw, arm, _ = make()
  out = arm.start_get_object((1.2, 0.0, 0.05), 'base_link')
  assert out == Outcome(False, a.OUT_OF_REACH)
  assert 'turn' in arm.detail and 'drive' in arm.detail
  assert templates(hw) == []


def test_get_object_frame_and_odometry_problems():
  _, arm, _ = make()
  assert arm.start_get_object(LEFT_CAN, 'map') == Outcome(False, INVALID_GOAL)
  _, arm, _ = make(pose=None)
  assert arm.start_get_object(LEFT_CAN, 'odom') == Outcome(False, a.ARM_ERROR)


@pytest.mark.parametrize('arm_reason, skill_reason', [
  ('grasp_failed', a.GRASP_FAILED), ('unreachable', a.OUT_OF_REACH),
  ('canceled', CANCELED), ('tracking_error', a.ARM_ERROR), ('busy', a.ARM_ERROR)])
def test_arm_failures_map_to_skill_reasons(arm_reason, skill_reason):
  hw, arm, clock = make(arm_failures={'pick': arm_reason})
  arm.start_get_object(LEFT_CAN, 'odom')
  assert finish(arm, clock) == Outcome(False, skill_reason)
  assert arm_reason in arm.detail and arm.held_side is None


def test_no_answer_from_arm_node_times_out():
  hw, arm, clock = make(arm_answers=False)
  arm.start_get_object(LEFT_CAN, 'odom')
  assert finish(arm, clock) == Outcome(False, a.ARM_ERROR)
  assert 'did not answer' in arm.detail


def test_an_old_latched_report_is_not_mistaken_for_ours():
  hw, arm, clock = make(arm_answers=False)
  hw.sequence = ArmSequence(7, 'pick', 'succeeded', '', '')   # from an earlier pick
  hw._seq_id = 7
  arm.start_get_object(LEFT_CAN, 'odom')
  assert arm.poll() is None
  hw.sequence = ArmSequence(8, 'pick', 'running', 'closing', '')
  assert arm.poll() is None and arm.stage == 'closing'
  hw.sequence = ArmSequence(8, 'pick', 'succeeded', '', '')
  assert arm.poll() == Outcome(True)


@pytest.mark.parametrize('location, template', [('user', 'handoff'), ('crusher', 'drop_in_crusher'),
                                                ('bin', 'place')])
def test_put_object_picks_the_template_from_the_location(location, template):
  hw, arm, clock = make()
  arm.held_side = 'right'
  assert arm.start_put_object(location, None, '') is None
  assert finish(arm, clock).success and arm.held_side is None
  name, side, x, z = templates(hw)[0]
  assert (name, side) == (template, 'right')
  if template == 'place':
    assert (x, z) == tuple(MODEL.settings['place_default'])


def test_put_object_at_a_point_uses_the_holding_arm():
  hw, arm, clock = make()
  arm.held_side = 'left'
  assert arm.start_put_object('table', (0.6, 0.27, 0.1), 'base_link') is None
  assert finish(arm, clock).success
  assert templates(hw)[0] == ('place', 'left', pytest.approx(0.6), pytest.approx(0.1))
  # a spot beside the OTHER arm is out of reach for the left one
  _, arm, _ = make()
  arm.held_side = 'left'
  assert arm.start_put_object('table', (0.6, -0.27, 0.1), 'base_link') == Outcome(False, a.OUT_OF_REACH)


def test_crush_drops_then_runs_the_crusher():
  hw, arm, clock = make()
  arm.held_side = 'left'
  assert arm.start_crush() is None
  assert finish(arm, clock) == Outcome(True)
  names = [c[0] for c in hw.calls]
  assert names.index('start_arm_template') < names.index('run_crusher')
  assert templates(hw)[0][:2] == ('drop_in_crusher', 'left')


def test_crush_refused_or_aborted():
  hw, arm, clock = make(crusher_safe=False)
  arm.start_crush()
  assert finish(arm, clock) == Outcome(False, CRUSHER_UNSAFE)

  hw, arm, clock = make()
  hw.run_crusher = lambda: (True, 'started')
  hw.crusher_state = CrusherStatus(False, 'complete')   # left over from an older cycle
  arm.start_crush()
  assert arm.poll() is None                     # template done; crusher result not new yet
  hw.crusher_state = CrusherStatus(True, 'running')
  assert arm.poll() is None and arm.stage == 'crushing'
  hw.crusher_state = CrusherStatus(False, 'aborted: chamber_closed')
  assert arm.poll() == Outcome(False, CRUSHER_UNSAFE) and 'chamber' in arm.detail


def test_cancel_holds_the_arm_and_stops_the_crusher():
  hw, arm, clock = make(arm_answers=False)
  arm.start_get_object(LEFT_CAN, 'odom')
  arm.cancel()
  assert ('hold_arm',) in hw.calls and not arm.busy
  hw, arm, _ = make()
  hw.run_crusher = lambda: (True, 'started')
  hw.crusher_state = CrusherStatus(True, 'running')
  arm.start_crush()
  arm.poll()
  arm.cancel()
  assert ('stop_crusher',) in hw.calls


def test_sequence_report_parsing():
  assert ArmSequence.parse('3 pick running reaching -') == ArmSequence(3, 'pick', 'running', 'reaching', '')
  assert ArmSequence.parse('4 stow failed - not_enabled').reason == 'not_enabled'
  assert ArmSequence.parse('pick failed') is None
