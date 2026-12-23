// The cockpit pages. The bridge sends ready-to-draw values; this only draws them and reports presses.
#pragma once
#include <ArduinoJson.h>

typedef void (*PressHandler)(const char *action, uint32_t holdMs);

void uiBegin(PressHandler onPress);
void uiState(JsonObjectConst s);                               // "s": live values
void uiActionsBegin();                                         // "a0": forget the button list
void uiActionsAdd(const char *category, const char *icon, JsonArrayConst list);  // "a": [[name, label, flags], ...]
void uiActionsEnd();                                           // "a1": redraw the All page
void uiButtons(const char *page, JsonArrayConst list);         // "q": [[name, label, flags, icon], ...]
void uiResult(bool ok, const char *text);                      // "r": answer to a press
void uiOffline(const char *why);                               // no data from the bridge
// The ship picture: three SHIP_SIZE x SHIP_SIZE brightness layers (hull, engine glow, headlights).
static const int SHIP_SIZE = 472, SHIP_BYTES = SHIP_SIZE * SHIP_SIZE * 3;
uint8_t *uiShipBuffer();                                       // unpack the layers here, then call uiShip
void uiShip(bool ok, JsonArrayConst flames);                   // flames: [[x, y, w, h], ...] boxes that flicker
void uiPage(int page);                                         // 0 flight, 1 ship, 2 pilot, 3 all, 4 combat or turret, 5 mining, salvage or scan
