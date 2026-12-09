"""The trainable part of the arm model: move logs, a learned tip correction, and calibration.

No ROS imports and no extra libraries (plain Python math), so it runs on the Jetson as is.

The math planner (kinematics + trajectory) stays the safe base. On top of it:

  MoveLog       writes one JSON line per finished move to a dataset file: what was asked
                for, the joints that were commanded, the joints the encoders really
                reached, where the kinematics says the tip went, and (when someone
                measured it, e.g. bench_arm's grid test) where the tip REALLY was, plus
                the grasp result for picks. Every bench run adds training data.

  TipCorrection a small learned model of the kinematics' mistake: given a target tip
                point (x, z), it predicts how far off the real tip will land (dx, dz).
                It is a smooth polynomial fit (least squares, like a trend line) on
                those logs. Before IK, the target is shifted the other way, so the real
                tip lands closer to where we wanted. The shift is capped (max_shift),
                and the shifted target still goes through IK, the ground guard and the
                stall check, so a bad model cannot push the arm somewhere unsafe.

  calibrate     fits the arm.yaml numbers themselves (slot position, slot height,
                reach, the shoulder's zero angle, the slide's scale) to the measured
                tips, so the plain kinematics gets better too. It prints suggested values;
                a person copies them into arm.yaml.

Train both with: python3 -m hardware_api.train_arm_model --logs moves.jsonl
"""

import json
import math
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .arm_kinematics import ArmGeometry, ArmJoints, forward, shoulder_position

# ---- logging -------------------------------------------------------------------------


@dataclass
class MoveRecord:
  """One finished move, as written to the dataset."""

  time: float
  side: str
  kind: str                        # tip, pose, joints, jog, template step
  result: str                      # done, blocked, stopped, tracking_error, ...
  target_tip: list | None = None   # [x, z] asked for (m), if the move was to a tip point
  corrected_tip: list | None = None  # [x, z] actually sent to IK (after the correction)
  commanded: dict = field(default_factory=dict)  # {slide, shoulder, roll} at the end
  measured: dict = field(default_factory=dict)   # same, from the encoders (J); {} if unknown
  fk_tip: list | None = None       # [x, z] the kinematics says the commanded joints give
  real_tip: list | None = None     # [x, z] measured by a person or the camera, if known
  grasp: str = ''                  # pick only: held, missed, unknown
  note: str = ''
  session: str = ''                # which test run this came from (set by MoveLog)
  corrected: bool = False          # was the learned correction on for this move?


class MoveLog:
  """Appends MoveRecords to a JSON-lines file (one record per line)."""

  def __init__(self, path: Path | str, session: str | None = None):
    self.path = Path(path)
    self.path.parent.mkdir(parents=True, exist_ok=True)
    # One session per run of bench_arm / arm_node, so the charts can show progress run by run.
    self.session = session or time.strftime('%Y-%m-%d %H:%M')

  def write(self, record: MoveRecord) -> None:
    if not record.session:
      record.session = self.session
    with self.path.open('a') as f:
      f.write(json.dumps(asdict(record)) + '\n')


def read_logs(paths) -> list[MoveRecord]:
  out = []
  for path in paths:
    for line in Path(path).read_text().splitlines():
      if line.strip():
        out.append(MoveRecord(**json.loads(line)))
  return out


def make_record(geo: ArmGeometry, side: str, kind: str, result: str, commanded: ArmJoints,
                measured: ArmJoints | None = None, target_tip=None, corrected_tip=None,
                clock=time.time) -> MoveRecord:
  tip = forward(geo, commanded)
  joints = lambda j: {'slide': j.slide, 'shoulder': j.shoulder, 'roll': j.roll}  # noqa: E731
  return MoveRecord(clock(), side, kind, result,
                    list(target_tip) if target_tip else None,
                    list(corrected_tip) if corrected_tip else None,
                    joints(commanded), joints(measured) if measured else {}, [tip.x, tip.z])


# ---- small least-squares helper --------------------------------------------------------


def _solve(a: list[list[float]], b: list[float]) -> list[float]:
  """Solve a x = b (square a) by Gaussian elimination with partial pivoting."""
  n = len(b)
  m = [row[:] + [b[i]] for i, row in enumerate(a)]
  for col in range(n):
    pivot = max(range(col, n), key=lambda r: abs(m[r][col]))
    if abs(m[pivot][col]) < 1e-12:
      raise ValueError('not enough varied data to fit (singular system)')
    m[col], m[pivot] = m[pivot], m[col]
    for r in range(n):
      if r != col:
        f = m[r][col] / m[col][col]
        m[r] = [x - f * y for x, y in zip(m[r], m[col])]
  return [m[i][n] / m[i][i] for i in range(n)]


def least_squares(rows: list[list[float]], ys: list[float], ridge: float = 0.0) -> list[float]:
  """Weights w minimizing sum (row . w - y)^2 + ridge |w|^2."""
  k = len(rows[0])
  ata = [[sum(r[i] * r[j] for r in rows) + (ridge if i == j else 0.0) for j in range(k)]
         for i in range(k)]
  aty = [sum(r[i] * y for r, y in zip(rows, ys)) for i in range(k)]
  return _solve(ata, aty)


# ---- learned tip correction ------------------------------------------------------------


def _features(x: float, z: float, degree: int) -> list[float]:
  """1, x, z, x^2, x z, z^2, ... up to `degree`, around a center so the numbers stay small."""
  u, w = x - 0.5, z - 0.3
  return [u ** i * w ** (d - i) for d in range(degree + 1) for i in range(d + 1)]


@dataclass
class TipCorrection:
  """Predicts (dx, dz) = real tip - kinematics tip, for a target (x, z), per arm side."""

  degree: int = 2
  weights: dict = field(default_factory=dict)  # side -> {'dx': [...], 'dz': [...]}
  max_shift: float = 0.03   # m: never move a target further than this
  samples: dict = field(default_factory=dict)  # side -> how many records trained it
  enabled: bool = False

  def predict(self, side: str, x: float, z: float) -> tuple[float, float]:
    w = self.weights.get(side)
    if not w:
      return 0.0, 0.0
    f = _features(x, z, self.degree)
    return (sum(a * b for a, b in zip(f, w['dx'])), sum(a * b for a, b in zip(f, w['dz'])))

  def corrected_target(self, side: str, x: float, z: float) -> tuple[float, float]:
    """Where to aim IK so the REAL tip lands at (x, z). (x, z) back when disabled.

    Solves aim + error(aim) = target with a few fixed-point steps, then caps the shift.
    """
    if not self.enabled or side not in self.weights:
      return x, z
    ax, az = x, z
    for _ in range(5):
      dx, dz = self.predict(side, ax, az)
      ax, az = x - dx, z - dz
    sx, sz = ax - x, az - z
    size = math.hypot(sx, sz)
    if size > self.max_shift:
      sx, sz = sx * self.max_shift / size, sz * self.max_shift / size
    return x + sx, z + sz

  @classmethod
  def fit(cls, records: list[MoveRecord], degree: int = 2, ridge: float = 1e-6,
          max_shift: float = 0.03, min_samples: int = 8) -> 'TipCorrection':
    """Learn from records that have both a commanded tip (fk_tip) and a measured real_tip.

    The error is learned as a function of where the kinematics put the tip (fk_tip),
    which is where we aimed.
    """
    model = cls(degree=degree, max_shift=max_shift)
    by_side: dict[str, list[MoveRecord]] = {}
    for r in records:
      if r.real_tip and r.fk_tip and r.result == 'done':
        by_side.setdefault(r.side, []).append(r)
    for side, recs in by_side.items():
      k = len(_features(0.0, 0.0, degree))
      if len(recs) < max(min_samples, k):
        continue
      rows = [_features(r.fk_tip[0], r.fk_tip[1], degree) for r in recs]
      dx = [r.real_tip[0] - r.fk_tip[0] for r in recs]
      dz = [r.real_tip[1] - r.fk_tip[1] for r in recs]
      model.weights[side] = {'dx': least_squares(rows, dx, ridge), 'dz': least_squares(rows, dz, ridge)}
      model.samples[side] = len(recs)
    return model

  def save(self, path: Path | str) -> None:
    Path(path).write_text(json.dumps(asdict(self), indent=2) + '\n')

  @classmethod
  def load(cls, path: Path | str, enabled: bool = False) -> 'TipCorrection':
    data = json.loads(Path(path).read_text())
    data['enabled'] = enabled
    return cls(**data)


def tip_errors(records: list[MoveRecord], correction: TipCorrection | None = None) -> list[float]:
  """Distance (m) between the real tip and the target for records with both."""
  out = []
  for r in records:
    if r.real_tip and (r.target_tip or r.fk_tip):
      want = r.target_tip or r.fk_tip
      out.append(math.hypot(r.real_tip[0] - want[0], r.real_tip[1] - want[1]))
  return out


# ---- calibration of the arm.yaml numbers ----------------------------------------------

CAL_PARAMS = ('slot_rear_x', 'slot_height', 'reach', 'shoulder_offset', 'slide_scale')


def _cal_tip(geo: ArmGeometry, p: dict, slide: float, shoulder: float) -> tuple[float, float]:
  g = ArmGeometry(p['slot_rear_x'], p['slot_height'], geo.slot_length, geo.slot_drop,
                  geo.arm_length, geo.gripper_length, geo.slide_min, geo.slide_max,
                  geo.shoulder_min, geo.shoulder_max, geo.min_height)
  sx, sz = shoulder_position(g, slide * p['slide_scale'])
  a = shoulder + p['shoulder_offset']
  return sx + p['reach'] * math.cos(a), sz + p['reach'] * math.sin(a)


@dataclass
class Calibration:
  values: dict           # fitted CAL_PARAMS
  before_rms: float      # m, tip error with the arm.yaml numbers
  after_rms: float       # m, tip error with the fitted numbers
  samples: int

  def suggestions(self, geo: ArmGeometry, counts_per_unit: dict[str, float] | None = None,
                  homes: dict[str, float] | None = None) -> dict:
    """The arm.yaml lines to change.

    The shoulder's zero angle goes into arm_home: that is the angle the encoders call 0,
    so if the arm really sits `shoulder_offset` higher at power-up, home grows by that much.
    """
    v = self.values
    out = {'slot_rear_x': v['slot_rear_x'], 'slot_height': v['slot_height'],
           'arm_length': v['reach'] - geo.gripper_length}
    shoulders = [n for n in (homes or {}) if n.endswith('_shoulder')]
    for name in shoulders:
      out[f'arm_home[{name}]'] = homes[name] + v['shoulder_offset']
    if not shoulders:
      out['shoulder zero offset (add to arm_home)'] = v['shoulder_offset']
    for name, cpu in (counts_per_unit or {}).items():
      if name.endswith('_slide'):
        out[f'arm_counts_per_unit[{name}]'] = cpu / v['slide_scale']
    return out


def calibrate(geo: ArmGeometry, records: list[MoveRecord], iterations: int = 30) -> Calibration:
  """Fit CAL_PARAMS so the kinematics of the MEASURED joints matches the measured tips.

  Gauss-Newton (repeated linear least squares on small nudges of each number).
  """
  data = [r for r in records if r.real_tip]
  if len(data) < 2 * len(CAL_PARAMS):
    raise ValueError(f'need at least {2 * len(CAL_PARAMS)} moves with a measured tip, have {len(data)}')
  joints = [(r.measured or r.commanded) for r in data]
  p = {'slot_rear_x': geo.slot_rear_x, 'slot_height': geo.slot_height, 'reach': geo.reach,
       'shoulder_offset': 0.0, 'slide_scale': 1.0}

  def residuals(q):
    out = []
    for j, r in zip(joints, data):
      x, z = _cal_tip(geo, q, j['slide'], j['shoulder'])
      out += [x - r.real_tip[0], z - r.real_tip[1]]
    return out

  def rms(res):
    return math.sqrt(sum(e * e for e in res) / (len(res) / 2))

  before = rms(residuals(p))
  for _ in range(iterations):
    res = residuals(p)
    jac = []
    for name in CAL_PARAMS:
      h = 1e-6
      q = dict(p, **{name: p[name] + h})
      jac.append([(a - b) / h for a, b in zip(residuals(q), res)])
    rows = [[jac[k][i] for k in range(len(CAL_PARAMS))] for i in range(len(res))]
    step = least_squares(rows, [-e for e in res], ridge=1e-9)
    p = {name: p[name] + s for name, s in zip(CAL_PARAMS, step)}
    if max(abs(s) for s in step) < 1e-9:
      break
  return Calibration(p, before, rms(residuals(p)), len(data))
