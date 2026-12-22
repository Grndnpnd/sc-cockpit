#include "ui.h"

#include <Arduino.h>
#include <esp_heap_caps.h>
#include <lvgl.h>

#include <vector>

#include "widgets.h"

static const int TOP_H = 48, PAGE_H = 600 - TOP_H, PAGES = 4;
static const int FLIGHT_N = 16, SHIP_N = 10, PILOT_N = 6, TOOL_N = 12;

static lv_obj_t *s_page[PAGES], *s_nav[PAGES], *s_dot, *s_toast, *s_offline;
static int s_current = -1;
static uint32_t s_toastAt;
static Text s_link, s_ship, s_maker, s_place, s_path, s_uec, s_toastText, s_offlineText;
static Button s_flightBtn[FLIGHT_N], s_shipBtn[SHIP_N], s_toolBtn[TOOL_N], s_pilotBtn[PILOT_N], s_limitDown, s_limitUp, s_mode, s_resetG;

// flight
static Dial s_dial;
static Tape s_tape;
static Tank s_h2, s_qt;
static Graph s_altGraph, s_gGraph;
static Glide s_alt, s_g;
static Text s_altTitle, s_altText, s_vsText, s_vsIcon, s_gText, s_gPeak, s_qtState, s_qtDest, s_qtEta;
static Warp s_warp, s_space;
static Slider s_engage;
static Lamp s_lamp[2][10];
// ship
static lv_obj_t *s_ring, *s_part[3], *s_badge[3];
static Glide s_face[6];
static int s_faces;
static bool s_tools;  // mining or salvage buttons are standing in for the right-hand switches
static bool s_hit, s_enginesOn, s_lightsOn, s_aboard;
static float s_thrust;
static Text s_hull, s_guns, s_decoy, s_noise;
// pilot
static Ecg s_ecg;
static Text s_bpm, s_heart, s_name, s_conTitle, s_conStep, s_conGiver, s_conClock, s_balance, s_delta, s_event[5], s_env[6], s_envName[6];
static lv_obj_t *s_conBar, *s_conSeg[10];
static Ring s_vital[4];
static Graph s_money;
static double s_uecNow = -1, s_uecStart = -1;
static int s_conEnds = -1;
static uint32_t s_conEndsAt;

static const char *LAMP_NAMES[] = {"PWR", "WPN", "THR", "SHLD", "COOL", "QDRV", "RADR", "PROX", "HIT", "MISL"};

// ---------- pages ----------
void uiPage(int page) {
  if (page < 0 || page >= PAGES || page == s_current) return;
  buttonsDisarm();
  s_current = page;
  for (int i = 0; i < PAGES; i++) {
    hide(s_page[i], i != page);
    lv_obj_set_style_bg_color(s_nav[i], C(i == page ? 0x14323B : CELL), 0);
    lv_obj_set_style_border_color(s_nav[i], C(i == page ? g_accent : LINE), 0);
    lv_obj_set_style_text_color(s_nav[i], C(i == page ? WHITE : MUTED), 0);
  }
}

static void onSwipe(lv_event_t *) {
  lv_dir_t dir = lv_indev_get_gesture_dir(lv_indev_active());
  if (dir != LV_DIR_LEFT && dir != LV_DIR_RIGHT) return;
  lv_indev_wait_release(lv_indev_active());  // the swipe must not also press a button
  uiPage(constrain(s_current + (dir == LV_DIR_LEFT ? 1 : -1), 0, PAGES - 1));
}

static void buildTop(lv_obj_t *scr) {
  lv_obj_t *t = box(scr, 0, 0, 1024, TOP_H, PANEL);
  box(scr, 0, TOP_H - 1, 1024, 1, LINE);
  s_dot = box(t, 12, 19, 10, 10, RED, 5);
  s_link.o = label(t, 28, 16, 74, &ox14, MUTED, "starting");
  s_ship.o = label(t, 104, 5, 196, &ox20, 0, "No ship");
  s_maker.o = label(t, 104, 28, 196, &ox14, MUTED);
  s_place.o = label(t, 306, 5, 232, &ox20, TEXT);
  s_path.o = label(t, 306, 28, 232, &ox14, MUTED);
  s_uec.o = label(t, 540, 14, 116, &ox20, AMBER, "", LV_TEXT_ALIGN_RIGHT);
  static const char *NAMES[] = {"FLIGHT", "SHIP", "PILOT", "ALL"}, *ICONS[] = {IC_SPEED, IC_ENGINE, IC_PERSON, IC_TUNE};
  for (int i = 0; i < PAGES; i++) {
    lv_obj_t *b = s_nav[i] = box(t, 668 + i * 89, 4, 85, 40, CELL, 4);
    border(b, LINE);
    lv_obj_set_ext_click_area(b, 4);
    lv_obj_t *ic = lv_label_create(b), *l = lv_label_create(b);  // both take their colour from the button
    lv_obj_set_style_text_font(ic, &ic20, 0);
    lv_label_set_text(ic, ICONS[i]);
    lv_obj_align(ic, LV_ALIGN_LEFT_MID, 6, 0);
    lv_obj_set_style_text_font(l, &ox14, 0);
    lv_label_set_text(l, NAMES[i]);
    lv_obj_align(l, LV_ALIGN_LEFT_MID, 30, 0);
    lv_obj_add_event_cb(b, [](lv_event_t *e) { uiPage((int)(intptr_t)lv_event_get_user_data(e)); }, LV_EVENT_CLICKED,
                        (void *)(intptr_t)i);
  }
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
  s_limitDown.make(p, 312, 342, 92, 50, LOOK_TEXT);
  s_limitDown.assign("v_ifcs_speed_limiter_down", "LIMIT -", FLAG_HOLD, "");
  s_limitUp.make(p, 620, 342, 92, 50, LOOK_TEXT);
  s_limitUp.assign("v_ifcs_speed_limiter_up", "LIMIT +", FLAG_HOLD, "");
  s_mode.make(p, 452, 336, 120, 50, LOOK_TEXT);
  lv_obj_set_style_text_font(s_mode.text, &ox20, 0);
  s_mode.assign("v_master_mode_cycle", "SCM", 0, "");

  lv_obj_t *q = card(p, 724, 8, 292, 312, "QUANTUM");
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
  lv_obj_get_coords(s_ring, &a);
  int cx = (a.x1 + a.x2) / 2, cy = (a.y1 + a.y2) / 2;
  int r = RING / 2 - 4, n = max(1, s_faces);
  float size = 360.0f / n, gap = n > 1 ? 5 : 0;
  // The API does not say which face is which: drawn front first, then clockwise.
  for (int i = 0; i < n; i++) {
    float f = i < s_faces ? s_face[i].now : 0, mid = 270 + i * size, half = (size - gap) / 2;
    arc(l, cx, cy, r, 14, mid - half, mid + half - 0.1f, s_hit ? 0x4A1010 : TRACK, LV_OPA_COVER);
    uint32_t c = s_hit ? RED : levelColor(f);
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

static void onPart(lv_event_t *e) { press((const char *)lv_event_get_user_data(e)); }

static void zone(lv_obj_t *p, int x, int y, int w, int h, const char *action) {
  lv_obj_t *z = box(p, x, y, w, h, WHITE, 14);
  lv_obj_set_style_bg_opa(z, LV_OPA_TRANSP, 0);
  lv_obj_set_style_bg_opa(z, LV_OPA_20, LV_STATE_PRESSED);
  lv_obj_add_event_cb(z, onPart, LV_EVENT_CLICKED, (void *)action);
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
  lv_obj_add_event_cb(b, onPart, LV_EVENT_CLICKED, (void *)action);
  return b;
}

static void light(lv_obj_t *b, uint32_t color) {
  if (lv_color_eq(lv_obj_get_style_text_color(b, LV_PART_MAIN), C(color))) return;
  lv_obj_set_style_text_color(b, C(color), 0);
  lv_obj_set_style_border_color(b, C(color), 0);
}

static Text corner(lv_obj_t *p, int x, int y, const char *name, lv_text_align_t align) {
  label(p, x, y, 110, &ox14, MUTED, name, align);
  Text t;
  t.o = label(p, x, y + 17, 110, &ox30, WHITE, "-", align);
  return t;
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
  zone(s_ring, 120, 390, 300, 106, "v_power_toggle_thrusters");
  s_badge[0] = badge(s_ring, 176, IC_GUN, "v_power_toggle_weapons");
  s_badge[1] = badge(s_ring, 249, IC_DOOR, "v_toggle_all_doors");
  s_badge[2] = badge(s_ring, 322, IC_GEAR, "v_toggle_landing_system");

  s_decoy = corner(p, 232, 8, "DECOYS", LV_TEXT_ALIGN_LEFT);
  s_noise = corner(p, 682, 8, "NOISE", LV_TEXT_ALIGN_RIGHT);
  s_hull = corner(p, 232, 490, "HULL", LV_TEXT_ALIGN_LEFT);
  s_guns = corner(p, 682, 490, "GUNS READY", LV_TEXT_ALIGN_RIGHT);
  for (int i = 0; i < SHIP_N; i++) s_shipBtn[i].make(p, i < 5 ? 8 : 804, 8 + (i % 5) * 88, 212, 80, LOOK_SWITCH);
  for (int i = 0; i < TOOL_N; i++) {
    s_toolBtn[i].make(p, 804 + (i % 2) * 108, 8 + (i / 2) * 73, 104, 67, LOOK_ICON);
    hide(s_toolBtn[i].o, true);
  }
  for (int i = 0; i < 10; i++) {  // warning lights under the switches: three, then two
    int k = i % 5, x0 = i < 5 ? 8 : 804;
    s_lamp[1][i].make(p, x0 + (k < 3 ? k * 72 : (k - 3) * 108), 450 + (k / 3) * 48, k < 3 ? 68 : 104, 44, LAMP_NAMES[i]);
  }
}

// ---------- PILOT ----------
static void buildPilot(lv_obj_t *p) {
  lv_obj_t *h = card(p, 8, 8, 560, 190);
  s_name.o = label(h, 12, 9, 300, &ox14, MUTED, "PILOT");
  s_heart.o = label(h, 416, 14, 36, &ic34, DIM, IC_HEART);
  s_bpm.o = label(h, 454, 15, 60, &ox30, WHITE, "-", LV_TEXT_ALIGN_RIGHT);
  label(h, 519, 27, 0, &ox14, MUTED, "BPM");
  s_ecg.make(h, 10, 56, 540, 124);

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

  lv_obj_t *m = card(p, 576, 206, 440, 150, "AUEC THIS SESSION");
  s_balance.o = label(m, 12, 30, 230, &ox30, AMBER, "-");
  s_delta.o = label(m, 246, 38, 182, &ox20, MUTED, "", LV_TEXT_ALIGN_RIGHT);
  s_money.color = AMBER;
  s_money.minSpan = 1000;
  s_money.make(m, 10, 74, 420, 66);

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
  if (!known) s_tab = s_cats.empty() ? "" : s_cats[0].name;
  paintTabs();
  drawGrid();
}

void uiButtons(const char *page, JsonArrayConst list) {
  buttonsDisarm();  // a button waiting for its second tap must not become another one
  Button *b = *page == 'f' ? s_flightBtn : *page == 's' ? s_shipBtn : *page == 't' ? s_toolBtn : s_pilotBtn;
  int n = *page == 'f' ? FLIGHT_N : *page == 's' ? SHIP_N : *page == 't' ? TOOL_N : PILOT_N, i = 0;
  for (JsonArrayConst a : list)
    if (i < n) b[i++].assign(a[0] | "", a[1] | "", a[2] | 0, a[3] | "");
  for (; i < n; i++) b[i].assign("", "", 0, "");
  if (*page == 't') s_tools = list.size() > 0;
  for (i = SHIP_N / 2; i < SHIP_N; i++) hide(s_shipBtn[i].o, s_tools || s_shipBtn[i].name.empty());
}

// ---------- live values ----------
static void setAccent(uint32_t c) {
  if (c == g_accent) return;
  g_accent = c;
  lv_style_set_text_color(&g_accentText, C(c));
  lv_obj_report_style_change(&g_accentText);
  int page = s_current;
  s_current = -1;
  uiPage(page);
  paintTabs();
  lv_obj_invalidate(lv_screen_active());
}

static void setContract(JsonObjectConst s) {
  s_conTitle.set(s["ct"] | "No tracked contract");
  s_conStep.set(s["co"] | "");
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

static void setFlight(JsonObjectConst s, bool ship) {
  char t[32];
  const char *mm = s["mm"] | "-";
  if (s_mode.title != mm) {
    s_mode.title = mm;
    lv_label_set_text(s_mode.text, mm);
  }
  s_dial.speed.target = s["sp"] | 0.0f;
  s_dial.boost.target = s["br"] | 0.0f;
  s_dial.boosting = s["bx"] | 0;
  s_tape.target = s["hd"] | 0.0f;
  s_h2.set(s["h2"] | -1.0f);
  s_qt.set(s["qf"] | -1.0f);
  s_altTitle.set((s["ar"] | 0) ? "RADAR ALTITUDE" : "ALTITUDE");
  s_alt.target = s["al"] | 0.0f;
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
  s_engage.text.set(traveling ? "SLIDE TO DROP OUT" : "SLIDE TO ENGAGE");
}

static void setShip(JsonObjectConst s, bool ship) {
  char t[16];
  JsonArrayConst sf = s["sf"], an = s["an"], sx = s["sx"];  // sx: engines, lights, guns, doors, gear
  s_faces = min<int>(sf.size(), 6);
  for (int i = 0; i < s_faces; i++) s_face[i].target = sf[i] | 0.0f;
  bool hit = ((an[8] | 0) & 3) > 1;
  if (hit != s_hit) {
    s_hit = hit;
    lv_obj_invalidate(s_ring);
  }
  s_enginesOn = sx[0] | 0;
  s_thrust = s_dial.boosting ? 1 : constrain(s_dial.speed.target / max(s_dial.top.target, 1.0f), 0.0f, 1.0f);
  int guns = sx[2] | 0, doors = sx[3] | 0, gear = sx[4] | 0;
  s_lightsOn = sx[1] | 0;
  s_aboard = ship;
  light(s_badge[0], guns == 2 ? AMBER : guns == 1 ? TEXT : 0x4A6270);
  light(s_badge[1], doors ? AMBER : 0x4A6270);
  light(s_badge[2], gear == 1 ? GREEN : gear == 2 ? AMBER : 0x4A6270);
  float hull = s["hu"] | 0.0f;
  snprintf(t, sizeof t, "%.0f%%", hull * 100);
  s_hull.set(ship ? t : "-");
  s_hull.tint(!ship ? DIM : hull < 0.3f ? RED : hull < 0.6f ? AMBER : WHITE);
  s_guns.set(s["gu"] | "-");
  s_decoy.set(s["cd"] | "-");
  s_noise.set(s["cn"] | "-");
}

static void setPilot(JsonObjectConst s) {
  char t[16];
  s_name.set(s["pn"] | "PILOT");
  s_ecg.bpm = s["hr"] | 0.0f;
  s_ecg.alive = s_ecg.bpm > 1;
  snprintf(t, sizeof t, "%.0f", s_ecg.bpm);
  s_bpm.set(s_ecg.alive ? t : "-");
  static const char *KEYS[] = {"hp", "o2", "fo", "dr"};
  for (int i = 0; i < 4; i++) {
    JsonArrayConst v = s[KEYS[i]];
    s_vital[i].set(v[0] | 0.0f, v[1] | "-");
  }
  setContract(s);
  double uec = s["un"] | -1.0;
  if (uec >= 0 && uec != s_uecNow) {
    if (s_uecStart < 0) s_uecStart = uec;
    s_uecNow = uec;
    s_money.push(uec);
    double d = uec - s_uecStart;
    s_delta.tint(d > 0 ? GREEN : d < 0 ? RED : MUTED);
  }
  s_balance.set(s["ue"] | "-");
  s_delta.set(s["ud"] | "");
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

void uiState(JsonObjectConst s) {
  hide(s_offline, true);
  setAccent(s["ac"] | 0x3FD0E6);
  static int linkLevel = -1, seat = -1;
  int lc = s["lc"] | 0;
  if (lc != linkLevel) {
    linkLevel = lc;
    lv_obj_set_style_bg_color(s_dot, C(lc == 2 ? GREEN : lc == 1 ? AMBER : RED), 0);
  }
  s_link.set(s["ln"] | "");
  s_ship.set(s["sh"] | "");
  s_maker.set(s["mk"] | "");
  s_place.set(s["lo"] | "");
  s_path.set(s["lp"] | "");
  s_uec.set(s["ue"] | "");

  // Sitting down brings up Flight, getting up brings up Pilot. The All page is left alone.
  bool ship = s["v"] | 0, actor = s["a"] | 0;
  if (seat >= 0 && ship != (seat == 1) && s_current != 3 && actor) uiPage(ship ? 0 : 2);
  seat = ship;

  JsonArrayConst an = s["an"], fl = s["ql"], wl = s["wl"], tl = s["tl"];
  for (int i = 0; i < 10; i++)
    for (auto &set : s_lamp) set[i].set(an[i] | 0);
  for (int i = 0; i < FLIGHT_N; i++) s_flightBtn[i].lamp(fl[i] | 0);
  for (int i = 0; i < SHIP_N; i++) s_shipBtn[i].lamp(wl[i] | 0);
  for (int i = 0; i < TOOL_N; i++) s_toolBtn[i].lamp(tl[i] | 0);
  setFlight(s, ship);
  setShip(s, ship);
  setPilot(s);
}


void uiResult(bool ok, const char *text) {
  s_toastText.set(text);
  s_toastText.tint(ok ? GREEN : RED);
  lv_obj_set_style_border_color(s_toast, C(ok ? 0x1D4A2E : RED), 0);
  hide(s_toast, false);
  s_toastAt = millis();
}

void uiOffline(const char *why) {
  s_offlineText.set(why);
  hide(s_offline, false);
}

// ---------- motion ----------
static void animateFlight(float dt) {
  char t[24];
  float alt = fabsf(s_alt.now);
  if (alt >= 100000) snprintf(t, sizeof t, "%.0f km", s_alt.now / 1000);
  else if (alt >= 10000) snprintf(t, sizeof t, "%.1f km", s_alt.now / 1000);
  else snprintf(t, sizeof t, "%.0f m", s_alt.now);
  s_altText.set(t);
  snprintf(t, sizeof t, "%.1f", fabsf(s_g.now));
  s_gText.set(t);
  s_gText.tint(s_g.now > 6 ? RED : s_g.now > 4 ? AMBER : WHITE);
  s_dial.tick();
  s_tape.tick();
  s_h2.tick();
  s_qt.tick();
  s_warp.tick(dt);
}

static void animateShip(float dt) {
  lv_area_t a;
  lv_obj_get_coords(s_ring, &a);
  for (int i = 0; i < s_faces; i++)
    if (s_face[i].step()) {
      float size = 360.0f / s_faces, mid = 270 + i * size;
      redrawArc(s_ring, (a.x1 + a.x2) / 2, (a.y1 + a.y2) / 2, RING / 2 - 4, RING / 2 - 24, mid - size / 2, mid + size / 2);
    }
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

static void animate(lv_timer_t *) {  // 30 times a second
  static uint32_t last;
  uint32_t now = millis();
  float dt = min((now - last) / 1000.0f, 0.2f);
  last = now;
  if (!lv_obj_has_flag(s_offline, LV_OBJ_FLAG_HIDDEN)) {
    s_space.tick(dt);
    return;
  }
  s_alt.step(0.25f, 0.2f);
  s_g.step(0.3f, 0.02f);
  if (s_current == 0) animateFlight(dt);
  else if (s_current == 1) animateShip(dt);
  else if (s_current == 2) animatePilot(dt);
}

static void slowTick(lv_timer_t *) {  // 4 times a second
  static uint8_t n;
  n++;
  buttonsDisarm(true);
  for (auto &set : s_lamp)
    for (Lamp &l : set) l.blink(n & 1);
  if (s_toastAt && millis() - s_toastAt > 2000) {
    s_toastAt = 0;
    hide(s_toast, true);
  }
  s_altGraph.push(s_alt.target);
  s_gGraph.push(fabsf(s_g.target));
  if (n % 40 == 0 && s_uecNow >= 0) s_money.push(s_uecNow);  // every 10 s: about 20 minutes across
  if (s_conEnds >= 0) {
    int left = max(0, s_conEnds - (int)((millis() - s_conEndsAt) / 1000));
    char t[16];
    if (left >= 3600) snprintf(t, sizeof t, "%d:%02d:%02d", left / 3600, left / 60 % 60, left % 60);
    else snprintf(t, sizeof t, "%d:%02d", left / 60, left % 60);
    s_conClock.set(t);
    s_conClock.tint(left < 300 ? RED : left < 900 ? AMBER : TEXT);
  } else s_conClock.set("");
}

void uiBegin(PressHandler onPress) {
  buttonsBegin(onPress);
  lv_style_init(&g_accentText);
  lv_style_set_text_color(&g_accentText, C(g_accent));
  lv_obj_t *scr = lv_screen_active();
  lv_obj_set_style_bg_color(scr, C(BG), 0);
  lv_obj_set_style_bg_opa(scr, LV_OPA_COVER, 0);
  lv_obj_remove_flag(scr, LV_OBJ_FLAG_SCROLLABLE);
  buildTop(scr);
  for (lv_obj_t *&p : s_page) p = box(scr, 0, TOP_H, 1024, PAGE_H, BG);
  buildFlight(s_page[0]);
  buildShip(s_page[1]);
  buildPilot(s_page[2]);
  s_tabs = box(s_page[3], 0, 0, 168, PAGE_H, PANEL);
  s_grid = box(s_page[3], 168, 0, 856, PAGE_H, BG);
  scrollable(s_tabs);
  scrollable(s_grid);
  lv_obj_add_event_cb(scr, onSwipe, LV_EVENT_GESTURE, nullptr);

  s_toast = box(lv_layer_top(), 300, 4, 360, 40, 0x0B1115, 4);  // over the location, never over flight data
  border(s_toast, LINE);
  s_toastText.o = label(s_toast, 8, 10, 344, &ox16, TEXT, "", LV_TEXT_ALIGN_CENTER);
  hide(s_toast, true);

  s_offline = box(lv_layer_top(), 0, 0, 1024, 600, 0x020406);
  s_space.make(s_offline, 0, 0, 1024, 600, 90, 600, false);
  s_space.speed.now = s_space.speed.target = 0.35f;
  lv_obj_t *t = label(s_offline, 0, 262, 1024, &ox30, 0, "SC COCKPIT", LV_TEXT_ALIGN_CENTER);
  lv_obj_set_style_text_letter_space(t, 14, 0);
  s_offlineText.o = label(s_offline, 0, 312, 1024, &ox16, MUTED, "", LV_TEXT_ALIGN_CENTER);

  uiActionsEnd();
  uiPage(0);
  lv_timer_create(animate, 33, nullptr);
  lv_timer_create(slowTick, 250, nullptr);
}
