/*
 * BRIGHTLY EARS for ESP32-S3 + INMP441 microphone (Sriram's parts)
 *
 * Streams the microphone to the Raspberry Pi over Wi-Fi. The Pi does the listening
 * (loudness detection, wake word, whisper.cpp speech-to-text) in brightly_ears.py.
 *
 *   INMP441 -> ESP32-S3 (same pins as Sriram's jarvissriramcode.ino)
 *     VDD -> 3.3V      GND -> GND      L/R -> GND (left channel)
 *     WS  -> GPIO 4    SCK -> GPIO 5   SD  -> GPIO 6
 *
 *   Audio: 16 kHz, 16-bit, mono, raw PCM, 512 samples (1024 bytes) per UDP packet to PI_IP:5005.
 *   That is 32 KB/s on the home Wi-Fi; nothing goes to the internet.
 *
 * On the Pi:  python3 ~/brightly_ears.py udp        (test: prints what it hears)
 *             rover_brain.py ... --ears udp          (heard instructions drive the robot)
 *
 * Board: "ESP32S3 Dev Module". Uses the same legacy I2S driver (driver/i2s.h) as Sriram's code,
 * so it builds with the same ESP32 board package he used.
 * NOT TESTED ON HARDWARE YET (written 2026-11-28 without the parts).
 */
#include <WiFi.h>
#include <WiFiUdp.h>
#include <driver/i2s.h>

// ----- fill these in -----
const char* WIFI_SSID = "YOUR_WIFI_NAME";
const char* WIFI_PASS = "YOUR_WIFI_PASSWORD";
const char* PI_IP     = "192.168.68.109";   // the Pi's address: run  hostname -I  on the Pi
const uint16_t PI_PORT = 5005;              // must match EARS_PORT on the Pi (default 5005)
// -------------------------

#define MIC_WS_PIN   4
#define MIC_SCK_PIN  5
#define MIC_SD_PIN   6
#define SAMPLE_RATE  16000
#define CHUNK        512        // samples per packet (32 ms)
#define GAIN         1          // raise to 2-4 if the Pi says levels are too low; clipped safely

int16_t samples[CHUNK];
WiFiUDP udp;
unsigned long lastReport = 0;
int32_t peak = 0;

void setupMic() {
  i2s_config_t cfg = {
    .mode = (i2s_mode_t)(I2S_MODE_MASTER | I2S_MODE_RX),
    .sample_rate = SAMPLE_RATE,
    .bits_per_sample = I2S_BITS_PER_SAMPLE_16BIT,
    .channel_format = I2S_CHANNEL_FMT_ONLY_LEFT,
    .communication_format = I2S_COMM_FORMAT_STAND_I2S,
    .intr_alloc_flags = ESP_INTR_FLAG_LEVEL1,
    .dma_buf_count = 8,
    .dma_buf_len = CHUNK,
    .use_apll = false,
    .tx_desc_auto_clear = false,
    .fixed_mclk = 0
  };
  i2s_pin_config_t pins = {
    .bck_io_num = MIC_SCK_PIN,
    .ws_io_num = MIC_WS_PIN,
    .data_out_num = I2S_PIN_NO_CHANGE,
    .data_in_num = MIC_SD_PIN
  };
  i2s_driver_install(I2S_NUM_0, &cfg, 0, NULL);
  i2s_set_pin(I2S_NUM_0, &pins);
  i2s_zero_dma_buffer(I2S_NUM_0);
}

void connectWiFi() {
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);          // Wi-Fi power save adds big gaps in the audio
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  Serial.print("Wi-Fi");
  while (WiFi.status() != WL_CONNECTED) {
    delay(300);
    Serial.print('.');
  }
  Serial.printf("\nconnected, my IP %s, sending audio to %s:%u\n",
                WiFi.localIP().toString().c_str(), PI_IP, PI_PORT);
}

void setup() {
  Serial.begin(115200);
  delay(300);
  Serial.println("BRIGHTLY EARS v1 (INMP441 -> UDP)");
  connectWiFi();
  setupMic();
}

void loop() {
  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("Wi-Fi lost, reconnecting");
    WiFi.reconnect();
    delay(1000);
    return;
  }
  size_t bytesRead = 0;
  if (i2s_read(I2S_NUM_0, samples, sizeof(samples), &bytesRead, portMAX_DELAY) != ESP_OK
      || bytesRead == 0) {
    return;
  }
  size_t n = bytesRead / sizeof(int16_t);
  for (size_t i = 0; i < n; i++) {
    int32_t v = (int32_t)samples[i] * GAIN;
    if (v > 32767) v = 32767;
    if (v < -32768) v = -32768;
    samples[i] = (int16_t)v;
    int32_t a = v < 0 ? -v : v;
    if (a > peak) peak = a;
  }
  udp.beginPacket(PI_IP, PI_PORT);
  udp.write((const uint8_t*)samples, n * sizeof(int16_t));
  udp.endPacket();

  // Every 2 s print the loudest sample: ~100-1000 quiet room, several thousand when talking.
  if (millis() - lastReport > 2000) {
    Serial.printf("mic peak %ld\n", (long)peak);
    peak = 0;
    lastReport = millis();
  }
}
