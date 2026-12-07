#!/usr/bin/env python3
"""Stable Audio 3 text-to-audio client. Every call is saved to a library folder, Loopsmith-style:
library/<id>/output.wav + meta.json (prompt, settings, seconds taken, credits). Key from STABILITY_API_KEY or .env."""
import json, os, re, time
import requests

API = "https://api.stability.ai/v2beta/audio"
HERE = os.path.dirname(os.path.abspath(__file__))


def key():
    k = os.environ.get("STABILITY_API_KEY", "")
    for env in (os.path.join(HERE, ".env"), os.path.join(HERE, "..", ".env"), os.path.join(HERE, "..", "..", ".env")):
        if not k and os.path.exists(env):
            m = re.search(r"STABILITY_API_KEY\s*=\s*(\S+)", open(env, encoding="utf-8", errors="ignore").read()); k = m.group(1) if m else ""
    if not k: raise SystemExit("Set STABILITY_API_KEY or put it in a .env file next to this script.")
    return k


def balance():
    return requests.get("https://api.stability.ai/v1/user/balance", headers={"Authorization": f"Bearer {key()}"}, timeout=30).json().get("credits")


def generate(prompt, duration, library, name, seed=0, cfg_scale=7.0, steps=8, extra_meta=None):
    """Returns the path of the saved wav, or None on failure (failures are not charged)."""
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    folder = os.path.join(library, slug)
    out = os.path.join(folder, "output.wav")
    if os.path.exists(out): return out                       # never pay twice for the same named call
    os.makedirs(folder, exist_ok=True)
    head = {"authorization": f"Bearer {key()}", "accept": "audio/*"}
    fields = {"prompt": prompt, "duration": str(int(duration)), "seed": str(seed), "steps": str(steps),
              "cfg_scale": str(cfg_scale), "output_format": "wav", "model": "stable-audio-3"}
    meta = {"name": name, "endpoint": "stable-audio/text-to-audio", **fields, **(extra_meta or {})}
    t0 = time.time()
    try:                                                     # no blind retry: a submit that times out may still have run and been charged
        r = requests.post(f"{API}/stable-audio/text-to-audio", headers=head, files={k: (None, v) for k, v in fields.items()}, timeout=150)
    except requests.RequestException as e:
        meta["error"] = f"submit {type(e).__name__}"; json.dump(meta, open(os.path.join(folder, "meta.json"), "w", encoding="utf-8"), indent=1); return None
    if r.status_code != 202:
        meta["error"] = f"{r.status_code} {r.text[:300]}"; json.dump(meta, open(os.path.join(folder, "meta.json"), "w", encoding="utf-8"), indent=1); return None
    jid = r.json()["id"]
    for _ in range(90):
        try:
            g = requests.get(f"{API}/results/{jid}", headers=head, timeout=30)
        except requests.RequestException:
            time.sleep(2); continue
        if g.status_code == 200:
            open(out, "wb").write(g.content)
            meta.update(seconds=round(time.time() - t0, 1), credits=8, job=jid)
            json.dump(meta, open(os.path.join(folder, "meta.json"), "w", encoding="utf-8"), indent=1); return out
        if g.status_code != 202:
            meta["error"] = f"{g.status_code} {g.text[:300]}"; json.dump(meta, open(os.path.join(folder, "meta.json"), "w", encoding="utf-8"), indent=1); return None
        time.sleep(1.5)
    meta["error"] = "timed out"; json.dump(meta, open(os.path.join(folder, "meta.json"), "w", encoding="utf-8"), indent=1); return None


def vary(src_wav, prompt, strength, library, name, seed=0, cfg_scale=5.0, steps=8, duration=6, extra_meta=None):
    """Audio-to-audio: a new clip shaped like src_wav (6 s or longer). Returns the saved wav path or (None, error)."""
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    folder = os.path.join(library, slug); out = os.path.join(folder, "output.wav")
    os.makedirs(folder, exist_ok=True)
    head = {"authorization": f"Bearer {key()}", "accept": "audio/*"}
    # duration matters: without it the API returns about three minutes whatever the input length
    fields = {"prompt": prompt, "strength": str(strength), "duration": str(int(duration)), "seed": str(seed), "steps": str(steps),
              "cfg_scale": str(cfg_scale), "output_format": "wav", "model": "stable-audio-3"}
    meta = {"name": name, "endpoint": "stable-audio/audio-to-audio", **fields, **(extra_meta or {})}
    def fail(msg):
        meta["error"] = msg
        with open(os.path.join(folder, "meta.json"), "w", encoding="utf-8") as f: json.dump(meta, f, indent=1)
        return None, msg
    t0 = time.time()
    try:        # text fields first, then the file: the API ignores fields that come after it
        with open(src_wav, "rb") as f:
            files = [(k, (None, v)) for k, v in fields.items()] + [("audio", ("input.wav", f, "audio/wav"))]
            r = requests.post(f"{API}/stable-audio/audio-to-audio", headers=head, files=files, timeout=150)
    except requests.RequestException as e:
        return fail(f"submit {type(e).__name__}")
    if r.status_code != 202: return fail(f"{r.status_code} {r.text[:300]}")
    jid = r.json()["id"]
    for _ in range(90):
        try: g = requests.get(f"{API}/results/{jid}", headers=head, timeout=30)
        except requests.RequestException:
            time.sleep(2); continue
        if g.status_code == 200:
            with open(out, "wb") as f: f.write(g.content)
            meta.update(seconds=round(time.time() - t0, 1), credits=8, job=jid)
            with open(os.path.join(folder, "meta.json"), "w", encoding="utf-8") as f: json.dump(meta, f, indent=1)
            return out, None
        if g.status_code != 202: return fail(f"{g.status_code} {g.text[:300]}")
        time.sleep(1.5)
    return fail("timed out")
