"""CLI tests for scripts/simulate_mission.py."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "simulate_mission.py"


def test_cli_happy_path_json() -> None:
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), "--tables", "button3", "button1", "button2", "--json"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    data = json.loads(proc.stdout)
    assert data["final_state"] == "DONE"
    assert data["returned_home"] is True
    assert set(data["arrived"]) == {"button1", "button2", "button3"}
    assert data["distance_saved_pct"] > 0.0


def test_cli_injected_stuck_and_failure() -> None:
    proc = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--tables",
            "button3",
            "button1",
            "button2",
            "--inject-stuck",
            "button2",
            "--inject-failure",
            "button3",
            "--json",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    data = json.loads(proc.stdout)
    assert "button1" in data["arrived"]
    assert "button2" not in data["arrived"]
    assert "button3" not in data["arrived"]
    assert data["stuck"] == ["button2"]
    assert set(data["failed"]) == {"button2", "button3"}
