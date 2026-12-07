#!/usr/bin/env python3
"""
Chop a generated clip into one-shots.

  python slicer.py clip.wav out_dir/            # writes 01.wav, 02.wav ... and slices.json

How: a 2 ms energy envelope finds where sound starts after silence; a spectral-flux check splits hits whose
tails run into the next attack. Each slice is trimmed to where it has decayed 50 dB, faded, and peak-normalised.
Then it is measured (length, brightness, low-end share, pitch) so a human or a script can sort the pile.
Needs numpy, scipy, soundfile.
"""
import json, os, sys
import numpy as np, soundfile as sf
from scipy.signal import stft

HOP = 0.002


def envelope(m, sr):
    w = max(1, int(sr * HOP)); n = len(m) // w
    return np.sqrt((m[:n * w].reshape(n, w) ** 2).mean(1) + 1e-12)


def find_onsets(m, sr, floor_db=-42, min_gap=0.07, flux_k=4.0):
    e = envelope(m, sr); db = 20 * np.log10(e / (e.max() + 1e-9) + 1e-9)
    on, quiet = [], 0.03 / HOP
    silent_run = quiet
    for i, v in enumerate(db):
        if v > floor_db:
            if silent_run >= quiet: on.append(i * HOP)
            silent_run = 0
        else:
            silent_run += 1
    # re-attacks inside a sounding region: sharp positive jumps in spectral flux
    f, t, Z = stft(m, sr, nperseg=1024, noverlap=1024 - 256)
    mag = np.log1p(40 * np.abs(Z)); flux = np.maximum(0, np.diff(mag, axis=1)).sum(0)
    if flux.size:
        thr = np.median(flux) + flux_k * flux.std()
        for i in range(1, len(flux) - 1):
            if flux[i] > thr and flux[i] >= flux[i - 1] and flux[i] > flux[i + 1]:
                on.append(max(0.0, t[i + 1] - 0.006))
    on = sorted(on); kept = []
    for o in on:
        if not kept or o - kept[-1] >= min_gap: kept.append(o)
    return kept


def pitch_of(seg, sr):
    """Autocorrelation f0 on the body of the hit. Returns (midi note as float, confidence 0..1)."""
    a = int(len(seg) * 0.15); x = seg[a:a + int(sr * 0.35)]
    if len(x) < int(sr * 0.04): return None, 0.0
    x = x - x.mean(); n = 1 << int(np.ceil(np.log2(len(x) * 2)))
    ac = np.fft.irfft(np.abs(np.fft.rfft(x * np.hanning(len(x)), n)) ** 2)[: len(x)]
    lo, hi = int(sr / 1600), min(len(ac) - 1, int(sr / 28))
    if hi <= lo or ac[0] <= 0: return None, 0.0
    ac = ac / ac[0]
    d = np.flatnonzero(np.diff(ac[lo:hi]) > 0)            # walk down the first slope before looking for a peak
    if not d.size: return None, 0.0
    start = lo + int(d[0]); k = start + int(np.argmax(ac[start:hi]))
    while k // 2 > start and ac[k // 2] > 0.85 * ac[k]: k //= 2   # prefer the shorter period if it is nearly as strong
    return (69 + 12 * np.log2(sr / k / 440.0)), float(ac[k])


def describe(seg, sr):
    spec = np.abs(np.fft.rfft(seg * np.hanning(len(seg)))) ** 2; fr = np.fft.rfftfreq(len(seg), 1 / sr); tot = spec.sum() + 1e-12
    e = envelope(seg, sr); peak_i = int(np.argmax(e))
    midi, conf = pitch_of(seg, sr)
    return {"seconds": round(len(seg) / sr, 3), "centroid_hz": int((spec * fr).sum() / tot),
            "low_share": round(float(spec[fr < 150].sum() / tot), 3), "high_share": round(float(spec[fr > 5000].sum() / tot), 3),
            "attack_ms": round(peak_i * HOP * 1000, 1), "pitch_midi": None if midi is None else round(float(midi), 2), "pitch_conf": round(conf, 2)}


def guess_voice(d):
    if d["low_share"] > 0.45 and d["centroid_hz"] < 900: return "kick"
    if d["centroid_hz"] > 6000: return "closed hat" if d["seconds"] < 0.2 else "open hat or cymbal"
    if d["low_share"] > 0.15 and d["pitch_conf"] > 0.5 and d["centroid_hz"] < 1500: return "tom or bass"
    if d["pitch_conf"] > 0.6: return "tonal"
    if 1200 < d["centroid_hz"] <= 6000: return "snare, clap or rim"
    return "other"


def slice_clip(path, max_len=1.6, min_len=0.025, tail_db=-50, fade_out=0.015, onsets=None):
    """onsets: optional dict of find_onsets settings (floor_db, min_gap, flux_k) for a stricter or looser cut."""
    y, sr = sf.read(path, always_2d=True); m = y.mean(1)
    file_peak = np.abs(m).max() + 1e-9
    ons = find_onsets(m, sr, **(onsets or {})); out = []
    for i, o in enumerate(ons):
        a = max(0, int((o - 0.003) * sr))
        limit = int((ons[i + 1] - 0.004) * sr) if i + 1 < len(ons) else len(m)
        b = min(limit, a + int(max_len * sr))
        seg = m[a:b]
        if len(seg) < min_len * sr or np.abs(seg).max() < file_peak * 10 ** (-26 / 20): continue
        e = envelope(seg, sr); db = 20 * np.log10(e / (e.max() + 1e-9) + 1e-9)
        alive = np.flatnonzero(db > tail_db)
        end = min(len(seg), int((alive[-1] + 6) * HOP * sr)) if alive.size else len(seg)
        seg = seg[:end].copy()
        if len(seg) < min_len * sr: continue
        fi, fo = int(0.002 * sr), min(len(seg) // 3, int(fade_out * sr))
        seg[:fi] *= np.linspace(0, 1, fi); seg[-fo:] *= np.linspace(1, 0, fo)
        seg = seg / (np.abs(seg).max() + 1e-9) * 0.89
        d = describe(seg, sr); d["start_in_clip"] = round(a / sr, 4); d["end_in_clip"] = round((a + len(seg)) / sr, 4); d["sounds_like"] = guess_voice(d)
        out.append((seg.astype(np.float32), d))
    return out, sr


if __name__ == "__main__":
    src, dst = sys.argv[1], sys.argv[2]; os.makedirs(dst, exist_ok=True)
    hits, sr = slice_clip(src); info = []
    for i, (seg, d) in enumerate(hits, 1):
        sf.write(os.path.join(dst, f"{i:02d}.wav"), seg, sr, subtype="PCM_16"); info.append({"file": f"{i:02d}.wav", **d})
        print(f"{i:02d}  {d['seconds']:.2f}s  centroid {d['centroid_hz']:>5} Hz  low {d['low_share']:.2f}  -> {d['sounds_like']}")
    json.dump(info, open(os.path.join(dst, "slices.json"), "w", encoding="utf-8"), indent=1)
