#include "widgets.h"

#include <math.h>

#include "battery.h"
#include "sound.h"

uint32_t g_accent = 0x3FD0E6;
lv_style_t g_accentText;

// ---------- basics ----------
lv_obj_t *box(lv_obj_t *parent, int x, int y, int w, int h, uint32_t bg, int radius) {
  lv_obj_t *o = lv_obj_create(parent);
  lv_obj_remove_style_all(o);
  lv_obj_set_pos(o, x, y);
  lv_obj_set_size(o, w, h);
  lv_obj_set_style_bg_color(o, C(bg), 0);
  lv_obj_set_style_bg_opa(o, LV_OPA_COVER, 0);
  lv_obj_set_style_radius(o, radius, 0);
  lv_obj_remove_flag(o, LV_OBJ_FLAG_SCROLLABLE);
  return o;
}

static lv_obj_t *canvasBox(lv_obj_t *parent, int x, int y, int w, int h, lv_event_cb_t draw, void *self) {
  lv_obj_t *o = box(parent, x, y, w, h, 0);
  lv_obj_set_style_bg_opa(o, LV_OPA_TRANSP, 0);
  lv_obj_remove_flag(o, LV_OBJ_FLAG_CLICKABLE);
  lv_obj_add_event_cb(o, draw, LV_EVENT_DRAW_MAIN, self);
  return o;
}

void border(lv_obj_t *o, uint32_t color, int width) {
  lv_obj_set_style_border_color(o, C(color), 0);
  lv_obj_set_style_border_width(o, width, 0);
}

static void line(lv_layer_t *l, float x1, float y1, float x2, float y2, uint32_t color, int width = 1, lv_opa_t opa = LV_OPA_COVER) {
  lv_draw_line_dsc_t d;
  lv_draw_line_dsc_init(&d);
  d.color = C(color); d.width = width; d.opa = opa;
  d.p1.x = x1; d.p1.y = y1; d.p2.x = x2; d.p2.y = y2;
  lv_draw_line(l, &d);
}

static void fill(lv_layer_t *l, int x1, int y1, int x2, int y2, uint32_t color, lv_opa_t opa = LV_OPA_COVER, int radius = 0) {
  if (x2 < x1 || y2 < y1) return;
  lv_draw_rect_dsc_t d;
  lv_draw_rect_dsc_init(&d);
  d.bg_color = C(color); d.bg_opa = opa; d.radius = radius;
  lv_area_t a = {x1, y1, x2, y2};
  lv_draw_rect(l, &d, &a);
}

void arc(lv_layer_t *l, int cx, int cy, int r, int width, float from, float to, uint32_t color, lv_opa_t opa, bool rounded) {
  if (to - from < 0.5f) return;
  // LVGL works through a whole circle for every arc, however little of it is being repainted. So skip an arc when
  // the repainted area is entirely inside it, or beside the part of the circle it covers.
  const lv_area_t &clip = l->_clip_area;
  if (hypotf(max(abs(clip.x1 - cx), abs(clip.x2 - cx)), max(abs(clip.y1 - cy), abs(clip.y2 - cy))) < r - width - 1) return;
  lv_area_t covers;
  lv_draw_arc_get_area(cx, cy, r, from, to, width, rounded, &covers);
  lv_area_increase(&covers, 2, 2);
  if (covers.x1 > clip.x2 || covers.x2 < clip.x1 || covers.y1 > clip.y2 || covers.y2 < clip.y1) return;
  lv_draw_arc_dsc_t d;
  lv_draw_arc_dsc_init(&d);
  d.color = C(color); d.width = width; d.opa = opa; d.rounded = rounded;
  d.center.x = cx; d.center.y = cy; d.radius = r;
  d.start_angle = from; d.end_angle = to;
  lv_draw_arc(l, &d);
}

static void text(lv_layer_t *l, int cx, int cy, const lv_font_t *font, uint32_t color, const char *t) {
  lv_draw_label_dsc_t d;
  lv_draw_label_dsc_init(&d);
  d.font = font; d.color = C(color); d.text = t; d.text_local = 1; d.align = LV_TEXT_ALIGN_CENTER;
  int h = lv_font_get_line_height(font);
  lv_area_t a = {cx - 60, cy - h / 2, cx + 60, cy - h / 2 + h};
  lv_draw_label(l, &d, &a);
}

static void onCard(lv_event_t *e) {
  lv_layer_t *l = lv_event_get_layer(e);
  lv_area_t a;
  lv_obj_get_coords((lv_obj_t *)lv_event_get_target(e), &a);
  const int k = 14;
  line(l, a.x1, a.y1, a.x1 + k, a.y1, g_accent, 2); line(l, a.x1, a.y1, a.x1, a.y1 + k, g_accent, 2);
  line(l, a.x2 - k, a.y2, a.x2, a.y2, g_accent, 2); line(l, a.x2, a.y2 - k, a.x2, a.y2, g_accent, 2);
}

lv_obj_t *card(lv_obj_t *parent, int x, int y, int w, int h, const char *title) {
  lv_obj_t *o = box(parent, x, y, w, h, PANEL);
  border(o, LINE);
  lv_obj_add_event_cb(o, onCard, LV_EVENT_DRAW_POST, nullptr);
  if (title) {
    lv_obj_t *t = label(o, 12, 9, 0, &ox14, MUTED, title);
    lv_obj_set_style_text_letter_space(t, 2, 0);
  }
  return o;
}

lv_obj_t *label(lv_obj_t *parent, int x, int y, int w, const lv_font_t *font, uint32_t color, const char *t, lv_text_align_t align) {
  lv_obj_t *l = lv_label_create(parent);
  lv_obj_set_pos(l, x, y);
  if (w) {
    lv_obj_set_size(l, w, lv_font_get_line_height(font));
    lv_label_set_long_mode(l, LV_LABEL_LONG_MODE_DOTS);
  }
  lv_obj_set_style_text_font(l, font, 0);
  if (color) lv_obj_set_style_text_color(l, C(color), 0);
  else lv_obj_add_style(l, &g_accentText, 0);  // colour 0 means "the accent colour"
  lv_obj_set_style_text_align(l, align, 0);
  lv_label_set_text(l, t);
  return l;
}

void hide(lv_obj_t *o, bool hidden) {
  if (hidden) lv_obj_add_flag(o, LV_OBJ_FLAG_HIDDEN);
  else lv_obj_remove_flag(o, LV_OBJ_FLAG_HIDDEN);
}

uint32_t levelColor(float f) { return f < 0.15f ? RED : f < 0.3f ? AMBER : g_accent; }

void Text::set(const char *t) {
  if (!t) t = "";
  if (last == t) return;
  last = t;
  lv_label_set_text(o, t);
}

void Text::tint(uint32_t c) {
  if (c == color) return;
  color = c;
  lv_obj_set_style_text_color(o, C(c), 0);
}

void Lamp::make(lv_obj_t *parent, int x, int y, int w, int h, const char *name) {
  o = box(parent, x, y, w, h, CELL, 3);
  border(o, LINE);
  text.o = label(o, 0, 0, 0, &ox14, DIM, name);
  lv_obj_center(text.o);
}

void Lamp::paint(int s, bool lit) {
  int level = lit ? s & 3 : 0;
  static const uint32_t FG[] = {DIM, GREEN, AMBER, WHITE}, EDGE[] = {LINE, 0x1D4A2E, AMBER, RED}, FILL[] = {CELL, 0x0B1E14, 0x3A2A08, 0x7A1414};
  text.tint(FG[level]);
  lv_obj_set_style_border_color(o, C(EDGE[level]), 0);
  lv_obj_set_style_bg_color(o, C(FILL[level]), 0);
}

void Lamp::set(int s) {
  if (s == last) return;
  last = s;
  paint(s, true);
}

void Lamp::blink(bool lit) { if (last >= 4) paint(last, lit); }

// ---------- buttons ----------
static PressHandler s_onPress;
static Button *s_armed;

void buttonsBegin(PressHandler onPress) { s_onPress = onPress; }
void press(const char *action, uint32_t holdMs) { if (action && *action) s_onPress(action, holdMs); }

void buttonsDisarm(bool onlyIfOld) {
  if (!s_armed || (onlyIfOld && millis() - s_armed->armedAt < 3000)) return;
  lv_label_set_text(s_armed->text, s_armed->title.c_str());
  int was = s_armed->state;  // back to the colour of its light
  s_armed->state = -2;
  s_armed->lamp(max(was, 0));
  s_armed->state = was;
  if (s_armed->bright) lv_obj_set_style_bg_color(s_armed->o, C(s_armed->bright), 0), lv_obj_set_style_border_color(s_armed->o, C(WHITE), 0);
  s_armed = nullptr;
}

// Switching power, engines, shields or weapons on needs no second tap. It sends the action that can only switch them on, never the
// toggle, so an old light can not cut them.
const char *switchOn(const std::string &toggle) {
  return toggle == "v_power_toggle" ? "v_power_set_on" : toggle == "v_power_toggle_thrusters" ? "v_power_set_thrusters_on" :
         toggle == "v_power_toggle_shields" ? "v_power_set_shields_on" : toggle == "v_power_toggle_weapons" ? "v_power_set_weapons_on" : nullptr;
}

static void onButton(lv_event_t *e) {
  Button *b = (Button *)lv_event_get_user_data(e);
  if (lv_event_get_code(e) == LV_EVENT_PRESSED) { b->pressedAt = millis(); b->ignore = strayTouch(b); return; }
  if (b->name.empty()) return;
  if (b->ignore) { press(("@stray" + b->name).c_str()); return; }  // only told to the PC, which writes it down
  if ((b->state == 0 || b->state == 3) && s_armed != b && switchOn(b->name)) { buttonsDisarm(); press(switchOn(b->name)); return; }
  // Eject, self destruct, emergency exit and jettison need a second tap within 3 seconds.
  if ((b->flags & FLAG_DANGER) && s_armed != b) {
    buttonsDisarm();
    s_armed = b;
    b->armedAt = millis();
    soundPlay("arm");
    bool cut = b->flags & FLAG_QUIET;  // power, engines, shields, weapons: say that the next tap switches it off
    lv_label_set_text(b->text, b->look == LOOK_ICON ? cut ? "SWITCH OFF?" : b->name == "v_self_destruct" ? b->title == "Destruct" ? "BLOW UP?" : "STOP IT?" : "TAP AGAIN" : b->title == "STOP" ? "TAP AGAIN\nTO STOP" : cut ? "TAP AGAIN TO\nSWITCH OFF" : "TAP AGAIN\nTO CONFIRM");
    lv_obj_set_style_bg_color(b->o, C(0x7A1414), 0);
    return;
  }
  if (s_armed == b && !(b->flags & FLAG_QUIET) && millis() - b->armedAt < (b->name == "v_self_destruct" ? 600 : 250)) return;  // an impatient double tap is not a yes
  buttonsDisarm();
  uint32_t held = millis() - b->pressedAt;
  press(b->name.c_str(), (b->flags & FLAG_HOLD) && held > 300 ? min<uint32_t>(held, 5000) : 0);
}

void Button::make(lv_obj_t *parent, int x, int y, int w, int h, ButtonLook how) {
  look = how;
  o = box(parent, x, y, w, h, CELL, 6);
  border(o, 0x233540);
  lv_obj_add_flag(o, LV_OBJ_FLAG_CLICKABLE);
  lv_obj_set_style_bg_color(o, C(0x1F4C5A), LV_STATE_PRESSED);
  lv_obj_set_style_border_color(o, C(WHITE), LV_STATE_PRESSED);
  if (look == LOOK_ICON) {
    icon = label(o, 0, 0, 0, &ic34, MUTED);
    lv_obj_align(icon, LV_ALIGN_TOP_MID, 0, (h - 58) / 2);
    text = label(o, 0, 0, w - 8, &ox14, TEXT, "", LV_TEXT_ALIGN_CENTER);
    lv_obj_align(text, LV_ALIGN_BOTTOM_MID, 0, -(h - 58) / 2);
  } else if (look == LOOK_SWITCH) {
    icon = label(o, 14, 0, 0, &ic34, MUTED);
    lv_obj_align(icon, LV_ALIGN_LEFT_MID, 12, 0);
    text = label(o, 58, h / 2 - 22, w - 62, &ox16, TEXT);
    track = box(o, 58, h / 2 + 3, 60, 22, 0x0A1115, 11);
    border(track, 0x2C404C);
    knob = box(track, 2, 1, 26, 18, DIM, 9);
    for (lv_obj_t *c : {track, knob}) lv_obj_remove_flag(c, LV_OBJ_FLAG_CLICKABLE);
  } else {
    text = label(o, 0, 0, 0, &ox16, TEXT);
    lv_obj_set_width(text, w - 12);
    lv_label_set_long_mode(text, LV_LABEL_LONG_MODE_WRAP);
    lv_obj_set_style_text_align(text, LV_TEXT_ALIGN_CENTER, 0);
    lv_obj_center(text);
  }
  lv_obj_add_event_cb(o, onButton, LV_EVENT_PRESSED, this);
  lv_obj_add_event_cb(o, onButton, LV_EVENT_CLICKED, this);
}

void Button::assign(const char *action, const char *lbl, int f, const char *ic) {
  name = action; title = lbl; flags = f;
  lv_label_set_text(text, lbl);
  if (icon) lv_label_set_text(icon, ic);
  lv_obj_set_style_border_color(o, C((f & (FLAG_DANGER | FLAG_QUIET)) == FLAG_DANGER ? 0x8A2A2A : 0x233540), 0);
  hide(o, name.empty());
  if (track) {
    hide(track, f & FLAG_PUSH);
    lv_obj_set_y(text, lv_obj_get_style_height(o, LV_PART_MAIN) / 2 - (f & FLAG_PUSH ? 10 : 22));
  }
  state = -1;
}

void Button::lamp(int s) {
  if (s == state) return;
  state = s;
  uint32_t c = s == 1 ? GREEN : s == 2 ? AMBER : s == 3 ? RED : MUTED;
  if (icon) lv_obj_set_style_text_color(icon, C(c), 0);
  lv_obj_set_style_bg_color(o, C(s == 1 ? 0x0B2318 : s == 2 ? 0x2C2008 : s == 3 ? 0x3A1010 : CELL), 0);
  lv_obj_set_style_border_color(o, C(s == 3 ? RED : (flags & (FLAG_DANGER | FLAG_QUIET)) == FLAG_DANGER ? 0x8A2A2A : s == 1 ? 0x24633E : s == 2 ? 0x8A6420 : 0x233540), 0);
  if (knob) {
    lv_obj_set_style_bg_color(knob, C(s ? c : DIM), 0);
    lv_anim_t a;
    lv_anim_init(&a);
    lv_anim_set_var(&a, knob);
    lv_anim_set_values(&a, lv_obj_get_x_aligned(knob), s == 1 ? 30 : s == 2 ? 16 : 2);
    lv_anim_set_duration(&a, 180);
    lv_anim_set_exec_cb(&a, [](void *k, int32_t v) { lv_obj_set_x((lv_obj_t *)k, v); });
    lv_anim_start(&a);
  }
}

static void onSlide(lv_event_t *e) {
  Slider *s = (Slider *)lv_event_get_user_data(e);
  int x = lv_obj_get_x_aligned(s->knob);
  if (lv_event_get_code(e) == LV_EVENT_PRESSING) {
    lv_point_t v;
    lv_indev_get_vect(lv_indev_active(), &v);
    if (v.x) lv_obj_set_x(s->knob, constrain(x + (int)v.x, 3, 3 + s->travel));
    return;
  }
  if (x > 3 + s->travel * 85 / 100) press(s->action.c_str());
  lv_anim_t a;
  lv_anim_init(&a);
  lv_anim_set_var(&a, s->knob);
  lv_anim_set_values(&a, x, 3);
  lv_anim_set_duration(&a, 250);
  lv_anim_set_path_cb(&a, lv_anim_path_ease_out);
  lv_anim_set_exec_cb(&a, [](void *k, int32_t v) { lv_obj_set_x((lv_obj_t *)k, v); });
  lv_anim_start(&a);
}

void Slider::make(lv_obj_t *parent, int x, int y, int w, int h, const char *ic, const char *actionName) {
  action = actionName;
  track = box(parent, x, y, w, h, 0x081015, h / 2);
  border(track, 0x2C404C);
  int k = h - 8, kw = 72;
  text.o = label(track, kw + 8, (h - 18) / 2, w - kw - 20, &ox14, MUTED, "", LV_TEXT_ALIGN_CENTER);
  lv_obj_set_style_text_letter_space(text.o, 1, 0);
  knob = box(track, 3, 3, kw, k, 0x17404C, k / 2);
  border(knob, 0x3E8494);
  travel = w - kw - 8;
  lv_obj_t *i = label(knob, 0, 0, 0, &ic20, WHITE, ic);
  lv_obj_center(i);
  lv_obj_add_flag(knob, LV_OBJ_FLAG_CLICKABLE);
  lv_obj_add_flag(knob, LV_OBJ_FLAG_PRESS_LOCK);
  lv_obj_remove_flag(knob, LV_OBJ_FLAG_GESTURE_BUBBLE);  // dragging it must not swipe the page
  lv_obj_set_ext_click_area(knob, 8);
  for (lv_event_code_t c : {LV_EVENT_PRESSING, LV_EVENT_RELEASED, LV_EVENT_PRESS_LOST}) lv_obj_add_event_cb(knob, onSlide, c, this);
}

void Slider::set(const char *t, bool isReady) {
  text.set(t);
  if (isReady == ready) return;
  ready = isReady;
  lv_obj_set_style_bg_color(knob, C(ready ? 0x17404C : 0x121B21), 0);
  lv_obj_set_style_border_color(knob, C(ready ? 0x3E8494 : 0x2C404C), 0);
}

// ---------- battery ----------
static const int PILL_W = 42, PILL_H = 16;

void BatteryPill::make(lv_obj_t *parent, int x, int y) {
  o = box(parent, x, y, PILL_W, PILL_H, 0x0A1115, 3);
  border(o, 0x3A505C);
  bar = box(o, 1, 1, 10, PILL_H - 4, GREEN, 2);
  text.o = label(o, 0, 0, 0, &ox14, WHITE);
  lv_obj_align(text.o, LV_ALIGN_CENTER, 0, 0);
  for (lv_obj_t *c : {o, bar}) lv_obj_remove_flag(c, LV_OBJ_FLAG_CLICKABLE);
  hide(o, true);
}

void BatteryPill::set() {
  hide(o, !g_battery.present);
  if (!g_battery.present) return;
  char t[8];
  snprintf(t, sizeof t, "%d%%", g_battery.percent);
  text.set(t);
  bool out = g_battery.state == BAT_IN_USE;
  lv_obj_set_width(bar, max(2, (PILL_W - 4) * g_battery.percent / 100));
  lv_obj_set_style_bg_color(bar, C(!out ? 0x1F7A45 : g_battery.percent <= 15 ? 0xA02525 : g_battery.percent <= 30 ? 0x8A6420 : 0x2A6070), 0);
}

void BatteryPill::tick() {
  if (!g_battery.present) return;
  lv_opa_t opa = g_battery.state == BAT_CHARGING ? 150 + (int)(105 * sinf(millis() / 400.0f)) : LV_OPA_COVER;
  if (lv_obj_get_style_bg_opa(bar, LV_PART_MAIN) != opa) lv_obj_set_style_bg_opa(bar, opa, 0);
}

// ---------- motion ----------
bool Glide::step(float rate, float eps) {
  float gap = target - now;
  if (gap == 0) return false;
  if (fabsf(gap) <= eps) now = target;
  else now += gap * rate;
  return true;
}

void History::push(float x) {
  v[head] = x;
  head = (head + 1) % N;
  if (count < N) count++;
}

// ---------- graph ----------
static void onGraph(lv_event_t *e) {
  Graph *g = (Graph *)lv_event_get_user_data(e);
  lv_layer_t *l = lv_event_get_layer(e);
  lv_area_t a;
  lv_obj_get_coords(g->o, &a);
  int w = lv_area_get_width(&a), h = lv_area_get_height(&a) - 3;
  for (int i = 0; i <= 3; i++) line(l, a.x1, a.y1 + h * i / 3, a.x2, a.y1 + h * i / 3, LINE, 1, i == 3 ? LV_OPA_COVER : LV_OPA_60);
  uint32_t color = g->color ? g->color : g_accent;
  float lo = g->lo.now, span = max(g->hi.now - lo, 0.001f);
  auto Y = [&](float v) { return a.y1 + h - (int)(constrain((v - lo) / span, 0.0f, 1.0f) * h); };
  int n = g->data.count;
  float step = (float)w / (History::N - 1);
  float x0 = a.x2 - (n - 1) * step;
  int px = 0, py = 0;
  for (int i = 0; i < n; i++) {
    int x = lroundf(x0 + i * step), y = Y(g->data.at(i));
    if (i) {
      int top = min(y, py);
      fill(l, px, top, x - 1, a.y1 + h, color, 14 + 50 * i / n);  // brighter towards now
      line(l, px, py, x, y, color, 2);
    }
    px = x; py = y;
  }
  if (!isnan(g->mark)) {
    int y = Y(g->mark);
    for (int x = a.x1; x < a.x2; x += 10) line(l, x, y, x + 5, y, AMBER, 1);
  }
  if (n) fill(l, a.x2 - 4, py - 3, a.x2, py + 3, WHITE, LV_OPA_COVER, 3);
}

void Graph::make(lv_obj_t *parent, int x, int y, int w, int h) { o = canvasBox(parent, x, y, w, h, onGraph, this); }

void Graph::push(float x) {
  data.push(x);
  float a = data.at(0), b = a;
  for (int i = 1; i < data.count; i++) { a = min(a, data.at(i)); b = max(b, data.at(i)); }
  if (!isnan(mark)) b = max(b, mark);
  if (fromZero) a = min(a, 0.0f);
  float pad = max(minSpan - (b - a), (b - a) * 0.15f);
  hi.target = b + pad * (fromZero ? 1 : 0.5f);
  lo.target = fromZero ? a : a - pad * 0.5f;
  if (data.count == 1) { lo.now = lo.target; hi.now = hi.target; }
  lo.step(0.3f); hi.step(0.3f);
  lv_obj_invalidate(o);
}

// ---------- repainting only what changed ----------
static void redraw(lv_obj_t *o, int x1, int y1, int x2, int y2) {
  lv_area_t a = {x1, y1, x2, y2};
  lv_obj_invalidate_area(o, &a);
}

void redrawArc(lv_obj_t *o, int cx, int cy, int outer, int inner, float from, float to) {
  if (from > to) { float t = from; from = to; to = t; }
  float x1 = 9999, y1 = 9999, x2 = -9999, y2 = -9999;
  int n = 1 + (int)((to - from) / 5);
  for (int i = 0; i <= n; i++) {
    float a = (from + (to - from) * i / n) * DEG_TO_RAD, c = cosf(a), s = sinf(a);
    for (int r : {outer, inner}) {
      x1 = min(x1, cx + c * r); x2 = max(x2, cx + c * r);
      y1 = min(y1, cy + s * r); y2 = max(y2, cy + s * r);
    }
  }
  redraw(o, x1 - 5, y1 - 5, x2 + 5, y2 + 5);
}

// ---------- speed dial ----------
static const float DIAL_FROM = 135, DIAL_SWEEP = 270;

static void onDial(lv_event_t *e) {
  Dial *d = (Dial *)lv_event_get_user_data(e);
  lv_layer_t *l = lv_event_get_layer(e);
  lv_area_t a;
  lv_obj_get_coords(d->o, &a);
  int cx = (a.x1 + a.x2) / 2, cy = (a.y1 + a.y2) / 2, r = lv_area_get_width(&a) / 2 - 4;
  float f = constrain(d->speed.now / d->top.now, 0.0f, 1.0f), end = DIAL_FROM + DIAL_SWEEP * f;
  uint32_t color = d->boosting ? AMBER : g_accent;

  arc(l, cx, cy, r, 1, DIAL_FROM, DIAL_FROM + DIAL_SWEEP, DIM);
  arc(l, cx, cy, r - 6, 16, DIAL_FROM, DIAL_FROM + DIAL_SWEEP, TRACK);
  arc(l, cx, cy, r - 6, 16, DIAL_FROM, end, color);
  arc(l, cx, cy, r, 3, DIAL_FROM, end, color, LV_OPA_60);
  arc(l, cx, cy, r - 27, 5, DIAL_FROM, DIAL_FROM + DIAL_SWEEP, TRACK);
  arc(l, cx, cy, r - 27, 5, DIAL_FROM, DIAL_FROM + DIAL_SWEEP * d->boost.now, d->boost.now < 0.25f ? RED : 0xB68CFF);

  for (int i = 0; i <= 40; i++) {
    float ang = (DIAL_FROM + DIAL_SWEEP * i / 40) * DEG_TO_RAD, c = cosf(ang), s = sinf(ang);
    bool major = i % 8 == 0;
    int r1 = r - 38, r2 = r1 - (major ? 12 : 6);
    line(l, cx + c * r1, cy + s * r1, cx + c * r2, cy + s * r2, major ? TEXT : i <= f * 40 ? color : DIM, major ? 2 : 1);
    if (major) {
      char t[8];
      snprintf(t, sizeof t, "%d", (int)lroundf(d->top.target * i / 40));
      text(l, cx + c * (r2 - 18), cy + s * (r2 - 14), &ox14, MUTED, t);
    }
  }
  float ang = end * DEG_TO_RAD;
  line(l, cx + cosf(ang) * (r - 24), cy + sinf(ang) * (r - 24), cx + cosf(ang) * (r + 2), cy + sinf(ang) * (r + 2), WHITE, 4);
  char t[8];
  snprintf(t, sizeof t, "%d", (int)lroundf(d->speed.now));
  lv_draw_label_dsc_t ld;
  lv_draw_label_dsc_init(&ld);
  bool longNumber = strlen(t) > 3;
  ld.font = &ox84; ld.color = C(WHITE); ld.text = t; ld.text_local = 1; ld.align = LV_TEXT_ALIGN_CENTER;
  ld.letter_space = longNumber ? -5 : 0;
  int h = lv_font_get_line_height(&ox84);
  lv_area_t la = {cx - 110, cy - h / 2 - 2, cx + 110, cy + h / 2};
  lv_draw_label(l, &ld, &la);
  text(l, cx, cy + 50, &ox16, d->boosting ? AMBER : MUTED, d->boosting ? "BOOST" : d->unit.empty() ? "M/S" : d->unit.c_str());
}

void Dial::make(lv_obj_t *parent, int x, int y, int size) {
  o = canvasBox(parent, x, y, size, size, onDial, this);
  top.now = top.target = 200;
  boost.now = boost.target = 1;
}

void Dial::tick() {
  // The scale grows to fit, and shrinks back once you have slowed right down.
  static const int STEPS[] = {200, 400, 600, 1000, 1400, 2000, 4000, 10000, 40000};
  float s = fabsf(speed.target);
  int fit = STEPS[8];
  for (int v : STEPS) if (s <= v * 0.95f) { fit = v; break; }
  if (fit > top.target || (look ^ (unit.empty() ? 0 : 4)) & 4 || s < top.target * 0.12f) top.target = fit;
  float speedWas = speed.now, boostWas = boost.now;
  speed.step(0.2f, 0.4f);
  boost.step();
  bool rescaled = top.step(0.15f, 1);
  uint32_t lookNow = (boosting ? 1 : 0) + (boost.now < 0.25f ? 2 : 0) + (unit.empty() ? 0 : 4);
  if (rescaled || lookNow != look) {  // every number or colour changes
    look = lookNow;
    shown = lroundf(speed.now);
    lv_obj_invalidate(o);
    return;
  }
  lv_area_t a;
  lv_obj_get_coords(o, &a);
  int cx = (a.x1 + a.x2) / 2, cy = (a.y1 + a.y2) / 2, r = lv_area_get_width(&a) / 2 - 4;
  auto at = [&](float f) { return DIAL_FROM + DIAL_SWEEP * constrain(f, 0.0f, 1.0f); };
  if (speed.now != speedWas) redrawArc(o, cx, cy, r + 3, r - 46, at(speedWas / top.now), at(speed.now / top.now));
  if (boost.now != boostWas) redrawArc(o, cx, cy, r - 26, r - 33, at(boostWas), at(boost.now));
  if ((int)lroundf(speed.now) != shown) {
    shown = lroundf(speed.now);
    redraw(o, cx - 96, cy - 46, cx + 96, cy + 38);
  }
}

// ---------- compass ----------
static void onTape(lv_event_t *e) {
  Tape *t = (Tape *)lv_event_get_user_data(e);
  lv_layer_t *l = lv_event_get_layer(e);
  lv_area_t a;
  lv_obj_get_coords(t->o, &a);
  int cx = (a.x1 + a.x2) / 2, w = lv_area_get_width(&a);
  const float ppd = 4.2f;
  fill(l, a.x1, a.y2, a.x2, a.y2, LINE);
  int first = (int)floorf((t->now - w / 2 / ppd) / 5) * 5, last = (int)ceilf((t->now + w / 2 / ppd) / 5) * 5;
  for (int deg = first; deg <= last; deg += 5) {
    int x = cx + lroundf((deg - t->now) * ppd);
    if (x < a.x1 + 2 || x > a.x2 - 2) continue;
    int d = ((deg % 360) + 360) % 360;
    bool major = d % 15 == 0;
    line(l, x, a.y2 - (major ? 12 : 6), x, a.y2, major ? MUTED : DIM, 1);
    if (major && abs(x - cx) > 48 && x > a.x1 + 16 && x < a.x2 - 16) {
      char s[5];
      snprintf(s, sizeof s, "%03d", d);
      const char *name = d == 0 ? "N" : d == 90 ? "E" : d == 180 ? "S" : d == 270 ? "W" : s;
      text(l, x, a.y1 + 16, &ox14, d % 90 ? MUTED : TEXT, name);
    }
  }
  if (t->mark >= 0) {  // where the spot is. Out of sight, an arrow at the edge points the short way round.
    float off = fmodf(t->mark / 10.0f - t->now + 540, 360) - 180;
    int x = cx + lroundf(off * ppd), y = a.y2 - 12;
    if (x < a.x1 + 10 || x > a.x2 - 10) {
      int d = off < 0 ? -1 : 1, tip = d < 0 ? a.x1 + 2 : a.x2 - 2;
      for (int i = 0; i < 10; i++) line(l, tip - d * i, y - i, tip - d * i, y + i, AMBER, 1);
    } else {
      for (int i = 0; i < 9; i++) line(l, x - i, a.y2 - 10 + i, x + i, a.y2 - 10 + i, AMBER, 1);
      if (abs(x - cx) > 34) line(l, x, a.y1 + 4, x, a.y2 - 10, AMBER, 2);
    }
  }
  fill(l, cx - 33, a.y1 + 1, cx + 33, a.y1 + 29, 0x12313A, LV_OPA_COVER, 4);
  char s[8];
  snprintf(s, sizeof s, "%03d°", (((int)lroundf(t->now)) % 360 + 360) % 360);
  text(l, cx, a.y1 + 16, &ox20, WHITE, s);
  for (int i = 0; i < 6; i++) line(l, cx - 6 + i, a.y1 + 31 + i, cx + 6 - i, a.y1 + 31 + i, g_accent, 1);
}

void Tape::make(lv_obj_t *parent, int x, int y, int w, int h) { o = canvasBox(parent, x, y, w, h, onTape, this); }

void Tape::setMark(float deg) {
  int m = deg < 0 ? -1 : (int)lroundf(deg * 10) % 3600;
  if (m != mark) { mark = m; lv_obj_invalidate(o); }
}

void Tape::tick() {
  float gap = fmodf(target - now + 540, 360) - 180;  // the short way round
  if (fabsf(gap) < 0.05f) return;
  now = fmodf(now + gap * 0.25f + 360, 360);
  lv_obj_invalidate(o);
}

// ---------- fuel tanks ----------
static void onTank(lv_event_t *e) {
  Tank *t = (Tank *)lv_event_get_user_data(e);
  lv_layer_t *l = lv_event_get_layer(e);
  lv_area_t a;
  lv_obj_get_coords(t->o, &a);
  int h = lv_area_get_height(&a) - 8;
  uint32_t color = levelColor(t->level.now);
  fill(l, a.x1, a.y1, a.x2, a.y2, 0x0A1216, LV_OPA_COVER, 6);
  if (t->fitted) {
    for (int x = a.x1 + 4; x <= a.x2 - 4; x += 2) {
      float wave = t->level.now > 0.01f ? 2.2f * sinf(t->phase + (x - a.x1) * 0.28f) : 0;
      int y = a.y2 - 4 - (int)(h * t->level.now + wave);
      y = constrain(y, a.y1 + 4, a.y2 - 4);
      fill(l, x, y, x + 1, a.y2 - 4, color, LV_OPA_40);
      fill(l, x, y, x + 1, min(y + 2, (int)a.y2 - 4), color);
    }
  }
  for (int i = 1; i < 10; i++) {
    int y = a.y1 + 4 + h * i / 10;
    line(l, a.x2 - (i == 5 ? 14 : 8), y, a.x2 - 2, y, i == 5 ? MUTED : DIM, 1);
  }
  lv_draw_rect_dsc_t d;
  lv_draw_rect_dsc_init(&d);
  d.bg_opa = LV_OPA_TRANSP; d.border_color = C(0x2C404C); d.border_width = 1; d.radius = 6;
  lv_draw_rect(l, &d, &a);
}

void Tank::make(lv_obj_t *parent, int x, int y, int w, int h, const char *name) {
  title = label(parent, x - 8, y - 22, w + 16, &ox14, MUTED, name, LV_TEXT_ALIGN_CENTER);
  o = canvasBox(parent, x, y, w, h, onTank, this);
  value.o = label(parent, x - 10, y + h + 4, w + 20, &ox16, TEXT, "-", LV_TEXT_ALIGN_CENTER);
}

void Tank::show(bool on) {
  for (lv_obj_t *part : {title, o, value.o}) on ? lv_obj_remove_flag(part, LV_OBJ_FLAG_HIDDEN) : lv_obj_add_flag(part, LV_OBJ_FLAG_HIDDEN);
}

void Tank::set(float f) {
  fitted = f >= 0;
  level.target = constrain(f, 0.0f, 1.0f);
  char t[8];
  snprintf(t, sizeof t, "%d%%", (int)lroundf(level.target * 100));
  value.set(fitted ? t : "-");
}

void Tank::tick() {
  odd = !odd;
  if (!fitted || odd) return;  // 15 times a second is plenty for a slow wave
  float was = level.now;
  level.step(0.28f);
  phase += 0.32f;
  if (levelColor(was) != levelColor(level.now)) { lv_obj_invalidate(o); return; }
  lv_area_t a;
  lv_obj_get_coords(o, &a);
  int h = lv_area_get_height(&a) - 8;
  redraw(o, a.x1, a.y2 - 4 - (int)(h * max(was, level.now)) - 6, a.x2, a.y2 - 4 - (int)(h * min(was, level.now)) + 8);
}

// ---------- round gauges ----------
static void onRing(lv_event_t *e) {
  Ring *r = (Ring *)lv_event_get_user_data(e);
  lv_layer_t *l = lv_event_get_layer(e);
  lv_area_t a;
  lv_obj_get_coords(r->o, &a);
  int cx = (a.x1 + a.x2) / 2, cy = (a.y1 + a.y2) / 2, rad = lv_area_get_width(&a) / 2 - 1;
  arc(l, cx, cy, rad, 9, 0, 360, TRACK);
  uint32_t c = r->color ? r->color : levelColor(r->level.now);
  if (r->level.now > 0.995f) arc(l, cx, cy, rad, 9, 0, 360, c);  // closed, without a hairline at the top
  else arc(l, cx, cy, rad, 9, 270, 270 + 359.9f * r->level.now, c);
}

void Ring::make(lv_obj_t *parent, int cx, int y, int size, const char *iconText, const char *name) {
  o = canvasBox(parent, cx - size / 2, y, size, size, onRing, this);
  icon.o = label(o, 0, 0, 0, &ic20, MUTED, iconText);
  lv_obj_align(icon.o, LV_ALIGN_CENTER, 0, -13);
  value.o = label(o, 0, 0, size - 22, &ox20, TEXT, "-", LV_TEXT_ALIGN_CENTER);
  lv_obj_align(value.o, LV_ALIGN_CENTER, 0, 11);
  label(parent, cx - 50, y + size + 7, 100, &ox14, MUTED, name, LV_TEXT_ALIGN_CENTER);
}

void Ring::set(float f, const char *t) {
  level.target = constrain(f, 0.0f, 1.0f);
  value.set(t);
  icon.tint(color ? color : f < 0.15f ? RED : f < 0.3f ? AMBER : MUTED);
}

void Ring::tick() { if (level.step(0.15f)) lv_obj_invalidate(o); }

// ---------- stars ----------
// Half the side of the square that fits inside the two rings: stars stay in it, so the rings are not repainted.
static int starBox(lv_obj_t *o) { return (lv_obj_get_width(o) / 2 - 17) * 0.70f; }

// From a star's tail to its tip, counted from the middle. False when it is not drawn.
static bool starAt(const Warp *w, int i, int edge, float at[4]) {
  float r = w->d[i] * w->d[i] * w->radius, tail = min(r * 0.9f, 1.5f + w->speed.now * 14 * w->d[i]);
  float c = cosf(w->a[i]), s = sinf(w->a[i]);
  if (w->rings) {  // leave the middle clear for the countdown
    if (r < 32) return false;
    tail = min(tail, r - 30);
  }
  at[0] = c * (r - tail); at[1] = s * (r - tail); at[2] = c * r; at[3] = s * r;
  return fabsf(at[2]) <= edge - 2 && fabsf(at[3]) <= edge - 2;
}

static void onWarp(lv_event_t *e) {
  Warp *w = (Warp *)lv_event_get_user_data(e);
  lv_layer_t *l = lv_event_get_layer(e);
  lv_area_t a;
  lv_obj_get_coords(w->o, &a);
  int cx = (a.x1 + a.x2) / 2, cy = (a.y1 + a.y2) / 2;
  int edge = w->rings ? starBox(w->o) : 2000;
  for (int i = 0; i < w->count; i++) {
    float p[4];
    if (!starAt(w, i, edge, p)) continue;
    if (max(p[0], p[2]) + cx + 3 < l->_clip_area.x1 || min(p[0], p[2]) + cx - 3 > l->_clip_area.x2 ||
        max(p[1], p[3]) + cy + 3 < l->_clip_area.y1 || min(p[1], p[3]) + cy - 3 > l->_clip_area.y2) continue;
    lv_opa_t opa = (lv_opa_t)constrain(w->d[i] * 330, 20.0f, 255.0f);
    line(l, cx + p[0], cy + p[1], cx + p[2], cy + p[3], i % 3 ? 0xBFE9FF : g_accent, w->d[i] > 0.6f ? 2 : 1, opa);
  }
  if (!w->rings) return;
  int r = lv_area_get_width(&a) / 2 - 1;
  arc(l, cx, cy, r, 9, 0, 360, TRACK);
  arc(l, cx, cy, r, 9, 270, 270 + 359.9f * w->spool.now, g_accent);
  arc(l, cx, cy, r - 11, 4, 0, 360, TRACK);
  arc(l, cx, cy, r - 11, 4, 270, 270 + 359.9f * w->cal.now, 0xB68CFF);
}

void Warp::make(lv_obj_t *parent, int x, int y, int w, int h, int stars, int rad, bool withRings) {
  count = min(stars, N); radius = rad; rings = withRings;
  for (int i = 0; i < N; i++) { a[i] = random(6283) / 1000.0f; d[i] = random(1000) / 1000.0f; }
  o = canvasBox(parent, x, y, w, h, onWarp, this);
}

void Warp::tick(float dt) {
  float spoolWas = spool.now, calWas = cal.now;
  speed.step(0.06f);
  spool.step(); cal.step();
  lv_area_t b;
  lv_obj_get_coords(o, &b);
  int cx = (b.x1 + b.x2) / 2, cy = (b.y1 + b.y2) / 2, r = lv_area_get_width(&b) / 2 - 1;
  // Over the whole screen, a fifth of the stars take their step in each frame, and only their spots are repainted.
  // LVGL keeps 32 spots; with more it repaints everything, which takes a sixth of a second.
  int step = rings ? 1 : 5;
  turn = (turn + 1) % step;
  for (int i = turn; i < count; i += step) {
    float was[4], is[4];
    if (!rings) starAt(this, i, 2000, was);
    d[i] += step * dt * (0.12f + speed.now * 0.9f) * (0.4f + d[i]);
    bool reborn = d[i] > 1;
    if (reborn) { d[i] = 0.05f + random(200) / 1000.0f; a[i] = random(6283) / 1000.0f; }
    if (rings) continue;
    starAt(this, i, 2000, is);
    auto spot = [&](const float *p, const float *q) {
      redraw(o, cx + min(min(p[0], p[2]), min(q[0], q[2])) - 3, cy + min(min(p[1], p[3]), min(q[1], q[3])) - 3,
             cx + max(max(p[0], p[2]), max(q[0], q[2])) + 3, cy + max(max(p[1], p[3]), max(q[1], q[3])) + 3);
    };
    spot(was, reborn ? was : is);
    if (reborn) spot(is, is);
  }
  if (!rings) return;
  int edge = starBox(o);
  redraw(o, cx - edge, cy - edge, cx + edge, cy + edge);
  if (spool.now != spoolWas) redrawArc(o, cx, cy, r, r - 9, 270 + 360 * spoolWas, 270 + 360 * spool.now);
  if (cal.now != calWas) redrawArc(o, cx, cy, r - 11, r - 15, 270 + 360 * calWas, 270 + 360 * cal.now);
}

// ---------- heartbeat ----------
static float bump(float t, float at, float width) { float x = (t - at) / width; return expf(-x * x); }
static float heartbeat(float t) {
  return 0.14f * bump(t, .18f, .03f) - 0.14f * bump(t, .295f, .012f) + bump(t, .33f, .014f) - 0.3f * bump(t, .365f, .015f) +
         0.27f * bump(t, .60f, .055f);
}

static void onEcg(lv_event_t *e) {
  Ecg *g = (Ecg *)lv_event_get_user_data(e);
  lv_layer_t *l = lv_event_get_layer(e);
  lv_area_t a;
  lv_obj_get_coords(g->o, &a);
  int w = lv_area_get_width(&a), h = lv_area_get_height(&a);
  for (int x = a.x1; x <= a.x2; x += 28) line(l, x, a.y1, x, a.y2, 0x11202A, 1);
  for (int y = a.y1; y <= a.y2; y += 28) line(l, a.x1, y, a.x2, y, 0x11202A, 1);
  float step = (float)w / Ecg::N, base = a.y1 + h * 0.72f, amp = h * 0.6f;
  int cur = (int)g->cursor;
  for (int i = 1; i < Ecg::N; i++) {
    int ahead = (i - cur + Ecg::N) % Ecg::N;
    if (ahead < 12) continue;  // the gap in front of the beam
    line(l, a.x1 + (i - 1) * step, base - g->y[i - 1] * amp, a.x1 + i * step, base - g->y[i] * amp, GREEN, 2,
         (lv_opa_t)(70 + 185 * ahead / Ecg::N));
  }
  float x = a.x1 + cur * step, y = base - g->y[cur % Ecg::N] * amp;
  fill(l, x - 3, y - 3, x + 3, y + 3, WHITE, LV_OPA_COVER, 3);
}

void Ecg::make(lv_obj_t *parent, int x, int yy, int w, int h) { o = canvasBox(parent, x, yy, w, h, onEcg, this); }

void Ecg::tick(float dt) {
  pulse = false;
  float steps = dt * 50, perStep = bpm / 60 / 50;  // 50 samples a second: 4 seconds across
  int before = (int)cursor;
  float to = cursor + steps;
  for (int i = before + 1; i <= (int)to; i++) {
    float was = beat;
    beat += alive ? perStep : 0;
    if (was < 0.33f && beat >= 0.33f) pulse = true;
    if (beat >= 1) beat -= 1;
    y[i % N] = alive ? heartbeat(beat) : 0;
  }
  cursor = fmodf(to, N);
  lv_obj_invalidate(o);
}
