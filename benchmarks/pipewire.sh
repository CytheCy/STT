#!/bin/bash
set -eu
cd "$(dirname "$(realpath "$0")")/.."
unset PIPEWIRE_REMOTE
models=${XDG_DATA_HOME:-$HOME/.local/share}/STT/models/current
d=$(mktemp -d)
export XDG_RUNTIME_DIR="$d" XDG_CACHE_HOME="$d" XDG_STATE_HOME="$d" XDG_CONFIG_HOME="$d" XDG_DATA_HOME="$d" PULSE_SERVER="unix:$d/pulse/native" PIPEWIRE_RUNTIME_DIR="$d" QT_QPA_PLATFORM=offscreen
pids=''
trap 'kill $pids || :; wait; rm -rf "$d"' EXIT
pipewire >"$d/pipe" 2>&1 & pids="$!"
sleep .25
wireplumber -p policy >"$d/wp" 2>&1 & pids="$! $pids"
pipewire-pulse >"$d/pulse-log" 2>&1 & pids="$! $pids"
sleep .4
pactl load-module module-null-sink sink_name=synth
test_module=$(pactl load-module module-remap-source master=synth.monitor source_name=testinput)
pactl load-module module-null-sink sink_name=virtualout
sleep .4
pactl list short sources
pactl list short sinks
STT_PRIVATE_AUDIO="$test_module" .venv/bin/python -u benchmarks/loopback.py
if [ "$#" -gt 0 ]; then
    mkdir -p "$d/STT/models"
    ln -s "$models" "$d/STT/models/current"
    STT_PRIVATE_AUDIO=yes .venv/bin/python -u benchmarks/dictate.py "$1"
fi
