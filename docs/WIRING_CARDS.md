# Wiring cards: one part at a time

One short card per part: **which wire goes to which pin**, nothing else. For *why*, *where on the robot* and *how to
test*, follow the **§** link into [PARTS_GUIDE.md](PARTS_GUIDE.md). Pins checked against sketch `firmware/rover_motor`
**v4.4** and the Pi programs (2026-12-18).

**Before wiring:** robot off (Pi unplugged, battery switch off). **Every GND must meet:** the Mega's GND, the battery's
minus and the servo supply's minus are joined.

| # | Part | Goes to | Status |
|---|---|---|---|
| [1](#1-front-ultrasonic-hc-sr04) | Front ultrasonic | Mega | working |
| [2](#2-left-ultrasonic-hc-sr04) | Left ultrasonic | Mega | working |
| [3](#3-right-ultrasonic-hc-sr04) | Right ultrasonic | Mega | working |
| [4](#4-rear-ultrasonic-hc-sr04) | Rear ultrasonic | Mega | optional |
| [5](#5-l298n-motor-driver) | L298N motor driver | Mega + battery + motors | working |
| [6](#6-pan-servo-lower-leftright) | Pan servo (lower) | Mega + own 5 V | working |
| [7](#7-tilt-servo-upper-updown) | Tilt servo (upper) | Mega + own 5 V | working |
| [8](#8-mpu-6050-gy-521-tilt--bumps) | MPU-6050 | Mega | software ready |
| [9](#9-dht22-white-temperature--humidity) | DHT22 (or DHT11) | Mega | software ready |
| [10](#10-mq-135-smoke--gas) | MQ-135 | Mega | software ready |
| [11](#11-battery-voltage-divider) | Battery divider | Mega | software ready |
| [12](#12-wheel-encoders) | Wheel encoders | Mega | software ready |
| [13](#13-oled-face) | OLED face | Pi | working |
| [14](#14-gps-neo-6m--gy-gps6mv2) | GPS NEO-6M | Pi | software ready |
| [15](#15-bmp280-purple-33-v-only) | BMP280 | Pi | **no software yet** |
| [16](#16-usb-plugs-on-the-pi) | Mega, Coral, mic, camera, power | Pi USB / slots | working |
| [17](#17-microsd-module) | microSD module | (keep in the box) | no software |

---

## 1. Front ultrasonic (HC-SR04)
| Sensor pin | → Mega |
|---|---|
| VCC | 5V |
| TRIG | **D3** |
| ECHO | **D4** |
| GND | GND |

Middle of the front, facing straight ahead, 10–20 cm above the floor. More: PARTS_GUIDE §1.

## 2. Left ultrasonic (HC-SR04)
| Sensor pin | → Mega |
|---|---|
| VCC | 5V |
| TRIG | **D22** |
| ECHO | **D23** |
| GND | GND |

Front-left corner, turned about 30° outward. More: §1.

## 3. Right ultrasonic (HC-SR04)
| Sensor pin | → Mega |
|---|---|
| VCC | 5V |
| TRIG | **D11** |
| ECHO | **D12** |
| GND | GND |

Front-right corner, turned about 30° outward. More: §1.

## 4. Rear ultrasonic (HC-SR04)
| Sensor pin | → Mega |
|---|---|
| VCC | 5V |
| TRIG | **D24** |
| ECHO | **D25** |
| GND | GND |

Middle of the back, facing straight back. Not plugged in = no rear guard, nothing breaks. More: §9b.

## 5. L298N motor driver
| L298N pin | → |
|---|---|
| ENA (take the jumper off) | Mega **D5** |
| IN1 | Mega **D6** |
| IN2 | Mega **D7** |
| IN3 | Mega **D8** |
| IN4 | Mega **D9** |
| ENB (take the jumper off) | Mega **D10** |
| GND | battery **−** *and* a Mega **GND** |
| 12V | battery **+** (through the switch) |
| OUT1 / OUT2 | left motors |
| OUT3 / OUT4 | right motors |
| 5V | **nothing** (never power the Pi or the Mega from it) |

Already wired and driving: this card is for checking. A side turns the wrong way → swap that side's two motor wires.

## 6. Pan servo (lower, left/right)
| Servo wire | → |
|---|---|
| **orange** (signal) | Mega **D30** |
| **red** (+) | **own** 5–5.5 V supply + (buck converter or 4×AA) |
| **brown** (−) | that supply's − **and** a Mega GND |

Never red to the Mega's or the Pi's 5V (the board resets). More + set-up wizard: §10.

## 7. Tilt servo (upper, up/down)
| Servo wire | → |
|---|---|
| **orange** (signal) | Mega **D31** |
| **red** (+) | the same own 5–5.5 V supply + |
| **brown** (−) | that supply's − (already joined to the Mega GND) |

The camera sits on this one. More: §10.

## 8. MPU-6050 (GY-521, tilt + bumps)
| Board pin | → Mega |
|---|---|
| VCC | 5V |
| GND | GND |
| SCL | **D21** |
| SDA | **D20** |
| XDA, XCL, AD0, INT | nothing |

Flat, screwed down in the middle of the chassis, arrow (Y) forward. Not A4/A5 (that is the Uno). More: §7, §13.

## 9. DHT22 (white, temperature + humidity)
| Sensor pin | → Mega |
|---|---|
| **+** | 5V |
| **out** | **D26** |
| **−** | GND |

The blue DHT11 is a spare: same pins, **only one** of them on D26. Side of the robot, open air, ≥ 10 cm from heat.
More: §8, §13.

## 10. MQ-135 (smoke / gas)
| Board pin | → Mega |
|---|---|
| VCC | 5V |
| GND | GND |
| **AO** (analog out) | **A1** |
| DO | nothing |

Top, towards the front, not covered. Warms up 3 min after every start. More: §8.

## 11. Battery voltage divider
| From | Through | To |
|---|---|---|
| battery **+** | **100 kΩ** resistor | Mega **A0** |
| Mega **A0** | **33 kΩ** resistor | Mega **GND** |

Battery − joined to the Mega GND. 13 V on the battery = about 3.2 V on A0 (safe). More: §6.

## 12. Wheel encoders
| Encoder pin | Left encoder → Mega | Right encoder → Mega |
|---|---|---|
| VCC | 5V | 5V |
| GND | GND | GND |
| OUT / D0 | **D18** | **D19** |

More: §9.

## 13. OLED face
| OLED pin | → Pi header pin |
|---|---|
| VCC | **pin 17** (3.3 V) |
| GND | **pin 9** |
| SDA | **pin 3** (GPIO2) |
| SCL | **pin 5** (GPIO3) |

Check the order printed on your OLED (some start with GND). More: §12.

## 14. GPS NEO-6M (GY-GPS6MV2)
| GPS pin | → Pi header pin |
|---|---|
| VCC | **pin 4** (5 V) |
| GND | **pin 6** |
| **TX** | **pin 10** (GPIO15, RX) |
| **RX** | **pin 8** (GPIO14, TX) (optional) |

TX goes to RX: crossed. Header pins must be soldered. Antenna on top, beige side up. Once: `sudo raspi-config` →
Serial Port → login shell **No**, hardware **Yes**. More: §4, §13.

## 15. BMP280 (purple, 3.3 V only)
| Board pin | → Pi header pin |
|---|---|
| VCC | **pin 1** (3.3 V). **Never 5 V** |
| GND | **pin 14** |
| SCL | **pin 5** (shared with the OLED) |
| SDA | **pin 3** (shared with the OLED) |
| CSB | 3.3 V (pin 1 too) |
| SDO | GND |

Two wires on one Pi pin: a 2-into-1 jumper or a small I2C hub. No software yet: ask when it's wired. More: §13.

## 16. USB plugs on the Pi
| Part | → Pi |
|---|---|
| Arduino **Mega** (USB cable) | any USB port (`/dev/ttyUSB0`) |
| Coral TPU | **blue** USB 3 port |
| USB microphone | any free USB port, not next to the hot Coral |
| Pi camera (ribbon cable) | **CSI camera** slot (blue side of the ribbon faces the black Ethernet/USB side) |
| Power | USB-C: official **5.1 V 3 A** supply |
| Fan (if fitted) | pin 4 (5 V) + pin 6 (GND); with the GPS also on pin 4/6, use **pin 2** (5 V) + **pin 20** (GND) |

More: §2, §2b, §3.

## 17. microSD module
Not needed: keep it in the box. Pins kept free if it is ever used on the Mega: MISO **D50**, MOSI **D51**, SCK **D52**,
CS **D53**, VCC 5V, GND. No software. More: §13.

---

## Pin check: what is already taken

**Mega:** D3 D4 D5 D6 D7 D8 D9 D10 D11 D12 · D18 D19 D20 D21 · D22 D23 D24 D25 D26 · D30 D31 · A0 A1.
Free: D2, D13, D27–D29, D32–D49, A2–A15. Kept free: D50–D53. Never: D0, D1 (USB to the Pi).

**Pi header:** pin 1 (3.3 V: BMP280), 3 + 5 (I2C: OLED + BMP280), 4 + 6 (GPS power), 8 + 10 (GPS data), 9 (OLED GND),
14 (BMP280 GND), 17 (3.3 V: OLED). Pi pins are **3.3 V only**: never a 5 V signal on them.
