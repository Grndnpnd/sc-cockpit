"""Makes the panel's sounds (developers only): panel/src/assets/sounds.bin, which is built into the firmware.

    python tools/make_sounds.py                  # pack what is in assets/sounds
    python tools/make_sounds.py --voice NAME     # first speak every line again in another ElevenLabs voice

The blips are worked out here. The alarms and spoken lines are in assets/sounds; a missing one is made with ElevenLabs,
which needs $ELEVENLABS_API_KEY. You can put your own .wav there under the same name instead. Needs numpy and ffmpeg.
"""
import argparse
import json
import os
import struct
import subprocess
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
SRC, OUT = ROOT / "assets" / "sounds", ROOT / "panel" / "src" / "assets" / "sounds.bin"
RATE = 24000
API = "https://api.elevenlabs.io/v1"
VOICE = "Sarah"
EFFECT, SPEECH = 0, 1

ALARMS = {  # name: (seconds, what to ask for)
    "link_up": (1.4, "Short clean futuristic spaceship cockpit console powering on, soft rising synth swell ending in a gentle chime"),
    "link_down": (1.0, "Short futuristic spaceship cockpit console powering down, soft falling synth tone"),
    "alarm": (1.0, "Spaceship cockpit master caution alarm, two short urgent electronic tones, clean, no reverb"),
    "missile": (1.2, "Fighter jet cockpit missile warning, fast urgent high beeping, clean electronic, no reverb"),
    "jump": (1.6, "Spaceship dropping out of hyperspace, short deep whoosh with a soft boom"),
}
LINES = {
    "gear_down": "Landing gear down.", "gear_up": "Landing gear up.",
    "vtol_on": "VTOL engaged.", "vtol_off": "VTOL disengaged.",
    "doors_open": "Doors open.", "doors_closed": "Doors closed.",
    "engines_on": "Engines online.", "engines_off": "Engines offline.",
    "nav_mode": "Navigation mode.", "scm_mode": "Standard flight mode.",
    "guns_mode": "Guns selected.", "missile_mode": "Missiles selected.", "scan_mode": "Scan mode.",
    "mining_mode": "Mining mode.", "salvage_mode": "Salvage mode.",
    "quantum_ready": "Quantum drive ready.", "quantum_done": "Quantum travel complete.",
    "shields_low": "Shields low.", "shields_down": "Warning. Shields down.",
    "hull_damaged": "Hull damaged.", "hull_critical": "Warning. Hull critical.",
    "missile_warning": "Warning. Missile.", "missile_lock": "Missile lock.",
    "fuel_low": "Hydrogen fuel low.", "quantum_fuel_low": "Quantum fuel low.",
    "oxygen_low": "Warning. Oxygen low.", "no_air": "Warning. Helmet off. No air outside.",
    "zone_in": "Entering armistice zone.", "zone_out": "Leaving armistice zone.",
    "law_new": "New jurisdiction.", "law_none": "Entering ungoverned space.",
    "contract_done": "Contract complete.", "welcome": "Welcome aboard.",
    "battery_low": "Panel battery low.",
    "say_again": "Say again?", "unable": "Unable to comply.",
}


# ---------- blips ----------
def tone(freq, ms, end=None, shape=1.0, second=0.0):
    n = int(RATE * ms / 1000)
    f = np.linspace(freq, end or freq, n)
    phase = 2 * np.pi * np.cumsum(f) / RATE
    wave = np.sin(phase) + second * np.sin(2 * phase)
    fade = np.minimum(1, np.arange(n) / (RATE * 0.002)) * np.exp(-shape * 4 * np.arange(n) / n)
    return wave * fade * np.minimum(1, (n - np.arange(n)) / (RATE * 0.004))


def join(*parts):
    return np.concatenate([np.zeros(int(RATE * p / 1000)) if isinstance(p, (int, float)) else p for p in parts])


BLIPS = {  # name: (sound, loudness)
    "tap": (tone(2100, 26, 1500, 1.4), 0.28),
    "tab": (tone(1250, 34, 1650, 1.2), 0.25),
    "ok": (join(tone(1320, 55, None, 0.8, .2), 8, tone(1760, 95, None, 1.0, .2)), 0.42),
    "error": (join(tone(330, 110, None, .5, .5), 45, tone(262, 170, None, .7, .5)), 0.55),
    "arm": (join(tone(880, 70, None, .5, .4), 50, tone(880, 70, None, .5, .4)), 0.5),
    "wake": (join(tone(990, 50, None, .6, .2), tone(1480, 90, None, .9, .2)), 0.45),
    "boost_low": (join(tone(1180, 60, None, .5, .3), 30, tone(940, 60, None, .5, .3), 30, tone(700, 110, None, .7, .3)), 0.5),
    "spooled": (join(tone(700, 60, 1050, .5, .2), 20, tone(1400, 110, None, .9, .2)), 0.4),
    "missed": (join(tone(740, 70, None, .6, .2), tone(520, 120, None, .9, .2)), 0.42),
}


# ---------- ElevenLabs ----------
def ask(path, body=None):
    key = os.environ.get("ELEVENLABS_API_KEY", "").strip() or sys.exit("Set ELEVENLABS_API_KEY to make the missing sounds.")
    req = urllib.request.Request(API + path, json.dumps(body).encode() if body else None,
                                 {"xi-api-key": key, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as answer:
        return answer.read()


def save(name, mp3):
    run = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", "-", "-ac", "1", "-ar", str(RATE), str(SRC / f"{name}.wav")], input=mp3)
    if run.returncode:
        sys.exit(f"ffmpeg could not read {name}")


def make_missing(voice, again):
    lines = {k: v for k, v in LINES.items() if again or not (SRC / f"{k}.wav").exists()}
    alarms = {k: v for k, v in ALARMS.items() if not (SRC / f"{k}.wav").exists()}
    with ThreadPoolExecutor(4) as pool:
        if lines:
            voices = json.loads(ask("/voices"))["voices"]
            found = [v["voice_id"] for v in voices if v["name"].lower().startswith(voice.lower())] or sys.exit(f"No voice {voice}")
            settings = {"stability": 0.75, "similarity_boost": 0.8, "style": 0.0}
            list(pool.map(lambda kv: save(kv[0], ask(f"/text-to-speech/{found[0]}?output_format=mp3_44100_128", {
                "text": kv[1], "model_id": "eleven_multilingual_v2", "voice_settings": settings})), lines.items()))
        list(pool.map(lambda kv: save(kv[0], ask("/sound-generation", {
            "text": kv[1][1], "duration_seconds": kv[1][0], "prompt_influence": 0.5})), alarms.items()))
    print(f"made {len(lines)} lines and {len(alarms)} alarms")


# ---------- packing ----------
def load(name):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(SRC / f"{name}.wav"), "-ac", "1", "-ar", str(RATE), "-f", "s16le", "-"],
                         capture_output=True, check=True).stdout
    x = np.frombuffer(raw, "<i2") / 32768
    loud = np.flatnonzero(np.abs(x) > 0.02 * np.abs(x).max())
    x = x[max(0, loud[0] - 240): loud[-1] + 960].copy()  # no silence before or after
    x[-480:] *= np.linspace(1, 0, 480)
    return x


STEPS = [7, 8, 9, 10, 11, 12, 13, 14, 16, 17, 19, 21, 23, 25, 28, 31, 34, 37, 41, 45, 50, 55, 60, 66, 73, 80, 88, 97, 107, 118, 130,
         143, 157, 173, 190, 209, 230, 253, 279, 307, 337, 371, 408, 449, 494, 544, 598, 658, 724, 796, 876, 963, 1060, 1166, 1282,
         1411, 1552, 1707, 1878, 2066, 2272, 2499, 2749, 3024, 3327, 3660, 4026, 4428, 4871, 5358, 5894, 6484, 7132, 7845, 8630,
         9493, 10442, 11487, 12635, 13899, 15289, 16818, 18500, 20350, 22385, 24623, 27086, 29794, 32767]
MOVES = [-1, -1, -1, -1, 2, 4, 6, 8]


def adpcm(x):
    """IMA ADPCM: 4 bits a sample, low half of each byte first."""
    out, guess, at, half = bytearray(), 0, 0, None
    for s in np.clip(np.round(x * 32767), -32768, 32767).astype(int).tolist():
        step, gap, code = STEPS[at], s - guess, 0
        if gap < 0:
            code, gap = 8, -gap
        diff = step >> 3
        for bit in (4, 2, 1):
            if gap >= step:
                code |= bit
                gap -= step
                diff += step
            step >>= 1
        guess = max(-32768, min(32767, guess - diff if code & 8 else guess + diff))
        at = max(0, min(88, at + MOVES[code & 7]))
        if half is None:
            half = code
        else:
            out.append(half | code << 4)
            half = None
    return bytes(out + (bytes([half]) if half is not None else b""))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--voice")
    args = ap.parse_args()
    SRC.mkdir(parents=True, exist_ok=True)
    make_missing(args.voice or VOICE, bool(args.voice))

    sounds = [(name, EFFECT, x / np.abs(x).max() * loud) for name, (x, loud) in BLIPS.items()]
    for names, kind, target in ((ALARMS, EFFECT, 0.13), (LINES, SPEECH, 0.16)):  # even loudness, whatever came back
        for name in names:
            x = load(name)
            level = np.sqrt(np.mean(x[np.abs(x) > 0.02] ** 2))
            x = np.tanh(x * target / level * 1.1) / 1.1
            sounds.append((name, kind, x * min(1, 0.95 / np.abs(x).max())))
    head, body = struct.pack("<I", len(sounds)), b""
    start = 4 + 28 * len(sounds)
    for name, kind, x in sounds:
        head += struct.pack("<16sIII", name.encode(), kind, start + len(body), len(x))
        body += adpcm(x)
    OUT.write_bytes(head + body)
    print(f"{len(sounds)} sounds, {sum(len(x) for _, _, x in sounds) / RATE:.1f} s, {OUT.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
