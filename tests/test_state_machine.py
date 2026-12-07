"""Unit tests for waiter_robot_navigation.robot_state_machine."""

from __future__ import annotations

from waiter_robot_navigation.robot_state_machine import (
    STATE_EXPRESSION,
    RobotStateMachine,
    State,
)


def test_happy_path_and_history() -> None:
    sm = RobotStateMachine()
    assert sm.transition(State.DISPATCHED)
    assert sm.transition(State.NAVIGATING)
    assert sm.transition(State.ARRIVED)
    assert sm.transition(State.RETURNING)
    assert sm.transition(State.DONE)
    assert sm.transition(State.IDLE)
    assert sm.state is State.IDLE
    assert len(sm.history) == 7
    assert sm.history[-1][1] is State.IDLE


def test_multi_table_redispatch() -> None:
    sm = RobotStateMachine()
    for _ in range(3):
        assert sm.transition(State.DISPATCHED)
        assert sm.transition(State.NAVIGATING)
        assert sm.transition(State.ARRIVED)
    assert sm.state is State.ARRIVED


def test_stuck_failure_and_returning_failure_edges() -> None:
    sm = RobotStateMachine()
    sm.force(State.FAILED)
    assert sm.transition(State.DISPATCHED)
    sm.force(State.STUCK)
    assert sm.transition(State.DISPATCHED)
    sm.force(State.RETURNING)
    assert sm.transition(State.FAILED)
    assert sm.transition(State.IDLE)


def test_illegal_transition_is_rejected() -> None:
    sm = RobotStateMachine()
    assert not sm.transition(State.ARRIVED)
    assert sm.state is State.IDLE
    sm.force(State.DONE)
    assert not sm.transition(State.NAVIGATING)


def test_expression_and_state_callbacks() -> None:
    exprs: list[str] = []
    edges: list[tuple[State, State]] = []
    sm = RobotStateMachine()
    sm.on_expression_change = exprs.append
    sm.on_state_change = lambda old, new: edges.append((old, new))

    sm.transition(State.DISPATCHED)
    sm.transition(State.NAVIGATING)
    sm.transition(State.ARRIVED)
    assert exprs == ["think", "think", "happy"]
    assert edges == [
        (State.IDLE, State.DISPATCHED),
        (State.DISPATCHED, State.NAVIGATING),
        (State.NAVIGATING, State.ARRIVED),
    ]


def test_injected_clock_drives_time_in_state() -> None:
    now = [100.0]
    sm = RobotStateMachine(clock=lambda: now[0])
    sm.transition(State.DISPATCHED)
    now[0] += 7.5
    assert abs(sm.time_in_state() - 7.5) < 1e-6


def test_every_state_has_an_expression() -> None:
    for state in State:
        assert state in STATE_EXPRESSION
