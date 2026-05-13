# 🤖 R2-WAITER — TurtleBot3 Restaurant Waiter (Foxy Edition)

A PyQt5 desktop application for a TurtleBot3 Waffle restaurant waiter robot.
Features two screens: **Orders Window** (tray loading + navigation control) and **Robot Face Window** (animated emotion display).

---

## ✨ Features

- **3 Tray Slots** — Dynamically assign tables to trays (T1, T2, etc.)
- **Grid-Based Selection** — 12 tables mapped to fixed positions for zero-lag interaction.
- **Animated Robot Face** — 12 expressions (happy, excited, think, love, etc.)
- **Dynamic Gaze** — Face follows the robot's turn direction (look-left/right) via `/cmd_vel`.
- **Nav2 Integration** — Sequential goal dispatch with real-time distance feedback.
- **Auto-Recovery** — Detects stuck states or failed goals and continues the mission.

---

## 🚀 Launch Instructions (ROS 2 Foxy)

Follow these steps in **three separate terminals**:

### 1. Launch Simulation (Gazebo + Nav2)
Starts the restaurant world, spawns the robot, and initializes the navigation stack.
```bash
source /opt/ros/foxy/setup.bash
cd ros2_ws
source install/setup.bash
export TURTLEBOT3_MODEL=waffle
ros2 launch waiter_robot_bringup simulation.launch.py
```

### 2. Launch ROS Bridge
Enables the HTML/JS robot face to communicate with the ROS2 network.
```bash
source /opt/ros/foxy/setup.bash
ros2 run rosbridge_server rosbridge_websocket
```

### 3. Run the Waiter App
Starts the desktop controller using the system Python 3.8 (required for Foxy).
```bash
source /opt/ros/foxy/setup.bash
cd R2-WAITER
python3 app.py
```

---

## 📡 ROS2 Interface

| Topic / Action | Type | Direction | Description |
|---|---|---|---|
| `/navigate_to_pose` | Nav2 Action | **client** | Sequential navigation goals |
| `/odom` | `nav_msgs/Odometry` | **subscribe** | Updates robot position in the UI |
| `/cmd_vel` | `geometry_msgs/Twist` | **subscribe** | Face looks in the turn direction |

---

## 📁 Project Structure

```
R2-WAITER/
├── app.py                  # Main entry point + Emotion State Machine
├── config.json             # Pydantic-validated settings
├── locations.json          # Table coordinates (x, y, orient)
├── index.html              # Robot Face UI (WebEngine)
├── src/
│   ├── orders_window.py    # Order management + Tray Logic
│   └── ros2_bridge.py      # ROS2 Action Client (Background Thread)
└── ros2_ws/                # Robot Bringup & Navigation packages
```

---

## 🛠 Troubleshooting

**"rclpy not found" Warning?**
→ Make sure you are running with `python3` after sourcing `/opt/ros/foxy/setup.bash`. Do not use the virtual environment for ROS-integrated runs.

**Buttons are disabled?**
→ The **SET OFF** button disables during navigation to prevent double-commands. It re-enables once the robot returns to the kitchen.

**Face is blank?**
→ Ensure `PyQtWebEngine` is installed: `sudo apt install python3-pyqt5.qtwebengine` (on Ubuntu 20.04).
