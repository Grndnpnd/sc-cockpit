#include "sound.h"

#include <Arduino.h>
#include <ESP_I2S.h>

#include "settings.h"

static const int PIN_AMP_OFF = 30, PIN_CLOCK = 22, PIN_SIDE = 21, PIN_DATA = 23, RATE = 24000, BLOCK = 240;
extern const uint8_t PACK[] asm("_binary_src_assets_sounds_bin_start");

struct Entry { char name[16]; uint32_t spoken, at, samples; };
struct Player {  // unpacks one sound (IMA ADPCM, 4 bits a sample)
  const uint8_t *from = nullptr;
  uint32_t samples = 0, pos = 0;
  int guess = 0, step = 0;
  void start(const Entry &e) { from = PACK + e.at; samples = e.samples; pos = 0; guess = step = 0; }
  bool on() const { return pos < samples; }
  int next() {
    static const int16_t STEPS[89] = {7, 8, 9, 10, 11, 12, 13, 14, 16, 17, 19, 21, 23, 25, 28, 31, 34, 37, 41, 45, 50, 55, 60, 66,
      73, 80, 88, 97, 107, 118, 130, 143, 157, 173, 190, 209, 230, 253, 279, 307, 337, 371, 408, 449, 494, 544, 598, 658, 724, 796,
      876, 963, 1060, 1166, 1282, 1411, 1552, 1707, 1878, 2066, 2272, 2499, 2749, 3024, 3327, 3660, 4026, 4428, 4871, 5358, 5894,
      6484, 7132, 7845, 8630, 9493, 10442, 11487, 12635, 13899, 15289, 16818, 18500, 20350, 22385, 24623, 27086, 29794, 32767};
    static const int8_t MOVES[8] = {-1, -1, -1, -1, 2, 4, 6, 8};
    if (!on()) return 0;
    int code = pos & 1 ? from[pos / 2] >> 4 : from[pos / 2] & 15, size = STEPS[step], diff = size >> 3;
    pos++;
    if (code & 4) diff += size;
    if (code & 2) diff += size >> 1;
    if (code & 1) diff += size >> 2;
    guess = constrain(code & 8 ? guess - diff : guess + diff, -32768, 32767);
    step = constrain(step + MOVES[code & 7], 0, 88);
    return guess;
  }
};

static QueueHandle_t s_wanted;
static volatile uint32_t s_quietAt;
static volatile bool s_playing, s_loud;  // loud: anything but the chirp that says "go ahead"

static const Entry *entries(uint32_t &count) {
  memcpy(&count, PACK, 4);
  return (const Entry *)(PACK + 4);
}

static void player(void *) {
  static I2SClass out;
  static int16_t block[BLOCK * 2];
  static uint8_t lines[4];
  Player effect, voice;
  int waiting = 0;
  uint32_t count;
  const Entry *list = entries(count);
  out.setPins(PIN_CLOCK, PIN_SIDE, PIN_DATA);
  if (!out.begin(I2S_MODE_STD, RATE, I2S_DATA_BIT_WIDTH_16BIT, I2S_SLOT_MODE_STEREO)) vTaskDelete(nullptr);
  for (;;) {
    uint8_t k;
    bool idle = !effect.on() && !voice.on() && !waiting;
    if (idle && s_playing) {  // let the last bit out, then switch the amplifier off: no hiss, less battery
      memset(block, 0, sizeof block);
      for (int i = 0; i < 12; i++) out.write((uint8_t *)block, sizeof block);
      digitalWrite(PIN_AMP_OFF, HIGH);
      if (s_loud) s_quietAt = millis();
      s_loud = false;
      s_playing = false;
    }
    while (xQueueReceive(s_wanted, &k, idle ? portMAX_DELAY : 0)) {
      idle = false;
      if (strcmp(list[k].name, "wake")) s_loud = true;
      if (!list[k].spoken) effect.start(list[k]);
      else if (waiting < 4) lines[waiting++] = k;
      if (!s_playing) digitalWrite(PIN_AMP_OFF, LOW);
      s_playing = true;
    }
    // A spoken line waits for the one before it, and for an alarm; short clicks do not hold it up.
    if (waiting && !voice.on() && !(effect.on() && effect.samples > RATE * 4 / 10)) {
      voice.start(list[lines[0]]);
      memmove(lines, lines + 1, --waiting);
    }
    int gain = g_set.volume * g_set.volume;  // of 10000
    for (int i = 0; i < BLOCK; i++) {
      int sum = (effect.next() + voice.next()) * gain / 10000;  // not inside constrain(): that macro runs it three times
      int v = constrain(sum, -32768, 32767);
      block[2 * i] = block[2 * i + 1] = v;
    }
    out.write((uint8_t *)block, sizeof block);
  }
}

void soundBegin() {
  pinMode(PIN_AMP_OFF, OUTPUT);
  digitalWrite(PIN_AMP_OFF, HIGH);
  s_wanted = xQueueCreate(8, 1);
  xTaskCreatePinnedToCore(player, "sound", 4096, nullptr, 6, nullptr, 0);
}

void soundPlay(const char *name) {
  uint32_t count;
  const Entry *list = entries(count);
  if (!s_wanted || !g_set.volume) return;
  for (uint8_t k = 0; k < count; k++)
    if (!strncmp(list[k].name, name, sizeof list[k].name)) {
      if (list[k].spoken ? g_set.callouts : g_set.effects) xQueueSend(s_wanted, &k, 0);
      return;
    }
}

bool soundBusy() { return (s_playing && s_loud) || (s_quietAt && millis() - s_quietAt < 150); }
