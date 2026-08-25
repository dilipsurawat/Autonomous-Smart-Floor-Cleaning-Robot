"""
============================================================
 SMART CLEANING ROBOT — File 02
 robot_connection.py

 Job: handles ALL communication between laptop and ESP32.
 Every other Python file imports this. Never call HTTP
 directly from any other file — always use this class.

 Test WITHOUT hardware:
   Terminal 1: python mock_esp32.py
   Terminal 2: python robot_connection.py --ip 127.0.0.1

 Test WITH hardware:
   python robot_connection.py --ip 192.168.x.x
============================================================
"""

import requests
import threading
import time
import argparse

DEFAULT_TIMEOUT    = 4      # seconds per HTTP request
HEARTBEAT_INTERVAL = 1.5    # seconds between heartbeat pings
RETRY_ATTEMPTS     = 3      # retries before giving up


class RobotConnection:
    """
    Manages all communication between laptop and ESP32.

    Import in every other file:
        from robot_connection import RobotConnection
        robot = RobotConnection("192.168.1.42")
        robot.connect()
    """

    def __init__(self, ip: str, port: int = 80, timeout: int = DEFAULT_TIMEOUT):
        self.ip       = ip
        self.port     = port
        self.timeout  = timeout
        self.base_url = f"http://{ip}:{port}"

        self._connected            = False
        self._last_status          = {}
        self._heartbeat_running    = False
        self._heartbeat_thread     = None

        print(f"[CONNECTION] Target: {self.base_url}")

    # ── Internal HTTP helper ───────────────────────────────

    def _get(self, path: str, params: dict = None, retries: int = RETRY_ATTEMPTS):
        """GET with retry. Returns Response or None."""
        url = self.base_url + path
        for attempt in range(1, retries + 1):
            try:
                return requests.get(url, params=params, timeout=self.timeout)
            except requests.exceptions.ConnectionError:
                if attempt < retries:
                    time.sleep(0.3)
                else:
                    print(f"[CONNECTION] Cannot reach {url}")
            except requests.exceptions.Timeout:
                if attempt < retries:
                    time.sleep(0.3)
                else:
                    print(f"[CONNECTION] Timeout: {url}")
            except Exception as e:
                print(f"[CONNECTION] Error: {e}")
                return None
        return None

    # ── Connection ─────────────────────────────────────────

    def connect(self) -> bool:
        """
        Test connection. Returns True if robot reachable.
        Always call this first before any other method.
        """
        print(f"[CONNECTION] Connecting...")
        r = self._get("/status", retries=5)
        if r and r.status_code == 200:
            self._connected = True
            data = r.json()
            self._last_status = data
            print(f"[CONNECTION] Connected! state={data.get('state','?')}  heap={data.get('free_heap','?')} bytes")
            return True
        print("[CONNECTION] FAILED — check IP and WiFi")
        return False

    def disconnect(self):
        """Stop everything and close connection safely."""
        self.stop_heartbeat()
        self.stop()
        self.brush_off()
        self._connected = False
        print("[CONNECTION] Disconnected")

    def is_connected(self) -> bool:
        return self._connected

    # ── Status ─────────────────────────────────────────────

    def get_status(self) -> dict:
        """
        Full robot status as dict. Returns {} on failure.
        Keys: state, brush, ir_front_left, ir_front_right,
              ir_edge_left, ir_edge_right, uptime_ms,
              free_heap, last_error
        """
        r = self._get("/status")
        if r and r.status_code == 200:
            try:
                self._last_status = r.json()
                self._connected   = True
                return self._last_status
            except Exception as e:
                print(f"[CONNECTION] Status parse error: {e}")
        self._connected = False
        return {}

    def get_last_status(self) -> dict:
        """Last known status — no network call."""
        return self._last_status

    def get_sensor_readings(self) -> dict:
        """
        Just IR sensor values. All bool.
        {front_left, front_right, edge_left, edge_right}
        """
        s = self.get_status()
        return {
            "front_left":  s.get("ir_front_left",  False),
            "front_right": s.get("ir_front_right", False),
            "edge_left":   s.get("ir_edge_left",   False),
            "edge_right":  s.get("ir_edge_right",  False),
        }

    def is_safe_to_move(self) -> bool:
        """
        True only if no obstacle AND no edge on any sensor.
        Always call before moving forward in path planner.
        """
        s = self.get_sensor_readings()
        if s["front_left"] or s["front_right"]:
            print("[SAFETY] Obstacle detected — not safe")
            return False
        if s["edge_left"] or s["edge_right"]:
            print("[SAFETY] Edge detected — not safe")
            return False
        return True

    # ── Movement ───────────────────────────────────────────

    def forward(self, speed: int = None) -> bool:
        r = self._get("/forward")
        if speed is not None:
            self.set_speed(speed)
        ok = r is not None and r.status_code == 200
        if ok:
            print(f"[MOVE] Forward" + (f" speed={speed}" if speed else ""))
        return ok

    def backward(self, speed: int = None) -> bool:
        r = self._get("/backward")
        if speed is not None:
            self.set_speed(speed)
        ok = r is not None and r.status_code == 200
        if ok:
            print("[MOVE] Backward")
        return ok

    def left(self) -> bool:
        r = self._get("/left")
        ok = r is not None and r.status_code == 200
        if ok:
            print("[MOVE] Left")
        return ok

    def right(self) -> bool:
        r = self._get("/right")
        ok = r is not None and r.status_code == 200
        if ok:
            print("[MOVE] Right")
        return ok

    def stop(self) -> bool:
        r = self._get("/stop")
        ok = r is not None and r.status_code == 200
        if ok:
            print("[MOVE] Stop")
        return ok

    def set_speed(self, speed: int) -> bool:
        """Speed 0-255. Automatically clamped."""
        speed = max(0, min(255, int(speed)))
        r = self._get("/speed", params={"value": speed})
        return r is not None and r.status_code == 200

    # ── Brush ──────────────────────────────────────────────

    def brush_on(self) -> bool:
        r = self._get("/brush_on")
        ok = r is not None and r.status_code == 200
        if ok:
            print("[BRUSH] ON")
        return ok

    def brush_off(self) -> bool:
        r = self._get("/brush_off")
        ok = r is not None and r.status_code == 200
        if ok:
            print("[BRUSH] OFF")
        return ok

    # ── Heartbeat ──────────────────────────────────────────

    def start_heartbeat(self):
        """
        Pings robot every 1.5s in background thread.
        Required because ESP32 firmware stops motors if no
        command received for 3s (safety feature).
        Start this before any long OpenCV processing loop.
        """
        if self._heartbeat_running:
            return
        self._heartbeat_running = True
        self._heartbeat_thread  = threading.Thread(
            target=self._heartbeat_loop, daemon=True, name="Heartbeat"
        )
        self._heartbeat_thread.start()
        print("[HEARTBEAT] Started")

    def stop_heartbeat(self):
        self._heartbeat_running = False
        if self._heartbeat_thread:
            self._heartbeat_thread.join(timeout=3)
        print("[HEARTBEAT] Stopped")

    def _heartbeat_loop(self):
        while self._heartbeat_running:
            r = self._get("/status", retries=1)
            if r is None:
                print("[HEARTBEAT] WARNING: robot not responding!")
                self._connected = False
            else:
                self._connected = True
                try:
                    self._last_status = r.json()
                except Exception:
                    pass
            time.sleep(HEARTBEAT_INTERVAL)

    # ── Timed moves (used by path planner) ────────────────

    def move_for_ms(self, direction: str, ms: int, speed: int = 180):
        """
        Move in direction for exact milliseconds then stop.
        direction: 'forward' | 'backward' | 'left' | 'right'
        Used by path_planner.py for timed grid steps.
        """
        fn_map = {
            "forward":  self.forward,
            "backward": self.backward,
            "left":     self.left,
            "right":    self.right,
        }
        fn = fn_map.get(direction)
        if fn is None:
            print(f"[CONNECTION] Unknown direction: {direction}")
            return
        self.set_speed(speed)
        fn()
        time.sleep(ms / 1000.0)
        self.stop()

    def turn_degrees(self, direction: str, degrees: int, ms_per_90: int = 600):
        """
        Approximate turn by time. Tune ms_per_90 for your robot.
        direction: 'left' | 'right'
        """
        ms = int((degrees / 90.0) * ms_per_90)
        self.move_for_ms(direction, ms)


# ── Standalone test when run directly ─────────────────────

def run_tests(ip: str):
    robot   = RobotConnection(ip)
    passed  = 0
    failed  = 0

    def test(label, fn):
        nonlocal passed, failed
        try:
            result = fn()
            ok = bool(result)
            if ok:
                passed += 1
                print(f"  \033[92mPASS\033[0m  {label}")
            else:
                failed += 1
                print(f"  \033[91mFAIL\033[0m  {label}")
        except Exception as e:
            failed += 1
            print(f"  \033[91mFAIL\033[0m  {label}  →  {e}")
        time.sleep(0.3)

    print(f"\n{'='*50}")
    print(f"  robot_connection.py — self test")
    print(f"  Target: http://{ip}")
    print(f"{'='*50}\n")

    test("connect()",              lambda: robot.connect())
    test("get_status() returns dict", lambda: bool(robot.get_status()))
    test("forward()",              lambda: robot.forward())
    test("backward()",             lambda: robot.backward())
    test("left()",                 lambda: robot.left())
    test("right()",                lambda: robot.right())
    test("stop()",                 lambda: robot.stop())
    test("set_speed(150)",         lambda: robot.set_speed(150))
    test("brush_on()",             lambda: robot.brush_on())
    test("brush_off()",            lambda: robot.brush_off())
    test("get_sensor_readings()",  lambda: isinstance(robot.get_sensor_readings(), dict))
    test("is_safe_to_move()",      lambda: isinstance(robot.is_safe_to_move(), bool))
    test("move_for_ms forward 400ms", lambda: (robot.move_for_ms("forward", 400), True)[1])
    test("heartbeat start+stop",   lambda: (robot.start_heartbeat(), time.sleep(2), robot.stop_heartbeat(), True)[3])
    test("disconnect()",           lambda: (robot.disconnect(), True)[1])

    print(f"\n{'='*50}")
    print(f"  {passed}/{passed+failed} tests passed")
    if failed == 0:
        print("  \033[92mAll passed — File 02 ready!\033[0m")
    else:
        print(f"  \033[91m{failed} failed — check IP/firmware\033[0m")
    print(f"{'='*50}\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Test robot connection")
    parser.add_argument("--ip", default="127.0.0.1",
                        help="Robot IP (default 127.0.0.1 = mock server)")
    args = parser.parse_args()
    run_tests(args.ip)
