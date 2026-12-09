"""The URDF reader, and the URDF agreeing with the arm kinematics (the FK cross-check)."""

import math

import pytest

from arm_fixtures import GEOS, PARAMS, SIDES
from hardware_api.arm_kinematics import ArmJoints, forward, urdf_joint_values
from hardware_api.urdf_model import UrdfModel

MODEL = UrdfModel()


@pytest.mark.parametrize('side', SIDES)
@pytest.mark.parametrize('slide', [0.0, 0.1, 0.23, 0.3, 0.405])
@pytest.mark.parametrize('shoulder', [-0.6, 0.0, 0.7, 1.5])
def test_urdf_tip_matches_arm_kinematics(side, slide, shoulder):
  geo = GEOS[side]
  joints = ArmJoints(slide, shoulder, 0.4)
  x, y, z = MODEL.point(f'{side}_gripper_tip', urdf_joint_values(geo, side, joints))
  tip = forward(geo, joints)
  assert (x, z) == pytest.approx((tip.x, tip.z), abs=1e-6)
  assert y == pytest.approx(PARAMS['arm_side_y'][SIDES.index(side)])


def test_slide_splits_at_the_corner():
  geo = GEOS['left']
  v = urdf_joint_values(geo, 'left', ArmJoints(0.3, 0.0))
  assert v['left_slide_x'] == pytest.approx(0.23) and v['left_slide_drop'] == pytest.approx(0.07)
  v = urdf_joint_values(geo, 'left', ArmJoints(0.1, 0.0))
  assert v['left_slide_x'] == pytest.approx(0.1) and v['left_slide_drop'] == 0.0


def test_camera_frame_follows_the_head():
  ahead = MODEL.point('camera_link')
  assert ahead == pytest.approx((0.11, 0.0, 0.625))
  # pan 90 deg left: the camera (6 cm in front of the tilt axis) swings to the left
  x, y, _ = MODEL.point('camera_link', {'head_pan': math.pi / 2})
  assert (x, y) == pytest.approx((0.05, 0.06))
  # optical frame: z forward, x right, y down
  m = MODEL.transform('camera_optical_frame')
  assert [m[r][2] for r in range(3)] == pytest.approx([1, 0, 0], abs=1e-5)
  assert [m[r][0] for r in range(3)] == pytest.approx([0, -1, 0], abs=1e-5)
  assert [m[r][1] for r in range(3)] == pytest.approx([0, 0, -1], abs=1e-5)


def test_transform_errors_and_identity():
  assert MODEL.point('base_link') == (0.0, 0.0, 0.0)
  with pytest.raises(ValueError):
    MODEL.transform('camera_link', base='left_gripper')
