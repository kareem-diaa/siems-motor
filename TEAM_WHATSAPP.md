*SIEMS – hardware plan for today (please read before buying)* ⚡

Hi team, here is the final list for the lab demo kit, the safety rule, what the ESP32 must send, and the lab test steps.

━━━━━━━━━━━━━━
*1) SHOPPING LIST*
━━━━━━━━━━━━━━
This is the *lab demo kit*. It is NOT the Week 3 product kit. The Week 3 costs (CAPEX USD 506) stay the same: don't change them.

*What changes vs the Week 3 kit (Malak's list):*
• 3× ZMPT101B + ADS1115 → *PZEM-004T v3.0 (100 A, with CT)*. It gives voltage, current, power, PF, frequency and kWh already calibrated. ZMPT needs calibration we don't have time for.
• SCT-013 100 A → *SCT-013-030 (30 A)*. The lab motor is small, so 30 A gives better resolution. ⚠ Check the motor nameplate current first. If it is above 30 A, buy the 100 A one.
• Inductive RPM sensor (needs 12–24 V) → *TCRT5000 IR + reflective tape* (simpler, 3.3–5 V).
• *NEW: MPU6050 (vibration) + 2× DS18B20 (motor + room temperature).* We need them to detect bearing faults.
• SD card + RTC → *not needed for the demo* (the laptop saves the data).

*Buy:*
1. ESP32 DevKit (30-pin, CP2102) ×1 → *EGP 280* at Makers ✅ makerselectronics.com/?p=557112 (Future has ESP32-S3 at EGP 550, also OK)
2. PZEM-004T v3.0 + 100 A CT → *×1* if we do the single-phase demo, *×3* for the full 3-phase demo → price *NOT verified* in Egypt ❓ Ask RAM (WhatsApp +20 122 211 7788), Makers, Future. Budget about EGP 600–900 each (estimate).
3. SCT-013-030 ×1 → *NOT verified* ❓ Makers has the 100 A version at *EGP 400* ✅ makerselectronics.com/?p=345637. Ask for the 030 in store. Don't buy the Ubuy import (EGP 1,151).
4. TCRT5000 IR sensor module ×1 → *EGP 30* at Makers ✅ + reflective tape (or white tape)
   – Backup option: A3144 hall sensor + small magnet ❓ (price not verified). The A3144 needs a 5 V supply.
5. MPU6050 ×1 → *EGP 100* at Makers ✅ / EGP 110 at Future ✅ (ADXL345 is also fine if it's cheaper)
6. DS18B20 waterproof 1 m ×2 → *EGP 65 each* at Makers ✅ (one on the motor body, one in the room air)
7. 4.7 kΩ resistor, 2× 10 kΩ, 10 µF capacitor, 3.5 mm audio jack socket (for the SCT-013), jumper wires, breadboard → ~EGP 100–200 ❓
8. Plastic ABS enclosure for the PZEM modules → ~EGP 100–250 ❓
9. 5 V power: *no extra adapter*. The ESP32 runs from the laptop USB cable. Please bring a *good micro-USB data cable*.

*Total (estimate):* about *EGP 1,700–2,300* for single-phase, about *EGP 2,900–4,100* for 3-phase.
✅ = price seen online on 11 Dec 2026 (check the live page) · ❓ = not verified, ask the shop

*"Orbit Core" board:* we searched again and found no board with that name. Buy the ESP32.

━━━━━━━━━━━━━━
*2) SAFETY RULE (no exceptions)* 🔴
━━━━━━━━━━━━━━
*Anything that touches 230 V / 400 V is wired ONLY by the lab engineer, inside a closed enclosure, with the power OFF.*
That includes the PZEM voltage wires. We (students) only touch the low-voltage side: ESP32, sensors, USB.
• The CT clamp goes around *ONE wire only* (one phase), not the whole cable.
• The RPM sensor and the tape go on with the motor *OFF*. Keep hands, cables and hair away from the shaft.
• At Iskraemeco: *current clamp only*, put on by their electrician. No voltage connection, no production motors.

━━━━━━━━━━━━━━
*3) WHAT THE ESP32 MUST SEND* 💻
━━━━━━━━━━━━━━
One line per second, over USB (and Wi-Fi later). Exactly these names:

```
{"device_id":"lab-motor-1","ts":1765450000.0,"va":231.2,"vb":229.8,"vc":230.5,"ia":2.41,"ib":2.38,"ic":2.45,"p_w":1180.5,"pf":0.81,"freq":50.01,"energy_kwh":0.1234,"rpm":1452,"vib_rms":0.062,"temp_c":36.4}
```
Units: V, A, W, PF 0–1, Hz, kWh, rpm, vibration in g, °C.
Single-phase demo: just leave out vb, vc, ib, ic.
Room temperature (optional): add `"temp_amb_c":24.1`.
I'll write the firmware. You only need to wire it as in the wiring table I'll send.

━━━━━━━━━━━━━━
*4) LAB TEST STEPS (bearing fault)* 🔧
━━━━━━━━━━━━━━
Ask the lab engineer first: *can we use a spare or old bearing* for the faulty run? We must not damage the lab motor.

*Before we start, write down:* motor nameplate (kW, V, A, rpm, star/delta), the load (what's connected and its setting), the room temperature, the time, and who is there. Take a photo of the setup.

1. Motor OFF → the engineer fits the sensors and the PZEM → check that the dashboard shows data.
2. Start the motor and let it *warm up for 5 min* (not recorded).
3. *HEALTHY run: 15 min*, recording. Don't touch anything. Note the start and end time.
4. Motor OFF. Let it cool until it's close to the starting temperature (write down the temperature).
5. The engineer prepares the faulty bearing: *dry (grease removed) or dusted*. Write down exactly what was done.
6. *FAULTY run: 15 min*, with the *same load, same setting, same sensor positions*. Don't move the sensors between runs.
7. Motor OFF. Photo of everything. Save the 2 CSV files and send them to me.

If anything looks unsafe (smell, smoke, loud noise, very hot): *stop the motor right away.* The data is not worth it.

Questions → ask me before buying. Thanks all 🙏
