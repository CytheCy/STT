# Stage 5A completion report

**Decision.** The Lab and frozen CPU baseline are ready for controlled Stage 5B comparisons. Keep Parakeet V2 INT8, the verified Silero distribution, one CPU inference thread and 550 ms endpoint silence. Physical microphone acceptance and representative personal dictation remain open. Short conversational speech is the most important failure case uncovered.

## 1–2. Delivered workflow and reading material

Tools → Recognition Lab opens a separate native Qt dialog. The [Lab guide](recognition_lab.md) covers the nine sections, profile and dictionary selection, stage comparison, manual review, error navigation, sessions and exports. The [architecture](architecture.md#stage-5a-evaluation) describes isolation. The main recorder and editor retain their existing roles. No alternate provider, new runtime dependency, remote inference, model pin or production default change was introduced.

The [original collection](../src/stt/lab/passages.py) contains 24 English passages of 100–105 whitespace-delimited words each. It includes everyday narration, dialogue, present and past fiction, technical and workplace subjects, science fiction, names, measurements, dates, lists, quotation, repetition, hesitation and spoken punctuation. Fictional names and common-word contrasts live only in fixtures. Users can supply UTF-8 or Markdown references. Reading quality on those new passages still requires speakers.

## 3. Verification

Fedora 44 KDE, Linux 7.3.4, Core Ultra 7 155U, 14 logical CPUs, Python 3.14.10, PySide6 6.12.1, NumPy 2.5.5, soxr 1.2.0, Sherpa-ONNX 2.0.4, project virtual environment. All inference used CPU. Fixture preparation was explicitly online. Real-model tests and benchmarks used unprivileged network namespaces without external interfaces.

| Final check | Result |
|---|---|
| Offscreen | 529 passed, 47.85 s |
| Native Wayland | 529 passed, 59.90 s |
| Prior suite | All 453 retained, 76 additional cases |
| Launch | Both launch paths stayed open during three-second Wayland smoke runs in isolated XDG directories, terminated by timeout |
| Layout | Offscreen 660 × 480 at 1.25× with light and dark scheme requests, minimum size hint 532 × 340 in the initial layout check. Native Wayland performance test reported 1.9×. |
| Static | Ruff lint and formatting checks, pip check and whitespace checks passed |

The [new tests](../tests/test_lab.py) cover alignment, metrics, editor isolation, all command cases, active dictionary combinations, manual review, guided pause, error recovery, disconnection, consent reset, storage validation, paging, exports, repeatable signal variations and real worker replay. The official WAV triggered live-path production conversion via an injected test device and was recognized through all four stages. The saved replay matched the first transcripts. This integration assertion uses the official closing phrase. No independent full transcript exists for that WAV, so it is excluded from corpus WER.

```sh
source .venv/bin/activate
export STT_TEST_MODELS="${XDG_DATA_HOME:-$HOME/.local/share}/STT/models/current"
export STT_TEST_WAV="${XDG_CACHE_HOME:-$HOME/.cache}/STT/fixtures/parakeet-v2-0.wav"
QT_QPA_PLATFORM=offscreen unshare -Urn python -m pytest -q
QT_QPA_PLATFORM=wayland unshare -Urn python -m pytest -q
QT_QPA_PLATFORM=wayland unshare -Urn python benchmarks/measure.py
QT_QPA_PLATFORM=offscreen unshare -Urn python benchmarks/editor_cleanup.py
```

Use the official archive path if the local fixture is uncached. See [reproduction commands](real_world_benchmarks.md#reproduce-offline) for the speech, command, vocabulary and PipeWire checks.

## 4–7. Measured recognition and provenance

The unchanged 80-clip, 40-speaker LibriSpeech selection reproduced Stage 4. Direct recognition made 33 errors in 1,889 words (1.75%). Segmented and Clean Dictation each made 36 (1.91%). On 12 separately punctuated clips, direct had 0/104 errors and segmented and cleaned each had 1/104. These are accelerated CLI tests.

[Public measurement tables](real_world_benchmarks.md) report direct, segmented and cleaned results, durations, empty text, short and long speech, and perturbations. The [manifest](dataset_manifest.md) documents three CC BY 4.0 sources, exact sample IDs, revisions, changes and checksums. [Aggregate data](stage_5a_public.json) preserves edit counts. No benchmark transcripts or WAVs are committed.

| New condition | Files | Direct WER | Segmented WER |
|---|---:|---:|---:|
| LibriSpeech clean | 180 | 2.13% | 2.57% |
| LibriSpeech other | 180 | 3.16% | 3.57% |
| AMI headset meetings | 80 | 18.40% | 26.65% |
| AMI distant meetings | 80 | 36.96% | 54.42% |
| MINDS Australian English | 30 | 13.52% | 15.56% |
| MINDS British English | 30 | 32.59% | 36.42% |
| MINDS US English | 30 | 21.96% | 26.52% |

610 distinct WAVs do not imply 610 independent utterances or speakers. The meeting conditions can overlap. Regional subsets differ in content and reference quality. The viewer's float WAVs failed initial parsing. Explicit PCM conversion resolved the failure. There is no cross-dataset average.

## 8–10. Vocabulary, punctuation, cleanup and commands

- The frozen text matcher again corrected all 132 intended held-out cases and changed none of 84 negatives. One false change persisted in development. In real speech the two annotated LibriSpeech names were already correct. In a separate real-time virtual run one approved spelling was applied to each of seven deliveries.
- [Eight synthetic recordings](../benchmarks/lab_vocabulary.py) used broad automatic rules for Crem and Blue_Book. Preferred hits rose from 0/4 with cleanup only to 2/4 with either dictionary and 4/4 with both. The same rules changed 0, 2, 2 and 4 of four ordinary negatives respectively. Each configuration had 8 errors over 35 words. Corrected names alone overstate utility. Use Suggest or context for collisions.
- On the 12 manually punctuated clips, direct matched 16 of 22 predicted and 22 reference marks (72.73% F1). Segmented and Clean matched 17 of 23 predicted and 22 reference marks (73.91% precision, 77.27% recall, 75.56% F1). Legacy segmented punctuation was 16/24. These use the frozen mark scorer. The Lab additionally handles brackets and dashes. Editorial choices constrain both.
- The frozen cleanup test achieved 90/90 held-out text outcomes including 20/20 command outcomes. No unintended activation on 70 negatives. Cleanup increased headset reference errors from 113 to 117. Removing a spoken hesitation can be appropriate editing and a verbatim scoring error.
- All 47 exact command and ordinary-language controls passed as text. With eSpeak NG US English at 155 words per minute and actual segmented Parakeet, 40/47 spoken prompts matched lexically, 40/47 had the intended parsed command sequence and 36/47 passed the strict execution check. No unintended activation was observed. Execution misses included colon, em dash, six closing delimiter variants, all caps next word, scratch that and redo that. Transport and clipboard were simulated inside the Lab. Synthetic speech is inadequate evidence for real user command safety or accuracy.

## 11–13. Segmentation and timing

On each 80-file meeting subset, 26 inputs yielded no recognition request, and one additional input produced empty recognized text. Filtering or segment confirmation can lose very short events. Recognition and reference uncertainty remain for other errors. No threshold was tuned on these held-out clips.

The accelerated endpoint sweep used the same 12 frozen read clips with two seconds of appended silence and a fresh detector per clip. Initial and final aligned word deletions and adjacent duplicate insertions were zero at every setting. A final mark is an exact last-character match. Extra requests beyond one per clip are a fragmentation proxy. The added silence changes terminal behavior compared with immediate flush, explaining why the 550 ms sweep and frozen benchmark can differ.

The live sweep used a separate private PipeWire input. The end of 1995-1836-0002 was independently marked at 2.10 s using 20 ms source amplitude windows before the sweep. The peak fell from 561 integer units at 2.08 s to 81 at 2.10 s and 3 at 2.14 s. This is an approximate speech boundary. Each setting had three warm deliveries with one request, no lexical errors and correct final punctuation in all three. Live milliseconds run from pacat launch plus that annotation to editor commit. Tail quantiles are descriptive with only three observations.

| Silence ms | Accelerated errors / 104 | Requests / extra | Final mark / 12 | Live median ms | p90 | p95 | Max |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 300 | 2 | 15 / 3 | 11 | 1102 | 1123 | 1126 | 1129 |
| 400 | 0 | 14 / 2 | 9 | 1197 | 1217 | 1220 | 1222 |
| 500 | 0 | 14 / 2 | 10 | 1332 | 1346 | 1348 | 1349 |
| 550 | 0 | 14 / 2 | 11 | 1376 | 1446 | 1455 | 1464 |
| 650 | 0 | 14 / 2 | 10 | 1507 | 1516 | 1517 | 1518 |
| 800 | 0 | 13 / 1 | 9 | 1574 | 1619 | 1625 | 1631 |

The [timing data](stage_5a_metrics.json) include accelerated offsets relative to source **file end**, which includes varying silence. Those offsets and decode times cannot substitute for physical endpoint latency. The accelerated run shared CPU with other evaluations. Negative offsets are possible before the padded tail.

### Monotonic timing breakdown in milliseconds

Default virtual run without vocabulary, seven deliveries including cold start, pause, source removal and explicit stop. The capture proxy row instead uses all 18 annotated sweep deliveries. Values overlap in time and must not be added.

| Stage | n | Median | p90 | p95 | Max |
|---|---:|---:|---:|---:|---:|
| Virtual transport to final active block receipt, estimated | 18 | 51.05 | 62.66 | 65.77 | 66.97 |
| Qt receipt to conversion worker | 2082 | 2.23 | 12.36 | 13.01 | 29.00 |
| Conversion | 2082 | .93 | 12.69 | 13.37 | 36.24 |
| Oldest queued PCM to send preparation | 633 | 11.21 | 24.43 | 24.89 | 3574.33 |
| Request pipe | 7 | .260 | .350 | .366 | .382 |
| Accumulated VAD and segmentation | 7 | 88.35 | 92.41 | 93.89 | 95.36 |
| Last active frame to endpoint, estimated | 7 | 591.19 | 612.50 | 612.50 | 612.50 |
| Detector yield to inference submission | 7 | .061 | .074 | .078 | .081 |
| Inference | 7 | 649.52 | 693.74 | 694.44 | 695.13 |
| Reconciliation | 7 | .003 | .006 | .007 | .007 |
| Worker delivery to GUI | 7 | 5.64 | 8.16 | 9.07 | 9.99 |
| Cleanup | 7 | .528 | 3.327 | 5.138 | 6.948 |
| Vocabulary bypass check | 7 | .077 | .088 | .094 | .100 |
| Editor insertion | 7 | .357 | .466 | .510 | .554 |
| Last active block receipt to commit | 7 | 1301 | 1660 | 1898 | 2136 |
| Vocabulary with 10,000 entries, separate run | 7 | .485 | .956 | 1.063 | 1.170 |

The live activity proxy uses 2% of fixture peak. The Lab uses a fixed 0.01 full-scale threshold for unknown inputs. This can detect noise or miss quiet consonants. Block receipt includes transport and buffering uncertainty. Physical ADC delay is unknown. The FIFO maximum includes model startup. VAD processing overlaps capture. Editor processing alone is far too small here to explain the historical shift from about 1.01 s in Stage 2 to 1.36–1.41 s in Stage 3. The present inference and silence waits dominate. Historical machine load, worker timing and transport cannot be reconstructed, so the original regression remains unattributed.

## 14–15. Noise and performance regression

Over two read recordings (26 words), additive noise at 20, 10, 5 and 0 dB produced 0, 2, 3 and 5 segmented errors respectively. Cutting the end produced one. A 900 ms midpoint pause produced two. Rate, channel, gain and moderate clipping checks produced no errors on these two examples. Silence, noise alone and tone yielded no words. See [conditions](real_world_benchmarks.md#controlled-audio-conditions) for direct scores, seeds and caveats.

| Measure | Baseline | Stage 5A |
|---|---:|---:|
| Wayland startup median of five fresh processes | 513.8 ms | 533.8 ms |
| Idle GUI RSS | 153.8 MiB | 153.7 MiB |
| Idle CPU | .295% | .258% |
| Typing median / p95, 100k-word document | 1.70 / 2.96 ms | 1.66 / 2.55 ms |
| 1,800 s synthetic spool wall time | 7.8 s | 8.9 s |
| Direct / stream RTF, frozen 80 | .238 / .255 | .259 / .265 |
| Cleanup median / p95 over 18,100 text phrases | .040 / .088 ms | .047 / .096 ms |
| Simulated editor median / p95 | 2.77 / 5.53 ms | 2.11 / 3.79 ms |
| Warm virtual endpoint median, empty / active | 1.383 / 1.398 s | 1.385 / 1.356 s |

The first five baselines used the original Git revision 322b7de via a separate source snapshot and the same environment. Remaining baselines are from Stage 4. Startup increased by 20 ms in this sample and spooling took longer. Short sequential runs and concurrent CPU load during accelerated recognition limit attribution. The Lab is lazy. Ordinary startup reads no benchmark assets or sessions.

The private virtual run used the original 2%-of-peak endpoint convention for comparison, four warm samples per configuration. Idle, loaded and peak GUI plus child RSS were 129.2, 1188.0 and 1214.9 MiB empty, and 147.3, 1223.1 and 1227.1 MiB with vocabulary. Shared pages can count twice. Model initialization took 3.45 and 3.24 s. Active typing p95 was 2.03 ms over 324 events and 2.19 ms over 317 events. Both runs delivered seven phrases with zero raw word errors. The instrumented benchmark includes timing collection overhead.

## 16–20. Acceptance and next stage

- **Physical microphones remain untested.** The private PipeWire guide completed nine timed steps and eight pauses with 1,115,647 normalized frames, zero reported interruptions, zero conversion frame difference and no incomplete frame bytes. The virtual background was exact digital silence, so SNR was correctly withheld. Repeated public speech differed from the guide text intentionally. Only transport was evaluated. The separate private loopback simulated device removal, resume and playback. Follow the [physical checklist](microphone_validation.md) with consent.
- **Recommended settings.** Retain 550 ms, one thread, current sensitivity, minimum duration, padding and overlap. Compare shorter waits on development audio including hesitations and short utterances. The fastest setting increased errors and requests. Use Suggest for common-word conflicts.
- **Stage 5B protocol.** Freeze file hashes, references, selection, pause markers and scorer versions. Split future development and evaluation by speaker. Test each provider on the same CPU, same PCM and same thread budget. Alternate run order, warm separately, report cold load and repeat warm latency. Compare direct and shared segmentation first, then provider-specific segmentation separately. Reuse fixed profiles and dictionary snapshots. Keep raw, reconciled, cleaned and personalized outputs. Report per-condition paired deltas and speaker-level uncertainty. Evaluate microphone transport and command safety independently. Never pass answers to a recognizer.
- **Limitations.** Public row order is a convenience sample. The eight synthetic vocabulary examples and generated commands are stress tests. No personal accuracy estimate or acoustic calibration follows. Extended direct windows can split words. Manual classification is approximate. Storage is plaintext. Historical sustained typing limits for a huge single paragraph remain. A saved configuration records dictionary selection, not an embedded dictionary snapshot. Preserve the matching portable profile separately for longitudinal comparisons.
- **Readiness.** Proceed with controlled Stage 5B research. Keep production unchanged until a broader, independently validated comparison supports a change.
