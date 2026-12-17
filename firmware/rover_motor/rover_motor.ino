/*
 * BRIGHTLY / ROVER-1 controller  v4.4  (Arduino Mega 2560 + L298N + 3x HC-SR04 + 2x SG90 camera servos)
 * v4.4: D26 reads a DHT22 / AM2302 (white) OR a DHT11 (blue): found by itself (a DHT11 needs a longer start signal
 *       and sends whole degrees). Everything else as v4.3.
 * v4.3: quicker obstacle sense (KK: "the obstacle sensors are so slow"): the front sensor every 90 ms (was 160),
 *       a missing sensor no longer costs 25 ms, the stop distance grows with speed, forward driving slows down
 *       near obstacles, distances to the Pi 10x a second (was 4x). Each distance comes from its last 3
 *       readings (a stray echo is ignored, a missed echo is not "clear"); 45 ms between pings so one sensor
 *       never hears another's echo. V = raw test of each obstacle sensor.
 * v4.2: the new sensors (each one optional: a sensor that is not plugged in is simply left out):
 *       rear HC-SR04 (stops reversing), DHT22 temperature/humidity, MQ-135 smoke/gas, MPU6050 tilt/bump,
 *       battery voltage divider, wheel encoders. Sent once a second as an "E" line.
 * v4.1: servo travel (W): if a servo turns less (or more) than it is told, the console scales its pulses.
 * v4.0: Mega only. New ultrasonic pins (KK's tidy wiring), the two camera servos run here (steady pulses,
 *       limits that protect the camera cable), wheel-speed command M for smooth following.
 * v3.3: collision distances changeable from the console (Z). v3.2: Mega or Uno. v3: 3 ultrasonic sensors.
 *
 * Commands from the Pi (USB serial, 9600 baud).
 *  One character each:
 *   F forward  B backward  L pivot left  R pivot right  S stop  1-9 speed  K keep-alive
 *   ? status (version, pins, distances, servos)   T wheel test (one side at a time)
 *   V obstacle sensor test: each sensor pinged 5 times, raw centimetres ("RAW front idle=LOW 52 51 none 52 52")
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
 *   D <front> <left> <right> <rear>   distances in cm every 0.1 s (-1 = nothing in range / no sensor)
 *   E temp=23.4 hum=51.0 gas=312 batmv=3105 ax=12 ay=-8 az=1003 bump=40 encl=120 encr=118
 *                                     the other sensors once a second; only the ones that answer
 *                                     (temp/hum: DHT22 deg C / %, gas: MQ-135 0-1023 (relative, not ppm),
 *                                     batmv: millivolts AT PIN A0 (the Pi multiplies by the divider),
 *                                     ax ay az: MPU6050 in milli-g, bump: biggest jolt in the last second,
 *                                     encl encr: wheel encoder pulses since the start)
 *   SV pan=<deg> tilt=<deg> on=<0|1>  the camera servos got where they were sent
 *   OBSTACLE ...  it was driving forward and stopped because something is close
 *   BLOCKED ...   a forward command was refused because something is close
 *   OK ..., ERR ..., WATCHDOG ..., READY ..., PINS ..., STATUS ...
 *
 * SAFETY: motors stop by themselves if no character arrives for 0.8 s (the Pi sends K or M while moving),
 * and forward driving stops when something is closer than STOP_CM_FRONT (front sensor) or
 * STOP_CM_SIDE (left/right sensors). Reversing stops when the rear sensor sees closer than STOP_CM_SIDE
 * (only if a rear sensor is fitted: without one, reversing is not protected).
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
 *           REAR  (middle of the back, facing backward):  TRIG -> D24  ECHO -> D25   (optional)
 *   NEW SENSORS (all optional, see docs/PARTS_GUIDE.md section 6-9)
 *           DHT22 / AM2302 (or DHT11, v4.4) data -> D26 (+ -> 5V, - -> GND; a bare 4-pin sensor also needs 10k from data to 5V)
 *           MQ-135 AO -> A1 (VCC -> 5V, GND -> GND; DO not used)
 *           MPU6050 SDA -> D20, SCL -> D21 (VCC -> 5V, GND -> GND)
 *           battery: battery + -> 100k -> A0 -> 33k -> GND (battery - joined to the Mega GND)
 *           wheel encoders: left signal -> D18, right signal -> D19 (VCC -> 5V, GND -> GND)
 *   Free: D2, D13.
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
#include <Wire.h>

#define VERSION "v4.4"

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
const uint8_t US_N = 4;
const uint8_t US_TRIG[US_N] = {3, 22, 11, 24};     // front (middle), left, right, rear (optional)
const uint8_t US_ECHO[US_N] = {4, 23, 12, 25};
const uint8_t US_REAR = 3;
int STOP_CM_FRONT = 25;                     // stop / refuse forward if the front sees closer than this
int STOP_CM_SIDE  = 15;                     // same for the corner sensors (Z command changes both)
// SENSOR RANGE: anything farther than RANGE_CM counts as "clear" (-1). Normal 400 (about 4 m).
// Changed from the console (Drive -> Collision distance) with the Z command; this is only the start value.
int RANGE_CM = 400;
const unsigned long US_TIMEOUT_US = 25000;  // ~4.3 m: how long to wait for an echo
// one sensor at a time, so they don't hear each other: an echo from a wall 5-6 m away comes back after ~32 ms, so a
// shorter gap makes the NEXT sensor hear it and read a wrong, short distance (v4.3 had 30 ms: KK saw wrong readings)
const unsigned long US_GAP_MS = 45;
const unsigned long REPORT_MS = 100;        // distances to the Pi 10 times a second (v4.3; was 4)
// v4.3 (KK: "the obstacle sensors are so slow"): the FRONT sensor is read every other turn (every 90 ms, was 160 ms)
const uint8_t US_ORDER[] = {0, 1, 0, 2, 0, 3};
const uint8_t US_ORDER_N = sizeof(US_ORDER);
// Faster = stop earlier: at full speed the stop distances grow by this much (a robot needs room to stop)
const int STOP_EXTRA_CM_FULL = 20;
// Slow-down zone: closer than (stop distance + SLOW_ZONE_CM) ahead, forward driving is capped at SLOW_PWM
const int SLOW_ZONE_CM = 40;
const uint8_t SLOW_PWM = 120;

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

// ---------------- the other sensors (v4.2) ----------------
const uint8_t PIN_DHT = 26;
const uint8_t PIN_GAS = A1;
const uint8_t PIN_BAT = A0;
const uint8_t PIN_ENC_L = 18, PIN_ENC_R = 19;
const uint8_t MPU_ADDR = 0x68;
const unsigned long SENSOR_REPORT_MS = 1000;
const unsigned long DHT_EVERY_MS = 2500;    // a DHT22 may be read every 2 s at most
const unsigned long MPU_EVERY_MS = 20;
const unsigned long ANALOG_EVERY_MS = 100;
const unsigned long PRESENT_EVERY_MS = 5000; // look again for sensors that were not there
bool dhtOk = false; uint8_t dhtFails = 0; int dhtT10 = 0, dhtH10 = 0;
bool dhtLong = false; uint8_t dhtType = 22;   // v4.4: a DHT11 answers only to an 18 ms start signal (DHT22: either)
unsigned long lastDhtMs = 0;
bool mpuOk = false; int accX = 0, accY = 0, accZ = 0, bumpMg = 0;
unsigned long lastMpuMs = 0, lastMpuLookMs = 0;
bool gasOk = false, batOk = false;
float gasAvg = -1, batAvg = -1;
unsigned long lastAnalogMs = 0, lastPresentMs = 0, lastSensorReportMs = 0;
volatile unsigned long encL = 0, encR = 0;

// ---------------- state ----------------
char currentDir = 'S';                      // F B L R, M (wheel speeds) or S
uint8_t speedLevel = 6;
int wheelL = 0, wheelR = 0;                 // % while currentDir == 'M'
unsigned long lastRxMs = 0;
bool guardOn = true;
int distCm[US_N] = {-1, -1, -1, -1};
uint8_t nearCount[US_N] = {0, 0, 0, 0};     // readings in a row under the limit (2 needed: ignores one-off echoes)
int usHist[US_N][3] = {{-1, -1, -1}, {-1, -1, -1}, {-1, -1, -1}, {-1, -1, -1}};   // last 3 raw readings (v4.3b)
uint8_t usNext = 0;                         // position in US_ORDER
int motorL = 0, motorR = 0;                 // the PWM asked for (before the slow-down zone)
bool slowed = false;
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

void outputMotors(int left, int right) {
  driveSide(PIN_IN1, PIN_IN2, PIN_ENA, left,  INVERT_LEFT);
  driveSide(PIN_IN3, PIN_IN4, PIN_ENB, right, INVERT_RIGHT);
}

int capPwm(int v, int cap) { return v > cap ? cap : (v < -cap ? -cap : v); }

void setMotors(int left, int right) {
  motorL = left; motorR = right;
  if (slowed && left + right > 0) outputMotors(capPwm(left, SLOW_PWM), capPwm(right, SLOW_PWM));
  else outputMotors(left, right);
}

void stopMotors() {
  setMotors(0, 0);
  currentDir = 'S';
  wheelL = wheelR = 0;
}

int extraForSpeed() {                       // 0 cm when slow .. STOP_EXTRA_CM_FULL at full speed
  int a = abs(motorL) > abs(motorR) ? abs(motorL) : abs(motorR);
  if (slowed && a > SLOW_PWM) a = SLOW_PWM;
  if (a <= MIN_PWM) return 0;
  return (int)((long)STOP_EXTRA_CM_FULL * (a - MIN_PWM) / (MAX_PWM - MIN_PWM));
}

int limitFor(uint8_t i) { return (i == 0 ? STOP_CM_FRONT : STOP_CM_SIDE) + extraForSpeed(); }

bool isNear(uint8_t i) {
  // the last 2 readings of this sensor were both closer than its stop distance: one stray echo never stops it
  return nearCount[i] >= 2;
}

void updateSlowZone() {                     // forward + something ahead within the slow-down zone: drive gently
  bool near = false;
  for (uint8_t i = 0; i < 3; i++)
    if (distCm[i] > 0 && distCm[i] < limitFor(i) + SLOW_ZONE_CM) near = true;
  bool want = guardOn && near;
  if (want != slowed) {
    slowed = want;
    if (motorL + motorR > 0) setMotors(motorL, motorR);   // apply the cap (or lift it) now
  }
}

bool forwardBlocked() {
  return guardOn && (isNear(0) || isNear(1) || isNear(2));
}

bool backwardBlocked() {                    // only with a rear sensor (without one it reads -1 = clear)
  return guardOn && isNear(US_REAR);
}

bool movingForward() {
  return currentDir == 'F' || (currentDir == 'M' && wheelL + wheelR > 0);
}

bool movingBackward() {
  return currentDir == 'B' || (currentDir == 'M' && wheelL + wheelR < 0);
}

void printDistances() {
  Serial.print(distCm[0]); Serial.print(' ');
  Serial.print(distCm[1]); Serial.print(' ');
  Serial.print(distCm[2]); Serial.print(' ');
  Serial.println(distCm[3]);
}

uint8_t nearMask() {
  uint8_t m = 0;
  for (uint8_t i = 0; i < US_N; i++) if (isNear(i)) m |= 1 << i;
  return m;
}

void printMask(uint8_t m) {
  const char *names[US_N] = {"front", "left", "right", "rear"};
  for (uint8_t i = 0; i < US_N; i++) {
    if (m & (1 << i)) { Serial.print(names[i]); Serial.print(' '); Serial.print(usHist[i][2]); Serial.print(F("cm ")); }
  }
  Serial.println();
}

void printNearest() { printMask(nearMask()); }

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
  if (l + r < 0 && backwardBlocked()) {
    stopMotors();
    Serial.print(F("BLOCKED backward: ")); printNearest();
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
  if (i == US_REAR && digitalRead(US_ECHO[i]) == HIGH) return -1;   // no rear sensor (pin pulled up): don't wait 25 ms
  // some HC-SR04 copies keep ECHO high for a while after a ping that heard nothing: a new ping is ignored until it
  // drops, so wait for it (at most 30 ms); still high = a wiring fault (the V test shows it)
  unsigned long w0 = micros();
  while (digitalRead(US_ECHO[i]) == HIGH) { if (micros() - w0 > 30000UL) return -1; }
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

int filtered(int a, int b, int c) {
  // the distance shown from the last 3 readings. A MISSED echo (-1: angled or soft surface, a weak sensor) is
  // "no reading", not "far away" (v4.3 counted it as far: a sensor missing 2 of 3 echoes then showed CLEAR - KK):
  // 3 readings = the middle one, 2 = the larger (a stray short echo is ignored), 1 = that one, none = clear (-1)
  int v[3], n = 0;
  if (a > 0) v[n++] = a;
  if (b > 0) v[n++] = b;
  if (c > 0) v[n++] = c;
  if (n == 0) return -1;
  if (n == 1) return v[0];
  if (n == 2) return v[0] > v[1] ? v[0] : v[1];
  int lo = v[0] < v[1] ? v[0] : v[1], hi = v[0] < v[1] ? v[1] : v[0];
  return v[2] < lo ? lo : (v[2] > hi ? hi : v[2]);
}

void sensorTest() {
  // V: each obstacle sensor pinged 5 times on its own (the wheels stop first). One line per sensor:
  // "RAW front idle=LOW 52 51 none 52 52" (none = no echo heard). idle=HIGH on front/left/right = a wiring fault.
  stopMotors();
  const char *names[US_N] = {"front", "left", "right", "rear"};
  for (uint8_t i = 0; i < US_N; i++) {
    Serial.print(F("RAW ")); Serial.print(names[i]);
    Serial.print(digitalRead(US_ECHO[i]) == HIGH ? F(" idle=HIGH") : F(" idle=LOW"));
    for (uint8_t k = 0; k < 5; k++) {
      delay(70);
      int cm = readCm(i);
      Serial.print(' ');
      if (cm > 0) Serial.print(cm); else Serial.print(F("none"));
    }
    Serial.println();
  }
  Serial.println(F("RAW done"));
  lastUsMs = millis();
}

void updateSensors() {
  unsigned long now = millis();
  if (now - lastUsMs >= US_GAP_MS) {
    lastUsMs = now;
    uint8_t i = US_ORDER[usNext];
    usNext = (usNext + 1) % US_ORDER_N;
    int raw = readCm(i);
    usHist[i][0] = usHist[i][1]; usHist[i][1] = usHist[i][2]; usHist[i][2] = raw;
    distCm[i] = filtered(usHist[i][0], usHist[i][1], usHist[i][2]);
    if (raw > 0 && raw < limitFor(i)) { if (nearCount[i] < 250) nearCount[i]++; }
    else nearCount[i] = 0;
    updateSlowZone();
    if ((movingForward() && forwardBlocked()) || (movingBackward() && backwardBlocked())) {
      uint8_t m = nearMask();               // before stopping (the stop distance depends on the speed)
      stopMotors();
      Serial.print(F("OBSTACLE stopped: "));
      printMask(m);
    }
  }
  if (now - lastReportMs >= REPORT_MS) {
    lastReportMs = now;
    Serial.print(F("D "));
    printDistances();
  }
}

// ---------------- the other sensors (v4.2) ----------------
// DHT22: read with interrupts ON (the servo pulses keep running); a bad read fails its checksum and is ignored.
uint16_t dhtWait(uint8_t level, uint16_t maxUs) {     // how long the pin stays at level (0 = too long)
  unsigned long t0 = micros();
  while (digitalRead(PIN_DHT) == level) {
    if (micros() - t0 > maxUs) return 0;
  }
  return (uint16_t)(micros() - t0) + 1;
}

bool dhtRead1() {
  uint8_t d[5] = {0, 0, 0, 0, 0};
  pinMode(PIN_DHT, OUTPUT);
  digitalWrite(PIN_DHT, LOW);
  if (dhtLong) delay(18);                   // start signal: DHT11 at least 18 ms
  else delayMicroseconds(1100);             //               DHT22 at least 1 ms
  pinMode(PIN_DHT, INPUT_PULLUP);
  if (!dhtWait(HIGH, 120)) return false;    // the sensor answers: low 80 us, high 80 us
  if (!dhtWait(LOW, 120)) return false;
  if (!dhtWait(HIGH, 120)) return false;
  for (uint8_t i = 0; i < 40; i++) {
    if (!dhtWait(LOW, 100)) return false;   // 50 us low before each bit
    uint16_t h = dhtWait(HIGH, 120);        // then high: ~27 us = 0, ~70 us = 1
    if (!h) return false;
    d[i / 8] <<= 1;
    if (h > 45) d[i / 8] |= 1;
  }
  if ((uint8_t)(d[0] + d[1] + d[2] + d[3]) != d[4]) return false;
  int h10, t10;
  if (d[0] > 3) {                           // a DHT11: whole % and degrees (newer ones: tenths in bytes 1 and 3)
    h10 = d[0] * 10 + (d[1] <= 9 ? d[1] : 0);
    t10 = (d[2] & 0x7F) * 10 + ((d[3] & 0x7F) <= 9 ? (d[3] & 0x7F) : 0);
    if ((d[2] | d[3]) & 0x80) t10 = -t10;
    dhtType = 11;
  } else {                                  // a DHT22: tenths, 16 bits (humidity up to 100.0 % = 3 in the top byte)
    h10 = ((int)d[0] << 8) | d[1];
    t10 = ((int)(d[2] & 0x7F) << 8) | d[3];
    if (d[2] & 0x80) t10 = -t10;
    dhtType = 22;
  }
  if (h10 > 1000 || t10 < -400 || t10 > 850) return false;
  dhtH10 = h10; dhtT10 = t10;
  return true;
}

bool dhtRead() {
  if (dhtRead1()) return true;
  dhtLong = !dhtLong;                       // no answer: try the other start signal next time (DHT11 <-> DHT22)
  return false;
}

// Is anything connected to this analog pin? A loose pin with the pull-up on reads 1023 at once;
// the battery divider or the MQ-135 hold it lower. Then the pull-up goes off again.
bool analogPresent(uint8_t pin) {
  pinMode(pin, INPUT_PULLUP);
  analogRead(pin);
  int up = analogRead(pin);
  pinMode(pin, INPUT);
  analogRead(pin);
  return up < 1000;
}

bool mpuWrite(uint8_t reg, uint8_t val) {
  Wire.beginTransmission(MPU_ADDR);
  Wire.write(reg); Wire.write(val);
  return Wire.endTransmission() == 0;
}

bool mpuLook() {                            // is an MPU6050 there? wake it up, +-2 g
  Wire.beginTransmission(MPU_ADDR);
  Wire.write(0x75);                         // WHO_AM_I
  if (Wire.endTransmission(false) != 0) return false;
  if (Wire.requestFrom(MPU_ADDR, (uint8_t)1) != 1) return false;
  uint8_t who = Wire.read();
  if (who == 0x00 || who == 0xFF) return false;
  return mpuWrite(0x6B, 0x00) && mpuWrite(0x1C, 0x00);
}

bool mpuRead() {
  Wire.beginTransmission(MPU_ADDR);
  Wire.write(0x3B);                         // ACCEL_XOUT_H
  if (Wire.endTransmission(false) != 0) return false;
  if (Wire.requestFrom(MPU_ADDR, (uint8_t)6) != 6) return false;
  int16_t raw[3];
  for (uint8_t i = 0; i < 3; i++) { uint8_t hi = Wire.read(); uint8_t lo = Wire.read(); raw[i] = (int16_t)((hi << 8) | lo); }
  accX = (int)((long)raw[0] * 1000 / 16384);   // 16384 = 1 g at +-2 g
  accY = (int)((long)raw[1] * 1000 / 16384);
  accZ = (int)((long)raw[2] * 1000 / 16384);
  long m2 = (long)accX * accX + (long)accY * accY + (long)accZ * accZ;
  int jolt = (int)(sqrt((float)m2) - 1000);     // 0 when only gravity pulls
  if (jolt < 0) jolt = -jolt;
  if (jolt > bumpMg) bumpMg = jolt;
  return true;
}

void reportSensors();

void encLeftIsr()  { encL++; }
void encRightIsr() { encR++; }

void sensorsSetup() {
  pinMode(PIN_DHT, INPUT_PULLUP);
  pinMode(PIN_ENC_L, INPUT_PULLUP);
  pinMode(PIN_ENC_R, INPUT_PULLUP);
  attachInterrupt(digitalPinToInterrupt(PIN_ENC_L), encLeftIsr, RISING);
  attachInterrupt(digitalPinToInterrupt(PIN_ENC_R), encRightIsr, RISING);
  Wire.begin();
  Wire.setClock(100000);
#if defined(WIRE_HAS_TIMEOUT)
  Wire.setWireTimeout(3000, true);          // a loose I2C wire can never freeze the motors' Arduino
#endif
  mpuOk = mpuLook();
  gasOk = analogPresent(PIN_GAS);
  batOk = analogPresent(PIN_BAT);
  lastDhtMs = millis() - DHT_EVERY_MS + 1500;   // the DHT22 needs a second after power-on
}

void sensorsTick() {
  unsigned long now = millis();
  if (now - lastPresentMs >= PRESENT_EVERY_MS) {   // plugged in (or out) while running
    lastPresentMs = now;
    gasOk = analogPresent(PIN_GAS);
    batOk = analogPresent(PIN_BAT);
    if (!gasOk) gasAvg = -1;
    if (!batOk) batAvg = -1;
    if (!mpuOk && now - lastMpuLookMs >= PRESENT_EVERY_MS) { lastMpuLookMs = now; mpuOk = mpuLook(); }
  }
  if (now - lastAnalogMs >= ANALOG_EVERY_MS) {
    lastAnalogMs = now;
    if (gasOk) { int g = analogRead(PIN_GAS); gasAvg = gasAvg < 0 ? g : gasAvg * 0.8 + g * 0.2; }
    if (batOk) { analogRead(PIN_BAT); int b = analogRead(PIN_BAT); batAvg = batAvg < 0 ? b : batAvg * 0.9 + b * 0.1; }
  }
  if (mpuOk && now - lastMpuMs >= MPU_EVERY_MS) {
    lastMpuMs = now;
    if (!mpuRead()) { mpuOk = false; lastMpuLookMs = now; }
  }
  if (now - lastDhtMs >= (dhtOk || dhtFails < 3 ? DHT_EVERY_MS : 10000UL)) {   // missing: try every 10 s
    lastDhtMs = now;
    if (dhtRead()) { dhtOk = true; dhtFails = 0; }
    else if (dhtFails < 250 && ++dhtFails >= 3) dhtOk = false;
    lastUsMs = millis();                    // the next ultrasonic reading waits its turn
  }
  if (now - lastSensorReportMs >= SENSOR_REPORT_MS) {
    lastSensorReportMs = now;
    reportSensors();
  }
}

void printTenths(int v10) {
  if (v10 < 0) { Serial.print('-'); v10 = -v10; }
  Serial.print(v10 / 10); Serial.print('.'); Serial.print(v10 % 10);
}

void reportSensors() {
  noInterrupts();
  unsigned long l = encL, r = encR;
  interrupts();
  Serial.print('E');
  if (dhtOk) { Serial.print(F(" temp=")); printTenths(dhtT10); Serial.print(F(" hum=")); printTenths(dhtH10); }
  if (gasOk && gasAvg >= 0) { Serial.print(F(" gas=")); Serial.print((int)(gasAvg + 0.5)); }
  if (batOk && batAvg >= 0) { Serial.print(F(" batmv=")); Serial.print((long)(batAvg * 5000.0 / 1023.0 + 0.5)); }
  if (mpuOk) {
    Serial.print(F(" ax=")); Serial.print(accX); Serial.print(F(" ay=")); Serial.print(accY);
    Serial.print(F(" az=")); Serial.print(accZ); Serial.print(F(" bump=")); Serial.print(bumpMg);
    bumpMg = 0;
  }
  if (l || r) { Serial.print(F(" encl=")); Serial.print(l); Serial.print(F(" encr=")); Serial.print(r); }
  Serial.println();
}

void printSensorList() {
  Serial.print(F(" sensors="));
  bool any = false;
  if (distCm[US_REAR] > 0) { Serial.print(F("rear,")); any = true; }
  if (dhtOk) { Serial.print(dhtType == 11 ? F("dht11,") : F("dht22,")); any = true; }
  if (gasOk) { Serial.print(F("mq135,")); any = true; }
  if (batOk) { Serial.print(F("battery,")); any = true; }
  if (mpuOk) { Serial.print(F("mpu6050,")); any = true; }
  if (encL || encR) { Serial.print(F("encoders,")); any = true; }
  if (!any) Serial.print(F("none"));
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
  Serial.print(F(" rear=")); Serial.print(US_TRIG[3]); Serial.print('/'); Serial.print(US_ECHO[3]);
  Serial.print(F(" SERVO pan=")); Serial.print(PIN_PAN); Serial.print(F(" tilt=")); Serial.print(PIN_TILT);
  Serial.print(F(" DHT=")); Serial.print(PIN_DHT); Serial.print(F(" GAS=A1 BAT=A0 I2C=20/21 ENC=18/19"));
  Serial.println();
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
  printSensorList();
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
      for (uint8_t i = 0; i < US_N; i++) nearCount[i] = 0;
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
    case 'B':
      if (backwardBlocked()) { stopMotors(); Serial.print(F("BLOCKED backward: ")); printNearest(); break; }
      applyDirection(c); Serial.println(F("OK B"));
      break;
    case 'L': case 'R':
      applyDirection(c); Serial.print(F("OK ")); Serial.println(c);
      break;
    case 'S': stopMotors(); Serial.println(F("OK S")); break;
    case 'K': break;
    case '?': printStatus(); break;
    case 'T': wheelTest(); break;
    case 'V': sensorTest(); break;
    case '+': guardOn = true;  Serial.println(F("OK guard on")); break;
    case '-': guardOn = false; Serial.println(F("OK guard off")); break;
    case 'X': servosRelax(); Serial.println(F("OK servos relaxed")); break;
    default:  Serial.print(F("ERR unknown ")); Serial.println(c);
  }
}

void setup() {
  pinMode(PIN_ENA, OUTPUT); pinMode(PIN_IN1, OUTPUT); pinMode(PIN_IN2, OUTPUT);
  pinMode(PIN_ENB, OUTPUT); pinMode(PIN_IN3, OUTPUT); pinMode(PIN_IN4, OUTPUT);
  for (uint8_t i = 0; i < US_N; i++) { pinMode(US_TRIG[i], OUTPUT); digitalWrite(US_TRIG[i], LOW); pinMode(US_ECHO[i], INPUT); }
  pinMode(US_ECHO[US_REAR], INPUT_PULLUP);  // no rear sensor plugged in: the pin stays high = "nothing near"
  stopMotors();
  Serial.begin(9600);
  lastRxMs = millis();
  Serial.print(F("READY rover_motor " VERSION " mega range=")); Serial.print(RANGE_CM);
  Serial.println(F("cm (F B L R S 1-9 K ? T V + - X Z M Y P U W)"));
  printPins();
  sensorsSetup();
}

void loop() {
  while (Serial.available() > 0) handleChar((char)Serial.read());
  if (cmdKind && millis() - cmdStartMs > CMD_TIMEOUT_MS) cmdKind = 0;   // half command never finished
  if (currentDir != 'S' && (millis() - lastRxMs) > WATCHDOG_MS) {
    stopMotors();
    Serial.println(F("WATCHDOG stop (no command from Pi)"));
  }
  updateSensors();
  sensorsTick();
  servoTick();
}
