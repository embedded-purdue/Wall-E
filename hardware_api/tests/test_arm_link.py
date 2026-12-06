"""The real arm layout (two arms: slide + shoulder motors, wrist-roll servos) over the fake ESP32."""

import math
from pathlib import Path

import pytest
import yaml

from hardware_api.arm import arm_specs
from hardware_api.arm_kinematics import forward, from_positions, geometry_from_config, inverse, is_safe
from hardware_api.esp32_backend import Esp32Link
from hardware_api.esp32_motors import Esp32ArmJointBackend
from hardware_api.fake_esp32 import FakeEsp32
from hardware_api.joints import CompositeJointBackend, JointController, JointSpec, MockJointBackend
from hardware_api.servo import Esp32ServoJointBackend, ServoChannel

PARAMS = yaml.safe_load(
  (Path(__file__).resolve().parents[1] / 'config' / 'arm.yaml').read_text())['arm_node']['ros__parameters']


class FakeClock:
  def __init__(self):
    self.t = 0.0

  def __call__(self):
    return self.t


@pytest.fixture
def clock():
  return FakeClock()


def build(clock):
  """The esp32-backend arm exactly as arm_node wires it from config/arm.yaml."""
  esp = FakeEsp32(clock=clock, send_ready=False)
  link = Esp32Link(esp)
  p = PARAMS
  specs = arm_specs(p['arm_joint_names'], p['arm_min'], p['arm_max'], p['arm_max_speed'], p['arm_home'])
  by_name = {s.name: s for s in specs}
  motors = Esp32ArmJointBackend(link, [by_name[n] for n in p['arm_motor_joints']], p['arm_counts_per_unit'])
  channels = {n: ServoChannel(c, lo, hi) for n, c, lo, hi in zip(
    p['arm_servo_joints'], p['arm_servo_channels'], p['arm_servo_min_us'], p['arm_servo_max_us'])}
  servos = Esp32ServoJointBackend(link, [by_name[n] for n in p['arm_servo_joints']], channels)
  backend = CompositeJointBackend([(motors, p['arm_motor_joints']), (servos, p['arm_servo_joints'])])
  geos = {side: geometry_from_config(p, side) for side in p['arm_sides']}

  def guard(positions):
    return all(is_safe(geos[s], *_slide_shoulder(s, positions)) for s in geos)

  return esp, JointController(backend, specs, clock=clock, guard=guard), geos


def _slide_shoulder(side, positions):
  j = from_positions(side, positions)
  return j.slide, j.shoulder


def run(arm, clock, seconds, dt=0.02):
  for _ in range(round(seconds / dt)):
    clock.t += dt
    arm.step()


def test_config_lists_line_up():
  p = PARAMS
  n = len(p['arm_joint_names'])
  for key in ('arm_min', 'arm_max', 'arm_max_speed', 'arm_home'):
    assert len(p[key]) == n, key
  assert len(p['arm_counts_per_unit']) == len(p['arm_motor_joints']) == 4  # "Arm 1 to 4"
  assert set(p['arm_motor_joints']) | set(p['arm_servo_joints']) == set(p['arm_joint_names'])
  assert not set(p['arm_motor_joints']) & set(p['arm_servo_joints'])
  for key in ('gripper_channels', 'gripper_open_us', 'gripper_closed_us'):
    assert len(p[key]) == len(p['gripper_names']), key
  used = p['arm_servo_channels'] + p['gripper_channels']
  assert len(set(used)) == len(used) and not set(used) & {0, 1, 2, 3}  # head and eyes are 0-3


def test_tip_target_moves_motors_through_a_and_roll_through_p(clock):
  esp, arm, geos = build(clock)
  arm.step()
  target = inverse(geos['left'], 0.6, 0.35, roll=0.5)
  arm.command({'left_slide': target.slide, 'left_shoulder': target.shoulder, 'left_wrist_roll': 0.5})
  run(arm, clock, 10.0)
  assert arm.at_target()
  p = PARAMS
  cpu = dict(zip(p['arm_motor_joints'], p['arm_counts_per_unit']))
  assert esp.arm[0] == round(target.slide * cpu['left_slide'])
  assert esp.arm[1] == round(target.shoulder * cpu['left_shoulder'])
  assert esp.arm[2:] == [0, 0]  # right arm stayed home
  assert esp.servos[5] == pytest.approx(1500 + 0.5 / math.pi * 2 * 500, abs=1)  # left wrist roll
  tip = forward(geos['left'], from_positions('left', arm.targets()))
  assert tip.x == pytest.approx(0.6) and tip.z == pytest.approx(0.35)


def test_guard_stops_the_arm_before_the_ground(clock):
  esp, arm, geos = build(clock)
  arm.step()
  arm.command({'left_shoulder': -1.5})  # pointing down from the top leg: tip would hit the ground
  run(arm, clock, 5.0)
  assert arm.blocked
  shoulder = arm.targets()['left_shoulder']
  assert -1.5 < shoulder < 0.0
  assert is_safe(geos['left'], 0.0, shoulder)
  tip = forward(geos['left'], from_positions('left', arm.targets()))
  assert tip.z >= PARAMS['arm_min_height'] - 1e-9
  assert tip.z < PARAMS['arm_min_height'] + 0.02  # stopped close to the line, not early
  arm.command({'left_shoulder': 0.3})  # a new, safe command clears it
  assert not arm.blocked
  run(arm, clock, 5.0)
  assert arm.at_target()


def test_composite_backend_routes_by_name():
  a, b = MockJointBackend({'x': 0.0}), MockJointBackend({'y': 0.0})
  both = CompositeJointBackend([(a, ['x']), (b, ['y'])])
  both.set_positions({'x': 1.0, 'y': 2.0})
  assert a.read_positions() == {'x': 1.0} and b.read_positions() == {'y': 2.0}
  assert both.read_positions() == {'x': 1.0, 'y': 2.0}
  with pytest.raises(KeyError):
    both.set_positions({'z': 1.0})
  with pytest.raises(ValueError):
    CompositeJointBackend([(a, ['x']), (b, ['x'])])


def test_guard_lets_an_unsafe_start_move():
  # If the arm somehow starts in an unsafe pose, the guard must not freeze it there.
  specs = [JointSpec('j', -1.0, 1.0, 1.0)]
  t = [0.0]
  arm = JointController(MockJointBackend({'j': 0.0}), specs, clock=lambda: t[0],
                        guard=lambda pos: pos['j'] >= 0.5)
  arm.command({'j': 1.0})
  arm.step()
  t[0] = 1.0
  assert arm.step()['j'] == pytest.approx(1.0)
