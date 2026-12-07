"""waypoints.py — Pure-Python waypoint loading, quaternion check, and map bounds audit."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path

import yaml


@dataclass(frozen=True)
class Waypoint:
    """Named 2D map goal with quaternion orientation."""

    key: str
    label: str
    x: float
    y: float
    ox: float
    oy: float
    oz: float
    ow: float

    @property
    def xy(self) -> tuple[float, float]:
        return (self.x, self.y)

    def distance_to(self, other_xy: tuple[float, float]) -> float:
        """Euclidean distance in metres to an (x, y) point."""
        return math.hypot(self.x - other_xy[0], self.y - other_xy[1])

    def is_unit_quaternion(self, tol: float = 1e-2) -> bool:
        """Return True if orientation norm is within tolerance of 1.0."""
        norm = math.sqrt(self.ox**2 + self.oy**2 + self.oz**2 + self.ow**2)
        return abs(norm - 1.0) <= tol


def parse_waypoint(key: str, entry: object) -> Waypoint | None:
    """Validate and parse one entry from locations.json; return None if invalid."""
    if isinstance(entry, dict):
        label = str(entry.get("label") or key)
        coords = entry.get("coordinates")
    else:
        label = key
        coords = entry

    if not isinstance(coords, (list, tuple)) or len(coords) != 6:
        return None
    try:
        vals = [float(v) for v in coords]
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(v) for v in vals):
        return None
    x, y, ox, oy, oz, ow = vals
    return Waypoint(key=key, label=label, x=x, y=y, ox=ox, oy=oy, oz=oz, ow=ow)


def load_waypoints(path: Path) -> dict[str, Waypoint]:
    """Load valid waypoints from a locations.json file."""
    data = json.loads(path.read_text(encoding="utf-8"))
    raw_locations = data.get("locations", {})
    waypoints: dict[str, Waypoint] = {}
    for key, entry in raw_locations.items():
        wp = parse_waypoint(str(key), entry)
        if wp is not None:
            waypoints[str(key)] = wp
    return waypoints


def audit_waypoints_against_map(
    waypoints: dict[str, Waypoint],
    map_yaml_path: Path,
    *,
    map_width_px: int = 400,
    map_height_px: int = 300,
) -> dict[str, object]:
    """Classify waypoints into in-bounds, out-of-bounds, origin-placeholder, and bad quaternions."""
    meta = yaml.safe_load(map_yaml_path.read_text(encoding="utf-8")) or {}
    resolution = float(meta.get("resolution", 0.05))
    origin = meta.get("origin", [0.0, 0.0, 0.0])
    min_x = float(origin[0])
    min_y = float(origin[1])
    max_x = min_x + map_width_px * resolution
    max_y = min_y + map_height_px * resolution

    in_bounds: list[str] = []
    out_of_bounds: list[str] = []
    uncalibrated_tables: list[str] = []
    invalid_quaternions: list[str] = []

    for key, wp in waypoints.items():
        if key.startswith("button") and abs(wp.x) < 1e-9 and abs(wp.y) < 1e-9:
            uncalibrated_tables.append(key)
        elif min_x <= wp.x <= max_x and min_y <= wp.y <= max_y:
            in_bounds.append(key)
        else:
            out_of_bounds.append(key)
        if not wp.is_unit_quaternion():
            invalid_quaternions.append(key)

    return {
        "bounds": {"min_x": min_x, "max_x": max_x, "min_y": min_y, "max_y": max_y},
        "in_bounds": in_bounds,
        "out_of_bounds": out_of_bounds,
        "uncalibrated_tables": uncalibrated_tables,
        "invalid_quaternions": invalid_quaternions,
    }
