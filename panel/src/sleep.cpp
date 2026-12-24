#include "sleep.h"

#include <Arduino.h>
#include <Wire.h>
#include <esp_sleep.h>

#include "battery.h"
#include "board.h"
#include "link.h"

// The panel restarts first and sleeps before anything else is started. That way nothing has to be shut down piece by piece,
// and any other reset (the power switch, the flash tool) starts it normally.
// The touch chip's signal is on GPIO 42, which can't wake this chip from deep sleep (only 0 to 15 can). So this is light
// sleep in short naps, with a look at the touch chip in between.
static const uint32_t ASLEEP = 0x51EE9A5E, TESTED = 0x7E57ED00, NAP_US = 150000, HOLD_MS = 500;
RTC_NOINIT_ATTR static uint32_t s_flag, s_seconds, s_slept, s_naps, s_failed, s_battery;

void sleepStart(int seconds) {
  boardBacklight(0);
  s_seconds = seconds;
  s_flag = ASLEEP;
  esp_restart();
}

void sleepIfAsked() {
  bool asked = s_flag == ASLEEP && esp_reset_reason() == ESP_RST_SW;
  if (!asked) { if (s_flag == ASLEEP) s_flag = 0; return; }
  s_flag = 0;
  boardSleepBegin();
  s_naps = s_failed = 0;
  uint32_t start = millis(), heldAt = 0;
  bool released = false;  // the finger that asked for sleep may still be on the glass
  while (!s_seconds || millis() - start < s_seconds * 1000) {
    if (!boardTouched()) { released = true; heldAt = 0; }
    else if (released) {
      if (!heldAt) heldAt = millis();
      if (millis() - heldAt > HOLD_MS) break;
      delay(20);
      continue;
    }
    esp_sleep_enable_timer_wakeup(NAP_US);
    s_naps++;
    if (esp_light_sleep_start() != ESP_OK) { s_failed++; delay(NAP_US / 1000); }
  }
  s_slept = millis() - start;
  s_battery = batteryNow();
  if (s_seconds) s_flag = TESTED;
  esp_restart();
}

void sleepReport() {
  if (s_flag != TESTED) return;
  s_flag = 0;
  out.printf(">{\"t\":\"slept\",\"ms\":%u,\"naps\":%u,\"failed\":%u,\"battery\":%u,\"touch\":%d}\n", (unsigned)s_slept, (unsigned)s_naps, (unsigned)s_failed,
             (unsigned)s_battery, boardTouchAddress());
}
