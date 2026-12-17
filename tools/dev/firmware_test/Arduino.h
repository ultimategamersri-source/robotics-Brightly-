#pragma once
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include <string>
#include <deque>
typedef uint8_t byte; typedef bool boolean;
struct __FlashStringHelper;
#define F(s) (reinterpret_cast<const __FlashStringHelper*>(s))
#include <math.h>
#define OUTPUT 1
#define INPUT 0
#define INPUT_PULLUP 2
#define HIGH 1
#define LOW 0
#define RISING 3
#define A0 54
#define A1 55
extern unsigned long g_ms;
extern unsigned long g_us;     // extra microseconds: busy-wait loops move the clock (each micros()/digitalRead call)
extern int g_pin[80];
extern int g_mode[80];
extern int g_pwm[80];
extern long g_echo_us[80];   // what pulseIn returns per echo pin
extern int g_analog[80];     // what analogRead returns (-1 = nothing connected: the pin floats)
// fake DHT22 on pin 26: present?, the 5 bytes it sends, when the Arduino released the line
extern bool g_dht_present; extern uint8_t g_dht_bytes[5]; extern unsigned long g_dht_release;
extern bool g_dht11; extern unsigned long g_dht_low;   // a DHT11 answers only after >= 18 ms low
inline unsigned long micros(){ return g_ms*1000 + (++g_us); }
inline void pinMode(int p,int m){
  if (p == 26 && m == OUTPUT) g_dht_low = g_ms*1000 + g_us;
  if (p == 26 && m == INPUT_PULLUP && g_mode[p] == OUTPUT)
    g_dht_release = (g_dht11 && g_ms*1000 + g_us - g_dht_low < 18000) ? 0 : g_ms*1000 + g_us;
  g_mode[p]=m;
}
inline void digitalWrite(int p,int v){ g_pin[p]=v; }
inline int dhtLevel(){                       // the DHT22 answer, by time since the start signal ended
  if (!g_dht_present || !g_dht_release) return HIGH;
  long t = (long)(g_ms*1000 + g_us - g_dht_release);
  if (t < 30) return HIGH;                   // the sensor waits 20-40 us
  if (t < 110) return LOW;                   // answer: 80 us low
  if (t < 190) return HIGH;                  // 80 us high
  t -= 190;
  for (int i = 0; i < 40; i++) {
    int one = (g_dht_bytes[i / 8] >> (7 - i % 8)) & 1, len = 50 + (one ? 70 : 27);
    if (t < 50) return LOW;
    if (t < len) return HIGH;
    t -= len;
  }
  return t < 50 ? LOW : HIGH;
}
inline int digitalRead(int p){ g_us += 2; if (p == 26 && g_mode[p] != OUTPUT) return dhtLevel(); return g_pin[p]; }
inline int analogRead(int p){
  if (g_analog[p] < 0) return g_mode[p] == INPUT_PULLUP ? 1023 : 400 + (int)(g_ms % 300);   // floating
  return g_mode[p] == INPUT_PULLUP ? (g_analog[p] + 80 > 990 ? 990 : g_analog[p] + 80) : g_analog[p];
}
inline void analogWrite(int p,int v){ g_pwm[p]=v; }
inline unsigned long millis(){ return g_ms; }
inline void delay(unsigned long d){ g_ms += d; }
inline void delayMicroseconds(unsigned d){ g_us += d; }
inline unsigned long pulseIn(int pin,int,unsigned long){ return g_echo_us[pin]; }
extern void (*g_isr[80])();
inline int digitalPinToInterrupt(int p){ return p; }
inline void attachInterrupt(int n, void (*f)(), int){ g_isr[n] = f; }
inline void noInterrupts(){}
inline void interrupts(){}
struct S_ {
  std::deque<char> in; std::string out;
  void begin(long){}
  int available(){ return (int)in.size(); }
  int read(){ if(in.empty()) return -1; char c=in.front(); in.pop_front(); return c; }
  void print(const __FlashStringHelper*s){ out += (const char*)s; } void println(const __FlashStringHelper*s){ out += (const char*)s; out += "\n"; }
  void print(const char*s){ out += s; } void println(const char*s){ out += s; out += "\n"; }
  void print(char c){ out += c; } void println(char c){ out += c; out += "\n"; }
  void print(int v){ out += std::to_string(v); } void println(int v){ out += std::to_string(v) + "\n"; }
  void print(long v){ out += std::to_string(v); } void println(long v){ out += std::to_string(v) + "\n"; }
  void print(unsigned v){ out += std::to_string(v); } void println(unsigned v){ out += std::to_string(v) + "\n"; }
  void print(unsigned long v){ out += std::to_string(v); } void println(unsigned long v){ out += std::to_string(v) + "\n"; }
  void print(unsigned char v){ out += std::to_string((int)v); } void println(unsigned char v){ out += std::to_string((int)v) + "\n"; }
  void println(){ out += "\n"; }
};
extern S_ Serial;
