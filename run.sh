#!/bin/sh
set -eu
root=$(dirname "$(realpath "$0")")
python="$root/.venv/bin/python"
if [ ! -x "$python" ] || ! "$python" -I -c 'from importlib.util import find_spec; assert all(find_spec(m) for m in ("stt","PySide6.QtMultimedia","soxr","numpy"))' 2>/dev/null; then
    echo "STT setup required. From $root run python3 -m venv .venv && .venv/bin/python -m pip install -e '.[test]'" >&2
    exit 1
fi
exec "$python" -I -m stt "$@"
