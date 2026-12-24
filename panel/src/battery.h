// The optional battery. Without one connected, `present` stays false and the panel shows nothing about it.
#pragma once

enum BatteryState { BAT_IN_USE, BAT_CHARGING, BAT_FULL };
struct Battery {
  bool present = false;
  int percent = 0, mv = 0, raw = -1;  // raw: the state as the chip gives it
  BatteryState state = BAT_IN_USE;
};
extern Battery g_battery;
int batteryNow();  // state * 10000 + millivolts, straight from the chip (to test charging in sleep)
bool batteryTick();  // call often; true when something changed
