"""Unit tests for shortest-tour route optimization."""

from __future__ import annotations

from pathlib import Path

from waiter_robot_navigation.route_planner import optimize_delivery_route
from waiter_robot_navigation.waypoints import Waypoint, load_waypoints

ROOT = Path(__file__).resolve().parents[1]


def test_route_planner_reduces_distance_and_keeps_kitchen_last() -> None:
    waypoints = load_waypoints(ROOT / "locations.json")
    plan = optimize_delivery_route(
        ["button3", "button1", "button2", "kitchen"],
        waypoints,
        start_xy=(0.0, 0.0),
    )

    assert plan.terminal_stop == "kitchen"
    assert plan.optimized_order[-1] == "kitchen"
    assert set(plan.optimized_order[:-1]) == {"button1", "button2", "button3"}
    assert plan.optimized_distance_m <= plan.original_distance_m
    assert plan.distance_saved_m > 0.5
    assert plan.distance_saved_pct > 5.0


def test_route_planner_dedupes_and_preserves_unknown_keys() -> None:
    waypoints = load_waypoints(ROOT / "locations.json")
    plan = optimize_delivery_route(
        ["button1", "unknown_table", "button1", "button2"],
        waypoints,
        terminal_stop="kitchen",
    )

    assert plan.optimized_order[-2:] == ("unknown_table", "kitchen")
    assert plan.optimized_order.count("button1") == 1


def test_two_opt_handles_large_tour_over_eight_stops() -> None:
    synthetic = {
        f"t{i}": Waypoint(f"t{i}", f"Table {i}", float(x), 0.0, 0.0, 0.0, 0.0, 1.0)
        for i, x in enumerate([9, 1, 8, 2, 7, 3, 6, 4, 5, 10])
    }
    synthetic["kitchen"] = Waypoint("kitchen", "Kitchen", 11.0, 0.0, 0.0, 0.0, 0.0, 1.0)

    plan = optimize_delivery_route([f"t{i}" for i in range(10)], synthetic, terminal_stop="kitchen")
    assert plan.optimized_distance_m < plan.original_distance_m
    assert plan.optimized_order[-1] == "kitchen"
