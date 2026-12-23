// SC Cockpit panel. Talks to the PC bridge over the USB cable, one JSON message per line.
//   PC -> panel:  {"t":"s",...} live values   a0/a/a1 button list   q page buttons   r press result
//                 hi (who are you)   bl (backlight)   i0/i/i1 ship picture   page, tap, shot, perf (testing)
//   panel -> PC:  lines starting with '>': hello, press, log, and the screenshot
#include <Arduino.h>
#include <ArduinoJson.h>
#include <lvgl.h>

#include <mbedtls/base64.h>
#include <miniz.h>

#include <vector>

#include "board.h"
#include "ui.h"

static const char *VERSION = "0.4.2";
static const uint32_t BAUD = 921600, OFFLINE_MS = 3000, DIM_MS = 120000;
static const int BRIGHT = 85, DIMMED = 12;

static char s_line[16384];
static size_t s_len;
static bool s_tooLong;
static uint32_t s_lastState, s_pressId;
static int s_bright = BRIGHT;

static void hello() {
  Serial.printf(">{\"t\":\"hello\",\"dev\":\"sc-panel\",\"fw\":\"%s\",\"touch\":%d,\"heap\":%u,\"psram\":%u,\"err\":\"%s\"}\n",
                VERSION, boardTouchAddress(), (unsigned)ESP.getFreeHeap(), (unsigned)ESP.getFreePsram(), boardError());
}

// A ship picture: "i0" announces it, "i" carries numbered pieces, "i1" unpacks and shows it. If pieces went
// missing on the way, the answer lists them and the bridge sends those again, then "i1".
static const size_t PIECE = 1500;
static uint8_t *s_packed;
static size_t s_packedSize;
static std::vector<bool> s_have;

static void shipBegin(size_t size) {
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
  String missing;
  if (s_packedSize == size)
    for (size_t k = 0; k < s_have.size(); k++) if (!s_have[k]) missing += (missing.length() ? "," : "") + String(k);
  bool ok = s_packedSize == size && size && !missing.length();
  if (ok) {
    ok = shipUnpack();
    shipBegin(0);
    uiShip(ok, boxes);
  }
  Serial.printf(">{\"t\":\"ship\",\"ok\":%s,\"miss\":[%s]}\n", ok ? "true" : "false", missing.c_str());
}

static void perf() {  // averages since the last time it was asked
  static uint32_t at, frames, ms;
  uint32_t now = millis(), f = boardFrames() - frames, d = boardDrawMs() - ms;
  Serial.printf(">{\"t\":\"perf\",\"fps\":%.1f,\"draw_ms\":%.1f,\"heap\":%u}\n", f * 1000.0f / max<uint32_t>(now - at, 1),
                (float)d / max<uint32_t>(f, 1), (unsigned)ESP.getFreeHeap());
  at = now; frames = boardFrames(); ms = boardDrawMs();
}

static void onPress(const char *action, uint32_t holdMs) {
  Serial.printf(">{\"t\":\"press\",\"id\":%u,\"a\":\"%s\",\"h\":%u}\n", (unsigned)++s_pressId, action, (unsigned)holdMs);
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
      if (send) { uint16_t p[2] = {(uint16_t)run, fb[i]}; Serial.write((uint8_t *)p, 4); }
      pairs++;
      i += run;
    }
    return pairs;
  };
  Serial.printf(">SHOT %d %d %u\n", SCREEN_W, SCREEN_H, (unsigned)(pass(false) * 4));
  pass(true);
  Serial.print("\n");
}

static void handle(char *line) {
  static JsonDocument doc;
  if (deserializeJson(doc, line)) return;  // noise on the wire: skip the line
  JsonObjectConst m = doc.as<JsonObjectConst>();
  const char *t = m["t"] | "";
  if (!strcmp(t, "s")) { s_lastState = millis(); uiState(m); }
  else if (!strcmp(t, "a0")) uiActionsBegin();
  else if (!strcmp(t, "a")) uiActionsAdd(m["c"] | "Other", m["i"] | "", m["l"]);
  else if (!strcmp(t, "a1")) uiActionsEnd();
  else if (!strcmp(t, "q")) uiButtons(m["p"] | "f", m["l"]);
  else if (!strcmp(t, "r")) uiResult(m["ok"] | false, m["m"] | "");
  else if (!strcmp(t, "hi")) hello();
  else if (!strcmp(t, "bl")) s_bright = constrain(m["v"] | BRIGHT, 5, 100);
  else if (!strcmp(t, "page")) uiPage(m["n"] | 0);
  else if (!strcmp(t, "tap")) {
    int x = m["x"] | 0, y = m["y"] | 0;
    boardFakeTouch(x, y, m["x2"] | x, m["y2"] | y, m["ms"] | 120);
  }
  else if (!strcmp(t, "perf")) perf();
  else if (!strcmp(t, "i0")) shipBegin(m["n"] | 0);
  else if (!strcmp(t, "i")) shipPiece(m["k"] | 9999, m["d"] | "");
  else if (!strcmp(t, "i1")) shipEnd(m["n"] | 0, m["b"]);
  else if (!strcmp(t, "shot")) screenshot();
}

static void readSerial() {
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n') {
      s_line[s_len] = 0;
      if (!s_tooLong && s_line[0] == '{') handle(s_line);
      s_len = 0;
      s_tooLong = false;
    } else if (s_len < sizeof(s_line) - 1) s_line[s_len++] = c;
    else s_tooLong = true;
  }
}

void setup() {
  Serial.setRxBufferSize(65536);
  Serial.setTxBufferSize(2048);
  Serial.begin(BAUD);
  Serial.setRxFIFOFull(32);  // empty the 128-byte hardware buffer early, or bytes get lost while drawing
  if (!boardBegin()) {
    for (;;) { hello(); delay(2000); }
  }
  uiBegin(onPress);
  uiOffline("Waiting for the bridge on the PC");
  lv_timer_handler();
  boardBacklight(BRIGHT);
  hello();
}

void loop() {
  readSerial();
  uint32_t quiet = millis() - s_lastState;
  static bool offline = true;
  if (offline != (quiet > OFFLINE_MS || !s_lastState)) {
    offline = !offline;
    if (offline) uiOffline("Lost the bridge. Start it on the PC.");
  }
  static int level = BRIGHT;
  int want = offline && quiet > DIM_MS ? DIMMED : s_bright;
  if (want != level) { level = want; boardBacklight(level); }
  lv_timer_handler();
  delay(2);
}
