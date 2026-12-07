"""Portable ROS 2 Foxy bridge between PyQt5 UI, Nav2, and route optimization."""

from __future__ import annotations

import sys
import threading
import time
from pathlib import Path

from PyQt5.QtCore import QObject, pyqtSignal

try:
    from config import settings
except Exception:  # pragma: no cover - config is always present in the app
    settings = None

_NAV_PKG_DIR = (
    Path(__file__).resolve().parent.parent / "ros2_ws" / "src" / "waiter_robot_navigation"
)
if str(_NAV_PKG_DIR) not in sys.path:
    sys.path.append(str(_NAV_PKG_DIR))

from waiter_robot_navigation.mission_core import GoalOutcome, ProgressWatchdog  # noqa: E402
from waiter_robot_navigation.route_planner import optimize_delivery_route  # noqa: E402
from waiter_robot_navigation.waypoints import Waypoint, load_waypoints  # noqa: E402

try:
    import rclpy
    from action_msgs.msg import GoalStatus
    from nav2_msgs.action import NavigateToPose
    from nav_msgs.msg import Odometry
    from rclpy.action import ActionClient
    from rclpy.node import Node
    from std_msgs.msg import String

    _HAS_ROS2 = True
except ImportError:
    _HAS_ROS2 = False

_DEFAULT_NAV_ACTION = "/navigate_to_pose"
_GOAL_ACCEPT_TIMEOUT = 10.0
_GOAL_RESULT_TIMEOUT = 600.0
_STUCK_TIMEOUT = 30.0
_DWELL_AT_TABLE = 3.0


def _locations_file() -> Path:
    if settings is not None:
        try:
            return settings.paths.locations_file
        except Exception:
            pass
    return Path(__file__).resolve().parent.parent / "locations.json"


class Ros2Bridge(QObject):
    """Bridge between ROS 2 Foxy Nav2 / topics and the PyQt5 desktop interface."""

    status_signal = pyqtSignal(str)
    odom_signal = pyqtSignal(float, float)
    expression_signal = pyqtSignal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._node = None
        self._nav_client = None
        self._is_running = False
        self._ready = threading.Event()
        self._active_table = ""
        self._locations: dict[str, Waypoint] = {}
        self._mission_active = False
        self._last_odom: tuple[float, float] = (0.0, 0.0)
        self._last_dist: float | None = None

    def start(self) -> None:
        """Start ROS 2 node in a background thread."""
        if not _HAS_ROS2:
            print("WARNING: rclpy not found. Mock mode active.")

        self._is_running = True
        threading.Thread(target=self._ros_thread, daemon=True).start()

    def stop(self) -> None:
        """Signal the background threads to stop."""
        self._is_running = False

    def _ros_thread(self) -> None:
        if not _HAS_ROS2:
            return

        try:
            rclpy.init()
            self._node = Node("r2_waiter_bridge")
            nav_action = settings.turtle.nav_action if settings is not None else _DEFAULT_NAV_ACTION

            self._nav_client = ActionClient(self._node, NavigateToPose, nav_action)
            self._node.create_subscription(Odometry, "/odom", self._on_odom, 10)
            self._node.create_subscription(String, "/face_expression", self._on_expr, 10)
            self._node.create_subscription(String, "/robot_face/expression", self._on_expr, 10)
            self._ready.set()

            while rclpy.ok() and self._is_running:
                rclpy.spin_once(self._node, timeout_sec=0.1)

        except Exception as e:
            print(f"ROS Bridge Error: {e}")
        finally:
            self._ready.clear()
            if self._node:
                self._node.destroy_node()
            if _HAS_ROS2 and rclpy.ok():
                rclpy.shutdown()

    def _on_odom(self, msg) -> None:
        x = float(msg.pose.pose.position.x)
        y = float(msg.pose.pose.position.y)
        self._last_odom = (x, y)
        self.odom_signal.emit(x, y)

    def _on_expr(self, msg) -> None:
        self.expression_signal.emit(msg.data)

    def _on_feedback(self, feedback_msg) -> None:
        feedback = getattr(feedback_msg, "feedback", feedback_msg)
        dist = getattr(feedback, "distance_remaining", None)
        if dist is not None:
            self._last_dist = float(dist)
            if self._active_table:
                self._emit(f"navigating:{self._active_table}:dist={self._last_dist:.2f}")

    def _emit(self, status: str) -> None:
        try:
            self.status_signal.emit(status)
        except RuntimeError:
            pass  # Qt object already deleted during shutdown

    def dispatch_to_tables(self, table_ids: list[str]) -> None:
        """Sequential navigation worker with optional shortest-tour optimization."""
        if self._mission_active:
            print("WARNING: mission already active; ignoring new dispatch")
            return
        self._mission_active = True
        self._locations = self._load_locations()

        use_opt = settings.turtle.optimize_route if settings is not None else True
        if use_opt and table_ids and self._locations:
            plan = optimize_delivery_route(
                list(table_ids),
                self._locations,
                start_xy=self._last_odom,
            )
            ordered = list(plan.optimized_order)
        else:
            ordered = list(table_ids)

        threading.Thread(
            target=self._run_mission,
            args=(ordered,),
            daemon=True,
        ).start()

    def _load_locations(self) -> dict[str, Waypoint]:
        path = _locations_file()
        try:
            return load_waypoints(path)
        except Exception as e:
            print(f"WARNING: could not load waypoints from {path}: {e}")
            return {}

    def _run_mission(self, table_ids: list[str]) -> None:
        current = "mission"
        try:
            for tid in table_ids:
                if not self._is_running:
                    return
                current = tid

                wp = self._locations.get(tid)
                if wp is None:
                    print(f"WARNING: invalid waypoint for {tid}; skipping")
                    self._emit(f"failed:{tid}")
                    continue

                if not _HAS_ROS2:
                    self._mock_goal(tid)
                    continue

                try:
                    outcome = self._send_goal(tid, wp)
                except Exception as e:
                    print(f"Navigation error for {tid}: {e}")
                    outcome = GoalOutcome.FAILED

                if outcome == GoalOutcome.STUCK:
                    self._emit(f"stuck:{tid}")
                    self._emit(f"failed:{tid}")
                    break
                if outcome != GoalOutcome.SUCCEEDED:
                    self._emit(f"failed:{tid}")
                    break

                self._emit(f"arrived:{tid}")
                time.sleep(_DWELL_AT_TABLE)
        except Exception as e:
            print(f"Navigation mission aborted: {e}")
            self._emit(f"failed:{current}")
        finally:
            self._active_table = ""
            if self._is_running:
                self._emit("done")
            self._mission_active = False

    def _mock_goal(self, tid: str) -> None:
        self._emit(f"navigating:{tid}")
        time.sleep(2)
        self._emit(f"arrived:{tid}")
        time.sleep(_DWELL_AT_TABLE)

    def _send_goal(self, tid: str, wp: Waypoint) -> GoalOutcome:
        """Send a goal to Nav2 with ProgressWatchdog stall detection."""
        if not self._ready.wait(timeout=_GOAL_ACCEPT_TIMEOUT):
            print("DEBUG: ROS bridge not ready; goal skipped")
            return GoalOutcome.FAILED
        if not self._is_running:
            return GoalOutcome.CANCELED

        if not self._nav_client.wait_for_server(timeout_sec=2.0):
            print(f"DEBUG: Nav server not found for {tid}")
            return GoalOutcome.FAILED

        goal = NavigateToPose.Goal()
        goal.pose.header.frame_id = "map"
        goal.pose.header.stamp = self._node.get_clock().now().to_msg()
        goal.pose.pose.position.x = wp.x
        goal.pose.pose.position.y = wp.y
        goal.pose.pose.orientation.x = wp.ox
        goal.pose.pose.orientation.y = wp.oy
        goal.pose.pose.orientation.z = wp.oz
        goal.pose.pose.orientation.w = wp.ow

        self._active_table = tid
        self._last_dist = None
        self._emit(f"navigating:{tid}")

        send_future = self._nav_client.send_goal_async(
            goal,
            feedback_callback=self._on_feedback,
        )
        if not self._wait_done(send_future, _GOAL_ACCEPT_TIMEOUT):
            print(f"DEBUG: goal response timeout for {tid}")
            return GoalOutcome.FAILED

        goal_handle = send_future.result()
        if goal_handle is None or not goal_handle.accepted:
            print(f"DEBUG: goal rejected for {tid}")
            return GoalOutcome.FAILED

        result_future = goal_handle.get_result_async()
        watchdog = ProgressWatchdog(timeout_s=_STUCK_TIMEOUT, clock=time.monotonic)
        outcome = self._wait_for_result(result_future, goal_handle, watchdog, tid)
        return outcome

    def _wait_for_result(
        self,
        result_future,
        goal_handle,
        watchdog: ProgressWatchdog,
        tid: str,
    ) -> GoalOutcome:
        deadline = time.monotonic() + _GOAL_RESULT_TIMEOUT
        while self._is_running and self._ready.is_set() and rclpy.ok() and not result_future.done():
            if time.monotonic() > deadline:
                self._cancel_goal(goal_handle)
                return GoalOutcome.CANCELED
            if self._last_dist is not None and watchdog.update(self._last_dist):
                print(f"WARNING: Navigation stalled on {tid}; canceling goal")
                self._cancel_goal(goal_handle)
                return GoalOutcome.STUCK
            time.sleep(0.05)

        if not result_future.done():
            return GoalOutcome.FAILED
        status = result_future.result().status
        if status == GoalStatus.STATUS_SUCCEEDED:
            return GoalOutcome.SUCCEEDED
        if status == GoalStatus.STATUS_CANCELED:
            return GoalOutcome.CANCELED
        return GoalOutcome.FAILED

    def _cancel_goal(self, goal_handle) -> None:
        try:
            goal_handle.cancel_goal_async()
        except Exception:
            pass

    def _wait_done(self, future, timeout: float | None) -> bool:
        deadline = None if timeout is None else time.monotonic() + timeout
        while self._is_running and self._ready.is_set() and rclpy.ok() and not future.done():
            if deadline is not None and time.monotonic() > deadline:
                return False
            time.sleep(0.05)
        return future.done()
