#include "settings.h"

#include <Preferences.h>

Settings g_set;
static Preferences s_store;

void settingsLoad() {
  s_store.begin("panel");
  g_set.effects = s_store.getBool("effects", g_set.effects);
  g_set.callouts = s_store.getBool("callouts", g_set.callouts);
  g_set.voice = s_store.getBool("voice", g_set.voice);
  g_set.server = s_store.getBool("server", g_set.server);
  g_set.volume = constrain((int)s_store.getInt("volume", g_set.volume), 0, 100);
  g_set.bright = constrain((int)s_store.getInt("bright", g_set.bright), 5, 100);
  s_store.getString("ssid", g_set.ssid, sizeof g_set.ssid);
  s_store.getString("pass", g_set.pass, sizeof g_set.pass);
  g_set.paired = s_store.getBytes("key", g_set.key, sizeof g_set.key) == sizeof g_set.key;
}

void settingsSave() {  // values that did not change are not written again
  auto flag = [](const char *k, bool v) { if (!s_store.isKey(k) || s_store.getBool(k) != v) s_store.putBool(k, v); };
  auto number = [](const char *k, int v) { if (!s_store.isKey(k) || s_store.getInt(k) != v) s_store.putInt(k, v); };
  auto text = [](const char *k, const char *v) { if (!s_store.isKey(k) || s_store.getString(k) != v) s_store.putString(k, v); };
  flag("effects", g_set.effects);
  flag("callouts", g_set.callouts);
  flag("voice", g_set.voice);
  flag("server", g_set.server);
  number("volume", g_set.volume);
  number("bright", g_set.bright);
  text("ssid", g_set.ssid);
  text("pass", g_set.pass);
  uint8_t old[32] = {};
  if (g_set.paired && (s_store.getBytes("key", old, sizeof old) != sizeof old || memcmp(old, g_set.key, sizeof old)))
    s_store.putBytes("key", g_set.key, sizeof g_set.key);
}
