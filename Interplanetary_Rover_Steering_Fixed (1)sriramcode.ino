/*
 * ESP32-S3 REAL-TIME 3D ROVER, ENVIRONMENT & CHEMICAL SNIFFER DASHBOARD
 * ----------------------------------------------------------------------------
 * Hardware: ESP32-S3, DHT22 (GPIO 7), MQ-135 (GPIO 4 / 3.3V), MPU6050 (SDA: 8, SCL: 9), L298N Motor Driver
 */

#include <WiFi.h>
#include <WebServer.h>
#include <Wire.h>
#include <Adafruit_MPU6050.h>
#include <Adafruit_Sensor.h>
#include <DHT.h>

// ==========================================
// CONFIGURATION & HARDWARE CONSTANTS
// ==========================================
const char* AP_SSID       = "ESP32_Rover_AP";
const char* AP_PASSWORD   = "password123";

#define DHTPIN        7
#define DHTTYPE       DHT22
#define MQ135_PIN     4       
#define I2C_SDA       8
#define I2C_SCL       9
#define SONAR_TRIG    10      // HC-SR04 TRIG
#define SONAR_ECHO    11      // HC-SR04 ECHO (via voltage divider)

// L298N Motor Driver Pins
#define ENA   1
#define IN1   2
#define IN2   3
#define IN3   5
#define IN4   6
#define ENB   42

// PWM Configuration for ESP32 Core 3.x
const int freq = 30000;
const int resolution = 8;
const int motorSpeed = 200; // Speed 0 - 255

// Sensor update intervals (ms)
const unsigned long IMU_INTERVAL_MS = 20;     
const unsigned long SSE_INTERVAL_MS = 50;     
const unsigned long DHT_INTERVAL_MS = 1000;   
const unsigned long MQ_INTERVAL_MS  = 1000;   
const unsigned long SONAR_INTERVAL_MS = 120;

// Sensor Objects
Adafruit_MPU6050 mpu;
DHT dht(DHTPIN, DHTTYPE);
WebServer server(80);

// Client tracking for Server-Sent Events
WiFiClient sseClient;
bool sseClientActive = false;

// System Status Flags
bool mpuInitialized = false;
bool dhtInitialized = false;

// Sensor Data State
float temperatureC = 0.0;
float humidityPct  = 0.0;
float sonarDistanceCm = 0.0;
uint32_t sonarSequence = 0;
bool dhtValid      = false;
bool sonarValid    = false;

// MQ-135 Rover Chemical Sniffer States
int mqRawADC       = 0;
float mqVoltage    = 0.0;
float mqPPM        = 0.0;
float co2PPM       = 0.0;
float nh3Ratio     = 0.0;
float vocRatio     = 0.0;
float smokeRatio   = 0.0;

float ax = 0.0, ay = 0.0, az = 0.0; 
float gx = 0.0, gy = 0.0, gz = 0.0; 
float roll = 0.0, pitch = 0.0, yaw = 0.0; 

// Complementary Filter State & Calibration Data
float gyroBiasX = 0.0, gyroBiasY = 0.0, gyroBiasZ = 0.0;
unsigned long lastFilterMicros = 0;

// Timing Registers
unsigned long lastIMUTime   = 0;
unsigned long lastSSETime   = 0;
unsigned long lastDHTTime   = 0;
unsigned long lastMQTime    = 0;
unsigned long lastSonarTime = 0;

// Static pre-allocated buffer to eliminate memory fragmentation
char sseJsonBuffer[640];

// ==========================================
// DIFFERENTIAL-DRIVE MOTOR CONTROL
// Motor A = left side, Motor B = right side
// ==========================================
// Tuning (pins above are unchanged)
const int turnSpeed = 180;                 // PWM used for zero-radius pivot turns
const float ARC_INNER_RATIO = 0.35f;       // inner wheel speed vs outer wheel while arcing
const int MIN_PWM = 70;                    // lowest PWM that reliably moves the motors
const unsigned long DRIVE_TIMEOUT_MS = 600; // failsafe: stop if dashboard goes silent

unsigned long lastDriveCmdMs = 0;
bool driveActive = false;

// Drive one side. speedValue is signed: +forward, -reverse, 0 = stop.
void driveMotor(int inA, int inB, int pwmPin, int speedValue) {
    if (speedValue == 0) {
        digitalWrite(inA, LOW);
        digitalWrite(inB, LOW);
        ledcWrite(pwmPin, 0);
        return;
    }
    bool fwd = speedValue > 0;
    int mag = constrain(abs(speedValue), MIN_PWM, 255);
    digitalWrite(inA, fwd ? HIGH : LOW);
    digitalWrite(inB, fwd ? LOW : HIGH);
    ledcWrite(pwmPin, mag);
}

// Motor A = left side, Motor B = right side
void setDrive(int leftSpeed, int rightSpeed) {
    driveMotor(IN1, IN2, ENA, leftSpeed);
    driveMotor(IN3, IN4, ENB, rightSpeed);
}

void stopMotors() {
    setDrive(0, 0);
    driveActive = false;
}

// Differential-steering mixer.
// throttle: -1 reverse, 0 none, +1 forward
// steer:    -1 left,    0 none, +1 right
void driveMix(int throttle, int steer) {
    throttle = constrain(throttle, -1, 1);
    steer    = constrain(steer, -1, 1);

    if (throttle == 0 && steer == 0) {
        stopMotors();
        return;
    }

    int left, right;
    if (throttle == 0) {
        // Pivot in place: wheels spin in opposite directions
        left  =  steer * turnSpeed;
        right = -steer * turnSpeed;
    } else {
        // Straight, or arc: slow the inner wheel
        int base  = throttle * motorSpeed;
        int inner = (int)(base * ARC_INNER_RATIO);
        left  = base;
        right = base;
        if (steer > 0)      right = inner;   // turning right -> right wheel is inner
        else if (steer < 0) left  = inner;   // turning left  -> left wheel is inner
    }

    setDrive(left, right);
    driveActive = true;
    lastDriveCmdMs = millis();
}

void moveForward()  { driveMix( 1,  0); }
void moveBackward() { driveMix(-1,  0); }
void turnLeft()     { driveMix( 0, -1); }
void turnRight()    { driveMix( 0,  1); }

// ==========================================
// EMBEDDED OFFLINE DASHBOARD HTML/CSS/JS
// ==========================================
const char INDEX_HTML[] PROGMEM = R"rawliteral(
<!DOCTYPE html>
<!-- saved from url=(0051)file:///C:/Users/SRIRAM/Desktop/dashboardfinal.html -->
<html lang="en"><head><meta http-equiv="Content-Type" content="text/html; charset=UTF-8">
    
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>ROVER TELEMETRY // CHEMICAL SNIFFER</title>
    <style>
        :root {
            --bg-base: #0f172a;
            --panel-bg: rgba(30, 41, 59, 0.85);
            --panel-border: rgba(0, 240, 255, 0.3);
            --accent-cyan: #00f0ff;
            --accent-blue: #3b82f6;
            --accent-green: #10b981;
            --accent-yellow: #f59e0b;
            --text-main: #f8fafc;
            --text-dim: #94a3b8;
            --val-text: #ffffff;
            --status-ok: #10b981;
            --status-err: #ef4444;
        }

        * { box-sizing: border-box; margin: 0; padding: 0; }
        body {
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
            background-color: var(--bg-base);
            color: var(--text-main);
            overflow-x: hidden;
            padding: 16px;
            line-height: 1.4;
        }

        header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            background: var(--panel-bg);
            border: 1px solid var(--panel-border);
            border-radius: 10px;
            padding: 14px 20px;
            margin-bottom: 16px;
            box-shadow: 0 4px 12px rgba(0,0,0,0.3);
        }

        .brand {
            display: flex;
            align-items: center;
            gap: 12px;
        }

        .brand-title {
            font-size: 1.25rem;
            font-weight: 800;
            letter-spacing: 2px;
            color: #fff;
            text-transform: uppercase;
        }

        .brand-subtitle {
            font-size: 0.75rem;
            color: var(--accent-cyan);
            border: 1px solid var(--accent-cyan);
            padding: 2px 8px;
            border-radius: 4px;
            font-weight: 600;
        }

        .status-bar {
            display: flex;
            gap: 20px;
            font-size: 0.85rem;
        }

        .status-item {
            display: flex;
            align-items: center;
            gap: 8px;
        }

        .status-dot {
            width: 8px;
            height: 8px;
            border-radius: 50%;
            background-color: var(--status-err);
            box-shadow: 0 0 8px var(--status-err);
        }

        .status-dot.active {
            background-color: var(--status-ok);
            box-shadow: 0 0 8px var(--status-ok);
        }

        .dashboard-grid {
            display: grid;
            grid-template-columns: 1fr;
            gap: 16px;
        }

        @media (min-width: 1024px) {
            .dashboard-grid {
                grid-template-columns: 1fr 340px;
            }
        }

        .panel {
            background: var(--panel-bg);
            border: 1px solid var(--panel-border);
            border-radius: 10px;
            padding: 16px;
            box-shadow: 0 4px 12px rgba(0,0,0,0.3);
            position: relative;
        }

        .panel-header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-bottom: 12px;
            border-bottom: 1px solid rgba(255, 255, 255, 0.1);
            padding-bottom: 8px;
        }

        .panel-title {
            font-size: 0.85rem;
            font-weight: 700;
            text-transform: uppercase;
            letter-spacing: 1.5px;
            color: var(--accent-cyan);
        }

        .motor-control-grid {
            display: grid;
            grid-template-columns: repeat(3, 70px);
            grid-template-rows: repeat(3, 70px);
            gap: 8px;
            justify-content: center;
            margin-top: 12px;
        }
        .motor-btn {
            background: rgba(0, 240, 255, 0.15);
            border: 1px solid var(--accent-cyan);
            color: var(--accent-cyan);
            border-radius: 8px;
            font-size: 1rem;
            font-weight: bold;
            cursor: pointer;
            transition: all 0.1s ease;
            display: flex;
            align-items: center;
            justify-content: center;
            user-select: none;
            -webkit-user-select: none;
            touch-action: none;
        }
        .motor-btn:active, .motor-btn.pressed {
            background: var(--accent-cyan);
            color: #000;
            box-shadow: 0 0 12px var(--accent-cyan);
        }
        .btn-up { grid-column: 2; grid-row: 1; }
        .btn-left { grid-column: 1; grid-row: 2; }
        .btn-stop { grid-column: 2; grid-row: 2; background: rgba(239, 68, 68, 0.2); border-color: #ef4444; color: #ef4444; }
        .btn-stop:active, .btn-stop.pressed { background: #ef4444; color: #fff; box-shadow: 0 0 12px #ef4444; }
        .btn-right { grid-column: 3; grid-row: 2; }
        .btn-down { grid-column: 2; grid-row: 3; }

        .visualizer-container {
            width: 100%;
            height: 420px;
            position: relative;
            background: radial-gradient(circle at center, #1e293b 0%, #090d16 100%);
            border-radius: 8px;
            overflow: hidden;
            border: 1px solid rgba(255,255,255,0.05);
        }

        #webgl-canvas {
            width: 100%;
            height: 100%;
            display: block;
        }

        .overlay-controls {
            position: absolute;
            bottom: 12px;
            right: 12px;
            z-index: 10;
        }

        .btn {
            background: rgba(0, 240, 255, 0.15);
            border: 1px solid var(--accent-cyan);
            color: var(--accent-cyan);
            padding: 6px 14px;
            border-radius: 4px;
            font-size: 0.75rem;
            font-weight: 700;
            cursor: pointer;
            transition: all 0.2s ease;
        }

        .btn:hover {
            background: var(--accent-cyan);
            color: #000;
            box-shadow: 0 0 12px var(--accent-cyan);
        }

        .widgets-grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
            gap: 16px;
            margin-top: 16px;
        }

        .metric-cards {
            display: grid;
            grid-template-columns: 1fr 1fr;
            gap: 12px;
        }

        .metric-card {
            background: rgba(255, 255, 255, 0.04);
            border: 1px solid rgba(255, 255, 255, 0.08);
            padding: 12px;
            border-radius: 6px;
            display: flex;
            flex-direction: column;
            justify-content: space-between;
        }

        .metric-label {
            font-size: 0.7rem;
            text-transform: uppercase;
            color: var(--text-dim);
            letter-spacing: 1px;
        }

        .metric-value {
            font-size: 1.6rem;
            font-weight: 700;
            color: var(--val-text);
            margin: 4px 0;
            font-variant-numeric: tabular-nums;
        }

        .metric-unit {
            font-size: 0.75rem;
            color: var(--accent-cyan);
            margin-left: 2px;
        }

        .gas-grid {
            display: grid;
            grid-template-columns: repeat(2, 1fr);
            gap: 10px;
            margin-top: 10px;
        }

        .gas-item {
            background: rgba(0,0,0,0.2);
            padding: 8px 10px;
            border-radius: 6px;
            border: 1px solid rgba(255,255,255,0.05);
        }

        .gas-name {
            font-size: 0.7rem;
            color: var(--text-dim);
            text-transform: uppercase;
        }

        .gas-val {
            font-size: 1.1rem;
            font-weight: 700;
            color: var(--accent-cyan);
        }

        .axis-row {
            display: flex;
            align-items: center;
            gap: 8px;
            margin-bottom: 8px;
            font-size: 0.8rem;
        }

        .axis-label {
            width: 20px;
            font-weight: 700;
        }

        .axis-bar-bg {
            flex-grow: 1;
            height: 6px;
            background: rgba(255, 255, 255, 0.1);
            border-radius: 3px;
            overflow: hidden;
            position: relative;
        }

        .axis-bar-fill {
            height: 100%;
            width: 50%;
            background: var(--accent-cyan);
            position: absolute;
            left: 50%;
            transition: width 0.05s linear, left 0.05s linear;
        }

        .axis-value {
            width: 65px;
            text-align: right;
            font-variant-numeric: tabular-nums;
            font-size: 0.75rem;
        }

        .chart-container {
            width: 100%;
            height: 120px;
            margin-top: 8px;
        }

        canvas.history-chart {
            width: 100%;
            height: 100%;
        }

        .sys-table {
            width: 100%;
            border-collapse: collapse;
            font-size: 0.8rem;
        }

        .sys-table td {
            padding: 6px 0;
            border-bottom: 1px solid rgba(255, 255, 255, 0.08);
        }

        .sys-table td:last-child {
            text-align: right;
            color: var(--val-text);
            font-weight: 600;
        }
    </style>
</head>
<body>

    <header>
        <div class="brand">
            <span class="brand-title">ESP32 ROVER LAB</span>
            <span class="brand-subtitle">CHEMICAL SNIFFER</span>
        </div>
        <div class="status-bar">
            <div class="status-item">
                <div id="dot-wifi" class="status-dot active"></div>
                <span>AP MODE: <strong id="val-ssid">ESP32_Rover_AP</strong></span>
            </div>
            <div class="status-item">
                <div id="dot-sse" class="status-dot"></div>
                <span>STREAM LINK</span>
            </div>
        </div>
    </header>

    <div class="dashboard-grid">
        <div>
            <div class="panel">
                <div class="panel-header">
                    <span class="panel-title">Real-Time IoT Rover 3D Orientation</span>
                    <span id="rate-display" style="font-size:0.75rem; color:var(--accent-cyan);">60 FPS</span>
                </div>
                <div class="visualizer-container">
                    <canvas id="webgl-canvas" width="899" height="418"></canvas>
                    <div class="overlay-controls">
                        <button class="btn" onclick="resetCameraView()">RESET CAMERA</button>
                    </div>
                </div>

                <div class="metric-cards" style="grid-template-columns: repeat(3, 1fr); margin-top: 12px;">
                    <div class="metric-card">
                        <span class="metric-label">Roll (X)</span>
                        <div class="metric-value"><span id="val-roll">0.0</span><span class="metric-unit">°</span></div>
                    </div>
                    <div class="metric-card">
                        <span class="metric-label">Pitch (Y)</span>
                        <div class="metric-value"><span id="val-pitch">0.0</span><span class="metric-unit">°</span></div>
                    </div>
                    <div class="metric-card">
                        <span class="metric-label">Yaw (Z)</span>
                        <div class="metric-value"><span id="val-yaw">0.0</span><span class="metric-unit">°</span></div>
                    </div>
                </div>
            </div>

            <div class="widgets-grid">
                <div class="panel">
                    <div class="panel-header">
                        <span class="panel-title">Temperature Telemetry</span>
                        <span style="font-size: 0.75rem; color: var(--accent-cyan);">1 Hz Refresh</span>
                    </div>
                    <div class="metric-value"><span id="val-temp">--.-</span><span class="metric-unit">°C</span></div>
                    <div class="chart-container">
                        <canvas id="chart-temp" class="history-chart"></canvas>
                    </div>
                </div>

                <div class="panel">
                    <div class="panel-header">
                        <span class="panel-title">Relative Humidity</span>
                        <span style="font-size: 0.75rem; color: var(--accent-blue);">DHT22</span>
                    </div>
                    <div class="metric-value"><span id="val-hum">--.-</span><span class="metric-unit">%</span></div>
                    <div class="chart-container">
                        <canvas id="chart-hum" class="history-chart"></canvas>
                    </div>
                </div>
            </div>

            <div class="panel" style="margin-top: 16px;">
                <div class="panel-header">
                    <span class="panel-title">Terrain Surface Profile // HC-SR04</span>
                    <span id="sonar-status" style="font-size:0.75rem;color:var(--text-dim);">WAITING FOR SENSOR</span>
                </div>
                <div class="metric-cards" style="grid-template-columns:1fr 1fr;">
                    <div class="metric-card">
                        <span class="metric-label">Forward Range</span>
                        <div class="metric-value"><span id="val-sonar">---</span><span class="metric-unit">cm</span></div>
                    </div>
                    <div class="metric-card">
                        <span class="metric-label">Profile Samples</span>
                        <div class="metric-value"><span id="val-sonar-count">0</span></div>
                    </div>
                </div>
                <div style="height:190px;margin-top:14px;background:rgba(2,6,23,.65);border:1px solid rgba(0,240,255,.16);border-radius:8px;overflow:hidden;">
                    <canvas id="terrain-profile" style="width:100%;height:100%;display:block;" width="1124" height="235"></canvas>
                </div>
                <div style="display:flex;justify-content:space-between;gap:10px;margin-top:8px;font-size:.72rem;color:var(--text-dim);">
                    <span>OLDER READINGS ←</span><span>LIVE / FORWARD →</span>
                </div>
                <p style="font-size:.72rem;color:var(--text-dim);margin-top:8px;line-height:1.5;">
                    Live range profile from successive ultrasonic readings. Aim the sensor slightly downward at the ground. This is a 1D rolling profile, not a georeferenced 2D map; readings depend on sensor angle, mounting height and rover movement.
                </p>
            </div>

            <div class="panel" style="margin-top: 16px;">
                <div class="panel-header">
                    <span class="panel-title">Rover Atmospheric Sniffer (MQ-135)</span>
                    <span id="lbl-hazard-status" style="font-size: 0.75rem; color: var(--status-ok);">NORMAL / SAFE</span>
                </div>
                <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px;">
                    <div>
                        <span class="metric-label">Ambient Gas Density</span>
                        <div class="metric-value"><span id="val-mq-ppm">---</span><span class="metric-unit">PPM</span></div>
                    </div>
                    <div style="text-align: right;">
                        <span class="metric-label">Sensor Output</span>
                        <div style="font-size: 1.1rem; font-weight: 700; color: var(--accent-cyan);" id="val-mq-volt">0.00 V</div>
                    </div>
                </div>
                <div class="gas-grid">
                    <div class="gas-item">
                        <div class="gas-name">Carbon Oxides (CO / CO2)</div>
                        <div class="gas-val"><span id="val-co2">---</span> PPM</div>
                    </div>
                    <div class="gas-item">
                        <div class="gas-name">Ammonia / Nitrogen (NH3)</div>
                        <div class="gas-val"><span id="val-nh3">--.--</span> %</div>
                    </div>
                    <div class="gas-item">
                        <div class="gas-name">Volatile Organics / Alcohol</div>
                        <div class="gas-val"><span id="val-alc">--.--</span> %</div>
                    </div>
                    <div class="gas-item">
                        <div class="gas-name">Combustion Particulates / Smoke</div>
                        <div class="gas-val"><span id="val-smoke">--.--</span> %</div>
                    </div>
                </div>
            </div>
        </div>

        <div style="display: flex; flex-direction: column; gap: 16px;">
            <div class="panel">
                <div class="panel-header">
                    <span class="panel-title">Motor Controls (Drift Turn)</span>
                </div>
                <div class="motor-control-grid">
                    <button id="btn-forward" class="motor-btn btn-up" onpointerdown="pressDir(event, 'forward')" onpointerup="releaseDir(event)" onpointercancel="releaseDir(event)" onlostpointercapture="releaseDir(event)">▲</button>
                    <button id="btn-left" class="motor-btn btn-left" onpointerdown="pressDir(event, 'left')" onpointerup="releaseDir(event)" onpointercancel="releaseDir(event)" onlostpointercapture="releaseDir(event)">◀</button>
                    <button id="btn-stop" class="motor-btn btn-stop" onclick="emergencyStop()">STOP</button>
                    <button id="btn-right" class="motor-btn btn-right" onpointerdown="pressDir(event, 'right')" onpointerup="releaseDir(event)" onpointercancel="releaseDir(event)" onlostpointercapture="releaseDir(event)">▶</button>
                    <button id="btn-backward" class="motor-btn btn-down" onpointerdown="pressDir(event, 'backward')" onpointerup="releaseDir(event)" onpointercancel="releaseDir(event)" onlostpointercapture="releaseDir(event)">▼</button>
                </div>
            </div>

            <div class="panel">
                <div class="panel-header">
                    <span class="panel-title">Accelerometer (m/s²)</span>
                </div>
                <div class="axis-row">
                    <span class="axis-label" style="color: #ef4444;">X</span>
                    <div class="axis-bar-bg"><div id="bar-ax" class="axis-bar-fill"></div></div>
                    <span id="val-ax" class="axis-value">0.00</span>
                </div>
                <div class="axis-row">
                    <span class="axis-label" style="color: #10b981;">Y</span>
                    <div class="axis-bar-bg"><div id="bar-ay" class="axis-bar-fill"></div></div>
                    <span id="val-ay" class="axis-value">0.00</span>
                </div>
                <div class="axis-row">
                    <span class="axis-label" style="color: #3b82f6;">Z</span>
                    <div class="axis-bar-bg"><div id="bar-az" class="axis-bar-fill"></div></div>
                    <span id="val-az" class="axis-value">0.00</span>
                </div>
            </div>

            <div class="panel">
                <div class="panel-header">
                    <span class="panel-title">Gyroscope (°/s)</span>
                </div>
                <div class="axis-row">
                    <span class="axis-label" style="color: #ef4444;">X</span>
                    <div class="axis-bar-bg"><div id="bar-gx" class="axis-bar-fill"></div></div>
                    <span id="val-gx" class="axis-value">0.00</span>
                </div>
                <div class="axis-row">
                    <span class="axis-label" style="color: #10b981;">Y</span>
                    <div class="axis-bar-bg"><div id="bar-gy" class="axis-bar-fill"></div></div>
                    <span id="val-gy" class="axis-value">0.00</span>
                </div>
                <div class="axis-row">
                    <span class="axis-label" style="color: #3b82f6;">Z</span>
                    <div class="axis-bar-bg"><div id="bar-gz" class="axis-bar-fill"></div></div>
                    <span id="val-gz" class="axis-value">0.00</span>
                </div>
            </div>

            <div class="panel">
                <div class="panel-header">
                    <span class="panel-title">System Diagnostics</span>
                </div>
                <table class="sys-table">
                    <tbody><tr><td>MPU6050 Status</td><td id="sys-mpu">OK</td></tr>
                    <tr><td>DHT22 Status</td><td id="sys-dht">OK</td></tr>
                    <tr><td>MQ-135 Sniffer</td><td style="color: var(--status-ok);">ACTIVE</td></tr>
                    <tr><td>Server IP</td><td id="sys-ip">...</td></tr>
                    <tr><td>System Uptime</td><td id="sys-uptime">00:00:00</td></tr>
                    <tr><td>Last Sensor Refresh</td><td id="sys-dht-time">--:--:--</td></tr>
                </tbody></table>
            </div>
        </div>
    </div>

    <script>
        // ---- Motor control: differential steering ----
        // Held directions are combined into (throttle, steer) and sent to /drive.
        // Up+Left / Up+Right = arc turns, Left or Right alone = pivot in place.
        const pointerDirs = new Map();   // pointerId -> direction (touch / mouse)
        const keyDirs = new Set();       // directions held on the keyboard
        const dirBtnIds = {
            forward: 'btn-forward',
            backward: 'btn-backward',
            left: 'btn-left',
            right: 'btn-right'
        };
        let driveInFlight = false;
        let drivePending = false;

        function isHeld(dir) {
            if (keyDirs.has(dir)) return true;
            for (const d of pointerDirs.values()) if (d === dir) return true;
            return false;
        }

        function computeDrive() {
            let t = 0, s = 0;
            if (isHeld('forward'))  t += 1;
            if (isHeld('backward')) t -= 1;
            if (isHeld('right'))    s += 1;
            if (isHeld('left'))     s -= 1;
            return { t, s };
        }

        function refreshHighlights() {
            for (const dir in dirBtnIds) {
                const el = document.getElementById(dirBtnIds[dir]);
                if (el) el.classList.toggle('pressed', isHeld(dir));
            }
        }

        // Only one request in flight; if state changes meanwhile, the latest
        // state is sent right after (so STOP can never be overtaken).
        function pushDrive() {
            if (driveInFlight) { drivePending = true; return; }
            const { t, s } = computeDrive();
            driveInFlight = true;
            const ctrl = new AbortController();
            const timer = setTimeout(() => ctrl.abort(), 1000);
            fetch('/drive?t=' + t + '&s=' + s, { method: 'GET', cache: 'no-store', signal: ctrl.signal })
                .catch(err => console.log('Motor command failed:', err))
                .finally(() => {
                    clearTimeout(timer);
                    driveInFlight = false;
                    if (drivePending) { drivePending = false; pushDrive(); }
                });
        }

        function updateDrive() {
            refreshHighlights();
            pushDrive();
        }

        // Heartbeat: re-send while a direction is held (firmware stops if it goes quiet)
        setInterval(() => {
            const { t, s } = computeDrive();
            if (t !== 0 || s !== 0) pushDrive();
        }, 200);

        function pressDir(e, dir) {
            e.preventDefault();
            if (e.currentTarget && e.currentTarget.setPointerCapture) {
                try { e.currentTarget.setPointerCapture(e.pointerId); } catch (_) {}
            }
            pointerDirs.set(e.pointerId, dir);
            updateDrive();
        }

        function releaseDir(e) {
            if (e) e.preventDefault();
            if (!pointerDirs.has(e.pointerId)) return;
            pointerDirs.delete(e.pointerId);
            updateDrive();
        }

        function emergencyStop() {
            pointerDirs.clear();
            keyDirs.clear();
            updateDrive();
        }

        // Physical keyboard: arrow keys, Space = stop
        const keyToDir = {
            ArrowUp: 'forward',
            ArrowDown: 'backward',
            ArrowLeft: 'left',
            ArrowRight: 'right'
        };

        window.addEventListener('keydown', (e) => {
            if (e.repeat) return;
            if (e.code === 'Space') {
                e.preventDefault();
                emergencyStop();
                return;
            }
            const dir = keyToDir[e.key];
            if (dir) {
                e.preventDefault();
                keyDirs.add(dir);
                updateDrive();
            }
        });

        window.addEventListener('keyup', (e) => {
            const dir = keyToDir[e.key];
            if (dir) {
                e.preventDefault();
                keyDirs.delete(dir);
                updateDrive();
            }
        });

        document.querySelectorAll('.motor-btn').forEach(b =>
            b.addEventListener('contextmenu', ev => ev.preventDefault()));

        window.addEventListener('blur', emergencyStop);
        document.addEventListener('visibilitychange', () => {
            if (document.hidden) emergencyStop();
        });

        const canvas3D = document.getElementById('webgl-canvas');
        const gl = canvas3D.getContext('webgl', { antialias: true, powerPreference: 'high-performance' });

        let cameraRotX = 0.4, cameraRotY = -0.6;
        let targetRoll = 0, targetPitch = 0, targetYaw = 0;
        let currentRoll = 0, currentPitch = 0, currentYaw = 0;

        function resetCameraView() {
            cameraRotX = 0.4;
            cameraRotY = -0.6;
        }

        let isDragging = false, lastMouseX = 0, lastMouseY = 0;
        canvas3D.addEventListener('mousedown', e => { isDragging = true; lastMouseX = e.clientX; lastMouseY = e.clientY; });
        window.addEventListener('mouseup', () => isDragging = false);
        canvas3D.addEventListener('mousemove', e => {
            if (!isDragging) return;
            cameraRotY += (e.clientX - lastMouseX) * 0.005;
            cameraRotX += (e.clientY - lastMouseY) * 0.005;
            lastMouseX = e.clientX;
            lastMouseY = e.clientY;
        });

        const vsSource = `
            attribute vec3 aPosition;
            attribute vec3 aNormal;
            attribute vec3 aColor;
            uniform mat4 uMVMatrix;
            uniform mat4 uPMatrix;
            uniform mat3 uNMatrix;
            varying lowp vec3 vColor;
            void main(void) {
                gl_Position = uPMatrix * uMVMatrix * vec4(aPosition, 1.0);
                vec3 transformedNormal = uNMatrix * aNormal;
                vec3 directionalLightColor = vec3(1.2, 1.2, 1.2);
                vec3 ambientLight = vec3(0.4, 0.45, 0.55);
                vec3 lightingDirection = normalize(vec3(0.5, 0.9, 0.5));
                float directional = max(dot(transformedNormal, lightingDirection), 0.0);
                vColor = aColor * (ambientLight + (directionalLightColor * directional));
            }
        `;

        const fsSource = `
            varying lowp vec3 vColor;
            void main(void) {
                gl_FragColor = vec4(vColor, 1.0);
            }
        `;

        function createShader(gl, type, source) {
            const shader = gl.createShader(type);
            gl.shaderSource(shader, source);
            gl.compileShader(shader);
            return shader;
        }

        const vertShader = createShader(gl, gl.VERTEX_SHADER, vsSource);
        const fragShader = createShader(gl, gl.FRAGMENT_SHADER, fsSource);
        const program = gl.createProgram();
        gl.attachShader(program, vertShader);
        gl.attachShader(program, fragShader);
        gl.linkProgram(program);
        gl.useProgram(program);

        const attribPos = gl.getAttribLocation(program, 'aPosition');
        const attribNorm = gl.getAttribLocation(program, 'aNormal');
        const attribCol = gl.getAttribLocation(program, 'aColor');

        const uMVMatrix = gl.getUniformLocation(program, 'uMVMatrix');
        const uPMatrix = gl.getUniformLocation(program, 'uPMatrix');
        const uNMatrix = gl.getUniformLocation(program, 'uNMatrix');

        const vertices = [];
        const normals = [];
        const colors = [];

        function addBox(cx, cy, cz, rx, ry, rz, r, g, b) {
            const x1 = cx - rx, x2 = cx + rx;
            const y1 = cy - ry, y2 = cy + ry;
            const z1 = cz - rz, z2 = cz + rz;
            const faces = [
                { pos: [x1,y1,z2, x2,y1,z2, x2,y2,z2, x1,y1,z2, x2,y2,z2, x1,y2,z2], norm: [0,0,1] },
                { pos: [x1,y1,z1, x1,y2,z1, x2,y2,z1, x1,y1,z1, x2,y2,z1, x2,y1,z1], norm: [0,0,-1] },
                { pos: [x1,y2,z1, x1,y2,z2, x2,y2,z2, x1,y2,z1, x2,y2,z2, x2,y2,z1], norm: [0,1,0] },
                { pos: [x1,y1,z1, x2,y1,z1, x2,y1,z2, x1,y1,z1, x2,y1,z2, x1,y1,z2], norm: [0,-1,0] },
                { pos: [x2,y1,z1, x2,y2,z1, x2,y2,z2, x2,y1,z1, x2,y2,z2, x2,y1,z2], norm: [1,0,0] },
                { pos: [x1,y1,z1, x1,y1,z2, x1,y2,z2, x1,y1,z1, x1,y2,z2, x1,y2,z1], norm: [-1,0,0] }
            ];
            faces.forEach(f => {
                for (let i = 0; i < 6; i++) {
                    vertices.push(f.pos[i*3], f.pos[i*3+1], f.pos[i*3+2]);
                    normals.push(f.norm[0], f.norm[1], f.norm[2]);
                    colors.push(r, g, b);
                }
            });
        }

        addBox(0, 0, 0, 1.4, 0.35, 1.0, 0.75, 0.8, 0.88);
        addBox(0, 0.4, 0, 1.1, 0.1, 0.7, 0.1, 0.5, 0.95);
        addBox(0, 0.65, 0, 0.4, 0.15, 0.4, 0.0, 0.9, 0.95);
        addBox(1.45, 0, 0, 0.1, 0.25, 0.8, 0.95, 0.5, 0.1);
        const wheelX = 0.9, wheelZ = 1.15, wheelY = -0.15;
        addBox(-wheelX, wheelY, wheelZ, 0.35, 0.35, 0.15, 0.2, 0.25, 0.3);
        addBox(-wheelX, wheelY, -wheelZ, 0.35, 0.35, 0.15, 0.2, 0.25, 0.3);
        addBox(wheelX, wheelY, wheelZ, 0.35, 0.35, 0.15, 0.2, 0.25, 0.3);
        addBox(wheelX, wheelY, -wheelZ, 0.35, 0.35, 0.15, 0.2, 0.25, 0.3);
        addBox(2.2, 0, 0, 0.6, 0.04, 0.04, 1.0, 0.15, 0.15);
        addBox(0, 1.0, 0, 0.04, 0.6, 0.04, 0.15, 1.0, 0.15);
        addBox(0, 0, 1.8, 0.04, 0.04, 0.6, 0.15, 0.3, 1.0);

        const vBuffer = gl.createBuffer();
        gl.bindBuffer(gl.ARRAY_BUFFER, vBuffer);
        gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(vertices), gl.STATIC_DRAW);
        const nBuffer = gl.createBuffer();
        gl.bindBuffer(gl.ARRAY_BUFFER, nBuffer);
        gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(normals), gl.STATIC_DRAW);
        const cBuffer = gl.createBuffer();
        gl.bindBuffer(gl.ARRAY_BUFFER, cBuffer);
        gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(colors), gl.STATIC_DRAW);

        function mat4Identity() { return [1,0,0,0, 0,1,0,0, 0,0,1,0, 0,0,0,1]; }
        function mat4Perspective(fovy, aspect, near, far) {
            const f = 1.0 / Math.tan(fovy / 2);
            const nf = 1 / (near - far);
            return [f/aspect, 0, 0, 0, 0, f, 0, 0, 0, 0, (far+near)*nf, -1, 0, 0, (2*far*near)*nf, 0];
        }
        function mat4Multiply(a, b) {
            let out = new Array(16).fill(0);
            for (let i = 0; i < 4; i++) {
                for (let j = 0; j < 4; j++) {
                    out[j*4+i] = a[i]*b[j*4] + a[i+4]*b[j*4+1] + a[i+8]*b[j*4+2] + a[i+12]*b[j*4+3];
                }
            }
            return out;
        }
        function mat4RotateX(m, rad) { const c=Math.cos(rad), s=Math.sin(rad); return mat4Multiply(m, [1,0,0,0, 0,c,s,0, 0,-s,c,0, 0,0,0,1]); }
        function mat4RotateY(m, rad) { const c=Math.cos(rad), s=Math.sin(rad); return mat4Multiply(m, [c,0,-s,0, 0,1,0,0, s,0,c,0, 0,0,0,1]); }
        function mat4RotateZ(m, rad) { const c=Math.cos(rad), s=Math.sin(rad); return mat4Multiply(m, [c,s,0,0, -s,c,0,0, 0,0,1,0, 0,0,0,1]); }
        function mat4Translate(m, x, y, z) { return mat4Multiply(m, [1,0,0,0, 0,1,0,0, 0,0,1,0, x,y,z,1]); }
        function getNormalMatrix(m) { return [m[0],m[1],m[2], m[4],m[5],m[6], m[8],m[9],m[10]]; }

        let lastFrameTime = 0;
        const fpsInterval = 1000 / 60;

        function render3D(timestamp) {
            requestAnimationFrame(render3D);
            const elapsed = timestamp - lastFrameTime;
            if (elapsed < fpsInterval) return;
            lastFrameTime = timestamp - (elapsed % fpsInterval);

            currentRoll  += (targetRoll  - currentRoll)  * 0.3;
            currentPitch += (targetPitch - currentPitch) * 0.3;
            currentYaw   += (targetYaw   - currentYaw)   * 0.3;

            const width = canvas3D.clientWidth;
            const height = canvas3D.clientHeight;
            if (canvas3D.width !== width || canvas3D.height !== height) {
                canvas3D.width = width;
                canvas3D.height = height;
                gl.viewport(0, 0, width, height);
            }

            gl.clearColor(0.06, 0.09, 0.15, 1.0);
            gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
            gl.enable(gl.DEPTH_TEST);

            const pMatrix = mat4Perspective(45 * Math.PI / 180, width / height, 0.1, 100.0);
            let mvMatrix = mat4Identity();
            mvMatrix = mat4Translate(mvMatrix, 0, 0, -6.5);
            mvMatrix = mat4RotateX(mvMatrix, cameraRotX);
            mvMatrix = mat4RotateY(mvMatrix, cameraRotY);
            mvMatrix = mat4RotateY(mvMatrix, (currentYaw * Math.PI) / 180.0);
            mvMatrix = mat4RotateX(mvMatrix, (currentPitch * Math.PI) / 180.0);
            mvMatrix = mat4RotateZ(mvMatrix, (currentRoll * Math.PI) / 180.0);

            const nMatrix = getNormalMatrix(mvMatrix);

            gl.uniformMatrix4fv(uPMatrix, false, new Float32Array(pMatrix));
            gl.uniformMatrix4fv(uMVMatrix, false, new Float32Array(mvMatrix));
            gl.uniformMatrix3fv(uNMatrix, false, new Float32Array(nMatrix));

            gl.bindBuffer(gl.ARRAY_BUFFER, vBuffer);
            gl.vertexAttribPointer(attribPos, 3, gl.FLOAT, false, 0, 0);
            gl.enableVertexAttribArray(attribPos);
            gl.bindBuffer(gl.ARRAY_BUFFER, nBuffer);
            gl.vertexAttribPointer(attribNorm, 3, gl.FLOAT, false, 0, 0);
            gl.enableVertexAttribArray(attribNorm);
            gl.bindBuffer(gl.ARRAY_BUFFER, cBuffer);
            gl.vertexAttribPointer(attribCol, 3, gl.FLOAT, false, 0, 0);
            gl.enableVertexAttribArray(attribCol);

            gl.drawArrays(gl.TRIANGLES, 0, vertices.length / 3);
        }
        requestAnimationFrame(render3D);

        class MicroChart {
            constructor(canvasId, lineColor) {
                this.canvas = document.getElementById(canvasId);
                this.ctx = this.canvas.getContext('2d');
                this.data = new Array(30).fill(null);
                this.color = lineColor;
            }
            push(val) {
                this.data.shift();
                this.data.push(val);
                this.draw();
            }
            draw() {
                const w = this.canvas.clientWidth;
                const h = this.canvas.clientHeight;
                if (this.canvas.width !== w || this.canvas.height !== h) {
                    this.canvas.width = w;
                    this.canvas.height = h;
                }
                const ctx = this.ctx;
                ctx.clearRect(0, 0, w, h);
                ctx.strokeStyle = 'rgba(255, 255, 255, 0.08)';
                ctx.lineWidth = 1;
                for (let y = 0; y < h; y += 25) {
                    ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(w, y); ctx.stroke();
                }
                const validData = this.data.filter(v => v !== null);
                if (validData.length < 2) return;
                let min = Math.min(...validData) - 1;
                let max = Math.max(...validData) + 1;
                if (max === min) max += 1;
                const step = w / (this.data.length - 1);
                ctx.beginPath();
                ctx.strokeStyle = this.color;
                ctx.lineWidth = 2;
                let started = false;
                for (let i = 0; i < this.data.length; i++) {
                    const val = this.data[i];
                    if (val === null) continue;
                    const x = i * step;
                    const y = h - ((val - min) / (max - min)) * (h - 12) - 6;
                    if (!started) { ctx.moveTo(x, y); started = true; }
                    else { ctx.lineTo(x, y); }
                }
                ctx.stroke();
            }
        }

        const tempChart = new MicroChart('chart-temp', '#00f0ff');
        const humChart  = new MicroChart('chart-hum', '#3b82f6');

        const sseDot = document.getElementById('dot-sse');

        function updateAxisBar(idFill, idVal, val, maxVal) {
            document.getElementById(idVal).innerText = val.toFixed(2);
            const pct = Math.min(Math.max((val / maxVal) * 50, -50), 50);
            const fill = document.getElementById(idFill);
            if (pct >= 0) {
                fill.style.left = '50%';
                fill.style.width = pct + '%';
            } else {
                fill.style.left = (50 + pct) + '%';
                fill.style.width = Math.abs(pct) + '%';
            }
        }

        let evtSource = null;

        const terrainSamples = [];
        let lastTerrainSequence = -1;
        const terrainCanvas = document.getElementById('terrain-profile');
        const terrainCtx = terrainCanvas.getContext('2d');

        function drawTerrainProfile() {
            const rect = terrainCanvas.getBoundingClientRect();
            const w = Math.max(1, Math.floor(rect.width * devicePixelRatio));
            const h = Math.max(1, Math.floor(rect.height * devicePixelRatio));
            if (terrainCanvas.width !== w || terrainCanvas.height !== h) {
                terrainCanvas.width = w;
                terrainCanvas.height = h;
            }
            terrainCtx.clearRect(0, 0, w, h);
            terrainCtx.fillStyle = '#07111f';
            terrainCtx.fillRect(0, 0, w, h);

            terrainCtx.strokeStyle = 'rgba(148,163,184,.16)';
            terrainCtx.lineWidth = 1;
            for (let i = 1; i < 5; i++) {
                const y = h * i / 5;
                terrainCtx.beginPath(); terrainCtx.moveTo(0, y); terrainCtx.lineTo(w, y); terrainCtx.stroke();
            }
            for (let i = 1; i < 10; i++) {
                const x = w * i / 10;
                terrainCtx.beginPath(); terrainCtx.moveTo(x, 0); terrainCtx.lineTo(x, h); terrainCtx.stroke();
            }

            if (terrainSamples.length < 2) {
                terrainCtx.fillStyle = '#94a3b8';
                terrainCtx.font = `${Math.max(11, h * .07)}px sans-serif`;
                terrainCtx.fillText('Collecting terrain samples…', 14, h / 2);
                return;
            }

            const top = h * .12, bottom = h * .86;
            const points = terrainSamples.map((cm, i) => ({
                x: i * (w / Math.max(terrainSamples.length - 1, 1)),
                y: bottom - ((200 - Math.min(200, Math.max(2, cm))) / 198) * (bottom - top)
            }));
            terrainCtx.beginPath();
            terrainCtx.moveTo(points[0].x, bottom);
            points.forEach(p => terrainCtx.lineTo(p.x, p.y));
            terrainCtx.lineTo(points[points.length - 1].x, bottom);
            terrainCtx.closePath();
            terrainCtx.fillStyle = 'rgba(0,240,255,.13)';
            terrainCtx.fill();

            terrainCtx.beginPath();
            points.forEach((p, i) => i ? terrainCtx.lineTo(p.x, p.y) : terrainCtx.moveTo(p.x, p.y));
            terrainCtx.strokeStyle = '#00f0ff';
            terrainCtx.lineWidth = Math.max(2, w * .003);
            terrainCtx.shadowColor = '#00f0ff';
            terrainCtx.shadowBlur = 8;
            terrainCtx.stroke();
            terrainCtx.shadowBlur = 0;

            terrainCtx.fillStyle = '#94a3b8';
            terrainCtx.font = `${Math.max(10, h * .055)}px sans-serif`;
            terrainCtx.fillText('NEAR', 8, h - 8);
            terrainCtx.fillText('FAR', w - 34, h - 8);
        }

        window.addEventListener('resize', drawTerrainProfile);

        function initTelemetryStream() {
            if (evtSource) { evtSource.close(); }
            evtSource = new EventSource('/events');

            evtSource.onopen = () => { sseDot.classList.add('active'); };
            evtSource.onerror = () => { 
                sseDot.classList.remove('active');
                evtSource.close();
                setTimeout(initTelemetryStream, 3000);
            };

            evtSource.onmessage = (e) => {
                const d = JSON.parse(e.data);

                targetRoll  = d.roll;
                targetPitch = d.pitch;
                targetYaw   = d.yaw;

                document.getElementById('val-roll').innerText = d.roll.toFixed(1);
                document.getElementById('val-pitch').innerText = d.pitch.toFixed(1);
                document.getElementById('val-yaw').innerText = d.yaw.toFixed(1);

                updateAxisBar('bar-ax', 'val-ax', d.ax, 20.0);
                updateAxisBar('bar-ay', 'val-ay', d.ay, 20.0);
                updateAxisBar('bar-az', 'val-az', d.az, 20.0);

                updateAxisBar('bar-gx', 'val-gx', d.gx, 250.0);
                updateAxisBar('bar-gy', 'val-gy', d.gy, 250.0);
                updateAxisBar('bar-gz', 'val-gz', d.gz, 250.0);

                if (d.dht_ok) {
                    document.getElementById('val-temp').innerText = d.temp.toFixed(1);
                    document.getElementById('val-hum').innerText  = d.hum.toFixed(1);
                    tempChart.push(d.temp);
                    humChart.push(d.hum);

                    const now = new Date();
                    document.getElementById('sys-dht-time').innerText = now.toTimeString().split(' ')[0];
                }

                document.getElementById('val-mq-ppm').innerText  = Math.round(d.mq_ppm);
                document.getElementById('val-mq-volt').innerText = d.mq_volt.toFixed(2) + ' V';
                document.getElementById('val-co2').innerText     = Math.round(d.co2_ppm);
                document.getElementById('val-nh3').innerText     = d.nh3_ratio.toFixed(2);
                document.getElementById('val-alc').innerText     = d.voc_ratio.toFixed(2);
                document.getElementById('val-smoke').innerText   = d.smoke_ratio.toFixed(2);

                const sonarStatus = document.getElementById('sonar-status');
                if (d.sonar_ok) {
                    document.getElementById('val-sonar').innerText = d.distance_cm.toFixed(1);
                    document.getElementById('val-sonar-count').innerText = terrainSamples.length;
                    if (d.sonar_seq !== lastTerrainSequence) {
                        terrainSamples.push(d.distance_cm);
                        if (terrainSamples.length > 80) terrainSamples.shift();
                        lastTerrainSequence = d.sonar_seq;
                        document.getElementById('val-sonar-count').innerText = terrainSamples.length;
                        drawTerrainProfile();
                    }
                    sonarStatus.innerText = 'ONLINE';
                    sonarStatus.style.color = 'var(--accent-green)';
                } else {
                    document.getElementById('val-sonar').innerText = '---';
                    sonarStatus.innerText = 'NO ECHO / OUT OF RANGE';
                    sonarStatus.style.color = 'var(--accent-yellow)';
                }

                const hazardStatus = document.getElementById('lbl-hazard-status');
                if (d.mq_ppm < 450) {
                    hazardStatus.innerText = "NORMAL / SAFE";
                    hazardStatus.style.color = "var(--accent-green)";
                } else if (d.mq_ppm < 850) {
                    hazardStatus.innerText = "ELEVATED VAPORS";
                    hazardStatus.style.color = "var(--accent-yellow)";
                } else {
                    hazardStatus.innerText = "HAZARD DETECTED";
                    hazardStatus.style.color = "var(--status-err)";
                }

                document.getElementById('sys-uptime').innerText = Math.floor(d.uptime) + 's';
                document.getElementById('sys-mpu').innerText = d.mpu_ok ? 'ONLINE' : 'ERROR';
                document.getElementById('sys-dht').innerText = d.dht_ok ? 'ONLINE' : 'ERROR';
                document.getElementById('sys-ip').innerText  = window.location.hostname;
            };
        }

        window.addEventListener('DOMContentLoaded', initTelemetryStream);
    </script>

</body></html>
)rawliteral";

// ==========================================
// MPU6050 & COMPLEMENTARY FILTERING
// ==========================================
void calibrateMPU6050() {
    float sumX = 0, sumY = 0, sumZ = 0;
    const int samples = 200;

    sensors_event_t a, g, temp;
    for (int i = 0; i < samples; i++) {
        mpu.getEvent(&a, &g, &temp);
        sumX += g.gyro.x;
        sumY += g.gyro.y;
        sumZ += g.gyro.z;
        delay(3);
    }
    gyroBiasX = sumX / samples;
    gyroBiasY = sumY / samples;
    gyroBiasZ = sumZ / samples;
}

void updateIMU() {
    if (!mpuInitialized) return;

    sensors_event_t a, g, temp;
    if (!mpu.getEvent(&a, &g, &temp)) return;

    ax = a.acceleration.x;
    ay = a.acceleration.y;
    az = a.acceleration.z;

    gx = (g.gyro.x - gyroBiasX) * 57.29578;
    gy = (g.gyro.y - gyroBiasY) * 57.29578;
    gz = (g.gyro.z - gyroBiasZ) * 57.29578;

    unsigned long nowMicros = micros();
    float dt = (nowMicros - lastFilterMicros) / 1000000.0;
    if (lastFilterMicros == 0) dt = 0.02;
    lastFilterMicros = nowMicros;

    float accelRoll  = atan2(ay, az) * 57.29578;
    float accelPitch = atan2(-ax, sqrt(ay * ay + az * az)) * 57.29578;

    const float alpha = 0.96;
    roll  = alpha * (roll + gx * dt) + (1.0 - alpha) * accelRoll;
    pitch = alpha * (pitch + gy * dt) + (1.0 - alpha) * accelPitch;
    yaw   += gz * dt;

    if (yaw > 180.0)  yaw -= 360.0;
    if (yaw < -180.0) yaw += 360.0;
}

// ==========================================
// DHT22 & MQ-135 SENSOR ENGINES
// ==========================================
void readHCSR04() {
    digitalWrite(SONAR_TRIG, LOW);
    delayMicroseconds(3);
    digitalWrite(SONAR_TRIG, HIGH);
    delayMicroseconds(10);
    digitalWrite(SONAR_TRIG, LOW);

    unsigned long duration = pulseIn(SONAR_ECHO, HIGH, 25000UL);
    if (duration == 0) {
        sonarValid = false;
        return;
    }

    float measuredCm = duration * 0.0343f * 0.5f;
    if (measuredCm >= 2.0f && measuredCm <= 400.0f) {
        sonarDistanceCm = measuredCm;
        sonarValid = true;
        sonarSequence++;
    } else {
        sonarValid = false;
    }
}

void readDHT22() {
    if (!dhtInitialized) return;

    float t = dht.readTemperature();
    float h = dht.readHumidity();

    if (!isnan(t) && !isnan(h)) {
        temperatureC = t;
        humidityPct  = h;
        dhtValid     = true;
    } else {
        dhtValid = false;
    }
}

void readMQ135() {
    mqRawADC = analogRead(MQ135_PIN);
    mqVoltage = (mqRawADC / 4095.0) * 3.3;

    mqPPM      = (mqRawADC / 4095.0) * 1000.0; 
    co2PPM     = 400.0 + (mqRawADC * 0.5);     
    nh3Ratio   = (mqRawADC / 4095.0) * 100.0;  
    vocRatio   = (mqRawADC / 4095.0) * 85.0;   
    smokeRatio = (mqRawADC / 4095.0) * 95.0;   
}

// ==========================================
// HTTP & SERVER ROUTE HANDLERS
// ==========================================
void handleRoot() {
    server.send_P(200, "text/html", INDEX_HTML);
}

// Compatibility route: /cmd?action=forward|backward|left|right|stop
void handleCommand() {
    if (server.hasArg("action")) {
        String action = server.arg("action");
        if (action == "forward") {
            moveForward();
        } else if (action == "backward") {
            moveBackward();
        } else if (action == "left") {
            turnLeft();
        } else if (action == "right") {
            turnRight();
        } else if (action == "stop") {
            stopMotors();
        }
    }
    server.send(200, "text/plain", "OK");
}

// Main route used by the dashboard: /drive?t=-1..1&s=-1..1
void handleDrive() {
    int throttle = server.hasArg("t") ? server.arg("t").toInt() : 0;
    int steer    = server.hasArg("s") ? server.arg("s").toInt() : 0;
    driveMix(throttle, steer);
    server.send(200, "text/plain", "OK");
}

void handleEvents() {
    WiFiClient client = server.client();
    client.println("HTTP/1.1 200 OK");
    client.println("Content-Type: text/event-stream");
    client.println("Cache-Control: no-cache");
    client.println("Connection: keep-alive");
    client.println("Access-Control-Allow-Origin: *");
    client.println();
    
    if (sseClientActive) {
        sseClient.stop();
    }

    sseClient = client;
    sseClientActive = true;
}

void broadcastSSE() {
    if (!sseClientActive) return;

    if (!sseClient.connected()) {
        sseClient.stop();
        sseClientActive = false;
        return;
    }

    int len = snprintf(sseJsonBuffer, sizeof(sseJsonBuffer),
        "data: {\"roll\":%.2f,\"pitch\":%.2f,\"yaw\":%.2f,\"ax\":%.2f,\"ay\":%.2f,\"az\":%.2f,"
        "\"gx\":%.2f,\"gy\":%.2f,\"gz\":%.2f,\"temp\":%.1f,\"hum\":%.1f,\"mq_ppm\":%.1f,"
        "\"mq_volt\":%.2f,\"co2_ppm\":%.1f,\"nh3_ratio\":%.2f,\"voc_ratio\":%.2f,"
        "\"smoke_ratio\":%.2f,\"distance_cm\":%.1f,\"sonar_ok\":%s,\"sonar_seq\":%lu,"
        "\"dht_ok\":%s,\"mpu_ok\":%s,\"uptime\":%lu}\n\n",
        roll, pitch, yaw, ax, ay, az, gx, gy, gz, temperatureC, humidityPct,
        mqPPM, mqVoltage, co2PPM, nh3Ratio, vocRatio, smokeRatio, sonarDistanceCm,
        sonarValid ? "true" : "false", (unsigned long)sonarSequence, dhtValid ? "true" : "false",
        mpuInitialized ? "true" : "false", millis() / 1000);

    if (len > 0) {
        sseClient.write((const uint8_t*)sseJsonBuffer, len);
    }
}

// ==========================================
// MAIN ARDUINO SETUP & LOOP
// ==========================================
void setup() {
    Serial.begin(115200);
    delay(1000);

    pinMode(MQ135_PIN, INPUT);
    pinMode(SONAR_TRIG, OUTPUT);
    pinMode(SONAR_ECHO, INPUT);
    digitalWrite(SONAR_TRIG, LOW);

    pinMode(IN1, OUTPUT);
    pinMode(IN2, OUTPUT);
    pinMode(IN3, OUTPUT);
    pinMode(IN4, OUTPUT);

    ledcAttach(ENA, freq, resolution);
    ledcAttach(ENB, freq, resolution);
    stopMotors();

    Wire.begin(I2C_SDA, I2C_SCL);
    
    if (mpu.begin(MPU6050_I2CADDR_DEFAULT, &Wire)) {
        mpuInitialized = true;
        mpu.setAccelerometerRange(MPU6050_RANGE_8_G);
        mpu.setGyroRange(MPU6050_RANGE_500_DEG);
        mpu.setFilterBandwidth(MPU6050_BAND_21_HZ);
        calibrateMPU6050();
    }

    dht.begin();
    dhtInitialized = true;

    WiFi.mode(WIFI_AP);
    WiFi.softAP(AP_SSID, AP_PASSWORD);

    IPAddress apIP = WiFi.softAPIP();
    Serial.print("AP IP address: http://");
    Serial.println(apIP);

    server.on("/", HTTP_GET, handleRoot);
    server.on("/cmd", HTTP_GET, handleCommand);
    server.on("/drive", HTTP_GET, handleDrive);
    server.on("/events", HTTP_GET, handleEvents);
    server.begin();
}

void loop() {
    unsigned long currentMillis = millis();

    server.handleClient();

    // Failsafe: stop motors if the dashboard stops sending drive commands
    if (driveActive && (currentMillis - lastDriveCmdMs > DRIVE_TIMEOUT_MS)) {
        stopMotors();
    }

    if (currentMillis - lastIMUTime >= IMU_INTERVAL_MS) {
        lastIMUTime = currentMillis;
        updateIMU();
    }

    if (currentMillis - lastSSETime >= SSE_INTERVAL_MS) {
        lastSSETime = currentMillis;
        broadcastSSE();
    }

    if (currentMillis - lastDHTTime >= DHT_INTERVAL_MS) {
        lastDHTTime = currentMillis;
        readDHT22();
    }

    if (currentMillis - lastMQTime >= MQ_INTERVAL_MS) {
        lastMQTime = currentMillis;
        readMQ135();
    }

    if (currentMillis - lastSonarTime >= SONAR_INTERVAL_MS) {
        lastSonarTime = currentMillis;
        readHCSR04();
    }
}
