"""ROS 2 node for the arms and grippers: set_arm, set_gripper. Settings: config/arm.yaml.

Two arms (left, right), each with three joints: <side>_slide (m along the L slot),
<side>_shoulder (rad, 0 = forward, + = up) and <side>_wrist_roll (rad), plus a gripper.

  set_arm(pose)      -> subscribe /arm/cmd (sensor_msgs/JointState; names from
                        arm_joint_names; partial messages are fine)
                        subscribe /arm/<side>/tip_target (geometry_msgs/Point; where to put
                        that gripper tip, m, x forward and z up from base_link; y is
                        ignored). The kinematics picks the joint values; an unreachable
                        point is ignored with a warning.
                        publish /arm/state (sensor_msgs/JointState; current commanded values)
                        publish /arm/<side>/tip (geometry_msgs/Point; where the tip is now)
                        call /arm/hold (std_srvs/Trigger) to stop moving where it is
  set_gripper(close) -> call /gripper/set (std_srvs/SetBool; data=true closes, false opens;
                        every gripper) or /gripper/<side>/set (one gripper);
                        returns at once, it does not wait for the gripper to finish
                        publish /gripper/state (sensor_msgs/JointState; names
                        '<side>_gripper', position 0.0 open ... 1.0 closed)
                        publish /gripper/holding (std_msgs/Bool, latched; changes only;
                        true if any gripper is holding something)

Safety: joint limits and speed limits always apply, and a move that would take any part
of an arm below arm_min_height (the ground) stops the arm where it is.
"""

from functools import partial

import rclpy
from geometry_msgs.msg import Point
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile
from sensor_msgs.msg import JointState
from std_msgs.msg import Bool
from std_srvs.srv import SetBool, Trigger

from .arm import arm_specs
from .arm_kinematics import (
  GEOMETRY_KEYS,
  Unreachable,
  forward,
  from_positions,
  geometry_from_config,
  inverse,
  is_safe,
  joint_names,
)
from .esp32_backend import Esp32Link
from .esp32_motors import Esp32ArmJointBackend
from .esp32_protocol import ProtocolError
from .gripper import MockGripperBackend
from .joints import CompositeJointBackend, JointController, MockJointBackend
from .servo import Esp32ServoGripperBackend, Esp32ServoJointBackend, ServoChannel


class ArmNode(Node):
  """Thin ROS wrapper around JointController (arms), the arm kinematics and GripperBackends."""

  def __init__(self):
    super().__init__('arm_node')
    param = lambda name, default: self.declare_parameter(name, default).value  # noqa: E731
    names = list(param('arm_joint_names', ['']))
    mins, maxs = list(param('arm_min', [0.0])), list(param('arm_max', [0.0]))
    specs = arm_specs(names, mins, maxs, list(param('arm_max_speed', [0.0])),
                      list(param('arm_home', [0.0])))
    self._sides = list(param('arm_sides', ['left', 'right']))
    config = {key: param(key, 0.0) for key in GEOMETRY_KEYS}
    config.update(arm_joint_names=names, arm_min=mins, arm_max=maxs)
    self._geometry = {side: geometry_from_config(config, side) for side in self._sides}
    backend_name = param('backend', 'mock')
    rate_hz = param('control_rate_hz', 50.0)
    param('mock_object_present', False)
    close_time = param('mock_gripper_close_time', 1.0)
    gripper_names = list(param('gripper_names', ['left', 'right']))

    # The slide and shoulder joints are DC motors on RoboClaws behind the ESP32. Motion is
    # planned here (JointController slews toward the target); the ESP32 only gets per-step
    # encoder targets (`A`). The wrist rolls and grippers are Maestro servos (`P`).
    if backend_name == 'mock':
      backend = MockJointBackend({s.name: s.home for s in specs})
      self._grippers = {g: MockGripperBackend(close_time=close_time) for g in gripper_names}
    elif backend_name == 'esp32':
      port = param('esp32_port', '')
      if not port:
        raise ValueError('backend esp32 needs esp32_port')
      link = Esp32Link.shared(port, param('esp32_baud', 115200))
      by_name = {s.name: s for s in specs}
      # ESTIMATES in config/arm.yaml until electrical/mechanical confirm gearing and channels.
      motor_names = list(param('arm_motor_joints', ['']))
      servo_names = list(param('arm_servo_joints', ['']))
      motors = Esp32ArmJointBackend(link, [by_name[n] for n in motor_names],
                                    list(param('arm_counts_per_unit', [0.0])))
      channels = {
        name: ServoChannel(ch, lo, hi) for name, ch, lo, hi in zip(
          servo_names, param('arm_servo_channels', [0]),
          param('arm_servo_min_us', [0.0]), param('arm_servo_max_us', [0.0]), strict=True)
      }
      servos = Esp32ServoJointBackend(link, [by_name[n] for n in servo_names], channels)
      backend = CompositeJointBackend([(motors, motor_names), (servos, servo_names)])
      use_contact = param('gripper_use_contact', False)
      self._grippers = {
        g: Esp32ServoGripperBackend(link, ch, open_us, closed_us, use_contact=use_contact and i == 0)
        for i, (g, ch, open_us, closed_us) in enumerate(zip(
          gripper_names, param('gripper_channels', [0]), param('gripper_open_us', [0.0]),
          param('gripper_closed_us', [0.0]), strict=True))
      }
    else:
      raise ValueError(f"unknown backend '{backend_name}'")
    self._arm = JointController(backend, specs, guard=self._is_safe)

    self._arm_pub = self.create_publisher(JointState, 'arm/state', 10)
    self._tip_pubs = {side: self.create_publisher(Point, f'arm/{side}/tip', 10) for side in self._sides}
    self._gripper_pub = self.create_publisher(JointState, 'gripper/state', 10)
    latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)
    self._holding_pub = self.create_publisher(Bool, 'gripper/holding', latched)
    self.create_subscription(JointState, 'arm/cmd', self._on_arm_cmd, 10)
    for side in self._sides:
      self.create_subscription(Point, f'arm/{side}/tip_target', partial(self._on_tip_target, side), 10)
    self.create_service(Trigger, 'arm/hold', self._on_hold)
    self.create_service(SetBool, 'gripper/set', partial(self._on_gripper, list(self._grippers)))
    for g in self._grippers:
      self.create_service(SetBool, f'gripper/{g}/set', partial(self._on_gripper, [g]))
    self._holding = False
    self._was_blocked = False
    self._holding_pub.publish(Bool(data=False))
    self.create_timer(1.0 / rate_hz, self._on_timer)
    self.get_logger().info(f'arm_node up with {backend_name} backend, joints {names}')

  def _is_safe(self, positions: dict[str, float]) -> bool:
    for side in self._sides:
      joints = from_positions(side, positions)
      if not is_safe(self._geometry[side], joints.slide, joints.shoulder):
        return False
    return True

  def _on_arm_cmd(self, msg: JointState) -> None:
    try:
      self._arm.command(dict(zip(msg.name, msg.position)))
    except KeyError as exc:
      self.get_logger().warn(f'/arm/cmd ignored: {exc}')

  def _on_tip_target(self, side: str, msg: Point) -> None:
    current = from_positions(side, self._arm.targets())
    try:
      joints = inverse(self._geometry[side], msg.x, msg.z, roll=current.roll, current=current)
    except Unreachable as exc:
      self.get_logger().warn(f'/arm/{side}/tip_target ignored: {exc}')
      return
    slide, shoulder, _ = joint_names(side)
    self._arm.command({slide: joints.slide, shoulder: joints.shoulder})

  def _on_hold(self, request, response):
    self._arm.hold()
    response.success = True
    response.message = 'holding'
    return response

  def _on_gripper(self, grippers: list[str], request, response):
    try:
      for g in grippers:
        self._grippers[g].set_closed(request.data)
    except ProtocolError as exc:
      response.success = False
      response.message = f'ESP32 link error: {exc}'
      return response
    response.success = True
    response.message = 'closing' if request.data else 'opening'
    return response

  def _on_timer(self) -> None:
    stamp = self.get_clock().now().to_msg()
    try:
      positions = self._arm.step()
    except ProtocolError as exc:
      self.get_logger().error(f'ESP32 link error (arm): {exc}', throttle_duration_sec=1.0)
      return
    arm_msg = JointState()
    arm_msg.header.stamp = stamp
    arm_msg.name = self._arm.names
    arm_msg.position = [positions[name] for name in arm_msg.name]
    self._arm_pub.publish(arm_msg)
    if self._arm.blocked and not self._was_blocked:
      self.get_logger().warn('arm stopped: that move would take it below arm_min_height')
    self._was_blocked = self._arm.blocked
    for side in self._sides:
      tip = forward(self._geometry[side], from_positions(side, positions))
      self._tip_pubs[side].publish(Point(x=tip.x, y=0.0, z=tip.z))

    present = self.get_parameter('mock_object_present').value
    try:
      states = {}
      for g, gripper in self._grippers.items():
        if isinstance(gripper, MockGripperBackend):
          gripper.object_present = present
        states[g] = gripper.read_state()
    except ProtocolError as exc:
      self.get_logger().error(f'ESP32 link error: {exc}', throttle_duration_sec=1.0)
      return
    gripper_msg = JointState()
    gripper_msg.header.stamp = stamp
    gripper_msg.name = [f'{g}_gripper' for g in states]
    gripper_msg.position = [state.position for state in states.values()]
    self._gripper_pub.publish(gripper_msg)
    holding = any(state.holding for state in states.values())
    if holding != self._holding:
      self._holding = holding
      self._holding_pub.publish(Bool(data=holding))

  def shutdown(self) -> None:
    """Stop the arm where it is (the RoboClaws keep holding that position)."""
    self._arm.hold()


def main(args=None):
  rclpy.init(args=args)
  node = ArmNode()
  try:
    rclpy.spin(node)
  except KeyboardInterrupt:
    pass
  finally:
    node.shutdown()
    node.destroy_node()
    rclpy.try_shutdown()


if __name__ == '__main__':
  main()
