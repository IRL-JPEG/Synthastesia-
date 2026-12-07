#!/usr/bin/env python3
"""Ask for the API keys and write .env as plain UTF-8 (shell redirection on Windows can write UTF-16 or keep quotes)."""
import os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
path = os.path.join(HERE, ".env")
sys.path.insert(0, HERE)
try:
    from server import read_env      # same tolerant reader the server uses
    old = read_env(path)
except Exception:
    old = {}

def ask(name, what, required):
    cur = old.get(name, "")
    hint = f" [Enter keeps {cur[:6]}...{cur[-4:]}]" if cur else (" (optional, Enter to skip)" if not required else "")
    val = input(f"{what}{hint}: ").strip().strip('"').strip("'")
    return val or cur

keys = {"STABILITY_API_KEY": ask("STABILITY_API_KEY", "Stable Audio key (sk-...)", True),
        "ANTHROPIC_API_KEY": ask("ANTHROPIC_API_KEY", "Claude API key (sk-ant-...) for Read culture and Rewrite", False)}
for k, v in old.items():
    keys.setdefault(k, v)
with open(path, "w", encoding="utf-8", newline="\n") as f:
    for k, v in keys.items():
        if v: f.write(f"{k}={v}\n")
print("Saved .env with:", ", ".join(k for k, v in keys.items() if v) or "no keys")
