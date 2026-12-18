# Microphone validation

**Physical acceptance is outstanding.** The automated checks use injected samples or a private PipeWire server. They never establish acoustic quality, real USB reconnection behavior or Bluetooth capture reliability.

## Before recording

Obtain consent from everyone within range. In KDE Sound choose an input-capable profile and check gain and mute. Bluetooth may need duplex mode. Open Tools → Recognition Lab → Microphone Test. Choose the specific input, especially if multiple devices share a description. Qt negotiates supported rates, sample types and channels at runtime. Built-in, USB-A, USB-C, Bluetooth and other devices depend on the host audio stack. A connector alone says little about quality.

Keep room, placement, speaking distance, volume and recognition settings constant across comparisons. Use headphones during playback. **Start Test** opens the microphone. Pause and Finish remain available. Cancel test or close the dialog to discard temporary audio. Each guided interval automatically pauses. Read the next instruction before pressing Resume. Interruption requires explicit resume with the same input. If it cannot be matched, finish or cancel and start again.

| Step | Seconds | Action |
|---|---:|---|
| 1 | 5 | Stay silent in the actual room. |
| 2 | 10 | Speak naturally at ordinary volume. |
| 3 | 12 | Read the train passage. |
| 4–6 | 6 each | Repeat one sentence quietly, normally and moderately louder. Avoid shouting. |
| 7 | 8 | Speak short answers with gaps. |
| 8 | 10 | Pause naturally within the prompt. |
| 9 | 6 | Finish the sentence clearly. Check that the last word survived. |

Step lengths are approximate because capture drains complete buffers. Step three onward uses independent prompts for B scoring. The first two intervals are excluded from WER. A step without any segment is a potential miss only if speech actually occurred. A short answer inside an otherwise successful interval needs alignment and listening review. Repeat an interrupted or incomplete measurement.

## Interpret the result

- RMS and peak are digital levels relative to full scale. More negative values are quieter. Speech below roughly −40 dBFS warrants checking mute, proximity and gain. A high background or limited separation warrants reducing nearby noise. The meter and step comparisons do not change input gain.
- Input clipping counts full-scale channel samples before mixing. Near clipping counts converted mono samples at or above 0.999 magnitude. Reduce input gain on clipping and retest. A device's own signal processing can hide overload.
- Estimated SNR subtracts room RMS in dBFS from speech-plus-room RMS in dBFS. Digital silence, weak speech, clipping, interruptions or less than 6 dB separation can invalidate it. A clean indication describes only this sample. These are screening measurements without a calibrated sound level reference.
- Segment seconds include retained context, excluding shared overlap. Frame differences compare drained output frames to native sample counts converted at the negotiated rate. Partial frames, reported interruptions and a mismatch warrant a retry. No software check can detect every gap inside hardware or drivers.
- Use a separate reading test for A through D accuracy and repeat each device trial at least three times. Save each result with a distinct title. Valid guided results offer a separate local, per-device calibration summary when saving. Including audio has its own unchecked consent box. Select rows in Saved Test Sessions and use Compare.

For eventual acceptance, cover each actual input and document gain, profile, room, stable placement, playback, intentional interruption, explicit resume and long-duration dictation. Include soft initial consonants, clipped endings, names, questions and ordinary conversation. Confirm the main document stays untouched and verify the listening indicator stops when requested.
