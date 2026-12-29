#include <Wire.h>
#include <LittleFS.h>
#include <NimBLEDevice.h>
#include "esp_sleep.h"
#include "esp32-hal-cpu.h"

// Pin Map (3.3V Logic Only!)
#define PIN_SDA      21
#define PIN_SCL      22
#define PIN_WAKE     GPIO_NUM_33
#define PIN_BUZZ     25
#define PIN_BTN      0   // Onboard ESP32 DevKit BOOT button (active-LOW after boot)
#define PIN_OLED_RST 4   // Optional Wemos 0.66" OLED RST pin (unconnected on 4-wire hookup)

// Bench test: 30s idle arms alarm (change to 180000UL for 3-min real cafe stops)
#define ALARM_IDLE_MS 30000UL

// Saddle-bag default: keep 5V USB power banks from auto-shutting off when parked.
// Set false (or toggle live via BLE cmd 0x04) when using a direct LiPo or trickle-mode bank.
#define POWERBANK_KEEPALIVE_DEFAULT true

// SparkFun Default I2C Addresses + Optional V1 Wemos 0.66" 64x48 SSD1306 OLED
#define ADDR_ACCEL     0x1D // SEN-12756 (MMA8452Q)
#define ADDR_GYRO      0x69 // SEN-11977 (ITG-3200)
#define ADDR_BARO      0x60 // SEN-11084 (MPL3115A2)
#define ADDR_OLED_PRI  0x3C // Wemos 0.66" 64x48 SSD1306 OLED primary I2C address
#define ADDR_OLED_ALT  0x3D // Wemos 0.66" 64x48 SSD1306 OLED alternate jumper address

// BLE UUIDs
#define SVC_POD_UUID "6E400001-B5A3-F393-E0A9-E50E24DCCA9E"
#define CHR_POD_CTRL "6E400002-B5A3-F393-E0A9-E50E24DCCA9E"
#define CHR_POD_TX   "6E400003-B5A3-F393-E0A9-E50E24DCCA9E"

#define RIDE_LOG_PATH "/ride.bin"

struct __attribute__((packed)) RideRecord {
  uint32_t unixSec;
  int16_t  sway10;
  int16_t  lurch100;
  int16_t  chatter100;
  uint16_t airMs;
  uint16_t whipDeg10;
  uint16_t landG100;
  uint16_t totalJumps;
  uint16_t surfAndDrop;
  uint16_t dropperDrops;
  int16_t  vSpeedCmps;
};

// Persisted across deep-sleep wakes
RTC_DATA_ATTR int alarmStrikes = 0;
RTC_DATA_ATTR uint32_t rtcEpochBase = 0;
RTC_DATA_ATTR bool usePowerbankKeepalive = POWERBANK_KEEPALIVE_DEFAULT;
RTC_DATA_ATTR bool hasSavedTare = false;
RTC_DATA_ATTR float ux = 0.0f, uy = 0.0f, uz = 1.0f; // Bike "Up" unit vector in sensor frame
RTC_DATA_ATTR float fx = 1.0f, fy = 0.0f, fz = 0.0f; // Bike "Forward" unit vector
RTC_DATA_ATTR float rx = 0.0f, ry = 1.0f, rz = 0.0f; // Bike "Right" unit vector
RTC_DATA_ATTR float gxOff = 0.0f, gyOff = 0.0f, gzOff = 0.0f;

bool bleConnected = false;
bool keepaliveArmed = false;
unsigned long lastKeepalivePulseMs = 0, lastTamperEventMs = 0;

uint32_t syncEpochBase = 0;
unsigned long syncMillisBase = 0;
volatile bool dumpRequested = false;
volatile bool clearRequested = false;
volatile bool tareRequested = false;
volatile bool toggleKeepaliveRequested = false;
File logFile;

unsigned long lastMotionMs = 0, lastLoopUs = 0;
NimBLECharacteristic* pPodTx = nullptr;

// 200 Hz Bike-Frame Fusion & 1 Hz Window State
float rollAngle = 0.0f, pitchAngle = 0.0f;
float lpFore = 0.0f, lpVert = 1.0f, prevHpVert = 0.0f, peakHpVert = 0.0f;
float minRoll = 999.0f, maxRoll = -999.0f;
float minFore = 99.0f, maxFore = -99.0f, chatterSqSum = 0.0f;
uint16_t zcrCount = 0, sampleCount = 0;

// MTB Jump & Whip State
bool inAir = false;
unsigned long takeoffMs = 0, awaitingLandPeakUntil = 0;
float airYawInt = 0.0f, maxAirWhip = 0.0f, currentLandPeakG = 0.0f;
uint16_t latchedAirMs = 0, latchedWhipDeg10 = 0, latchedLandG100 = 0, totalJumps = 0;

// Pure-IMU + Barometric Dropper Post Estimator State
float postVel = 0.0f, postDispMm = 0.0f, prevLinVert = 0.0f;
unsigned long strokeStartMs = 0;
bool trackingDrop = false;
uint8_t dropperState = 0; // 0=UP, 1=MID, 2=SLAMMED
uint16_t dropperDrops = 0, seatedPedalTicks = 0;

// 1 Hz Non-Blocking Barometric Altimeter State (MPL3115A2 @ 0x60)
bool hasBaro = false, baroPrimed = false;
float baroAltM = 0.0f, prevBaroAltM = 0.0f, baroVSpeedMps = 0.0f;

// Diagnostics, Non-Blocking UI Chirp, Onboard BOOT Button & 0.66" 64x48 OLED State
bool fsMounted = false;
uint32_t loggedBytes = 0;
uint32_t i2cErrCount = 0;
uint8_t lastWhoAccel = 0, lastWhoGyro = 0, lastWhoBaro = 0;
bool lastAccelOk = false, lastGyroOk = false;
unsigned long chirpOffMs = 0;

// Display snapshots (persist across 1 Hz resets so external pack OLED is readable after stopping)
float dispSwayDeg = 0.0f, dispLurchG = 0.0f, dispRmsChat = 0.0f, liveMagG = 1.0f;
uint8_t dispSurface = 0;
uint16_t lastJumpAirMs = 0, lastJumpWhipDeg10 = 0, lastJumpLandG100 = 0;

enum OledPage : uint8_t {
  OLED_PAGE_LIVE = 0, // 1 Hz ride metrics (Sway, Lurch, VSpd, Dropper, Surface/Jumps)
  OLED_PAGE_IMU  = 1, // 4 Hz live Roll, Pitch, |G|, Chatter & learned sensor mount angle
  OLED_PAGE_MTB  = 2, // Latched last jump Air/Whip/LandG + Dropper + Baro Altitude
  OLED_PAGE_DIAG = 3, // I2C bus health, wire error count, flash records & alarm countdown
  OLED_PAGE_OFF  = 4, // Stealth / screen sleep (0xAE)
  OLED_PAGE_COUNT = 5
};

enum OledPopup : uint8_t {
  POPUP_NONE    = 0,
  POPUP_BOOT    = 1,
  POPUP_TARE_OK = 2,
  POPUP_JUMP    = 3
};

bool oledOnline = false, oledPowered = false;
uint8_t oledAddr = ADDR_OLED_PRI;
uint8_t oledPage = OLED_PAGE_LIVE;
uint8_t oledPopup = POPUP_NONE;
unsigned long oledPopupUntilMs = 0, oledPowerOffAtMs = 0, lastOledRenderMs = 0;
uint8_t oledBuf[6][64];
uint8_t oledDirtyMask = 0;

// BOOT button (GPIO 0) debounce + 3s hands-free Auto-Tare countdown
bool btnLastRaw = false, btnStablePressed = false, btnLongHandled = false;
unsigned long btnDebounceMs = 0, btnPressStartMs = 0;
bool tareCountdownActive = false;
unsigned long tareCountdownStartMs = 0;
int tareCountdownLastSec = 0;

// Compact 5x7 ASCII font (0x20..0x7E), bits 0..6 only so (glyph << 1) leaves 1px row spacing
static const uint8_t FONT5X7[95][5] = {
  {0x00,0x00,0x00,0x00,0x00}, // ' '
  {0x00,0x00,0x5F,0x00,0x00}, // '!'
  {0x00,0x07,0x00,0x07,0x00}, // '"'
  {0x14,0x7F,0x14,0x7F,0x14}, // '#'
  {0x24,0x2A,0x7F,0x2A,0x12}, // '$'
  {0x23,0x13,0x08,0x64,0x62}, // '%'
  {0x36,0x49,0x55,0x22,0x50}, // '&'
  {0x00,0x05,0x03,0x00,0x00}, // '\''
  {0x00,0x1C,0x22,0x41,0x00}, // '('
  {0x00,0x41,0x22,0x1C,0x00}, // ')'
  {0x14,0x08,0x3E,0x08,0x14}, // '*'
  {0x08,0x08,0x3E,0x08,0x08}, // '+'
  {0x00,0x50,0x30,0x00,0x00}, // ','
  {0x08,0x08,0x08,0x08,0x08}, // '-'
  {0x00,0x60,0x60,0x00,0x00}, // '.'
  {0x20,0x10,0x08,0x04,0x02}, // '/'
  {0x3E,0x51,0x49,0x45,0x3E}, // '0'
  {0x00,0x42,0x7F,0x40,0x00}, // '1'
  {0x42,0x61,0x51,0x49,0x46}, // '2'
  {0x21,0x41,0x45,0x4B,0x31}, // '3'
  {0x18,0x14,0x12,0x7F,0x10}, // '4'
  {0x27,0x45,0x45,0x45,0x39}, // '5'
  {0x3C,0x4A,0x49,0x49,0x30}, // '6'
  {0x01,0x71,0x09,0x05,0x03}, // '7'
  {0x36,0x49,0x49,0x49,0x36}, // '8'
  {0x06,0x49,0x49,0x29,0x1E}, // '9'
  {0x00,0x36,0x36,0x00,0x00}, // ':'
  {0x00,0x56,0x36,0x00,0x00}, // ';'
  {0x08,0x14,0x22,0x41,0x00}, // '<'
  {0x14,0x14,0x14,0x14,0x14}, // '='
  {0x00,0x41,0x22,0x14,0x08}, // '>'
  {0x02,0x01,0x51,0x09,0x06}, // '?'
  {0x32,0x49,0x79,0x41,0x3E}, // '@'
  {0x7E,0x11,0x11,0x11,0x7E}, // 'A'
  {0x7F,0x49,0x49,0x49,0x36}, // 'B'
  {0x3E,0x41,0x41,0x41,0x22}, // 'C'
  {0x7F,0x41,0x41,0x22,0x1C}, // 'D'
  {0x7F,0x49,0x49,0x49,0x41}, // 'E'
  {0x7F,0x09,0x09,0x09,0x01}, // 'F'
  {0x3E,0x41,0x49,0x49,0x7A}, // 'G'
  {0x7F,0x08,0x08,0x08,0x7F}, // 'H'
  {0x00,0x41,0x7F,0x41,0x00}, // 'I'
  {0x20,0x40,0x41,0x3F,0x01}, // 'J'
  {0x7F,0x08,0x14,0x22,0x41}, // 'K'
  {0x7F,0x40,0x40,0x40,0x40}, // 'L'
  {0x7F,0x02,0x0C,0x02,0x7F}, // 'M'
  {0x7F,0x04,0x08,0x10,0x7F}, // 'N'
  {0x3E,0x41,0x41,0x41,0x3E}, // 'O'
  {0x7F,0x09,0x09,0x09,0x06}, // 'P'
  {0x3E,0x41,0x51,0x21,0x5E}, // 'Q'
  {0x7F,0x09,0x19,0x29,0x46}, // 'R'
  {0x46,0x49,0x49,0x49,0x31}, // 'S'
  {0x01,0x01,0x7F,0x01,0x01}, // 'T'
  {0x3F,0x40,0x40,0x40,0x3F}, // 'U'
  {0x1F,0x20,0x40,0x20,0x1F}, // 'V'
  {0x3F,0x40,0x38,0x40,0x3F}, // 'W'
  {0x63,0x14,0x08,0x14,0x63}, // 'X'
  {0x07,0x08,0x70,0x08,0x07}, // 'Y'
  {0x61,0x51,0x49,0x45,0x43}, // 'Z'
  {0x00,0x7F,0x41,0x41,0x00}, // '['
  {0x02,0x04,0x08,0x10,0x20}, // '\\'
  {0x00,0x41,0x41,0x7F,0x00}, // ']'
  {0x04,0x02,0x01,0x02,0x04}, // '^'
  {0x40,0x40,0x40,0x40,0x40}, // '_'
  {0x00,0x01,0x02,0x04,0x00}, // '`'
  {0x20,0x54,0x54,0x54,0x78}, // 'a'
  {0x7F,0x48,0x44,0x44,0x38}, // 'b'
  {0x38,0x44,0x44,0x44,0x20}, // 'c'
  {0x38,0x44,0x44,0x48,0x7F}, // 'd'
  {0x38,0x54,0x54,0x54,0x18}, // 'e'
  {0x08,0x7E,0x09,0x01,0x02}, // 'f'
  {0x18,0x54,0x54,0x54,0x3C}, // 'g'
  {0x7F,0x08,0x04,0x04,0x78}, // 'h'
  {0x00,0x44,0x7D,0x40,0x00}, // 'i'
  {0x20,0x40,0x44,0x3D,0x00}, // 'j'
  {0x7F,0x10,0x28,0x44,0x00}, // 'k'
  {0x00,0x41,0x7F,0x40,0x00}, // 'l'
  {0x7C,0x04,0x18,0x04,0x78}, // 'm'
  {0x7C,0x08,0x04,0x04,0x78}, // 'n'
  {0x38,0x44,0x44,0x44,0x38}, // 'o'
  {0x7C,0x14,0x14,0x14,0x08}, // 'p'
  {0x08,0x14,0x14,0x18,0x7C}, // 'q'
  {0x7C,0x08,0x04,0x04,0x08}, // 'r'
  {0x48,0x54,0x54,0x54,0x20}, // 's'
  {0x04,0x3F,0x44,0x40,0x20}, // 't'
  {0x3C,0x40,0x40,0x20,0x7C}, // 'u'
  {0x1C,0x20,0x40,0x20,0x1C}, // 'v'
  {0x3C,0x40,0x30,0x40,0x3C}, // 'w'
  {0x44,0x28,0x10,0x28,0x44}, // 'x'
  {0x1C,0x50,0x50,0x50,0x3C}, // 'y'
  {0x44,0x64,0x54,0x4C,0x44}, // 'z'
  {0x00,0x08,0x36,0x41,0x00}, // '{'
  {0x00,0x00,0x7F,0x00,0x00}, // '|'
  {0x00,0x41,0x36,0x08,0x00}, // '}'
  {0x08,0x04,0x08,0x10,0x08}  // '~'
};

uint32_t currentUnixTime() {
  if (syncEpochBase > 0) {
    return syncEpochBase + ((millis() - syncMillisBase) / 1000UL);
  }
  return millis() / 1000UL;
}

void writeReg(uint8_t addr, uint8_t reg, uint8_t val) {
  Wire.beginTransmission(addr);
  Wire.write(reg);
  Wire.write(val);
  Wire.endTransmission();
}

bool readRegs(uint8_t addr, uint8_t reg, uint8_t count, uint8_t* dest) {
  Wire.beginTransmission(addr);
  Wire.write(reg);
  if (Wire.endTransmission(false) != 0) return false;
  if (Wire.requestFrom(addr, count) != count) return false;
  for (uint8_t i = 0; i < count; i++) dest[i] = Wire.read();
  return true;
}

void beep(int durationMs, int count = 1) {
  chirpOffMs = 0;
  for (int i = 0; i < count; i++) {
    tone(PIN_BUZZ, 2048);
    delay(durationMs);
    noTone(PIN_BUZZ);
    if (i + 1 < count) delay(80);
  }
}

void startChirp(uint16_t freqHz, unsigned long durationMs) {
  tone(PIN_BUZZ, freqHz);
  chirpOffMs = millis() + durationMs;
  if (chirpOffMs == 0) chirpOffMs = 1;
}

void serviceChirp(unsigned long nowMs) {
  if (chirpOffMs != 0 && (long)(nowMs - chirpOffMs) >= 0) {
    noTone(PIN_BUZZ);
    chirpOffMs = 0;
  }
}

// --- Zero-Dependency Page-Sliced 0.66" 64x48 SSD1306 OLED Driver (Cols 32..95, Pages 0..5) ---

bool i2cProbe(uint8_t addr) {
  Wire.beginTransmission(addr);
  return (Wire.endTransmission() == 0);
}

bool oledCmd(uint8_t cmd) {
  Wire.beginTransmission(oledAddr);
  Wire.write(0x00);
  Wire.write(cmd);
  if (Wire.endTransmission() != 0) {
    oledOnline = false;
    oledDirtyMask = 0;
    return false;
  }
  return true;
}

void oledSetPower(bool on) {
  if (!oledOnline) return;
  if (oledCmd(on ? 0xAF : 0xAE)) {
    oledPowered = on;
    if (on) oledDirtyMask = 0x3F;
  }
}

void oledFormatRow(uint8_t rowBuf[64], const char* text, bool invertBar) {
  uint8_t bg = invertBar ? 0xFF : 0x00;
  memset(rowBuf, bg, 64);
  uint8_t x = 2; // 10 chars * 6px = 60px centered across 64px width
  for (uint8_t i = 0; i < 10 && text[i] != '\0'; i++) {
    char c = text[i];
    if (c < 0x20 || c > 0x7E) c = '?';
    const uint8_t* glyph = FONT5X7[c - 0x20];
    for (uint8_t col = 0; col < 5; col++) {
      uint8_t bits = (uint8_t)(glyph[col] << 1); // bits 1..7 -> 1px top spacing on every row
      rowBuf[x + col] = invertBar ? (uint8_t)(bits ^ 0xFF) : bits;
    }
    x += 6;
  }
}

void oledStageLines(const char* l0, const char* l1, const char* l2,
                    const char* l3, const char* l4, const char* l5, bool invertHeader = true) {
  const char* lines[6] = {l0, l1, l2, l3, l4, l5};
  uint8_t tmp[64];
  for (uint8_t p = 0; p < 6; p++) {
    oledFormatRow(tmp, lines[p], (p == 0) && invertHeader);
    if (memcmp(oledBuf[p], tmp, 64) != 0) {
      memcpy(oledBuf[p], tmp, 64);
      oledDirtyMask |= (uint8_t)(1U << p);
    }
  }
}

// Flushes at most ONE 64-byte page (~1.6ms @ 400kHz I2C) so 200Hz (5ms) IMU ticks never stall
void oledFlushOnePage() {
  if (!oledOnline || !oledPowered || oledDirtyMask == 0) return;
  uint8_t page = 0;
  while (page < 6 && !(oledDirtyMask & (1U << page))) page++;
  if (page >= 6) { oledDirtyMask = 0; return; }

  // Wemos 0.66" 64x48 glass starts at SSD1306 column 32 (0x20 -> low nibble 0x00, high nibble 0x12)
  Wire.beginTransmission(oledAddr);
  Wire.write(0x00);
  Wire.write((uint8_t)(0xB0 | page));
  Wire.write(0x00);
  Wire.write(0x12);
  if (Wire.endTransmission() != 0) {
    oledOnline = false;
    oledDirtyMask = 0;
    return;
  }

  for (uint8_t half = 0; half < 2; half++) {
    Wire.beginTransmission(oledAddr);
    Wire.write(0x40);
    Wire.write(&oledBuf[page][half * 32], 32);
    if (Wire.endTransmission() != 0) {
      oledOnline = false;
      oledDirtyMask = 0;
      return;
    }
  }
  oledDirtyMask &= (uint8_t)~(1U << page);
}

void oledFlushAllSync() {
  for (uint8_t i = 0; i < 6 && oledOnline && oledDirtyMask; i++) {
    oledFlushOnePage();
  }
}

bool initOled() {
  pinMode(PIN_OLED_RST, OUTPUT);
  digitalWrite(PIN_OLED_RST, LOW);
  delay(10);
  digitalWrite(PIN_OLED_RST, HIGH);
  delay(10);

  if (i2cProbe(ADDR_OLED_PRI)) {
    oledAddr = ADDR_OLED_PRI;
  } else if (i2cProbe(ADDR_OLED_ALT)) {
    oledAddr = ADDR_OLED_ALT;
  } else {
    oledOnline = false;
    oledPowered = false;
    return false;
  }

  oledOnline = true;
  const uint8_t initSeq[] = {
    0xAE,       // Display OFF
    0xD5, 0x80, // Clock divide / oscillator
    0xA8, 0x2F, // Multiplex ratio = 47 (48 rows)
    0xD3, 0x00, // Display offset = 0
    0x40,       // Start line = 0
    0x8D, 0x14, // Enable charge pump
    0x20, 0x02, // Page addressing mode
    0xA1,       // Segment remap
    0xC8,       // COM scan descending
    0xDA, 0x12, // COM pins config for 64x48 glass
    0x81, 0xCF, // High outdoor contrast
    0xD9, 0xF1, // Pre-charge
    0xDB, 0x40, // VCOMH
    0xA4,       // Resume display from GDDRAM
    0xA6,       // Normal (non-inverted) pixels
    0xAF        // Display ON
  };
  for (size_t i = 0; i < sizeof(initSeq); i++) {
    if (!oledCmd(initSeq[i])) return false;
  }

  memset(oledBuf, 0, sizeof(oledBuf));
  oledPowered = true;
  oledDirtyMask = 0x3F;
  oledFlushAllSync();
  Serial.printf("[OLED] Wemos 0.66\" 64x48 SSD1306 online at 0x%02X\n", oledAddr);
  return true;
}

void oledRenderFaultScreen() {
  if (!oledOnline) initOled();
  if (!oledOnline) return;
  char r1[11], r2[11], r3[11];
  snprintf(r1, sizeof(r1), "ACC 1D:%s", (lastWhoAccel == 0x2A) ? " OK" : "ERR");
  snprintf(r2, sizeof(r2), "GYR 69:%s", (lastWhoGyro  != 0x00) ? " OK" : "ERR");
  snprintf(r3, sizeof(r3), "BAR 60:%s", (lastWhoBaro  == 0xC4) ? " OK" : " --");
  oledStageLines("I2C FAULT!", r1, r2, r3, "CHK 3V3 & ", "SDA21/CL22", true);
  oledFlushAllSync();
}

void oledUpdateScreen(unsigned long nowMs, bool forceRender = false) {
  if (!oledOnline) return;

  if (oledPowerOffAtMs != 0 && (long)(nowMs - oledPowerOffAtMs) >= 0) {
    oledPowerOffAtMs = 0;
    oledSetPower(false);
    return;
  }

  if (!oledPowered) return;
  if (!forceRender && (nowMs - lastOledRenderMs < 250UL)) return;
  lastOledRenderMs = nowMs;

  char r0[11], r1[11], r2[11], r3[11], r4[11], r5[11];
  static const char* dropShort[3] = {"UP", "MID", "DWN"};
  static const char* surfShort[5] = {"SMOOT", "DIRT", "GRAVL", "WASHB", "ROCK"};

  // Priority 1: Hands-free 3-second 3D Auto-Tare countdown
  if (tareCountdownActive) {
    unsigned long elapsed = nowMs - tareCountdownStartMs;
    int remSec = 3 - (int)(elapsed / 1000UL);
    if (remSec < 1) remSec = 1;
    snprintf(r5, sizeof(r5), "  IN %ds...", remSec);
    oledStageLines(" 3D TARE  ", "LET GO OF ", "BUTTON &  ", "HOLD BIKE ", "UPRIGHT...", r5, true);
    return;
  }

  // Priority 2: Timed event popups (Boot self-test, Tare confirmation, Jump landed)
  if (oledPopup != POPUP_NONE) {
    if ((long)(nowMs - oledPopupUntilMs) >= 0) {
      oledPopup = POPUP_NONE;
    } else if (oledPopup == POPUP_BOOT) {
      snprintf(r1, sizeof(r1), "ACC 1D:%s", (lastWhoAccel == 0x2A) ? " OK" : "ERR");
      snprintf(r2, sizeof(r2), "GYR 69:%s", (lastWhoGyro  != 0x00) ? " OK" : "ERR");
      snprintf(r3, sizeof(r3), "BAR 60:%s", hasBaro ? " OK" : " --");
      snprintf(r4, sizeof(r4), "FS :   %s", fsMounted ? " OK" : "ERR");
      oledStageLines("SADDLEPOD ", r1, r2, r3, r4, "BOOT=PAGES", true);
      return;
    } else if (oledPopup == POPUP_TARE_OK) {
      float mntDeg = acosf(constrain(uz, -1.0f, 1.0f)) * 57.2958f;
      snprintf(r1, sizeof(r1), "TILT%5.1fd", constrain(mntDeg, 0.0f, 180.0f));
      snprintf(r2, sizeof(r2), "UPZ %+6.2f", constrain(uz, -1.0f, 1.0f));
      snprintf(r3, sizeof(r3), "GX %+6.1fd", constrain(gxOff, -99.9f, 99.9f));
      snprintf(r4, sizeof(r4), "GY %+6.1fd", constrain(gyOff, -99.9f, 99.9f));
      snprintf(r5, sizeof(r5), "GZ %+6.1fd", constrain(gzOff, -99.9f, 99.9f));
      oledStageLines(" TARE OK! ", r1, r2, r3, r4, r5, true);
      return;
    } else if (oledPopup == POPUP_JUMP) {
      snprintf(r1, sizeof(r1), "AIR %4ums", (unsigned)(lastJumpAirMs % 10000U));
      snprintf(r2, sizeof(r2), "WHP %5.1fd", constrain(lastJumpWhipDeg10 / 10.0f, 0.0f, 999.9f));
      snprintf(r3, sizeof(r3), "LND %5.2fG", constrain(lastJumpLandG100 / 100.0f, 0.0f, 99.99f));
      snprintf(r4, sizeof(r4), "TOTAL #%3u", (unsigned)(totalJumps % 1000U));
      oledStageLines("  JUMP!   ", r1, r2, r3, r4, "NICE SEND!", true);
      return;
    }
  }

  // Priority 3: User-selected debug / ride page
  if (oledPage == OLED_PAGE_OFF) {
    oledStageLines(" STEALTH  ", "          ", " OLED OFF ", "          ", "CLICK BOOT", " TO WAKE  ", true);
    return;
  }

  if (oledPage == OLED_PAGE_LIVE) {
    snprintf(r0, sizeof(r0), "1:LIVE %s", bleConnected ? "BT*" : "BT-");
    snprintf(r1, sizeof(r1), "SWY %5.1fd", constrain(dispSwayDeg, 0.0f, 999.9f));
    snprintf(r2, sizeof(r2), "LRC %5.2fG", constrain(dispLurchG, 0.0f, 99.99f));
    if (hasBaro) {
      snprintf(r3, sizeof(r3), "VSP%+6.2fm", constrain(baroVSpeedMps, -99.99f, 99.99f));
    } else {
      snprintf(r3, sizeof(r3), "VSP NO BAR");
    }
    snprintf(r4, sizeof(r4), "DRP:%-3s%3u", dropShort[dropperState % 3], (unsigned)(dropperDrops % 1000U));
    snprintf(r5, sizeof(r5), "%-5s J%3u", surfShort[dispSurface % 5], (unsigned)(totalJumps % 1000U));
    oledStageLines(r0, r1, r2, r3, r4, r5, true);
  } else if (oledPage == OLED_PAGE_IMU) {
    float mntDeg = acosf(constrain(uz, -1.0f, 1.0f)) * 57.2958f;
    snprintf(r1, sizeof(r1), "ROL%+6.1fd", constrain(rollAngle, -99.9f, 99.9f));
    snprintf(r2, sizeof(r2), "PIT%+6.1fd", constrain(pitchAngle, -99.9f, 99.9f));
    snprintf(r3, sizeof(r3), "MAG %5.2fG", constrain(liveMagG, 0.0f, 99.99f));
    snprintf(r4, sizeof(r4), "CHT %5.2fG", constrain(dispRmsChat, 0.0f, 99.99f));
    snprintf(r5, sizeof(r5), "MNT %5.1fd", constrain(mntDeg, 0.0f, 180.0f));
    oledStageLines("2:IMU  4HZ", r1, r2, r3, r4, r5, true);
  } else if (oledPage == OLED_PAGE_MTB) {
    snprintf(r0, sizeof(r0), "3:MTB J%3u", (unsigned)(totalJumps % 1000U));
    snprintf(r1, sizeof(r1), "AIR %4ums", (unsigned)(lastJumpAirMs % 10000U));
    snprintf(r2, sizeof(r2), "WHP %5.1fd", constrain(lastJumpWhipDeg10 / 10.0f, 0.0f, 999.9f));
    snprintf(r3, sizeof(r3), "LND %5.2fG", constrain(lastJumpLandG100 / 100.0f, 0.0f, 99.99f));
    snprintf(r4, sizeof(r4), "DRP:%-3s%3u", dropShort[dropperState % 3], (unsigned)(dropperDrops % 1000U));
    if (!hasBaro) {
      snprintf(r5, sizeof(r5), "BARO: NONE");
    } else if (!baroPrimed) {
      snprintf(r5, sizeof(r5), "ALT:  WAIT");
    } else {
      snprintf(r5, sizeof(r5), "ALT %5.0fm", constrain(baroAltM, -999.0f, 9999.0f));
    }
    oledStageLines(r0, r1, r2, r3, r4, r5, true);
  } else {
    snprintf(r1, sizeof(r1), "1D%c69%c 60%c",
             lastAccelOk ? '+' : '!', lastGyroOk ? '+' : '!', hasBaro ? '+' : '-');
    unsigned long errCap = (i2cErrCount > 9999UL) ? 9999UL : (unsigned long)i2cErrCount;
    snprintf(r2, sizeof(r2), "I2CErr%4lu", errCap);
    unsigned long recCap = (loggedBytes / sizeof(RideRecord));
    if (recCap > 999999UL) recCap = 999999UL;
    snprintf(r3, sizeof(r3), "REC %6lu", recCap);
    snprintf(r4, sizeof(r4), "%s", usePowerbankKeepalive ? "ALM:KEEPAL" : "ALM:DEEPSL");
    if (bleConnected) {
      snprintf(r5, sizeof(r5), "BLE:LINKED");
    } else {
      unsigned long idleMs = (nowMs >= lastMotionMs) ? (nowMs - lastMotionMs) : 0;
      unsigned long remS = (idleMs < ALARM_IDLE_MS) ? ((ALARM_IDLE_MS - idleMs + 999UL) / 1000UL) : 0;
      if (remS > 999UL) remS = 999UL;
      snprintf(r5, sizeof(r5), "ARM IN%3lus", remS);
    }
    oledStageLines("4:DIAG BUS", r1, r2, r3, r4, r5, true);
  }
}

void armAccelerometerWake() {
  if (hasBaro) writeReg(ADDR_BARO, 0x26, 0xB8); // Put MPL3115A2 in 2uA standby
  writeReg(ADDR_GYRO, 0x3E, 0x40);  // Put gyro in low-power sleep
  writeReg(ADDR_ACCEL, 0x2A, 0x00); // Standby to configure MMA8452Q
  writeReg(ADDR_ACCEL, 0x0E, 0x00); // +/-2g sensitive parked range
  writeReg(ADDR_ACCEL, 0x15, 0xD8); // Latch X/Y motion event
  writeReg(ADDR_ACCEL, 0x17, 0x12); // ~1.1g bump threshold
  writeReg(ADDR_ACCEL, 0x18, 0x04); // Debounce ticks
  writeReg(ADDR_ACCEL, 0x2C, 0x02); // Active-HIGH wake pin
  writeReg(ADDR_ACCEL, 0x2D, 0x04); // Enable Motion interrupt
  writeReg(ADDR_ACCEL, 0x2E, 0x04); // Route Motion IRQ to I1 pin
  writeReg(ADDR_ACCEL, 0x2A, 0x19); // Active 50Hz watch mode
}

bool initAndVerifySensors() {
  uint8_t whoAccel = 0, whoGyro = 0, whoBaro = 0, clearIrq = 0;
  readRegs(ADDR_ACCEL, 0x0D, 1, &whoAccel); // Expect 0x2A
  readRegs(ADDR_GYRO,  0x00, 1, &whoGyro);  // Expect 0x68 or 0x69
  readRegs(ADDR_BARO,  0x0C, 1, &whoBaro);  // Expect 0xC4
  lastWhoAccel = whoAccel;
  lastWhoGyro  = whoGyro;
  lastWhoBaro  = whoBaro;
  lastAccelOk  = (whoAccel == 0x2A);
  lastGyroOk   = (whoGyro != 0x00);
  Serial.printf("I2C Check -> MMA8452Q: 0x%02X (expect 0x2A) | ITG-3200: 0x%02X (expect 0x68/0x69) | MPL3115A2: 0x%02X (expect 0xC4)\n",
                whoAccel, whoGyro, whoBaro);

  if (!lastAccelOk || !lastGyroOk) return false;

  readRegs(ADDR_ACCEL, 0x16, 1, &clearIrq); // Clear latched wake interrupt
  writeReg(ADDR_ACCEL, 0x2A, 0x00);
  writeReg(ADDR_ACCEL, 0x0E, 0x02);         // +/-8g full scale (256 counts/g)
  writeReg(ADDR_ACCEL, 0x2A, 0x11);         // Active 200Hz ODR

  writeReg(ADDR_GYRO, 0x3E, 0x01);          // Wake gyro, PLL with X-gyro ref
  writeReg(ADDR_GYRO, 0x16, 0x1A);          // +/-2000 deg/s, 98Hz LPF
  writeReg(ADDR_GYRO, 0x15, 0x04);          // 200Hz sample rate

  hasBaro = (whoBaro == 0xC4);
  baroPrimed = false;
  if (hasBaro) {
    writeReg(ADDR_BARO, 0x26, 0xB8);        // Standby, Altimeter mode (ALT=1), OSR=128 (~512ms, 0.3m res)
    writeReg(ADDR_BARO, 0x13, 0x07);        // PT_DATA_CFG: enable PDR/TDR data-ready flags
    writeReg(ADDR_BARO, 0x26, 0xB9);        // Active continuous Altimeter mode (non-blocking)
  } else {
    Serial.println("[WARN] MPL3115A2 (0x60) not detected — check 3V3/SDA/SCL (continuing with vSpeed=0)");
  }

  delay(60);
  return true;
}

// 3D Saddle-Bag Auto-Tare: learns gyro bias + full orthonormal (Forward, Right, Up) basis
// so any pitch/tilt angle inside a saddle bag maps cleanly to true bike coordinates.
void calibrateAndTareBag() {
  Serial.println("[TARE] Hold bike upright & still for 0.5s (zeroing gyro + 3D saddle-bag angle)...");
  long sx = 0, sy = 0, sz = 0;
  float axSum = 0.0f, aySum = 0.0f, azSum = 0.0f;
  uint8_t aBuf[6], gBuf[6];

  for (int i = 0; i < 100; i++) {
    readRegs(ADDR_ACCEL, 0x01, 6, aBuf);
    readRegs(ADDR_GYRO,  0x1D, 6, gBuf);

    int16_t axR = ((aBuf[0] << 8) | aBuf[1]) >> 4; if (axR > 2047) axR -= 4096;
    int16_t ayR = ((aBuf[2] << 8) | aBuf[3]) >> 4; if (ayR > 2047) ayR -= 4096;
    int16_t azR = ((aBuf[4] << 8) | aBuf[5]) >> 4; if (azR > 2047) azR -= 4096;
    axSum += axR / 256.0f;
    aySum += ayR / 256.0f;
    azSum += azR / 256.0f;

    sx += (int16_t)((gBuf[0] << 8) | gBuf[1]);
    sy += (int16_t)((gBuf[2] << 8) | gBuf[3]);
    sz += (int16_t)((gBuf[4] << 8) | gBuf[5]);
    delay(5);
  }

  gxOff = (sx / 100.0f) / 14.375f;
  gyOff = (sy / 100.0f) / 14.375f;
  gzOff = (sz / 100.0f) / 14.375f;

  // 1. Unit Up vector from resting gravity
  float gMag = sqrtf(axSum * axSum + aySum * aySum + azSum * azSum);
  if (gMag > 0.5f) {
    ux = axSum / gMag;
    uy = aySum / gMag;
    uz = azSum / gMag;
  } else {
    ux = 0.0f; uy = 0.0f; uz = 1.0f;
  }

  // 2. Project PCB X-axis onto horizontal plane for Bike Forward vector
  // (Fallback to PCB Z-axis if board was stuffed nearly vertical with X pointing straight up)
  float seedX = 1.0f, seedY = 0.0f, seedZ = 0.0f;
  if (fabs(ux) > 0.92f) { seedX = 0.0f; seedY = 0.0f; seedZ = (ux > 0) ? -1.0f : 1.0f; }
  float dotFU = seedX * ux + seedY * uy + seedZ * uz;
  fx = seedX - dotFU * ux;
  fy = seedY - dotFU * uy;
  fz = seedZ - dotFU * uz;
  float fMag = sqrtf(fx * fx + fy * fy + fz * fz);
  fx /= fMag; fy /= fMag; fz /= fMag;

  // 3. Right/Lateral vector = Forward x Up
  rx = fy * uz - fz * uy;
  ry = fz * ux - fx * uz;
  rz = fx * uy - fy * ux;

  rollAngle = 0.0f;
  pitchAngle = 0.0f;
  lpFore = 0.0f;
  lpVert = 1.0f;
  hasSavedTare = true;

  Serial.printf("[TARE] Up:(%.2f,%.2f,%.2f) Fwd:(%.2f,%.2f,%.2f) GyroOff:(%.1f,%.1f,%.1f)\n",
                ux, uy, uz, fx, fy, fz, gxOff, gyOff, gzOff);
}

void disarmKeepaliveAlarm() {
  if (keepaliveArmed) {
    keepaliveArmed = false;
    alarmStrikes = 0;
    setCpuFrequencyMhz(240);
    if (oledOnline && oledPage != OLED_PAGE_OFF) {
      oledSetPower(true);
      oledUpdateScreen(millis(), true);
    }
    Serial.println("[ALARM] Disarmed -> Restored 240MHz 200Hz Ride Mode");
  }
}

class PodCallbacks : public NimBLEServerCallbacks {
  void onConnect(NimBLEServer* s) {
    bleConnected = true;
    alarmStrikes = 0;
    disarmKeepaliveAlarm();
    Serial.println("[BLE] Garmin / Phone Connected (Alarm Disarmed)");
  }
  void onDisconnect(NimBLEServer* s) {
    bleConnected = false;
    NimBLEDevice::startAdvertising();
    Serial.println("[BLE] Disconnected (Advertising...)");
  }
};

class CtrlCallbacks : public NimBLECharacteristicCallbacks {
  void onWrite(NimBLECharacteristic* c) {
    std::string val = c->getValue();
    if (val.length() == 4) {
      uint32_t ts = 0;
      memcpy(&ts, val.data(), 4);
      syncEpochBase = ts;
      syncMillisBase = millis();
      rtcEpochBase = ts;
      alarmStrikes = 0;
      Serial.printf("[SYNC] Clock anchored to UTC %u\n", ts);
    } else if (val.length() == 1) {
      uint8_t cmd = (uint8_t)val[0];
      if (cmd == 0x01) dumpRequested = true;
      if (cmd == 0x02) clearRequested = true;
      if (cmd == 0x03) tareRequested = true;
      if (cmd == 0x04) toggleKeepaliveRequested = true;
    }
  }
};

void appendRideRecord(const RideRecord& rec) {
  if (!logFile || LittleFS.usedBytes() > (LittleFS.totalBytes() - 32768)) return;
  if (logFile.write((const uint8_t*)&rec, sizeof(RideRecord)) == sizeof(RideRecord)) {
    loggedBytes += sizeof(RideRecord);
  }
  static uint8_t flushTick = 0;
  if (++flushTick >= 10) {
    logFile.flush();
    flushTick = 0;
  }
}

void pollDebugButton(unsigned long nowMs) {
  if (nowMs < 500UL) return; // Ignore boot strapping settle window

  bool rawPressed = (digitalRead(PIN_BTN) == LOW);
  if (rawPressed != btnLastRaw) {
    btnLastRaw = rawPressed;
    btnDebounceMs = nowMs;
  }

  if ((nowMs - btnDebounceMs) >= 35UL && rawPressed != btnStablePressed) {
    btnStablePressed = rawPressed;
    if (btnStablePressed) {
      btnPressStartMs = nowMs;
      btnLongHandled = false;
    } else if (!btnLongHandled) {
      // Short press (< 1.5s): cancel tare countdown, disarm bench watch, or wake/cycle OLED pages
      lastMotionMs = nowMs;
      if (tareCountdownActive) {
        tareCountdownActive = false;
        startChirp(1300, 60);
        Serial.println("[BTN] 3D Auto-Tare countdown cancelled");
      } else if (keepaliveArmed) {
        if (oledPage == OLED_PAGE_OFF) oledPage = OLED_PAGE_LIVE;
        oledPowerOffAtMs = 0;
        disarmKeepaliveAlarm();
        startChirp(2500, 25);
        Serial.println("[BTN] Woke from parked keepalive watch");
      } else {
        if (!oledOnline) initOled();
        oledPopup = POPUP_NONE;
        if (!oledPowered || oledPage == OLED_PAGE_OFF) {
          oledPage = OLED_PAGE_LIVE;
          oledPowerOffAtMs = 0;
          oledSetPower(true);
          startChirp(2500, 20);
        } else {
          oledPage = (uint8_t)((oledPage + 1U) % OLED_PAGE_COUNT);
          if (oledPage == OLED_PAGE_OFF) {
            oledPowerOffAtMs = nowMs + 900UL;
            startChirp(1600, 35);
          } else {
            oledPowerOffAtMs = 0;
            startChirp(2500, 20);
          }
        }
        Serial.printf("[BTN] OLED Page -> %u\n", oledPage);
      }
      oledUpdateScreen(nowMs, true);
    }
  }

  // Long press (1.5s hold): start hands-free 3-second countdown for 3D Saddle-Bag Auto-Tare
  if (btnStablePressed && !btnLongHandled && (nowMs - btnPressStartMs >= 1500UL)) {
    btnLongHandled = true;
    lastMotionMs = nowMs;
    if (keepaliveArmed) disarmKeepaliveAlarm();
    if (!oledOnline) initOled();
    oledPowerOffAtMs = 0;
    if (oledPage == OLED_PAGE_OFF) oledPage = OLED_PAGE_LIVE;
    if (!oledPowered) oledSetPower(true);

    tareCountdownActive = true;
    tareCountdownStartMs = nowMs;
    tareCountdownLastSec = 3;
    startChirp(2600, 90);
    Serial.println("[BTN] Long press -> 3D Auto-Tare in 3 seconds (let go & hold bike upright)...");
    oledUpdateScreen(nowMs, true);
  }

  if (tareCountdownActive) {
    unsigned long elapsed = nowMs - tareCountdownStartMs;
    if (elapsed >= 3000UL) {
      tareCountdownActive = false;
      oledStageLines(" 3D TARE  ", "          ", "SAMPLING..", "HOLD STILL", "  (0.5s)  ", "          ", true);
      oledFlushAllSync();
      tareRequested = true;
    } else {
      int remSec = 3 - (int)(elapsed / 1000UL);
      if (remSec >= 1 && remSec != tareCountdownLastSec) {
        tareCountdownLastSec = remSec;
        startChirp(2048, 30);
        oledUpdateScreen(nowMs, true);
      }
    }
  }
}

void handleControlCommands() {
  if (tareRequested) {
    tareRequested = false;
    calibrateAndTareBag();
    beep(45, 3); // Triple quick chirp confirms saddle-bag tare saved
    if (oledOnline) {
      if (oledPage == OLED_PAGE_OFF) oledPage = OLED_PAGE_LIVE;
      if (!oledPowered) oledSetPower(true);
      oledPopup = POPUP_TARE_OK;
      oledPopupUntilMs = millis() + 4000UL;
      oledUpdateScreen(millis(), true);
    }
    lastMotionMs = millis();
    lastLoopUs = micros();
  }

  if (toggleKeepaliveRequested) {
    toggleKeepaliveRequested = false;
    usePowerbankKeepalive = !usePowerbankKeepalive;
    Serial.printf("[CFG] USB Power-Bank Keepalive Mode: %s\n",
                  usePowerbankKeepalive ? "ENABLED (80MHz Parked Watch)" : "DISABLED (EXT0 Deep Sleep)");
    beep(70, usePowerbankKeepalive ? 1 : 2); // 1 chirp = Keepalive ON, 2 chirps = Deep Sleep ON
    oledUpdateScreen(millis(), true);
  }

  if (dumpRequested && bleConnected) {
    dumpRequested = false;
    if (logFile) logFile.close();

    File r = LittleFS.open(RIDE_LOG_PATH, FILE_READ);
    if (r) {
      uint8_t chunk[240];
      while (r.available()) {
        size_t n = r.read(chunk, sizeof(chunk));
        pPodTx->setValue(chunk, n);
        pPodTx->notify();
        delay(12);
      }
      r.close();
    }
    pPodTx->setValue((const uint8_t*)"EOF", 4);
    pPodTx->notify();
    logFile = LittleFS.open(RIDE_LOG_PATH, FILE_APPEND);
    Serial.println("[SYNC] Flash dump complete");
  }

  if (clearRequested) {
    clearRequested = false;
    if (logFile) logFile.close();
    LittleFS.remove(RIDE_LOG_PATH);
    loggedBytes = 0;
    logFile = LittleFS.open(RIDE_LOG_PATH, FILE_APPEND);
    oledUpdateScreen(millis(), true);
    Serial.println("[SYNC] Ride log cleared");
  }
}

void enterParkedAlarmMode() {
  oledSetPower(false); // Blank external OLED while bike is parked for stealth & 0mA screen draw

  if (usePowerbankKeepalive) {
    if (!keepaliveArmed) {
      if (logFile) logFile.flush();
      keepaliveArmed = true;
      alarmStrikes = 0;
      beep(60, 2); // Double chirp = Armed
      setCpuFrequencyMhz(80); // ~28-35mA keeps 5V USB power banks awake
      lastKeepalivePulseMs = millis();
      Serial.println("[ALARM] Armed in USB Power-Bank Keepalive Mode (80MHz)");
    }
    return;
  }

  if (logFile) logFile.close();
  Serial.println("[ALARM] Bike parked & BLE away -> Arming EXT0 microamp deep sleep!");
  Serial.flush();
  beep(60, 2);
  armAccelerometerWake();
  pinMode(PIN_WAKE, INPUT_PULLDOWN);
  esp_sleep_enable_ext0_wakeup(PIN_WAKE, 1);
  esp_deep_sleep_start();
}

void runKeepaliveAlarmWatch() {
  unsigned long now = millis();

  // Brief load pulse every 8s so aggressive USB power banks never auto-shutoff
  if (now - lastKeepalivePulseMs >= 8000UL) {
    lastKeepalivePulseMs = now;
    volatile uint32_t spin = 0;
    unsigned long t0 = millis();
    while (millis() - t0 < 90) { spin++; }
  }

  uint8_t aBuf[6];
  if (!readRegs(ADDR_ACCEL, 0x01, 6, aBuf)) { delay(40); return; }
  int16_t axR = ((aBuf[0] << 8) | aBuf[1]) >> 4; if (axR > 2047) axR -= 4096;
  int16_t ayR = ((aBuf[2] << 8) | aBuf[3]) >> 4; if (ayR > 2047) ayR -= 4096;
  int16_t azR = ((aBuf[4] << 8) | aBuf[5]) >> 4; if (azR > 2047) azR -= 4096;
  float ax = axR / 256.0f, ay = ayR / 256.0f, az = azR / 256.0f;
  float magG = sqrtf(ax * ax + ay * ay + az * az);

  // Detect tamper bump (>0.18g deviation from 1.0g gravity)
  if (fabs(magG - 1.0f) > 0.18f && (now - lastTamperEventMs > 3000UL)) {
    Serial.println("[ALARM] Parked motion detected! Waiting 2.5s for BLE auto-disarm...");
    delay(2500);
    if (bleConnected) {
      disarmKeepaliveAlarm();
      lastMotionMs = millis();
      return;
    }
    // Reset strike counter if previous bump was more than 20 seconds ago
    if (now - lastTamperEventMs > 20000UL) alarmStrikes = 0;
    lastTamperEventMs = millis();
    alarmStrikes++;

    if (alarmStrikes == 1) {
      Serial.println("[ALARM] Strike 1 -> Warning Chirp!");
      beep(180, 2);
    } else {
      Serial.println("[ALARM] Strike 2 -> FULL SIREN!");
      beep(300, 10);
      alarmStrikes = 0;
    }
  }
  delay(40); // 25 Hz low-rate tamper polling while parked
}

void setup() {
  Serial.begin(115200);
  delay(300);
  Wire.begin(PIN_SDA, PIN_SCL, 400000);
  pinMode(PIN_BUZZ, OUTPUT);
  pinMode(PIN_BTN, INPUT_PULLUP);

  if (!LittleFS.begin(true)) {
    Serial.println("[FS] LittleFS mount failed");
    fsMounted = false;
  } else {
    fsMounted = true;
    if (LittleFS.exists(RIDE_LOG_PATH)) {
      File existing = LittleFS.open(RIDE_LOG_PATH, FILE_READ);
      if (existing) {
        loggedBytes = (uint32_t)existing.size();
        existing.close();
      }
    }
    logFile = LittleFS.open(RIDE_LOG_PATH, FILE_APPEND);
  }

  bool wokeFromAlarmSleep = (esp_sleep_get_wakeup_cause() == ESP_SLEEP_WAKEUP_EXT0);
  if (initOled() && wokeFromAlarmSleep) {
    oledSetPower(false); // Stay dark during parked tamper wake unless disarmed
  }

  if (!initAndVerifySensors()) {
    Serial.println("ERROR: Sensor missing on I2C! Check 3V3, SDA(21), SCL(22), and Gyro VIO+CLK.");
    while (!initAndVerifySensors()) {
      oledRenderFaultScreen();
      beep(80, 3);
      delay(2000);
    }
    Serial.println("[I2C] Sensor harness recovered!");
  }

  NimBLEDevice::init("SaddlePod");
  NimBLEDevice::setMTU(247);
  NimBLEServer* pServer = NimBLEDevice::createServer();
  pServer->setCallbacks(new PodCallbacks());
  NimBLEService* pSvc = pServer->createService(SVC_POD_UUID);

  NimBLECharacteristic* pCtrl = pSvc->createCharacteristic(
    CHR_POD_CTRL, NIMBLE_PROPERTY::WRITE | NIMBLE_PROPERTY::WRITE_NR
  );
  pCtrl->setCallbacks(new CtrlCallbacks());

  pPodTx = pSvc->createCharacteristic(CHR_POD_TX, NIMBLE_PROPERTY::NOTIFY);
  pSvc->start();
  NimBLEDevice::getAdvertising()->addServiceUUID(SVC_POD_UUID);
  NimBLEDevice::startAdvertising();

  if (wokeFromAlarmSleep) {
    Serial.println("[ALARM] Woken from EXT0 sleep! Waiting 2.5s for Garmin/Phone BLE...");
    delay(2500);
    if (!bleConnected) {
      alarmStrikes++;
      if (alarmStrikes == 1) {
        Serial.println("[ALARM] Strike 1 -> Warning Chirp!");
        beep(180, 2);
        delay(6000);
        if (!bleConnected) enterParkedAlarmMode();
      } else {
        Serial.println("[ALARM] Strike 2 -> FULL SIREN!");
        beep(300, 10);
        alarmStrikes = 0;
        if (!bleConnected) enterParkedAlarmMode();
      }
    }
    if (bleConnected && oledOnline) {
      oledSetPower(true);
    }
  } else {
    beep(40, 1);
    if (!hasSavedTare) {
      calibrateAndTareBag();
    }
    if (oledOnline) {
      oledPopup = POPUP_BOOT;
      oledPopupUntilMs = millis() + 3500UL;
      oledUpdateScreen(millis(), true);
      oledFlushAllSync();
    }
  }

  lastMotionMs = millis();
  lastLoopUs = micros();
}

void loop() {
  unsigned long loopMs = millis();
  serviceChirp(loopMs);
  pollDebugButton(loopMs);
  handleControlCommands();

  if (keepaliveArmed) {
    runKeepaliveAlarmWatch();
    return;
  }

  unsigned long nowUs = micros();
  if (nowUs - lastLoopUs >= 5000) { // 200 Hz (5 ms) loop
    float dt = (nowUs - lastLoopUs) / 1000000.0f;
    lastLoopUs = nowUs;
    unsigned long nowMs = millis();

    uint8_t aBuf[6], gBuf[6];
    lastAccelOk = readRegs(ADDR_ACCEL, 0x01, 6, aBuf);
    lastGyroOk  = readRegs(ADDR_GYRO,  0x1D, 6, gBuf);
    if (!lastAccelOk || !lastGyroOk) {
      i2cErrCount++;
      oledUpdateScreen(nowMs, false);
      oledFlushOnePage();
      return;
    }

    int16_t axRaw = ((aBuf[0] << 8) | aBuf[1]) >> 4;
    int16_t ayRaw = ((aBuf[2] << 8) | aBuf[3]) >> 4;
    int16_t azRaw = ((aBuf[4] << 8) | aBuf[5]) >> 4;
    if (axRaw > 2047) axRaw -= 4096;
    if (ayRaw > 2047) ayRaw -= 4096;
    if (azRaw > 2047) azRaw -= 4096;

    float sx = axRaw / 256.0f;
    float sy = ayRaw / 256.0f;
    float sz = azRaw / 256.0f;

    float wx = ((int16_t)((gBuf[0] << 8) | gBuf[1]) / 14.375f) - gxOff;
    float wy = ((int16_t)((gBuf[2] << 8) | gBuf[3]) / 14.375f) - gyOff;
    float wz = ((int16_t)((gBuf[4] << 8) | gBuf[5]) / 14.375f) - gzOff;

    // Project raw sensor vectors into true 3D Bike Coordinates (handles saddle-bag pitch/cant)
    float bikeFore = sx * fx + sy * fy + sz * fz;
    float bikeLat  = sx * rx + sy * ry + sz * rz;
    float bikeVert = sx * ux + sy * uy + sz * uz;

    float bikeRollRate  = wx * fx + wy * fy + wz * fz; // Roll around Forward axis
    float bikePitchRate = wx * rx + wy * ry + wz * rz; // Pitch around Right axis
    float bikeYawRate   = wx * ux + wy * uy + wz * uz; // Whip yaw around Up axis

    if (fabs(bikeRollRate) > 8.0f || fabs(bikePitchRate) > 8.0f || fabs(bikeFore) > 0.15f) {
      lastMotionMs = nowMs;
    }

    // 1. Roll & Pitch Complementary Filters (in true bike frame)
    float accelRoll  = atan2f(bikeLat, bikeVert) * 57.2958f;
    float accelPitch = atan2f(-bikeFore, bikeVert) * 57.2958f;
    rollAngle  = 0.98f * (rollAngle + bikeRollRate * dt) + 0.02f * accelRoll;
    pitchAngle = 0.98f * (pitchAngle + bikePitchRate * dt) + 0.02f * accelPitch;
    if (rollAngle < minRoll) minRoll = rollAngle;
    if (rollAngle > maxRoll) maxRoll = rollAngle;

    // 2. Fore-Aft Pedal Lurch (gravity-compensated via pitch)
    float linFore = bikeFore + sinf(pitchAngle * 0.017453f);
    lpFore = 0.85f * lpFore + 0.15f * linFore;
    if (lpFore < minFore) minFore = lpFore;
    if (lpFore > maxFore) maxFore = lpFore;

    // 3. Trail Chatter & Zero-Crossing Rate (along true vertical axis)
    lpVert = 0.90f * lpVert + 0.10f * bikeVert;
    float hpVert = bikeVert - lpVert;
    chatterSqSum += hpVert * hpVert;
    if ((hpVert >= 0.025f && prevHpVert < 0.025f) || (hpVert <= -0.025f && prevHpVert > -0.025f)) {
      zcrCount++;
    }
    prevHpVert = hpVert;
    if (fabs(hpVert) > peakHpVert) peakHpVert = fabs(hpVert);

    // 4. MTB Jump Airtime + Whip + Landing Peak (orientation-independent 3D magnitude)
    float magG = sqrtf(sx * sx + sy * sy + sz * sz);
    liveMagG = magG;
    if (!inAir) {
      if (magG < 0.35f) {
        inAir = true; takeoffMs = nowMs; airYawInt = 0.0f; maxAirWhip = 0.0f;
      }
    } else {
      airYawInt += bikeYawRate * dt;
      if (fabs(airYawInt) > maxAirWhip) maxAirWhip = fabs(airYawInt);
      if (magG > 0.60f) {
        unsigned long hangMs = nowMs - takeoffMs;
        if (hangMs >= 160 && hangMs < 4500) {
          awaitingLandPeakUntil = nowMs + 90;
          currentLandPeakG = magG;
          if (hangMs > latchedAirMs) {
            latchedAirMs = (uint16_t)hangMs;
            latchedWhipDeg10 = (uint16_t)round(maxAirWhip * 10.0f);
          }
        }
        inAir = false;
      }
    }

    if (awaitingLandPeakUntil > 0) {
      if (magG > currentLandPeakG) currentLandPeakG = magG;
      if (nowMs >= awaitingLandPeakUntil) {
        awaitingLandPeakUntil = 0;
        if (currentLandPeakG >= 1.8f) {
          totalJumps++;
          latchedLandG100 = (uint16_t)round(currentLandPeakG * 100.0f);
          lastJumpAirMs = latchedAirMs;
          lastJumpWhipDeg10 = latchedWhipDeg10;
          lastJumpLandG100 = latchedLandG100;
          if (oledOnline && oledPowered) {
            oledPopup = POPUP_JUMP;
            oledPopupUntilMs = nowMs + 4000UL;
          }
        } else {
          latchedAirMs = 0; latchedWhipDeg10 = 0;
        }
      }
    }

    // 5. Pure-IMU Dropper Post Estimator (in bike vertical frame)
    float gravVert = cosf(pitchAngle * 0.017453f) * cosf(rollAngle * 0.017453f);
    float linVert = bikeVert - gravVert;
    float vertJerk = (linVert - prevLinVert) / dt;
    prevLinVert = linVert;

    if (!inAir && awaitingLandPeakUntil == 0) {
      if (!trackingDrop && dropperState < 2 && linVert < -0.22f && fabs(bikePitchRate) < 35.0f) {
        trackingDrop = true; strokeStartMs = nowMs; postVel = 0.0f; postDispMm = 0.0f;
      }
      if (trackingDrop) {
        unsigned long dur = nowMs - strokeStartMs;
        postVel += (linVert * 9.81f) * dt;
        postDispMm += (postVel * dt) * 1000.0f;
        if (dur >= 120 && dur <= 700 && linVert > 0.35f && postDispMm < -45.0f) {
          uint8_t newState = (postDispMm < -115.0f) ? 2 : 1;
          if (dropperState == 0) dropperDrops++;
          dropperState = newState;
          trackingDrop = false; seatedPedalTicks = 0;
        } else if (dur > 700) trackingDrop = false;
      }
      if (dropperState > 0) {
        if (fabs(vertJerk) > 140.0f && fabs(linVert) > 1.35f && fabs(linFore) < 0.75f && fabs(bikePitchRate) < 40.0f) {
          dropperState = 0; trackingDrop = false;
        }
        // Barometric climb/descent disambiguation: lock dropper state during sustained descents
        // (< -0.60 m/s) and speed up seated-pedaling UP confirmation during climbs (> +0.35 m/s).
        bool descending = hasBaro && baroPrimed && (baroVSpeedMps < -0.60f);
        uint16_t resetTicks = (hasBaro && baroPrimed && baroVSpeedMps > 0.35f) ? 600 : 1200;
        if (!descending && fabs(hpVert) < 0.28f && fabs(bikeRollRate) > 4.0f && fabs(bikeRollRate) < 30.0f) {
          if (++seatedPedalTicks >= resetTicks) { dropperState = 0; seatedPedalTicks = 0; }
        } else if (fabs(hpVert) > 0.65f || descending) {
          seatedPedalTicks = 0;
        }
      }
    }

    // 6. Every 1 Second: Poll Baro, Classify Surface, Log to Flash & Notify BLE
    if (++sampleCount >= 200) {
      if (hasBaro) {
        uint8_t bBuf[4];
        if (readRegs(ADDR_BARO, 0x00, 4, bBuf) && (bBuf[0] & 0x04)) {
          int32_t raw20 = ((int32_t)((int8_t)bBuf[1]) << 12) | ((int32_t)bBuf[2] << 4) | (bBuf[3] >> 4);
          float altM = raw20 / 16.0f;
          if (!baroPrimed) {
            baroAltM = altM;
            prevBaroAltM = altM;
            baroVSpeedMps = 0.0f;
            baroPrimed = true;
          } else {
            float filtAlt = 0.60f * altM + 0.40f * baroAltM;
            float rawRate = filtAlt - prevBaroAltM;
            prevBaroAltM = filtAlt;
            baroAltM = filtAlt;
            if (fabs(rawRate) < 15.0f) { // reject bag-squeeze pressure transients
              baroVSpeedMps = 0.65f * baroVSpeedMps + 0.35f * rawRate;
            }
          }
        }
      }

      float swayDeg = maxRoll - minRoll;
      float lurchG  = maxFore - minFore;
      float rmsChat = sqrtf(chatterSqSum / sampleCount);
      float crest   = (rmsChat > 0.05f) ? (peakHpVert / rmsChat) : 1.0f;

      uint8_t surface = 0;
      if (rmsChat < 0.08f) surface = 0;
      else if (rmsChat > 0.85f || (peakHpVert > 2.2f && crest > 3.5f)) surface = 4;
      else if (rmsChat >= 0.38f && zcrCount >= 14 && zcrCount <= 38 && crest < 2.8f) surface = 3;
      else if (zcrCount > 42) surface = 2;
      else surface = 1;

      int16_t vSpeedCmps = (int16_t)round(constrain(baroVSpeedMps * 100.0f, -32000.0f, 32000.0f));
      dispSwayDeg = swayDeg;
      dispLurchG  = lurchG;
      dispRmsChat = rmsChat;
      dispSurface = surface;

      RideRecord rec = {
        currentUnixTime(),
        (int16_t)round(swayDeg * 10.0f),
        (int16_t)round(lurchG * 100.0f),
        (int16_t)round(rmsChat * 100.0f),
        latchedAirMs,
        latchedWhipDeg10,
        latchedLandG100,
        totalJumps,
        (uint16_t)((surface << 8) | dropperState),
        dropperDrops,
        vSpeedCmps
      };

      if (nowMs - lastMotionMs < 15000UL) {
        appendRideRecord(rec);
      }

      const char* surfNames[] = {"SMOOTH", "DIRT", "GRAVEL", "WASHBOARD", "ROCK"};
      const char* dropNames[] = {"UP", "MID", "DOWN"};
      Serial.printf("Sway:%4.1fd | Lurch:%4.2fG | Surf:%-9s | Drop:%-4s(%u) | VSpd:%+5.2fm/s | Air:%4ums Whip:%4.1fd Jumps:%u\n",
                    swayDeg, lurchG, surfNames[surface], dropNames[dropperState],
                    dropperDrops, baroVSpeedMps, latchedAirMs, latchedWhipDeg10 / 10.0f, totalJumps);

      if (bleConnected) {
        pPodTx->setValue(((const uint8_t*)&rec) + 4, 20);
        pPodTx->notify();
      }

      minRoll = 999.0f; maxRoll = -999.0f; minFore = 99.0f; maxFore = -99.0f;
      chatterSqSum = 0.0f; zcrCount = 0; peakHpVert = 0.0f;
      latchedAirMs = 0; latchedWhipDeg10 = 0; latchedLandG100 = 0;
      sampleCount = 0;
    }

    // Stage OLED text at 4 Hz and flush at most 1 page (64B, ~1.6ms) in the remaining 5ms slot
    oledUpdateScreen(nowMs, false);
    oledFlushOnePage();
  }

  if (!bleConnected && !tareCountdownActive && (millis() - lastMotionMs > ALARM_IDLE_MS)) {
    enterParkedAlarmMode();
  }
}
