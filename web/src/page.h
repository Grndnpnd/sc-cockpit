// What the page around the program does for it (web/panel.js).
#pragma once
#include <stdint.h>
#define JS(name) __attribute__((import_module("page"), import_name(#name))) extern "C"

JS(send) void js_send(const char *json, int n);           // a line for the bridge
JS(sound) void js_sound(const char *name, int n);
JS(save) void js_save(const char *json, int n);           // keep the settings
JS(look) void js_look(int bright);                        // 5..100
JS(full) void js_full();                                  // full screen on or off
JS(settings) void js_settings(int open);                    // the settings screen opens or closes
JS(begin) void js_begin();                                // a new picture starts: everything is drawn again
JS(clip) void js_clip(float x, float y, float w, float h);
JS(fill) void js_fill(float x, float y, float w, float h, float r, uint32_t color);  // colours: 0xRRGGBBAA
JS(edge) void js_edge(float x, float y, float w, float h, float r, float width, int sides, uint32_t color);
JS(arc) void js_arc(float x, float y, float r, float width, float from, float to, int rounded, uint32_t color);
JS(line) void js_line(float x1, float y1, float x2, float y2, float width, uint32_t color);
JS(letter) void js_letter(int font, uint32_t code, float x, float y, uint32_t color);  // y: the line it stands on
JS(triangle) void js_triangle(float x1, float y1, float x2, float y2, float x3, float y3, uint32_t color);
JS(image) void js_image(const void *alpha, int w, int h, int version, float x, float y, uint32_t color);

JS(app) void js_app(const char *what, int n);             // a button only the iPad app has

extern bool g_canFill;
extern bool g_app;     // in the iPad app: it can hear, and it knows which PC it is on
extern int g_voice;    // VoiceState
extern float g_loud;   // the microphone, 0..1
extern int g_pictures;  // counts up when a ship picture changes: the same memory holds another one
void drawBegin();
