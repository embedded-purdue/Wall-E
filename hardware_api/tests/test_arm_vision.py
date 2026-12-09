"""Pixel + depth to a point the arm can reach, and what to do when it cannot."""

import math

import pytest

from arm_fixtures import GEOS, PARAMS, SIDES
from hardware_api.arm_kinematics import reachable
from hardware_api.arm_vision import (
  camera_to_base,
  median_depth,
  odom_to_base,
  pixel_to_camera,
  plan_reach,
  reach_window,
)
from hardware_api.urdf_model import UrdfModel

MODEL = UrdfModel()
SIDE_Y = dict(zip(SIDES, PARAMS['arm_side_y']))


def test_median_depth_skips_bad_pixels():
  grid = {(x, y): 1.0 for x in range(5) for y in range(5)}
  grid[(2, 2)] = math.nan
  grid[(1, 1)] = 9.0  # one wild reading

  def depth_at(x, y):
    if (x, y) not in grid:
      raise IndexError
    return grid[(x, y)]
  assert median_depth(depth_at, 2, 2) == 1.0
  assert median_depth(depth_at, 0, 0) == 1.0  # window hangs off the image
  assert math.isnan(median_depth(lambda x, y: math.nan, 2, 2))


def test_pixel_to_camera():
  assert pixel_to_camera(320, 240, 2.0, 600, 600, 320, 240) == (0.0, 0.0, 2.0)
  x, y, z = pixel_to_camera(380, 180, 1.0, 600, 600, 320, 240)
  assert (x, y, z) == pytest.approx((0.1, -0.1, 1.0))
  with pytest.raises(ValueError):
    pixel_to_camera(1, 1, math.nan, 600, 600, 320, 240)


def test_camera_to_base_straight_ahead_and_tilted():
  # 1 m straight out of the camera, head level: 1 m in front of the camera
  x, y, z = camera_to_base((0.0, 0.0, 1.0), MODEL)
  assert (x, y, z) == pytest.approx((1.11, 0.0, 0.625), abs=1e-4)
  # head tilted down 45 deg (positive tilt = nose down): the point drops
  x2, _, z2 = camera_to_base((0.0, 0.0, 1.0), MODEL, head_tilt=math.pi / 4)
  assert z2 < 0.625 - 0.6 and x2 < 1.11


def test_odom_to_base():
  assert odom_to_base((2.0, 1.0, 0.1), 1.0, 1.0, 0.0) == pytest.approx((1.0, 0.0, 0.1))
  assert odom_to_base((1.0, 2.0, 0.0), 1.0, 1.0, math.pi / 2) == pytest.approx((1.0, 0.0, 0.0))


def test_object_in_the_left_plane_is_ready():
  r = plan_reach((0.55, 0.275, 0.05), GEOS, SIDE_Y)
  assert r.ready and r.side == 'left' and r.reason == ''
  assert reachable(GEOS['left'], r.x, r.z)


def test_low_object_is_aimed_at_grasp_min_z():
  r = plan_reach((0.55, -0.27, 0.0), GEOS, SIDE_Y, grasp_min_z=0.03)
  assert r.side == 'right' and r.z == 0.03 and r.ready


@pytest.mark.parametrize('point', [(1.2, 0.0, 0.05), (0.9, 0.6, 0.05), (1.5, -0.4, 0.05)])
def test_off_plane_object_gets_a_turn_and_drive_that_work(point):
  r = plan_reach(point, GEOS, SIDE_Y)
  assert not r.ready and r.reason == 'off_plane'
  # pretend to turn and drive as told, then look again
  x, y = point[0], point[1]
  c, s = math.cos(r.turn), math.sin(r.turn)
  x, y = c * x + s * y, -s * x + c * y
  x -= r.drive
  again = plan_reach((x, y, point[2]), GEOS, SIDE_Y)
  assert again.ready and again.side == r.side


def test_in_plane_but_too_far_says_drive():
  r = plan_reach((1.1, 0.27, 0.05), GEOS, SIDE_Y)
  assert r.reason == 'too_far' and r.turn == 0.0 and r.drive > 0
  near, far = reach_window(GEOS['left'], 0.05)
  assert near <= 1.1 - r.drive <= far


def test_too_high_is_unreachable():
  assert plan_reach((0.5, 0.27, 2.0), GEOS, SIDE_Y).reason == 'unreachable'
