// Elecrow CrowPanel Advance 9" ESP32-P4: screen, touch, backlight and the LVGL glue.
#pragma once
#include <stdint.h>

constexpr int SCREEN_W = 1024;
constexpr int SCREEN_H = 600;

bool boardBegin();                 // brings up the screen, touch and LVGL; false if the screen failed
const char *boardError();          // what failed, or ""
int boardTouchAddress();           // GT911 I2C address, 0 if not found
void boardBacklight(int percent);  // 0..100
void boardFakeTouch(int x, int y, int x2, int y2, int ms);  // a pretend tap or drag, for testing from the PC
void boardSleepBegin();            // instead of boardBegin(): everything off but the touch chip
bool boardTouched();               // is a finger on the glass (for sleep)
uint32_t boardFrames();            // frames shown so far
uint32_t boardDrawMs();            // milliseconds spent drawing so far
const uint16_t *boardFrontBuffer();  // the RGB565 image now on the screen

// The chip's own memory is small, and the Wi-Fi radio needs about 60 KB of it. Blocks from this size up, such as the
// buttons and their texts, come from the 32 MB chip instead.
static const unsigned BIG_MEMORY_FROM = 64;
