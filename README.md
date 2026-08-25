# 🤖 Autonomous Smart Floor-Cleaning Robot

**Repository name:** `autonomous-smart-floor-cleaning-robot`

**Description:** Autonomous IoT floor-cleaning robot using ESP32-CAM vision, OpenCV-based dirt detection, ultrasonic obstacle sensing, Wi-Fi motor control, and grid-based path planning.

An IoT floor-cleaning robot that combines an ESP32 motor controller, ESP32-CAM live video, ultrasonic and edge/obstacle sensing, and a laptop-based Python vision and navigation layer. The laptop processes camera frames with OpenCV, maps detected dirt to a grid, plans routes with BFS, and sends movement and brush commands over Wi-Fi.

## Repository Description

`IoT floor-cleaning robot with ESP32, ESP32-CAM, OpenCV vision, Wi-Fi motor control, grid mapping, and BFS path planning.`

## Project Highlights

- Real-time MJPEG video from an ESP32-CAM.
- Laptop-side OpenCV dirt detection using clean-floor calibration and frame confirmation.
- Grid-based room mapping with dirty, cleaning, clean, unknown, and obstacle states.
- Breadth-first search path planning to the nearest dirty cell.
- Wi-Fi HTTP control for motors, speed, brush, status, and heartbeat safety.
- Ultrasonic/IR sensor status contract for obstacle and edge detection.
- Mock ESP32 Flask server and laptop webcam mode for testing without hardware.
- No Raspberry Pi required.

## Hardware At A Glance

| Component | Role | Compact-build note |
| --- | --- | --- |
| ESP32-CAM | On-board camera and live MJPEG stream | Mount above the brush with a clear downward-facing view |
| ESP32 board | Motor, brush, and sensor controller | Keep it close to the motor driver to reduce wiring |
| Motor driver | Drives the geared DC motors | Select current rating above the motor stall current |
| Geared DC motors and wheels | Differential-drive movement | Match both sides and use encoder motors for better accuracy |
| Brush motor and brush | Floor cleaning action | Use a guarded brush and a separate switched power path |
| Ultrasonic sensor | Forward obstacle distance | Mount at the front with an unobstructed field of view |
| IR edge sensors | Detect stairs or floor edges | Place near the front underside of the chassis |
| Battery and regulator | Separate motor and logic power rails | Add fuse, common ground, and regulated ESP32 supply |
| Compact chassis | Holds electronics, battery, motors, and brush | Keep camera, battery, and brush weight centered |

ESP32 includes Bluetooth hardware, but the current host software communicates over Wi-Fi HTTP. Bluetooth is therefore an available extension point, not an active transport in this release.

## System Architecture

```text
ESP32-CAM  -- MJPEG over Wi-Fi -->  Laptop Python controller
                                      |-- OpenCV dirt detection
ESP32      <-- HTTP commands ------  |-- Grid map and BFS planner
  |                                   |-- OpenCV dashboard
  |-- Motor driver and motors         |-- Safety and heartbeat client
  |-- Brush motor
  |-- Ultrasonic/IR sensors
```

## Hardware Data Flow

```mermaid
flowchart LR
  CAM[ESP32-CAM\nOn-board camera] -->|MJPEG over Wi-Fi| LAP[Laptop\nPython + OpenCV]
  LAP -->|HTTP commands| CTRL[ESP32 motor controller]
  US[Ultrasonic sensor] --> CTRL
  IR[IR edge sensors] --> CTRL
  CTRL --> DRIVER[Motor driver]
  DRIVER --> MOTORS[Drive motors]
  CTRL --> BRUSH[Brush motor]
  POWER[Battery + regulator] --> CTRL
  POWER --> DRIVER
```

The camera sends real-time visual data to the laptop. The laptop performs image processing, grid mapping, and route planning, while the ESP32 remains responsible for real-time GPIO, motor control, sensor reads, watchdog timeout, and emergency stop behavior.

The ESP32 boards must run the separate Arduino/C++ firmware. The Python files in this repository are host-side software and cannot run directly on an ESP32.

## Project Layout

| File | Responsibility |
| --- | --- |
| `robot_brain.py` | Main cleaning controller |
| `robot_connection.py` | HTTP communication and heartbeat |
| `camera_stream.py` | Webcam, video, image, and ESP32-CAM capture |
| `dirt_detector.py` | OpenCV calibration and dirt zones |
| `boundary_mapper.py` | Grid map and cleaning state |
| `path_planner.py` | BFS route planning and timed movement |
| `dashboard.py` | Live camera, map, and status UI |
| `mock_esp32.py` | Local Flask motor-controller test double |
| `config.py` | IP addresses, timing, thresholds, and grid settings |
| `requirements.txt` | Python dependencies |

## Hardware

Typical hardware:

- ESP32-CAM module for live video
- ESP32 development board for motor and sensor control
- Motor driver compatible with the selected motors
- Two or four geared DC motors and wheels
- Brush motor or rotating cleaning brush
- Ultrasonic distance sensor for obstacle detection
- IR edge/cliff sensors, if fitted
- Battery, regulator, chassis, and wiring

Pin assignments, motor-driver type, sensor polarity, and firmware endpoints must match the C++ firmware used on the boards. Keep those values documented in the firmware folder or Arduino project as part of the final hardware release.

## Install and Run

```powershell
cd "C:\Users\dilip\OneDrive\Desktop\Brain"
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m compileall -q .
```

## Laptop-Only Test

```powershell
# Terminal 1
python mock_esp32.py

# Terminal 2
python robot_brain.py --mock
python dashboard.py --mock
```

## ESP32 Firmware Commands

```text
Arduino IDE 2.x or PlatformIO
ESP32 board package by Espressif
Serial Monitor: 115200 baud
Upload motor-controller firmware to ESP32
Upload camera-stream firmware to ESP32-CAM
Check: http://CAM_IP:81/stream
Check: http://MOTOR_IP/status
```

Required motor-controller endpoints:

```text
/status
/forward
/backward
/left
/right
/stop
/speed?value=0-255
/brush_on
/brush_off
```

The `/status` response should include `state`, `brush`, `ir_front_left`, `ir_front_right`, `ir_edge_left`, `ir_edge_right`, `uptime_ms`, `free_heap`, and `last_error`.

## Running With Hardware

```powershell
python robot_connection.py --ip 192.168.1.43
python camera_stream.py --source esp32 --ip 192.168.1.42
python robot_brain.py --real --cam_ip 192.168.1.42 --motor_ip 192.168.1.43
```

Tune `MS_PER_CELL`, `MS_PER_90_DEG`, motor speeds, dirt thresholds, and sensor polarity on the real chassis. Timed movement is open-loop, so battery voltage, floor friction, wheel mismatch, and payload affect accuracy.

## Vision and YOLO Note

The code currently visible in this repository uses OpenCV grayscale calibration, thresholding, morphology, and contour detection. There is no YOLO model file or YOLO inference dependency in the current Python implementation. If a separate YOLO firmware or model project exists, add its model name, weights location, labels, preprocessing, and measured FPS here before claiming it as part of the released build.

## Safety Checklist

- Test with wheels off the ground first.
- Add a hardware watchdog and emergency stop in the ESP32 firmware.
- Stop motors if Wi-Fi commands time out or sensor data is stale.
- Verify ultrasonic and edge sensors independently before autonomous movement.
- Use a fused battery supply and common ground suitable for motors and logic.
- Never rely on laptop software alone for emergency stopping.
- Start with low speed and short movement timings.

## Known Scope

- The Python layer is a laptop controller, not ESP32 firmware.
- Mapping and movement are currently based on timed motion rather than wheel encoders or SLAM.
- OpenCV detection requires a stable calibration view and consistent lighting.
- Actual hardware validation still depends on matching the separate C++ firmware contract.

## License

Add the license you intend to use before publishing the repository.

## Project Name

🤖 **Autonomous Smart Floor-Cleaning Robot**