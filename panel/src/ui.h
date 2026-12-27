// The cockpit pages. The bridge sends ready-to-draw values; this only draws them and reports presses.
#pragma once
#include <ArduinoJson.h>
#include <lvgl.h>

typedef void (*PressHandler)(const char *action, uint32_t holdMs);

void uiBegin(PressHandler onPress, const char *version);
void uiState(JsonObjectConst s);                               // "s": live values
void uiActionsBegin();                                         // "a0": forget the button list
void uiActionsAdd(const char *category, const char *icon, JsonArrayConst list);  // "a": [[name, label, flags], ...]
void uiActionsEnd();                                           // "a1": redraw the All page
void uiButtons(const char *page, JsonArrayConst list, int modes);  // "q": [[name, label, flags, icon], ...]; the first few are modes
void uiResult(bool ok, const char *text);                      // "r": answer to a press
void uiOffline(const char *why);                               // no data from the bridge
// The ship picture: three SHIP_SIZE x SHIP_SIZE brightness layers (hull, engine glow, headlights).
static const int SHIP_SIZE = 472, SHIP_BYTES = SHIP_SIZE * SHIP_SIZE * 3;
uint8_t *uiShipBuffer();                                       // unpack the layers here, then call uiShip
void uiShip(bool ok, JsonArrayConst flames);                   // flames: [[x, y, w, h], ...] boxes that flicker
void uiIdleShip();                                              // shrink what is in uiShipBuffer for the idle page. May run on the other core
void uiPage(int page);                                         // 0 flight, 1 ship, 2 pilot, 3 all, 4 combat or turret, 5 mining, salvage or scan
void uiPick(int page);                                         // the same, but you asked for it: a hit later does not take it away
bool uiOnline();                                               // the bridge is sending
void uiListening(bool on);                                     // "Computer" was heard: waiting for the rest
void uiBattery();                                              // g_battery changed
// Over the pages (ui_more.cpp)
void uiMoneyBegin(lv_obj_t *page);
void uiMoneyOpen(bool open);
void uiMoney(JsonObjectConst m);                               // "mny": what you made this session
// The places you saved (ui_spots.cpp)
void uiSpotsBegin(lv_obj_t *screen);
void uiSpots(JsonObjectConst m);                               // "sp0", "sp", "sp1": the list, and whether to show it
void uiSpotsOpen(bool open);
void uiSpotsLeave();
void uiSpotsAction(const char *what);
bool uiSpotsKnown();
void uiSpotsShown();                                           // ui.cpp: the pin beside the place appears
void uiBoomBegin(lv_obj_t *screen);
void uiToastOff();
bool uiBoomShown();
void uiBoom(JsonArrayConst a);                                 // a self-destruct started from here
void uiBoomHide();
void uiBoomTick();
// The settings screen (ui_settings.cpp)
void uiSettings(bool open);
void uiSetting(const char *action);                            // one of its buttons, "@..."
void uiPhrases(const char *text);                              // what you can say, for the list on it
void uiSettingsBegin(const char *version);
void uiSettingsBattery();
