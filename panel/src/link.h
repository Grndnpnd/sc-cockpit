// The two ways to the PC: the USB cable, and Wi-Fi when there is no cable. Both carry the same lines of text.
//
// Over Wi-Fi the panel waits on port 2950 and the bridge connects to it:
//   finding it   UDP: the bridge asks "SCCP?" + key id to everyone; the panel with that key answers "SCCP!" + key id
//   hello        TCP: bridge "SCC1" + 16 random bytes, panel "SCP1" + 16 random bytes
//   from then on frames: 2-byte length, then AES-256-GCM (counter as nonce, 16-byte tag at the end). The two keys, one
//                for each direction, are HMAC-SHA256(shared key, direction + both random values).
// The shared key comes from the bridge over the USB cable, once.
#pragma once
#include <Arduino.h>

#include <string>
#include <vector>

enum WifiState { WIFI_NOT_SET, WIFI_STARTING, WIFI_JOINING, WIFI_JOINED, WIFI_BAD_PASSWORD, WIFI_NOT_FOUND, WIFI_BROKEN };
struct WifiNetwork { std::string name; int dbm; bool open; };

void linkBegin();
bool linkRead(bool wifi, char &c);     // the next byte from the PC on that link
void linkUse(bool wifi);               // answer on this link from now on
bool linkOnWifi();                     // answers go over Wi-Fi now
bool linkWifiLive();                   // a bridge is connected over Wi-Fi
extern Print &out;                     // to the PC, on the link in use
const char *linkKeyId();               // 8 letters that say which key this is, not the key
void linkPair(const char *hexKey);

WifiState wifiState();
bool wifiPowering();                   // the radio is starting: keep the backlight low, together they need the most power
int wifiSignal();                      // dBm
std::string wifiAddress();
void wifiJoin(const char *name, const char *password);  // empty name: forget the network
void wifiScan();
bool wifiScanned(std::vector<WifiNetwork> &list);           // true once, when a scan is done
void linkSelfTest();                   // prints a sample of the encryption, to compare with the bridge's
