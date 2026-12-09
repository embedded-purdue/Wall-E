"""Mock BT skills: correct inputs, outputs and failure reasons, with pretend behavior.

No ROS imports and no hardware. MockWorld keeps just enough state (what has been
found, where Wall-E is, what it is holding) that a real tree behaves sensibly:
is_visible(can) is false until search_for(can) runs, get_object needs the
object's location, put_object and crush need something held, and so on. mock_skills_node.py wraps it.

These are placeholders for the BT team (week 3). The real simple skills replace
them behind the same actions and services, so trees do not change.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Optional, Set, Tuple

ACTION_SKILLS = ('search_for', 'navigate_to', 'express', 'look_at',
                 'get_object', 'put_object', 'crush')
CONDITION_SKILLS = ('is_visible', 'is_at')
ARM_DRY_RUN = ('get_object', 'put_object', 'crush')  # skills that can be checked without acting

# Same names as hardware_api/hardware_api/expressions.py. TODO(NLP): confirm the labels.
EMOTIONS = ('neutral', 'happy', 'sad', 'surprised', 'curious', 'confused', 'sleepy')

DEFAULT_STOP_DISTANCE = 0.5  # m, navigate_to / is_at threshold from the team guide

# Failure reasons. Every skill returns one of these on failure ('' on success).
INVALID_GOAL = 'invalid_goal'          # a required field is empty
NOT_FOUND = 'not_found'                # search_for gave up
UNKNOWN_TARGET = 'unknown_target'      # no location given and not a found object or known spot
NOT_VISIBLE = 'not_visible'            # look_at target is not in view
NO_LOCATION = 'no_location'            # get_object without <object>.location on the blackboard
UNKNOWN_EMOTION = 'unknown_emotion'
ALREADY_HOLDING = 'already_holding'    # get_object with something already in the hand
NOT_HOLDING = 'not_holding'            # put_object/crush with an empty hand
WRONG_OBJECT = 'wrong_object'          # crush(x) / put_object while holding something else
CRUSHER_UNSAFE = 'crusher_unsafe'      # run_crusher refused
TIMEOUT = 'timeout'
CANCELED = 'canceled'
MOCK_FAILURE = 'mock_failure'          # forced by the failing_skills parameter


@dataclass(frozen=True)
class Outcome:
  success: bool
  reason: str = ''
  location: Optional[Tuple[float, float, float]] = None  # odom frame, for search_for / is_visible
  distance: float = math.nan                             # for is_at

  def __eq__(self, other):
    # NaN never equals itself, and from Python 3.13 the generated __eq__ compares field
    # by field, so two Outcome(False, 'x') were unequal. Treat NaN distances as equal.
    if not isinstance(other, Outcome):
      return NotImplemented
    same_distance = (self.distance == other.distance
                     or (math.isnan(self.distance) and math.isnan(other.distance)))
    return ((self.success, self.reason, self.location) == (other.success, other.reason, other.location)
            and same_distance)


@dataclass
class MockConfig:
  missing_objects: Set[str] = field(default_factory=set)   # search_for never finds these
  failing_skills: Set[str] = field(default_factory=set)    # always fail with MOCK_FAILURE
  # Named spots that need no <name>.location (navigate_to, is_at, look_at, put_object).
  known_spots: Set[str] = field(default_factory=lambda: {'user', 'home', 'bin', 'crusher'})
  object_location: Tuple[float, float, float] = (1.5, 0.0, 0.0)  # where found objects are
  crusher_safe: bool = True


def plan_wait(delay_s: float, timeout_s: float) -> Tuple[float, bool]:
  """How long a mock action runs, and whether it ends in TIMEOUT.

  timeout_s <= 0 means no timeout from the goal.
  """
  delay_s = max(0.0, delay_s)
  if timeout_s > 0.0 and timeout_s < delay_s:
    return timeout_s, True
  return delay_s, False


def _has(point) -> bool:
  """True if a geometry_msgs/PointStamped was filled in (non-empty frame_id)."""
  return bool(point.header.frame_id)


# skill -> goal message -> MockWorld.run kwargs. Duck-typed on the goal fields, so it
# is testable without ROS; mock_skills_node.py pairs each entry with its action type.
GOAL_KWARGS = {
  'search_for': lambda g: {'object': g.object, 'hint': g.hint},
  'navigate_to': lambda g: {'target': g.target, 'has_location': _has(g.location)},
  'express': lambda g: {'emotion': g.emotion},
  'look_at': lambda g: {'target': g.target, 'has_location': _has(g.location)},
  'get_object': lambda g: {'object': g.object, 'has_location': _has(g.location)},
  'put_object': lambda g: {'location': g.location, 'has_location': _has(g.target),
                           'object': g.object},
  'crush': lambda g: {'object': g.object},
}


def describe_call(skill: str, kwargs: dict) -> str:
  """Log line for one goal, e.g. 'get_object(object="can", has_location=True)'."""
  args = ', '.join(f'{k}="{v}"' if isinstance(v, str) else f'{k}={v}' for k, v in kwargs.items())
  return f'{skill}({args})'


def _name(value: str) -> str:
  return value.strip().lower()


class MockWorld:
  """Pretend world state shared by all mock skills."""

  def __init__(self, config: Optional[MockConfig] = None, visible: Tuple[str, ...] = ()):
    self.config = config or MockConfig()
    self._initial_visible = {_name(v) for v in visible if v.strip()}
    self.reset()

  def reset(self) -> None:
    self.visible: Set[str] = set(self._initial_visible)  # objects found or in view
    self.at: Optional[str] = None                         # target Wall-E is at
    self.holding: Optional[str] = None                    # object in the gripper

  def run(self, skill: str, dry_run: bool = False, **goal) -> Outcome:
    """Run one skill against the world. goal holds the skill's fields as keyword args.

    dry_run (get_object, put_object, crush only): make every check but change nothing.
    The arm-backed skills (arm_skills.py) use it to refuse bad goals before the arm
    moves, then call run() again for real once the arm has done the work.
    """
    if skill not in ACTION_SKILLS + CONDITION_SKILLS:
      raise KeyError(f"unknown skill '{skill}'")
    if skill in self.config.failing_skills:
      return Outcome(False, MOCK_FAILURE)
    if dry_run:
      if skill not in ARM_DRY_RUN:
        raise ValueError(f'{skill} has no dry run')
      goal['dry_run'] = True
    return getattr(self, '_' + skill)(**goal)

  def _known(self, target: str, has_location: bool) -> bool:
    return has_location or target in self.visible or target in self.config.known_spots

  # Perception + expression

  def _search_for(self, object: str, hint: str = '') -> Outcome:
    obj = _name(object)
    if not obj:
      return Outcome(False, INVALID_GOAL)
    if obj in self.config.missing_objects:
      return Outcome(False, NOT_FOUND)
    self.visible.add(obj)
    return Outcome(True, location=self.config.object_location)

  def _is_visible(self, object: str) -> Outcome:
    obj = _name(object)
    if obj and obj in self.visible:
      return Outcome(True, location=self.config.object_location)
    return Outcome(False)

  def _look_at(self, target: str, has_location: bool = False) -> Outcome:
    target = _name(target)
    if not target and not has_location:
      return Outcome(False, INVALID_GOAL)
    if not has_location and target not in self.visible and target not in self.config.known_spots:
      return Outcome(False, NOT_VISIBLE)
    return Outcome(True)

  def _express(self, emotion: str) -> Outcome:
    if not emotion.strip():
      return Outcome(False, INVALID_GOAL)
    if _name(emotion) not in EMOTIONS:
      return Outcome(False, UNKNOWN_EMOTION)
    return Outcome(True)

  # Driving

  def _navigate_to(self, target: str, has_location: bool = False) -> Outcome:
    target = _name(target)
    if not target:
      return Outcome(False, INVALID_GOAL)
    if not self._known(target, has_location):
      return Outcome(False, UNKNOWN_TARGET)
    self.at = target
    return Outcome(True)

  def _is_at(self, target: str, has_location: bool = False, threshold: float = 0.0) -> Outcome:
    target = _name(target)
    threshold = threshold if threshold > 0.0 else DEFAULT_STOP_DISTANCE
    if target and self.at == target:
      return Outcome(True, distance=0.8 * threshold)
    if self._known(target, has_location):
      return Outcome(False, distance=math.dist((0.0, 0.0, 0.0), self.config.object_location))
    return Outcome(False)

  # Arm

  def _get_object(self, object: str, has_location: bool = False, dry_run: bool = False) -> Outcome:
    obj = _name(object)
    if not obj:
      return Outcome(False, INVALID_GOAL)
    if not has_location:
      return Outcome(False, NO_LOCATION)
    if self.holding is not None:
      return Outcome(False, ALREADY_HOLDING)
    # With arm_mode: model, arm_skills.py has the arm trajectory model pick it up first
    # (dry_run here, then this call once the pick succeeded). The mock just takes it.
    if dry_run:
      return Outcome(True)
    self.holding = obj
    return Outcome(True)

  def _put_object(self, location: str, has_location: bool = False, object: str = '',
                  dry_run: bool = False) -> Outcome:
    """object is held_object from the blackboard ('' = the tree thinks nothing is held)."""
    location = _name(location)
    if not location:
      return Outcome(False, INVALID_GOAL)
    if self.holding is None or not _name(object):
      return Outcome(False, NOT_HOLDING)
    if _name(object) != self.holding:
      return Outcome(False, WRONG_OBJECT)
    if not self._known(location, has_location):
      return Outcome(False, UNKNOWN_TARGET)
    # With arm_mode: model, arm_skills.py has the arm put it down (place, handoff or
    # drop_in_crusher) first, then calls this to update the world.
    if dry_run:
      return Outcome(True)
    self.holding = None
    return Outcome(True)

  def _crush(self, object: str, dry_run: bool = False) -> Outcome:
    obj = _name(object)
    if self.holding is None:
      return Outcome(False, NOT_HOLDING)
    if obj and obj != self.holding:
      return Outcome(False, WRONG_OBJECT)
    if not self.config.crusher_safe:
      return Outcome(False, CRUSHER_UNSAFE)
    if dry_run:
      return Outcome(True)
    self.visible.discard(self.holding)
    self.holding = None
    return Outcome(True)
