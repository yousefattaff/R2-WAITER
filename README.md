# R2-WAITER — Autonomous Restaurant Delivery Robot

[![CI](https://img.shields.io/badge/CI-GitHub%20Actions-2088FF?logo=github-actions&logoColor=white)](.github/workflows/ci.yml)
[![Python](https://img.shields.io/badge/Python-3.10%2B%20(Foxy%203.8%2B%20runtime)-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![ROS 2](https://img.shields.io/badge/ROS%202-Foxy%20%2B%20Nav2%20DWB-22314E?logo=ros&logoColor=white)](ros2_ws/src/waiter_robot_bringup/config/nav2_params.yaml)
[![PyQt5](https://img.shields.io/badge/UI-PyQt5%20%2B%20WebEngine-41CD52?logo=qt&logoColor=white)](app.py)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

**R2-WAITER** is the ROS 2 Foxy navigation & PyQt5 operator stack behind our **MUST 2024 Robotics Graduation Project** (*3rd Place, International Gathering of Artificial Intelligence in Egypt*).

> **Physical Hardware vs. Public Simulation Scope:** The physical competition robot ran on an NVIDIA Jetson Nano with 2D LiDAR and an Intel RealSense D435i camera. This public repository provides the **ROS 2 Foxy (`Nav2 0.4.x` DWB) TurtleBot3 Waffle Gazebo simulation**, the **PyQt5 3-tray Orders & Animated Face controller**, a **shortest-tour delivery planner**, and a **zero-ROS offline mission simulator CLI** so core robotics logic runs and verifies on any machine.

---

## Architecture

```mermaid
flowchart LR
    UI["PyQt5 Orders Window\n(3 trays · 12 tables)"] -->|dispatch_signal| OPT["route_planner.py\nTSP / 2-opt tour optimizer"]
    OPT -->|optimized table order| BRIDGE["Ros2Bridge / TableNavigator\n(rclpy NavigateToPose)"]
    BRIDGE -->|transitions| SM["RobotStateMachine\nIDLE -> DISPATCHED -> NAVIGATING -> ARRIVED -> DONE"]
    BRIDGE -->|distance_remaining| WD["ProgressWatchdog\nStall detection + goal cancel"]
    SM -->|emotion| FACE["Animated Cat-Ear Face\n(index.html via QWebChannel)"]
    ROSBRIDGE["rosbridge /cmd_vel\nangular.z gaze"] --> FACE
    BRIDGE <-->|Nav2 Action + /odom| GAZEBO["Gazebo restaurant.world\n+ Nav2 DWB + restaurant_map.pgm"]
```

---

## Key Capabilities

- **Shortest-Tour Multi-Table Delivery (`route_planner.py`):** Reorders up to 8 stops with exact permutation search (`2-opt` above 8 stops) while always keeping `"kitchen"` / `"home"` last — saving **9.29%** distance (`10.456 m -> 9.485 m`) on `[button3, button1, button2]`.
- **ROS 2 Foxy-Authentic Nav2 Stack (`nav2_params.yaml`):** Configured specifically for Nav2 `0.4.x` (`dwb_core::DWBLocalPlanner`, `robot_model_type: "differential"`, Foxy BT plugins, `recoveries_server`), paired with generated `400 × 300` occupancy grid (`restaurant_map.pgm`) and `waiter_robot.rviz`.
- **Stall Watchdog & Honest Failure Reporting (`mission_core.py`, `table_navigator.py`):** `ProgressWatchdog` cancels goals stalled beyond `30s` outside `0.5m`, emits `stuck` / `failed`, keeps UI controls locked until `"done"`, and never misreports failed deliveries as arrivals.
- **Animated Expressive Face (`index.html`, `app.py`):** Fullscreen cat-ear robot face reacting to mission states (`think`, `happy`, `excited`, `surprised`, `sad`, `love`, `cry`, `sleep`) plus `/cmd_vel` turn-direction gaze without timer leaks or CSS interval spam.
- **Zero-ROS Offline Simulator & 20-Test Verification Suite:** Test route optimization, state transitions, watchdog stalls, Nav2 Foxy configs, and PGM map integrity on Windows or Linux CI in seconds.

---

## Quick Start 1: Zero-ROS Offline Mission Simulator (Any OS)

```bash
uv sync --group dev
uv run python scripts/simulate_mission.py --tables button3 button1 button2
uv run python scripts/simulate_mission.py --tables button3 button1 button2 --inject-stuck button2
```

Example output:
```text
Planned order    : button3 -> button2 -> button1 -> kitchen
Route distance   : 10.456 m -> 9.485 m (saved 0.971 m / 9.29%)
Arrived          : ['button3', 'button2', 'button1']
Final state      : DONE
```

---

## Quick Start 2: Full ROS 2 Foxy + Gazebo + PyQt5 Simulation (Ubuntu 20.04)

Build the ROS 2 workspace once:

```bash
source /opt/ros/foxy/setup.bash
cd ros2_ws
colcon build --symlink-install
```

Then launch in three terminals:

```bash
# Terminal 1: Gazebo restaurant world + Nav2 DWB + TableNavigator + RViz2
source /opt/ros/foxy/setup.bash
source ros2_ws/install/setup.bash
export TURTLEBOT3_MODEL=waffle
ros2 launch waiter_robot_bringup simulation.launch.py

# Terminal 2: rosbridge WebSocket server for Robot Face turn-gaze
source /opt/ros/foxy/setup.bash
ros2 run rosbridge_server rosbridge_websocket

# Terminal 3: PyQt5 Orders & Face desktop controller
source /opt/ros/foxy/setup.bash
python3 app.py
```

*(Install Qt GUI dependencies when running the desktop UI outside Ubuntu system packages: `uv sync --extra ui --group dev`.)*

---

## ROS 2 Interface & Waypoint Calibration Notes

| Interface | Type | Direction | Purpose |
| --- | --- | --- | --- |
| `/navigate_to_pose` | `nav2_msgs/action/NavigateToPose` | Client | Sequential Nav2 goal dispatch + distance feedback |
| `/navigate_to_table` | `NavigateToTable.srv` | Service Server | Queues `table_ids` into `TableNavigator` |
| `/odom` | `nav_msgs/msg/Odometry` | Subscribe | Updates robot `(x, y)` coordinates in UI / route planner |
| `/cmd_vel` | `geometry_msgs/msg/Twist` | Subscribe (`rosbridge`) | Triggers `look-left` / `look-right` face gaze |
| `/face_expression` / `/robot_face/expression` | `std_msgs/msg/String` | Pub / Sub | Synchronizes animated face expressions |
| `/robot_status`, `/tts_speak` | `std_msgs/msg/String` | Publish | Operator mission status + Arabic TTS cues |

**Waypoint Calibration Note:** In [locations.json](locations.json), `button1`–`button3` and `kitchen`/`home` sit inside the `20m × 15m` simulated `restaurant.world` (`[-10..10, -7.5..7.5]`), whereas `button4`–`button7` reflect coordinates from the larger physical floorplan and `button8`–`button12` are origin placeholders awaiting SLAM calibration.

Regenerate or check the binary occupancy map from `restaurant.world`:

```bash
uv run python scripts/generate_restaurant_map.py --check
```

---

## Verification

```bash
uv run ruff check .
uv run ruff format --check .
uv run pytest -q
```

---

## License

MIT License. See [LICENSE](LICENSE).
