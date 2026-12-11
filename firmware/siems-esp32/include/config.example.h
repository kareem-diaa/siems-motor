// Copy this file to config.h (gitignored) and edit. If config.h is missing the build uses this file.
// Every pin and sensor choice below is TODO(VERIFY): confirm against what is actually wired.
#pragma once

#define FW_VERSION "siems-esp32-1.0.0"   // "-mock" is appended automatically in the mock build
#define DEVICE_ID  "lab-motor-1"         // lab-motor-1, iskra-test-1, ...

// MOCK_SENSORS is set by the PlatformIO env (mock = 1, real = 0). Do not set it here.
#ifndef MOCK_SENSORS
#define MOCK_SENSORS 0
#endif

// ---- which sensors are fitted (real env only) ----
#define USE_PZEM        1    // 0 none, 1 single phase, 3 three phases (addresses 0x01..0x03)
#define USE_SCT         1    // SCT-013-030 clamp on an ADC pin; used for `ia` only when USE_PZEM is 0
#define USE_MPU         1    // MPU6050 vibration (RMS acceleration in g)
#define USE_DS18B20     2    // 0 none, 1 frame only, 2 frame + ambient (temp_amb_c)
#define USE_RPM         1    // TCRT5000 / A3144 pulse input
#define RPM_PULSES_PER_REV 1 // reflective tapes / magnets per shaft revolution

// ---- pins TODO(VERIFY) ----
#define PZEM_RX_PIN     16   // ESP32 RX2  <- PZEM TX   (PZEM needs 5 V supply)
#define PZEM_TX_PIN     17   // ESP32 TX2  -> PZEM RX
#define SCT_ADC_PIN     34   // ADC1 only (ADC2 stops working with Wi-Fi on)
#define MPU_SDA_PIN     21
#define MPU_SCL_PIN     22
#define DS18B20_PIN     4    // 4.7 kohm pull-up to 3.3 V; both sensors on this one wire
#define RPM_PIN         27

// ---- calibration TODO(VERIFY) ----
#define SCT_AMPS_PER_VOLT 30.0f   // SCT-013-030: 30 A -> 1 V. Trim against a reference clamp meter.
#define ADC_VREF          3.3f
// DS18B20 ROM addresses are printed at boot as "# DS18B20 #n address 28FF...". Paste them here
// (16 hex chars) to say which sensor is on the motor frame and which measures the air.
// Empty or not found on the bus: falls back to bus order (first = frame, second = ambient).
#define DS_FRAME_ADDR     ""
#define DS_AMBIENT_ADDR   ""
#define RPM_DEBOUNCE_US   500     // ignore pulses closer than this

// ---- outputs ----
#ifndef MOCK_INJECT_BAD
#define MOCK_INJECT_BAD 0         // 1 = mock sends NaN/-127/inf every 5th line to test omission
#endif
#define OUT_SERIAL 1
#define OUT_MQTT   0              // P4

// Wi-Fi / MQTT (P4): the phone hotspot and the laptop's IP
#define WIFI_SSID  "your-hotspot"
#define WIFI_PASS  "your-password"
#define MQTT_HOST  "192.168.43.10"
#define MQTT_PORT  1883
