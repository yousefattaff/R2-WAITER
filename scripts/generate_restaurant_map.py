"""Generate or verify the ROS occupancy map PGM from Gazebo restaurant.world."""

from __future__ import annotations

import argparse
import math
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BRINGUP_DIR = ROOT / "ros2_ws" / "src" / "waiter_robot_bringup"
DEFAULT_WORLD = BRINGUP_DIR / "worlds" / "restaurant.world"
DEFAULT_PGM = BRINGUP_DIR / "config" / "restaurant_map.pgm"

MAP_WIDTH = 400
MAP_HEIGHT = 300
MAP_RESOLUTION = 0.05
MAP_ORIGIN_X = -10.0
MAP_ORIGIN_Y = -7.5


def _parse_floats(raw: str | None, expected: int) -> list[float]:
    if not raw:
        return [0.0] * expected
    vals = [float(part) for part in raw.strip().split()]
    if len(vals) < expected:
        vals.extend([0.0] * (expected - len(vals)))
    return vals[:expected]


def extract_world_boxes(world_path: Path) -> list[tuple[str, float, float, float, float, float]]:
    """Return static box obstacles as (name, cx, cy, sx, sy, yaw) tuples."""
    root = ET.fromstring(world_path.read_text(encoding="utf-8"))
    obstacles: list[tuple[str, float, float, float, float, float]] = []
    for model in root.findall(".//world/model"):
        name = model.attrib.get("name", "")
        if name == "floor" or name.endswith("_marker"):
            continue
        static_el = model.find("static")
        if static_el is None or (static_el.text or "").strip().lower() != "true":
            continue
        pose = _parse_floats(model.findtext("pose"), 6)
        cx, cy, _, _, _, yaw = pose
        for box in model.findall(".//collision/geometry/box"):
            size = _parse_floats(box.findtext("size"), 3)
            sx, sy, _ = size
            if sx > 0 and sy > 0:
                obstacles.append((name, cx, cy, sx, sy, yaw))
    return obstacles


def render_pgm_bytes(world_path: Path = DEFAULT_WORLD) -> bytes:
    """Render binary P5 PGM occupancy grid matching restaurant_map.yaml."""
    obstacles = extract_world_boxes(world_path)
    grid = bytearray([254] * (MAP_WIDTH * MAP_HEIGHT))

    for _name, cx, cy, sx, sy, yaw in obstacles:
        half_x = sx / 2.0
        half_y = sy / 2.0
        cos_y = math.cos(-yaw)
        sin_y = math.sin(-yaw)
        radius = math.hypot(half_x, half_y)

        px_min = max(0, int(math.floor((cx - radius - MAP_ORIGIN_X) / MAP_RESOLUTION)))
        px_max = min(MAP_WIDTH - 1, int(math.ceil((cx + radius - MAP_ORIGIN_X) / MAP_RESOLUTION)))
        py_min = max(0, int(math.floor((cy - radius - MAP_ORIGIN_Y) / MAP_RESOLUTION)))
        py_max = min(MAP_HEIGHT - 1, int(math.ceil((cy + radius - MAP_ORIGIN_Y) / MAP_RESOLUTION)))

        for py in range(py_min, py_max + 1):
            wy = MAP_ORIGIN_Y + (py + 0.5) * MAP_RESOLUTION
            dy = wy - cy
            row = (MAP_HEIGHT - 1 - py) * MAP_WIDTH
            for px in range(px_min, px_max + 1):
                wx = MAP_ORIGIN_X + (px + 0.5) * MAP_RESOLUTION
                dx = wx - cx
                lx = dx * cos_y - dy * sin_y
                ly = dx * sin_y + dy * cos_y
                if abs(lx) <= half_x + 1e-6 and abs(ly) <= half_y + 1e-6:
                    grid[row + px] = 0

    header = f"P5\n{MAP_WIDTH} {MAP_HEIGHT}\n255\n".encode("ascii")
    return header + bytes(grid)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Generate or verify restaurant_map.pgm from restaurant.world."
    )
    parser.add_argument("--world", type=Path, default=DEFAULT_WORLD)
    parser.add_argument("--output", type=Path, default=DEFAULT_PGM)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify that existing PGM matches restaurant.world without modifying it.",
    )
    args = parser.parse_args()

    expected = render_pgm_bytes(args.world)
    if args.check:
        if not args.output.exists():
            print(f"Missing PGM map: {args.output}", file=sys.stderr)
            return 1
        actual = args.output.read_bytes()
        if actual != expected:
            print(
                f"PGM mismatch for {args.output} ({len(actual)} vs {len(expected)} bytes)",
                file=sys.stderr,
            )
            return 1
        print(f"OK: {args.output} matches {args.world} ({MAP_WIDTH}x{MAP_HEIGHT}).")
        return 0

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(expected)
    print(f"Generated {args.output} ({MAP_WIDTH}x{MAP_HEIGHT}, {len(expected)} bytes).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
