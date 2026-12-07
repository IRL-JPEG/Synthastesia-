#!/bin/sh
# macOS, Linux, and Git Bash on Windows. (Windows Explorer: double-click setup.bat instead.)
cd "$(dirname "$0")"
PY=""
if command -v py >/dev/null 2>&1; then PY="py -3"                      # Windows launcher: never the Store stub
else
  for c in python3 python; do
    p=$(command -v $c 2>/dev/null) || continue
    case "$p" in *WindowsApps*) continue;; esac                          # skip the Microsoft Store shortcut
    "$p" -c "import sys" >/dev/null 2>&1 && { PY="$p"; break; }
  done
fi
[ -n "$PY" ] || { echo "Python not found. Install it from python.org, then run this again."; exit 1; }
echo "Using: $PY"; $PY -c "import sys; print('Python', sys.version.split()[0])"
$PY -m pip install --prefer-binary -r requirements.txt || exit 1
printf "Also install the cover search and WASABI artist search? About 2 GB. [y/N] "; read x
if [ "$x" = "y" ] || [ "$x" = "Y" ]; then
  $PY -m pip install --prefer-binary -r requirements-culture.txt || exit 1
  [ -f wsim-tools/wsim_text.py ] || git clone https://github.com/gfazekas-decpbh/wsim-tools
fi
$PY setup_keys.py
echo "Done. Start with:  $PY server.py   then open http://localhost:5180"
