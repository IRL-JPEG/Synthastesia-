#!/usr/bin/env python3
"""
Imago studio: import real MIDI, read a photo's culture, rewrite the MIDI five ways, resample chosen sounds with
Stable Audio 3, and swap between the original instruments and the new samples per track.

  python server.py            then open http://localhost:5180
Keys go in .env next to this file: STABILITY_API_KEY=... (resampling) and ANTHROPIC_API_KEY=... (culture + rewrite).
Without ANTHROPIC_API_KEY the app gives you the prompt to paste into Claude yourself, and takes the reply back.
"""
import io, json, mimetypes, os, re, shutil, sys, threading, time, traceback, urllib.parse, uuid, zipfile
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def read_env(path):
    """Tolerates what Windows shells write: UTF-16 with a BOM (PowerShell), UTF-8 BOM, quotes (cmd echo), 'set ' prefixes."""
    if not os.path.exists(path): return {}
    raw = open(path, "rb").read()
    for enc in (("utf-16",) if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig", "latin-1")):
        try: text = raw.decode(enc); break
        except UnicodeDecodeError: continue
    out = {}
    for line in text.splitlines():
        line = line.strip().strip('"').strip("'")
        if line.lower().startswith(("set ", "export ")): line = line.split(" ", 1)[1].strip()
        m = re.match(r"([A-Za-z_]+)\s*=\s*['\"]?([^'\"\s]+)", line)
        if m: out[m.group(1).upper()] = m.group(2)
    return out


for k, v in read_env(os.path.join(HERE, ".env")).items():
    if not os.environ.get(k): os.environ[k] = v

import midifile, culture, rewrite, resample, analyse, sa3

DATA = os.path.join(HERE, "data"); os.makedirs(DATA, exist_ok=True)
PORT = int(os.environ.get("PORT", 5180))
DEFAULT_RULES = """- Keep the groove recognisable in V1; the further versions may break it.
- Let the culture decide feel: swing, density, register, where the drums leave space.
- Automation should move with the culture: a dub culture opens filters slowly, a rave culture moves them fast.
- Never more than one track changes its role in a version (the bass can become a lead, but not everything at once)."""
LOCKS = {}


def pdir(pid, *a):
    if not re.fullmatch(r"[a-z0-9-]{1,40}", pid): raise ValueError("bad project id")
    return os.path.join(DATA, pid, *a)


def load(pid, name, default=None):
    p = pdir(pid, name)
    if not os.path.exists(p): return default
    with open(p, encoding="utf-8") as f: return json.load(f)


def save(pid, name, obj):
    os.makedirs(pdir(pid), exist_ok=True)
    tmp = pdir(pid, name + ".tmp")
    os.makedirs(os.path.dirname(tmp), exist_ok=True)
    with open(tmp, "w", encoding="utf-8") as f: json.dump(obj, f, indent=1)
    os.replace(tmp, pdir(pid, name))


def projects():
    return sorted(d for d in os.listdir(DATA) if re.fullmatch(r"[a-z0-9-]{1,40}", d) and
                  (os.path.exists(pdir(d, "project.json")) or os.path.exists(pdir(d, "song.json"))))


# ---------------------------------------------------------------- background jobs
JOBS, JLOCK = {}, threading.Lock()


def start_job(kind, pid, label, stages, fn, **extra):
    """Run fn(stage) in a thread. stage(i, note) reports progress; the page polls /api/jobs and stays free to play."""
    job = {"id": uuid.uuid4().hex[:8], "kind": kind, "pid": pid, "label": label, "stages": stages, "notes": [""] * len(stages),
           "stage": 0, "state": "running", "tick": 0, "started": time.time(), **extra}
    with JLOCK: JOBS[job["id"]] = job

    def stage(i, note=None, tick=False):
        job["stage"] = i
        if note is not None: job["notes"][i] = note
        if tick: job["tick"] += 1

    def run():
        try:
            job["result"] = fn(stage) or {}
            job.update(state="done", stage=len(stages), finished=time.time())
        except BaseException as e:
            traceback.print_exc()
            job.update(state="error", error=str(e) or type(e).__name__, finished=time.time())
        job["tick"] += 1
    threading.Thread(target=run, daemon=True).start()
    return job


def jobs_list():
    now = time.time()
    with JLOCK:
        for k in [k for k, j in JOBS.items() if j["state"] != "running" and now - j.get("finished", now) > 3600]: del JOBS[k]
        return sorted(JOBS.values(), key=lambda j: j["started"])


# ---------------------------------------------------------------- photo readings (independent of loops)
READINGS = os.path.join(DATA, "_readings")
ALL_VOICES = ["kick", "snare", "clap", "rim", "closed hat", "open hat", "ride", "crash", "shaker", "perc",
              "sub", "bass", "keys", "pad", "pluck", "lead", "vocal", "fx"]


def rdir(rid, *a):
    if not re.fullmatch(r"[a-z0-9]{4,16}", rid or ""): raise ValueError("bad reading id")
    return os.path.join(READINGS, rid, *a)


def rload(rid, name, default=None):
    p = rdir(rid, name)
    if not os.path.exists(p): return default
    with open(p, encoding="utf-8") as f: return json.load(f)


def rsave(rid, name, obj):
    os.makedirs(rdir(rid), exist_ok=True)
    tmp = rdir(rid, name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f: json.dump(obj, f, indent=1)
    os.replace(tmp, rdir(rid, name))


def new_reading(data, ext, name):
    rid = uuid.uuid4().hex[:8]; os.makedirs(rdir(rid), exist_ok=True)
    with open(rdir(rid, "image" + ext), "wb") as f: f.write(data)
    rsave(rid, "meta.json", {"name": name or "photo", "made": time.time()})
    return rid


def reading_info(rid):
    img = next((f for f in os.listdir(rdir(rid)) if f.startswith("image.")), None)
    meta = rload(rid, "meta.json", {"name": "photo", "made": 0})
    return {"id": rid, "name": meta["name"], "made": meta["made"], "image": f"/data/_readings/{rid}/{img}" if img else None,
            "read": os.path.exists(rdir(rid, "culture.json"))}


def readings():
    if not os.path.isdir(READINGS): return []
    out = [reading_info(r) for r in os.listdir(READINGS) if re.fullmatch(r"[a-z0-9]{4,16}", r)]
    return sorted((r for r in out if r["image"]), key=lambda r: -r["made"])


def pin_reading(pid, rid):
    rdir(rid)
    ptr = load(pid, "reading.json")
    if os.path.exists(pdir(pid, "project.json")) and (not ptr or ptr["rid"] != rid):
        # leaving a photo: freeze the sounds in use, so coming back to it brings them back
        old = ptr["rid"] if ptr and os.path.isdir(rdir(ptr["rid"])) else "none"
        sess = load(pid, f"sessions/{old}.json", {})
        if "picks" not in sess: sess["picks"] = load(pid, "picks.json", {}); save(pid, f"sessions/{old}.json", sess)
    save(pid, "reading.json", {"rid": rid})


def reading_of(pid):
    """(reading id, pinned). A loop with no photo of its own follows the newest photo until it is rewritten or resampled."""
    ptr = load(pid, "reading.json")
    if ptr and os.path.isdir(rdir(ptr["rid"])): return ptr["rid"], True
    old = next((f for f in os.listdir(pdir(pid)) if f.startswith("image.")), None) if os.path.isdir(pdir(pid)) else None
    if old:      # a project from before readings were separate: move its photo and reading out
        with open(pdir(pid, old), "rb") as f: rid = new_reading(f.read(), os.path.splitext(old)[1], (load(pid, "project.json") or {}).get("name", pid).split(" (")[0][:40])
        os.remove(pdir(pid, old))
        for f in ("culture.json", "covers_pending.json"):
            if os.path.exists(pdir(pid, f)): shutil.move(pdir(pid, f), rdir(rid, f))
        pin_reading(pid, rid); return rid, True
    rs = readings()
    return (rs[0]["id"], False) if rs else (None, False)


def culture_of(pid):
    rid, _ = reading_of(pid)
    return rload(rid, "culture.json") if rid else None


# ---------------------------------------------------------------- sessions: one loop with one photo
# Everything made for a loop is kept, tagged with the photo it came from. A session (loop + photo) holds which of those
# new loops sit on the version switch ("deck") and which samples are in use ("picks"). Switch the photo, and the switch
# and the sounds come back as you left them for that photo.
def skey(pid):
    rid, _ = reading_of(pid); return rid or "none"


def sess_load(pid, key): return load(pid, f"sessions/{key}.json", {})
def sess_save(pid, key, sess): save(pid, f"sessions/{key}.json", sess)


def sess_keys(pid):
    d = pdir(pid, "sessions")
    return [f[:-5] for f in os.listdir(d) if f.endswith(".json")] if os.path.isdir(d) else []


def get_picks(pid, key):
    sess = sess_load(pid, key)
    return sess["picks"] if "picks" in sess else load(pid, "picks.json", {})      # a new photo starts with the sounds you last used


def put_picks(pid, key, picks):
    sess = sess_load(pid, key); sess["picks"] = picks; sess_save(pid, key, sess); save(pid, "picks.json", picks)


def batch_list(pid):
    d = pdir(pid, "batches")
    if not os.path.isdir(d): return []
    out = [load(pid, f"batches/{f}") for f in os.listdir(d) if f.endswith(".json")]
    return sorted((b for b in out if b), key=lambda b: b.get("t", 0))


def new_batch(pid, rid, rname, source, n=None):
    b = {"id": uuid.uuid4().hex[:8], "rid": rid or "none", "reading": rname or "", "source": source, "asked": n,
         "made": time.strftime("%d %b %H:%M"), "t": time.time(), "versions": []}
    save(pid, f"batches/{b['id']}.json", b); return b


def deck_show(pid, key, bid, replace=False):
    """Put a batch on the version switch. More than 9 versions showing: the oldest batches step off (they stay saved)."""
    sess = sess_load(pid, key)
    deck = [] if replace else [x for x in sess.get("deck", []) if x != bid and os.path.exists(pdir(pid, f"batches/{x}.json"))]
    deck.append(bid); hidden = []
    size = lambda: sum(len((load(pid, f"batches/{x}.json") or {"versions": []})["versions"]) for x in deck)
    while size() > 9 and len(deck) > 1: hidden.append(deck.pop(0))
    sess["deck"] = deck; sess_save(pid, key, sess); return hidden


def deck_hide(pid, bid):
    for key in sess_keys(pid):
        sess = sess_load(pid, key)
        if bid in sess.get("deck", []): sess["deck"].remove(bid); sess_save(pid, key, sess)


def batch_append(pid, bid, versions, replace_deck=False):
    with LOCKS.setdefault(pid, threading.Lock()):
        b = load(pid, f"batches/{bid}.json"); first = not b["versions"]
        for v in versions: v["vid"] = uuid.uuid4().hex[:8]; v["made"] = time.strftime("%d %b %H:%M")
        b["versions"] += versions; save(pid, f"batches/{bid}.json", b)
        if first: deck_show(pid, b["rid"], bid, replace=replace_deck)


def deck_versions(pid, key):
    out = []
    for bid in sess_load(pid, key).get("deck", []):
        b = load(pid, f"batches/{bid}.json")
        if not b: continue
        for v in b["versions"]: out.append({**v, "key": f"{bid}:{v['vid']}", "bid": bid, "rid": b["rid"], "reading": b["reading"]})
    for n, v in enumerate(out, 1): v["n"] = str(n)
    return out


def find_version(pid, key):
    bid, vid = key.split(":")
    b = load(pid, f"batches/{bid}.json")
    if not b: raise ValueError("That version is gone")
    return b, next(i for i, v in enumerate(b["versions"]) if v["vid"] == vid)


def migrate_versions(pid):
    """versions.json (one list per loop) from before results were kept per photo becomes one saved batch."""
    vs = load(pid, "versions.json")
    if not vs: return
    ptr = load(pid, "reading.json"); key = ptr["rid"] if ptr else "none"
    b = new_batch(pid, key, (vs["versions"][0].get("reading") if vs["versions"] else "") or "", vs.get("source", "earlier"))
    b["made"] = vs.get("made", b["made"])
    for v in vs["versions"]: v["vid"] = uuid.uuid4().hex[:8]; v.pop("n", None)
    b["versions"] = vs["versions"]; save(pid, f"batches/{b['id']}.json", b)
    deck_show(pid, key, b["id"]); os.remove(pdir(pid, "versions.json"))
    if os.path.exists(pdir(pid, "picks.json")) and "picks" not in sess_load(pid, key): put_picks(pid, key, load(pid, "picks.json"))


def made_from(rid):
    """Everything any loop made with this photo."""
    out = []
    for pid in projects():
        proj = load(pid, "project.json")
        if not proj: continue
        bs = [b for b in batch_list(pid) if b["rid"] == rid]
        samples = sum(1 for t in proj["tracks"] for lst in (load(pid, f"samples/{t['id']}/candidates.json", {}) or {}).values() for c in lst if c.get("rid") == rid)
        picks = sess_load(pid, rid).get("picks") or {}
        npicks = sum(len(v) for v in picks.values())
        if bs or samples or (npicks and os.path.exists(pdir(pid, f"sessions/{rid}.json"))):
            cur, _ = reading_of(pid)
            out.append({"pid": pid, "name": proj["name"], "current": cur == rid, "samples": samples, "sounds": npicks,
                        "batches": [{"id": b["id"], "made": b["made"], "names": [v["name"] for v in b["versions"]]} for b in bs]})
    return out


# ---------------------------------------------------------------- copied prompts waiting for a pasted reply
PENDING_F, PLOCK = os.path.join(DATA, "_pending.json"), threading.Lock()


def pend_all():
    if not os.path.exists(PENDING_F): return []
    with open(PENDING_F, encoding="utf-8") as f: return json.load(f)


def pend_put(lst):
    tmp = PENDING_F + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f: json.dump(lst, f)
    os.replace(tmp, PENDING_F)


def pend_add(rec):
    with PLOCK:
        lst = [x for x in pend_all() if not (x["kind"] == rec["kind"] and x.get("pid") == rec.get("pid") and x["rid"] == rec["rid"])]
        rec.update(id=uuid.uuid4().hex[:8], t=time.time(), made=time.strftime("%H:%M")); lst.append(rec); pend_put(lst); return rec


def pend_drop(match):
    with PLOCK: pend_put([x for x in pend_all() if not match(x)])


def pend_public():
    out = []
    for x in pend_all():
        img = None
        try: img = reading_info(x["rid"])["image"] if x["rid"] != "none" else None
        except Exception: pass
        out.append({k: v for k, v in x.items() if k not in ("text", "covers")} | {"image": img})
    return out


def pend_reply(pid_, b):
    x = next((x for x in pend_all() if x["id"] == pid_), None)
    if not x: raise ValueError("That prompt is no longer waiting.")
    reply = culture.parse_json(b["text"])
    if x["kind"] == "culture":
        res = culture.finish_reading(reply, x.get("covers") or {"available": False, "why": "not fetched"}); res["source"] = "pasted reply"
        rsave(x["rid"], "culture.json", res); out = {"kind": "culture", "rid": x["rid"]}
    else:
        pid = x["pid"]; proj = load(pid, "project.json")
        new = rewrite.expand(proj, reply, x.get("lock", True), x.get("n", 5))
        if x["rid"] != "none": pin_reading(pid, x["rid"])
        rname = reading_info(x["rid"])["name"] if x["rid"] != "none" else ""
        bt = new_batch(pid, x["rid"], rname, "pasted reply", x.get("n")); batch_append(pid, bt["id"], new)
        out = {"kind": "rewrite", "pid": pid, "made": len(new)}
    pend_drop(lambda y: y["id"] == pid_); return out


# ---------------------------------------------------------------- the show: a phone sends a photo to the big screen
SHOW_F, SLOCK = os.path.join(DATA, "_show.json"), threading.Lock()


METHODS = ("wasabi", "prompt", "genre")
RELAY = {"ok": None, "why": ""}


def show_load():
    if not os.path.exists(SHOW_F): return {"photos": [], "current": None, "method": "wasabi"}
    with open(SHOW_F, encoding="utf-8") as f: sh = json.load(f)
    sh.setdefault("method", "wasabi"); return sh


def show_save(sh):
    tmp = SHOW_F + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f: json.dump(sh, f)
    os.replace(tmp, SHOW_F)


def lan_ip():
    import socket
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.connect(("10.255.255.255", 1)); ip = s.getsockname()[0]; s.close(); return ip
    except OSError: return "127.0.0.1"


def snap_url():
    base = os.environ.get("RELAY_URL", "").rstrip("/") or os.environ.get("PUBLIC_URL", "").rstrip("/") or f"http://{lan_ip()}:{PORT}"
    return base + "/snap"


def relay_loop():
    """Photos sent to the small web app (relay/, on Heroku) are collected here, so phones never need to reach this computer."""
    import base64, requests
    url, key = os.environ["RELAY_URL"].rstrip("/"), os.environ.get("RELAY_KEY", "")
    while True:
        try:
            r = requests.get(url + "/pull", headers={"x-relay-key": key}, timeout=20)
            if r.status_code == 200:
                RELAY.update(ok=True, why="")
                for ph in r.json().get("photos", []):
                    try: snap_photo(base64.b64decode(ph["data"]), ph.get("name", ""))
                    except Exception as e: print("  a photo from the relay was skipped:", e)
            else:
                RELAY.update(ok=False, why="the relay refused the key (RELAY_KEY must match on both sides)" if r.status_code == 403 else f"the relay answered {r.status_code}")
                time.sleep(6)
        except Exception as e:
            RELAY.update(ok=False, why=f"cannot reach the relay ({type(e).__name__})")
            time.sleep(4)
        time.sleep(1.5)


def show_state():
    sh = show_load(); photos = []
    for rid in sh["photos"]:
        try: photos.append(reading_info(rid))
        except Exception: pass
    running = {j.get("rid") for j in jobs_list() if j["kind"] == "culture" and j["state"] == "running"}
    for ph in photos: ph["reading"] = ph["id"] in running
    mine = {ph["id"] for ph in photos}
    return {"snap_url": snap_url(), "method": sh["method"], "input": sh.get("input", "qr"), "relay": bool(os.environ.get("RELAY_URL")), "relay_ok": RELAY["ok"], "relay_why": RELAY["why"], "photos": photos, "current": sh["current"] if sh["current"] in mine or any(r["id"] == sh["current"] for r in readings()) else None,
            "library": [r for r in readings() if r["read"] and r["id"] not in mine][:8],
            "anthropic": bool(os.environ.get("ANTHROPIC_API_KEY")), "stability": bool(os.environ.get("STABILITY_API_KEY"))}


def snap_photo(data, who):
    """A photo from a phone: make it a clean JPEG (turned upright, no location data), keep it, start reading it."""
    import io as _io
    from PIL import Image, ImageOps
    if len(data) > 20 * 1024 * 1024: raise ValueError("That photo is too large.")
    try:
        im = ImageOps.exif_transpose(Image.open(_io.BytesIO(data))).convert("RGB")
    except Exception:
        raise ValueError("Could not read that photo. Try taking it with the camera.")
    im.thumbnail((1600, 1600)); out = _io.BytesIO(); im.save(out, "JPEG", quality=88)
    who = re.sub(r"[^\w '-]+", "", who or "").strip()[:20]
    name = (who + ("' photo" if who.lower().endswith("s") else "'s photo")) if who else "Photo " + time.strftime("%H:%M")
    rid = new_reading(out.getvalue(), ".jpg", name)
    with SLOCK:
        sh = show_load(); sh["photos"].append(rid)
        if not sh["current"]: sh["current"] = rid
        show_save(sh)
    if os.environ.get("ANTHROPIC_API_KEY"): culture_job(rid, True, sh.get("method", "wasabi"))
    return {"ok": True, "rid": rid, "name": name}


def state(pid):
    proj = load(pid, "project.json")
    if proj is None:
        if os.path.exists(pdir(pid, "song.json")): return {"id": pid, "needs_import": True, "has_song": True}
        raise FileNotFoundError(pid)
    for t in proj["tracks"]:
        t.setdefault("role", analyse.detect_role(t)[0])
    samples = {}
    for t in proj["tracks"]:
        c = load(pid, f"samples/{t['id']}/candidates.json")
        if c: samples[t["id"]] = c
    rid, pinned = reading_of(pid)
    info = reading_info(rid) if rid else None
    migrate_versions(pid); key = rid or "none"
    deck = sess_load(pid, key).get("deck", []); vlist = deck_versions(pid, key); bl = batch_list(pid)
    images = {}
    for b in bl:
        if b["rid"] not in images:
            try: images[b["rid"]] = reading_info(b["rid"])["image"] if b["rid"] != "none" else None
            except Exception: images[b["rid"]] = None
    batches = [{"id": b["id"], "rid": b["rid"], "reading": b["reading"], "made": b["made"], "source": b["source"], "image": images.get(b["rid"]),
                "names": [v["name"] for v in b["versions"]], "shown": b["id"] in deck and b["rid"] == key} for b in bl]
    sessions = {}
    for b in bl: sessions.setdefault(b["rid"], {"versions": 0, "batches": 0}); sessions[b["rid"]]["versions"] += len(b["versions"]); sessions[b["rid"]]["batches"] += 1
    last = next((b for b in reversed(bl) if b["id"] in deck), None)
    return {"id": pid, "project": proj, "image": info["image"] if info else None, "culture": rload(rid, "culture.json") if rid else None,
            "reading": {**info, "pinned": pinned} if info else None, "readings": readings(), "batches": batches, "sessions": sessions,
            "versions": {"versions": vlist, "source": last["source"], "made": last["made"]} if vlist and last else None,
            "sample_prompts": sess_load(pid, key).get("prompts"), "sample_production": sess_load(pid, key).get("production"), "focus": sess_load(pid, key).get("focus"),
            "samples": samples, "picks": get_picks(pid, key),
            "mix": load(pid, "mix.json", {}), "rules": load(pid, "rules.json", {"text": DEFAULT_RULES})["text"],
            "has_song": os.path.exists(pdir(pid, "song.json"))}


def grid_song(song, settings):
    """The whole song with times in beats on the chosen grid (keep the file's beats, or re-time to a tempo)."""
    bpm = settings["grid_bpm"] if settings.get("grid") == "retime" else song["file_bpm"]
    return analyse.retime(song, bpm, float(settings.get("offset_s", 0.0)))


def analysis(pid, q):
    song = load(pid, "song.json")
    if not song.get("tidied"):
        names, base = analyse.tidy_names(song["tracks"])
        for t, n in zip(song["tracks"], names): t["name"] = n
        if base: song["name"] = base
        song["tidied"] = True; save(pid, "song.json", song)
    tempo = load(pid, "tempo.json")
    if tempo is None: tempo = analyse.detect_tempo(song); save(pid, "tempo.json", tempo)
    prev = load(pid, "import.json", {})
    rec = tempo["recommend"]; c0 = (tempo["candidates"] or [tempo["as_written"]])[0]
    settings = {"grid": rec, "grid_bpm": c0["bpm"] if rec == "retime" else song["file_bpm"],
                "offset_s": (c0 if rec == "retime" else tempo["as_written"])["offset_s"],
                "play_bpm": c0["bpm"] if rec == "retime" else song["file_bpm"], "bars": 8, "tighten": False}
    settings.update(prev)
    for k in ("grid", "grid_bpm", "offset_s", "bars"):
        if k in q: settings[k] = q[k][0] if k == "grid" else float(q[k][0])
    settings["bars"] = int(settings["bars"])
    g = grid_song(song, settings)
    if "start_bar" not in prev or "grid" in q or "offset_s" in q: settings["suggested_start"] = analyse.suggest(g, settings["bars"])
    else: settings["suggested_start"] = analyse.suggest(g, settings["bars"])
    tracks = []
    for t in song["tracks"]:
        role, why, warn = analyse.detect_role(t)
        tracks.append({"id": t["id"], "name": t["name"], "notes": len(t["notes"]), "channel": t["channel"] + 1, "program": t.get("program"),
                       "detected": role, "why": why, "warning": warn, "role": (prev.get("roles") or {}).get(t["id"], role),
                       "keep": t["id"] in prev["keep"] if prev.get("keep") is not None else True})
    return {"name": song["name"], "file_bpm": song["file_bpm"], "tempo": tempo, "settings": settings, "tracks": tracks,
            "bars_total": int(g["beats"] // 4), "density": analyse.density(g)}


def build(pid, b):
    song = load(pid, "song.json")
    settings = {k: b[k] for k in ("grid", "grid_bpm", "offset_s", "play_bpm", "start_bar", "bars", "tighten", "level", "roles", "keep", "names") if k in b}
    g = grid_song(song, settings)
    loop = analyse.cut(g, int(settings["start_bar"]), int(settings["bars"]), set(settings["keep"]))
    loop["bpm"] = round(float(settings["play_bpm"]), 2)
    for t in loop["tracks"]:
        t["role"] = settings["roles"].get(t["id"], analyse.detect_role(t)[0])
        t["drums"] = t["role"] == "drums"
        if t["drums"]:   # drum notes are often a few ticks long; give each hit a playable length
            for n in t["notes"]: n[2] = max(n[2], 0.1)
        if settings.get("names", {}).get(t["id"]): t["name"] = settings["names"][t["id"]]
        if settings.get("level", True) and t["notes"]:
            # transcriptions often come in very quiet (Burial drums ~18) or all at 100; bring the median to 96, keep the shape
            vs = sorted(n[3] for n in t["notes"]); med = vs[len(vs) // 2]
            if med < 70:
                k = 96 / max(1, med)
                for n in t["notes"]: n[3] = int(max(1, min(127, round(n[3] * k))))
        if settings.get("tighten"):
            for n in t["notes"]: n[1] = round(round(n[1] * 4) / 4, 4)
            t["notes"] = rewrite._sanitize(t["notes"], loop["beats"])
    loop["tracks"] = [t for t in loop["tracks"] if t["notes"] or t["cc"]]
    loop["name"] = song["name"]
    save(pid, "project.json", loop); save(pid, "import.json", settings)
    if os.path.exists(pdir(pid, "versions.json")): os.remove(pdir(pid, "versions.json"))
    for key in sess_keys(pid):       # a rebuilt loop has different notes: older new-loops stay saved but step off the switch
        sess = sess_load(pid, key); sess["deck"] = []; sess_save(pid, key, sess)
    return {"tracks": len(loop["tracks"]), "bpm": loop["bpm"], "beats": loop["beats"]}


def library(voice, exclude):
    """Every sample made for this voice in any project, picked ones first."""
    out = []
    for pid in projects():
        if pid == exclude or not os.path.isdir(pdir(pid, "samples")): continue
        proj = load(pid, "project.json", {"name": pid, "tracks": []}); picks = load(pid, "picks.json", {})
        names = {t["id"]: t["name"] for t in proj["tracks"]}
        for tid in os.listdir(pdir(pid, "samples")):
            for c in load(pid, f"samples/{tid}/candidates.json", {}).get(voice, []):
                info = None
                try: info = reading_info(c["rid"]) if c.get("rid") and c["rid"] != "none" else None
                except Exception: pass
                out.append({**c, "from_pid": pid, "from_tid": tid, "from": f"{proj['name'].split(' (')[0][:30]} / {names.get(tid, tid)}",
                            "name": sample_name(c), "photo": info["name"] if info else "", "image": info["image"] if info else None,
                            "picked": c["id"] in resample.as_list(picks.get(tid, {}).get(voice)), "src": f"/data/{pid}/samples/{tid}/{c['url']}"})
    out.sort(key=lambda c: (not c.get("rid"), c.get("photo", ""), not c["picked"], c["from"]))
    return out[:80]


def adopt(pid, tid, b):
    src_c = next(c for c in load(b["from_pid"], f"samples/{b['from_tid']}/candidates.json", {}).get(b["voice"], []) if c["id"] == b["id"])
    folder = pdir(pid, "samples", tid); vdir = b["voice"].replace(" ", "-")
    os.makedirs(os.path.join(folder, "hits", vdir), exist_ok=True)
    cands = load(pid, f"samples/{tid}/candidates.json", {})
    n = 1 + sum(1 for c in cands.get(b["voice"], []) if c["take"] == "L")
    fn = f"lib-{n}.wav"
    shutil.copy(pdir(b["from_pid"], "samples", b["from_tid"], src_c["url"]), os.path.join(folder, "hits", vdir, fn))
    new = {**src_c, "id": f"{b['voice']}/L/{n}", "take": "L", "n": n, "url": f"hits/{vdir}/{fn}", "from": b.get("from", b["from_pid"])}
    new["name"] = sample_name(src_c)        # keep the name it was found by
    cands.setdefault(b["voice"], []).append(new)
    save(pid, f"samples/{tid}/candidates.json", cands)
    key = skey(pid)
    with LOCKS.setdefault(pid + "/picks", threading.Lock()):
        picks = get_picks(pid, key); picks.setdefault(tid, {})[b["voice"]] = new["id"]; put_picks(pid, key, picks)
    return {"candidates": cands, "picks": picks}


def image_bytes(rid):
    img = next((f for f in os.listdir(rdir(rid)) if f.startswith("image.")), None) if rid else None
    if not img: raise ValueError("Add a photo first")
    with open(rdir(rid, img), "rb") as f: return f.read(), mimetypes.guess_type(img)[0] or "image/jpeg"


def culture_job(rid, use_covers, method="wasabi"):
    name = reading_info(rid)["name"]
    own = method == "prompt"            # the model's own knowledge of music: no sleeves, no WASABI search
    if own: use_covers = False

    def fn(stage):
        img, mime = image_bytes(rid)
        stage(0, "looking" if not own else "not used in this method")
        covers = culture.cover_neighbours(img) if use_covers else {"available": False, "why": "switched off"}
        if not own: stage(0, ", ".join(n["artist"] for n in covers["neighbours"][:4]) if covers.get("available") else covers.get("why", "not used"))
        stage(1, "the model is looking at the photo")
        system, user = culture.culture_prompt(covers, ALL_VOICES)
        content = [{"type": "image", "source": {"type": "base64", "media_type": mime, "data": __import__("base64").b64encode(img).decode()}},
                   {"type": "text", "text": user}]
        reading = culture.llm(system, content, 4000)
        stage(1, "; ".join((reading.get("refs") or [])[:2]))
        stage(2, "searching" if not own else "not used in this method")
        res = culture.finish_reading(reading, covers, graph=not own)
        g = res.get("graph", {}); res["method"] = method
        if not own: stage(2, ", ".join(a["artist"] for a in g.get("artists", [])[:4]) if g.get("available") else g.get("why", "not used"))
        res["source"] = f"{os.environ.get('IMAGO_MODEL', 'claude-sonnet-5-5')} via the API, {time.strftime('%d %b %H:%M')}"
        rsave(rid, "culture.json", res)
        return {"rid": rid}
    return start_job("culture", None, f"Reading {name}", ["Similar covers", "Reading the photo", "WASABI artists"], fn, rid=rid)


def rewrite_job(pid, n, scale_lock, add, focus=None, method="wasabi"):
    proj = load(pid, "project.json"); rid, _ = reading_of(pid)
    cult = rload(rid, "culture.json") if rid else None
    if not cult: raise ValueError("Read the photo's culture first.")
    pin_reading(pid, rid)
    old = deck_versions(pid, rid) if add else []
    rules = load(pid, "rules.json", {"text": DEFAULT_RULES})["text"]
    slots = rewrite.slots_for(n, method); model = os.environ.get("IMAGO_MODEL", "claude-sonnet-5-5"); rname = reading_info(rid)["name"]
    existing = [f"{v['name']}: {v['idea']}" for v in old]
    bt = new_batch(pid, rid, rname, f"{model} via the API", n)
    if focus or method != "wasabi":
        bt.update(focus=focus or [], method=method); save(pid, f"batches/{bt['id']}.json", bt)

    def fn(stage):
        from concurrent.futures import ThreadPoolExecutor, as_completed
        stage(0, f"0 of {n} back")
        first, back, errors = True, 0, []

        def one(i):
            system, user = rewrite.build_prompt(proj, cult, rules, scale_lock, n, slot=i, existing=existing, focus=focus, method=method)
            return rewrite.expand(proj, culture.llm(system, [{"type": "text", "text": user}], 12000), scale_lock, 1)

        with ThreadPoolExecutor(n) as ex:
            futs = {ex.submit(one, i): i for i in range(n)}
            for f in as_completed(futs):
                try:
                    vs = f.result()
                    batch_append(pid, bt["id"], vs, replace_deck=not add); first = False; back += 1
                    stage(0, f"{back} of {n} back: {vs[0]['name']}", tick=True)
                except Exception as e:
                    traceback.print_exc(); errors.append(f"{slots[futs[f]][0]}: {e}")
        if not back:
            os.remove(pdir(pid, f"batches/{bt['id']}.json")); raise RuntimeError("; ".join(errors))
        return {"made": back, "errors": errors, "bid": bt["id"]}
    return start_job("rewrite", pid, f"{n} new loop{'s' if n > 1 else ''} for {proj['name'][:28]}", [f"Writing {n} loop{'s' if n > 1 else ''}"], fn)


def auto_pick(pid, tid, cands, key):
    """Give every voice with samples but no pick its most likely slice (made with this photo if possible), so 'Samples' plays at once."""
    with LOCKS.setdefault(pid + "/picks", threading.Lock()):
        picks = get_picks(pid, key); mine = picks.setdefault(tid, {}); changed = False
        for voice, lst in cands.items():
            if mine.get(voice) or not lst: continue
            lst = [c for c in lst if c.get("rid") == key] or lst
            best = next((c for c in lst if c.get("sounds_like") == voice), lst[0])
            mine[voice] = best["id"]; changed = True
        if changed: put_picks(pid, key, picks)
        return picks


def take_jobs(voices, have, rid=None):
    """Front-end voice specs -> one job per take. 'zones' asks a pitched voice for a low, middle and high root."""
    jobs = []
    for v in voices:
        off = max([0] + [c["take"] for c in have.get(v["voice"], []) if isinstance(c["take"], int)])
        roots = v.get("zones") if v.get("tonal") and v.get("zones") else [v.get("root")]
        k = 0
        for _ in range(int(v.get("takes", 1))):
            for root in roots:
                k += 1
                prompt = v["prompt"]
                if v.get("tonal") and root is not None and root != v.get("root"):
                    name = re.sub(r"-?\d+$", "", midifile.note_name(int(round(root))))
                    prompt, k2 = re.subn(r"on the pitch [A-G][#b]?", f"on the pitch {name}", prompt)
                    if not k2: prompt += f" Pitch: {name}."
                jobs.append({"voice": v["voice"], "take": off + k, "prompt": prompt, "tonal": bool(v.get("tonal")), "root": root, "rid": rid})
    return jobs


def resample_job(pid, plan, label, key="none"):
    """plan: [(tid, [take jobs])]. One background job, takes run five at a time."""
    if not os.environ.get("STABILITY_API_KEY"): raise ValueError("No Stable Audio key in .env.")
    total = sum(len(j) for _, j in plan)
    if not total: raise ValueError("Nothing to generate: set takes above zero.")
    if total > 40: raise ValueError(f"{total} generations at once is more than 40. Fewer takes, please.")

    def fn(stage):
        done, errors = [0], []
        stage(0, f"0 of {total} takes back")
        for tid, jobs in plan:
            def tick(j, n_hits, err):
                done[0] += 1; stage(0, f"{done[0]} of {total} takes back ({j['voice']}: {'failed' if err else str(n_hits) + ' slices'})", tick=True)
            with LOCKS.setdefault(pid + "/" + tid, threading.Lock()):
                cands, errs = resample.generate(pdir(pid, "samples", tid), jobs, on_done=tick)
            errors += errs; auto_pick(pid, tid, cands, key); stage(0, tick=True)
        return {"errors": errors, "credits": 8 * (total - len(errors))}
    return start_job("resample", pid, label, [f"Generating {total} take{'s' if total > 1 else ''}"], fn, tids=[t for t, _ in plan])


def vary_job(pid, tid, b):
    if not os.environ.get("STABILITY_API_KEY"): raise ValueError("No Stable Audio key in .env.")
    folder = pdir(pid, "samples", tid)
    c = resample.find(folder, b["id"])
    takes = max(1, min(3, int(b.get("takes", 1)))); rid, _ = reading_of(pid)
    if rid: pin_reading(pid, rid)

    def fn(stage):
        stage(0, "sending the sample")
        errors = []
        for k in range(takes):
            with LOCKS.setdefault(pid + "/" + tid, threading.Lock()):
                cands, err = resample.vary(folder, c, b.get("prompt") or "", float(b.get("strength", 0.7)), rid=rid)
            if err: errors.append(err)
            stage(0, f"{k + 1} of {takes} back", tick=True)
        if len(errors) == takes: raise RuntimeError("; ".join(errors))
        return {"errors": errors, "credits": 8 * (takes - len(errors))}
    return start_job("resample", pid, f"More like {c['voice']} {c['take']}.{c['n']}", ["Variations"], fn, tids=[tid])


STARTERS = os.path.join(HERE, "starters")


def starters():
    p = os.path.join(STARTERS, "index.json")
    if not os.path.exists(p): return []
    with open(p, encoding="utf-8") as f: return json.load(f)


def new_from_starter(sid, fresh=False):
    if not re.fullmatch(r"[a-z0-9-]{1,40}", sid) or not os.path.exists(os.path.join(STARTERS, sid, "project.json")): raise ValueError("No such genre loop")
    with open(os.path.join(STARTERS, sid, "project.json"), encoding="utf-8") as f: proj = json.load(f)
    if not fresh:
        for pid in projects():
            if (load(pid, "project.json") or {}).get("starter") == sid: return {"id": pid, "existing": True}
    pid = "-".join(sid.split("-")[:-2])[:28] + "-" + uuid.uuid4().hex[:4]
    save(pid, "project.json", proj)
    return {"id": pid}


def apply_feel(proj):
    """Bake the playback settings (swing, transpose) into a copy for export."""
    st = proj.get("settings") or {}
    sw = (float(st.get("swing", 50)) - 50) / 50 * 0.25 * 0.5      # 75% swing = an off 16th pushed half a 16th late
    tr = int(st.get("transpose", 0))
    if not sw and not tr: return proj
    p = json.loads(json.dumps(proj))
    for t in p["tracks"]:
        for n in t["notes"]:
            q = n[1] * 4
            if sw and abs(q - round(q)) < 0.02 and round(q) % 2 == 1: n[1] = round(n[1] + sw, 4)
            if tr and not t.get("drums"): n[0] = max(0, min(127, n[0] + tr))
    return p


def photo_name(rid):
    try: return reading_info(rid)["name"] if rid and rid != "none" else ""
    except Exception: return ""


def sample_name(c):
    """A sample is named by its photo: 'blue wall kick 2.3', unless you renamed it."""
    return c.get("name") or " ".join(x for x in (photo_name(c.get("rid")), c["voice"], f"{c['take']}.{c['n']}") if x)


def export_zip(pid):
    st = state(pid); proj = apply_feel(st["project"]); vs = st["versions"] or {"versions": []}
    buf = io.BytesIO(); z = zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED)
    safe = lambda s: re.sub(r"\s+", " ", re.sub(r"[^\w ._-]+", "", s)).strip()
    scenes = [("0 original", proj)] + [(f"{v['n']} {safe(v['name'])}" + (f" ({safe(v['reading'])})" if v.get("reading") else ""),
                                        apply_feel(rewrite.version_project(st["project"], v))) for v in vs["versions"]]
    for rid in {v.get("rid") for v in vs["versions"]} | {(st.get("reading") or {}).get("id")}:
        if not rid or rid == "none" or not os.path.isdir(rdir(rid)): continue
        img = next((f for f in os.listdir(rdir(rid)) if f.startswith("image.")), None)
        if img: z.write(rdir(rid, img), f"photos/{safe(photo_name(rid)) or rid}{os.path.splitext(img)[1]}")
    for label, p in scenes:
        z.writestr(f"full scenes/{label}.mid", midifile.write(p))
        for t in p["tracks"]:
            if t["notes"]: z.writestr(f"tracks/{safe(t['name'])}/{label}.mid", midifile.write(p, [t]))
    for tid, voices in (st["picks"] or {}).items():
        t = next((t for t in proj["tracks"] if t["id"] == tid), None)
        if not t: continue
        for voice, cids in voices.items():
            cids = resample.as_list(cids)
            for k, cid in enumerate(cids, 1):
                c = next((c for c in st["samples"].get(tid, {}).get(voice, []) if c["id"] == cid), None)
                if not c: continue
                pads = "" if c["root"] is not None else " " + " ".join(midifile.note_name(p) for p in resample.voices_for_pitches(t, voice))
                root = f" (root {midifile.note_name(round(c['root']))} = {c['root']})" if c["root"] is not None else ""
                rr = f" {k} of {len(cids)}" if len(cids) > 1 else ""
                z.write(pdir(pid, "samples", tid, c["url"]), f"samples/{safe(t['name'])}/{safe(sample_name(c))}{rr}{pads}{root}.wav")
    z.writestr("README.txt", "Drag tracks/<track>/*.mid onto a MIDI track in Live: each file lands as one clip, one per scene row.\n"
               "New loops carry the photo they came from in brackets; the photos are in photos/. Samples are named by their photo too.\n"
               "Controller automation (CC) is inside the clips as envelopes.\nSamples: drum files are named by the pads they play (Ableton names, C1 = MIDI 36).\n"
               "Pitched samples carry their root note: drop into Simpler and set that root.\n"
               "A voice with several files ('1 of 3') was set to rotate (drums) or to split the keyboard by root (pitched): "
               "use a Drum Rack chain per file, or Sampler zones.\n")
    z.close(); return buf.getvalue()


resample.voices_for_pitches = lambda t, voice: next((v["pitches"] for v in resample.voices_for(t) if v["voice"] == voice), [])


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def send(self, code, body, ctype="application/json"):
        if not isinstance(body, (bytes, bytearray)): body = json.dumps(body).encode()
        self.send_response(code); self.send_header("content-type", ctype); self.send_header("content-length", str(len(body)))
        self.send_header("cache-control", "no-store"); self.end_headers(); self.wfile.write(body)

    def body(self):
        n = int(self.headers.get("content-length") or 0); return self.rfile.read(n) if n else b""

    def jbody(self):
        b = self.body(); return json.loads(b) if b else {}

    def static(self, path, root):
        full = os.path.abspath(os.path.join(root, path))
        if not full.startswith(os.path.abspath(root)) or not os.path.isfile(full): return self.send(404, {"error": "not found"})
        self.send(200, open(full, "rb").read(), mimetypes.guess_type(full)[0] or "application/octet-stream")

    def local(self):
        pw = os.environ.get("IMAGO_PASSWORD")        # hosted (Heroku): everything but /snap asks for this password
        if pw:
            import base64, hmac
            a = self.headers.get("authorization", "")
            try: given = base64.b64decode(a[6:]).decode("utf-8").split(":", 1)[-1] if a[:6].lower() == "basic " else ""
            except Exception: given = ""
            return hmac.compare_digest(given.encode(), pw.encode())
        if os.environ.get("IMAGO_OPEN"): return True
        if any(self.headers.get(h) for h in ("x-forwarded-for", "x-forwarded-host", "cf-connecting-ip")): return False     # arrived through a tunnel
        return self.client_address[0] in ("127.0.0.1", "::1", "::ffff:127.0.0.1")

    def deny(self, msg):
        if not os.environ.get("IMAGO_PASSWORD"): return self.send(403, {"error": msg})
        body = b"Imago studio: password needed. Phones: open /snap."
        self.send_response(401); self.send_header("www-authenticate", 'Basic realm="Imago studio", charset="UTF-8"')
        self.send_header("content-type", "text/plain; charset=utf-8"); self.send_header("content-length", str(len(body)))
        self.end_headers(); self.wfile.write(body)

    def do_GET(self):
        try:
            u = urllib.parse.urlparse(self.path); p = u.path; q = urllib.parse.parse_qs(u.query)
            if p == "/snap": return self.static("snap.html", os.path.join(HERE, "public"))
            if not self.local(): return self.deny("This address only takes photos. Open /snap.")
            if p == "/show": return self.static("show.html", os.path.join(HERE, "public"))
            if p.startswith("/logo/"): return self.static(urllib.parse.unquote(p[6:]), os.path.join(HERE, "public", "logo"))
            if p.startswith("/vendor/"): return self.static(urllib.parse.unquote(p[8:]), os.path.join(HERE, "public", "vendor"))
            if p == "/api/show": return self.send(200, show_state())
            if p in ("/", "/index.html"): return self.static("index.html", os.path.join(HERE, "public"))
            if p.startswith("/data/"): return self.static(p[6:], DATA)
            if p.startswith("/sounds/"): return self.static(urllib.parse.unquote(p[8:]), os.path.join(HERE, "public", "sounds"))
            if p.startswith("/covers/"): return self.static(p[8:], os.path.join(culture.COVERS, "covers"))
            if p == "/api/status":
                idx = os.path.join(culture.COVERS, "index.csv")
                return self.send(200, {"stability": bool(os.environ.get("STABILITY_API_KEY")), "anthropic": bool(os.environ.get("ANTHROPIC_API_KEY")),
                                       "covers": sum(1 for _ in open(idx, encoding="utf-8")) - 1 if os.path.exists(idx) else 0,
                                       "wsim": culture.wsim_ready()[0], "wsim_why": culture.wsim_ready()[1], "covers_why": culture.clip_ready()[1],
                                       "projects": projects()})
            if p == "/api/jobs": return self.send(200, {"jobs": jobs_list(), "pending": pend_public()})
            mp = re.fullmatch(r"/api/pending/([a-z0-9]+)", p)
            if mp:
                x = next((x for x in pend_all() if x["id"] == mp.group(1)), None)
                return self.send(200, {"text": x["text"]}) if x else self.send(404, {"error": "That prompt is no longer waiting."})
            mr = re.fullmatch(r"/api/readings/([a-z0-9]+)/made", p)
            if mr: rdir(mr.group(1)); return self.send(200, {"made": made_from(mr.group(1))})
            if p == "/api/readings": return self.send(200, {"readings": readings()})
            if p == "/api/balance":
                if not os.environ.get("STABILITY_API_KEY"): return self.send(200, {"credits": None})
                try: return self.send(200, {"credits": sa3.balance()})
                except Exception as e: return self.send(200, {"credits": None, "error": str(e)})
            if p == "/api/starters": return self.send(200, {"starters": starters()})
            if p.startswith("/starters/") and p.endswith(".mid"): return self.static(urllib.parse.unquote(p[10:]), STARTERS)
            if p == "/api/library":
                return self.send(200, {"candidates": library(q["voice"][0], q.get("exclude", [""])[0])})
            m = re.fullmatch(r"/api/p/([a-z0-9-]+)(/.*)?", p)
            if not m: return self.send(404, {"error": "not found"})
            pid, rest = m.group(1), m.group(2) or ""
            if rest == "": return self.send(200, state(pid))
            if rest == "/culture_prompt":
                rid, _ = reading_of(pid); img, _ = image_bytes(rid)
                covers = culture.cover_neighbours(img) if q.get("covers", ["1"])[0] == "1" else {"available": False, "why": "switched off"}
                system, user = culture.culture_prompt(covers, ALL_VOICES)
                rsave(rid, "covers_pending.json", covers)
                text = system + "\n\n" + user + "\n\n(Attach the photo.)"
                pend_add({"kind": "culture", "rid": rid, "label": f"Reading the photo \"{reading_info(rid)['name']}\"", "text": text, "covers": covers})
                return self.send(200, {"text": text, "covers": covers})
            if rest == "/rewrite_prompt":
                st = state(pid)
                n = int(q.get("n", ["5"])[0]); lockv = q.get("lock", ["1"])[0] == "1"
                system, user = rewrite.build_prompt(st["project"], st["culture"], st["rules"], lockv, n)
                text = system + "\n\n" + user; rid = (st.get("reading") or {}).get("id") or "none"
                pend_add({"kind": "rewrite", "pid": pid, "rid": rid, "n": n, "lock": lockv, "text": text,
                          "label": f"{n} new loop{'s' if n > 1 else ''} for {st['project']['name'][:28]}" + (f" from \"{st['reading']['name']}\"" if st.get("reading") else "")})
                return self.send(200, {"text": text})
            m4 = re.fullmatch(r"/sampler/(t\d+)", rest)
            if m4:
                with LOCKS.setdefault(pid + "/" + m4.group(1), threading.Lock()):
                    return self.send(200, resample.sampler_info(pdir(pid, "samples", m4.group(1)), q["id"][0], f"/data/{pid}/samples/{m4.group(1)}/"))
            m2 = re.fullmatch(r"/voices/(t\d+)", rest)
            if m2:
                st = state(pid); t = next(t for t in st["project"]["tracks"] if t["id"] == m2.group(1))
                vs = resample.voices_for(t)
                for v in vs: v["prompt"] = resample.prompt_for(v["voice"], v["root"], st["culture"])
                return self.send(200, {"voices": vs})
            if rest == "/analysis": return self.send(200, analysis(pid, q))
            if rest == "/export":
                return self.send(200, export_zip(pid), "application/zip")
            return self.send(404, {"error": "not found"})
        except FileNotFoundError: self.send(404, {"error": "No such project"})
        except Exception as e:
            traceback.print_exc(); self.send(500, {"error": str(e)})

    def do_POST(self):
        try:
            u = urllib.parse.urlparse(self.path); p = u.path; q = urllib.parse.parse_qs(u.query)
            if p == "/api/snap":
                try: return self.send(200, snap_photo(self.body(), urllib.parse.unquote(self.headers.get("x-name", ""))))
                except ValueError as e: return self.send(400, {"error": str(e)})
            if not self.local(): return self.deny("This address only takes photos.")
            if p == "/api/show":
                b = self.jbody()
                with SLOCK:
                    sh = show_load()
                    if b.get("reset"): sh = {"photos": [], "current": None, "method": sh.get("method", "wasabi")}
                    if b.get("method") in METHODS: sh["method"] = b["method"]
                    if b.get("input") in ("qr", "upload"): sh["input"] = b["input"]
                    if "current" in b: sh["current"] = b["current"]
                    show_save(sh)
                return self.send(200, show_state())
            if p == "/api/import":
                name = urllib.parse.unquote(self.headers.get("x-filename", "import.mid"))
                one = midifile.read(self.body(), os.path.splitext(name)[0])
                if not one["tracks"]: return self.send(400, {"error": f"{name} has no notes"})
                pid = q.get("into", [None])[0]
                if pid:
                    song = midifile.merge([load(pid, "song.json"), one])
                    for f in ("tempo.json", "import.json"):
                        if os.path.exists(pdir(pid, f)): os.remove(pdir(pid, f))
                else:
                    pid = (re.sub(r"[^a-z0-9]+", "-", re.sub(r"^[0-9a-f]{8}-", "", one["name"].lower())).strip("-")[:24] or "import") + "-" + uuid.uuid4().hex[:4]
                    song = one
                song["tidied"] = False
                save(pid, "song.json", song)
                return self.send(200, {"id": pid, "tracks": len(song["tracks"])})
            mn = re.fullmatch(r"/api/readings/([a-z0-9]+)/name", p)
            if mn:
                name = re.sub(r"\s+", " ", self.jbody().get("name", "")).strip()[:40]
                if not name: return self.send(400, {"error": "Give the photo a name."})
                meta = rload(mn.group(1), "meta.json", {"made": time.time()}); meta["name"] = name; rsave(mn.group(1), "meta.json", meta)
                with LOCKS.setdefault("_readings", threading.Lock()):
                    for pid in projects():          # saved sets keep the photo name they were made with: bring them up to date
                        for bt in batch_list(pid):
                            if bt["rid"] == mn.group(1) and bt["reading"] != name: bt["reading"] = name; save(pid, f"batches/{bt['id']}.json", bt)
                return self.send(200, {"name": name})
            mp = re.fullmatch(r"/api/pending/([a-z0-9]+)/(reply|drop)", p)
            if mp:
                if mp.group(2) == "drop": pend_drop(lambda x: x["id"] == mp.group(1)); return self.send(200, {"ok": True})
                return self.send(200, pend_reply(mp.group(1), self.jbody()))
            if p == "/api/new": b = self.jbody(); return self.send(200, new_from_starter(b.get("starter", ""), bool(b.get("fresh"))))
            m = re.fullmatch(r"/api/p/([a-z0-9-]+)(/.*)", p)
            if not m: return self.send(404, {"error": "not found"})
            pid, rest = m.group(1), m.group(2)
            lock = LOCKS.setdefault(pid, threading.Lock())
            if rest == "/build":
                with lock: return self.send(200, build(pid, self.jbody()))
            m3 = re.fullmatch(r"/adopt/(t\d+)", rest)
            if m3:
                with lock: return self.send(200, adopt(pid, m3.group(1), self.jbody()))
            if rest == "/image":
                ext = (mimetypes.guess_extension(self.headers.get("content-type", "image/jpeg")) or ".jpg").replace(".jpe", ".jpg")
                name = os.path.splitext(urllib.parse.unquote(self.headers.get("x-filename", "photo")))[0][:40]
                rid = new_reading(self.body(), ext, name); pin_reading(pid, rid)
                return self.send(200, {"rid": rid})
            if rest == "/reading":
                pin_reading(pid, self.jbody()["rid"]); return self.send(200, {"ok": True})
            if rest == "/culture":
                b = self.jbody(); rid, _ = reading_of(pid); image_bytes(rid)
                if any(j["kind"] == "culture" and j.get("rid") == rid and j["state"] == "running" for j in jobs_list()):
                    return self.send(400, {"error": "Already reading this photo."})
                return self.send(200, {"job": culture_job(rid, b.get("covers", True))["id"]})
            if rest == "/culture_paste":
                b = self.jbody(); rid, _ = reading_of(pid); covers = rload(rid, "covers_pending.json", {"available": False, "why": "not fetched"})
                res = culture.finish_reading(culture.parse_json(b["text"]), covers); res["source"] = "pasted reply"
                rsave(rid, "culture.json", res); pend_drop(lambda x: x["kind"] == "culture" and x["rid"] == rid); return self.send(200, res)
            if rest == "/culture_edit":
                b = self.jbody(); rid, _ = reading_of(pid); c = rload(rid, "culture.json")
                c["reading"].update(b.get("reading", {}))
                if b.get("regraph"): c["graph"] = culture.graph_artists(c["reading"].get("sound_description", ""))
                rsave(rid, "culture.json", c); return self.send(200, c)
            if rest == "/rules":
                save(pid, "rules.json", {"text": self.jbody().get("text", "")}); return self.send(200, {"ok": True})
            if rest == "/rewrite":
                b = self.jbody(); n = int(b.get("n", 5))
                if n not in rewrite.SLOTS: return self.send(400, {"error": "Make 1, 3 or 5."})
                if any(j["kind"] == "rewrite" and j["pid"] == pid and j["state"] == "running" for j in jobs_list()):
                    return self.send(400, {"error": "This loop is already being rewritten."})
                focus = [str(x)[:200] for x in (b.get("focus") or [])][:6]; method = b.get("method") if b.get("method") in METHODS else "wasabi"
                return self.send(200, {"job": rewrite_job(pid, n, b.get("scale_lock", True), bool(b.get("add")), focus, method)["id"]})
            if rest == "/rewrite_paste":
                b = self.jbody(); st = state(pid); lockv = b.get("scale_lock", True)
                new = rewrite.expand(st["project"], culture.parse_json(b["text"]), lockv, 5)
                rid, _ = reading_of(pid)
                if rid: pin_reading(pid, rid)
                bt = new_batch(pid, rid, reading_info(rid)["name"] if rid else "", "pasted reply"); batch_append(pid, bt["id"], new, replace_deck=not b.get("add"))
                pend_drop(lambda x: x["kind"] == "rewrite" and x.get("pid") == pid and x["rid"] == (rid or "none"))
                return self.send(200, {"made": len(new)})
            if rest == "/version_delete":
                with lock:
                    bt, i = find_version(pid, self.jbody()["key"]); del bt["versions"][i]
                    if bt["versions"]: save(pid, f"batches/{bt['id']}.json", bt)
                    else: os.remove(pdir(pid, f"batches/{bt['id']}.json")); deck_hide(pid, bt["id"])
                return self.send(200, {"ok": True})
            msn = re.fullmatch(r"/sample_name/(t\d+)", rest)
            if msn:
                b = self.jbody(); folder = pdir(pid, "samples", msn.group(1)); name = re.sub(r"\s+", " ", b.get("name", "")).strip()[:60]
                with LOCKS.setdefault(pid + "/" + msn.group(1), threading.Lock()):
                    cands = load(pid, f"samples/{msn.group(1)}/candidates.json", {})
                    for lst in cands.values():
                        for c in lst:
                            if c["id"] == b["id"]:
                                if name: c["name"] = name
                                else: c.pop("name", None)
                    save(pid, f"samples/{msn.group(1)}/candidates.json", cands)
                return self.send(200, {"candidates": cands})
            if rest == "/version_name":
                b = self.jbody(); name = re.sub(r"\s+", " ", b.get("name", "")).strip()[:40]
                if not name: return self.send(400, {"error": "Give it a name."})
                with lock:
                    bt, i = find_version(pid, b["key"]); bt["versions"][i]["name"] = name; save(pid, f"batches/{bt['id']}.json", bt)
                return self.send(200, {"ok": True})
            if rest == "/deck":
                b = self.jbody(); bt = load(pid, f"batches/{b['bid']}.json"); key = skey(pid); switched = False
                if not bt: return self.send(404, {"error": "That batch is gone"})
                if b.get("shown"):
                    if bt["rid"] != key and bt["rid"] != "none" and os.path.isdir(rdir(bt["rid"])): pin_reading(pid, bt["rid"]); key = bt["rid"]; switched = True
                    with lock: hidden = deck_show(pid, key, bt["id"])
                    return self.send(200, {"hidden": hidden, "switched": switched})
                with lock: deck_hide(pid, bt["id"])
                return self.send(200, {"hidden": []})
            if rest == "/batch_delete":
                b = self.jbody()
                with lock:
                    if os.path.exists(pdir(pid, f"batches/{b['bid']}.json")): os.remove(pdir(pid, f"batches/{b['bid']}.json"))
                    deck_hide(pid, b["bid"])
                return self.send(200, {"ok": True})
            m2 = re.fullmatch(r"/resample/(t\d+)", rest)
            if m2:
                b = self.jbody(); tid = m2.group(1); proj = load(pid, "project.json")
                rid, _ = reading_of(pid)
                if rid: pin_reading(pid, rid)
                t = next(t for t in proj["tracks"] if t["id"] == tid)
                jobs = take_jobs(b["voices"], load(pid, f"samples/{tid}/candidates.json", {}), rid)
                return self.send(200, {"job": resample_job(pid, [(tid, jobs)], f"Samples for {t['name']}", rid or "none")["id"]})
            if rest == "/resample_all":
                proj = load(pid, "project.json"); cult = culture_of(pid); plan = []; b = self.jbody(); rid, _ = reading_of(pid)
                focus = [str(x)[:200] for x in (b.get("focus") or [])][:6]
                if cult and focus:           # the chosen direction steers the sound of the samples too
                    cult = json.loads(json.dumps(cult)); rd = cult.setdefault("reading", {})
                    rd["production"] = f"In the style of {'; '.join(focus)}. " + (rd.get("production") or "")
                if not b.get("dry") and cult:
                    sess = sess_load(pid, rid or "none"); sess["focus"] = focus
                    sess["prompts"] = [{"track": t["name"], "voice": v["voice"], "source": resample.source_for(v["voice"], cult),
                                        "prompt": resample.prompt_for(v["voice"], v["root"], cult)} for t in proj["tracks"] for v in resample.voices_for(t)]
                    sess["production"] = cult["reading"].get("production", ""); sess_save(pid, rid or "none", sess)
                for t in proj["tracks"]:      # a sound counts as done once it has a sample made with this photo
                    have = load(pid, f"samples/{t['id']}/candidates.json", {})
                    vs = [{**v, "prompt": resample.prompt_for(v["voice"], v["root"], cult), "takes": 1} for v in resample.voices_for(t)
                          if not any(c.get("rid") == rid for c in have.get(v["voice"], []))]
                    if vs: plan.append((t["id"], take_jobs(vs, have, rid)))
                total = sum(len(j) for _, j in plan)
                if b.get("dry"): return self.send(200, {"takes": total, "credits": 8 * total})
                rid, _ = reading_of(pid)
                if rid: pin_reading(pid, rid)
                return self.send(200, {"job": resample_job(pid, plan, f"Samples for all of {proj['name'][:24]}", rid or "none")["id"]})
            m5 = re.fullmatch(r"/vary/(t\d+)", rest)
            if m5: return self.send(200, {"job": vary_job(pid, m5.group(1), self.jbody())["id"]})
            m6 = re.fullmatch(r"/(sampler|reslice|sampler_delete)/(t\d+)", rest)
            if m6:
                b = self.jbody(); tid = m6.group(2); folder = pdir(pid, "samples", tid)
                with LOCKS.setdefault(pid + "/" + tid, threading.Lock()):
                    if m6.group(1) == "reslice": return self.send(200, {"slices": resample.reslice(folder, b["src"], float(b.get("sensitivity", 50)), bool(b.get("tonal")))})
                    if m6.group(1) == "sampler": c, cands = resample.render_slice(folder, b); return self.send(200, {"candidate": c, "candidates": cands})
                    cands = resample.delete_candidate(folder, b["id"])
                with LOCKS.setdefault(pid + "/picks", threading.Lock()):
                    def scrub(picks):
                        for voice, v in list(picks.get(tid, {}).items()):
                            keep = [x for x in resample.as_list(v) if x != b["id"]]
                            if keep: picks[tid][voice] = keep if len(keep) > 1 else keep[0]
                            else: picks[tid].pop(voice)
                        return picks
                    save(pid, "picks.json", scrub(load(pid, "picks.json", {})))
                    for key in sess_keys(pid):
                        sess = sess_load(pid, key)
                        if "picks" in sess: sess["picks"] = scrub(sess["picks"]); sess_save(pid, key, sess)
                    picks = get_picks(pid, skey(pid))
                return self.send(200, {"candidates": cands, "picks": picks})
            if rest == "/picks":
                rid, _ = reading_of(pid)
                if rid: pin_reading(pid, rid)            # the sounds you choose stay paired with this photo
                key = rid or "none"
                with LOCKS.setdefault(pid + "/picks", threading.Lock()):
                    picks = get_picks(pid, key); b = self.jbody()
                    for tid, voices in b.items():
                        for k, v in voices.items():
                            v = resample.as_list(v)
                            if v: picks.setdefault(tid, {})[k] = v if len(v) > 1 else v[0]
                            else: picks.setdefault(tid, {}).pop(k, None)
                    put_picks(pid, key, picks)
                return self.send(200, picks)
            if rest == "/mix":
                save(pid, "mix.json", self.jbody()); return self.send(200, {"ok": True})
            if rest == "/notes":
                b = self.jbody(); v = 1 if b.get("key") else 0; tid = b["id"]
                notes = rewrite._sanitize([[int(n[0]), float(n[1]), float(n[2]), int(n[3])] for n in b["notes"]], load(pid, "project.json")["beats"])
                with lock:
                    if v == 0:
                        proj = load(pid, "project.json")
                        for t in proj["tracks"]:
                            if t["id"] == tid: t["notes"] = notes
                        save(pid, "project.json", proj)
                    else:
                        bt, i = find_version(pid, b["key"]); vt = bt["versions"][i]["tracks"].setdefault(tid, {"cc": {}})
                        vt["notes"] = notes; vt.pop("kept", None); vt.pop("muted", None); vt["edited"] = True
                        save(pid, f"batches/{bt['id']}.json", bt)
                return self.send(200, {"notes": notes})
            if rest == "/settings":
                b = self.jbody()
                with lock:
                    proj = load(pid, "project.json")
                    if "bpm" in b: proj["bpm"] = round(max(40.0, min(240.0, float(b["bpm"]))), 2)
                    st = proj.setdefault("settings", {})
                    for k in ("swing", "transpose", "volume", "click"):
                        if k in b: st[k] = b[k]
                    save(pid, "project.json", proj)
                return self.send(200, {"bpm": proj["bpm"], "settings": proj["settings"]})
            if rest == "/track":
                b = self.jbody(); proj = load(pid, "project.json")
                for t in proj["tracks"]:
                    if t["id"] == b["id"]:
                        if "role" in b: t["role"] = b["role"]
                        if "name" in b: t["name"] = b["name"]
                save(pid, "project.json", proj); return self.send(200, {"ok": True})
            return self.send(404, {"error": "not found"})
        except FileNotFoundError: self.send(404, {"error": "No such project"})
        except Exception as e:
            traceback.print_exc(); self.send(500, {"error": str(e)})


if __name__ == "__main__":
    demo = os.path.join(HERE, "demo", "state")
    if os.path.isdir(demo) and not os.path.exists(pdir("demo", "project.json")):
        shutil.copytree(demo, pdir("demo"), dirs_exist_ok=True)
    for name, (ok, why) in (("WASABI search", culture.wsim_ready()), ("Cover search", culture.clip_ready())):
        if not ok: print(f"  {name} is off: {why}")
    if os.environ.get("RELAY_URL"): threading.Thread(target=relay_loop, daemon=True).start()
    print(f"The show:    http://localhost:{PORT}/show      phones scan a code that opens {snap_url()}")
    print(f"Imago studio on http://localhost:{PORT}  (Stable Audio key: {'yes' if os.environ.get('STABILITY_API_KEY') else 'no'}, "
          f"Anthropic key: {'yes' if os.environ.get('ANTHROPIC_API_KEY') else 'no, use Copy prompt / Paste reply'})")
    ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()
