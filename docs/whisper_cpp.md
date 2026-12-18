# whisper.cpp on Linux CPU

Use the [official MIT release v1.9.6](https://github.com/ggml-org/whisper.cpp/releases/tag/v1.9.6), commit 96ec4d9823e9d0211944172da35f9f29134af990. The checked-out release reports 1.9.6-dev. STT compiles a small [C ABI bridge](../native/whisper_bridge.cpp) against that exact header, statically linking whisper and GGML into one local shared object. Python uses standard-library ctypes in the recognition subprocess. No service, port or Python binding is required.

## Build

Use a fresh checkout outside STT. Prerequisites include Git, CMake, a C++17 compiler, OpenMP and standard Linux development tools. Only the clone needs network access. Copy the checkout including Git metadata to build offline. Run from the STT checkout.

```sh
src="${XDG_CACHE_HOME:-$HOME/.cache}/STT/whisper.cpp-1.9.6"
git clone --branch v1.9.6 --depth 1 https://github.com/ggml-org/whisper.cpp.git "$src"
./native/build.sh "$src"
```

[Build flags](../native/build.sh) use Release, position-independent static libraries, CPU LLAMAFILE kernels, GGML_NATIVE=OFF and an explicit x86-64 instruction target. The adapter checks Linux CPU flags for AVX2, F16C, FMA, BMI2 and SSE4.2. Systems without them should use a supported Sherpa wheel. No GPU backend is required or selected. Rebuild on a compatible machine for the target OS and C++ runtime. A downloaded model never installs executable code. The library is stored in `$XDG_DATA_HOME/STT/runtime/whisper-1.9.6.so`. Rebuild after bridge changes and restart any loaded worker.

## Weights

Use the [MIT Distil-Whisper distribution](https://huggingface.co/distil-whisper/distil-large-v3.5-ggml/tree/960ecb5c2ecfba3ebb9ebe485c1032ec266cf436) and [Turbo GGML conversion](https://huggingface.co/ggerganov/whisper.cpp/tree/5359861c739e955e79d9a303bcbc70fb988958b1) of [OpenAI Large V3 Turbo](https://huggingface.co/openai/whisper-large-v3-turbo). Both model cards specify MIT. F16 here denotes the standard mixed GGML file, including some float32 tensors. Quantized files also retain some higher-precision tensors. Exact sizes and SHA-256 values are in the [catalog](../src/stt/recognition/models.py).

Install F16 or Turbo quantizations directly in Settings. To derive Distil Q8_0 and Q5_0 offline after installing distil-f16, set out to a new directory outside the repository. The pinned build names the executable whisper-quantize. The shorter target name in the upstream README failed here.

```sh
base="${XDG_DATA_HOME:-$HOME/.local/share}/STT/models/distil-f16"
out=$(mktemp -d)
cp "$base/silero_vad.onnx" "$out/"
for q in q8_0 q5_0; do
    "$src/build/bin/whisper-quantize" "$base/ggml-model.bin" "$out/ggml-model-$q.bin" "$q"
done
echo "$out"
```

Choose the matching model and **Import folder**. Different quantizer outputs fail closed on hash mismatch. The locally quantized Turbo files matched the upstream LFS hashes byte for byte.

## Decoding

The bridge selects CPU, English, no translation, no language detection, no history or prompt, greedy best-of one, temperature zero and no temperature fallback. Native segment timestamps use centiseconds. Silero remains external. Whisper's own no-speech logic remains at its defaults. The safety benchmark separately toggles suppress_nst. Forced-cut overlap can produce repeated words because no verified word times are available. Long files may require multiple internal encoder windows. A fixed 30-second encoder context makes very short requests expensive. See [measured tradeoffs](model_comparison.md).
