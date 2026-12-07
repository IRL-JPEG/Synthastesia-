"""MIDI rewrite: the project as compact text for the model, and the model's five versions back as checked tracks."""
import json, os
import midifile

HERE = os.path.dirname(os.path.abspath(__file__))
VEL = {"X": 122, "x": 98, "o": 50}


def role_of(t):
    """A guess at what the track does, from its notes. The user can change it in the app."""
    if t.get("drums"): return "drums"
    ns = t["notes"]
    if not ns: return "fx"
    pitches = sorted(n[0] for n in ns); med = pitches[len(pitches) // 2]
    starts = {}
    for n in ns: starts.setdefault(round(n[1] * 8), []).append(n)     # notes within a 32nd count as one chord (strums)
    poly = sum(len(v) for v in starts.values()) / len(starts)
    mean_dur = sum(n[2] for n in ns) / len(ns)
    if med < 40: return "sub"
    if med < 52: return "bass"
    if poly >= 2.5: return "pad" if mean_dur >= 2 else "keys"
    if mean_dur <= 0.3 and len(ns) >= 24: return "pluck"
    return "lead"


def drum_roles(t):
    names = {36: "kick", 35: "kick", 38: "snare", 40: "snare", 37: "rim", 39: "clap", 42: "closed hat", 44: "closed hat",
             46: "open hat", 51: "ride", 53: "ride", 59: "ride", 49: "crash", 57: "crash", 55: "crash", 70: "shaker", 54: "shaker"}
    return sorted({names.get(n[0], "perc") for n in t["notes"]})


def roles(project):
    out = []
    for t in project["tracks"]:
        r = t.get("role") or role_of(t)
        if t.get("muted_on_import"): continue
        for x in (drum_roles(t) if r == "drums" else [r]):
            if x not in out: out.append(x)
    return out


def to_grid(notes, pitch, bars):
    cells = [["."] * 16 for _ in range(bars)]
    for p, s, d, v in notes:
        if p != pitch: continue
        step = int(round(s * 4)); b, i = divmod(step, 16)
        if b < bars:
            c = "X" if v >= 112 else "x" if v >= 70 else "o"
            if cells[b][i] == "." or VEL[c] > VEL.get(cells[b][i], 0): cells[b][i] = c
    return "|".join("".join(c) for c in cells)


def compact(project):
    bars = int(project["beats"] // 4); out = []
    for t in project["tracks"]:
        e = {"id": t["id"], "name": t["name"], "role": t.get("role") or role_of(t)}
        if t.get("drums"):
            pitches = sorted({n[0] for n in t["notes"]})
            e["drum_pitches"] = {str(p): midifile.GM_DRUMS.get(p, "perc") for p in pitches}
            e["grid"] = {str(p): to_grid(t["notes"], p, bars) for p in pitches}
            off = sum(1 for n in t["notes"] if abs(n[1] * 4 - round(n[1] * 4)) > 0.04)
            if off: e["note"] = f"{off} hits sit slightly off the 16th grid (swing/feel); the grid above rounds them"
        else:
            ps = [n[0] for n in t["notes"]]
            e["range"] = [min(ps), max(ps)] if ps else None
            e["pitch_classes_used"] = sorted({midifile.NOTE_NAMES[p % 12] for p in ps})
            e["notes"] = [[n[0], round(n[1], 3), round(n[2], 3), n[3]] for n in t["notes"]]
        if t.get("cc"):
            e["cc"] = {k: midifile.simplify_cc(v, project["beats"]) for k, v in t["cc"].items()}
        out.append(e)
    song = sorted({midifile.NOTE_NAMES[n[0] % 12] for t in project["tracks"] if not t.get("drums") for n in t["notes"]}, key=midifile.NOTE_NAMES.index)
    return {"bpm": project["bpm"], "loop_beats": project["beats"], "bars": bars, "time_signature": "4/4", "song_pitch_classes": song, "tracks": out}


SLOTS = {
    1: [("the photo's loop", "the strongest single reading of the culture brief: clearly a new loop, still built on the source's harmony and tempo")],
    3: [("re-groove", "a respectful re-groove that a fan would still call the same loop"),
        ("contrast", "a contrasting reading of the culture brief that changes the groove, the voicings and which track leads"),
        ("bold", "the boldest version: a structural change (half-time, a breakdown, a track handing its role to another) that still uses the source's harmony and tempo")],
    5: [("re-groove", "a respectful re-groove that a fan would still call the same loop"),
        ("reading A", "one clear reading of the culture brief, carried mostly by rhythm and density"),
        ("reading B", "a contrasting reading of the culture brief, carried mostly by harmony, register and voicing"),
        ("structure", "a structural change (half-time, breakdown, drop, a track handing its role to another)"),
        ("bold", "the boldest version that still uses the source's harmony and tempo")],
}
GENRE_SLOTS = {
    1: [("genre", "the loop remade in the target style: its drum patterns, bass movement and feel, with every melodic motif kept")],
    3: [("in the style", "the loop moved into the target style: drums, bass and feel rewritten in that style's own patterns, every melodic motif kept note for note"),
        ("deeper", "deeper into the style: its arrangement habits too (which instrument carries the rhythm, where the space sits, call and response); motifs kept but re-voiced, moved between tracks or octaves"),
        ("extreme", "the style at its most extreme, as far as it can go while a listener can still hum the original motif")],
}
GENRE_SLOTS[5] = GENRE_SLOTS[3] + [("half and double", "the style's half-time or double-time form, motifs kept"),
                                   ("stripped", "the style's most minimal, DJ-tool form: drums, bass and one motif")]
GENRE_RULES = """THIS IS A GENRE TRANSFORMATION. Move the loop into the style named in "chosen_direction" (if there is none, the strongest reference in the brief), as a producer from that scene would remake it.
KEEP: the tempo, the loop length, and the melodic motifs. The hook, lead or vocal line and the chord roots must stay recognisable: the same pitches in the same order. Their rhythm may bend to the new feel.
CHANGE HARD: the drum patterns (use that style's own kick, snare and hat placement, not a variation of the source's), the bass rhythm and register, swing, density, articulation, which track carries the groove, and the automation."""
WORD = {1: "ONE version", 3: "THREE versions", 5: "FIVE versions"}


def slots_for(n, method="wasabi"):
    return (GENRE_SLOTS if method == "genre" else SLOTS)[n]


def plan_text(n, slot=None, existing=None, method="wasabi"):
    slots = slots_for(n, method)
    if slot is None:
        t = f"You return {WORD[n]}." + ("" if n == 1 else " Each must be a different musical idea, ordered from closest to furthest from the source:") + "\n"
        t += "\n".join(f"  V{i} {d}" for i, (_, d) in enumerate(slots, 1))
    else:
        t = f"You return ONE version. It is: {slots[slot][1]}."
        others = [d for i, (_, d) in enumerate(slots) if i != slot]
        if others: t += "\nOther writers are making these at the same time, so do not do their job:\n" + "\n".join(f"  - {d}" for d in others)
    if existing: t += "\nThese versions already exist. Make something they are not:\n" + "\n".join(f"  - {e}" for e in existing)
    if method == "genre": t = GENRE_RULES + "\n\n" + t
    return t


def build_prompt(project, culture, rules_text, scale_lock=True, n=5, slot=None, existing=None, focus=None, method="wasabi"):
    with open(os.path.join(HERE, "prompts", "rewrite.txt"), encoding="utf-8") as f: system = f.read().replace("{PLAN}", plan_text(n, slot, existing, method))
    if method == "genre": rules_text = ""
    r = (culture or {}).get("reading", {})
    brief = {"refs": r.get("refs"), "production": r.get("production"), "rewrite_brief": r.get("rewrite_brief")}
    if focus: brief = {"chosen_direction": focus, "note": "The artist chose chosen_direction from the references. Follow it above everything else in this brief.", **brief}
    g = (culture or {}).get("graph", {})
    if g.get("available") and g.get("artists"):
        brief["artists_this_points_to (WASABI graph)"] = [f"{a['artist']}: {a['tags']}" for a in g["artists"][:5]]
    c = (culture or {}).get("covers", {})
    if c.get("available") and c.get("neighbours"):
        brief["covers_that_look_like_the_photo"] = [f"{n['artist']}: {n['tags']}" for n in c["neighbours"][:5]]
    user = ("CULTURE BRIEF\n" + json.dumps(brief, indent=1) + "\n\nTHE ARTIST'S RULES\n" + (rules_text or "(none)") +
            f"\n\nscale_lock: {str(scale_lock).lower()}\n\nSOURCE LOOP\n" + json.dumps(compact(project), separators=(",", ":")))
    return system, user


def _sanitize(notes, beats):
    by = {}
    for n in notes:
        by.setdefault(n[0], []).append(list(n))
    out = []
    for p, lst in by.items():
        lst.sort(key=lambda n: n[1]); ded = []
        for n in lst:
            if ded and abs(n[1] - ded[-1][1]) < 0.02:
                if n[3] > ded[-1][3]: ded[-1] = n
            else: ded.append(n)
        for i, n in enumerate(ded):
            end = min(beats, ded[i + 1][1] - 0.005) if i + 1 < len(ded) else beats
            d = min(n[2], end - n[1])
            if d >= 0.01: out.append([int(p), round(n[1], 4), round(d, 4), int(max(1, min(127, n[3])))])
    return sorted(out, key=lambda n: (n[1], n[0]))


def expand(project, reply, scale_lock=True, limit=5):
    """Model reply -> list of versions, each {name, idea, tracks: {id: track or None}, repairs: [...]}"""
    beats, src = project["beats"], {t["id"]: t for t in project["tracks"]}
    song_pcs = {n[0] % 12 for t in project["tracks"] if not t.get("drums") for n in t["notes"]}   # the song's own notes, all pitched tracks
    versions = []
    for vi, v in enumerate(reply["versions"][:limit], 1):
        repairs, tracks = [], {}
        for tid, t in src.items():
            spec = v.get("tracks", {}).get(tid, "keep")
            if spec == "keep": tracks[tid] = {"notes": t["notes"], "cc": t.get("cc", {}), "kept": True}; continue
            if spec == "mute": tracks[tid] = {"notes": [], "cc": t.get("cc", {}), "muted": True}; continue
            notes = []
            if t.get("drums"):
                allowed = {n[0] for n in t["notes"]}
                for p, row in (spec.get("grid") or {}).items():
                    p = int(p)
                    if p not in allowed: repairs.append(f"{t['name']}: drum pitch {p} is not in this kit, dropped"); continue
                    for b, bar in enumerate(row.split("|")):
                        for i, ch in enumerate(bar[:16]):
                            if ch in VEL: notes.append([p, b * 4 + i / 4, 0.12 if p in (42, 44) else 0.25, VEL[ch]])
                for p, s, d, vel in spec.get("extra") or []:
                    if int(p) in allowed: notes.append([int(p), s, d, vel])
                    else: repairs.append(f"{t['name']}: drum pitch {p} is not in this kit, dropped")
            else:
                ps = [n[0] for n in t["notes"]] or [60]
                lo, hi = min(ps) - 12, max(ps) + 12
                pcs = song_pcs
                for p, s, d, vel in spec.get("notes") or []:
                    p = int(round(p))
                    while p < lo: p += 12
                    while p > hi: p -= 12
                    if scale_lock and pcs and p % 12 not in pcs:
                        q = min((p + k for k in (-1, 1, -2, 2) if (p + k) % 12 in pcs), key=lambda x: abs(x - p), default=p)
                        repairs.append(f"{t['name']}: {midifile.note_name(p)} is outside the source's notes, moved to {midifile.note_name(q)}"); p = q
                    notes.append([p, s, d, vel])
            bad = [n for n in notes if not (0 <= n[1] < beats)]
            if bad: repairs.append(f"{t['name']}: {len(bad)} notes outside the loop, dropped")
            notes = _sanitize([n for n in notes if 0 <= n[1] < beats], beats)
            cc = dict(t.get("cc", {}))
            for k, pts in (spec.get("cc") or {}).items():
                cc[str(k)] = [[max(0.0, min(beats, float(b))), max(0, min(127, float(val)))] for b, val in pts]
            tracks[tid] = {"notes": notes, "cc": cc}
        versions.append({"n": vi, "name": v.get("name", f"Version {vi}"), "idea": v.get("idea", ""), "tracks": tracks, "repairs": repairs})
    return versions


def version_project(project, version):
    """A full project for one version, for MIDI export."""
    p = json.loads(json.dumps(project))
    for t in p["tracks"]:
        vt = version["tracks"].get(t["id"])
        if vt: t["notes"], t["cc"] = vt["notes"], vt["cc"]
    return p
