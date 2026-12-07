"""Resample: culture-lens prompts per voice, Stable Audio 3 calls, slicing into playable one-shots."""
import json, os, re, shutil, zlib
from concurrent.futures import ThreadPoolExecutor
import numpy as np, soundfile as sf
import sa3, slicer, midifile
from analyse import detect_role
role_of = lambda t: detect_role(t)[0]

DRUM_VOICE = {36: "kick", 35: "kick", 38: "snare", 40: "snare", 37: "rim", 39: "clap", 42: "closed hat", 44: "closed hat",
              46: "open hat", 51: "ride", 53: "ride", 59: "ride", 49: "crash", 57: "crash", 55: "crash", 70: "shaker", 54: "shaker"}
NOUN = {"kick": ("kick drum", "one low thump with a fast attack"), "snare": ("snare drum", "one sharp crack"),
        "rim": ("rimshot", "one dry click"), "clap": ("hand clap", "one tight clap"),
        "closed hat": ("closed hi-hat", "one tight tick with a very fast decay"), "open hat": ("open hi-hat", "one short sizzle that fades"),
        "ride": ("ride cymbal", "one clear ping"), "crash": ("crash cymbal", "one splash that fades"),
        "shaker": ("shaker", "one short shake"), "perc": ("percussion hit", "one short hit")}
PITCHED = {"sub": "sub bass note", "bass": "bass note", "keys": "keyboard note", "pad": "pad note", "pluck": "plucked synth note", "lead": "lead synth note", "fx": "sound effect", "vocal": "sung vocal note"}
DEFAULT_SOURCE = {"kick": "a drum and bass kick drum", "snare": "a drum and bass snare drum", "closed hat": "a closed hi-hat", "open hat": "an open hi-hat",
                  "ride": "a ride cymbal", "rim": "a rimshot", "clap": "a clap", "shaker": "a shaker", "crash": "a crash cymbal", "perc": "a percussion hit",
                  "sub": "a pure sine sub bass", "bass": "a reese bass", "keys": "an electric piano", "pad": "a warm synth pad", "pluck": "a plucked synth",
                  "lead": "a synth lead", "fx": "a riser", "vocal": "a breathy wordless vocal"}


def voices_for(track):
    """[{voice, pitches, root}] the sampler needs for this track."""
    role = track.get("role") or role_of(track)
    if role == "drums":
        by = {}
        for n in track["notes"]: by.setdefault(DRUM_VOICE.get(n[0], "perc"), set()).add(n[0])
        return [{"voice": v, "pitches": sorted(ps), "root": None, "tonal": False} for v, ps in sorted(by.items())]
    ps = sorted(n[0] for n in track["notes"]) or [60]
    med = ps[len(ps) // 2]
    return [{"voice": role, "pitches": [], "root": med, "tonal": True}]


def source_for(voice, culture):
    return (((culture or {}).get("reading", {})).get("roles") or {}).get(voice) or DEFAULT_SOURCE.get(voice, "a synth")


def prompt_for(voice, root, culture, override=None):
    if override: return override
    r = (culture or {}).get("reading", {})
    source = (r.get("roles") or {}).get(voice) or DEFAULT_SOURCE.get(voice, "a synth")
    production = r.get("production") or "clean, dry studio recording"
    if root is None:
        noun, action = NOUN.get(voice, NOUN["perc"])
        return (f"TrackType: SFX, 4 different {noun} one-shots played one at a time, each followed by a second of silence. "
                f"Sound source: {source}. Each is {action}. Production: {production}. "
                f"Isolated samples for a sampler, no music, no rhythm, no other instruments.")
    noun = PITCHED.get(voice, "synth note")
    hold = "held for two seconds" if voice in ("pad", "sub", "bass", "vocal") else "short"
    return (f"TrackType: SFX, a single {noun} one-shot, played once and then silence. Sound source: {source}. "
            f"It is one {hold} note on the pitch {midifile.note_name(root)[:-1]}. Production: {production}. "
            f"Isolated sample for a sampler, no music, no rhythm, no other instruments.")


def as_list(v):
    return [] if not v else ([x for x in v if x] if isinstance(v, list) else [v])


def _load(folder):
    path = os.path.join(folder, "candidates.json")
    if not os.path.exists(path): return {}
    with open(path, encoding="utf-8") as f: return json.load(f)


def _save(folder, cands):
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "candidates.json"), "w", encoding="utf-8") as f: json.dump(cands, f, indent=1)


def find(folder, cid):
    for lst in _load(folder).values():
        for c in lst:
            if c["id"] == cid: return c
    raise ValueError("No such sample")


def _slug(name): return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def _cut(path, tonal, onsets=None):
    return slicer.slice_clip(path, max_len=2.6, fade_out=0.1, onsets=onsets) if tonal else slicer.slice_clip(path, onsets=onsets)


def generate(folder, jobs, threads=5, on_done=None):
    """jobs: [{voice, take, prompt, tonal, root}]. Returns {voice: [candidate,...]} and writes candidates.json."""
    os.makedirs(folder, exist_ok=True)

    def run(j):
        name = f"{j['voice']}-take{j['take']}-{zlib.crc32(j['prompt'].encode()) % 100000}"
        path = sa3.generate(j["prompt"], 3 if j["tonal"] else 4, os.path.join(folder, "library"), name,
                            seed=zlib.crc32(name.encode()) % 4294967294 + 1, cfg_scale=7.0, extra_meta={"voice": j["voice"], "take": j["take"]})
        if not path:
            try:
                with open(os.path.join(folder, "library", _slug(name), "meta.json"), encoding="utf-8") as f: err = json.load(f).get("error", "failed")
            except OSError: err = "failed"
            if on_done: on_done(j, 0, err)
            return j, name, [], err
        hits, sr = _cut(path, j["tonal"])
        if j["tonal"]: hits = hits[:1]
        src = f"library/{_slug(name)}/output.wav"
        out = []
        hd = os.path.join(folder, "hits", j["voice"].replace(" ", "-")); os.makedirs(hd, exist_ok=True)
        for i, (seg, d) in enumerate(hits, 1):
            fn = f"take{j['take']}-{i}.wav"
            sf.write(os.path.join(hd, fn), seg, sr, subtype="PCM_16")
            root = j["root"]
            if j["tonal"] and d["pitch_conf"] >= 0.5 and d["pitch_midi"] is not None:
                m = d["pitch_midi"]; root = m + 12 * round((j["root"] - m) / 12)     # trust the measured pitch class, keep the asked octave
            out.append({"id": f"{j['voice']}/{j['take']}/{i}", "voice": j["voice"], "take": j["take"], "n": i,
                        "url": f"hits/{j['voice'].replace(' ', '-')}/{fn}", "root": None if root is None else round(float(root), 2),
                        "seconds": d["seconds"], "centroid_hz": d["centroid_hz"], "sounds_like": d["sounds_like"],
                        "src": src, "start": d["start_in_clip"], "end": d["end_in_clip"], "tonal": bool(j["tonal"]), "prompt": j["prompt"], "rid": j.get("rid")})
        if on_done: on_done(j, len(out), None)
        return j, name, out, None

    cands, errors = {}, []
    with ThreadPoolExecutor(threads) as ex:
        for j, name, out, err in ex.map(run, jobs):
            if err: errors.append(f"{j['voice']} take {j['take']}: {err}")
            cands.setdefault(j["voice"], []).extend(out)
    old = _load(folder)
    for v, lst in cands.items():
        known = {c["id"] for c in old.get(v, [])}
        old.setdefault(v, []).extend(c for c in lst if c["id"] not in known)
    _save(folder, old)
    return old, errors


# ---------------------------------------------------------------- the sampler: every slice can be re-cut from its take
def _ensure_source(folder, cands, c):
    """Make sure a candidate knows the audio it was cut from and where. Older samples and library copies get it worked out here."""
    if c.get("src") and os.path.exists(os.path.join(folder, c["src"])) and c.get("end") is not None: return False
    tonal = c.get("tonal", c.get("root") is not None)
    lib = os.path.join(folder, "library")
    take = next((os.path.join("library", d, "output.wav") for d in (sorted(os.listdir(lib)) if os.path.isdir(lib) else [])
                 if d.startswith(f"{_slug(c['voice'])}-take{c['take']}-") and os.path.exists(os.path.join(lib, d, "output.wav"))), None)
    if take:
        hits, sr = _cut(os.path.join(folder, take), tonal)
        for x in cands.get(c["voice"], []):
            if x["take"] == c["take"] and isinstance(x.get("n"), int) and 1 <= x["n"] <= len(hits) and not x.get("src"):
                d = hits[x["n"] - 1][1]; x.update(src=take.replace(os.sep, "/"), start=d["start_in_clip"], end=d["end_in_clip"], tonal=tonal)
        if c.get("src"): return True
    # no take on disk (a shipped demo sample, or one borrowed from another project): the slice is its own source
    orig = c["url"][:-4] + ".orig.wav"
    if not os.path.exists(os.path.join(folder, orig)): shutil.copy(os.path.join(folder, c["url"]), os.path.join(folder, orig))
    info = sf.info(os.path.join(folder, orig))
    c.update(src=orig, start=0.0, end=round(info.frames / info.samplerate, 4), tonal=tonal)
    return True


def sampler_info(folder, cid, base_url):
    cands = _load(folder); c = next(x for lst in cands.values() for x in lst if x["id"] == cid)
    if _ensure_source(folder, cands, c): _save(folder, cands)
    info = sf.info(os.path.join(folder, c["src"]))
    sources = []
    for x in cands.get(c["voice"], []):
        key = x.get("src") or x["id"]
        if key not in [s_["key"] for s_ in sources]: sources.append({"key": key, "id": x["id"], "label": f"take {x['take']}" + (f" ({x['from']})" if x.get("from") else "")})
    return {"voice": c["voice"], "take": c["take"], "tonal": bool(c.get("tonal")), "src": c["src"], "src_url": base_url + c["src"],
            "seconds": round(info.frames / info.samplerate, 4), "whole_take": c["src"].startswith("library/"), "sources": sources,
            "slices": [x for x in cands.get(c["voice"], []) if x.get("src") == c["src"]], "candidates": cands}


def reslice(folder, src, sensitivity, tonal):
    """Cut the take again. sensitivity 0 (only the obvious hits) to 100 (every flick)."""
    if ".." in src: raise ValueError("bad source")
    k = max(0.0, min(100.0, sensitivity)) / 100
    hits, sr = _cut(os.path.join(folder, src), tonal, {"floor_db": -30 - 30 * k, "min_gap": 0.2 - 0.17 * k, "flux_k": 7.0 - 5.0 * k})
    return [{"start": d["start_in_clip"], "end": d["end_in_clip"], "sounds_like": d["sounds_like"], "seconds": d["seconds"]} for _, d in hits]


def render_slice(folder, b):
    """Cut [start, end] from the source with the sampler settings and save it as a candidate (new, or over an existing id)."""
    from scipy.signal import resample as _resample
    cands = _load(folder); voice = b["voice"]; src = b["src"]
    if ".." in src or not os.path.exists(os.path.join(folder, src)): raise ValueError("The take for this sample is not on disk.")
    y, sr = sf.read(os.path.join(folder, src), always_2d=True); m = y.mean(1)
    a, e = int(max(0.0, float(b["start"])) * sr), int(min(len(m) / sr, float(b["end"])) * sr)
    if e - a < int(0.01 * sr): raise ValueError("That slice is shorter than 10 ms.")
    seg = m[a:e].astype(np.float64).copy()
    old = next((c for c in cands.get(voice, []) if c["id"] == b.get("id")), None)
    tonal = bool(b.get("tonal")); tune = float(b.get("tune", 0))
    if b.get("reverse"): seg = seg[::-1].copy()
    if tune and not tonal: seg = _resample(seg, max(16, int(round(len(seg) / 2 ** (tune / 12)))))     # drums: bake the pitch in
    fi = max(1, int(min(float(b.get("fade_in", 0.002)), len(seg) / sr / 2) * sr)); fo = max(1, int(min(float(b.get("fade_out", 0.015)), len(seg) / sr / 2) * sr))
    seg[:fi] *= np.linspace(0, 1, fi); seg[-fo:] *= np.linspace(1, 0, fo)
    seg = seg / (np.abs(seg).max() + 1e-9) * 0.89 * 10 ** (float(b.get("gain_db", 0)) / 20)
    seg = np.clip(seg, -1, 1).astype(np.float32)
    d = slicer.describe(seg, sr)
    take = old["take"] if old else b.get("take", "E")
    if old: n, url = old["n"], old["url"]
    else:
        n = 1 + max([c["n"] for c in cands.get(voice, []) if c["take"] == take and isinstance(c.get("n"), int)] + [0])
        url = f"hits/{voice.replace(' ', '-')}/take{take}-{n}.wav"
    os.makedirs(os.path.dirname(os.path.join(folder, url)), exist_ok=True)
    sf.write(os.path.join(folder, url), seg, sr, subtype="PCM_16")
    root = None
    if tonal:
        root0 = (old or {}).get("root0", (old or {}).get("root")) if old else None
        if root0 is None:
            root0 = float(b.get("root") or 60)
            if d["pitch_conf"] >= 0.5 and d["pitch_midi"] is not None and not b.get("reverse"):
                root0 = d["pitch_midi"] + 12 * round((root0 - d["pitch_midi"]) / 12)
        root = round(float(root0) - tune, 2)      # tune up = play the sample as if it were recorded lower
    c = {**(old or {}), "id": f"{voice}/{take}/{n}", "voice": voice, "take": take, "n": n, "url": url, "root": root,
         "seconds": d["seconds"], "centroid_hz": d["centroid_hz"], "sounds_like": slicer.guess_voice(d), "src": src,
         "start": round(a / sr, 4), "end": round(e / sr, 4), "tonal": tonal, "gain_db": float(b.get("gain_db", 0)),
         "fade_in": float(b.get("fade_in", 0.002)), "fade_out": float(b.get("fade_out", 0.015)), "reverse": bool(b.get("reverse")),
         "tune": tune, "edited": True, "rev": (old or {}).get("rev", 0) + 1}
    if not old: c["rid"] = b.get("rid")
    if tonal: c["root0"] = round(float(root0), 2)
    if old: cands[voice][cands[voice].index(old)] = c
    else: cands.setdefault(voice, []).append(c)
    _save(folder, cands)
    return c, cands


def delete_candidate(folder, cid):
    cands = _load(folder)
    for v in list(cands):
        cands[v] = [c for c in cands[v] if c["id"] != cid]
    _save(folder, cands); return cands


def vary(folder, c, prompt, strength, rid=None):
    """More like this: send the sample back through audio-to-audio and slice what returns. Drum hits go in four times
    with gaps (the shape the model cuts well), a pitched note once. The input is padded to the 6 s the API needs."""
    cands = _load(folder); voice = c["voice"]; tonal = bool(c.get("tonal", c.get("root") is not None))
    y, sr = sf.read(os.path.join(folder, c["url"]), always_2d=True); m = y.mean(1)
    clip = np.zeros(int(6.0 * sr), dtype=np.float32)
    for k in range(1 if tonal else 4):
        a = int((0.1 + k * 1.4) * sr); seg = m[:min(len(m), len(clip) - a, int((5.5 if tonal else 1.25) * sr))]
        clip[a:a + len(seg)] = seg
    take = 1 + max([x["take"] for x in cands.get(voice, []) if isinstance(x["take"], int)] + [0])
    name = f"{voice}-take{take}-like-{c['take']}-{c['n']}"
    lib = os.path.join(folder, "library", _slug(name)); os.makedirs(lib, exist_ok=True)
    inp = os.path.join(lib, "input.wav"); sf.write(inp, clip, sr, subtype="PCM_16")
    prompt = prompt or c.get("prompt") or prompt_for(voice, c.get("root"), None)
    path, err = sa3.vary(inp, prompt, strength, os.path.join(folder, "library"), name, seed=zlib.crc32(name.encode()) % 4294967294 + 1,
                         extra_meta={"voice": voice, "take": take, "like": c["id"]})
    if err: return cands, f"{voice} variation: {err}"
    y2, sr2 = sf.read(path, always_2d=True)
    if len(y2) > int(6.5 * sr2): sf.write(path, y2[:int(6.0 * sr2)], sr2, subtype="PCM_16")      # keep only the part shaped by the input
    hits, sr2 = _cut(path, tonal, {"min_gap": 0.5})        # the hits went in 1.4 s apart, so nothing closer is a new hit
    hits = hits[:1] if tonal else hits[:6]
    hd = os.path.join(folder, "hits", voice.replace(" ", "-")); os.makedirs(hd, exist_ok=True)
    for i, (seg, d) in enumerate(hits, 1):
        fn = f"take{take}-{i}.wav"; sf.write(os.path.join(hd, fn), seg, sr2, subtype="PCM_16")
        root = c.get("root")
        if tonal and d["pitch_conf"] >= 0.5 and d["pitch_midi"] is not None and root is not None:
            root = d["pitch_midi"] + 12 * round((root - d["pitch_midi"]) / 12)
        cands.setdefault(voice, []).append({"id": f"{voice}/{take}/{i}", "voice": voice, "take": take, "n": i, "url": f"hits/{voice.replace(' ', '-')}/{fn}",
            "root": None if root is None else round(float(root), 2), "seconds": d["seconds"], "centroid_hz": d["centroid_hz"], "sounds_like": d["sounds_like"],
            "src": f"library/{_slug(name)}/output.wav", "start": d["start_in_clip"], "end": d["end_in_clip"], "tonal": tonal, "prompt": prompt,
            "from": f"like {c['take']}.{c['n']}, strength {strength}", "rid": rid})
    _save(folder, cands)
    return cands, None if hits else f"{voice} variation: nothing to slice in what came back"
