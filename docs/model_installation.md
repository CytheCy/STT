# Local English speech models

STT 0.2 uses the [Sherpa-ONNX NeMo transducer distribution](https://k2-fsa.github.io/sherpa/onnx/pretrained_models/offline-transducer/nemo-transducer-models.html). NVIDIA trained [Parakeet TDT 0.6B V2](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v2) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The Sherpa-ONNX project exported and quantized this English model. The [runtime](https://github.com/k2-fsa/sherpa-onnx) is Apache 2.0. [Silero VAD](https://github.com/snakers4/silero-vad) is [MIT licensed](https://github.com/snakers4/silero-vad/blob/master/LICENSE). Preserve attribution and applicable license notices when transferring models.

## Install once

From Settings → Speech Recognition choose **Install or retry**. Only this explicit action downloads files. Provide about 1.2 GiB free in addition to any existing installation. The progress bar restarts per file and verification pass. Cancel stops at a transfer checkpoint. A blocked network read may take up to its timeout to return. Retry to restart an interrupted download. There is no background update check.

The [official release](https://github.com/k2-fsa/sherpa-onnx/releases/tag/asr-models) publishes the two assets below. STT pins their SHA-256 digests from [release metadata](https://api.github.com/repos/k2-fsa/sherpa-onnx/releases/tags/asr-models).

| Download | Bytes | SHA-256 |
| --- | ---: | --- |
| [sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8.tar.bz2](https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8.tar.bz2) | 482440461 | `6fc4426b54aa549a0019b8a75b8dea59164e71790a37ac56a045ad57f915f714` |
| [silero_vad.onnx](https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/silero_vad.onnx) | 643854 | `9e2449e1087496d8d4caba907f23e0bd3f78d91fa552479bb9c23ac09cbb1fd6` |

The active directory is `$XDG_DATA_HOME/STT/models/current`, normally `~/.local/share/STT/models/current`. It points to a versioned local bundle. The five payload files total 661,932,380 bytes (631.3 MiB). They are `encoder.int8.onnx`, `decoder.int8.onnx`, `joiner.int8.onnx`, `tokens.txt` and `silero_vad.onnx`. STT records their hashes in `sha256.json` and checks against independent pins in [models.py](../src/stt/recognition/models.py). Startup checks names and sizes. Validate files and cold model loads perform full hashing.

Installation holds a local lock. STT checks the archive before reading regular members into fixed output names, validates the staged directory, then atomically switches the current symlink. A failed transfer leaves the active model alone. The next install cleans abandoned staging directories. Interrupted activation may leave an unused bundle. A different release under the same filename requires review of the new distribution and pins.

## Transfer without network access

1. On the installed computer, copy the **contents** of current to removable storage. Follow the directory link. Copy only the model files and manifest, keeping drafts and settings private.
2. On the offline computer select **Import folder** and choose that copied directory. Alternatively transfer both official downloads together. Select **Import file** and choose the unchanged tar.bz2 with silero_vad.onnx beside it. Import never downloads missing files.
3. Select **Validate files**, close Settings, select Dictation and press F9. No model-specific account or accelerator is needed.

For an offline Python setup, use a connected Linux computer with a compatible Python minor version, architecture and platform. Build a wheelhouse from this checkout, then copy that directory and the project sources to the target. Run the second group on the offline target. No virtual environment needs to be copied.

```sh
.venv/bin/python -m pip wheel --wheel-dir /path/to/wheels '.[test]' 'setuptools>=68'
```

```sh
python3 -m venv .venv
.venv/bin/python -m pip install --no-index --find-links /path/to/wheels -e '.[test]'
./run.sh
```

If loading fails, validate the files, check free memory, and run `.venv/bin/python -m pip check`. Reinstall from a known good copy on a hash or size mismatch. The pinned [Sherpa Python wheel](https://pypi.org/project/sherpa-onnx/2.0.4/) and matching core wheel must be available for your interpreter and CPU. Use a supported project-local interpreter if wheels are unavailable. Leave system Python unchanged.

## Multiple installed models

The selector on Settings → Speech Recognition initially shows V2. **Install or retry** downloads the chosen release plus Silero after explicit action. **Import file** takes the matching archive or GGML file with silero_vad.onnx beside it. **Import folder** validates a transferred bundle. Select **Open model folder** to locate its contents. Validation hashes every payload. Installation and verification run on a file worker. The download and staging copies can temporarily require twice the installed space. Cancel or retry at the file progress dialog. Retry restarts the transfer.

**Select and load** takes effect immediately after the isolated worker signals readiness, even if Settings is later cancelled. Finish outstanding speech before switching. **Unload active model** leaves its selection intact. Select a different model before removing a managed installation. Removal asks for confirmation. The default V2 location remains unchanged. Other links under the same models directory use the keys in the [provider list](recognition_providers.md).

V3 uses [sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8.tar.bz2](https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8.tar.bz2), 488251891 bytes, SHA-256 `a2bc508667e1016024d4a335627c1f3d866a0b9e70a2279fed299b18e756e3d1`. The same four payload filenames have independent pins. [Whisper installation](whisper_cpp.md) requires a separate local runtime build, including after offline transfer to another system. Only the two locally derived Distil quantizations are import-only.
