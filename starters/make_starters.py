#!/usr/bin/env python3
"""
Six 8-bar genre loops to transform. Written by Claude in the style of each genre, not taken from any record.
Each one is clean, on the grid (swing is written in where the genre needs it), every track has a clear role,
and the filter / level moves are CC lanes, so the rewrite and the resampler have good material to work on.

  python starters/make_starters.py      writes starters/<id>/project.json and starters/<id>/<id>.mid
"""
import json, os, random, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import midifile

BEATS = 32.0


class Loop:
    def __init__(self, sid, name, bpm, key, about, kit, seed):
        self.sid, self.name, self.bpm, self.key, self.about, self.kit = sid, name, bpm, key, about, kit
        self.tracks, self.rnd = [], random.Random(seed)

    def track(self, name, role, notes, prog=None, cc=None, sound=None, human=4):
        drums = role == "drums"
        out = []
        for p, s, d, v in notes:
            if not 0 <= s < BEATS: continue
            v = v + self.rnd.randint(-human, human) if human else v
            out.append([int(p), round(s, 4), round(min(d, BEATS - s), 4), int(max(1, min(127, v)))])
        out.sort(key=lambda n: (n[1], n[0]))
        self.tracks.append({"id": f"t{len(self.tracks) + 1}", "name": name, "role": role, "drums": drums,
                            "channel": 9 if drums else len(self.tracks), "program": None if drums else prog,
                            "notes": out, "cc": {k: [[round(b, 4), int(v)] for b, v in pts] for k, pts in (cc or {}).items()},
                            "sound": sound or (f"kit:{self.kit}" if drums else None)})

    def write(self):
        proj = {"name": self.name, "bpm": self.bpm, "beats": BEATS, "key": self.key, "about": self.about,
                "starter": self.sid, "tracks": self.tracks}
        d = os.path.join(HERE, self.sid); os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "project.json"), "w", encoding="utf-8") as f: json.dump(proj, f, indent=1)
        data = midifile.write(proj)
        with open(os.path.join(d, self.sid + ".mid"), "wb") as f: f.write(data)
        back = midifile.read(data)
        assert [len(t["notes"]) for t in back["tracks"]] == [len(t["notes"]) for t in self.tracks if t["notes"]], self.sid
        print(f"{self.sid:28s} {self.bpm:>5} BPM  " + "  ".join(f"{t['name']}:{len(t['notes'])}" for t in self.tracks))
        return {"id": self.sid, "name": self.name, "bpm": self.bpm, "key": self.key, "about": self.about,
                "tracks": [f"{t['name']} ({t['role']})" for t in self.tracks]}


def swing(x, amt):
    """Push the off 16ths (the 'e' and 'a') late by amt beats."""
    return x + amt if round(x * 4) % 2 == 1 and abs(x * 4 - round(x * 4)) < 1e-6 else x


def chords(seq, rhythm, vel=88, strum=0.008, sw=0.0):
    out = []
    for bar, ch in enumerate(seq):
        o = bar * 4
        for s, d, v in rhythm(bar):
            t0 = swing(o + s, sw)
            out += [(p, t0 + i * strum, d - i * strum, v - 2 * i) for i, p in enumerate(ch)]
    return out


def ramp(a, b, points):
    return [[i * BEATS / (points - 1), a + (b - a) * i / (points - 1)] for i in range(points)]


def lfo(b0, b1, step, lo, hi):
    pts, b, up = [], b0, True
    while b <= b1 + 1e-9:
        pts.append([b, hi if up else lo]); b += step; up = not up
    return pts


index = []

# ----------------------------------------------------------------------------------------------------------- 1
L = Loop("deep-house-122-am", "Deep house", 122, "A minor",
         "Am9, Fmaj9, Dm9, Em7 twice. Four to the floor, swung 16th hats, a rolling bass that dodges the kick, "
         "offbeat Rhodes stabs and a vocal hook that arrives in bar 5.", "909", 1)
D = []
for bar in range(8):
    o = bar * 4
    for b in range(4): D.append((36, o + b, .2, 118 if b % 2 == 0 else 112))
    D += [(39, o + 1, .2, 104), (39, o + 3, .2, 108)]
    for b in range(4): D.append((46, o + b + .5, .3, 86))
    for b in range(4):
        for s in (.25, .75): D.append((42, swing(o + b + s, .03), .08, 58 if s == .25 else 66))
    for i in range(16): D.append((70, swing(o + i / 4, .03), .06, (62, 34, 48, 40)[i % 4]))
    D += [(37, swing(o + 1.75, .03), .1, 64), (37, o + 2.5 + (.25 if bar % 2 else 0), .1, 58)]
    if bar % 4 == 3: D += [(37, swing(o + 3.25, .03), .1, 52), (37, o + 3.5, .1, 60)]
D += [(49, 0, 1, 82), (49, 16, 1, 70), (38, 31.25, .1, 50), (38, 31.5, .1, 64), (38, 31.75, .1, 80)]
L.track("Drums", "drums", D)

ROOTS = [33, 29, 38, 40] * 2                                    # A, F, D, E
KEYS = [[60, 64, 67, 71], [57, 60, 64, 67], [57, 60, 64, 65], [55, 59, 62, 64]] * 2   # rootless voicings, close voice leading
bass = []
for bar, r in enumerate(ROOTS):
    o = bar * 4
    bass += [(r, o, .45, 108), (r, o + .75, .2, 86), (r, o + 1.5, .45, 100), (r + 12, o + 2.5, .35, 94), (r, o + 3, .2, 84)]
    nxt = ROOTS[(bar + 1) % 8]
    if bar % 4 == 3: bass += [(r + 7, o + 3.25, .2, 92), (nxt - 2 if nxt - 2 > r else nxt + 2, o + 3.5, .2, 90), (nxt + 12, o + 3.75, .2, 96)]
    else: bass.append((r + 7, o + 3.5, .4, 96))
L.track("Bass", "bass", bass, 38, sound="inst:synth_bass_1")
L.track("Rhodes", "keys", chords(KEYS, lambda bar: [(.5, .4, 86), (1.75, .6, 78), (3.25, .4, 72)] if bar % 2 == 0 else [(.5, .4, 84), (2.25, .9, 80)]),
        4, cc={"74": ramp(64, 104, 9), "11": [[0, 100], [16, 110], [32, 124]]}, sound="inst:electric_piano_1")
L.track("Pad", "pad", [(p, bar * 4, 3.95, 62) for bar, ch in enumerate(KEYS) for p in sorted(ch[1:] + [ch[0] + 12])],
        89, cc={"74": [[0, 40], [16, 76], [28, 96], [32, 60]], "11": [[0, 60], [4, 96], [28, 110], [32, 96]]}, sound="inst:pad_2_warm")
hook = [(.5, 76, .25), (.75, 79, .25), (1.25, 81, .6), (2, 79, .25), (2.5, 76, .9),
        (4.5, 74, .25), (5, 76, .5), (5.75, 72, 1.2),
        (8.5, 76, .25), (8.75, 79, .25), (9.25, 81, .6), (10, 83, .25), (10.5, 81, .9),
        (12.5, 79, .25), (13, 76, .5), (13.75, 74, .25), (14, 76, 1.5)]
L.track("Vocal hook", "vocal", [(p, 16 + s, d, 96 if d < .5 else 90) for s, p, d in hook], 53,
        cc={"74": [[16, 70], [24, 100], [32, 80]]}, sound="inst:voice_oohs")
index.append(L.write())

# ----------------------------------------------------------------------------------------------------------- 2
L = Loop("piano-house-124-g", "Piano house", 124, "G major",
         "Em7, Cmaj7, G, D: the classic vi, IV, I, V lift. Off-beat octave bass, a 90s piano riff, strings, "
         "a choir top line, ride and crash for the second half and a snare roll into the loop.", "909", 2)
D = []
for bar in range(8):
    o = bar * 4
    for b in range(4): D.append((36, o + b, .2, 120))
    D += [(39, o + 1, .2, 100), (38, o + 1, .2, 84), (39, o + 3, .2, 104), (38, o + 3, .2, 86)]
    for b in range(4): D += [(46, o + b + .5, .3, 92), (54, o + b + .5, .1, 70)]
    for i in range(16):
        if i % 2: D.append((42, o + i / 4, .06, 70 if i % 4 == 3 else 52))
    if bar >= 4:
        for b in range(4): D.append((51, o + b, .4, 64 if b % 2 else 74))
D += [(49, 0, 1, 90), (49, 16, 1, 96)]
for i, s in enumerate([29 + k / 4 for k in range(12)]): D.append((38, s, .1, 48 + i * 6))
D = [n for n in D if not (n[0] == 36 and n[1] in (31.0,))]          # leave space under the roll
L.track("Drums", "drums", D)

SEQ = ["Em7", "Cmaj7", "G", "D"] * 2
PIANO = {"Em7": [64, 67, 71, 74], "Cmaj7": [64, 67, 71, 72], "G": [62, 67, 71, 74], "D": [62, 66, 69, 74]}
LOW = {"Em7": 40, "Cmaj7": 36, "G": 43, "D": 38}
pi = []
for bar, c in enumerate(SEQ):
    o = bar * 4
    for s, d, v in [(0, .3, 102), (.75, .3, 90), (1.5, .4, 96), (2.25, .25, 82), (2.75, .3, 92), (3.5, .4, 94)]:
        pi += [(p, o + s, d, v - i) for i, p in enumerate(PIANO[c])]
    pi.append((LOW[c] + 12, o, 1.4, 92))
L.track("Piano", "keys", pi, 0, cc={"11": [[0, 112], [15.5, 104], [16, 124], [32, 124]]}, sound="inst:acoustic_grand_piano")
bass = []
for bar, c in enumerate(SEQ):
    o, r = bar * 4, LOW[c]
    for b in range(4): bass += [(r, o + b + .5, .2, 104), (r + 12, o + b + .75, .2, 88)]
    if bar % 4 == 3: bass[-1] = (r + 14, o + 3.75, .2, 92)
L.track("Bass", "bass", bass, 38, sound="inst:electric_bass_finger")
STR = {"Em7": [59, 64, 67, 71], "Cmaj7": [60, 64, 67, 71], "G": [59, 62, 67, 71], "D": [57, 62, 66, 69]}
L.track("Strings", "pad", [(p + 12, bar * 4, 3.95, 58) for bar, c in enumerate(SEQ) for p in STR[c]], 48,
        cc={"11": [[0, 50], [14, 90], [16, 70], [30, 120], [32, 100]], "74": ramp(70, 110, 5)}, sound="inst:string_ensemble_1")
top = [71, 72, 74, 74, 71, 72, 71, 69]
L.track("Choir", "vocal", [(p, bar * 4 + (0 if bar % 2 == 0 else .5), 3.4 if bar % 2 == 0 else 2.9, 84) for bar, p in enumerate(top)]
        + [(p - 5 if p - 5 > 62 else p - 3, 16 + bar * 4, 3.4, 70) for bar, p in enumerate(top[4:])], 52,
        cc={"11": [[0, 70], [16, 110], [32, 110]]}, sound="inst:choir_aahs")
index.append(L.write())

# ----------------------------------------------------------------------------------------------------------- 3
SW = .07          # heavy garage shuffle on the off 16ths
L = Loop("uk-garage-2step-132-fm", "UK garage 2-step", 132, "F minor",
         "Fm9, Dbmaj9, Bbm9, C7. Skippy two-step kicks, snare and clap on 2 and 4, shuffled hats and rims, "
         "a syncopated organ bass, swung Rhodes stabs and chopped vocal pickups.", "808", 3)
D = []
for bar in range(8):
    o = bar * 4
    kicks = [0, 2.75] if bar % 2 == 0 else [0, 1.75, 2.5]
    if bar == 7: kicks = [0, 2.75, 3.25]
    D += [(36, swing(o + k, SW), .2, 122 if k == 0 else 108) for k in kicks]
    D += [(38, o + 1, .2, 112), (39, o + 1, .2, 96), (38, o + 3, .2, 116), (39, o + 3, .2, 100)]
    for b in range(4):
        D.append((42 if b % 2 == 0 else 46, o + b + .5, .1 if b % 2 == 0 else .25, 92))
        for s in (.25, .75): D.append((42, swing(o + b + s, SW), .06, 60 if s == .75 else 48))
    for i in range(16): D.append((70, swing(o + i / 4, SW), .05, (56, 30, 44, 36)[i % 4]))
    D += [(37, swing(o + .75, SW), .1, 72), (37, swing(o + 2.25, SW), .1, 66), (37, o + 3.5, .1, 74)]
    if bar % 2: D.append((38, swing(o + 3.75, SW), .1, 44))
D.append((49, 0, 1, 80))
L.track("Drums", "drums", D)

ROOTS = [41, 37, 34, 36] * 2                                        # F, Db, Bb, C
CH = [[56, 60, 63, 67], [56, 60, 63, 65], [56, 60, 61, 65], [55, 58, 61, 64]] * 2
bass = []
for bar, r in enumerate(ROOTS):
    o = bar * 4
    pat = [(0, 0, .4, 110), (.75, 0, .2, 88), (1.5, 12, .3, 98), (2.25, 0, .3, 104), (2.75, 7, .25, 92), (3.5, 10, .4, 96)]
    if bar % 4 == 3: pat[-1] = (3.5, 4, .4, 96)                                      # E natural over C7
    if bar % 4 == 1: pat[-1] = (3.5, 11, .4, 96)                                     # the major 7th over Dbmaj9
    bass += [(r + iv, swing(o + s, SW), d, v) for s, iv, d, v in pat]
L.track("Organ bass", "bass", bass, 16, cc={"74": [[0, 70], [8, 90], [16, 64], [28, 110], [32, 80]]}, sound="inst:synth_bass_2")
L.track("Stabs", "keys", [n for n in
        chords(CH, lambda bar: [(.5, .22, 90), (1.25, .2, 76), (2.5, .22, 86), (3.25, .2, 72)] if bar % 2 == 0 else [(.5, .22, 88), (1.25, .2, 74), (2, .5, 82)], strum=.004, sw=SW)],
        4, cc={"11": [[0, 104], [16, 96], [32, 120]]}, sound="inst:electric_piano_2")
chop = []
for bar in range(8):
    o = bar * 4
    if bar % 4 == 3: chop += [(72, o + .25, .2, 92), (70, o + .75, .2, 84), (67, o + 1.5, .6, 90)]
    elif bar % 2 == 0: chop += [(75, o + .25, .2, 94), (77, o + .75, .2, 88), (80, o + 1.5, .4, 98), (77, o + 2.25, .2, 84), (75, o + 2.75, .2, 82), (72, o + 3.5, .5, 88)]
    else: chop += [(77, o + 1.25, .2, 86), (75, o + 1.75, .5, 90)]
L.track("Vocal chops", "vocal", [(p, swing(s, SW), d, v) for p, s, d, v in chop], 53, sound="inst:voice_oohs")
L.track("Pad", "pad", [(p + 12, bar * 4, 3.95, 54) for bar, ch in enumerate(CH) for p in ch[:3]], 89,
        cc={"74": [[0, 36], [30, 96], [32, 50]]}, sound="inst:pad_1_new_age")
index.append(L.write())

# ----------------------------------------------------------------------------------------------------------- 4
L = Loop("dnb-halfstep-172-dm", "DnB halfstep", 172, "D minor",
         "Dm, Dm, Bb, A, Dm, Dm, Gm, A at half time: one snare a bar on beat 3, heavy space. Sub under the kicks, "
         "a reese an octave up with filter wobbles in bars 3-4 and 7-8, a dark pad and sparse kalimba pings.", "jungle", 4)
D = []
for bar in range(8):
    o = bar * 4
    kicks = [0, 1.5] if bar % 2 == 0 else [0, .75, 3.25]
    D += [(36, o + k, .2, 124 if k == 0 else 110) for k in kicks]
    D.append((38, o + 2, .3, 124))
    for b in range(8): D.append((42, o + b / 2, .06, 76 if b % 2 == 0 else 54))
    D += [(38, o + 3.75, .1, 40), (37, o + 2.75, .1, 58)]
    if bar % 2: D += [(45, o + 3.5, .2, 70), (43, o + 3.75, .2, 74)]
    if bar % 4 == 3: D += [(42, o + 3.5 + k / 6, .04, 50 + k * 8) for k in range(3)]
    if bar % 4 == 1: D.append((46, o + 1, .5, 72))
D += [(49, 0, 1, 90), (49, 16, 1, 80)]
L.track("Drums", "drums", D)

PR = ["Dm", "Dm", "Bb", "A", "Dm", "Dm", "Gm", "A"]
SUB = {"Dm": 38, "Bb": 34, "A": 33, "Gm": 31}
PAD = {"Dm": [62, 65, 69, 76], "Bb": [62, 65, 70, 74], "A": [61, 64, 69, 76], "Gm": [62, 67, 70, 74]}
sub, ree = [], []
for bar, c in enumerate(PR):
    o, r = bar * 4, SUB[c]
    if bar % 2 == 0: sub += [(r, o, 1.45, 112), (r, o + 1.5, .45, 104)]
    else: sub += [(r, o, .7, 112), (r, o + .75, 1.2, 104), (r + 12 if c == "A" else r, o + 3.25, .7, 100)]
    ree += [(r + 12, o, 1.0, 104), (r + 12, o + 1.5, .5, 96), (r + 13 if c == "Dm" else r + 12, o + 2.5, .25, 90), (r + 12, o + 2.75, .25, 92), (r + 24 if bar % 2 else r + (15 if c in ("Dm", "Gm") else 19), o + 3.25, .6, 98)]
L.track("Sub", "sub", sub, 38)
L.track("Reese", "bass", ree, 39, cc={"74": [[0, 40], [7.9, 80]] + lfo(8, 15.75, .25, 36, 112) + [[16, 44], [23.9, 84]] + lfo(24, 31.75, 1 / 6, 30, 118) + [[32, 40]],
                                      "1": [[0, 0], [8, 0], [8.5, 80], [16, 10], [24, 0], [24.5, 110], [32, 0]]}, sound="synth")
L.track("Dark pad", "pad", [(p, bar * 4, 3.95, 56) for bar, c in enumerate(PR) for p in PAD[c]], 89,
        cc={"74": [[0, 30], [14, 70], [16, 40], [30, 90], [32, 40]], "11": [[0, 70], [2, 100], [32, 100]]}, sound="inst:pad_3_polysynth")
pings = [(4.5, 86, .5), (6.0, 81, 1.0), (12.75, 77, .5), (13.5, 81, 1.2), (20.5, 86, .5), (22, 89, .9), (28.75, 85, .5), (29.5, 81, 1.4)]
L.track("Pings", "pluck", [(p, s, d, 84) for s, p, d in pings], 108, sound="inst:kalimba")
index.append(L.write())

# ----------------------------------------------------------------------------------------------------------- 5
L = Loop("techno-130-am", "Rolling techno", 130, "A minor",
         "One chord, all motion. Kick, offbeat hats, accented 16ths and a dotted-8th rim against the grid. A rumble "
         "bass between the kicks, a dub stab whose filter opens over eight bars, and an acid line from bar 3.", "909", 5)
D = []
for bar in range(8):
    o = bar * 4
    for b in range(4): D.append((36, o + b, .2, 124))
    D += [(39, o + 1, .2, 92), (39, o + 3, .2, 96)]
    for b in range(4): D.append((46, o + b + .5, .2, 94))
    for i in range(16): D.append((42, o + i / 4, .05, 78 if i % 3 == 0 else 44))
    if bar >= 4:
        for b in range(4): D.append((51, o + b + .5, .3, 70))
    if bar % 4 == 3: D += [(45, o + 3.25, .2, 76), (47, o + 3.5, .2, 80), (50, o + 3.75, .2, 86)]
for k in range(int(BEATS / .75)): D.append((37, k * .75, .08, 66 if k % 4 == 0 else 50))
D.append((49, 0, 1, 76))
L.track("Drums", "drums", D)

bass = []
for bar in range(8):
    o = bar * 4
    for b in range(4):
        for s, v in ((.25, 84), (.5, 104), (.75, 90)):
            p = 33
            if bar % 4 == 3 and b == 3: p = 45 if s == .75 else 40
            bass.append((p, o + b + s, .2, v))
L.track("Rumble", "bass", bass, 38, cc={"74": [[0, 60], [16, 70], [30, 96], [32, 60]]}, sound="inst:synth_bass_1")
stab = []
for bar in range(8):
    o = bar * 4
    for s in ([.75, 2.5] if bar % 2 == 0 else [.75, 1.5, 3.25]):
        stab += [(p, o + s, .35, 90 - 2 * i) for i, p in enumerate([57, 60, 64, 67])]
L.track("Dub stab", "keys", stab, 4, cc={"74": ramp(22, 118, 17), "11": [[0, 90], [32, 120]]}, sound="inst:pad_3_polysynth")
ACID = [45, None, 57, 45, 48, None, 45, 55, 57, 45, None, 52, 45, 60, 57, 48]
ACC = {2, 7, 13}
acid = []
for bar in range(2, 8):
    o = bar * 4
    for i, p in enumerate(ACID):
        if p is None: continue
        slide = i + 1 < 16 and ACID[i + 1] is not None and i in (2, 7, 13)
        acid.append((p + 12 + (12 if bar == 7 and i >= 12 else 0), o + i / 4, .32 if slide else .18, 112 if i in ACC else 82))
L.track("Acid", "lead", acid, 81, cc={"74": [[8, 20]] + lfo(8, 23.5, 1.5, 30, 70) + [[24, 50], [30, 124], [32, 90]], "1": [[0, 0], [32, 0]]}, sound="inst:lead_2_sawtooth")
L.track("Atmos", "pad", [(p, 0, 15.9, 46) for p in (69, 72, 76, 83)] + [(p, 16, 15.9, 50) for p in (69, 72, 76, 81)], 89,
        cc={"74": [[0, 30], [32, 80]], "11": [[0, 40], [8, 90], [32, 100]]}, sound="inst:pad_1_new_age", human=0)
index.append(L.write())

# ----------------------------------------------------------------------------------------------------------- 6
SW = .04
L = Loop("amapiano-112-gm", "Amapiano", 112, "G minor",
         "Gm9, Cm9, Ebmaj9, D7#9 twice. A soft four-on-the-floor, busy accented shakers, wood and rim percussion, "
         "the syncopated log drum bass, jazzy Rhodes chords, a warm pad and a flute line in the second half.", "808", 6)
D = []
for bar in range(8):
    o = bar * 4
    for b in range(4): D.append((36, o + b, .2, 98 if b % 2 else 106))
    D += [(39, o + 1, .2, 72), (39, o + 3, .2, 80)]
    for i in range(16): D.append((70, swing(o + i / 4, SW), .05, (84, 38, 60, 46)[i % 4] + (14 if i in (6, 14) else 0)))
    D += [(37, swing(o + .75, SW), .1, 70), (37, o + 1.5, .1, 64), (56, swing(o + 2.25, SW), .1, 58), (37, swing(o + 2.75, SW), .1, 72), (37, swing(o + 3.25, SW), .1, 60)]
    for b in range(4): D.append((46, o + b + .5, .2, 56))
    if bar % 4 == 3: D += [(50, o + 3, .2, 70), (47, swing(o + 3.25, SW), .2, 74), (45, o + 3.5, .2, 80), (41, swing(o + 3.75, SW), .2, 84)]
D.append((49, 0, 1, 70))
L.track("Drums", "drums", D)

PROG = ["Gm9", "Cm9", "Ebmaj9", "D7#9"] * 2
RH = {"Gm9": [58, 62, 65, 69], "Cm9": [58, 62, 63, 67], "Ebmaj9": [58, 62, 65, 67], "D7#9": [54, 60, 65, 69]}
LOG = {"Gm9": [43, 43, 50, 46, 41], "Cm9": [36, 36, 43, 39, 41], "Ebmaj9": [39, 39, 46, 43, 41], "D7#9": [38, 38, 45, 42, 36]}
log = []
for bar, c in enumerate(PROG):
    o = bar * 4
    hits = [0, .75, 1.5, 2.5, 3.0] if bar % 2 == 0 else [0, .75, 1.5, 2.25, 3.25]
    for (s, p), v in zip(zip(hits, LOG[c]), (112, 96, 104, 100, 92)): log.append((p, swing(o + s, SW), .35, v))
    if bar % 2: log.append((LOG[c][2], swing(o + 3.75, SW), .2, 84))
L.track("Log drum", "bass", log, 38, cc={"74": [[0, 70], [32, 90]]}, sound="inst:synth_bass_1")
L.track("Rhodes", "keys", [n for n in
        chords([RH[c] for c in PROG], lambda bar: [(.5, .5, 84), (1.75, .5, 76), (2.5, 1.2, 80)] if bar % 2 == 0 else [(.25, .4, 80), (1.0, .4, 72), (2.0, .4, 78), (3.0, .9, 74)], strum=.012, sw=SW)],
        4, cc={"11": [[0, 100], [32, 116]]}, sound="inst:electric_piano_1")
L.track("Pad", "pad", [(p + 12, bar * 4, 3.95, 50) for bar, c in enumerate(PROG) for p in RH[c][1:]], 89,
        cc={"74": [[0, 44], [32, 84]], "11": [[0, 60], [16, 96], [32, 90]]}, sound="inst:pad_2_warm")
fl = [(.5, 74, .4), (1, 77, .4), (1.5, 79, .9), (2.75, 77, .25), (3, 74, .9),
      (4.5, 75, .4), (5, 74, .4), (5.5, 70, 1.4),
      (8.5, 74, .4), (9, 77, .4), (9.5, 79, .5), (10, 82, .9), (11.25, 79, .5),
      (12.5, 78, .4), (13, 74, .4), (13.5, 72, .4), (14, 74, 1.6)]
L.track("Flute", "lead", [(p, 16 + swing(s, SW), d, 88) for s, p, d in fl], 73, cc={"1": [[16, 0], [21.5, 0], [22.5, 70], [24, 0], [30, 0], [31, 80], [32, 0]]}, sound="inst:flute")
index.append(L.write())

with open(os.path.join(HERE, "index.json"), "w", encoding="utf-8") as f: json.dump(index, f, indent=1)
print("wrote", len(index), "starters")
