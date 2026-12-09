"""The error charts: the numbers behind them always, the pictures when matplotlib is installed.

bench_sessions() fakes five bench sessions on a "real arm" with planted mistakes (the same
one as test_arm_learning): sessions 1 and 2 run plain kinematics, then from session 3 on
the correction (trained on every earlier session) is switched on, like we would do on the
bench. The charts should show the real error dropping from about 1.5 cm to about 2 mm.
"""

import math
import random

import pytest

from arm_fixtures import GEOS
from hardware_api import plot_arm_errors as pae
from hardware_api.arm_kinematics import Unreachable, inverse
from hardware_api.arm_learning import TipCorrection, make_record
from test_arm_learning import grid, real_tip


def bench_sessions(sessions=5, correct_from=3, seed=1, side='left'):
  rng = random.Random(seed)
  geo = GEOS[side]
  points = [p for p in grid(0.06) if p[1] >= 0.08]
  records = []
  for s in range(1, sessions + 1):
    name = f'2027-01-{s * 6:02d} 15:00'
    model = TipCorrection.fit(records)
    model.enabled = s >= correct_from
    for n, (x, z) in enumerate(points):
      aim = model.corrected_target(side, x, z)
      try:
        j = inverse(geo, *aim)
      except Unreachable:
        continue
      r = make_record(geo, side, 'tip', 'done', j, j, (x, z), aim,
                      clock=lambda: s * 6 * 86400.0 + n)
      r.real_tip = list(real_tip(j, rng))
      r.session, r.corrected = name, model.enabled
      records.append(r)
  return records


def test_sessions_group_in_time_order_and_fall_back_to_the_day():
  records = bench_sessions()
  names = [name for name, _ in pae.by_session(records)]
  assert names == sorted(names) and len(names) == 5
  records[0].session = ''
  assert pae.session_of(records[0]) == __import__('time').strftime(
      '%Y-%m-%d', __import__('time').localtime(records[0].time))


def test_session_table_shows_the_error_dropping():
  rows = pae.session_table(bench_sessions(), {'left': GEOS['left']})
  assert len(rows) == 5
  assert math.isnan(rows[0].correction_mm) and math.isnan(rows[0].calibrated_mm)
  # plain kinematics: about a centimeter or more, both sessions
  assert rows[0].landed_mm > 8 and rows[1].landed_mm > 8
  # correction switched on: what really happened falls under 3 mm
  assert all(r.landed_mm < 3 for r in rows[2:])
  assert all(r.corrected == r.moves for r in rows[2:]) and rows[0].corrected == 0
  # the held-out model numbers predict that: small from session 2 on
  assert all(r.correction_mm < 3 and r.calibrated_mm < 3 for r in rows[1:])


def test_held_out_map_is_better_than_plain():
  plain_only = bench_sessions(correct_from=99)
  held = pae.held_out_correction(plain_only)
  assert len(held) == len(pae.usable(plain_only))
  before = pae._rms([pae.plain_error(r) for r, _ in held])
  after = pae._rms([e for _, e in held])
  assert after < before / 4
  grid_ = pae.error_grid([(*r.fk_tip, e) for r, e in held])
  assert sum(n for _, n in grid_.values()) == len(held)


def test_reach_cloud_stays_above_the_floor():
  pts = pae.reach_cloud(GEOS['left'], steps=10)
  assert pts and all(z >= GEOS['left'].min_height for _, z in pts)


def test_report_files(tmp_path):
  pytest.importorskip('matplotlib')
  rows = pae.make_report(bench_sessions(), {'left': GEOS['left']}, tmp_path)
  for name in ('error_by_session.png', 'aim_vs_landed.png', 'error_map.png', 'sessions.csv', 'report.html'):
    assert (tmp_path / name).stat().st_size > 0, name
  assert (tmp_path / 'error_by_session.png').read_bytes()[:4] == b'\x89PNG'
  assert 'error_by_session.png' in (tmp_path / 'report.html').read_text()
  assert len((tmp_path / 'sessions.csv').read_text().splitlines()) == len(rows) + 1


def test_report_refuses_empty_logs_and_unknown_session(tmp_path):
  with pytest.raises(ValueError):
    pae.make_report([], {'left': GEOS['left']}, tmp_path)
  pytest.importorskip('matplotlib')
  with pytest.raises(ValueError):
    pae.make_report(bench_sessions(), {'left': GEOS['left']}, tmp_path, session='nope')


def test_main_reads_logs(tmp_path):
  pytest.importorskip('matplotlib')
  log = tmp_path / 'moves.jsonl'
  from hardware_api.arm_learning import MoveLog
  ml = MoveLog(log)
  for r in bench_sessions(sessions=3):
    ml.write(r)
  lines = []
  assert pae.main(['--logs', str(log), '--out', str(tmp_path / 'rep')], out=lines.append) == 0
  assert (tmp_path / 'rep' / 'report.html').exists()
  assert len(lines) == 4
  assert pae.main(['--logs', str(tmp_path / 'missing.jsonl'), '--out', str(tmp_path / 'r2')],
                  out=lines.append) == 1


def test_train_arm_model_can_plot_too(tmp_path):
  pytest.importorskip('matplotlib')
  from hardware_api import train_arm_model
  from hardware_api.arm_learning import MoveLog
  log = tmp_path / 'moves.jsonl'
  ml = MoveLog(log)
  for r in bench_sessions(sessions=2):
    ml.write(r)
  lines = []
  assert train_arm_model.main(['--logs', str(log), '--out', str(tmp_path / 'c.json'),
                               '--plot', str(tmp_path / 'charts')], out=lines.append) == 0
  assert (tmp_path / 'charts' / 'error_map.png').exists()
  assert any(line.startswith('charts:') for line in lines)
