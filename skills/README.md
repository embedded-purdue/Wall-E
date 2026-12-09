# skills

Layer 1: the BT skills, built on `hardware_api/`. Behavior trees call these and nothing lower.

- **Stack:** ROS 2 (Python). Interfaces are in `wall_e_interfaces/`.
- **Used by:** `behavior_tree/`
- **Tests:** `tests/` (plain pytest, no ROS needed)

**Status (Nov 3, 2026):** every skill is a **mock** (`mock_skills_node`). The real simple versions replace it behind the same actions and services, so trees written against the mocks will not change.

## Interfaces

Action skills are ROS 2 actions; conditions are services. All live under `/skills/`.

| Skill | Interface | Goal / request | Result / response |
| --- | --- | --- | --- |
| `search_for(object, hint?)` | action `SearchFor` | `object`, `hint` | `location` (write to `<object>.location`) |
| `navigate_to(target)` | action `NavigateTo` | `target`, `location`, `stop_distance` | |
| `express(emotion)` | action `Express` | `emotion` | |
| `look_at(target)` | action `LookAt` | `target`, `location` | |
| `get_object(object)` | action `GetObject` | `object`, `location` (BT sends `<object>.location`) | BT writes `held_object` = object |
| `put_object(location)` | action `PutObject` | `location`, `target` (BT sends `<location>.location`), `object` (BT sends `held_object`) | BT clears `held_object` to `""` |
| `crush(object)` | action `Crush` | `object` | |
| `is_visible(object)` | service `IsVisible` | `object` | `visible`, `location` |
| `is_at(target)` | service `IsAt` | `target`, `location`, `threshold` | `at`, `distance` |

Conventions:

- **Status:** an action succeeds (`SUCCEEDED`, `result.success = true`) or fails (`ABORTED`, `result.success = false`, `result.reason` set). Canceling gives `CANCELED`, reason `canceled`. While it runs, the BT leaf returns `RUNNING`.
- **Blackboard:** skills do not touch the blackboard. The BT leaf writes result fields to it (e.g. `SearchFor.location` → `can.location`) and passes them back in goals (`NavigateTo.location`, `GetObject.location`, `PutObject.object` from `held_object`). `held_object` is a string; `""` means nothing is held. The BT clears it after `put_object` and `crush`. Locations are `geometry_msgs/PointStamped` in the `odom` frame; an empty `header.frame_id` means "not given".
- **Optional fields:** `""` for strings, `0` for numbers (`timeout_s`, `stop_distance`, `threshold` then use defaults).
- **Every action has `timeout_s`** and fails with `timeout` if it runs out.

Failure reasons:

| Reason | When |
| --- | --- |
| `invalid_goal` | a required field is empty |
| `not_found` | `search_for` gave up |
| `unknown_target` | `navigate_to` has no location and the target is not a found object or known spot |
| `unknown_target` | also `put_object`: no `<location>.location` and not a found object or named spot (`bin`, `crusher`, `user`, `home`) |
| `not_visible` | `look_at` target is not in view |
| `no_location` | `get_object` with no `<object>.location` on the blackboard (run `search_for` / `is_visible` first) |
| `unknown_emotion` | `express` emotion is not one of: neutral, happy, sad, surprised, curious, confused, sleepy |
| `already_holding` | `get_object` with something already in the hand |
| `not_holding` | `put_object` / `crush` with an empty hand (`held_object` is `""`) |
| `wrong_object` | `crush(x)` / `put_object` while holding something else |
| `crusher_unsafe` | the crusher's safety check refused |
| `timeout`, `canceled` | as named |
| `mock_failure` | mocks only: forced with `mock_failing_skills` |
| `out_of_reach` | `arm_mode: model` only: `get_object` / `put_object` target is not beside an arm; the log says how far to turn and drive |
| `grasp_failed` | `arm_mode: model` only: `get_object` closed on nothing, even after the retry |
| `arm_error` | `arm_mode: model` only: anything else the arm reported (not enabled, tracking error, `arm_node` not running...); details in the log |

## Mock behavior

The mocks keep a little pretend state so trees behave sensibly:

- `is_visible(x)` is false until `search_for(x)` succeeds (or `x` is in `mock_visible_objects`). Found objects are at `mock_object_location`.
- `navigate_to(x)` makes `is_at(x)` true.
- `get_object(x)` needs `x.location` (from `search_for` / `is_visible`) and an empty hand; then Wall-E holds `x`. With `arm_mode: model` the arm really picks it up first (below).
- `put_object(loc)` needs something held and `loc` to be a found object, a location on the blackboard, or a named spot (`mock_known_spots`: user, home, bin, crusher). Then the hand is empty.
- `crush` needs something held. A crushed object is gone.
- Every action takes `mock_delay_s`, publishes feedback while it runs, and logs its goal fields, e.g. `get_object(object="can", has_location=True)`.

### Moving the real arm: `arm_mode: model`

Set `arm_mode: model` (in `config/mock_skills.yaml`, read at startup) and `get_object`, `put_object` and `crush` use the arm trajectory model in `hardware_api` instead of pretending (`skills/arm_skills.py`). The mock world still checks every goal first, so the reasons above are unchanged. Then:

- `get_object` turns the object's location (odom) into the robot's frame, picks the arm whose side the object is on, and asks `arm_node` for the `pick` template (open, above, down slowly, close, check, retry once, lift, carry). Feedback stages: reaching, closing, lifting.
- `put_object` uses `handoff` for `user`, `drop_in_crusher` for `crusher`, and otherwise `place` at the given point, or on the floor in front of the holding arm for a named spot with no point (`bin`, `home`).
- `crush` runs `drop_in_crusher` (drop it, stow both arms) and then one crusher cycle. The crusher refuses unless both arms are stowed.

It needs `arm_node` and `crusher_node` running (their mock backends work in sim). Each arm only reaches objects about 0.4 to 0.75 m ahead and level with its own side (y = +/-0.27 m), so `navigate_to` has to stop with the object there; to try it with the mocks, set `mock_object_location: [0.55, 0.27, 0.05]`.

Force failures to test fallback branches (live, no restart):

```bash
ros2 param set /mock_skills_node mock_missing_objects "['ball']"   # search_for(ball) -> not_found
ros2 param set /mock_skills_node mock_failing_skills "['get_object']"   # get_object -> mock_failure
ros2 param set /mock_skills_node mock_failing_skills "['put_object']"   # put_object -> mock_failure
ros2 param set /mock_skills_node mock_crusher_safe false           # crush -> crusher_unsafe
ros2 service call /skills/mock/reset std_srvs/srv/Trigger          # forget found/held/reached
```

## Build and run

```bash
colcon build --packages-select wall_e_interfaces skills
source install/setup.bash
ros2 launch skills mock_skills.launch.py
```

Try it:

```bash
ros2 action send_goal --feedback /skills/search_for wall_e_interfaces/action/SearchFor "{object: can}"
ros2 service call /skills/is_visible wall_e_interfaces/srv/IsVisible "{object: can}"
ros2 action send_goal /skills/navigate_to wall_e_interfaces/action/NavigateTo \
  "{target: can, location: {header: {frame_id: odom}, point: {x: 1.5}}}"
ros2 action send_goal /skills/get_object wall_e_interfaces/action/GetObject \
  "{object: can, location: {header: {frame_id: odom}, point: {x: 1.5}}}"
ros2 action send_goal /skills/put_object wall_e_interfaces/action/PutObject "{location: bin, object: can}"
```

Tests: `cd skills && python -m pytest`.

## Code layout

- `skills/hardware.py`: `HardwareClient`, the Layer 2 commands as the skills see them. Skills use only this.
- `skills/ros_hardware.py`: `HardwareClient` over the `hardware_api` topics and services (robot and sim).
- `skills/fake_hardware.py`: in-memory `HardwareClient` for unit tests.
- `skills/mock_skills.py` + `mock_skills_node.py`: the mocks.
