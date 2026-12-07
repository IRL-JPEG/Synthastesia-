#!/usr/bin/env python3
"""
Build the preview sound bank in public/sounds/ (run once; the output ships with the app).

  drums/<kit>/<voice>.wav     four drum kits synthesised here (808-style, 909-style, jungle break, lo-fi). Our own, no licence attached.
  inst/<name>/<midi>.mp3      melodic instruments from the FluidR3 General MIDI soundfont, every 3rd semitone,
                              via gleitz/midi-js-soundfonts. FluidR3_GM: Creative Commons Attribution 3.0.
  manifest.json               what exists, for the page

  python tools/build_sounds.py            (needs numpy, scipy, soundfile, requests)
"""
import base64, json, os, re, sys
import numpy as np, soundfile as sf
from scipy.signal import butter, sosfilt

SR = 44100
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "public", "sounds")
rng = np.random.default_rng(7)


def t(sec): return np.arange(int(sec * SR)) / SR
def env(n_sec, decay, attack=0.001):
    x = t(n_sec); a = np.clip(x / attack, 0, 1); return a * np.exp(-x / decay)
def noise(sec): return rng.uniform(-1, 1, int(sec * SR))
def bp(x, lo, hi, order=2): return sosfilt(butter(order, [lo, hi], "bandpass", fs=SR, output="sos"), x)
def hp(x, f, order=2): return sosfilt(butter(order, f, "highpass", fs=SR, output="sos"), x)
def lp(x, f, order=2): return sosfilt(butter(order, f, "lowpass", fs=SR, output="sos"), x)
def sweep_sine(sec, f0, f1, tau):
    x = t(sec); f = f1 + (f0 - f1) * np.exp(-x / tau); return np.sin(2 * np.pi * np.cumsum(f) / SR)
def sat(x, drive): return np.tanh(x * drive) / np.tanh(drive)
def metal(sec):   # 808/909 hats and cymbals: six detuned square waves
    x = t(sec); return sum(np.sign(np.sin(2 * np.pi * f * x)) for f in (205.3, 304.4, 369.6, 522.7, 540, 800)) / 6
def mix(*parts):
    n = max(len(p) for p in parts); out = np.zeros(n)
    for p in parts: out[:len(p)] += p
    return out
def finish(x, gain=0.9):
    x = x - np.mean(x[: min(len(x), 64)]) * 0
    fade = min(len(x) // 4, int(0.01 * SR)); x[-fade:] *= np.linspace(1, 0, fade)
    return (x / (np.abs(x).max() + 1e-9) * gain).astype(np.float32)


def kit_808():
    k = sweep_sine(1.2, 150, 48, 0.035) * env(1.2, 0.42); k = sat(k, 1.6)
    s = mix(np.sin(2 * np.pi * 238 * t(0.3)) * env(0.3, 0.05) * 0.6, np.sin(2 * np.pi * 476 * t(0.3)) * env(0.3, 0.04) * 0.4,
            bp(noise(0.3), 1400, 6500) * env(0.3, 0.08) * 0.55)
    clap = mix(*[np.concatenate([np.zeros(int(o * SR)), bp(noise(0.25), 900, 2600) * env(0.25, 0.012 if o < 0.03 else 0.12)]) for o in (0, 0.011, 0.023, 0.034)])
    ch = hp(metal(0.12), 7000) * env(0.12, 0.022); oh = hp(metal(0.7), 6500) * env(0.7, 0.22)
    rim = mix(np.sin(2 * np.pi * 1700 * t(0.05)) * env(0.05, 0.008), bp(noise(0.05), 2000, 5000) * env(0.05, 0.004) * 0.5)
    tom = lambda f: sweep_sine(0.6, f * 1.4, f, 0.05) * env(0.6, 0.2)
    ride = bp(metal(1.4), 3000, 9000) * env(1.4, 0.5) * 0.7 + hp(noise(1.4), 8000) * env(1.4, 0.3) * 0.2
    crash = hp(noise(1.8) * 0.6 + metal(1.8) * 0.5, 4500) * env(1.8, 0.6)
    shaker = bp(noise(0.12), 5000, 11000) * env(0.12, 0.03, 0.01)
    cow = bp(np.sign(np.sin(2 * np.pi * 540 * t(0.4))) + np.sign(np.sin(2 * np.pi * 800 * t(0.4))), 500, 3000) * env(0.4, 0.09)
    return dict(kick=k, snare=s, clap=clap, chat=ch, ohat=oh, rim=rim, tom_lo=tom(90), tom_mid=tom(130), tom_hi=tom(180), ride=ride, crash=crash, shaker=shaker, cowbell=cow)


def kit_909():
    k = mix(sweep_sine(0.6, 260, 55, 0.02) * env(0.6, 0.18), hp(noise(0.02), 2500) * env(0.02, 0.003) * 0.6); k = sat(k, 2.2)
    s = mix(sweep_sine(0.3, 300, 185, 0.03) * env(0.3, 0.06) * 0.7, bp(noise(0.35), 1200, 9000) * env(0.35, 0.12))
    clap = mix(*[np.concatenate([np.zeros(int(o * SR)), bp(noise(0.3), 800, 3200) * env(0.3, 0.01 if o < 0.03 else 0.16)]) for o in (0, 0.009, 0.019, 0.03)])
    ch = hp(noise(0.1) * 0.6 + metal(0.1) * 0.6, 8000) * env(0.1, 0.02); oh = hp(noise(0.6) * 0.6 + metal(0.6) * 0.5, 7000) * env(0.6, 0.2)
    rim = mix(np.sin(2 * np.pi * 1900 * t(0.04)) * env(0.04, 0.006), np.sin(2 * np.pi * 500 * t(0.04)) * env(0.04, 0.01) * 0.5)
    tom = lambda f: mix(sweep_sine(0.5, f * 1.6, f, 0.03) * env(0.5, 0.15), bp(noise(0.05), 1000, 4000) * env(0.05, 0.01) * 0.3)
    ride = bp(metal(1.5) * 0.5 + noise(1.5) * 0.4, 4000, 12000) * env(1.5, 0.6)
    crash = hp(noise(2.0) * 0.7 + metal(2.0) * 0.4, 5000) * env(2.0, 0.7)
    shaker = bp(noise(0.1), 6000, 12000) * env(0.1, 0.025, 0.008)
    cow = bp(np.sign(np.sin(2 * np.pi * 560 * t(0.3))) + np.sign(np.sin(2 * np.pi * 845 * t(0.3))), 500, 3500) * env(0.3, 0.07)
    return dict(kick=k, snare=s, clap=clap, chat=ch, ohat=oh, rim=rim, tom_lo=tom(95), tom_mid=tom(140), tom_hi=tom(195), ride=ride, crash=crash, shaker=shaker, cowbell=cow)


def kit_jungle():
    """Breakbeat-style: tight acoustic-ish kick, a ringing snare with lots of crack, brushy hats."""
    body = lp(noise(0.25), 300) * env(0.25, 0.04) * 1.2
    k = sat(mix(sweep_sine(0.35, 120, 60, 0.025) * env(0.35, 0.09), body, hp(noise(0.01), 3000) * env(0.01, 0.002) * 0.4), 1.8)
    ring = sum(np.sin(2 * np.pi * f * t(0.4)) * a for f, a in ((185, 0.6), (330, 0.35), (520, 0.2))) * env(0.4, 0.08)
    s = sat(mix(ring, bp(noise(0.4), 1500, 7000) * env(0.4, 0.13) * 1.3, hp(noise(0.02), 4000) * env(0.02, 0.004)), 2.5)
    clap = mix(bp(noise(0.2), 1000, 4000) * env(0.2, 0.05), mix(*[np.concatenate([np.zeros(int(o * SR)), bp(noise(0.05), 1200, 4000) * env(0.05, 0.006)]) for o in (0, 0.008, 0.017)]))
    ch = bp(noise(0.09), 6000, 14000) * env(0.09, 0.018, 0.002) + hp(metal(0.09), 9000) * env(0.09, 0.012) * 0.3
    oh = bp(noise(0.5), 5000, 14000) * env(0.5, 0.16) + hp(metal(0.5), 8000) * env(0.5, 0.12) * 0.3
    rim = mix(bp(noise(0.05), 1500, 6000) * env(0.05, 0.006), np.sin(2 * np.pi * 900 * t(0.05)) * env(0.05, 0.012) * 0.6)
    tom = lambda f: mix(sweep_sine(0.6, f * 1.2, f, 0.08) * env(0.6, 0.22), bp(noise(0.08), 300, 3000) * env(0.08, 0.02) * 0.4)
    ride = bp(noise(1.6) * 0.5 + metal(1.6) * 0.5, 3500, 11000) * env(1.6, 0.55) + np.sin(2 * np.pi * 2900 * t(1.6)) * env(1.6, 0.4) * 0.15
    crash = hp(noise(2.0) + metal(2.0) * 0.3, 3500) * env(2.0, 0.8)
    shaker = bp(noise(0.14), 4000, 10000) * env(0.14, 0.04, 0.02)
    cow = bp(np.sin(2 * np.pi * 620 * t(0.3)) + 0.5 * np.sin(2 * np.pi * 930 * t(0.3)), 400, 3000) * env(0.3, 0.06)
    return dict(kick=k, snare=s, clap=clap, chat=ch, ohat=oh, rim=rim, tom_lo=tom(100), tom_mid=tom(150), tom_hi=tom(210), ride=ride, crash=crash, shaker=shaker, cowbell=cow)


def lofi(kit):
    """Lo-fi: low-passed, 12-bit, a little crackle and wow. Applied to the jungle kit."""
    out = {}
    for name, x in kit.items():
        y = lp(x, 5200, 4); y = np.round(y * 2047) / 2047
        y = y + (rng.random(len(y)) < 0.0007) * rng.uniform(-0.25, 0.25, len(y)) * np.exp(-np.arange(len(y)) / (0.5 * SR))
        out[name] = sat(y, 1.4) * 0.9
    return out


KITS = {"808": ("808 style", kit_808), "909": ("909 style", kit_909), "jungle": ("Jungle break", kit_jungle), "lofi": ("Lo-fi break", lambda: lofi(kit_jungle()))}

# FluidR3 instruments: (gleitz name, label, roles, lowest midi, highest midi)
INSTRUMENTS = [
    ("electric_bass_finger", "Finger bass", ["bass", "sub"], 24, 60), ("synth_bass_1", "Synth bass 1", ["bass", "sub"], 24, 60),
    ("synth_bass_2", "Synth bass 2", ["bass"], 24, 60), ("fretless_bass", "Fretless bass", ["bass"], 24, 60),
    ("electric_piano_1", "Electric piano (Rhodes)", ["keys", "pad"], 36, 96), ("electric_piano_2", "Electric piano (FM)", ["keys"], 36, 96),
    ("acoustic_grand_piano", "Grand piano", ["keys"], 33, 99), ("drawbar_organ", "Organ", ["keys", "pad"], 36, 96),
    ("pad_2_warm", "Warm pad", ["pad", "keys"], 36, 96), ("string_ensemble_1", "Strings", ["pad"], 36, 96),
    ("pad_3_polysynth", "Polysynth pad", ["pad", "keys"], 36, 96), ("pad_1_new_age", "Glass pad", ["pad"], 36, 96),
    ("pizzicato_strings", "Pizzicato", ["pluck"], 40, 96), ("electric_guitar_clean", "Clean guitar", ["pluck", "lead"], 40, 88),
    ("marimba", "Marimba", ["pluck"], 45, 96), ("kalimba", "Kalimba", ["pluck"], 48, 96),
    ("lead_2_sawtooth", "Saw lead", ["lead", "pluck"], 45, 100), ("lead_1_square", "Square lead", ["lead"], 45, 100),
    ("flute", "Flute", ["lead"], 60, 96), ("trumpet", "Trumpet", ["lead"], 52, 88),
    ("choir_aahs", "Choir aahs", ["vocal", "pad"], 45, 84), ("voice_oohs", "Voice oohs", ["vocal"], 45, 84), ("synth_choir", "Synth voice", ["vocal", "pad"], 45, 84),
]
NOTE = {"C": 0, "Db": 1, "D": 2, "Eb": 3, "E": 4, "F": 5, "Gb": 6, "G": 7, "Ab": 8, "A": 9, "Bb": 10, "B": 11}


def fetch_instrument(name, lo, hi):
    import requests
    js = requests.get(f"https://raw.githubusercontent.com/gleitz/midi-js-soundfonts/gh-pages/FluidR3_GM/{name}-mp3.js", timeout=60).text
    out = {}
    for note, oct_, data in re.findall(r'"([A-G]b?)(-?\d)":\s*"data:audio/mp3;base64,([^"]+)"', js):
        midi = NOTE[note] + 12 * (int(oct_) + 1)
        if lo <= midi <= hi and midi % 3 == 0: out[midi] = base64.b64decode(data)
    return out


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    manifest = {"credit": "Melodic instruments: FluidR3_GM soundfont by Frank Wen, CC BY 3.0, via gleitz/midi-js-soundfonts. Drum kits: synthesised for Imago studio.",
                "drums": {}, "instruments": {}}
    for key, (label, fn) in KITS.items():
        d = os.path.join(OUT, "drums", key); os.makedirs(d, exist_ok=True)
        for voice, x in fn().items():
            sf.write(os.path.join(d, voice + ".wav"), finish(np.asarray(x, dtype=float)), SR, subtype="PCM_16")
        manifest["drums"][key] = {"label": label}
        print("kit", key)
    old = os.path.join(OUT, "manifest.json")
    if "--no-inst" in sys.argv and os.path.exists(old):   # keep the instruments already downloaded
        manifest["instruments"] = json.load(open(old, encoding="utf-8")).get("instruments", {})
    if "--no-inst" not in sys.argv:
        for name, label, roles, lo, hi in INSTRUMENTS:
            notes = fetch_instrument(name, lo, hi)
            d = os.path.join(OUT, "inst", name); os.makedirs(d, exist_ok=True)
            for midi, b in notes.items(): open(os.path.join(d, f"{midi}.mp3"), "wb").write(b)
            manifest["instruments"][name] = {"label": label, "roles": roles, "notes": sorted(notes)}
            print("instrument", name, len(notes), "notes")
    if not manifest["instruments"]:   # rebuild the list from the files on disk
        for name, label, roles, lo, hi in INSTRUMENTS:
            d = os.path.join(OUT, "inst", name)
            if os.path.isdir(d): manifest["instruments"][name] = {"label": label, "roles": roles, "notes": sorted(int(f[:-4]) for f in os.listdir(d))}
    json.dump(manifest, open(os.path.join(OUT, "manifest.json"), "w", encoding="utf-8"), indent=1)
