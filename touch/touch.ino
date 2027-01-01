// Standalone ESP32 serial logger. No motor commands or upstream protocol changes.
// Define TOUCH_ADC_PIN only after checking the ADC input and voltage range.
#include <Arduino.h>
#include "contact_gate.h"

ContactGate gate;
uint32_t lastSample;
uint16_t indexInDemo;

void setup() {
    Serial.begin(115200);
#ifdef TOUCH_ADC_PIN
    analogReadResolution(12);
    Serial.println("# adc");
#else
    Serial.println("# simulated");
#endif
    Serial.println("ms,raw,baseline,delta,state,inhibit_close");
}

void loop() {
    if (Serial.available() && Serial.read() == 'R') {
        gate.reset();
        indexInDemo = 0;
        Serial.println("# reset");
    }
    const uint32_t now = millis();
    gate.poll(now);
    if (uint32_t(now - lastSample) < 5) return;
    lastSample = now;
#ifdef TOUCH_ADC_PIN
    const int raw = analogRead(TOUCH_ADC_PIN);
#else
    // One spike, then a sustained press and release. Send R to repeat.
    const int raw = indexInDemo == 60 || (indexInDemo >= 120 && indexInDemo < 220)
                    ? 1200 : 1000;
    if (indexInDemo < 300) ++indexInDemo;
#endif
    gate.sample(now, raw);
    const char* names[] = {"zero", "clear", "contact", "fault"};
    Serial.printf("%lu,%d,%d,%d,%s,%d\n", (unsigned long)now, raw,
                  gate.baseline(), gate.delta(), names[gate.state()], gate.inhibitClose());
}
