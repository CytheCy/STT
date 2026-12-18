# Offline recognition providers

Settings → Speech Recognition lists the pinned [models](../src/stt/recognition/models.py). The model key identifies the weights and precision together. Existing installations keep their original V2 path. Model selection stays in computer.ini and is excluded from portable profiles. Only explicit installation can fetch files. No inference provider opens a network listener.

| Key | Runtime | Input language | Native timing exposed |
|---|---|---|---|
| parakeet-v2 | sherpa-onnx 2.0.4 | English | Conditional word onsets |
| parakeet-v3 | sherpa-onnx 2.0.4 | Automatic across 25 languages | Conditional word onsets |
| distil-f16, distil-q8_0, distil-q5_0 | whisper.cpp 1.9.6 | English forced | Segments |
| turbo-f16, turbo-q8_0, turbo-q5_0 | whisper.cpp 1.9.6 | English forced | Segments |

NVIDIA trained [V3](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3) under CC BY 4.0. The [Sherpa NeMo transducer package](https://k2-fsa.github.io/sherpa/onnx/pretrained_models/offline-transducer/nemo-transducer-models.html) contains INT8 encoder, decoder, joiner and tokens. The pinned Python from_transducer signature supports no language argument. Both versions use CPU greedy search with nemo_transducer and default 16 kHz, 80-bin features. A multilingual output can contain another language. Do not use script detection alone to infer that the decoder switched languages.

## Worker contract

The [Provider protocol](../src/stt/recognition/__init__.py) accepts immutable mono float32 LE at 16 kHz. Create with recognition.provider.create, inspect key, model, runtime_version and capabilities(), then await load with models.path_for(key). Each submit is an async iterator. Results are final, with caller session and ordinal. start and end describe the submitted PCM span in session seconds. words contains optional onset estimates only when token text can be reconstructed. segments contains native text and start/end estimates in session seconds. Empty tuples indicate unavailable timing. There are no partial results, confidences or enabled prompts. Unsupported languages and nonempty recognition vocabulary requests raise RecognitionError. Postprocessing dictionaries remain available.

One persistent context runs behind the existing private QProcess protocol. The ready message identifies the loaded runtime. Each result includes decode wall time, CPU seconds and worker high-water RSS. CPU seconds can exceed wall time. Native work holds a lock until it actually completes. Provider cancellation invalidates outstanding results by generation. GUI cancellation terminates the isolated child and releases its memory. An idle switch unloads the old context before initializing a candidate. Only ready commits selection. Failure retains the previous selection and offers reloading through the same action. A live, paused, finishing or recovering session must finish or be explicitly cancelled first.

Register future engines in PROVIDERS, add verified assets and local requirements to the catalog, implement capabilities and tests, then run the [paired evaluation](model_comparison.md). Keep model loading, runtime errors and language controls inside the adapter. Never load libraries from an imported model bundle. See [native build](whisper_cpp.md).
