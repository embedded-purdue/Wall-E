# hardware_api

Low-level interface to WALL-E's physical hardware: motors, sensors, servos, and the can crusher.

- **Stack:** ROS 2 (Jetson Orin Nano side) and ESP32 firmware (microcontroller side)
- **Used by:** `skills/`
- **Tests:** `tests/`

## Usage

Driving commands (`drive_node`):

| API call | ROS 2 interface |
| --- | --- |
| `drive(v, ω)` | publish `/cmd_vel` (`geometry_msgs/Twist`; only `linear.x` m/s and `angular.z` rad/s are used) |
| `stop()` | call `/hardware/stop` (`std_srvs/Trigger`) |
| `get_odometry()` | subscribe `/odom` (`nav_msgs/Odometry`, `odom` → `base_link`); the same pose is broadcast on TF (`publish_tf`, default on) |

Safety behavior:

- `/cmd_vel` must be published continuously (10 Hz or faster). If none arrives within `watchdog_timeout` (default 0.5 s), the robot stops.
- Commands are capped at `speed_cap_fraction` (default 60%) of `max_wheel_speed`. When the cap kicks in, both wheels scale together so the turning curve is kept.
- `/hardware/stop` stops the motors immediately. It does not latch: the next `/cmd_vel` drives again.

Other commands (`peripherals.launch.py`, one node each, all mock backends for now):

- `move_head(pan, tilt)`: publish `/head/cmd` (`sensor_msgs/JointState`, names `head_pan` / `head_tilt`, radians). State on `/head/state`. (`head_eyes_node`)
- `set_eyes(expression)`: publish `/eyes/expression` (`std_msgs/String`; neutral, happy, sad, surprised, curious, confused, sleepy). Last applied expression on `/eyes/state` (latched); unknown names are ignored with a warning. (`head_eyes_node`)
- `play_audio(clip)`: publish `/audio/play` (`std_msgs/String`, clip name or path). `/audio/stop` (`std_srvs/Trigger`) cuts it; `/audio/playing` (`std_msgs/Bool`, latched) shows when it is playing. (`audio_node`)
- `get_audio()`: subscribe `/audio/mic` (`std_msgs/UInt8MultiArray`): raw PCM, signed 16-bit little-endian, mono, `sample_rate` Hz, one `chunk_ms` chunk per message. (`audio_node`)
- `get_rgbd()`: subscribe `/camera/color/image_raw` (rgb8), `/camera/depth/image_raw` (32FC1, meters, NaN = no reading) and `/camera/color/camera_info`. Color and depth share a timestamp. (`camera_node`)
- `set_arm(pose)`: publish `/arm/cmd` (`sensor_msgs/JointState`; `<side>_slide` in m, `<side>_shoulder` and `<side>_wrist_roll` in rad, for `left` and `right`; partial messages are fine), or publish a gripper-tip point to `/arm/<side>/tip_target` (`geometry_msgs/Point`, m, x forward, z up) and the kinematics (`hardware_api/arm_kinematics.py`) works out the joints. State on `/arm/state` and `/arm/<side>/tip`. `/arm/hold` (`std_srvs/Trigger`) stops it where it is. Tip targets and saved poses (`/arm/<side>/pose`) are smooth planned moves (`arm_trajectory.py`, `arm_core.py`); the pick, place, handoff, drop-in-crusher and stow templates (`arm_sequences.py`) are listed in `docs/topics.md`. (`arm_node`)
- `set_gripper(close)`: call `/gripper/set` (`std_srvs/SetBool`; true closes, false opens; both grippers) or `/gripper/<side>/set` (one). It returns at once. Position on `/gripper/state` (`left_gripper`, `right_gripper`; 0 open, 1 closed); `/gripper/holding` (`std_msgs/Bool`, latched) is true when the fingers are stopped by an object. (`arm_node`)
- `run_crusher()`: call `/crusher/run` (`std_srvs/Trigger`). It returns `success=false` with the reason unless the chamber is closed, the hardware lock is engaged and the contents are OK. It returns as soon as the cycle starts; `/crusher/running` and `/crusher/result` (both latched) report progress. `/crusher/stop` aborts. A running cycle is aborted if any safety input goes false or cannot be read. (`crusher_node`)

Software limits on these (enforced in code, not by the hardware):

- Joint angles are clamped to the limits in `config/peripherals.yaml` (head, eyes) and `config/arm.yaml` (arms) and move no faster than `*_max_speed`. Non-finite angles are ignored.
- An arm move that would take any part of the arm below `arm_min_height` (the ground) stops the arm where it is, with a warning. Planned moves are checked along their whole path before they start.
- On the real robot the arm does not move until an operator calls `/arm/enable` (arm at home and clear), and it stops if the encoders fall further behind the plan than `arm_track_tolerance`; `/arm/enable` clears that.
- The crusher refuses to start, and stops, unless `/arm/stowed` is true (`require_arm_stowed`).
- Arm, head and eye servos hold their last target when commands stop.
- The mock crusher starts unsafe and refuses until its `mock_*` parameters are set true.
- The global `/hardware/stop` only stops driving. Whether it should also stop the arm and crusher is open (see `docs/peripherals-open-questions.md`).

Battery and distance (`sensors_node`): `/battery` (`sensor_msgs/BatteryState`) and `/ultrasonic/<name>` (`sensor_msgs/Range`).

Robot model: `urdf/wall_e.urdf` (v0, placeholder sizes; frame and joint names match the topics above).

Backends (`backend` parameter):

- `mock`: pretend wheels, no hardware.
- `esp32`: real hardware through the ESP32-S3 over UART, using the draft message format in `docs/esp32-protocol.md`: treads (`drive_node`), head and eye servos (`head_eyes_node`), arm motors, wrist-roll and gripper servos (`arm_node`), crusher motor and its safety switches (`crusher_node`), battery and ultrasonics (`sensors_node`). There is one serial port, so run these together: `ros2 launch hardware_api esp32.launch.py` (settings, placeholder channels and crusher speed in `config/esp32.yaml`; everything about the arm in `config/arm.yaml`).

Bench test the treads without ROS (spins each tread slowly and prints encoder counts):

```bash
python3 -m hardware_api.bench_drive --fake                 # dry run
python3 -m hardware_api.bench_drive --port /dev/ttyUSB0    # real ESP32
```

Bench test one arm, crusher, servo or switch-input command at a time (raw values, no ROS):

```bash
python3 -m hardware_api.bench_esp32 --fake inputs                           # dry run
python3 -m hardware_api.bench_esp32 --port /dev/ttyUSB0 servo 4 1500        # Maestro channel 4 to center
python3 -m hardware_api.bench_esp32 --port /dev/ttyUSB0 arm 0 0 200 0       # arm encoder targets
python3 -m hardware_api.bench_esp32 --port /dev/ttyUSB0 crusher 30 --seconds 1
```

Bench test planned arm moves and templates (same planner and safety checks as `arm_node`, no ROS; asks you to confirm the arm is at home first):

```bash
python3 -m hardware_api.bench_arm --fake step left_shoulder 0.3                          # dry run
python3 -m hardware_api.bench_arm --port /dev/ttyUSB0 step left_slide 0.05 --csv slide.csv  # planned vs measured
python3 -m hardware_api.bench_arm --port /dev/ttyUSB0 grid left                          # FK/IK ruler check
python3 -m hardware_api.bench_arm --port /dev/ttyUSB0 watchdog left_shoulder
python3 -m hardware_api.bench_arm --port /dev/ttyUSB0 pick left 0.55 0.05
```

Train the arm model from bench measurements and chart the tip error per session (charts need `pip install matplotlib`, laptop only; step by step guide in `docs/arm-training.txt`):

```bash
python3 -m hardware_api.bench_arm --port /dev/ttyUSB0 grid left --log logs/arm_moves.jsonl   # type in each measured tip
python3 -m hardware_api.train_arm_model --logs logs/arm_moves.jsonl --plot arm_report       # fit, save, chart
python3 -m hardware_api.plot_arm_errors --logs logs/arm_moves.jsonl --out arm_report         # charts only
```

Build and run with the mock backend (no hardware needed):

```bash
colcon build --packages-select hardware_api
source install/setup.bash
ros2 launch hardware_api drive.launch.py
ros2 launch hardware_api peripherals.launch.py   # head/eyes, audio, camera, arm/gripper, crusher
# options: params_file:=/path/to/params.yaml  backend:=mock  publish_tf:=false
```

Try it:

```bash
ros2 topic pub -r 10 /cmd_vel geometry_msgs/Twist "{linear: {x: 0.2}, angular: {z: 0.0}}"
ros2 topic echo /odom
ros2 service call /hardware/stop std_srvs/srv/Trigger
```

Robot parameters are in `config/drive.yaml`, `config/peripherals.yaml` and `config/arm.yaml`. The current values are placeholders until electrical and mechanical give real ones.
