"""
Gazebo only: restaurant world + TurtleBot3 waffle + robot_state_publisher.

Run:
  source /opt/ros/foxy/setup.bash
  source install/setup.bash
  export TURTLEBOT3_MODEL=waffle
  ros2 launch waiter_robot_bringup gazebo_sim.launch.py
"""

import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription, SetEnvironmentVariable
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration


def _ros2_safe_ld_library_path():
    """Drop ROS 1 / Noetic / catkin devel paths so Foxy + Gazebo load matching .so files."""
    raw = os.environ.get("LD_LIBRARY_PATH", "")
    if not raw:
        return ""
    bad_ros1 = (
        "/opt/ros/noetic",
        "/opt/ros/melodic",
        "/opt/ros/kinetic",
    )
    kept = []
    for part in raw.split(":"):
        if not part:
            continue
        if any(b in part for b in bad_ros1):
            continue
        if "/devel/lib" in part:
            continue
        kept.append(part)
    return ":".join(kept)


def _gazebo_model_path(tb3_gazebo_dir):
    """Make model://turtlebot3_waffle resolvable inside restaurant.world."""
    tb3_models = os.path.join(tb3_gazebo_dir, "models")
    parts = [p for p in os.environ.get("GAZEBO_MODEL_PATH", "").split(":") if p]
    if tb3_models not in parts:
        parts.append(tb3_models)
    return ":".join(parts)


def generate_launch_description():
    tb3_gazebo_dir = get_package_share_directory("turtlebot3_gazebo")
    pkg_gazebo_ros = get_package_share_directory("gazebo_ros")
    bringup_dir = get_package_share_directory("waiter_robot_bringup")
    restaurant_world = os.path.join(bringup_dir, "worlds", "restaurant.world")

    use_sim_time = LaunchConfiguration("use_sim_time", default="true")

    gazebo_server = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(os.path.join(pkg_gazebo_ros, "launch", "gzserver.launch.py")),
        launch_arguments={"world": restaurant_world}.items(),
    )
    gazebo_client = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(os.path.join(pkg_gazebo_ros, "launch", "gzclient.launch.py")),
    )
    robot_state_publisher = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            os.path.join(tb3_gazebo_dir, "launch", "robot_state_publisher.launch.py")
        ),
        launch_arguments={"use_sim_time": use_sim_time}.items(),
    )

    return LaunchDescription(
        [
            DeclareLaunchArgument("use_sim_time", default_value="true"),
            SetEnvironmentVariable("LD_LIBRARY_PATH", _ros2_safe_ld_library_path()),
            SetEnvironmentVariable("GAZEBO_MODEL_PATH", _gazebo_model_path(tb3_gazebo_dir)),
            SetEnvironmentVariable("TURTLEBOT3_MODEL", "waffle"),
            gazebo_server,
            gazebo_client,
            robot_state_publisher,
        ]
    )
