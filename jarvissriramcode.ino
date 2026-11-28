#include <Arduino.h>
#include <WiFi.h>
#include <HTTPClient.h>
#include <NetworkClientSecure.h>
#include <Preferences.h>
#include <ArduinoJson.h>
#include <esp_random.h>
#include <driver/i2s.h>
#include <time.h>
#include <math.h>
#include <mbedtls/base64.h>
#include <freertos/stream_buffer.h>
#include <esp_heap_caps.h>

// Music streaming needs the Arduino library "arduino-libhelix" (pschatzmann, install from the GitHub zip).
// Set ENABLE_MUSIC to 0 only if you do NOT have that library installed (the sketch then compiles without music).
#define ENABLE_MUSIC 1
#if ENABLE_MUSIC
  #include "MP3DecoderHelix.h"
  using namespace libhelix;
  #define HAS_MUSIC 1
#else
  #define HAS_MUSIC 0
#endif

// WebSocket event types (declared at the top so the Arduino IDE auto-generated prototypes can see them)
enum WStype_t { WStype_ERROR, WStype_DISCONNECTED, WStype_CONNECTED, WStype_TEXT, WStype_BIN };
typedef void (*WSEventCb)(WStype_t type, uint8_t* payload, size_t length);

// Optional ESP-SR WakeNet support (ESP32 Arduino Core 3.x compatible)
#if __has_include("esp_wn_iface.h") && __has_include("esp_wn_models.h") && __has_include("model_path.h")
  #include "esp_wn_iface.h"
  #include "esp_wn_models.h"
  #include "model_path.h"
  #define HAS_ESP_SR 1
#else
  #define HAS_ESP_SR 0
#endif

// ============================================================================
// USER CONFIGURATION
// ============================================================================
const char* WIFI_SSID       = "ACTFIBERNET";
const char* WIFI_PASSWORD   = "act12345";
const char* GEMINI_API_KEY  = "AQ.Ab8RN6Jn7s3l2vRNkydFhIV2VhbKnQG0mUocl0Jvo6Cip6bO4w";
const char* APPS_SCRIPT_URL = "https://script.google.com/macros/s/AKfycbzedTqmeRKJYsjyd8G0qAr1y69xHGHmBtOInOa9nxUXL9Suf-5cajwJCswcBMjXtV7Mew/exec";

const char* GEMINI_HOST     = "generativelanguage.googleapis.com";
const uint16_t GEMINI_PORT  = 443;
const char* GEMINI_MODEL    = "models/gemini-3.8-live";
const char* JARVIS_VOICE    = "Puck";

// ============================================================================
// PIN DEFINITIONS (ESP32-S3)
// ============================================================================
// INMP441 Microphone (I2S_NUM_0, 16 kHz)
#define MIC_WS_PIN   4
#define MIC_SCK_PIN  5
#define MIC_SD_PIN   6

// MAX98357A Amplifier (I2S_NUM_1, 24 kHz)
#define SPK_BCLK_PIN 15
#define SPK_LRC_PIN  16
#define SPK_DIN_PIN  17

// ============================================================================
// AUDIO & TIMING PARAMETERS
// ============================================================================
#define MIC_SAMPLE_RATE        16000
#define SPK_SAMPLE_RATE        24000
#define MIC_CHUNK_SAMPLES      1024   // ~64 ms per chunk at 16 kHz
#define WAKE_ENERGY_THRESHOLD  2600   // Local voice-energy wake threshold when asleep
#define BARGE_IN_PEAK          12000  // Mic peak to locally cut playback (high so the speaker echo does not trigger it)
#define ECHO_MUTE_WHILE_SPEAKING 1    // 1 = mic sends silence while Jarvis talks (stops him hearing himself); 0 = full duplex
#define ECHO_TAIL_MS           700    // keep the mic muted this long after playback ends (speaker buffer tail + room echo)
#define SPK_GAIN_PCT           100    // Jarvis voice volume: 100 = normal, up to ~300 = louder (clipped safely). Lower = less echo
#define MUSIC_STOP_BUTTON_PIN  0      // BOOT button on the dev board: press to stop music
#define MUSIC_GAIN_PCT         100    // music volume: 100 = normal, up to ~300 = louder (clipped safely). Lower = less chance the music triggers the shout-stop
#define MUSIC_STOP_PEAK        18000  // mic peak (a loud shout or clap) that stops the music
#define IDLE_SLEEP_TIMEOUT_MS  (15UL * 60UL * 1000UL) // 15 minutes

// Volume scaling with hard clipping (so gains above 100% get louder instead of wrapping into noise)
static inline int16_t scaleSample(int16_t x, int pct) {
  int32_t v = ((int32_t)x * pct) / 100;
  if (v > 32767) v = 32767;
  if (v < -32768) v = -32768;
  return (int16_t)v;
}

// ============================================================================
// GLOBAL STATE
// ============================================================================
// ============================================================================
// MINIMAL WEBSOCKET CLIENT (replaces WebSocketsClient)
// - prints the server's close code + reason when the link drops
// - handles frames of any size (up to the RX buffer) and fragmented messages
// - answers pings, masks outgoing frames per RFC 6455
// ============================================================================

class MiniWebSocket {
 public:
  uint16_t closeCode = 0;
  String closeReason;

  void onEvent(WSEventCb cb) { _cb = cb; }
  void setReconnectInterval(unsigned long) {}
  bool isConnected() { return _open; }

  bool beginSSL(const char* host, uint16_t port, const char* path) {
    _tls.stop();
    _open = false;
    _tls.setInsecure();
    if (!_tls.connect(host, port)) {
      Serial.println("[ws] TLS connect failed");
      return false;
    }
    uint8_t rnd[16];
    for (int i = 0; i < 16; i++) rnd[i] = esp_random() & 0xFF;
    char key[40];
    size_t kl = 0;
    mbedtls_base64_encode((unsigned char*)key, sizeof(key) - 1, &kl, rnd, 16);
    key[kl] = 0;
    String req = String("GET ") + path + " HTTP/1.1\r\nHost: " + host +
                 "\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: " + key +
                 "\r\nSec-WebSocket-Version: 13\r\n\r\n";
    _tls.print(req);

    String head;
    uint32_t t0 = millis();
    while (millis() - t0 < 8000) {
      if (_tls.available() > 0) {
        int c = _tls.read();
        if (c < 0) continue;
        head += (char)c;
        if (head.endsWith("\r\n\r\n") || head.length() > 3000) break;
      } else {
        if (!_tls.connected()) break;
        delay(1);
      }
    }
    if (!head.startsWith("HTTP/1.1 101") || !head.endsWith("\r\n\r\n")) {
      Serial.printf("[ws] handshake rejected: %.60s\n", head.c_str());
      _tls.stop();
      return false;
    }
    if (!_rx) {
      _rxCap = 96 * 1024;
      _rx = (uint8_t*)ps_malloc(_rxCap + 1);
      if (!_rx) {
        _rxCap = 24 * 1024;
        _rx = (uint8_t*)malloc(_rxCap + 1);
      }
      if (!_rx) { _tls.stop(); return false; }
    }
    _rxLen = 0;
    closeCode = 0;
    closeReason = "";
    _open = true;
    if (_cb) _cb(WStype_CONNECTED, nullptr, 0);
    return true;
  }

  bool sendTXT(const String& s) { return sendFrame(0x1, (const uint8_t*)s.c_str(), s.length()); }

  void disconnect() {
    if (_open) {
      uint8_t c[2] = {0x03, 0xE8};
      sendFrame(0x8, c, 2);
    }
    _open = false;
    _tls.stop();
  }

  void loop() {
    if (!_open) return;
    int frames = 0;
    while (_open && frames < 6 && _tls.available() > 0) {
      processOneFrame();
      frames++;
    }
    if (_open && _tls.available() <= 0 && !_tls.connected()) fail(1006, "connection lost (no close frame)");
  }

 private:
  NetworkClientSecure _tls;
  WSEventCb _cb = nullptr;
  bool _open = false;
  uint8_t* _rx = nullptr;
  size_t _rxCap = 0;
  size_t _rxLen = 0;
  bool _rxBin = false;

  bool readFully(uint8_t* buf, size_t n, uint32_t timeoutMs) {
    size_t got = 0;
    uint32_t t0 = millis();
    while (got < n) {
      int avail = _tls.available();
      if (avail > 0) {
        size_t want = n - got;
        if ((size_t)avail < want) want = (size_t)avail;
        int r = _tls.read(buf + got, want);
        if (r > 0) { got += (size_t)r; t0 = millis(); }
      } else {
        if (!_tls.connected()) return false;
        if (millis() - t0 > timeoutMs) return false;
        delay(1);
      }
    }
    return true;
  }

  bool sendFrame(uint8_t op, const uint8_t* data, size_t len) {
    if (!_open) return false;
    size_t hdr = 2 + (len >= 126 ? (len > 65535 ? 8 : 2) : 0) + 4;
    uint8_t* buf = (uint8_t*)malloc(hdr + len);
    if (!buf) return false;
    size_t p = 0;
    buf[p++] = 0x80 | op;
    if (len < 126) {
      buf[p++] = 0x80 | (uint8_t)len;
    } else if (len <= 65535) {
      buf[p++] = 0x80 | 126;
      buf[p++] = (uint8_t)(len >> 8);
      buf[p++] = (uint8_t)(len & 0xFF);
    } else {
      buf[p++] = 0x80 | 127;
      for (int i = 7; i >= 0; i--) buf[p++] = (uint8_t)(((uint64_t)len >> (8 * i)) & 0xFF);
    }
    uint8_t mask[4];
    uint32_t r = esp_random();
    memcpy(mask, &r, 4);
    memcpy(buf + p, mask, 4);
    p += 4;
    for (size_t i = 0; i < len; i++) buf[p + i] = data[i] ^ mask[i & 3];
    size_t total = p + len, off = 0;
    uint32_t t0 = millis();
    while (off < total) {
      size_t w = _tls.write(buf + off, total - off);
      if (w > 0) { off += w; t0 = millis(); }
      else {
        if (!_tls.connected() || millis() - t0 > 3000) break;
        delay(1);
      }
    }
    free(buf);
    if (off < total) {
      fail(1006, "send failed");
      return false;
    }
    return true;
  }

  void fail(uint16_t code, const char* why) {
    if (!_open) return;
    _open = false;
    closeCode = code;
    closeReason = why;
    _tls.stop();
    if (_cb) _cb(WStype_DISCONNECTED, (uint8_t*)closeReason.c_str(), closeReason.length());
  }

  void processOneFrame() {
    uint8_t h[2];
    if (!readFully(h, 2, 3000)) { fail(1006, "header read failed"); return; }
    bool fin = h[0] & 0x80;
    uint8_t op = h[0] & 0x0F;
    bool masked = h[1] & 0x80;
    uint64_t len = h[1] & 0x7F;
    if (len == 126) {
      uint8_t e[2];
      if (!readFully(e, 2, 3000)) { fail(1006, "len read failed"); return; }
      len = ((uint64_t)e[0] << 8) | e[1];
    } else if (len == 127) {
      uint8_t e[8];
      if (!readFully(e, 8, 3000)) { fail(1006, "len read failed"); return; }
      len = 0;
      for (int i = 0; i < 8; i++) len = (len << 8) | e[i];
    }
    uint8_t mk[4] = {0, 0, 0, 0};
    if (masked && !readFully(mk, 4, 3000)) { fail(1006, "mask read failed"); return; }

    if (op < 0x8) {  // data frame (0=cont, 1=text, 2=binary)
      if (op != 0) { _rxLen = 0; _rxBin = (op == 2); }
      if ((uint64_t)_rxLen + len > (uint64_t)_rxCap) {
        Serial.printf("[ws] message too big (%llu bytes, cap %u)\n", (unsigned long long)len, (unsigned)_rxCap);
        uint8_t c[2] = {0x03, 0xF1};  // 1009
        sendFrame(0x8, c, 2);
        fail(1009, "message too big for RX buffer");
        return;
      }
      if (len > 0 && !readFully(_rx + _rxLen, (size_t)len, 5000)) { fail(1006, "payload read failed"); return; }
      if (masked) for (size_t i = 0; i < (size_t)len; i++) _rx[_rxLen + i] ^= mk[i & 3];
      _rxLen += (size_t)len;
      if (fin) {
        _rx[_rxLen] = 0;
        size_t n = _rxLen;
        _rxLen = 0;
        if (_cb) _cb(_rxBin ? WStype_BIN : WStype_TEXT, _rx, n);
      }
      return;
    }

    // control frames: 0x8 close, 0x9 ping, 0xA pong
    if (len > 125 || !fin) { fail(1002, "bad control frame"); return; }
    uint8_t cp[128];
    if (len > 0 && !readFully(cp, (size_t)len, 3000)) { fail(1006, "control read failed"); return; }
    if (masked) for (size_t i = 0; i < (size_t)len; i++) cp[i] ^= mk[i & 3];
    if (op == 0x9) {
      sendFrame(0xA, cp, (size_t)len);
    } else if (op == 0x8) {
      uint16_t code = 1005;
      char reason[124];
      reason[0] = 0;
      if (len >= 2) {
        code = ((uint16_t)cp[0] << 8) | cp[1];
        size_t rl = (size_t)len - 2;
        if (rl > sizeof(reason) - 1) rl = sizeof(reason) - 1;
        memcpy(reason, cp + 2, rl);
        reason[rl] = 0;
      }
      Serial.printf("[ws] SERVER CLOSE FRAME: code=%u reason=\"%s\"\n", (unsigned)code, reason);
      uint8_t c[2] = {(uint8_t)(code >> 8), (uint8_t)(code & 0xFF)};
      if (len >= 2) sendFrame(0x8, c, 2);
      fail(code, reason[0] ? reason : "server closed connection");
    }
  }
};

MiniWebSocket webSocket;
Preferences prefs;

bool jarvisAwake = true;
bool wsConnected = false;
bool setupSent = false;
bool setupDone = false;   // true only after the server sent setupComplete
bool pendingWakeGreeting = false;
bool jarvisSpeaking = false;

// Playback pipeline: WebSocket callback -> stream buffer -> audio task -> I2S
StreamBufferHandle_t audioStream = nullptr;
StaticStreamBuffer_t audioStreamStruct;
volatile bool flushAudio = false;
volatile unsigned long lastSpeakMs = 0;   // last time audio was playing (for echo muting)
volatile uint32_t bytesQueued = 0;
volatile uint32_t bytesPlayed = 0;

// Music streaming state
volatile bool musicActive = false;     // the music task owns the speaker
volatile bool musicStopReq = false;
volatile bool pendingMusic = false;    // a track was found; start once Jarvis finishes his confirmation
volatile bool pendingMusicGo = false;  // set when his turn completes
unsigned long pendingMusicSinceMs = 0;
char pendingMusicUrl[512] = "";
char pendingMusicTitle[128] = "";
void stopMusic();

unsigned long lastActivityMs = 0;
unsigned long lastWsReconnectAttemptMs = 0;
unsigned long lastWakeTriggerMs = 0;

String preloadedDevicesSummary = "None recorded yet.";
String preloadedMemorySummary  = "None recorded yet.";
String todayDueRemindersSummary = "None due today.";
String lastBriefedDate = "";

#if HAS_ESP_SR
const esp_wn_iface_t* wnHandle = nullptr;
model_iface_data_t* wnModelData = nullptr;
int wnAudioChunkSize = MIC_CHUNK_SAMPLES;
#endif

// ============================================================================
// IST TIME HELPERS (UTC + 5:30)
// ============================================================================
void initTimeIST() {
  configTime(19800, 0, "pool.ntp.org", "time.nist.gov", "time.google.com");
  struct tm timeinfo;
  int retries = 0;
  while (!getLocalTime(&timeinfo, 500) && retries < 20) {
    retries++;
  }
}

String getCurrentDateIST() {
  struct tm timeinfo;
  if (!getLocalTime(&timeinfo, 100)) {
    return "1970-01-01";
  }
  char buf[16];
  strftime(buf, sizeof(buf), "%Y-%m-%d", &timeinfo);
  return String(buf);
}

String getCurrentDateTimeIST() {
  struct tm timeinfo;
  if (!getLocalTime(&timeinfo, 100)) {
    return "Unknown IST Time";
  }
  char buf[48];
  strftime(buf, sizeof(buf), "%A, %Y-%m-%d %H:%M:%S IST", &timeinfo);
  return String(buf);
}

// ============================================================================
// GPIO SAFETY GUARD FOR RELAYS / APPLIANCES
// ============================================================================
bool isSafeAppliancePin(int pin) {
  if (pin < 1 || pin > 48) return false;
  // Block USB/JTAG, PSRAM/Flash SPI, Strapping pins, and I2S audio pins
  const int blockedPins[] = {
    0, 3, 4, 5, 6, 15, 16, 17, 19, 20,
    26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37,
    43, 44, 45, 46
  };
  for (size_t i = 0; i < sizeof(blockedPins) / sizeof(blockedPins[0]); i++) {
    if (pin == blockedPins[i]) return false;
  }
  return true;
}

// ============================================================================
// GOOGLE SHEETS HTTP HELPERS (Apps Script /exec)
// ============================================================================
String httpGetTabJson(const String& queryParams) {
  if (WiFi.status() != WL_CONNECTED) return "";

  NetworkClientSecure client;
  client.setInsecure();

  HTTPClient http;
  String fullUrl = String(APPS_SCRIPT_URL) + "?" + queryParams;
  if (!http.begin(client, fullUrl)) {
    return "";
  }

  http.setFollowRedirects(HTTPC_STRICT_FOLLOW_REDIRECTS);
  http.setTimeout(10000);

  int httpCode = http.GET();
  String payload = "";
  if (httpCode > 0) {
    payload = http.getString();
  }
  Serial.printf("GET (?%s) HTTP %d\n", queryParams.c_str(), httpCode);
  http.end();
  return payload;
}

void preloadStartupSheetMemory() {
  String todayStr = getCurrentDateIST();

  // 1. Load saved appliances from Devices tab
  String devResp = httpGetTabJson("tab=Devices");
  if (devResp.length() > 0) {
    JsonDocument doc;
    if (!deserializeJson(doc, devResp) && doc["rows"].is<JsonArray>()) {
      JsonArray rows = doc["rows"].as<JsonArray>();
      if (rows.size() > 0) {
        String summary = "";
        for (JsonObject r : rows) {
          String name = r["Device"] | r["device"] | "";
          int pin = r["GPIO"] | r["pin"] | -1;
          String state = r["State"] | r["state"] | "OFF";
          bool activeLow = r["ActiveLow"] | r["active_low"] | false;
          if (name.length() > 0 && pin >= 0) {
            if (isSafeAppliancePin(pin)) {
              pinMode(pin, OUTPUT);
              bool turnOn = (state == "ON" || state == "on" || state == "1");
              digitalWrite(pin, activeLow ? (turnOn ? LOW : HIGH) : (turnOn ? HIGH : LOW));
            }
            summary += "- " + name + " (GPIO " + String(pin) + ", state=" + state +
                       ", active_low=" + String(activeLow ? "true" : "false") + ")\n";
          }
        }
        if (summary.length() > 0) preloadedDevicesSummary = summary;
      }
    }
  }
  Serial.println("Preloaded Devices:\n" + preloadedDevicesSummary);

  // 2. Load recent general notes from Memory tab
  String memResp = httpGetTabJson("tab=Memory&limit=12");
  if (memResp.length() > 0) {
    JsonDocument doc;
    if (!deserializeJson(doc, memResp) && doc["rows"].is<JsonArray>()) {
      JsonArray rows = doc["rows"].as<JsonArray>();
      if (rows.size() > 0) {
        String summary = "";
        for (JsonObject r : rows) {
          String note = r["Note"] | r["note"] | r["Content"] | r["Value"] | "";
          String tDate = r["TargetDate"] | r["targetDate"] | "";
          if (note.length() > 0) {
            summary += "- " + note;
            if (tDate.length() > 0) summary += " [Due: " + tDate + "]";
            summary += "\n";
          }
        }
        if (summary.length() > 0) preloadedMemorySummary = summary;
      }
    }
  }
  Serial.println("Preloaded Memory:\n" + preloadedMemorySummary);

  // 3. Load reminders due specifically today (IST)
  if (todayStr != "1970-01-01") {
    String dueResp = httpGetTabJson("tab=Memory&dueDate=" + todayStr);
    if (dueResp.length() > 0) {
      JsonDocument doc;
      if (!deserializeJson(doc, dueResp) && doc["rows"].is<JsonArray>()) {
        JsonArray rows = doc["rows"].as<JsonArray>();
        if (rows.size() > 0) {
          String summary = "";
          for (JsonObject r : rows) {
            String note = r["Note"] | r["note"] | r["Content"] | r["Value"] | "";
            if (note.length() > 0) {
              summary += "- " + note + "\n";
            }
          }
          if (summary.length() > 0) todayDueRemindersSummary = summary;
        }
      }
    }
  }
  Serial.println("Today Due Reminders:\n" + todayDueRemindersSummary);
}

// Apps Script answers a POST with a 302 to a one-time result URL that must be fetched with GET.
// The script has already run by then, so we just follow the redirect manually to read the reply.
String postJsonToSheets(const String& body, int* codeOut) {
  NetworkClientSecure client;
  client.setInsecure();

  HTTPClient http;
  if (!http.begin(client, APPS_SCRIPT_URL)) {
    if (codeOut) *codeOut = -1;
    return "";
  }
  http.setFollowRedirects(HTTPC_DISABLE_FOLLOW_REDIRECTS);
  http.setTimeout(10000);
  http.addHeader("Content-Type", "application/json");
  const char* keys[] = {"Location"};
  http.collectHeaders(keys, 1);

  int code = http.POST(body);
  String resp = "";
  if (code == 301 || code == 302 || code == 303 || code == 307 || code == 308) {
    String loc = http.header("Location");
    http.end();
    if (loc.length() > 0) {
      NetworkClientSecure client2;
      client2.setInsecure();
      HTTPClient http2;
      if (http2.begin(client2, loc)) {
        http2.setTimeout(10000);
        code = http2.GET();
        if (code > 0) resp = http2.getString();
        http2.end();
      }
    }
  } else {
    if (code > 0) resp = http.getString();
    http.end();
  }
  if (codeOut) *codeOut = code;
  return resp;
}

String callSheetsMemory(const char* action, const char* note, const char* targetDate,
                        const char* query, const char* tabName) {
  if (WiFi.status() != WL_CONNECTED) {
    return "{\"status\":\"error\",\"message\":\"WiFi disconnected\"}";
  }

  JsonDocument reqDoc;
  reqDoc["action"]     = action ? action : "recall";
  reqDoc["tab"]        = (tabName && strlen(tabName) > 0) ? tabName : "Memory";
  reqDoc["note"]       = note ? note : "";
  reqDoc["targetDate"] = targetDate ? targetDate : "";
  reqDoc["query"]      = query ? query : "";
  reqDoc["timestamp"]  = getCurrentDateTimeIST();

  String body;
  serializeJson(reqDoc, body);

  int httpCode = 0;
  String resp = postJsonToSheets(body, &httpCode);
  if (resp.length() == 0) {
    resp = "{\"status\":\"error\",\"message\":\"POST failed\"}";
  }
  Serial.printf("POST Memory HTTP %d: %s\n", httpCode, resp.c_str());
  return resp;
}

// Free live-data tools: Apps Script fetches Wikipedia / Google News RSS / Open-Meteo for us
String callWebTool(const char* action, const char* query) {
  if (WiFi.status() != WL_CONNECTED) return "{\"error\":\"WiFi disconnected\"}";
  JsonDocument reqDoc;
  reqDoc["action"] = action;
  reqDoc["query"]  = query ? query : "";
  String body;
  serializeJson(reqDoc, body);
  int code = 0;
  String resp = postJsonToSheets(body, &code);
  Serial.printf("Web tool %s('%s') HTTP %d, %u bytes\n", action, query ? query : "", code, (unsigned)resp.length());
  if (resp.length() == 0 || resp.length() > 6000) return "{\"error\":\"lookup failed\"}";
  return resp;
}

String applyAppliancePinState(const char* deviceName, int pin, const char* stateStr, bool activeLow) {
  if (!isSafeAppliancePin(pin)) {
    return "{\"status\":\"error\",\"message\":\"Unsafe or reserved GPIO pin\"}";
  }

  String st = String(stateStr ? stateStr : "OFF");
  st.toUpperCase();
  bool turnOn = (st == "ON" || st == "1" || st == "TRUE");

  pinMode(pin, OUTPUT);
  digitalWrite(pin, activeLow ? (turnOn ? LOW : HIGH) : (turnOn ? HIGH : LOW));

  // Persist device state to Google Sheets Devices tab
  if (WiFi.status() == WL_CONNECTED) {
    JsonDocument reqDoc;
    reqDoc["action"]    = "upsert_device";
    reqDoc["tab"]       = "Devices";
    reqDoc["device"]    = deviceName ? deviceName : "Appliance";
    reqDoc["pin"]       = pin;
    reqDoc["state"]     = turnOn ? "ON" : "OFF";
    reqDoc["activeLow"] = activeLow;
    reqDoc["timestamp"] = getCurrentDateTimeIST();

    String body;
    serializeJson(reqDoc, body);
    int code = 0;
    postJsonToSheets(body, &code);
    Serial.printf("POST Device Upsert HTTP %d\n", code);
  }

  JsonDocument resDoc;
  resDoc["status"] = "ok";
  resDoc["device"] = deviceName ? deviceName : "Appliance";
  resDoc["pin"]    = pin;
  resDoc["state"]  = turnOn ? "ON" : "OFF";
  String out;
  serializeJson(resDoc, out);
  return out;
}

// ============================================================================
// I2S AUDIO SETUP & LOCAL WAKE DETECTOR
// ============================================================================
void setupI2SMic() {
  i2s_config_t micConfig = {
    .mode = (i2s_mode_t)(I2S_MODE_MASTER | I2S_MODE_RX),
    .sample_rate = MIC_SAMPLE_RATE,
    .bits_per_sample = I2S_BITS_PER_SAMPLE_16BIT,
    .channel_format = I2S_CHANNEL_FMT_ONLY_LEFT,
    .communication_format = I2S_COMM_FORMAT_STAND_I2S,
    .intr_alloc_flags = ESP_INTR_FLAG_LEVEL1,
    .dma_buf_count = 8,
    .dma_buf_len = MIC_CHUNK_SAMPLES,
    .use_apll = false,
    .tx_desc_auto_clear = false,
    .fixed_mclk = 0
  };

  i2s_pin_config_t micPins = {
    .bck_io_num = MIC_SCK_PIN,
    .ws_io_num = MIC_WS_PIN,
    .data_out_num = I2S_PIN_NO_CHANGE,
    .data_in_num = MIC_SD_PIN
  };

  i2s_driver_install(I2S_NUM_0, &micConfig, 0, NULL);
  i2s_set_pin(I2S_NUM_0, &micPins);
  i2s_zero_dma_buffer(I2S_NUM_0);
}

void setupI2SSpeaker() {
  i2s_config_t spkConfig = {
    .mode = (i2s_mode_t)(I2S_MODE_MASTER | I2S_MODE_TX),
    .sample_rate = SPK_SAMPLE_RATE,
    .bits_per_sample = I2S_BITS_PER_SAMPLE_16BIT,
    .channel_format = I2S_CHANNEL_FMT_RIGHT_LEFT,
    .communication_format = I2S_COMM_FORMAT_STAND_I2S,
    .intr_alloc_flags = ESP_INTR_FLAG_LEVEL1,
    .dma_buf_count = 12,
    .dma_buf_len = 512,
    .use_apll = false,
    .tx_desc_auto_clear = true,
    .fixed_mclk = 0
  };

  i2s_pin_config_t spkPins = {
    .bck_io_num = SPK_BCLK_PIN,
    .ws_io_num = SPK_LRC_PIN,
    .data_out_num = SPK_DIN_PIN,
    .data_in_num = I2S_PIN_NO_CHANGE
  };

  i2s_driver_install(I2S_NUM_1, &spkConfig, 0, NULL);
  i2s_set_pin(I2S_NUM_1, &spkPins);
  i2s_zero_dma_buffer(I2S_NUM_1);

  // Brief 440 Hz test tone on boot to verify MAX98357A + speaker hardware
  const int toneSamples = 4800; // 200 ms at 24 kHz
  int16_t* toneBuf = (int16_t*)malloc(toneSamples * 2 * sizeof(int16_t));
  if (toneBuf) {
    for (int i = 0; i < toneSamples; i++) {
      int16_t s = (int16_t)(6000.0 * sin(2.0 * 3.14159265 * 440.0 * i / SPK_SAMPLE_RATE));
      toneBuf[i * 2]     = s;
      toneBuf[i * 2 + 1] = s;
    }
    size_t written = 0;
    esp_err_t toneRes = i2s_write(I2S_NUM_1, toneBuf, toneSamples * 2 * sizeof(int16_t), &written, portMAX_DELAY);
    Serial.printf("Boot tone: i2s_write result=%d, bytes=%u (you should hear a beep now)\n", (int)toneRes, (unsigned)written);
    free(toneBuf);
  }
}

void setupWakeDetector() {
#if HAS_ESP_SR
  srmodel_list_t* models = esp_srmodel_init("model");
  if (models != nullptr) {
    char* modelName = esp_srmodel_filter(models, ESP_WN_PREFIX, NULL);
    if (modelName != nullptr) {
      wnHandle = esp_wn_handle_from_name(modelName);
      if (wnHandle != nullptr) {
        wnModelData = wnHandle->create(modelName, DET_MODE_90);
        if (wnModelData != nullptr) {
          wnAudioChunkSize = wnHandle->get_samp_chunksize(wnModelData);
          Serial.printf("ESP-SR WakeNet initialized (%s, chunk=%d).\n", modelName, wnAudioChunkSize);
          return;
        }
      }
    }
  }
#endif
  Serial.println("Using local voice-energy wake detector.");
}

bool detectLocalWake(const int16_t* samples, size_t count) {
  if (millis() - lastWakeTriggerMs < 2000) return false;

#if HAS_ESP_SR
  if (wnHandle != nullptr && wnModelData != nullptr && (int)count == wnAudioChunkSize) {
    wakenet_state_t state = wnHandle->detect(wnModelData, (int16_t*)samples);
    if (state == WAKENET_DETECTED) {
      lastWakeTriggerMs = millis();
      return true;
    }
    return false;
  }
#endif

  uint64_t sumAbs = 0;
  for (size_t i = 0; i < count; i++) {
    int32_t v = samples[i];
    sumAbs += (v < 0) ? -v : v;
  }
  uint32_t avgAbs = (uint32_t)(sumAbs / count);
  if (avgAbs > WAKE_ENERGY_THRESHOLD) {
    lastWakeTriggerMs = millis();
    return true;
  }
  return false;
}

// ============================================================================
// GEMINI LIVE WEBSOCKET PROTOCOL
// ============================================================================
void enterSleepMode(const char* reason) {
  Serial.printf("Entering sleep mode (%s)...\n", reason);
  pendingMusic = false;
  stopMusic();
  for (int i = 0; i < 30 && musicActive; i++) delay(50);   // let the music task close its connection before Wi-Fi goes off
  jarvisAwake = false;
  jarvisSpeaking = false;
  setupSent = false;
  setupDone = false;
  flushAudio = true;
  if (wsConnected) {
    webSocket.disconnect();
    wsConnected = false;
  }
  // Fully offline while asleep: only the local wake detector keeps running
  WiFi.disconnect(true);
  WiFi.mode(WIFI_OFF);
  Serial.println("Wi-Fi off. Listening locally for wake sound...");
}

void wakeJarvis() {
  if (jarvisAwake) return;
  Serial.println("Wake trigger detected! Waking Jarvis...");
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);   // reconnects in the background; the Gemini link starts once Wi-Fi is up
  jarvisAwake = true;
  pendingWakeGreeting = true;
  lastActivityMs = millis();
  lastWsReconnectAttemptMs = 0;
}

void sendTextTurnToGemini(const String& userPrompt) {
  if (!wsConnected || !setupSent) return;

  JsonDocument doc;
  JsonObject clientContent = doc["clientContent"].to<JsonObject>();
  JsonArray turns = clientContent["turns"].to<JsonArray>();
  JsonObject turn = turns.add<JsonObject>();
  turn["role"] = "user";
  JsonArray parts = turn["parts"].to<JsonArray>();
  JsonObject part = parts.add<JsonObject>();
  part["text"] = userPrompt;
  clientContent["turnComplete"] = true;

  String out;
  serializeJson(doc, out);
  webSocket.sendTXT(out);
  lastActivityMs = millis();
}

void sendSetupMessage() {
  String todayStr = getCurrentDateIST();
  String nowStr   = getCurrentDateTimeIST();
  String sysPrompt =
    "You are J.A.R.V.I.S., a refined, witty, loyal British butler AI assistant running on an ESP32-S3 in your user's room in Chennai, India. "
    "Always address the user naturally as 'sir'. Keep spoken responses crisp, natural, and conversational without markdown symbols. "
    "Current IST date and time: " + nowStr + ".\n\n"
    "Saved Appliances (from Google Sheets Devices tab):\n" + preloadedDevicesSummary + "\n"
    "Recent Notes & Reminders (from Google Sheets Memory tab):\n" + preloadedMemorySummary + "\n"
    "Reminders Due Today (" + todayStr + "):\n" + todayDueRemindersSummary + "\n"
    "Rules:\n"
    "1. Use control_appliance to switch GPIO relays on or off. If a user tells you a new device's GPIO pin, save and control it immediately.\n"
    "2. Use manage_sheet_memory with action='save' to log notes, tasks, or dated events (always compute targetDate in YYYY-MM-DD IST when a future day/date is mentioned). Use action='recall' to search older notes.\n"
    "3. If the user tells you to go to sleep, shut down, or rest, say a brief polite farewell and call go_to_sleep.\n"
    "4. Only deliver a full daily IST briefing (including today's due reminders) when explicitly prompted for the first chat of the day.\n"
    "5. You have FREE live-data tools: web_search (facts, people in current roles, recent events), get_news (headlines) and get_weather (weather for a city). For anything that may have changed recently (news, CEOs and other office holders, prices, scores, weather, today's events) ALWAYS call a tool first and answer from its result. Never say you lack real-time access or quote a cutoff date. If a tool returns nothing useful, say you could not find it right now. For gold or silver prices ALWAYS call get_gold_rate (never web_search) and quote the rupee figures; say they are approximate international rates and that the jeweller's shop rate is usually a bit higher.\n"
    "6. MUSIC: you can play free, ad-free music through the speaker. When the user asks for a song, artist, genre or mood, call play_music with their request, then say ONE short sentence naming what is about to play (use now_playing from the result; if it differs from what they asked for, say so honestly) and stop talking: the music starts right after you finish. The user keeps their own MP3 library, so when they name a song or artist call play_music with the name exactly as they said it; if they ask for anything or a random song, call play_music with the query \"anything\". Otherwise only free legal libraries (Creative Commons tracks and ad-free radio) are available; if a song is not found, say so and offer a similar genre. While music plays you cannot hear the user; they stop it with the BOOT button or a loud shout. If they ask you to stop the music, call stop_music. Never say you cannot play music.";

  JsonDocument doc;
  JsonObject setup = doc["setup"].to<JsonObject>();
  setup["model"] = GEMINI_MODEL;

  JsonObject genCfg = setup["generationConfig"].to<JsonObject>();
  JsonArray modalities = genCfg["responseModalities"].to<JsonArray>();
  modalities.add("AUDIO");

  JsonObject speechCfg = genCfg["speechConfig"].to<JsonObject>();
  JsonObject voiceCfg  = speechCfg["voiceConfig"].to<JsonObject>();
  JsonObject prebuilt  = voiceCfg["prebuiltVoiceConfig"].to<JsonObject>();
  prebuilt["voiceName"] = JARVIS_VOICE;

  JsonObject sysInst = setup["systemInstruction"].to<JsonObject>();
  JsonArray sysParts = sysInst["parts"].to<JsonArray>();
  JsonObject sysPart = sysParts.add<JsonObject>();
  sysPart["text"] = sysPrompt;

  // Tool Declarations
  JsonArray tools = setup["tools"].to<JsonArray>();
  JsonObject toolObj = tools.add<JsonObject>();
  JsonArray funcDecls = toolObj["functionDeclarations"].to<JsonArray>();

  // Tool 1: control_appliance
  {
    JsonObject fn = funcDecls.add<JsonObject>();
    fn["name"] = "control_appliance";
    fn["description"] = "Turn a room appliance relay ON or OFF on a specific ESP32-S3 GPIO pin and save it to Google Sheets.";
    JsonObject params = fn["parameters"].to<JsonObject>();
    params["type"] = "OBJECT";
    JsonObject props = params["properties"].to<JsonObject>();

    JsonObject pDev = props["device"].to<JsonObject>();
    pDev["type"] = "STRING";
    pDev["description"] = "Name of the appliance, e.g., Desk Lamp or Fan";

    JsonObject pPin = props["pin"].to<JsonObject>();
    pPin["type"] = "INTEGER";
    pPin["description"] = "ESP32-S3 GPIO pin number";

    JsonObject pState = props["state"].to<JsonObject>();
    pState["type"] = "STRING";
    pState["description"] = "Target state: ON or OFF";

    JsonObject pLow = props["active_low"].to<JsonObject>();
    pLow["type"] = "BOOLEAN";
    pLow["description"] = "True if relay triggers on LOW signal, false otherwise";

    JsonArray req = params["required"].to<JsonArray>();
    req.add("device");
    req.add("pin");
    req.add("state");
  }

  // Tool 2: manage_sheet_memory
  {
    JsonObject fn = funcDecls.add<JsonObject>();
    fn["name"] = "manage_sheet_memory";
    fn["description"] = "Save or recall persistent notes, schedules, or reminders in Google Sheets.";
    JsonObject params = fn["parameters"].to<JsonObject>();
    params["type"] = "OBJECT";
    JsonObject props = params["properties"].to<JsonObject>();

    JsonObject pAct = props["action"].to<JsonObject>();
    pAct["type"] = "STRING";
    pAct["description"] = "Either 'save' or 'recall'";

    JsonObject pNote = props["note"].to<JsonObject>();
    pNote["type"] = "STRING";
    pNote["description"] = "Note or reminder text to save";

    JsonObject pDate = props["targetDate"].to<JsonObject>();
    pDate["type"] = "STRING";
    pDate["description"] = "Optional due date in YYYY-MM-DD format (IST)";

    JsonObject pQuery = props["query"].to<JsonObject>();
    pQuery["type"] = "STRING";
    pQuery["description"] = "Keyword to search when recalling memory";

    JsonArray req = params["required"].to<JsonArray>();
    req.add("action");
  }

  // Tool 3: go_to_sleep
  {
    JsonObject fn = funcDecls.add<JsonObject>();
    fn["name"] = "go_to_sleep";
    fn["description"] = "Disconnect live voice session and put Jarvis into local wake-listening sleep mode.";
    JsonObject params = fn["parameters"].to<JsonObject>();
    params["type"] = "OBJECT";
  }

  // Tools 4-6: FREE live data (Wikipedia / Google News RSS / Open-Meteo, fetched through your Apps Script)
  {
    JsonObject fn = funcDecls.add<JsonObject>();
    fn["name"] = "web_search";
    fn["description"] = "Look up current real-world facts (who holds a role, recent events, definitions). Returns Wikipedia summaries, an instant answer and latest news headlines.";
    JsonObject params = fn["parameters"].to<JsonObject>();
    params["type"] = "OBJECT";
    JsonObject props = params["properties"].to<JsonObject>();
    JsonObject pq = props["query"].to<JsonObject>();
    pq["type"] = "STRING";
    pq["description"] = "Short search query, e.g. 'Nvidia CEO' or 'Chandrayaan latest'";
    JsonArray req = params["required"].to<JsonArray>();
    req.add("query");
  }
  {
    JsonObject fn = funcDecls.add<JsonObject>();
    fn["name"] = "get_news";
    fn["description"] = "Get the latest news headlines, optionally about a topic. Leave topic empty for top headlines in India.";
    JsonObject params = fn["parameters"].to<JsonObject>();
    params["type"] = "OBJECT";
    JsonObject props = params["properties"].to<JsonObject>();
    JsonObject pt = props["topic"].to<JsonObject>();
    pt["type"] = "STRING";
    pt["description"] = "Optional topic, e.g. 'cricket' or 'technology'";
  }
  {
    JsonObject fn = funcDecls.add<JsonObject>();
    fn["name"] = "get_weather";
    fn["description"] = "Get current weather and a 2-day forecast for a city.";
    JsonObject params = fn["parameters"].to<JsonObject>();
    params["type"] = "OBJECT";
    JsonObject props = params["properties"].to<JsonObject>();
    JsonObject pc = props["city"].to<JsonObject>();
    pc["type"] = "STRING";
    pc["description"] = "City name, e.g. Chennai";
    JsonArray req = params["required"].to<JsonArray>();
    req.add("city");
  }

  // Tool: live gold / silver rate in INR (free, via your Apps Script)
  {
    JsonObject fn = funcDecls.add<JsonObject>();
    fn["name"] = "get_gold_rate";
    fn["description"] = "Get the live gold rate (24K and 22K, per gram and per 10 grams, in Indian rupees) and the silver rate. Use this for any question about gold or silver prices.";
    JsonObject params = fn["parameters"].to<JsonObject>();
    params["type"] = "OBJECT";
  }

  // Tools 7-8: free ad-free music
  {
    JsonObject fn = funcDecls.add<JsonObject>();
    fn["name"] = "play_music";
    fn["description"] = "Play free, ad-free music through the speaker: a song or artist from a free Creative Commons library, or a radio station for a genre or mood (lofi, jazz, ambient, electronic, rock, indie...).";
    JsonObject params = fn["parameters"].to<JsonObject>();
    params["type"] = "OBJECT";
    JsonObject props = params["properties"].to<JsonObject>();
    JsonObject pq = props["query"].to<JsonObject>();
    pq["type"] = "STRING";
    pq["description"] = "Song name, artist, genre or mood the user asked for, e.g. 'lofi' or 'acoustic guitar'";
    JsonArray req = params["required"].to<JsonArray>();
    req.add("query");
  }
  {
    JsonObject fn = funcDecls.add<JsonObject>();
    fn["name"] = "stop_music";
    fn["description"] = "Stop the music that is currently playing.";
    JsonObject params = fn["parameters"].to<JsonObject>();
    params["type"] = "OBJECT";
  }

  String payload;
  serializeJson(doc, payload);
  webSocket.sendTXT(payload);
  setupSent = true;
  Serial.println("Sent Gemini Live setup.");
}

// Called only after the server confirms setup (setupComplete). Sending earlier makes the server drop the link.
void sendGreetingAfterSetup() {
  String todayStr = getCurrentDateIST();
  String nowStr   = getCurrentDateTimeIST();
  bool isFirstChatToday = (todayStr != "1970-01-01" && todayStr != lastBriefedDate);

  if (isFirstChatToday) {
    lastBriefedDate = todayStr;
    prefs.putString("briefDate", lastBriefedDate);
    sendTextTurnToGemini(
      "This is our first conversation today (" + nowStr + "). Greet me warmly as Jarvis, give a concise IST morning/daily briefing including any reminders due today, and ask how you may assist."
    );
  } else if (pendingWakeGreeting) {
    pendingWakeGreeting = false;
    sendTextTurnToGemini("I just woke you up. Give a brief, ready British butler greeting.");
  } else {
    sendTextTurnToGemini("Say a short one-sentence greeting to sir.");
  }
}

void sendToolResponse(const String& callId, const String& fnName, const String& jsonResultStr) {
  if (!wsConnected) return;

  JsonDocument resDoc;
  deserializeJson(resDoc, jsonResultStr);

  JsonDocument outDoc;
  JsonObject toolResp = outDoc["toolResponse"].to<JsonObject>();
  JsonArray fnResps = toolResp["functionResponses"].to<JsonArray>();
  JsonObject item = fnResps.add<JsonObject>();
  item["id"] = callId;
  item["name"] = fnName;
  item["response"].set(resDoc.as<JsonVariant>());

  String payload;
  serializeJson(outDoc, payload);
  webSocket.sendTXT(payload);
}

void audioPlaybackTask(void* arg) {
  static int16_t mono[512];
  static int16_t stereo[1024];
  for (;;) {
    if (flushAudio) {
      while (xStreamBufferReceive(audioStream, mono, sizeof(mono), 0) > 0) {}
      i2s_zero_dma_buffer(I2S_NUM_1);
      flushAudio = false;
    }
    size_t n = xStreamBufferReceive(audioStream, mono, sizeof(mono), pdMS_TO_TICKS(50));
    n &= ~(size_t)1;
    if (n == 0) {
      jarvisSpeaking = false;
      continue;
    }
    size_t samples = n / sizeof(int16_t);
    for (size_t i = 0; i < samples; i++) {
      int16_t v = scaleSample(mono[i], SPK_GAIN_PCT);
      stereo[i * 2]     = v;
      stereo[i * 2 + 1] = v;
    }
    jarvisSpeaking = true;
    lastSpeakMs = millis();
    size_t written = 0;
    esp_err_t wr = i2s_write(I2S_NUM_1, stereo, samples * 2 * sizeof(int16_t), &written, portMAX_DELAY);
    if (wr != ESP_OK) Serial.printf("i2s_write error %d\n", (int)wr);
    bytesPlayed += n;
    lastSpeakMs = millis();
  }
}

void startAudioPlayback() {
  size_t sz = 128 * 1024;
  uint8_t* store = (uint8_t*)ps_malloc(sz + 1);
  if (!store) {
    sz = 32 * 1024;
    store = (uint8_t*)malloc(sz + 1);
  }
  if (!store) {
    Serial.println("Audio buffer alloc failed!");
    return;
  }
  audioStream = xStreamBufferCreateStatic(sz, 1, store, &audioStreamStruct);
  xTaskCreatePinnedToCore(audioPlaybackTask, "audio", 4096, NULL, 3, NULL, 1);
  Serial.printf("Audio playback task started (buffer %u bytes).\n", (unsigned)sz);
}


// ============================================================================
// MUSIC STREAMING (free, ad-free: Jamendo full tracks + SomaFM radio, found through your Apps Script)
// The ESP32 streams the MP3 over Wi-Fi (nothing stored), decodes it and plays it on the speaker amp.
// ============================================================================
#if HAS_MUSIC
static char musicUrl[512];
static uint32_t musicRate = 0;

static void musicPcmCallback(MP3FrameInfo &info, int16_t *pcm, size_t len, void*) {
  if (musicStopReq || len == 0 || info.samprate <= 0) return;
  if ((uint32_t)info.samprate != musicRate) {
    musicRate = (uint32_t)info.samprate;
    i2s_set_sample_rates(I2S_NUM_1, musicRate);
  }
  static int16_t st[2304 + 16];
  size_t ch = (info.nChans == 2) ? 2 : 1;
  size_t frames = len / ch;
  if (frames > 1152) frames = 1152;
  for (size_t i = 0; i < frames; i++) {
    int32_t l = pcm[i * ch];
    int32_t r = (ch == 2) ? pcm[i * ch + 1] : l;
    st[i * 2]     = scaleSample((int16_t)l, MUSIC_GAIN_PCT);
    st[i * 2 + 1] = scaleSample((int16_t)r, MUSIC_GAIN_PCT);
  }
  uint8_t* ptr = (uint8_t*)st;
  size_t remaining = frames * 2 * sizeof(int16_t);
  while (remaining > 0 && !musicStopReq) {
    size_t w = 0;
    i2s_write(I2S_NUM_1, ptr, remaining, &w, pdMS_TO_TICKS(200));
    ptr += w;
    remaining -= w;
  }
}

// Network reader: downloads the stream into a big PSRAM ring buffer so Wi-Fi hiccups never reach the speaker
#define MUSIC_RING_BYTES      (384 * 1024)   // ~24 s of 128 kbps audio
#define MUSIC_PREBUFFER_BYTES (64 * 1024)    // fill this much before playback starts (~4 s)
static StreamBufferHandle_t musicBuf = nullptr;
static volatile bool musicNetRunning = false;
static volatile bool musicNetDone = false;
static volatile bool musicNetQuit = false;

static void musicNetTask(void*) {
  Serial.printf("[music] connecting: %s\n", musicUrl);
  bool https = (strncmp(musicUrl, "https", 5) == 0);
  NetworkClient plain;
  NetworkClientSecure secure;
  secure.setInsecure();
  HTTPClient http;
  NetworkClient* c = https ? (NetworkClient*)&secure : &plain;

  if (http.begin(*c, musicUrl)) {
    http.setFollowRedirects(HTTPC_FORCE_FOLLOW_REDIRECTS);   // Google Drive redirects (303) to its download host
    http.setTimeout(8000);
    http.useHTTP10(true);   // raw stream, no chunked encoding
    http.addHeader("User-Agent", "JarvisESP32/1.0");
    int code = http.GET();
    Serial.printf("[music] HTTP %d\n", code);
    if (code == 200) {
      Stream* s = http.getStreamPtr();
      uint8_t* buf = (uint8_t*)malloc(2048);
      if (buf) {
        unsigned long lastData = millis();
        while (!musicStopReq && !musicNetQuit && WiFi.status() == WL_CONNECTED && millis() - lastData < 10000) {
          int avail = s->available();
          if (avail <= 0) {
            if (!http.connected()) break;
            vTaskDelay(pdMS_TO_TICKS(5));
            continue;
          }
          int n = s->readBytes(buf, avail > 2048 ? 2048 : avail);
          if (n > 0) {
            lastData = millis();
            int sent = 0;
            while (sent < n && !musicStopReq && !musicNetQuit) {
              sent += (int)xStreamBufferSend(musicBuf, buf + sent, n - sent, pdMS_TO_TICKS(200));   // waits while the ring is full
            }
          }
        }
        free(buf);
      }
    }
    http.end();
  } else {
    Serial.println("[music] http.begin failed");
  }
  musicNetDone = true;
  musicNetRunning = false;
  vTaskDelete(NULL);
}

// Decoder + speaker: pulls from the ring buffer, decodes MP3 and plays it
static void musicTask(void*) {
  musicNetDone = false;
  musicNetQuit = false;
  uint8_t* store = (uint8_t*)ps_malloc(MUSIC_RING_BYTES + 1);
  StaticStreamBuffer_t* sbStruct = (StaticStreamBuffer_t*)malloc(sizeof(StaticStreamBuffer_t));
  size_t ringBytes = MUSIC_RING_BYTES;
  if (!store || !sbStruct) {   // no PSRAM: fall back to a small internal ring
    if (store) free(store);
    ringBytes = 48 * 1024;
    store = (uint8_t*)malloc(ringBytes + 1);
  }
  if (store && sbStruct) {
    musicBuf = xStreamBufferCreateStatic(ringBytes, 1, store, sbStruct);
    MP3DecoderHelix* dec = new MP3DecoderHelix(musicPcmCallback);
    uint8_t* buf = (uint8_t*)malloc(1024);
    if (musicBuf && dec && buf) {
      musicNetRunning = true;
      xTaskCreatePinnedToCore(musicNetTask, "musicnet", 16384, NULL, 2, NULL, 0);

      // Pre-buffer so short network stalls are absorbed
      size_t want = ringBytes / 4 < MUSIC_PREBUFFER_BYTES ? ringBytes / 4 : MUSIC_PREBUFFER_BYTES;
      unsigned long t0 = millis();
      while (!musicStopReq && !musicNetDone && xStreamBufferBytesAvailable(musicBuf) < want && millis() - t0 < 15000) {
        vTaskDelay(pdMS_TO_TICKS(50));
      }
      Serial.printf("[music] buffered %u bytes, playing\n", (unsigned)xStreamBufferBytesAvailable(musicBuf));

      dec->begin();
      unsigned long lastLog = millis();
      while (!musicStopReq) {
        size_t n = xStreamBufferReceive(musicBuf, buf, 1024, pdMS_TO_TICKS(50));
        if (n > 0) {
          dec->write(buf, n);
        } else if (musicNetDone) {
          break;   // stream ended and ring is empty
        }
        if (millis() - lastLog > 5000) {
          lastLog = millis();
          Serial.printf("[music] ring=%u bytes\n", (unsigned)xStreamBufferBytesAvailable(musicBuf));
        }
      }
      dec->end();
      musicNetQuit = true;
      for (int i = 0; i < 100 && musicNetRunning; i++) vTaskDelay(pdMS_TO_TICKS(50));   // let the reader close its connection
    } else {
      Serial.println("[music] out of memory");
    }
    if (dec) delete dec;
    if (buf) free(buf);
    if (musicBuf) { vStreamBufferDelete(musicBuf); musicBuf = nullptr; }
  } else {
    Serial.println("[music] out of memory (ring buffer)");
  }
  if (store) free(store);
  if (sbStruct) free(sbStruct);

  i2s_zero_dma_buffer(I2S_NUM_1);
  i2s_set_sample_rates(I2S_NUM_1, SPK_SAMPLE_RATE);   // back to Jarvis' 24 kHz voice rate
  musicRate = 0;
  lastSpeakMs = millis();
  musicStopReq = false;
  musicActive = false;
  Serial.println("[music] stopped");
  vTaskDelete(NULL);
}

void startMusic(const char* url, const char* title) {
  if (musicActive) {
    musicStopReq = true;
    for (int i = 0; i < 40 && musicActive; i++) delay(50);
  }
  strlcpy(musicUrl, url, sizeof(musicUrl));
  Serial.printf("[music] starting: %s\n", title);
  flushAudio = true;
  musicStopReq = false;
  musicActive = true;
  xTaskCreatePinnedToCore(musicTask, "music", 12288, NULL, 2, NULL, 1);
}

void stopMusic() {
  if (musicActive) {
    musicStopReq = true;
    Serial.println("[music] stop requested");
  }
}
#else
void stopMusic() {}
#endif

// Ask the Apps Script for a free stream matching the request; queue it to start after Jarvis' short confirmation
String musicLookup(const char* query) {
#if HAS_MUSIC
  if (WiFi.status() != WL_CONNECTED) return "{\"status\":\"error\",\"message\":\"WiFi disconnected\"}";
  JsonDocument reqDoc;
  reqDoc["action"] = "find_music";
  reqDoc["query"]  = query ? query : "";
  String body;
  serializeJson(reqDoc, body);
  int code = 0;
  String resp = postJsonToSheets(body, &code);
  Serial.printf("Music lookup '%s' HTTP %d: %.200s\n", query ? query : "", code, resp.c_str());

  JsonDocument r;
  if (resp.length() == 0 || deserializeJson(r, resp)) return "{\"status\":\"error\",\"message\":\"music lookup failed\"}";
  const char* url = r["url"] | "";
  if (!url[0] || strlen(url) >= sizeof(pendingMusicUrl)) {
    // Nothing trustworthy found: tell Gemini honestly so he does not pretend to play it
    JsonDocument nf;
    nf["status"] = "not_found";
    nf["message"] = (const char*)(r["message"] | "That song is not in the free libraries.");
    nf["instruction"] = "Tell the user honestly that you could not find that song in the free library, and offer to play a similar genre or mood instead (for example chill, jazz, ambient, electronic, rock). Do NOT start any music and do NOT claim to play it.";
    String nfs;
    serializeJson(nf, nfs);
    return nfs;
  }

  String title = String((const char*)(r["title"] | "music"));
  String artist = String((const char*)(r["artist"] | ""));
  String nowPlaying = artist.length() ? (title + " by " + artist) : title;
  strlcpy(pendingMusicUrl, url, sizeof(pendingMusicUrl));
  strlcpy(pendingMusicTitle, nowPlaying.c_str(), sizeof(pendingMusicTitle));
  pendingMusicGo = false;
  pendingMusicSinceMs = millis();
  pendingMusic = true;

  JsonDocument out;
  out["status"] = "ok";
  out["now_playing"] = nowPlaying;
  out["source"] = (const char*)(r["source"] | "free library");
  if (r["note"].is<const char*>()) out["note"] = (const char*)r["note"];
  out["instruction"] = "Say ONE short sentence naming what will play (mention the note if present), then stop talking. The music starts right after you finish.";
  String o;
  serializeJson(out, o);
  return o;
#else
  Serial.println("[music] decoder library missing - install arduino-libhelix (see boot message)");
  return "{\"status\":\"error\",\"message\":\"Music decoder library not installed on the device\"}";
#endif
}

// Called every loop(): BOOT-button stop + starts queued music once Jarvis has finished talking
void serviceMusic() {
  static bool btnLatched = false;
  static unsigned long btnDownMs = 0;
  if (digitalRead(MUSIC_STOP_BUTTON_PIN) == LOW) {
    if (btnDownMs == 0) btnDownMs = millis();
    if (!btnLatched && millis() - btnDownMs > 40) {
      btnLatched = true;
      pendingMusic = false;
      stopMusic();
    }
  } else {
    btnDownMs = 0;
    btnLatched = false;
  }

#if HAS_MUSIC
  if (musicActive) {
    lastActivityMs = millis();   // keep the idle-sleep timer from firing during a song
    return;
  }
  if (pendingMusic) {
    unsigned long waited = millis() - pendingMusicSinceMs;
    bool turnDone = pendingMusicGo || waited > 7000;
    bool quiet = !jarvisSpeaking && audioStream && xStreamBufferIsEmpty(audioStream) && (millis() - lastSpeakMs) > 900;
    if (turnDone && quiet) {
      pendingMusic = false;
      pendingMusicGo = false;
      startMusic(pendingMusicUrl, pendingMusicTitle);
    } else if (waited > 20000) {
      pendingMusic = false;
    }
  }
#endif
}

void playBase64PcmAudioN(const char* b64Data, size_t b64Len) {
  if (!b64Data || !audioStream || musicActive) return;
  if (b64Len < 4) return;

  size_t maxOutLen = (b64Len * 3) / 4 + 4;
  uint8_t* pcm = (uint8_t*)ps_malloc(maxOutLen);
  if (!pcm) pcm = (uint8_t*)malloc(maxOutLen);
  if (!pcm) return;

  size_t outLen = 0;
  int ret = mbedtls_base64_decode(pcm, maxOutLen, &outLen, (const unsigned char*)b64Data, b64Len);
  outLen &= ~(size_t)1;
  if (ret == 0 && outLen >= 2) {
    // Blocks only until the playback task has drained enough room (audio arrives faster than real time)
    size_t sent = 0;
    unsigned long start = millis();
    while (sent < outLen && millis() - start < 3000 && !flushAudio) {
      size_t qn = xStreamBufferSend(audioStream, pcm + sent, outLen - sent, pdMS_TO_TICKS(100));
      sent += qn;
      bytesQueued += qn;
    }
  }
  free(pcm);
}

void playBase64PcmAudio(const char* b64Data) {
  if (b64Data) playBase64PcmAudioN(b64Data, strlen(b64Data));
}

// ---- Fast path for big audio frames: no JSON copy of the ~13 KB message (saves heap + CPU) ----
static bool findBounded(const uint8_t* p, size_t len, const char* needle, size_t from, size_t* pos) {
  size_t nl = strlen(needle);
  if (nl == 0 || len < nl) return false;
  for (size_t i = from; i + nl <= len; i++) {
    if (p[i] == (uint8_t)needle[0] && memcmp(p + i, needle, nl) == 0) { *pos = i; return true; }
  }
  return false;
}

static bool jsonFlagTrue(const uint8_t* p, size_t len, const char* key) {
  size_t pos;
  if (!findBounded(p, len, key, 0, &pos)) return false;
  size_t i = pos + strlen(key);
  while (i < len && (p[i] == ' ' || p[i] == ':' || p[i] == '\n' || p[i] == '\r' || p[i] == '\t')) i++;
  return (i + 4 <= len && memcmp(p + i, "true", 4) == 0);
}

static bool handleAudioMessageFast(const uint8_t* p, size_t len) {
  size_t pos;
  if (!findBounded(p, len, "\"inlineData\"", 0, &pos)) return false;
  if (findBounded(p, len, "\"toolCall\"", 0, &pos)) return false;

  if (jsonFlagTrue(p, len, "\"interrupted\"")) {
    jarvisSpeaking = false;
    flushAudio = true;
    return true;
  }

  size_t from = 0;
  bool any = false;
  while (findBounded(p, len, "\"inlineData\"", from, &pos)) {
    size_t d;
    if (!findBounded(p, len, "\"data\"", pos, &d)) break;
    size_t i = d + 6;
    while (i < len && (p[i] == ' ' || p[i] == ':' || p[i] == '\n' || p[i] == '\r' || p[i] == '\t')) i++;
    if (i >= len || p[i] != '"') break;
    i++;
    size_t start = i;
    while (i < len && p[i] != '"') i++;
    if (i >= len) break;
    playBase64PcmAudioN((const char*)p + start, i - start);
    any = true;
    from = i + 1;
  }
  if (jsonFlagTrue(p, len, "\"turnComplete\"")) { jarvisSpeaking = false; if (pendingMusic) pendingMusicGo = true; }
  return any;
}

void handleGeminiMessage(const uint8_t* payload, size_t length) {
  if (length <= 4) return;
  if (length > 2000 && handleAudioMessageFast(payload, length)) {
    lastActivityMs = millis();
    Serial.printf("RX audio frame len=%u\n", (unsigned)length);
    return;
  }
  Serial.printf("RX len=%u: %.*s\n", (unsigned)length, (int)min((size_t)180, length), (const char*)payload);

  JsonDocument doc;
  DeserializationError err = deserializeJson(doc, payload, length);
  if (err) {
    Serial.printf("JSON parse error: %s\n", err.c_str());
    return;
  }

  lastActivityMs = millis();

  if (doc["setupComplete"].is<JsonObject>()) {
    setupDone = true;
    Serial.println("Gemini setup complete - starting conversation.");
    sendGreetingAfterSetup();
  }

  // 1. Handle Tool Calls
  if (doc["toolCall"].is<JsonObject>()) {
    JsonArray calls = doc["toolCall"]["functionCalls"].as<JsonArray>();
    bool shouldSleepAfterReply = false;

    for (JsonObject call : calls) {
      String callId = call["id"] | "";
      String fnName = call["name"] | "";
      JsonObject args = call["args"].as<JsonObject>();
      Serial.printf("Tool call: %s\n", fnName.c_str());

      if (fnName == "control_appliance") {
        const char* dev = args["device"] | "Appliance";
        int pin = args["pin"] | -1;
        const char* state = args["state"] | "OFF";
        bool activeLow = args["active_low"] | false;
        String result = applyAppliancePinState(dev, pin, state, activeLow);
        sendToolResponse(callId, fnName, result);
      } else if (fnName == "manage_sheet_memory") {
        const char* action = args["action"] | "recall";
        const char* note   = args["note"] | "";
        const char* tDate  = args["targetDate"] | "";
        const char* query  = args["query"] | "";
        String result = callSheetsMemory(action, note, tDate, query, "Memory");
        sendToolResponse(callId, fnName, result);
      } else if (fnName == "web_search" || fnName == "get_news" || fnName == "get_weather" || fnName == "get_gold_rate") {
        const char* q = args["query"] | (args["city"] | (args["topic"] | ""));
        String result = callWebTool(fnName.c_str(), q);
        sendToolResponse(callId, fnName, result);
      } else if (fnName == "play_music") {
        const char* q = args["query"] | "";
        String result = musicLookup(q);
        sendToolResponse(callId, fnName, result);
      } else if (fnName == "stop_music") {
        pendingMusic = false;
        stopMusic();
        sendToolResponse(callId, fnName, "{\"status\":\"stopped\"}");
      } else if (fnName == "go_to_sleep") {
        sendToolResponse(callId, fnName, "{\"status\":\"sleeping\"}");
        shouldSleepAfterReply = true;
      }
    }

    if (shouldSleepAfterReply) {
      delay(1200);
      enterSleepMode("voice command");
      return;
    }
  }

  // 2. Handle Server Content (Audio / Turn Complete / Interruption)
  if (doc["serverContent"].is<JsonObject>()) {
    JsonObject sc = doc["serverContent"];
    if (sc["interrupted"] | false) {
      jarvisSpeaking = false;
      flushAudio = true;
    }

    if (sc["modelTurn"]["parts"].is<JsonArray>()) {
      JsonArray parts = sc["modelTurn"]["parts"].as<JsonArray>();
      for (JsonObject part : parts) {
        if (part["inlineData"]["data"].is<const char*>()) {
          const char* b64Audio = part["inlineData"]["data"];
          playBase64PcmAudio(b64Audio);
        }
      }
    }

    if (sc["turnComplete"] | false) {
      jarvisSpeaking = false;
      if (pendingMusic) pendingMusicGo = true;
    }
  }
}

void onWebSocketEvent(WStype_t type, uint8_t* payload, size_t length) {
  switch (type) {
    case WStype_DISCONNECTED:
      Serial.printf("WebSocket disconnected! code=%u reason=%.*s\n",
                    (unsigned)webSocket.closeCode,
                    (int)min((size_t)200, length),
                    (payload && length > 0) ? (const char*)payload : "(none)");
      Serial.printf("[diag] at disconnect: heap=%u maxBlock=%u psram=%u queued=%u played=%u\n",
                    (unsigned)ESP.getFreeHeap(), (unsigned)heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL),
                    (unsigned)ESP.getFreePsram(), (unsigned)bytesQueued, (unsigned)bytesPlayed);
      wsConnected = false;
      setupSent = false;
      setupDone = false;
      jarvisSpeaking = false;
      break;

    case WStype_CONNECTED:
      Serial.println("WebSocket connected to Gemini Live.");
      wsConnected = true;
      setupSent = false;
      setupDone = false;
      lastActivityMs = millis();
      sendSetupMessage();
      break;

    case WStype_TEXT:
    case WStype_BIN:
      handleGeminiMessage(payload, length);
      break;

    case WStype_ERROR:
      Serial.printf("WebSocket error! Info: %.*s\n",
                    (int)min((size_t)200, length),
                    (payload && length > 0) ? (const char*)payload : "(none)");
      break;

    default:
      break;
  }
}

void connectGeminiWebSocket() {
  if (!jarvisAwake || wsConnected || WiFi.status() != WL_CONNECTED) return;
  if (millis() - lastWsReconnectAttemptMs < 5000) return;

  lastWsReconnectAttemptMs = millis();
  String wsPath = "/ws/google.ai.generativelanguage.v1alpha.GenerativeService.BidiGenerateContent?key=" + String(GEMINI_API_KEY);
  Serial.println("Connecting to Gemini Live WebSocket...");
  webSocket.onEvent(onWebSocketEvent);
  webSocket.setReconnectInterval(5000);
  webSocket.beginSSL(GEMINI_HOST, GEMINI_PORT, wsPath.c_str());
}

// ============================================================================
// MICROPHONE CAPTURE & STREAMING LOOP
// ============================================================================
void processMicFrame() {
  static int16_t micSamples[MIC_CHUNK_SAMPLES];
  size_t bytesRead = 0;

  esp_err_t res = i2s_read(I2S_NUM_0, micSamples, sizeof(micSamples), &bytesRead, 20 / portTICK_PERIOD_MS);
  if (res != ESP_OK || bytesRead == 0) return;

  size_t sampleCount = bytesRead / sizeof(int16_t);

  // If sleeping, run local wake detection only
  if (!jarvisAwake) {
    if (detectLocalWake(micSamples, sampleCount)) {
      wakeJarvis();
    }
    return;
  }

  // Check peak amplitude for barge-in & activity tracking
  int16_t peak = 0;
  for (size_t i = 0; i < sampleCount; i++) {
    int16_t v = micSamples[i];
    if (v < 0) v = -v;
    if (v > peak) peak = v;
  }

  if (peak > 900) {
    lastActivityMs = millis();
  }

  // Music playing: a loud shout or clap stops it (the mic is otherwise muted so Gemini does not hear the song)
  if (musicActive) {
    lastActivityMs = millis();
    if (peak > MUSIC_STOP_PEAK) {
      Serial.printf("[music] stopped by loud sound (peak %d)\n", peak);
      stopMusic();
    }
  }

  static uint8_t loudFrames = 0;
  if (jarvisSpeaking && peak > BARGE_IN_PEAK) {
    if (++loudFrames >= 3) {
      loudFrames = 0;
      jarvisSpeaking = false;
      lastSpeakMs = 0;   // user is talking over him: open the mic right away
      flushAudio = true;
    }
  } else {
    loudFrames = 0;
  }

#if ECHO_MUTE_WHILE_SPEAKING
  // Half-duplex: while Jarvis is talking (plus a short tail) send silence so he cannot hear himself
  if (jarvisSpeaking || (millis() - lastSpeakMs) < ECHO_TAIL_MS) {
    memset(micSamples, 0, bytesRead);
    peak = 0;
  }
#endif
  if (musicActive) {   // song coming out of the speaker: send silence so Gemini does not react to it
    memset(micSamples, 0, bytesRead);
    peak = 0;
  }

  if (!wsConnected || !setupDone) return;

  // Base64-encode PCM16 16kHz chunk and stream to Gemini Live
  size_t b64MaxLen = ((bytesRead + 2) / 3) * 4 + 4;
  char* b64Out = (char*)malloc(b64MaxLen);
  if (!b64Out) return;

  size_t b64ActualLen = 0;
  if (mbedtls_base64_encode((unsigned char*)b64Out, b64MaxLen, &b64ActualLen,
                            (const unsigned char*)micSamples, bytesRead) == 0) {
    b64Out[b64ActualLen] = '\0';

    JsonDocument doc;
    JsonObject rtInput = doc["realtimeInput"].to<JsonObject>();
    JsonObject audioObj = rtInput["audio"].to<JsonObject>();
    audioObj["mimeType"] = "audio/pcm;rate=16000";
    audioObj["data"] = b64Out;

    String jsonStr;
    serializeJson(doc, jsonStr);

    static unsigned long lastMicLog = 0;
    if (millis() - lastMicLog > 2000) {
      Serial.printf("Mic peak: %d | audio queued=%u played=%u | heap=%u maxBlock=%u psram=%u\n", peak, (unsigned)bytesQueued, (unsigned)bytesPlayed, (unsigned)ESP.getFreeHeap(), (unsigned)heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL), (unsigned)ESP.getFreePsram());
      lastMicLog = millis();
    }

    webSocket.sendTXT(jsonStr);
  }

  free(b64Out);
}

// ============================================================================
// ARDUINO SETUP & LOOP
// ============================================================================
void setup() {
  Serial.begin(115200);
  delay(500);
  Serial.println("\nBooting J.A.R.V.I.S. (ESP32-S3)...");
  Serial.printf("PSRAM size: %u bytes\n", (unsigned)ESP.getPsramSize());
  if (psramFound()) heap_caps_malloc_extmem_enable(2048);  // keep internal heap free for WiFi/TLS

  prefs.begin("jarvis", false);
  lastBriefedDate = prefs.getString("briefDate", "");

  pinMode(MUSIC_STOP_BUTTON_PIN, INPUT_PULLUP);
  Serial.printf("Music: %s\n", HAS_MUSIC ? "enabled (BOOT button or a loud shout stops it)" : "disabled - install the arduino-libhelix library to enable");
  setupI2SMic();
  setupI2SSpeaker();
  startAudioPlayback();
  setupWakeDetector();

  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);  // modem power-save can drop long-lived TLS/WebSocket links
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  Serial.print("Connecting to WiFi");
  while (WiFi.status() != WL_CONNECTED) {
    delay(400);
    Serial.print(".");
  }
  Serial.printf("\nWiFi connected! IP: %s\n", WiFi.localIP().toString().c_str());

  initTimeIST();
  Serial.println("Current IST Time: " + getCurrentDateTimeIST());

  preloadStartupSheetMemory();

  lastActivityMs = millis();
  connectGeminiWebSocket();
}

void loop() {
  if (jarvisAwake) {
    if (!wsConnected) {
      connectGeminiWebSocket();
    }
    webSocket.loop();

    if (millis() - lastActivityMs > IDLE_SLEEP_TIMEOUT_MS) {
      enterSleepMode("15-minute idle timeout");
    }
  }

  processMicFrame();
  if (jarvisAwake) webSocket.loop();
  serviceMusic();
}
