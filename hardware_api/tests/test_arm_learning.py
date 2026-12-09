"""The trainable layer: move logs, the learned tip correction, calibration, training.

The "real arm" here is the same kinematics with planted mistakes (the slot a bit higher,
the arm a bit shorter, the shoulder's zero 1.1 degrees off, the slide belt 3% short)
plus 1 mm of measuring noise. The model only sees logs, like it will on the bench.
"""

import json
import math
import random

import pytest

import hardware_api.arm_sequences as seq
from arm_fixtures import GEOS, PARAMS, FakeClock, mock_core, run_until_still
from hardware_api import bench_arm, train_arm_model
from hardware_api.arm_kinematics import ArmJoints, inverse, reachable
from hardware_api.arm_learning import (
  MoveLog,
  TipCorrection,
  _cal_tip,
  calibrate,
  make_record,
  read_logs,
  tip_errors,
)
from hardware_api.esp32_backend import Esp32Link
from hardware_api.fake_esp32 import FakeEsp32

GEO = GEOS['left']
TRUE = {'slot_rear_x': GEO.slot_rear_x + 0.004, 'slot_height': GEO.slot_height + 0.008,
        'reach': GEO.reach - 0.006, 'shoulder_offset': 0.02, 'slide_scale': 0.97}


def real_tip(j: ArmJoints, rng=None, noise=0.001):
  x, z = _cal_tip(GEO, TRUE, j.slide, j.shoulder)
  if rng is not None:
    x, z = x + rng.gauss(0, noise), z + rng.gauss(0, noise)
  return x, z


def grid(step=0.03):
  pts = []
  for i in range(int(0.40 / step), int(0.80 / step) + 1):
    for k in range(int(0.04 / step), int(0.80 / step) + 1):
      x, z = i * step, k * step
      if reachable(GEO, x, z) and reachable(GEO, x, z + 0.04) and reachable(GEO, x, max(0.03, z - 0.04)):
        pts.append((x, z))
  return pts


def synthetic_records(seed=0, side='left'):
  rng = random.Random(seed)
  records = []
  for x, z in grid():
    j = inverse(GEO, x, z)
    r = make_record(GEO, side, 'tip', 'done', j, j, (x, z), (x, z), clock=lambda: 0.0)
    r.real_tip = list(real_tip(j, rng))
    records.append(r)
  rng.shuffle(records)
  return records


def rms(values):
  return math.sqrt(sum(v * v for v in values) / len(values))


def test_plain_kinematics_is_off_by_about_a_centimeter():
  assert 0.005 < rms(tip_errors(synthetic_records())) < 0.03


def test_correction_learns_the_planted_error():
  records = synthetic_records()
  train, test = records[: len(records) * 4 // 5], records[len(records) * 4 // 5:]
  model = TipCorrection.fit(train)
  model.enabled = True
  before, after = [], []
  # Near the floor the corrected aim can fall below the MODEL's ground line, and then the
  # ground guard refuses it (on purpose; calibrating arm.yaml fixes that), so skip those.
  for r in [r for r in test if r.target_tip[1] >= 0.08]:
    x, z = r.target_tip
    before.append(math.dist(real_tip(inverse(GEO, x, z)), (x, z)))
    aim = model.corrected_target('left', x, z)
    after.append(math.dist(real_tip(inverse(GEO, *aim)), (x, z)))
  assert rms(after) < 0.002 < rms(before)   # under 2 mm, from about a centimeter
  assert rms(after) < rms(before) / 4


def test_correction_is_off_by_default_and_capped():
  model = TipCorrection.fit(synthetic_records())
  assert not model.enabled
  assert model.corrected_target('left', 0.55, 0.3) == (0.55, 0.3)
  model.enabled = True
  assert model.corrected_target('right', 0.55, 0.3) == (0.55, 0.3)  # never trained for right
  model.weights['left'] = {'dx': [0.5] + [0.0] * 5, 'dz': [0.0] * 6}  # a broken model: 50 cm off
  x, z = model.corrected_target('left', 0.55, 0.3)
  assert math.dist((x, z), (0.55, 0.3)) == pytest.approx(model.max_shift)


def test_fit_needs_enough_varied_data():
  assert TipCorrection.fit(synthetic_records()[:5]).weights == {}
  undone = synthetic_records()
  for r in undone:
    r.result = 'blocked'
  assert TipCorrection.fit(undone).weights == {}


def test_save_and_load(tmp_path):
  model = TipCorrection.fit(synthetic_records())
  model.save(tmp_path / 'c.json')
  back = TipCorrection.load(tmp_path / 'c.json')
  assert not back.enabled and back.predict('left', 0.6, 0.3) == pytest.approx(model.predict('left', 0.6, 0.3))
  assert TipCorrection.load(tmp_path / 'c.json', enabled=True).enabled


def test_calibration_recovers_the_planted_numbers():
  cal = calibrate(GEO, synthetic_records())
  for name, value in TRUE.items():
    tol = 0.01 if name in ('shoulder_offset', 'slide_scale') else 0.003
    assert cal.values[name] == pytest.approx(value, abs=tol), name
  assert cal.after_rms < 0.002 < cal.before_rms
  s = cal.suggestions(GEO, {'left_slide': 132027.5})
  assert s['arm_length'] == pytest.approx(TRUE['reach'] - GEO.gripper_length, abs=0.003)
  assert s['arm_counts_per_unit[left_slide]'] == pytest.approx(132027.5 / 0.97, rel=0.01)
  s = cal.suggestions(GEO, homes={'left_slide': 0.0, 'left_shoulder': 0.1})
  assert s['arm_home[left_shoulder]'] == pytest.approx(0.1 + TRUE['shoulder_offset'], abs=0.01)
  with pytest.raises(ValueError):
    calibrate(GEO, synthetic_records()[:3])


# ---- in the motion core -----------------------------------------------------------


def test_every_move_is_logged(tmp_path):
  clock = FakeClock()
  log = MoveLog(tmp_path / 'moves.jsonl')
  core, _, grippers = mock_core(clock, move_log=log)
  core.move_tip('left', 0.55, 0.30)
  run_until_still(core, clock)
  core.move_pose('stow')
  run_until_still(core, clock)
  records = read_logs([log.path])
  assert [(r.side, r.kind, r.result) for r in records] == [
    ('left', 'tip', 'done'), ('left', 'pose:stow', 'done'), ('right', 'pose:stow', 'done')]
  first = records[0]
  assert first.target_tip == [0.55, 0.30] and first.fk_tip == pytest.approx([0.55, 0.30])
  assert first.measured['shoulder'] == pytest.approx(first.commanded['shoulder'])


def test_stopped_and_grasp_results_are_logged(tmp_path):
  clock = FakeClock()
  log = MoveLog(tmp_path / 'moves.jsonl')
  core, _, grippers = mock_core(clock, move_log=log)
  core.move_tip('left', 0.55, 0.30)
  clock.t += 0.3
  core.step()
  core.hold()
  grippers['left'].object_present = True
  runner = seq.SequenceRunner(core, seq.pick('left', 0.55, 0.05, GEO, core.poses.settings), clock=clock)
  while runner.step() == seq.RUNNING:
    clock.t += 0.02
    core.step()
  records = read_logs([log.path])
  assert records[0].result == 'stopped'
  assert [r.grasp for r in records if r.kind == 'grasp'] == ['held']


def test_correction_in_the_core_moves_the_aim_but_safety_still_applies(tmp_path):
  clock = FakeClock()
  model = TipCorrection.fit(synthetic_records())
  model.enabled = True
  core, _, _ = mock_core(clock, correction=model, move_log=MoveLog(tmp_path / 'm.jsonl'))
  core.move_tip('left', 0.55, 0.30)
  run_until_still(core, clock)
  rec = core.last_records[0]
  aim = model.corrected_target('left', 0.55, 0.30)
  assert rec.corrected_tip == pytest.approx(list(aim)) and rec.target_tip == [0.55, 0.30]
  assert core.tip('left') == pytest.approx(aim, abs=1e-6)          # IK went to the aim
  assert math.dist(real_tip(core.joints('left')), (0.55, 0.30)) < 0.003  # the REAL tip is on target
  # a target in the ground stays refused, correction or not
  assert not core.move_tip('left', 0.55, -0.05)[0]
  assert not core.move_to({'left_slide': 0.405, 'left_shoulder': -1.2})[0]


# ---- training script and bench ----------------------------------------------------


def test_train_script_end_to_end(tmp_path):
  logfile = tmp_path / 'moves.jsonl'
  log = MoveLog(logfile)
  for r in synthetic_records():
    log.write(r)
  lines = []
  out = tmp_path / 'corr.json'
  assert train_arm_model.main(['--logs', str(logfile), '--out', str(out)], out=lines.append) == 0
  text = '\n'.join(lines)
  assert 'left: calibration on' in text and 'held-back moves' in text and 'saved' in text
  saved = json.loads(out.read_text())
  assert saved['enabled'] is False and 'left' in saved['weights']


def test_train_script_with_no_measurements(tmp_path):
  logfile = tmp_path / 'moves.jsonl'
  logfile.write_text('')
  lines = []
  assert train_arm_model.main(['--logs', str(logfile)], out=lines.append) == 1
  assert 'nothing to learn' in lines[-1]


def test_bench_grid_records_measured_tips(tmp_path):
  clock = FakeClock(100.0)
  link = Esp32Link(FakeEsp32(clock=clock, send_ready=False))
  log = MoveLog(tmp_path / 'grid.jsonl')
  core, motors = bench_arm.build_core(PARAMS, link, clock=clock, move_log=log)
  lines = []
  bench = bench_arm.Bench(core, motors, link, sleep=clock.sleep, clock=clock, out=lines.append)
  answers = iter(['y'] + ['0.5 0.4', ''] * 100)
  args = bench_arm.build_parser().parse_args(['--fake', 'grid', 'left'])
  assert bench_arm.run(args, bench, ask=lambda _: next(answers)) == 0
  records = [r for r in read_logs([log.path]) if r.side == 'left']
  assert len(records) == len(bench_arm.grid_points(core, 'left'))
  assert records[0].real_tip == [0.5, 0.4] and records[1].real_tip is None


def test_parse_measurement():
  assert bench_arm.parse_measurement('0.553, 0.301') == (0.553, 0.301)
  assert bench_arm.parse_measurement('') is None
  assert bench_arm.parse_measurement('a b') is None
