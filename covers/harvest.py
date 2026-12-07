#!/usr/bin/env python3
"""
WASABI x album artwork harvester.

Joins the QMUL WASABI artist-similarity layer to cover art, so every image
sits next to an artist vector, a tag prompt and a set of graph neighbours.

  slice   pick a genre slice of WASABI artists (default: electronic) that have MusicBrainz ids
  fetch   artist MBID -> MusicBrainz release groups -> Cover Art Archive front covers
  embed   CLIP-embed every downloaded cover               (needs: pip install open_clip_torch torch pillow)
  fit     ridge map from CLIP image space into the 128-d WASABI artist space  (needs: pandas pyarrow)
  query   any image -> nearest WASABI artists + their tag prompts

Inputs (clone these first):
  https://github.com/gfazekas-decpbh/WasabiDataset   (similarity/artist-tag-prompts/*.jsonld.gz)
  https://github.com/gfazekas-decpbh/wsim-tools      (artist_embeddings_v0.3.parquet)

Etiquette: MusicBrainz asks for max 1 request/second and a real User-Agent. Set --contact.
Cover images are other people's artwork: keep them as an analysis set, do not redistribute or project them.
"""
import argparse, csv, gzip, json, os, re, sys, time, urllib.error, urllib.request

ELECTRONIC = r"""electronic|electronica|electronic music|techno|house|house music|deep house|tech house|
acid house|electro house|progressive house|idm|ambient|dark ambient|drum and bass|drum n bass|jungle|
trance|trance music|psytrance|vocal trance|dubstep|downtempo|trip hop|trip-hop|breakbeat|breaks|big beat|
electro|glitch|uk garage|2-step|grime|ebm|synthpop|synthwave|minimal|minimal techno|dub techno|hardcore techno|
gabber|rave|chillout|chillwave|future garage|footwork|bass music|leftfield|krautrock|kosmische|new beat|
detroit techno|microhouse|electroacoustic|industrial|illbient|vaporwave|hyperpop|edm"""
ELECTRONIC = {t.strip() for t in ELECTRONIC.replace("\n", "").split("|")}

MB = "https://musicbrainz.org/ws/2"
CAA = "https://coverartarchive.org"


def load_prompts(path):
    g = json.load(gzip.open(path))["@graph"]
    return [a for a in g if "tagPrompt" in a]


def cmd_slice(a):
    vocab = ELECTRONIC if not a.tags else {t.strip().lower() for t in a.tags.split(",")}
    rows = []
    for art in load_prompts(a.prompts):
        if not art.get("mbid"):
            continue
        genre_tags = [t["tag"].lower() for t in art.get("promptTerm", [])
                      if t.get("facetName") == "genre" and t.get("rank", 99) <= a.top]
        hits = [t for t in genre_tags if t in vocab]
        if hits:
            rows.append({"wasabi_id": art["id"].split(":")[-1], "name": art["name"], "mbid": art["mbid"],
                         "matched": "|".join(hits), "tag_prompt": art["tagPrompt"]})
    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    with open(a.out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader(); w.writerows(rows)
    print(f"{len(rows)} artists -> {a.out}")


class Throttle:
    def __init__(self, gap): self.gap, self.t = gap, 0.0
    def wait(self):
        d = self.gap - (time.time() - self.t)
        if d > 0: time.sleep(d)
        self.t = time.time()


def http(url, ua, tries=4):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": ua, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404: return None
            if e.code in (429, 503): time.sleep(2 ** (i + 1)); continue
            raise
        except (urllib.error.URLError, TimeoutError):
            time.sleep(2 ** (i + 1))
    return None


def cmd_fetch(a):
    ua = f"wasabi-covers/0.1 ( {a.contact} )"
    img_dir = os.path.join(a.out, "covers"); os.makedirs(img_dir, exist_ok=True)
    man_path = os.path.join(a.out, "manifest.csv")
    fields = ["wasabi_id", "name", "artist_mbid", "rg_mbid", "title", "year", "type", "file", "tag_prompt"]
    done_artists = set()
    if os.path.exists(man_path):
        done_artists = {r["wasabi_id"] for r in csv.DictReader(open(man_path, encoding="utf-8", newline=""))}
    done_path = os.path.join(a.out, "artists_done.txt")
    if os.path.exists(done_path):
        done_artists |= set(open(done_path, encoding="utf-8").read().split())
    artists = [r for r in csv.DictReader(open(a.slice, encoding="utf-8", newline="")) if r["wasabi_id"] not in done_artists]
    if a.limit: artists = artists[:a.limit]
    mb, caa = Throttle(1.1), Throttle(a.caa_gap)
    new = not os.path.exists(man_path)
    with open(man_path, "a", newline="", encoding="utf-8") as mf, open(done_path, "a", encoding="utf-8") as df:
        w = csv.DictWriter(mf, fieldnames=fields)
        if new: w.writeheader()
        for n, art in enumerate(artists, 1):
            mb.wait()
            raw = http(f"{MB}/release-group?artist={art['mbid']}&type={a.types}&limit=100&fmt=json", ua)
            rgs = json.loads(raw).get("release-groups", []) if raw else []
            # studio releases only (no compilations/live/remix), oldest first
            rgs = [g for g in rgs if not g.get("secondary-types")]
            rgs.sort(key=lambda g: g.get("first-release-date") or "9999")
            got = 0
            for g in rgs:
                if got >= a.per_artist: break
                caa.wait()
                img = http(f"{CAA}/release-group/{g['id']}/front-{a.size}", ua)
                if not img or len(img) < 2000: continue
                fn = f"{g['id']}.jpg"
                open(os.path.join(img_dir, fn), "wb").write(img)
                w.writerow({"wasabi_id": art["wasabi_id"], "name": art["name"], "artist_mbid": art["mbid"],
                            "rg_mbid": g["id"], "title": g.get("title", ""),
                            "year": (g.get("first-release-date") or "")[:4],
                            "type": g.get("primary-type", ""), "file": fn, "tag_prompt": art["tag_prompt"]})
                got += 1
            mf.flush(); df.write(art["wasabi_id"] + "\n"); df.flush()
            print(f"[{n}/{len(artists)}] {art['name']}: {got} covers", flush=True)


def cmd_embed(a):
    import numpy as np, torch, open_clip
    from PIL import Image
    model, _, pre = open_clip.create_model_and_transforms(a.model, pretrained=a.pretrained)
    model.eval()
    rows = list(csv.DictReader(open(os.path.join(a.data, "manifest.csv"), encoding="utf-8", newline="")))
    out = []
    with torch.no_grad():
        for i in range(0, len(rows), 32):
            ims = [pre(Image.open(os.path.join(a.data, "covers", r["file"])).convert("RGB")) for r in rows[i:i + 32]]
            v = model.encode_image(torch.stack(ims)); v = v / v.norm(dim=-1, keepdim=True)
            out.append(v.cpu().numpy()); print(i + len(ims), "/", len(rows), flush=True)
    np.save(os.path.join(a.data, "clip.npy"), np.concatenate(out))


def fit_ridge(X, Y, lam):
    import numpy as np
    return np.linalg.solve(X.T @ X + lam * np.eye(X.shape[1]), X.T @ Y)


def cmd_fit(a):
    import numpy as np, pandas as pd
    rows = list(csv.DictReader(open(os.path.join(a.data, "manifest.csv"), encoding="utf-8", newline="")))
    X = np.load(os.path.join(a.data, "clip.npy"))
    E = pd.read_parquet(a.embeddings)
    vec = {u.rsplit("/", 1)[-1]: v for u, v in zip(E.artist, E.vector)}
    keep = [i for i, r in enumerate(rows) if r["wasabi_id"] in vec]
    X = X[keep]; Y = np.stack([vec[rows[i]["wasabi_id"]] for i in keep])
    # hold out whole artists, not covers, so the score is honest
    ids = sorted({rows[i]["wasabi_id"] for i in keep}); test = set(ids[::10])
    te = np.array([rows[i]["wasabi_id"] in test for i in keep])
    W = fit_ridge(X[~te], Y[~te], a.lam)
    P = X[te] @ W; P /= np.linalg.norm(P, axis=1, keepdims=True)
    base = Y[~te].mean(0); base /= np.linalg.norm(base)
    print(f"held-out cosine to true artist vector: {np.mean(np.sum(P * Y[te], 1)):.3f} "
          f"(slice-mean baseline {np.mean(Y[te] @ base):.3f}) on {te.sum()} covers / {len(test)} artists")
    np.save(os.path.join(a.data, "image2artist.npy"), fit_ridge(X, Y, a.lam))


def cmd_query(a):
    import numpy as np, pandas as pd, torch, open_clip
    from PIL import Image
    model, _, pre = open_clip.create_model_and_transforms(a.model, pretrained=a.pretrained); model.eval()
    with torch.no_grad():
        v = model.encode_image(pre(Image.open(a.image).convert("RGB"))[None]); v = (v / v.norm()).numpy()[0]
    z = v @ np.load(os.path.join(a.data, "image2artist.npy")); z /= np.linalg.norm(z)
    E = pd.read_parquet(a.embeddings); Z = np.stack(E.vector)
    if a.slice:
        ok = E.artist.str.rsplit("/", n=1).str[-1].isin({r["wasabi_id"] for r in csv.DictReader(open(a.slice, encoding="utf-8", newline=""))})
        E, Z = E[ok.values].reset_index(drop=True), Z[ok.values]
    prompts = {r["wasabi_id"]: r["tag_prompt"] for r in csv.DictReader(open(os.path.join(a.data, "manifest.csv"), encoding="utf-8", newline=""))}
    for i in np.argsort(-(Z @ z))[:a.k]:
        wid = E.artist[i].rsplit("/", 1)[-1]
        print(f"{Z[i] @ z:.3f}  {E.name[i]}  |  {prompts.get(wid, '')}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="cmd", required=True)
    x = s.add_parser("slice"); x.set_defaults(f=cmd_slice)
    x.add_argument("--prompts", required=True, help="artist_tag_prompts_v0.3.2.jsonld.gz")
    x.add_argument("--tags", help="comma-separated genre tags; default is the built-in electronic vocabulary")
    x.add_argument("--top", type=int, default=3, help="tag must be within the artist's top-N prompt terms")
    x.add_argument("--out", default="data/slice.csv")
    x = s.add_parser("fetch"); x.set_defaults(f=cmd_fetch)
    x.add_argument("--slice", default="data/slice.csv"); x.add_argument("--out", default="data")
    x.add_argument("--contact", required=True, help="your email or URL, sent in the User-Agent")
    x.add_argument("--per-artist", type=int, default=4); x.add_argument("--types", default="album|ep")
    x.add_argument("--size", default="500", choices=["250", "500", "1200"])
    x.add_argument("--caa-gap", type=float, default=0.3); x.add_argument("--limit", type=int, default=0)
    for name, fn in (("embed", cmd_embed), ("fit", cmd_fit), ("query", cmd_query)):
        x = s.add_parser(name); x.set_defaults(f=fn); x.add_argument("--data", default="data")
        x.add_argument("--model", default="ViT-B-32"); x.add_argument("--pretrained", default="laion2b_s34b_b79k")
        if name != "embed": x.add_argument("--embeddings", required=True, help="wsim-tools/artist_embeddings_v0.3.parquet")
        if name == "fit": x.add_argument("--lam", type=float, default=1.0)
        if name == "query":
            x.add_argument("image"); x.add_argument("-k", type=int, default=8)
            x.add_argument("--slice", help="restrict neighbours to this slice.csv")
    a = p.parse_args(); a.f(a)
