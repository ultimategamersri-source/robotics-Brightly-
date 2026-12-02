/*
 * BRIGHTLY / ROVER-1 controller  v4.1  (Arduino Mega 2560 + L298N + 3x HC-SR04 + 2x SG90 camera servos)
 * v4.1: servo travel (W): if a servo turns less (or more) than it is told, the console scales its pulses.
 * v4.0: Mega only. New ultrasonic pins (KK's tidy wiring), the two camera servos run here (steady pulses,
 *       limits that protect the camera cable), wheel-speed command M for smooth following.
 * v3.3: collision distances changeable from the console (Z). v3.2: Mega or Uno. v3: 3 ultrasonic sensors.
 *
 * Commands from the Pi (USB serial, 9600 baud).
 *  One character each:
 *   F forward  B backward  L pivot left  R pivot right  S stop  1-9 speed  K keep-alive
 *   ? status (version, pins, distances, servos)   T wheel test (one side at a time)
 *   + obstacle guard ON (default)   - obstacle guard OFF (until + or a reset)   X camera servos relax
 *  With numbers, ended by ';' (or a new line). Only digits, ',' and '-' may come before the ';'.
 *  Any letter cancels a half-received one, so a lost ';' can never swallow an S (stop).
 *   Z25,15,400;   collision distances in cm: front, corners, sensor range (each 1-400)
 *   M40,25;       wheel speeds in % (-100..100) for left,right: smooth curves for following.
 *                 0,0 = stop. The watchdog and the obstacle guard work as for F.
 *   Y90,90,1,90,1,90,180,0,0;   camera servo set-up (see SERVOS). The servos stay OFF until this arrives.
 *   P-30;  P20,90;  pan: degrees from the front (+ = right, - = left), optional speed in degrees/s
 *   U15;   U40,60;  tilt: degrees ABOVE the mark (0 = the mark, the lowest allowed), optional speed
 *   W1900,1900;   servo travel: microseconds of pulse for 180 degrees, pan,tilt (1000-3000, normal 1900 =
 *                 0.5-2.4 ms). The middle (90 deg = 1.45 ms) never moves, so the front and the mark stay put.
 * Sent to the Pi:
 *   D <front> <left> <right>          distances in cm every 0.25 s (-1 = nothing in range / no sensor)
 *   SV pan=<deg> tilt=<deg> on=<0|1>  the camera servos got where they were sent
 *   OBSTACLE ...  it was driving forward and stopped because something is close
 *   BLOCKED ...   a forward command was refused because something is close
 *   OK ..., ERR ..., WATCHDOG ..., READY ..., PINS ..., STATUS ...
 *
 * SAFETY: motors stop by themselves if no character arrives for 0.8 s (the Pi sends K or M while moving),
 * and forward driving stops when something is closer than STOP_CM_FRONT (front sensor) or
 * STOP_CM_SIDE (left/right sensors). Reversing is not protected (no rear sensor).
 *
 * WIRING
 *   L298N:  ENA -> D5 (PWM)  IN1 -> D6  IN2 -> D7   (left)     ENB -> D10 (PWM)  IN3 -> D8  IN4 -> D9  (right)
 *           ENA/ENB jumpers removed. L298N GND joined to Arduino GND and battery minus.
 *   HC-SR04 (each: VCC -> 5V, GND -> GND)
 *           FRONT (middle, facing forward):             TRIG -> D3   ECHO -> D4
 *           LEFT  (front-left corner, ~30 deg outward):  TRIG -> D22  ECHO -> D23
 *           RIGHT (front-right corner, ~30 deg outward): TRIG -> D11  ECHO -> D12
 *   SERVOS  (both Tower Pro SG90 180°; brown = minus, red = +, orange = signal)
 *           PAN  (lower one, turns the camera left/right)  orange -> D30
 *           TILT (upper one, camera up/down)                orange -> D31
 *           red + brown of BOTH -> their own 5-6 V supply (5 V buck converter or 4xAA), never the Mega's 5V.
 *           The supply's minus ALSO to a Mega GND (common ground, or the signal doesn't work).
 *   Free: D2, D13, A0 (battery divider later), A1.., D20/D21 (I2C), D24.. (see docs/PARTS_GUIDE.md).
 *
 * SERVOS: Y<pan centre>,<pan limit>,<pan dir>,<tilt mark>,<tilt dir>,<tilt range>,<speed>[,<start pan>,<start tilt>];
 *   pan centre : the servo angle (0-180) at which the camera looks straight to the front (normally 90)
 *   pan limit  : how far it may turn each way from the front, 0-90 degrees (0 = no pan servo)
 *   tilt mark  : the servo angle (0-180) at the MARK = the lowest point the camera may go (lower would
 *                pull the camera cable). The tilt only goes UP from there.
 *   tilt range : how far up from the mark, 0-90 degrees (0 = no tilt servo)
 *   pan dir / tilt dir : 1 or -1 = which way the servo turns for "right" / "up"
 *   speed      : degrees per second for moves (10-600)
 *   start      : where they are now (pan from the front, tilt above the mark), so switching them on
 *                doesn't make them jump. Leave out: 0,0.
 *   The limits are checked HERE on the Arduino, so even a wrong command can't pull the camera cable.
 */
#if !defined(__AVR_ATmega2560__)
#error "Sketch v4 is for the Arduino Mega 2560 (Tools > Board > Arduino Mega or Mega 2560). For the Uno use sketch v3.3."
#endif

#include <Servo.h>

#define VERSION "v4.1"

// ---------------- motors ----------------
const uint8_t PIN_ENA = 5;   // left PWM
const uint8_t PIN_IN1 = 6;
const uint8_t PIN_IN2 = 7;
const uint8_t PIN_ENB = 10;  // right PWM
const uint8_t PIN_IN3 = 8;
const uint8_t PIN_IN4 = 9;
const bool INVERT_LEFT  = false;   // if one side spins the wrong way, set its flag to true
const bool INVERT_RIGHT = false;

const unsigned long WATCHDOG_MS = 800;
const uint8_t MIN_PWM = 90;
const uint8_t MAX_PWM = 255;
const uint8_t TURN_PERCENT = 85;
const unsigned long REVERSE_PAUSE_MS = 60;

// ---------------- ultrasonic sensors ----------------
const uint8_t US_TRIG[3] = {3, 22, 11};     // front (middle), left, right
const uint8_t US_ECHO[3] = {4, 23, 12};
int STOP_CM_FRONT = 25;                     // stop / refuse forward if the front sees closer than this
int STOP_CM_SIDE  = 15;                     // same for the corner sensors (Z command changes both)
// SENSOR RANGE: anything farther than RANGE_CM counts as "clear" (-1). Normal 400 (about 4 m).
// Changed from the console (Drive -> Collision distance) with the Z command; this is only the start value.
int RANGE_CM = 400;
const unsigned long US_TIMEOUT_US = 25000;  // ~4.3 m: how long to wait for an echo
const unsigned long US_GAP_MS = 40;         // one sensor at a time, so they don't hear each other
const unsigned long REPORT_MS = 250;

// ---------------- camera servos ----------------
const uint8_t PIN_PAN  = 30;                // lower servo: left / right
const uint8_t PIN_TILT = 31;                // upper servo: up / down (the camera sits on it)
const int SERVO_MID_US = 1450;              // SG90: 1.45 ms = 90 deg (the middle)
const int SERVO_LO_US = 400;                // the widest pulses ever sent (an SG90 must never push hard on its end stop)
const int SERVO_HI_US = 2700;
int panSpanUs = 1900, tiltSpanUs = 1900;    // pulse change for 180 deg (W command): normal 1900 = 0.5 .. 2.4 ms
const unsigned long SERVO_STEP_MS = 10;

Servo panServo, tiltServo;
bool servoCfg = false;                      // set-up (Y) received: until then nothing moves
bool servoOn = false;                       // pulses running
int panCentre = 90, panLimit = 90, panDir = 1;
int tiltMark = 90, tiltRange = 90, tiltDir = 1;
int servoSpeed = 180;
float panNow = 0, panGoal = 0, tiltNow = 0, tiltGoal = 0;   // pan: deg from the front; tilt: deg above the mark
float panSpd = 180, tiltSpd = 180;
bool servoMoving = false;
unsigned long lastServoMs = 0;

// ---------------- state ----------------
char currentDir = 'S';                      // F B L R, M (wheel speeds) or S
uint8_t speedLevel = 6;
int wheelL = 0, wheelR = 0;                 // % while currentDir == 'M'
unsigned long lastRxMs = 0;
bool guardOn = true;
int distCm[3] = {-1, -1, -1};
uint8_t nearCount[3] = {0, 0, 0};           // readings in a row under the limit (2 needed: ignores one-off echoes)
uint8_t usNext = 0;
unsigned long lastUsMs = 0, lastReportMs = 0;

// commands with numbers (Z M Y P U ...;)
char cmdKind = 0;                           // the letter being collected, 0 = none
char cmdBuf[48];
int8_t cmdLen = 0;
bool cmdOverflow = false;
unsigned long cmdStartMs = 0;
const unsigned long CMD_TIMEOUT_MS = 300;   // a half command older than this is dropped

uint8_t levelToPwm(uint8_t level) {
  if (level < 1) level = 1;
  if (level > 9) level = 9;
  return MIN_PWM + (uint16_t)(MAX_PWM - MIN_PWM) * (level - 1) / 8;
}

int percentToPwm(int p) {                   // 1..100 % -> MIN_PWM..MAX_PWM (0 = off), sign kept
  if (p == 0) return 0;
  int a = p < 0 ? -p : p;
  if (a > 100) a = 100;
  int pwm = MIN_PWM + (int)((long)(MAX_PWM - MIN_PWM) * (a - 1) / 99);
  return p < 0 ? -pwm : pwm;
}

void driveSide(uint8_t pinA, uint8_t pinB, uint8_t pinPwm, int speed, bool invert) {
  if (invert) speed = -speed;
  if (speed > 0)      { digitalWrite(pinA, HIGH); digitalWrite(pinB, LOW); }
  else if (speed < 0) { digitalWrite(pinA, LOW);  digitalWrite(pinB, HIGH); }
  else                { digitalWrite(pinA, LOW);  digitalWrite(pinB, LOW); }
  analogWrite(pinPwm, speed < 0 ? -speed : speed);
}

void setMotors(int left, int right) {
  driveSide(PIN_IN1, PIN_IN2, PIN_ENA, left,  INVERT_LEFT);
  driveSide(PIN_IN3, PIN_IN4, PIN_ENB, right, INVERT_RIGHT);
}

void stopMotors() {
  setMotors(0, 0);
  currentDir = 'S';
  wheelL = wheelR = 0;
}

int limitFor(uint8_t i) { return i == 0 ? STOP_CM_FRONT : STOP_CM_SIDE; }

bool isNear(uint8_t i) {
  return distCm[i] > 0 && distCm[i] < limitFor(i) && nearCount[i] >= 2;
}

bool forwardBlocked() {
  return guardOn && (isNear(0) || isNear(1) || isNear(2));
}

bool movingForward() {
  return currentDir == 'F' || (currentDir == 'M' && wheelL + wheelR > 0);
}

void printDistances() {
  Serial.print(distCm[0]); Serial.print(' ');
  Serial.print(distCm[1]); Serial.print(' ');
  Serial.println(distCm[2]);
}

void printNearest() {
  const char *names[3] = {"front", "left", "right"};
  for (uint8_t i = 0; i < 3; i++) {
    if (isNear(i)) { Serial.print(names[i]); Serial.print(' '); Serial.print(distCm[i]); Serial.print(F("cm ")); }
  }
  Serial.println();
}

void applyDirection(char dir) {
  int pwm = levelToPwm(speedLevel);
  int turn = (int)((long)pwm * TURN_PERCENT / 100);
  if (turn < MIN_PWM) turn = MIN_PWM;
  if (currentDir != 'S' && dir != 'S' && dir != currentDir) {
    setMotors(0, 0);
    delay(REVERSE_PAUSE_MS);
  }
  switch (dir) {
    case 'F': setMotors( pwm,   pwm);  break;
    case 'B': setMotors(-pwm,  -pwm);  break;
    case 'L': setMotors(-turn,  turn); break;
    case 'R': setMotors( turn, -turn); break;
    default:  stopMotors(); return;
  }
  currentDir = dir;
  wheelL = wheelR = 0;
}

void applyWheels(int l, int r) {
  if (l == 0 && r == 0) { stopMotors(); return; }
  if (l + r > 0 && forwardBlocked()) {
    stopMotors();
    Serial.print(F("BLOCKED forward: ")); printNearest();
    return;
  }
  bool flip = (currentDir == 'M' && ((wheelL > 0 && l < 0) || (wheelL < 0 && l > 0) ||
                                     (wheelR > 0 && r < 0) || (wheelR < 0 && r > 0)))
              || (currentDir != 'S' && currentDir != 'M');
  if (flip) { setMotors(0, 0); delay(REVERSE_PAUSE_MS); }
  setMotors(percentToPwm(l), percentToPwm(r));
  wheelL = l; wheelR = r;
  currentDir = 'M';
}

// ---------------- ultrasonic ----------------
int readCm(uint8_t i) {
  digitalWrite(US_TRIG[i], LOW);
  delayMicroseconds(3);
  digitalWrite(US_TRIG[i], HIGH);
  delayMicroseconds(10);
  digitalWrite(US_TRIG[i], LOW);
  unsigned long us = pulseIn(US_ECHO[i], HIGH, US_TIMEOUT_US);
  if (us == 0) return -1;
  int cm = (int)(us / 58UL);
  return cm > RANGE_CM ? -1 : cm;
}

void updateSensors() {
  unsigned long now = millis();
  if (now - lastUsMs >= US_GAP_MS) {
    lastUsMs = now;
    uint8_t i = usNext;
    usNext = (usNext + 1) % 3;
    distCm[i] = readCm(i);
    if (distCm[i] > 0 && distCm[i] < limitFor(i)) { if (nearCount[i] < 250) nearCount[i]++; }
    else nearCount[i] = 0;
    if (movingForward() && forwardBlocked()) {
      stopMotors();
      Serial.print(F("OBSTACLE stopped: "));
      printNearest();
    }
  }
  if (now - lastReportMs >= REPORT_MS) {
    lastReportMs = now;
    Serial.print(F("D "));
    printDistances();
  }
}

// ---------------- camera servos ----------------
float clampPan(float d)  { if (d > panLimit) d = panLimit; if (d < -panLimit) d = -panLimit; return d; }
float clampTilt(float d) { if (d > tiltRange) d = tiltRange; if (d < 0) d = 0; return d; }

int servoUs(int base, int dir, float deg, int span) {   // degrees from the centre/mark -> pulse in microseconds
  float a = base + dir * deg;                  // the servo's own angle, 0..180
  if (a < 0) a = 0;
  if (a > 180) a = 180;
  float us = SERVO_MID_US + (a - 90) * span / 180.0;   // the middle stays at 1.45 ms whatever the travel
  if (us < SERVO_LO_US) us = SERVO_LO_US;
  if (us > SERVO_HI_US) us = SERVO_HI_US;
  return (int)(us + 0.5);
}
int panUs()  { return servoUs(panCentre, panDir, panNow, panSpanUs); }
int tiltUs() { return servoUs(tiltMark, tiltDir, tiltNow, tiltSpanUs); }

void servoWrite() {
  if (!servoOn) return;
  if (panLimit > 0)  panServo.writeMicroseconds(panUs());
  if (tiltRange > 0) tiltServo.writeMicroseconds(tiltUs());
}

void attachOne(Servo &sv, uint8_t pin, int us) {
  // Write the position before AND after attach: the very first pulse is already the right one (no jump).
  sv.writeMicroseconds(us);
  sv.attach(pin, SERVO_LO_US, SERVO_HI_US);
  sv.writeMicroseconds(us);
}

void servosAttach() {
  if (servoOn || !servoCfg) return;
  if (panLimit > 0)  attachOne(panServo, PIN_PAN, panUs());
  if (tiltRange > 0) attachOne(tiltServo, PIN_TILT, tiltUs());
  servoOn = true;
  lastServoMs = millis();
}

void servosRelax() {
  if (panServo.attached()) panServo.detach();
  if (tiltServo.attached()) tiltServo.detach();
  servoOn = false;
  servoMoving = false;
  panGoal = panNow;
  tiltGoal = tiltNow;
}

void reportServos() {
  Serial.print(F("SV pan=")); Serial.print((int)(panNow < 0 ? panNow - 0.5 : panNow + 0.5));
  Serial.print(F(" tilt=")); Serial.print((int)(tiltNow + 0.5));
  Serial.print(F(" on=")); Serial.println(servoOn ? 1 : 0);
}

float stepTo(float now, float goal, float step) {
  if (goal > now) return (goal - now <= step) ? goal : now + step;
  return (now - goal <= step) ? goal : now - step;
}

void servoTick() {
  unsigned long now = millis();
  if (now - lastServoMs < SERVO_STEP_MS) return;
  float dt = (now - lastServoMs) / 1000.0;
  if (dt > 0.1) dt = 0.1;
  lastServoMs = now;
  if (!servoOn || !servoMoving) return;
  panNow = stepTo(panNow, panGoal, panSpd * dt);
  tiltNow = stepTo(tiltNow, tiltGoal, tiltSpd * dt);
  servoWrite();
  if (panNow == panGoal && tiltNow == tiltGoal) {
    servoMoving = false;
    reportServos();
  }
}

void printServos() {
  Serial.print(F("servos="));
  if (!servoCfg) { Serial.print(F("not-set-up")); return; }
  Serial.print(servoOn ? F("on") : F("relaxed"));
  Serial.print(F(" pan=")); Serial.print((int)panNow); Serial.print(F("/+-")); Serial.print(panLimit);
  Serial.print(F(" tilt=")); Serial.print((int)tiltNow); Serial.print(F("/0..")); Serial.print(tiltRange);
  Serial.print(F(" travel=")); Serial.print(panSpanUs); Serial.print('/'); Serial.print(tiltSpanUs);
}

// ---------------- status ----------------
void printPins() {
  Serial.print(F("PINS ENA=")); Serial.print(PIN_ENA);
  Serial.print(F(" IN1=")); Serial.print(PIN_IN1);
  Serial.print(F(" IN2=")); Serial.print(PIN_IN2);
  Serial.print(F(" ENB=")); Serial.print(PIN_ENB);
  Serial.print(F(" IN3=")); Serial.print(PIN_IN3);
  Serial.print(F(" IN4=")); Serial.print(PIN_IN4);
  Serial.print(F(" US front=")); Serial.print(US_TRIG[0]); Serial.print('/'); Serial.print(US_ECHO[0]);
  Serial.print(F(" left=")); Serial.print(US_TRIG[1]); Serial.print('/'); Serial.print(US_ECHO[1]);
  Serial.print(F(" right=")); Serial.print(US_TRIG[2]); Serial.print('/'); Serial.print(US_ECHO[2]);
  Serial.print(F(" SERVO pan=")); Serial.print(PIN_PAN); Serial.print(F(" tilt=")); Serial.println(PIN_TILT);
}

void printLimits() {
  Serial.print(F("front=")); Serial.print(STOP_CM_FRONT);
  Serial.print(F(" side=")); Serial.print(STOP_CM_SIDE);
  Serial.print(F(" range=")); Serial.println(RANGE_CM);
}

void printStatus() {
  Serial.print(F("STATUS " VERSION " mega range=")); Serial.print(RANGE_CM); Serial.print(F("cm front=")); Serial.print(STOP_CM_FRONT); Serial.print(F("cm side=")); Serial.print(STOP_CM_SIDE); Serial.print(F("cm dir=")); Serial.print(currentDir);
  Serial.print(F(" speed=")); Serial.print(speedLevel);
  Serial.print(F(" pwm=")); Serial.print(levelToPwm(speedLevel));
  Serial.print(F(" guard=")); Serial.print(guardOn ? F("on") : F("off"));
  Serial.print(' '); printServos();
  Serial.print(F(" dist=")); printDistances();
  printPins();
}

void testStep(const __FlashStringHelper *label, int left, int right) {
  Serial.println(label);
  setMotors(left, right);
  delay(1500);
  setMotors(0, 0);
  delay(500);
}

void wheelTest() {
  int pwm = levelToPwm(speedLevel);
  stopMotors();
  testStep(F("TEST 1/4 LEFT wheels FORWARD"),  pwm, 0);
  testStep(F("TEST 2/4 LEFT wheels BACKWARD"), -pwm, 0);
  testStep(F("TEST 3/4 RIGHT wheels FORWARD"),  0, pwm);
  testStep(F("TEST 4/4 RIGHT wheels BACKWARD"), 0, -pwm);
  Serial.println(F("TEST done"));
  while (Serial.available() > 0) Serial.read();
  lastRxMs = millis();
}

// ---------------- commands with numbers ----------------
// "25,-15,400" -> numbers in out[], returns how many, or 255 if a field is empty / malformed
uint8_t parseNumbers(long *out, uint8_t maxN) {
  uint8_t n = 0;
  long cur = 0;
  bool neg = false, have = false;
  for (int8_t i = 0; i <= cmdLen; i++) {
    char c = i < cmdLen ? cmdBuf[i] : ',';
    if (c == '-') {
      if (have || neg) return 255;
      neg = true;
    } else if (c >= '0' && c <= '9') {
      cur = cur * 10 + (c - '0');
      if (cur > 99999) cur = 99999;
      have = true;
    } else if (c == ',') {
      if (!have || n >= maxN) return 255;
      out[n++] = neg ? -cur : cur;
      cur = 0; neg = false; have = false;
    }
  }
  return n;
}

void cmdError(const __FlashStringHelper *what) {
  cmdBuf[cmdLen] = 0;
  Serial.print(F("ERR ")); Serial.print(cmdKind); Serial.print(' ');
  Serial.print(what); Serial.print(F(" (got ")); Serial.print(cmdBuf); Serial.println(')');
}

void runCommand() {
  long v[9];
  uint8_t n = parseNumbers(v, 9);
  switch (cmdKind) {
    case 'Z':
      if (n != 3 || v[0] < 1 || v[0] > 400 || v[1] < 1 || v[1] > 400 || v[2] < 1 || v[2] > 400) {
        cmdError(F("needs 3 numbers 1-400, e.g. Z25,15,400;")); return;
      }
      STOP_CM_FRONT = v[0]; STOP_CM_SIDE = v[1]; RANGE_CM = v[2];
      for (uint8_t i = 0; i < 3; i++) nearCount[i] = 0;
      Serial.print(F("OK limits ")); printLimits();
      return;
    case 'M':
      if (n != 2 || v[0] < -100 || v[0] > 100 || v[1] < -100 || v[1] > 100) {
        cmdError(F("needs 2 numbers -100..100, e.g. M40,25;")); return;
      }
      applyWheels((int)v[0], (int)v[1]);
      return;
    case 'Y': {
      if ((n != 7 && n != 9) || v[0] < 0 || v[0] > 180 || v[1] < 0 || v[1] > 90 || (v[2] != 1 && v[2] != -1) ||
          v[3] < 0 || v[3] > 180 || (v[4] != 1 && v[4] != -1) || v[5] < 0 || v[5] > 90 || v[6] < 10 || v[6] > 600 ||
          (n == 9 && (v[7] < -90 || v[7] > 90 || v[8] < 0 || v[8] > 90))) {
        cmdError(F("needs Y<centre 0-180>,<limit 0-90>,<1|-1>,<mark 0-180>,<1|-1>,<range 0-90>,<speed 10-600>[,<pan>,<tilt>];"));
        return;
      }
      float panAngle = panCentre + panDir * panNow, tiltAngle = tiltMark + tiltDir * tiltNow;  // where they are now
      panCentre = v[0]; panLimit = v[1]; panDir = v[2];
      tiltMark = v[3]; tiltDir = v[4]; tiltRange = v[5];
      servoSpeed = v[6]; panSpd = tiltSpd = servoSpeed;
      if (servoOn) {
        // already running: keep the real position (no jump), then move into the new limits slowly
        if (panServo.attached() && panLimit == 0) panServo.detach();
        if (tiltServo.attached() && tiltRange == 0) tiltServo.detach();
        panNow = (panAngle - panCentre) * panDir;
        tiltNow = (tiltAngle - tiltMark) * tiltDir;
        panGoal = clampPan(panNow);
        tiltGoal = clampTilt(tiltNow);
        servoMoving = true;
        if (panLimit > 0 && !panServo.attached()) attachOne(panServo, PIN_PAN, panUs());
        if (tiltRange > 0 && !tiltServo.attached()) attachOne(tiltServo, PIN_TILT, tiltUs());
      } else {
        panNow = panGoal = clampPan(n == 9 ? v[7] : 0);
        tiltNow = tiltGoal = clampTilt(n == 9 ? v[8] : 0);
      }
      servoCfg = true;
      servosAttach();
      Serial.print(F("OK servos pan centre=")); Serial.print(panCentre); Serial.print(F(" limit=")); Serial.print(panLimit);
      Serial.print(F(" dir=")); Serial.print(panDir); Serial.print(F(" tilt mark=")); Serial.print(tiltMark);
      Serial.print(F(" range=")); Serial.print(tiltRange); Serial.print(F(" dir=")); Serial.print(tiltDir);
      Serial.print(F(" speed=")); Serial.println(servoSpeed);
      if (!servoMoving) reportServos();
      return;
    }
    case 'W':
      if (n != 2 || v[0] < 1000 || v[0] > 3000 || v[1] < 1000 || v[1] > 3000) {
        cmdError(F("needs 2 numbers 1000-3000 (pulse for 180 deg, pan,tilt), e.g. W1900,1900;")); return;
      }
      panSpanUs = v[0]; tiltSpanUs = v[1];
      servoWrite();                             // running: the same angles with the new travel
      Serial.print(F("OK travel pan=")); Serial.print(panSpanUs); Serial.print(F(" tilt=")); Serial.println(tiltSpanUs);
      return;
    case 'P':
    case 'U': {
      if ((n != 1 && n != 2) || (n == 2 && (v[1] < 10 || v[1] > 600))) {
        cmdError(F("needs a number of degrees, optional speed 10-600, e.g. P-30; or U20,90;")); return;
      }
      if (!servoCfg) { cmdError(F("servos are not set up yet (Y command)")); return; }
      if (cmdKind == 'P') {
        if (panLimit == 0) { cmdError(F("no pan servo")); return; }
        panGoal = clampPan(v[0]);               // the limit: never further than panLimit from the front
        panSpd = n == 2 ? v[1] : servoSpeed;
      } else {
        if (tiltRange == 0) { cmdError(F("no tilt servo")); return; }
        tiltGoal = clampTilt(v[0]);             // never below the mark, never more than tiltRange above it
        tiltSpd = n == 2 ? v[1] : servoSpeed;
      }
      servosAttach();
      servoMoving = true;
      return;
    }
  }
}

bool takesNumbers(char c) { return c == 'Z' || c == 'M' || c == 'Y' || c == 'P' || c == 'U' || c == 'W'; }
bool isNumberChar(char c) { return (c >= '0' && c <= '9') || c == ',' || c == '-'; }

void handleChar(char c) {
  if (cmdKind) {                            // collecting Z/M/Y/P/U/W numbers
    if (c == ';' || c == '\n' || c == '\r') {
      if (cmdOverflow) cmdError(F("too long"));
      else runCommand();
      cmdKind = 0;
      lastRxMs = millis();
      return;
    }
    if (c == ' ') return;
    if (isNumberChar(c) && millis() - cmdStartMs < CMD_TIMEOUT_MS) {
      if (cmdLen < (int8_t)sizeof(cmdBuf) - 1) cmdBuf[cmdLen++] = c;
      else cmdOverflow = true;
      lastRxMs = millis();
      return;
    }
    // a letter (or it took too long): drop the half command and handle this character normally
    cmdKind = 0;
  }
  if (c >= 'a' && c <= 'z') c = c - 'a' + 'A';
  if (c == '\r' || c == '\n' || c == ' ' || c == ';') return;
  lastRxMs = millis();
  if (takesNumbers(c)) { cmdKind = c; cmdLen = 0; cmdOverflow = false; cmdStartMs = millis(); return; }
  if (c >= '1' && c <= '9') {
    speedLevel = c - '0';
    if (currentDir != 'S' && currentDir != 'M') applyDirection(currentDir);
    Serial.print(F("OK speed ")); Serial.println(speedLevel);
    return;
  }
  switch (c) {
    case 'F':
      if (forwardBlocked()) { stopMotors(); Serial.print(F("BLOCKED forward: ")); printNearest(); break; }
      applyDirection(c); Serial.println(F("OK F"));
      break;
    case 'B': case 'L': case 'R':
      applyDirection(c); Serial.print(F("OK ")); Serial.println(c);
      break;
    case 'S': stopMotors(); Serial.println(F("OK S")); break;
    case 'K': break;
    case '?': printStatus(); break;
    case 'T': wheelTest(); break;
    case '+': guardOn = true;  Serial.println(F("OK guard on")); break;
    case '-': guardOn = false; Serial.println(F("OK guard off")); break;
    case 'X': servosRelax(); Serial.println(F("OK servos relaxed")); break;
    default:  Serial.print(F("ERR unknown ")); Serial.println(c);
  }
}

void setup() {
  pinMode(PIN_ENA, OUTPUT); pinMode(PIN_IN1, OUTPUT); pinMode(PIN_IN2, OUTPUT);
  pinMode(PIN_ENB, OUTPUT); pinMode(PIN_IN3, OUTPUT); pinMode(PIN_IN4, OUTPUT);
  for (uint8_t i = 0; i < 3; i++) { pinMode(US_TRIG[i], OUTPUT); digitalWrite(US_TRIG[i], LOW); pinMode(US_ECHO[i], INPUT); }
  stopMotors();
  Serial.begin(9600);
  lastRxMs = millis();
  Serial.print(F("READY rover_motor " VERSION " mega range=")); Serial.print(RANGE_CM);
  Serial.println(F("cm (F B L R S 1-9 K ? T + - X Z M Y P U)"));
  printPins();
}

void loop() {
  while (Serial.available() > 0) handleChar((char)Serial.read());
  if (cmdKind && millis() - cmdStartMs > CMD_TIMEOUT_MS) cmdKind = 0;   // half command never finished
  if (currentDir != 'S' && (millis() - lastRxMs) > WATCHDOG_MS) {
    stopMotors();
    Serial.println(F("WATCHDOG stop (no command from Pi)"));
  }
  updateSensors();
  servoTick();
}
