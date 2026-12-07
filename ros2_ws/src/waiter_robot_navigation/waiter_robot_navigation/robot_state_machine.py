"""robot_state_machine.py — Mission finite-state machine for R2-WAITER."""

from __future__ import annotations

import time
from collections.abc import Callable
from enum import Enum, auto


class State(Enum):
    IDLE = auto()  # Waiting for orders
    DISPATCHED = auto()  # Order received, planning
    NAVIGATING = auto()  # Moving to table
    ARRIVED = auto()  # Reached table, TTS plays
    RETURNING = auto()  # Heading back to kitchen
    DONE = auto()  # All orders complete
    STUCK = auto()  # Recovery triggered
    FAILED = auto()  # Goal failed


STATE_EXPRESSION: dict[State, str] = {
    State.IDLE: "sleep",
    State.DISPATCHED: "think",
    State.NAVIGATING: "think",
    State.ARRIVED: "happy",
    State.RETURNING: "think",
    State.DONE: "love",
    State.STUCK: "surprised",
    State.FAILED: "sad",
}

TRANSITIONS: dict[State, list[State]] = {
    State.IDLE: [State.DISPATCHED],
    State.DISPATCHED: [State.NAVIGATING, State.FAILED, State.IDLE],
    State.NAVIGATING: [State.ARRIVED, State.STUCK, State.FAILED, State.DISPATCHED],
    State.ARRIVED: [State.NAVIGATING, State.RETURNING, State.DONE, State.DISPATCHED],
    State.RETURNING: [State.IDLE, State.DONE, State.STUCK, State.FAILED, State.DISPATCHED],
    State.DONE: [State.IDLE],
    State.STUCK: [State.NAVIGATING, State.FAILED, State.IDLE, State.DISPATCHED],
    State.FAILED: [State.IDLE, State.DISPATCHED],
}


class RobotStateMachine:
    """Explicit state machine tracking waiter transitions, dwell time, and UI expressions."""

    def __init__(self, clock: Callable[[], float] | None = None) -> None:
        self._clock = clock or time.monotonic
        self._state = State.IDLE
        self._history: list[tuple[float, State]] = [(self._clock(), State.IDLE)]
        self.on_expression_change: Callable[[str], None] | None = None
        self.on_state_change: Callable[[State, State], None] | None = None

    @property
    def state(self) -> State:
        return self._state

    @property
    def history(self) -> tuple[tuple[float, State], ...]:
        """Read-only transition history of (timestamp, State) pairs."""
        return tuple(self._history)

    def transition(self, new_state: State) -> bool:
        if new_state not in TRANSITIONS.get(self._state, []):
            return False
        self._enter(new_state)
        return True

    def force(self, new_state: State) -> None:
        self._enter(new_state)

    def _enter(self, new_state: State) -> None:
        old = self._state
        self._state = new_state
        self._history.append((self._clock(), new_state))
        if self.on_state_change:
            self.on_state_change(old, new_state)
        if self.on_expression_change:
            self.on_expression_change(STATE_EXPRESSION.get(new_state, "idle"))

    def reset(self) -> None:
        self.force(State.IDLE)

    def time_in_state(self) -> float:
        return self._clock() - self._history[-1][0]
