// SIEMS ESP32 firmware: one schema-v1 JSON line per second on USB serial (CLAUDE.md §5).
// Lines starting with "# " are logs. Fields of sensors that are not fitted or not answering are omitted.
//
//   mock env: MOCK_SENSORS=1, synthetic values on a bare board, fw ends in "-mock" (dashboard: Simulated)
//   real env: PZEM-004T, SCT-013 clamp, MPU6050, DS18B20, pulse RPM; each switched in config.h
#include <Arduino.h>
#include <math.h>

#if __has_include("config.h")
#include "config.h"
#else
#include "config.example.h"
#endif

#if MOCK_SENSORS
#define FW_ID FW_VERSION "-mock"
#else
#define FW_ID FW_VERSION
#include <Wire.h>
#include <Adafruit_MPU6050.h>
#include <OneWire.h>
#include <DallasTemperature.h>
#include <PZEM004Tv30.h>
#endif

static uint32_t seqNo = 0;
static uint32_t nextReportMs = 0;

// ---------------------------------------------------------------- JSON line builder
static char line[512];
static size_t lineLen = 0;

static void addNum(const char *key, float value, uint8_t decimals) {
  if (isnan(value) || isinf(value) || lineLen >= sizeof(line) - 40) return;  // omit, never send 0
  lineLen += snprintf(line + lineLen, sizeof(line) - lineLen, ",\"%s\":%.*f", key, decimals, value);
}

static void sendLine(const float *v, const float *i, float p, float pf, float freq, float energy,
                     float rpm, float vib, float temp, float amb) {
  lineLen = snprintf(line, sizeof(line), "{\"device_id\":\"%s\",\"ts\":%.1f", DEVICE_ID, millis() / 1000.0);
  addNum("va", v[0], 1); addNum("vb", v[1], 1); addNum("vc", v[2], 1);
  addNum("ia", i[0], 3); addNum("ib", i[1], 3); addNum("ic", i[2], 3);
  addNum("p_w", p, 1); addNum("pf", pf, 3); addNum("freq", freq, 2);
  addNum("energy_kwh", energy, 4); addNum("rpm", rpm, 0);
  addNum("vib_rms", vib, 4); addNum("temp_c", temp, 1); addNum("temp_amb_c", amb, 1);
  lineLen += snprintf(line + lineLen, sizeof(line) - lineLen, ",\"seq\":%lu,\"fw\":\"%s\"}", (unsigned long)seqNo++, FW_ID);
#if OUT_SERIAL
  Serial.write((const uint8_t *)line, lineLen);
  Serial.write('\n');
#endif
}

static void logf(const char *text) {
  Serial.print("# ");
  Serial.println(text);
}

#if MOCK_SENSORS
// ---------------------------------------------------------------- mock: a healthy 3-phase motor
static uint32_t rngState = 2463534242u;
static float noise(float amplitude) {  // deterministic, so two boards give the same story
  rngState ^= rngState << 13; rngState ^= rngState >> 17; rngState ^= rngState << 5;
  return ((rngState & 0xFFFF) / 32768.0f - 1.0f) * amplitude;
}
static double mockEnergyKwh = 0.0;

static void report() {
  float t = millis() / 1000.0f;
  float v[3] = {230.0f + noise(0.8f), 229.6f + noise(0.8f), 230.4f + noise(0.8f)};
  float i[3] = {2.41f + noise(0.03f), 2.38f + noise(0.03f), 2.45f + noise(0.03f)};
  float pf = 0.81f + noise(0.005f);
  float p = (v[0] * i[0] + v[1] * i[1] + v[2] * i[2]) * pf;
  mockEnergyKwh += p / 3.6e6;
  float temp = 25.0f + 11.0f * (1.0f - expf(-t / 600.0f)) + noise(0.1f);
  sendLine(v, i, p, pf, 50.0f + noise(0.02f), (float)mockEnergyKwh, 1452.0f + noise(3.0f),
           0.062f + fabsf(noise(0.004f)), temp, 25.0f + noise(0.1f));
}

static void beginSensors() { logf("MOCK_SENSORS: values are synthetic"); }

#else
// ---------------------------------------------------------------- real sensors
#if USE_PZEM
static const uint8_t PHASES = (USE_PZEM >= 3) ? 3 : 1;
static PZEM004Tv30 *pzem[3] = {nullptr, nullptr, nullptr};
#endif

#if USE_MPU
static Adafruit_MPU6050 mpu;
static bool mpuOk = false;
#endif

#if USE_DS18B20
static OneWire *oneWire = nullptr;
static DallasTemperature *ds = nullptr;
#endif

#if USE_RPM
static volatile uint32_t pulses = 0;
static volatile uint32_t lastPulseUs = 0;
static uint32_t lastRpmMs = 0;
static void IRAM_ATTR onPulse() {
  uint32_t now = micros();
  if (now - lastPulseUs >= RPM_DEBOUNCE_US) { lastPulseUs = now; pulses++; }
}
#endif

// Sampling task: ~2 kHz current (SCT) and ~1 kHz acceleration (MPU), accumulated for 1 s RMS.
// Runs on its own core-0 task; report() swaps the accumulators out under a spinlock.
static portMUX_TYPE mux = portMUX_INITIALIZER_UNLOCKED;
static double sctSum = 0, sctSq = 0, vibSum = 0, vibSq = 0;
static uint32_t sctN = 0, vibN = 0;

static void samplingTask(void *) {
  TickType_t last = xTaskGetTickCount();
  for (;;) {
    vTaskDelayUntil(&last, 1);  // 1 tick = 1 ms
#if USE_SCT
    double volts = 0;
    for (int k = 0; k < 2; k++) volts += analogRead(SCT_ADC_PIN) * (ADC_VREF / 4095.0);
    double v0 = volts / 2.0;
#endif
#if USE_MPU
    double g = NAN;
    if (mpuOk) {
      sensors_event_t a, gy, tp;
      mpu.getEvent(&a, &gy, &tp);
      g = sqrt(a.acceleration.x * a.acceleration.x + a.acceleration.y * a.acceleration.y +
               a.acceleration.z * a.acceleration.z) / 9.80665;  // magnitude in g, gravity still in
    }
#endif
    taskENTER_CRITICAL(&mux);
#if USE_SCT
    sctSum += v0; sctSq += v0 * v0; sctN += 1;
#endif
#if USE_MPU
    if (!isnan(g)) { vibSum += g; vibSq += g * g; vibN += 1; }
#endif
    taskEXIT_CRITICAL(&mux);
  }
}

// RMS of what was accumulated, with the mean (DC bias / gravity) removed. NAN if nothing was sampled.
static float rmsAcMean(double sum, double sq, uint32_t n) {
  if (n < 10) return NAN;
  double mean = sum / n;
  double var = sq / n - mean * mean;
  return (float)sqrt(var > 0 ? var : 0);
}

static void beginSensors() {
#if USE_PZEM
  for (uint8_t k = 0; k < PHASES; k++) {  // created here, not as globals, so Serial2 exists first
    pzem[k] = (PHASES == 1) ? new PZEM004Tv30(Serial2, PZEM_RX_PIN, PZEM_TX_PIN)
                            : new PZEM004Tv30(Serial2, PZEM_RX_PIN, PZEM_TX_PIN, 0x01 + k);
  }
  logf("PZEM-004T enabled");
#endif
#if USE_MPU
  Wire.begin(MPU_SDA_PIN, MPU_SCL_PIN);
  Wire.setClock(400000);
  mpuOk = mpu.begin();
  if (mpuOk) {
    mpu.setAccelerometerRange(MPU6050_RANGE_4_G);
    mpu.setFilterBandwidth(MPU6050_BAND_260_HZ);
    logf("MPU6050 ok");
  } else {
    logf("MPU6050 NOT FOUND: vib_rms omitted");
  }
#endif
#if USE_DS18B20
  oneWire = new OneWire(DS18B20_PIN);
  ds = new DallasTemperature(oneWire);
  ds->begin();
  ds->setWaitForConversion(false);  // never block sampling; read last second's result next time
  ds->requestTemperatures();
  logf(ds->getDeviceCount() >= USE_DS18B20 ? "DS18B20 ok" : "DS18B20: fewer sensors than USE_DS18B20");
#endif
#if USE_RPM
  pinMode(RPM_PIN, INPUT_PULLUP);
  attachInterrupt(digitalPinToInterrupt(RPM_PIN), onPulse, FALLING);
  lastRpmMs = millis();
#endif
#if USE_SCT
  analogReadResolution(12);
#endif
#if USE_SCT || USE_MPU
  xTaskCreatePinnedToCore(samplingTask, "sampling", 4096, nullptr, 2, nullptr, 0);
#endif
}

static float validTemp(float c) { return (c <= -100.0f || c == 85.0f) ? NAN : c; }  // -127 / power-on 85

static void report() {
  float v[3] = {NAN, NAN, NAN}, i[3] = {NAN, NAN, NAN};
  float p = NAN, pf = NAN, freq = NAN, energy = NAN, rpm = NAN, vib = NAN, temp = NAN, amb = NAN;

#if USE_PZEM
  // Totals are sums over the phases that answered: p_w = ΣP, pf = ΣP ÷ Σ(V·I), energy = ΣE.
  float sumP = 0, sumVA = 0, sumE = 0;
  int answered = 0;
  for (uint8_t k = 0; k < PHASES; k++) {
    float pv = pzem[k]->voltage(), pc = pzem[k]->current(), pp = pzem[k]->power();
    float pe = pzem[k]->energy(), pfreq = pzem[k]->frequency();
    if (isnan(pv) || isnan(pc) || isnan(pp)) continue;  // no answer: omit this phase, never 0
    v[k] = pv; i[k] = pc;
    sumP += pp; sumVA += pv * pc;
    if (!isnan(pe)) sumE += pe;
    if (isnan(freq) && !isnan(pfreq)) freq = pfreq;
    answered++;
  }
  if (answered) {
    p = sumP;
    pf = sumVA > 0 ? fminf(1.0f, sumP / sumVA) : NAN;
    energy = sumE;  // PZEM reports kWh
  }
#elif USE_SCT
  // Current-only recording (no PZEM): ia from the clamp.
#endif

#if USE_SCT
  taskENTER_CRITICAL(&mux);
  float sctRms = rmsAcMean(sctSum, sctSq, sctN);
  sctSum = sctSq = 0; sctN = 0;
  taskEXIT_CRITICAL(&mux);
  if (USE_PZEM == 0) i[0] = sctRms * SCT_AMPS_PER_VOLT;  // with a PZEM its own current is used
#endif

#if USE_MPU
  taskENTER_CRITICAL(&mux);
  vib = rmsAcMean(vibSum, vibSq, vibN);  // std-dev of |a| = gravity removed
  vibSum = vibSq = 0; vibN = 0;
  taskEXIT_CRITICAL(&mux);
#endif

#if USE_DS18B20
  temp = validTemp(ds->getTempCByIndex(DS_FRAME_INDEX));
#if USE_DS18B20 >= 2
  amb = validTemp(ds->getTempCByIndex(DS_AMBIENT_INDEX));
#endif
  ds->requestTemperatures();
#endif

#if USE_RPM
  uint32_t now = millis();
  noInterrupts();
  uint32_t n = pulses; pulses = 0;
  interrupts();
  uint32_t dt = now - lastRpmMs;
  lastRpmMs = now;
  if (dt > 0) rpm = n * 60000.0f / (dt * (float)RPM_PULSES_PER_REV);
#endif

  sendLine(v, i, p, pf, freq, energy, rpm, vib, temp, amb);
}
#endif  // MOCK_SENSORS

void setup() {
  Serial.begin(115200);
  delay(300);
  logf("siems-esp32 " FW_ID " device " DEVICE_ID);
  beginSensors();
  nextReportMs = millis() + 1000;
}

void loop() {
  uint32_t now = millis();
  if ((int32_t)(now - nextReportMs) < 0) {
    delay(2);
    return;
  }
  nextReportMs += 1000;
  if ((int32_t)(now - nextReportMs) > 0) nextReportMs = now + 1000;  // fell behind: don't burst
  report();
}
