# ============================================================
#  SMART CLEANING ROBOT — brain/config.py
#
#  ALL settings in one place.
#  Edit this file after uploading firmware to both chips.
#  Every other Python file imports from here.
# ============================================================

# ── Step 1: Paste your IPs here after uploading firmware ───
# Open Arduino Serial Monitor (115200 baud) after upload
# and copy the IP printed there.

CAM_IP   = "192.168.1.42"   # ESP32-CAM IP  (prints on Serial after boot)
MOTOR_IP = "192.168.1.43"   # ESP32 motor IP (prints on Serial after boot)

# ── Camera stream URL (do not change) ─────────────────────
CAM_STREAM_URL = f"http://{CAM_IP}:81/stream"
CAM_STATUS_URL = f"http://{CAM_IP}:81/status"

# ── Frame size ─────────────────────────────────────────────
FRAME_WIDTH  = 640
FRAME_HEIGHT = 480

# ── Grid map settings ─────────────────────────────────────
# Room is divided into a grid of cells.
# Each cell = one brush-width of cleaning area.
GRID_COLS = 12   # number of columns in map
GRID_ROWS = 9    # number of rows in map

# ── Robot movement timing (tune these for your robot) ─────
# How long (ms) to move to cross one grid cell
MS_PER_CELL    = 800    # forward/backward one cell
MS_PER_90_DEG  = 620    # one 90-degree turn

# ── Motor speed ────────────────────────────────────────────
SPEED_CLEAN  = 170   # slower while brushing
SPEED_MOVE   = 200   # normal movement
SPEED_TURN   = 155   # turning

# ── Dirt detection thresholds ─────────────────────────────
# How different a pixel must be from the clean floor baseline
# to be considered dirty. Higher = less sensitive.
DIRT_THRESHOLD     = 35    # pixel difference 0-255
DIRT_MIN_AREA_PX   = 500   # minimum contour area to count as dirt
DIRT_CONFIRM_FRAMES = 3    # frames dirt must appear before acting

# ── Cleaning ───────────────────────────────────────────────
CLEAN_PASSES = 2   # how many times robot sweeps each dirty cell
