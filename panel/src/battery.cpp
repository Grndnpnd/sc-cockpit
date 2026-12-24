#include "battery.h"

#include <Arduino.h>
#include <Wire.h>

// A small helper chip on the board measures the battery. It is only ever read here: writing to it changes other things.
// Registers: 4-7 battery millivolts, 8 percent, 9 state (1 charging, 2 full, 3 giving power, 4 fault).
// The percentage is only an estimate from the voltage, which sags when the screen gets brighter. So the number shown
// follows it slowly: one step in 10 seconds.
static const int CHIP = 0x2F, READS = 5;
Battery g_battery;

static bool reg(uint8_t at, uint8_t &value) {  // it answers one register at a time
  Wire.beginTransmission(CHIP);
  Wire.write(at);
  if (Wire.endTransmission(false) || Wire.requestFrom(CHIP, 1) != 1) return false;
  value = Wire.read();
  return true;
}

int batteryNow() {
  uint8_t lo, hi, state;
  return reg(4, lo) && reg(5, hi) && reg(9, state) ? state * 10000 + (hi << 8 | lo) : 0;
}

bool batteryTick() {
  static uint32_t at;
  static int volts[READS], n, misses;
  static bool gone;
  if (gone || (at && millis() - at < 2000)) return false;
  at = max<uint32_t>(millis(), 1);
  uint8_t v[6];
  for (int i = 0; i < 6; i++)
    if (!reg(4 + i, v[i])) {
      if (++misses >= 5 && !g_battery.present) gone = true;  // a board without the chip
      return false;
    }
  misses = 0;
  int mv = v[0] | v[1] << 8, percent = v[4], state = v[5];
  // With nothing in the socket the charger's own voltage shows there, so ask for a steady, believable battery.
  g_battery.raw = state;
  volts[n++ % READS] = !v[2] && !v[3] && mv >= 3000 && mv <= 4350 && percent <= 100 && state < 4 ? mv : 0;
  int lo = 9999, hi = 0;
  for (int x : volts) { lo = min(lo, x); hi = max(hi, x); }
  Battery now = g_battery;
  now.present = n >= READS && (lo > 0 && hi - lo < (g_battery.present ? 400 : 120));
  if (volts[(n - 1) % READS]) {
    static uint32_t stepAt;
    if (!g_battery.present) now.percent = percent;
    else if (percent != now.percent && millis() - stepAt > 10000) {
      now.percent += percent > now.percent ? 1 : -1;
      stepAt = millis();
    }
    now.mv = mv;
    now.state = state == 1 ? BAT_CHARGING : state == 2 ? BAT_FULL : BAT_IN_USE;
  }
  bool changed = now.present != g_battery.present || (now.present && (now.percent != g_battery.percent ||
                 now.state != g_battery.state || abs(now.mv - g_battery.mv) >= 10));
  if (changed) g_battery = now;
  return changed;
}
