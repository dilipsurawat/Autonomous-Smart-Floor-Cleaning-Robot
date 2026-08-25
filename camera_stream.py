"""
============================================================
 SMART CLEANING ROBOT — File 03
 camera_stream.py

 Job: connects to ESP32-CAM stream and delivers OpenCV
 frames to every other file that needs them.
 Works with ESP32-CAM stream OR laptop webcam OR video file.

 Test WITHOUT hardware (laptop webcam):
   python camera_stream.py --source webcam

 Test WITHOUT hardware (image file):
   python camera_stream.py --source image --path floor.jpg

 Test WITH hardware:
   python camera_stream.py --source esp32 --ip 192.168.x.x
============================================================
"""

import cv2
import numpy as np
import threading
import time
import argparse
import urllib.request


class CameraStream:
    """
    Unified camera source for the robot project.
    All other files use this instead of opening cv2 directly.

    Usage:
        from camera_stream import CameraStream

        # With ESP32-CAM hardware
        cam = CameraStream(source="esp32", ip="192.168.1.42")

        # Without hardware — uses laptop webcam
        cam = CameraStream(source="webcam")

        cam.start()
        while True:
            frame = cam.get_frame()
            if frame is not None:
                cv2.imshow("Robot View", frame)
            if cv2.waitKey(1) == 27:  # ESC to quit
                break
        cam.stop()
    """

    SOURCES = ["esp32", "webcam", "image", "video"]

    def __init__(self,
                 source: str = "webcam",
                 ip: str     = "192.168.1.42",
                 esp32_port: int = 81,
                 path: str   = None,
                 width: int  = 640,
                 height: int = 480):
        """
        source   : 'esp32' | 'webcam' | 'image' | 'video'
        ip       : ESP32-CAM IP address (only for esp32 source)
        esp32_port: stream port (default 81 for AI-Thinker)
        path     : file path (only for image/video source)
        width    : resize all frames to this width
        height   : resize all frames to this height
        """
        if source not in self.SOURCES:
            raise ValueError(f"source must be one of {self.SOURCES}")

        self.source     = source
        self.ip         = ip
        self.port       = esp32_port
        self.path       = path
        self.width      = width
        self.height     = height

        self._cap           = None
        self._current_frame = None
        self._frame_lock    = threading.Lock()
        self._running       = False
        self._thread        = None
        self._frame_count   = 0
        self._fps           = 0.0
        self._last_fps_time = time.time()
        self._fps_counter   = 0

        # For ESP32 MJPEG byte stream
        self._stream_bytes  = bytes()

        print(f"[CAMERA] Source: {source}" + (f" @ {ip}:{esp32_port}" if source == "esp32" else ""))

    # ── Start / Stop ───────────────────────────────────────

    def start(self) -> bool:
        """
        Open camera source and start background capture thread.
        Returns True if successfully started.
        """
        ok = self._open_source()
        if not ok:
            return False
        self._running = True
        self._thread  = threading.Thread(
            target=self._capture_loop, daemon=True, name="CameraCapture"
        )
        self._thread.start()
        # Wait up to 3s for first frame
        for _ in range(30):
            if self._current_frame is not None:
                print(f"[CAMERA] Started — {self.width}x{self.height}")
                return True
            time.sleep(0.1)
        print("[CAMERA] WARNING: started but no frame received yet")
        return True

    def stop(self):
        """Stop capture thread and release camera."""
        self._running = False
        if self._thread:
            self._thread.join(timeout=3)
        if self._cap:
            self._cap.release()
            self._cap = None
        print("[CAMERA] Stopped")

    def is_running(self) -> bool:
        return self._running

    # ── Frame access ───────────────────────────────────────

    def get_frame(self) -> np.ndarray:
        """
        Get the latest frame as a numpy array (BGR, uint8).
        Returns None if no frame available yet.
        This is the main method all other files call.
        """
        with self._frame_lock:
            if self._current_frame is None:
                return None
            return self._current_frame.copy()

    def get_frame_count(self) -> int:
        return self._frame_count

    def get_fps(self) -> float:
        return round(self._fps, 1)

    # ── Internal: open source ─────────────────────────────

    def _open_source(self) -> bool:
        if self.source == "webcam":
            self._cap = cv2.VideoCapture(0)
            if not self._cap.isOpened():
                print("[CAMERA] ERROR: webcam not found")
                return False
            self._cap.set(cv2.CAP_PROP_FRAME_WIDTH,  self.width)
            self._cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
            print("[CAMERA] Webcam opened")
            return True

        elif self.source == "image":
            if self.path is None:
                print("[CAMERA] ERROR: path required for image source")
                return False
            img = cv2.imread(self.path)
            if img is None:
                print(f"[CAMERA] ERROR: cannot read image: {self.path}")
                return False
            self._static_image = cv2.resize(img, (self.width, self.height))
            print(f"[CAMERA] Image loaded: {self.path}")
            return True

        elif self.source == "video":
            if self.path is None:
                print("[CAMERA] ERROR: path required for video source")
                return False
            self._cap = cv2.VideoCapture(self.path)
            if not self._cap.isOpened():
                print(f"[CAMERA] ERROR: cannot open video: {self.path}")
                return False
            print(f"[CAMERA] Video opened: {self.path}")
            return True

        elif self.source == "esp32":
            # ESP32-CAM MJPEG stream
            stream_url = f"http://{self.ip}:{self.port}/stream"
            print(f"[CAMERA] Connecting to ESP32-CAM stream: {stream_url}")
            try:
                self._stream = urllib.request.urlopen(stream_url, timeout=5)
                print("[CAMERA] ESP32-CAM stream connected")
                return True
            except Exception as e:
                print(f"[CAMERA] ERROR: Cannot connect to ESP32-CAM: {e}")
                return False

        return False

    # ── Internal: capture loop ────────────────────────────

    def _capture_loop(self):
        while self._running:
            frame = self._read_frame()
            if frame is not None:
                frame = cv2.resize(frame, (self.width, self.height))
                with self._frame_lock:
                    self._current_frame = frame
                self._frame_count += 1
                self._update_fps()
            else:
                time.sleep(0.01)

    def _read_frame(self):
        """Read one frame from the active source."""
        if self.source == "webcam" or self.source == "video":
            if self._cap is None:
                return None
            ret, frame = self._cap.read()
            if not ret:
                if self.source == "video":
                    # Loop video from beginning
                    self._cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                    ret, frame = self._cap.read()
                    if not ret:
                        return None
                else:
                    return None
            return frame

        elif self.source == "image":
            # Return same image every frame (simulates static scene)
            time.sleep(0.033)   # ~30fps
            return self._static_image.copy()

        elif self.source == "esp32":
            return self._read_mjpeg_frame()

        return None

    def _read_mjpeg_frame(self):
        """
        Parse one JPEG frame from ESP32-CAM MJPEG byte stream.
        MJPEG format: boundary header + JPEG bytes per frame.
        """
        try:
            while True:
                self._stream_bytes += self._stream.read(4096)
                # JPEG starts with FF D8 and ends with FF D9
                start = self._stream_bytes.find(b'\xff\xd8')
                end   = self._stream_bytes.find(b'\xff\xd9')
                if start != -1 and end != -1 and end > start:
                    jpg_data = self._stream_bytes[start:end + 2]
                    self._stream_bytes = self._stream_bytes[end + 2:]
                    frame = cv2.imdecode(
                        np.frombuffer(jpg_data, dtype=np.uint8),
                        cv2.IMREAD_COLOR
                    )
                    return frame
        except Exception as e:
            print(f"[CAMERA] Stream read error: {e}")
            # Try to reconnect
            self._reconnect_esp32()
            return None

    def _reconnect_esp32(self):
        """Reconnect to ESP32-CAM if stream drops."""
        print("[CAMERA] Reconnecting to ESP32-CAM...")
        for attempt in range(5):
            time.sleep(2)
            try:
                stream_url = f"http://{self.ip}:{self.port}/stream"
                self._stream = urllib.request.urlopen(stream_url, timeout=5)
                self._stream_bytes = bytes()
                print("[CAMERA] Reconnected!")
                return
            except Exception:
                print(f"[CAMERA] Reconnect attempt {attempt+1}/5 failed")
        print("[CAMERA] Could not reconnect — stopping")
        self._running = False

    def _update_fps(self):
        self._fps_counter += 1
        now = time.time()
        elapsed = now - self._last_fps_time
        if elapsed >= 2.0:
            self._fps = self._fps_counter / elapsed
            self._fps_counter   = 0
            self._last_fps_time = now

    # ── Utilities used by other files ─────────────────────

    def add_overlay(self, frame: np.ndarray,
                    text_lines: list,
                    fps: bool = True) -> np.ndarray:
        """
        Add text overlay to a frame.
        text_lines: list of strings to show top-left
        Used by dashboard.py for status display.
        """
        out = frame.copy()
        y = 24
        for line in text_lines:
            cv2.putText(out, line, (10, y),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.55,
                        (0, 255, 0), 1, cv2.LINE_AA)
            y += 22
        if fps:
            cv2.putText(out, f"FPS: {self.get_fps()}", (10, y),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.45,
                        (100, 255, 100), 1, cv2.LINE_AA)
        return out

    @staticmethod
    def draw_grid_overlay(frame: np.ndarray,
                          grid_cols: int = 10,
                          grid_rows: int = 8,
                          color=(0, 80, 0)) -> np.ndarray:
        """
        Draw a faint grid on frame. Used by boundary_mapper.py
        to visualise cleaning zones over camera feed.
        """
        out   = frame.copy()
        h, w  = out.shape[:2]
        cw    = w // grid_cols
        ch    = h // grid_rows
        for c in range(grid_cols + 1):
            cv2.line(out, (c * cw, 0), (c * cw, h), color, 1)
        for r in range(grid_rows + 1):
            cv2.line(out, (0, r * ch), (w, r * ch), color, 1)
        return out


# ── Standalone test when run directly ─────────────────────

def run_test(source: str, ip: str, path: str):
    print(f"\n{'='*50}")
    print(f"  camera_stream.py — self test")
    print(f"  Source: {source}")
    print(f"{'='*50}\n")

    cam = CameraStream(source=source, ip=ip, path=path)
    ok  = cam.start()

    if not ok:
        print("FAIL: Could not start camera")
        return

    print("Camera running — press ESC to quit\n")
    print("You should see:")
    print("  - Live video window")
    print("  - FPS counter top-left")
    print("  - Green grid overlay")
    print("  - Frame count in terminal\n")

    start = time.time()
    while True:
        frame = cam.get_frame()
        if frame is None:
            continue

        # Add grid overlay
        frame = CameraStream.draw_grid_overlay(frame)

        # Add status text
        frame = cam.add_overlay(frame, [
            f"Source: {source}",
            f"Frames: {cam.get_frame_count()}",
            f"Size: {frame.shape[1]}x{frame.shape[0]}",
        ])

        cv2.imshow("Camera Test — ESC to quit", frame)

        # Print stats every 3 seconds
        if time.time() - start > 3:
            print(f"  Frames captured: {cam.get_frame_count()}  FPS: {cam.get_fps()}")
            start = time.time()

        key = cv2.waitKey(1)
        if key == 27:   # ESC
            break

    cam.stop()
    cv2.destroyAllWindows()

    total = cam.get_frame_count()
    if total > 10:
        print(f"\n\033[92mPASS\033[0m  Captured {total} frames at {cam.get_fps()} FPS")
        print("\033[92mFile 03 ready!\033[0m\n")
    else:
        print(f"\n\033[91mFAIL\033[0m  Only {total} frames — check camera source\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Test camera stream")
    parser.add_argument("--source", default="webcam",
                        choices=["esp32", "webcam", "image", "video"],
                        help="Camera source (default: webcam)")
    parser.add_argument("--ip",   default="192.168.1.42", help="ESP32-CAM IP")
    parser.add_argument("--path", default=None,           help="Image or video file path")
    args = parser.parse_args()

    run_test(args.source, args.ip, args.path)
