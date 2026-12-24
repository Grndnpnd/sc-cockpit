// The panel's sounds: made by tools/make_sounds.py, played on the board's speaker sockets.
#pragma once

void soundBegin();
void soundPlay(const char *name);  // does nothing if that kind of sound is switched off
bool soundBusy();                  // playing now, or stopped a moment ago: the microphone would hear it
