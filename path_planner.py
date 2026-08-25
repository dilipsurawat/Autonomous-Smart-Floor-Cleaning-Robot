"""
============================================================
 SMART CLEANING ROBOT — brain/path_planner.py

 Job: finds shortest path from robot position to target dirty cell
 Uses BFS (Breadth First Search) on grid map.
 Tells robot which direction to move step by step.

 Test:
   python path_planner.py
============================================================
"""

from config import GRID_COLS, GRID_ROWS, MS_PER_CELL, MS_PER_90_DEG
from collections import deque


class PathPlanner:
    """
    Path finding on grid map.
    
    Usage:
        from path_planner import PathPlanner
        planner = PathPlanner(mapper)
        
        # Get path to nearest dirty cell
        path = planner.find_path_to_dirty()
        
        # Execute the path (send commands to robot)
        planner.execute_path(path, robot_connection)
    """
    
    def __init__(self, boundary_mapper):
        """
        boundary_mapper: BoundaryMapper object that has grid and robot position
        """
        self.mapper = boundary_mapper
        self.cols = boundary_mapper.cols
        self.rows = boundary_mapper.rows
        
        # Directions: (col_change, row_change, command_name, turn_needed)
        # Robot faces UP (row decreases) by default
        self.directions = [
            (0, -1, "forward", 0),    # UP
            (1, 0,  "right",  90),    # RIGHT
            (0, 1,  "backward", 180), # DOWN
            (-1, 0, "left",   270),   # LEFT
        ]
        self.current_facing = 0  # 0 = UP, 1 = RIGHT, 2 = DOWN, 3 = LEFT
        
        print(f"[PATH] Planner ready — {self.cols}x{self.rows} grid")
    
    def find_path_to_target(self, target_col, target_row):
        """
        BFS to find shortest path from robot to target.
        Returns list of (col, row) cells to follow (excluding start).
        Returns None if no path exists.
        """
        start = self.mapper.get_robot_pos()
        
        if start == (target_col, target_row):
            return []
        
        if self.mapper.is_obstacle(target_col, target_row):
            print(f"[PATH] Target ({target_col},{target_row}) is obstacle")
            return None
        
        # BFS
        queue = deque([(start[0], start[1], [])])
        visited = set()
        visited.add(start)
        
        while queue:
            col, row, path = queue.popleft()
            
            for dc, dr, _, _ in self.directions:
                nc, nr = col + dc, row + dr
                
                if not (0 <= nc < self.cols and 0 <= nr < self.rows):
                    continue
                
                if self.mapper.is_obstacle(nc, nr):
                    continue
                
                if (nc, nr) == (target_col, target_row):
                    return path + [(nc, nr)]
                
                if (nc, nr) not in visited:
                    visited.add((nc, nr))
                    queue.append((nc, nr, path + [(nc, nr)]))
        
        print(f"[PATH] No path found to ({target_col},{target_row})")
        return None
    
    def find_path_to_dirty(self):
        """Find path to nearest dirty cell."""
        target = self.mapper.get_next_dirty()
        if target is None:
            return None
        return self.find_path_to_target(target[0], target[1])
    
    def get_direction_to_move(self, current_col, current_row, next_col, next_row):
        """
        Returns the direction command needed to move from current to next.
        Returns (command_name, turn_degrees_needed)
        """
        # Vector from current to next
        dc = next_col - current_col
        dr = next_row - current_row
        
        # Find target direction index
        target_dir = None
        for i, (tdc, tdr, _, _) in enumerate(self.directions):
            if tdc == dc and tdr == dr:
                target_dir = i
                break
        
        if target_dir is None:
            return ("forward", 0)  # fallback
        
        # Calculate turn needed
        turn = (target_dir - self.current_facing) * 90
        if turn > 180:
            turn = turn - 360
        elif turn < -180:
            turn = turn + 360
        
        if turn == 0:
            return ("forward", 0)
        elif turn == 90:
            return ("right", 90)
        elif turn == -90:
            return ("left", 90)
        else:
            # 180 degree turn — do two 90-degree turns
            return ("backward", 180)
    
    def execute_path(self, path, robot_connection):
        """
        Execute the path by sending commands to robot.
        path: list of (col, row) cells to visit
        robot_connection: RobotConnection object
        """
        if not path:
            return True
        
        current = self.mapper.get_robot_pos()
        total_steps = len(path)
        
        print(f"[PATH] Executing {total_steps} steps")
        
        for step, (next_col, next_row) in enumerate(path):
            cmd, turn_deg = self.get_direction_to_move(current[0], current[1], next_col, next_row)
            
            # Handle turns
            if turn_deg == 90:
                print(f"  Turn {cmd} 90°")
                robot_connection.move_for_ms(cmd, int(MS_PER_90_DEG))
                self.current_facing = (self.current_facing + (1 if cmd == "right" else -1)) % 4
            elif turn_deg == -90:
                print(f"  Turn left 90°")
                robot_connection.move_for_ms("left", int(MS_PER_90_DEG))
                self.current_facing = (self.current_facing - 1) % 4
            elif turn_deg == 180:
                print(f"  Turn around 180°")
                robot_connection.move_for_ms("right", int(MS_PER_90_DEG))
                robot_connection.move_for_ms("right", int(MS_PER_90_DEG))
                self.current_facing = (self.current_facing + 2) % 4
            
            # Move forward one cell
            print(f"  {cmd} one cell")
            robot_connection.move_for_ms("forward", MS_PER_CELL)
            
            # Update current position
            current = (next_col, next_row)
            self.mapper.set_robot_pos(next_col, next_row)
        
        print(f"[PATH] Reached target at {current}")
        return True
    
    def reset_facing(self):
        """Reset robot facing direction to UP."""
        self.current_facing = 0


# ── Standalone test ────────────────────────────────────────

def run_test():
    from boundary_mapper import BoundaryMapper
    import time
    
    print(f"\n{'='*50}")
    print("  path_planner.py — self test")
    print(f"{'='*50}\n")
    
    # Create fake mapper for testing
    mapper = BoundaryMapper(cols=12, rows=9)
    planner = PathPlanner(mapper)
    
    # Mark some dirty cells
    mapper.mark_dirty([(8, 4), (9, 5), (10, 4)])
    mapper.set_robot_pos(2, 4)
    
    print("Initial robot position:", mapper.get_robot_pos())
    print("Dirty cells:", mapper.get_all_dirty())
    
    # Find and display path
    path = planner.find_path_to_dirty()
    print(f"\nFound path: {path}")
    
    # Create mock robot for execution
    class MockRobot:
        def move_for_ms(self, cmd, ms):
            print(f"    → {cmd} for {ms}ms")
    
    mock_robot = MockRobot()
    
    print("\nExecuting path...")
    planner.execute_path(path, mock_robot)
    
    if path:
        print("\n\033[92mPASS — Path planner working!\033[0m")
    else:
        print("\n\033[91mFAIL — No path found\033[0m")
    
    print("\n" + "="*50 + "\n")


if __name__ == "__main__":
    run_test()