"""Bench tool: run planned arm moves and templates on the real arm, no ROS needed.

  python3 -m hardware_api.bench_arm --fake step left_shoulder 0.3      # dry run, no hardware
  python3 -m hardware_api.bench_arm --port /dev/ttyUSB0 step left_slide 0.05 --csv slide.csv
  python3 -m hardware_api.bench_arm --port /dev/ttyUSB0 pose stow
  python3 -m hardware_api.bench_arm --port /dev/ttyUSB0 tip left 0.55 0.30
  python3 -m hardware_api.bench_arm --port /dev/ttyUSB0 grid left        # FK/IK ruler check
  python3 -m hardware_api.bench_arm --port /dev/ttyUSB0 watchdog left_shoulder
  python3 -m hardware_api.bench_arm --port /dev/ttyUSB0 pick left 0.55 0.05
  python3 -m hardware_api.bench_arm --port /dev/ttyUSB0 --log logs/arm_moves.jsonl grid left
      (training data: at each grid point, type the tip position you measured)

Every command uses the same planner, limits, ground guard and tracking check as
arm_node (ArmCore, config/arm.yaml, config/arm_poses.yaml). Before anything moves it asks
you to confirm the arm is at its home pose and clear (or pass --yes). Ctrl+C holds the
arm where it is. For the first runs: arm clamped, no load, current-limited supply, and
someone on the power switch (docs: "Wall-E Arm Trajectory Plan", section 11).

`step` and `tip` write planned vs measured joint values to a CSV (--csv) so the
tracking can be plotted; the summary prints the worst gap per motor joint.
"""

import argparse
import csv
import sys
import time
from pathlib import Path

import yaml

from . import arm_sequences as seq
from .arm import arm_specs
from .arm_core import ArmCore
from .arm_kinematics import forward, from_positions, geometry_from_config
from .arm_learning import MoveLog, TipCorrection
from .arm_poses import DEFAULT_POSES, PoseBook
from .esp32_backend import DEFAULT_BAUD, Esp32Link
from .esp32_motors import Esp32ArmJointBackend
from .esp32_protocol import ProtocolError
from .fake_esp32 import FakeEsp32
from .gripper import GripperBackend
from .joints import CompositeJointBackend
from .servo import Esp32ServoGripperBackend, Esp32ServoJointBackend, ServoChannel

ARM_YAML = Path(__file__).resolve().parents[1] / 'config' / 'arm.yaml'
RATE_HZ = 50.0
HEARTBEAT_PERIOD = 0.1


def load_params(path: Path | str = ARM_YAML) -> dict:
  return yaml.safe_load(Path(path).read_text())['arm_node']['ros__parameters']


def build_core(params: dict, link: Esp32Link, poses: PoseBook | None = None,
               clock=time.monotonic, move_log: MoveLog | None = None,
               correction: TipCorrection | None = None) -> tuple[ArmCore, Esp32ArmJointBackend]:
  """An ArmCore on the ESP32, wired exactly like arm_node's esp32 backend."""
  p = params
  names = list(p['arm_joint_names'])
  specs = arm_specs(names, p['arm_min'], p['arm_max'], p['arm_max_speed'], p['arm_home'])
  by_name = {s.name: s for s in specs}
  motors = Esp32ArmJointBackend(link, [by_name[n] for n in p['arm_motor_joints']],
                                p['arm_counts_per_unit'])
  channels = {n: ServoChannel(c, lo, hi) for n, c, lo, hi in zip(
    p['arm_servo_joints'], p['arm_servo_channels'], p['arm_servo_min_us'], p['arm_servo_max_us'],
    strict=True)}
  servos = Esp32ServoJointBackend(link, [by_name[n] for n in p['arm_servo_joints']], channels)
  backend = CompositeJointBackend([(motors, p['arm_motor_joints']), (servos, p['arm_servo_joints'])])
  geos = {side: geometry_from_config(p, side) for side in p['arm_sides']}
  poses = poses or PoseBook.load(DEFAULT_POSES, p['arm_sides'])
  use_contact = p.get('gripper_use_contact', False)
  grippers: dict[str, GripperBackend] = {}
  senses = {}
  for i, (g, ch, o, c) in enumerate(zip(p['gripper_names'], p['gripper_channels'],
                                        p['gripper_open_us'], p['gripper_closed_us'], strict=True)):
    grippers[g] = Esp32ServoGripperBackend(link, ch, o, c, use_contact=use_contact and i == 0)
    senses[g] = use_contact and i == 0
  core = ArmCore(backend, specs, geos, dict(zip(names, p['arm_max_accel'], strict=True)), poses,
                 grippers, senses, clock=clock, profile=p.get('arm_profile', 'trapezoid'),
                 require_enable=True,
                 track_tolerance=dict(zip(names, p['arm_track_tolerance'], strict=True)),
                 measure=motors.read_positions, track_every=p['arm_track_every'],
                 track_fault_reads=p['arm_track_fault_reads'],
                 correction=correction, move_log=move_log)
  return core, motors


class Bench:
  """Runs the core at RATE_HZ, keeps the link alive, and logs planned vs measured."""

  def __init__(self, core: ArmCore, motors: Esp32ArmJointBackend, link: Esp32Link,
               sleep=time.sleep, clock=time.monotonic, out=print):
    self.core, self.motors, self.link = core, motors, link
    self._sleep, self._clock, self._out = sleep, clock, out
    self.rows: list[dict] = []
    self._motor_names = list(motors.read_positions())

  def tick(self, log: bool = False) -> None:
    planned = self.core.step()
    if log:
      measured = self.motors.read_positions()
      row = {'t': round(self._clock(), 4)}
      for n in self._motor_names:
        row[f'{n}_planned'] = planned[n]
        row[f'{n}_measured'] = measured[n]
      self.rows.append(row)
    self._sleep(1.0 / RATE_HZ)

  def run_until_still(self, log: bool = False, limit_s: float = 60.0, runner=None) -> str:
    end = self._clock() + limit_s
    while self._clock() < end:
      self.tick(log)
      if runner is not None:
        if runner.step() != seq.RUNNING:
          return runner.reason or runner.status
      elif not self.core.moving():
        return self.core.fault or self.core.last_result
    self.core.hold()
    return 'bench time limit'

  def idle(self, seconds: float) -> None:
    """Keep the ESP32's watchdog fed without moving."""
    end = self._clock() + seconds
    while self._clock() < end:
      self.link.heartbeat()
      self._sleep(HEARTBEAT_PERIOD)

  def worst_gaps(self) -> dict[str, float]:
    return {n: max((abs(r[f'{n}_planned'] - r[f'{n}_measured']) for r in self.rows), default=0.0)
            for n in self._motor_names}

  def write_csv(self, path: str) -> None:
    if not self.rows:
      return
    with open(path, 'w', newline='') as f:
      writer = csv.DictWriter(f, fieldnames=list(self.rows[0]))
      writer.writeheader()
      writer.writerows(self.rows)


def grid_points(core: ArmCore, side: str, step: float = 0.1) -> list[tuple[float, float]]:
  """Reachable tip points on a grid (m), for checking FK/IK with a ruler."""
  from .arm_kinematics import reachable
  geo = core.geometries[side]
  return [(x * step, z * step) for z in range(1, 10) for x in range(1, 10)
          if reachable(geo, x * step, z * step)]


def parse_measurement(text: str) -> tuple[float, float] | None:
  """'0.553 0.301' -> (0.553, 0.301); blank or bad input -> None."""
  parts = text.replace(',', ' ').split()
  if len(parts) != 2:
    return None
  try:
    return float(parts[0]), float(parts[1])
  except ValueError:
    return None


def build_parser() -> argparse.ArgumentParser:
  parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
  where = parser.add_mutually_exclusive_group(required=True)
  where.add_argument('--port', help='serial device of the ESP32, e.g. /dev/ttyUSB0')
  where.add_argument('--fake', action='store_true', help='use a pretend ESP32 (dry run)')
  parser.add_argument('--baud', type=int, default=DEFAULT_BAUD)
  parser.add_argument('--config', default=str(ARM_YAML), help='arm.yaml to use')
  parser.add_argument('--yes', action='store_true', help='skip the "arm is at home" question')
  parser.add_argument('--csv', help='write planned vs measured joint values here')
  parser.add_argument('--log', help='append every finished move to this dataset file (JSON lines)')
  parser.add_argument('--correction', help='use this learned tip correction (from train_arm_model)')
  sub = parser.add_subparsers(dest='command', required=True)
  step = sub.add_parser('step', help='move one joint by a delta and back (tracking test)')
  step.add_argument('joint')
  step.add_argument('delta', type=float, help='m for a slide, rad otherwise')
  sub.add_parser('pose', help='move both arms to a saved pose').add_argument('name')
  tip = sub.add_parser('tip', help='put one gripper tip at (x, z) m')
  tip.add_argument('side')
  tip.add_argument('x', type=float)
  tip.add_argument('z', type=float)
  sub.add_parser('grid', help='visit grid points; measure each tip with a ruler').add_argument('side')
  sub.add_parser('watchdog', help='start a move, go silent, check the arm stopped').add_argument('joint')
  pick = sub.add_parser('pick', help='run the pick template on an object at (x, z)')
  pick.add_argument('side')
  pick.add_argument('x', type=float)
  pick.add_argument('z', type=float)
  return parser


def run(args, bench: Bench, ask=input) -> int:
  core, out = bench.core, bench._out
  if not args.yes and ask('Is the arm at its home pose and clear of people? [y/N] ').strip().lower() != 'y':
    out('not moving')
    return 1
  core.enable()
  if args.command == 'step':
    start = core.positions()
    if args.joint not in start:
      out(f'unknown joint {args.joint}')
      return 1
    for target in (start[args.joint] + args.delta, start[args.joint]):
      ok, why = core.move_to({args.joint: target})
      if not ok:
        out(f'refused: {why}')
        return 1
      out(f'{args.joint} -> {target:.3f}: {bench.run_until_still(log=True)}')
  elif args.command == 'pose':
    ok, why = core.move_pose(args.name)
    out(why if not ok else f'{args.name}: {bench.run_until_still(log=True)}')
  elif args.command == 'tip':
    ok, why = core.move_tip(args.side, args.x, args.z)
    out(why if not ok else f'tip: {bench.run_until_still(log=True)}')
  elif args.command == 'grid':
    for x, z in grid_points(core, args.side):
      ok, why = core.move_tip(args.side, x, z)
      if not ok:
        out(f'({x:.2f}, {z:.2f}) skipped: {why}')
        continue
      core.defer_log = True   # add the measured tip before the record is written
      result = bench.run_until_still()
      core.defer_log = False
      tip = forward(core.geometries[args.side], from_positions(args.side, core.positions()))
      out(f'tip should be at x={tip.x:.3f} z={tip.z:.3f} m ({result}); measure it (pass: under 1.5 cm)')
      real = None
      if core.move_log is not None and not args.yes:
        real = parse_measurement(ask('measured tip "x z" in m (Enter to skip) '))
      elif not args.yes:
        ask('Enter for the next point ')
      for record in core.last_records:
        if real is not None and record.side == args.side:
          record.real_tip = list(real)
        if core.move_log is not None:
          core.move_log.write(record)
      bench.idle(0.2)
  elif args.command == 'watchdog':
    before = bench.motors.read_positions()
    ok, why = core.move_to({args.joint: core.positions()[args.joint] + 0.2})
    if not ok:
      out(f'refused: {why}')
      return 1
    for _ in range(int(RATE_HZ * 0.3)):
      bench.tick()
    at_silence = bench.motors.read_positions()[args.joint]
    bench._sleep(1.0)  # say nothing: the ESP32 should stop the motors within 0.5 s
    after = bench.motors.read_positions()[args.joint]
    core.hold()
    out(f'{args.joint}: start {before[args.joint]:.3f}, at silence {at_silence:.3f}, '
        f'1 s later {after:.3f} (pass: barely moved after the silence)')
  elif args.command == 'pick':
    try:
      steps = seq.pick(args.side, args.x, args.z, core.geometries[args.side], core.poses.settings)
    except seq.TemplateError as exc:
      out(f'cannot pick: {exc}')
      return 1
    runner = seq.SequenceRunner(core, steps, clock=bench._clock)
    out(f'pick: {bench.run_until_still(log=True, runner=runner)}')
    for note in runner.notes:
      out(f'  note: {note}')
  if bench.rows:
    for name, gap in bench.worst_gaps().items():
      out(f'  worst planned vs measured gap, {name}: {gap:.4f}')
  if args.csv:
    bench.write_csv(args.csv)
    out(f'wrote {args.csv}')
  return 0


def main(argv=None) -> int:
  args = build_parser().parse_args(argv)
  params = load_params(args.config)
  if args.fake:
    link = Esp32Link(FakeEsp32(send_ready=False))
  else:
    link = Esp32Link.open(args.port, args.baud)
  log = MoveLog(args.log) if args.log else None
  correction = TipCorrection.load(args.correction, enabled=True) if args.correction else None
  core, motors = build_core(params, link, move_log=log, correction=correction)
  bench = Bench(core, motors, link)
  try:
    return run(args, bench)
  except ProtocolError as exc:
    print(f'error: {exc}', file=sys.stderr)
    return 1
  except KeyboardInterrupt:
    core.hold()
    core.step()
    print('\nholding')
    return 1
  finally:
    link.close()


if __name__ == '__main__':
  sys.exit(main())
