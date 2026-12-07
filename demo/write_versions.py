#!/usr/bin/env python3
"""
The five rewrites of the demo loop for the croissant photo, written by Claude in the build session in the same
JSON format the app asks the model for. Repetitive parts (arpeggios, grids) are generated with small helpers here
instead of typed out note by note. The result goes through rewrite.expand(), the same checker the live route uses.
"""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, ".."))
import midifile, rewrite

src = midifile.read(open(os.path.join(HERE, "liquid_dnb_174_Fm.mid"), "rb").read(), "demo")
ROOTS = [29, 25, 34, 24]; CH = [[53, 56, 60, 63, 67], [49, 53, 56, 60, 63], [53, 56, 58, 61, 65], [48, 52, 55, 58, 61]]


def bars(*rows):           # four 16-step bars; a single row repeats
    rows = list(rows) + [rows[-1]] * (4 - len(rows))
    return "|".join(rows)


def chord_hits(hits, voicings=CH, strum=0.0, octave=0):
    out = []
    for b, ch in enumerate(voicings):
        for s, d, v in hits:
            out += [[p + 12 * octave, round(b * 4 + s + i * strum, 3), round(d - i * strum, 3), v - 2 * i] for i, p in enumerate(ch)]
    return out


V = []

# V1: brushed liquid. Same groove, ghosts softer and later, ride carries the time, keys get a jazz upper extension.
V.append({"name": "Brushed liquid", "idea": "The same roller played like a cafe trio would: ride on the quarters, softer late ghosts, keys voiced with a ninth on top.",
          "tracks": {"t1": {"grid": {"36": bars("X.........x.....", "X.........xx...."),
                                     "38": bars("....X..o.o....o.", "....X..o.o..X...", "....X..o.o....o.", "....X..o.o..X.oo"),
                                     "42": bars("x.o.x.o.x.o.x.o."), "51": bars("x...x...x...x..."), "46": bars("..............x.", "................"),
                                     "37": bars("................", "................", "................", "......o..o......")}},
                     "t2": "keep", "t3": "keep",
                     "t4": {"notes": chord_hits([(0, .7, 88), (1.5, .45, 70), (2.75, 1.1, 82)], [c + [c[-1] + 3] for c in CH], strum=0.02)},
                     "t5": "keep", "t6": "keep", "t7": "keep"}})

# V2: filter disco roller. French touch: off-beat open hats, octave disco bass on the reese, slow filter sweep over 4 bars, keys pump against the kick.
disco_bass = []
for b, r in enumerate(ROOTS):
    m = r + 12
    for i in range(8):
        disco_bass.append([m + (12 if i % 2 else 0), b * 4 + i * 0.5, 0.3, 108 if i % 2 == 0 else 92])
pump = []
for b in range(4):
    for q in range(4):
        pump += [[b * 4 + q, 40], [b * 4 + q + 0.5, 112]]
V.append({"name": "Filter disco roller", "idea": "French touch inside the roller: open hats on every off-beat, an octave-jumping disco bass, and one long filter sweep across the four bars.",
          "tracks": {"t1": {"grid": {"36": bars("X.........x.....", "X.........x..x.."), "38": bars("....X.......X..."),
                                     "46": bars("..x...x...x...x."), "42": bars("x...x...x...x...")}},
                     "t2": "keep",
                     "t3": {"notes": disco_bass, "cc": {"74": [[0, 24], [15.5, 116], [16, 30]], "1": [[0, 0]]}},
                     "t4": {"notes": chord_hits([(0.5, .35, 96), (1.5, .35, 90), (2.5, .35, 96), (3.5, .35, 90)]), "cc": {"11": pump}},
                     "t5": {"notes": [[p + 12, b * 4, 3.95, 64] for b, ch in enumerate(CH) for p in ch[1:4]], "cc": {"11": [[0, 70], [16, 70]], "74": [[0, 30], [16, 110]]}},
                     "t6": "mute", "t7": "keep"}})

# V3: cafe trio. Swung ride, a walking line replaces the sub and reese moves, comping keys in a two-feel, musette turns on the lead.
walk = []
for b, r in enumerate(ROOTS):
    line = {0: [r, r + 3, r + 7, r + 10], 1: [r, r + 4, r + 7, r + 11], 2: [r, r + 3, r + 7, r + 8], 3: [r, r + 4, r + 7, r + 10]}[b]
    for q, p in enumerate(line):
        walk.append([p + 12, b * 4 + q, 0.85, 100 if q == 0 else 86])
lead3 = [[84, .5, .3, 96], [85, .83, .17, 70], [84, 1, .3, 90], [82, 1.33, .5, 86], [80, 2, .9, 92], [77, 3, .3, 82], [79, 3.33, .3, 84], [80, 3.66, .9, 90],
         [80, 6, .3, 82], [79, 6.33, .3, 78], [77, 6.66, 1.2, 86],
         [84, 8.5, .3, 98], [85, 8.83, .17, 72], [84, 9, .3, 92], [85, 9.5, .7, 96], [84, 10.5, .3, 90], [80, 11, .9, 92],
         [79, 13, .3, 84], [80, 13.33, .3, 86], [82, 13.66, 1.8, 90]]
V.append({"name": "Cafe trio", "idea": "A jazz trio playing the loop: swung ride, a walking line where the reese was, keys comping in two, and little musette turns in the melody.",
          "tracks": {"t1": {"grid": {"36": bars("x.........o.....", "x.........o..o.."), "38": bars("....x...o...x...", "....x..o....x..o"),
                                     "51": bars("x...x..xx...x..x"), "42": bars("....x.......x..."), "37": bars("..o.......o.....")}},
                     "t2": "mute", "t3": {"notes": walk, "cc": {"74": [[0, 70], [16, 70]], "1": [[0, 0]]}},
                     "t4": {"notes": chord_hits([(0, 1.6, 80), (2, 1.6, 76)], [c[1:] for c in CH], strum=0.015)},
                     "t5": "mute", "t6": "mute", "t7": {"notes": lead3, "cc": {"1": [[0, 0], [16, 0]]}}}})

# V4: half-time morning. Snare on beat three, kick sparse, pad holds the room, filter opens across all four bars, pluck drops out.
V.append({"name": "Half-time morning", "idea": "The loop at half the felt speed: snare only on beat three, a sparse kick, the pad holding everything while one filter opens over four bars.",
          "tracks": {"t1": {"grid": {"36": bars("X.......................", "X.....x.........")[:0] or bars("X.....x.........", "X.........x....."),
                                     "38": bars("........X.......", "........X.....o."), "42": bars("x...x...x...x..."), "51": bars("..x...x...x...x."),
                                     "46": bars("................", "..............x.")}},
                     "t2": {"notes": [[r, b * 4, 3.8, 108] for b, r in enumerate(ROOTS)]},
                     "t3": {"notes": [[r + 12, b * 4, 1.9, 92] for b, r in enumerate(ROOTS)] + [[r + 12, b * 4 + 2.5, 1.2, 84] for b, r in enumerate(ROOTS)],
                            "cc": {"74": [[0, 20], [16, 100]], "1": [[0, 0]]}},
                     "t4": {"notes": chord_hits([(0, 1.9, 74)], strum=0.03)},
                     "t5": {"notes": [[p + 12, b * 4, 3.95, 76] for b, ch in enumerate(CH) for p in ch], "cc": {"11": [[0, 60], [16, 118]], "74": [[0, 30], [16, 105]]}},
                     "t6": "mute",
                     "t7": {"notes": [[84, 0.5, 1.4, 92], [80, 2, 1.8, 88], [80, 4.75, 2.5, 84], [84, 8.5, 1.4, 94], [85, 10, 1.8, 92], [82, 13, 2.8, 90]]}}})

# V5: laminated. Layers in threes against the four: pluck grouped in dotted eighths, keys on the dotted grid, a rolling snare layer, reese and lead trade.
pl5 = []
for b, ch in enumerate(CH):
    tones = [ch[0] + 12, ch[2] + 12, ch[4] + 12]
    for i in range(0, 16):
        if i % 3 != 2: pl5.append([tones[(i // 1) % 3], b * 4 + i * 0.25, 0.18, 104 if i % 3 == 0 else 66])
ke5 = []
for b, ch in enumerate(CH):
    for s in (0, 0.75, 1.5, 2.25, 3.0):
        ke5 += [[p, round(b * 4 + s, 3), 0.3, 88 - 2 * i] for i, p in enumerate(ch[1:])]
re5 = []
for b, r in enumerate(ROOTS):
    m = r + 12
    if b % 2 == 0: re5 += [[m, b * 4, 0.7, 108], [m + 7, b * 4 + 0.75, 0.5, 96], [m + 12, b * 4 + 1.5, 0.45, 100]]
    else: re5 += [[m, b * 4 + 2.5, 0.7, 104], [m + 3, b * 4 + 3.25, 0.6, 96]]
le5 = [[84, 2.5, .4, 96], [82, 3, .4, 90], [80, 3.5, .45, 92], [84, 10.5, .4, 98], [85, 11, .4, 92], [84, 11.5, .45, 94], [80, 14.5, .4, 90], [79, 15, .4, 86], [77, 15.5, .45, 88]]
V.append({"name": "Laminated", "idea": "Layers folded over each other like pastry: the pluck and keys move in threes against the beat, a rolling snare layer, and the reese and lead take turns.",
          "tracks": {"t1": {"grid": {"36": bars("X.....x...x.....", "X.....x...x..x.."), "38": bars("....X..o.o..X.o.", "....X..oo...X.oo", "....X..o.o..X.o.", "....X..o.oooXooo"),
                                     "42": bars("x.xx.xx.xx.xx.x."), "51": bars("x..x..x..x..x..x"), "46": bars("..............x."), "37": bars("..x..x..x..x..x.")}},
                     "t2": "keep",
                     "t3": {"notes": re5, "cc": {"74": [[0, 40], [2, 110], [4, 40], [6, 110], [8, 40], [10, 110], [12, 40], [14, 120], [16, 40]], "1": [[0, 0], [12, 80], [16, 0]]}},
                     "t4": {"notes": ke5}, "t5": "keep", "t6": {"notes": pl5, "cc": {"74": [[0, 60], [8, 110], [16, 60]]}},
                     "t7": {"notes": le5}}})

reply = {"versions": V}
state = os.path.join(HERE, "state"); os.makedirs(state, exist_ok=True)
json.dump(reply, open(os.path.join(state, "rewrite_reply.json"), "w"), indent=1)
vs = rewrite.expand(src, reply, scale_lock=True)
json.dump({"source": "Claude in the build session (same format and checker as the live route)", "made": "05 Dec", "versions": vs},
          open(os.path.join(state, "versions.json"), "w"), indent=1)
for v in vs:
    print(f"V{v['n']} {v['name']}: " + ", ".join(f"{t}={'keep' if x.get('kept') else 'mute' if x.get('muted') else len(x['notes'])}" for t, x in v["tracks"].items()),
          "| repairs:", v["repairs"] or "none")
