"""mission_core.py — Shared watchdog, mission execution loop, and delivery telemetry."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum, auto

from waiter_robot_navigation.robot_state_machine import RobotStateMachine, State
from waiter_robot_navigation.route_planner import optimize_delivery_route
from waiter_robot_navigation.waypoints import Waypoint

_TERMINAL_KEYS = ("kitchen", "home")


class GoalOutcome(Enum):
    SUCCEEDED = auto()
    FAILED = auto()
    STUCK = auto()
    CANCELED = auto()
    INVALID_WAYPOINT = auto()


class ProgressWatchdog:
    """Detects navigation stalls only when remaining distance stops decreasing."""

    def __init__(
        self,
        timeout_s: float = 30.0,
        min_progress_m: float = 0.2,
        min_dist_for_stuck_m: float = 0.5,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self.timeout_s = timeout_s
        self.min_progress_m = min_progress_m
        self.min_dist_for_stuck_m = min_dist_for_stuck_m
        self._clock = clock or time.monotonic
        self._best_dist: float | None = None
        self._last_progress_time = self._clock()

    def reset(self) -> None:
        self._best_dist = None
        self._last_progress_time = self._clock()

    def update(self, distance_remaining: float) -> bool:
        """Record latest distance_remaining; return True when declared stuck."""
        now = self._clock()
        if self._best_dist is None or distance_remaining < self._best_dist - self.min_progress_m:
            self._best_dist = distance_remaining
            self._last_progress_time = now
            return False
        if distance_remaining > self.min_dist_for_stuck_m and (
            now - self._last_progress_time > self.timeout_s
        ):
            return True
        return False


@dataclass
class MissionSummary:
    """Structured telemetry produced by a delivery run."""

    requested_tables: tuple[str, ...]
    planned_order: tuple[str, ...]
    arrived: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    stuck: list[str] = field(default_factory=list)
    returned_home: bool = False
    original_distance_m: float = 0.0
    optimized_distance_m: float = 0.0
    distance_saved_pct: float = 0.0
    events: list[str] = field(default_factory=list)


class MissionRunner:
    """Drives RobotStateMachine and route optimization across a delivery sequence."""

    def __init__(
        self,
        waypoints: dict[str, Waypoint],
        state_machine: RobotStateMachine | None = None,
        optimize_route: bool = True,
    ) -> None:
        self.waypoints = waypoints
        self.sm = state_machine or RobotStateMachine()
        self.optimize_route = optimize_route

    def run(
        self,
        table_ids: list[str],
        execute_goal: Callable[[str, Waypoint | None], GoalOutcome],
        *,
        start_xy: tuple[float, float] = (0.0, 0.0),
        home_key: str = "kitchen",
    ) -> MissionSummary:
        """Execute deliveries sequentially, tracking arrivals vs failures and returning home once."""
        events: list[str] = []

        def _capture_expr(expr: str) -> None:
            events.append(f"expr:{expr}")

        prev_expr_cb = self.sm.on_expression_change
        self.sm.on_expression_change = (
            (lambda e: (prev_expr_cb(e), _capture_expr(e)))
            if prev_expr_cb is not None
            else _capture_expr
        )

        # Strip explicit trailing terminal key so we do not return home twice.
        clean_inputs = [t for t in table_ids if t not in _TERMINAL_KEYS]
        explicit_terminal = next(
            (t for t in reversed(table_ids) if t in _TERMINAL_KEYS),
            home_key if home_key in self.waypoints else None,
        )

        plan = optimize_delivery_route(
            clean_inputs,
            self.waypoints,
            start_xy=start_xy,
            terminal_stop=explicit_terminal,
        )
        delivery_order = [
            key
            for key in (plan.optimized_order if self.optimize_route else plan.original_order)
            if key != explicit_terminal
        ]
        planned_full = list(delivery_order) + ([explicit_terminal] if explicit_terminal else [])

        summary = MissionSummary(
            requested_tables=tuple(table_ids),
            planned_order=tuple(planned_full),
            original_distance_m=plan.original_distance_m,
            optimized_distance_m=plan.optimized_distance_m
            if self.optimize_route
            else plan.original_distance_m,
            distance_saved_pct=plan.distance_saved_pct if self.optimize_route else 0.0,
            events=events,
        )

        if self.sm.state != State.IDLE:
            self.sm.force(State.IDLE)

        try:
            for key in delivery_order:
                wp = self.waypoints.get(key)
                if wp is None:
                    events.append(f"failed:{key}")
                    summary.failed.append(key)
                    continue

                self.sm.transition(State.DISPATCHED)
                self.sm.transition(State.NAVIGATING)
                events.append(f"navigating:{key}")

                outcome = execute_goal(key, wp)
                if outcome == GoalOutcome.SUCCEEDED:
                    self.sm.transition(State.ARRIVED)
                    events.append(f"arrived:{key}")
                    summary.arrived.append(key)
                elif outcome == GoalOutcome.STUCK:
                    self.sm.transition(State.STUCK)
                    events.append(f"stuck:{key}")
                    summary.stuck.append(key)
                    self.sm.transition(State.FAILED)
                    events.append(f"failed:{key}")
                    summary.failed.append(key)
                else:
                    self.sm.transition(State.FAILED)
                    events.append(f"failed:{key}")
                    summary.failed.append(key)

            if explicit_terminal and explicit_terminal in self.waypoints:
                home_wp = self.waypoints[explicit_terminal]
                events.append(f"returning:{explicit_terminal}")
                self.sm.force(State.RETURNING)
                home_outcome = execute_goal(explicit_terminal, home_wp)
                if home_outcome == GoalOutcome.SUCCEEDED:
                    self.sm.transition(State.DONE)
                    summary.returned_home = True
                    events.append(f"done:{explicit_terminal}")
                else:
                    self.sm.transition(State.FAILED)
                    summary.failed.append(explicit_terminal)
                    events.append(f"failed:{explicit_terminal}")
                    self.sm.transition(State.IDLE)
            else:
                self.sm.force(State.DONE)
                events.append("done")
        finally:
            self.sm.on_expression_change = prev_expr_cb

        return summary
