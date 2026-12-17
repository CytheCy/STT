# Stage 2 verification report

Tested December 15, 2026 on Fedora 44, Linux 7.3.4 x86-64, KDE Wayland at 1.9×, Intel Core Ultra 7 155U. All inference used CPU. Python 3.14.10, PySide6 Addons and Essentials 6.12.1, NumPy 2.5.5, soxr 1.2.0, sherpa-onnx and sherpa-onnx-core 2.0.4, pytest 9.2.0, pytest-qt 4.5.0 and Ruff 0.17.7. Installed the editable project as STT 0.2.0 in the existing virtual environment. Pip check passed. No system Python packages changed.

## Delivered

Run `./run.sh`, choose the microphone in Dictation, place the caret and press F9. F10 pauses or resumes. F9 finishes queued speech. Esc cancels pending work. Ctrl+S saves and Ctrl+Shift+C copies the document. The [recognition guide](recognition.md) describes launch consent, insertion behavior, the private reading test and recovery. Record Audio retains Stage 1 takes, playback and export.

The [official Sherpa release](https://github.com/k2-fsa/sherpa-onnx/releases/tag/asr-models) supplied NVIDIA Parakeet TDT 0.6B V2 English INT8, package `sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8`, and `silero_vad.onnx`. The installed payload under `$XDG_DATA_HOME/STT/models/current` totals 661,932,380 bytes plus a 447-byte manifest. Both release digests matched. Archive import, an independent fresh install from the release and offline import of the installed folder all succeeded. See [model installation](model_installation.md) for exact versions, licenses, transfer and validation.

A persistent worker process isolates native failures. The existing capture and conversion worker feeds a bounded PCM FIFO while inference runs. Ordered pause markers flush the final samples. Session IDs, segment counters and a moving Qt text cursor protect editor state. Dictation creates no recording file. A crash can lose uncommitted speech. The [architecture](architecture.md) describes ownership and error handling.

## Verification

| Suite | Passed | Failed | Skipped |
| --- | ---: | ---: | ---: |
| Qt offscreen with external networking disabled | 79 | 0 | 0 |
| Native Wayland | 79 | 0 | 0 |

Both runs used the same 47 original and 32 new tests. Four cases require the real model variables. They exercise the actual Silero detector, Parakeet on silence and speech through simulated capture, load and unload, and native worker termination. The remaining tests include deterministic mocks, error cases and application behavior. Ruff passed.

Both launch paths opened on native Wayland from outside the checkout with isolated XDG directories and were terminated after two seconds. Window tests separately exercised normal close. Offscreen UI checks included 660 × 480 at 1.25× in light and dark palettes. The real model and GUI worker ran inside an unprivileged network namespace without external network interfaces. The native Wayland tests used the desktop session and simulated audio. Only the explicit model installer contacts a remote source.

## Speech quality

The broader test used 80 LibriSpeech test-clean clips, 40 speakers, 732.08 seconds and 1,889 reference words. The fixed selection rule was the first two lexical IDs per speaker. The original corpus references contain no punctuation and use uppercase. This tests read English. It does not estimate spontaneous dictation accuracy for a particular person or room.

| Path | Substitutions | Deletions | Insertions | WER |
| --- | ---: | ---: | ---: | ---: |
| Direct | 28 | 2 | 3 | 1.75% |
| Segmented | 29 | 2 | 5 | 1.91% |

On the final streaming rerun with no competing replay, the worker processed 732.08 s in 89.41 s at RTF 0.122, using 99.6% of one core. The 117 decodes had median 583 ms and p95 1,624 ms. Model initialization took 1.903 s. CLI peak RSS was 1,449 MiB. Word scores were unchanged. See [machine-readable results](stage_2_metrics.json).

The earlier paired one-thread run shared the host with the extended two-thread replay. Direct and stream RTF were 0.280 and 0.274, above the 0.25 goal under contention. Stream decode median and p95 were 1.34 and 4.11 seconds. This run preceded additional detector-only lookahead on inactive terminal windows. See [benchmark methods](recognition_benchmarks.md) for all references, fixtures and commands.

The separately punctuated 12-clip set contained 104 reference words over 44.66 s. Case accuracy uses correctly aligned words only. Punctuation requires an exact match where either side had punctuation after an aligned word.

| Path | WER | Case | Punctuation |
| --- | ---: | ---: | ---: |
| Direct | 0/104 | 101/104 (97.1%) | 15/25 (60.0%) |
| Segmented | 1/104 (0.96%) | 101/103 (98.1%) | 16/24 (66.7%) |

The streaming error was “Hullo” for “Hello”. The separate 25.43 s continuous splice yielded 0/72 direct and 1/72 segmented errors (“counseled” for “counselled”), with three streamed phrases. The quiet and noisy derivatives each had 0/18 lexical errors in both modes. Neither path emitted text on five seconds each of silence, white noise or a tone. Silero started no decodes for these controls. These few samples do not rule out hallucinations. Derived clips and overlapping sets are excluded from the primary scores.

The official sample produced “Well, I don't wish to see it any more, observed Phebe, turning away her eyes. It is certainly very like the old portrait.” Actual LibriSpeech streaming examples included “What is slang?” and “Yes, don't you?” A deliberately truncated 700 ms excerpt of “Yes, don't you?” yielded “Yeah.” through both paths. The reference was “Yes.”, so this one-word test scores 100% WER. With 800 ms of the same recording the streaming decoder returned “Yes.” The shorter excerpt exposed the need for extra VAD lookahead at stop. It now produces a result, but the acoustic distinction is still lost. No cleanup or vocabulary correction was applied.

## Performance

Final comparison without the competing replay. Each thread configuration used a fresh process. Timings cover the 12 clean manually punctuated samples, with 14 streaming decodes. Peak CLI RSS covers the full fixture invocation including direct long-sample decoding. CPU is process CPU seconds per elapsed second during streaming, in equivalent cores. Model load includes hashing and initialization, with uncontrolled filesystem cache.

| Threads | Load | Direct RTF | Stream RTF | Stream median / p95 | CPU cores | Peak MiB |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 1.825 s | 0.122 | 0.121 | 286 / 911 ms | 0.99 | 1,508 |
| 2 | 1.839 s | 0.103 | 0.104 | 301 / 568 ms | 3.80 | 1,546 |
| 4 | 2.091 s | 0.093 | 0.100 | 228 / 688 ms | 9.08 | 1,536 |

Scores were identical across these thread counts. One thread meets the throughput target here and leaves CPU capacity for capture and editing. Two improved tail latency in this run. The runtime can use multiple thread pools, so the setting does not cap total process threads. The latency measurements below include the actual audio path.

### Stage 1 comparison

Native Wayland, same [measure.py](../benchmarks/measure.py) harness, blank model directory. Five fresh processes measured startup through window exposure. The full run used 200 keys in the 100,000-word document and an accelerated synthetic recording. See the [Stage 1 report](stage_1_report.md) for the original methodology.

| Measure | Stage 1 | Stage 2 |
| --- | ---: | ---: |
| Startup median | 231.7 ms | 285.4 ms |
| Idle RSS | 139.5 MiB | 163.1 MiB |
| Idle CPU, one core | 0.026% | 0.212% |
| Load 100,000 words | 17.1 ms | 20.86 ms |
| Typing median / p95 | 0.50 / 0.76 ms | 0.75 / 1.23 ms |
| Conversion speed | 795.8× | 744.5× |
| 30-minute recording wall / CPU | 3.65 / 4.02 s | 3.76 / 4.15 s |

All listed Stage 1 measurements worsened in this run. A second Stage 2 run measured 274.6 ms median startup, 163.1 MiB idle and 1.34 ms typing p95. Workload and desktop variations prevent attribution of the differences to a single code change. The final synthetic recording delivered 28.8 million output frames and 164.01 MiB RSS at all six checkpoints. Startup and typing remained within target.

### Live delivery through isolated devices

## Extended capture and limitations

The initial two-thread worker processed 855 repeats of the official 7.435 s fixture plus one second of silence per cycle. That is 7,211.925 s of accelerated audio (120.2 minutes, including 105.9 minutes of source audio). The test took 892.3 s wall time including a deliberate suspension during earlier benchmarks. There were exactly 1,710 nonempty results, two per cycle, consecutive IDs and no missing or duplicate segment IDs. Worker RSS grew during warmup from 1,106.4 MiB to 1,161.5 MiB at 346 s of audio, then 1,161.8 MiB at 1,864 s and 1,162.1 MiB at the end. The harness kept a single block in flight with backpressure. This verifies worker stability, not two hours of live capture, editor insertion or word-level alignment. The run began before the final stop-lookahead and split fallback changes. Its regular silences triggered natural endpoints.

The isolated speech run delivered the same 1995-1836-0002 question seven times, each with zero word errors. Initial activation took 9.5 ms. Load took 1.924 s inside the worker. First text appeared after 3.048 s from Start, approximately 0.952 s after the speech ended. Warm open/resume took 4.4–7.8 ms. Four warm end-to-editor delays were 0.953, 1.030, 0.998 and 1.028 s (median 1.013 s). Inference took 294–327 ms per utterance. Key processing p95 was 1.21 ms over 163 events in a short draft during inference. The GUI alone idled at 138.0 MiB offscreen. GUI plus worker RSS was 1,203.9 MiB loaded idle and 1,230.5 MiB sampled peak. The queue peaked at 1.99 s during cold startup. A previous run alongside the replay had 1.42–1.81 s warm delays and a 3.43 s queue peak. The 1.2 s goal is sensitive to CPU contention.

The real-time private PipeWire run used a virtual source, null sinks and public speech. It exercised capture while loading, pause, reconnect with explicit resume, final results after stop and another warm session. The Stage 1 loopback recorded 2.389 s, peak 0.5, and reproduced 440 Hz. The only audio interruption reported in the speech run was the planned device removal. No unexpected buffer or frame errors were reported. No physical microphone was opened. Device-specific audio quality, physical startup delay and driver-hidden gaps remain unverified.

## Physical acceptance before regular use

1. With automatic start off, launch and verify no capture. Plug in the USB-C microphone. Select it specifically and check calibration and test playback with headphones.
2. Read the prose and fiction passages in Settings → Speech Recognition → Test dictation. Review incorrect, additional and missing words and latency. Check the manuscript stays unchanged.
3. Dictate a paragraph with short replies, repeated words, names and numbers. Speak continuously through a forced split, type elsewhere, pause and resume, then stop immediately after the last word. Check undo, redo and save.
4. Unplug during speech. Check that capture pauses, pending results finish, and no other microphone takes over. Reconnect and resume explicitly. Repeat on built-in input.
5. Optionally enable launch listening, test with the selected device present and absent, then disable it. Run a longer session on each target machine before relying on it.

Stage 2 provides the raw baseline for Stage 3 development. Keep the comparison corpus and unmodified outputs available for evaluation. Physical acceptance, wider speech coverage, endpoint latency under load and occasional split-boundary errors remain open. No Stage 3 text transformations were added.
