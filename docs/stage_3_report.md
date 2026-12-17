# Stage 3 implementation and verification

Implemented in the existing STT workspace on December 15, 2026. The pinned CPU model, model distribution, capture path, document formats, draft recovery and launch paths remain in place. No new runtime packages or system Python changes were needed.

**Result.** Raw recognition matched the Stage 2 scores. The 12-clip punctuation result stayed at 66.7% by the original method and 75.6% F1 by the new method. The methods have different denominators. The application now supports explicit punctuation and conservative review. Automatic punctuation improvement in general speech remains unproven. Neither physical microphone was opened.

## What shipped

- The parent retains bounded PCM through detector buffering, inference and result acceptance. A failed child pauses capture and gets one automatic retry with the original session, next ID, held frames and overlap state. Repeated failure leaves speech in memory for **Retry speech** or Esc. Document guards, cancellation and closing protect the active manuscript. See [recovery](recognition.md) and [checkpoint ownership](architecture.md#worker-checkpoints).
- A Qt-independent [cleanup engine](text_cleanup.md) returns original and processed text, metadata, explanations, locations, suggestions, warnings, commands and requested operations. Clean Dictation automatically joins text, fixes whitespace and punctuation spacing, applies basic capitalization, removes isolated um/uh variants, erm and errr, and collapses narrow doubled articles. Broader expressions, ambiguous repeats and inferred questions are review candidates. Typography is opt-in.
- The toolbar provides Clean Dictation, Verbatim, Fiction and Custom. Settings include a [profile editor](dictation_profiles.md), filler entries, typography, individual command controls, searchable examples and a preview. The optional private reading test adds a profile choice, raw text, rule IDs and before/after WER and punctuation matches.
- The [command reference](spoken_commands.md) covers 32 formatting phrases including aliases, 12 editing requests and the literal escape. Formatting supports punctuation, quotations, brackets, line and paragraph breaks and next-word capitalization. Editing covers scratch, undo, redo, delete or select the last word, sentence or paragraph, copy everything, pause and stop. Editing requires a complete utterance and the prefix by default. The dispatcher cannot run arbitrary actions.
- Ctrl+Shift+R opens an optional review window for up to 100 entries. It compares raw, overlap-reconciled and inserted text. Users can revert independent changes, restore an eligible phrase or disable a rule. The GUI checks moving ranges, content and revisions. Manual conflicts fail closed. Ordinary insertion, restoration and deletion use Qt undo blocks.

## Verification

Fedora 44 KDE, Linux 7.3.4 x86-64, Intel Core Ultra 7 155U, Python 3.14.10, PySide6 6.12.1, NumPy 2.5.5, soxr 1.2.0, Sherpa-ONNX 2.0.4. The model loader verified local Parakeet TDT 0.6B V2 INT8 and Silero files. Public test-clean data was staged separately with the original archive MD5. Tests and inference ran with external networking disabled via `unshare -Urn`. No private recordings were used.

| Check | Result |
| --- | --- |
| Qt offscreen | 383 passed, 0 failed or skipped, 27.92 s |
| Native Wayland, 1.9× | 383 passed, 0 failed or skipped, 28.94 s |
| Real-model integration within each suite | Five cases including the original four and a mid-inference process kill |
| Ruff checks, formatting and pip check | Passed |
| Launch | Both `./run.sh` and the installed environment's `python -m stt` opened from outside the checkout on Wayland with temporary XDG locations, then were terminated |
| Layout | Offscreen light and dark at 660 × 480, 1.25×, including the new settings tabs and simulated active state |

These are the same tests across backends. All 79 previous tests remain unchanged. The official fixture produced two ordered IDs through the new forced crash test and “old portrait” appeared once. Deterministic worker protocol tests inject failures before, during and after inference before delivery, with an incomplete detector window. Other tests cover duplicate results, retries, cancellation, document replacement, forced overlap carry, overload, editing conflicts, Unicode offsets, undo, review, profile switching and bounded history. No unattended microphone capture was enabled.

## Quality

See [evaluation methods and category scores](cleanup_benchmarks.md) and [aggregate results](stage_3_metrics.json) for all paths, including the 366-case fixture, the 90 held-out text cases, synthetic speech and the independent punctuation references.

| Input | Observed result |
| --- | --- |
| 80 genuine clips, 40 speakers, 1,889 words | Direct 33 errors, 1.75% WER. Segmented 36, 1.91%. Every cleaned profile 36, 1.91%. The final stream repeat exercised only joining and capitalization. |
| 12 manually punctuated recordings, 104 words | Direct 0 lexical errors. Segmented and cleaned 1. Case rose from 101/103 (98.1%) to 102/103 (99.0%) in Clean and Fiction. |
| Punctuation precision / recall / F1 | Direct 72.7 / 72.7 / 72.7%. Segmented and cleaned 73.9 / 77.3 / 75.6%. Comma F1 was 40.0%. |
| Held-out text | 90/90 exact, 36/36 correct changed insertions, 0/51 unwanted changes and 0/70 false command activations. Against edited references, 61/297 raw word edits and 0/297 cleaned. |
| Fillers and accidental repetition | Held-out filler precision and recall both 6/6. Automatic repeat precision and recall both 3/3. Intentional repetition preserved 24/24 across both splits. |
| Safety and commands | 0/40 safety examples changed. 0 unintended destructive activations. 78/78 intended text commands matched, including 40 explicit formatting examples. |
| Synthetic speech with real inference | 3/5 intended command outcomes exact. No unwanted activation on three controls. Raw versus cleaned edited-reference errors 22 versus 10 over 29 words. |

The narrow text targets were met on the designated cases. There are too few independent changes or speech commands to claim the target percentages for general dictation. No edited reference was manufactured from a model transcript.

### Actual segmented results

| Source | Before | Clean Dictation |
| --- | --- | --- |
| Genuine test-clean | why should he not be as other men? | Why should he not be as other men? |
| Synthetic | Open quote, where are you going question mark close quote. | “Where are you going?” |
| Synthetic | The answer is no exclamation point. | The answer is no! |
| Synthetic | She looks at him calm and then turns away period. | She looks at him calm and then turns away. |
| Synthetic | Computer scratch mat. | Computer scratch mat. |

The last two demonstrate missed speech commands. “Calm” was a misrecognition of “comma”. “Scratch mat” was left as text. Synthetic “I had had enough” was recognized as “I can't have enough.” Cleanup left that recognition error untouched.

## Performance and stability

The published numbers and the rerun are separate comparisons. After the initial accelerated replay and accuracy runs, a fresh Stage 2 snapshot taken before editing was run in a temporary project environment using the same installed dependencies. The live order was Stage 3, Stage 2, Stage 3. Each used the private PipeWire harness, public clip 1995-1836-0002, temporary XDG locations and isolated virtual devices. Each delivered seven clips with zero lexical errors and only the planned input interruption. Warm medians cover four endpoints per run. Reported RSS sums resident pages across GUI and worker.

| Metric | Published Stage 2 | Stage 2 rerun | Stage 3 |
| --- | ---: | ---: | ---: |
| Wayland startup median, five processes | 285.4 ms | 450.0 ms | 481.6 ms |
| Idle GUI RSS | 163.1 MiB | 162.5 MiB | 163.4 MiB |
| Idle CPU, one core | 0.212% | 0.246% | 0.279% |
| Load 100,000 words | 20.86 ms | 38.84 ms | 36.96 ms |
| Typing p95, 200 keys in large file | 1.23 ms | 2.45 ms | 2.48 ms |
| Live model initialization | 1.924 s | 3.353 s | 3.255 / 3.347 s |
| Warm speech end to editor | 1.013 s | 1.374 s | 1.356 / 1.411 s |
| Live typing p95 | 1.21 ms | 1.94 ms | 2.01 / 2.26 ms |
| Loaded idle tree | 1,203.9 MiB | 1,207.6 MiB | 1,203.6 / 1,203.9 MiB |
| Sampled peak tree | 1,230.5 MiB | 1,234.4 MiB | 1,230.5 / 1,230.5 MiB |
| One-thread 12-clip direct RTF | 0.122 | 0.149 | 0.195 / 0.160 |
| One-thread 12-clip segmented RTF | 0.121 | 0.155 | 0.201 / 0.161 |

- Against the contemporaneous baseline, endpoint differences were −18 and +37 ms. Both fall within 50 ms. The original absolute latency was missed. Startup was 31.6 ms slower than the rerun. The slower machine-wide results and varying decode times prevent clean attribution. No CPU settings were changed. The final CLI streaming CPU ratio was 0.996 core. RTF excludes cleanup and scoring. Live typing covered 326 and 331 events in short drafts.
- The text-only timer processed 18,100 phrases. Median was 0.045 ms and p95 0.091 ms. Simulated delivery into a 100,000-word draft took 2.12 ms median and 8.34 ms p95 across 2,000 insertions. History stayed at 100. This measures synchronous GUI delivery, excluding repaint and recognition.
- Accelerated official-fixture replay with two threads completed 855 cycles in 814.2 s, representing 7,211.925 s (120.2 minutes including silence). It yielded 1,710 consecutive nonempty results, zero missing or duplicate IDs. Worker RSS was 1,107.4 MiB after one cycle, 1,162.25 at 346 s of audio and 1,162.60 at the end. Other benchmarks ran during parts of replay. This exercises the worker without live capture or editor insertion. A separate accelerated 30-minute recording stayed at 174.54 MiB at all six checkpoints.
- Reproduce with [Stage 2 commands](recognition_benchmarks.md) and the [cleanup commands](cleanup_benchmarks.md#reproduce). The real-time loopback used virtual sources and sinks only.

## Problems found and remaining work

Development found a dropped period before spoken paragraph breaks, inappropriate capitalization of dialogue tags, a second-pass apostrophe spacing error, duplicate repetition suggestions and low contrast after changing palettes. Fixes narrowed the rules and refreshed palette-dependent controls. A separate guard now prevents deletion of a previous paragraph when the current one is empty.

A restarted detector has reconstructed state and can choose a different endpoint. Whole-application failure still loses uncommitted audio. Long quoted passages, unusual abbreviations, ambiguous command references, multiple partial commands and delayed final syllables need broader testing. Automatic corrections avoid resolving general grammar and acoustic substitutions. Actual USB-C and built-in microphone acceptance remains open. Follow the [manual script](spoken_commands.md#manual-reading-test).

**Stage 4 readiness.** The policy, transformation records, guarded ranges and separate raw scoring provide a foundation for future vocabulary work. No learning, replacement dictionary, alternative engine or general grammar checker was introduced. Collect wider independent speech evidence and complete physical acceptance before relying on command recognition in regular writing.
