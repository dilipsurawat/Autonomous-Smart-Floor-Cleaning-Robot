"""
============================================================
 SMART CLEANING ROBOT — brain/mock_esp32.py

 Job: FAKE ESP32 motor controller for testing WITHOUT hardware.
 Runs on laptop and pretends to be the real ESP32.
 All Python code can be tested against this.

 Usage:
   Terminal 1: python mock_esp32.py
   Terminal 2: python robot_connection.py --ip 127.0.0.1
============================================================
"""

from flask import Flask, request, jsonify
import time
import threading
import argparse

app = Flask(__name__)

# ── Mock state ─────────────────────────────────────────────
mock_state = {
    "state": "idle",
    "brush": False,
    "ir_front_left": False,
    "ir_front_right": False,
    "ir_edge_left": False,
    "ir_edge_right": False,
    "speed": 180,
    "uptime_ms": 0,
    "free_heap": 200000,
    "last_error": ""
}

last_command_ms = time.time() * 1000
heartbeat_timeout = False


def update_state():
    """Background thread to simulate IR sensor changes."""
    import random
    global mock_state
    while True:
        time.sleep(2)
        # Randomly simulate obstacles for testing
        if random.random() < 0.2:
            mock_state["ir_front_left"] = not mock_state["ir_front_left"]
            print(f"[MOCK] IR front_left = {mock_state['ir_front_left']}")


@app.route('/status')
def status():
    # Check heartbeat timeout
    global last_command_ms, heartbeat_timeout
    now = time.time() * 1000
    if now - last_command_ms > 3000 and mock_state["state"] != "idle":
        mock_state["state"] = "idle"
        mock_state["brush"] = False
        heartbeat_timeout = True
        print("[MOCK] Heartbeat timeout — emergency stop")
    else:
        heartbeat_timeout = False
    
    mock_state["uptime_ms"] = int(time.time() * 1000)
    return jsonify(mock_state)


@app.route('/forward')
def forward():
    mock_state["state"] = "forward"
    update_last_command()
    print("[MOCK] → FORWARD")
    return "OK forward"


@app.route('/backward')
def backward():
    mock_state["state"] = "backward"
    update_last_command()
    print("[MOCK] → BACKWARD")
    return "OK backward"


@app.route('/left')
def left():
    mock_state["state"] = "turning_left"
    update_last_command()
    print("[MOCK] → LEFT")
    return "OK left"


@app.route('/right')
def right():
    mock_state["state"] = "turning_right"
    update_last_command()
    print("[MOCK] → RIGHT")
    return "OK right"


@app.route('/stop')
def stop():
    mock_state["state"] = "idle"
    update_last_command()
    print("[MOCK] → STOP")
    return "OK stop"


@app.route('/brush_on')
def brush_on():
    mock_state["brush"] = True
    update_last_command()
    print("[MOCK] → BRUSH ON")
    return "OK brush_on"


@app.route('/brush_off')
def brush_off():
    mock_state["brush"] = False
    update_last_command()
    print("[MOCK] → BRUSH OFF")
    return "OK brush_off"


@app.route('/speed')
def speed():
    val = request.args.get('value', '180')
    mock_state["speed"] = int(val)
    update_last_command()
    print(f"[MOCK] → SPEED {val}")
    return f"OK speed={val}"


def update_last_command():
    global last_command_ms
    last_command_ms = time.time() * 1000


# ── Main ───────────────────────────────────────────────────

def run_mock_server(port=80):
    print(f"\n{'='*50}")
    print("  MOCK ESP32 Motor Controller")
    print(f"  Running on http://127.0.0.1:{port}")
    print(f"{'='*50}")
    print("\n  This is a FAKE robot for testing.")
    print("  All Python code can use this as:")
    print("    robot = RobotConnection('127.0.0.1')\n")
    print("  Available endpoints:")
    print("    GET /status, /forward, /backward, /left, /right")
    print("    GET /stop, /brush_on, /brush_off, /speed?value=0-255")
    print("\n  Press CTRL+C to stop\n")
    print("="*50 + "\n")
    
    # Start background thread for sensor simulation
    thread = threading.Thread(target=update_state, daemon=True)
    thread.start()
    
    app.run(host='0.0.0.0', port=port, debug=False, use_reloader=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=80, help="Port to run on (default 80)")
    args = parser.parse_args()
    run_mock_server(args.port)