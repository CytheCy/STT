# STT

STT is a local Linux dictation editor and audio recorder. **Stage 5B.1** turns spoken English into editable, punctuated text with NVIDIA Parakeet TDT 0.6B V2 INT8 and Silero VAD on CPU. Everyday operation is offline. No account, GPU or external recognition service is needed.

Parakeet V2 INT8 and the 550 ms endpoint remain the defaults. Settings → Speech Recognition also offers Parakeet V3 INT8 and experimental Distil-Whisper Large V3.5 and Whisper Large V3 Turbo. The latter two need a [local whisper.cpp build](docs/whisper_cpp.md). Compare models on the same explicitly saved audio in [Recognition Lab](docs/recognition_lab.md#compare-installed-models). See the [provider guide](docs/recognition_providers.md) and [Stage 5B.1 report](docs/stage_5b1_report.md).

## Install on Fedora KDE

Use a normal user account with a working Plasma session, Python 3.11+ with venv and pip, and desktop audio through PipeWire. Tested on Fedora 44 with Python 3.14.10. Run from the STT directory.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[test]'
./run.sh
```

Installation uses the Python package index unless you supply local wheels. STT runs offline. The launcher finds its own directory and uses that environment. To run the module directly, use `.venv/bin/python -m stt` or activate the environment first.

```sh
source .venv/bin/activate
python -m stt
```

PySide6-Addons pulls in Essentials and supplies Qt Multimedia without requiring the optional browser engine. NumPy handles PCM conversion and level analysis. Python-soxr provides a stateful anti-aliasing resampler. The test extra installs pytest and pytest-qt. Sherpa-ONNX 2.0.4 supplies the CPU runtime. The editor and recorder work without model files.

## Start dictating

1. Launch with `./run.sh`. On a new computer open Settings → Speech Recognition. Install or retry or [import the local model files](docs/model_installation.md). Validate and close Settings.
2. Select **Dictation** and the intended microphone. Place the caret in your document and press **F9**. Speak when Listening appears, including while the model loads.
3. Pause briefly to see finalized phrases. Continue speaking or edit elsewhere. **F10** pauses and resumes. **F9** stops capture and finishes pending words. Wait for Ready to dictate, then save or copy.
4. To change insertion position, finish, move the caret and start again. **Esc** cancels pending speech while retaining inserted text. Closing during processing stops capture and keeps the window open to finish.

Dictation audio is temporary. Automatic listening is disabled until you opt in on this computer. Settings → Speech Recognition also includes a private reading test. See the [dictation guide](docs/recognition.md) for timing, privacy, microphone recovery and backlog behavior.

## Clean up dictation

The toolbar profile starts on **Clean Dictation**. Try “Um, Jeffrey opens the door period new paragraph he walks inside period”. Say “Computer literal new paragraph” to insert the words. Give an editing command such as “Computer scratch that” as its own utterance. Choose **Verbatim** to retain words and disable commands, or **Fiction** to keep dialogue hesitations and require the prefix for formatting.

Open Settings → Text Cleanup to try a sample without recording, or copy a profile to Custom. Settings → Spoken Commands lists the available phrases. Open **Review dictation** with Ctrl+Shift+R to compare the latest session with the original and undo eligible changes. Review holds up to 100 phrases locally until the next session, document replacement or exit.

A worker failure with outstanding audio pauses capture and retries once. If speech remains held, use **Retry speech** or F9, or press Esc to discard it. Keep the window open until processing finishes. Uncommitted speech lives in memory only.

Read the [cleanup guide](docs/text_cleanup.md), [command reference](docs/spoken_commands.md), [profile guide](docs/dictation_profiles.md), [measurements](docs/cleanup_benchmarks.md) and [Stage 3 report](docs/stage_3_report.md).

## Remember a spelling

Select a word or phrase STT inserted, type its replacement, then press **Ctrl+Shift+L**. Verify both forms, choose a dictionary and save. Choose **Auto** for future eligible replacements, or keep **Suggest** and use Ctrl+Shift+R to decide each time. You can also invoke the shortcut with the original still selected. STT changes finalized text locally. The Parakeet model stays unchanged.

**Ctrl+Shift+V** opens Vocabulary. The book button’s arrow toggles active dictionaries. Personal starts empty. Repeated correction detection and approximate suggestions start off. Verbatim bypasses vocabulary by default. The database and local backups contain private plaintext.

Read the [vocabulary guide](docs/vocabulary.md), [matching rules](docs/vocabulary_matching.md), [dictionary formats](docs/vocabulary_import_export.md), [portable profiles](docs/portable_profiles.md), [benchmark methods](docs/vocabulary_benchmarks.md) and [Stage 4 report](docs/stage_4_report.md).

## Evaluate recognition

Open **Tools → Recognition Lab** with normal capture and playback stopped. Pick a test, check the microphone and Configuration, then press **Start Test**. Stop with Finish or cancel with Esc. Review the transcript, aligned errors and stage comparisons under Benchmark Results. Save Test keeps private plaintext locally. Audio is optional and unchecked on every save.

See the [Lab guide](docs/recognition_lab.md), [microphone checklist](docs/microphone_validation.md), [public evaluation](docs/real_world_benchmarks.md), [dataset manifest](docs/dataset_manifest.md) and [Stage 5A report](docs/stage_5a_report.md). The Lab requires no benchmark downloads.

## Use STT

The large central area is a plain-text editor. Markdown stays editable as source. Use the arrow beside Open for recent documents. The gear or sliders icon opens Settings. Hover over a button for its action.

| Keys | Action |
| --- | --- |
| Ctrl+N / Ctrl+O | New / open |
| Ctrl+S / Ctrl+Shift+S | Save / Save As |
| Ctrl+Shift+C | Copy the entire document |
| Ctrl+Z / Ctrl+Shift+Z | Undo / redo |
| Ctrl+A / Ctrl+F | Select all / find |
| Enter / Esc in Find | Next match / close search |
| Ctrl+, | Settings |
| Ctrl+Shift+R | Review dictation |
| Ctrl+Shift+L | Remember This Correction (configurable) |
| Ctrl+Shift+V | Manage vocabulary and profiles |
| F9 | Start or finish dictation, start or stop recording, or stop playback |
| F10 | Pause or resume dictation or recording |
| Esc outside Find | Cancel uncommitted dictation |

Shortcuts apply inside STT. For a separate sound recording choose **Record Audio**, select an input and press Record. Pause omits the gap. Stop finalizes the take for playback, WAV export or discard. The save icon in the bottom row saves audio. The top toolbar saves text. Each window holds one current take. Unsaved audio disappears on exit, including crashes. Microphone testing has a separate temporary sample.

Settings → Audio lets you select playback and input devices, test a short recording and run calibration. The guided steps need a quiet room, normal speech and a short reading. They estimate levels without changing gain. Settings → Recording controls export depth, shortcut enablement and discard confirmation.

STT stores preferences and computer-specific settings in separate files under `$XDG_CONFIG_HOME/STT` (normally `~/.config/STT`). Local recovery drafts use `$XDG_DATA_HOME/STT` (normally `~/.local/share/STT`). They contain plaintext. STT offers to restore a draft after an interrupted session. Recovery returns an unsaved document. Use Save As to choose its destination. The last couple of seconds of edits may be missing. The default is to ask before discarding changes.

## Troubleshooting

- **Missing microphone** — Check System Settings → Sound for a working input, correct profile, mute status and application permissions. Bluetooth profiles may need switching to duplex mode. Reconnect the device or select System Default. The editor works without audio.
- **Unexpected pause** — Check the status message. If the device was unplugged or the system default changed, select the intended input and press F10. When identical devices are ambiguous, choose explicitly. Check free space and close competing audio apps after a buffer or initialization error.
- **Quiet or distorted** — Test at normal speaking distance. Change system input volume and retest. STT does not apply automatic gain or suppression. Use headphones to check playback and select the correct output in Settings.
- **Temporary storage** — The anonymous take uses about 230 MB per hour in the XDG cache filesystem. Leave space for a separate export. WAV uses 16 kHz mono signed PCM at 16 or 32 bits. Standard RIFF sizes limit each file to just under 4 GiB.
- **Wayland** — Launch inside the logged-in desktop session. To select the Qt backend explicitly, use `QT_QPA_PLATFORM=wayland ./run.sh`. Wayland controls window placement.

## Verify

```sh
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q
QT_QPA_PLATFORM=wayland .venv/bin/python -m pytest -q
.venv/bin/python benchmarks/measure.py
./benchmarks/pipewire.sh
```

The second test command needs a live Wayland session. Tests isolate settings and use simulated devices. See [recognition benchmarks](docs/recognition_benchmarks.md) for real-model tests, licensed fixtures, offline checks and speech loopback. The benchmark opens several short-lived windows and writes a temporary 115 MB recording. The optional loopback check requires Fedora's PipeWire, pipewire-pulse, WirePlumber, pactl, pacat and parec executables. It starts a private audio server with virtual devices, then removes it. No physical microphone is needed.

See the [architecture](docs/architecture.md), [roadmap](docs/roadmap.md) and [Stage 1 report](docs/stage_1_report.md) for measurements, limitations and the physical microphone checklist.

See the [Stage 2 report](docs/stage_2_report.md) for production recognition results, remaining limits and the USB-C acceptance checklist.
