#include "link.h"

#include <WiFi.h>
#include <esp_random.h>
#include <freertos/stream_buffer.h>
#include <lwip/sockets.h>
#include <mbedtls/gcm.h>
#include <mbedtls/md.h>
#include <mbedtls/sha256.h>

#include "settings.h"

static const int PORT = 2950, CHUNK = 2048, TAG = 16;
static const uint32_t HANDSHAKE_MS = 3000, SILENT_MS = 6000;

struct Session {
  int fd = -1;
  bool greeted = false;  // hellos exchanged; it still has to prove that it has the key
  uint32_t bornAt = 0, heardAt = 0;
  mbedtls_gcm_context in, out;
  uint64_t inCount = 0, outCount = 0;
  uint8_t buf[2 + CHUNK + TAG];
  size_t len = 0;
};

static StreamBufferHandle_t s_in, s_out;
static SemaphoreHandle_t s_lock;
static volatile bool s_wifi, s_live, s_powering, s_scan, s_join;
static volatile WifiState s_state = WIFI_NOT_SET;
static std::vector<WifiNetwork> s_found;
static volatile bool s_foundNew;
static char s_keyId[9] = "";
static Session s_a, s_b, *s_now = &s_a, *s_new = &s_b;  // the bridge we talk to, and somebody at the door

// ---------- to the PC ----------
struct Out : Print {
  size_t write(uint8_t c) override { return write(&c, 1); }
  size_t write(const uint8_t *data, size_t n) override {
    if (!s_wifi) return Serial.write(data, n);
    size_t sent = 0;
    while (sent < n && s_live) {
      size_t k = xStreamBufferSend(s_out, data + sent, n - sent, pdMS_TO_TICKS(1000));
      if (!k) break;
      sent += k;
    }
    return n;
  }
};
static Out s_print;
Print &out = s_print;

// In blocks: one byte at a time takes as long as the cable needs to bring the next, and then the loop never gets to the touches.
bool linkRead(bool wifi, char &c) {
  static struct { char bytes[1024]; size_t at, size; } from[2];
  auto &f = from[wifi];
  if (f.at == f.size) {
    f.at = f.size = 0;
    if (wifi) f.size = xStreamBufferReceive(s_in, f.bytes, sizeof f.bytes, 0);
    else if (int n = Serial.available(); n > 0) f.size = Serial.read(f.bytes, min<size_t>(n, sizeof f.bytes));
    if (!f.size) return false;
  }
  c = f.bytes[f.at++];
  return true;
}
void linkUse(bool wifi) { s_wifi = wifi; }
bool linkOnWifi() { return s_wifi; }
bool linkWifiLive() { return s_live; }

// ---------- the shared key ----------
static void nameKey() {
  uint8_t h[32];
  mbedtls_sha256(g_set.key, sizeof g_set.key, h, 0);
  if (g_set.paired) snprintf(s_keyId, sizeof s_keyId, "%02x%02x%02x%02x", h[0], h[1], h[2], h[3]);
}
const char *linkKeyId() { return s_keyId; }

void linkPair(const char *hex) {
  uint8_t key[32];
  if (strlen(hex) != 64) return;
  for (int i = 0; i < 32; i++) {
    char two[3] = {hex[2 * i], hex[2 * i + 1], 0}, *end;
    key[i] = strtoul(two, &end, 16);
    if (*end) return;
  }
  memcpy(g_set.key, key, sizeof key);
  g_set.paired = true;
  nameKey();
  settingsSave();
}

static void deriveKey(const char *direction, const uint8_t *theirs, const uint8_t *ours, uint8_t *key) {
  uint8_t text[12 + 32];
  memcpy(text, direction, 12);
  memcpy(text + 12, theirs, 16);
  memcpy(text + 28, ours, 16);
  mbedtls_md_hmac(mbedtls_md_info_from_type(MBEDTLS_MD_SHA256), g_set.key, sizeof g_set.key, text, sizeof text, key);
}

static void nonce(uint64_t count, uint8_t *n) {
  memset(n, 0, 4);
  for (int i = 0; i < 8; i++) n[4 + i] = count >> (56 - 8 * i);
}

// ---------- one connection ----------
static void hangUp(Session &s) {
  if (s.fd >= 0) close(s.fd);
  if (s.greeted) { mbedtls_gcm_free(&s.in); mbedtls_gcm_free(&s.out); }
  s.fd = -1;
  s.greeted = false;
  s.len = 0;
}

static bool sendAll(int fd, const uint8_t *data, size_t n) {
  while (n) {
    int k = send(fd, data, n, 0);  // waits up to the 2 s set in answer()
    if (k <= 0) return false;
    data += k;
    n -= k;
  }
  return true;
}

static bool greet(Session &s) {
  uint8_t reply[20], key[32];
  if (memcmp(s.buf, "SCC1", 4) || !g_set.paired) return false;
  memcpy(reply, "SCP1", 4);
  esp_fill_random(reply + 4, 16);
  mbedtls_gcm_init(&s.in);
  mbedtls_gcm_init(&s.out);
  s.greeted = true;
  s.inCount = s.outCount = 0;
  deriveKey("bridge>panel", s.buf + 4, reply + 4, key);
  mbedtls_gcm_setkey(&s.in, MBEDTLS_CIPHER_ID_AES, key, 256);
  deriveKey("panel>bridge", s.buf + 4, reply + 4, key);
  mbedtls_gcm_setkey(&s.out, MBEDTLS_CIPHER_ID_AES, key, 256);
  return sendAll(s.fd, reply, sizeof reply);
}

static bool receive(Session &s) {  // false: hang up
  static uint8_t plain[CHUNK];
  size_t want = !s.greeted ? 20 : s.len < 2 ? 2 : 2 + (s.buf[0] << 8 | s.buf[1]);
  int k = recv(s.fd, s.buf + s.len, want - s.len, MSG_DONTWAIT);
  if (k == 0 || (k < 0 && errno != EAGAIN && errno != EWOULDBLOCK)) return false;
  if (k > 0) s.len += k;
  if (s.len < want) return true;
  if (!s.greeted) {
    s.len = 0;
    return greet(s);
  }
  if (want == 2) {
    int n = s.buf[0] << 8 | s.buf[1];
    return n > TAG && n <= CHUNK + TAG;
  }
  size_t n = want - 2 - TAG;
  uint8_t iv[12];
  nonce(s.inCount++, iv);
  if (mbedtls_gcm_auth_decrypt(&s.in, n, iv, 12, nullptr, 0, s.buf + 2 + n, TAG, s.buf + 2, plain)) return false;
  s.len = 0;
  s.heardAt = millis();
  if (&s == s_new) {  // it has the key: it takes over from the one before
    hangUp(*s_now);
    std::swap(s_now, s_new);
    uint8_t old[64];
    while (xStreamBufferReceive(s_out, old, sizeof old, 0)) {}
    xStreamBufferSend(s_in, "\n", 1, pdMS_TO_TICKS(1000));  // ends any half line from the last one
    s_live = true;
  }
  for (size_t at = 0; at < n;) {
    size_t sent = xStreamBufferSend(s_in, plain + at, n - at, pdMS_TO_TICKS(2000));
    if (!sent) return false;
    at += sent;
  }
  return true;
}

static bool transmit(Session &s) {
  static uint8_t plain[CHUNK], frame[2 + CHUNK + TAG];
  for (size_t n; (n = xStreamBufferReceive(s_out, plain, CHUNK, 0)) > 0;) {
    uint8_t iv[12];
    nonce(s.outCount++, iv);
    frame[0] = (n + TAG) >> 8;
    frame[1] = (n + TAG) & 255;
    if (mbedtls_gcm_crypt_and_tag(&s.out, MBEDTLS_GCM_ENCRYPT, n, iv, 12, nullptr, 0, plain, frame + 2, TAG, frame + 2 + n)) return false;
    if (!sendAll(s.fd, frame, n + 2 + TAG)) return false;
  }
  return true;
}

// ---------- Wi-Fi ----------
static void onWifi(arduino_event_id_t event, arduino_event_info_t info) {
  if (event == ARDUINO_EVENT_WIFI_STA_GOT_IP) s_state = WIFI_JOINED;
  if (event != ARDUINO_EVENT_WIFI_STA_DISCONNECTED || !g_set.ssid[0]) return;
  int why = info.wifi_sta_disconnected.reason;
  if (why == WIFI_REASON_ASSOC_LEAVE) return;  // our own doing
  s_state = why == WIFI_REASON_4WAY_HANDSHAKE_TIMEOUT || why == WIFI_REASON_HANDSHAKE_TIMEOUT || why == WIFI_REASON_AUTH_FAIL ||
            why == WIFI_REASON_MIC_FAILURE ? WIFI_BAD_PASSWORD : why == WIFI_REASON_NO_AP_FOUND ? WIFI_NOT_FOUND : WIFI_JOINING;
}

static bool radio() {  // the radio is a second chip on the board, an ESP32-C6
  static bool on;
  if (on) return true;
  s_state = WIFI_STARTING;
  s_powering = true;
  vTaskDelay(pdMS_TO_TICKS(250));  // the main loop dims the screen
  WiFi.persistent(false);
  WiFi.onEvent(onWifi);
  WiFi.setHostname("sc-cockpit");
  WiFi.setPins(18, 19, 17, 16, 15, 14, 32);
  on = WiFi.mode(WIFI_STA);
  if (!on) {  // the first boards had the four data lines the other way round
    WiFi.setPins(18, 19, 14, 15, 16, 17, 32);
    on = WiFi.mode(WIFI_STA);
  }
  if (on) WiFi.setAutoReconnect(true);
  vTaskDelay(pdMS_TO_TICKS(300));
  s_powering = false;
  if (!on) s_state = WIFI_BROKEN;
  return on;
}

static void scan() {
  int n = radio() ? WiFi.scanNetworks() : 0;
  std::vector<WifiNetwork> list;
  for (int i = 0; i < n; i++) {  // strongest first; the same name on several boxes shows once
    std::string name = WiFi.SSID(i).c_str();
    bool known = name.empty();
    for (WifiNetwork &x : list) known |= x.name == name;
    if (!known) list.push_back({name, (int)WiFi.RSSI(i), WiFi.encryptionType(i) == WIFI_AUTH_OPEN});
  }
  WiFi.scanDelete();
  xSemaphoreTake(s_lock, portMAX_DELAY);
  s_found = std::move(list);
  s_foundNew = true;
  xSemaphoreGive(s_lock);
  if (!g_set.ssid[0] && s_state != WIFI_BROKEN) s_state = WIFI_NOT_SET;
  else if (WiFi.status() == WL_CONNECTED) s_state = WIFI_JOINED;
}

static void join() {
  if (!g_set.ssid[0]) {
    if (s_state != WIFI_NOT_SET && s_state != WIFI_BROKEN) WiFi.disconnect();
    s_state = WIFI_NOT_SET;
    return;
  }
  if (!radio()) return;
  WiFi.disconnect();
  s_state = WIFI_JOINING;
  WiFi.begin(g_set.ssid, g_set.pass[0] ? g_set.pass : nullptr);
}

static int openSocket(int type) {
  int fd = socket(AF_INET, type, 0), yes = 1;
  if (fd < 0) return -1;
  setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &yes, sizeof yes);
  sockaddr_in at = {};
  at.sin_family = AF_INET;
  at.sin_port = htons(PORT);
  if (bind(fd, (sockaddr *)&at, sizeof at) || (type == SOCK_STREAM && listen(fd, 2))) { close(fd); return -1; }
  return fd;
}

static void answer(int door) {
  int fd = accept(door, nullptr, nullptr), yes = 1;
  if (fd < 0) return;
  hangUp(*s_new);
  timeval wait = {2, 0};
  setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &yes, sizeof yes);
  setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &wait, sizeof wait);
  s_new->fd = fd;
  s_new->bornAt = millis();
}

static void called(int udp) {
  char ask[32];
  sockaddr_in from;
  socklen_t size = sizeof from;
  int n = recvfrom(udp, ask, sizeof ask, MSG_DONTWAIT, (sockaddr *)&from, &size);
  if (n != 13 || !s_keyId[0] || memcmp(ask, "SCCP?", 5) || memcmp(ask + 5, s_keyId, 8)) return;
  ask[4] = '!';
  sendto(udp, ask, n, 0, (sockaddr *)&from, size);
}

static void network(void *) {
  int door = -1, udp = -1;
  if (g_set.ssid[0]) s_join = true;
  bool fast = false;
  for (;;) {
    if (s_join) { s_join = false; join(); }
    if (s_scan) { s_scan = false; scan(); }
    if (s_state != WIFI_JOINED || WiFi.status() != WL_CONNECTED) {
      hangUp(*s_now);
      hangUp(*s_new);
      s_live = false;
      for (int *fd : {&door, &udp}) if (*fd >= 0) { close(*fd); *fd = -1; }
      static uint32_t triedAt;  // the network may be back, or out of reach for a while
      if (g_set.ssid[0] && s_state != WIFI_BROKEN && millis() - triedAt > 20000) {
        triedAt = millis();
        if (WiFi.status() != WL_CONNECTED) s_join = true;
      }
      vTaskDelay(pdMS_TO_TICKS(100));
      continue;
    }
    if (door < 0) door = openSocket(SOCK_STREAM);
    if (udp < 0) udp = openSocket(SOCK_DGRAM);
    if (door < 0 || udp < 0) { vTaskDelay(pdMS_TO_TICKS(500)); continue; }
    if (fast != s_live) {  // the radio naps between messages when nobody is connected
      fast = s_live;
      WiFi.setSleep(!fast);
    }
    fd_set ready;
    FD_ZERO(&ready);
    int top = 0;
    for (int fd : {door, udp, s_now->fd, s_new->fd}) if (fd >= 0) { FD_SET(fd, &ready); top = max(top, fd); }
    timeval wait = {0, s_live ? 5000 : 100000};
    if (select(top + 1, &ready, nullptr, nullptr, &wait) > 0) {
      if (s_now->fd >= 0 && FD_ISSET(s_now->fd, &ready) && !receive(*s_now)) { hangUp(*s_now); s_live = false; }
      if (s_new->fd >= 0 && FD_ISSET(s_new->fd, &ready) && !receive(*s_new)) hangUp(*s_new);
      if (FD_ISSET(udp, &ready)) called(udp);
      if (FD_ISSET(door, &ready)) answer(door);
    }
    if (s_live && (!transmit(*s_now) || millis() - s_now->heardAt > SILENT_MS)) { hangUp(*s_now); s_live = false; }
    if (s_new->fd >= 0 && millis() - s_new->bornAt > HANDSHAKE_MS) hangUp(*s_new);
  }
}

void linkBegin() {
  nameKey();
  s_lock = xSemaphoreCreateMutex();
  s_in = xStreamBufferCreateWithCaps(65536, 1, MALLOC_CAP_SPIRAM);
  s_out = xStreamBufferCreateWithCaps(16384, 1, MALLOC_CAP_SPIRAM);
  xTaskCreatePinnedToCore(network, "link", 8192, nullptr, 5, nullptr, 0);
}

WifiState wifiState() { return s_state; }
bool wifiPowering() { return s_powering; }
int wifiSignal() { return s_state == WIFI_JOINED ? WiFi.RSSI() : 0; }
std::string wifiAddress() { return s_state == WIFI_JOINED ? WiFi.localIP().toString().c_str() : ""; }

void wifiJoin(const char *name, const char *password) {
  strlcpy(g_set.ssid, name, sizeof g_set.ssid);
  strlcpy(g_set.pass, password, sizeof g_set.pass);
  settingsSave();
  s_join = true;
}
void wifiScan() { s_scan = true; }
bool wifiScanned(std::vector<WifiNetwork> &list) {
  if (!s_foundNew) return false;
  xSemaphoreTake(s_lock, portMAX_DELAY);
  list = s_found;
  s_foundNew = false;
  xSemaphoreGive(s_lock);
  return true;
}

void linkSelfTest() {
  uint8_t zero[16] = {}, one[16], key[32], iv[12], text[32], tag[16];
  memset(one, 1, sizeof one);
  deriveKey("bridge>panel", zero, one, key);
  mbedtls_gcm_context g;
  mbedtls_gcm_init(&g);
  mbedtls_gcm_setkey(&g, MBEDTLS_CIPHER_ID_AES, key, 256);
  nonce(7, iv);
  int bad = mbedtls_gcm_crypt_and_tag(&g, MBEDTLS_GCM_ENCRYPT, 20, iv, 12, nullptr, 0, (const uint8_t *)"the panel says hello", text, 16, tag);
  uint8_t back[20];
  if (!bad) bad = mbedtls_gcm_auth_decrypt(&g, 20, iv, 12, nullptr, 0, tag, 16, text, back) || memcmp(back, "the panel says hello", 20);
  mbedtls_gcm_free(&g);
  out.printf(">{\"t\":\"crypt\",\"ok\":%s,\"v\":\"", bad ? "false" : "true");
  for (int i = 0; i < 20; i++) out.printf("%02x", text[i]);
  for (uint8_t b : tag) out.printf("%02x", b);
  out.print("\"}\n");
}
