# Stage 5B.1 implementation and evaluation

**Recommendation: retain Parakeet TDT 0.6B V2 INT8, one CPU thread and 550 ms endpoint silence.** V3 is worth a personal conversational trial. The meeting gains are uncertain, reading regressed, and the same detector still misses short utterances. Both Whisper families ran locally, but all six configurations fell behind real time on this computer.

[Machine-readable measurements](stage_5b1_metrics.json) · [Protocol and reproduction](model_comparison.md) · [Segmentation audit](segmentation_diagnostics.md) · [Public sources](dataset_manifest.md)

## 1–5. Implementation and installed assets

All eight configurations installed and passed real inference with the official local fixture. The original V2 installation remained in place. The editor uses an isolated persistent worker per selected model. The model manager validates every bundle and changes the selection only after successful initialization. No runtime network checks or accounts. The provider, version, language and timing details are in the [provider contract](recognition_providers.md).

| Model | Precision | Installed bytes including Silero | Source and license |
|---|---|---:|---|
| Parakeet TDT 0.6B V2 | INT8 | 661,932,380 | NVIDIA via Sherpa, CC BY 4.0 |
| Parakeet TDT 0.6B V3 | INT8 | 672,251,245 | NVIDIA via Sherpa, CC BY 4.0 |
| Distil-Whisper Large V3.5 | F16 | 1,520,165,009 | distil-whisper GGML, MIT |
| Distil-Whisper Large V3.5 | Q8_0 | 818,949,809 | Local GGML conversion, MIT |
| Distil-Whisper Large V3.5 | Q5_0 | 538,463,729 | Local GGML conversion, MIT |
| Whisper Large V3 Turbo | F16 | 1,625,199,129 | OpenAI via ggerganov, MIT |
| Whisper Large V3 Turbo | Q8_0 | 874,831,929 | Local conversion matching published hash, MIT |
| Whisper Large V3 Turbo | Q5_0 | 574,685,049 | Local conversion matching published hash, MIT |

Sizes exclude manifests, temporary downloads and the optional native bridge. See [exact pins](../src/stt/recognition/models.py), [installation and attribution](model_installation.md) and [native build](whisper_cpp.md). The tested release uses GCC 16.2.1 and CMake 4.3.0. No added Python dependency. Initial attempts hit an outdated quantizer target name and a runtime version suffix. The actual target is whisper-quantize. The pinned tag reports 1.9.6-dev. Enabling the upstream LLAMAFILE CPU kernels reduced the first Distil F16 trial from 27.81 to 18.33 seconds on one 6.625 s sample. This was a build investigation with no replicated speedup claim. The six-configuration screen used the latter build throughout.

## 6–7. Verification environment

Fedora 44 KDE, Linux 7.3.4 x86-64, Core Ultra 7 155U, 14 logical CPUs, 30.9 GiB RAM (about 21 GiB available at a point during evaluation). Python 3.14.10 in the existing project environment, PySide6 6.12.1, NumPy 2.5.5, soxr 1.2.0, sherpa-onnx 2.0.4, whisper.cpp v1.9.6. All inference used CPU. Only explicit upstream research and asset preparation needed a network.

| Network-disabled check | Outcome |
|---|---|
| Qt offscreen | 564 passed in 271.55 s |
| Native Wayland | 564 passed in 280.97 s |
| Focused small-window checks at 1.5×, light and dark requests | 26 passed including both layouts |
| Wayland launcher and module, isolated XDG homes | Both stayed open through four-second smoke timeouts |
| Real models | All eight loaded and recognized the official fixture through the worker. A saved V2/V3 comparison passed with the working document untouched. |
| Failure paths | Existing recovery tests exposed a missing optional load statistic during simulated restart. Fixed and rerun without changing their assertions. |

These are the same tests on two backends. The suite retains the original 529. Mock providers, simulated capture, real inference, accelerated replay and real-time virtual audio measure different things. No physical microphone was activated.

## 8–9. Matched genuine speech

WER percentages. Each cell shows direct / common production segmentation / segmentation plus Clean Dictation. The fresh V2 run reproduced Stage 5A. The 610-file study, the 80 frozen readings and the 12 annotated readings have independent denominators. Their scores should not be pooled.

| Condition | Files | V2 | V3 | V3 minus V2 segmented WER, 95% interval in points |
|---|---:|---|---|---|
| Frozen readers | 80 | 1.75 / 1.91 / 1.91 | 2.17 / 2.38 / 2.38 | −0.18 to +1.28 |
| Additional clean | 180 | 2.13 / 2.57 / 2.57 | 2.49 / 2.98 / 2.98 | 0.00 to +0.82 |
| Difficult reading | 180 | 3.16 / 3.57 / 3.57 | 3.57 / 3.77 / 3.77 | −0.41 to +0.78 |
| AMI headset | 80 | 18.40 / 26.65 / 27.59 | 17.22 / 25.47 / 26.42 | −5.61 to +2.44 |
| AMI distant | 80 | 36.96 / 54.42 / 54.42 | 34.92 / 54.42 / 54.42 | −5.08 to +6.62 |
| MINDS en-AU | 30 | 13.52 / 15.56 / 13.01 | 15.82 / 17.09 / 13.01 | −0.78 to +3.46 |
| MINDS en-GB | 30 | 32.59 / 36.42 / 35.46 | 34.82 / 36.10 / 32.59 | −6.04 to +3.72 |
| MINDS en-US | 30 | 21.96 / 26.52 / 26.09 | 25.43 / 28.26 / 27.17 | 0.00 to +3.52 |

In 62 headset clips under three seconds, segmented WER was 41.75% V2 and 39.18% V3. On 65 short distant clips it rose from 65.71% to 70.00%. MINDS provides short individual 8 kHz requests, with noisy transcripts and constrained subject matter. Neither corpus measures sustained spontaneous single-speaker dictation directly. Clip bootstrap intervals ignore speaker clustering. There is no compelling conversational winner.

### Precision screen

Same eight direct speech clips, 115 words, four requested threads, no prompts. WER below is a feasibility screen with one example per condition. The direct / segmented counts use the same references. Times include real inference on short clips with the default Whisper audio context. Peak RSS covers the benchmark process through those clips. The first Parakeet V3 load included other setup activity. Use the dedicated sweep below for latency.

| Model | Direct / segmented errors | Load s | Median / p95 s | RTF | Mean CPU | Peak MiB |
|---|---:|---:|---|---:|---:|---:|
| V2 INT8 | 12 / 9 | 1.87 | .52 / .69 | .071 | 806% | 1297 |
| V3 INT8 | 9 / 8 | 3.59 | .60 / .83 | .081 | 814% | 1283 |
| Distil F16 | 11 / 10 | 2.69 | 16.49 / 18.26 | 2.657 | 383% | 1682 |
| Distil Q8_0 | 11 / 10 | 1.91 | 24.00 / 24.30 | 3.794 | 322% | 1022 |
| Distil Q5_0 | 9 / 9 | 1.19 | 30.21 / 31.05 | 4.785 | 329% | 755 |
| Turbo F16 | 12 / 11 | 3.38 | 16.25 / 17.20 | 2.566 | 383% | 1803 |
| Turbo Q8_0 | 12 / 11 | 1.94 | 24.09 / 24.39 | 3.809 | 324% | 1095 |
| Turbo Q5_0 | 12 / 11 | 1.22 | 30.60 / 31.89 | 4.819 | 326% | 809 |

The two F16 Whisper models made zero direct errors on the first clean and difficult clips, two on the one-word headset clip and one on the distant clip. Their first Australian / British / US request error counts were 0 / 0 / 7 for Distil and 0 / 2 / 7 for Turbo. A single difficult US clip supplies most errors. No precision passed the continuous CPU throughput screen. The six Whisper configurations did not advance to the 610-file run or long replay. The two faster F16 configurations advanced to diagnostic comparisons. There is no evidence here of a general Q5 accuracy benefit.

## 10–11. Punctuation, case and names

Only the frozen 12 manually annotated files (104 words, 22 marks) support this table. Percentages are alignment-aware. The four mark columns show segmented precision / recall. No system predicted an exclamation mark, so precision is undefined and recall zero on one example.

| Model | Mark F1 direct / segmented / clean | Period | Comma | Question | Exclamation | Segmented sentence F1 | Exact case, segmented → clean |
|---|---|---|---|---|---|---:|---|
| V2 | 72.7 / 75.6 / 75.6 | 88.9 / 100 | 37.5 / 42.9 | 100 / 100 | — / 0 | 92.9 | 101/103 → 102/103 |
| V3 | 81.8 / 75.6 / 75.6 | 70 / 87.5 | 62.5 / 71.4 | 100 / 80 | — / 0 | 85.7 | 100/104 → 102/104 |
| Distil F16 | 69.1 / 66.7 / 66.7 | 66.7 / 75 | 80 / 57.1 | 100 / 100 | — / 0 | 78.6 | 98/101 → 99/101 |
| Turbo F16 | 70.4 / 63.8 / 63.8 | 55.6 / 62.5 | 100 / 57.1 | 100 / 100 | — / 0 | 78.6 | 99/103 → 101/103 |

V2 again matched 16/24 legacy sites (66.7%). The Whisper models each added six unreferenced segmented quote marks. The punctuation target reflects editorial choices. On the five short questions, segmented lexical errors were 1, 0, 0 and 0 respectively. Total segmented errors over the 12 clips were 1, 0, 3 and 1. All four matched the one annotated apostrophe and contraction, and both names (Bertie and Nelly) before and after the fixed vocabulary stage. No dictionary benefit can be established from two already correct names.

Examples from identical [LibriSpeech fixtures](../benchmarks/fixtures.py), with permission under CC BY 4.0. See [source credits](dataset_manifest.md).

| ID | Reference | Segmented comparison |
|---|---|---|
| 4507-16021-0004 | What is slang? | V3 ended with a period. V2 and both Whisper models kept the question mark. |
| 1089-134691-0018 | Again, again! | V2 produced “Again. Again”, V3 “Again. again”, Distil “Again. Again,” and Turbo “Again. Again.” |
| 237-134500-0020 | Yes, don't you? | V2, V3 and Turbo matched. Distil preserved the words and added quotation marks. |
| 700 ms excerpt from that clip | Yes. | V2 produced “Yeah.” and V3 “Yes, I think.” Turbo F16 matched lexically after segmentation. |

## 12. Segmentation

The [diagnostic breakdown](segmentation_diagnostics.md) explains the AMI WER gaps. With V2, complete detector rejection explained 19/35 added headset edits and 31/77 added distant edits. Start-only trims accounted for a further 10 and 31. Both subsets had 26 no-request clips and no forced splits. Alternative detector settings admitted some previously rejected clips. They were diagnostic only. Preserve the 550 ms baseline.

## 13. Non-speech and recognition safety

[Safety checks](../benchmarks/provider_safety.py) combined five-second silence, seeded noise and a 440 Hz tone with synthetic three-second fan, air-conditioning and keystroke proxies. These are synthetic signals, without calibrated room acoustics. No licensed background music fixture was available in the suite.

| Model | Empty direct results / 6 | Direct lexical insertions | Words on digital silence | Segmented requests / 6 |
|---|---:|---:|---:|---:|
| V2 | 6 | 0 | 0 | 0 |
| V3 | 6 | 0 | 0 | 0 |
| Distil F16 | 0 | 7 | 1 | 0 |
| Turbo F16 | 0 | 4 | 2 | 0 |

Turbo also produced nonempty, zero-word output on four controls. Counting only lexical insertions would miss this. A period, question mark or exclamation occurred once across Distil controls and six times across Turbo controls. These are terminal mark counts and cannot establish complete hallucinated sentences. Production segmentation produced empty output throughout. Q8 and Q5 repeated their respective family's direct lexical insertion counts on the three shared silence/noise/tone controls. A separate direct suppress_nst run on those three controls and two genuine clips left lexical error counts unchanged for both F16 models. Keep production decoding unchanged.

On the eight-word 1995-1836-0002 speech sample, the hard-clipped and abruptly ended variants yielded zero lexical errors in both paths for all four models. With added 10 dB white noise segmented errors were 2 / 2 / 1 / 2 in table order. With a 900 ms midpoint pause they were 2 / 3 / 2 / 1. No repeated adjacent trigram, false parsed command or non-ASCII letter appeared in these safety trials. Commands were parsed as data only. The V3 corpus scan also found no non-ASCII letters in either path. This cannot rule out a switch to another Latin-script language. No language was inferred from characters alone.

## 14–16. Latency, CPU and memory

The official 7.435 s example ran five times per new worker, two workers per setting with reversed model order on the second cycle. Load includes bundle validation, ASR and detector startup. First is mean first direct decode after load. Median and p95 use all ten requests. RSS is mean idle after loading / maximum high-water mark. CPU is mean across the two workers / largest approximately 100 ms sample. Process creation and shutdown are reported separately in JSON. File caches were warm or uncontrolled.

| Model | Threads requested | Load / first s | Median / p95 s | RTF | CPU % mean / peak | RSS MiB idle / peak |
|---|---:|---|---|---:|---|---|
| V2 | 1 | 1.82 / .89 | .892 / .907 | .12 | 100 / 109 | 1042 / 1188 |
| V2 | 2 | 1.86 / .56 | .649 / .718 | .09 | 333 / 409 | 1042 / 1187 |
| V2 | 4 | 1.93 / .54 | .576 / .681 | .08 | 843 / 1005 | 1069 / 1212 |
| V2 | 6 | 2.26 / .79 | .799 / .852 | .10 | 1129 / 1401 | 1047 / 1201 |
| V3 | 1 | 1.80 / .85 | .843 / .861 | .11 | 100 / 109 | 1117 / 1269 |
| V3 | 2 | 1.74 / .61 | .630 / .692 | .08 | 338 / 409 | 1065 / 1210 |
| V3 | 4 | 1.85 / .48 | .502 / .611 | .07 | 910 / 1004 | 1070 / 1220 |
| V3 | 6 | 1.86 / .66 | .680 / .730 | .09 | 1208 / 1396 | 1073 / 1221 |

The requested Sherpa thread setting is not a process-wide cap. The four-thread setting gave the fastest medians here, consuming substantially more CPU. Six threads slowed both recognizers. On this host, one requested thread already has enough headroom and uses about one core. Energy draw was not measured.

The F16 thread probe used one fresh process and two requests per setting on the same fixture. Tail estimates here are descriptive only. Baseline and quantized screening results remain separate.

| Model | Threads | Load / first s | Median / p95 s | RTF | CPU % mean / peak | RSS MiB idle / peak |
|---|---:|---|---|---:|---|---|
| Distil F16 | 1 | 2.73 / 40.14 | 39.67 / 40.10 | 5.34 | 99 / 109 | 1574 / 1675 |
| Distil F16 | 2 | 2.74 / 21.72 | 21.15 / 21.66 | 2.85 | 194 / 209 | 1574 / 1675 |
| Distil F16 | 4 | 2.85 / 16.22 | 16.38 / 16.53 | 2.20 | 383 / 408 | 1574 / 1675 |
| Turbo F16 | 1 | 2.98 / 30.10 | 30.83 / 31.48 | 4.15 | 100 / 109 | 1694 / 1795 |
| Turbo F16 | 2 | 2.96 / 21.48 | 20.90 / 21.42 | 2.81 | 194 / 209 | 1694 / 1795 |
| Turbo F16 | 4 | 2.95 / 16.15 | 16.40 / 16.63 | 2.21 | 382 / 408 | 1694 / 1796 |

### Real-time virtual transport

The isolated PipeWire harness requested four threads. Each test used seven deliveries of the same short question, including a simulated source removal. The warm endpoint estimate uses four deliveries, from player launch plus the last source crossing above 2% of peak to editor insertion. Typing latency measures injected key events while processing. Process-tree RSS adds the GUI and worker, so shared pages can count twice.

| Model | First delivery s | Warm endpoint median s | Key p95 ms | Loaded / peak tree MiB | Maximum queued s |
|---|---:|---:|---:|---|---:|
| V2 | 2.96 | .846 | 1.27 | 1228 / 1255 | 1.90 |
| V3 | 2.89 | .821 | 1.30 | 1239 / 1266 | 1.80 |
| Distil F16 | 18.86 | 16.254 | 6.59 | 1809 / 1813 | 15.93 |
| Turbo F16 | 18.18 | 16.668 | 6.65 | 1929 / 1933 | 16.82 |

All four completed seven deliveries with zero lexical errors, device removal and explicit resume. The harness waited for each recognition before sending the next utterance. Whisper accumulated long queues even though most of the audio after each question was silence. The trial did not simulate a sustained speaking rate.

## 17–18. Stability and switching

The [accelerated replay](../benchmarks/replay.py) repeatedly submitted the official 7.435 s example, followed each time by one second of silence. The harness waited for each one-second-or-shorter submission to be acknowledged. It checked every expected ID, nonempty output, the same count per cycle, final acknowledgement and clean worker exit.

| Model | Cycles | Source / total minutes | Wall s | Segments | Sampled RSS MiB, cycle 21 → end | Decode CPU s |
|---|---:|---|---:|---:|---|---:|
| V2 | 243 | 30.11 / 34.16 | 178.57 | 486 | 1171.02 → 1171.57 | 1632.77 |
| V3 | 855 | 105.95 / 120.20 | 577.62 | 1710 | 1169.46 → 1170.54 | 5307.76 |

No missing, duplicate, out-of-order or empty segment and no worker failure in either run. Final counts were two per cycle. This stop-and-wait protocol bounds backlog to one request by design. It demonstrates delivery of the terminal phrase without verifying every final word. The 610-file runs also exercised one loaded context over varied material. Neither replay estimates two hours of live microphone reliability. Cancellation, stale messages, restart and editor isolation have deterministic regression coverage. There was no long-duration cancellation stress run on real Whisper audio.

The [Qt switching probe](../benchmarks/switch_models.py) cycled V2 → V3 → Distil Q5_0 → Turbo Q5_0 three times. All 12 loads succeeded and every previous PID had exited. Median request-to-ready times including prior release were 3.93, 3.70, 1.48 and 1.45 s respectively. The first V2 load started unloaded. GUI RSS was 90.76 MiB after the first load and 90.82 after the last. All document checks passed. Separate graceful worker shutdown took approximately .11–.16 s on Parakeet and .21–.26 s on F16 Whisper. Production cancellation can terminate a process immediately.

## 19. Recognition Lab

[Compare models on one saved recording](recognition_lab.md#compare-installed-models) is explicitly opt-in and sequential. The Lab preserves the stored source and production selection. The comparison includes precision, WER, CER, mark F1, case, preferred terms, wall time, real-time factor, worker peak RSS and CPU. The user can inspect aligned word, insertion, omission, case and mark differences by stage. The first selected model is the comparison baseline. The table is temporary. Saved results retain model identity. No audio, reference or vocabulary leaves the computer.

## 20–23. Decisions, regressions and readiness

| Use | Recommendation |
|---|---|
| Clean English or overall dictation | Keep V2. It produced fewer edits in all three reading sets and has proven offline continuity. |
| Conversation | Trial V3 against V2 on saved personal audio. V3 had a small headset advantage but distant segmented WER tied and some telephone conditions regressed. |
| Punctuation | Keep V2 for segmented dictation. V3 led direct F1 but lost a question mark after segmentation. Both have weak comma recall. |
| Smallest measured footprint | Distil Q5_0 for offline experiments where long waits are acceptable. V2 remains the practical lightweight live choice on this CPU. |
| Low-power CPU | Start with V2, one thread. Validate on the target machine. No power meter or second machine was available. |
| Future vocabulary study | Keep V2 as control and V3 as challenger. Include rare, ambiguous and previously unseen names. Existing name samples show no difference. |

All original tests passed. No observed V2 accuracy regression, release change, automatic model switch or production segmentation change. The native Whisper library is optional and must be built separately. The measured Whisper latency, direct hallucinations, absence of verified word onsets for overlap cuts and automatic language handling in V3 limit deployment. There was no trustworthy manual correction count, representative long personal speech, calibrated room noise, licensed music or physical microphone acceptance. WER measures edits against a reference, not user correction effort. This is evidence from one CPU. Do not infer Intel versus AMD rankings or lower-powered system results.

Stage 5B.2 can reuse the registry, saved-audio workflow and scoring protocol. Qwen3-ASR remains unimplemented. Stage 5B.3 should prioritize missed short speech and left context before changing the endpoint. Re-evaluate on independent speakers and separately measure unintended activations before recommending new defaults.
