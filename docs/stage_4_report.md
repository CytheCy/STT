# Stage 4 completion report

Stage 4 adds local post-recognition vocabulary, correction review, document discovery and portable profiles. Launch with `./run.sh` or the project environment’s `python -m stt`. The CPU Parakeet V2 INT8 and Silero distribution, provider contract, recognition references and previous cleanup corpus are unchanged. No extra dependency or recognition training is required.

## What changed

- **Teach and review.** Select a dictated mistake, type a correction, press Ctrl+Shift+L, verify the original and preferred spellings, choose a dictionary and behavior, then save. Alternatively invoke Remember before replacing the selection. Ctrl+Shift+R shows the original, applied changes, reasons and suggestions. Review supports accepting, rejecting, reverting, disabling, moving and editing entries. Range validation rejects stale changes. Explicit replacements and reversals use Qt undo.
- **Dictionaries.** Ctrl+Shift+V, the toolbar book, Settings and editor context menu lead to a model/view manager. It supports filtering, sortable columns, bulk operations, conflict checks and testing. The arrow on the book chooses active dictionaries. Personal starts empty. Project dictionaries have priorities and optional local folder restrictions. Activating them changes future results only.
- **Architecture and storage.** [Qt-independent records, repository and indexed matcher](architecture.md#stage-4-vocabulary) are separate from Qt capture, learning consent and editor integration. The XDG SQLite database has versioned migrations, foreign keys, stable IDs, transactions, active snapshots, statistics and integrity checks. The engine indexes literal forms and applies eligible matches once after cleanup. Text it creates never enters command parsing. Review stores at most 100 phrases.
- **Learning and ambiguity.** Repeated selection replacement tracking is opt-in with a threshold of three. Only short pairs are eligible. Users can ignore, reject, suppress, clear or explicitly approve. New rules start on Suggest. Context uses dictionary, folder, profile, adjacent phrases and nearby or excluded words. Equal competing replacements preserve the text. Approximate matching uses bounded edit distance candidates for review. Verbatim bypasses vocabulary by default.
- **Extraction and portability.** A cancellable worker counts terms in explicitly chosen UTF-8 manuscripts. Users review, filter, edit and select candidates. Nothing is automatically installed. [JSON v1, CSV and plain lists](vocabulary_import_export.md) have preview and atomic dictionary writes. [Portable profiles](portable_profiles.md) support selective export, review, backup and restoration. JSON preserves supported fields in fresh-directory tests, including multiple contexts with the same spelling. Hardware, paths, models, unapproved learning, transcripts and drafts are excluded from automatic profile collection.

### Observed examples

| Source | Before | Result |
| --- | --- | --- |
| Simulated consecutive results | I spoke to Tray / are bee this morning. | I spoke to Tray RB this morning. |
| Simulated editor | Use pie side six with q t six from open ai. | Use PySide6 with q t six from OpenAI. Accepting the separate offer changed q t six to Qt6. |
| Controlled command safety | trigger | Computer delete last paragraph remained ordinary text. |
| Text context | The cream in my coffee. | Unchanged |
| Explicit spelling on official speech fixture | old portrait | Old_Portrait, raw words retained |
| Development negative | We listed thrive AIs. | We listed Thrive AIs. Unwanted capitalization from a shorter active rule. |

## Verification

Fedora 44 KDE Wayland, Intel Core Ultra 7 155U, Python 3.14.10 and PySide6 6.12.1. The project virtual environment and original release pins were used. The checkout supplied for this work had no Git metadata. Existing files were edited in place.

| Check | Result |
| --- | --- |
| Qt offscreen, external network disabled | 453 passed, 0 failed or skipped, 37.43 s |
| Native Wayland, external network disabled | 453 passed twice consecutively, 51.35 and 50.51 s |
| Real model | Five collected test functions with the official fixture variables, including the new vocabulary delivery test. The worker test itself runs silence and speech. |
| Static and packaging checks | Ruff lint and format checks passed. pip check found no broken requirements. |
| Launch and layout | Both launch paths opened outside the checkout on native Wayland with isolated XDG locations and were terminated after three seconds. Offscreen light and dark rendering at 1.25× included the 660 × 480 editor, manager, correction dialog, review, discovery and transfer views. Qt file selection, export, import preview and Tab navigation were exercised. |

The same suite ran on both backends. It retains all 383 existing cases and adds 70. Earlier native runs intermittently lost shortcuts. Event tracing showed window deactivation before synthetic keys. The test fixture now allows Wayland activation to settle, retains the existing process-local fallback and explicitly asserts the intended active window. No shortcut expectation was removed. The prior Stage 3 report counted five integration cases. This checkout collected four pre-existing `test_real_*` functions plus the new one. The case and function counts are different units.

Public speech fixtures were prepared separately. Tests and processing used unprivileged network namespaces without external interfaces. No private WAVs, physical microphones or user dictionaries were used. The worker, isolated synthetic recorder, real-time private PipeWire transport and text-only simulations test different parts of STT.

## Results against Stage 3

See the [evaluation protocol and complete performance tables](vocabulary_benchmarks.md) and [aggregate metrics](stage_4_metrics.json).

| Measure | Stage 3 | Current |
| --- | ---: | ---: |
| Direct WER, 1,889 genuine reference words | 1.75% | 1.75% |
| Segmented and cleaned WER | 1.91% | 1.91% |
| Segmented punctuation / mark F1 | 66.7% / 75.6% | 66.7% / 75.6% |
| Held-out cleanup / intentional repeats | 90/90 and 24/24 | 90/90 and 24/24 |
| Cleanup median / p95 ms, 18,100 phrases | .045 / .091 | .040 / .088 |
| Simulated Stage 3 editor median / p95 ms | 2.12 / 8.34 | 2.77 / 5.53 |
| Warm endpoint seconds | 1.356–1.411 | 1.383 empty, 1.398 active |
| Accelerated replay, equivalent minutes | 120.2 | 120.2 |
| Missing or duplicate IDs | 0 | 0 |

The 964 synthetic text cases included 216 held-out cases. Automatic precision and recall were each 132/132 with 0/84 false replacements. All 19 protected held-out cases and both conflicts were preserved. Approximate suggestions had 4/4 precision and 4/6 recall. The independent editor simulation achieved 216/216 held-out targets, including 131 incremental corrections after cleanup. No unintended destructive activation was observed. There was one development surface error across the full corpus. Model accuracy on a particular speaker remains unknown. Both selected names in genuine recordings were already correct and vocabulary did not change that WER.

At 10,000 and 100,000 entries, ordinary matching p95 was 0.061 and 0.088 ms. The larger index and catalog added 134 MiB. Loading plus indexing took about 2.08 seconds. The 100,000-entry simulation had 3.21 ms typing p95 with paragraph breaks. A real-time run with 10,000 entries had 2.04 ms typing p95, seven approved changes on seven deliveries and +15.8 ms median warm endpoint difference versus the empty run. Accelerated worker replay delivered all 1,710 ordered results.

## Limits and Stage 5 readiness

- The typing target failed in an unusually long single paragraph, including with vocabulary bypassed. Disabling wrapping did not resolve the issue. Large catalog loads, backups and transfers can require seconds of modal progress. Concurrent processes use SQLite locking but indices refresh on reload. Statistics can lag and are bounded under overload.
- Context is lexical. A shorter eligible rule may still act when a longer one fails. Simple capitalization heuristics and one-edit suggestions have limited coverage. Repeated correction detection deliberately misses uncertain, pasted or complex edits. Adjacent-segment matching is restricted to verified unmodified ranges. See the [matching contract](vocabulary_matching.md).
- Profile preferences and database writes use separate stores. Restore from backup if persistence fails between commits. Database, drafts, exports and backups are plaintext. Keep them private.
- The synthetic splits share templates. A small read-speech sample and virtual transport cannot establish personal-vocabulary accuracy, broad false-positive rates or physical microphone reliability. Complete the [physical acceptance checklist](stage_2_report.md) with explicit consent before making those claims.

The independent text API, frozen corpus and separate raw scoring are suitable foundations for Stage 5 evaluation. Alternative providers, recognition-time biasing and model comparison remain outside this implementation.
