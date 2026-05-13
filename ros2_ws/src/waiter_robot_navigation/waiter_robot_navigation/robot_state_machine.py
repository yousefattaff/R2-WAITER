"""
robot_state_machine.py — simplified (no OTP, no Arduino)
"""
from __future__ import annotations
import time
from enum import Enum, auto
from typing import Callable, Optional

class State(Enum):
    IDLE       = auto()   # Waiting for orders
    DISPATCHED = auto()   # Order received, planning
    NAVIGATING = auto()   # Moving to table
    ARRIVED    = auto()   # Reached table, TTS plays
    RETURNING  = auto()   # Heading back to kitchen
    DONE       = auto()   # All orders complete
    STUCK      = auto()   # Recovery triggered
    FAILED     = auto()   # Goal failed

STATE_EXPRESSION: dict[State, str] = {
    State.IDLE:       "sleep",
    State.DISPATCHED: "think",
    State.NAVIGATING: "think",
    State.ARRIVED:    "happy",
    State.RETURNING:  "think",
    State.DONE:       "love",
    State.STUCK:      "surprised",
    State.FAILED:     "sad",
}

TRANSITIONS: dict[State, list[State]] = {
    State.IDLE:       [State.DISPATCHED],
    State.DISPATCHED: [State.NAVIGATING, State.FAILED],
    State.NAVIGATING: [State.ARRIVED, State.STUCK, State.FAILED],
    State.ARRIVED:    [State.NAVIGATING, State.RETURNING, State.DONE],
    State.RETURNING:  [State.IDLE, State.DONE, State.STUCK],
    State.DONE:       [State.IDLE],
    State.STUCK:      [State.NAVIGATING, State.FAILED, State.IDLE],
    State.FAILED:     [State.IDLE],
}

class RobotStateMachine:
    def __init__(self):
        self._state = State.IDLE
        self._history = [(time.time(), State.IDLE)]
        self.on_expression_change: Optional[Callable[[str], None]] = None
        self.on_state_change: Optional[Callable[[State, State], None]] = None

    @property
    def state(self): return self._state

    def transition(self, new_state: State) -> bool:
        if new_state not in TRANSITIONS.get(self._state, []):
            return False
        old = self._state
        self._state = new_state
        self._history.append((time.time(), new_state))
        if self.on_state_change: self.on_state_change(old, new_state)
        if self.on_expression_change:
            self.on_expression_change(STATE_EXPRESSION.get(new_state, "idle"))
        return True

    def force(self, new_state: State):
        old = self._state
        self._state = new_state
        self._history.append((time.time(), new_state))
        if self.on_state_change: self.on_state_change(old, new_state)
        if self.on_expression_change:
            self.on_expression_change(STATE_EXPRESSION.get(new_state, "idle"))

    def reset(self): self.force(State.IDLE)
    def time_in_state(self): return time.time() - self._history[-1][0]
