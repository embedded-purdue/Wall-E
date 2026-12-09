"""Arm trajectories: smooth, timed joint paths. No ROS imports.

A trajectory says where every joint should be at every moment of a move. It is built
from segments; each segment takes every joint from one set of values (a waypoint) to the
next, and the arm comes to a stop at each waypoint.

Within a segment every joint follows a speed profile:

  trapezoid  speed ramps up at a fixed acceleration, cruises, ramps down. The default.
  quintic    a smooth curve (5th order polynomial) whose speed and acceleration are zero
             at both ends. Gentler on a heavy arm; use it if the arm shakes at start/stop.

All joints in a segment are synchronized: the slowest joint sets the segment's time and
the others are slowed down to arrive at the same moment, so the arm moves as one.

Every joint stays inside its speed and acceleration limits (arm_max_speed and
arm_max_accel in config/arm.yaml), and check_path() looks along the whole move for a
pose that breaks the safety guard (the arm touching the ground), not just at the ends.
"""

import math
from dataclasses import dataclass

PROFILES = ('trapezoid', 'quintic')
QUINTIC_PEAK_SPEED = 1.875    # peak speed of s(tau) = 10 tau^3 - 15 tau^4 + 6 tau^5, per unit d/T
QUINTIC_PEAK_ACCEL = 5.7735   # its peak acceleration, per unit d/T^2 (10 / sqrt(3))
EPS = 1e-9


@dataclass(frozen=True)
class JointLimits:
  max_speed: float  # m/s or rad/s
  max_accel: float  # m/s^2 or rad/s^2

  def __post_init__(self):
    if self.max_speed <= 0.0 or self.max_accel <= 0.0:
      raise ValueError('max_speed and max_accel must be > 0')


def min_time(distance: float, limits: JointLimits, profile: str = 'trapezoid') -> float:
  """Shortest time to move `distance` from stop to stop inside the limits."""
  d, v, a = abs(distance), limits.max_speed, limits.max_accel
  if d < EPS:
    return 0.0
  if profile == 'quintic':
    return max(QUINTIC_PEAK_SPEED * d / v, math.sqrt(QUINTIC_PEAK_ACCEL * d / a))
  if profile != 'trapezoid':
    raise ValueError(f'unknown profile {profile!r}, expected one of {PROFILES}')
  if d >= v * v / a:            # long move: reaches full speed and cruises
    return d / v + v / a
  return 2.0 * math.sqrt(d / a)  # short move: speeds up then straight back down


def _trapezoid_fraction(t: float, duration: float, distance: float, accel: float) -> float:
  """Distance covered at time t by a trapezoid that moves `distance` in exactly `duration`."""
  d = abs(distance)
  if d < EPS or duration <= 0.0:
    return 1.0
  # Cruise speed v that fits the move into `duration` at this acceleration:
  # d = v * (duration - v / a)  ->  v = (a T - sqrt(a^2 T^2 - 4 a d)) / 2
  disc = max(0.0, (accel * duration) ** 2 - 4.0 * accel * d)
  v = (accel * duration - math.sqrt(disc)) / 2.0
  ta = v / accel
  if t <= ta:
    covered = 0.5 * accel * t * t
  elif t < duration - ta:
    covered = 0.5 * accel * ta * ta + v * (t - ta)
  else:
    left = duration - t
    covered = d - 0.5 * accel * left * left
  return covered / d


def _quintic_fraction(t: float, duration: float) -> float:
  if duration <= 0.0:
    return 1.0
  tau = t / duration
  return tau ** 3 * (10.0 - 15.0 * tau + 6.0 * tau * tau)


@dataclass(frozen=True)
class Segment:
  """Every joint from `start` to `goal` in `duration` seconds, arriving together."""

  start: dict
  goal: dict
  duration: float
  profile: str
  accels: dict  # per joint acceleration used by the trapezoid (after synchronizing)

  def sample(self, t: float) -> dict[str, float]:
    t = min(max(t, 0.0), self.duration)
    out = {}
    for name, start in self.start.items():
      distance = self.goal[name] - start
      if self.profile == 'quintic':
        frac = _quintic_fraction(t, self.duration)
      else:
        frac = _trapezoid_fraction(t, self.duration, distance, self.accels[name])
      out[name] = start + distance * frac
    return out


def plan_segment(start: dict[str, float], goal: dict[str, float],
                 limits: dict[str, JointLimits], profile: str = 'trapezoid',
                 speed_scale: float = 1.0) -> Segment:
  """One synchronized move. Joints missing from `goal` stay where they are.

  speed_scale (0 to 1] slows the whole move down, e.g. 0.3 for the last few centimeters
  of a grasp.
  """
  if profile not in PROFILES:
    raise ValueError(f'unknown profile {profile!r}, expected one of {PROFILES}')
  if not 0.0 < speed_scale <= 1.0:
    raise ValueError('speed_scale must be in (0, 1]')
  unknown = [n for n in goal if n not in start]
  if unknown:
    raise KeyError(f'unknown joint(s): {unknown}')
  full_goal = {n: goal.get(n, v) for n, v in start.items()}
  scaled = {n: JointLimits(limits[n].max_speed * speed_scale,
                           limits[n].max_accel * speed_scale * speed_scale) for n in start}
  duration = max((min_time(full_goal[n] - start[n], scaled[n], profile) for n in start), default=0.0)
  return Segment(dict(start), full_goal, duration, profile, {n: scaled[n].max_accel for n in start})


class Trajectory:
  """Segments played one after another. sample(t) gives the joint setpoints at time t."""

  def __init__(self, segments: list[Segment]):
    if not segments:
      raise ValueError('a trajectory needs at least one segment')
    self.segments = list(segments)
    self.duration = sum(s.duration for s in segments)

  def sample(self, t: float) -> dict[str, float]:
    for seg in self.segments:
      if t <= seg.duration:
        return seg.sample(t)
      t -= seg.duration
    return dict(self.segments[-1].goal)

  @property
  def goal(self) -> dict[str, float]:
    return dict(self.segments[-1].goal)

  def times(self, dt: float):
    """Sample times from 0 to the end (inclusive), dt apart."""
    count = max(1, math.ceil(self.duration / dt))
    return [min(self.duration, i * dt) for i in range(count + 1)]


def plan_path(start: dict[str, float], waypoints: list[dict[str, float]],
              limits: dict[str, JointLimits], profile: str = 'trapezoid',
              speed_scale: float = 1.0) -> Trajectory:
  """Stop-at-each-waypoint trajectory through `waypoints` (partial dicts are fine)."""
  segments, here = [], dict(start)
  for wp in waypoints:
    seg = plan_segment(here, wp, limits, profile, speed_scale)
    segments.append(seg)
    here = seg.goal
  return Trajectory(segments)


def check_path(traj: Trajectory, guard, dt: float = 0.01) -> float | None:
  """First time (s) at which `guard(positions)` is False along the path, or None if all safe."""
  for t in traj.times(dt):
    if not guard(traj.sample(t)):
      return t
  return None


def plan_safe(start: dict[str, float], goal: dict[str, float], limits: dict[str, JointLimits],
              guard=None, groups: list[list[str]] | None = None, profile: str = 'trapezoid',
              speed_scale: float = 1.0, dt: float = 0.01) -> Trajectory | None:
  """A move from start to goal whose whole path passes `guard`, or None if none was found.

  Tries the direct move first. If that dips into something (e.g. the ground), tries
  moving one group of joints first and the rest second, for each group in `groups`
  (for the arm: shoulders first, then slides first). Returns None if nothing is safe.
  """
  def ok(traj):
    return guard is None or check_path(traj, guard, dt) is None

  direct = plan_path(start, [goal], limits, profile, speed_scale)
  if ok(direct):
    return direct
  for group in groups or []:
    first = {n: v for n, v in goal.items() if n in group}
    if not first or len(first) == len(goal):
      continue
    two_step = plan_path(start, [first, goal], limits, profile, speed_scale)
    if ok(two_step):
      return two_step
  return None
