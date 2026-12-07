"""Integrity tests for configs, ROS 2 Foxy YAML/XML/PGM assets, HTML, and Python UI syntax."""

from __future__ import annotations

import ast
import py_compile
import xml.etree.ElementTree as ET
from pathlib import Path

import yaml
from waiter_robot_navigation.waypoints import audit_waypoints_against_map, load_waypoints

from config import Settings
from scripts.generate_restaurant_map import (
    DEFAULT_PGM,
    DEFAULT_WORLD,
    MAP_HEIGHT,
    MAP_WIDTH,
    render_pgm_bytes,
)

ROOT = Path(__file__).resolve().parents[1]
BRINGUP = ROOT / "ros2_ws" / "src" / "waiter_robot_bringup"


def test_settings_and_waypoints_audit() -> None:
    cfg = Settings.from_json(ROOT / "config.json")
    assert cfg.app.name == "Waiter Robot"
    assert cfg.tables.total_count == 12
    assert cfg.turtle.optimize_route is True

    waypoints = load_waypoints(ROOT / "locations.json")
    assert "kitchen" in waypoints
    assert "home" in waypoints

    audit = audit_waypoints_against_map(waypoints, BRINGUP / "config" / "restaurant_map.yaml")
    assert audit["invalid_quaternions"] == []
    assert "button1" in audit["in_bounds"]
    assert "button2" in audit["in_bounds"]
    assert "button3" in audit["in_bounds"]
    assert "kitchen" in audit["in_bounds"]


def test_nav2_params_and_rviz_are_foxy_compatible() -> None:
    nav2 = yaml.safe_load((BRINGUP / "config" / "nav2_params.yaml").read_text(encoding="utf-8"))
    raw = yaml.safe_dump(nav2)
    assert "MPPIController" not in raw
    assert nav2["amcl"]["ros__parameters"]["robot_model_type"] == "differential"
    assert nav2["controller_server"]["ros__parameters"]["FollowPath"]["plugin"] == (
        "dwb_core::DWBLocalPlanner"
    )
    assert "recoveries_server" in nav2

    rviz_path = BRINGUP / "config" / "waiter_robot.rviz"
    assert rviz_path.is_file()
    rviz_data = yaml.safe_load(rviz_path.read_text(encoding="utf-8"))
    assert "Visualization Manager" in rviz_data


def test_pgm_map_matches_restaurant_world() -> None:
    assert DEFAULT_PGM.is_file()
    actual = DEFAULT_PGM.read_bytes()
    expected = render_pgm_bytes(DEFAULT_WORLD)
    assert actual == expected
    assert actual.startswith(f"P5\n{MAP_WIDTH} {MAP_HEIGHT}\n255\n".encode("ascii"))
    header, body = actual.split(b"\n255\n", 1)
    assert len(body) == MAP_WIDTH * MAP_HEIGHT


def test_ros_manifests_and_srv_valid() -> None:
    srv_text = (
        ROOT
        / "ros2_ws"
        / "src"
        / "waiter_robot_navigation_interfaces"
        / "srv"
        / "NavigateToTable.srv"
    ).read_text(encoding="utf-8")
    assert not srv_text.startswith("#!")

    cmake_text = (
        ROOT / "ros2_ws" / "src" / "waiter_robot_navigation_interfaces" / "CMakeLists.txt"
    ).read_text(encoding="utf-8")
    assert "ament_export_dependencies(rosidl_default_runtime)" in cmake_text

    for pkg in (
        "waiter_robot_bringup",
        "waiter_robot_navigation",
        "waiter_robot_navigation_interfaces",
    ):
        tree = ET.parse(ROOT / "ros2_ws" / "src" / pkg / "package.xml")
        assert tree.getroot().findtext("name") == pkg

    nav_pkg_xml = (ROOT / "ros2_ws" / "src" / "waiter_robot_navigation" / "package.xml").read_text(
        encoding="utf-8"
    )
    assert "nav2_simple_commander" not in nav_pkg_xml
    assert "action_msgs" in nav_pkg_xml


def test_html_and_python_ui_hygiene() -> None:
    html = (ROOT / "index.html").read_text(encoding="utf-8")
    assert "clearTimeout(resetTimer)" in html
    assert "setInterval" not in html

    for py_path in (
        ROOT / "app.py",
        ROOT / "src" / "orders_window.py",
        ROOT / "src" / "ros2_bridge.py",
    ):
        py_compile.compile(str(py_path), doraise=True)

    orders_ast = ast.parse((ROOT / "src" / "orders_window.py").read_text(encoding="utf-8"))
    orders_cls = next(
        n for n in orders_ast.body if isinstance(n, ast.ClassDef) and n.name == "OrdersWindow"
    )
    method_names = [n.name for n in orders_cls.body if isinstance(n, ast.FunctionDef)]
    assert len(method_names) == len(set(method_names))
