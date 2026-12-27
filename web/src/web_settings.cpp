// The settings screen in a browser: sound, brightness, full screen. In the iPad app also voice commands and which PC it is on.
// The panel's own (panel/src/ui_settings.cpp) has Wi-Fi and the battery too, which are the tablet's here.
#include <Arduino.h>
#include <lvgl.h>

#include "page.h"
#include "settings.h"
#include "sound.h"
#include "ui.h"
#include "voice.h"
#include "widgets.h"

static lv_obj_t *s_page, *s_level;
static Text s_pc, s_voiceText, s_phrases;
static Button s_effects, s_callouts, s_server, s_test, s_full, s_voice, s_change;

static void slider(lv_obj_t *p, int x, int y, int w, int from, int value, lv_event_cb_t moved) {
  lv_obj_t *s = lv_slider_create(p);
  lv_obj_remove_style_all(s);
  lv_obj_set_pos(s, x, y);
  lv_obj_set_size(s, w, 14);
  lv_obj_set_ext_click_area(s, 16);
  lv_slider_set_range(s, from, 100);
  lv_slider_set_value(s, value, LV_ANIM_OFF);
  for (lv_part_t part : {LV_PART_MAIN, LV_PART_INDICATOR, LV_PART_KNOB}) {
    lv_obj_set_style_bg_opa(s, LV_OPA_COVER, part);
    lv_obj_set_style_radius(s, part == LV_PART_KNOB ? 8 : 7, part);
    lv_obj_set_style_bg_color(s, C(part == LV_PART_MAIN ? TRACK : part == LV_PART_INDICATOR ? 0x2F7F92 : TEXT), part);
  }
  lv_obj_set_style_pad_all(s, 9, LV_PART_KNOB);
  lv_obj_remove_flag(s, LV_OBJ_FLAG_GESTURE_BUBBLE);
  lv_obj_add_event_cb(s, moved, LV_EVENT_VALUE_CHANGED, nullptr);
  lv_obj_add_event_cb(s, moved, LV_EVENT_RELEASED, nullptr);
}

static int slid(lv_event_t *e) { return lv_slider_get_value((lv_obj_t *)lv_event_get_target(e)); }

static void button(Button &b, lv_obj_t *p, int x, int y, int w, int h, const char *action, const char *text) {
  b.make(p, x, y, w, h, LOOK_TEXT);
  b.assign(action, text, 0, "");
}

static void showSwitches() {
  s_effects.lamp(g_set.effects);
  s_callouts.lamp(g_set.callouts);
  s_server.lamp(g_set.server);
  if (g_app) s_voice.lamp(g_set.voice);
}

void uiPhrases(const char *text) { if (g_app) s_phrases.set(text); }
void uiSettingsBattery() {}

void uiSetting(const char *action) {
  auto is = [&](const char *name) { return !strcmp(action + 1, name); };
  if (is("effects")) g_set.effects = !g_set.effects;
  if (is("callouts")) g_set.callouts = !g_set.callouts;
  if (is("server")) g_set.server = !g_set.server;
  if (is("voice")) g_set.voice = !g_set.voice;
  if (is("effects") || is("callouts") || is("server") || is("voice")) { showSwitches(); settingsSave(); }
  if (is("voice") || is("change")) js_app(action + 1, strlen(action + 1));
  soundPlay(is("test") ? "ok" : "tap");
  if (is("test") || (is("callouts") && g_set.callouts)) soundPlay("welcome");
  if (is("full")) js_full();
  if (is("close")) uiSettings(false);
  if (is("moneyclose")) uiMoneyOpen(false);
  if (!strncmp(action, "@my", 3)) uiSpotsAction(action + 3);
  if (is("boomhide")) uiBoomHide();
}

static void refresh(lv_timer_t *) {  // twice a second while the screen is open
  if (lv_obj_has_flag(s_page, LV_OBJ_FLAG_HIDDEN)) return;
  s_pc.set(uiOnline() ? "Connected to your PC" : "Waiting for the bridge on the PC");
  s_pc.tint(uiOnline() ? GREEN : AMBER);
  showSwitches();
  if (!g_app) return;
  static const char *SAY[] = {"Off. The microphone is off", "Starting...", "Say \"Computer\", then one of these:", "Listening...",
                              "This device cannot recognize speech by itself", "Allow the microphone and speech recognition in Settings"};
  s_voiceText.set(g_voice == VOICE_READY && s_phrases.last.empty() ? uiOnline() ? "Update SC Cockpit on your PC to use voice commands" : "The phrases load when the game runs" : SAY[g_voice]);
  s_voiceText.tint(g_voice == VOICE_READY ? GREEN : g_voice == VOICE_LISTENING || g_voice == VOICE_STARTING ? AMBER : g_voice == VOICE_OFF ? MUTED : RED);
  lv_obj_set_width(s_level, max(g_voice == VOICE_OFF ? 0 : (int)constrain(320 * sqrtf(g_loud), 0.0f, 200.0f), 1));
}

void uiSettings(bool open) {
  if (open == lv_obj_has_flag(s_page, LV_OBJ_FLAG_HIDDEN)) js_settings(open);
  hide(s_page, !open);
  if (!open) return;
  lv_obj_move_foreground(s_page);
  refresh(nullptr);
}

void uiSettingsBegin(const char *version) {
  s_page = box(lv_layer_top(), 0, 0, 1024, 600, BG);
  lv_obj_add_flag(s_page, LV_OBJ_FLAG_CLICKABLE);
  lv_obj_t *top = box(s_page, 0, 0, 1024, 48, PANEL);
  box(s_page, 0, 47, 1024, 1, LINE);
  lv_obj_t *title = label(top, 20, 13, 300, &ox20, 0, "SETTINGS");
  lv_obj_set_style_text_letter_space(title, 4, 0);
  label(top, 560, 17, 320, &ox14, MUTED, (std::string("SC Cockpit ") + version).c_str(), LV_TEXT_ALIGN_RIGHT);
  static Button close;
  button(close, top, 900, 4, 116, 40, "@close", "Close");

  lv_obj_t *c = card(s_page, 8, 56, 500, 190, "SOUND");
  s_effects.make(c, 12, 36, 234, 66, LOOK_SWITCH);
  s_effects.assign("@effects", "Clicks, alarms", 0, IC_VOLUME);
  s_callouts.make(c, 254, 36, 234, 66, LOOK_SWITCH);
  s_callouts.assign("@callouts", "Spoken lines", 0, IC_CHAT);
  label(c, 12, 136, 24, &ic20, MUTED, IC_VOLUME);
  slider(c, 58, 140, 290, 0, g_set.volume, [](lv_event_t *e) {
    g_set.volume = slid(e);
    if (lv_event_get_code(e) == LV_EVENT_RELEASED) { settingsSave(); soundPlay("ok"); }
  });
  button(s_test, c, 372, 118, 116, 56, "@test", "Test");

  c = g_app ? card(s_page, 8, 254, 500, 190, "SCREEN") : card(s_page, 516, 56, 500, 190, "SCREEN");
  s_server.make(c, 12, 36, 234, 66, LOOK_SWITCH);
  s_server.assign("@server", "Server speed", 0, IC_SPEED);
  if (g_canFill) button(s_full, c, 254, 36, 234, 66, "@full", "Full screen");
  label(c, 12, 136, 24, &ic20, MUTED, IC_BRIGHT);
  slider(c, 58, 140, 420, 5, g_set.bright, [](lv_event_t *e) {
    g_set.bright = slid(e);
    if (lv_event_get_code(e) == LV_EVENT_RELEASED) settingsSave();
  });

  if (g_app) {
    c = card(s_page, 8, 452, 500, 140, "CONNECTION");
    s_pc.o = label(c, 12, 36, 476, &ox16, TEXT);
    button(s_change, c, 12, 64, 232, 64, "@change", "Change PC");
    c = card(s_page, 516, 56, 500, 536, "VOICE COMMANDS");
    s_voice.make(c, 12, 36, 234, 66, LOOK_SWITCH);
    s_voice.assign("@voice", "Listen", 0, IC_MIC);
    s_level = box(box(c, 268, 64, 200, 10, TRACK, 5), 0, 0, 1, 10, 0x2F7F92, 5);
    s_voiceText.o = label(c, 12, 114, 476, &ox16, MUTED);
    lv_obj_t *list = box(c, 12, 142, 476, 384, PANEL);
    lv_obj_add_flag(list, LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_set_scroll_dir(list, LV_DIR_VER);
    s_phrases.o = label(list, 0, 0, 0, &ox16, TEXT);
    lv_obj_set_width(s_phrases.o, 460);
    lv_label_set_long_mode(s_phrases.o, LV_LABEL_LONG_MODE_WRAP);
  } else {
    c = card(s_page, 8, 254, 1008, 96, "CONNECTION");
    s_pc.o = label(c, 12, 42, 980, &ox20, TEXT);
  }

  hide(s_page, true);
  lv_timer_create(refresh, 500, nullptr);
}
