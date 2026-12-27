// Building blocks for the cockpit screens: colours, text, buttons, and the drawn instruments.
#pragma once
#include <Arduino.h>
#include <lvgl.h>

#include <string>

#define C(hex) lv_color_hex(hex)
constexpr uint32_t BG = 0x05080B, PANEL = 0x0B1217, LINE = 0x1B2933, CELL = 0x0F181E, TEXT = 0xD8E8EE, MUTED = 0x7690A0,
                   DIM = 0x33454F, TRACK = 0x15232C, GREEN = 0x44D17A, AMBER = 0xF2B23A, RED = 0xFF4D4D, WHITE = 0xFFFFFF;
extern uint32_t g_accent;          // follows the ship's maker
extern lv_style_t g_accentText;    // labels that use the accent colour

LV_FONT_DECLARE(ox14) LV_FONT_DECLARE(ox16) LV_FONT_DECLARE(ox20) LV_FONT_DECLARE(ox30) LV_FONT_DECLARE(ox84)
LV_FONT_DECLARE(ic20) LV_FONT_DECLARE(ic34)

// Icons used by name in the firmware (Material Design Icons code points).
#define IC_HEART "\U000F05F6"
#define IC_WATER "\U000F058C"
#define IC_FOOD "\U000F025B"
#define IC_OXYGEN "\U000F0647"
#define IC_ROCKET "\U000F14DE"
#define IC_SPEED "\U000F04C5"
#define IC_ENGINE "\U000F01FA"
#define IC_PERSON "\U000F0004"
#define IC_SHIELD "\U000F0498"
#define IC_GUN "\U000F0703"
#define IC_DOOR "\U000F081C"
#define IC_GEAR "\U000F05D4"
#define IC_AIM "\U000F01A3"
#define IC_TUNE "\U000F062E"
#define IC_CLOCK "\U000F0150"
#define IC_PIN "\U000F034E"
#define IC_UP "\U000F0737"
#define IC_DOWN "\U000F072E"
#define IC_COG "\U000F0493"
#define IC_WIFI "\U000F05A9"
#define IC_USB "\U000F0553"
#define IC_LOCK "\U000F033E"
#define IC_VOLUME "\U000F057E"
#define IC_CHAT "\U000F036A"
#define IC_MIC "\U000F036C"
#define IC_BRIGHT "\U000F00DF"
#define IC_BATTERY "\U000F0079"
#define IC_CHARGING "\U000F0084"

lv_obj_t *box(lv_obj_t *parent, int x, int y, int w, int h, uint32_t bg, int radius = 0);
lv_obj_t *card(lv_obj_t *parent, int x, int y, int w, int h, const char *title = nullptr);  // panel with corner marks
void border(lv_obj_t *o, uint32_t color, int width = 1);
lv_obj_t *label(lv_obj_t *parent, int x, int y, int w, const lv_font_t *font, uint32_t color, const char *text = "",
                lv_text_align_t align = LV_TEXT_ALIGN_LEFT);
void hide(lv_obj_t *o, bool hidden);
uint32_t levelColor(float fraction);  // accent, amber under 30%, red under 15%

// Only touches a label when its text or colour changed: redraws are what cost time here.
struct Text {
  lv_obj_t *o = nullptr;
  std::string last;
  uint32_t color = 0xFFFFFFFF;
  void set(const char *t);
  void tint(uint32_t c);
};

// A warning light: 0 off, 1 green, 2 amber, 3 red; +4 flashes.
struct Lamp {
  lv_obj_t *o = nullptr;
  Text text;
  int last = -99;
  void make(lv_obj_t *parent, int x, int y, int w, int h, const char *name);
  void set(int s);
  void blink(bool lit);
  void paint(int s, bool lit);
};

// ---------- buttons ----------
enum { FLAG_HOLD = 1, FLAG_DANGER = 2, FLAG_QUIET = 4, FLAG_PUSH = 8 };  // quiet: a second tap, but no red edge until the first; push: it switches nothing, so no on/off knob
enum ButtonLook { LOOK_ICON, LOOK_SWITCH, LOOK_TEXT };
struct Button {
  lv_obj_t *o = nullptr, *text = nullptr, *icon = nullptr, *track = nullptr, *knob = nullptr;
  ButtonLook look = LOOK_TEXT;
  std::string name, title;
  bool ignore = false;  // this touch began right after the page changed by itself
  int flags = 0, state = -1;
  uint32_t bright = 0;  // its own colour at rest, with a white edge
  uint32_t pressedAt = 0, armedAt = 0;
  void make(lv_obj_t *parent, int x, int y, int w, int h, ButtonLook how);
  void assign(const char *action, const char *label, int flags, const char *icon);
  void lamp(int s);  // 0 off, 1 on, 2 moving, 3 alert
};
typedef void (*PressHandler)(const char *action, uint32_t holdMs);
bool strayTouch(const Button *b);  // ui.cpp: the page changed under the finger, and this button was not there before
void buttonsBegin(PressHandler onPress);
const char *switchOn(const std::string &toggle);  // null: not a power or engine switch
void buttonsDisarm(bool onlyIfOld = false);
void press(const char *action, uint32_t holdMs = 0);

// "Slide to engage": fires only when dragged all the way.
struct Slider {
  lv_obj_t *track = nullptr, *knob = nullptr;
  Text text;
  std::string action;
  int travel = 0;
  bool ready = true;
  void set(const char *t, bool isReady);  // not ready: the knob is grey. Sliding still works, the game has the last word
  void make(lv_obj_t *parent, int x, int y, int w, int h, const char *icon, const char *actionName);
};

// The battery on the gear button: percent over a bar that fills, moving while it charges. Hidden without a battery.
struct BatteryPill {
  lv_obj_t *o = nullptr, *bar = nullptr;
  Text text;
  void make(lv_obj_t *parent, int x, int y);
  void set();
  void tick();
};

// ---------- drawn instruments ----------
// Values glide towards their targets so 10 updates a second look smooth.
struct Glide {
  float now = 0, target = 0;
  bool step(float rate = 0.22f, float eps = 0.002f);  // true if it moved
};

struct History {  // a scrolling graph's samples
  static const int N = 136;
  float v[N] = {};
  int count = 0, head = 0;
  void push(float x);
  float at(int i) const { return v[(head - count + i + 2 * N) % N]; }  // 0 = oldest
};

struct Graph {
  lv_obj_t *o = nullptr;
  History data;
  Glide lo, hi;
  uint32_t color = 0;     // 0: accent
  float minSpan = 1, mark = NAN;
  bool fromZero = false;
  void make(lv_obj_t *parent, int x, int y, int w, int h);
  void push(float x);
};

void arc(lv_layer_t *l, int cx, int cy, int r, int width, float from, float to, uint32_t color, lv_opa_t opa = LV_OPA_COVER,
         bool rounded = false);
// Repaint only the part of a ring between two angles.
void redrawArc(lv_obj_t *o, int cx, int cy, int outer, int inner, float from, float to);

struct Dial {  // speed, with a boost ring inside
  lv_obj_t *o = nullptr;
  Glide speed, boost, top;
  bool boosting = false;
  std::string unit;  // instead of M/S, if the bridge says so
  int shown = -1;
  uint32_t look = 0;
  void make(lv_obj_t *parent, int x, int y, int size);
  void tick();
};

struct Tape {  // scrolling compass
  lv_obj_t *o = nullptr;
  float now = 0, target = 0;
  int mark = -1;  // tenths of a degree: the way to the spot you are guided to
  void make(lv_obj_t *parent, int x, int y, int w, int h);
  void setMark(float deg);
  void tick();
};

struct Tank {  // fuel, with a moving surface
  lv_obj_t *o = nullptr;
  Glide level;
  bool fitted = true, odd = false;
  float phase = 0;
  Text value;
  lv_obj_t *title = nullptr;
  void make(lv_obj_t *parent, int x, int y, int w, int h, const char *name);
  void set(float f);
  void show(bool on);
  void tick();
};

struct Ring {  // a round gauge with an icon in the middle
  lv_obj_t *o = nullptr;
  Glide level;
  Text icon, value;
  uint32_t color = 0;  // 0: by level
  void make(lv_obj_t *parent, int cx, int y, int size, const char *iconText, const char *name);
  void set(float f, const char *text);
  void tick();
};

struct Warp {  // stars flying past; speed follows the quantum drive
  static const int N = 90;
  lv_obj_t *o = nullptr;
  float a[N], d[N];
  Glide speed, spool, cal;
  int count = 60, radius = 78, turn = 0;
  bool rings = true;
  void make(lv_obj_t *parent, int x, int y, int w, int h, int stars, int radius, bool rings);
  void tick(float dt);
};

struct Ecg {  // heartbeat trace at the pilot's real heart rate
  static const int N = 200;
  lv_obj_t *o = nullptr;
  float y[N] = {};
  float cursor = 0, beat = 0, bpm = 0;
  bool alive = false, pulse = false;  // pulse: true just after a beat
  void make(lv_obj_t *parent, int x, int y, int w, int h);
  void tick(float dt);
};
