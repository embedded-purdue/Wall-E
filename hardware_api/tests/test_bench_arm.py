"""bench_arm on the pretend ESP32 with a fake clock (no hardware, no waiting)."""

import pytest

from arm_fixtures import PARAMS, FakeClock
from hardware_api import bench_arm
from hardware_api.esp32_backend import Esp32Link
from hardware_api.fake_esp32 import FakeEsp32


def make(clock):
  link = Esp32Link(FakeEsp32(clock=clock, send_ready=False))
  core, motors = bench_arm.build_core(PARAMS, link, clock=clock)
  lines = []
  bench = bench_arm.Bench(core, motors, link, sleep=clock.sleep, clock=clock, out=lines.append)
  return bench, lines


def args(*argv):
  return bench_arm.build_parser().parse_args(['--fake', *argv])


@pytest.fixture
def clock():
  return FakeClock(100.0)


def test_nothing_moves_without_confirmation(clock):
  bench, lines = make(clock)
  assert bench_arm.run(args('pose', 'stow'), bench, ask=lambda _: 'n') == 1
  assert lines == ['not moving'] and not bench.core.enabled


def test_step_logs_planned_vs_measured(clock, tmp_path):
  bench, lines = make(clock)
  out = tmp_path / 'step.csv'
  assert bench_arm.run(args('--yes', '--csv', str(out), 'step', 'left_shoulder', '0.3'), bench) == 0
  assert lines[0] == 'left_shoulder -> 0.300: done' and lines[1] == 'left_shoulder -> 0.000: done'
  assert bench.worst_gaps()['left_shoulder'] < 0.01  # the fake ESP32 is ideal
  header = out.read_text().splitlines()[0]
  assert 'left_shoulder_planned' in header and 'left_shoulder_measured' in header


def test_pose_tip_and_pick(clock):
  bench, lines = make(clock)
  assert bench_arm.run(args('--yes', 'pose', 'stow'), bench) == 0
  assert lines[0] == 'stow: done'
  bench, lines = make(clock)
  assert bench_arm.run(args('--yes', 'tip', 'left', '0.55', '0.3'), bench) == 0
  assert bench.core.tip('left') == pytest.approx((0.55, 0.3), abs=1e-3)
  bench, lines = make(clock)
  assert bench_arm.run(args('--yes', 'pick', 'left', '0.55', '0.05'), bench) == 0
  assert lines[0] == 'pick: succeeded'
  bench, lines = make(clock)
  assert bench_arm.run(args('--yes', 'pick', 'left', '1.5', '0.05'), bench) == 1


def test_grid_visits_reachable_points(clock):
  bench, lines = make(clock)
  assert bench_arm.run(args('--yes', 'grid', 'left'), bench) == 0
  assert sum('tip should be at' in line for line in lines) == len(bench_arm.grid_points(bench.core, 'left')) > 5


def test_watchdog_check_runs(clock):
  bench, lines = make(clock)
  assert bench_arm.run(args('--yes', 'watchdog', 'left_shoulder'), bench) == 0
  assert lines[-1].startswith('left_shoulder: start 0.000')
