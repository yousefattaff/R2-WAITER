"""table_navigator.py — Autonomous navigator for ROS 2 Foxy (no OTP, no Arduino).

Uses a plain rclpy NavigateToPose action client on a SingleThreadedExecutor,
with shared ProgressWatchdog stuck detection and shortest-tour route planning.
"""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path

import rclpy
from action_msgs.msg import GoalStatus
from geometry_msgs.msg import PoseStamped
from nav2_msgs.action import NavigateToPose
from rclpy.action import ActionClient
from rclpy.executors import SingleThreadedExecutor
from rclpy.node import Node
from std_msgs.msg import String
from waiter_robot_navigation_interfaces.srv import NavigateToTable

from waiter_robot_navigation.mission_core import ProgressWatchdog
from waiter_robot_navigation.robot_state_machine import RobotStateMachine, State
from waiter_robot_navigation.route_planner import optimize_delivery_route
from waiter_robot_navigation.waypoints import Waypoint, load_waypoints

TABLE_DWELL_TIME = 8.0
STUCK_TIMEOUT = 30.0
STUCK_MIN_PROGRESS = 0.2
GOAL_RESULT_TIMEOUT = 600.0
GOAL_ACCEPT_TIMEOUT = 10.0
NAV2_SERVER_TIMEOUT = 5.0
_TERMINAL_KEYS = ("kitchen", "home")


def _find_locations_file() -> Path:
    """Locate locations.json from env override, source tree, install tree, or CWD."""
    override = os.environ.get("WAITER_LOCATIONS_FILE")
    if override:
        return Path(override).expanduser()
    for parent in Path(__file__).resolve().parents:
        candidate = parent / "locations.json"
        if candidate.is_file():
            return candidate
    return Path.cwd() / "locations.json"


class TableNavigator(Node):
    """ROS 2 Foxy sequential delivery node driving Nav2 NavigateToPose."""

    def __init__(self, *, optimize_route: bool = True) -> None:
        super().__init__("table_navigator")
        self.optimize_route = optimize_route
        self.sm = RobotStateMachine(clock=self._now)
        self.sm.on_expression_change = self._pub_expr
        self.sm.on_state_change = self._on_state

        self._nav_client = ActionClient(self, NavigateToPose, "navigate_to_pose")

        self._expr_pub = self.create_publisher(String, "/face_expression", 10)
        self._status_pub = self.create_publisher(String, "/robot_status", 10)
        self._tts_pub = self.create_publisher(String, "/tts_speak", 10)

        self.create_subscription(String, "/tts_speak_request", self._tts_req_cb, 10)
        self.create_subscription(String, "/cmd_vel_str", self._vel_cb, 10)

        self.create_service(NavigateToTable, "/navigate_to_table", self._nav_srv_cb)

        self._queue: list[str] = []
        self._queue_lock = threading.Lock()
        self._thread_lock = threading.Lock()
        self._locations: dict[str, Waypoint] = self._load_locations()
        self._nav_thread: threading.Thread | None = None
        self._explicit_terminal: str | None = None

        self._accept_event = threading.Event()
        self._result_event = threading.Event()
        self._feedback_lock = threading.Lock()
        self._goal_handle = None
        self._goal_status: int | None = None
        self._send_future = None
        self._result_future = None
        self._last_feedback = None
        self._active_key = ""

        self.get_logger().info(
            "TableNavigator ready. Locations: %s",
            list(self._locations.keys()),
        )

    def _load_locations(self) -> dict[str, Waypoint]:
        path = _find_locations_file()
        try:
            return load_waypoints(path)
        except Exception as e:
            self.get_logger().error("Could not load %s: %s", path, e)
            return {}

    def _make_pose(self, wp: Waypoint) -> PoseStamped:
        p = PoseStamped()
        p.header.frame_id = "map"
        p.header.stamp = self.get_clock().now().to_msg()
        p.pose.position.x = wp.x
        p.pose.position.y = wp.y
        p.pose.orientation.x = wp.ox
        p.pose.orientation.y = wp.oy
        p.pose.orientation.z = wp.oz
        p.pose.orientation.w = wp.ow
        return p

    def _label(self, key: str) -> str:
        wp = self._locations.get(key)
        return wp.label if wp is not None else key

    def _now(self) -> float:
        return self.get_clock().now().nanoseconds / 1e9

    def _has_queued(self) -> bool:
        with self._queue_lock:
            return bool(self._queue)

    def _pop_queued(self) -> str | None:
        with self._queue_lock:
            return self._queue.pop(0) if self._queue else None

    def _nav_srv_cb(self, req, res):
        if not req.table_ids:
            res.success = False
            res.message = "No table ids supplied"
            return res

        requested = list(req.table_ids)
        terminal = next((t for t in reversed(requested) if t in _TERMINAL_KEYS), None)
        deliveries = [t for t in requested if t not in _TERMINAL_KEYS]
        if self.optimize_route and len(deliveries) > 1:
            plan = optimize_delivery_route(
                deliveries,
                self._locations,
                terminal_stop=terminal,
            )
            ordered = [t for t in plan.optimized_order if t != terminal]
        else:
            ordered = deliveries

        # Avoid double return home if caller ended table_ids with kitchen/home.
        with self._queue_lock:
            self._queue.extend(ordered)
            if terminal is not None:
                self._explicit_terminal = terminal
            queued = len(self._queue)

        self.get_logger().info("Queued: %s (terminal=%s)", ordered, terminal)
        res.success = True
        res.message = f"Queued {len(ordered)} delivery goals"
        with self._thread_lock:
            alive = self._nav_thread is not None and self._nav_thread.is_alive()
        if alive:
            self.get_logger().info("Mission active; %d goal(s) pending", queued)
            return res
        if self.sm.state != State.IDLE:
            self.sm.force(State.IDLE)
        self._start()
        return res

    def _start(self) -> None:
        with self._thread_lock:
            if self._nav_thread and self._nav_thread.is_alive():
                return
            self._nav_thread = threading.Thread(target=self._run, daemon=True)
            self._nav_thread.start()

    def _run(self) -> None:
        try:
            if not self._wait_for_nav2():
                return
            while True:
                key = self._pop_queued()
                while key is not None:
                    try:
                        self._handle_goal(key)
                    except Exception as e:
                        self.get_logger().error("Goal %s failed: %s", key, e)
                        self._pub_status(f"failed:{key}")
                    key = self._pop_queued()
                try:
                    self._return_home()
                except Exception as e:
                    self.get_logger().error("Return home failed: %s", e)
                    self._pub_status("failed:home")
                    self.sm.force(State.IDLE)
                if not self._has_queued():
                    break
                if self.sm.state == State.DONE:
                    self.sm.transition(State.IDLE)
                self.get_logger().info("New goals queued while returning; continuing")
        except Exception as e:
            self.get_logger().error("Navigation mission aborted: %s", e)
        finally:
            with self._thread_lock:
                self._nav_thread = None
                restart = self._has_queued()
            if restart and rclpy.ok():
                self._start()

    def _wait_for_nav2(self) -> bool:
        while rclpy.ok():
            if self._nav_client.wait_for_server(timeout_sec=NAV2_SERVER_TIMEOUT):
                return True
            self.get_logger().warning("Waiting for Nav2 /navigate_to_pose...")
        return False

    def _handle_goal(self, key: str) -> None:
        wp = self._locations.get(key)
        if wp is None:
            self.get_logger().error("Unknown or invalid location: %s", key)
            self._pub_status(f"failed:{key}")
            return

        label = self._label(key)
        self.get_logger().info("Going to %s (%s)", label, key)
        self.sm.transition(State.DISPATCHED)
        self.sm.transition(State.NAVIGATING)
        self._active_key = key
        status = self._navigate(self._make_pose(wp))
        self._active_key = ""

        if status == GoalStatus.STATUS_SUCCEEDED:
            self.sm.transition(State.ARRIVED)
            self._pub_status(f"arrived:{key}")
            if key.startswith("button"):
                self._speak(f"لقد وصلت إلى {label}، تفضلوا بأخذ طلبكم من الرف")
            time.sleep(TABLE_DWELL_TIME)
            return

        self.get_logger().error("Failed to reach %s (status %s)", label, status)
        self.sm.transition(State.FAILED)
        self._pub_status(f"failed:{key}")
        self._speak(f"لم أتمكن من الوصول إلى {label}")

    def _navigate(self, pose: PoseStamped) -> int | None:
        """Send one goal and block until it finishes. Returns GoalStatus or None."""
        self._accept_event.clear()
        self._result_event.clear()
        self._goal_handle = None
        self._goal_status = None
        self._send_future = None
        self._result_future = None
        with self._feedback_lock:
            self._last_feedback = None

        self._send_future = self._nav_client.send_goal_async(
            NavigateToPose.Goal(pose=pose),
            feedback_callback=self._on_feedback,
        )
        self._send_future.add_done_callback(self._on_accept)
        if not self._accept_event.wait(timeout=GOAL_ACCEPT_TIMEOUT):
            self.get_logger().error("Goal response timeout")
            return None

        handle = self._goal_handle
        if handle is None or not handle.accepted:
            self.get_logger().error("Goal rejected by Nav2")
            return None

        self._result_future = handle.get_result_async()
        self._result_future.add_done_callback(self._on_result)
        return self._wait_for_result()

    def _on_accept(self, future) -> None:
        if future is not self._send_future:
            return
        try:
            self._goal_handle = future.result()
        except Exception as e:
            self.get_logger().error("Goal request failed: %s", e)
            self._goal_handle = None
        finally:
            self._accept_event.set()

    def _on_result(self, future) -> None:
        if future is not self._result_future:
            return
        try:
            self._goal_status = future.result().status
        except Exception as e:
            self.get_logger().error("Goal result failed: %s", e)
            self._goal_status = None
        finally:
            self._result_event.set()

    def _on_feedback(self, feedback_msg) -> None:
        fb = getattr(feedback_msg, "feedback", feedback_msg)
        with self._feedback_lock:
            self._last_feedback = fb
        dist = getattr(fb, "distance_remaining", None)
        if dist is not None and self._active_key:
            self._pub_status(f"navigating:{self._active_key}:dist={float(dist):.2f}")

    def _wait_for_result(self) -> int | None:
        watchdog = ProgressWatchdog(
            timeout_s=STUCK_TIMEOUT,
            min_progress_m=STUCK_MIN_PROGRESS,
            clock=self._now,
        )
        started = time.monotonic()

        while not self._result_event.wait(timeout=0.1):
            if not rclpy.ok():
                return None
            if time.monotonic() - started > GOAL_RESULT_TIMEOUT:
                self.get_logger().error("Goal result timeout; canceling")
                self._cancel_goal()
                return None

            with self._feedback_lock:
                fb = self._last_feedback
            if fb is None:
                continue

            dist = float(fb.distance_remaining)
            if watchdog.update(dist):
                self.get_logger().warning(
                    "No progress for %.0fs; treating goal as stuck", STUCK_TIMEOUT
                )
                self.sm.transition(State.STUCK)
                self._pub_status(f"stuck:{self._active_key}")
                self._speak("أنا عالق، أحاول المناورة")
                self._cancel_goal()
                return None

        return self._goal_status

    def _cancel_goal(self) -> None:
        handle = self._goal_handle
        if handle is None:
            return
        try:
            handle.cancel_goal_async()
        except Exception as e:
            self.get_logger().error("Cancel request failed: %s", e)
        self._result_event.wait(timeout=5.0)

    def _return_home(self) -> None:
        self._pub_status("returning:home")
        self.sm.force(State.RETURNING)
        self._speak("تم توصيل جميع الطلبات، أعود الآن إلى المطبخ")
        self._go_home()

    def _go_home(self) -> None:
        home_key = self._explicit_terminal or "home"
        self._explicit_terminal = None
        home = self._locations.get(home_key) or self._locations.get("kitchen")
        if home is None:
            self.sm.force(State.DONE)
            self._pub_status("done:home")
            return
        status = self._navigate(self._make_pose(home))
        if status == GoalStatus.STATUS_SUCCEEDED:
            self.sm.transition(State.DONE)
            self._pub_status("done:home")
            self._speak("تم توصيل جميع الطلبات بنجاح، شكراً لكم")
        else:
            self.get_logger().error("Failed to return home (status %s)", status)
            self._pub_status("failed:home")
            self.sm.force(State.IDLE)

    def _tts_req_cb(self, msg) -> None:
        self._speak(msg.data)

    def _vel_cb(self, msg) -> None:
        if "left" in msg.data:
            self._pub_expr("look-left")
        elif "right" in msg.data:
            self._pub_expr("look-right")

    def _speak(self, text: str) -> None:
        msg = String()
        msg.data = text
        self._tts_pub.publish(msg)

    def _pub_expr(self, expr: str) -> None:
        msg = String()
        msg.data = expr
        self._expr_pub.publish(msg)

    def _pub_status(self, status: str) -> None:
        msg = String()
        msg.data = status
        self._status_pub.publish(msg)

    def _on_state(self, old: State, new: State) -> None:
        self.get_logger().info("State: %s → %s", old.name, new.name)


def main(args=None) -> None:
    rclpy.init(args=args)
    node = TableNavigator()
    executor = SingleThreadedExecutor()
    executor.add_node(node)
    try:
        executor.spin()
    except KeyboardInterrupt:
        pass
    finally:
        executor.shutdown()
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()
