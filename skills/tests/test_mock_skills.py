import math
from types import SimpleNamespace

import pytest

from skills import mock_skills as m
from skills.mock_skills import GOAL_KWARGS, MockConfig, MockWorld, Outcome, describe_call, plan_wait


def world(**config):
  return MockWorld(MockConfig(**config))


# A full tree: find a can, drive to it, pick it up, crush it.

def test_find_drive_get_crush_tree():
  w = world()
  assert not w.run('is_visible', object='can').success
  found = w.run('search_for', object='can', hint='')
  assert found.success and found.location == (1.5, 0.0, 0.0)
  assert w.run('is_visible', object='can').success
  assert not w.run('is_at', target='can', has_location=True).success
  assert w.run('navigate_to', target='can', has_location=True).success
  assert w.run('is_at', target='can', has_location=True).success
  assert w.run('get_object', object='can', has_location=True).success
  assert w.run('crush', object='can').success
  assert w.holding is None
  assert not w.run('is_visible', object='can').success  # it was crushed


def test_names_are_case_and_space_insensitive():
  w = world()
  w.run('search_for', object=' Can ')
  assert w.run('is_visible', object='CAN').success


# Failure reasons

def test_search_for_missing_object_is_not_found():
  assert world(missing_objects={'ball'}).run('search_for', object='ball') == Outcome(False, m.NOT_FOUND)


def test_failing_skills_force_mock_failure():
  w = world(failing_skills={'look_at'})
  assert w.run('look_at', target='user') == Outcome(False, m.MOCK_FAILURE)
  assert w.run('express', emotion='happy').success


@pytest.mark.parametrize('skill, goal', [
  ('search_for', {'object': ''}),
  ('navigate_to', {'target': ' '}),
  ('express', {'emotion': ''}),
  ('look_at', {'target': ''}),
  ('get_object', {'object': '', 'has_location': True}),
  ('put_object', {'location': '', 'object': 'can'}),
])
def test_empty_required_field_is_invalid_goal(skill, goal):
  assert world().run(skill, **goal).reason == m.INVALID_GOAL


def test_navigate_to_needs_a_location_found_object_or_known_spot():
  w = world()
  assert w.run('navigate_to', target='ball').reason == m.UNKNOWN_TARGET
  assert w.run('navigate_to', target='user').success
  assert w.run('navigate_to', target='ball', has_location=True).success


def test_look_at_needs_target_in_view():
  w = world()
  assert w.run('look_at', target='can').reason == m.NOT_VISIBLE
  w.run('search_for', object='can')
  assert w.run('look_at', target='can').success


def test_emotions_are_checked():
  w = world()
  assert w.run('express', emotion='angry').reason == m.UNKNOWN_EMOTION
  assert w.run('express', emotion='Happy').success


# get_object / put_object. `w.holding` is what the BT writes to held_object.

def test_get_object_succeeds_with_location_and_holds_it():
  w = world()
  assert w.run('get_object', object='Can', has_location=True) == Outcome(True)
  assert w.holding == 'can'


def test_get_object_fails_without_location_key():
  w = world()
  assert w.run('get_object', object='can') == Outcome(False, m.NO_LOCATION)
  assert w.holding is None


def test_get_object_fails_when_already_holding():
  w = world()
  w.run('get_object', object='can', has_location=True)
  assert w.run('get_object', object='cup', has_location=True).reason == m.ALREADY_HOLDING
  assert w.holding == 'can'


@pytest.mark.parametrize('skill', ['get_object', 'put_object'])
def test_get_and_put_can_be_forced_to_fail(skill):
  w = world(failing_skills={skill})
  w.holding = 'can'  # so put_object would otherwise succeed
  goal = {'object': 'can', 'has_location': True} if skill == 'get_object' else \
         {'location': 'bin', 'object': 'can'}
  assert w.run(skill, **goal) == Outcome(False, m.MOCK_FAILURE)
  assert w.holding == 'can'  # unchanged


@pytest.mark.parametrize('location, has_location', [
  ('bin', False),       # named spot
  ('crusher', False),   # named spot
  ('table', True),      # <location>.location on the blackboard
])
def test_put_object_succeeds_and_clears_held(location, has_location):
  w = world()
  w.run('get_object', object='can', has_location=True)
  assert w.run('put_object', location=location, has_location=has_location, object='can').success
  assert w.holding is None


def test_put_object_fails_when_nothing_held():
  w = world()
  assert w.run('put_object', location='bin', object='').reason == m.NOT_HOLDING
  w.run('get_object', object='can', has_location=True)
  # The tree's held_object is empty even though the world holds something.
  assert w.run('put_object', location='bin', object='').reason == m.NOT_HOLDING
  assert w.holding == 'can'


def test_put_object_fails_when_location_unresolved():
  w = world()
  w.run('get_object', object='can', has_location=True)
  assert w.run('put_object', location='table', object='can') == Outcome(False, m.UNKNOWN_TARGET)
  assert w.holding == 'can'


def test_put_object_wrong_object():
  w = world()
  w.run('get_object', object='can', has_location=True)
  assert w.run('put_object', location='bin', object='cup').reason == m.WRONG_OBJECT


def test_crush_needs_something_held():
  w = world()
  assert w.run('crush', object='can').reason == m.NOT_HOLDING
  w.run('get_object', object='can', has_location=True)
  assert w.run('crush', object='cup').reason == m.WRONG_OBJECT
  assert w.run('crush', object='can').success
  assert w.holding is None


# Goal fields reach the mock unchanged (what mock_skills_node does with each goal).

def _point(frame=''):
  return SimpleNamespace(header=SimpleNamespace(frame_id=frame))


def test_get_object_goal_fields_reach_the_mock():
  goal = SimpleNamespace(object='can', location=_point('odom'), timeout_s=0.0)
  kwargs = GOAL_KWARGS['get_object'](goal)
  assert kwargs == {'object': 'can', 'has_location': True}
  assert describe_call('get_object', kwargs) == 'get_object(object="can", has_location=True)'
  assert world().run('get_object', **kwargs).success


def test_put_object_goal_fields_reach_the_mock():
  goal = SimpleNamespace(location='bin', target=_point(), object='can', timeout_s=0.0)
  kwargs = GOAL_KWARGS['put_object'](goal)
  assert kwargs == {'location': 'bin', 'has_location': False, 'object': 'can'}
  assert describe_call('put_object', kwargs) == \
      'put_object(location="bin", has_location=False, object="can")'


def test_every_action_skill_has_a_goal_mapping():
  assert set(GOAL_KWARGS) == set(m.ACTION_SKILLS)


def test_removed_skills_are_gone():
  for skill in ('grab', 'move_arm', 'release', 'say'):
    with pytest.raises(KeyError):
      world().run(skill)


def test_crusher_unsafe_keeps_the_item():
  w = world(crusher_safe=False)
  w.run('get_object', object='can', has_location=True)
  assert w.run('crush', object='can').reason == m.CRUSHER_UNSAFE
  assert w.holding == 'can'


def test_is_at_distance():
  w = world()
  assert math.isnan(w.run('is_at', target='ball').distance)
  assert w.run('is_at', target='user').distance == pytest.approx(1.5)
  w.run('navigate_to', target='user')
  at = w.run('is_at', target='user', threshold=1.0)
  assert at.success and at.distance < 1.0


def test_reset_restores_initial_view():
  w = MockWorld(visible=('ball',))
  w.run('get_object', object='can', has_location=True)
  w.run('search_for', object='can')
  w.reset()
  assert w.visible == {'ball'} and w.holding is None and w.at is None


def test_unknown_skill_raises():
  with pytest.raises(KeyError):
    world().run('dance')


# Timing

def test_plan_wait():
  assert plan_wait(1.0, 0.0) == (1.0, False)
  assert plan_wait(1.0, 2.0) == (1.0, False)
  assert plan_wait(1.0, 0.3) == (0.3, True)
  assert plan_wait(-1.0, 0.0) == (0.0, False)
