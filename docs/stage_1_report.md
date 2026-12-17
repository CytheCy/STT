# STT Stage 1 report

Tested December 15, 2026 on Fedora 44 KDE Plasma, native Wayland at 1.9× scale, Linux 7.3.4 x86-64, Intel Core Ultra 7 155U and PipeWire 1.6.11. The project environment used Python 3.14.10, PySide6 Essentials and Addons 6.12.1, NumPy 2.5.5, soxr 1.2.0, pytest 9.2.0 and pytest-qt 4.5.0. Ruff was used for development checks. No models or ML runtime were installed.

## Delivered

- An offline Qt Widgets editor with Unicode and literal Markdown, search, recent files, local shortcuts, atomic saves, draft recovery and persistent appearance and startup preferences.
- Explicit microphone selection, hot-plug handling, recording, pause and resume, rolling waveform, level and peak meter, clipping feedback, playback, discard, WAV export, short microphone tests and per-device guided calibration.
- Separate Qt endpoints, a bounded capture worker, streaming conversion, temporary audio storage and future asynchronous provider and text processing contracts. Stage 1 produces no transcript.

## Verification

| Check | Passed | Failed | Skipped |
| --- | ---: | ---: | ---: |
| Offscreen Qt | 47 | 0 | 0 |
| Native Wayland | 47 | 0 | 0 |

These are the same cases under two backends. A second disposable environment installed from the documented dependency declaration and passed both suites and pip check. Tests include atomic save errors, recovery across window lifetimes, undo and redo, clipboard, shortcuts, large documents, deterministic synthetic formats, anti-alias rejection, irregular chunk boundaries, timing, calibration, bounded queues, resource cleanup and simulated disk and device failures. The Wayland tests use Qt-local focus when the compositor declines activation. The clipboard test uses a mock on Wayland to protect the desktop clipboard. The offscreen suite uses Qt's clipboard.

Both the executable launcher and the module entry point opened the actual application in a native Wayland session from another working directory. Launch smoke tests used temporary XDG paths and terminated the blank process. Window tests exercised normal close and cancellation. Rendered widget screenshots were inspected in light and dark palettes, including 1000 × 720, 660 × 480, maximized, fractional scaling (native 1.9× and offscreen 1.25×), settings, no-device, calibration and virtual recording views. Early checks exposed dark icon contrast, a narrow meter label and false document modification on startup. These were corrected.

**Real Qt streams with virtual devices** — `benchmarks/pipewire.sh` used private PipeWire, a policy-only WirePlumber instance, a virtual input and two null sinks. The production QAudioSource captured a 440 Hz tone in two 1.2-second intervals around a pause. The final run recorded 2.379 seconds of delivered audio, peak 0.5. Independent output monitoring measured 439.7 Hz after QAudioSink playback. Removing the live source triggered the expected interruption, retained the captured frames and required explicit resume after recreation. This test caught an enum mismatch between PySide6 QAudio and QtAudio during development. No physical microphone or speaker was used.

## Performance

Run `.venv/bin/python benchmarks/measure.py` on a logged-in desktop. Numbers are from one final Wayland run. Desktop activity, focus, storage and cache state affect them.

| Measurement | Result | Method |
| --- | ---: | --- |
| Startup | 231.7 ms median | Five new Python processes through window exposure and event processing, 229.6–249.1 ms. Excludes shell preflight. |
| Idle RSS | 139.5 MiB | Linux resident pages from /proc/self/statm after settling |
| Idle CPU | 0.026% of one core | Process CPU time divided by elapsed time over about three seconds |
| Load 100,000 words | 17.1 ms median | Five reads of a warm UTF-8 file, 5,000 lines of 20 words, through editor population |
| Key processing | 0.50 ms median, 0.76 ms p95 | 200 Qt key events plus event processing in the loaded document, insertion count checked |
| Audio conversion | 795.8× real time | Median of three 100-second synthetic streams, 48 kHz stereo Int16, 20 ms chunks to 16 kHz float mono |
| Recording worker | 3.65 s wall, 4.02 s CPU | 1,800 seconds of accelerated synthetic PCM through queue, resampler, analysis and temporary file |
| Extended-session RSS | 150.34 MiB at all six samples | Every five simulated minutes during the same run, 28.8 million output samples |

The startup, idle memory and typing targets were met in these measurements. Another run on the same desktop measured 240.3 ms startup, 158.9 MiB idle RSS and 1.13 ms typing p95. Keystroke measurements exclude compositor presentation and keyboard hardware. The accelerated producer blocks on queue capacity to measure throughput. Real capture uses nonblocking enqueue and reports overflow. RSS excludes filesystem cache. The 30-minute run measures processing and memory under acceleration, not 30 minutes of physical capture.

## Limits and physical verification

- Only the built-in digital input was enumerated on the host. No physical recording was authorized. Real-world speech quality, device-specific channel routing, USB, Bluetooth and headset behavior, acoustic clipping and extended recording on the intended machines remain unverified.
- Qt may expose only a subset of hardware capabilities. Source IDs can change. Unique descriptions are a fallback, not proof of physical identity. An interface with inverted channels or many unused channels may need custom routing in the system mixer. System input gain lives in Plasma. No hardware gain API was assumed.
- Calibration is a level-based estimate and cannot distinguish speech from other loud sounds. Pauses omit elapsed silence. The device peak and downmixed RMS may differ. Audio export is mono at 16 kHz, subject to RIFF size and disk space limits. Temporary recordings are unrecoverable after exit.
- The application reports known stream errors and overflows. It cannot detect every dropout concealed by drivers. Prolonged GUI stalls can exhaust Qt buffering. Slow storage can delay a final worker drain or synchronous playback reads. Repeat load testing while editing on slower machines.
- Draft snapshots are periodic plaintext files. A crash can lose the most recent edits. Mixed line endings follow line positions after edits. Atomic replacement requires a writable destination directory and may change extended file metadata. Window placement is subject to compositor policy.

### USB-C checklist

1. Launch `./run.sh`. Verify the microphone stays inactive. Plug in the USB-C microphone and choose it without restarting.
2. In Settings → Audio, select the intended output. Record and play a short sample with headphones. Run calibration, check the room and speech levels, and verify the result after reopening Settings.
3. Press F9, speak and type. Check the waveform and meter. Press F10, wait, resume and verify the timer excluded the pause.
4. Unplug during capture. Verify recording pauses and the text stays intact. Reconnect or choose another input, resume explicitly and stop. Check playback contains both sections.
5. Save a WAV, listen in another player, and compare duration. Verify the document saves separately, that an unsaved replacement prompts, and that the microphone preference survives relaunch. Repeat with System Default and change the default mid-take.
6. Before regular use, try an extended take while editing a real manuscript. Check for gaps, rising memory, input clipping and clean device release on exit.

## Stage 2 assessment

The software foundation is ready for Stage 2 development. Physical audio acceptance is outstanding. Complete the checklist before relying on the target microphone for recognition accuracy or latency comparisons. Preserve the immutable audio contract, benchmark local inference separately and exercise cancellation, bounded backpressure and partial versus committed text before enabling continuous dictation.
