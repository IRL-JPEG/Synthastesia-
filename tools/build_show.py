#!/usr/bin/env python3
"""Builds public/show.html from tools/show_template.html, copying the sound engine out of the studio page so both play identically.
Run after changing either:  python tools/build_show.py"""
import os, re
HERE = os.path.dirname(os.path.abspath(__file__)); PUB = os.path.join(HERE, "..", "public")
src = open(os.path.join(PUB, "index.html"), encoding="utf-8").read().split("\n")
NAMES = ["audio", "applyVolume", "getBuf", "bus", "cut", "automate", "ccAt", "hz", "env", "nz", "tn", "drumSynth", "synth",
         "KIT_VOICE", "DEFAULT_INST", "RELEASE", "READY", "baseOptions", "defaultBase", "baseUrls", "load", "preloadBases", "playBase",
         "RR", "pickFor", "VOICE_OF", "sampleNote", "tagCands", "asList", "hasPicks", "swingOff", "GM", "KITV", "KITVL", "effective", "drumOptions"]


def grab(name):
    pat = re.compile(rf"^(async function {name}\(|function {name}\(|const {name}=)")
    for i, line in enumerate(src):
        if pat.match(line):
            out, depth = [], 0
            for l in src[i:]:
                out.append(l)
                depth += sum(l.count(c) for c in "{([") - sum(l.count(c) for c in "})]")
                if depth <= 0: break
            return "\n".join(out)
    raise SystemExit(f"engine function not found in index.html: {name}")


engine = "\n".join(grab(n) for n in NAMES)
tpl = open(os.path.join(HERE, "show_template.html"), encoding="utf-8").read()
assert "/*ENGINE*/" in tpl
with open(os.path.join(PUB, "show.html"), "w", encoding="utf-8") as f: f.write(tpl.replace("/*ENGINE*/", engine))
import shutil
shutil.copy(os.path.join(PUB, "snap.html"), os.path.join(HERE, "..", "relay", "snap.html"))      # the relay serves the same phone page
print("built public/show.html:", len(engine), "chars of engine,", len(NAMES), "pieces")
