# Controlled CPU model comparison

Use the [Stage 5B.1 report](stage_5b1_report.md) for findings, the [provider registry](recognition_providers.md) for capabilities and the [dataset manifest](dataset_manifest.md) for attribution. These are local file and virtual-device experiments. No personal microphone material was collected.

## Protocol

* Retain the seven public groups, 80 frozen reader clips and 12 manually punctuated clips separately. The extra derived clips are stress checks. The 709 rows include related content. Never interpret them as 709 independent speakers. Each public WAV and reference must match its manifest hash.
* [compare_models.py](../benchmarks/compare_models.py) uses the existing WAV reader, converter, Segmenter, detector, reconcile function and Clean Dictation engine. Run one provider process at a time. Use four requested inference threads, untouched detector settings and 550 ms endpoint silence. The Stage 5A historical timing used different thread settings. No prompt, model bias, context history or reference reaches inference.
* Direct submits the full clip. The segmented path feeds 20 ms blocks, flushes at file end and freezes each production request as start, exclusive end and optional left/right ownership cuts in original frames. The script asserts byte equality and reconstructs the PCM from those cuts. If a whole-file request is identical, reuse that deterministic result. The [summary](../benchmarks/provider_summary.py) checks that all runs share those exact cuts, source lengths and thread count. Thus frozen and production boundaries have one score, without a second redundant decode. The CLI omits GUI scheduling, transport and editor operations. Keep the original fixed segmentation for comparisons, including when word onsets are unavailable.
* Interleave groups in manifest order. Screen each Whisper precision with the first example per group plus the first annotated clip (eight samples, 115 words), then silence, noise, tone, short answer and noisy reading. This mixed screen tests feasibility. Group sizes of one are inadequate for ranking accuracy. Report the screen separately from corpus rates. A model that already takes several times the duration of its input cannot keep up with continuous delivery here. Restrict such models to diagnostics. Advance the faster F16 Whisper variants to punctuation and safety checks. Use the complete set for both Parakeets.
* WER uses the [frozen lexical scorer](recognition_benchmarks.md). The paired 95% intervals in delta_pp_ci95 are percentiles of 2,000 resamples of clip pairs with replacement, seed 51. Each draw uses summed candidate errors minus V2 errors divided by summed reference words, in percentage points. Clip clustering by speaker, repeated meetings and selection bias limit generalization. Empty references have no WER. The 12 punctuated clips alone support the main mark and case comparison. Use the Stage 3 aligned mark scorer, including internal apostrophes, plus Lab sentence boundaries. Contractions count exact aligned lexical matches on apostrophe-bearing targets. Names and the vocabulary stage reuse the existing literal Bertie and Nelly test. No private dictionary or learning is active.
* Use the independent worker sweep for speed. The V3 accuracy process was suspended twice to serialize screening. Its whole-run RTF and outlying individual times include suspension. Do not use those for performance claims. No OS page cache flush. Different worker processes start without a loaded context. A warm request reuses one context. CPU percentage divides process time by wall time, where 100% means one fully busy logical processor. The sweep samples Linux process ticks about every 100 ms. Very short requests can have noisy peaks. RSS counts resident pages, including shared mappings. Timings in seconds except where stated.
* All benchmark hypotheses stay in the external work directory. Aggregate output contains counts and timers. Benchmark text cleanup parses possible commands but never executes operations on a document. [Lab comparisons](recognition_lab.md#compare-installed-models) use sandbox editors and current Lab settings, including dictionary choices. For that comparison only, direct takes use common consecutive windows up to 30 seconds.

## Reproduce

Install [local models](model_installation.md) and [whisper.cpp](whisper_cpp.md). Run [public preparation](dataset_manifest.md#explicit-one-time-preparation) and the clips and speakers builders in [Stage 5A](real_world_benchmarks.md#reproduce-offline). Keep work set to the external fixture root. These examples require a Linux host with unprivileged network namespaces. The scripts use no physical input.

```sh
source .venv/bin/activate
umask 077
out=$(mktemp -d)
export STT_TEST_ALL_MODELS="${XDG_DATA_HOME:-$HOME/.local/share}/STT"
export STT_TEST_MODELS="$STT_TEST_ALL_MODELS/models/current"
export STT_TEST_WAV="${XDG_CACHE_HOME:-$HOME/.cache}/STT/fixtures/parakeet-v2-0.wav"
for platform in offscreen wayland; do
    QT_QPA_PLATFORM=$platform unshare -Urn python -m pytest -q
done
for m in distil-f16 turbo-f16 distil-q8_0 turbo-q8_0 distil-q5_0 turbo-q5_0; do
    unshare -Urn python benchmarks/compare_models.py "$work" "$m" "$out/$m.jsonl" --screen 8
done
for m in parakeet-v3 parakeet-v2; do
    unshare -Urn python benchmarks/compare_models.py "$work" "$m" "$out/$m.jsonl"
done
for m in distil-f16 turbo-f16; do
    unshare -Urn python benchmarks/compare_models.py "$work" "$m" "$out/$m-annotated.jsonl" --annotated
done
unshare -Urn python benchmarks/provider_summary.py "$work" "$out" > "$out/comparison-all"
unshare -Urn python benchmarks/endpoint_diagnostics.py "$work" > "$out/vad"
for m in parakeet-v2 parakeet-v3 distil-f16 turbo-f16; do
    unshare -Urn python benchmarks/provider_safety.py "$work/clips" "$m" > "$out/safety-$m"
done
unshare -Urn python benchmarks/provider_cpu.py "$STT_TEST_WAV" parakeet-v2 parakeet-v3 > "$out/cpu"
unshare -Urn python benchmarks/provider_cpu.py "$STT_TEST_WAV" distil-f16 turbo-f16 --cycles 1 --repeat 2 --threads 1 2 4 > "$out/cpu-whisper"
for m in parakeet-v2 parakeet-v3 distil-f16 turbo-f16; do
    STT_BENCH_MODEL=$m unshare -Urn ./benchmarks/pipewire.sh "$work/clips/1995-1836-0002.wav" > "$out/pipe-$m"
done
unshare -Urn python benchmarks/replay.py "$STT_TEST_WAV" 243 --model parakeet-v2 --threads 4 > "$out/replay-v2"
unshare -Urn python benchmarks/replay.py "$STT_TEST_WAV" 855 --model parakeet-v3 --threads 4 > "$out/replay-v3"
```

For a single private WAV, benchmarks/recognize.py accepts --model and the registry key. Its output contains text. Keep it local and redirect to a restricted file. The public summary intentionally requires exact sample membership.

### Additional verification

Run the Qt switching probe in an isolated configuration. It uses a disposable editor without a microphone. The two F16 time sweeps have only two repetitions because each request processes a full Whisper context. To merge numeric outputs with benchmarks/provider_export.py, name the summary comparison-all, the VAD output vad, and the sweep outputs cpu and cpu-whisper. Save each PipeWire stdout as pipe-MODEL, each replay as replay-v2 or replay-v3 and the switch probe as switch in the same external folder.

```sh
QT_QPA_PLATFORM=offscreen unshare -Urn python benchmarks/switch_models.py parakeet-v2 parakeet-v3 distil-q5_0 turbo-q5_0 > "$out/switch"
unshare -Urn python benchmarks/provider_export.py "$out" > "$out/metrics.json"
```
