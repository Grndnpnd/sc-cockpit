// What you choose on the settings screen. Kept in the chip's own storage, so it survives a restart and an update.
#pragma once
#include <stdint.h>

struct Settings {
  bool effects = true, callouts = true;  // clicks and alarms; spoken lines
  bool voice = false;                    // voice commands: the microphone is off until you switch this on
  bool server = false;                   // the game server's speed and your ping, in the top bar
  int volume = 60, bright = 70;          // above about 75 a PC's USB port cannot also charge the battery
  char ssid[33] = "", pass[65] = "";
  uint8_t key[32] = {};                  // shared with the PC; it is sent over the USB cable only
  bool paired = false;
};
extern Settings g_set;
void settingsLoad();
void settingsSave();
