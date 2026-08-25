"""
============================================================
 SMART CLEANING ROBOT — brain/robot_brain.py

 Job: MAIN CONTROLLER — brings everything together.
 This is the file you run to make the robot work.

 Flow:
   1. Connect to ESP32-CAM (camera) and ESP32 (motors)
   2. Calibrate dirt detector on clean floor
   3. Main loop:
      - Get camera frame
      - Detect dirty areas
      - Update grid map
      - If dirty found, plan path and clean
      - Otherwise, continue zigzag pattern

 Test without hardware:
   python robot_brain.py --mock

 Test with hardware:
   python robot_brain.py --real --cam_ip 192.168.1.42 --motor_ip 192.168.1.43
============================================================
"""

import cv2
import time
import argparse
import sys
from config import (
    CAM_IP, MOTOR_IP, GRID_COLS, GRID_ROWS,
    SPEED_CLEAN, SPEED_MOVE, CLEAN_PASSES,
    MS_PER_CELL, MS_PER_90_DEG
)


class RobotBrain:
    """
    Main controller that runs the entire robot.
    """
    
    def __init__(self, mock_mode=False, cam_ip=None, motor_ip=None):
        self.mock_mode = mock_mode
        
        # Get IPs from config or arguments
        self.cam_ip = cam_ip if cam_ip else CAM_IP
        self.motor_ip = motor_ip if motor_ip else MOTOR_IP
        
        # Components (will be initialized in setup)
        self.robot = None
        self.camera = None
        self.detector = None
        self.mapper = None
        self.planner = None
        
        self.running = False
        self.calibrated = False
        
        print(f"\n{'='*50}")
        print("  SMART CLEANING ROBOT — Brain")
        print(f"  Mode: {'MOCK (no hardware)' if mock_mode else 'REAL'}")
        print(f"{'='*50}\n")
    
    def setup(self):
        """Initialize all components."""
        
        # ── Robot Connection ────────────────────────────────
        if self.mock_mode:
            # Mock mode: use fake ESP32 on localhost
            from robot_connection import RobotConnection
            self.robot = RobotConnection("127.0.0.1", port=80)
            print("[BRAIN] Using MOCK robot (127.0.0.1)")
        else:
            # Real mode: connect to ESP32 motor controller
            from robot_connection import RobotConnection
            self.robot = RobotConnection(self.motor_ip, port=80)
            print(f"[BRAIN] Connecting to real ESP32 at {self.motor_ip}")
        
        if not self.robot.connect():
            print("[BRAIN] ERROR: Cannot connect to robot")
            print("  Check:")
            print(f"    - ESP32 motor controller powered on")
            print(f"    - IP {self.motor_ip} is correct")
            print(f"    - Both on same WiFi network")
            if not self.mock_mode:
                return False
        
        self.robot.start_heartbeat()
        
        # ── Camera Stream ───────────────────────────────────
        from camera_stream import CameraStream
        
        if self.mock_mode:
            # Mock mode: use laptop webcam
            self.camera = CameraStream(source="webcam")
            print("[BRAIN] Using laptop webcam (mock mode)")
        else:
            # Real mode: connect to ESP32-CAM
            self.camera = CameraStream(source="esp32", ip=self.cam_ip)
            print(f"[BRAIN] Connecting to ESP32-CAM at {self.cam_ip}")
        
        if not self.camera.start():
            print("[BRAIN] ERROR: Cannot start camera")
            return False
        
        time.sleep(2)  # Let camera warm up
        
        # ── Dirt Detector ───────────────────────────────────
        from dirt_detector import DirtDetector
        self.detector = DirtDetector()
        
        # ── Boundary Mapper ─────────────────────────────────
        from boundary_mapper import BoundaryMapper
        self.mapper = BoundaryMapper(cols=GRID_COLS, rows=GRID_ROWS)
        
        # ── Path Planner ────────────────────────────────────
        from path_planner import PathPlanner
        self.planner = PathPlanner(self.mapper)
        
        print("[BRAIN] All components ready!")
        return True
    
    def calibrate(self):
        """
        Calibrate dirt detector on clean floor.
        Robot must be placed on a CLEAN floor.
        """
        print("\n" + "="*50)
        print("  CALIBRATION PHASE")
        print("="*50)
        print("\n  Place robot on a CLEAN floor area.")
        print("  Press SPACE to calibrate, ESC to skip\n")
        
        while True:
            frame = self.camera.get_frame()
            if frame is None:
                continue
            
            # Show guidance
            display = frame.copy()
            cv2.putText(display, "CLEAN FLOOR REQUIRED", (50, 50),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 200, 255), 2)
            cv2.putText(display, "Press SPACE to calibrate", (50, 100),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 200, 0), 2)
            cv2.putText(display, "Press ESC to skip", (50, 150),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (100, 100, 100), 1)
            
            cv2.imshow("Calibration — Clean Floor", display)
            
            key = cv2.waitKey(30)
            if key == 32:  # SPACE
                if self.detector.calibrate(frame):
                    self.calibrated = True
                    print("[BRAIN] Calibration successful!")
                    break
            elif key == 27:  # ESC
                print("[BRAIN] Calibration skipped — using auto-calibration")
                break
        
        cv2.destroyWindow("Calibration — Clean Floor")
    
    def clean_cell(self, col, row):
        """
        Clean a single grid cell.
        Robot is already at this cell.
        """
        print(f"[CLEAN] Cleaning cell ({col},{row})")
        
        # Mark as cleaning
        self.mapper.mark_cleaning(col, row)
        
        # Turn on brush
        self.robot.brush_on()
        self.robot.set_speed(SPEED_CLEAN)
        
        # Clean for 2 seconds while doing small movements
        for _ in range(CLEAN_PASSES):
            self.robot.forward()
            time.sleep(0.8)
            self.robot.backward()
            time.sleep(0.8)
        
        # Turn off brush
        self.robot.brush_off()
        self.robot.set_speed(SPEED_MOVE)
        
        # Mark as cleaned
        self.mapper.mark_clean(col, row)
        print(f"[CLEAN] Cell ({col},{row}) cleaned")
    
    def run_once(self):
        """
        Single iteration of the main loop.
        Returns True if should continue, False to stop.
        """
        # Get frame from camera
        frame = self.camera.get_frame()
        if frame is None:
            return True
        
        # Detect dirt
        detection = self.detector.detect(frame)
        
        # Convert dirty zones to grid cells
        dirty_cells = self.detector.get_grid_dirty_cells(
            detection["zones"], GRID_COLS, GRID_ROWS
        )
        
        # Update map with dirty cells
        if dirty_cells:
            self.mapper.mark_dirty(dirty_cells)
            print(f"[MAP] Marked dirty cells: {dirty_cells}")
        
        # Check if any dirty cells remain
        if self.mapper.dirty_count > 0:
            # Find path to nearest dirty cell
            path = self.planner.find_path_to_dirty()
            
            if path:
                # Execute path to reach dirty cell
                self.planner.execute_path(path, self.robot)
                
                # Get current position (should be at dirty cell now)
                col, row = self.mapper.get_robot_pos()
                
                # Clean the cell
                self.clean_cell(col, row)
            else:
                print("[BRAIN] No path to dirty cell — obstacle blocking?")
                # Try simple zigzag as fallback
                self.zigzag_step()
        else:
            # No dirty cells — do coverage cleaning (zigzag)
            self.zigzag_step()
        
        # Check if complete
        if self.mapper.is_complete():
            print("\n[BRAIN] Cleaning COMPLETE! All cells cleaned.")
            return False
        
        return True
    
    def zigzag_step(self):
        """
        Simple coverage pattern when no dirt detected.
        Moves robot in boustrophedon (蛇形) pattern.
        """
        # Get current position
        col, row = self.mapper.get_robot_pos()
        
        # Simple zigzag logic
        if col < self.mapper.cols - 1:
            # Move right one cell
            self.robot.move_for_ms("forward", MS_PER_CELL)
            self.mapper.set_robot_pos(col + 1, row)
            self.mapper.mark_visited(col + 1, row)
        else:
            # At end of row — move down one row
            self.robot.move_for_ms("forward", MS_PER_CELL)
            self.mapper.set_robot_pos(col, row + 1)
            self.mapper.mark_visited(col, row + 1)
            
            # Turn around for next row
            self.robot.move_for_ms("right", int(MS_PER_90_DEG))
            self.robot.move_for_ms("right", int(MS_PER_90_DEG))
            self.planner.reset_facing()
        
        print(f"[ZIGZAG] Moved to ({col},{row})")
    
    def display(self):
        """
        Show live dashboard.
        """
        frame = self.camera.get_frame()
        if frame is None:
            return None
        
        # Detect dirt for display
        detection = self.detector.detect(frame)
        annotated = detection["frame"]
        
        # Add grid overlay
        annotated = self.camera.draw_grid_overlay(annotated, GRID_COLS, GRID_ROWS)
        
        # Show robot status
        status_lines = [
            f"Mode: {'MOCK' if self.mock_mode else 'REAL'}",
            f"State: {'Calibrated' if self.calibrated else 'Not calibrated'}",
            f"Camera FPS: {self.camera.get_fps()}",
            f"Dirty score: {detection['score']}",
            f"Dirty cells: {self.mapper.dirty_count}",
            f"Cleaned: {self.mapper.cleaned_count}/{self.mapper.total_cells}",
        ]
        annotated = self.camera.add_overlay(annotated, status_lines)
        
        return annotated
    
    def run(self):
        """
        Main loop — runs the robot.
        """
        if not self.setup():
            print("[BRAIN] Setup failed!")
            return
        
        self.calibrate()
        
        print("\n" + "="*50)
        print("  ROBOT STARTED — Cleaning in progress")
        print("  Press 'q' to quit, 's' for status")
        print("="*50 + "\n")
        
        self.running = True
        
        # Main loop
        while self.running:
            # Show display
            display_frame = self.display()
            if display_frame is not None:
                cv2.imshow("Smart Cleaning Robot — Dashboard", display_frame)
            
            # Run one cleaning iteration
            should_continue = self.run_once()
            
            if not should_continue:
                print("\n[BRAIN] Mission complete!")
                break
            
            # Handle keyboard input
            key = cv2.waitKey(1) & 0xFF
            if key == ord('q'):
                print("\n[BRAIN] Stopped by user")
                break
            elif key == ord('s'):
                # Print status
                print(f"\n--- Status ---")
                print(f"  Progress: {self.mapper.progress_pct()}%")
                print(f"  Dirty cells: {self.mapper.dirty_count}")
                print(f"  Cleaned: {self.mapper.cleaned_count}")
                print(f"  Camera FPS: {self.camera.get_fps()}")
                print(f"  Robot connected: {self.robot.is_connected()}")
                print("--------------\n")
            elif key == ord('c'):
                # Manual recalibration
                print("\n[BRAIN] Re-calibrating...")
                frame = self.camera.get_frame()
                if frame is not None:
                    self.detector.calibrate(frame)
                    print("[BRAIN] Re-calibrated!")
        
        # Cleanup
        self.robot.stop()
        self.robot.brush_off()
        self.robot.stop_heartbeat()
        self.camera.stop()
        cv2.destroyAllWindows()
        print("\n[BRAIN] Robot stopped safely")


# ── Main entry point ───────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Smart Cleaning Robot Main Controller")
    parser.add_argument("--mock", action="store_true",
                        help="Run in mock mode (no hardware, uses webcam)")
    parser.add_argument("--real", action="store_true",
                        help="Run in real mode (requires ESP32 hardware)")
    parser.add_argument("--cam_ip", type=str, default=None,
                        help="ESP32-CAM IP address")
    parser.add_argument("--motor_ip", type=str, default=None,
                        help="ESP32 motor controller IP address")
    
    args = parser.parse_args()
    
    # Determine mode
    mock_mode = args.mock or (not args.real)
    
    brain = RobotBrain(
        mock_mode=mock_mode,
        cam_ip=args.cam_ip,
        motor_ip=args.motor_ip
    )
    
    try:
        brain.run()
    except KeyboardInterrupt:
        print("\n\n[BRAIN] Interrupted by user")
        brain.robot.stop()
        brain.robot.brush_off()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()