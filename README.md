# 🤖 Autonomous Smart Floor-Cleaning Robot

**Repository name:** `autonomous-smart-floor-cleaning-robot`

**Description:** Autonomous IoT floor-cleaning robot using ESP32-CAM, OpenCV, ultrasonic sensors, Wi-Fi motor control, and grid-based path planning.

This project is a small prototype floor-cleaning robot. An ESP32-CAM sends live video to a laptop, where Python and OpenCV look for changes on the floor. The laptop keeps a simple grid map, selects a dirty cell, plans a route with BFS, and sends commands to a second ESP32 that controls the motors, sensors, and cleaning brush.

## Highlights

- ESP32-CAM live MJPEG video to a laptop.
- OpenCV dirt detection using clean-floor calibration.
- Grid mapping and BFS path planning.
- Wi-Fi HTTP control for motors, brush, sensors, and heartbeat safety.
- Ultrasonic/IR obstacle and edge sensing.
- Mock ESP32 server and laptop webcam test mode.
- No Raspberry Pi required.

## Hardware

ESP32-CAM, ESP32 motor controller, L298N motor driver, geared DC motors, cleaning brush motor, ultrasonic sensor, IR edge sensors, battery, regulator, and compact chassis.

ESP32 Bluetooth hardware is available, but this version uses Wi-Fi HTTP for communication.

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

The laptop handles vision, mapping, and route planning. The ESP32 boards handle GPIO, motors, sensors, brush control, watchdog timeout, and emergency stop behavior.

## Project Tree

```text
autonomous-smart-floor-cleaning-robot/
├── README.md
├── requirements.txt
├── config.py
├── robot_brain.py
├── robot_connection.py
├── camera_stream.py
├── dirt_detector.py
├── boundary_mapper.py
├── path_planner.py
├── dashboard.py
├── mock_esp32.py
├── firmware/
│   ├── esp32cam/
│   │   └── esp32cam_firmware.ino
│   ├── esp32_motor/
│   │   └── esp32_motor_firmware.ino
└── .gitignore
```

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

## ESP32 Upload

Upload `firmware/esp32cam/esp32cam_firmware.ino` to the AI-Thinker ESP32-CAM and `firmware/esp32_motor/esp32_motor_firmware.ino` to the regular ESP32 using Arduino IDE 2.x or PlatformIO. Use Serial Monitor at `115200` baud, then set both IP addresses in `config.py`.

The motor firmware exposes `/status`, `/forward`, `/backward`, `/left`, `/right`, `/stop`, `/speed`, `/brush_on`, and `/brush_off`.

## Run With Hardware

```powershell
python robot_connection.py --ip 192.168.1.43
python camera_stream.py --source esp32 --ip 192.168.1.42
python robot_brain.py --real --cam_ip 192.168.1.42 --motor_ip 192.168.1.43
```

The vision code uses OpenCV calibration, thresholding, morphology, and contours. YOLO is not used in this version.

## Safety

Test with the wheels off the ground first. The ESP32 firmware provides motor timeout, watchdog, sensor handling, and emergency stop behavior. Timed movement is open-loop and requires calibration for the actual chassis.

## License

No license has been specified for this project.
