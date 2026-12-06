"""Arm kinematics: forward, inverse, reach and safety checks."""

import math
import random
from pathlib import Path

import pytest
import yaml

from hardware_api.arm_kinematics import (
  ArmGeometry,
  ArmJoints,
  Unreachable,
  clear_of_ground,
  forward,
  from_positions,
  geometry_from_config,
  inverse,
  is_safe,
  reachable,
  shoulder_position,
  solutions,
  to_targets,
)

# Same numbers as config/arm.yaml (Onshape, Dec 5; slot height remeasured Dec 6).
H = 0.424056  # top leg of the slot above the ground
GEO = ArmGeometry(slot_rear_x=0.0, slot_height=H, slot_length=0.230, slot_drop=0.175,
                  arm_length=0.420367, gripper_length=0.132282,
                  slide_min=0.0, slide_max=0.405,
                  shoulder_min=-math.pi / 2, shoulder_max=math.pi / 2, min_height=0.02)


def close(a, b, tol=1e-6):
  return abs(a - b) <= tol


def test_shoulder_follows_the_l_slot():
  assert shoulder_position(GEO, 0.0) == (0.0, H)
  assert shoulder_position(GEO, 0.230) == pytest.approx((0.230, H))
  assert shoulder_position(GEO, 0.330) == pytest.approx((0.230, H - 0.100))  # 10 cm down the front leg
  assert shoulder_position(GEO, 0.405) == pytest.approx((0.230, H - 0.175))


def test_forward_straight_out_and_straight_up():
  tip = forward(GEO, ArmJoints(0.1, 0.0, roll=0.3))
  assert tip.x == pytest.approx(0.1 + GEO.reach)
  assert tip.z == pytest.approx(H)
  assert tip.roll == 0.3 and tip.pitch == 0.0
  up = forward(GEO, ArmJoints(0.0, math.pi / 2))
  assert up.x == pytest.approx(0.0) and up.z == pytest.approx(H + GEO.reach)


def test_inverse_of_a_simple_point():
  # Straight out from the corner of the slot.
  joints = inverse(GEO, 0.230 + GEO.reach, H)
  assert joints.slide == pytest.approx(0.230)
  assert joints.shoulder == pytest.approx(0.0, abs=1e-6)


def test_round_trip_fk_ik_fk_for_random_safe_poses():
  rng = random.Random(7)
  checked = 0
  while checked < 500:
    pose = ArmJoints(rng.uniform(GEO.slide_min, GEO.slide_max),
                     rng.uniform(GEO.shoulder_min, GEO.shoulder_max), rng.uniform(-1.5, 1.5))
    if not is_safe(GEO, pose.slide, pose.shoulder):
      continue
    tip = forward(GEO, pose)
    joints = inverse(GEO, tip.x, tip.z, roll=pose.roll)
    again = forward(GEO, joints)
    assert close(again.x, tip.x) and close(again.z, tip.z) and again.roll == pose.roll
    assert is_safe(GEO, joints.slide, joints.shoulder)
    checked += 1


def test_inverse_prefers_the_pose_closest_to_current():
  rng = random.Random(3)
  checked = 0
  while checked < 200:
    pose = ArmJoints(rng.uniform(0.0, 0.405), rng.uniform(-0.3, 1.5))
    if not is_safe(GEO, pose.slide, pose.shoulder):
      continue
    tip = forward(GEO, pose)
    joints = inverse(GEO, tip.x, tip.z, current=pose)
    assert close(joints.slide, pose.slide) and close(joints.shoulder, pose.shoulder)
    checked += 1


def test_points_with_two_answers_return_both():
  # High up in front, the tip can be reached from the top leg or from partway down the front leg.
  tip = forward(GEO, ArmJoints(0.18, 0.7))
  options = solutions(GEO, tip.x, tip.z)
  assert len(options) == 2
  assert any(sol.slide > GEO.slot_length for sol in options)
  for sol in options:
    got = forward(GEO, sol)
    assert close(got.x, tip.x) and close(got.z, tip.z)


def test_too_far_is_unreachable():
  assert not reachable(GEO, 2.0, 0.2)
  with pytest.raises(Unreachable):
    inverse(GEO, 2.0, 0.2)
  with pytest.raises(Unreachable):
    inverse(GEO, math.nan, 0.2)


def test_ground_is_off_limits():
  # The arm is too long to point straight down from the top leg: the tip would be underground.
  assert not clear_of_ground(GEO, 0.0, -math.pi / 2)
  assert not is_safe(GEO, 0.0, -math.pi / 2)
  # A point on the ground (below min_height) is never reachable.
  assert not reachable(GEO, 0.4, 0.0)
  # Can height in front works, from about 0.41 to 0.75 m forward of the slot's rear end.
  assert reachable(GEO, 0.6, 0.05)
  assert not reachable(GEO, 0.3, 0.05)  # too close in: the arm is one fixed length
  # The bottom of the front leg is about 0.249 m up, so pointing forward from there is fine.
  assert is_safe(GEO, GEO.slide_max, 0.0)


def test_limits_are_respected():
  narrow = ArmGeometry(**{**GEO.__dict__, 'shoulder_min': -0.2, 'shoulder_max': 0.2})
  assert not reachable(narrow, 0.0, H + GEO.reach)  # would need straight up
  assert reachable(GEO, 0.0, H + GEO.reach)
  for sol in solutions(GEO, 0.5, 0.3):
    assert GEO.slide_min <= sol.slide <= GEO.slide_max
    assert GEO.shoulder_min <= sol.shoulder <= GEO.shoulder_max


def test_geometry_checks_its_numbers():
  with pytest.raises(ValueError):
    ArmGeometry(**{**GEO.__dict__, 'slide_max': 0.5})  # longer than the slot
  with pytest.raises(ValueError):
    ArmGeometry(**{**GEO.__dict__, 'shoulder_min': 1.0, 'shoulder_max': 0.0})


def test_joint_name_helpers():
  targets = to_targets('left', ArmJoints(0.1, 0.2, 0.3))
  assert targets == {'left_slide': 0.1, 'left_shoulder': 0.2, 'left_wrist_roll': 0.3}
  assert from_positions('left', targets) == ArmJoints(0.1, 0.2, 0.3)


def test_config_home_pose_is_safe():
  params = yaml.safe_load((Path(__file__).resolve().parents[1] / 'config' / 'arm.yaml').read_text())
  p = params['arm_node']['ros__parameters']
  homes = dict(zip(p['arm_joint_names'], p['arm_home']))
  for side in p['arm_sides']:
    geo = geometry_from_config(p, side)
    home = from_positions(side, homes)
    assert is_safe(geo, home.slide, home.shoulder)
