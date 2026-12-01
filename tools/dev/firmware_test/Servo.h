#pragma once
#include <vector>
struct Servo {
  int pin = -1; bool on = false; int us = -1; std::vector<int> log; int attaches = 0;
  int firstPulseAfterAttach = -1;
  void attach(int p, int, int){ pin = p; on = true; attaches++; firstPulseAfterAttach = us; }
  void detach(){ on = false; }
  bool attached(){ return on; }
  void writeMicroseconds(int v){ us = v; if (on) log.push_back(v); }
};
