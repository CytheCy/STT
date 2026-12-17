# Measuring Stage 3 cleanup

## Frozen text evaluation

[cleanup.txt](../benchmarks/cleanup.txt) has 366 hand-authored cases. It was written before the rules, with SHA-256 `876708b261833c73536ae038466fb4656efc6e3a89337deafe3342da2023604a`. Reference correction log is empty. Each section has one case per line. Bare lines must be preserved exactly. `=>` separates input and expected insertion, `^` ends left context, `\n` denotes a newline and `@` introduces an expected editing operation. A blank target or a single placeholder space means no insertion. Fiction and Verbatim sections use those profiles. Others use Clean Dictation. Four manual-conflict cases insert a character into the resulting range and require GUI refusal of unsafe changes.

Every fourth case within each text section was held out of development scoring. Development used 272 cases, evaluation used 90, and pytest exercises the four conflict sequences separately. Cases are synthetic and include examples from the requirements. The author of the rules also authored the corpus. The split is reproducible but shares patterns and vocabulary. It is now regression data. Use fresh independently prepared cases for future tuning.

| Text measure | Development | Held out |
| --- | ---: | ---: |
| Exact target / cases | 272/272 | 90/90 |
| Exact changed insertions / automatic changes | 108/108 | 36/36 |
| Unwanted changes / unchanged targets | 0/155 | 0/51 |
| Correct filler cases / applied / expected | 16/16/16 | 6/6/6 |
| Correct repetition cases / applied / expected | 9/9/9 | 3/3/3 |
| Intentional repetition preserved | 18/18 | 6/6 |
| Command outcome and activation | 58/58 | 20/20 |
| False activations / non-command inputs | 0/214 | 0/70 |
| Safety references changed | 0/30 | 0/10 |
| Raw word edits / edited reference words | 164/892 | 61/297 |
| Cleaned word edits / edited reference words | 0/892 | 0/297 |

A correct automatic change requires the *whole* output to match. This includes boundary spacing and command rendering, and excludes editing requests. Of 36 held-out automatic changes, 19 had no intended command. Filler and repeat precision divide correct cases by cases applying that rule. Recall divides by expected cases. Both were 100% on these small samples. Two repeat cases also require filler removal. Only the doubled article is labeled for automatic repetition correction. Eight ambiguous repeats require preservation. All 40 explicit formatting rows succeeded, including the 13 punctuation rows. No unintended destructive request occurred. Exact preservation on the 40 safety inputs rules out meaning changes there. It does not measure semantic accuracy in arbitrary prose. The 99% automatic precision and 98% explicit punctuation engineering goals need substantially larger independent samples.

Text WER uses the Stage 2 word alignment against the edited target, excluding editing operations. Command words count as insertions against intended symbols. The held-out change from 61/297 to 0/297 reflects intended text rendering, not acoustic recognition. Exact comparisons also check spaces, symbols and capitalization that WER misses.

## Genuine English recordings

Used the existing [LibriSpeech fixture builders and attribution](recognition_benchmarks.md#reproducible-speech), unchanged pinned CPU assets, one inference thread and an isolated network namespace. The broad selection has 80 genuine clips from 40 speakers, 732.08 seconds and 1,889 words. References are uppercase without punctuation. Direct was 33 errors (28 substitutions, 2 deletions, 3 insertions), **1.75% WER**. Production segmentation was 36 (29, 2, 5), **1.91% WER**. Clean Dictation, Fiction, Verbatim and factory Custom all scored 36/1,889. These results match Stage 2 raw recognition. Read speech offers little evidence about spontaneous hesitations and editing commands.

The independent manually punctuated 12-clip subset uses the original 104 reference words and overlaps the broader set. It is scored separately. Native legacy punctuation checks the entire trailing punctuation sequence at aligned words with punctuation on either side. The new score counts individual marks. The denominators differ.

| Path | WER | Exact case / aligned words | Legacy punctuation | Mark precision | Recall | F1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Direct | 0/104 | 101/104 | 15/25 | 72.7% | 72.7% | 72.7% |
| Segmented | 1/104 | 101/103 | 16/24 | 73.9% | 77.3% | 75.6% |
| Verbatim | 1/104 | 101/103 | 16/24 | 73.9% | 77.3% | 75.6% |
| Clean Dictation | 1/104 | 102/103 | 16/24 | 73.9% | 77.3% | 75.6% |
| Fiction | 1/104 | 102/103 | 16/24 | 73.9% | 77.3% | 75.6% |
| Custom, factory | 1/104 | 102/103 | 16/24 | 73.9% | 77.3% | 75.6% |

The mark scorer aligns case-folded words with internal apostrophes temporarily removed. A match requires the same mark at the same aligned word and side, or internal apostrophe position. Straight and curly quotation styles share a category. Marks on unmatched words remain in the denominators. Blank sites never earn points. For hits H, reference count G and output count F, precision is H/F, recall H/G and F1 is 2H/(G+F). Zero denominators are undefined. The scorer treats a trailing single quote as a quote and does not infer possessive meaning. This is an editorial diagnostic.

| Category | Direct hits / reference / found | Segmented and all profiles | Segmented P / R / F1 |
| --- | ---: | ---: | ---: |
| Period | 6/8/7 | 8/8/9 | 88.9 / 100 / 94.1% |
| Comma | 4/7/9 | 3/7/8 | 37.5 / 42.9 / 40.0% |
| Question mark | 5/5/5 | 5/5/5 | 100 / 100 / 100% |
| Exclamation mark | 0/1/0 | 0/1/0 | undefined / 0 / 0% |
| Internal apostrophe | 1/1/1 | 1/1/1 | 100 / 100 / 100% |
| Quotes | 0/0/0 | 0/0/0 | undefined |
| Overall | 16/22/22 | 17/22/23 | 73.9 / 77.3 / 75.6% |

One initial lowercase “why” changed to “Why”. Punctuation **did not improve**. Comma placement remains the largest weakness. One apostrophe and one exclamation point cannot support a general claim.

## Synthetic command recordings

Eight fixed eSpeak NG en-us samples use actual Parakeet and Silero inference with edited targets. Five inputs contain intended commands. Three reached the exact requested outcome (paragraph, quotation question and exclamation). One converted the terminal period but missed the comma, and the destructive request was misheard and did not execute. No false activation on the other three. The 29-word edited reference gives 22 raw errors and 10 Clean errors, counting spoken formatting words against the desired text. Verbatim had 22, Fiction 19 and factory Custom 10. These figures are diagnostics for synthetic pronunciation and formatting, separate from genuine WER and correctly recognized text commands. No physical microphone was used.

## Reproduce

Use the project environment and prepare the two directories described in [Stage 2](recognition_benchmarks.md). Choose a private temporary location outside the checkout. WAV benchmark JSON contains transcripts and paths. The summarizer omits them. The optional synthetic fixture builder needs the local espeak-ng executable. Editing requests in this benchmark are recorded as data only.

```sh
source .venv/bin/activate
sha256sum benchmarks/cleanup.txt
unshare -Urn python benchmarks/cleanup.py
QT_QPA_PLATFORM=offscreen unshare -Urn python benchmarks/editor_cleanup.py
work=$(mktemp -d)
unshare -Urn python benchmarks/recognize.py --profiles --json /tmp/stt-clips > "$work/clips.json"
unshare -Urn python benchmarks/recognize.py --profiles --json /tmp/stt-speakers > "$work/broad.json"
python benchmarks/summarize.py --corpus-only "$work/clips.json" "$work/broad.json"
unshare -Urn python benchmarks/commands.py "$work/synthetic"
unshare -Urn python benchmarks/recognize.py --mode stream --profiles --json "$work/synthetic" > "$work/synthetic.json"
python benchmarks/summarize.py "$work/synthetic.json"
```

Profile row timing is the shared recognition interval. The separate text timer measures the engine only over 50 passes of 362 inputs with prepared policies. The GUI simulation measures result handling and insertion of 2,000 phrases at the end of a 100,000-word document. See the [report](stage_3_report.md) for timings, environment, real-time virtual input and accelerated replay.
