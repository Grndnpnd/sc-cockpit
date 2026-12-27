// The panel's own pages (panel/src/ui*.cpp, widgets.cpp) in a browser. This file does what panel/src/main.cpp does on the board;
// web/panel.js carries the bridge's lines, draws, and plays the sounds.
#include <Arduino.h>
#include <ArduinoJson.h>
#include <lvgl.h>

#include "battery.h"
#include "link.h"
#include "page.h"
#include "settings.h"
#include "sound.h"
#include "ui.h"

#define EXPORT(name) __attribute__((export_name(#name))) extern "C"
static const char *VERSION = "0.7.0";
bool g_app;
int g_voice;
float g_loud;
static const int W = 1024, H = 600;
static const uint32_t OFFLINE_MS = 3000, DIM_MS = 120000;

uint32_t g_ms = 1;
Settings g_set;
Battery g_battery;
static float s_x, s_y;
static bool s_down, s_changed, s_forIdle;
static uint32_t s_lastState, s_lastIdle, s_pressId;
static std::string s_idle;

template <class... A> static void tell(const char *format, A... a) {
  char t[256];
  int n = snprintf(t, sizeof t, format, a...);
  js_send(t, min(n, (int)sizeof t - 1));
}

// ---------- what other files of the panel do on the board ----------
void soundPlay(const char *name) { js_sound(name, strlen(name)); }
bool soundBusy() { return false; }
bool batteryTick() { return false; }
bool linkOnWifi() { return false; }
void settingsSave() {
  char t[128];
  js_save(t, snprintf(t, sizeof t, "{\"effects\":%d,\"callouts\":%d,\"server\":%d,\"volume\":%d,\"bright\":%d,\"voice\":%d}", g_set.effects,
                      g_set.callouts, g_set.server, g_set.volume, g_set.bright, g_set.voice));
}

static void onPress(const char *action, uint32_t holdMs) {
  if (!strncmp(action, "@tab", 4)) { tell("{\"t\":\"tab\",\"n\":%d}", atoi(action + 4)); return; }
  if (!strcmp(action, "@bounce")) { tell("{\"t\":\"bounce\"}"); return; }
  if (!strncmp(action, "@stray", 6)) { tell("{\"t\":\"stray\",\"a\":\"%s\"}", action + 6); return; }
  if (action[0] == '@' && strcmp(action, "@role") && strcmp(action, "@money") && strncmp(action, "@spot", 5)) { uiSetting(action); return; }
  soundPlay("tap");
  tell("{\"t\":\"press\",\"id\":%u,\"a\":\"%s\",\"h\":%u}", (unsigned)++s_pressId, action, (unsigned)holdMs);
}

// ---------- called by panel.js ----------
EXPORT(room) void *room(int n) { return malloc(n); }
EXPORT(done) void done(void *p) { free(p); }

EXPORT(start) void start(uint32_t seed) {
  srand(seed);
  lv_init();
  lv_tick_set_cb([]() -> uint32_t { return g_ms; });
  drawBegin();
  lv_display_t *d = lv_display_create(W, H);
  static uint16_t unused[W * H];  // LVGL wants somewhere to draw, but the browser does that
  lv_display_set_color_format(d, LV_COLOR_FORMAT_RGB565);
  lv_display_set_buffers(d, unused, nullptr, sizeof unused, LV_DISPLAY_RENDER_MODE_FULL);
  lv_display_set_flush_cb(d, [](lv_display_t *disp, const lv_area_t *, uint8_t *) { lv_display_flush_ready(disp); });
  lv_display_add_event_cb(d, [](lv_event_t *) { js_begin(); }, LV_EVENT_RENDER_START, nullptr);
  lv_indev_t *in = lv_indev_create();
  lv_indev_set_type(in, LV_INDEV_TYPE_POINTER);
  lv_indev_set_read_cb(in, [](lv_indev_t *, lv_indev_data_t *p) {
    p->point.x = (int)s_x;
    p->point.y = (int)s_y;
    p->state = s_down ? LV_INDEV_STATE_PRESSED : LV_INDEV_STATE_RELEASED;
  });
  lv_timer_set_period(lv_indev_get_read_timer(in), 16);
  uiBegin(onPress, VERSION);
  uiOffline("Connecting to the PC");
}

EXPORT(touch) void touch(float x, float y, int down, uint32_t ms) {
  g_ms = max(g_ms, ms);
  s_x = constrain(x, 0.0f, W - 1.0f);
  s_y = constrain(y, 0.0f, H - 1.0f);
  s_down = down;
  for (lv_indev_t *in = lv_indev_get_next(nullptr); in; in = lv_indev_get_next(in)) lv_indev_read(in);  // at once: a short tap is over before the next picture
}

EXPORT(settings) void settings(int effects, int callouts, int server, int volume, int bright) {
  g_set.effects = effects;
  g_set.callouts = callouts;
  g_set.server = server;
  g_set.volume = constrain(volume, 0, 100);
  g_set.bright = constrain(bright, 5, 100);
}
EXPORT(app) void app(int voice) { g_app = true; g_set.voice = voice; }  // before start()
EXPORT(hears) void hears(int state, float loud) { g_voice = state; g_loud = loud; }
EXPORT(woke) void woke(int on) { uiListening(on); }
EXPORT(missed) void missed() { uiResult(false, "Did not catch that"); }
bool g_canFill = true;
EXPORT(canFill) void canFill(int can) { g_canFill = can; }  // an iPhone has no full screen, and a home screen app already is
EXPORT(volume) int volume() { return g_set.volume; }
EXPORT(allowed) int allowed(int spoken) { return spoken ? g_set.callouts : g_set.effects; }

EXPORT(hello) void hello() {
  tell("{\"t\":\"hello\",\"dev\":\"sc-panel\",\"fw\":\"%s\",\"web\":1,\"say\":%d,\"touch\":1,\"err\":\"\",\"kid\":\"\",\"ip\":\"\"}", VERSION, g_app);
}

EXPORT(line) void line(const char *json, uint32_t ms) {
  static JsonDocument doc;
  g_ms = max(g_ms, ms);
  if (deserializeJson(doc, json)) return;
  JsonObjectConst m = doc.as<JsonObjectConst>();
  const char *t = m["t"] | "";
  auto is = [&](const char *name) { return !strcmp(t, name); };
  if (is("s")) { s_lastState = g_ms; uiState(m); }
  else if (is("idle")) { s_lastIdle = g_ms; s_idle = m["m"] | ""; }
  else if (is("a0")) uiActionsBegin();
  else if (is("a")) uiActionsAdd(m["c"] | "Other", m["i"] | "", m["l"]);
  else if (is("a1")) uiActionsEnd();
  else if (is("q")) uiButtons(m["p"] | "f", m["l"], m["m"] | 4);
  else if (is("r")) {
    if (!(m["ok"] | false)) soundPlay("error");
    uiResult(m["ok"] | false, m["m"] | "");
  }
  else if (is("mny")) uiMoney(m);
  else if (!strncmp(t, "sp", 2)) uiSpots(m);
  else if (is("hi")) hello();
  else if (is("snd")) soundPlay(m["n"] | "");
  else if (is("page")) uiPick(m["n"] | 0);
  else if (is("v1")) uiPhrases(m["l"] | "");
}

// A ship picture: panel.js puts the unpacked layers in shipRoom(), then calls ship().
EXPORT(shipRoom) uint8_t *shipRoom() { return uiShipBuffer(); }
EXPORT(shipBytes) int shipBytes() { return SHIP_BYTES; }
EXPORT(ship) void ship(int ok, int idle, const char *boxes) {
  g_pictures++;
  if (idle) { if (ok) uiIdleShip(); return; }
  static JsonDocument doc;
  if (deserializeJson(doc, boxes)) doc.clear();
  uiShip(ok, doc.as<JsonArrayConst>());
  lv_obj_invalidate(lv_screen_active());
}

EXPORT(frame) int frame(uint32_t ms) {  // returns 0 with a game to show, 1 when the bridge has nothing to show, 2 without a bridge
  static int away = 2, level = -1;
  g_ms = max(g_ms, ms);
  int was = away;
  away = s_lastState && g_ms - s_lastState <= OFFLINE_MS ? 0 : s_lastIdle && g_ms - s_lastIdle <= OFFLINE_MS ? 1 : 2;
  if (!away != !was) soundPlay(away ? "link_down" : "link_up");  // nothing else makes a sound on the idle page
  if (away == 1) uiOffline(s_idle.c_str());
  else if (away == 2 && was != 2) uiOffline("Lost the bridge. Start it on the PC.");
  if (lv_display_get_inactive_time(nullptr) > DIM_MS) uiSettings(false);
  int want = away && lv_display_get_inactive_time(nullptr) > 30000 && g_ms - s_lastState > DIM_MS ? min((int)g_set.bright, 35) : g_set.bright;
  if (want != level) js_look(level = want);
  lv_timer_handler();
  return away;
}
