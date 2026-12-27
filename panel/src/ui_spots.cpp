// The places you saved. Type /showlocation in the game's chat and this comes up; a name saves the place you are at.
#include <Arduino.h>
#include <lvgl.h>

#include <vector>

#include "sound.h"
#include "ui.h"
#include "widgets.h"

struct Spot { int id; std::string name, place, when, away, x, y, z; };
static std::vector<Spot> s_spots, s_coming;
static std::string s_herePlace, s_hereWhen, s_typed;
static lv_obj_t *s_page, *s_hereCard, *s_oneCard, *s_list, *s_long, *s_none, *s_typing;
static Text s_here, s_hereNote, s_howTo, s_saveAs, s_count, s_oneName, s_onePlace, s_oneWhen, s_oneAway, s_oneAt[3], s_ask, s_field;
static Button s_save[9], s_guide, s_rename, s_delete, s_done;
static int s_target = -1;        // the spot you are guided to
static int s_open = -1;          // the id of the spot shown on the left; -1: the place you are at
static bool s_known, s_byItself;  // the bridge has them; the page came up because you typed the command

static const char *NAMES[] = {"Cave", "Wreck", "Ore", "Loot", "Outpost", "My ship", "My body", "Meeting point"};
static const int LONGEST = 24;

static const Spot *shown() {
  for (const Spot &s : s_spots) if (s.id == s_open) return &s;
  return nullptr;
}

static void showLeft() {
  const Spot *one = shown();
  if (!one) s_open = -1;
  hide(s_hereCard, one);
  hide(s_oneCard, !one);
  if (one) {
    s_oneName.set(one->name.c_str());
    s_onePlace.set(one->place.c_str());
    s_oneWhen.set(("Saved " + one->when).c_str());
    s_oneAway.set((one->away + (isdigit(one->away[0]) ? " away" : "")).c_str());
    s_oneAt[0].set(("X  " + one->x).c_str());
    s_oneAt[1].set(("Y  " + one->y).c_str());
    s_oneAt[2].set(("Z  " + one->z).c_str());
    s_guide.assign(("@spot>" + std::to_string(one->id)).c_str(), one->id == s_target ? "Stop guiding" : "Guide me back", 0, "");
    s_delete.assign(("@spot-" + std::to_string(one->id)).c_str(), "Delete", FLAG_DANGER, "");
    return;
  }
  bool here = !s_herePlace.empty();
  s_here.set(here ? s_herePlace.c_str() : "Not known yet");
  s_hereNote.set(here ? ("At " + s_hereWhen + ". Moved since? Type it again.").c_str() : "Type this in the game's chat:");
  s_howTo.set(here ? "" : "/showlocation");
  s_saveAs.set(here ? "SAVE THIS SPOT AS" : "");
  for (Button &b : s_save) hide(b.o, !here);
}

// Only the rows you can see exist, and they move along as you scroll: fifty of them take the panel most of a second to make.
static const int ROWS = 9, STEP = 64;
static struct { lv_obj_t *o; Text name, place, away, when; int id; } s_row[ROWS];

static void placeRows() {
  int first = max(0, (int)lv_obj_get_scroll_y(s_list) / STEP);
  for (int k = first; k < first + ROWS; k++) {
    auto &r = s_row[k % ROWS];
    bool there = k < (int)s_spots.size();
    hide(r.o, !there);
    if (!there) continue;
    const Spot &s = s_spots[k];
    bool on = s.id == s_open;
    r.id = s.id;
    lv_obj_set_y(r.o, k * STEP);
    lv_obj_set_style_bg_color(r.o, C(on ? 0x14323B : CELL), 0);
    lv_obj_set_style_border_color(r.o, C(on ? g_accent : LINE), 0);
    r.name.set(s.name.c_str());
    r.place.set(s.place.c_str());
    r.away.set(s.away.c_str());
    r.when.set(s.when.c_str());
  }
}

static void showList() {
  hide(s_none, !s_spots.empty());
  lv_obj_set_height(s_long, max(1, (int)s_spots.size() * STEP - 6));
  lv_obj_update_layout(s_list);
  int most = max(0, (int)s_spots.size() * STEP - 6 - (int)lv_obj_get_height(s_list));
  if (lv_obj_get_scroll_y(s_list) > most) lv_obj_scroll_to_y(s_list, most, LV_ANIM_OFF);
  placeRows();
  char t[24];
  snprintf(t, sizeof t, "%d of 50", (int)s_spots.size());
  s_count.set(t);
}

static void buildList(lv_obj_t *p) {
  s_list = box(p, 8, 36, 536, 492, PANEL);
  lv_obj_add_flag(s_list, LV_OBJ_FLAG_SCROLLABLE);
  lv_obj_set_scroll_dir(s_list, LV_DIR_VER);
  lv_obj_add_event_cb(s_list, [](lv_event_t *) { placeRows(); }, LV_EVENT_SCROLL, nullptr);
  s_long = box(s_list, 0, 0, 1, 1, PANEL);  // as tall as all rows together, so the list can scroll
  s_none = label(s_list, 4, 4, 528, &ox16, MUTED, "Nothing saved yet");
  for (auto &r : s_row) {
    r.o = box(s_list, 0, 0, 536, 58, CELL, 4);
    border(r.o, LINE);
    lv_obj_set_style_bg_color(r.o, C(0x1F4C5A), LV_STATE_PRESSED);
    label(r.o, 12, 18, 24, &ic20, MUTED, IC_PIN);
    r.name.o = label(r.o, 44, 8, 330, &ox20, TEXT);
    r.place.o = label(r.o, 44, 34, 330, &ox14, MUTED);
    r.away.o = label(r.o, 380, 8, 136, &ox20, WHITE, "", LV_TEXT_ALIGN_RIGHT);
    r.when.o = label(r.o, 380, 34, 136, &ox14, MUTED, "", LV_TEXT_ALIGN_RIGHT);
    lv_obj_add_event_cb(r.o, [](lv_event_t *e) {
      soundPlay("tap");
      s_open = *(int *)lv_event_get_user_data(e);
      s_byItself = false;
      showLeft();
      showList();
    }, LV_EVENT_CLICKED, &r.id);
  }
}

// ---------- typing a name ----------
static void showTyped() {
  std::string t = s_typed;
  if (!t.empty()) t[0] = toupper(t[0]);
  s_field.set((t + "_").c_str());
  bool can = t.find_first_not_of(' ') != std::string::npos;
  s_done.assign(!can ? "@mynothing" : s_open < 0 ? ("@spot+" + t).c_str() : ("@spot=" + std::to_string(s_open) + ":" + t).c_str(), "Save", 0, "");
}

static void type(const char *with) {
  s_typed = with;
  for (char &c : s_typed) c = tolower(c);
  s_ask.set(s_open < 0 ? "Name this spot" : "New name");
  showTyped();
  hide(s_typing, false);
}

static void onKey(lv_event_t *e) {
  lv_obj_t *keys = (lv_obj_t *)lv_event_get_target(e);
  uint32_t n = lv_buttonmatrix_get_selected_button(keys);
  const char *key = n == LV_BUTTONMATRIX_BUTTON_NONE ? nullptr : lv_buttonmatrix_get_button_text(keys, n);
  if (!key) return;
  soundPlay("tap");
  if (!strcmp(key, "DELETE")) { if (!s_typed.empty()) s_typed.pop_back(); }
  else if (s_typed.size() < LONGEST) s_typed += !strcmp(key, "SPACE") ? ' ' : (char)tolower(*key);
  showTyped();
}

static void button(Button &b, lv_obj_t *p, int x, int y, int w, int h, const char *action, const char *text, int flags = 0) {
  b.make(p, x, y, w, h, LOOK_TEXT);
  b.assign(action, text, flags, "");
}

void uiSpotsBegin(lv_obj_t *screen) {
  s_page = box(screen, 0, 48, 1024, 552, BG);
  lv_obj_add_flag(s_page, LV_OBJ_FLAG_CLICKABLE);
  lv_obj_remove_flag(s_page, LV_OBJ_FLAG_GESTURE_BUBBLE);  // a swipe here changes no tab

  s_hereCard = card(s_page, 8, 8, 448, 456, "WHERE YOU ARE");
  s_here.o = label(s_hereCard, 12, 36, 424, &ox20, WHITE);
  s_hereNote.o = label(s_hereCard, 12, 66, 424, &ox14, MUTED);
  s_howTo.o = label(s_hereCard, 12, 96, 424, &ox30, WHITE);
  s_saveAs.o = label(s_hereCard, 12, 100, 424, &ox14, MUTED);
  for (int i = 0; i < 8; i++)
    button(s_save[i], s_hereCard, 12 + i % 2 * 216, 126 + i / 2 * 64, 208, 56, (std::string("@spot+") + NAMES[i]).c_str(), NAMES[i]);
  button(s_save[8], s_hereCard, 12, 388, 424, 56, "@mytype", "Type a name");

  s_oneCard = card(s_page, 8, 8, 448, 456, "SAVED SPOT");
  s_oneName.o = label(s_oneCard, 12, 36, 424, &ox30, WHITE);
  s_onePlace.o = label(s_oneCard, 12, 80, 424, &ox20, TEXT);
  s_oneWhen.o = label(s_oneCard, 12, 110, 424, &ox16, MUTED);
  s_oneAway.o = label(s_oneCard, 12, 142, 424, &ox30, AMBER);
  label(s_oneCard, 12, 194, 424, &ox14, MUTED, "FROM THE MIDDLE OF THE STAR SYSTEM");
  for (int i = 0; i < 3; i++) s_oneAt[i].o = label(s_oneCard, 12, 216 + i * 26, 424, &ox20, TEXT);
  s_guide.make(s_oneCard, 12, 308, 424, 72, LOOK_TEXT);
  button(s_rename, s_oneCard, 156, 388, 136, 56, "@myrename", "Rename");
  s_delete.make(s_oneCard, 300, 388, 136, 56, LOOK_TEXT);
  static Button back, close;
  button(back, s_oneCard, 12, 388, 136, 56, "@myback", "Back");
  button(close, s_page, 8, 472, 448, 72, "@myclose", "Close");

  lv_obj_t *c = card(s_page, 464, 8, 552, 536, "SAVED SPOTS");
  s_count.o = label(c, 400, 9, 140, &ox14, MUTED, "", LV_TEXT_ALIGN_RIGHT);
  buildList(c);

  s_typing = box(s_page, 0, 0, 1024, 552, BG);
  lv_obj_add_flag(s_typing, LV_OBJ_FLAG_CLICKABLE);
  s_ask.o = label(s_typing, 32, 14, 600, &ox20, TEXT);
  lv_obj_t *f = box(s_typing, 32, 48, 640, 56, 0x0A1115, 4);
  border(f, 0x3E8494);
  s_field.o = label(f, 14, 10, 612, &ox30, WHITE);
  static Button cancel;
  s_done.make(s_typing, 684, 48, 150, 56, LOOK_TEXT);
  button(cancel, s_typing, 842, 48, 150, 56, "@mystop", "Back");
  static const char *const MAP[] = {"1", "2", "3", "4", "5", "6", "7", "8", "9", "0", "\n", "Q", "W", "E", "R", "T", "Y", "U", "I", "O", "P", "\n",
                                    "A", "S", "D", "F", "G", "H", "J", "K", "L", "-", "\n", "Z", "X", "C", "V", "B", "N", "M", "\n", "SPACE", "DELETE", ""};
  lv_obj_t *keys = lv_buttonmatrix_create(s_typing);
  lv_obj_remove_style_all(keys);
  lv_obj_set_pos(keys, 8, 122);
  lv_obj_set_size(keys, 1008, 424);
  lv_obj_set_style_pad_gap(keys, 6, 0);
  lv_obj_set_style_text_font(keys, &ox20, LV_PART_ITEMS);
  lv_obj_set_style_text_color(keys, C(TEXT), LV_PART_ITEMS);
  lv_obj_set_style_bg_color(keys, C(CELL), LV_PART_ITEMS);
  lv_obj_set_style_bg_opa(keys, LV_OPA_COVER, LV_PART_ITEMS);
  lv_obj_set_style_border_color(keys, C(0x233540), LV_PART_ITEMS);
  lv_obj_set_style_border_width(keys, 1, LV_PART_ITEMS);
  lv_obj_set_style_radius(keys, 6, LV_PART_ITEMS);
  lv_obj_set_style_bg_color(keys, C(0x1F4C5A), LV_PART_ITEMS | LV_STATE_PRESSED);
  lv_buttonmatrix_set_map(keys, MAP);
  lv_buttonmatrix_set_button_width(keys, 37, 3);  // SPACE
  lv_obj_add_event_cb(keys, onKey, LV_EVENT_VALUE_CHANGED, nullptr);
  hide(s_typing, true);
  hide(s_page, true);
  showLeft();
  showList();
}

bool uiSpotsKnown() { return s_known; }

void uiSpotsOpen(bool open) {
  if (!s_page) return;
  if (!open && lv_obj_has_flag(s_page, LV_OBJ_FLAG_HIDDEN)) return;
  buttonsDisarm();
  hide(s_typing, true);
  hide(s_page, !open);
  s_open = -1;
  s_byItself = false;
  lv_obj_scroll_to_y(s_list, 0, LV_ANIM_OFF);
  showLeft();
  showList();
}

void uiSpotsLeave() {  // the tab under it changed by itself: get out of the way, unless you are typing
  if (s_page && !lv_obj_has_flag(s_page, LV_OBJ_FLAG_HIDDEN) && lv_obj_has_flag(s_typing, LV_OBJ_FLAG_HIDDEN)) uiSpotsOpen(false);
}

void uiSpotsAction(const char *what) {  // its own buttons, "@my..."
  auto is = [&](const char *name) { return !strcmp(what, name); };
  if (is("close")) uiSpotsOpen(false);
  if (is("type")) type("");
  if (is("rename")) if (const Spot *s = shown()) type(s->name.c_str());
  if (is("stop")) hide(s_typing, true);
  if (is("back")) { s_open = -1; showLeft(); showList(); }
}

void uiSpots(JsonObjectConst m) {
  const char *t = m["t"] | "";
  if (!strcmp(t, "sp0")) {
    s_coming.clear();
    s_herePlace = m["h"][0] | "";
    s_hereWhen = m["h"][1] | "";
    s_target = m["g"] | -1;
  } else if (!strcmp(t, "sp")) {
    for (JsonArrayConst a : m["l"].as<JsonArrayConst>())
      s_coming.push_back({a[0] | 0, a[1] | "", a[2] | "", a[3] | "", a[4] | "", a[5] | "", a[6] | "", a[7] | ""});
  } else {
    if (!s_known) { s_known = true; uiSpotsShown(); }
    s_spots = std::move(s_coming);
    s_coming.clear();
    int opens = m["o"] | 0;
    bool typing = !lv_obj_has_flag(s_typing, LV_OBJ_FLAG_HIDDEN);
    if (opens == 1 && !typing) {
      bool was = !lv_obj_has_flag(s_page, LV_OBJ_FLAG_HIDDEN);
      uiSpotsOpen(true);
      s_byItself = !was;
      soundPlay("tab");
      return;
    }
    if (opens == 3 || (opens == 2 && s_byItself)) { uiSpotsOpen(false); return; }  // saved or guiding: back to what you were doing
    if (opens == 2 || (typing && s_open >= 0)) hide(s_typing, true);
    showLeft();
    showList();
  }
}
