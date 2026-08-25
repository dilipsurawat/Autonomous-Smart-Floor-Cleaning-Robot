/* ESP32 motor firmware: motor driver, sensors, brush, and HTTP control. */

#include <WiFi.h>
#include <WebServer.h>
#include <esp_task_wdt.h>

// Wi-Fi credentials.
#define WIFI_SSID     "YOUR_WIFI_NAME"
#define WIFI_PASSWORD "YOUR_WIFI_PASSWORD"

// ── Safety timers ──────────────────────────────────────────
#define WDT_TIMEOUT_SEC   10      // reboot if frozen this long
#define HEARTBEAT_MS      3000    // stop if no command this long

// ── Motor speeds ───────────────────────────────────────────
#define SPEED_NORMAL  200
#define SPEED_TURN    160
#define SPEED_SLOW    120

// ── L298N Motor Driver Pins ────────────────────────────────
// Left motors (IN1, IN2 = direction  ENA = speed PWM)
#define M_L_IN1   27
#define M_L_IN2   26
#define M_L_ENA   14   // PWM

// Right motors (IN3, IN4 = direction  ENB = speed PWM)
#define M_R_IN3   25
#define M_R_IN4   33
#define M_R_ENB   32   // PWM

// ── Brush motor ────────────────────────────────────────────
// Connect brush motor to a relay or second L298N channel
#define BRUSH_PIN   4

// ── IR Sensors (LOW = detected, HIGH = clear) ──────────────
#define IR_FRONT_LEFT   18
#define IR_FRONT_RIGHT  19
#define IR_EDGE_LEFT    21
#define IR_EDGE_RIGHT   22

// ── Status LED ─────────────────────────────────────────────
#define STATUS_LED  2   // Built-in LED on most ESP32 boards

// ── PWM channels ───────────────────────────────────────────
#define PWM_CH_LEFT   0
#define PWM_CH_RIGHT  1
#define PWM_FREQ      1000
#define PWM_RES       8     // 8-bit = 0-255

// ── Globals ────────────────────────────────────────────────
WebServer server(80);

enum RobotState {
  IDLE, FORWARD, BACKWARD, TURN_LEFT, TURN_RIGHT,
  OBSTACLE_STOP, EDGE_STOP, ERROR_STATE
};

RobotState      currentState   = IDLE;
bool            brushOn        = false;
unsigned long   lastCommandMs  = 0;
unsigned long   lastSensorMs   = 0;
int             currentSpeed   = SPEED_NORMAL;
String          lastError      = "";

// ── Motor functions ────────────────────────────────────────

void motorsInit() {
  pinMode(M_L_IN1, OUTPUT);
  pinMode(M_L_IN2, OUTPUT);
  pinMode(M_R_IN3, OUTPUT);
  pinMode(M_R_IN4, OUTPUT);

  ledcSetup(PWM_CH_LEFT,  PWM_FREQ, PWM_RES);
  ledcSetup(PWM_CH_RIGHT, PWM_FREQ, PWM_RES);
  ledcAttachPin(M_L_ENA, PWM_CH_LEFT);
  ledcAttachPin(M_R_ENB, PWM_CH_RIGHT);

  motorsStop();
  Serial.println("[MOTOR] Ready");
}

void setLeft(int dir, int spd) {
  digitalWrite(M_L_IN1, dir ==  1 ? HIGH : LOW);
  digitalWrite(M_L_IN2, dir == -1 ? HIGH : LOW);
  ledcWrite(PWM_CH_LEFT, constrain(spd, 0, 255));
}

void setRight(int dir, int spd) {
  digitalWrite(M_R_IN3, dir ==  1 ? HIGH : LOW);
  digitalWrite(M_R_IN4, dir == -1 ? HIGH : LOW);
  ledcWrite(PWM_CH_RIGHT, constrain(spd, 0, 255));
}

void motorsStop() {
  setLeft(0, 0);
  setRight(0, 0);
  currentState = IDLE;
}

void moveForward(int spd = -1) {
  if (spd < 0) spd = currentSpeed;
  setLeft(1, spd);
  setRight(1, spd);
  currentState = FORWARD;
}

void moveBackward(int spd = -1) {
  if (spd < 0) spd = currentSpeed;
  setLeft(-1, spd);
  setRight(-1, spd);
  currentState = BACKWARD;
}

void turnLeft(int spd = -1) {
  if (spd < 0) spd = SPEED_TURN;
  setLeft(-1, spd);
  setRight(1, spd);
  currentState = TURN_LEFT;
}

void turnRight(int spd = -1) {
  if (spd < 0) spd = SPEED_TURN;
  setLeft(1, spd);
  setRight(-1, spd);
  currentState = TURN_RIGHT;
}

// ── Brush ──────────────────────────────────────────────────

void brushInit() {
  pinMode(BRUSH_PIN, OUTPUT);
  digitalWrite(BRUSH_PIN, LOW);
  Serial.println("[BRUSH] Ready");
}

void startBrush() {
  digitalWrite(BRUSH_PIN, HIGH);
  brushOn = true;
}

void stopBrush() {
  digitalWrite(BRUSH_PIN, LOW);
  brushOn = false;
}

// ── IR Sensors ─────────────────────────────────────────────

void sensorsInit() {
  pinMode(IR_FRONT_LEFT,  INPUT_PULLUP);
  pinMode(IR_FRONT_RIGHT, INPUT_PULLUP);
  pinMode(IR_EDGE_LEFT,   INPUT_PULLUP);
  pinMode(IR_EDGE_RIGHT,  INPUT_PULLUP);
  Serial.println("[SENSOR] IR sensors ready");
}

bool irFrontLeft()  { return digitalRead(IR_FRONT_LEFT)  == LOW; }
bool irFrontRight() { return digitalRead(IR_FRONT_RIGHT) == LOW; }
bool irEdgeLeft()   { return digitalRead(IR_EDGE_LEFT)   == LOW; }
bool irEdgeRight()  { return digitalRead(IR_EDGE_RIGHT)  == LOW; }

// Poll IR sensors every 50ms — act immediately on detection
void handleSensors() {
  if (millis() - lastSensorMs < 50) return;
  lastSensorMs = millis();

  // EDGE — highest priority — back up immediately
  if ((irEdgeLeft() || irEdgeRight()) &&
      (currentState == FORWARD || currentState == TURN_LEFT || currentState == TURN_RIGHT)) {
    motorsStop();
    moveBackward(SPEED_SLOW);
    delay(400);
    motorsStop();
    currentState = EDGE_STOP;
    Serial.println("[SENSOR] Edge! Backed up.");
    return;
  }

  // OBSTACLE — stop if moving forward
  if ((irFrontLeft() || irFrontRight()) && currentState == FORWARD) {
    motorsStop();
    currentState = OBSTACLE_STOP;
    Serial.println("[SENSOR] Obstacle! Stopped.");
  }
}

// ── Heartbeat safety ───────────────────────────────────────

void checkHeartbeat() {
  if (currentState == IDLE) return;
  if (millis() - lastCommandMs > HEARTBEAT_MS) {
    motorsStop();
    stopBrush();
    Serial.println("[HEARTBEAT] Timeout — emergency stop");
  }
}

// ── State to string (for JSON) ─────────────────────────────

String stateStr() {
  switch (currentState) {
    case IDLE:          return "idle";
    case FORWARD:       return "forward";
    case BACKWARD:      return "backward";
    case TURN_LEFT:     return "turning_left";
    case TURN_RIGHT:    return "turning_right";
    case OBSTACLE_STOP: return "obstacle_stop";
    case EDGE_STOP:     return "edge_stop";
    case ERROR_STATE:   return "error";
    default:            return "unknown";
  }
}

// ── HTTP handlers ──────────────────────────────────────────

void sendOK(String msg) {
  server.sendHeader("Access-Control-Allow-Origin", "*");
  server.send(200, "text/plain", "OK " + msg);
  lastCommandMs = millis();
}

void handleStatus() {
  String json = "{";
  json += "\"state\":\"" + stateStr() + "\",";
  json += "\"brush\":"         + String(brushOn ? "true" : "false") + ",";
  json += "\"ir_front_left\":"  + String(irFrontLeft()  ? "true" : "false") + ",";
  json += "\"ir_front_right\":" + String(irFrontRight() ? "true" : "false") + ",";
  json += "\"ir_edge_left\":"   + String(irEdgeLeft()   ? "true" : "false") + ",";
  json += "\"ir_edge_right\":"  + String(irEdgeRight()  ? "true" : "false") + ",";
  json += "\"speed\":"          + String(currentSpeed) + ",";
  json += "\"uptime_ms\":"      + String(millis()) + ",";
  json += "\"free_heap\":"      + String(ESP.getFreeHeap()) + ",";
  json += "\"last_error\":\"" + lastError + "\"";
  json += "}";
  server.sendHeader("Access-Control-Allow-Origin", "*");
  server.send(200, "application/json", json);
  lastCommandMs = millis();
}

void handleForward()  { moveForward();  sendOK("forward");  }
void handleBackward() { moveBackward(); sendOK("backward"); }
void handleLeft()     { turnLeft();     sendOK("left");     }
void handleRight()    { turnRight();    sendOK("right");    }
void handleStop()     { motorsStop();   sendOK("stop");     }
void handleBrushOn()  { startBrush();   sendOK("brush_on"); }
void handleBrushOff() { stopBrush();    sendOK("brush_off");}

void handleSpeed() {
  if (server.hasArg("value")) {
    int spd = constrain(server.arg("value").toInt(), 0, 255);
    currentSpeed = spd;
    // Apply to currently running motors
    if (currentState == FORWARD)  moveForward(spd);
    if (currentState == BACKWARD) moveBackward(spd);
    sendOK("speed=" + String(spd));
  } else {
    server.send(400, "text/plain", "Missing ?value=0-255");
  }
}

void handleNotFound() {
  server.send(404, "text/plain",
    "ESP32 Motor Controller\n"
    "GET /status\n"
    "GET /forward\n"
    "GET /backward\n"
    "GET /left\n"
    "GET /right\n"
    "GET /stop\n"
    "GET /brush_on\n"
    "GET /brush_off\n"
    "GET /speed?value=0-255\n"
  );
}

// ── WiFi ───────────────────────────────────────────────────

void connectWiFi() {
  Serial.printf("[WIFI] Connecting to %s\n", WIFI_SSID);
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

  int attempts = 0;
  while (WiFi.status() != WL_CONNECTED && attempts < 30) {
    delay(500);
    Serial.print(".");
    attempts++;
    esp_task_wdt_reset();
  }

  if (WiFi.status() == WL_CONNECTED) {
    Serial.println("\n[WIFI] Connected!");
    Serial.println("========================================");
    Serial.print("  ESP32 Motor IP: ");
    Serial.println(WiFi.localIP());
    Serial.println("========================================");
    Serial.println("  Copy this IP into brain/config.py");
    Serial.println("  as MOTOR_IP = \"x.x.x.x\"");
    Serial.println("========================================");
    digitalWrite(STATUS_LED, HIGH);
  } else {
    Serial.println("\n[WIFI] Failed — rebooting");
    delay(3000);
    ESP.restart();
  }
}

// ── Setup ──────────────────────────────────────────────────

void setup() {
  Serial.begin(115200);
  Serial.println("\n=== ESP32 MOTOR CONTROLLER BOOTING ===");

  pinMode(STATUS_LED, OUTPUT);
  digitalWrite(STATUS_LED, LOW);

  // Watchdog
  esp_task_wdt_init(WDT_TIMEOUT_SEC, true);
  esp_task_wdt_add(NULL);
  Serial.println("[WDT] Watchdog enabled");

  motorsInit();
  brushInit();
  sensorsInit();

  connectWiFi();

  // Register routes
  server.on("/status",    handleStatus);
  server.on("/forward",   handleForward);
  server.on("/backward",  handleBackward);
  server.on("/left",      handleLeft);
  server.on("/right",     handleRight);
  server.on("/stop",      handleStop);
  server.on("/brush_on",  handleBrushOn);
  server.on("/brush_off", handleBrushOff);
  server.on("/speed",     handleSpeed);
  server.onNotFound(handleNotFound);
  server.begin();

  lastCommandMs = millis();
  Serial.println("=== ESP32 MOTOR CONTROLLER READY ===");
}

// ── Loop ───────────────────────────────────────────────────

void loop() {
  esp_task_wdt_reset();
  server.handleClient();
  handleSensors();
  checkHeartbeat();

  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("[WIFI] Lost — reconnecting");
    digitalWrite(STATUS_LED, LOW);
    connectWiFi();
  }

  delay(10);
}
