"""ArmCore: planned moves, the enable gate, the ground guard and the tracking check."""

import pytest

from arm_fixtures import GEOS, POSES, FakeClock, mock_core, run, run_until_still, specs
from hardware_api.arm_core import (
  BLOCKED,
  FAULTED,
  NOT_ENABLED,
  STOPPED,
  TRACKING_ERROR,
  UNSAFE_PATH,
)
from hardware_api.arm_kinematics import forward, from_positions, is_safe
from hardware_api.joints import MockJointBackend


@pytest.fixture
def clock():
  return FakeClock()


def test_planned_move_reaches_the_goal_inside_the_speed_limits(clock):
  core, backend, _ = mock_core(clock)
  max_speed = {s.name: s.max_speed for s in specs()}
  ok, _ = core.move_to({'left_shoulder': 0.8, 'left_slide': 0.1})
  assert ok and core.moving()
  last = core.positions()
  while core.moving():
    clock.t += 0.02
    now = core.step()
    for name, value in now.items():
      assert abs(value - last[name]) <= max_speed[name] * 0.02 + 1e-9
    last = now
  assert core.last_result == 'done' and core.move_result() == ''
  assert backend.read_positions()['left_shoulder'] == pytest.approx(0.8)
  assert backend.read_positions()['left_slide'] == pytest.approx(0.1)


def test_move_tip_and_pose(clock):
  core, _, _ = mock_core(clock)
  assert core.move_tip('left', 0.55, 0.30)[0]
  assert run_until_still(core, clock) == 'done'
  assert core.tip('left') == pytest.approx((0.55, 0.30), abs=1e-6)
  assert core.move_pose('stow')[0]
  assert run_until_still(core, clock) == 'done'
  assert core.is_stowed()


def test_bad_requests_are_refused(clock):
  core, _, _ = mock_core(clock)
  assert core.move_tip('left', 2.0, 0.3)[1].startswith('unreachable')
  assert core.move_tip('middle', 0.5, 0.3)[1].startswith('invalid_goal')
  assert core.move_pose('dance')[1].startswith('invalid_goal')
  assert core.move_to({'elbow': 1.0})[1].startswith('invalid_goal')
  assert not core.moving()


def test_out_of_range_targets_are_clamped(clock):
  core, _, _ = mock_core(clock)
  assert core.move_to({'left_shoulder': 9.0})[0]
  run_until_still(core, clock)
  assert core.positions()['left_shoulder'] == pytest.approx(1.5708)


def test_every_planned_step_keeps_the_arm_off_the_ground(clock):
  # From slide 0 / shoulder 0, going to the bottom of the slot with the arm pointing
  # down-forward: slide and shoulder together would dip the tip; the plan must not.
  core, _, _ = mock_core(clock)
  ok, why = core.move_to({'left_slide': 0.405, 'left_shoulder': -0.3})
  assert ok, why
  while core.moving():
    clock.t += 0.02
    j = from_positions('left', core.step())
    assert is_safe(GEOS['left'], j.slide, j.shoulder)


def test_goal_in_the_ground_is_refused(clock):
  core, _, _ = mock_core(clock)
  ok, why = core.move_to({'left_slide': 0.405, 'left_shoulder': -1.2})
  assert not ok and why == UNSAFE_PATH


def test_enable_gate(clock):
  core, _, _ = mock_core(clock, require_enable=True)
  assert core.move_pose('stow') == (False, NOT_ENABLED)
  assert core.jog({'left_shoulder': 0.2}) == (False, NOT_ENABLED)
  run(core, clock, 0.5)
  assert core.positions()['left_shoulder'] == 0.0
  core.enable()
  assert core.move_pose('stow')[0]


def test_hold_stops_mid_move(clock):
  core, _, _ = mock_core(clock)
  core.move_to({'left_shoulder': 1.0})
  run(core, clock, 0.5)
  core.hold()
  where = core.positions()['left_shoulder']
  run(core, clock, 1.0)
  assert core.positions()['left_shoulder'] == pytest.approx(where)
  assert core.last_result == STOPPED and core.move_result() == STOPPED
  assert 0.0 < where < 1.0


def test_jog_slews_directly(clock):
  core, _, _ = mock_core(clock)
  assert core.jog({'left_shoulder': 0.1})[0]
  run(core, clock, 1.0)
  assert core.positions()['left_shoulder'] == pytest.approx(0.1)
  assert core.jog({'nope': 1.0})[1].startswith('invalid_goal')


class StuckBackend(MockJointBackend):
  """The left shoulder motor is jammed: its encoder never moves."""

  def read_positions(self):
    out = super().read_positions()
    out['left_shoulder'] = 0.0
    return out


def test_tracking_error_stops_the_arm_and_latches(clock):
  backend = StuckBackend({s.name: s.home for s in specs()})
  core, _, _ = mock_core(clock, backend=backend, track_tolerance={'left_shoulder': 0.05},
                         track_every=1, track_fault_reads=3)
  core.move_to({'left_shoulder': 1.0})
  run(core, clock, 3.0)
  assert core.fault.startswith(TRACKING_ERROR)
  assert not core.moving()
  # stopped where the arm really is (the jammed encoder), not where the plan was
  assert core.positions()['left_shoulder'] == 0.0
  assert core.move_pose('stow') == (False, FAULTED)
  core.enable()
  assert core.fault == '' and core.move_to({'left_slide': 0.05})[0]


def test_small_tracking_gaps_are_tolerated(clock):
  class Laggy(MockJointBackend):
    def read_positions(self):
      return {n: v * 0.98 for n, v in super().read_positions().items()}
  core, _, _ = mock_core(clock, backend=Laggy({s.name: s.home for s in specs()}),
                         track_tolerance={'left_shoulder': 0.05}, track_every=1)
  core.move_to({'left_shoulder': 1.0})
  assert run_until_still(core, clock) == 'done' and core.fault == ''


def test_guard_block_mid_move_ends_the_move(clock):
  core, _, _ = mock_core(clock)
  core.move_to({'left_shoulder': -0.5})
  run(core, clock, 0.2)
  # someone changes the ground clearance under a running move: the guard catches it
  core.geometries['left'] = GEOS['left'].__class__(**{**GEOS['left'].__dict__, 'min_height': 0.4})
  run(core, clock, 1.0)
  assert core.last_result == BLOCKED and not core.moving()
  core.geometries['left'] = GEOS['left']


def test_grippers_and_holding(clock):
  core, _, grippers = mock_core(clock)
  grippers['left'].object_present = True
  assert core.set_gripper('left', True)
  clock.t += 1.0
  assert core.holding('left') is True
  assert core.gripper_state('left').closed_command
  assert core.set_gripper('middle', True) is False
  assert core.holding('middle') is None


def test_is_stowed_needs_both_arms(clock):
  core, _, _ = mock_core(clock)
  core.move_pose('stow', 'left')
  run_until_still(core, clock)
  assert not core.is_stowed()
  core.move_pose('stow', 'right')
  run_until_still(core, clock)
  assert core.is_stowed()
  core.move_to({'left_shoulder': 0.5})
  assert not core.is_stowed()  # moving


def test_quintic_profile_works_too(clock):
  core, _, _ = mock_core(clock, profile='quintic')
  core.move_pose('carry', 'left')
  assert run_until_still(core, clock) == 'done'
  kf = POSES.keyframe('carry', 'left')
  tip = forward(GEOS['left'], core.joints('left'))
  assert (tip.x, tip.z) == pytest.approx(kf.tip, abs=1e-6)
