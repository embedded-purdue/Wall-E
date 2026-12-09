"""Train the arm's learned tip correction and fit the arm.yaml numbers from move logs.

  python3 -m hardware_api.train_arm_model --logs logs/arm_moves.jsonl
  python3 -m hardware_api.train_arm_model --logs a.jsonl b.jsonl --out config/arm_correction.json

The logs come from bench_arm (--log FILE, and the grid test asks for the measured tip)
or from arm_node (arm_log_file). Only moves with a measured tip (real_tip) teach anything.

It prints, for the data it was given:
  - how far off the plain kinematics is (the error before any correction),
  - suggested arm.yaml numbers from the calibration fit, and how much they would help,
  - how far off it would be with the learned correction, checked on moves the model did
    NOT train on (every 5th move is held back), so the number is honest.
It saves the correction to --out. It is only used when arm_correction_enabled is true.
"""

import argparse
import math
import statistics
import sys
from pathlib import Path

import yaml

from .arm_kinematics import geometry_from_config
from .arm_learning import TipCorrection, calibrate, read_logs

ROOT = Path(__file__).resolve().parents[1]


def _rms(values):
  return math.sqrt(statistics.fmean(v * v for v in values)) if values else float('nan')


def held_out_errors(records, degree, max_shift):
  """Train on 4 of every 5 measured moves, report errors on the 5th (cross-check)."""
  measured = [r for r in records if r.real_tip and r.fk_tip and r.result == 'done']
  test = measured[4::5]
  train = [r for i, r in enumerate(measured) if i % 5 != 4]
  model = TipCorrection.fit(train, degree=degree, max_shift=max_shift)
  before, after = [], []
  for r in test:
    want = r.fk_tip
    before.append(math.hypot(r.real_tip[0] - want[0], r.real_tip[1] - want[1]))
    dx, dz = model.predict(r.side, *want)
    shift = math.hypot(dx, dz)
    if shift > max_shift:
      dx, dz = dx * max_shift / shift, dz * max_shift / shift
    after.append(math.hypot(r.real_tip[0] - dx - want[0], r.real_tip[1] - dz - want[1]))
  return before, after, len(train)


def main(argv=None, out=print) -> int:
  ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
  ap.add_argument('--logs', nargs='+', required=True, help='move log files (JSON lines)')
  ap.add_argument('--config', default=str(ROOT / 'config' / 'arm.yaml'))
  ap.add_argument('--out', default=str(ROOT / 'config' / 'arm_correction.json'))
  ap.add_argument('--degree', type=int, default=2, help='polynomial degree (1 = planes, 2 = gentle curves)')
  ap.add_argument('--max-shift', type=float, default=0.03, help='cap on the correction, m')
  ap.add_argument('--plot', metavar='DIR', help='also save the error charts and report.html '
                  'into DIR (needs matplotlib; same as plot_arm_errors)')
  args = ap.parse_args(argv)

  params = yaml.safe_load(Path(args.config).read_text())['arm_node']['ros__parameters']
  records = read_logs(args.logs)
  measured = [r for r in records if r.real_tip]
  grasps = [r.grasp for r in records if r.grasp]
  out(f'{len(records)} moves logged, {len(measured)} with a measured tip, '
      f'{grasps.count("held")}/{len(grasps)} grasps held')
  if not measured:
    out('nothing to learn from yet: run bench_arm grid --log FILE and type in the measured tips')
    return 1

  for side in params['arm_sides']:
    side_recs = [r for r in measured if r.side == side]
    if len(side_recs) < 10:
      out(f'{side}: only {len(side_recs)} measured moves, skipping calibration (want 10+)')
      continue
    geo = geometry_from_config(params, side)
    cal = calibrate(geo, side_recs)
    cpu = dict(zip(params['arm_motor_joints'], params['arm_counts_per_unit']))
    out(f'{side}: calibration on {cal.samples} moves: RMS tip error {cal.before_rms * 1000:.1f} mm '
        f'-> {cal.after_rms * 1000:.1f} mm with these arm.yaml numbers:')
    homes = {n: h for n, h in zip(params['arm_joint_names'], params['arm_home']) if n.startswith(side)}
    for key, value in cal.suggestions(geo, {k: v for k, v in cpu.items() if k.startswith(side)},
                                      homes).items():
      out(f'    {key}: {value:.6f}')

  before, after, n_train = held_out_errors(records, args.degree, args.max_shift)
  if after:
    out(f'learned correction, checked on {len(after)} held-back moves (trained on {n_train}): '
        f'RMS {_rms(before) * 1000:.1f} mm -> {_rms(after) * 1000:.1f} mm')
  model = TipCorrection.fit(records, degree=args.degree, max_shift=args.max_shift)
  if not model.weights:
    out('not enough measured moves per arm to fit the correction yet (want 8+ per arm)')
    return 1
  model.save(args.out)
  if args.plot:
    from .plot_arm_errors import make_report
    make_report(records, {s: geometry_from_config(params, s) for s in params['arm_sides']}, Path(args.plot),
                degree=args.degree, max_shift=args.max_shift)
    out(f'charts: {Path(args.plot) / "report.html"}')
  out(f'saved {args.out} (arms: {", ".join(f"{s} {n}" for s, n in model.samples.items())}); '
      'set arm_correction_enabled: true in arm.yaml to use it')
  return 0


if __name__ == '__main__':
  sys.exit(main())
