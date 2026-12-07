#!/bin/sh
cd "$(dirname "$0")"
if command -v py >/dev/null 2>&1; then exec py -3 -X utf8 server.py; fi
for c in python3 python; do p=$(command -v $c 2>/dev/null) || continue; case "$p" in *WindowsApps*) continue;; esac; exec "$p" -X utf8 server.py; done
echo "Python not found."
