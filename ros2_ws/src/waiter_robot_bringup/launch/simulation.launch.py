"""
ros2_ws/src/waiter_robot_bringup/launch/simulation.launch.py
=============================================================
Full simulation launch:
  1. Gazebo with restaurant world (TurtleBot3 Waffle embedded in the world)
  2. Nav2 stack (AMCL + planner + controller)
  3. Table navigator node
  4. RViz2 for monitoring

Run:
  export TURTLEBOT3_MODEL=waffle
  ros2 launch waiter_robot_bringup simulation.launch.py
"""

import os
from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import (
    DeclareLaunchArgument,
    IncludeLaunchDescription, SetEnvironmentVariable,
)
from launch.conditions import IfCondition
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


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

    # ── Directories ───────────────────────────────────────────────────────────
    tb3_gazebo_dir   = get_package_share_directory("turtlebot3_gazebo")
    pkg_gazebo_ros   = get_package_share_directory("gazebo_ros")
    nav2_bringup_dir = get_package_share_directory("nav2_bringup")
    bringup_dir      = get_package_share_directory("waiter_robot_bringup")
    restaurant_world = os.path.join(bringup_dir, "worlds", "restaurant.world")

    # ── Launch args ───────────────────────────────────────────────────────────
    use_sim_time  = LaunchConfiguration("use_sim_time",  default="true")
    use_rviz      = LaunchConfiguration("use_rviz",      default="true")
    slam          = LaunchConfiguration("slam",          default="false")
    map_yaml_file = LaunchConfiguration(
        "map",
        default=os.path.join(bringup_dir, "config", "restaurant_map.yaml"),
    )
    nav2_params   = LaunchConfiguration(
        "params_file",
        default=os.path.join(bringup_dir, "config", "nav2_params.yaml"),
    )

    # ── Gazebo: load our world directly. turtlebot3_world.launch.py on Foxy
    #    ignores a passed "world" arg and always loads turtlebot3_worlds/*.model.
    gazebo_server = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            os.path.join(pkg_gazebo_ros, "launch", "gzserver.launch.py")
        ),
        launch_arguments={"world": restaurant_world}.items(),
    )
    gazebo_client = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            os.path.join(pkg_gazebo_ros, "launch", "gzclient.launch.py")
        ),
    )

    # ── Robot state publisher ─────────────────────────────────────────────────
    robot_state_publisher = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            os.path.join(tb3_gazebo_dir, "launch", "robot_state_publisher.launch.py")
        ),
        launch_arguments={"use_sim_time": use_sim_time}.items(),
    )

    # ── Nav2 ─────────────────────────────────────────────────────────────────
    nav2 = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            os.path.join(nav2_bringup_dir, "launch", "bringup_launch.py")
        ),
        launch_arguments={
            "use_sim_time":  use_sim_time,
            "map":           map_yaml_file,
            "params_file":   nav2_params,
            "slam":          slam,
        }.items(),
    )

    # ── Table navigator ───────────────────────────────────────────────────────
    table_navigator = Node(
        package="waiter_robot_navigation",
        executable="table_navigator",
        name="table_navigator",
        output="screen",
        parameters=[{"use_sim_time": use_sim_time}],
    )

    # ── RViz2 ────────────────────────────────────────────────────────────────
    rviz = Node(
        package="rviz2",
        executable="rviz2",
        name="rviz2",
        arguments=["-d", os.path.join(bringup_dir, "config", "waiter_robot.rviz")],
        condition=IfCondition(use_rviz),
        parameters=[{"use_sim_time": use_sim_time}],
    )

    return LaunchDescription([
        DeclareLaunchArgument("use_sim_time", default_value="true"),
        DeclareLaunchArgument("use_rviz",     default_value="true"),
        DeclareLaunchArgument(
            "slam",
            default_value="false",
            description="Run slam_toolbox to build a map instead of loading restaurant_map.yaml",
        ),
        SetEnvironmentVariable("LD_LIBRARY_PATH", _ros2_safe_ld_library_path()),
        SetEnvironmentVariable("GAZEBO_MODEL_PATH", _gazebo_model_path(tb3_gazebo_dir)),
        SetEnvironmentVariable("TURTLEBOT3_MODEL", "waffle"),
        gazebo_server,
        gazebo_client,
        robot_state_publisher,
        nav2,
        table_navigator,
        rviz,
    ])
