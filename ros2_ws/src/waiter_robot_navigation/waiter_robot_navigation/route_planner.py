"""route_planner.py — Shortest-path multi-table delivery tour optimizer."""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass

from waiter_robot_navigation.waypoints import Waypoint

_TERMINAL_KEYS = ("kitchen", "home")


@dataclass(frozen=True)
class RoutePlan:
    """Comparison between operator selection order and distance-minimized order."""

    start_xy: tuple[float, float]
    original_order: tuple[str, ...]
    optimized_order: tuple[str, ...]
    terminal_stop: str | None
    original_distance_m: float
    optimized_distance_m: float
    distance_saved_m: float
    distance_saved_pct: float


def _tour_distance(
    order: list[str],
    waypoints: dict[str, Waypoint],
    start_xy: tuple[float, float],
    terminal_stop: str | None,
) -> float:
    total = 0.0
    curr_x, curr_y = start_xy
    for key in order:
        wp = waypoints.get(key)
        if wp is None:
            continue
        total += math.hypot(wp.x - curr_x, wp.y - curr_y)
        curr_x, curr_y = wp.x, wp.y
    if terminal_stop and terminal_stop in waypoints:
        end_wp = waypoints[terminal_stop]
        total += math.hypot(end_wp.x - curr_x, end_wp.y - curr_y)
    return total


def _two_opt(
    order: list[str],
    waypoints: dict[str, Waypoint],
    start_xy: tuple[float, float],
    terminal_stop: str | None,
) -> list[str]:
    best = list(order)
    best_dist = _tour_distance(best, waypoints, start_xy, terminal_stop)
    improved = True
    while improved:
        improved = False
        for i in range(len(best) - 1):
            for j in range(i + 2, len(best) + 1):
                candidate = best[:i] + list(reversed(best[i:j])) + best[j:]
                cand_dist = _tour_distance(candidate, waypoints, start_xy, terminal_stop)
                if cand_dist + 1e-9 < best_dist:
                    best = candidate
                    best_dist = cand_dist
                    improved = True
    return best


def optimize_delivery_route(
    table_ids: list[str],
    waypoints: dict[str, Waypoint],
    start_xy: tuple[float, float] = (0.0, 0.0),
    terminal_stop: str | None = None,
) -> RoutePlan:
    """Reorder delivery tables to minimize total travel distance while keeping kitchen last."""
    deduped: list[str] = []
    for tid in table_ids:
        if tid not in deduped:
            deduped.append(tid)

    detected_terminal = terminal_stop
    deliveries: list[str] = []
    for tid in deduped:
        if detected_terminal is None and tid in _TERMINAL_KEYS:
            detected_terminal = tid
        elif tid != detected_terminal:
            deliveries.append(tid)

    known_stops = [tid for tid in deliveries if tid in waypoints]
    unknown_stops = [tid for tid in deliveries if tid not in waypoints]

    if len(known_stops) <= 1:
        best_known = list(known_stops)
    elif len(known_stops) <= 8:
        best_known = list(
            min(
                itertools.permutations(known_stops),
                key=lambda perm: _tour_distance(list(perm), waypoints, start_xy, detected_terminal),
            )
        )
    else:
        remaining = list(known_stops)
        greedy: list[str] = []
        curr = start_xy
        while remaining:
            nxt = min(remaining, key=lambda key: waypoints[key].distance_to(curr))
            greedy.append(nxt)
            curr = waypoints[nxt].xy
            remaining.remove(nxt)
        best_known = _two_opt(greedy, waypoints, start_xy, detected_terminal)

    orig_dist = round(_tour_distance(known_stops, waypoints, start_xy, detected_terminal), 3)
    opt_dist = round(_tour_distance(best_known, waypoints, start_xy, detected_terminal), 3)
    saved_m = round(max(0.0, orig_dist - opt_dist), 3)
    saved_pct = round((saved_m / orig_dist) * 100.0, 2) if orig_dist > 1e-9 else 0.0

    orig_full = list(deliveries) + ([detected_terminal] if detected_terminal else [])
    opt_full = list(best_known) + unknown_stops + ([detected_terminal] if detected_terminal else [])

    return RoutePlan(
        start_xy=start_xy,
        original_order=tuple(orig_full),
        optimized_order=tuple(opt_full),
        terminal_stop=detected_terminal,
        original_distance_m=orig_dist,
        optimized_distance_m=opt_dist,
        distance_saved_m=saved_m,
        distance_saved_pct=saved_pct,
    )
