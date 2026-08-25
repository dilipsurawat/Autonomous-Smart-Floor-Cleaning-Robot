"""
============================================================
 SMART CLEANING ROBOT — brain/dirt_detector.py

 Job: analyses each camera frame and finds dirty areas.
 Uses OpenCV — no AI model needed, runs fast on laptop.

 How it works:
   1. Capture a clean floor frame as baseline on startup
   2. Each new frame is compared against baseline
   3. Big differences = dirt/dust detected
   4. Returns dirty zone locations for boundary_mapper.py

 Test without hardware:
   python dirt_detector.py --source webcam
   python dirt_detector.py --source image --path floor.jpg
============================================================
"""

import cv2
import numpy as np
import time
import argparse
from config import (
    FRAME_WIDTH, FRAME_HEIGHT,
    DIRT_THRESHOLD, DIRT_MIN_AREA_PX, DIRT_CONFIRM_FRAMES
)


class DirtDetector:
    """
    Detects dirty areas in camera frames.

    Usage:
        from dirt_detector import DirtDetector
        detector = DirtDetector()

        # First, calibrate on clean floor (call once at start)
        detector.calibrate(clean_frame)

        # Then every frame:
        result = detector.detect(frame)
        dirty_zones = result["zones"]   # list of (x, y, w, h) rects
        dirty_mask  = result["mask"]    # binary mask image
        is_dirty    = result["dirty"]   # True/False
    """

    def __init__(self):
        self._baseline     = None        # clean floor reference frame
        self._calibrated   = False
        self._confirm_buf  = []          # frame buffer for confirmation
        self._frame_count  = 0

        # Morphology kernels for noise removal
        self._kernel_open  = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
        self._kernel_close = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))

        print("[DIRT] Detector initialized")

    # ── Calibration ────────────────────────────────────────

    def calibrate(self, frame: np.ndarray) -> bool:
        """
        Set clean floor baseline. Call once at robot start
        when camera points at a known-clean floor area.
        Returns True on success.
        """
        if frame is None:
            print("[DIRT] Calibrate: no frame provided")
            return False
        gray = self._preprocess(frame)
        # Average 5 frames for stable baseline
        self._baseline    = gray.astype(np.float32)
        self._calibrated  = True
        print("[DIRT] Calibrated — clean floor baseline set")
        return True

    def update_baseline(self, frame: np.ndarray, alpha: float = 0.02):
        """
        Slowly update baseline over time to handle lighting changes.
        alpha: how fast baseline adapts (0.01-0.05 recommended).
        Call every frame after detect().
        """
        if not self._calibrated or frame is None:
            return
        gray = self._preprocess(frame).astype(np.float32)
        cv2.accumulateWeighted(gray, self._baseline, alpha)

    def is_calibrated(self) -> bool:
        return self._calibrated

    # ── Detection ──────────────────────────────────────────

    def detect(self, frame: np.ndarray) -> dict:
        """
        Main method. Analyse frame for dirt.

        Returns dict:
          dirty  : bool — is there confirmed dirt?
          zones  : list of (x, y, w, h) bounding boxes
          mask   : binary mask (white = dirt)
          frame  : annotated frame for display
          score  : 0-100 how dirty the frame is
        """
        empty = {
            "dirty": False, "zones": [],
            "mask": None,   "frame": frame,
            "score": 0
        }

        if frame is None:
            return empty

        if not self._calibrated:
            # Auto-calibrate on first frame if not done manually
            self.calibrate(frame)
            return empty

        self._frame_count += 1
        gray  = self._preprocess(frame)
        mask  = self._build_mask(gray)
        zones = self._find_zones(mask)

        # Confirmation: dirt must appear in N consecutive frames
        self._confirm_buf.append(len(zones) > 0)
        if len(self._confirm_buf) > DIRT_CONFIRM_FRAMES:
            self._confirm_buf.pop(0)
        confirmed = all(self._confirm_buf) and len(self._confirm_buf) == DIRT_CONFIRM_FRAMES

        # Dirty score 0-100
        dirty_pixels = cv2.countNonZero(mask)
        total_pixels = mask.shape[0] * mask.shape[1]
        score = min(100, int((dirty_pixels / total_pixels) * 100 * 10))

        annotated = self._annotate(frame, zones, confirmed, score)
        self.update_baseline(frame)

        return {
            "dirty": confirmed and len(zones) > 0,
            "zones": zones,
            "mask":  mask,
            "frame": annotated,
            "score": score
        }

    # ── Internal helpers ───────────────────────────────────

    def _preprocess(self, frame: np.ndarray) -> np.ndarray:
        """Convert to grayscale and blur to reduce noise."""
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        gray = cv2.GaussianBlur(gray, (7, 7), 0)
        return gray

    def _build_mask(self, gray: np.ndarray) -> np.ndarray:
        """
        Build binary mask of dirty areas by comparing
        current frame to clean baseline.
        """
        baseline_uint8 = np.clip(self._baseline, 0, 255).astype(np.uint8)

        # Absolute difference from baseline
        diff = cv2.absdiff(gray, baseline_uint8)

        # Threshold — pixels different by more than DIRT_THRESHOLD
        _, mask = cv2.threshold(diff, DIRT_THRESHOLD, 255, cv2.THRESH_BINARY)

        # Remove small noise (open = erode then dilate)
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN,  self._kernel_open)
        # Fill holes in detected regions (close = dilate then erode)
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, self._kernel_close)

        return mask

    def _find_zones(self, mask: np.ndarray) -> list:
        """
        Find contours in mask and return bounding boxes
        of zones larger than DIRT_MIN_AREA_PX.
        Returns list of (x, y, w, h).
        """
        contours, _ = cv2.findContours(
            mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
        )
        zones = []
        for cnt in contours:
            area = cv2.contourArea(cnt)
            if area >= DIRT_MIN_AREA_PX:
                x, y, w, h = cv2.boundingRect(cnt)
                zones.append((x, y, w, h))
        return zones

    def _annotate(self, frame: np.ndarray, zones: list,
                  confirmed: bool, score: int) -> np.ndarray:
        """Draw detection results on frame for dashboard."""
        out = frame.copy()

        for (x, y, w, h) in zones:
            color = (0, 0, 255) if confirmed else (0, 165, 255)
            cv2.rectangle(out, (x, y), (x + w, y + h), color, 2)
            label = "DIRT" if confirmed else "possible"
            cv2.putText(out, label, (x, y - 6),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 1, cv2.LINE_AA)

        status = f"Dirty: {'YES' if confirmed else 'no'}  Score: {score}"
        color  = (0, 0, 255) if confirmed else (0, 200, 0)
        cv2.putText(out, status, (10, FRAME_HEIGHT - 12),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, color, 1, cv2.LINE_AA)

        return out

    def get_grid_dirty_cells(self, zones: list,
                              grid_cols: int, grid_rows: int) -> list:
        """
        Convert pixel zone bounding boxes into grid cell coordinates.
        Returns list of (col, row) tuples that are dirty.
        Used by boundary_mapper.py.
        """
        cell_w = FRAME_WIDTH  // grid_cols
        cell_h = FRAME_HEIGHT // grid_rows
        dirty_cells = set()

        for (x, y, w, h) in zones:
            # Find all grid cells this zone overlaps
            col_start = x // cell_w
            col_end   = (x + w) // cell_w
            row_start = y // cell_h
            row_end   = (y + h) // cell_h

            for col in range(col_start, min(col_end + 1, grid_cols)):
                for row in range(row_start, min(row_end + 1, grid_rows)):
                    dirty_cells.add((col, row))

        return list(dirty_cells)


# ── Standalone test ────────────────────────────────────────

def run_test(source: str, path: str):
    from camera_stream import CameraStream
    from config import GRID_COLS, GRID_ROWS

    print(f"\n{'='*50}")
    print(f"  dirt_detector.py — self test")
    print(f"{'='*50}")
    print("  Controls:")
    print("  SPACE = capture clean baseline now")
    print("  ESC   = quit\n")

    cam      = CameraStream(source=source, path=path,
                            width=FRAME_WIDTH, height=FRAME_HEIGHT)
    detector = DirtDetector()

    if not cam.start():
        print("FAIL: cannot start camera")
        return

    calibrated = False
    print("Waiting for camera... point at clean floor then press SPACE")

    while True:
        frame = cam.get_frame()
        if frame is None:
            continue

        if not calibrated:
            msg = "Point at CLEAN FLOOR then press SPACE to calibrate"
            cv2.putText(frame, msg, (10, 30),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.55,
                        (0, 200, 255), 1, cv2.LINE_AA)
            cv2.imshow("Dirt Detector Test", frame)
        else:
            result   = detector.detect(frame)
            cells    = detector.get_grid_dirty_cells(
                result["zones"], GRID_COLS, GRID_ROWS
            )
            display  = result["frame"]
            # Show dirty cells
            info = f"Dirty cells: {cells}"
            cv2.putText(display, info, (10, 30),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.45,
                        (255, 200, 0), 1, cv2.LINE_AA)
            cv2.imshow("Dirt Detector Test", display)

            # Show mask in separate window
            if result["mask"] is not None:
                cv2.imshow("Dirt Mask", result["mask"])

        key = cv2.waitKey(1)
        if key == 27:    # ESC
            break
        elif key == 32:  # SPACE — calibrate
            frame = cam.get_frame()
            if detector.calibrate(frame):
                calibrated = True
                print("Calibrated! Now move dirt into view...")

    cam.stop()
    cv2.destroyAllWindows()
    print("\n\033[92mFile 04 ready!\033[0m\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", default="webcam",
                        choices=["esp32", "webcam", "image", "video"])
    parser.add_argument("--ip",   default="192.168.1.42")
    parser.add_argument("--path", default=None)
    args = parser.parse_args()
    run_test(args.source, args.path)
