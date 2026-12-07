"""Zero-ROS offline mission simulator CLI for R2-WAITER."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAV_PKG = ROOT / "ros2_ws" / "src" / "waiter_robot_navigation"
for candidate in (ROOT, NAV_PKG):
    if str(candidate) not in sys.path:
        sys.path.insert(0, str(candidate))

from waiter_robot_navigation.mission_core import (  # noqa: E402
    GoalOutcome,
    MissionRunner,
    ProgressWatchdog,
)
from waiter_robot_navigation.robot_state_machine import RobotStateMachine  # noqa: E402
from waiter_robot_navigation.waypoints import (  # noqa: E402
    Waypoint,
    audit_waypoints_against_map,
    load_waypoints,
)

DEFAULT_LOCATIONS = ROOT / "locations.json"
DEFAULT_MAP_YAML = (
    ROOT / "ros2_ws" / "src" / "waiter_robot_bringup" / "config" / "restaurant_map.yaml"
)


def run_simulation(
    tables: list[str],
    *,
    start_xy: tuple[float, float] = (0.0, 0.0),
    optimize_route: bool = True,
    inject_stuck: set[str] | None = None,
    inject_failure: set[str] | None = None,
    locations_path: Path = DEFAULT_LOCATIONS,
    map_yaml_path: Path = DEFAULT_MAP_YAML,
) -> dict[str, object]:
    """Execute one offline simulated delivery mission and return telemetry."""
    stuck_targets = inject_stuck or set()
    fail_targets = inject_failure or set()

    waypoints = load_waypoints(locations_path)
    map_audit = audit_waypoints_against_map(waypoints, map_yaml_path)

    sim_clock = [0.0]
    sm = RobotStateMachine(clock=lambda: sim_clock[0])
    runner = MissionRunner(waypoints, state_machine=sm, optimize_route=optimize_route)

    def _simulate_goal(key: str, wp: Waypoint | None) -> GoalOutcome:
        if wp is None:
            return GoalOutcome.INVALID_WAYPOINT
        if key in fail_targets:
            sim_clock[0] += 3.0
            return GoalOutcome.FAILED
        if key in stuck_targets:
            watchdog = ProgressWatchdog(timeout_s=30.0, clock=lambda: sim_clock[0])
            watchdog.update(2.4)
            sim_clock[0] += 31.0
            if watchdog.update(2.4):
                return GoalOutcome.STUCK
        sim_clock[0] += 5.0
        return GoalOutcome.SUCCEEDED

    summary = runner.run(tables, _simulate_goal, start_xy=start_xy)
    return {
        "requested_tables": list(summary.requested_tables),
        "planned_order": list(summary.planned_order),
        "arrived": list(summary.arrived),
        "stuck": list(summary.stuck),
        "failed": list(summary.failed),
        "returned_home": summary.returned_home,
        "original_distance_m": summary.original_distance_m,
        "optimized_distance_m": summary.optimized_distance_m,
        "distance_saved_m": round(summary.original_distance_m - summary.optimized_distance_m, 3),
        "distance_saved_pct": summary.distance_saved_pct,
        "final_state": sm.state.name,
        "events": list(summary.events),
        "map_audit": map_audit,
    }


def _format_human(telemetry: dict[str, object]) -> str:
    lines = [
        "R2-WAITER Offline Mission Simulator",
        "-----------------------------------",
        f"Requested tables : {', '.join(telemetry['requested_tables'])}",  # type: ignore[arg-type]
        f"Planned order    : {' -> '.join(telemetry['planned_order'])}",  # type: ignore[arg-type]
        (
            f"Route distance   : {telemetry['original_distance_m']} m -> "
            f"{telemetry['optimized_distance_m']} m "
            f"(saved {telemetry['distance_saved_m']} m / {telemetry['distance_saved_pct']}%)"
        ),
        f"Arrived          : {telemetry['arrived']}",
        f"Stuck            : {telemetry['stuck']}",
        f"Failed           : {telemetry['failed']}",
        f"Returned kitchen : {telemetry['returned_home']}",
        f"Final state      : {telemetry['final_state']}",
        f"Map audit        : in_bounds={len(telemetry['map_audit']['in_bounds'])}, "  # type: ignore[index]
        f"out_of_bounds={telemetry['map_audit']['out_of_bounds']}, "  # type: ignore[index]
        f"uncalibrated={len(telemetry['map_audit']['uncalibrated_tables'])}",  # type: ignore[index]
        f"Telemetry events : {' | '.join(telemetry['events'])}",  # type: ignore[arg-type]
    ]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Simulate an R2-WAITER delivery mission offline.")
    parser.add_argument(
        "--tables",
        nargs="+",
        default=["button3", "button1", "button2"],
        help="Table keys from locations.json",
    )
    parser.add_argument("--start-x", type=float, default=0.0)
    parser.add_argument("--start-y", type=float, default=0.0)
    parser.add_argument(
        "--no-optimize",
        action="store_true",
        help="Preserve input table order instead of optimizing shortest tour.",
    )
    parser.add_argument(
        "--inject-stuck",
        nargs="*",
        default=[],
        help="Waypoint keys to trigger ProgressWatchdog stall.",
    )
    parser.add_argument(
        "--inject-failure",
        nargs="*",
        default=[],
        help="Waypoint keys to simulate Nav2 failure.",
    )
    parser.add_argument("--json", action="store_true", help="Print structured JSON output.")
    args = parser.parse_args()

    telemetry = run_simulation(
        args.tables,
        start_xy=(args.start_x, args.start_y),
        optimize_route=not args.no_optimize,
        inject_stuck=set(args.inject_stuck),
        inject_failure=set(args.inject_failure),
    )
    if args.json:
        print(json.dumps(telemetry, indent=2))
    else:
        print(_format_human(telemetry))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
