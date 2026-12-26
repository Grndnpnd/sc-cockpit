// Two screens that come over the pages: the money you made, and a self-destruct that is running.
#include <Arduino.h>
#include <lvgl.h>

#include "sound.h"
#include "ui.h"
#include "widgets.h"

static void button(Button &b, lv_obj_t *p, int x, int y, int w, int h, const char *action, const char *text, int flags = 0) {
  b.make(p, x, y, w, h, LOOK_TEXT);
  b.assign(action, text, flags, "");
}

// ---------- money ----------
static const int ROWS = 9;
static lv_obj_t *s_money;
static Text s_played, s_statName[4], s_stat[4], s_kind[3], s_count[3], s_sum[3], s_when[ROWS], s_what[ROWS], s_change[ROWS];

void uiMoneyBegin(lv_obj_t *page) {
  s_money = box(page, 0, 0, 1024, 552, BG);
  lv_obj_add_flag(s_money, LV_OBJ_FLAG_CLICKABLE);
  lv_obj_t *top = card(s_money, 8, 8, 1008, 128, "AUEC THIS SESSION");
  s_played.o = label(top, 220, 9, 300, &ox14, MUTED);
  for (int i = 0; i < 4; i++) {
    s_statName[i].o = label(top, 12 + i * 250, 48, 240, &ox14, MUTED);
    s_stat[i].o = label(top, 12 + i * 250, 72, 240, &ox30, i == 0 ? GREEN : i == 2 ? TEXT : AMBER, "-");
  }
  lv_obj_t *from = card(s_money, 8, 144, 380, 240, "WHERE IT CAME FROM");
  for (int i = 0; i < 3; i++) {
    s_kind[i].o = label(from, 12, 48 + i * 60, 220, &ox20, TEXT);
    s_count[i].o = label(from, 12, 74 + i * 60, 220, &ox14, MUTED);
    s_sum[i].o = label(from, 200, 48 + i * 60, 166, &ox20, GREEN, "", LV_TEXT_ALIGN_RIGHT);
  }
  lv_obj_t *list = card(s_money, 396, 144, 620, 400, "LATEST");
  for (int i = 0; i < ROWS; i++) {
    int y = 42 + i * 39;
    s_when[i].o = label(list, 12, y + 2, 60, &ox16, MUTED);
    s_what[i].o = label(list, 76, y + 2, 380, &ox16, TEXT);
    s_change[i].o = label(list, 460, y, 146, &ox20, GREEN, "", LV_TEXT_ALIGN_RIGHT);
  }
  static Button again, close;
  button(again, s_money, 8, 396, 380, 68, "@money", "Start counting again", 2);  // a second tap, as it can not be undone
  button(close, s_money, 8, 472, 380, 72, "@moneyclose", "Close");
  hide(s_money, true);
}

void uiMoneyOpen(bool open) {
  if (!s_money) return;
  hide(s_money, !open);
  if (open) lv_obj_move_foreground(s_money);
}

void uiMoney(JsonObjectConst m) {
  s_played.set(m["p"] | "");
  for (int i = 0; i < 4; i++) {
    s_statName[i].set(m["s"][i][0] | "");
    s_stat[i].set(m["s"][i][1] | "-");
  }
  for (int i = 0; i < 3; i++) {
    JsonArrayConst k = m["k"][i];
    char t[24];
    snprintf(t, sizeof t, "%d time%s", k[1] | 0, (k[1] | 0) == 1 ? "" : "s");
    s_kind[i].set(k[0] | "");
    s_count[i].set(t);
    s_sum[i].set(k[2] | "0");
  }
  for (int i = 0; i < ROWS; i++) {
    JsonArrayConst l = m["l"][i];
    s_when[i].set(l[0] | "");
    s_what[i].set(l[1] | (i ? "" : "Nothing yet"));
    s_change[i].set(l[2] | "");
    s_change[i].tint((l[3] | 0) ? GREEN : MUTED);
  }
}

// ---------- self-destruct ----------
static lv_obj_t *s_boom, *s_sign;
static Text s_boomTime, s_boomNote;
static bool s_boomOn, s_boomHidden, s_bright = true;

static void onSign(lv_event_t *e) {  // a red warning triangle with an exclamation mark
  lv_layer_t *l = lv_event_get_layer(e);
  lv_area_t a;
  lv_obj_get_coords((lv_obj_t *)lv_event_get_current_target(e), &a);
  int w = lv_area_get_width(&a), h = lv_area_get_height(&a), cx = a.x1 + w / 2;
  auto triangle = [&](int in, uint32_t color) {
    lv_draw_triangle_dsc_t d;
    lv_draw_triangle_dsc_init(&d);
    d.color = C(color);
    d.opa = LV_OPA_COVER;
    d.p[0] = {(lv_value_precise_t)cx, (lv_value_precise_t)(a.y1 + in * 2)};
    d.p[1] = {(lv_value_precise_t)(a.x2 - in * 17 / 10), (lv_value_precise_t)(a.y2 - in)};
    d.p[2] = {(lv_value_precise_t)(a.x1 + in * 17 / 10), (lv_value_precise_t)(a.y2 - in)};
    lv_draw_triangle(l, &d);
  };
  uint32_t red = s_bright ? 0xFF2A2A : 0x5A1010;
  triangle(0, red);
  triangle(18, 0x140303);
  lv_draw_rect_dsc_t r;
  lv_draw_rect_dsc_init(&r);
  r.bg_color = C(red);
  r.radius = 6;
  lv_area_t bar = {cx - 11, a.y1 + h * 38 / 100, cx + 11, a.y1 + h * 70 / 100}, dot = {cx - 11, a.y1 + h * 76 / 100, cx + 11, a.y1 + h * 76 / 100 + 22};
  lv_draw_rect(l, &r, &bar);
  lv_draw_rect(l, &r, &dot);
}

void uiBoomBegin(lv_obj_t *screen) {
  s_boom = box(screen, 0, 0, 1024, 600, 0x140303);
  lv_obj_add_flag(s_boom, LV_OBJ_FLAG_CLICKABLE);
  border(s_boom, RED, 4);
  s_sign = box(s_boom, 60, 110, 380, 330, 0);
  lv_obj_set_style_bg_opa(s_sign, LV_OPA_TRANSP, 0);
  lv_obj_add_event_cb(s_sign, onSign, LV_EVENT_DRAW_MAIN, nullptr);
  lv_obj_t *t = label(s_boom, 460, 92, 540, &ox30, RED, "SELF DESTRUCT", LV_TEXT_ALIGN_CENTER);
  lv_obj_set_style_text_letter_space(t, 10, 0);
  s_boomTime.o = label(s_boom, 460, 158, 540, &ox84, WHITE, "0", LV_TEXT_ALIGN_CENTER);
  s_boomNote.o = label(s_boom, 460, 262, 540, &ox20, TEXT, "", LV_TEXT_ALIGN_CENTER);
  static Button stop, away;
  button(stop, s_boom, 510, 322, 440, 110, "v_self_destruct", "STOP", 2);  // a second tap: the same action starts one
  lv_obj_set_style_text_font(stop.text, &ox30, 0);
  stop.bright = 0x8E1B1B;
  lv_obj_set_style_bg_color(stop.o, C(stop.bright), 0);
  lv_obj_set_style_border_color(stop.o, C(WHITE), 0);
  button(away, s_boom, 510, 452, 440, 60, "@boomhide", "Show the cockpit");
  label(s_boom, 40, 540, 944, &ox16, MUTED, "Already stopped it with a key? Then do not tap STOP, it would start again. Tap Show the cockpit.",
        LV_TEXT_ALIGN_CENTER);
  hide(s_boom, true);
}

bool uiBoomShown() { return s_boomOn && !s_boomHidden; }

void uiBoomHide() {
  s_boomHidden = true;
  hide(s_boom, true);
}

void uiBoom(JsonArrayConst a) {  // [seconds since it was started, how long it takes or 0 if not known]
  bool on = !a.isNull();
  if (on != s_boomOn) {
    s_boomOn = on;
    s_boomHidden = false;
    hide(s_boom, !on);
    if (on) { lv_obj_move_foreground(s_boom); uiToastOff(); soundPlay("alarm"); }
  }
  if (!on) return;
  int since = a[0] | 0, takes = a[1] | 0;
  char t[16];
  snprintf(t, sizeof t, "%d", takes ? max(0, takes - since) : since);
  s_boomTime.set(t);
  s_boomNote.set(takes ? "seconds left" : "seconds since you started it");
}

void uiBoomTick() {  // about once a second
  if (!s_boomOn || s_boomHidden) return;
  s_bright = !s_bright;
  lv_obj_invalidate(s_sign);
}
