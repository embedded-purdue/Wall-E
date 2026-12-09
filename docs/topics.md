# Wall-E topics, services and frames

The hardware API's ROS 2 names. **The simulator (Isaac Sim) uses exactly these names, message types and frames**, so code written against them runs on the real robot and in the sim without changes.

Rule: don't rename or change anything here without telling the Sim and BT teams the same day.

Status: Nov 10, 2026, from `hardware_api` (all nodes on mock backends for now). Integration tracks the robot's position (`/odom`); in the sim, the sim publishes it under the same name.

## Driving (`drive_node`)

| Name | Kind | Type | Notes |
| --- | --- | --- | --- |
| `/cmd_vel` | topic, in | `geometry_msgs/Twist` | `linear.x` m/s, `angular.z` rad/s. Must arrive at 10 Hz or faster or the robot stops (0.5 s watchdog). Speed capped at 60%. |
| `/odom` | topic, out | `nav_msgs/Odometry` | Robot position, `odom` -> `base_link`. Same pose on TF. |
| `/hardware/stop` | service | `std_srvs/Trigger` | Stop driving now. Not latched. |

## Head and eyes (`head_eyes_node`)

| Name | Kind | Type | Notes |
| --- | --- | --- | --- |
| `/head/cmd` | topic, in | `sensor_msgs/JointState` | Joints `head_pan`, `head_tilt`, radians. |
| `/head/state` | topic, out | `sensor_msgs/JointState` | |
| `/eyes/expression` | topic, in | `std_msgs/String` | One of: neutral, happy, sad, surprised, curious, confused, sleepy. |
| `/eyes/state` | topic, out (latched) | `std_msgs/String` | Last applied expression. |

## Audio (`audio_node`)

| Name | Kind | Type | Notes |
| --- | --- | --- | --- |
| `/audio/play` | topic, in | `std_msgs/String` | Clip name or path. |
| `/audio/stop` | service | `std_srvs/Trigger` | |
| `/audio/playing` | topic, out (latched) | `std_msgs/Bool` | |
| `/audio/mic` | topic, out | `std_msgs/UInt8MultiArray` | Raw PCM, 16-bit little-endian, mono, 16000 Hz, 20 ms chunks. |

## Camera (`camera_node`)

| Name | Kind | Type | Notes |
| --- | --- | --- | --- |
| `/camera/color/image_raw` | topic, out | `sensor_msgs/Image` | rgb8 |
| `/camera/depth/image_raw` | topic, out | `sensor_msgs/Image` | 32FC1, meters, NaN = no reading. Same timestamp as color. |
| `/camera/color/camera_info` | topic, out | `sensor_msgs/CameraInfo` | |

## Arm and gripper (`arm_node`)

Two arms, `left` and `right`. Settings and limits: `hardware_api/config/arm.yaml`.

| Name | Kind | Type | Notes |
| --- | --- | --- | --- |
| `/arm/cmd` | topic, in | `sensor_msgs/JointState` | Joints `<side>_slide` (m along the L slot, 0 = rear), `<side>_shoulder` (rad, 0 = forward, + = up), `<side>_wrist_roll` (rad). Partial messages are fine. |
| `/arm/<side>/tip_target` | topic, in | `geometry_msgs/Point` | Put that gripper tip here: m, x forward and z up from `base_link`, y ignored. A smooth planned move; unreachable points are ignored with a warning. |
| `/arm/<side>/pose`, `/arm/pose` | topic, in | `std_msgs/String` | Move one arm / both arms to a saved pose (`config/arm_poses.yaml`: home, stow, ready, carry, handoff, crusher_drop). |
| `/arm/<side>/pick` | topic, in | `geometry_msgs/Point` | Run the pick template on the object at (x, z). Progress on `/arm/sequence`. |
| `/arm/<side>/place` | topic, in | `geometry_msgs/Point` | Run the place template: put the held object down at (x, z). |
| `/arm/<side>/handoff` | service | `std_srvs/Trigger` | Hold the object out to a person, let go, stow. |
| `/arm/<side>/drop_in_crusher` | service | `std_srvs/Trigger` | Drop the held object in the crusher and stow both arms. |
| `/arm/stow` | service | `std_srvs/Trigger` | Both arms to `stow`. |
| `/arm/sequence` | topic, out (latched) | `std_msgs/String` | `<id> <template> <status> <stage> <reason>`: id counts up per request, status running / succeeded / failed, `-` when empty. |
| `/arm/<side>/tip` | topic, out | `geometry_msgs/Point` | Where that gripper tip is now (same frame). |
| `/arm/state` | topic, out | `sensor_msgs/JointState` | |
| `/joint_states` | topic, out | `sensor_msgs/JointState` | URDF joint names for `robot_state_publisher` (the slide drawn as `<side>_slide_x` + `<side>_slide_drop`). |
| `/arm/status` | topic, out (latched) | `std_msgs/String` | idle, moving, done, disabled, or why the last move ended (unreachable, unsafe_path, blocked, stopped, tracking_error ...). |
| `/arm/stowed` | topic, out (latched) | `std_msgs/Bool` | Both arms at `stow`. The crusher refuses to run unless true. |
| `/arm/hold` | service | `std_srvs/Trigger` | Stop where it is (also cancels a template). |
| `/arm/enable` | service | `std_srvs/Trigger` | Real robot only: the operator confirms the arm is at home and clear; allows motion and clears a tracking fault. |
| `/gripper/set` | service | `std_srvs/SetBool` | Every gripper: true = close, false = open. |
| `/gripper/<side>/set` | service | `std_srvs/SetBool` | One gripper. |
| `/gripper/state` | topic, out | `sensor_msgs/JointState` | `left_gripper`, `right_gripper`, 0 open to 1 closed. |
| `/gripper/holding` | topic, out (latched) | `std_msgs/Bool` | True when any gripper's fingers stopped on an object. |

## Crusher (`crusher_node`)

| Name | Kind | Type | Notes |
| --- | --- | --- | --- |
| `/crusher/run` | service | `std_srvs/Trigger` | Refuses unless chamber closed, lock engaged and contents OK. |
| `/crusher/stop` | service | `std_srvs/Trigger` | Abort. |
| `/crusher/running` | topic, out (latched) | `std_msgs/Bool` | |
| `/crusher/result` | topic, out (latched) | `std_msgs/String` | |

## Battery and distance (`sensors_node`)

| Name | Kind | Type | Notes |
| --- | --- | --- | --- |
| `/battery` | topic, out | `sensor_msgs/BatteryState` | `voltage` in volts, `percentage` 0 to 1 (rough). 5 Hz. For BT's `battery_sufficient`. |
| `/ultrasonic/front` | topic, out | `sensor_msgs/Range` | Meters, `+inf` = no echo. One topic per sensor (`ultrasonic_names`). For BT's `near`. |

## Frames

| Frame | Meaning |
| --- | --- |
| `odom` | Where the robot started. Object locations on the blackboard are in this frame. |
| `base_link` | Center of the robot. |
| `camera_link` | The camera. (`camera_optical_frame` for image data.) |
| `ultrasonic_front` | The front ultrasonic sensor. |

The full frame tree, joints and limits are in `hardware_api/urdf/wall_e.urdf` (v0: names are real, sizes are placeholders).

## Not decided yet

- How many ultrasonic sensors and where (one `front` placeholder for now).
- The arm's shoulder swing range, wrist roll range and slide gearing are estimates (see `config/arm.yaml`).
- Real sizes and positions in the URDF, from mech's CAD.
