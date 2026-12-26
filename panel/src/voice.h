// Voice commands, worked out on the panel itself: "Computer", then one of the phrases the bridge sent (buttons.json).
// Sound from the microphone never leaves the panel; the PC only hears which phrase it was.
#pragma once
#include <stddef.h>
#include <stdint.h>

#include <string>
#include <vector>

enum VoiceState { VOICE_OFF, VOICE_STARTING, VOICE_READY, VOICE_LISTENING, VOICE_NO_FILE, VOICE_NO_MIC };
struct VoicePhrase { std::string say; int id; };  // capital letters and spaces only
struct VoiceEvent { enum { WAKE, PHRASE, MISSED } what; int id; float sure; };

void voiceBegin();
void voicePhrases(std::vector<VoicePhrase> &&list);
VoiceState voiceState();
bool voiceEvent(VoiceEvent &e);  // the next thing that happened, if any
void voiceWakeAt(float sure);  // for testing: how sure it must be of "Computer"
void voicePause(bool on);  // without a game there is nothing to command: do not even listen for "Computer"
void voiceRecord(int16_t *to, size_t n);            // for testing: the microphone as it is, also while a sound plays
bool voiceRecorded();
void voiceClip(const int16_t *samples, size_t n);    // for testing: 16 kHz sound to hear once in place of the microphone; keep it until done
float voiceLevel();              // how loud the microphone is, 0..1
