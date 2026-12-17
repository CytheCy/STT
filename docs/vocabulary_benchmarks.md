# Stage 4 vocabulary measurements

December 16, 2026, Fedora 44 KDE, Intel Core Ultra 7 155U, Python 3.14.10, PySide6 6.12.1, Sherpa-ONNX 2.0.4. CPU only. Recognition used the existing verified Parakeet V2 INT8 and Silero files. External network interfaces were isolated with unshare. The public test-clean archive was downloaded separately and its documented MD5 verified before running offline.

## Frozen text corpus

[vocabulary_cases.jsonl](../benchmarks/vocabulary_cases.jsonl) was frozen before matching implementation. SHA-256 is `fe329ff3e66ba5d233ac34b6d2276131f79d6584197a7999594dcf410b205a9c`. The [generator](../benchmarks/vocabulary_cases.py) combines 80 terms with sentence templates and targeted negatives. The 964 distinct inputs have split, category, input, expected surface and optional suggestion target. A vertical bar marks a segment boundary. A stable SHA-256 bucket of input assigns training, development and held-out rows. No model was trained. Authorship, names and sentence templates overlap across splits. Treat the corpus as regression data. The held-out results are too small and correlated to establish population precision.

[Text evaluation](../benchmarks/vocabulary_eval.py) uses one labeled opportunity per case, bypasses protected spans and commands and simulates loss of earlier eligibility on edits. Replacement precision divides correct changed sentences by all changed sentences. Recall divides them by sentences requiring a change. The false rate divides changed negatives by all unchanged targets. Subcategories include only cases in that label, so the multiword row excludes cross-segment examples. WER uses the existing case-insensitive lexical scorer. Surface errors include spelling and capitalization.

| Measure | Training | Development | Held out |
| --- | ---: | ---: | ---: |
| Sentences | 208 | 540 | 216 |
| Correct / applied / expected automatic | 120/120/120 | 342/343/342 | 132/132/132 |
| False changes / negatives | 0/88 | 1/198 | 0/84 |
| Single-form correct / applied / expected | 2/2/2 | 8/8/8 | 2/2/2 |
| Multiword correct / applied / expected | 95/95/95 | 258/258/258 | 115/115/115 |
| Context correct / applied / expected | 10/10/10 | 20/20/20 | 6/6/6 |
| Protected text preserved | 13/13 | 34/34 | 19/19 |
| Ties flagged and preserved | 4/4 | 6/6 | 2/2 |
| Cross-segment target | 13/13 | 56/56 | 9/9 |
| Edited boundary preserved | 4/4 | 8/8 | 0/0 |
| Approximate correct / offered / expected | 12/12/13 | 28/28/29 | 4/4/6 |
| Original → final word edits / words | 230 → 0 / 768 | 657 → 0 / 1,995 | 260 → 0 / 788 |

Held-out automatic precision and recall were each 100% on 132 labeled corrections. Exact whole-sentence terminology accuracy on those cases rose from 0/132 to 132/132 by construction. Held-out text WER fell from 32.99% to 0%. Counting one manual edit per incorrect sentence gives 167.5 → 0 per 1,000 edited reference words. Approximate rows expect preservation in the automatic output. Their separate hints had 100% precision and 66.7% recall on 26 held-out rows with six requested offers. Across 120 approximate cases, 44 of 48 wanted offers were produced and all 44 were labeled correct. Suggestion-only operation remains appropriate.

Across all splits, automatic precision was 594/595 and recall 594/594. The one false change among 370 negatives capitalized “thrive” in “We listed thrive AIs.” The plural prevented the long match but left a valid shorter rule. This is a surface error invisible to lexical WER. Narrow the shorter rule with context or use Suggest. The 66 protected examples all survived.

[GUI replay](../benchmarks/vocabulary_gui_eval.py) sends simulated final messages through Dictation, cleanup, actual editor insertion and Qt anchors with vocabulary off and on. Negative targets use the disabled insertion. Manual rows insert an intervening exclamation mark. The GUI produced 208/208, 539/540 and 216/216 expected documents. Correct/applied/expected incremental changes were 119/119/119, 341/342/341 and 131/131/131. Cleanup had already handled three capitalizations. The same plural case failed. Commands requested with the layer on versus off differed in 0/964 cases. The assisted editor preserved all 12 intervening edits. Tests exercise generated command text separately.

## Speech evidence

[Recognition methods](recognition_benchmarks.md) and [cleanup methods](cleanup_benchmarks.md) retain the original selections, attribution, hashes, scoring and reference transcripts. The broad rerun used one inference thread and ran concurrently with two-thread replay. RTF excludes text scoring.

| Corpus | Direct | Segmented | Clean Dictation |
| --- | ---: | ---: | ---: |
| 80 genuine clips, 40 readers, 732.08 s | 33/1,889 (1.75%) | 36/1,889 (1.91%) | 36/1,889 (1.91%) |
| 12 genuine clips, overlapping selection | 0/104 | 1/104 | 1/104 |
| Eight eSpeak NG clips, edited targets | 22/29 | 22/29 | 10/29 |

Broad direct had 28 substitutions, two deletions and three insertions. Segmented had 29, two and five. All four cleanup profiles scored 36 errors. Broad RTF was 0.238 direct and 0.255 segmented, with 1,571 MiB peak CLI RSS. On the 12-clip selection the legacy segmented punctuation score was 16/24 and aligned mark F1 was 75.6%. A separate vocabulary pass tested the reference names Bertie and Nelly on those cleaned results. Both were already correct, 2/2 before and after, zero changes, WER unchanged. No personal speech benefit can be inferred. Synthetic commands exercised real inference on generated audio. Three of five intended commands were exact. No physical microphone was used.

An additional real-model integration test applied an explicit Old_Portrait rule to the official example and checked raw text retention. The accelerated worker replay completed 855 cycles in 893.05 seconds, 7,211.925 equivalent audio seconds including silence, 1,710 nonempty consecutive results, zero missing or duplicate IDs. Worker RSS was 1,097.5 MiB after one cycle, 1,152.4 after 41 and 1,152.8 at the end. This replay tests recognition independently of the vocabulary GUI.

## Real-time virtual audio

Two sequential private PipeWire runs used genuine clip 1995-1836-0002. With vocabulary active an explicit capitalization rule changed “other men” to “Other Men” alongside 9,999 generated entries. This is an instrumentation rule. Both runs had seven commits, zero raw word errors and only the planned input removal and resume. No hardware input was routed. The current run order was empty then active.

| Metric | Empty | 10,000 active |
| --- | ---: | ---: |
| Warm median seconds, four endpoints | 1.383 | 1.398 |
| Corrected deliveries | 0/7 | 7/7 |
| Typing p95, ms | 2.110 (330 keys) | 2.041 (329 keys) |
| Loaded idle GUI + worker MiB | 1,190.8 | 1,206.9 |
| Sampled peak MiB | 1,217.5 | 1,233.8 |

The median difference was +15.8 ms. Endpoint timing includes transport, segmentation and inference. Four observations per condition cannot separate normal variability from vocabulary overhead. Both medians were within the earlier Stage 3 range of 1.356–1.411 s.

## Dictionary scale

[Scale script](../benchmarks/vocabulary_scale.py) uses a fresh process and temporary XDG locations for each size. Entries alternate single and two-token forms. Timings below are milliseconds. Read is a validated active SQLite snapshot. Build indexes the loaded records. RSS is the increase after read and build. Each matching measurement uses 1,000 repetitions of an ordinary phrase containing two exact matches. Approximate mode also finds one one-edit spelling among alphabetic preferred forms. This favorable distribution does not stress massive sets of duplicate rules.

| Entries | Read | Build | RSS MiB | Exact p50 / p95 | With approximate p95 | Update | Off / on |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 100 | 5 | 1.3 | 0.3 | .077 / .084 | .164 | 1.16 | 12.5 / 12.0 |
| 1,000 | 31 | 9.6 | 2.1 | .085 / .167 | .229 | .96 | 12.1 / 11.2 |
| 10,000 | 263 | 88 | 14.8 | .053 / .061 | .072 | .85 | 11.8 / 10.9 |
| 50,000 | 627 | 302 | 66.9 | .063 / .071 | .080 | .83 | 11.6 / 11.0 |
| 100,000 | 1,345 | 738 | 134.0 | .076 / .088 | .093 | .68 | 12.5 / 11.0 |

Update covers one SQLite write plus incremental index mutation. Switching measures already resident books including Qt job polling. First activation of an unloaded book can require a full load. Manager timing starts with the catalog in memory. Search measures a forced filter plus event processing, excluding the 140 ms debounce. JSON import includes validation and database replacement, excluding manual preview, backup and index rebuild.

| Entries | Initial insert | JSON export / import | Manager | Search | Commit p95 | Typing p95 |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 100 | 4 | 2 / 11 | 23 | 6.5 | 1.21 | 2.99 |
| 1,000 | 36 | 8 / 46 | 20 | 6.4 | .86 | 2.27 |
| 10,000 | 349 | 41 / 397 | 36 | 9.7 | 1.22 | 2.88 |
| 50,000 | 1,167 | 276 / 2,207 | 79 | 13.3 | 1.17 | 2.98 |
| 100,000 | 2,056 | 762 / 5,987 | 223 | 19.2 | .98 | 3.21 |

The offscreen simulation commits 2,000 phrases, adding a line break and one synthetic key every ten phrases. At 100,000 entries total RSS sampled every 500 commits was 360.86, 360.88, 360.89 and 360.91 MiB after prior import and GUI work. History remained at 100. This is a short accelerated check. It does not prove a memory bound on arbitrary sessions.

A separate stress test with 100 terms and **one uninterrupted paragraph** missed the typing target. Typing p95 was 24.6 ms with vocabulary bypassed, 41.9 ms active and 67.5 ms active without wrap. Commit p95 was 15.6, 27.4 and 33.0 ms respectively. The effect persists without matching and increases with paragraph length. Qt layout and rendering of huge blocks are the suspected bottleneck. The comparisons use different output lengths and are noisy. The engine already limits its own context and editor lookups. The implementation leaves the document structure and wrapping preference under user control. Use paragraph breaks in ordinary dictation.

## Reproduce

Run from the checkout. Follow the earlier fixture instructions and keep transcript-bearing JSON private outside the project. Use the [official WAV and model variables](recognition_benchmarks.md) for pytest and replay. The GUI benchmark expects a working Qt installation. The private audio harness needs PipeWire utilities.

```sh
source .venv/bin/activate
export QT_QPA_PLATFORM=offscreen
sha256sum benchmarks/vocabulary_cases.jsonl
unshare -Urn python benchmarks/vocabulary_eval.py "$work/clips.json"
unshare -Urn python benchmarks/vocabulary_gui_eval.py
for n in 100 1000 10000 50000 100000; do
    unshare -Urn python benchmarks/vocabulary_scale.py "$n"
done
unshare -Urn python benchmarks/vocabulary_scale.py 100 --single-paragraph
unshare -Urn python benchmarks/vocabulary_scale.py 100 --single-paragraph --bypass
unshare -Urn python benchmarks/vocabulary_scale.py 100 --single-paragraph --no-wrap
unshare -Urn ./benchmarks/pipewire.sh "$work/clips/1995-1836-0002.wav"
STT_BENCH_VOCABULARY=1 unshare -Urn ./benchmarks/pipewire.sh "$work/clips/1995-1836-0002.wav"
```
