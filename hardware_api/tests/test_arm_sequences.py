"""Action templates (pick, place, handoff, crush, stow) on a mock arm and crusher."""

import pytest

import hardware_api.arm_sequences as seq
from arm_fixtures import GEOS, POSES, FakeClock, mock_core
from hardware_api.crusher import CrusherController, MockCrusherBackend

S = POSES.settings


@pytest.fixture
def clock():
  return FakeClock()


def play(core, runner, clock, limit=60.0, dt=0.02):
  stages = []
  end = clock.t + limit
  while clock.t < end:
    clock.t += dt
    core.step()
    status = runner.step()
    if runner.stage and (not stages or stages[-1] != runner.stage):
      stages.append(runner.stage)
    if status != seq.RUNNING:
      return status, stages
  raise AssertionError('template never finished')


def test_pick_succeeds_and_ends_at_carry(clock):
  core, _, grippers = mock_core(clock)
  grippers['left'].object_present = True
  runner = seq.SequenceRunner(core, seq.pick('left', 0.55, 0.05, GEOS['left'], S), clock=clock)
  status, stages = play(core, runner, clock)
  assert status == seq.SUCCEEDED, runner.reason
  assert stages == ['reaching', 'closing', 'lifting']  # the check itself is instant
  assert core.holding('left') is True
  assert core.tip('left') == pytest.approx(POSES.keyframe('carry', 'left').tip, abs=1e-6)


def test_pick_retries_once_then_fails(clock):
  core, _, grippers = mock_core(clock)
  closes = []
  real = core.set_gripper
  core.set_gripper = lambda side, closed: (closes.append(closed), real(side, closed))[1]
  runner = seq.SequenceRunner(core, seq.pick('left', 0.55, 0.05, GEOS['left'], S), clock=clock)
  status, _ = play(core, runner, clock)
  assert status == seq.FAILED and runner.reason == seq.GRASP_FAILED
  assert closes.count(True) == 1 + S['grasp_retries']
  assert closes[-1] is False  # left open after the miss


def test_pick_succeeds_on_the_retry(clock):
  core, _, grippers = mock_core(clock)
  tries = []

  def close_hook(side, closed):
    if closed:
      tries.append(1)
      grippers['left'].object_present = len(tries) >= 2  # the first grab misses
    return grippers[side].set_closed(closed) or True
  core.set_gripper = close_hook
  runner = seq.SequenceRunner(core, seq.pick('left', 0.55, 0.05, GEOS['left'], S), clock=clock)
  status, _ = play(core, runner, clock)
  assert status == seq.SUCCEEDED and len(tries) == 2


def test_pick_out_of_reach_is_refused_before_moving():
  with pytest.raises(seq.TemplateError) as err:
    seq.pick('left', 1.5, 0.05, GEOS['left'], S)
  assert err.value.reason == 'unreachable'


def test_pick_without_a_finger_switch_assumes_held(clock):
  core, _, _ = mock_core(clock)
  core._gripper_senses['left'] = False
  runner = seq.SequenceRunner(core, seq.pick('left', 0.55, 0.05, GEOS['left'], S), clock=clock)
  assert play(core, runner, clock)[0] == seq.SUCCEEDED
  assert any('cannot sense' in n for n in runner.notes)


def test_place_and_handoff(clock):
  core, _, grippers = mock_core(clock)
  runner = seq.SequenceRunner(core, seq.place('left', 0.6, 0.0, GEOS['left'], S), clock=clock)
  status, stages = play(core, runner, clock)
  assert status == seq.SUCCEEDED and 'opening' in stages
  assert not grippers['left'].read_state().closed_command
  runner = seq.SequenceRunner(core, seq.handoff('right', S), clock=clock)
  assert play(core, runner, clock)[0] == seq.SUCCEEDED


class ControllerCrusher(seq.CrusherIO):
  """CrusherIO over the real CrusherController + mock backend, interlocked on the arm."""

  def __init__(self, core, clock):
    self.backend = MockCrusherBackend()
    self.backend.chamber_closed = self.backend.hardware_lock_engaged = self.backend.contents_ok = True
    self.ctl = CrusherController(self.backend, cycle_time=2.0, clock=clock,
                                 extra_check=lambda: [] if core.is_stowed() else ['arm_not_stowed'])

  def run_crusher(self):
    return self.ctl.run()

  def crusher_status(self):
    self.ctl.step()
    return self.ctl.running, self.ctl.last_result

  def stop_crusher(self):
    self.ctl.stop()


def test_crush_drops_stows_then_crushes(clock):
  core, _, _ = mock_core(clock)
  crusher = ControllerCrusher(core, clock)
  runner = seq.SequenceRunner(core, seq.crush('left', S), crusher=crusher, clock=clock)
  status, stages = play(core, runner, clock)
  assert status == seq.SUCCEEDED, runner.reason
  assert stages == ['dropping', 'crushing']
  assert crusher.ctl.last_result == 'complete' and core.is_stowed()


def test_crush_refused_by_crusher_interlock(clock):
  core, _, _ = mock_core(clock)
  crusher = ControllerCrusher(core, clock)
  crusher.backend.hardware_lock_engaged = False
  runner = seq.SequenceRunner(core, seq.crush('left', S), crusher=crusher, clock=clock)
  status, _ = play(core, runner, clock)
  assert status == seq.FAILED and runner.reason == seq.CRUSHER_UNSAFE
  assert not crusher.backend.running


def test_crush_aborts_when_a_switch_opens(clock):
  core, _, _ = mock_core(clock)
  crusher = ControllerCrusher(core, clock)
  runner = seq.SequenceRunner(core, seq.crush('left', S), crusher=crusher, clock=clock)
  while runner.stage != 'crushing':
    clock.t += 0.02
    core.step()
    runner.step()
  crusher.backend.chamber_closed = False
  status, _ = play(core, runner, clock)
  assert status == seq.FAILED and runner.reason == seq.CRUSHER_ABORTED
  assert not crusher.backend.running


def test_crusher_never_starts_with_an_arm_out(clock):
  core, _, _ = mock_core(clock)
  crusher = ControllerCrusher(core, clock)
  runner = seq.SequenceRunner(core, [seq.RunCrusher()], crusher=crusher, clock=clock)
  assert play(core, runner, clock)[0] == seq.FAILED
  assert runner.reason == seq.NOT_STOWED and not crusher.backend.running
  # and the crusher's own check says the same if someone calls it directly
  assert crusher.ctl.run() == (False, 'refused: arm_not_stowed')


def test_drop_in_crusher_without_running_it(clock):
  core, _, _ = mock_core(clock)
  steps = seq.crush('right', S, run_crusher=False)
  assert not any(isinstance(s, seq.RunCrusher) for s in steps)
  assert play(core, seq.SequenceRunner(core, steps, clock=clock), clock)[0] == seq.SUCCEEDED


def test_cancel_and_timeout_hold_the_arm(clock):
  core, _, _ = mock_core(clock)
  runner = seq.SequenceRunner(core, seq.stow(), clock=clock)
  for _ in range(10):
    clock.t += 0.02
    core.step()
    runner.step()
  runner.cancel()
  assert runner.status == seq.FAILED and runner.reason == seq.CANCELED and not core.moving()
  runner = seq.SequenceRunner(core, seq.stow(), timeout_s=0.3, clock=clock)
  status, _ = play(core, runner, clock)
  assert status == seq.FAILED and runner.reason == seq.TIMEOUT and not core.moving()


def test_a_refused_move_fails_the_template(clock):
  core, _, _ = mock_core(clock, require_enable=True)
  runner = seq.SequenceRunner(core, seq.stow(), clock=clock)
  assert play(core, runner, clock)[0] == seq.FAILED and runner.reason == 'not_enabled'
