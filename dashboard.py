"""
============================================================
 SMART CLEANING ROBOT — brain/dashboard.py

 Job: Live dashboard showing camera feed, grid map, and robot status
 All in one OpenCV window.

 Layout:
   - Left side: Camera feed with dirt detection overlay
   - Right side: Grid map showing dirty/clean/obstacle cells
   - Bottom: Status bar with progress and robot state

 Test without hardware:
   python dashboard.py --mock

 Test with hardware:
   python dashboard.py --real --cam_ip 192.168.1.42 --motor_ip 192.168.1.43
============================================================
"""

import cv2
import numpy as np
import time
import argparse
from config import FRAME_WIDTH, FRAME_HEIGHT, GRID_COLS, GRID_ROWS


class Dashboard:
    """
    Live dashboard for the cleaning robot.
    Shows camera + grid map + status in one window.
    """
    
    def __init__(self, mock_mode=False, cam_ip=None, motor_ip=None):
        self.mock_mode = mock_mode
        self.cam_ip = cam_ip
        self.motor_ip = motor_ip
        
        # Dashboard dimensions
        self.map_width = 400
        self.map_height = 400
        self.status_height = 80
        self.total_width = FRAME_WIDTH + self.map_width
        self.total_height = max(FRAME_HEIGHT, self.map_height) + self.status_height
        
        # Components (initialized later)
        self.robot = None
        self.camera = None
        self.detector = None
        self.mapper = None
        self.planner = None
        
        self.running = False
        self.calibrated = False
        self.last_status = {}
        
        # Colors
        self.colors = {
            "dirt": (0, 0, 255),      # Red
            "clean": (0, 255, 0),     # Green
            "robot": (255, 100, 0),   # Orange
            "text": (255, 255, 255),  # White
            "bg": (40, 40, 40),       # Dark grey
        }
        
        print("[DASH] Dashboard initialized")
    
    def setup(self):
        """Initialize all components."""
        
        # ── Robot Connection ────────────────────────────────
        if self.mock_mode:
            from robot_connection import RobotConnection
            self.robot = RobotConnection("127.0.0.1", port=80)
            print("[DASH] Using MOCK robot")
        else:
            from robot_connection import RobotConnection
            ip = self.motor_ip if self.motor_ip else "192.168.1.43"
            self.robot = RobotConnection(ip, port=80)
            print(f"[DASH] Connecting to robot at {ip}")
        
        if not self.robot.connect():
            print("[DASH] WARNING: Cannot connect to robot")
            if not self.mock_mode:
                return False
        
        self.robot.start_heartbeat()
        
        # ── Camera Stream ───────────────────────────────────
        from camera_stream import CameraStream
        
        if self.mock_mode:
            self.camera = CameraStream(source="webcam")
        else:
            cam_ip = self.cam_ip if self.cam_ip else "192.168.1.42"
            self.camera = CameraStream(source="esp32", ip=cam_ip)
        
        if not self.camera.start():
            print("[DASH] WARNING: Cannot start camera")
            return False
        
        time.sleep(1)
        
        # ── Dirt Detector ───────────────────────────────────
        from dirt_detector import DirtDetector
        self.detector = DirtDetector()
        
        # ── Boundary Mapper ─────────────────────────────────
        from boundary_mapper import BoundaryMapper
        self.mapper = BoundaryMapper(cols=GRID_COLS, rows=GRID_ROWS)
        
        # ── Path Planner ────────────────────────────────────
        from path_planner import PathPlanner
        self.planner = PathPlanner(self.mapper)
        
        print("[DASH] All components ready!")
        return True
    
    def calibrate(self):
        """Calibrate dirt detector."""
        print("\n[DASH] Calibration mode")
        print("  Point camera at CLEAN floor and press SPACE")
        print("  Press ESC to skip\n")
        
        frame_count = 0
        while True:
            frame = self.camera.get_frame()
            if frame is None:
                continue
            
            display = frame.copy()
            cv2.putText(display, "CALIBRATION: Point at CLEAN floor", (30, 50),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 200, 255), 2)
            cv2.putText(display, "Press SPACE to calibrate, ESC to skip", (30, 100),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (200, 200, 200), 1)
            
            cv2.imshow("Calibration", display)
            
            key = cv2.waitKey(30)
            if key == 32:  # SPACE
                if self.detector.calibrate(frame):
                    self.calibrated = True
                    print("[DASH] Calibration successful!")
                    break
            elif key == 27:  # ESC
                print("[DASH] Calibration skipped")
                break
            
            frame_count += 1
        
        cv2.destroyWindow("Calibration")
    
    def get_robot_status(self):
        """Get current robot status from ESP32."""
        if self.robot:
            self.last_status = self.robot.get_status()
        return self.last_status
    
    def draw_camera_panel(self, frame):
        """Draw camera feed with overlays."""
        if frame is None:
            # Create blank frame
            frame = np.zeros((FRAME_HEIGHT, FRAME_WIDTH, 3), dtype=np.uint8)
            cv2.putText(frame, "No Camera Feed", (FRAME_WIDTH//2 - 100, FRAME_HEIGHT//2),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.7, (100, 100, 100), 2)
            return frame
        
        # Detect dirt
        detection = self.detector.detect(frame)
        annotated = detection["frame"]
        
        # Get dirty cells for map update
        dirty_cells = self.detector.get_grid_dirty_cells(
            detection["zones"], GRID_COLS, GRID_ROWS
        )
        if dirty_cells:
            self.mapper.mark_dirty(dirty_cells)
        
        # Add grid overlay
        annotated = self.camera.draw_grid_overlay(annotated, GRID_COLS, GRID_ROWS)
        
        return annotated
    
    def draw_map_panel(self):
        """Draw grid map."""
        map_img = self.mapper.draw_map(show_robot=True)
        
        # Resize to fixed size
        map_img = cv2.resize(map_img, (self.map_width, self.map_height))
        
        # Add title
        cv2.putText(map_img, "CLEANING MAP", (10, 25),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1)
        
        # Draw next target if any
        next_target = self.mapper.get_next_dirty()
        if next_target:
            col, row = next_target
            cell_w = self.map_width // self.mapper.cols
            cell_h = self.map_height // self.mapper.rows
            cx = col * cell_w + cell_w // 2
            cy = row * cell_h + cell_h // 2
            cv2.circle(map_img, (cx, cy), 12, (0, 255, 255), 2)
            cv2.putText(map_img, "NEXT", (cx - 20, cy - 10),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 255, 255), 1)
        
        return map_img
    
    def draw_status_panel(self):
        """Draw status bar at the bottom."""
        status_img = np.zeros((self.status_height, self.total_width, 3), dtype=np.uint8)
        status_img[:] = self.colors["bg"]
        
        # Get robot status
        robot_status = self.get_robot_status()
        
        # Progress
        progress = self.mapper.progress_pct()
        cleaned = self.mapper.cleaned_count
        dirty = self.mapper.dirty_count
        total = self.mapper.total_cells
        
        # Status lines
        lines = [
            f"Progress: {progress}%  |  Cleaned: {cleaned}  |  Dirty: {dirty}  |  Total: {total}",
            f"Robot State: {robot_status.get('state', 'unknown')}  |  Brush: {'ON' if robot_status.get('brush') else 'OFF'}",
            f"Camera FPS: {self.camera.get_fps() if self.camera else 0}  |  Dirt Score: --",
        ]
        
        for i, line in enumerate(lines):
            y = 25 + i * 25
            cv2.putText(status_img, line, (10, y),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (200, 200, 200), 1)
        
        # Progress bar
        bar_width = int((progress / 100) * (self.total_width - 20))
        cv2.rectangle(status_img, (10, self.status_height - 15),
                      (10 + bar_width, self.status_height - 5),
                      (0, 180, 0), -1)
        cv2.rectangle(status_img, (10, self.status_height - 15),
                      (self.total_width - 10, self.status_height - 5),
                      (80, 80, 80), 1)
        
        return status_img
    
    def render(self):
        """Render complete dashboard."""
        # Get camera frame
        frame = self.camera.get_frame() if self.camera else None
        
        # Draw panels
        camera_panel = self.draw_camera_panel(frame)
        map_panel = self.draw_map_panel()
        status_panel = self.draw_status_panel()
        
        # Combine camera and map side by side
        if camera_panel.shape[0] != map_panel.shape[0]:
            # Resize map to match camera height
            map_panel = cv2.resize(map_panel, (self.map_width, camera_panel.shape[0]))
        
        top_row = np.hstack([camera_panel, map_panel])
        
        # Add status bar at bottom
        dashboard = np.vstack([top_row, status_panel])
        
        return dashboard
    
    def handle_keyboard(self, key):
        """Handle keyboard input."""
        if key == ord('q') or key == ord('Q') or key == 27:
            self.running = False
            return
        
        elif key == ord('c') or key == ord('C'):
            # Manual recalibration
            print("[DASH] Re-calibrating...")
            frame = self.camera.get_frame() if self.camera else None
            if frame is not None:
                self.detector.calibrate(frame)
                print("[DASH] Re-calibrated!")
        
        elif key == ord('r') or key == ord('R'):
            # Reset map
            print("[DASH] Resetting map...")
            self.mapper.reset()
        
        elif key == ord('b') or key == ord('B'):
            # Toggle brush
            if self.robot:
                status = self.robot.get_status()
                if status.get('brush'):
                    self.robot.brush_off()
                    print("[DASH] Brush OFF")
                else:
                    self.robot.brush_on()
                    print("[DASH] Brush ON")
        
        elif key == ord(' '):
            # Stop all movement
            if self.robot:
                self.robot.stop()
                print("[DASH] Emergency stop")
    
    def run(self):
        """Main dashboard loop."""
        if not self.setup():
            print("[DASH] Setup failed!")
            return
        
        self.calibrate()
        
        print("\n" + "="*50)
        print("  DASHBOARD — Smart Cleaning Robot")
        print("="*50)
        print("  Keyboard Controls:")
        print("    Q / ESC  - Quit")
        print("    C        - Re-calibrate dirt detector")
        print("    R        - Reset map")
        print("    B        - Toggle brush ON/OFF")
        print("    SPACE    - Emergency stop")
        print("="*50 + "\n")
        
        self.running = True
        
        while self.running:
            dashboard = self.render()
            
            cv2.imshow("Smart Cleaning Robot — Dashboard", dashboard)
            
            key = cv2.waitKey(30) & 0xFF
            self.handle_keyboard(key)
        
        # Cleanup
        if self.robot:
            self.robot.stop()
            self.robot.brush_off()
            self.robot.stop_heartbeat()
        if self.camera:
            self.camera.stop()
        
        cv2.destroyAllWindows()
        print("\n[DASH] Dashboard closed")


# ── Main entry point ───────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Smart Cleaning Robot Dashboard")
    parser.add_argument("--mock", action="store_true",
                        help="Run in mock mode (no hardware, uses webcam)")
    parser.add_argument("--real", action="store_true",
                        help="Run in real mode (requires ESP32 hardware)")
    parser.add_argument("--cam_ip", type=str, default=None,
                        help="ESP32-CAM IP address (default: from config.py)")
    parser.add_argument("--motor_ip", type=str, default=None,
                        help="ESP32 motor controller IP address (default: from config.py)")
    
    args = parser.parse_args()
    
    # Determine mode
    mock_mode = args.mock or (not args.real)
    
    dashboard = Dashboard(
        mock_mode=mock_mode,
        cam_ip=args.cam_ip,
        motor_ip=args.motor_ip
    )
    
    try:
        dashboard.run()
    except KeyboardInterrupt:
        print("\n[DASH] Interrupted by user")
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()