"""Saved poses (config/arm_poses.yaml)."""

import pytest

from arm_fixtures import GEOS, PARAMS, POSES, SIDES
from hardware_api.arm_kinematics import ArmJoints, Unreachable, forward
from hardware_api.arm_poses import PoseBook


def test_every_saved_pose_is_safe_for_both_arms():
  assert POSES.problems(GEOS) == []


def test_template_poses_exist():
  assert {'home', 'stow', 'carry', 'handoff', 'crusher_drop'} <= set(POSES.names)


def test_home_pose_is_the_power_up_pose():
  names = PARAMS['arm_joint_names']
  home = dict(zip(names, PARAMS['arm_home']))
  for side in SIDES:
    j = POSES.resolve('home', side, GEOS[side])
    assert (j.slide, j.shoulder, j.roll) == (home[f'{side}_slide'], home[f'{side}_shoulder'],
                                            home[f'{side}_wrist_roll'])


def test_tip_pose_puts_the_tip_where_it_says():
  kf = POSES.keyframe('carry', 'left')
  j = POSES.resolve('carry', 'left', GEOS['left'])
  tip = forward(GEOS['left'], j)
  assert (tip.x, tip.z) == pytest.approx(kf.tip, abs=1e-6)


def test_per_side_override_and_errors():
  book = PoseBook({'poses': {'p': {'joints': [0, 0.5, 0], 'right': {'joints': [0.1, 0.2, 0]}}}},
                  SIDES)
  assert book.keyframe('p', 'left').joints == ArmJoints(0, 0.5, 0)
  assert book.keyframe('p', 'right').joints == ArmJoints(0.1, 0.2, 0)
  with pytest.raises(KeyError):
    book.keyframe('nope', 'left')
  with pytest.raises(ValueError):
    PoseBook({'poses': {'p': {'joints': [0, 0, 0], 'tip': [0.5, 0.5]}}}, SIDES)
  with pytest.raises(ValueError):
    PoseBook({'poses': {'p': {'joints': [0, 0]}}}, SIDES)


def test_unsafe_pose_is_reported_and_refused():
  book = PoseBook({'poses': {'floor': {'joints': [0.0, -1.5, 0.0]}, 'far': {'tip': [3.0, 0.5]}}}, SIDES)
  assert sorted(book.problems(GEOS)) == ['left far', 'left floor', 'right far', 'right floor']
  with pytest.raises(Unreachable):
    book.resolve('floor', 'left', GEOS['left'])


def test_is_at_uses_the_stowed_tolerances():
  stow = POSES.resolve('stow', 'left', GEOS['left'])
  assert POSES.is_at('stow', 'left', GEOS['left'], stow)
  assert POSES.is_at('stow', 'left', GEOS['left'], ArmJoints(stow.slide + 0.005, stow.shoulder - 0.03))
  assert not POSES.is_at('stow', 'left', GEOS['left'], ArmJoints(stow.slide, stow.shoulder - 0.2))
