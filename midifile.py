"""
Standard MIDI files in and out, multi-track, with controller automation. Pure Python.

Project shape (what the rest of the app passes around):
{
  "bpm": 174.0, "beats": 16.0, "name": "...",
  "tracks": [ { "id": "t1", "name": "Break", "channel": 9, "program": null, "drums": true,
                "notes": [[pitch, start_beat, dur_beats, vel], ...],
                "cc": { "74": [[beat, value], ...] } } ]
}
"""
import math, struct

GM_DRUMS = {35: "kick 2", 36: "kick", 37: "rim", 38: "snare", 39: "clap", 40: "snare 2", 41: "low tom", 42: "closed hat",
            43: "low tom 2", 44: "pedal hat", 45: "mid tom", 46: "open hat", 47: "mid tom 2", 48: "high tom", 49: "crash",
            50: "high tom 2", 51: "ride", 52: "china", 53: "ride bell", 54: "tambourine", 55: "splash", 56: "cowbell",
            57: "crash 2", 59: "ride 2", 69: "cabasa", 70: "shaker", 75: "claves", 76: "wood block"}
NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]


def note_name(p):
    return f"{NOTE_NAMES[int(p) % 12]}{int(p) // 12 - 2}"   # Ableton naming: MIDI 36 = C1


def _vlq(v):
    v = max(0, int(v)); out = [v & 0x7F]; v >>= 7
    while v: out.append((v & 0x7F) | 0x80); v >>= 7
    return bytes(reversed(out))


def read(data, name="import"):
    if data[:4] != b"MThd": raise ValueError("Not a MIDI file (no MThd header)")
    _, fmt, ntr, div = struct.unpack(">IHHH", data[4:14])
    if div & 0x8000: raise ValueError("SMPTE-timed MIDI files are not supported")
    tpq, off, bpm, tracks, maxtick = div, 14, None, [], 0

    def vlq(o):
        v = 0
        while True:
            b = data[o]; o += 1; v = (v << 7) | (b & 0x7F)
            if not b & 0x80: return v, o

    for ti in range(ntr):
        while data[off:off + 4] != b"MTrk":                  # skip unknown chunks
            off += 8 + struct.unpack(">I", data[off + 4:off + 8])[0]
        ln = struct.unpack(">I", data[off + 4:off + 8])[0]; off += 8; end = off + ln
        tick, rs, tname = 0, None, None
        chans = {}                                            # channel -> {"notes", "cc", "program"}
        active = {}
        while off < end:
            dt, off = vlq(off); tick += dt
            st = data[off]
            if st >= 0x80:
                off += 1
                if st < 0xF0: rs = st
            else:
                st = rs
            if st == 0xFF:
                mt = data[off]; off += 1; ml, off = vlq(off); md = data[off:off + ml]; off += ml
                if mt == 0x51 and ml == 3 and bpm is None: bpm = 6e7 / int.from_bytes(md, "big")
                elif mt == 0x03 and not tname: tname = md.decode("latin-1", "ignore").strip()
            elif st in (0xF0, 0xF7):
                sl, off = vlq(off); off += sl
            else:
                kind, ch = st & 0xF0, st & 0x0F
                c = chans.setdefault(ch, {"notes": [], "cc": {}, "program": None})
                if kind in (0xC0, 0xD0):
                    if kind == 0xC0: c["program"] = data[off]
                    off += 1; continue
                a, b = data[off], data[off + 1]; off += 2
                if kind == 0x90 and b > 0:
                    active.setdefault((ch, a), []).append((tick, b))
                elif kind == 0x80 or (kind == 0x90 and b == 0):
                    if active.get((ch, a)):
                        s, v = active[(ch, a)].pop(0)
                        c["notes"].append([a, s / tpq, max(1, tick - s) / tpq, v])
                elif kind == 0xB0:
                    c["cc"].setdefault(str(a), []).append([tick / tpq, b])
                elif kind == 0xE0:                             # pitch bend kept as a pseudo-controller
                    c["cc"].setdefault("pb", []).append([tick / tpq, ((b << 7) | a) / 16383 * 127])
        maxtick = max(maxtick, tick)
        for ch, c in sorted(chans.items()):
            if not c["notes"] and not c["cc"]: continue
            n = len([t for t in tracks]) + 1
            label = tname or (f"Drums" if ch == 9 else f"Track {n}")
            if len([k for k, v in chans.items() if v["notes"]]) > 1: label += f" ch{ch + 1}"
            tracks.append({"id": f"t{n}", "name": label, "channel": ch, "program": c["program"], "drums": ch == 9,
                           "notes": sorted(([round(p, 0), round(s, 4), round(d, 4), v] for p, s, d, v in c["notes"]), key=lambda x: (x[1], x[0])),
                           "cc": {k: [[round(t, 4), round(v, 1)] for t, v in pts] for k, pts in c["cc"].items()}})
    for t in tracks:
        t["notes"] = [[int(p), s, d, int(v)] for p, s, d, v in t["notes"]]
    beats = maxtick / tpq
    beats = max(4.0, math.ceil(beats / 4 - 1e-6) * 4)          # round up to whole bars of 4/4
    return {"name": name, "bpm": round(bpm or 120.0, 3), "file_bpm": round(bpm or 120.0, 3), "tempo_in_file": bpm is not None,
            "beats": beats, "tracks": [t for t in tracks if t["notes"] or t["cc"]]}


def merge(projects):
    """Several clip files (one per Ableton track, say) into one project."""
    out = {"name": " + ".join(p["name"] for p in projects), "bpm": projects[0]["bpm"], "file_bpm": projects[0].get("file_bpm", projects[0]["bpm"]),
           "tempo_in_file": any(p.get("tempo_in_file") for p in projects), "beats": max(p["beats"] for p in projects), "tracks": []}
    for p in projects:
        for t in p["tracks"]:
            t = dict(t); t["id"] = f"t{len(out['tracks']) + 1}"
            if len(p["tracks"]) == 1: t["name"] = p["name"]
            out["tracks"].append(t)
    return out


def write(project, tracks=None, tpq=480):
    """tracks: list of track dicts (default all). Returns bytes. CC breakpoints are written as stepped values every 1/32 beat."""
    tracks = tracks if tracks is not None else project["tracks"]
    end = int(round(project["beats"] * tpq))
    chunks = [b"MThd" + struct.pack(">IHHH", 6, 1, len(tracks) + 1, tpq)]
    meta = [(0, b"\xFF\x58\x04\x04\x02\x18\x08"), (0, b"\xFF\x51\x03" + struct.pack(">I", int(round(6e7 / project["bpm"])))[1:])]
    chunks.append(_track(meta, end))
    for t in tracks:
        ch = t["channel"] & 0x0F; ev = []
        nm = t["name"].encode("latin-1", "ignore")[:120]
        ev.append((0, b"\xFF\x03" + _vlq(len(nm)) + nm))
        if t.get("program") is not None and ch != 9: ev.append((0, bytes([0xC0 | ch, t["program"] & 0x7F])))
        for num, pts in (t.get("cc") or {}).items():
            for tk, val in _cc_steps(pts, tpq, end):
                if num == "pb":
                    v = int(round(val / 127 * 16383)); ev.append((tk, bytes([0xE0 | ch, v & 0x7F, v >> 7])))
                else:
                    ev.append((tk, bytes([0xB0 | ch, int(num) & 0x7F, int(round(val)) & 0x7F])))
        for p, s, d, v in t["notes"]:
            a = int(round(s * tpq)); b = min(end, max(a + 10, int(round((s + d) * tpq))))
            if a < end:
                ev.append((a, bytes([0x90 | ch, int(p) & 0x7F, max(1, min(127, int(v)))])))
                ev.append((b - 0.5, bytes([0x80 | ch, int(p) & 0x7F, 0])))   # -0.5 sorts offs before a same-tick on
        chunks.append(_track(ev, end))
    return b"".join(chunks)


def _cc_steps(pts, tpq, end):
    pts = sorted(pts)
    if not pts: return []
    out, last = [], None
    step = tpq // 8
    for tk in range(0, end, step):
        b = tk / tpq
        if b <= pts[0][0]: v = pts[0][1]
        elif b >= pts[-1][0]: v = pts[-1][1]
        else:
            for (b0, v0), (b1, v1) in zip(pts, pts[1:]):
                if b0 <= b <= b1:
                    v = v0 if b1 == b0 else v0 + (v1 - v0) * (b - b0) / (b1 - b0); break
        v = round(v)
        if v != last: out.append((tk, v)); last = v
    return out


def _track(ev, end):
    ev.sort(key=lambda e: e[0])
    data, last = bytearray(), 0
    for t, msg in ev:
        t = int(math.ceil(t)) if t % 1 else int(t)
        data += _vlq(t - last) + msg; last = t
    data += _vlq(max(0, end - last)) + b"\xFF\x2F\x00"
    return b"MTrk" + struct.pack(">I", len(data)) + bytes(data)


def cc_at(pts, beat):
    if not pts: return None
    pts = sorted(pts)
    if beat <= pts[0][0]: return pts[0][1]
    for (b0, v0), (b1, v1) in zip(pts, pts[1:]):
        if b0 <= beat <= b1: return v0 if b1 == b0 else v0 + (v1 - v0) * (beat - b0) / (b1 - b0)
    return pts[-1][1]


def simplify_cc(pts, beats, tol=3.0):
    """Reduce dense controller data to breakpoints (for prompts and the UI). Ramer-Douglas-Peucker on (beat, value)."""
    pts = sorted(pts)
    if len(pts) <= 2: return [[round(b, 3), round(v)] for b, v in pts]
    def rdp(a, b):
        (x0, y0), (x1, y1) = pts[a], pts[b]; best, idx = 0, None
        for i in range(a + 1, b):
            x, y = pts[i]
            yy = y0 if x1 == x0 else y0 + (y1 - y0) * (x - x0) / (x1 - x0)
            if abs(y - yy) > best: best, idx = abs(y - yy), i
        return [a, b] if best <= tol else rdp(a, idx)[:-1] + rdp(idx, b)
    return [[round(pts[i][0], 3), round(pts[i][1])] for i in rdp(0, len(pts) - 1)]
