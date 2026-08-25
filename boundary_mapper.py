"""
============================================================
 SMART CLEANING ROBOT — brain/boundary_mapper.py

 Job: builds and maintains a 2D grid map of the room.
 Tracks which cells are: unknown / dirty / cleaned / obstacle.
 Draws the live map on screen.
 Gives path_planner.py the next cell to clean.

 Test:
   python boundary_mapper.py
============================================================
"""

import cv2
import numpy as np
import time
import json
import os
from config import GRID_COLS, GRID_ROWS, FRAME_WIDTH, FRAME_HEIGHT


# Cell states
UNKNOWN  = 0   # not visited yet (grey)
DIRTY    = 1   # dirt detected   (red)
CLEANING = 2   # being cleaned right now (yellow)
CLEAN    = 3   # confirmed clean (green)
OBSTACLE = 4   # wall or object  (dark)
ROBOT    = 5   # robot position  (blue) — display only


# Colors for each state (BGR)
CELL_COLORS = {
    UNKNOWN:  (60,  60,  60),
    DIRTY:    (0,   0,   200),
    CLEANING: (0,   200, 220),
    CLEAN:    (0,   160, 0),
    OBSTACLE: (20,  20,  20),
    ROBOT:    (220, 120, 0),
}

CELL_LABELS = {
    UNKNOWN:  "",
    DIRTY:    "D",
    CLEANING: "~",
    CLEAN:    "✓",
    OBSTACLE: "X",
    ROBOT:    "R",
}


class BoundaryMapper:
    """
    Manages the 2D cleaning grid map.

    Usage:
        from boundary_mapper import BoundaryMapper
        mapper = BoundaryMapper()

        # Update dirty cells from dirt detector
        mapper.mark_dirty(dirty_cells)   # list of (col, row)

        # Update robot position
        mapper.set_robot_pos(col, row)

        # Mark a cell cleaned
        mapper.mark_clean(col, row)

        # Get visual map image
        map_img = mapper.draw_map()

        # Get next dirty cell to clean
        next_cell = mapper.get_next_dirty()
    """

    def __init__(self, cols: int = GRID_COLS, rows: int = GRID_ROWS):
        self.cols = cols
        self.rows = rows

        # Grid: 2D array of cell states
        self.grid = np.full((rows, cols), UNKNOWN, dtype=np.uint8)

        # Robot position on grid
        self.robot_col = cols // 2
        self.robot_row = rows // 2

        # Stats
        self.total_cells   = cols * rows
        self.cleaned_count = 0
        self.dirty_count   = 0

        # Map display size
        self.map_w = 480
        self.map_h = 360
        self.cell_w = self.map_w // cols
        self.cell_h = self.map_h // rows

        print(f"[MAP] Grid: {cols}x{rows}  ({cols*rows} cells)")

    # ── Grid updates ───────────────────────────────────────

    def mark_dirty(self, cells: list):
        """
        Mark cells as dirty. cells = list of (col, row).
        Called by robot_brain.py with output of dirt_detector.
        """
        for (col, row) in cells:
            if self._valid(col, row):
                if self.grid[row][col] == UNKNOWN:
                    self.grid[row][col] = DIRTY
                    self.dirty_count += 1

    def mark_clean(self, col: int, row: int):
        """Mark one cell as cleaned."""
        if self._valid(col, row):
            was_dirty = self.grid[row][col] == DIRTY or \
                        self.grid[row][col] == CLEANING
            self.grid[row][col] = CLEAN
            if was_dirty and self.dirty_count > 0:
                self.dirty_count -= 1
            self.cleaned_count += 1

    def mark_cleaning(self, col: int, row: int):
        """Mark cell as currently being cleaned (robot is here)."""
        if self._valid(col, row):
            self.grid[row][col] = CLEANING

    def mark_obstacle(self, col: int, row: int):
        """Mark a cell as blocked by obstacle."""
        if self._valid(col, row):
            self.grid[row][col] = OBSTACLE

    def mark_visited(self, col: int, row: int):
        """Mark an unknown cell as clean (robot passed through, no dirt)."""
        if self._valid(col, row):
            if self.grid[row][col] == UNKNOWN:
                self.grid[row][col] = CLEAN
                self.cleaned_count += 1

    def set_robot_pos(self, col: int, row: int):
        """Update robot's current position on grid."""
        if self._valid(col, row):
            self.robot_col = col
            self.robot_row = row

    def get_robot_pos(self) -> tuple:
        return (self.robot_col, self.robot_row)

    # ── Query ──────────────────────────────────────────────

    def get_next_dirty(self) -> tuple:
        """
        Returns (col, row) of nearest dirty cell to robot.
        Returns None if no dirty cells remain.
        Used by path_planner.py.
        """
        dirty_cells = [
            (c, r)
            for r in range(self.rows)
            for c in range(self.cols)
            if self.grid[r][c] == DIRTY
        ]
        if not dirty_cells:
            return None

        # Return closest dirty cell (Manhattan distance)
        return min(dirty_cells,
                   key=lambda p: abs(p[0] - self.robot_col) + abs(p[1] - self.robot_row))

    def get_all_dirty(self) -> list:
        """All dirty cells as list of (col, row)."""
        return [
            (c, r)
            for r in range(self.rows)
            for c in range(self.cols)
            if self.grid[r][c] == DIRTY
        ]

    def get_unvisited(self) -> list:
        """All unvisited (UNKNOWN) cells."""
        return [
            (c, r)
            for r in range(self.rows)
            for c in range(self.cols)
            if self.grid[r][c] == UNKNOWN
        ]

    def is_complete(self) -> bool:
        """True when no dirty or unknown cells remain."""
        for r in range(self.rows):
            for c in range(self.cols):
                if self.grid[r][c] in (DIRTY, UNKNOWN):
                    return False
        return True

    def progress_pct(self) -> int:
        """Cleaning progress 0-100%."""
        non_obstacle = sum(
            1 for r in range(self.rows)
            for c in range(self.cols)
            if self.grid[r][c] != OBSTACLE
        )
        if non_obstacle == 0:
            return 100
        return min(100, int((self.cleaned_count / non_obstacle) * 100))

    def cell_state(self, col: int, row: int) -> int:
        if self._valid(col, row):
            return int(self.grid[row][col])
        return OBSTACLE

    def is_obstacle(self, col: int, row: int) -> bool:
        return not self._valid(col, row) or self.grid[row][col] == OBSTACLE

    # ── Drawing ────────────────────────────────────────────

    def draw_map(self, show_robot: bool = True) -> np.ndarray:
        """
        Render the grid as a colour image.
        Returns BGR image of size (map_h, map_w).
        Used by dashboard.py.
        """
        img = np.zeros((self.map_h, self.map_w, 3), dtype=np.uint8)

        for r in range(self.rows):
            for c in range(self.cols):
                state = int(self.grid[r][c])
                color = CELL_COLORS.get(state, (60, 60, 60))
                x1 = c * self.cell_w
                y1 = r * self.cell_h
                x2 = x1 + self.cell_w - 1
                y2 = y1 + self.cell_h - 1
                cv2.rectangle(img, (x1, y1), (x2, y2), color, -1)
                # Grid lines
                cv2.rectangle(img, (x1, y1), (x2, y2), (30, 30, 30), 1)

        # Draw robot position
        if show_robot:
            rx = self.robot_col * self.cell_w + self.cell_w // 2
            ry = self.robot_row * self.cell_h + self.cell_h // 2
            r  = min(self.cell_w, self.cell_h) // 2 - 2
            cv2.circle(img, (rx, ry), r, (220, 120, 0), -1)
            cv2.circle(img, (rx, ry), r, (255, 200, 100), 1)

        # Stats bar
        progress = self.progress_pct()
        bar_text = (f"Clean:{self.cleaned_count}  "
                    f"Dirty:{self.dirty_count}  "
                    f"Progress:{progress}%")
        cv2.putText(img, bar_text, (4, self.map_h - 6),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.38,
                    (200, 200, 200), 1, cv2.LINE_AA)

        # Progress bar
        bar_w = int((progress / 100) * self.map_w)
        cv2.rectangle(img, (0, 0), (bar_w, 4), (0, 180, 0), -1)

        return img

    def draw_on_frame(self, frame: np.ndarray,
                      alpha: float = 0.35) -> np.ndarray:
        """
        Overlay the grid map onto the camera frame.
        alpha: transparency of overlay (0=invisible, 1=solid).
        """
        overlay = frame.copy()
        h, w    = frame.shape[:2]
        cell_fw = w // self.cols
        cell_fh = h // self.rows

        for r in range(self.rows):
            for c in range(self.cols):
                state = int(self.grid[r][c])
                if state == UNKNOWN:
                    continue
                color = CELL_COLORS.get(state, (60, 60, 60))
                x1 = c * cell_fw
                y1 = r * cell_fh
                cv2.rectangle(overlay,
                               (x1, y1),
                               (x1 + cell_fw, y1 + cell_fh),
                               color, -1)

        return cv2.addWeighted(overlay, alpha, frame, 1 - alpha, 0)

    # ── Save / Load ────────────────────────────────────────

    def save(self, path: str = "map_save.json"):
        """Save map state to JSON file."""
        data = {
            "cols":    self.cols,
            "rows":    self.rows,
            "grid":    self.grid.tolist(),
            "robot":   [self.robot_col, self.robot_row],
            "cleaned": self.cleaned_count,
            "dirty":   self.dirty_count,
        }
        with open(path, "w") as f:
            json.dump(data, f)
        print(f"[MAP] Saved to {path}")

    def load(self, path: str = "map_save.json") -> bool:
        """Load map state from JSON file."""
        if not os.path.exists(path):
            return False
        with open(path) as f:
            data = json.load(f)
        self.grid          = np.array(data["grid"], dtype=np.uint8)
        self.robot_col     = data["robot"][0]
        self.robot_row     = data["robot"][1]
        self.cleaned_count = data["cleaned"]
        self.dirty_count   = data["dirty"]
        print(f"[MAP] Loaded from {path}")
        return True

    def reset(self):
        """Clear map back to all unknown."""
        self.grid          = np.full((self.rows, self.cols), UNKNOWN, dtype=np.uint8)
        self.cleaned_count = 0
        self.dirty_count   = 0
        print("[MAP] Reset")

    # ── Internal ───────────────────────────────────────────

    def _valid(self, col: int, row: int) -> bool:
        return 0 <= col < self.cols and 0 <= row < self.rows


# ── Standalone test ────────────────────────────────────────

def run_test():
    print(f"\n{'='*50}")
    print("  boundary_mapper.py — self test")
    print(f"{'='*50}")
    print("  Watch the map update automatically")
    print("  ESC to quit\n")

    mapper = BoundaryMapper()

    # Simulate robot moving and finding dirt
    robot_col, robot_row = mapper.get_robot_pos()

    step = 0
    start = time.time()

    while True:
        elapsed = time.time() - start

        # Simulate robot discovering dirty areas
        if elapsed > 1 and step == 0:
            mapper.mark_dirty([(2, 3), (3, 3), (4, 3), (2, 4), (7, 6), (8, 6)])
            print("  Dirty areas detected!")
            step = 1

        # Simulate robot moving
        if elapsed > 2:
            robot_col = min(robot_col + 1, mapper.cols - 1)
            mapper.set_robot_pos(robot_col, robot_row)

        # Simulate cleaning
        if elapsed > 3 and step == 1:
            mapper.mark_cleaning(2, 3)
            step = 2

        if elapsed > 4 and step == 2:
            mapper.mark_clean(2, 3)
            mapper.mark_clean(3, 3)
            mapper.mark_visited(5, 3)
            step = 3

        if elapsed > 5 and step == 3:
            mapper.mark_obstacle(6, 2)
            step = 4

        # Draw and show
        map_img = mapper.draw_map()

        # Show next dirty target
        next_d = mapper.get_next_dirty()
        if next_d:
            nc, nr = next_d
            px = nc * mapper.cell_w + mapper.cell_w // 2
            py = nr * mapper.cell_h + mapper.cell_h // 2
            cv2.circle(map_img, (px, py), 8, (255, 255, 0), 2)
            cv2.putText(map_img, "NEXT", (px + 8, py),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.4,
                        (255, 255, 0), 1)

        cv2.imshow("Boundary Map Test — ESC quit", map_img)

        key = cv2.waitKey(50)
        if key == 27:
            break
        if elapsed > 8:
            break

    cv2.destroyAllWindows()

    # Verify
    ok = mapper.cleaned_count > 0 and mapper.progress_pct() > 0
    print(f"\n  cleaned={mapper.cleaned_count}  dirty={mapper.dirty_count}  progress={mapper.progress_pct()}%")
    if ok:
        print("\033[92mPASS — File 05 ready!\033[0m\n")
    else:
        print("\033[91mFAIL — check output\033[0m\n")


if __name__ == "__main__":
    run_test()
