# Stage 5A public evaluation

These are CPU measurements with genuine speech and the pinned Parakeet V2 INT8 distribution. They are accelerated file evaluations, independent of the synthetic command, altered audio and real-time virtual-device runs. See [selection and licensing](dataset_manifest.md), [counts and durations](stage_5a_public.json) and [timing and perturbation results](stage_5a_metrics.json).

The 610 WAV hashes are distinct. They represent seven conditions with different reference conventions. There is no pooled WER. The system was unchanged across conditions. No reference was used during inference. No setting was optimized on these samples.

| Condition | Files | Seconds | Words | Direct errors / WER | Segmented errors / WER | Clean errors / WER | Segmented requests | Empty segmented text |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| LibriSpeech clean | 180 | 1586.08 | 4132 | 88 / 2.13% | 106 / 2.57% | 106 / 2.57% | 254 | 0 |
| LibriSpeech other | 180 | 1309.08 | 3446 | 109 / 3.16% | 123 / 3.57% | 123 / 3.57% | 246 | 0 |
| AMI headset | 80 | 159.07 | 424 | 78 / 18.40% | 113 / 26.65% | 117 / 27.59% | 65 | 27 |
| AMI distant | 80 | 142.94 | 441 | 163 / 36.96% | 240 / 54.42% | 240 / 54.42% | 56 | 27 |
| MINDS en-AU | 30 | 186.51 | 392 | 53 / 13.52% | 61 / 15.56% | 51 / 13.01% | 34 | 0 |
| MINDS en-GB | 30 | 177.63 | 313 | 102 / 32.59% | 114 / 36.42% | 111 / 35.46% | 33 | 1 |
| MINDS en-US | 30 | 229.34 | 460 | 101 / 21.96% | 122 / 26.52% | 120 / 26.09% | 43 | 1 |

Word scoring uses the [frozen CLI rules](recognition_benchmarks.md). Counts sum minimum edits over independent clips before division. Direct passes a whole clip. Segmented uses production conversion, Silero, split and reconciliation with 20 ms accelerated delivery. Clean applies the Stage 3 CLI policy to the same segments. This file benchmark has no GUI commands, private dictionaries or live transport. The Lab exercises the full editor dispatcher separately. Punctuation and case lack reliable labels in these sources.

## Interpretation

- The clearest weakness was short, conversational audio. Of the 27 empty results in each meeting condition, 26 had **zero requests**. Those clips never reached the decoder. One per condition had a request with empty text. Fragmentary references, cross-talk and clipped context also affect WER. Attribution of remaining errors is uncertain.
- Distant room speech includes natural competing sound. No independent noise level or calibrated microphone response is available. Different row selections confound the headset comparison. No geographic ranking follows from MINDS. It contains narrow-band speech, limited intents and imperfect references. Even small subsets can be dominated by individual recordings.
- Extra segmentation requests do not all indicate damage. Longer read clips can contain several sentences. Clean transformations can remove words explicitly included in conversational references.

| Condition | Under 3 s · files | Segmented errors / words | Over 10 s · files | Segmented errors / words |
|---|---:|---:|---:|---:|
| Clean | 19 | 3 / 124 | 59 | 66 / 2399 |
| Other | 20 | 10 / 122 | 37 | 53 / 1401 |
| Headset | 62 | 81 / 194 | 0 | — |
| Distant | 65 | 138 / 210 | 0 | — |
| en-AU | 4 | 4 / 20 | 4 | 6 / 111 |
| en-GB | 3 | 0 / 19 | 5 | 69 / 96 |
| en-US | 1 | 0 / 8 | 6 | 55 / 195 |

## Controlled audio conditions

The two genuine read clips 1995-1836-0002 and 1089-134686-0002 contain 26 words combined. Each condition reuses their original references. The [condition script](../benchmarks/conditions.py) uses NumPy seed 55 per source, one Gaussian noise vector scaled by whole-clip energy at each target SNR, then limits samples to full scale. Effective SNR after clipping may differ. Values are total errors per 26 words, diagnostic only.

| Intervention | Direct | Segmented |
|---|---:|---:|
| Unmodified, gain ×0.05, peak scaled to 0.95, or hard clipping at the 98th absolute percentile then rescaled, each | 0 | 0 |
| Added white noise at 20 dB | 0 | 0 |
| 10 dB | 2 | 2 |
| 5 dB | 3 | 3 |
| 0 dB | 4 | 5 |
| One second of leading or trailing zeros, each | 0 | 0 |
| End 100 ms before final 2%-of-peak crossing | 1 | 1 |
| Insert 200 ms zeros at midpoint | 0 | 0 |
| Insert 900 ms zeros at midpoint | 0 | 2 |
| 8 kHz mono, 44.1 kHz mono or 48 kHz duplicate stereo, each | 0 | 0 |

Rate variants use soxr, Int16 encoding and the production downmixer and converter. The long pause produced four requests across two clips. Midpoints may cut through a word. Five seconds each of silence, seeded white noise and 440 Hz tone produced zero word insertions directly and zero segmented requests. These artificial changes do not establish environmental robustness or justify signal enhancement.

## Reproduce offline

After [preparation](dataset_manifest.md), retain the external work directory. Detailed CLI JSON contains transcripts. Restrict access and avoid falling back to terminal logging. The summary checks input hashes and sample membership before emitting aggregate counts.

```sh
source .venv/bin/activate
umask 077
for g in clean other ihm sdm en-AU en-GB en-US; do
    unshare -Urn python benchmarks/recognize.py --profiles --json "$work/$g" > "$work/$g.json"
done
unshare -Urn python benchmarks/public_summary.py "$work"
python benchmarks/fixtures.py "$work/LibriSpeech/test-clean" "$work/clips"
python benchmarks/speakers.py "$work/LibriSpeech/test-clean" "$work/speakers"
for g in clips speakers; do
    unshare -Urn python benchmarks/recognize.py --profiles --json "$work/$g" > "$work/$g.json"
done
unshare -Urn python benchmarks/conditions.py "$work/clips" > "$work/conditions.jsonl"
QT_QPA_PLATFORM=offscreen unshare -Urn python benchmarks/lab_commands.py
QT_QPA_PLATFORM=offscreen unshare -Urn python benchmarks/lab_vocabulary.py
unshare -Urn python benchmarks/cleanup.py
unshare -Urn python benchmarks/vocabulary_eval.py "$work/clips.json"
STT_LAB_SWEEP=1 unshare -Urn ./benchmarks/pipewire.sh "$work/clips/1995-1836-0002.wav"
STT_BENCH_VOCABULARY=1 unshare -Urn ./benchmarks/pipewire.sh "$work/clips/1995-1836-0002.wav"
STT_LAB_GUIDE=1 unshare -Urn ./benchmarks/pipewire.sh "$work/clips/1995-1836-0002.wav"
```

The command benchmark requires eSpeak NG. The PipeWire harness requires the utilities in the README. The network namespace requires user namespaces. The time-sensitive runs should be performed alone. The public groups in this study ran concurrently to limit wall time. Use throughput from the separately labeled frozen benchmark, with its own load caveat.
