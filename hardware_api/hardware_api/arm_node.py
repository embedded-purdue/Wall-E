"""ROS 2 node for the arms and grippers. Settings: config/arm.yaml and config/arm_poses.yaml.

Two arms (left, right), each with three joints: <side>_slide (m along the L slot),
<side>_shoulder (rad, 0 = forward, + = up) and <side>_wrist_roll (rad), plus a gripper.
All the logic is in ArmCore (arm_core.py) and the templates (arm_sequences.py); this node
only turns topics and services into calls on them.

Moving the arm (planned, smooth moves; see arm_trajectory.py):
  subscribe /arm/<side>/tip_target (geometry_msgs/Point) put that gripper tip at (x, z),
            m, x forward and z up from base_link, y ignored. Unreachable points are ignored.
  subscribe /arm/<side>/pose (std_msgs/String) move that arm to a saved pose (arm_poses.yaml)
  subscribe /arm/pose (std_msgs/String) move both arms to a saved pose
  subscribe /arm/cmd (sensor_msgs/JointState) direct joint targets, slewed at max speed
            (for jogging and tests; partial messages are fine)
  call /arm/hold (std_srvs/Trigger) stop where it is (also cancels a template)
  call /arm/enable (std_srvs/Trigger) operator: the arm is at home and clear, allow
            motion; also clears a tracking fault
  publish /arm/state (sensor_msgs/JointState) current commanded joint values
  publish /arm/<side>/tip (geometry_msgs/Point) where that tip is now
  publish /joint_states (sensor_msgs/JointState) the URDF's joint names, for
            robot_state_publisher (the slide is split into <side>_slide_x and _slide_drop)
  publish /arm/status (std_msgs/String, latched; changes only) idle, moving, done,
            disabled, or why the last move failed (unreachable, blocked, tracking_error...)
  publish /arm/stowed (std_msgs/Bool, latched; changes only) both arms at `stow`;
            crusher_node refuses to run unless this is true

Action templates (one at a time; progress on /arm/sequence):
  subscribe /arm/<side>/pick (geometry_msgs/Point) pick up the object at (x, z)
  subscribe /arm/<side>/place (geometry_msgs/Point) put the held object down at (x, z)
  call /arm/<side>/handoff (std_srvs/Trigger) hold it out to a person and let go
  call /arm/<side>/drop_in_crusher (std_srvs/Trigger) drop it in the crusher and stow
            both arms (the crush skill then calls /crusher/run)
  call /arm/stow (std_srvs/Trigger) both arms to `stow`
  publish /arm/sequence (std_msgs/String, latched): "<id> <template> <status> <stage> <reason>",
            id counts up with every template request (a refused one too), status =
            running, succeeded or failed; '-' for an empty stage or reason. The skills
            (skills/arm_skills.py) start templates and follow them here.

Grippers:
  call /gripper/set (std_srvs/SetBool; true closes; every gripper) or /gripper/<side>/set
  publish /gripper/state (sensor_msgs/JointState; '<side>_gripper', 0 open ... 1 closed)
  publish /gripper/holding (std_msgs/Bool, latched; changes only; true if any is holding)

Safety: joint, speed and acceleration limits always apply; every planned path is checked
for the ground before it starts; a step that would take any part of an arm below
arm_min_height stops the arm; and on the esp32 backend the arm stops if the encoders fall
too far behind the plan.
"""

from functools import partial
from pathlib import Path

import rclpy
from geometry_msgs.msg import Point
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile
from sensor_msgs.msg import JointState
from std_msgs.msg import Bool, String
from std_srvs.srv import SetBool, Trigger

from . import arm_sequences as seq
from .arm import arm_specs
from .arm_core import ArmCore
from .arm_kinematics import GEOMETRY_KEYS, forward, from_positions, geometry_from_config, urdf_joint_values
from .arm_learning import MoveLog, TipCorrection
from .arm_poses import DEFAULT_POSES, PoseBook
from .esp32_backend import Esp32Link
from .esp32_motors import Esp32ArmJointBackend
from .esp32_protocol import ProtocolError
from .gripper import MockGripperBackend
from .joints import CompositeJointBackend, MockJointBackend
from .servo import Esp32ServoGripperBackend, Esp32ServoJointBackend, ServoChannel


def _poses_path(configured: str) -> Path:
  if configured:
    return Path(configured)
  try:
    from ament_index_python.packages import get_package_share_directory
    return Path(get_package_share_directory('hardware_api')) / 'config' / 'arm_poses.yaml'
  except Exception:  # not installed with colcon: use the source tree's copy
    return DEFAULT_POSES


class ArmNode(Node):
  """Thin ROS wrapper around ArmCore and the action templates."""

  def __init__(self):
    super().__init__('arm_node')
    param = lambda name, default: self.declare_parameter(name, default).value  # noqa: E731
    names = list(param('arm_joint_names', ['']))
    mins, maxs = list(param('arm_min', [0.0])), list(param('arm_max', [0.0]))
    specs = arm_specs(names, mins, maxs, list(param('arm_max_speed', [0.0])),
                      list(param('arm_home', [0.0])))
    accels = dict(zip(names, param('arm_max_accel', [0.0]), strict=True))
    self._sides = list(param('arm_sides', ['left', 'right']))
    config = {key: param(key, 0.0) for key in GEOMETRY_KEYS}
    config.update(arm_joint_names=names, arm_min=mins, arm_max=maxs)
    geometries = {side: geometry_from_config(config, side) for side in self._sides}
    poses = PoseBook.load(_poses_path(param('arm_poses_file', '')), self._sides)
    bad = poses.problems(geometries)
    if bad:
      raise ValueError(f'arm_poses.yaml: these poses are unsafe or out of reach: {bad}')
    self._settings = poses.settings
    backend_name = param('backend', 'mock')
    rate_hz = param('control_rate_hz', 50.0)
    param('mock_object_present', False)
    close_time = param('mock_gripper_close_time', 1.0)
    gripper_names = list(param('gripper_names', ['left', 'right']))
    tolerance = dict(zip(names, param('arm_track_tolerance', [0.0] * len(names)), strict=True))
    require_enable = param('arm_require_enable', True)

    # The slide and shoulder joints are DC motors on RoboClaws behind the ESP32. Motion is
    # planned here (ArmCore); the ESP32 only gets per-tick encoder targets (`A`). The
    # wrist rolls and grippers are Maestro servos (`P`).
    measure = None
    if backend_name == 'mock':
      backend = MockJointBackend({s.name: s.home for s in specs})
      grippers = {g: MockGripperBackend(close_time=close_time) for g in gripper_names}
      senses = {g: True for g in gripper_names}
      require_enable, tolerance = False, {}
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
      measure = motors.read_positions  # only the motors have encoders worth checking
      use_contact = param('gripper_use_contact', False)
      grippers, senses = {}, {}
      for i, (g, ch, open_us, closed_us) in enumerate(zip(
          gripper_names, param('gripper_channels', [0]), param('gripper_open_us', [0.0]),
          param('gripper_closed_us', [0.0]), strict=True)):
        grippers[g] = Esp32ServoGripperBackend(link, ch, open_us, closed_us,
                                               use_contact=use_contact and i == 0)
        senses[g] = use_contact and i == 0
    else:
      raise ValueError(f"unknown backend '{backend_name}'")
    # The trainable layer (arm_learning.py): log every move for training, and optionally
    # apply a learned tip correction trained by train_arm_model.
    log_file = param('arm_log_file', '')
    correction_file = param('arm_correction_file', '')
    correction = None
    if correction_file:
      correction = TipCorrection.load(correction_file, enabled=param('arm_correction_enabled', False))
    self._core = ArmCore(backend, specs, geometries, accels, poses, grippers, senses,
                         profile=param('arm_profile', 'trapezoid'), require_enable=require_enable,
                         track_tolerance=tolerance, measure=measure,
                         track_every=param('arm_track_every', 5),
                         track_fault_reads=param('arm_track_fault_reads', 3),
                         correction=correction, move_log=MoveLog(log_file) if log_file else None)
    self._runner: seq.SequenceRunner | None = None
    self._runner_name = ''
    self._runner_id = 0
    self._seq_id = 0

    latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)
    self._arm_pub = self.create_publisher(JointState, 'arm/state', 10)
    self._urdf_pub = self.create_publisher(JointState, 'joint_states', 10)
    self._tip_pubs = {side: self.create_publisher(Point, f'arm/{side}/tip', 10) for side in self._sides}
    self._status_pub = self.create_publisher(String, 'arm/status', latched)
    self._stowed_pub = self.create_publisher(Bool, 'arm/stowed', latched)
    self._seq_pub = self.create_publisher(String, 'arm/sequence', latched)
    self._gripper_pub = self.create_publisher(JointState, 'gripper/state', 10)
    self._holding_pub = self.create_publisher(Bool, 'gripper/holding', latched)

    self.create_subscription(JointState, 'arm/cmd', self._on_arm_cmd, 10)
    self.create_subscription(String, 'arm/pose', partial(self._on_pose, None), 10)
    for side in self._sides:
      self.create_subscription(Point, f'arm/{side}/tip_target', partial(self._on_tip_target, side), 10)
      self.create_subscription(String, f'arm/{side}/pose', partial(self._on_pose, side), 10)
      self.create_subscription(Point, f'arm/{side}/pick', partial(self._on_point_template, 'pick', side), 10)
      self.create_subscription(Point, f'arm/{side}/place', partial(self._on_point_template, 'place', side), 10)
      self.create_service(Trigger, f'arm/{side}/handoff', partial(self._on_trigger_template, 'handoff', side))
      self.create_service(Trigger, f'arm/{side}/drop_in_crusher',
                          partial(self._on_trigger_template, 'drop_in_crusher', side))
    self.create_service(Trigger, 'arm/stow', partial(self._on_trigger_template, 'stow', None))
    self.create_service(Trigger, 'arm/hold', self._on_hold)
    self.create_service(Trigger, 'arm/enable', self._on_enable)
    self.create_service(SetBool, 'gripper/set', partial(self._on_gripper, list(grippers)))
    for g in grippers:
      self.create_service(SetBool, f'gripper/{g}/set', partial(self._on_gripper, [g]))

    self._holding = False
    self._status = ''
    self._stowed: bool | None = None
    self._seq_text = ''
    self._holding_pub.publish(Bool(data=False))
    self.create_timer(1.0 / rate_hz, self._on_timer)
    gate = ' (call /arm/enable once the arm is at home)' if require_enable else ''
    self.get_logger().info(f'arm_node up with {backend_name} backend, joints {names}{gate}')

  # ---- moves ----------------------------------------------------------------------

  def _report(self, what: str, ok: bool, why: str) -> None:
    if not ok:
      self.get_logger().warn(f'{what} refused: {why}')

  def _busy(self, what: str) -> bool:
    if self._runner is not None and self._runner.status == seq.RUNNING:
      self.get_logger().warn(f'{what} ignored: {self._runner_name} is running (call /arm/hold to stop it)')
      return True
    return False

  def _on_arm_cmd(self, msg: JointState) -> None:
    if not self._busy('/arm/cmd'):
      self._report('/arm/cmd', *self._core.jog(dict(zip(msg.name, msg.position))))

  def _on_tip_target(self, side: str, msg: Point) -> None:
    if not self._busy(f'/arm/{side}/tip_target'):
      self._report(f'/arm/{side}/tip_target', *self._core.move_tip(side, msg.x, msg.z))

  def _on_pose(self, side, msg: String) -> None:
    topic = f'/arm/{side}/pose' if side else '/arm/pose'
    if not self._busy(topic):
      self._report(topic, *self._core.move_pose(msg.data.strip(), side))

  def _on_hold(self, request, response):
    if self._runner is not None:
      self._runner.cancel()
    self._core.hold()
    response.success, response.message = True, 'holding'
    return response

  def _on_enable(self, request, response):
    response.success, response.message = self._core.enable()
    return response

  # ---- templates ------------------------------------------------------------------

  def _start(self, name: str, build) -> tuple[bool, str]:
    """Start a template. Every request gets the next id, so a caller (the skills) can
    tell the answer to its own request apart from an older, latched one."""
    self._seq_id += 1
    if self._busy(name):
      self._seq_pub.publish(String(data=f'{self._seq_id} {name} failed - busy'))
      self._seq_text = ''
      return False, 'another template is running'
    self._runner_name = name
    try:
      steps = build()
    except seq.TemplateError as exc:
      self._runner = None
      self._publish_sequence(f'{self._seq_id} {name} failed - {exc.reason}')
      return False, f'{exc.reason}: {exc}'
    self._runner = seq.SequenceRunner(self._core, steps)
    self._runner_id = self._seq_id
    self._publish_sequence(f'{self._seq_id} {name} running - -')
    return True, f'{name} started'

  def _on_point_template(self, name: str, side: str, msg: Point) -> None:
    geo = self._core.geometries[side]
    make = seq.pick if name == 'pick' else seq.place
    ok, why = self._start(name, lambda: make(side, msg.x, msg.z, geo, self._settings))
    self._report(f'/arm/{side}/{name}', ok, why)

  def _on_trigger_template(self, name: str, side, request, response):
    builders = {
      'handoff': lambda: seq.handoff(side, self._settings),
      'drop_in_crusher': lambda: seq.crush(side, self._settings, run_crusher=False),
      'stow': seq.stow,
    }
    response.success, response.message = self._start(name, builders[name])
    return response

  def _publish_sequence(self, text: str) -> None:
    if text != self._seq_text:
      self._seq_text = text
      self._seq_pub.publish(String(data=text))

  # ---- grippers -------------------------------------------------------------------

  def _on_gripper(self, grippers: list[str], request, response):
    try:
      for g in grippers:
        self._core.set_gripper(g, request.data)
    except ProtocolError as exc:
      response.success = False
      response.message = f'ESP32 link error: {exc}'
      return response
    response.success = True
    response.message = 'closing' if request.data else 'opening'
    return response

  # ---- tick -----------------------------------------------------------------------

  def _on_timer(self) -> None:
    stamp = self.get_clock().now().to_msg()
    try:
      positions = self._core.step()
      if self._runner is not None and self._runner.status == seq.RUNNING:
        self._runner.step()
    except ProtocolError as exc:
      self.get_logger().error(f'ESP32 link error (arm): {exc}', throttle_duration_sec=1.0)
      return
    if self._runner is not None:
      r = self._runner
      self._publish_sequence(f'{self._runner_id} {self._runner_name} {r.status} {r.stage or "-"} {r.reason or "-"}')

    arm_msg = JointState()
    arm_msg.header.stamp = stamp
    arm_msg.name = self._core.controller.names
    arm_msg.position = [positions[name] for name in arm_msg.name]
    self._arm_pub.publish(arm_msg)
    urdf = {}
    for side in self._sides:
      joints = from_positions(side, positions)
      geo = self._core.geometries[side]
      tip = forward(geo, joints)
      self._tip_pubs[side].publish(Point(x=tip.x, y=0.0, z=tip.z))
      urdf.update(urdf_joint_values(geo, side, joints))
    urdf_msg = JointState()
    urdf_msg.header.stamp = stamp
    urdf_msg.name = list(urdf)
    urdf_msg.position = list(urdf.values())
    self._urdf_pub.publish(urdf_msg)

    status = self._core.fault or (
      'disabled' if not self._core.enabled else
      'moving' if self._core.moving() else (self._core.last_result or 'idle'))
    if status != self._status:
      if status.startswith('tracking_error'):
        self.get_logger().error(f'arm stopped: {status}. Check it, then call /arm/enable.')
      elif status == 'blocked':
        self.get_logger().warn('arm stopped: that move would take it below arm_min_height')
      self._status = status
      self._status_pub.publish(String(data=status))
    stowed = self._core.is_stowed()
    if stowed != self._stowed:
      self._stowed = stowed
      self._stowed_pub.publish(Bool(data=stowed))

    present = self.get_parameter('mock_object_present').value
    try:
      states = {}
      for g, gripper in self._core.grippers.items():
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
    if self._runner is not None:
      self._runner.cancel()
    self._core.hold()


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
