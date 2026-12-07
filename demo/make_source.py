#!/usr/bin/env python3
"""
The demo source: 4 bars of liquid drum and bass, 174 BPM, F minor, 7 tracks with controller automation.
Written by Claude for testing, in the style of the genre. It is NOT taken from a real record.
Drop your own MIDI (Halina's set, a licensed pack) into the app instead; this only exists so the app has something to chew on.
"""
import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import midifile

BEATS = 16.0
T = []


def track(name, ch, prog, notes, cc=None, drums=False):
    T.append({"id": f"t{len(T) + 1}", "name": name, "channel": ch, "program": prog, "drums": drums,
              "notes": sorted(([int(p), round(s, 4), round(d, 4), int(v)] for p, s, d, v in notes), key=lambda n: (n[1], n[0])), "cc": cc or {}})


# 1 Break: two-step kick and snare, ghost snares pushed slightly late, shuffled hats, ride, a fill into the loop point
br = []
for bar in range(4):
    o = bar * 4
    br += [(36, o + 0, .2, 120), (36, o + 2.5, .2, 112), (38, o + 1, .25, 118), (38, o + 3, .25, 120)]
    if bar in (1, 3): br.append((36, o + 2.75, .2, 96))
    for g, v in ((1.75, 46), (2.25, 40), (3.75, 50)):
        if not (bar == 3 and g == 3.75): br.append((38, o + g + 0.02, .12, v))
    for i in range(8):
        s = o + i * 0.5
        br.append((42, s + (0.03 if i % 2 else 0), .1, 92 if i % 2 == 0 else 64))
    for i in (1, 3, 5, 7):
        br.append((42, o + i * 0.25 + 0.04, .08, 38))
    br.append((51, o + 0.5, .4, 70)); br.append((51, o + 2.0, .4, 62))
    if bar in (1, 3): br.append((46, o + 3.5, .4, 84))
br += [(38, 15.25, .1, 70), (38, 15.5, .1, 86), (38, 15.75, .1, 104), (37, 13.5, .1, 76), (37, 14.25, .1, 70)]
track("Break", 9, None, br, drums=True)

ROOTS = [29, 25, 34, 24]          # F, Db, Bb, C (sub register)
CHORDS = [[53, 56, 60, 63, 67], [49, 53, 56, 60, 63], [53, 56, 58, 61, 65], [48, 52, 55, 58, 61]]   # Fm9 Dbmaj9 Bbm C7b9

# 2 Sub: two-step rhythm under the kick
sub = []
for bar, r in enumerate(ROOTS):
    o = bar * 4
    sub += [(r, o, 1.4, 112), (r, o + 2.5, 0.9, 104)]
    if bar % 2 == 1: sub.append((r + 12 if bar == 1 else r + 7, o + 3.5, 0.45, 96))
track("Sub", 1, 38, sub)

# 3 Reese: mid bass an octave up, filter (CC74) opens across each two bars, mod wheel (CC1) wobble in bar 4
re = []
for bar, r in enumerate(ROOTS):
    o, m = bar * 4, r + 12
    re += [(m, o, 0.75, 104), (m, o + 1.5, 0.5, 90), (m, o + 2.5, 0.75, 100), (m + (3 if bar % 2 == 0 else 5), o + 3.25, 0.5, 92)]
track("Reese", 2, 39, re, cc={"74": [[0, 30], [3.5, 92], [4, 46], [7.5, 104], [8, 34], [11.5, 88], [12, 50], [14, 118], [16, 40]],
                              "1": [[0, 0], [12, 0], [12.5, 90], [13.5, 20], [14.5, 110], [16, 0]]})

# 4 Keys: Rhodes stabs, syncopated, expression (CC11) dips on the off-beat stabs
ke = []
for bar, ch in enumerate(CHORDS):
    o = bar * 4
    for s, d, v in ((0, .7, 92), (1.5, .45, 74), (2.75, 1.1, 86)):
        ke += [(p, o + s + i * 0.012, d - i * 0.012, v - 3 * i) for i, p in enumerate(ch)]
track("Keys", 3, 4, ke, cc={"11": [[0, 110], [1.5, 84], [2.75, 104], [4, 112], [5.5, 80], [6.75, 100], [8, 108], [9.5, 82], [10.75, 102], [12, 114], [15.9, 127]]})

# 5 Pad: whole-bar chords, an octave up and thinned, swelling in with CC11, brightening with CC74 over the four bars
pa = []
for bar, ch in enumerate(CHORDS):
    pa += [(p + 12, bar * 4, 3.95, 70) for p in ch[1:4]]
track("Pad", 4, 89, pa, cc={"11": [[0, 40], [2, 100], [4, 70], [6, 100], [8, 70], [10, 104], [12, 72], [15.5, 120]], "74": [[0, 50], [16, 100]]})

# 6 Pluck: 16th arpeggio over the chord tones, up-down, accents on the dotted-eighth grid
pl = []
for bar, ch in enumerate(CHORDS):
    seq = [p + 12 for p in ch] + [p + 12 for p in ch[-2:0:-1]]
    for i in range(16):
        pl.append((seq[i % len(seq)], bar * 4 + i * 0.25, 0.2, 96 if i % 3 == 0 else 62))
track("Pluck", 5, 45, pl, cc={"74": [[0, 70], [8, 50], [16, 96]]})

# 7 Lead: a short hook in bar 1, varied in bar 3; bars 2 and 4 answer with fewer notes
le = [(84, 0.5, .45, 100), (82, 1, .45, 92), (80, 1.5, .7, 96), (77, 2.5, .45, 88), (80, 3, .9, 94),
      (80, 4.75, .45, 84), (77, 5.25, 1.5, 88),
      (84, 8.5, .45, 100), (82, 9, .45, 92), (85, 9.5, .7, 98), (84, 10.5, .45, 92), (80, 11, .9, 94),
      (79, 12.75, .45, 86), (80, 13.25, .45, 88), (82, 13.75, 1.6, 92)]
track("Lead", 6, 81, le, cc={"1": [[0, 0], [9.5, 0], [10.2, 70], [11, 20], [13.75, 0], [14.5, 80], [15.4, 30]]})

proj = {"name": "Demo liquid DnB (written by Claude, not a real record)", "bpm": 174.0, "beats": BEATS, "tracks": T}
here = os.path.dirname(os.path.abspath(__file__))
open(os.path.join(here, "liquid_dnb_174_Fm.mid"), "wb").write(midifile.write(proj))
back = midifile.read(open(os.path.join(here, "liquid_dnb_174_Fm.mid"), "rb").read())
assert [len(t["notes"]) for t in back["tracks"]] == [len(t["notes"]) for t in T], "round trip lost notes"
assert back["beats"] == BEATS and abs(back["bpm"] - 174) < 0.01
print("wrote liquid_dnb_174_Fm.mid:", {t["name"]: len(t["notes"]) for t in back["tracks"]}, "cc lanes:", {t["name"]: list(t["cc"]) for t in back["tracks"] if t["cc"]})
