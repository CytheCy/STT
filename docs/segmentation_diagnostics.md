# Where meeting speech disappears

The principal comparison uses the unmodified 550 ms detector and [frozen PCM protocol](model_comparison.md). All 610 input hashes and references matched the Stage 5A manifest. The script checked every emitted request against the original frame slice. V2 and V3 agreed on all request bounds. The Whisper screen also matched on its subset.

| AMI subset | Original s | Supplied s | Not supplied | Requests | Median s | Under 1 s | No request | Reference words with no request |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Headset | 159.070 | 125.982 | 20.80% | 65 | 1.346 | 18 | 26/80 | 39 |
| Distant | 142.940 | 109.452 | 23.43% | 56 | 1.323 | 17 | 26/80 | 62 |

“Not supplied” includes silence, pre-roll not retained and trimmed context. The percentage cannot be interpreted as the fraction of voiced frames discarded. Reference words in clips without requests are a more direct signal of missed opportunities.

## Paired edit decomposition

Each cell below gives the number of recordings followed by the change in total word edits from direct to segmented decoding. Categories are exclusive. Multiple requests takes precedence over either trim. The last two rows sum changes for each microphone. A changed boundary can remove speech or change decoder behavior through loss of context. This classification cannot separate the two.

| Boundary pattern | Headset V2 | Headset V3 | Distant V2 | Distant V3 |
|---|---:|---:|---:|---:|
| No decode | 26 / +19 | 26 / +22 | 26 / +31 | 26 / +35 |
| Same full audio | 30 / 0 | 30 / 0 | 36 / 0 | 36 / 0 |
| Start trimmed only | 8 / +10 | 8 / +8 | 12 / +31 | 12 / +29 |
| End trimmed only | 6 / −1 | 6 / 0 | 3 / +2 | 3 / +1 |
| Both ends trimmed | 0 | 0 | 1 / +2 | 1 / +11 |
| Multiple requests | 10 / +7 | 10 / +5 | 2 / +11 | 2 / +10 |
| Total added edits | +35 | +35 | +77 | +86 |
| WER change in points | +8.25 | +8.25 | +17.46 | +19.50 |

On rejected headset clips V2 made 20 direct errors against 39 words. Dropping every hypothesis increased the error count to 39. That explains 54% of the total increase. On distant clips the equivalent fraction was 31/77 or 40%. Deleting a hypothesis can also remove incorrect insertions. Direct errors need to be subtracted before attributing an increase to rejection.

Initial / final aligned words missing after segmentation numbered 31 / 29 (V2 headset), 33 / 27 (V3 headset), 40 / 28 (V2 distant) and 39 / 32 (V3 distant). These counts include fully lost clips and can count the same one-word clip twice. They do not imply physical onset or end timing errors. For example, AMI headset 001 has the reference “MM-HMM”. Both direct decodes returned “Mm-hmm.” and neither segmented path submitted audio. The lexical scorer splits the hyphenated sound into two words. Headset 000 has a one-word reference, “YEAH”, yet both direct decodes produced additional words. Crosstalk, transcript conventions, clipped boundaries and model insertions are plausible explanations. No human adjudication was performed.

Neither meeting set triggered forced splitting. Forced overlap reconciliation therefore contributed zero to these differences. The full-audio category deliberately reuses identical decodes. All other pieces were processed in order. There is no evidence of missing transport frames in this file experiment. Physical capture and GUI transport are outside its scope.

## Overlap and applicability

The [manifest](dataset_manifest.md) encodes speaker, meeting and start/end coordinates. We flagged intersections between different speakers within each selected subset. Only intervals represented in the 80 rows are visible. Unflagged clips may still contain other speakers. The headset and distant samples are not pairwise microphone recordings of the same 80 utterances. The intersection subset contains only 37 and 33 reference words respectively. Segmented V2 made 14 and 17 errors, V3 made 11 and 25. Distant pickup, interruptions, short backchannels and fragments confound attribution. These are poor predictors of a person dictating a document alone.

## Stage 5B.3

Start with missed short replies and preserve more left context in a development split. Inspect newly admitted noise and accidental commands alongside recovered speech. Compare exact sample spans and isolate changes to the detector from changes to the recognizer. Use independently labeled speech boundaries, speaker overlap and richer single-speaker conversational references. Retain the current baseline and production settings until validated.

### Detector-only sensitivity audit

The [audit](../benchmarks/endpoint_diagnostics.py) replayed all 160 meeting clips without ASR, using fresh detectors per setting. Of the 26 rejected clips per subset, 17 headset and 21 distant clips were shorter than a second. Only two in each group were shorter than 150 ms in total. Eighteen headset and 15 distant references contained one lexical word. Three and one, respectively, intersected a selected other speaker.

| Diagnostic change at 550 ms | Newly admitted headset clips | Newly admitted distant clips |
|---|---:|---:|
| 64 ms minimum alone | 5 | 5 |
| 70% sensitivity alone | 6 | 12 |
| Both | 13 | 13 |

None of the 54 previously admitted inputs per subset lost all requests. Admission says nothing about the accuracy of the recovered audio or false activations elsewhere. These exploratory runs used held-out material to diagnose failure modes. The defaults remain 150 ms minimum, 50% sensitivity and 550 ms silence.
