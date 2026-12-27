// SC Cockpit panel. Talks to the PC bridge over the USB cable or Wi-Fi (link.h), one JSON message per line.
//   PC -> panel:  {"t":"s",...} live values   a0/a/a1 button list   q page buttons   r press result
//                 hi (who are you)   pair (the shared key, cable only)   i0/i/i1 ship picture   snd (play a sound)
//                 v0/v/v1 phrases for voice commands   page (show a tab)
//                 testing: bl (backlight), set (a setting), tap, shot, perf, au (sound for the voice commands), crypt
//   panel -> PC:  lines starting with '>': hello, press, said (a phrase was heard), log, and the screenshot
#include <Arduino.h>
#include <ArduinoJson.h>
#include <lvgl.h>

#include <mbedtls/base64.h>
#include <miniz.h>

#include <vector>

#include "battery.h"
#include "board.h"
#include "link.h"
#include "settings.h"
#include "sound.h"
#include "ui.h"
#include "voice.h"

static const char *VERSION = "0.7.0";
static const uint32_t BAUD = 921600, OFFLINE_MS = 3000, DIM_MS = 120000;
static const uint32_t DARK_MS = 600000;  // on the battery with no bridge for this long: screen off, a touch brings it back
static const int DIMMED = 12, WIFI_START = 30;

struct Line { char text[16384]; size_t len; bool tooLong; };
static Line *s_lines;  // [2]: from the cable, from Wi-Fi. In the big memory: the fast one is needed for Wi-Fi and voice
static uint32_t s_lastState, s_lastIdle, s_pressId;
static std::string s_idle;  // why the bridge has nothing to show: no game, or its menu
static std::vector<VoicePhrase> s_phrases;

static void hello() {
  out.printf(">{\"t\":\"hello\",\"dev\":\"sc-panel\",\"fw\":\"%s\",\"touch\":%d,\"heap\":%u,\"psram\":%u,\"err\":\"%s\",\"kid\":\"%s\",\"ip\":\"%s\","
             "\"wifi\":%d,\"voice\":%d,\"bat\":%d,\"mv\":%d,\"bs\":%d}\n",
             VERSION, boardTouchAddress(), (unsigned)ESP.getFreeHeap(), (unsigned)ESP.getFreePsram(), boardError(), linkKeyId(),
             wifiAddress().c_str(), (int)wifiState(), (int)voiceState(), g_battery.present ? g_battery.percent : -1, g_battery.mv,
             g_battery.raw);
}

// A ship picture: "i0" announces it, "i" carries numbered pieces, "i1" unpacks and shows it. If pieces went
// missing on the way, the answer lists them and the bridge sends those again, then "i1".
static const size_t PIECE = 1500;
static uint8_t *s_packed;
static size_t s_packedSize;
static std::vector<bool> s_have;

enum { UNPACK_IDLE, UNPACKING, UNPACKED, UNPACK_FAILED };
static volatile int s_unpack = UNPACK_IDLE;
static JsonDocument s_boxes;
static bool s_forIdle;  // it is for the idle page

static void shipBegin(size_t size) {
  while (s_unpack == UNPACKING) delay(1);  // the last one is still being read
  s_unpack = UNPACK_IDLE;
  free(s_packed);
  s_packed = size && size < 400000 ? (uint8_t *)ps_malloc(size) : nullptr;
  s_packedSize = s_packed ? size : 0;
  s_have.assign((s_packedSize + PIECE - 1) / PIECE, false);
}

static void shipPiece(size_t k, const char *b64) {
  if (k >= s_have.size()) return;
  size_t n = 0, want = min(PIECE, s_packedSize - k * PIECE);
  if (!mbedtls_base64_decode(s_packed + k * PIECE, want, &n, (const uint8_t *)b64, strlen(b64)) && n == want) s_have[k] = true;
}

static bool shipUnpack() {
  tinfl_decompressor *z = (tinfl_decompressor *)malloc(sizeof(tinfl_decompressor));
  uint8_t *to = uiShipBuffer();
  size_t in = s_packedSize, out = SHIP_BYTES;
  bool ok = false;
  if (z && to) {
    tinfl_init(z);
    ok = tinfl_decompress(z, s_packed, &in, to, to, &out, TINFL_FLAG_PARSE_ZLIB_HEADER | TINFL_FLAG_COMPUTE_ADLER32 |
                          TINFL_FLAG_USING_NON_WRAPPING_OUTPUT_BUF) == TINFL_STATUS_DONE && out == (size_t)SHIP_BYTES;
  }
  free(z);
  return ok;
}

static void shipEnd(size_t size, JsonArrayConst boxes) {
  if (s_unpack != UNPACK_IDLE) return;  // it answers when that is done
  String missing;
  if (s_packedSize == size)
    for (size_t k = 0; k < s_have.size(); k++) if (!s_have[k]) missing += (missing.length() ? "," : "") + String(k);
  if (s_packedSize == size && size && !missing.length()) {
    s_boxes.set(boxes);
    uiShip(false, JsonArrayConst());  // the old picture is in the same memory
    s_unpack = UNPACKING;
    // On the other core: it takes up to half a second, and a tap in that time would be lost.
    auto work = [](void *) { bool ok = shipUnpack(); if (ok && s_forIdle) uiIdleShip(); s_unpack = ok ? UNPACKED : UNPACK_FAILED; vTaskDelete(nullptr); };
    if (xTaskCreatePinnedToCore(work, "unpack", 6144, nullptr, 1, nullptr, 0) == pdPASS) return;
    s_unpack = UNPACK_FAILED;
    return;
  }
  out.printf(">{\"t\":\"ship\",\"ok\":false,\"miss\":[%s]}\n", missing.c_str());
}

static void shipTick() {
  if (s_unpack != UNPACKED && s_unpack != UNPACK_FAILED) return;
  bool ok = s_unpack == UNPACKED;
  s_unpack = UNPACK_IDLE;
  shipBegin(0);
  if (!s_forIdle) uiShip(ok, s_boxes.as<JsonArrayConst>());
  out.printf(">{\"t\":\"ship\",\"ok\":%s,\"miss\":[]}\n", ok ? "true" : "false");
}

static void perf() {  // averages since the last time it was asked
  static uint32_t at, frames, ms;
  uint32_t now = millis(), f = boardFrames() - frames, d = boardDrawMs() - ms;
  out.printf(">{\"t\":\"perf\",\"fps\":%.1f,\"draw_ms\":%.1f,\"heap\":%u}\n", f * 1000.0f / max<uint32_t>(now - at, 1),
             (float)d / max<uint32_t>(f, 1), (unsigned)ESP.getFreeHeap());
  at = now; frames = boardFrames(); ms = boardDrawMs();
}

static void onPress(const char *action, uint32_t holdMs) {
  if (!strncmp(action, "@tab", 4)) { out.printf(">{\"t\":\"tab\",\"n\":%d}\n", atoi(action + 4)); return; }  // you picked this page
  if (!strcmp(action, "@bounce")) { out.printf(">{\"t\":\"bounce\"}\n"); return; }  // the idle page wants another ship
  if (!strncmp(action, "@stray", 6)) { out.printf(">{\"t\":\"stray\",\"a\":\"%s\"}\n", action + 6); return; }  // a touch it ignored
  if (action[0] == '@' && strcmp(action, "@role") && strcmp(action, "@money") && strncmp(action, "@spot", 5)) { uiSetting(action); return; }  // a button on the settings screen
  soundPlay("tap");
  out.printf(">{\"t\":\"press\",\"id\":%u,\"a\":\"%s\",\"h\":%u}\n", (unsigned)++s_pressId, action, (unsigned)holdMs);
}

// Sends the screen image as run-length pairs (count, colour), so the PC can see exactly what is drawn.
static void screenshot() {
  const uint16_t *fb = boardFrontBuffer();
  const size_t total = SCREEN_W * SCREEN_H;
  auto pass = [&](bool send) {
    size_t pairs = 0;
    for (size_t i = 0; i < total;) {
      size_t run = 1;
      while (i + run < total && run < 65535 && fb[i + run] == fb[i]) run++;
      if (send) { uint16_t p[2] = {(uint16_t)run, fb[i]}; out.write((uint8_t *)p, 4); }
      pairs++;
      i += run;
    }
    return pairs;
  };
  out.printf(">SHOT %d %d %u\n", SCREEN_W, SCREEN_H, (unsigned)(pass(false) * 4));
  pass(true);
  out.print("\n");
}

static void setting(const char *k, int v) {  // for testing; not kept unless something else saves
  if (!strcmp(k, "voice")) g_set.voice = v;
  else if (!strcmp(k, "effects")) g_set.effects = v;
  else if (!strcmp(k, "callouts")) g_set.callouts = v;
  else if (!strcmp(k, "volume")) g_set.volume = constrain(v, 0, 100);
  else if (!strcmp(k, "wake")) voiceWakeAt(v / 100.0f);
  else if (!strcmp(k, "open")) uiSettings(v);
  else if (!strcmp(k, "save")) settingsSave();
}

// Plays a sound and sends back what the microphone heard: how the speaker really sounds. Voice commands must be on.
static void record(const char *name) {
  static const size_t N = 16000 * 3 / 512 * 512;
  static int16_t *pcm = (int16_t *)ps_malloc(N * 2);
  voiceRecord(pcm, N);
  delay(300);
  uint32_t start = millis(), took = 0;
  soundPlay(name);
  while (!voiceRecorded() && millis() - start < 6000) {
    if (!took && millis() - start > 50 && !soundBusy()) took = millis() - start;
    delay(5);
  }
  out.printf(">REC %u %u\n", (unsigned)(N * 2), (unsigned)took);
  out.write((uint8_t *)pcm, N * 2);
  out.print("\n");
}

// A recording for the voice commands to hear, in pieces of 1024 samples. "au1" plays it, or says which are missing.
static void clip(JsonObjectConst m) {
  static const size_t PIECES = 100, SAMPLES = 1024;
  static int16_t *pcm = (int16_t *)ps_malloc(PIECES * SAMPLES * 2);
  static bool have[PIECES];
  size_t n = 0, k = m["k"] | 999, count = m["n"] | 0;
  const char *b64 = m["d"] | "";
  if (*b64) {
    if (k < PIECES) have[k] = !mbedtls_base64_decode((uint8_t *)(pcm + k * SAMPLES), SAMPLES * 2, &n, (const uint8_t *)b64, strlen(b64)) && n == SAMPLES * 2;
    return;
  }
  String missing;
  count = min(count, PIECES);
  for (size_t i = 0; i < count; i++) if (!have[i]) missing += (missing.length() ? "," : "") + String(i);
  if (!missing.length()) { memset(have, 0, sizeof have); voiceClip(pcm, count * SAMPLES); }
  out.printf(">{\"t\":\"clip\",\"miss\":[%s],\"least\":%u}\n", missing.c_str(), (unsigned)ESP.getMinFreeHeap());
}

static void handle(char *line, bool wifi) {
  static JsonDocument doc;
  if (deserializeJson(doc, line)) return;  // noise on the wire: skip the line
  JsonObjectConst m = doc.as<JsonObjectConst>();
  const char *t = m["t"] | "";
  linkUse(wifi);
  if (!strcmp(t, "s")) { s_lastState = millis(); uiState(m); }
  else if (!strcmp(t, "idle")) { s_lastIdle = millis(); s_idle = m["m"] | ""; }
  else if (!strcmp(t, "a0")) uiActionsBegin();
  else if (!strcmp(t, "a")) uiActionsAdd(m["c"] | "Other", m["i"] | "", m["l"]);
  else if (!strcmp(t, "a1")) uiActionsEnd();
  else if (!strcmp(t, "q")) uiButtons(m["p"] | "f", m["l"], m["m"] | 4);
  else if (!strcmp(t, "r")) {
    bool ok = m["ok"] | false;
    if (!ok) soundPlay("error");
    uiResult(ok, m["m"] | "");
  }
  else if (!strcmp(t, "mny")) uiMoney(m);
  else if (!strncmp(t, "sp", 2)) uiSpots(m);
  else if (!strcmp(t, "hi")) hello();
  else if (!strcmp(t, "snd")) soundPlay(m["n"] | "");
  else if (!strcmp(t, "v0")) s_phrases.clear();
  else if (!strcmp(t, "v")) {  // [[number, "PHRASE"], ...]
    for (JsonArrayConst p : m["l"].as<JsonArrayConst>()) if (s_phrases.size() < 150) s_phrases.push_back({p[1] | "", p[0] | 0});
  }
  else if (!strcmp(t, "v1")) { uiPhrases(m["l"] | ""); voicePhrases(std::move(s_phrases)); s_phrases.clear(); }
  else if (!strcmp(t, "pair")) { if (!wifi) linkPair(m["k"] | ""); hello(); }
  else if (!strcmp(t, "bl")) g_set.bright = constrain(m["v"] | g_set.bright, 5, 100);
  else if (!strcmp(t, "set")) setting(m["k"] | "", m["v"] | 0);
  else if (!strcmp(t, "au") || !strcmp(t, "au1")) clip(m);
  else if (!strcmp(t, "crypt")) linkSelfTest();
  else if (!strcmp(t, "rec")) record(m["n"] | "");
  else if (!strcmp(t, "page")) uiPick(m["n"] | 0);
  else if (!strcmp(t, "tap")) {
    int x = m["x"] | 0, y = m["y"] | 0;
    boardFakeTouch(x, y, m["x2"] | x, m["y2"] | y, m["ms"] | 120);
  }
  else if (!strcmp(t, "perf")) perf();
  else if (!strcmp(t, "i0")) { shipBegin(m["n"] | 0); s_forIdle = m["idle"] | false; }
  else if (!strcmp(t, "i")) shipPiece(m["k"] | 9999, m["d"] | "");
  else if (!strcmp(t, "i1")) shipEnd(m["n"] | 0, m["b"]);
  else if (!strcmp(t, "shot")) screenshot();
}

static void readLink(bool wifi) {
  Line &l = s_lines[wifi];
  for (char c; linkRead(wifi, c);) {
    if (c == '\n') {
      l.text[l.len] = 0;
      if (!l.tooLong && l.text[0] == '{') handle(l.text, wifi);
      l.len = 0;
      l.tooLong = false;
    } else if (l.len < sizeof(l.text) - 1) l.text[l.len++] = c;
    else l.tooLong = true;
  }
}

static void listen(bool offline) {  // what the voice commands heard
  for (VoiceEvent e; voiceEvent(e);) {
    if (e.what == VoiceEvent::WAKE) { uiListening(true); out.printf(">{\"t\":\"woke\"}\n"); }
    else if (offline) uiResult(false, s_lastIdle && millis() - s_lastIdle <= OFFLINE_MS ? s_idle.c_str() : "No bridge to send it to");
    else if (e.what == VoiceEvent::PHRASE) {
      soundPlay("ok");
      uiListening(false);
      out.printf(">{\"t\":\"said\",\"id\":%d,\"p\":%.2f}\n", e.id, e.sure);
    } else {
      soundPlay("missed");
      uiResult(false, "Did not catch that");
      out.printf(">{\"t\":\"said\",\"id\":-1,\"near\":%d,\"p\":%.2f}\n", e.id, e.sure);
    }
  }
}

static void power(bool offline, uint32_t quiet) {
  static int level = -1;
  static bool warned;
  if (batteryTick()) uiBattery();
  bool draining = g_battery.present && g_battery.state == BAT_IN_USE;
  if (!draining || g_battery.percent > 20) warned = false;
  else if (g_battery.percent <= 15 && !warned) {
    warned = true;
    soundPlay("battery_low");
    uiResult(false, "Panel battery low");
  }
  int want = g_set.bright;
  if (lv_display_get_inactive_time(nullptr) > DIM_MS) uiSettings(false);  // left open, it would stand still for hours
  if (offline && quiet > DIM_MS && lv_display_get_inactive_time(nullptr) > 30000)
    want = draining && quiet > DARK_MS ? 0 : min(DIMMED, want);
  if (wifiPowering()) want = min(want, WIFI_START);
  if (want != level) boardBacklight(level = want);
}

void setup() {
  heap_caps_malloc_extmem_enable(BIG_MEMORY_FROM);
  Serial.setRxBufferSize(65536);
  Serial.setTxBufferSize(2048);
  Serial.begin(BAUD);
  Serial.setRxFIFOFull(32);  // empty the 128-byte hardware buffer early, or bytes get lost while drawing
  s_lines = (Line *)ps_calloc(2, sizeof(Line));
  settingsLoad();
  linkBegin();
  if (!boardBegin()) {
    for (;;) { hello(); delay(2000); }
  }
  soundBegin();
  voiceBegin();
  uiBegin(onPress, VERSION);
  uiOffline("Waiting for the bridge on the PC");
  lv_timer_handler();
  hello();
}

void loop() {
  readLink(false);
  readLink(true);
  uint32_t quiet = millis() - s_lastState;
  static int away = 2;  // 0 showing the game, 1 the bridge has nothing to show, 2 no bridge
  int was = away;
  away = s_lastState && quiet <= OFFLINE_MS ? 0 : s_lastIdle && millis() - s_lastIdle <= OFFLINE_MS ? 1 : 2;
  bool offline = away > 0;
  if (!offline != !was) {  // nothing else makes a sound on the idle page
    soundPlay(offline ? "link_down" : "link_up");
    voicePause(offline);
  }
  if (away == 1) uiOffline(s_idle.c_str());
  else if (away == 2 && was != 2) uiOffline("Lost the bridge. Start it on the PC.");
  listen(offline);
  power(offline, quiet);
  shipTick();
  lv_timer_handler();
  delay(2);
}
