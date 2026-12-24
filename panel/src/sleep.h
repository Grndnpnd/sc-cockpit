// Sleep: screen, Wi-Fi, speaker and microphone off, for faster charging and a battery that lasts. A finger held on the
// screen wakes it. The board's own power switch is a slide switch, so software can't turn it off completely.
#pragma once

void sleepStart(int seconds = 0);  // restarts into sleep; with seconds it also wakes by itself, for testing
void sleepIfAsked();               // first thing in setup(): sleeps here until woken, if sleepStart() asked for it
void sleepReport();                // after a test: how it went
