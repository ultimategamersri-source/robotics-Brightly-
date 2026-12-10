#pragma once
// fake Wire with a fake MPU6050 at 0x68 (g_mpu_present, accelerations g_acc in raw units, 16384 = 1 g)
#define WIRE_HAS_TIMEOUT 1
extern bool g_mpu_present; extern int g_acc[3]; extern int g_mpu_regs_written;
struct Wire_ {
  uint8_t addr = 0, reg = 0, buf[8]; int n = 0, pos = 0, sent = 0; uint8_t tx[4];
  void begin(){} void setClock(long){} void setWireTimeout(int, bool){}
  void beginTransmission(uint8_t a){ addr = a; sent = 0; }
  void write(uint8_t v){ if (sent < 4) tx[sent] = v; sent++; }
  int endTransmission(bool = true){
    if (!g_mpu_present || addr != 0x68) return 2;      // NACK: nobody there
    reg = tx[0]; if (sent == 2) g_mpu_regs_written++;
    return 0;
  }
  int requestFrom(uint8_t a, uint8_t count){
    if (!g_mpu_present || a != 0x68) return 0;
    n = 0; pos = 0;
    if (reg == 0x75) buf[n++] = 0x68;
    else if (reg == 0x3B) for (int i = 0; i < 3; i++) { buf[n++] = (uint8_t)((g_acc[i] >> 8) & 0xFF); buf[n++] = (uint8_t)(g_acc[i] & 0xFF); }
    return n < count ? n : count;
  }
  int read(){ return pos < n ? buf[pos++] : -1; }
};
extern Wire_ Wire;
