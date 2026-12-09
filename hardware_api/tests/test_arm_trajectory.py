"""Speed profiles, synchronized segments, and the safe-path search."""

import math

import pytest

from hardware_api.arm_trajectory import (
  JointLimits,
  check_path,
  min_time,
  plan_path,
  plan_safe,
  plan_segment,
)

LIM = JointLimits(max_speed=0.5, max_accel=1.0)


def speeds_and_accels(traj, name, dt=0.001):
  ts = [i * dt for i in range(int(traj.duration / dt) + 1)]
  pos = [traj.sample(t)[name] for t in ts]
  vel = [(b - a) / dt for a, b in zip(pos, pos[1:])]
  acc = [(b - a) / dt for a, b in zip(vel, vel[1:])]
  return vel, acc


def test_min_time_long_move_cruises():
  # 1 rad at 0.5 rad/s, 1 rad/s^2: 0.5 s up, 0.5 s down, 1.5 s cruising -> 2.5 s
  assert min_time(1.0, LIM) == pytest.approx(2.5)


def test_min_time_short_move_never_reaches_full_speed():
  assert min_time(0.1, LIM) == pytest.approx(2 * math.sqrt(0.1))


def test_min_time_zero_and_bad_profile():
  assert min_time(0.0, LIM) == 0.0
  with pytest.raises(ValueError):
    min_time(1.0, LIM, 'bouncy')


@pytest.mark.parametrize('profile', ['trapezoid', 'quintic'])
@pytest.mark.parametrize('distance', [0.05, 0.4, 1.3, -0.9])
def test_profile_stays_inside_limits_and_ends_exactly(profile, distance):
  traj = plan_path({'a': 0.2}, [{'a': 0.2 + distance}], {'a': LIM}, profile)
  assert traj.sample(0.0)['a'] == pytest.approx(0.2)
  assert traj.sample(traj.duration)['a'] == pytest.approx(0.2 + distance)
  vel, acc = speeds_and_accels(traj, 'a')
  assert max(abs(v) for v in vel) <= LIM.max_speed * 1.01
  assert max(abs(a) for a in acc) <= LIM.max_accel * 1.05
  # never overshoots
  lo, hi = sorted((0.2, 0.2 + distance))
  assert all(lo - 1e-9 <= traj.sample(t)['a'] <= hi + 1e-9 for t in traj.times(0.01))


def test_joints_are_synchronized():
  limits = {'slide': JointLimits(0.05, 0.1), 'shoulder': JointLimits(0.5, 1.0)}
  seg = plan_segment({'slide': 0.0, 'shoulder': 0.0}, {'slide': 0.2, 'shoulder': 0.1}, limits)
  # the slide is the slow one; the shoulder is stretched to arrive at the same time
  assert seg.duration == pytest.approx(min_time(0.2, limits['slide']))
  half = seg.sample(seg.duration / 2)
  assert half['slide'] == pytest.approx(0.1, abs=1e-6)
  assert half['shoulder'] == pytest.approx(0.05, abs=1e-6)
  for t in (0.3 * seg.duration, 0.9 * seg.duration):
    s = seg.sample(t)
    assert 0 < s['shoulder'] < 0.1 and 0 < s['slide'] < 0.2


def test_missing_goal_joints_hold_and_unknown_joints_raise():
  seg = plan_segment({'a': 1.0, 'b': 2.0}, {'a': 0.0}, {'a': LIM, 'b': LIM})
  assert seg.sample(seg.duration / 2)['b'] == 2.0
  with pytest.raises(KeyError):
    plan_segment({'a': 1.0}, {'c': 0.0}, {'a': LIM})


def test_speed_scale_slows_the_move():
  full = plan_segment({'a': 0.0}, {'a': 1.0}, {'a': LIM})
  slow = plan_segment({'a': 0.0}, {'a': 1.0}, {'a': LIM}, speed_scale=0.5)
  assert slow.duration == pytest.approx(2 * full.duration)
  with pytest.raises(ValueError):
    plan_segment({'a': 0.0}, {'a': 1.0}, {'a': LIM}, speed_scale=0.0)


def test_waypoints_stop_at_each_one():
  traj = plan_path({'a': 0.0}, [{'a': 1.0}, {'a': 0.5}], {'a': LIM})
  first = traj.segments[0].duration
  assert traj.sample(first)['a'] == pytest.approx(1.0)
  assert traj.duration == pytest.approx(first + min_time(0.5, LIM))
  assert traj.sample(traj.duration + 5)['a'] == pytest.approx(0.5)


def test_check_path_finds_the_first_bad_time():
  traj = plan_path({'a': 0.0}, [{'a': 1.0}], {'a': LIM})
  t = check_path(traj, lambda p: p['a'] < 0.5)
  assert t is not None and traj.sample(t)['a'] >= 0.5
  assert check_path(traj, lambda p: True) is None


def test_plan_safe_moves_one_group_first_when_the_straight_path_is_bad():
  # "keep x + y >= 0": going (1, 0) -> (0, 1) straight is fine, but (1, -1) -> (-1, 1)
  # passes through (0, 0)... make a guard that forbids the middle of the straight line.
  limits = {'x': LIM, 'y': LIM}
  guard = lambda p: not (abs(p['x']) < 0.3 and abs(p['y']) < 0.3)  # noqa: E731
  start, goal = {'x': -1.0, 'y': -1.0}, {'x': 1.0, 'y': 1.0}
  assert check_path(plan_path(start, [goal], limits), guard) is not None
  traj = plan_safe(start, goal, limits, guard=guard, groups=[['x'], ['y']])
  assert traj is not None and len(traj.segments) == 2
  assert check_path(traj, guard) is None
  assert traj.goal == goal


def test_plan_safe_gives_up_when_nothing_works():
  limits = {'x': LIM}
  assert plan_safe({'x': 0.0}, {'x': 1.0}, limits, guard=lambda p: p['x'] < 0.5,
                   groups=[['x']]) is None
