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
#define OUTPUT 1
#define INPUT 0
#define HIGH 1
#define LOW 0
extern unsigned long g_ms;
extern int g_pin[80];
extern int g_pwm[80];
extern long g_echo_us[80];   // what pulseIn returns per echo pin
inline void pinMode(int,int){}
inline void digitalWrite(int p,int v){ g_pin[p]=v; }
inline void analogWrite(int p,int v){ g_pwm[p]=v; }
inline unsigned long millis(){ return g_ms; }
inline unsigned long micros(){ return g_ms*1000; }
inline void delay(unsigned long d){ g_ms += d; }
inline void delayMicroseconds(unsigned){}
inline unsigned long pulseIn(int pin,int,unsigned long){ return g_echo_us[pin]; }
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
