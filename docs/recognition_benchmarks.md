# Measuring recognition

Use the installed project environment and [verified local models](model_installation.md). The CLI uses the production Parakeet provider with no microphone. Supply integer PCM WAV files (8, 16, 24 or 32 bits) or directories containing lowercase .wav files. Each optional reference is plain UTF-8 text with the same basename and a .txt suffix. Include normal punctuation and case. An empty reference denotes no words. An absent reference skips scoring. The CLI intentionally displays transcripts, paths and errors. Keep its output private.

```sh
.venv/bin/python benchmarks/recognize.py sample.wav
.venv/bin/python benchmarks/recognize.py --mode stream --threads 1 --json /path/to/clips
```

Default mode runs both direct and stream. Direct passes one complete sample per decode. Long direct inputs can consume excessive memory and truncate words. Over 60 seconds requires --long-direct. Stream runs the same conversion, 20 ms delivery, stateful Silero segmentation, overlap and inference as production, accelerated without Qt, device or pipe scheduling. The benchmark buffers the converted sample to present identical data to both paths. Use individual clips for comparisons. JSON includes model initialization, Linux peak process RSS in MiB, per-clip wall time and process CPU seconds, audio seconds, real-time factor (wall / audio), individual decode times, raw direct or joined streaming output, scores and edit lists. Timings exclude file I/O, PCM conversion and scoring. Initial load includes full validation, runtime import, Parakeet and Silero initialization. OS file caches are not flushed.

WER uses minimum word edits divided by reference words. The alignment case-folds Unicode word tokens, preserving internal apostrophes and mapping curly apostrophes to ASCII. Hyphens split words. Numerals and spellings are scored literally. Substitution pairs are reference then hypothesis. WER is undefined on an empty reference, where insertion count matters. Capitalization measures exact case on matching words. Punctuation measures exact trailing period, comma, question mark, exclamation mark, semicolon or colon sequences at matched words with punctuation on either side. It ignores quotes and sites blank on both sides. Missing denominators produce null. Aggregate rates use summed counts. Punctuation depends on editorial choices.

## Reproducible speech

- The [Sherpa INT8 archive](model_installation.md) includes test_wavs/0.wav. Its bundled README attributes the model to NVIDIA under CC BY 4.0 and gives no separate WAV license. Use this official example locally for smoke tests and replay. No WAV is redistributed. The reference for the automated smoke check is the closing phrase “old portrait”. The full observed sentence is reported in the [Stage 2 report](stage_2_report.md). It is excluded from WER.
- [LibriSpeech test-clean](https://www.openslr.org/12/) by Vassil Panayotov et al., 2014, is [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The tested tar.gz had MD5 `32fa31d27d2e1cad72775fee3f4849a9`. Extract outside the project. The [fixture builder](../benchmarks/fixtures.py) contains the 12 IDs and expected transcripts with manually added case and punctuation. It also creates a 700 ms “Yes.” excerpt from 237-134500-0020, a 25.43 s continuous splice of the first five clips, 5% amplitude and roughly 15 dB SNR seeded noise variants of 1089-134686-0002, and five seconds each of silence, white noise and a 440 Hz tone. Derived clips use the corresponding source references. No words are expected for the last three controls.
- The [broader selection](../benchmarks/speakers.py) uses the first two lexical file IDs per speaker with original corpus .trans.txt references. These are uppercase and unpunctuated, so only lexical WER is meaningful. The two sets overlap and are scored independently. Both builders use ffmpeg only for local FLAC conversion.

```sh
.venv/bin/python benchmarks/fixtures.py /path/to/LibriSpeech/test-clean /tmp/stt-clips
.venv/bin/python benchmarks/speakers.py /path/to/LibriSpeech/test-clean /tmp/stt-speakers
for threads in 1 2 4; do
    unshare -Urn .venv/bin/python benchmarks/recognize.py --json --threads "$threads" /tmp/stt-clips > "cpu-$threads.json"
done
unshare -Urn .venv/bin/python benchmarks/recognize.py --json /tmp/stt-speakers
.venv/bin/python benchmarks/summarize.py --corpus-only cpu-*.json
./benchmarks/pipewire.sh /tmp/stt-clips/1995-1836-0002.wav
```

For real integration tests, set the two variables below. On the development computer the official test WAV was also cached at `${XDG_CACHE_HOME:-$HOME/.cache}/STT/fixtures/parakeet-v2-0.wav` for reuse without the archive. Without them the real cases skip and all other tests use isolated settings and simulated devices. The network namespace requires unprivileged user namespaces. Native Wayland needs a logged-in session.

```sh
export STT_TEST_MODELS="${XDG_DATA_HOME:-$HOME/.local/share}/STT/models/current"
export STT_TEST_WAV=/path/to/extracted/sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8/test_wavs/0.wav
QT_QPA_PLATFORM=offscreen unshare -Urn .venv/bin/python -m pytest -q
QT_QPA_PLATFORM=wayland .venv/bin/python -m pytest -q
unshare -Urn .venv/bin/python benchmarks/replay.py "$STT_TEST_WAV" 855 --threads 2
```

The replay sends one second or less per request, waits for acknowledgement, and appends one second of silence per repeat. It verifies consecutive IDs, nonempty results and equal result counts each cycle. This is accelerated, with one request outstanding. It cannot establish recognition quality or real-time microphone reliability. The private PipeWire run separately exercises Qt capture, interruption, explicit resume, finalization, active key events and live queue depth. Endpoint delay estimates time from pacat delivery start plus the last sample above 2% of peak to editor commit. This includes transport and endpoint detection. It approximates acoustic speech end. RSS sums GUI and worker resident pages, including shared pages in both.

See the [Stage 2 report](stage_2_report.md) for measured results. The extended run used the initial two-thread setting. The shipped default is one thread.

## Stage 3 comparison

Add `--profiles` to the WAV command to keep raw direct and stream rows and add separate Clean Dictation, Fiction, Verbatim and factory Custom rows for each stream. Profile rows share the original recognition timings. See [cleanup benchmarks](cleanup_benchmarks.md) for scoring, the frozen corpus, synthetic speech and reproduction commands.

## Stage 5A

The [Lab](recognition_lab.md) uses its own extended metrics. The [public baseline](real_world_benchmarks.md) retains this CLI's original lexical conventions for continuity. The original fixture definitions and earlier reports remain frozen.

## Stage 5B.1

Use [the comparison protocol](model_comparison.md) for opt-in real-model tests, verified shared boundaries, alternate model keys, CPU sweeps and sequential replay. The legacy V2 commands above retain their defaults.
