import threading
import time
import json
from pathlib import Path
from PyQt5.QtCore import QObject, pyqtSignal

# --- ROS 2 INTERFACE ---
# Topics:
#   - /odom (nav_msgs/Odometry) -> Position feedback
#   - /robot_face/expression (std_msgs/String) -> External face control
# Actions:
#   - /navigate_to_pose (nav2_msgs/NavigateToPose) -> Movement control
# -----------------------

try:
    import rclpy
    from rclpy.node import Node
    from rclpy.action import ActionClient
    from nav2_msgs.action import NavigateToPose
    from nav_msgs.msg import Odometry
    from std_msgs.msg import String
    _HAS_ROS2 = True
except ImportError:
    _HAS_ROS2 = False

class Ros2Bridge(QObject):
    """A simple, portable bridge between ROS 2 and the PyQt5 UI."""
    status_signal = pyqtSignal(str)     # Emits navigation status (e.g., 'arrived:button1')
    odom_signal = pyqtSignal(float, float) # Emits (x, y) coordinates
    expression_signal = pyqtSignal(str) # Emits face expressions from ROS

    def __init__(self, parent=None):
        super().__init__(parent)
        self._node = None
        self._nav_client = None
        self._is_running = False

    def start(self):
        """Start ROS 2 node in a background thread."""
        if not _HAS_ROS2:
            print("WARNING: rclpy not found. Mock mode active.")
        
        self._is_running = True
        threading.Thread(target=self._ros_thread, daemon=True).start()

    def stop(self):
        """Signal the background threads to stop."""
        self._is_running = False

    def _ros_thread(self):
        if not _HAS_ROS2: return
        
        try:
            rclpy.init()
            self._node = Node("r2_waiter_bridge")
            
            # 1. Action Client (Navigation)
            self._nav_client = ActionClient(self._node, NavigateToPose, "/navigate_to_pose")
            
            # 2. Subscriptions (Feedback)
            self._node.create_subscription(Odometry, "/odom", self._on_odom, 10)
            self._node.create_subscription(String, "/robot_face/expression", self._on_expr, 10)
            
            # Spin while running
            while rclpy.ok() and self._is_running:
                rclpy.spin_once(self._node, timeout_sec=0.1)
                
        except Exception as e:
            print(f"ROS Bridge Error: {e}")
        finally:
            if self._node:
                self._node.destroy_node()
            if rclpy.ok():
                rclpy.shutdown()

    def _on_odom(self, msg):
        self.odom_signal.emit(msg.pose.pose.position.x, msg.pose.pose.position.y)

    def _on_expr(self, msg):
        self.expression_signal.emit(msg.data)

    def dispatch_to_tables(self, table_ids: list):
        """Sequential navigation worker."""
        threading.Thread(target=self._run_mission, args=(table_ids,), daemon=True).start()

    def _run_mission(self, table_ids):
        # Load locations from local JSON
        locations = {}
        try:
            with open("locations.json", "r") as f:
                locations = json.load(f).get("locations", {})
        except: pass

        try:
            for tid in table_ids:
                if not self._is_running: break
                
                coords = locations.get(tid, {}).get("coordinates")
                if not coords: continue

                if not _HAS_ROS2:
                    try: self.status_signal.emit(f"navigating:{tid}")
                    except: break
                    time.sleep(2) # Mock transit
                else:
                    self._send_goal(tid, coords)
                
                try: self.status_signal.emit(f"arrived:{tid}")
                except: break
                time.sleep(3) # Wait at table
        finally:
            # ALWAYS emit done to unlock the UI
            try:
                if self._is_running:
                    self.status_signal.emit("done")
            except: pass

    def _send_goal(self, tid, coords):
        """Sends a goal to Nav2 and waits synchronously."""
        if not self._nav_client or not self._is_running: return
        
        # Don't wait forever if server is gone
        if not self._nav_client.wait_for_server(timeout_sec=2.0):
            print(f"DEBUG: Nav server not found for {tid}")
            return

        goal = NavigateToPose.Goal()
        goal.pose.header.frame_id = "map"
        goal.pose.pose.position.x = float(coords[0])
        goal.pose.pose.position.y = float(coords[1])
        goal.pose.pose.orientation.z = float(coords[4])
        goal.pose.pose.orientation.w = float(coords[5])

        try: self.status_signal.emit(f"navigating:{tid}")
        except: return
        
        future = self._nav_client.send_goal_async(goal)
        # Wait with timeout for safety
        start_time = time.time()
        while rclpy.ok() and not future.done() and self._is_running:
            if time.time() - start_time > 10.0: break # Goal send timeout
            time.sleep(0.1)
        
        if self._is_running and future.done() and future.result() and future.result().accepted:
            res_future = future.result().get_result_async()
            while rclpy.ok() and not res_future.done() and self._is_running:
                time.sleep(0.1)
