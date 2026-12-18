# Public speech fixture manifest

The [machine-readable manifest](../benchmarks/public_manifest.jsonl) contains one JSON array per file in selection order. Columns are group, local basename, source with revision or split, source ID, SHA-256 of prepared WAV and SHA-256 of the UTF-8 reference without an added newline. The identifiers are public corpus IDs. No audio or transcripts are bundled. All three sources specify [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Attribution, selections and changes follow.

| Source | Selection fixed before scoring | Provenance |
|---|---|---|
| [LibriSpeech ASR corpus, OpenSLR 12](https://openslr.org/12) | 180 each from test-clean and test-other. Sort speaker directories and FLAC paths lexically. Skip two clips per reader, then take round-robin by within-reader rank. 40 clean and 33 other readers. | Vassil Panayotov, Daniel Povey and collaborators, LibriVox English audiobooks. [Official checksums](https://www.openslr.org/resources/12/md5sum.txt) verified for both test archives. Original corpus words. |
| [AMI Meeting Corpus](https://groups.inf.ed.ac.uk/ami/corpus/) via [University of Edinburgh](https://huggingface.co/datasets/edinburghcstr/ami) | First 80 test rows each for individual headset (ihm) and single distant microphone (sdm). Four speakers per subset. | AMI Consortium, [licensing and annotations](https://groups.inf.ed.ac.uk/ami/download/). Viewer revision 46f28f2503e2ec48f8867a84eef356c70476beab. Original text field. Includes conversational overlaps, fragments and room pickup. Different row selections can cover the same utterances. These are not paired microphone trials. |
| [PolyAI MINDS-14](https://huggingface.co/datasets/PolyAI/minds14) | First 30 train rows each in en-AU, en-GB and en-US. No model training or optimization. | Gerz et al., [Multilingual and Cross-Lingual Intent Detection from Spoken Data](https://arxiv.org/abs/2104.08524). Viewer revision 40ce77cb32a384e4d50a568e1ec39ac804019d33. Original transcription field, 8 kHz spoken banking requests. Locale labels are proxies for variety. Treat these transcripts as noisy references. |

Only the two LibriSpeech test partitions and 250 individual viewer assets were requested. The first attempt to read viewer WAV files encountered unsupported IEEE float WAV format 3 in Python wave. The [builder](../benchmarks/public_speech.py) now converts all sources with FFmpeg to bitexact signed 16-bit PCM at the source rate and finalizes RIFF sizes. Production PCM conversion handles subsequent resampling. Selection checks fail on revision, ID or content drift. The viewer API can change or become unavailable. Keep verified material outside Git and use the local copies for repeat runs. No private recording is an input to the public builder.

## Explicit one-time preparation

These commands require network access, curl, FFmpeg, tar and a new external working directory. The normal application never runs them. Run from the repository root. Retain the same work variable for [scoring](real_world_benchmarks.md).

```sh
source .venv/bin/activate
umask 077
work=$(mktemp -d)
for split in clean other; do
    curl --retry 3 -fSL "https://www.openslr.org/resources/12/test-$split.tar.gz" -o "$work/$split.tgz"
done
(
  cd "$work" || exit 1
  printf '%s\n' '32fa31d27d2e1cad72775fee3f4849a9  clean.tgz' 'fb5a50374b501bb3bac4815ee91d3135  other.tgz' | md5sum -c - &&
  tar -xzf clean.tgz && tar -xzf other.tgz
)
python benchmarks/public_speech.py "$work" clean other ihm sdm en-AU en-GB en-US
```

The earlier [frozen fixtures](recognition_benchmarks.md) are independent analyses. Some small manually punctuated examples overlap the larger selection. Do not sum the studies. Training overlap with the released model is unknown.
