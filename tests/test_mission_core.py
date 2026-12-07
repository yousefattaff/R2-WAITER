"""Unit tests for ProgressWatchdog and MissionRunner."""

from __future__ import annotations

from pathlib import Path

from waiter_robot_navigation.mission_core import (
    GoalOutcome,
    MissionRunner,
    ProgressWatchdog,
)
from waiter_robot_navigation.robot_state_machine import RobotStateMachine, State
from waiter_robot_navigation.waypoints import Waypoint, load_waypoints

ROOT = Path(__file__).resolve().parents[1]


def test_watchdog_triggers_only_after_stall_beyond_threshold() -> None:
    now = [0.0]
    wd = ProgressWatchdog(
        timeout_s=30.0,
        min_progress_m=0.2,
        min_dist_for_stuck_m=0.5,
        clock=lambda: now[0],
    )

    assert wd.update(4.0) is False
    now[0] += 20.0
    assert wd.update(3.5) is False  # made progress > 0.2m
    now[0] += 25.0
    assert wd.update(3.45) is False  # within 30s timeout
    now[0] += 10.0
    assert wd.update(3.45) is True  # exceeded 30s with no progress

    # Close to goal (<0.5m) should never trigger stuck
    wd2 = ProgressWatchdog(timeout_s=30.0, clock=lambda: now[0])
    now[0] += 1.0
    assert wd2.update(0.35) is False
    now[0] += 100.0
    assert wd2.update(0.35) is False


def test_watchdog_frozen_clock_never_falsely_triggers() -> None:
    wd = ProgressWatchdog(timeout_s=30.0, clock=lambda: 42.0)
    assert wd.update(3.0) is False
    assert wd.update(3.0) is False


def test_mission_runner_separates_arrivals_from_stuck_and_failed() -> None:
    waypoints = load_waypoints(ROOT / "locations.json")
    sm = RobotStateMachine()
    runner = MissionRunner(waypoints, state_machine=sm, optimize_route=True)

    def _exec(key: str, _wp: Waypoint | None) -> GoalOutcome:
        if key == "button2":
            return GoalOutcome.STUCK
        if key == "button3":
            return GoalOutcome.FAILED
        return GoalOutcome.SUCCEEDED

    summary = runner.run(["button3", "button1", "button2", "kitchen"], _exec)

    assert "button1" in summary.arrived
    assert "button2" not in summary.arrived
    assert "button3" not in summary.arrived
    assert summary.stuck == ["button2"]
    assert set(summary.failed) == {"button2", "button3"}
    assert summary.returned_home is True
    assert sm.state is State.DONE
    assert summary.planned_order.count("kitchen") == 1
