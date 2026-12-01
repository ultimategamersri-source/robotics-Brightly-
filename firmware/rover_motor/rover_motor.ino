/*
 * BRIGHTLY / ROVER-1 motor controller  v3.3  (Arduino Mega 2560 or Uno + L298N + 3x HC-SR04)
 * v3.3: collision distances changeable from the console without uploading: Z<front>,<side>,<range>;
 * v3.2: runs on the Mega 2560 (KK's new board) and the Uno with the SAME pin numbers; says which board.
 *
 * Commands from the Pi (USB serial, 9600 baud, one character each):
 *   F forward  B backward  L pivot left  R pivot right  S stop  1-9 speed  K keep-alive
 *   ? status (version, pins, distances)   T wheel test (one side at a time)
 *   + obstacle guard ON (default)          - obstacle guard OFF (until + or a reset)
 *   Z25,15,400;  collision distances in cm: stop when the front sees closer than 25, the corners 15;
 *                ignore anything farther than 400 (range). Each 1-400. The Pi sends it after every
 *                start (the settings live on the Pi); after a reset the defaults below are used.
 * Sent to the Pi:
 *   D <front> <left> <right>   distances in cm every 0.25 s (-1 = nothing in range / no sensor)
 *   OBSTACLE ...               it was driving forward and stopped because something is close
 *   BLOCKED ...                a forward command was refused because something is close
 *   OK ..., WATCHDOG ..., READY ..., PINS ..., STATUS ...
 *
 * SAFETY: motors stop by themselves if no character arrives for 0.8 s (the Pi sends K while moving),
 * and forward driving stops when something is closer than STOP_CM_FRONT (front sensor) or
 * STOP_CM_SIDE (left/right sensors). Reversing is not protected (no rear sensor).
 *
 * WIRING
 *   L298N:  ENA -> D5 (PWM)  IN1 -> D6  IN2 -> D7   (left)     ENB -> D10 (PWM)  IN3 -> D8  IN4 -> D9  (right)
 *           ENA/ENB jumpers removed. L298N GND joined to Arduino GND and battery minus.
 *   HC-SR04 (each: VCC -> 5V, GND -> GND)
 *           FRONT (middle, facing forward):            TRIG -> D2   ECHO -> D3
 *           LEFT  (front-left corner, ~30 deg outward): TRIG -> D4   ECHO -> D11
 *           RIGHT (front-right corner, ~30 deg outward):TRIG -> D12  ECHO -> D13
 *   Free for later (Uno): A0 (battery voltage divider), A1-A3, A4/A5 (I2C).
 *   Mega: same pins as above; I2C is on D20 (SDA) / D21 (SCL), not A4/A5. Planned pins for new parts
 *   are in docs/PARTS_GUIDE.md (Mega pin map).
 */

#if defined(__AVR_ATmega2560__)
#define BOARD "mega"
#else
#define BOARD "uno"
#endif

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
const uint8_t US_TRIG[3] = {2, 4, 12};      // front, left, right
const uint8_t US_ECHO[3] = {3, 11, 13};
int STOP_CM_FRONT = 25;                     // stop / refuse forward if the front sees closer than this
int STOP_CM_SIDE  = 15;                     // same for the corner sensors (Z command changes both)
// SENSOR RANGE: anything farther than RANGE_CM counts as "clear" (-1). Normal 400 (about 4 m).
// Changed from the console (Drive -> Collision distance) with the Z command; this is only the start value.
int RANGE_CM = 400;
const unsigned long US_TIMEOUT_US = 25000;  // ~4.3 m: how long to wait for an echo
const unsigned long US_GAP_MS = 40;         // one sensor at a time, so they don't hear each other
const unsigned long REPORT_MS = 250;

char currentDir = 'S';
uint8_t speedLevel = 6;
unsigned long lastRxMs = 0;
bool guardOn = true;
int distCm[3] = {-1, -1, -1};
uint8_t nearCount[3] = {0, 0, 0};           // readings in a row under the limit (2 needed: ignores one-off echoes)
uint8_t usNext = 0;
unsigned long lastUsMs = 0, lastReportMs = 0;
char zBuf[20];                              // collects a Z...; command
int8_t zLen = -1;                           // -1 = not inside a Z command, -2 = skipping a too-long one

uint8_t levelToPwm(uint8_t level) {
  if (level < 1) level = 1;
  if (level > 9) level = 9;
  return MIN_PWM + (uint16_t)(MAX_PWM - MIN_PWM) * (level - 1) / 8;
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
}

int limitFor(uint8_t i) { return i == 0 ? STOP_CM_FRONT : STOP_CM_SIDE; }

bool isNear(uint8_t i) {
  return distCm[i] > 0 && distCm[i] < limitFor(i) && nearCount[i] >= 2;
}

bool forwardBlocked() {
  return guardOn && (isNear(0) || isNear(1) || isNear(2));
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
}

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
    if (currentDir == 'F' && forwardBlocked()) {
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

void printPins() {
  Serial.print(F("PINS ENA=")); Serial.print(PIN_ENA);
  Serial.print(F(" IN1=")); Serial.print(PIN_IN1);
  Serial.print(F(" IN2=")); Serial.print(PIN_IN2);
  Serial.print(F(" ENB=")); Serial.print(PIN_ENB);
  Serial.print(F(" IN3=")); Serial.print(PIN_IN3);
  Serial.print(F(" IN4=")); Serial.print(PIN_IN4);
  Serial.print(F(" US front=")); Serial.print(US_TRIG[0]); Serial.print('/'); Serial.print(US_ECHO[0]);
  Serial.print(F(" left=")); Serial.print(US_TRIG[1]); Serial.print('/'); Serial.print(US_ECHO[1]);
  Serial.print(F(" right=")); Serial.print(US_TRIG[2]); Serial.print('/'); Serial.println(US_ECHO[2]);
}

void printStatus() {
  Serial.print(F("STATUS v3.3 " BOARD " range=")); Serial.print(RANGE_CM); Serial.print(F("cm front=")); Serial.print(STOP_CM_FRONT); Serial.print(F("cm side=")); Serial.print(STOP_CM_SIDE); Serial.print(F("cm dir=")); Serial.print(currentDir);
  Serial.print(F(" speed=")); Serial.print(speedLevel);
  Serial.print(F(" pwm=")); Serial.print(levelToPwm(speedLevel));
  Serial.print(F(" guard=")); Serial.print(guardOn ? F("on") : F("off"));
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

void printLimits() {
  Serial.print(F("front=")); Serial.print(STOP_CM_FRONT);
  Serial.print(F(" side=")); Serial.print(STOP_CM_SIDE);
  Serial.print(F(" range=")); Serial.println(RANGE_CM);
}

void applyZ() {                             // "25,15,400" -> the three numbers
  int v[3] = {-1, -1, -1};
  uint8_t n = 0;
  long cur = -1;
  for (int8_t i = 0; i <= zLen && n < 3; i++) {
    char c = i < zLen ? zBuf[i] : ',';
    if (c >= '0' && c <= '9') { cur = (cur < 0 ? 0 : cur) * 10 + (c - '0'); if (cur > 9999) cur = 9999; }
    else if (c == ',') { v[n++] = (int)cur; cur = -1; }
  }
  for (uint8_t i = 0; i < 3; i++) {
    if (v[i] < 1 || v[i] > 400) { Serial.print(F("ERR Z needs 3 numbers 1-400, e.g. Z25,15,400; got ")); zBuf[zLen] = 0; Serial.println(zBuf); return; }
  }
  STOP_CM_FRONT = v[0]; STOP_CM_SIDE = v[1]; RANGE_CM = v[2];
  for (uint8_t i = 0; i < 3; i++) nearCount[i] = 0;
  Serial.print(F("OK limits ")); printLimits();
}

void handleChar(char c) {
  if (zLen != -1) {                         // inside Z...;  (-2 = too long: skip to the ';')
    if (c == ';' || c == '\n' || c == '\r') { if (zLen >= 0) applyZ(); zLen = -1; }
    else if (zLen == -2) {}
    else if (zLen < (int8_t)sizeof(zBuf) - 1) zBuf[zLen++] = c;
    else { Serial.println(F("ERR Z too long")); zLen = -2; }
    lastRxMs = millis();
    return;
  }
  if (c >= 'a' && c <= 'z') c = c - 'a' + 'A';
  if (c == '\r' || c == '\n' || c == ' ') return;
  lastRxMs = millis();
  if (c >= '1' && c <= '9') {
    speedLevel = c - '0';
    if (currentDir != 'S') applyDirection(currentDir);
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
    case 'Z': zLen = 0; break;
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
  Serial.print(F("READY rover_motor v3.3 " BOARD " range=")); Serial.print(RANGE_CM); Serial.println(F("cm (F B L R S 1-9 K ? T + - Z)"));
  printPins();
}

void loop() {
  while (Serial.available() > 0) handleChar((char)Serial.read());
  if (currentDir != 'S' && (millis() - lastRxMs) > WATCHDOG_MS) {
    stopMotors();
    Serial.println(F("WATCHDOG stop (no command from Pi)"));
  }
  updateSensors();
}
