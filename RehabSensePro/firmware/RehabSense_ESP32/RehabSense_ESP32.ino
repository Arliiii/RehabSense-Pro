/*
 * RehabSense Pro - ESP32 firmware (protocol v1)
 * ------------------------------------------------------------------
 * Hardware : ESP32 DevKit + MPU6050 (I2C) + FSR406 in a voltage divider
 * Output   : one JSON object per line, 100 Hz (see docs/PROTOCOL.md)
 *
 *   {"v":1,"timestamp_ms":12345,"sequence":1234,"accel_x":0.12,"accel_y":-0.05,
 *    "accel_z":9.79,"gyro_x":0.3,"gyro_y":-1.2,"gyro_z":0.1,"fsr_raw":1834}
 *
 * Links (choose LINK_MODE below - the JSON lines are identical on every link):
 *   LINK_USB          USB serial, 460800 baud
 *   LINK_WIFI_SERVER  WiFi, the ESP32 is a TCP server on port 3333 and the PC
 *                     connects to it  (RECOMMENDED: no PC firewall rule, the
 *                     PC's IP address does not matter)
 *   LINK_WIFI_CLIENT  WiFi, the ESP32 connects to the PC (PC_IP:PC_PORT)
 *                     (needs the PC's IP address and a Windows Firewall rule)
 *
 * Wiring (default pins, change below if needed):
 *   MPU6050 VCC -> 3V3, GND -> GND, SDA -> GPIO21, SCL -> GPIO22, AD0 -> GND (address 0x68)
 *   FSR406: 3V3 -> FSR -> GPIO34 -> R_FIXED (10 kOhm) -> GND
 *           (GPIO34 is an ADC1 pin; ADC2 pins do not work while WiFi is on)
 *
 * Board package: "esp32" by Espressif (Arduino core 2.x or 3.x). No extra libraries.
 * The firmware sends board-axis values in SI units WITHOUT filtering or bias
 * correction. Calibration and filtering are done by the PC software.
 *
 * WiFi notes:
 *   - The ESP32 supports 2.4 GHz WiFi only.
 *   - Campus/enterprise WiFi (e.g. eduroam) usually blocks device-to-device
 *     traffic and needs a username login: use a phone hotspot or a home router.
 *   - WiFi power saving is switched off for steady 100 Hz delivery.
 *   - Every new TCP connection first receives the hello message.
 *   - Status messages (WiFi state, the ESP32's IP address) are printed on the
 *     USB Serial Monitor at 460800 baud and also sent over TCP as text lines.
 *
 * STATUS: written against the protocol, the MPU6050 register map and the
 * Arduino-ESP32 WiFi API; checked for C++ syntax on a PC with stub headers, but
 * NOT yet compiled with the ESP32 toolchain or run on a real board.
 */

#include <Arduino.h>
#include <Wire.h>
#include <WiFi.h>
#include <ESPmDNS.h>

// ================================================================== USER SETTINGS
#define LINK_USB 0
#define LINK_WIFI_SERVER 1
#define LINK_WIFI_CLIENT 2

#define LINK_MODE LINK_WIFI_SERVER          // <-- choose the link here

static const char *WIFI_SSID = "YOUR_WIFI_NAME";       // <-- 2.4 GHz network name
static const char *WIFI_PASSWORD = "YOUR_WIFI_PASSWORD"; // <-- network password

// LINK_WIFI_SERVER: the PC connects to <ESP32 IP>:3333 or rehabsense.local:3333
static const uint16_t TCP_SERVER_PORT = 3333;
static const char *MDNS_NAME = "rehabsense";            // -> rehabsense.local

// LINK_WIFI_CLIENT: the ESP32 connects to the PC (dashboard: Hardware -> WiFi ->
// "ESP32 connects to PC" shows the PC address to use here)
static const char *PC_IP = "192.168.1.100";              // <-- PC address
static const uint16_t PC_PORT = 5005;

// Also write the JSON data stream to USB serial in WiFi modes (debugging only).
static const bool MIRROR_DATA_TO_SERIAL = false;
// ================================================================== END OF SETTINGS

static const char *FIRMWARE_VERSION = "1.1.0";
static const uint32_t BAUD_RATE = 460800;
static const uint32_t SAMPLE_PERIOD_US = 10000;   // 100 Hz
static const int PIN_SDA = 21;
static const int PIN_SCL = 22;
static const int PIN_FSR = 34;
static const uint32_t FSR_FIXED_RESISTOR_OHM = 10000;   // reported in the hello message
static const uint8_t MPU_ADDR = 0x68;
static const uint32_t CLIENT_RETRY_MS = 2000;
static const uint32_t CLIENT_CONNECT_TIMEOUT_MS = 1000;

// MPU6050 registers
static const uint8_t REG_SMPLRT_DIV = 0x19;
static const uint8_t REG_CONFIG = 0x1A;
static const uint8_t REG_GYRO_CONFIG = 0x1B;
static const uint8_t REG_ACCEL_CONFIG = 0x1C;
static const uint8_t REG_ACCEL_XOUT_H = 0x3B;
static const uint8_t REG_PWR_MGMT_1 = 0x6B;
static const uint8_t REG_WHO_AM_I = 0x75;

// Ranges: accelerometer +-4 g (8192 LSB/g), gyroscope +-500 deg/s (65.5 LSB per deg/s)
static const float ACCEL_RANGE_G = 4.0f;
static const float GYRO_RANGE_DPS = 500.0f;
static const float ACCEL_LSB_PER_G = 8192.0f;
static const float GYRO_LSB_PER_DPS = 65.5f;
static const float STANDARD_GRAVITY = 9.80665f;

static uint32_t sequence = 0;
static uint32_t nextSampleUs = 0;
static uint32_t i2cErrors = 0;
static uint8_t whoAmI = 0;
static char helloLine[320];

#if LINK_MODE != LINK_USB
static WiFiClient client;
static bool clientWasConnected = false;
static uint32_t lastClientAttemptMs = 0;
static uint32_t lastWifiCheckMs = 0;
static bool wifiWasConnected = false;
#endif
#if LINK_MODE == LINK_WIFI_SERVER
static WiFiServer server(TCP_SERVER_PORT);
#endif

// ------------------------------------------------------------------ MPU6050 helpers
static bool mpuWrite(uint8_t reg, uint8_t value) {
  Wire.beginTransmission(MPU_ADDR);
  Wire.write(reg);
  Wire.write(value);
  return Wire.endTransmission() == 0;
}

static bool mpuRead(uint8_t reg, uint8_t *buffer, size_t length) {
  Wire.beginTransmission(MPU_ADDR);
  Wire.write(reg);
  if (Wire.endTransmission(false) != 0) {
    return false;
  }
  size_t received = Wire.requestFrom((int)MPU_ADDR, (int)length);   // (int, int) exists in core 2.x and 3.x
  if (received != length) {
    return false;
  }
  for (size_t i = 0; i < length; i++) {
    buffer[i] = (uint8_t)Wire.read();
  }
  return true;
}

static bool mpuSetup() {
  bool ok = true;
  ok &= mpuWrite(REG_PWR_MGMT_1, 0x80);      // device reset
  delay(100);
  ok &= mpuWrite(REG_PWR_MGMT_1, 0x01);      // wake up, clock = PLL with X gyro reference
  delay(10);
  ok &= mpuWrite(REG_CONFIG, 0x03);          // DLPF: accel 44 Hz, gyro 42 Hz (anti-aliasing)
  ok &= mpuWrite(REG_SMPLRT_DIV, 0x09);      // 1 kHz / (1 + 9) = 100 Hz internal sample rate
  ok &= mpuWrite(REG_GYRO_CONFIG, 0x08);     // +-500 deg/s
  ok &= mpuWrite(REG_ACCEL_CONFIG, 0x08);    // +-4 g
  return ok;
}

static int16_t toInt16(const uint8_t *p) {
  return (int16_t)(((uint16_t)p[0] << 8) | p[1]);
}

// ------------------------------------------------------------------ output helpers
static const char *linkName() {
#if LINK_MODE == LINK_WIFI_SERVER
  return "wifi_server";
#elif LINK_MODE == LINK_WIFI_CLIENT
  return "wifi_client";
#else
  return "usb";
#endif
}

// Data line: to the active link (TCP or USB)
static void sendData(const char *line, size_t length) {
#if LINK_MODE == LINK_USB
  Serial.write((const uint8_t *)line, length);
#else
  if (client.connected()) {
    client.write((const uint8_t *)line, length);
  }
  if (MIRROR_DATA_TO_SERIAL) {
    Serial.write((const uint8_t *)line, length);
  }
#endif
}

// Status text: always on USB serial; over WiFi too (the PC shows it as a device log line)
static void sendStatus(const char *text) {
  Serial.println(text);
#if LINK_MODE != LINK_USB
  if (client.connected()) {
    client.write((const uint8_t *)text, strlen(text));
    client.write((const uint8_t *)"\n", 1);
  }
#endif
}

static void buildHello() {
  snprintf(helloLine, sizeof(helloLine),
           "{\"v\":1,\"type\":\"hello\",\"device\":\"rehabsense-esp32\",\"firmware\":\"%s\","
           "\"sample_rate_hz\":100,\"accel_range_g\":%.0f,\"gyro_range_dps\":%.0f,"
           "\"dlpf_hz\":44,\"fsr_pin\":%d,\"fsr_fixed_resistor_ohm\":%lu,\"who_am_i\":%u,"
           "\"link\":\"%s\"}\n",
           FIRMWARE_VERSION, ACCEL_RANGE_G, GYRO_RANGE_DPS, PIN_FSR,
           (unsigned long)FSR_FIXED_RESISTOR_OHM, (unsigned)whoAmI, linkName());
}

// ------------------------------------------------------------------ WiFi
#if LINK_MODE != LINK_USB
static void onNewConnection() {
  client.setNoDelay(true);                   // send each line immediately (no Nagle delay)
  client.write((const uint8_t *)helloLine, strlen(helloLine));
  Serial.printf("PC connected from %s\n", client.remoteIP().toString().c_str());
}

static void wifiSetup() {
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);                      // power save adds 100+ ms latency spikes
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  Serial.printf("Connecting to WiFi \"%s\"", WIFI_SSID);
  const uint32_t start = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - start < 20000) {
    delay(250);
    Serial.print(".");
  }
  Serial.println();
  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("WARNING: WiFi not connected yet (check SSID/password, 2.4 GHz only). "
                   "Retrying in the background; sampling continues.");
  }
#if LINK_MODE == LINK_WIFI_SERVER
  server.begin();
  server.setNoDelay(true);
#endif
}

static void reportWifi() {
  const bool connected = WiFi.status() == WL_CONNECTED;
  if (connected && !wifiWasConnected) {
    char text[200];
#if LINK_MODE == LINK_WIFI_SERVER
    if (MDNS.begin(MDNS_NAME)) {
      MDNS.addService("rehabsense", "tcp", TCP_SERVER_PORT);
    }
    snprintf(text, sizeof(text),
             "WiFi connected. Dashboard: Hardware -> WiFi -> PC connects to ESP32, address %s "
             "(or %s.local), port %u. Signal %d dBm",
             WiFi.localIP().toString().c_str(), MDNS_NAME, (unsigned)TCP_SERVER_PORT, (int)WiFi.RSSI());
#else
    snprintf(text, sizeof(text), "WiFi connected, ESP32 address %s. Connecting to the PC at %s:%u. Signal %d dBm",
             WiFi.localIP().toString().c_str(), PC_IP, (unsigned)PC_PORT, (int)WiFi.RSSI());
#endif
    Serial.println(text);
  } else if (!connected && wifiWasConnected) {
    Serial.println("WiFi lost - reconnecting (samples taken meanwhile are not delivered)");
  }
  wifiWasConnected = connected;
}

static void serviceConnection() {
  const uint32_t now = millis();
  if (now - lastWifiCheckMs >= 250) {       // cheap status check, 4x per second
    lastWifiCheckMs = now;
    reportWifi();
  }
#if LINK_MODE == LINK_WIFI_SERVER
  // A new connection replaces the old one (e.g. the PC reconnected after a drop-out).
  if (server.hasClient()) {
#if defined(ESP_ARDUINO_VERSION_MAJOR) && ESP_ARDUINO_VERSION_MAJOR >= 3
    WiFiClient incoming = server.accept();
#else
    WiFiClient incoming = server.available();
#endif
    if (incoming) {
      if (client.connected()) {
        client.stop();
      }
      client = incoming;
      onNewConnection();
    }
  }
#else
  if (!client.connected() && WiFi.status() == WL_CONNECTED &&
      now - lastClientAttemptMs >= CLIENT_RETRY_MS) {
    lastClientAttemptMs = now;
    client.stop();
    if (client.connect(PC_IP, PC_PORT, (int32_t)CLIENT_CONNECT_TIMEOUT_MS)) {
      onNewConnection();
    }
  }
#endif
  const bool connectedNow = client.connected();
  if (clientWasConnected && !connectedNow) {
    Serial.println("PC disconnected");
  }
  clientWasConnected = connectedNow;
}
#endif

// ------------------------------------------------------------------ setup
void setup() {
#if defined(ARDUINO_ARCH_ESP32)
  Serial.setTxBufferSize(2048);              // must be called before begin()
#endif
  Serial.begin(BAUD_RATE);
  delay(200);

  Wire.begin(PIN_SDA, PIN_SCL);
  Wire.setClock(400000);                     // 400 kHz: 14-byte read takes ~0.4 ms

  analogReadResolution(12);                  // 0..4095
  analogSetPinAttenuation(PIN_FSR, ADC_11db); // full 0..~3.1 V input range

  Serial.printf("RehabSense ESP32 firmware %s starting (link: %s)\n", FIRMWARE_VERSION, linkName());
  if (!mpuRead(REG_WHO_AM_I, &whoAmI, 1)) {
    Serial.println("ERROR: MPU6050 not found on I2C (check SDA/SCL wiring and 3V3)");
  } else if (whoAmI != 0x68) {
    Serial.printf("WARNING: WHO_AM_I = 0x%02X (expected 0x68, clone chip?)\n", whoAmI);
  }
  if (!mpuSetup()) {
    Serial.println("ERROR: MPU6050 configuration failed");
  }
  buildHello();

#if LINK_MODE == LINK_USB
  Serial.print(helloLine);                   // hello message (docs/PROTOCOL.md section 2.2)
#else
  wifiSetup();
#endif

  nextSampleUs = micros() + SAMPLE_PERIOD_US;
}

// ------------------------------------------------------------------ loop
void loop() {
#if LINK_MODE != LINK_USB
  serviceConnection();
#endif

  // Fixed-rate scheduler: wait for the next 10 ms slot (no delay(10) drift).
  if ((int32_t)(micros() - nextSampleUs) < 0) {
    return;
  }
  nextSampleUs += SAMPLE_PERIOD_US;
  // If we fell far behind (e.g. blocked output), resynchronise instead of bursting.
  if ((int32_t)(micros() - nextSampleUs) > (int32_t)(5 * SAMPLE_PERIOD_US)) {
    nextSampleUs = micros() + SAMPLE_PERIOD_US;
  }

  const uint32_t timestampMs = millis();     // time of sampling, not of sending
  const uint32_t seq = sequence++;           // increments even if the read fails -> host sees a gap

  uint8_t raw[14];
  if (!mpuRead(REG_ACCEL_XOUT_H, raw, sizeof(raw))) {
    i2cErrors++;
    if (i2cErrors % 100 == 1) {
      char text[80];
      snprintf(text, sizeof(text), "ERROR: MPU6050 read failed (%lu errors)", (unsigned long)i2cErrors);
      sendStatus(text);
    }
    return;
  }
  const int fsrRaw = analogRead(PIN_FSR);

  const float ax = toInt16(&raw[0]) / ACCEL_LSB_PER_G * STANDARD_GRAVITY;
  const float ay = toInt16(&raw[2]) / ACCEL_LSB_PER_G * STANDARD_GRAVITY;
  const float az = toInt16(&raw[4]) / ACCEL_LSB_PER_G * STANDARD_GRAVITY;
  // raw[6..7] = temperature (not used)
  const float gx = toInt16(&raw[8]) / GYRO_LSB_PER_DPS;
  const float gy = toInt16(&raw[10]) / GYRO_LSB_PER_DPS;
  const float gz = toInt16(&raw[12]) / GYRO_LSB_PER_DPS;

  char line[200];
  const int n = snprintf(line, sizeof(line),
                         "{\"v\":1,\"timestamp_ms\":%lu,\"sequence\":%lu,"
                         "\"accel_x\":%.3f,\"accel_y\":%.3f,\"accel_z\":%.3f,"
                         "\"gyro_x\":%.2f,\"gyro_y\":%.2f,\"gyro_z\":%.2f,\"fsr_raw\":%d}\n",
                         (unsigned long)timestampMs, (unsigned long)seq,
                         ax, ay, az, gx, gy, gz, fsrRaw);
  if (n > 0 && n < (int)sizeof(line)) {
    sendData(line, (size_t)n);
  }
}
