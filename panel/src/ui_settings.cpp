// The settings screen: connection, sound, voice commands, brightness, and the battery if there is one.
#include <Arduino.h>
#include <lvgl.h>

#include "battery.h"
#include "link.h"
#include "settings.h"
#include "sleep.h"
#include "sound.h"
#include "ui.h"
#include "voice.h"
#include "widgets.h"

static lv_obj_t *s_page, *s_main, *s_batteryCard, *s_brightCard, *s_level;
static Text s_usb, s_wifiText, s_paired, s_voiceText, s_percent, s_charge, s_phrases, s_volts;
static Button s_effects, s_callouts, s_voice, s_test, s_choose, s_forget;
// choosing a network
static lv_obj_t *s_pick, *s_list, *s_ask, *s_password, *s_keys;
static Text s_pickNote, s_askText;
static Button s_join, s_show;
static std::vector<WifiNetwork> s_nets;
static std::string s_name;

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

static Text row(lv_obj_t *p, int y, const char *icon, const char *name) {
  label(p, 12, y, 24, &ic20, MUTED, icon);
  label(p, 44, y + 1, 90, &ox16, MUTED, name);
  Text t;
  t.o = label(p, 138, y + 1, 350, &ox16, TEXT);
  return t;
}

static void button(Button &b, lv_obj_t *p, int x, int y, int w, int h, const char *action, const char *text) {
  b.make(p, x, y, w, h, LOOK_TEXT);
  b.assign(action, text, 0, "");
}

static void showSwitches() {
  s_effects.lamp(g_set.effects);
  s_callouts.lamp(g_set.callouts);
  s_voice.lamp(g_set.voice);
}

void uiPhrases(const char *text) { s_phrases.set(text); }

void uiSettingsBattery() {
  hide(s_batteryCard, !g_battery.present);
  lv_obj_set_y(s_brightCard, g_battery.present ? 462 : 328);
  char t[24];
  snprintf(t, sizeof t, "%d%%", g_battery.percent);
  s_percent.set(t);
  bool out = g_battery.state == BAT_IN_USE;
  s_percent.tint(!out ? GREEN : g_battery.percent <= 15 ? RED : g_battery.percent <= 30 ? AMBER : WHITE);
  s_charge.set(g_battery.state == BAT_CHARGING ? "Charging while the panel runs from USB" : g_battery.state == BAT_FULL ?
               "Full. The panel runs from USB" : uiOnline() && !linkOnWifi() ? "Not charging: USB is too weak for a screen this bright" :
               "Running on the battery");
  snprintf(t, sizeof t, "%d.%02d V", g_battery.mv / 1000, g_battery.mv % 1000 / 10);
  s_volts.set(t);
}

// ---------- the list of networks ----------
static void showNetworks() {
  lv_obj_clean(s_list);
  int y = 0;
  for (size_t i = 0; i < s_nets.size() && i < 30; i++) {
    lv_obj_t *r = box(s_list, 0, y, 960, 52, CELL, 4);
    border(r, LINE);
    lv_obj_set_style_bg_color(r, C(0x1F4C5A), LV_STATE_PRESSED);
    label(r, 14, 15, 24, &ic20, s_nets[i].dbm > -67 ? GREEN : s_nets[i].dbm > -78 ? AMBER : RED, IC_WIFI);
    lv_obj_t *n = label(r, 52, 15, 640, &lv_font_montserrat_20, TEXT, s_nets[i].name.c_str());
    lv_obj_set_height(n, 26);
    label(r, 720, 17, 220, &ox16, MUTED, s_nets[i].open ? "No password" : s_nets[i].dbm > -67 ? "Strong" : s_nets[i].dbm > -78 ? "Fair" : "Weak",
          LV_TEXT_ALIGN_RIGHT);
    lv_obj_add_event_cb(r, [](lv_event_t *e) {
      const WifiNetwork &n = s_nets[(size_t)lv_event_get_user_data(e)];
      soundPlay("tap");
      s_name = n.name;
      if (n.open) { wifiJoin(n.name.c_str(), ""); hide(s_pick, true); return; }
      s_askText.set(("Password for " + n.name).c_str());
      lv_textarea_set_text(s_password, "");
      hide(s_ask, false);
    }, LV_EVENT_CLICKED, (void *)i);
    y += 58;
  }
  s_pickNote.set(wifiState() == WIFI_BROKEN ? "The Wi-Fi radio did not start. Turn the panel off and on, then try again." :
                 s_nets.empty() ? "No networks found. The panel uses 2.4 GHz Wi-Fi." : "Choose the network your PC is on. The panel uses 2.4 GHz Wi-Fi.");
}

static void tryJoin() {
  const char *password = lv_textarea_get_text(s_password);
  if (strlen(password) < 8) { s_askText.set("A Wi-Fi password has at least 8 characters"); return; }
  wifiJoin(s_name.c_str(), password);
  lv_textarea_set_text(s_password, "");
  hide(s_ask, true);
  hide(s_pick, true);
}

static void buildPick() {
  s_pick = box(s_page, 0, 48, 1024, 552, BG);
  s_pickNote.o = label(s_pick, 32, 16, 700, &ox16, MUTED);
  static Button back, again;
  button(again, s_pick, 748, 6, 120, 40, "@scan", "Search again");
  button(back, s_pick, 876, 6, 116, 40, "@pickback", "Back");
  s_list = box(s_pick, 32, 56, 960, 488, BG);
  lv_obj_add_flag(s_list, LV_OBJ_FLAG_SCROLLABLE);
  lv_obj_set_scroll_dir(s_list, LV_DIR_VER);

  s_ask = box(s_pick, 0, 0, 1024, 552, BG);
  s_askText.o = label(s_ask, 32, 14, 960, &ox20, TEXT);
  s_password = lv_textarea_create(s_ask);
  lv_obj_remove_style_all(s_password);
  lv_obj_set_pos(s_password, 32, 50);
  lv_obj_set_size(s_password, 560, 52);
  lv_obj_set_style_bg_color(s_password, C(0x0A1115), 0);
  lv_obj_set_style_bg_opa(s_password, LV_OPA_COVER, 0);
  lv_obj_set_style_radius(s_password, 4, 0);
  border(s_password, 0x3E8494);
  lv_obj_set_style_pad_all(s_password, 12, 0);
  lv_obj_set_style_text_font(s_password, &lv_font_montserrat_20, 0);
  lv_obj_set_style_text_color(s_password, C(WHITE), 0);
  lv_obj_set_style_border_width(s_password, 2, LV_PART_CURSOR | LV_STATE_FOCUSED);
  lv_obj_set_style_border_side(s_password, LV_BORDER_SIDE_LEFT, LV_PART_CURSOR | LV_STATE_FOCUSED);
  lv_obj_set_style_border_color(s_password, C(AMBER), LV_PART_CURSOR | LV_STATE_FOCUSED);
  lv_textarea_set_one_line(s_password, true);
  lv_textarea_set_max_length(s_password, 63);
  lv_textarea_set_password_mode(s_password, true);
  lv_textarea_set_password_bullet(s_password, "*");
  static Button cancel;
  button(s_show, s_ask, 604, 50, 124, 52, "@show", "Show");
  button(s_join, s_ask, 736, 50, 124, 52, "@join", "Join");
  button(cancel, s_ask, 868, 50, 124, 52, "@askback", "Back");
  s_keys = lv_keyboard_create(s_ask);
  lv_obj_remove_style_all(s_keys);
  lv_obj_set_align(s_keys, LV_ALIGN_TOP_LEFT);
  lv_obj_set_pos(s_keys, 8, 122);
  lv_obj_set_size(s_keys, 1008, 424);
  lv_obj_set_style_pad_gap(s_keys, 6, 0);
  lv_obj_set_style_text_font(s_keys, &lv_font_montserrat_20, LV_PART_ITEMS);
  lv_obj_set_style_text_color(s_keys, C(TEXT), LV_PART_ITEMS);
  lv_obj_set_style_bg_color(s_keys, C(CELL), LV_PART_ITEMS);
  lv_obj_set_style_bg_opa(s_keys, LV_OPA_COVER, LV_PART_ITEMS);
  lv_obj_set_style_border_color(s_keys, C(0x233540), LV_PART_ITEMS);
  lv_obj_set_style_border_width(s_keys, 1, LV_PART_ITEMS);
  lv_obj_set_style_radius(s_keys, 6, LV_PART_ITEMS);
  lv_obj_set_style_bg_color(s_keys, C(0x14323B), LV_PART_ITEMS | LV_STATE_CHECKED);
  lv_obj_set_style_bg_color(s_keys, C(0x1F4C5A), LV_PART_ITEMS | LV_STATE_PRESSED);
  lv_keyboard_set_textarea(s_keys, s_password);
  lv_obj_add_event_cb(s_keys, [](lv_event_t *) { tryJoin(); }, LV_EVENT_READY, nullptr);
  lv_obj_add_event_cb(s_keys, [](lv_event_t *) { hide(s_ask, true); }, LV_EVENT_CANCEL, nullptr);
  lv_obj_add_event_cb(s_keys, [](lv_event_t *) { soundPlay("tap"); }, LV_EVENT_PRESSED, nullptr);
  hide(s_ask, true);
  hide(s_pick, true);
}

// ---------- buttons ----------
void uiSetting(const char *action) {
  auto is = [&](const char *name) { return !strcmp(action + 1, name); };
  if (is("effects")) g_set.effects = !g_set.effects;
  if (is("callouts")) g_set.callouts = !g_set.callouts;
  if (is("voice")) g_set.voice = !g_set.voice;
  if (is("effects") || is("callouts") || is("voice")) { showSwitches(); settingsSave(); }
  soundPlay(is("test") ? "ok" : "tap");
  if (is("test") || (is("callouts") && g_set.callouts)) soundPlay("welcome");
  if (is("sleep")) {
    lv_obj_t *note = box(lv_layer_top(), 0, 0, 1024, 600, BG);
    lv_obj_add_flag(note, LV_OBJ_FLAG_CLICKABLE);
    label(note, 0, 250, 1024, &ox30, WHITE, "Going to sleep", LV_TEXT_ALIGN_CENTER);
    label(note, 0, 306, 1024, &ox20, MUTED, "Hold a finger on the screen to wake it", LV_TEXT_ALIGN_CENTER);
    lv_timer_create([](lv_timer_t *) { sleepStart(); }, 2500, nullptr);
  }
  if (is("close")) uiSettings(false);
  if (is("choose") || is("scan")) {
    s_nets.clear();
    lv_obj_clean(s_list);
    s_pickNote.set("Searching...");
    hide(s_pick, false);
    wifiScan();
  }
  if (is("forget")) wifiJoin("", "");
  if (is("pickback")) hide(s_pick, true);
  if (is("askback")) { lv_textarea_set_text(s_password, ""); hide(s_ask, true); }
  if (is("join")) tryJoin();
  if (is("show")) {
    bool hidden = lv_textarea_get_password_mode(s_password);
    lv_textarea_set_password_mode(s_password, !hidden);
    s_show.lamp(hidden);
  }
}

static void refresh(lv_timer_t *) {  // twice a second while the screen is open
  if (lv_obj_has_flag(s_page, LV_OBJ_FLAG_HIDDEN)) return;
  char t[96];
  std::vector<WifiNetwork> found;
  if (wifiScanned(found)) { s_nets = std::move(found); showNetworks(); }

  bool cable = uiOnline() && !linkOnWifi();
  s_usb.set(cable ? "In use" : linkOnWifi() ? "Not connected" : "Waiting for the bridge");
  s_usb.tint(cable ? GREEN : MUTED);

  WifiState w = wifiState();
  static const char *SAY[] = {"Not set up", "Starting the radio...", "Joining", "", "Wrong password for", "Cannot find", "The radio does not start"};
  if (w == WIFI_JOINED) {
    int dbm = wifiSignal();
    snprintf(t, sizeof t, "%s%.32s (%s)", linkOnWifi() ? "In use: " : "Ready: ", g_set.ssid, dbm > -67 ? "strong" : dbm > -78 ? "fair" : "weak");
  } else snprintf(t, sizeof t, "%s%s%.32s", SAY[w], w == WIFI_NOT_SET || w == WIFI_STARTING || w == WIFI_BROKEN ? "" : " ",
                  w == WIFI_NOT_SET || w == WIFI_STARTING || w == WIFI_BROKEN ? "" : g_set.ssid);
  s_wifiText.set(t);
  s_wifiText.tint(w == WIFI_JOINED ? GREEN : w >= WIFI_BAD_PASSWORD ? RED : w == WIFI_NOT_SET ? MUTED : AMBER);
  uiSettingsBattery();
  s_paired.set(g_set.paired ? "Paired with your PC" : "Connect the cable once with the bridge running");
  s_paired.tint(g_set.paired ? GREEN : AMBER);
  hide(s_forget.o, !g_set.ssid[0]);

  static const char *VOICE[] = {"Off. The microphone is off", "Starting...", "Say \"Computer\", then one of these:", "Listening...",
                                "The voice file is missing: flash the panel again", "The microphone does not answer"};
  VoiceState v = voiceState();
  s_voiceText.set(v == VOICE_READY && s_phrases.last.empty() ? "Start the bridge to load the phrases" : VOICE[v]);
  s_voiceText.tint(v == VOICE_READY ? GREEN : v == VOICE_LISTENING || v == VOICE_STARTING ? AMBER : v == VOICE_OFF ? MUTED : RED);
  showSwitches();
  int width = v == VOICE_OFF ? 0 : (int)constrain(200 * sqrtf(voiceLevel()) * 1.6f, 0.0f, 200.0f);
  lv_obj_set_width(s_level, max(width, 1));
}

void uiSettings(bool open) {
  hide(s_page, !open);
  if (!open) { hide(s_pick, true); hide(s_ask, true); return; }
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
  label(top, 400, 17, 320, &ox14, MUTED, (std::string("Panel software ") + version).c_str(), LV_TEXT_ALIGN_RIGHT);
  static Button close, sleep;
  sleep.make(top, 748, 4, 140, 40, LOOK_TEXT);
  sleep.assign("@sleep", "Sleep", FLAG_DANGER, "");
  button(close, top, 900, 4, 116, 40, "@close", "Close");

  s_main = box(s_page, 0, 48, 1024, 552, BG);
  lv_obj_t *c = card(s_main, 8, 8, 500, 312, "CONNECTION");
  s_usb = row(c, 40, IC_USB, "USB cable");
  s_wifiText = row(c, 74, IC_WIFI, "Wi-Fi");
  s_paired = row(c, 108, IC_LOCK, "Pairing");
  lv_obj_t *note = label(c, 12, 146, 476, &ox16, MUTED,
                         "The cable is always used first. Unplug it, and the panel carries on over Wi-Fi.");
  lv_label_set_long_mode(note, LV_LABEL_LONG_MODE_WRAP);
  lv_obj_set_height(note, 48);
  button(s_choose, c, 12, 228, 232, 66, "@choose", "Choose a Wi-Fi network");
  button(s_forget, c, 256, 228, 232, 66, "@forget", "Forget this network");

  s_batteryCard = card(s_main, 8, 328, 500, 126, "BATTERY");
  s_percent.o = label(s_batteryCard, 12, 36, 120, &ox30, WHITE);
  s_volts.o = label(s_batteryCard, 380, 9, 108, &ox14, MUTED, "", LV_TEXT_ALIGN_RIGHT);
  s_charge.o = label(s_batteryCard, 12, 84, 476, &ox16, TEXT);

  s_brightCard = card(s_main, 8, 462, 500, 82, "BRIGHTNESS");
  label(s_brightCard, 12, 40, 24, &ic20, MUTED, IC_BRIGHT);
  slider(s_brightCard, 58, 44, 410, 5, g_set.bright, [](lv_event_t *e) {
    g_set.bright = slid(e);
    if (lv_event_get_code(e) == LV_EVENT_RELEASED) settingsSave();
  });

  c = card(s_main, 516, 8, 500, 190, "SOUND");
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

  c = card(s_main, 516, 206, 500, 338, "VOICE COMMANDS");
  s_voice.make(c, 12, 36, 234, 66, LOOK_SWITCH);
  s_voice.assign("@voice", "Listen", 0, IC_MIC);
  lv_obj_t *track = box(c, 268, 64, 200, 10, TRACK, 5);
  s_level = box(track, 0, 0, 1, 10, 0x2F7F92, 5);
  s_voiceText.o = label(c, 12, 114, 476, &ox16, MUTED);
  lv_obj_t *list = box(c, 12, 142, 476, 186, PANEL);
  lv_obj_add_flag(list, LV_OBJ_FLAG_SCROLLABLE);
  lv_obj_set_scroll_dir(list, LV_DIR_VER);
  s_phrases.o = label(list, 0, 0, 0, &ox16, TEXT);
  lv_obj_set_width(s_phrases.o, 460);
  lv_label_set_long_mode(s_phrases.o, LV_LABEL_LONG_MODE_WRAP);

  buildPick();
  uiSettingsBattery();
  hide(s_page, true);
  lv_timer_create(refresh, 500, nullptr);
}
