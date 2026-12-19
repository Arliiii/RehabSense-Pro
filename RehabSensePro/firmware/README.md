# RehabSense Pro — ESP32 firmware

`RehabSense_ESP32/RehabSense_ESP32.ino` implements protocol v1 (`docs/PROTOCOL.md`):
100 Hz JSON lines over **WiFi (TCP)** or USB serial (460800 baud), MPU6050 ±4 g / ±500 °/s /
DLPF 44 Hz, FSR406 on GPIO34.

> **Status:** C++ syntax checked on a PC with g++ and stub Arduino/WiFi headers for all
> three link modes. It has **not yet been compiled with the ESP32 toolchain and not
> tested on a real board or WiFi network.**

## Wiring

| Part | Pin | ESP32 |
|---|---|---|
| MPU6050 | VCC / GND | 3V3 / GND |
| MPU6050 | SDA / SCL | GPIO21 / GPIO22 |
| MPU6050 | AD0 | GND (I²C address 0x68) |
| FSR406 | one leg | 3V3 |
| FSR406 | other leg | GPIO34 **and** 10 kΩ to GND |

GPIO34 is an ADC1 pin (ADC2 cannot be used while Wi-Fi is active).

## Flashing (Arduino IDE 2)

1. *File → Preferences → Additional boards manager URLs*:
   `https://espressif.github.io/arduino-esp32/package_esp32_index.json`
2. *Tools → Board → Boards Manager* → install **esp32 by Espressif Systems**.
3. Open `RehabSense_ESP32.ino`, select **ESP32 Dev Module** and the COM port, click **Upload**.
4. *Tools → Serial Monitor*, set **460800 baud**. WiFi modes: the WiFi status and the
   ESP32's IP address. `LINK_USB`: the hello line and then 100 JSON lines per second.

## WiFi settings (top of the sketch)

```cpp
#define LINK_MODE LINK_WIFI_SERVER          // LINK_WIFI_SERVER (recommended), LINK_WIFI_CLIENT or LINK_USB
static const char *WIFI_SSID = "YOUR_WIFI_NAME";        // 2.4 GHz network
static const char *WIFI_PASSWORD = "YOUR_WIFI_PASSWORD";
static const char *PC_IP = "192.168.1.100";             // only for LINK_WIFI_CLIENT
```

- **LINK_WIFI_SERVER (recommended):** after upload, open the Serial Monitor (460800 baud).
  It prints `WiFi connected. Dashboard: ... address 192.168.x.y (or rehabsense.local), port 3333`.
  In the dashboard: Hardware → WiFi → *PC connects to ESP32* → enter that address → Test connection → Connect.
- **LINK_WIFI_CLIENT:** the dashboard (Hardware → WiFi → *ESP32 connects to PC*) shows the PC's
  address; put it into `PC_IP`, upload, start listening in the dashboard, and allow port 5005 once
  with `wifi_firewall.bat` (right-click → Run as administrator).
- PC and ESP32 must be on the same network. Campus WiFi such as eduroam (username login,
  device isolation) does not work: use a phone hotspot (2.4 GHz / "maximise compatibility")
  or a home router.
- Do not commit your real WiFi password to a shared repository.

## Mounting (important for the software)

Mount the MPU6050 on the **back of the hand**: +x towards the fingertips, +y towards the
thumb, +z out of the back of the hand. Then wrist flexion/extension is a rotation about +y.
If the board is mounted differently, change `SensorMountingConfig` in `rehabsense/config.py`
(no firmware change needed) and send a photo of the mounting to the software developer.

## Testing with the PC software

WiFi: see "WiFi settings" above (the Serial Monitor may stay open in WiFi mode).

USB (`LINK_USB`):

1. Close the Arduino Serial Monitor (only one program can open a COM port on Windows).
2. Dashboard → **Hardware** → *Refresh ports* → choose the port (CP210x/CH340 boards are marked) →
   **Test connection**. Expected verdict: `ok`, sample rate ≈ 100 Hz.
3. **Connect** → the dashboard shows HARDWARE MODE and live data.
