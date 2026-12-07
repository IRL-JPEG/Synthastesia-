"""
Making sense of real-world MIDI: transcriptions from audio, whole songs, stems, mislabelled tracks.

  detect_tempo   find the real tempo and where beat 1 falls, from note onsets (drums weighted)
  retime         rewrite every time into beats at that tempo
  detect_role    what a track does, from its name, its General MIDI program and its notes, with a reason
  density        notes per bar per track, for the section picker
  suggest        the best N-bar window: most tracks playing, then most notes
  cut            an N-bar loop out of the song
"""
import math, re
import numpy as np

KICK, SNARE, HATS = {35, 36}, {38, 40, 37, 39}, {42, 44, 46, 51, 53, 59, 70}


# ------------------------------------------------------------------ tempo
def onsets_seconds(project, file_bpm):
    """(seconds, weight) for every note start. Drum hits count more, kick and snare most."""
    spb = 60.0 / file_bpm
    out = []
    for t in project["tracks"]:
        drums = t.get("drums") or detect_role(t)[0] == "drums"
        for p, s, d, v in t["notes"]:
            w = (2.0 if p in KICK or p in SNARE else 1.0) if drums else 0.5
            out.append((s * spb, w * (0.4 + v / 127)))
    return out


def detect_tempo(project, lo=70.0, hi=180.0):
    """
    {"as_written": {...}, "candidates": [...], "recommend": "keep" | "retime"}
    Each entry: bpm, offset_s, fit (share of onset weight within 30 ms of a 16th), score (fit above chance, 0..1).
    "keep" means the notes already sit on the file's own beat grid (only the playback tempo may be wrong);
    "retime" means they do not, and the best candidate should become the new grid.
    """
    file_bpm = project.get("file_bpm") or project["bpm"]
    ons = onsets_seconds(project, file_bpm)
    if len(ons) < 16: return {"as_written": None, "candidates": [], "recommend": "keep"}
    times = np.array([s for s, _ in ons]); wts = np.array([w for _, w in ons])
    res = 0.005
    env = np.zeros(int((times.max() + 1) / res) + 1)
    for s, w in ons: env[int(s / res)] += w
    k = np.exp(-0.5 * (np.arange(-6, 7) / 2.0) ** 2); env = np.convolve(env, k, "same"); env -= env.mean()
    n = len(env); F = np.fft.rfft(env, 2 * n); ac = np.fft.irfft(F * np.conj(F))[:n]
    lags = np.arange(int(60 / hi / res), int(60 / lo / res) + 1)
    score = np.array([ac[l] + 0.5 * ac[min(n - 1, 2 * l)] + 0.25 * ac[min(n - 1, 4 * l)] for l in lags])
    raw = []
    for i in np.argsort(-score):
        bpm = 60 / (lags[i] * res)
        if any(abs(bpm - c) / c < 0.04 for c in raw): continue
        raw.append(bpm)
        if len(raw) >= 6: break

    def entry(bpm, do_refine=True):
        if do_refine: bpm = refine(times, wts, bpm)
        off, fit = phase(times, wts, bpm, project)
        chance = min(0.95, 0.06 / (60 / bpm / 4))
        return {"bpm": round(bpm, 2), "offset_s": round(off, 4), "fit": round(fit, 3), "score": round((fit - chance) / (1 - chance), 3)}

    cands = sorted((entry(b) for b in raw), key=lambda c: -c["score"])
    best = cands[0]
    for c in cands:   # among octave relatives that score about as well, prefer the electronic range
        if c is not best and 110 <= c["bpm"] <= 180 and c["score"] >= best["score"] - 0.04 and \
           any(abs(c["bpm"] / best["bpm"] - r) < 0.03 for r in (0.5, 2, 1.5, 2 / 3)):
            cands.remove(c); cands.insert(0, c); break
    written = entry(file_bpm, do_refine=False)
    keep = written["score"] >= cands[0]["score"] - 0.05
    return {"as_written": written, "candidates": cands[:3], "recommend": "keep" if keep else "retime",
            "tempo_in_file": bool(project.get("tempo_in_file"))}


def _grid_fit(times, wts, bpm, off, tol=0.03):
    step = 60 / bpm / 4
    x = (times - off) / step
    err = np.abs(x - np.round(x)) * step
    return float(wts[err <= tol].sum() / wts.sum())


def refine(times, wts, bpm):
    best = max(np.arange(bpm * 0.985, bpm * 1.015, bpm * 0.0005),
               key=lambda b: max(_grid_fit(times, wts, b, o) for o in np.linspace(0, 60 / b / 4, 12, endpoint=False)))
    return float(best)


def phase(times, wts, bpm, project):
    """Offset (s) of beat 1: first the 16th grid phase, then which of 16 positions in a bar the kicks favour."""
    step = 60 / bpm / 4
    offs = np.linspace(0, step, 24, endpoint=False)
    fits = [_grid_fit(times, wts, bpm, o) for o in offs]
    o16 = float(offs[int(np.argmax(fits))])
    kicks = np.array(kick_times(project))
    if len(kicks) >= 4:
        pos = np.round((kicks - o16) / step).astype(int) % 16
        hist = np.bincount(pos, minlength=16)
        # beat 1 is where the kick lands most, ties broken toward also having a kick on beat 3
        bar_shift = int(np.argmax(hist + 0.5 * np.roll(hist, -8)))
        o16 += bar_shift * step
    return o16 % (step * 16), max(fits)


def kick_times(project):
    spb = 60.0 / (project.get("file_bpm") or project["bpm"])
    out = []
    for t in project["tracks"]:
        if t.get("drums") or detect_role(t)[0] == "drums":
            out += [s * spb for p, s, d, v in t["notes"] if p in KICK]
    return out


def retime(project, bpm, offset_s):
    """Song with every time in beats at the new tempo, beat 0 at offset_s. Notes before it are dropped."""
    file_bpm = project.get("file_bpm") or project["bpm"]
    k = bpm / file_bpm; sh = offset_s * bpm / 60
    p = {**project, "bpm": round(bpm, 2), "file_bpm": file_bpm, "tracks": []}
    end = 0
    for t in project["tracks"]:
        notes = [[n[0], round(n[1] * k - sh, 4), round(n[2] * k, 4), n[3]] for n in t["notes"] if n[1] * k - sh >= -0.06]
        for n in notes: n[1] = max(0.0, n[1])
        cc = {c: [[round(b * k - sh, 4), v] for b, v in pts if b * k - sh >= 0] for c, pts in (t.get("cc") or {}).items()}
        if notes: end = max(end, max(n[1] + n[2] for n in notes))
        p["tracks"].append({**t, "notes": notes, "cc": cc})
    p["beats"] = max(4.0, math.ceil(end / 4) * 4.0)
    return p


# ------------------------------------------------------------------ roles
NAME_RULES = [  # first match wins
    (r"drum|perc|kit|beat|break|hat|kick|snare|loop", "drums"),
    (r"\bsub\b|808", "sub"),
    (r"bass|reese", "bass"),
    (r"vox|vocal|voice|choir|sing|acapella", "vocal"),
    (r"pad|string|choir|atmo|drone|ambien", "pad"),
    (r"key|piano|rhodes|organ|epiano|wurl|chord|stab", "keys"),
    (r"arp|pluck|guitar|bell|mallet|harp|marimba", "pluck"),
    (r"lead|synth|melod|hook|trumpet|brass|flute|sax|horn|whistle", "lead"),
    (r"fx|riser|sweep|impact|noise", "fx"),
]
GM_FAMILY = [(0, 7, "keys"), (8, 15, "pluck"), (16, 23, "keys"), (24, 31, "pluck"), (32, 39, "bass"), (40, 51, "pad"),
             (52, 54, "vocal"), (55, 55, "fx"), (56, 79, "lead"), (80, 87, "lead"), (88, 95, "pad"), (96, 103, "fx"), (104, 111, "pluck"), (112, 119, "drums"), (120, 127, "fx")]


def content_role(t):
    ns = t["notes"]
    if not ns: return "fx", "no notes"
    ps = sorted(n[0] for n in ns); med = ps[len(ps) // 2]
    distinct = len(set(ps)); durs = sorted(n[2] for n in ns); mdur = durs[len(durs) // 2]
    drumish = sum(1 for p in ps if 35 <= p <= 59) / len(ps)
    if distinct <= 14 and drumish > 0.9 and mdur <= 0.35 and {36, 38, 42} & set(ps) and len(ns) > 40:
        return "drums", f"{distinct} repeated pitches in the GM drum range, short hits"
    starts = {}
    for n in ns: starts.setdefault(round(n[1] * 8), []).append(n)
    poly = len(ns) / len(starts)
    if med < 40: return "sub", f"median note {med}"
    if med < 52: return "bass", f"median note {med}"
    if poly >= 2.5: return ("pad" if mdur >= 2 else "keys"), f"{poly:.1f} notes per chord"
    if mdur <= 0.3 and len(ns) >= 24: return "pluck", "many short notes"
    return "lead", "single line"


def tidy_names(tracks):
    """Strip what every track name shares ('MIDI 08 - Burial - Unite_') and upload or file clutter."""
    clean = [re.sub(r"^[0-9a-f]{8}-", "", (t.get("name") or "")).rsplit(".mid", 1)[0].replace("_", " ").strip() for t in tracks]
    if len(clean) > 1:
        pre = clean[0]
        for c in clean[1:]:
            while pre and not c.startswith(pre): pre = pre[:-1]
        if len(pre) >= 4 and all(len(c) > len(pre) for c in clean):
            cut = pre.rstrip(" -")
            return [c[len(pre):].strip(" -") or c for c in clean], cut
    return clean, None


def detect_role(t):
    """(role, reason, warning or None)"""
    if t.get("channel") == 9: return "drums", "MIDI channel 10", None
    name = (t.get("name") or "").lower().replace("_", " ")
    crole, creason = content_role(t)
    for pat, role in NAME_RULES:
        if re.search(pat, name):
            warn = None
            ps = sorted(n[0] for n in t["notes"]); med = ps[len(ps) // 2] if ps else 0
            if role in ("bass", "sub") and med > 55: warn = f"named {role} but its notes sit high (median {med}); probably a mislabelled track"
            elif role == "drums" and crole != "drums": warn = f"named drums but the notes look like {crole} ({creason})"
            elif role != "drums" and crole == "drums": warn = f"named {role} but the notes look like drums"
            return role, f"track name '{t.get('name')}'", warn
    prog = t.get("program")
    if prog is not None:
        for a, b, role in GM_FAMILY:
            if a <= prog <= b:
                return role, f"General MIDI program {prog}", (f"program says {role}, notes look like {crole}" if crole == "drums" else None)
    return crole, creason, None


# ------------------------------------------------------------------ sections
def density(project):
    bars = int(project["beats"] // 4)
    out = []
    for t in project["tracks"]:
        row = [0] * bars
        for n in t["notes"]:
            b = int(n[1] // 4)
            if 0 <= b < bars: row[b] += 1
        out.append(row)
    return out


def suggest(project, bars=8, keep=None):
    """Start bar of the window where the most tracks are properly playing. A track counts in proportion to how many
    of the window's bars it plays in, so a part with a handful of notes in the whole song does not steer the choice."""
    D = np.array(density(project), dtype=float)
    idx = [i for i, t in enumerate(project["tracks"]) if keep is None or t["id"] in keep]
    D = D[idx]
    if D.size == 0 or D.shape[1] < bars: return 0
    # a loop needs its rhythm section: drums count double, bass one and a half
    weight = np.array([{"drums": 2.0, "bass": 1.5, "sub": 1.5}.get(project["tracks"][i].get("role") or detect_role(project["tracks"][i])[0], 1.0) for i in idx])
    best, start = -1.0, 0
    for s in range(0, D.shape[1] - bars + 1):
        w = D[:, s:s + bars]
        score = ((w > 0).mean(axis=1) * weight).sum() * 1000 + np.log1p(w.sum())
        if score > best: best, start = score, s
    return start


def cut(song, start_bar, bars, keep=None):
    a, b = start_bar * 4.0, (start_bar + bars) * 4.0
    loop = {k: v for k, v in song.items() if k not in ("tracks",)}
    loop["beats"] = float(bars * 4); loop["section"] = {"start_bar": start_bar, "bars": bars}; loop["tracks"] = []
    for t in song["tracks"]:
        if keep is not None and t["id"] not in keep: continue
        notes = [[n[0], round(n[1] - a, 4), round(min(n[2], b - n[1]), 4), n[3]] for n in t["notes"] if a <= n[1] < b]
        cc = {}
        for c, pts in (t.get("cc") or {}).items():
            inside = [[round(x - a, 4), v] for x, v in pts if a <= x < b]
            before = [v for x, v in pts if x < a]
            if before: inside.insert(0, [0.0, before[-1]])
            if inside: cc[c] = inside
        loop["tracks"].append({**t, "notes": notes, "cc": cc})
    return loop
