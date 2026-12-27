#include "ui.h"

#include <Arduino.h>
#include <esp_heap_caps.h>
#include <lvgl.h>

#include <vector>

#include "battery.h"
#include "link.h"
#include "settings.h"
#include "sound.h"
#include "widgets.h"

static const int TOP_H = 48, PAGE_H = 600 - TOP_H, PAGES = 6;
enum { FLIGHT, SHIP, PILOT, ALL, COMBAT, JOB };  // COMBAT is also the Turret tab; the bridge names them (tabs.py)
static const int FLIGHT_N = 16, SHIP_N = 10, PILOT_N = 6, TOOL_N = 12, COMBAT_N = 16, JOB_N = 12;

static lv_obj_t *s_page[PAGES], *s_nav[PAGES], *s_dot, *s_toast, *s_logo, *s_logoName;
static lv_obj_t *s_online, *s_offline;  // two screens: LVGL would also draw whatever lies under a page that covers it
static Text s_navText[PAGES], s_navIcon[PAGES], s_role;
static int s_order[PAGES], s_tabN, s_current = -1, s_before = -1;
static bool s_picked;  // you chose a tab yourself: shooting or a hit must not take it away
static uint32_t s_toastAt, s_toastFor;
static BatteryPill s_pill[2];  // on the gear button, and on the one of the starfield
static lv_obj_t *s_alert;  // a warning over the ship's name and place, or a line over the place, on every page
static Text s_alertTop, s_alertSub;
static int s_alertLevel = -1, s_tabsX = 668;
static uint32_t s_movedAt;  // when the page last changed by itself
static lv_obj_t *s_pin;  // behind the place, with a marker: opens your saved spots
static Text s_pinIcon, s_link, s_ship, s_maker, s_place, s_path, s_server, s_serverSub, s_toastText, s_offlineText;
static Button s_flightBtn[FLIGHT_N], s_shipBtn[SHIP_N], s_toolBtn[TOOL_N], s_pilotBtn[PILOT_N], s_combatBtn[COMBAT_N], s_jobBtn[JOB_N],
    s_limitDown[3], s_limitUp[3], s_mode[3], s_job[3], s_salvage[2], s_resetG;

// flight
static Dial s_dial;
static Tape s_tape;
static Tank s_h2, s_qt;
static Graph s_altGraph, s_gGraph;
static Glide s_alt, s_g;
static lv_obj_t *s_shape, *s_shapeBar[2];  // shields and hull on Flight, where the altitude graph has nothing to show in space
static Text s_shapeText[2];
static bool s_away;  // in space: no ground below to measure from
static Text s_altTitle, s_altText, s_vsText, s_vsIcon, s_gText, s_gPeak, s_qtState, s_qtDest, s_qtEta;
static Warp s_warp, s_space;
static Slider s_engage;
static Lamp s_lamp[4][10];
// ship
static lv_obj_t *s_ring, *s_part[3], *s_badge[3], *s_stern;
static uint32_t s_sternAt;  // the engines were tapped once: waiting for the second tap
static Glide s_face[6];
static int s_faces;
static bool s_whole, s_uneven;  // all sides full: drawn as one ring without gaps; one side weaker than another
static lv_obj_t *s_modeFrame;
static bool s_tools;  // mining or salvage buttons are standing in for the right-hand switches
static bool s_gunsOn, s_hit, s_enginesOn, s_lightsOn, s_aboard;
static float s_thrust;
static Text s_hull, s_guns, s_decoy, s_noise, s_cornerName[3];
// combat, and the mining / salvage / scan tab
static lv_obj_t *s_ring2, *s_hullBar, *s_boostBar, *s_pip[5][10], *s_gunList, *s_banner;
static bool s_bannerFlash, s_bannerRed;
static Text s_shield2, s_hull2, s_decoy2, s_noise2, s_gun[5], s_gunNote[5], s_gunCount[5], s_bannerTop, s_bannerSub, s_speed2, s_unit2, s_g2, s_alt2, s_tile[6];
// pilot
static Ecg s_ecg;
static Button s_openMobi;
static Text s_down, s_bpm, s_heart, s_name, s_helmet, s_conTitle, s_conStep, s_conGiver, s_conClock, s_made, s_rate, s_moneyLine, s_event[5], s_env[6], s_envName[6];
static lv_obj_t *s_conBar, *s_conSeg[10];
static Ring s_vital[4], s_state[2];
static Text s_loaded;
static lv_obj_t *s_quantum, *s_vehicle;
static Graph s_money;
static float s_madeNow = -1;
static int s_conEnds = -1;
static uint32_t s_conEndsAt;

static const char *LAMP_NAMES[] = {"PWR", "WPN", "THR", "SHLD", "COOL", "QDRV", "RADR", "PROX", "HIT", "MISL"};

static void toast(const char *text, uint32_t color, uint32_t edge, uint32_t ms);

static void sternDisarm() {
  if (!s_sternAt) return;
  s_sternAt = 0;
  hide(s_stern, true);
}

// ---------- pages ----------
void uiPage(int page) {
  if (page < 0 || page >= PAGES || page == s_current) return;
  buttonsDisarm();
  sternDisarm();
  if (s_current >= 0) s_before = s_current;
  s_current = page;
  uiMoneyOpen(false);
  for (int i = 0; i < PAGES; i++) {
    hide(s_page[i], i != page);
    lv_obj_set_style_bg_color(s_nav[i], C(i == page ? 0x14323B : CELL), 0);
    lv_obj_set_style_border_color(s_nav[i], C(i == page ? g_accent : LINE), 0);
    lv_obj_set_style_text_color(s_nav[i], C(i == page ? WHITE : MUTED), 0);
  }
}

static void autoPage(int page) {
  if (page == s_current) return;
  uiSpotsLeave();
  uiPage(page);
  s_movedAt = millis();
}

void uiPick(int page) {
  s_picked = true;
  uiSpotsOpen(false);
  uiPage(page);
  char t[8];
  snprintf(t, sizeof t, "@tab%d", s_current);  // the PC remembers which page you like in this ship
  press(t);
}

static bool hasTab(int page) {
  for (int i = 0; i < s_tabN; i++) if (s_order[i] == page) return true;
  return false;
}

// The place, and the server's speed if you switched that on, share what the tabs leave.
static void layTop() {
  static int was = -1;
  int now = s_tabsX * 4 + g_set.server * 2 + uiSpotsKnown(), pin = uiSpotsKnown() ? 26 : 0;  // tap the place for your saved spots
  if (now == was) return;
  was = now;
  int w = s_tabsX - 8 - 306 - (g_set.server ? 132 : 0);
  for (Text *t : {&s_place, &s_path}) {
    lv_obj_set_x(t->o, 306 + pin);
    lv_obj_set_width(t->o, w - pin);
  }
  hide(s_pin, !pin);
  lv_obj_set_width(s_pin, w);
  for (Text *t : {&s_server, &s_serverSub}) {
    lv_obj_set_x(t->o, s_tabsX - 8 - 126);
    hide(t->o, !g_set.server);
  }
  s_alertLevel = -1;  // its width follows too
}

void uiSpotsShown() { layTop(); }

// [[page, name, icon], ...]: four or five tabs, against the right edge. The place makes room for the fifth.
static bool setTabs(JsonArrayConst list) {
  static std::string shown;
  std::string now;
  for (JsonArrayConst t : list) now += std::to_string(t[0] | 0) + (t[1] | "") + ",";
  if (now == shown || !list.size()) return false;
  shown = now;
  s_tabN = 0;
  for (lv_obj_t *b : s_nav) hide(b, true);
  int n = min<int>(list.size(), 5), x = 1024 - n * 89;
  for (JsonArrayConst t : list) {
    int page = t[0] | 0;
    if (page < 0 || page >= PAGES || s_tabN >= n) continue;
    s_order[s_tabN] = page;
    lv_obj_set_x(s_nav[page], x + s_tabN++ * 89);
    s_navText[page].set(t[1] | "");
    s_navIcon[page].set(t[2] | "");
    hide(s_nav[page], false);
  }
  s_tabsX = x;
  return true;
}

static void onSwipe(lv_event_t *) {
  lv_dir_t dir = lv_indev_get_gesture_dir(lv_indev_active());
  if (dir != LV_DIR_LEFT && dir != LV_DIR_RIGHT) return;
  lv_indev_wait_release(lv_indev_active());  // the swipe must not also press a button
  for (int i = 0; i < s_tabN; i++) {
    if (s_order[i] != s_current) continue;
    soundPlay("tab");
    uiPick(s_order[constrain(i + (dir == LV_DIR_LEFT ? 1 : -1), 0, s_tabN - 1)]);
    return;
  }
}

static void openSettings(lv_event_t *) { soundPlay("tap"); uiSettings(true); }

static void gear(lv_obj_t *p, int x, int y, BatteryPill &pill) {
  lv_obj_t *b = box(p, x, y, 48, 40, CELL, 4);
  border(b, LINE);
  lv_obj_set_style_bg_color(b, C(0x1F4C5A), LV_STATE_PRESSED);
  lv_obj_set_ext_click_area(b, 4);
  lv_obj_t *i = label(b, 0, 0, 0, &ic20, MUTED, IC_COG);
  lv_obj_align(i, LV_ALIGN_CENTER, 0, 0);
  lv_obj_set_user_data(b, i);
  pill.make(b, 2, 20);
  lv_obj_add_event_cb(b, openSettings, LV_EVENT_CLICKED, nullptr);
}

void uiBattery() {
  for (BatteryPill &p : s_pill) {
    p.set();
    lv_obj_align((lv_obj_t *)lv_obj_get_user_data(lv_obj_get_parent(p.o)), LV_ALIGN_CENTER, 0, g_battery.present ? -10 : 0);
  }
  uiSettingsBattery();
}

static void buildTop(lv_obj_t *scr) {
  lv_obj_t *t = box(scr, 0, 0, 1024, TOP_H, PANEL);
  box(scr, 0, TOP_H - 1, 1024, 1, LINE);
  lv_obj_t *who = box(t, 4, 4, 92, 40, CELL, 4);  // tap: who the tabs are for (automatic, pilot, gunner, ...)
  border(who, LINE);
  lv_obj_set_style_bg_color(who, C(0x1F4C5A), LV_STATE_PRESSED);
  lv_obj_add_event_cb(who, [](lv_event_t *) { press("@role"); }, LV_EVENT_CLICKED, nullptr);
  s_dot = box(who, 8, 7, 10, 10, RED, 5);
  lv_obj_remove_flag(s_dot, LV_OBJ_FLAG_CLICKABLE);
  s_link.o = label(who, 24, 4, 66, &ox14, MUTED, "starting");
  s_role.o = label(who, 8, 21, 82, &ox14, TEXT, "");
  gear(t, 100, 4, s_pill[0]);
  s_ship.o = label(t, 156, 5, 146, &ox20, 0, "No ship");
  s_maker.o = label(t, 156, 28, 146, &ox14, MUTED);
  s_pin = box(t, 304, 4, 232, 40, PANEL, 4);
  lv_obj_set_style_bg_color(s_pin, C(0x1F4C5A), LV_STATE_PRESSED);
  s_pinIcon.o = label(s_pin, 1, 9, 22, &ic20, MUTED, IC_PIN);
  lv_obj_add_event_cb(s_pin, [](lv_event_t *) { soundPlay("tap"); uiSpotsOpen(true); }, LV_EVENT_CLICKED, nullptr);
  hide(s_pin, true);
  s_place.o = label(t, 306, 5, 232, &ox20, TEXT);
  s_path.o = label(t, 306, 28, 232, &ox14, MUTED);
  s_server.o = label(t, 534, 7, 126, &ox14, MUTED, "", LV_TEXT_ALIGN_RIGHT);
  s_serverSub.o = label(t, 534, 27, 126, &ox14, MUTED, "", LV_TEXT_ALIGN_RIGHT);
  s_alert = box(t, 156, 3, 200, 41, 0x7A1414, 4);
  border(s_alert, RED, 2);
  s_alertTop.o = label(s_alert, 0, 4, 200, &ox30, WHITE, "", LV_TEXT_ALIGN_CENTER);
  s_alertSub.o = label(s_alert, 0, 22, 200, &ox14, TEXT, "", LV_TEXT_ALIGN_CENTER);
  hide(s_alert, true);
  static const char *NAMES[] = {"FLIGHT", "SHIP", "PILOT", "ALL", "COMBAT", ""}, *ICONS[] = {IC_SPEED, IC_ENGINE, IC_PERSON, IC_TUNE, IC_AIM, ""};
  for (int i = 0; i < PAGES; i++) {
    lv_obj_t *b = s_nav[i] = box(t, 668 + i * 89, 4, 85, 40, CELL, 4);
    border(b, LINE);
    lv_obj_set_ext_click_area(b, 4);
    lv_obj_t *ic = lv_label_create(b), *l = lv_label_create(b);  // both take their colour from the button
    lv_obj_set_style_text_font(ic, &ic20, 0);
    s_navIcon[i].o = ic;
    s_navIcon[i].set(ICONS[i]);
    lv_obj_align(ic, LV_ALIGN_LEFT_MID, 3, 0);
    lv_obj_set_style_text_font(l, &ox14, 0);
    s_navText[i].o = l;
    s_navText[i].set(NAMES[i]);
    lv_obj_align(l, LV_ALIGN_LEFT_MID, 25, 0);
    lv_obj_add_event_cb(b, [](lv_event_t *e) {
      soundPlay("tab");
      uiPick((int)(intptr_t)lv_event_get_user_data(e));
    }, LV_EVENT_CLICKED, (void *)(intptr_t)i);
    if (i < 4) s_order[s_tabN++] = i;
    else hide(b, true);
  }
}

// SCM/NAV and guns/missiles/scan: at the same spot on every tab that has them, so you can keep tapping while the
// tab changes. The game has no direct missile action, so the second one steps.
static void modeButtons(lv_obj_t *p, int n) {
  s_mode[n].make(p, 400, 342, 108, 50, LOOK_TEXT);
  s_mode[n].assign("v_master_mode_cycle", "SCM", 0, "");
  s_job[n].make(p, 516, 342, 108, 50, LOOK_TEXT);
  s_job[n].assign("v_operator_mode_cycle_forward", "GUNS", 0, "");
  for (Button *b : {&s_mode[n], &s_job[n]}) lv_obj_set_style_text_font(b->text, &ox20, 0);
}

static void limitButtons(lv_obj_t *p, int n, int left = 312, int right = 632, int y = 342, int w = 80, int h = 50) {
  s_limitDown[n].make(p, left, y, w, h, LOOK_TEXT);
  s_limitDown[n].assign("v_ifcs_speed_limiter_down", "LIMIT -", FLAG_HOLD, "");
  s_limitUp[n].make(p, right, y, w, h, LOOK_TEXT);
  s_limitUp[n].assign("v_ifcs_speed_limiter_up", "LIMIT +", FLAG_HOLD, "");
}

// A touch within 0.4 s after the page changed by itself was meant for what was there before. It only counts if the
// same button was in the same place, as most are on Flight and Combat.
bool strayTouch(const Button *b) {
  if (millis() - s_movedAt > 400 || s_before < 0) return false;
  struct Set { int page; Button *b; int n; };
  static const Set SETS[] = {{FLIGHT, s_flightBtn, FLIGHT_N}, {COMBAT, s_combatBtn, COMBAT_N}, {JOB, s_jobBtn, JOB_N}, {SHIP, s_toolBtn, TOOL_N}, {SHIP, s_shipBtn, SHIP_N},
                             {FLIGHT, &s_mode[0], 1}, {COMBAT, &s_mode[1], 1}, {JOB, &s_mode[2], 1}, {FLIGHT, &s_job[0], 1}, {COMBAT, &s_job[1], 1}, {JOB, &s_job[2], 1},
                             {FLIGHT, &s_limitDown[0], 1}, {JOB, &s_limitDown[1], 1}, {FLIGHT, &s_limitUp[0], 1}, {JOB, &s_limitUp[1], 1},
                             {SHIP, &s_limitDown[2], 1}, {SHIP, &s_limitUp[2], 1}, {SHIP, s_salvage, 2}, {PILOT, s_pilotBtn, PILOT_N}};
  lv_area_t now, old;
  bool here = false;
  lv_obj_get_coords(b->o, &now);
  for (const Set &s : SETS)
    for (int i = 0; i < s.n; i++) {
      here |= &s.b[i] == b && s.page == s_current;
      if (s.page != s_before || s.b[i].name != b->name) continue;
      lv_obj_get_coords(s.b[i].o, &old);
      if (abs(old.x1 - now.x1) < 20 && abs(old.y1 - now.y1) < 20) return false;
    }
  return here;
}

static Text corner(lv_obj_t *p, int x, int y, const char *name, lv_text_align_t align, Text *title = nullptr) {
  lv_obj_t *n = label(p, x, y, 110, &ox14, MUTED, name, align);
  if (title) title->o = n;
  Text t;
  t.o = label(p, x, y + 17, 110, &ox30, WHITE, "-", align);
  return t;
}

// ---------- FLIGHT ----------
static void buildFlight(lv_obj_t *p) {
  lv_obj_t *a = card(p, 8, 8, 292, 190);
  s_altTitle.o = label(a, 12, 9, 150, &ox14, MUTED, "ALTITUDE");
  s_altText.o = label(a, 12, 28, 170, &ox30, WHITE, "-");
  s_vsIcon.o = label(a, 176, 33, 24, &ic20, MUTED, IC_UP);
  s_vsText.o = label(a, 198, 33, 82, &ox20, TEXT, "-", LV_TEXT_ALIGN_RIGHT);
  s_altGraph.minSpan = 20;
  s_altGraph.make(a, 8, 74, 274, 106);
  s_shape = box(a, 8, 74, 274, 106, PANEL);
  for (int i = 0; i < 2; i++) {
    label(s_shape, 4, 8 + i * 48, 120, &ox14, MUTED, i ? "HULL" : "SHIELDS");
    s_shapeText[i].o = label(s_shape, 150, 2 + i * 48, 122, &ox20, WHITE, "-", LV_TEXT_ALIGN_RIGHT);
    s_shapeBar[i] = box(box(s_shape, 4, 30 + i * 48, 268, 8, TRACK, 3), 0, 0, 1, 8, GREEN, 3);
  }
  hide(s_shape, true);

  lv_obj_t *g = card(p, 8, 206, 292, 188, "G FORCE");
  s_gText.o = label(g, 12, 28, 90, &ox30, WHITE, "-");
  s_gPeak.o = label(g, 104, 38, 90, &ox14, AMBER, "", LV_TEXT_ALIGN_RIGHT);
  s_resetG.make(g, 204, 10, 78, 42, LOOK_TEXT);
  s_resetG.assign("v_ifcs_reset_gmeter_max", "Reset", 0, "");
  s_gGraph.minSpan = 2;
  s_gGraph.fromZero = true;
  s_gGraph.color = 0xB68CFF;
  s_gGraph.make(g, 8, 74, 274, 104);

  s_tape.make(p, 308, 6, 408, 48);
  s_dial.make(p, 357, 58, 310);
  s_h2.make(p, 316, 92, 36, 196, "H2");
  s_qt.make(p, 672, 92, 36, 196, "QT");
  limitButtons(p, 0);
  modeButtons(p, 0);

  lv_obj_t *d = s_vehicle = card(p, 724, 8, 292, 312, "VEHICLE");  // on the ground, in place of the quantum drive
  s_state[0].make(d, 78, 52, 116, IC_ENGINE, "HULL");
  s_state[1].make(d, 214, 52, 116, IC_SHIELD, "SHIELDS");
  s_loaded = corner(d, 12, 226, "GUNS READY", LV_TEXT_ALIGN_LEFT);
  hide(d, true);
  lv_obj_t *q = s_quantum = card(p, 724, 8, 292, 312, "QUANTUM");
  s_qtState.o = label(q, 150, 9, 130, &ox14, MUTED, "", LV_TEXT_ALIGN_RIGHT);
  s_qtDest.o = label(q, 12, 28, 268, &ox20, 0, "", LV_TEXT_ALIGN_CENTER);
  s_warp.make(q, 50, 54, 190, 190, 70, 78, true);
  s_qtEta.o = label(q, 85, 138, 120, &ox20, WHITE, "", LV_TEXT_ALIGN_CENTER);
  s_engage.make(q, 10, 254, 270, 48, IC_ROCKET, "v_toggle_qdrive_engagement");
  for (int i = 0; i < 10; i++) s_lamp[0][i].make(p, 724 + (i % 5) * 59, 328 + (i / 5) * 35, 55, 31, LAMP_NAMES[i]);

  lv_obj_t *row = box(p, 0, 402, 1024, 150, PANEL);
  box(p, 0, 402, 1024, 1, LINE);
  for (int i = 0; i < FLIGHT_N; i++) s_flightBtn[i].make(row, 8 + (i % 8) * 127, 7 + (i / 8) * 71, 120, 66, LOOK_ICON);
}

// ---------- SHIP ----------
enum { P_HULL, P_FLAMES, P_LIGHTS };
static uint8_t *s_layers;
static lv_image_dsc_t s_layer[3];
static lv_area_t s_flame[12];
static int s_flames;
static Glide s_fade;
static const int RING = 540;
static const uint32_t HULL = 0x96D7EB, FLAME = 0xFF8A3D;

static void onShields(lv_event_t *e) {
  lv_layer_t *l = lv_event_get_layer(e);
  lv_area_t a;
  lv_obj_get_coords((lv_obj_t *)lv_event_get_current_target(e), &a);
  int cx = (a.x1 + a.x2) / 2, cy = (a.y1 + a.y2) / 2;
  int r = lv_area_get_width(&a) / 2 - 4, n = max(1, s_faces);
  if (s_whole || !s_faces) { arc(l, cx, cy, r, 14, 0, 360, !s_faces ? TRACK : s_hit ? RED : levelColor(1), LV_OPA_COVER); return; }
  float size = 360.0f / n, gap = n > 1 ? 5 : 0;
  // The bridge sends them front first, then clockwise.
  for (int i = 0; i < n; i++) {
    float f = i < s_faces ? s_face[i].now : 0, mid = 270 + i * size, half = (size - gap) / 2;
    arc(l, cx, cy, r, 14, mid - half, mid + half - 0.1f, s_hit ? 0x4A1010 : TRACK, LV_OPA_COVER);
    // A hit turns the ring red, but once one side is weaker each keeps its own colour: that is what you turn away.
    uint32_t c = s_hit && !s_uneven ? RED : f < 0.15f ? RED : f < 0.92f ? AMBER : g_accent;  // not quite full must not look full
    arc(l, cx, cy, r, 14, mid - half * f, mid + half * f - 0.1f, c, LV_OPA_COVER);
  }
}

uint8_t *uiShipBuffer() {
  if (!s_layers) s_layers = (uint8_t *)heap_caps_calloc(1, SHIP_BYTES, MALLOC_CAP_SPIRAM);
  return s_layers;
}

void uiShip(bool ok, JsonArrayConst flames) {
  s_flames = 0;
  for (JsonArrayConst f : flames) {
    int x = f[0] | 0, y = f[1] | 0, w = f[2] | 0, h = f[3] | 0;
    if (s_flames < 12) s_flame[s_flames++] = {x, y, x + w - 1, y + h - 1};
  }
  for (lv_obj_t *p : s_part) hide(p, !ok);
  s_fade.now = 0;  // the new ship fades in
  s_fade.target = 1;
}

static lv_obj_t *layer(lv_obj_t *p, int n, uint32_t color) {
  lv_image_dsc_t &d = s_layer[n];
  d.header.magic = LV_IMAGE_HEADER_MAGIC;
  d.header.cf = LV_COLOR_FORMAT_A8;
  d.header.w = d.header.h = d.header.stride = SHIP_SIZE;
  d.data_size = SHIP_SIZE * SHIP_SIZE;
  d.data = uiShipBuffer() + n * SHIP_SIZE * SHIP_SIZE;
  lv_obj_t *i = lv_image_create(p);
  lv_image_set_src(i, &d);
  lv_obj_set_pos(i, (RING - SHIP_SIZE) / 2, (RING - SHIP_SIZE) / 2);
  lv_obj_set_style_image_recolor(i, C(color), 0);
  lv_obj_set_style_image_recolor_opa(i, LV_OPA_COVER, 0);
  lv_obj_set_style_image_opa(i, LV_OPA_TRANSP, 0);
  lv_obj_remove_flag(i, LV_OBJ_FLAG_CLICKABLE);
  return i;
}

static void tint(lv_obj_t *o, uint32_t color, lv_opa_t opa) {
  if (lv_obj_get_style_image_opa(o, LV_PART_MAIN) != opa) lv_obj_set_style_image_opa(o, opa, 0);
  if (!lv_color_eq(lv_obj_get_style_image_recolor(o, LV_PART_MAIN), C(color))) lv_obj_set_style_image_recolor(o, C(color), 0);
}

// The parts of the drawing are on no other page, so any touch on them right after the page came up by itself is a stray one.
static bool s_partStray;
static bool touched(lv_event_t *e) {
  if (lv_event_get_code(e) == LV_EVENT_PRESSED) { s_partStray = s_before >= 0 && millis() - s_movedAt <= 400; return false; }
  if (s_partStray) {  // only told to the PC, as for a button
    const char *action = (const char *)lv_event_get_user_data(e);
    press(("@stray" + std::string(action ? action : "drawing")).c_str());
  }
  return !s_partStray;
}

static void onPart(lv_event_t *e) { if (touched(e)) press((const char *)lv_event_get_user_data(e)); }

static void onTouch(lv_obj_t *o, lv_event_cb_t handler, const char *action) {
  for (lv_event_code_t c : {LV_EVENT_PRESSED, LV_EVENT_CLICKED}) lv_obj_add_event_cb(o, handler, c, (void *)action);
}

static void zone(lv_obj_t *p, int x, int y, int w, int h, const char *action) {
  lv_obj_t *z = box(p, x, y, w, h, WHITE, 14);
  lv_obj_set_style_bg_opa(z, LV_OPA_TRANSP, 0);
  lv_obj_set_style_bg_opa(z, LV_OPA_20, LV_STATE_PRESSED);
  onTouch(z, onPart, action);
}

// Touching the engines switches them off, so it takes two taps within 3 seconds.
static void onStern(lv_event_t *e) {
  if (!touched(e)) return;
  if (!s_enginesOn && !s_sternAt) { press(switchOn("v_power_toggle_thrusters")); return; }
  if (s_sternAt) {
    sternDisarm();
    onPart(e);
    return;
  }
  s_sternAt = max<uint32_t>(millis(), 1);
  hide(s_stern, false);
}

// The guns on the ship: on with one tap, off with two, like their switch.
static void onGuns(lv_event_t *e) {
  static uint32_t first;
  if (!touched(e)) return;
  if (!s_gunsOn) press(switchOn("v_power_toggle_weapons"));
  else if (first && millis() - first < 3000) { first = 0; press("v_power_toggle_weapons"); }
  else {
    first = max<uint32_t>(millis(), 1);
    soundPlay("arm");
    toast("Tap again to switch the weapons off", AMBER, AMBER, 3000);
  }
}

static lv_obj_t *badge(lv_obj_t *p, int y, const char *icon, const char *action) {
  lv_obj_t *b = box(p, RING / 2 - 21, y, 42, 42, 0x061014, 21);
  lv_obj_set_style_bg_opa(b, LV_OPA_80, 0);
  lv_obj_set_style_bg_opa(b, LV_OPA_40, LV_STATE_PRESSED);
  border(b, DIM, 2);
  lv_obj_set_ext_click_area(b, 14);
  lv_obj_t *l = lv_label_create(b);  // takes its colour from the badge
  lv_obj_set_style_text_font(l, &ic20, 0);
  lv_label_set_text(l, icon);
  lv_obj_center(l);
  onTouch(b, action ? onPart : onGuns, action);
  return b;
}

static void light(lv_obj_t *b, uint32_t color) {
  if (lv_color_eq(lv_obj_get_style_text_color(b, LV_PART_MAIN), C(color))) return;
  lv_obj_set_style_text_color(b, C(color), 0);
  lv_obj_set_style_border_color(b, C(color), 0);
}

static void buildShip(lv_obj_t *p) {
  s_ring = box(p, 242, 6, RING, RING, 0);
  lv_obj_set_style_bg_opa(s_ring, LV_OPA_TRANSP, 0);
  lv_obj_add_event_cb(s_ring, onShields, LV_EVENT_DRAW_MAIN, nullptr);
  s_part[P_FLAMES] = layer(s_ring, P_FLAMES, FLAME);
  s_part[P_HULL] = layer(s_ring, P_HULL, HULL);
  s_part[P_LIGHTS] = layer(s_ring, P_LIGHTS, 0xFFECAA);
  // Touch the ship: the nose for its lights, the stern for the engines, and a badge for the rest.
  zone(s_ring, 170, 44, 200, 110, "v_lights");
  lv_obj_t *stern = box(s_ring, 120, 390, 300, 106, WHITE, 14);
  lv_obj_set_style_bg_opa(stern, LV_OPA_TRANSP, 0);
  lv_obj_set_style_bg_opa(stern, LV_OPA_20, LV_STATE_PRESSED);
  onTouch(stern, onStern, "v_power_toggle_thrusters");
  s_stern = box(stern, 0, 0, 300, 106, 0x7A1414, 14);
  lv_obj_set_style_bg_opa(s_stern, LV_OPA_80, 0);
  lv_obj_remove_flag(s_stern, LV_OBJ_FLAG_CLICKABLE);
  label(s_stern, 0, 30, 300, &ox20, WHITE, "TAP AGAIN", LV_TEXT_ALIGN_CENTER);
  label(s_stern, 0, 58, 300, &ox16, WHITE, "to cut the engines", LV_TEXT_ALIGN_CENTER);
  hide(s_stern, true);
  s_badge[0] = badge(s_ring, 176, IC_GUN, nullptr);
  s_badge[1] = badge(s_ring, 249, IC_DOOR, "v_toggle_all_doors");
  s_badge[2] = badge(s_ring, 322, IC_GEAR, "v_toggle_landing_system");

  s_decoy = corner(p, 232, 8, "DECOYS", LV_TEXT_ALIGN_LEFT, &s_cornerName[0]);
  s_noise = corner(p, 682, 8, "NOISE", LV_TEXT_ALIGN_RIGHT, &s_cornerName[1]);
  s_hull = corner(p, 232, 490, "HULL", LV_TEXT_ALIGN_LEFT);
  s_guns = corner(p, 682, 490, "GUNS READY", LV_TEXT_ALIGN_RIGHT, &s_cornerName[2]);
  limitButtons(p, 2, 232, 720, 440, 72, 42);
  for (Button *b : {&s_limitDown[2], &s_limitUp[2]}) lv_obj_set_ext_click_area(b->o, 8);
  // Only in salvage mode, under the numbers in the upper corners.
  s_salvage[0].make(p, 232, 60, 72, 44, LOOK_TEXT);
  s_salvage[0].assign("v_salvage_focus_all_heads", "ALL\nHEADS", 0, "");
  s_salvage[1].make(p, 720, 60, 72, 44, LOOK_TEXT);
  s_salvage[1].assign("v_salvage_cycle_modifiers_focused", "MODI-\nFIER", 0, "");
  for (Button &b : s_salvage) { lv_obj_set_style_text_font(b.text, &ox14, 0); hide(b.o, true); }
  for (int i = 0; i < SHIP_N; i++) s_shipBtn[i].make(p, i < 5 ? 8 : 804, 8 + (i % 5) * 88, 212, 80, LOOK_SWITCH);
  // The four modes stand apart in a frame: tapping one changes what the eight below it do.
  s_modeFrame = box(p, 799, 3, 222, 150, 0x0A171C, 9);
  border(s_modeFrame, 0x2F6474);
  lv_obj_remove_flag(s_modeFrame, LV_OBJ_FLAG_CLICKABLE);
  hide(s_modeFrame, true);
  for (int i = 0; i < TOOL_N; i++) {
    s_toolBtn[i].make(p, 804 + (i % 2) * 108, 8 + (i / 2) * 73 + (i < 4 ? 0 : 5), 104, 67, LOOK_ICON);
    hide(s_toolBtn[i].o, true);
  }
  for (int i = 0; i < 10; i++) {  // warning lights under the switches: three, then two
    int k = i % 5, x0 = i < 5 ? 8 : 804;
    s_lamp[1][i].make(p, x0 + (k < 3 ? k * 72 : (k - 3) * 108), 452 + (k / 3) * 48, k < 3 ? 68 : 104, 44, LAMP_NAMES[i]);
  }
}

// ---------- COMBAT (and TURRET) ----------
static void buildCombat(lv_obj_t *p) {
  lv_obj_t *s = card(p, 8, 8, 292, 386, "SHIELDS");
  s_ring2 = box(s, 36, 32, 220, 220, 0);
  lv_obj_set_style_bg_opa(s_ring2, LV_OPA_TRANSP, 0);
  lv_obj_add_event_cb(s_ring2, onShields, LV_EVENT_DRAW_MAIN, nullptr);
  s_shield2.o = label(s_ring2, 0, 92, 220, &ox30, WHITE, "-", LV_TEXT_ALIGN_CENTER);
  label(s, 12, 266, 80, &ox14, MUTED, "HULL");
  s_hull2.o = label(s, 190, 260, 90, &ox20, WHITE, "-", LV_TEXT_ALIGN_RIGHT);
  s_hullBar = box(box(s, 12, 288, 268, 12, TRACK, 3), 0, 0, 1, 12, GREEN, 3);
  s_decoy2 = corner(s, 12, 322, "DECOYS", LV_TEXT_ALIGN_LEFT);
  s_noise2 = corner(s, 170, 322, "NOISE", LV_TEXT_ALIGN_RIGHT);

  lv_obj_t *weapons = card(p, 308, 8, 408, 326, "WEAPONS");
  lv_obj_t *g = s_gunList = box(weapons, 0, 36, 404, 285, PANEL);
  s_banner = box(weapons, 10, 226, 388, 92, 0x3A2A08, 6);  // a warning, or why the guns do not fire. The guns above it never move
  border(s_banner, AMBER, 2);
  s_bannerTop.o = label(s_banner, 0, 13, 384, &ox30, AMBER, "", LV_TEXT_ALIGN_CENTER);
  s_bannerSub.o = label(s_banner, 0, 55, 384, &ox16, TEXT, "", LV_TEXT_ALIGN_CENTER);
  hide(s_banner, true);
  lv_obj_set_style_bg_opa(g, LV_OPA_TRANSP, 0);
  for (int i = 0; i < 5; i++) {
    int y = i * 57;
    s_gun[i].o = label(g, 12, y, 230, &ox20, WHITE);
    s_gunNote[i].o = label(g, 12, y + 26, 230, &ox14, MUTED);
    s_gunCount[i].o = label(g, 296, y + 24, 100, &ox14, MUTED, "", LV_TEXT_ALIGN_RIGHT);
    for (int k = 0; k < 10; k++) {
      s_pip[i][k] = box(g, 382 - k * 16, y + 2, 12, 18, TRACK, 2);
      hide(s_pip[i][k], true);
    }
  }
  modeButtons(p, 1);

  lv_obj_t *v = card(p, 724, 8, 292, 190, "SPEED");
  s_speed2.o = label(v, 0, 34, 292, &ox84, WHITE, "0", LV_TEXT_ALIGN_CENTER);
  s_unit2.o = label(v, 100, 9, 180, &ox14, MUTED, "", LV_TEXT_ALIGN_RIGHT);
  label(v, 12, 142, 80, &ox14, MUTED, "BOOST");
  s_boostBar = box(box(v, 12, 164, 268, 12, TRACK, 3), 0, 0, 1, 12, GREEN, 3);
  lv_obj_t *w = card(p, 724, 206, 292, 188);
  s_g2 = corner(w, 12, 10, "G FORCE", LV_TEXT_ALIGN_LEFT);
  label(w, 130, 10, 150, &ox14, MUTED, "ALTITUDE", LV_TEXT_ALIGN_RIGHT);
  s_alt2.o = label(w, 110, 32, 170, &ox20, WHITE, "-", LV_TEXT_ALIGN_RIGHT);
  for (int i = 0; i < 8; i++) s_lamp[2][i].make(w, 12 + (i % 4) * 68, 84 + (i / 4) * 48, 64, 42, LAMP_NAMES[i]);
  s_lamp[2][8].make(p, 312, 342, 80, 50, LAMP_NAMES[8]);
  s_lamp[2][9].make(p, 632, 342, 80, 50, LAMP_NAMES[9]);

  lv_obj_t *row = box(p, 0, 402, 1024, 150, PANEL);
  box(p, 0, 402, 1024, 1, LINE);
  for (int i = 0; i < COMBAT_N; i++) s_combatBtn[i].make(row, 8 + (i % 8) * 127, 7 + (i / 8) * 71, 120, 66, LOOK_ICON);
}

// ---------- MINING, SALVAGE, SCAN ----------
static void buildJob(lv_obj_t *p) {
  for (int i = 0; i < JOB_N; i++) s_jobBtn[i].make(p, 8 + (i % 4) * 254, 8 + (i / 4) * 110, 246, 102, LOOK_ICON);
  limitButtons(p, 1);
  modeButtons(p, 2);
  for (int i = 0; i < 10; i++) s_lamp[3][i].make(p, (i < 5 ? 8 : 724) + (i % 5) * 59, 342, 55, 50, LAMP_NAMES[i]);
  static const char *NAMES[] = {"SPEED", "ALTITUDE", "G FORCE", "HULL", "SHIELDS", "HYDROGEN"};
  for (int i = 0; i < 6; i++) {
    lv_obj_t *t = card(p, 8 + i * 169, 402, 163, 142);
    label(t, 0, 26, 163, &ox14, MUTED, NAMES[i], LV_TEXT_ALIGN_CENTER);
    s_tile[i].o = label(t, 2, 62, 159, i == 1 ? &ox20 : &ox30, WHITE, "-", LV_TEXT_ALIGN_CENTER);
  }
}

static void tall(Button &b, int h) {
  lv_obj_set_height(b.o, h);
  lv_obj_align(b.icon, LV_ALIGN_TOP_MID, 0, (h - 58) / 2);
  lv_obj_align(b.text, LV_ALIGN_BOTTOM_MID, 0, -(h - 58) / 2);
}

static void layJob(int n) {  // eight buttons or fewer fill two rows instead of three
  int h = n > 8 ? 102 : 157;
  for (int i = 0; i < JOB_N; i++) {
    lv_obj_set_y(s_jobBtn[i].o, 8 + (i / 4) * (h + 8));
    tall(s_jobBtn[i], h);
  }
}

// ---------- PILOT ----------
static void buildPilot(lv_obj_t *p) {
  lv_obj_t *h = card(p, 8, 8, 560, 190);
  s_name.o = label(h, 12, 9, 160, &ox14, MUTED, "PILOT");
  s_helmet.o = label(h, 176, 18, 230, &ox20, DIM, "HELMET ?", LV_TEXT_ALIGN_CENTER);
  s_heart.o = label(h, 416, 14, 36, &ic34, DIM, IC_HEART);
  s_bpm.o = label(h, 454, 15, 60, &ox30, WHITE, "-", LV_TEXT_ALIGN_RIGHT);
  label(h, 519, 27, 0, &ox14, MUTED, "BPM");
  s_ecg.make(h, 10, 56, 540, 124);
  s_down.o = label(h, 10, 100, 540, &ox30, RED, "", LV_TEXT_ALIGN_CENTER);  // DOWNED and for how long, or DEAD

  lv_obj_t *v = card(p, 576, 8, 440, 190, "VITALS");
  static const char *NAMES[] = {"HEALTH", "OXYGEN", "FOOD", "WATER"}, *ICONS[] = {IC_HEART, IC_OXYGEN, IC_FOOD, IC_WATER};
  for (int i = 0; i < 4; i++) s_vital[i].make(v, 60 + i * 106, 44, 98, ICONS[i], NAMES[i]);

  lv_obj_t *c = card(p, 8, 206, 560, 150, "CONTRACT");
  s_conClock.o = label(c, 424, 9, 124, &ox20, TEXT, "", LV_TEXT_ALIGN_RIGHT);
  s_conTitle.o = label(c, 12, 36, 534, &ox20, WHITE, "No tracked contract");
  s_conStep.o = label(c, 12, 66, 534, &ox16, MUTED);
  s_conGiver.o = label(c, 12, 122, 534, &ox14, MUTED);
  s_conBar = box(c, 12, 98, 534, 12, PANEL);
  for (int i = 0; i < 10; i++) s_conSeg[i] = box(s_conBar, 0, 0, 10, 12, TRACK, 3);

  s_openMobi.make(c, 366, 94, 182, 48, LOOK_TEXT);
  s_openMobi.assign("mobiglas", "Open mobiGlas", 8, "");

  lv_obj_t *m = card(p, 576, 206, 440, 150, "MADE THIS SESSION");  // tap it for the details
  label(m, 250, 9, 178, &ox14, MUTED, "AUEC PER HOUR", LV_TEXT_ALIGN_RIGHT);
  s_made.o = label(m, 12, 32, 250, &ox30, GREEN, "-");
  s_rate.o = label(m, 250, 32, 178, &ox30, AMBER, "-", LV_TEXT_ALIGN_RIGHT);
  s_moneyLine.o = label(m, 12, 72, 416, &ox14, MUTED);
  s_money.color = GREEN;
  s_money.minSpan = 1000;
  s_money.make(m, 10, 94, 420, 48);
  lv_obj_add_flag(m, LV_OBJ_FLAG_CLICKABLE);
  lv_obj_add_event_cb(m, [](lv_event_t *) { soundPlay("tap"); uiMoneyOpen(true); }, LV_EVENT_CLICKED, nullptr);

  for (int i = 0; i < 6; i++) {
    lv_obj_t *t = box(p, 8 + i * 94, 364, 90, 76, PANEL, 4);
    border(t, LINE);
    s_envName[i].o = label(t, 0, 10, 90, &ox14, MUTED, "", LV_TEXT_ALIGN_CENTER);
    s_env[i].o = label(t, 2, 36, 86, &ox20, TEXT, "-", LV_TEXT_ALIGN_CENTER);
  }
  for (int i = 0; i < PILOT_N; i++) s_pilotBtn[i].make(p, 8 + i * 94, 448, 90, 96, LOOK_ICON);

  lv_obj_t *ev = card(p, 576, 364, 440, 180, "EVENTS");
  for (int i = 0; i < 5; i++) s_event[i].o = label(ev, 12, 36 + i * 28, 414, &ox16, i ? MUTED : TEXT);
}

// ---------- ALL (every action the game allows) ----------
struct Action { std::string name, label; int flags; };
struct Category { std::string name, icon; std::vector<Action> actions; };
static std::vector<Category> s_cats;
static std::vector<Button *> s_gridButtons;
static std::string s_tab;
static lv_obj_t *s_tabs, *s_grid;

static void scrollable(lv_obj_t *o) {
  lv_obj_add_flag(o, LV_OBJ_FLAG_SCROLLABLE);
  lv_obj_set_scroll_dir(o, LV_DIR_VER);
  lv_obj_set_flex_flow(o, LV_FLEX_FLOW_ROW_WRAP);
  lv_obj_set_style_pad_all(o, 8, 0);
  lv_obj_set_style_pad_gap(o, 8, 0);
  lv_obj_set_scrollbar_mode(o, LV_SCROLLBAR_MODE_AUTO);
  lv_obj_set_style_width(o, 4, LV_PART_SCROLLBAR);
  lv_obj_set_style_bg_color(o, C(0x2C3E49), LV_PART_SCROLLBAR);
  lv_obj_set_style_bg_opa(o, LV_OPA_COVER, LV_PART_SCROLLBAR);
}

static void drawGrid() {
  buttonsDisarm();
  lv_obj_clean(s_grid);
  for (Button *b : s_gridButtons) delete b;
  s_gridButtons.clear();
  lv_obj_scroll_to_y(s_grid, 0, LV_ANIM_OFF);
  for (Category &c : s_cats) {
    if (c.name != s_tab) continue;
    for (Action &a : c.actions) {
      Button *b = new Button();
      b->make(s_grid, 0, 0, 200, 72, LOOK_TEXT);
      b->assign(a.name.c_str(), a.label.c_str(), a.flags, "");
      s_gridButtons.push_back(b);
    }
  }
  if (s_cats.empty()) label(s_grid, 0, 0, 0, &ox16, MUTED, "Buttons appear here once the game is connected.");
}

static void paintTabs() {
  for (uint32_t i = 0; i < lv_obj_get_child_count(s_tabs); i++) {
    lv_obj_t *t = lv_obj_get_child(s_tabs, i);
    bool on = i < s_cats.size() && s_cats[i].name == s_tab;
    lv_obj_set_style_bg_color(t, C(on ? 0x14323B : CELL), 0);
    lv_obj_set_style_border_color(t, C(on ? g_accent : LINE), 0);
    lv_obj_set_style_text_color(t, C(on ? WHITE : MUTED), 0);
  }
}

void uiActionsBegin() { s_cats.clear(); }

void uiActionsAdd(const char *category, const char *icon, JsonArrayConst list) {
  if (s_cats.empty() || s_cats.back().name != category) s_cats.push_back({category, icon, {}});
  for (JsonArrayConst a : list) s_cats.back().actions.push_back({a[0] | "", a[1] | "", a[2] | 0});
}

static void onTab(lv_event_t *e) {
  size_t i = (size_t)lv_event_get_user_data(e);
  if (i >= s_cats.size()) return;
  s_tab = s_cats[i].name;
  paintTabs();
  drawGrid();
}

void uiActionsEnd() {
  lv_obj_clean(s_tabs);
  bool known = false;
  for (size_t i = 0; i < s_cats.size(); i++) {
    known |= s_cats[i].name == s_tab;
    lv_obj_t *t = box(s_tabs, 0, 0, 144, 50, CELL, 6);
    border(t, LINE);
    lv_obj_t *ic = lv_label_create(t), *l = lv_label_create(t);
    lv_obj_set_style_text_font(ic, &ic20, 0);
    lv_label_set_text(ic, s_cats[i].icon.c_str());
    lv_obj_align(ic, LV_ALIGN_LEFT_MID, 12, 0);
    lv_obj_set_style_text_font(l, &ox16, 0);
    lv_label_set_text(l, s_cats[i].name.c_str());
    lv_obj_align(l, LV_ALIGN_LEFT_MID, 42, 0);
    lv_obj_add_event_cb(t, onTab, LV_EVENT_CLICKED, (void *)i);
  }
  if (!known || s_current != ALL) s_tab = s_cats.empty() ? "" : s_cats[0].name;
  paintTabs();
  drawGrid();
}

void uiButtons(const char *page, JsonArrayConst list, int modes) {
  buttonsDisarm();  // a button waiting for its second tap must not become another one
  struct Set { char id; Button *b; int n; };
  static const Set SETS[] = {{'f', s_flightBtn, FLIGHT_N}, {'s', s_shipBtn, SHIP_N}, {'t', s_toolBtn, TOOL_N},
                             {'c', s_combatBtn, COMBAT_N}, {'j', s_jobBtn, JOB_N}, {'p', s_pilotBtn, PILOT_N}};
  Button *b = nullptr;
  int n = 0, i = 0;
  for (const Set &s : SETS) if (s.id == *page) { b = s.b; n = s.n; }
  if (!b) return;
  for (JsonArrayConst a : list)
    if (i < n) b[i++].assign(a[0] | "", a[1] | "", a[2] | 0, a[3] | "");
  for (; i < n; i++) b[i].assign("", "", 0, "");
  if (*page == 'j') layJob(list.size());
  if (*page == 'c') for (i = 0; i < 8; i++) tall(s_combatBtn[i], list.size() > 8 ? 66 : 137);  // a turret has one row
  if (*page == 't') { s_tools = list.size() > 0; hide(s_modeFrame, !s_tools || !modes); }
  for (i = SHIP_N / 2; i < SHIP_N; i++) hide(s_shipBtn[i].o, s_tools || s_shipBtn[i].name.empty());
}

// ---------- live values ----------
static void setAccent(uint32_t c) {
  if (c == g_accent) return;
  g_accent = c;
  lv_style_set_text_color(&g_accentText, C(c));
  lv_obj_report_style_change(&g_accentText);
  int page = s_current, before = s_before;
  s_current = -1;
  uiPage(page);
  s_before = before;
  paintTabs();
  lv_obj_invalidate(lv_screen_active());
}

static void setContract(JsonObjectConst s) {
  s_conTitle.set(s["ct"] | "No tracked contract");
  hide(s_openMobi.o, !s["ct"].isNull());  // the game has no action for the contracts page itself
  s_conStep.set(s["co"] | (s["ct"].isNull() ? "Accept or track one in the Contracts app" : ""));
  s_conGiver.set(s["cg"] | "");
  JsonArrayConst p = s["cp"];
  int done = p[0] | 0, total = min(p[1] | 0, 10);
  static int shownDone = -1, shownTotal = -1;
  if (done != shownDone || total != shownTotal) {
    shownDone = done;
    shownTotal = total;
    int w = total ? (534 - (total - 1) * 5) / total : 0;
    for (int i = 0; i < 10; i++) {
      hide(s_conSeg[i], i >= total);
      lv_obj_set_pos(s_conSeg[i], i * (w + 5), 0);
      lv_obj_set_width(s_conSeg[i], max(w, 1));
      lv_obj_set_style_bg_color(s_conSeg[i], C(i < done ? GREEN : TRACK), 0);
    }
  }
  s_conEnds = s["ce"] | -1;
  s_conEndsAt = millis();
}

static void retitle(Button &b, const char *text) {
  if (b.title == text) return;
  b.title = text;
  lv_label_set_text(b.text, text);
}

static void setHelmet(int h) {  // 0 not sure, 1 on, 2 off with air to breathe, 3 off without
  s_helmet.set(h == 1 ? "HELMET ON" : h == 2 ? "HELMET OFF" : h == 3 ? "HELMET OFF - NO AIR" : "HELMET ?");
  s_helmet.tint(h == 1 ? GREEN : h == 2 ? AMBER : h == 3 ? RED : DIM);
  for (Button &b : s_pilotBtn)
    if (b.name == "toggleEquipHelmet") b.lamp(h);
}

// A ground vehicle has no quantum drive, no SCM and NAV, and no speed limiter: their places go to what it does have.
static void onGround(bool ground) {
  static int was = -1;
  if (was == ground) return;
  was = ground;
  hide(s_quantum, ground);
  hide(s_vehicle, !ground);
  hide(s_badge[2], ground);  // no landing gear
  s_h2.show(!ground);  // the game sends no fuel for them
  s_qt.show(!ground);
  for (int i = 0; i < 3; i++) {
    hide(s_mode[i].o, ground);
    lv_obj_set_x(s_job[i].o, ground ? 458 : 516);
    if (i < 2) for (Button *b : {&s_limitDown[i], &s_limitUp[i]}) hide(b->o, ground);
  }
}

static void setFlight(JsonObjectConst s, bool ship) {
  char t[32];
  bool spooling = ship && !(s["sd"] | 1);  // the ship is still changing between SCM and NAV
  for (Button &b : s_mode) { retitle(b, s["mm"] | "-"); b.lamp(spooling ? 2 : 0); }
  for (Button &b : s_job) retitle(b, s["om"] | "-");
  s_dial.speed.target = s["sp"] | 0.0f;
  s_dial.unit = s["su"] | "";
  s_dial.boost.target = s["br"] | 0.0f;
  s_dial.boosting = s["bx"] | 0;
  s_tape.target = s["hd"] | 0.0f;
  s_tape.setMark(s["gd"] | -1.0f);
  s_h2.set(s["h2"] | -1.0f);
  s_qt.set(s["qf"] | -1.0f);
  int from = s["ar"] | 0;  // 0 sea level, 1 radar, 2 nothing below
  s_altTitle.set(from == 1 ? "RADAR ALTITUDE" : "ALTITUDE");
  s_alt.target = s["al"] | 0.0f;
  if (s_away != (from == 2)) {
    s_away = from == 2;
    s_alt.now = s_alt.target;  // start fresh, no glide or graph across the gap
    s_altGraph.data.count = 0;
    lv_obj_invalidate(s_altGraph.o);
  }
  s_g.target = s["g"] | 0.0f;
  float vs = s["vs"] | 0.0f, peak = s["gp"] | 0.0f;
  snprintf(t, sizeof t, "%.0f m/s", fabsf(vs));
  s_vsText.set(ship ? t : "-");
  s_vsIcon.set(vs < 0 ? IC_DOWN : IC_UP);
  s_vsIcon.tint(fabsf(vs) < 0.5f ? DIM : vs < 0 ? AMBER : GREEN);
  s_gGraph.mark = peak > 0 ? peak : NAN;
  snprintf(t, sizeof t, "PEAK %.1f", peak);
  s_gPeak.set(peak > 0 ? t : "");

  const char *qs = s["qs"] | "";
  bool traveling = !strcmp(qs, "traveling"), aligning = !strcmp(qs, "aligning");
  s_qtState.set(qs);
  s_qtState.tint(traveling ? GREEN : aligning ? AMBER : MUTED);
  s_qtDest.set(s["qd"] | "");
  s_qtEta.set(s["qe"] | "");
  s_warp.spool.target = s["sl"] | 0.0f;
  s_warp.cal.target = s["cl"] | 0.0f;
  s_warp.speed.target = traveling ? 3.5f : aligning ? 0.7f : 0;
  JsonArrayConst why = s["qw"];  // [the next step, sliding works now]
  s_engage.set(why[0] | (traveling ? "SLIDE TO DROP OUT" : "SLIDE TO ENGAGE"), why[1] | 1);
}

static void setShip(JsonObjectConst s, bool ship) {
  char t[16];
  JsonArrayConst sf = s["sf"], an = s["an"], sx = s["sx"];  // sx: engines, lights, guns, doors, gear
  int faces = min<int>(sf.size(), 6);
  for (int i = 0; i < faces; i++) {
    s_face[i].target = sf[i] | 0.0f;
    if (faces != s_faces) s_face[i].now = s_face[i].target;  // another ship: nothing to glide from
  }
  if (faces != s_faces) {
    s_faces = faces;
    lv_obj_invalidate(s_ring);
    lv_obj_invalidate(s_ring2);
  }
  bool hit = ((an[8] | 0) & 3) > 1;
  if (hit != s_hit) {
    s_hit = hit;
    lv_obj_invalidate(s_ring);
    lv_obj_invalidate(s_ring2);
  }
  s_enginesOn = sx[0] | 0;
  s_thrust = s_dial.boosting ? 1 : constrain(s_dial.speed.target / max(s_dial.top.target, 1.0f), 0.0f, 1.0f);
  int guns = sx[2] | 0, doors = sx[3] | 0, gear = sx[4] | 0;
  s_lightsOn = sx[1] | 0;
  s_gunsOn = guns > 0;
  s_aboard = ship;
  light(s_badge[0], guns == 2 ? AMBER : guns == 1 ? TEXT : 0x4A6270);
  light(s_badge[1], doors ? AMBER : 0x4A6270);
  light(s_badge[2], gear == 1 ? GREEN : gear == 2 ? AMBER : 0x4A6270);
  bool known = ship && !s["hu"].isNull();  // the game does not send it for everything: that is not 0%
  float hull = s["hu"] | 0.0f, shield = s["sv"] | 0.0f;
  snprintf(t, sizeof t, "%.0f%%", hull * 100);
  s_hull.set(known ? t : "-");
  s_state[0].color = hull < 0.3f ? RED : hull < 0.6f ? AMBER : 0;  // the same steps as on Combat
  s_state[0].set(known ? hull : 0, known ? t : "-");
  if (!known) s_state[0].icon.tint(MUTED);
  snprintf(t, sizeof t, "%.0f%%", shield * 100);
  s_state[1].set(s_faces ? shield : 0, s_faces ? t : "-");
  if (!s_faces) s_state[1].icon.tint(MUTED);
  s_loaded.set(s["gu"] | "-");
  s_hull.tint(!known ? DIM : hull < 0.3f ? RED : hull < 0.6f ? AMBER : WHITE);
  // Mining, salvaging or scanning: [title, value, level] of height, speed and fuel take the place of the fighting numbers.
  JsonArrayConst work = s["cr"];
  static const char *TITLES[] = {"DECOYS", "NOISE", "GUNS READY"}, *KEYS[] = {"cd", "cn", "gu"};
  Text *value[] = {&s_decoy, &s_noise, &s_guns};
  for (int i = 0; i < 3; i++) {
    JsonArrayConst c = work[i];
    int level = c[2] | 0;
    s_cornerName[i].set(c.isNull() ? TITLES[i] : c[0] | "");
    value[i]->set(c.isNull() ? s[KEYS[i]] | "-" : c[1] | "-");
    value[i]->tint(level == 3 ? RED : level == 2 ? AMBER : WHITE);
  }
  onGround(s["gr"] | 0);
  for (Button *b : {&s_limitDown[2], &s_limitUp[2]}) hide(b->o, work.isNull() || (s["gr"] | 0));
  for (int i = 0; i < 2; i++) hide(s_salvage[i].o, (s["sb"] | 0) <= i);
}

static void fill(lv_obj_t *bar, float f, uint32_t color) {
  int w = (int)(268 * constrain(f, 0.0f, 1.0f));
  if (lv_obj_get_style_width(bar, LV_PART_MAIN) != w) lv_obj_set_width(bar, w);
  if (!lv_color_eq(lv_obj_get_style_bg_color(bar, LV_PART_MAIN), C(color))) lv_obj_set_style_bg_color(bar, C(color), 0);
}

static void setCombat(JsonObjectConst s, bool ship) {
  char t[24];
  float shield = s["sv"] | 0.0f, hull = s["hu"] | 0.0f, fuel = s["h2"] | -1.0f;
  bool charged = s["so"] | 0;  // nothing in them because they are switched off is no alarm
  bool known = ship && !s["hu"].isNull(), shielded = ship && s_faces > 0;  // not sent is not 0%
  // The game calls shields full while sides stop at 80% for lack of power: show the average of the sides, and colour by the weakest.
  float weak = 1, all = 0;
  for (int i = 0; i < s_faces; i++) weak = min(weak, s_face[i].target), all += s_face[i].target;
  if (s_faces > 1) shield = min(shield, all / s_faces);
  snprintf(t, sizeof t, "%d%%", (int)(shield * 100 + 0.01f));
  for (Text *x : {&s_shield2, &s_tile[4], &s_shapeText[0]}) {
    x->set(shielded ? t : "-");
    x->tint(!shielded || (shield <= 0 && !charged) ? DIM : weak < 0.15f ? RED : weak < 0.92f ? AMBER : WHITE);
  }
  snprintf(t, sizeof t, "%.0f%%", hull * 100);
  for (Text *x : {&s_hull2, &s_tile[3], &s_shapeText[1]}) {
    x->set(known ? t : "-");
    x->tint(!known ? DIM : hull < 0.3f ? RED : hull < 0.6f ? AMBER : WHITE);
  }
  for (lv_obj_t *bar : {s_hullBar, s_shapeBar[1]}) fill(bar, known ? hull : 0, hull < 0.3f ? RED : hull < 0.6f ? AMBER : GREEN);
  fill(s_shapeBar[0], shielded ? shield : 0, weak < 0.15f ? RED : weak < 0.92f ? AMBER : GREEN);
  hide(s_shape, !(s_away && ship));
  fill(s_boostBar, s_dial.boost.target, s_dial.boost.target < 0.3f ? RED : s_dial.boosting ? AMBER : GREEN);
  s_decoy2.set(s["cd"] | "-");
  s_noise2.set(s["cn"] | "-");
  snprintf(t, sizeof t, "%.0f%%", fuel * 100);
  s_tile[5].set(fuel >= 0 ? t : "-");

  // [headline, explanation, level]: a warning first, else why the guns are off. It covers the last guns of a long list.
  JsonArrayConst note = ((s["wa"][2] | 0) & 3) == 3 ? s["wa"] : s["bn"];
  hide(s_banner, note.isNull());
  s_bannerFlash = (note[2] | 0) > 4;
  s_bannerTop.set(note[0] | "");
  s_bannerSub.set(note[1] | "");
  static int looks = -1;
  int level = (note[2] | 2) & 3;
  if (level != looks) {
    looks = level;
    s_bannerRed = level == 3;
    s_bannerTop.tint(level == 3 ? WHITE : AMBER);
    lv_obj_set_style_bg_color(s_banner, C(level == 3 ? 0x7A1414 : 0x3A2A08), 0);
    lv_obj_set_style_border_color(s_banner, C(level == 3 ? RED : AMBER), 0);
  }
  int rows = note.isNull() ? 285 : 171;
  if (lv_obj_get_style_height(s_gunList, LV_PART_MAIN) != rows) lv_obj_set_height(s_gunList, rows);
  JsonArrayConst guns = s["gl"];  // [name, maker, ready, powered, all, in the group you fire, status]
  for (int i = 0; i < 5; i++) {
    JsonArrayConst g = guns[i];
    int ready = g[2] | 0, powered = g[3] | 0, all = g[4] | 0;
    bool chosen = g[5] | 0;
    s_gun[i].set(all ? g[0] | "" : i ? "" : "No guns here");
    s_gun[i].tint(!all || !chosen ? MUTED : WHITE);
    snprintf(t, sizeof t, "%.8s%s", g[1] | "", all && !chosen ? "  not selected" : "");
    s_gunNote[i].set(t);
    s_gunCount[i].set(all ? g[6] | "" : "");
    for (int k = 0; k < 10; k++) {  // drawn from the right
      int nth = min(all, 10) - 1 - k;
      hide(s_pip[i][k], nth < 0);
      uint32_t c = nth < ready ? GREEN : nth < powered ? AMBER : 0x2C3E49;
      if (!lv_color_eq(lv_obj_get_style_bg_color(s_pip[i][k], LV_PART_MAIN), C(c))) lv_obj_set_style_bg_color(s_pip[i][k], C(c), 0);
    }
  }
}

static void setPilot(JsonObjectConst s) {
  char t[16];
  s_name.set(s["pn"] | "PILOT");
  setHelmet(s["he"] | 0);
  s_ecg.bpm = s["hr"] | 0.0f;
  s_ecg.alive = s_ecg.bpm > 1;
  s_down.set(s["dn"] | "");
  hide(s_ecg.o, !s["dn"].isNull());
  snprintf(t, sizeof t, "%.0f", s_ecg.bpm);
  s_bpm.set(s_ecg.alive ? t : "-");
  static const char *KEYS[] = {"hp", "o2", "fo", "dr"};
  for (int i = 0; i < 4; i++) {
    JsonArrayConst v = s[KEYS[i]];
    s_vital[i].set(v[0] | 0.0f, v[1] | "-");
  }
  setContract(s);
  JsonArrayConst me = s["me"];  // [made, the same as text, per hour, "Spent ... Balance ..."]
  float made = me[0] | -1.0f;
  if (made >= 0 && made != s_madeNow) s_money.push(s_madeNow = made);
  s_made.set(me[1] | "-");
  s_rate.set(me[2] | "-");
  s_moneyLine.set(me[3] | "");
  JsonArrayConst en = s["en"], ev = s["ev"];
  for (int i = 0; i < 6; i++) {
    JsonArrayConst x = en[i];  // [name, text, level]
    int level = x[2] | 0;
    s_envName[i].set(x[0] | "");
    s_env[i].set(x[1] | "-");
    s_env[i].tint(level == 3 ? RED : level == 2 ? AMBER : level == 1 ? GREEN : TEXT);
  }
  for (int i = 0; i < 5; i++) s_event[i].set(ev[i] | (i ? "" : "Nothing yet"));
}

// [headline, more, level]: red goes over the ship and place, in big letters; amber and green are news, over the place only.
static void setAlert(JsonArrayConst a) {
  int level = a.isNull() ? 0 : a[2] | 2;
  bool big = (level & 3) == 3, seen = level && !(s_current == COMBAT && big);  // Combat has its own, larger
  hide(s_alert, !seen);
  if (!seen) { s_alertLevel = 0; return; }
  lv_obj_set_y(s_toast, TOP_H + 4);  // a message that was there first makes room
  if (level != s_alertLevel) {
    s_alertLevel = level;
    int x = big ? 156 : 300, w = s_tabsX - 8 - x;
    lv_obj_set_x(s_alert, x);
    for (lv_obj_t *o : {s_alert, s_alertTop.o, s_alertSub.o}) lv_obj_set_width(o, o == s_alert ? w : w - 4);
    lv_obj_set_style_text_font(s_alertTop.o, big ? &ox20 : &ox16, 0);
    lv_obj_set_y(s_alertTop.o, big ? -1 : 2);
    lv_obj_set_style_bg_color(s_alert, C(big ? 0x7A1414 : (level & 3) == 2 ? 0x3A2A08 : 0x0B1E14), 0);
    lv_obj_set_style_border_color(s_alert, C(big ? RED : (level & 3) == 2 ? AMBER : 0x24633E), 0);
    s_alertTop.tint(big ? WHITE : (level & 3) == 2 ? AMBER : GREEN);
  }
  s_alertTop.set(a[0] | "");
  s_alertSub.set(a[1] | "");
}

void uiState(JsonObjectConst s) {
  if (!uiOnline()) lv_screen_load(s_online);
  setAccent(s["ac"] | 0x3FD0E6);
  static int linkLevel = -1, seat = -1;
  int lc = s["lc"] | 0;
  if (lc != linkLevel) {
    linkLevel = lc;
    lv_obj_set_style_bg_color(s_dot, C(lc == 2 ? GREEN : lc == 1 ? AMBER : RED), 0);
  }
  std::string link = s["ln"] | "";
  s_link.set((link == "live" || link == "demo" ? link + (linkOnWifi() ? " wifi" : "") : link).c_str());
  std::string name = s["sh"] | "";
  if (s_ship.last != name) {  // a long name gets smaller letters
    s_ship.set(name.c_str());
    lv_point_t size;
    lv_text_get_size(&size, name.c_str(), &ox20, 0, 0, LV_COORD_MAX, LV_TEXT_FLAG_NONE);
    lv_obj_set_style_text_font(s_ship.o, size.x > 146 ? &ox16 : &ox20, 0);
    lv_obj_set_y(s_ship.o, size.x > 146 ? 7 : 5);
  }
  s_maker.set(s["mk"] | "");
  s_place.set(s["lo"] | "");
  s_pinIcon.tint(s["gd"].isNull() ? MUTED : AMBER);  // amber: this is the spot you are guided to, not where you are
  s_path.set(s["lp"] | "");
  JsonArrayConst server = s["si"];  // [speed, ping, level]
  s_server.set(server[0] | "NO SERVER DATA");
  s_serverSub.set(server[1] | "");
  s_server.tint((server[2] | 0) == 3 ? RED : (server[2] | 0) == 2 ? AMBER : MUTED);

  // Sitting down brings up Flight, getting up brings up Pilot. The All page is left alone.
  bool ship = s["v"] | 0, actor = s["a"] | 0;
  JsonArrayConst tabs = s["tb"], go = s["go"];  // go: [number, page, may overrule your own pick]
  if (tabs.isNull()) {  // a bridge from before the tabs
    if (seat >= 0 && ship != (seat == 1) && s_current != ALL && actor) autoPage(ship ? FLIGHT : PILOT);
  } else {
    static int went = 0;
    int number = go[0] | 0, page = go[1] | 0;
    bool firm = go[2] | 0;
    bool changed = setTabs(tabs);
    if (number != went) {
      went = number;
      if (firm && !(s_picked && page == s_current)) s_picked = false;  // already there by your own pick: still yours
      if (!s_picked && s_current != ALL && hasTab(page)) autoPage(page);
    }
    // The tab you were on is gone: back to the one before it.
    if (changed && !hasTab(s_current)) autoPage(hasTab(s_before) ? s_before : hasTab(FLIGHT) ? FLIGHT : s_order[0]);
  }
  layTop();
  setAlert(s["wa"]);
  uiBoom(s["sdn"]);
  seat = ship;
  s_role.set(s["ro"] | "");

  JsonArrayConst an = s["an"], fl = s["ql"], wl = s["wl"], tl = s["tl"], kl = s["kl"], jl = s["jl"];
  for (int i = 0; i < 10; i++)
    for (auto &set : s_lamp) {
      set[i].set(an[i] | 0);
      if (i == 4) set[i].text.set(s["l5"] | LAMP_NAMES[i]);
    }
  for (int i = 0; i < FLIGHT_N; i++) s_flightBtn[i].lamp(fl[i] | 0);
  for (int i = 0; i < SHIP_N; i++) s_shipBtn[i].lamp(wl[i] | 0);
  for (int i = 0; i < TOOL_N; i++) s_toolBtn[i].lamp(tl[i] | 0);
  for (int i = 0; i < COMBAT_N; i++) s_combatBtn[i].lamp(kl[i] | 0);
  for (int i = 0; i < JOB_N; i++) s_jobBtn[i].lamp(jl[i] | 0);
  setFlight(s, ship);
  setShip(s, ship);  // first: Combat's numbers use its shield sides
  setCombat(s, ship);
  setPilot(s);
}


static void toast(const char *text, uint32_t color, uint32_t edge, uint32_t ms) {
  s_toastText.set(text);
  s_toastText.tint(color);
  lv_obj_set_style_border_color(s_toast, C(edge), 0);
  lv_obj_set_y(s_toast, lv_obj_has_flag(s_alert, LV_OBJ_FLAG_HIDDEN) ? 4 : TOP_H + 4);  // never over a warning
  lv_obj_move_foreground(s_toast);
  hide(s_toast, false);
  s_toastAt = millis();
  s_toastFor = ms;
}

bool uiOnline() { return lv_screen_active() == s_online; }

void uiListening(bool on) {
  if (on) toast("Listening...", AMBER, AMBER, 8000);
  else s_toastFor = 0;
}

void uiToastOff() { s_toastFor = 0; }

void uiResult(bool ok, const char *text) {
  if (ok && uiBoomShown()) return;  // that page says it bigger
  toast(text, ok ? GREEN : RED, ok ? 0x1D4A2E : RED, 2000);
}

static void idleSize();
void uiOffline(const char *why) {
  s_offlineText.set(why);
  idleSize();
  if (uiOnline()) lv_screen_load(s_offline);
}

// ---------- motion ----------
static void altitude(char *t, size_t size) {
  float alt = fabsf(s_alt.now);
  if (alt >= 100000) snprintf(t, size, "%.0f km", s_alt.now / 1000);
  else if (alt >= 10000) snprintf(t, size, "%.1f km", s_alt.now / 1000);
  else snprintf(t, size, "%.0f m", s_alt.now);
}

static void animateFlight(float dt) {
  char t[24];
  altitude(t, sizeof t);
  s_altText.set(s_away ? "IN SPACE" : t);
  s_altText.tint(s_away ? MUTED : WHITE);
  snprintf(t, sizeof t, "%.1f", fabsf(s_g.now));
  s_gText.set(t);
  s_gText.tint(s_g.now > 6 ? RED : s_g.now > 4 ? AMBER : WHITE);
  s_dial.tick();
  s_tape.tick();
  s_h2.tick();
  s_qt.tick();
  s_warp.tick(dt);
  for (Ring &r : s_state) r.tick();
}

static void moveShields(lv_obj_t *ring) {
  bool whole = s_faces > 0;
  float lowest = 1, highest = 0;
  for (int i = 0; i < s_faces; i++) {
    whole &= min(s_face[i].now, s_face[i].target) >= 0.98f;
    lowest = min(lowest, s_face[i].now);
    highest = max(highest, s_face[i].now);
  }
  bool uneven = highest - lowest > (s_uneven ? 0.03f : 0.06f);
  if (whole != s_whole || uneven != s_uneven) {  // changes every side, not just the ones that moved
    s_whole = whole;
    s_uneven = uneven;
    lv_obj_invalidate(s_ring);
    lv_obj_invalidate(s_ring2);
  }
  lv_area_t a;
  lv_obj_get_coords(ring, &a);
  int r = lv_area_get_width(&a) / 2 - 4;
  for (int i = 0; i < s_faces; i++)
    if (s_face[i].step()) {
      float size = 360.0f / s_faces, mid = 270 + i * size;
      redrawArc(ring, (a.x1 + a.x2) / 2, (a.y1 + a.y2) / 2, r, r - 20, mid - size / 2, mid + size / 2);
    }
}

static void animateNumbers(Text &speed, Text &g, Text &height, const char *unit) {
  char t[24];
  s_dial.speed.step(0.25f, 0.3f);
  snprintf(t, sizeof t, "%.0f%s", fabsf(s_dial.speed.now), unit);
  speed.set(t);
  snprintf(t, sizeof t, "%.1f", fabsf(s_g.now));
  g.set(t);
  g.tint(s_g.now > 6 ? RED : s_g.now > 4 ? AMBER : WHITE);
  altitude(t, sizeof t);
  height.set(s_away ? "IN SPACE" : t);
  height.tint(s_away ? MUTED : WHITE);
}

static void animateShip(float dt) {
  moveShields(s_ring);
  lv_area_t a;
  lv_obj_get_coords(s_ring, &a);
  s_fade.step(0.12f, 0.02f);
  float f = s_fade.now * (s_aboard ? 1 : 0.35f);  // dimmed when you are out of the seat
  tint(s_part[P_HULL], s_hit ? 0xFF5A50 : HULL, (lv_opa_t)(f * 255));
  tint(s_part[P_LIGHTS], 0xFFECAA, s_lightsOn ? (lv_opa_t)(f * 255) : LV_OPA_TRANSP);
  static bool odd;
  odd = !odd;
  if (odd) return;
  static float flicker;
  flicker += dt * 2 * (6 + 14 * s_thrust);
  float glow = s_enginesOn ? 0.62f + 0.25f * s_thrust + 0.13f * sinf(flicker) : 0;
  lv_opa_t opa = (lv_opa_t)(constrain(glow * f, 0.0f, 1.0f) * 255);
  if (opa == lv_obj_get_style_image_opa(s_part[P_FLAMES], LV_PART_MAIN)) return;
  lv_obj_enable_style_refresh(false);  // repaint only the flames, not the whole layer
  lv_obj_set_style_image_opa(s_part[P_FLAMES], opa, 0);
  lv_obj_enable_style_refresh(true);
  int x = a.x1 + (RING - SHIP_SIZE) / 2, y = a.y1 + (RING - SHIP_SIZE) / 2;
  for (int i = 0; i < s_flames; i++) {
    lv_area_t box = {x + s_flame[i].x1, y + s_flame[i].y1, x + s_flame[i].x2, y + s_flame[i].y2};
    lv_obj_invalidate_area(s_ring, &box);
  }
}

static void animatePilot(float dt) {
  static uint32_t beatAt;
  s_ecg.tick(dt);
  if (s_ecg.pulse) beatAt = millis();
  s_heart.tint(!s_ecg.alive ? DIM : millis() - beatAt < 160 ? RED : 0x7A2A2A);
  for (Ring &r : s_vital) r.tick();
}

// The old DVD player's screen saver, with ships. It is there for a reason: a still picture for hours marks an LCD.
// The PC sends the next ship ahead of time, so that it is there when a wall is hit. Without the PC the last one stays.
static const int IDLE_SIZE = SHIP_SIZE / 2, NAME_H = 114;
static lv_image_dsc_t s_idleShip[2];
static lv_obj_t *s_idlePart;
static volatile bool s_idleReady;  // [1 - s_idleShown] holds the next one
static int s_idleShown = -1;

void uiIdleShip() {
  int next = s_idleShown == 0;
  if (s_idleReady || !uiShipBuffer()) return;
  lv_image_dsc_t &d = s_idleShip[next];
  uint8_t *to = (uint8_t *)d.data;
  if (!to) to = (uint8_t *)heap_caps_malloc(IDLE_SIZE * IDLE_SIZE, MALLOC_CAP_SPIRAM);
  if (!to) return;
  d.data = to;
  const uint8_t *hull = uiShipBuffer(), *glow = hull + SHIP_SIZE * SHIP_SIZE;
  auto at = [&](int x, int y) {
    int i = y * 2 * SHIP_SIZE + x * 2, j = i + SHIP_SIZE;
    return max((hull[i] + hull[i + 1] + hull[j] + hull[j + 1]) / 4, (glow[i] + glow[i + 1] + glow[j] + glow[j + 1]) / 4);
  };
  int x1 = IDLE_SIZE, y1 = IDLE_SIZE, x2 = -1, y2 = -1;  // cut to the ship, so that the ship itself touches the wall
  for (int y = 0; y < IDLE_SIZE; y++)
    for (int x = 0; x < IDLE_SIZE; x++)
      if (at(x, y) > 40) x1 = min(x1, x), x2 = max(x2, x), y1 = min(y1, y), y2 = max(y2, y);
  if (x2 < x1) return;
  int w = x2 - x1 + 1, h = y2 - y1 + 1;
  for (int y = 0; y < h; y++)
    for (int x = 0; x < w; x++) to[y * w + x] = at(x1 + x, y1 + y);
  d.header.magic = LV_IMAGE_HEADER_MAGIC;
  d.header.cf = LV_COLOR_FORMAT_A8;
  d.header.w = d.header.stride = w;
  d.header.h = h;
  d.data_size = w * h;
  s_idleReady = true;
}

static void nextShip() {
  s_idleShown = s_idleShown == 0;
  const lv_image_dsc_t &d = s_idleShip[s_idleShown];
  lv_image_set_src(s_idlePart, &d);
  s_idleReady = false;
}

static void idleSize() {  // as wide as the widest thing in it, so that something touches the wall
  lv_point_t name, text;
  lv_text_get_size(&name, "SC COCKPIT", &ox30, 14, 0, LV_COORD_MAX, LV_TEXT_FLAG_NONE);
  lv_text_get_size(&text, s_offlineText.last.c_str(), &ox16, 0, 0, LV_COORD_MAX, LV_TEXT_FLAG_NONE);
  int w = max(name.x, text.x), h = NAME_H;
  if (s_idleShown >= 0) w = max(w, (int)s_idleShip[s_idleShown].header.w), h += s_idleShip[s_idleShown].header.h + 10;
  if (w != lv_obj_get_width(s_logo) || h != lv_obj_get_height(s_logo)) lv_obj_set_size(s_logo, w, h);
}

static void bounce(float dt) {
  static const uint32_t PAINT[] = {0x3FD0E6, GREEN, AMBER, 0xB58CFF, 0xFF7AC0, 0x5C9BFF};
  static float x = 340, y = 180, vx = 60, vy = 60;
  static uint8_t paint;
  static uint32_t asked;
  if (!s_idleReady && millis() - asked > 3000) { asked = millis(); press("@bounce"); }
  if (lv_display_get_inactive_time(nullptr) < 3000) return;  // touched: hold still, so the gear is easy to hit
  lv_obj_update_layout(s_logo);
  float right = 1024 - lv_obj_get_width(s_logo), bottom = 600 - lv_obj_get_height(s_logo);
  x += vx * dt;
  y += vy * dt;
  bool hit = x <= 0 || x >= right || y <= 0 || y >= bottom;
  if (x <= 0) vx = fabsf(vx); else if (x >= right) vx = -fabsf(vx);
  if (y <= 0) vy = fabsf(vy); else if (y >= bottom) vy = -fabsf(vy);
  x = constrain(x, 0.0f, right);
  y = constrain(y, 0.0f, bottom);
  if (hit || s_idleShown < 0) {
    if (hit) paint = (paint + 1) % 6;
    if (s_idleReady) {
      int w = lv_obj_get_width(s_logo), h = lv_obj_get_height(s_logo);
      bool top = y <= 0;
      nextShip();
      idleSize();
      lv_obj_update_layout(s_logo);
      x += (w - lv_obj_get_width(s_logo)) / 2.0f;
      if (!top) y += h - lv_obj_get_height(s_logo);  // the name stays where it is
      x = constrain(x, 0.0f, 1024.0f - lv_obj_get_width(s_logo));
      y = constrain(y, 0.0f, 600.0f - lv_obj_get_height(s_logo));
    }
    lv_obj_set_style_text_color(s_logoName, C(PAINT[paint]), 0);
    lv_obj_set_style_image_recolor(s_idlePart, C(PAINT[paint]), 0);
  }
  lv_obj_set_pos(s_logo, (int)x, (int)y);
}

static void animate(lv_timer_t *) {  // 30 times a second
  static uint32_t last;
  uint32_t now = millis();
  float dt = min((now - last) / 1000.0f, 0.2f);
  last = now;
  for (BatteryPill &p : s_pill) p.tick();
  if (!uiOnline()) {
    s_space.tick(dt);
    bounce(dt);
    return;
  }
  s_alt.step(0.25f, 0.2f);
  s_g.step(0.3f, 0.02f);
  if (s_current == 0) animateFlight(dt);
  else if (s_current == 1) animateShip(dt);
  else if (s_current == 2) animatePilot(dt);
  else if (s_current == COMBAT) {
    moveShields(s_ring2);
    animateNumbers(s_speed2, s_g2, s_alt2, "");
    s_unit2.set(s_dial.unit.empty() ? "m/s" : s_dial.unit.c_str());
  } else if (s_current == JOB) animateNumbers(s_tile[0], s_tile[2], s_tile[1], s_dial.unit.empty() ? " m/s" : "k km/s");
}

static void slowTick(lv_timer_t *) {  // 4 times a second
  static uint8_t n;
  n++;
  buttonsDisarm(true);
  if (s_sternAt && millis() - s_sternAt > 3000) sternDisarm();
  for (auto &set : s_lamp)
    for (Lamp &l : set) l.blink(n & 1);
  if (s_alertLevel > 4) lv_obj_set_style_bg_color(s_alert, C(n & 1 ? 0xB51D1D : 0x7A1414), 0);
  bool lit = s_bannerFlash && (n & 1);
  static bool wasLit;
  if (lit != wasLit) lv_obj_set_style_bg_color(s_banner, C(lit ? 0xB51D1D : s_bannerRed ? 0x7A1414 : 0x3A2A08), 0);
  wasLit = lit;
  if (s_toastAt && millis() - s_toastAt > s_toastFor) {
    s_toastAt = 0;
    hide(s_toast, true);
  }
  if (!s_away) s_altGraph.push(s_alt.target);
  s_gGraph.push(fabsf(s_g.target));
  if (n % 4 == 0) uiBoomTick();
  if (n % 40 == 0 && s_madeNow >= 0) s_money.push(s_madeNow);  // every 10 s: about 20 minutes across
  if (s_conEnds >= 0) {
    int left = max(0, s_conEnds - (int)((millis() - s_conEndsAt) / 1000));
    char t[16];
    if (left >= 3600) snprintf(t, sizeof t, "%d:%02d:%02d", left / 3600, left / 60 % 60, left % 60);
    else snprintf(t, sizeof t, "%d:%02d", left / 60, left % 60);
    s_conClock.set(t);
    s_conClock.tint(left < 300 ? RED : left < 900 ? AMBER : TEXT);
  } else s_conClock.set("");
}

void uiBegin(PressHandler onPress, const char *version) {
  buttonsBegin(onPress);
  lv_style_init(&g_accentText);
  lv_style_set_text_color(&g_accentText, C(g_accent));
  lv_obj_t *scr = s_online = lv_screen_active();
  lv_obj_set_style_bg_color(scr, C(BG), 0);
  lv_obj_set_style_bg_opa(scr, LV_OPA_COVER, 0);
  lv_obj_remove_flag(scr, LV_OBJ_FLAG_SCROLLABLE);
  buildTop(scr);
  for (lv_obj_t *&p : s_page) p = box(scr, 0, TOP_H, 1024, PAGE_H, BG);
  buildFlight(s_page[0]);
  buildShip(s_page[1]);
  buildPilot(s_page[2]);
  buildCombat(s_page[COMBAT]);
  buildJob(s_page[JOB]);
  s_tabs = box(s_page[3], 0, 0, 168, PAGE_H, PANEL);
  s_grid = box(s_page[3], 168, 0, 856, PAGE_H, BG);
  scrollable(s_tabs);
  scrollable(s_grid);
  lv_obj_add_event_cb(scr, onSwipe, LV_EVENT_GESTURE, nullptr);

  s_toast = box(lv_layer_top(), 104, 4, 460, 40, 0x0B1115, 4);  // over the ship and place, never over the tabs or flight data
  border(s_toast, LINE);
  lv_obj_remove_flag(s_toast, LV_OBJ_FLAG_CLICKABLE);  // a tap reaches what is under it
  s_toastText.o = label(s_toast, 8, 10, 444, &ox16, TEXT, "", LV_TEXT_ALIGN_CENTER);
  hide(s_toast, true);

  s_offline = box(nullptr, 0, 0, 1024, 600, 0x020406);
  s_space.make(s_offline, 0, 0, 1024, 600, 90, 600, false);
  s_space.speed.now = s_space.speed.target = 0.35f;
  s_logo = box(s_offline, 340, 180, 300, 114, 0);
  lv_obj_set_style_bg_opa(s_logo, LV_OPA_TRANSP, 0);
  lv_obj_add_event_cb(s_logo, openSettings, LV_EVENT_CLICKED, nullptr);  // all of it: a moving gear alone is easy to miss
  s_logoName = label(s_logo, 0, 0, 0, &ox30, 0, "SC COCKPIT", LV_TEXT_ALIGN_CENTER);
  s_idlePart = lv_image_create(s_logo);
  lv_obj_align(s_idlePart, LV_ALIGN_TOP_MID, 0, 0);
  lv_obj_set_style_image_recolor(s_idlePart, C(0x3FD0E6), 0);
  lv_obj_set_style_image_recolor_opa(s_idlePart, LV_OPA_COVER, 0);
  lv_obj_align(s_logoName, LV_ALIGN_BOTTOM_MID, 0, -84);
  lv_obj_set_style_text_letter_space(s_logoName, 14, 0);
  s_offlineText.o = label(s_logo, 0, 46, 0, &ox16, MUTED, "", LV_TEXT_ALIGN_CENTER);
  lv_obj_align(s_offlineText.o, LV_ALIGN_BOTTOM_MID, 0, -48);
  gear(s_logo, 0, 74, s_pill[1]);
  lv_obj_align(lv_obj_get_parent(s_pill[1].o), LV_ALIGN_BOTTOM_MID, 0, 0);
  uiMoneyBegin(s_page[2]);
  uiSpotsBegin(s_online);
  uiBoomBegin(s_online);
  uiSettingsBegin(version);

  uiActionsEnd();
  uiPage(0);
  lv_timer_create(animate, 33, nullptr);
  lv_timer_create(slowTick, 250, nullptr);
}
