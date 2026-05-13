"""
table_navigator.py — autonomous navigator, no OTP, no Arduino
Robot arrives → TTS via /tts_speak topic → moves to next table
"""
from __future__ import annotations
import json, threading
from pathlib import Path
from typing import Optional
import rclpy
from rclpy.node import Node
from nav2_simple_commander.robot_navigator import BasicNavigator, TaskResult
from geometry_msgs.msg import PoseStamped, Point
from std_msgs.msg import String
from nav_msgs.msg import Odometry
from waiter_robot_navigation_interfaces.srv import NavigateToTable
from waiter_robot_navigation.robot_state_machine import RobotStateMachine, State

LOCATIONS_FILE = Path(__file__).parents[4] / "locations.json"
# Seconds to pause at table before moving on (lets TTS finish + customer collect)
TABLE_DWELL_TIME = 8.0

class TableNavigator(Node):
    def __init__(self):
        super().__init__("table_navigator")
        self.sm = RobotStateMachine()
        self.sm.on_expression_change = self._pub_expr
        self.sm.on_state_change      = self._on_state

        self.nav = BasicNavigator()

        self._expr_pub   = self.create_publisher(String, "/face_expression", 10)
        self._status_pub = self.create_publisher(String, "/robot_status",    10)
        self._tts_pub    = self.create_publisher(String, "/tts_speak",       10)

        self.create_subscription(String, "/tts_speak_request", self._tts_req_cb, 10)
        self.create_subscription(String, "/cmd_vel_str",       self._vel_cb,     10)

        self.create_service(NavigateToTable, "/navigate_to_table", self._nav_srv_cb)

        self._queue: list[str] = []
        self._locations = self._load_locations()
        self._nav_thread: Optional[threading.Thread] = None

        self.get_logger().info("TableNavigator ready. Locations: %s",
                               list(self._locations.keys()))

    # ── Locations ────────────────────────────────────────────────────
    def _load_locations(self):
        try:
            return json.loads(LOCATIONS_FILE.read_text()).get("locations", {})
        except Exception as e:
            self.get_logger().warning("Could not load locations.json: %s", e)
            return {}

    def _make_pose(self, coords):
        x, y, ox, oy, oz, ow = coords
        p = PoseStamped()
        p.header.frame_id = "map"
        p.header.stamp = self.get_clock().now().to_msg()
        p.pose.position.x = x
        p.pose.position.y = y
        p.pose.orientation.x = ox
        p.pose.orientation.y = oy
        p.pose.orientation.z = oz
        p.pose.orientation.w = ow
        return p

    def _label(self, key):
        loc = self._locations.get(key, {})
        return loc.get("label", key) if isinstance(loc, dict) else key

    # ── Service ──────────────────────────────────────────────────────
    def _nav_srv_cb(self, req, res):
        self._queue.extend(req.table_ids)
        self.get_logger().info("Queued: %s", self._queue)
        res.success = True
        res.message = f"Queued {len(req.table_ids)} goals"
        if self.sm.state == State.IDLE:
            self._start()
        return res

    # ── Nav thread ───────────────────────────────────────────────────
    def _start(self):
        if self._nav_thread and self._nav_thread.is_alive(): return
        self._nav_thread = threading.Thread(target=self._run, daemon=True)
        self._nav_thread.start()

    def _run(self):
        self.nav.waitUntilNav2Active()
        while self._queue:
            key = self._queue.pop(0)
            loc = self._locations.get(key)
            if not loc:
                self.get_logger().error("Unknown location: %s", key)
                continue

            coords = loc.get("coordinates") if isinstance(loc, dict) else loc
            label  = self._label(key)

            self.get_logger().info("Going to %s (%s)", label, key)
            self.sm.transition(State.DISPATCHED)
            self.nav.goToPose(self._make_pose(coords))
            self.sm.transition(State.NAVIGATING)
            self._pub_status(f"navigating:{key}")

            # Poll
            stuck_count = 0
            while not self.nav.isTaskComplete():
                fb = self.nav.getFeedback()
                if fb:
                    dist = fb.distance_remaining
                    self._pub_status(f"navigating:{key}:dist={dist:.2f}")
                    if self.sm.time_in_state() > 20 and dist > 0.5:
                        stuck_count += 1
                        if stuck_count > 5:
                            self.sm.transition(State.STUCK)
                            self._pub_status(f"stuck:{key}")
                            self._speak(f"أنا عالق، أحاول المناورة")
                            self.nav.cancelTask()
                            self.sm.force(State.FAILED)
                            self._pub_status(f"failed:{key}")
                            break
                rclpy.spin_once(self, timeout_sec=0.1)
            else:
                result = self.nav.getResult()
                if result == TaskResult.SUCCEEDED:
                    self.sm.transition(State.ARRIVED)
                    self._pub_status(f"arrived:{key}")
                    # TTS arrival announcement
                    if key.startswith("button"):
                        self._speak(f"لقد وصلت إلى {label}، تفضلوا بأخذ طلبكم من الرف")
                    # Dwell so customer can collect
                    import time; time.sleep(TABLE_DWELL_TIME)
                    # Move to next goal state
                    if self._queue:
                        self.sm.transition(State.NAVIGATING)
                    else:
                        self.sm.transition(State.RETURNING)
                else:
                    self.get_logger().error("Failed to reach %s", label)
                    self.sm.transition(State.FAILED)
                    self._pub_status(f"failed:{key}")
                    self._speak(f"لم أتمكن من الوصول إلى {label}")
                    self.sm.force(State.IDLE)

        # Return home
        self._pub_status("returning:home")
        self.sm.force(State.RETURNING)
        self._speak("تم توصيل جميع الطلبات، أعود الآن إلى المطبخ")
        self._go_home()

    def _go_home(self):
        home = self._locations.get("home") or self._locations.get("kitchen")
        if not home:
            self.sm.force(State.DONE); self._pub_status("done:home"); return
        coords = home.get("coordinates") if isinstance(home, dict) else home
        self.nav.goToPose(self._make_pose(coords))
        while not self.nav.isTaskComplete():
            rclpy.spin_once(self, timeout_sec=0.1)
        result = self.nav.getResult()
        if result == TaskResult.SUCCEEDED:
            self.sm.transition(State.DONE)
            self._pub_status("done:home")
            self._speak("تم توصيل جميع الطلبات بنجاح، شكراً لكم")
        else:
            self.sm.force(State.IDLE)

    # ── Subscribers ──────────────────────────────────────────────────
    def _tts_req_cb(self, msg):
        self._speak(msg.data)

    def _vel_cb(self, msg):
        # Forward velocity direction as look expression
        # (published by a relay node from /cmd_vel Twist)
        if "left"  in msg.data: self._pub_expr("look-left")
        elif "right" in msg.data: self._pub_expr("look-right")

    # ── Helpers ──────────────────────────────────────────────────────
    def _speak(self, text: str):
        msg = String(); msg.data = text
        self._tts_pub.publish(msg)

    def _pub_expr(self, expr: str):
        msg = String(); msg.data = expr
        self._expr_pub.publish(msg)

    def _pub_status(self, status: str):
        msg = String(); msg.data = status
        self._status_pub.publish(msg)

    def _on_state(self, old, new):
        self.get_logger().info("State: %s → %s", old.name, new.name)

def main(args=None):
    rclpy.init(args=args)
    node = TableNavigator()
    try: rclpy.spin(node)
    except KeyboardInterrupt: pass
    finally: node.destroy_node(); rclpy.shutdown()

if __name__ == "__main__": main()
