#define __AVR_ATmega2560__ 1
#include "Arduino.h"
#include "Wire.h"
unsigned long g_ms = 0, g_us = 0; int g_pin[80]; int g_mode[80]; int g_pwm[80]; long g_echo_us[80]; int g_analog[80]; S_ Serial;
bool g_dht_present = false; uint8_t g_dht_bytes[5]; unsigned long g_dht_release = 0; void (*g_isr[80])();
bool g_dht11 = false; unsigned long g_dht_low = 0;
bool g_mpu_present = false; int g_acc[3] = {0, 0, 16384}; int g_mpu_regs_written = 0; Wire_ Wire;
void dhtSet(int h10, int t10, bool badSum = false) {
  int ta = t10 < 0 ? -t10 : t10;
  g_dht_bytes[0] = h10 >> 8; g_dht_bytes[1] = h10 & 0xFF; g_dht_bytes[2] = ((ta >> 8) & 0x7F) | (t10 < 0 ? 0x80 : 0); g_dht_bytes[3] = ta & 0xFF;
  g_dht_bytes[4] = (uint8_t)(g_dht_bytes[0] + g_dht_bytes[1] + g_dht_bytes[2] + g_dht_bytes[3] + (badSum ? 1 : 0));
}
#include "../../../firmware/rover_motor/rover_motor.ino"
#include <cassert>
int fails = 0;
#define CHECK(cond, msg) do { if (cond) printf("ok   %s\n", msg); else { printf("FAIL %s\n", msg); fails++; } } while (0)
void send(const char *s) { while (*s) Serial.in.push_back(*s++); }
void run(unsigned long ms) { for (unsigned long t = 0; t < ms; t += 2) { g_ms += 2; loop(); } }
std::string take() { std::string o = Serial.out; Serial.out.clear(); return o; }
bool has(const std::string &o, const char *s) { return o.find(s) != std::string::npos; }
int usFor(float a) { return 500 + (int)(a * 1900 / 180.0 + 0.5); }
int main() {
  for (int i = 0; i < 80; i++) { g_echo_us[i] = 0; g_analog[i] = -1; }   // all clear, nothing on the analog pins
  setup(); run(50);
  std::string o = take();
  CHECK(has(o, "READY rover_motor v4.4 mega range=400cm"), "READY v4.4 mega");
  CHECK(has(o, "US front=3/4 left=22/23 right=11/12 rear=24/25 SERVO pan=30 tilt=31 DHT=26"), "pins reported (with the rear sensor + DHT)");
  // servos stay off until set up
  send("P30;"); run(20); o = take();
  CHECK(has(o, "ERR P servos are not set up yet"), "P before Y refused");
  CHECK(!panServo.attached() && !tiltServo.attached(), "servos off before Y");
  // set up: centre 90, limit 90, dir 1, mark 90, dir 1, range 90, speed 180, start 0,0
  send("Y90,90,1,90,1,90,180,0,0;"); run(20); o = take();
  CHECK(has(o, "OK servos pan centre=90 limit=90 dir=1 tilt mark=90 range=90 dir=1 speed=180"), "Y accepted");
  CHECK(panServo.attached() && tiltServo.attached(), "servos attached after Y");
  CHECK(panServo.firstPulseAfterAttach == usFor(90) && tiltServo.firstPulseAfterAttach == usFor(90), "first pulse = start position (no jump)");
  CHECK(has(o, "SV pan=0 tilt=0 on=1"), "SV report after Y");
  // pan beyond the limit is clamped
  send("P-150;"); run(2000); o = take();
  CHECK(has(o, "SV pan=-90 tilt=0 on=1"), "pan -150 clamped to -90");
  CHECK(panServo.us == usFor(0), "pan pulse at servo angle 0");
  // the move took time (180 deg/s for 90 deg = 0.5 s): check intermediate pulses exist
  CHECK(panServo.log.size() > 20, "pan moved in small steps");
  // tilt below the mark is impossible
  send("U-40;"); run(500); o = take();
  CHECK(tiltServo.us == usFor(90), "tilt -40 stays at the mark");
  send("U200;"); run(2000); o = take();
  CHECK(has(o, "tilt=90"), "tilt 200 clamped to 90 above the mark");
  CHECK(tiltServo.us == usFor(180), "tilt pulse at servo angle 180");
  bool belowMark = false; for (int v : tiltServo.log) if (v < usFor(90)) belowMark = true;
  CHECK(!belowMark, "tilt never went below the mark");
  // tilt dir -1: up = decreasing angle; still never below the mark
  send("U0;"); run(1500); take();
  send("Y90,60,-1,100,-1,80,300;"); run(20); o = take();
  CHECK(has(o, "OK servos pan centre=90 limit=60 dir=-1 tilt mark=100 range=80 dir=-1 speed=300"), "Y reconfig while on");
  run(1500); o = take();
  tiltServo.log.clear();
  send("U50;"); run(1000); o = take();
  CHECK(tiltServo.us == usFor(50), "dir -1: 50 up from mark 100 = servo angle 50");
  send("U-90;"); run(1000);
  bool over = false; for (int v : tiltServo.log) if (v > usFor(100)) over = true;
  CHECK(!over && tiltServo.us == usFor(100), "dir -1: never past the mark (angle 100)");
  send("P80;"); run(1000); o = take();
  CHECK(panServo.us == usFor(30), "pan 80 clamped to limit 60, dir -1 -> angle 30");
  // malformed commands
  send("P--3;"); run(10); o = take(); CHECK(has(o, "ERR P"), "malformed P refused");
  send("Y90,90,2,90,1,90,180;"); run(10); o = take(); CHECK(has(o, "ERR Y"), "bad dir refused");
  send("Z0,15,400;"); run(10); o = take(); CHECK(has(o, "ERR Z"), "Z 0 refused");
  send("Z25,15,400;"); run(10); o = take(); CHECK(has(o, "OK limits front=25 side=15 range=400"), "Z ok");
  // a lost ';' can't swallow S
  send("F"); run(10); take();
  CHECK(currentDir == 'F', "driving F");
  send("P30S"); run(10); o = take();
  CHECK(currentDir == 'S' && has(o, "OK S"), "half P then S: S still stops");
  // M wheel speeds
  send("M50,30;"); run(10); o = take();
  CHECK(currentDir == 'M' && g_pwm[PIN_ENA] == percentToPwm(50) && g_pwm[PIN_ENB] == percentToPwm(30), "M sets both wheel speeds");
  CHECK(o.find("OK") == std::string::npos, "M is silent");
  send("5"); run(10); o = take();
  CHECK(currentDir == 'M', "speed digit while M keeps moving");
  // watchdog: nothing for 0.8 s
  run(900); o = take();
  CHECK(currentDir == 'S' && has(o, "WATCHDOG"), "watchdog stops M");
  // keep-alive with K keeps M going
  send("M40,40;"); run(10);
  for (int i = 0; i < 8; i++) { send("K"); run(250); }
  CHECK(currentDir == 'M', "K keeps M alive");
  // obstacle in front while M forward -> stop
  g_echo_us[4] = 10 * 58;   // front echo pin 4: 10 cm
  run(400); o = take();
  CHECK(currentDir == 'S' && has(o, "OBSTACLE stopped: front 10cm"), "front obstacle stops M forward (new front pins 3/4)");
  send("M40,40;"); run(10); o = take();
  CHECK(currentDir == 'S' && has(o, "BLOCKED forward"), "M forward refused when blocked");
  send("M-40,-40;"); run(10); o = take();
  CHECK(currentDir == 'M', "M backward allowed when front blocked");
  send("S"); run(10); take();
  send("M-40,40;"); run(10); CHECK(currentDir == 'M', "M pivot allowed when front blocked");
  send("S"); run(10); take();
  g_echo_us[4] = 0;
  g_echo_us[23] = 8 * 58;   // left echo pin 23: 8 cm
  run(700); send("F"); run(10); o = take();
  CHECK(has(o, "BLOCKED forward: left 8cm"), "left sensor on 22/23");
  g_echo_us[23] = 0; g_echo_us[12] = 9 * 58; run(700); send("F"); run(10); o = take();
  CHECK(has(o, "BLOCKED forward: right 9cm"), "right sensor on 11/12");
  g_echo_us[12] = 0; run(400); take();
  // relax
  send("X"); run(10); o = take();
  CHECK(!panServo.attached() && !tiltServo.attached() && has(o, "OK servos relaxed"), "X relaxes");
  int before = tiltServo.attaches;
  send("U10;"); run(1000); o = take();
  CHECK(tiltServo.attached() && tiltServo.attaches == before + 1, "U after X re-attaches");
  // status
  send("?"); run(10); o = take();
  CHECK(has(o, "STATUS v4.4 mega") && has(o, "servos=on") && has(o, "travel=1900/1900"), "status shows servos + travel");
  // W: servo travel (v4.1). The middle (1450 us) never moves; wider travel = bigger real angles; pulses clamped 400..2700
  send("Y90,90,1,90,1,90,600,0,0;"); run(400); take();
  send("P0;"); run(800); take();
  CHECK(panServo.us == 1450, "front = 1450 us with the normal travel");
  send("W2300,1500;"); run(10); o = take();
  CHECK(has(o, "OK travel pan=2300 tilt=1500"), "W accepted");
  CHECK(panServo.us == 1450, "W: the front stays at 1450 us");
  send("P45;"); run(800); take();
  CHECK(panServo.us == 1450 + (int)(45 * 2300 / 180.0 + 0.5), "W: pan 45 uses the wider travel");
  send("P-90;"); run(800); take();
  CHECK(panServo.us == 400, "W: pan -90 with very wide travel is clamped to 400 us");
  send("U30;"); run(800); take();
  CHECK(tiltServo.us == 1450 + (int)(30 * 1500 / 180.0 + 0.5), "W: tilt 30 uses its own travel");
  send("U-20;"); run(800); take();
  CHECK(tiltServo.us == 1450, "W: tilt still never below the mark");
  send("W900,1900;"); run(10); o = take(); CHECK(has(o, "ERR W"), "W below 1000 refused");
  send("W1900;"); run(10); o = take(); CHECK(has(o, "ERR W"), "W with one number refused");
  send("W1900,1900;"); run(10); take();
  send("P30;"); run(800); take();
  CHECK(panServo.us == usFor(120), "back to normal travel = the v4.0 pulses");
  // half command timeout
  send("P1"); run(400); send("2"); run(10); o = take();
  CHECK(has(o, "OK speed 2"), "half command times out, digit is a speed again");
  // ───── v4.2: the new sensors ─────
  run(1100); o = take();
  CHECK(has(o, "D -1 -1 -1 -1"), "D line has 4 distances (rear = -1 without a sensor)");
  CHECK(has(o, "E\n") && !has(o, "temp=") && !has(o, "gas=") && !has(o, "batmv=") && !has(o, "ax=") && !has(o, "encl="),
        "E line without sensors: nothing made up (floating pins are left out)");
  // rear sensor: protects reversing
  g_echo_us[25] = 10 * 58; run(700); take();
  send("B"); run(10); o = take();
  CHECK(currentDir == 'S' && has(o, "BLOCKED backward: rear 10cm"), "B refused when the rear sensor sees 10 cm");
  send("M-40,-40;"); run(10); o = take();
  CHECK(currentDir == 'S' && has(o, "BLOCKED backward"), "M backward refused when the rear is blocked");
  send("F"); run(10); o = take(); CHECK(currentDir == 'F', "forward still allowed with the rear blocked");
  send("S"); run(10); take();
  g_echo_us[25] = 0; run(400); take();
  send("B"); run(10); take(); CHECK(currentDir == 'B', "B allowed when the rear is clear");
  g_echo_us[25] = 12 * 58; for (int i = 0; i < 4; i++) { send("K"); run(200); } o = take();
  CHECK(currentDir == 'S' && has(o, "OBSTACLE stopped: rear 12cm"), "reversing stops when something comes close behind");
  g_echo_us[25] = 0; run(400); o = take();
  // DHT22
  dhtSet(551, 234); g_dht_present = true; run(3000); o = take();
  CHECK(has(o, " temp=23.4 hum=55.1"), "DHT22 23.4 C 55.1 % read (interrupts on, checksum OK)");
  dhtSet(480, -52); run(3600); o = take();        // a read (every 2.5 s) and a report line after it
  CHECK(has(o, " temp=-5.2 hum=48.0"), "DHT22 below zero");
  dhtSet(480, 300, true); run(3600); o = take();
  CHECK(has(o, " temp=-5.2"), "a bad checksum is ignored (the last good value stays)");
  send("?"); run(10); o = take();
  CHECK(has(o, "dht22,"), "DHT22 named in the sensor list");
  // v4.4: a DHT11 (KK's blue one) on the same pin: needs the long start signal, sends whole numbers
  g_dht11 = true; g_dht_bytes[0] = 61; g_dht_bytes[1] = 0; g_dht_bytes[2] = 27; g_dht_bytes[3] = 3;
  g_dht_bytes[4] = (uint8_t)(61 + 0 + 27 + 3); run(9000); o = take();
  CHECK(has(o, " temp=27.3 hum=61.0"), "DHT11 found by itself (18 ms start), 27.3 C 61 %");
  send("?"); run(10); o = take();
  CHECK(has(o, "dht11,"), "DHT11 named in the sensor list");
  g_dht11 = false; dhtSet(551, 234); run(9000); o = take();
  CHECK(has(o, " temp=23.4 hum=55.1"), "back to a DHT22: read again");
  g_dht_present = false; run(8000); o = take();
  std::string last = o.substr(o.rfind("E"));
  CHECK(!has(last, "temp="), "DHT22 unplugged: left out after 3 failed reads");
  // analog: MQ-135 and the battery divider
  g_analog[A1] = 300; g_analog[A0] = 650; run(6000); o = take(); last = o.substr(o.rfind("E"));
  CHECK(has(last, " gas=300"), "MQ-135 on A1 found and read");
  CHECK(has(last, " batmv=3177"), "battery divider on A0: millivolts at the pin");
  g_analog[A1] = -1; run(6000); o = take(); last = o.substr(o.rfind("E"));
  CHECK(!has(last, "gas=") && has(last, "batmv="), "MQ-135 unplugged: left out, the battery stays");
  // MPU6050 (found later: looked for every 5 s)
  g_mpu_present = true; run(6000); o = take(); last = o.substr(o.rfind("E"));
  CHECK(has(last, " ax=0 ay=0 az=1000 bump=0"), "MPU6050 found: 1 g down, no jolt");
  g_acc[0] = 16384; run(40); g_acc[0] = 0; run(1100); o = take();
  CHECK(has(o, "bump=414"), "a jolt is reported as bump (milli-g)");
  run(1100); o = take(); last = o.substr(o.rfind("E"));
  CHECK(has(last, "bump=0"), "bump resets after the report");
  g_acc[0] = 11585; g_acc[2] = 11585; run(1100); o = take(); last = o.substr(o.rfind("E"));
  CHECK(has(last, " ax=707") && has(last, " az=707"), "tilted 45 degrees: ax = az = 707 mg");
  g_mpu_present = false; run(1100); o = take(); last = o.substr(o.rfind("E"));
  CHECK(!has(last, "ax="), "MPU6050 unplugged: left out");
  // wheel encoders
  for (int i = 0; i < 5; i++) g_isr[18]();
  for (int i = 0; i < 7; i++) g_isr[19]();
  run(1100); o = take(); last = o.substr(o.rfind("E"));
  CHECK(has(last, " encl=5 encr=7"), "wheel encoder pulses counted (D18 / D19 interrupts)");
  send("?"); run(10); o = take();
  CHECK(has(o, "sensors=") && has(o, "battery,") && has(o, "encoders,"), "status lists the sensors that answer");
  // the motors still stop by themselves while sensors are read
  send("F"); run(10); run(900); o = take();
  CHECK(currentDir == 'S' && has(o, "WATCHDOG"), "watchdog still works with all the sensor reading");
  // ───── v4.3: quicker obstacle sense ─────
  for (int i = 0; i < 80; i++) g_echo_us[i] = 0;
  g_pin[25] = 0; run(400); take();
  // the front reacts fast: from "something at 15 cm" to stopped
  send("5F"); run(20);
  g_echo_us[4] = 15 * 58; unsigned long t0 = g_ms;
  while (currentDir != 'S' && g_ms - t0 < 1000) run(2);
  o = take();
  printf("     (front stop took %lu ms)\n", g_ms - t0);
  CHECK(currentDir == 'S' && g_ms - t0 <= 200 && has(o, "OBSTACLE stopped: front"), "front obstacle stops within 200 ms (was up to ~350)");
  g_echo_us[4] = 0; run(400); take();
  // one stray echo (a single wrong short reading) neither stops it nor shows up in the distances
  send("5F"); run(20);
  while (US_ORDER[usNext] != 0) run(2);         // the front is next
  g_echo_us[4] = 12 * 58;
  while (US_ORDER[usNext] == 0) run(2);         // ...read once (12 cm)
  g_echo_us[4] = 0;
  send("K"); run(300); o = take();
  CHECK(currentDir == 'F' && !has(o, "OBSTACLE"), "one stray 12 cm echo: keeps going (2 close readings needed to stop)");
  send("K"); run(400); o = take();
  CHECK(o.rfind("D 12 ") == std::string::npos || o.rfind("D -1 ") > o.rfind("D 12 "), "the stray reading is gone again a moment later");
  send("S"); run(20); run(400); take();
  // KK: "straight dead saying clear": a sensor that misses some echoes (angled / soft surface) must still show
  // the obstacle, not "clear". The front hears its echo only every other ping here.
  { int k = 0; uint8_t last = usNext; unsigned long tm = g_ms;
    g_echo_us[4] = 70 * 58;
    while (g_ms - tm < 1500) { run(2); if (usNext != last) { if (US_ORDER[usNext] == 0) g_echo_us[4] = (k++ % 2) ? 70 * 58 : 0; last = usNext; } }
    o = take(); }
  { size_t q = o.rfind("D "); std::string lastD = o.substr(q, o.find('\n', q) - q);
    CHECK(has(lastD, "D 70 "), "front hears only every other echo: still shows 70 cm, not clear"); }
  g_echo_us[4] = 0; run(600); take();
  // V: raw test of each sensor
  g_echo_us[4] = 52 * 58; g_echo_us[12] = 0; g_pin[25] = 1;
  send("V"); run(10); o = take();
  CHECK(has(o, "RAW front idle=LOW 52 52 52 52 52") && has(o, "RAW right idle=LOW none none none none none")
        && has(o, "RAW rear idle=HIGH none") && has(o, "RAW done"), "V: raw readings per sensor (none = no echo)");
  g_echo_us[4] = 0; g_pin[25] = 0; run(400); take();
  // slow-down zone: full speed, something 60 cm ahead -> the wheels are capped, then back to full when clear
  send("9F"); run(30);
  CHECK(g_pwm[5] == 255 && g_pwm[10] == 255, "full speed forward when the way is clear");
  g_echo_us[4] = 60 * 58; run(300);
  CHECK(currentDir == 'F' && g_pwm[5] == SLOW_PWM && g_pwm[10] == SLOW_PWM, "something 60 cm ahead: drives gently (slow-down zone)");
  g_echo_us[4] = 0; send("K"); run(300);
  CHECK(currentDir == 'F' && g_pwm[5] == 255, "clear again: full speed again");
  send("S"); run(20); take();
  // a normal case (2 readings needed): 26 cm ahead at speed 5
  send("5F"); run(20); g_echo_us[4] = 26 * 58; t0 = g_ms;
  while (currentDir != 'S' && g_ms - t0 < 1000) run(2);
  printf("     (26 cm, two readings: stop took %lu ms)\n", g_ms - t0);
  CHECK(currentDir == 'S' && g_ms - t0 <= 200, "26 cm ahead at speed 5 (slowed down first, then stop distance 25 + 3): stops within 200 ms");
  g_echo_us[4] = 0; run(400); take();
  // faster = stops earlier, slower = can come closer
  send("1F"); run(20); g_echo_us[4] = 27 * 58; run(300); o = take();
  CHECK(currentDir == 'F', "slowest speed: 27 cm ahead (stop distance 25) keeps going");
  send("S"); run(20); g_echo_us[4] = 0; run(400); take();
  send("9F"); run(20);
  CHECK(limitFor(0) == STOP_CM_FRONT + STOP_EXTRA_CM_FULL, "full speed: the front stop distance grows by 20 cm");
  send("S"); run(20); take();
  // a sensor that isn't plugged in (pin pulled up) is skipped at once
  g_pin[25] = 1; g_echo_us[25] = 10 * 58; run(400);
  CHECK(distCm[3] == -1, "no rear sensor (pin high): read as clear without waiting");
  g_pin[25] = 0; g_echo_us[25] = 0; run(400); take();
  // distances reach the Pi 10 times a second
  run(1000); o = take(); int dlines = 0; for (size_t q = 0; (q = o.find("D ", q)) != std::string::npos; q++) dlines++;
  CHECK(dlines >= 9, "distances sent 10 times a second");
  printf(fails ? "FAILED %d\n" : "ALL OK\n", fails);
  return fails != 0;
}
