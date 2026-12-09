"""ROS 2 node serving every BT skill as a mock (no hardware needed).

  Actions (wall_e_interfaces/action):
    /skills/search_for  SearchFor     /skills/get_object  GetObject
    /skills/navigate_to NavigateTo    /skills/put_object  PutObject
    /skills/express     Express       /skills/crush       Crush
    /skills/look_at     LookAt
  Services (wall_e_interfaces/srv):
    /skills/is_visible  IsVisible     /skills/is_at     IsAt
    /skills/mock/reset  std_srvs/Trigger: forget what was found, held and reached

An action succeeds (goal status SUCCEEDED, result.success=true) or aborts
(ABORTED, result.success=false, result.reason set). Canceling ends it with
CANCELED and reason 'canceled'. Each action takes mock_delay_s and publishes
feedback while it runs, and every goal is logged with its fields, e.g.
`get_object(object="can", has_location=True)`. Parameters are re-read on every
goal, so `ros2 param set /mock_skills_node mock_failing_skills "['get_object']"`
works live.

arm_mode (read at startup):
  mock   (default) every skill is a mock, as above.
  model  get_object, put_object and crush move the real arm: the mock world still
         checks the goal (object named, location given, something held, ...), then
         arm_skills.py asks arm_node (hardware_api) to run the pick / place / handoff /
         drop_in_crusher templates, and crush also runs one crusher cycle. Feedback
         stages are the arm's real ones. Needs arm_node (and crusher_node) running;
         with their mock backends this works in sim with no hardware. The object
         location must be beside an arm (e.g. mock_object_location: [0.55, 0.27, 0.05]
         with the robot at the odom origin), or get_object fails with out_of_reach.
"""

from __future__ import annotations

import math
import threading
import time

import rclpy
from geometry_msgs.msg import PointStamped
from rclpy.action import ActionServer, CancelResponse, GoalResponse
from rclpy.callback_groups import ReentrantCallbackGroup
from rclpy.executors import MultiThreadedExecutor
from rclpy.node import Node
from std_srvs.srv import Trigger
from wall_e_interfaces.action import (Crush, Express, GetObject, LookAt, NavigateTo, PutObject,
                                      SearchFor)
from wall_e_interfaces.srv import IsAt, IsVisible

from .arm_skills import ARM_SKILLS, ArmModel, ArmSkills
from .mock_skills import (CANCELED, GOAL_KWARGS, TIMEOUT, MockConfig, MockWorld, _has,
                          describe_call, plan_wait)
from .ros_hardware import RosHardware

TICK_S = 0.1


ACTION_TYPES = {
  'search_for': SearchFor,
  'navigate_to': NavigateTo,
  'express': Express,
  'look_at': LookAt,
  'get_object': GetObject,
  'put_object': PutObject,
  'crush': Crush,
}

# skill -> (action type, goal -> MockWorld.run kwargs)
ACTIONS = {skill: (ACTION_TYPES[skill], GOAL_KWARGS[skill]) for skill in ACTION_TYPES}


def _strings(values) -> set:
  return {v.strip().lower() for v in values if v.strip()}


class MockSkillsNode(Node):

  def __init__(self):
    super().__init__('mock_skills_node')
    self.declare_parameter('mock_delay_s', 1.0)
    self.declare_parameter('mock_missing_objects', [''])
    self.declare_parameter('mock_failing_skills', [''])
    self.declare_parameter('mock_known_spots', ['user', 'home', 'bin', 'crusher'])
    self.declare_parameter('mock_object_location', [1.5, 0.0, 0.0])
    self.declare_parameter('mock_crusher_safe', True)
    self.declare_parameter('location_frame', 'odom')
    visible = self.declare_parameter('mock_visible_objects', ['']).value
    arm_mode = self.declare_parameter('arm_mode', 'mock').value
    if arm_mode not in ('mock', 'model'):
      raise ValueError(f"arm_mode must be mock or model, got '{arm_mode}'")
    # model: get_object / put_object / crush drive the arm trajectory model (arm_skills.py)
    self._arm = ArmSkills(RosHardware(self), ArmModel.from_config()) if arm_mode == 'model' else None
    self._arm_lock = threading.Lock()

    self._lock = threading.Lock()
    self._world = MockWorld(self._config(), visible=tuple(visible))
    group = ReentrantCallbackGroup()
    self._servers = [
      ActionServer(
        self, action_type, f'skills/{skill}',
        execute_callback=lambda handle, s=skill: self._execute(s, handle),
        goal_callback=lambda _: GoalResponse.ACCEPT,
        cancel_callback=lambda _: CancelResponse.ACCEPT,
        callback_group=group)
      for skill, (action_type, _) in ACTIONS.items()
    ]
    self.create_service(IsVisible, 'skills/is_visible', self._on_is_visible, callback_group=group)
    self.create_service(IsAt, 'skills/is_at', self._on_is_at, callback_group=group)
    self.create_service(Trigger, 'skills/mock/reset', self._on_reset, callback_group=group)
    if self._arm is None:
      self.get_logger().info('mock_skills_node up: all skills are mocks')
    else:
      self.get_logger().info('mock_skills_node up: get_object, put_object and crush use the arm model')

  def _config(self) -> MockConfig:
    p = lambda name: self.get_parameter(name).value
    return MockConfig(
      missing_objects=_strings(p('mock_missing_objects')),
      failing_skills=_strings(p('mock_failing_skills')),
      known_spots=_strings(p('mock_known_spots')),
      object_location=tuple(float(v) for v in p('mock_object_location')),
      crusher_safe=p('mock_crusher_safe'),
    )

  def _run(self, skill: str, **goal):
    with self._lock:
      self._world.config = self._config()
      return self._world.run(skill, **goal)

  def _point(self, xyz) -> PointStamped:
    msg = PointStamped()
    msg.header.stamp = self.get_clock().now().to_msg()
    msg.header.frame_id = self.get_parameter('location_frame').value
    msg.point.x, msg.point.y, msg.point.z = (float(v) for v in xyz)
    return msg

  def _feedback(self, skill: str, action_type, fraction: float):
    fb = action_type.Feedback()
    if skill == 'search_for':
      fb.rotated = 2.0 * math.pi * fraction
    elif skill == 'navigate_to':
      fb.distance_remaining = 1.5 * (1.0 - fraction)
    elif skill == 'get_object':
      fb.stage = 'reaching' if fraction < 0.5 else 'closing' if fraction < 0.9 else 'checking'
    elif skill == 'put_object':
      fb.stage = 'moving' if fraction < 0.7 else 'opening'
    elif skill == 'crush':
      fb.stage = 'dropping' if fraction < 0.5 else 'crushing'
    else:
      return None  # no feedback fields
    return fb

  def _execute(self, skill: str, handle):
    action_type, to_kwargs = ACTIONS[skill]
    goal = handle.request
    kwargs = to_kwargs(goal)
    self.get_logger().info(describe_call(skill, kwargs))
    if self._arm is not None and skill in ARM_SKILLS:
      return self._execute_arm(skill, handle, action_type, goal, kwargs)
    result = action_type.Result()
    wait_s, timed_out = plan_wait(self.get_parameter('mock_delay_s').value, goal.timeout_s)

    start = time.monotonic()
    while True:
      elapsed = time.monotonic() - start
      if handle.is_cancel_requested:
        handle.canceled()
        result.success, result.reason = False, CANCELED
        return result
      fb = self._feedback(skill, action_type, min(1.0, elapsed / wait_s) if wait_s > 0 else 1.0)
      if fb is not None:
        handle.publish_feedback(fb)
      if elapsed >= wait_s:
        break
      time.sleep(min(TICK_S, wait_s - elapsed))

    if timed_out:
      result.success, result.reason = False, TIMEOUT
    else:
      outcome = self._run(skill, **kwargs)
      result.success, result.reason = outcome.success, outcome.reason
      if skill == 'search_for' and outcome.location is not None:
        result.location = self._point(outcome.location)

    if result.success:
      handle.succeed()
    else:
      handle.abort()
      self.get_logger().info(f'{skill} failed: {result.reason}')
    return result

  def _start_arm(self, skill: str, goal):
    def xyz(point_stamped):
      p = point_stamped.point
      return (p.x, p.y, p.z), point_stamped.header.frame_id
    if skill == 'get_object':
      location, frame = xyz(goal.location)
      return self._arm.start_get_object(location, frame)
    if skill == 'put_object':
      target, frame = xyz(goal.target) if _has(goal.target) else (None, '')
      return self._arm.start_put_object(goal.location, target, frame)
    return self._arm.start_crush()

  def _execute_arm(self, skill: str, handle, action_type, goal, kwargs):
    """get_object / put_object / crush on the real arm model (arm_mode: model)."""
    result = action_type.Result()

    def end(success: bool, reason: str = ''):
      result.success, result.reason = success, reason
      if success:
        handle.succeed()
      else:
        handle.abort()
        detail = f' ({self._arm.detail})' if self._arm.detail else ''
        self.get_logger().info(f'{skill} failed: {reason}{detail}')
      return result

    check = self._run(skill, dry_run=True, **kwargs)  # the mock world's goal checks
    if not check.success:
      return end(False, check.reason)
    if not self._arm_lock.acquire(blocking=False):
      self._arm.detail = 'another arm skill is running'
      return end(False, 'arm_error')
    try:
      outcome = self._start_arm(skill, goal)
      start = time.monotonic()
      while outcome is None:
        if handle.is_cancel_requested:
          self._arm.cancel()
          handle.canceled()
          result.success, result.reason = False, CANCELED
          return result
        if goal.timeout_s > 0.0 and time.monotonic() - start > goal.timeout_s:
          self._arm.cancel()
          return end(False, TIMEOUT)
        outcome = self._arm.poll()
        if outcome is None and self._arm.stage:
          fb = action_type.Feedback()
          fb.stage = self._arm.stage
          handle.publish_feedback(fb)
        if outcome is None:
          time.sleep(TICK_S)
    finally:
      self._arm_lock.release()
    if outcome.success:
      self._run(skill, **kwargs)  # update the mock world: now holding / not holding
    return end(outcome.success, outcome.reason)

  def _on_is_visible(self, request, response):
    outcome = self._run('is_visible', object=request.object)
    response.visible = outcome.success
    if outcome.location is not None:
      response.location = self._point(outcome.location)
    return response

  def _on_is_at(self, request, response):
    outcome = self._run('is_at', target=request.target,
                        has_location=_has(request.location), threshold=request.threshold)
    response.at = outcome.success
    response.distance = outcome.distance
    return response

  def _on_reset(self, request, response):
    with self._lock:
      self._world.reset()
    response.success, response.message = True, 'mock world reset'
    return response


def main(args=None):
  rclpy.init(args=args)
  node = MockSkillsNode()
  executor = MultiThreadedExecutor()
  executor.add_node(node)
  try:
    executor.spin()
  except KeyboardInterrupt:
    pass
  finally:
    node.destroy_node()
    rclpy.try_shutdown()


if __name__ == '__main__':
  main()
