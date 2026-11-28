/*
 * BRIGHTLY / ROVER-1 motor controller
 * Board : Arduino Uno OR Arduino Mega 2560 (same pins work on both)
 * Driver: L298N, 4x4 chassis (two left motors on OUT1/OUT2, two right motors on OUT3/OUT4)
 * Link  : USB serial to the Raspberry Pi, 9600 baud (matches rover_brain.py / rover_controller.py)
 *
 * Commands (one character each, same as before so the Pi scripts keep working):
 *   F  forward      B  backward     L  pivot left     R  pivot right     S  stop
 *   1..9  set speed (1 = slowest that still moves, 9 = full)
 *   K  keep-alive: "I'm still here, keep doing what you're doing"
 *   ?  print status (version and pin numbers)
 *   T  wheel test: left fwd, left back, right fwd, right back (1.5 s each, uses current speed)
 *
 * SAFETY: the motors stop by themselves if no character arrives for WATCHDOG_MS.
 * The Pi scripts in this repo send K every ~250 ms while moving, so normal use is unchanged.
 * If the Pi crashes, Wi-Fi drops, or the USB cable comes out, the rover stops within 0.8 s.
 *
 * WIRING (change the numbers below if your wiring differs):
 *   L298N ENA -> D5 (PWM)     IN1 -> D6     IN2 -> D7      (left side)
 *   L298N ENB -> D10 (PWM)    IN3 -> D8     IN4 -> D9      (right side)
 *   Remove the two jumpers on ENA and ENB, or speed control will not work.
 *   L298N GND -> Arduino GND -> battery minus (all grounds joined).
 *   Motor battery -> L298N 12V terminal. Do NOT power motors from the Arduino or the Pi.
 */

// ---------------- configuration ----------------
const uint8_t PIN_ENA = 5;   // left PWM
const uint8_t PIN_IN1 = 6;
const uint8_t PIN_IN2 = 7;
const uint8_t PIN_ENB = 10;  // right PWM
const uint8_t PIN_IN3 = 8;
const uint8_t PIN_IN4 = 9;

// If one side spins the wrong way, flip its flag instead of rewiring.
const bool INVERT_LEFT  = false;
const bool INVERT_RIGHT = false;

const unsigned long WATCHDOG_MS = 800;  // stop if the Pi goes silent this long
const uint8_t MIN_PWM = 90;             // lowest PWM that still turns the wheels; tune on your chassis
const uint8_t MAX_PWM = 255;
const uint8_t TURN_PERCENT = 85;        // pivot turns at 85% of the chosen speed
const unsigned long REVERSE_PAUSE_MS = 60; // brief stop before changing direction (protects gearboxes)

// ---------------- state ----------------
char currentDir = 'S';
uint8_t speedLevel = 6;
unsigned long lastRxMs = 0;

uint8_t levelToPwm(uint8_t level) {
  if (level < 1) level = 1;
  if (level > 9) level = 9;
  return MIN_PWM + (uint16_t)(MAX_PWM - MIN_PWM) * (level - 1) / 8;
}

// speed: -255..255, sign = direction
void driveSide(uint8_t pinA, uint8_t pinB, uint8_t pinPwm, int speed, bool invert) {
  if (invert) speed = -speed;
  if (speed > 0) {
    digitalWrite(pinA, HIGH); digitalWrite(pinB, LOW);
  } else if (speed < 0) {
    digitalWrite(pinA, LOW);  digitalWrite(pinB, HIGH);
  } else {
    digitalWrite(pinA, LOW);  digitalWrite(pinB, LOW);
  }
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

void applyDirection(char dir) {
  int pwm = levelToPwm(speedLevel);
  int turn = (int)((long)pwm * TURN_PERCENT / 100);
  if (turn < MIN_PWM) turn = MIN_PWM;

  // Changing between non-stop directions: pause briefly so motors don't slam into reverse.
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

void printPins() {
  Serial.print(F("PINS ENA=")); Serial.print(PIN_ENA);
  Serial.print(F(" IN1=")); Serial.print(PIN_IN1);
  Serial.print(F(" IN2=")); Serial.print(PIN_IN2);
  Serial.print(F(" ENB=")); Serial.print(PIN_ENB);
  Serial.print(F(" IN3=")); Serial.print(PIN_IN3);
  Serial.print(F(" IN4=")); Serial.println(PIN_IN4);
}

void printStatus() {
  Serial.print(F("STATUS dir=")); Serial.print(currentDir);
  Serial.print(F(" speed=")); Serial.print(speedLevel);
  Serial.print(F(" pwm=")); Serial.print(levelToPwm(speedLevel));
  Serial.print(F(" watchdog_ms=")); Serial.println(WATCHDOG_MS);
  printPins();
}


// One side at a time, so you can see exactly which wheel does what.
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
  while (Serial.available() > 0) Serial.read();  // drop keep-alives that arrived meanwhile
  lastRxMs = millis();
}

void handleChar(char c) {
  if (c >= 'a' && c <= 'z') c = c - 'a' + 'A';
  if (c == '\r' || c == '\n' || c == ' ') return;  // ignore line endings from serial monitor

  lastRxMs = millis();

  if (c >= '1' && c <= '9') {
    speedLevel = c - '0';
    if (currentDir != 'S') applyDirection(currentDir);  // apply new speed right away
    Serial.print(F("OK speed ")); Serial.println(speedLevel);
    return;
  }
  switch (c) {
    case 'F': case 'B': case 'L': case 'R':
      applyDirection(c);
      Serial.print(F("OK ")); Serial.println(c);
      break;
    case 'S':
      stopMotors();
      Serial.println(F("OK S"));
      break;
    case 'K':
      break;  // keep-alive: lastRxMs already refreshed; stay quiet to keep the line clean
    case '?':
      printStatus();
      break;
    case 'T':
      wheelTest();
      break;
    default:
      Serial.print(F("ERR unknown ")); Serial.println(c);
  }
}

void setup() {
  pinMode(PIN_ENA, OUTPUT); pinMode(PIN_IN1, OUTPUT); pinMode(PIN_IN2, OUTPUT);
  pinMode(PIN_ENB, OUTPUT); pinMode(PIN_IN3, OUTPUT); pinMode(PIN_IN4, OUTPUT);
  stopMotors();
  Serial.begin(9600);
  lastRxMs = millis();
  Serial.println(F("READY rover_motor v2 (F B L R S 1-9 K ? T)"));
  printPins();
}

void loop() {
  while (Serial.available() > 0) {
    handleChar((char)Serial.read());
  }
  if (currentDir != 'S' && (millis() - lastRxMs) > WATCHDOG_MS) {
    stopMotors();
    Serial.println(F("WATCHDOG stop (no command from Pi)"));
  }
}
