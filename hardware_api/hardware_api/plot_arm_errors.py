"""Charts that show whether the arm's tip error is really going down, run after run.

  python3 -m hardware_api.plot_arm_errors --logs logs/arm_moves.jsonl --out arm_report

It reads the same move logs as train_arm_model and writes, into --out:
  - error_by_session.png   tip error for each bench session, oldest to newest:
        * "What really happened": how far the real tip landed from where we asked.
          This is the number that should fall once the correction is switched on.
        * "Calibrated with earlier runs" and "Correction trained on earlier runs":
          for each session, the model is fitted ONLY on the sessions before it and then
          tested on this one, so these are honest "how good would it be on new moves"
          numbers. The first session has nothing earlier, so it has no dot.
  - aim_vs_landed.png      for one session (the newest by default): where each move aimed
        (circle) and where the tip really landed (dot), on the arm's side view, with the
        reachable area shaded. The arrows are stretched (see the title) so a few mm shows.
  - error_map.png          average error in each 10 cm square of the reach area, before
        the correction and after it (after = checked on moves the model did not train on).
  - sessions.csv           the numbers behind the first chart.
  - report.html            all of the above on one page.

matplotlib is only needed here (pip install matplotlib); the robot itself never imports it.
"""

from __future__ import annotations

import argparse
import csv
import html
import math
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import yaml

from .arm_kinematics import ArmGeometry, ArmJoints, forward, geometry_from_config
from .arm_learning import CAL_PARAMS, MoveRecord, TipCorrection, _cal_tip, calibrate, read_logs

ROOT = Path(__file__).resolve().parents[1]

# Fixed colors (same meaning in every chart): blue = before / plain, orange = after
# correction, aqua = after calibration. Checked for color-blind separation.
BLUE, ORANGE, AQUA, GREY = '#257de0', '#f47230', '#00b894', '#9c9c9c'
INK, INK_SOFT = '#191919', '#666666'


def _pyplot():
  try:
    import matplotlib
    matplotlib.use('Agg')            # draw to files, no window needed
    import matplotlib.pyplot as plt
  except ImportError:
    sys.exit('plot_arm_errors needs matplotlib: pip install matplotlib')
  return plt


# ---- the numbers (no matplotlib, so they can be tested anywhere) -------------------------


def usable(records: list[MoveRecord]) -> list[MoveRecord]:
  """Moves that finished and have a measured tip: the only ones that tell us anything."""
  return [r for r in records if r.real_tip and r.fk_tip and r.result == 'done']


def session_of(r: MoveRecord) -> str:
  """The session tag, or the day the move happened for older logs without one."""
  return r.session or time.strftime('%Y-%m-%d', time.localtime(r.time))


def by_session(records: list[MoveRecord]) -> list[tuple[str, list[MoveRecord]]]:
  """Group moves by session, oldest session first."""
  groups: dict[str, list[MoveRecord]] = {}
  for r in records:
    groups.setdefault(session_of(r), []).append(r)
  return sorted(groups.items(), key=lambda kv: min(r.time for r in kv[1]))


def _rms(values: list[float]) -> float:
  return math.sqrt(sum(v * v for v in values) / len(values)) if values else float('nan')


def landed_error(r: MoveRecord) -> float:
  """How far the real tip landed from the point we asked for (m)."""
  want = r.target_tip or r.fk_tip
  return math.dist(r.real_tip, want)


def plain_error(r: MoveRecord) -> float:
  """How far the real tip is from where the plain kinematics thinks it is (m)."""
  return math.dist(r.real_tip, r.fk_tip)


def correction_error(model: TipCorrection, r: MoveRecord) -> float:
  """How far the real tip is from where kinematics + learned correction predicts it (m).

  If this is small, aiming with the correction would land the tip that close.
  """
  dx, dz = model.predict(r.side, *r.fk_tip)
  size = math.hypot(dx, dz)
  if size > model.max_shift:
    dx, dz = dx * model.max_shift / size, dz * model.max_shift / size
  return math.dist(r.real_tip, (r.fk_tip[0] + dx, r.fk_tip[1] + dz))


def calibrated_error(geo: ArmGeometry, values: dict, r: MoveRecord) -> float:
  """How far the real tip is from the kinematics with the calibrated arm.yaml numbers (m)."""
  j = r.measured or r.commanded
  return math.dist(r.real_tip, _cal_tip(geo, values, j['slide'], j['shoulder']))


@dataclass
class SessionRow:
  session: str
  moves: int
  corrected: int            # how many of them ran with the correction switched on
  landed_mm: float          # what really happened (RMS)
  plain_mm: float           # plain kinematics, no help (RMS)
  calibrated_mm: float      # calibration fitted on earlier sessions only (RMS), nan if none
  correction_mm: float      # correction trained on earlier sessions only (RMS), nan if none


def session_table(records: list[MoveRecord], geometries: dict[str, ArmGeometry],
                  degree: int = 2, max_shift: float = 0.03) -> list[SessionRow]:
  """One row per session. The model columns are "walk forward": trained on the past only."""
  rows, earlier = [], []
  for name, recs in by_session(usable(records)):
    cal_err, cor_err = [], []
    model = TipCorrection.fit(earlier, degree=degree, max_shift=max_shift) if earlier else None
    for side in sorted({r.side for r in recs}):
      past = [r for r in earlier if r.side == side]
      now = [r for r in recs if r.side == side]
      if len(past) >= 2 * len(CAL_PARAMS) and side in geometries:
        values = calibrate(geometries[side], past).values
        cal_err += [calibrated_error(geometries[side], values, r) for r in now]
      if model and side in model.weights:
        cor_err += [correction_error(model, r) for r in now]
    rows.append(SessionRow(
        name, len(recs), sum(r.corrected for r in recs),
        _rms([landed_error(r) for r in recs]) * 1000, _rms([plain_error(r) for r in recs]) * 1000,
        _rms(cal_err) * 1000 if len(cal_err) == len(recs) else float('nan'),
        _rms(cor_err) * 1000 if len(cor_err) == len(recs) else float('nan')))
    earlier += recs
  return rows


def held_out_correction(records: list[MoveRecord], folds: int = 5, degree: int = 2,
                        max_shift: float = 0.03) -> list[tuple[MoveRecord, float]]:
  """Error after correction for every move, each one predicted by a model that never saw it.

  Split the moves into 5 groups; train on 4, test on the 5th; repeat for each group.
  """
  recs = usable(records)
  out = []
  for k in range(folds):
    test = recs[k::folds]
    model = TipCorrection.fit([r for i, r in enumerate(recs) if i % folds != k],
                              degree=degree, max_shift=max_shift)
    out += [(r, correction_error(model, r) if r.side in model.weights else plain_error(r))
            for r in test]
  return out


def error_grid(points: list[tuple[float, float, float]], cell: float = 0.1):
  """Average the errors in square cells: {(ix, iz): (mean error, count)}.

  Cell ix covers x from (ix - 0.5) * cell to (ix + 0.5) * cell, so the bench grid points
  (every 10 cm) land in the middle of a square.
  """
  sums: dict[tuple[int, int], list[float]] = {}
  for x, z, e in points:
    sums.setdefault((math.floor(x / cell + 0.5), math.floor(z / cell + 0.5)), []).append(e)
  return {k: (sum(v) / len(v), len(v)) for k, v in sums.items()}


def reach_cloud(geo: ArmGeometry, steps: int = 40) -> list[tuple[float, float]]:
  """Tip points the arm can reach (for shading the reachable area)."""
  pts = []
  for i in range(steps + 1):
    slide = geo.slide_min + (geo.slide_max - geo.slide_min) * i / steps
    for k in range(steps + 1):
      shoulder = geo.shoulder_min + (geo.shoulder_max - geo.shoulder_min) * k / steps
      tip = forward(geo, ArmJoints(slide, shoulder, 0.0))
      if tip.z >= geo.min_height:
        pts.append((tip.x, tip.z))
  return pts


# ---- the pictures ---------------------------------------------------------------------


def _style(ax, title: str, xlabel: str, ylabel: str) -> None:
  ax.set_title(title, loc='left', fontsize=11, color=INK)
  ax.set_xlabel(xlabel, color=INK_SOFT)
  ax.set_ylabel(ylabel, color=INK_SOFT)
  for spine in ('top', 'right'):
    ax.spines[spine].set_visible(False)
  for spine in ('left', 'bottom'):
    ax.spines[spine].set_color('#cccccc')
  ax.tick_params(colors=INK_SOFT, labelsize=8)
  ax.grid(color='#eeeeee', linewidth=0.8)
  ax.set_axisbelow(True)


def plot_sessions(rows: list[SessionRow], path: Path) -> None:
  plt = _pyplot()
  fig, ax = plt.subplots(figsize=(8, 4.2), dpi=150)
  xs = list(range(len(rows)))
  series = [
      ('What really happened', [r.landed_mm for r in rows], BLUE, 'o'),
      ('Calibrated with earlier runs (held out)', [r.calibrated_mm for r in rows], AQUA, 's'),
      ('Correction trained on earlier runs (held out)', [r.correction_mm for r in rows], ORANGE, 'D'),
  ]
  for label, ys, color, marker in series:
    ax.plot(xs, ys, color=color, linewidth=2, marker=marker, markersize=6,
            markeredgecolor='white', markeredgewidth=1.5, label=label)
    last = next((i for i in reversed(xs) if not math.isnan(ys[i])), None)
    if last is not None:
      ax.annotate(f'{ys[last]:.1f} mm', (last, ys[last]), xytext=(6, 0),
                  textcoords='offset points', va='center', fontsize=8, color=INK)
  for i, r in enumerate(rows):
    if r.corrected:
      ax.axvspan(i - 0.5, i + 0.5, color='#f4f4f4', zorder=0)
  ax.set_xticks(xs, [f'{r.session}\n{r.moves} moves' for r in rows], fontsize=7)
  ax.set_ylim(bottom=0)
  ax.set_xlim(-0.5, len(rows) - 0.3)
  _style(ax, 'Tip error per bench session (lower is better; shaded = correction switched on)',
         '', 'RMS tip error (mm)')
  ax.legend(frameon=False, fontsize=8, loc='upper right')
  fig.tight_layout()
  fig.savefig(path)
  plt.close(fig)


def plot_aim_vs_landed(records: list[MoveRecord], geometries: dict[str, ArmGeometry],
                       session: str, path: Path, stretch: float = 5.0) -> None:
  """Aimed (circles) vs really landed (dots) for one session, misses drawn `stretch` times bigger."""
  plt = _pyplot()
  sides = sorted({r.side for r in records}) or ['left']
  fig, axes = plt.subplots(1, len(sides), figsize=(6 * len(sides), 5.4), dpi=150, squeeze=False)
  for ax, side in zip(axes[0], sides):
    if side in geometries:
      cloud = reach_cloud(geometries[side])
      ax.scatter([p[0] for p in cloud], [p[1] for p in cloud], s=4, color='#e9e9e9',
                 linewidths=0, label='Reachable area', zorder=0)
    recs = [r for r in records if r.side == side]
    for r in recs:
      want = r.target_tip or r.fk_tip
      ax.annotate('', xy=(want[0] + stretch * (r.real_tip[0] - want[0]),
                          want[1] + stretch * (r.real_tip[1] - want[1])),
                  xytext=want, arrowprops=dict(arrowstyle='-|>', color=ORANGE, lw=1.2,
                                               shrinkA=0, shrinkB=0, mutation_scale=7))
    ax.scatter([(r.target_tip or r.fk_tip)[0] for r in recs], [(r.target_tip or r.fk_tip)[1] for r in recs],
               s=36, facecolors='none', edgecolors=BLUE, linewidths=1.5, label='Aimed at', zorder=3)
    ax.scatter([r.target_tip[0] + stretch * (r.real_tip[0] - r.target_tip[0]) if r.target_tip
                else r.fk_tip[0] + stretch * (r.real_tip[0] - r.fk_tip[0]) for r in recs],
               [r.target_tip[1] + stretch * (r.real_tip[1] - r.target_tip[1]) if r.target_tip
                else r.fk_tip[1] + stretch * (r.real_tip[1] - r.fk_tip[1]) for r in recs],
               s=14, color=ORANGE, edgecolors='white', linewidths=0.8,
               label=f'Really landed (miss drawn {stretch:g}x bigger)', zorder=4)
    worst = max(recs, key=landed_error, default=None)
    _style(ax, f'{side} arm, session {session}\nRMS miss {_rms([landed_error(r) for r in recs]) * 1000:.1f} mm'
           + (f', worst {landed_error(worst) * 1000:.1f} mm' if worst else ''),
           'forward from the base, x (m)', 'height, z (m)')
    ax.set_aspect('equal')
    ax.legend(frameon=False, fontsize=7, loc='lower left')
  fig.tight_layout()
  fig.savefig(path)
  plt.close(fig)


def plot_error_map(records: list[MoveRecord], path: Path, cell: float = 0.1) -> None:
  plt = _pyplot()
  from matplotlib.colors import Normalize
  held = held_out_correction(records)
  sides = sorted({r.side for r, _ in held}) or ['left']
  panels = []
  for side in sides:
    panels.append((f'{side} arm, before correction',
                   error_grid([(*r.fk_tip, plain_error(r)) for r, _ in held if r.side == side], cell)))
    panels.append((f'{side} arm, after correction (held out)',
                   error_grid([(*r.fk_tip, e) for r, e in held if r.side == side], cell)))
  top = max((v[0] for _, g in panels for v in g.values()), default=0.01) * 1000
  norm = Normalize(0, max(top, 1.0))
  cmap = plt.get_cmap('Blues')
  fig, axes = plt.subplots(len(sides), 2, figsize=(9.5, 3.9 * len(sides)), dpi=150, squeeze=False)
  keys = [k for _, g in panels for k in g]
  if keys:
    x0, x1 = min(k[0] for k in keys), max(k[0] for k in keys) + 1
    z0, z1 = min(k[1] for k in keys), max(k[1] for k in keys) + 1
  for ax, (title, grid) in zip(axes.flat, panels):
    for (ix, iz), (mean, n) in grid.items():
      mm = mean * 1000
      ax.add_patch(plt.Rectangle(((ix - 0.5) * cell, (iz - 0.5) * cell), cell, cell,
                                 facecolor=cmap(norm(mm)), edgecolor='white', linewidth=2))
      ax.text(ix * cell, iz * cell, f'{mm:.1f}' if mm < 10 else f'{mm:.0f}', ha='center',
              va='center', fontsize=8, color='white' if norm(mm) > 0.55 else INK)
    if keys:
      ax.set_xlim((x0 - 0.5) * cell, (x1 - 0.5) * cell)
      ax.set_ylim((z0 - 0.5) * cell, (z1 - 0.5) * cell)
    ax.set_aspect('equal')
    _style(ax, title, 'x (m)', 'z (m)')
    ax.grid(False)
  fig.colorbar(plt.cm.ScalarMappable(norm=norm, cmap=cmap), ax=axes, shrink=0.8,
               label='average tip error in the square (mm)')
  fig.suptitle(f'Where the arm misses most ({cell * 100:.0f} cm squares, number = average mm)',
               x=0.02, ha='left', fontsize=11, color=INK)
  fig.savefig(path, bbox_inches='tight')
  plt.close(fig)


def write_csv(rows: list[SessionRow], path: Path) -> None:
  with path.open('w', newline='') as f:
    w = csv.writer(f)
    w.writerow(['session', 'moves', 'corrected_moves', 'landed_rms_mm', 'plain_rms_mm',
                'calibrated_heldout_rms_mm', 'correction_heldout_rms_mm'])
    for r in rows:
      w.writerow([r.session, r.moves, r.corrected] +
                 [f'{v:.2f}' for v in (r.landed_mm, r.plain_mm, r.calibrated_mm, r.correction_mm)])


def write_html(rows: list[SessionRow], session: str, path: Path) -> None:
  def mm(v):
    return '-' if math.isnan(v) else f'{v:.1f}'
  body = ''.join(
      f'<tr><td>{html.escape(r.session)}</td><td>{r.moves}</td><td>{"yes" if r.corrected else "no"}</td>'
      f'<td>{mm(r.landed_mm)}</td><td>{mm(r.plain_mm)}</td><td>{mm(r.calibrated_mm)}</td>'
      f'<td>{mm(r.correction_mm)}</td></tr>' for r in rows)
  path.write_text(f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>Wall-E arm error report</title>
<style>
body {{ font: 14px/1.5 -apple-system, system-ui, sans-serif; color: #191919; max-width: 980px; margin: 24px auto; padding: 0 16px; }}
img {{ max-width: 100%; border: 1px solid #eee; margin: 8px 0 24px; }}
table {{ border-collapse: collapse; font-size: 13px; }}
td, th {{ padding: 4px 10px; border-bottom: 1px solid #eee; text-align: right; }}
td:first-child, th:first-child {{ text-align: left; }}
p.note {{ color: #666; }}
</style></head><body>
<h1>Wall-E arm error report</h1>
<p class="note">Made {time.strftime('%Y-%m-%d %H:%M')}. All errors are RMS distances in mm between
where the gripper tip really was (measured) and where it should have been. "Held out" means the
model was tested on moves it never trained on.</p>
<h2>Is it getting better each session?</h2>
<img src="error_by_session.png" alt="tip error per session">
<table><tr><th>Session</th><th>Moves</th><th>Correction on</th><th>What really happened</th>
<th>Plain kinematics</th><th>Calibrated (earlier runs)</th><th>Correction (earlier runs)</th></tr>
{body}</table>
<h2>Where it aimed and where it landed ({html.escape(session)})</h2>
<img src="aim_vs_landed.png" alt="aimed vs landed points">
<h2>Where the error is biggest</h2>
<img src="error_map.png" alt="error heat map">
</body></html>
""")


def make_report(records: list[MoveRecord], geometries: dict[str, ArmGeometry], out: Path,
                session: str | None = None, degree: int = 2, max_shift: float = 0.03,
                cell: float = 0.1) -> list[SessionRow]:
  """Write every chart, the CSV and the HTML page into out/. Returns the per-session rows."""
  out.mkdir(parents=True, exist_ok=True)
  good = usable(records)
  if not good:
    raise ValueError('no finished moves with a measured tip in these logs yet')
  rows = session_table(good, geometries, degree, max_shift)
  sessions = dict(by_session(good))
  session = session or rows[-1].session
  if session not in sessions:
    raise ValueError(f'no session {session!r}; have: {", ".join(sessions)}')
  plot_sessions(rows, out / 'error_by_session.png')
  plot_aim_vs_landed(sessions[session], geometries, session, out / 'aim_vs_landed.png')
  plot_error_map(good, out / 'error_map.png', cell)
  write_csv(rows, out / 'sessions.csv')
  write_html(rows, session, out / 'report.html')
  return rows


def main(argv=None, out=print) -> int:
  ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
  ap.add_argument('--logs', nargs='+', required=True, help='move log files (JSON lines)')
  ap.add_argument('--config', default=str(ROOT / 'config' / 'arm.yaml'))
  ap.add_argument('--out', default='arm_report', help='folder for the pictures and report.html')
  ap.add_argument('--session', help='session for the aimed-vs-landed chart (default: newest)')
  ap.add_argument('--degree', type=int, default=2)
  ap.add_argument('--max-shift', type=float, default=0.03)
  ap.add_argument('--cell', type=float, default=0.1, help='heat map square size, m (bench grid is 0.1)')
  args = ap.parse_args(argv)
  params = yaml.safe_load(Path(args.config).read_text())['arm_node']['ros__parameters']
  geometries = {s: geometry_from_config(params, s) for s in params['arm_sides']}
  try:
    rows = make_report(read_logs(args.logs), geometries, Path(args.out), args.session,
                       args.degree, args.max_shift, args.cell)
  except (OSError, ValueError) as e:
    out(str(e))
    return 1
  for r in rows:
    out(f'{r.session}: {r.moves} moves, landed {r.landed_mm:.1f} mm, '
        f'correction (earlier runs) {"-" if math.isnan(r.correction_mm) else f"{r.correction_mm:.1f} mm"}')
  out(f'wrote {Path(args.out) / "report.html"}')
  return 0


if __name__ == '__main__':
  sys.exit(main())
