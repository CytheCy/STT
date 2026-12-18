#!/bin/bash
# Use a clean, local upstream checkout. No downloads or privileged install.
set -eu
src=${1:?Supply whisper.cpp v1.9.6 source directory}
dest=${XDG_DATA_HOME:-$HOME/.local/share}/STT/runtime
test "$(git -C "$src" rev-parse HEAD)" = 96ec4d9823e9d0211944172da35f9f29134af990
build="$src/build"
cmake -S "$src" -B "$build" -DCMAKE_BUILD_TYPE=Release -DGGML_NATIVE=OFF -DGGML_LLAMAFILE=ON \
    -DGGML_AVX=ON -DGGML_AVX2=ON -DGGML_FMA=ON -DGGML_F16C=ON \
    -DBUILD_SHARED_LIBS=OFF -DCMAKE_POSITION_INDEPENDENT_CODE=ON \
    -DWHISPER_BUILD_TESTS=OFF -DWHISPER_BUILD_SERVER=OFF
cmake --build "$build" -j "${JOBS:-4}" --target whisper whisper-quantize
mkdir -p "$dest"
out=$(mktemp "$dest/bridge.XXXXXXXX")
trap 'rm -f "$out"' EXIT
c++ -std=c++17 -fPIC -shared -Wl,-z,defs -O2 -fopenmp -I"$src/include" -I"$src/ggml/include" \
    "$(dirname "$0")/whisper_bridge.cpp" "$build/src/libwhisper.a" \
    "$build/ggml/src/"libggml{,-cpu,-base}.a -ldl -pthread -o "$out"
mv "$out" "$dest/whisper-1.9.6.so"
