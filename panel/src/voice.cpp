#include "voice.h"

#include <Arduino.h>
#include <ESP_I2S.h>
#include <esp_heap_caps.h>
#include <esp_partition.h>

#include <algorithm>

#include "board.h"
#include "settings.h"
#include "sound.h"

extern "C" {
#include "esp_afe_sr_models.h"
#include "esp_mn_models.h"
#include "esp_mn_speech_commands.h"
#include "esp_wn_models.h"
#include "flite_g2p.h"
#include "model_path.h"
}

static const int PIN_CLOCK = 24, PIN_DATA = 26, RATE = 16000, FRAME = 512;  // a frame is 32 ms
static const float SURE = 0.12f;  // measured with five voices: see docs/DEVELOPMENT.md
static volatile float s_wakeAt = 0.50f;
static volatile bool s_wakeChanged;
static volatile bool s_paused = true;  // until there is a game
static const int LISTEN_MS = 5760, LISTEN_PRIORITY = 4;
// You may say it in one breath, but "Computer" is only recognised when it is over. So the last 1.4 s is kept and
// played to the command model again, which knows every phrase both with and without "Computer" in front.
static const int PAST = 64, REPLAY = 45;

static const esp_afe_sr_iface_t *s_afe;
static esp_afe_sr_data_t *s_afeData;
static const esp_mn_iface_t *s_model;
static model_iface_data_t *s_modelData;
static I2SClass s_mic;
static int16_t *volatile s_rec;
static volatile size_t s_recLeft;
static QueueHandle_t s_events;
static SemaphoreHandle_t s_lock;
static std::vector<VoicePhrase> s_new;
static volatile bool s_changed, s_micOn, s_listening;
static volatile VoiceState s_state = VOICE_OFF;
static volatile float s_level;
static const int16_t *volatile s_clip;
static volatile size_t s_clipLeft;

static void tell(decltype(VoiceEvent::what) what, int id = 0, float sure = 0) {
  VoiceEvent e = {what, id, sure};
  xQueueSend(s_events, &e, 0);
}

// While one of these exists, the smallest blocks come from the 32 MB chip too: the phrases are many thousands of them.
struct UseBigMemory {
  UseBigMemory() { heap_caps_malloc_extmem_enable(16); }
  ~UseBigMemory() { heap_caps_malloc_extmem_enable(BIG_MEMORY_FROM); }
};

static void learn() {  // turn the bridge's phrases into sounds
  xSemaphoreTake(s_lock, portMAX_DELAY);
  std::vector<VoicePhrase> list = s_new;
  s_changed = false;
  xSemaphoreGive(s_lock);
  static std::vector<VoicePhrase> known;  // the bridge sends them at every start, mostly the same ones
  if (std::equal(list.begin(), list.end(), known.begin(), known.end(),
                 [](const VoicePhrase &a, const VoicePhrase &b) { return a.id == b.id && a.say == b.say; })) return;
  uint32_t start = millis();
  vTaskPrioritySet(nullptr, tskIDLE_PRIORITY);  // it takes seconds, and a core that never idles for 5 s is restarted
  UseBigMemory big;
  esp_mn_commands_clear();
  for (const VoicePhrase &p : list)
    for (const char *before : {"", "COMPUTER "}) {
      std::string say = before + p.say;
      char *sounds = flite_g2p(say.c_str(), 1);
      if (sounds) esp_mn_commands_phoneme_add(p.id, say.c_str(), sounds);
      free(sounds);
    }
  esp_mn_error_t *bad = esp_mn_commands_update();
  if (bad && bad->num) Serial.printf("panel: %d phrases not understood\n", bad->num);
  vTaskPrioritySet(nullptr, LISTEN_PRIORITY);
  Serial.printf("panel: %u phrases learned in %lu ms\n", (unsigned)list.size(), millis() - start);
  known = std::move(list);
}

static float loudness(const int16_t *x) {
  float sum = 0;
  for (int i = 0; i < FRAME; i++) sum += (float)x[i] * x[i];
  return sqrtf(sum / FRAME) / 32768;
}

static bool hear(int16_t *frame) {  // false when the phrase, or the time for it, is over
  esp_mn_state_t s = s_model->detect(s_modelData, frame);
  if (s == ESP_MN_STATE_DETECTING) return true;
  esp_mn_results_t *r = s == ESP_MN_STATE_DETECTED ? s_model->get_results(s_modelData) : nullptr;
  if (r && r->num && r->prob[0] >= SURE) tell(VoiceEvent::PHRASE, r->command_id[0], r->prob[0]);
  else tell(VoiceEvent::MISSED, r && r->num ? r->command_id[0] : -1, r && r->num ? r->prob[0] : 0);
  s_listening = false;
  s_afe->enable_wakenet(s_afeData);
  return false;
}

static void listener(void *) {
  static int16_t (*past)[FRAME] = (int16_t(*)[FRAME])ps_malloc(PAST * FRAME * 2);
  uint32_t n = 0, wokeAt = 0;
  int quiet = 0;
  float floor = 0.01f;
  bool answered = false;
  for (;;) {
    if (s_changed && !s_listening) learn();
    if (s_wakeChanged) { s_wakeChanged = false; s_afe->set_wakenet_threshold(s_afeData, 1, s_wakeAt); }
    afe_fetch_result_t *r = s_afe->fetch(s_afeData);
    if (!r || r->ret_value == ESP_FAIL) { vTaskDelay(1); continue; }
    memcpy(past[n++ % PAST], r->data, FRAME * 2);
    float loud = loudness(r->data);
    if (s_listening) {
      // Nothing said straight after "Computer": a chirp says go ahead.
      quiet = loud < max(floor * 2, 0.002f) ? quiet + 1 : 0;
      if (!answered && quiet >= 11 && n - wokeAt < 40) { answered = true; soundPlay("wake"); }
      if (n - wokeAt >= 40) answered = true;
      hear(r->data);
      continue;
    }
    floor = loud < floor ? loud * 0.2f + floor * 0.8f : floor * 1.004f + 1e-6f;
    if (r->wakeup_state != WAKENET_DETECTED || !g_set.voice || s_paused) continue;
    s_listening = true;
    answered = false;
    quiet = 0;
    wokeAt = n;
    tell(VoiceEvent::WAKE);
    s_afe->disable_wakenet(s_afeData);
    s_model->clean(s_modelData);
    for (int i = min<int>(REPLAY, n); i >= 1; i--) if (!hear(past[(n - i) % PAST])) break;
  }
}

static bool load() {
  uint32_t count = 0;  // the voice file is a separate part of the flash, and may not be there
  const esp_partition_t *part = esp_partition_find_first(ESP_PARTITION_TYPE_DATA, ESP_PARTITION_SUBTYPE_ANY, "model");
  if (!part || esp_partition_read(part, 0, &count, 4) != ESP_OK || count < 2 || count > 20) return false;
  UseBigMemory big;
  srmodel_list_t *files = esp_srmodel_init("model");
  char *name = files && files->num ? esp_srmodel_filter(files, ESP_MN_PREFIX, ESP_MN_ENGLISH) : nullptr;
  if (!name || !esp_srmodel_filter(files, ESP_WN_PREFIX, nullptr)) return false;
  afe_config_t *c = afe_config_init("M", files, AFE_TYPE_SR, AFE_MODE_LOW_COST);
  c->memory_alloc_mode = AFE_MEMORY_ALLOC_MORE_PSRAM;
  c->vad_init = false;
  c->afe_perferred_core = 0;
  c->wakenet_mode = DET_MODE_95;
  s_afe = esp_afe_handle_from_config(c);
  s_afeData = s_afe->create_from_config(c);
  s_model = esp_mn_handle_from_name(name);
  s_modelData = s_model->create(name, LISTEN_MS);
  if (!s_afeData || !s_modelData || s_afe->get_feed_chunksize(s_afeData) != FRAME ||
      s_afe->get_fetch_chunksize(s_afeData) != FRAME || s_model->get_samp_chunksize(s_modelData) != FRAME) return false;
  s_afe->set_wakenet_threshold(s_afeData, 1, s_wakeAt);
  esp_mn_commands_alloc(s_model, s_modelData);
  return true;
}

static void microphone(void *) {  // feeds the listener while voice commands are on
  static int16_t frame[FRAME];
  bool loaded = false;
  for (;;) {
    if (!g_set.voice) {
      if (s_micOn) s_mic.end();
      s_micOn = false;
      s_level = 0;
      if (s_state != VOICE_OFF) s_state = VOICE_OFF;
      vTaskDelay(pdMS_TO_TICKS(100));
      continue;
    }
    if (!loaded) {  // 3.5 MB of models: only read when somebody wants them
      if (s_state == VOICE_NO_FILE) { vTaskDelay(pdMS_TO_TICKS(500)); continue; }
      s_state = VOICE_STARTING;
      if (!load()) { s_state = VOICE_NO_FILE; continue; }
      loaded = true;
      xTaskCreatePinnedToCore(listener, "listen", 8192, nullptr, LISTEN_PRIORITY, nullptr, 0);
    }
    if (!s_micOn) {
      s_mic.setPinsPdmRx(PIN_CLOCK, PIN_DATA);
      s_micOn = s_mic.begin(I2S_MODE_PDM_RX, RATE, I2S_DATA_BIT_WIDTH_16BIT, I2S_SLOT_MODE_MONO, I2S_STD_SLOT_LEFT);
      if (!s_micOn) { s_state = VOICE_NO_MIC; vTaskDelay(pdMS_TO_TICKS(2000)); continue; }
    }
    s_state = s_listening ? VOICE_LISTENING : VOICE_READY;
    s_mic.readBytes((char *)frame, sizeof frame);  // this also sets the pace
    if (s_recLeft >= FRAME) {
      memcpy(s_rec, frame, sizeof frame);
      s_rec += FRAME;
      s_recLeft -= FRAME;
    }
    if (s_clipLeft >= FRAME) {  // mixed with the room, so a test hears the panel's own sounds as well
      for (int i = 0; i < FRAME; i++) frame[i] = constrain(frame[i] + s_clip[i], -32768, 32767);
      s_clip += FRAME;
      s_clipLeft -= FRAME;
    }
    // Do not listen to ourselves. The chirp is left out: people start talking while it sounds.
    if (soundBusy()) memset(frame, 0, sizeof frame);
    s_level = max(loudness(frame), s_level * 0.8f);
    s_afe->feed(s_afeData, frame);
  }
}

void voiceBegin() {
  s_events = xQueueCreate(8, sizeof(VoiceEvent));
  s_lock = xSemaphoreCreateMutex();
  xTaskCreatePinnedToCore(microphone, "mic", 12288, nullptr, 5, nullptr, 0);
}

void voicePhrases(std::vector<VoicePhrase> &&list) {
  xSemaphoreTake(s_lock, portMAX_DELAY);
  s_new = std::move(list);
  s_changed = true;
  xSemaphoreGive(s_lock);
}

void voiceWakeAt(float sure) { s_wakeAt = sure; s_wakeChanged = s_afeData; }
void voicePause(bool on) { s_paused = on; }
VoiceState voiceState() { return s_state; }
bool voiceEvent(VoiceEvent &e) { return xQueueReceive(s_events, &e, 0); }
void voiceRecord(int16_t *to, size_t n) { s_recLeft = 0; s_rec = to; s_recLeft = n; }
bool voiceRecorded() { return s_recLeft < FRAME; }
void voiceClip(const int16_t *samples, size_t n) { s_clipLeft = 0; s_clip = samples; s_clipLeft = n; }
float voiceLevel() { return s_level; }
