"""
Culture reading: what music an image points to, and where that claim comes from.

Three sources, shown side by side so you can see (and switch off) each one:
  covers   CLIP-embed the photo, find the most similar album covers in the WASABI-linked cover index -> their artists
           (learned from real covers: the only route where the image-to-music link comes from data)
  model    a vision LLM looks at the photo, with the cover neighbours as evidence, and writes the reading
  graph    the model's one-line sound description run through wsim-tools text-to-artist, restricted to electronic
           artists -> real WASABI artists and their tag prompts (grounds the words in the dataset)
"""
import base64, csv, hashlib, json, mimetypes, os, re, threading
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
COVERS = os.environ.get("IMAGO_COVERS", os.path.join(HERE, "covers"))
_WS = [os.environ.get("WSIM_TOOLS", ""), os.path.join(HERE, "wsim-tools"), os.path.join(HERE, "..", "wsim-tools"),
       os.path.join(os.path.expanduser("~"), "dl", "wsim-tools"), "/home/claude/dl/wsim-tools"]
WSIM = next((p for p in _WS if p and os.path.exists(os.path.join(p, "wsim_text.py"))), os.path.join(HERE, "wsim-tools"))
_lock = threading.Lock()
_clip = _index = _wsim = _prompts = None


def _have(*mods):
    import importlib.util
    missing = [m for m in mods if importlib.util.find_spec(m) is None]
    return (not missing, "" if not missing else "missing Python package: " + ", ".join(missing) + " (run setup again with the culture extras)")


def wsim_ready():
    if not os.path.exists(os.path.join(WSIM, "wsim_text.py")):
        return False, "wsim-tools not found. Clone https://github.com/gfazekas-decpbh/wsim-tools into this folder."
    return _have("torch", "sentence_transformers", "pandas", "pyarrow", "scipy")


def clip_ready():
    if not os.path.exists(os.path.join(COVERS, "clip.npy")): return False, "no cover index yet (covers/clip.npy)"
    return _have("torch", "open_clip", "PIL")


def image_hash(data):
    return hashlib.sha1(data).hexdigest()[:12]


# ------------------------------------------------------------------ covers
def _load_clip():
    global _clip
    if _clip is None:
        import torch, open_clip
        m, _, pre = open_clip.create_model_and_transforms("ViT-B-32", pretrained="laion2b_s34b_b79k"); m.eval()
        _clip = (m, pre, torch)
    return _clip


def embed_image(path_or_bytes):
    import io
    from PIL import Image
    m, pre, torch = _load_clip()
    im = Image.open(io.BytesIO(path_or_bytes) if isinstance(path_or_bytes, (bytes, bytearray)) else path_or_bytes).convert("RGB")
    with torch.no_grad():
        v = m.encode_image(pre(im)[None]); v = v / v.norm(dim=-1, keepdim=True)
    return v.numpy()[0]


def build_cover_index():
    """Embed every harvested cover. Run once after harvest.py fetch: python culture.py index"""
    rows = list(csv.DictReader(open(os.path.join(COVERS, "manifest.csv"), encoding="utf-8", newline="")))
    vecs, keep = [], []
    for i, r in enumerate(rows):
        p = os.path.join(COVERS, "covers", r["file"])
        try:
            vecs.append(embed_image(p)); keep.append(r)
        except Exception as e:
            print("skip", r["file"], e)
        if i % 100 == 0: print(i, "/", len(rows), flush=True)
    np.save(os.path.join(COVERS, "clip.npy"), np.stack(vecs).astype(np.float32))
    with open(os.path.join(COVERS, "index.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(keep[0])); w.writeheader(); w.writerows(keep)
    print("indexed", len(keep), "covers")


def _load_index():
    global _index
    if _index is None:
        p = os.path.join(COVERS, "clip.npy")
        if not os.path.exists(p): return None
        _index = (np.load(p), list(csv.DictReader(open(os.path.join(COVERS, "index.csv"), encoding="utf-8", newline=""))))
    return _index


def cover_neighbours(img_bytes, k=12, per_artist=1):
    ok, why = clip_ready()
    if not ok: return {"available": False, "why": why}
    try:
        Z, rows = _load_index()
        v = embed_image(img_bytes); sims = Z @ v
    except Exception as e:
        return {"available": False, "why": f"cover search failed: {type(e).__name__}: {e}"}
    out, seen = [], {}
    for i in np.argsort(-sims):
        r = rows[i]
        if seen.get(r["wasabi_id"], 0) >= per_artist: continue
        seen[r["wasabi_id"]] = seen.get(r["wasabi_id"], 0) + 1
        out.append({"artist": r["name"], "album": r["title"], "year": r["year"], "sim": round(float(sims[i]), 3),
                    "cover": f"https://coverartarchive.org/release-group/{r['rg_mbid']}/front-250", "tags": ", ".join(r["tag_prompt"].split(", ")[:8])})
        if len(out) >= k: break
    # how unusual is the top match? compare with the spread of all similarities
    return {"available": True, "covers_indexed": len(rows), "baseline_sim": round(float(np.median(sims)), 3), "neighbours": out}


# ------------------------------------------------------------------ WASABI graph via wsim-tools
def _load_wsim():
    global _wsim, _prompts
    if _wsim is None:
        import sys
        if WSIM not in sys.path: sys.path.insert(0, WSIM)
        from wsim_text import TextToArtist
        _wsim = TextToArtist()
        import pandas as pd
        P = pd.read_parquet(os.path.join(WSIM, "artist_tag_prompts_v0.3.2.parquet"))
        key = "artist" if "artist" in P.columns else P.columns[0]
        _prompts = {str(a).rsplit("/", 1)[-1]: str(p) for a, p in zip(P[key], P["prompt"])}
    return _wsim


def _electronic_ids():
    ids = set()
    for f in (os.path.join(HERE, "wasabi", "electronic_artists.csv"), os.path.join(COVERS, "slice.csv")):
        if os.path.exists(f): ids |= {r["wasabi_id"] for r in csv.DictReader(open(f, encoding="utf-8", newline=""))}
    return ids


def graph_artists(text, k=8, electronic_only=True):
    ok, why = wsim_ready()
    if not ok: return {"available": False, "why": why}
    try:
        with _lock:
            t = _load_wsim()
            r = t.query(text, k=600 if electronic_only else k)
    except Exception as e:
        return {"available": False, "why": f"WASABI search failed: {type(e).__name__}: {e}"}
    if electronic_only:
        ids = _electronic_ids()
        if ids: r = r[r.artist.str.rsplit("/", n=1).str[-1].isin(ids)]
    out = []
    for a, name, score in zip(r.artist[:k], r.name[:k], r.score[:k]):
        out.append({"artist": name, "score": round(float(score), 3), "tags": ", ".join(_prompts.get(str(a).rsplit("/", 1)[-1], "").split(", ")[:8])})
    return {"available": True, "query": text, "electronic_only": electronic_only, "artists": out}


# ------------------------------------------------------------------ the model
def llm(system, content, max_tokens=8000):
    """Anthropic Messages API. Returns the parsed JSON object from the reply."""
    import requests
    key = os.environ.get("ANTHROPIC_API_KEY", "")
    if not key: raise RuntimeError("No ANTHROPIC_API_KEY. Add it to .env, or use Copy prompt / Paste reply.")
    r = requests.post("https://api.anthropic.com/v1/messages", timeout=300,
                      headers={"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                      json={"model": os.environ.get("IMAGO_MODEL", "claude-sonnet-5-5"), "max_tokens": max_tokens,
                            "system": system, "messages": [{"role": "user", "content": content}]})
    if r.status_code != 200: raise RuntimeError(f"Anthropic API {r.status_code}: {r.text[:300]}")
    text = "".join(b.get("text", "") for b in r.json()["content"])
    return parse_json(text)


def parse_json(text):
    m = re.search(r"\{.*\}", text, re.S)
    if not m: raise ValueError("No JSON object in the reply")
    return json.loads(m.group(0))


def culture_prompt(covers, roles):
    system = open(os.path.join(HERE, "prompts", "culture.txt"), encoding="utf-8").read()
    ev = "No cover evidence." if not covers.get("available") else "COVER EVIDENCE (album covers that CLIP finds most similar to this photo, with each artist's WASABI listener tags):\n" + \
        "\n".join(f"- {n['artist']}, '{n['album']}' ({n['year']}), similarity {n['sim']} (median {covers['baseline_sim']}): {n['tags']}" for n in covers["neighbours"])
    user = f"{ev}\n\nTHE ROLES (write one sound source for each): {', '.join(roles)}\n\nRead the photo."
    return system, user


def read_culture(img_bytes, mime, roles, use_covers=True):
    covers = cover_neighbours(img_bytes) if use_covers else {"available": False, "why": "switched off"}
    system, user = culture_prompt(covers, roles)
    content = [{"type": "image", "source": {"type": "base64", "media_type": mime, "data": base64.b64encode(img_bytes).decode()}},
               {"type": "text", "text": user}]
    reading = llm(system, content, 4000)
    return finish_reading(reading, covers)


def finish_reading(reading, covers, graph=True):
    if not graph: return {"reading": reading, "covers": covers, "graph": {"available": False, "why": "switched off for this method"}}
    graph = graph_artists(reading.get("sound_description", "")) if reading.get("sound_description") else {"available": False, "why": "no description"}
    return {"reading": reading, "covers": covers, "graph": graph}


if __name__ == "__main__":
    import sys
    if sys.argv[1:] == ["index"]: build_cover_index()
    elif sys.argv[1] == "covers": print(json.dumps(cover_neighbours(open(sys.argv[2], "rb").read()), indent=1))
    elif sys.argv[1] == "graph": print(json.dumps(graph_artists(" ".join(sys.argv[2:])), indent=1))
