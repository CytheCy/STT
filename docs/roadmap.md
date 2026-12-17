# STT development roadmap

| Stage | Scope |
| --- | --- |
| 1 | Desktop foundation, document editing and recovery, microphone management, audio recording, visualization, calibration and playback. |
| 2 | English offline dictation with Parakeet TDT 0.6B V2 INT8, Sherpa-ONNX, voice activity detection and continuous delivery. |
| 3 | Text cleanup, punctuation normalization, filler removal, spoken formatting and editing commands. |
| 4 | Personal vocabulary, learned corrections, project dictionaries and portable user profiles. |
| 5 | Local engine comparison, accuracy benchmarks, contextual vocabulary and alternative recognition providers. |
| 6 | Grammar and editorial assistance, including eventual Blue_Book integration. |
| 7 | Hardware discovery, performance profiling, CPU optimization and optional GPU or NPU acceleration. |
| 8 | Reusable Python API, local background service, CLI, KDE shortcuts and system-wide dictation. |
| 9 | Packaging, distribution, offline installation and compatibility testing. |

Stage 4 implements local post-recognition vocabulary and portable preferences. See the [Stage 4 report](stage_4_report.md) and [measurements](vocabulary_benchmarks.md). The [Stage 3](stage_3_report.md) and [Stage 2](stage_2_report.md) reports provide comparison baselines. Physical microphone acceptance and broader personal speech validation remain open. Stage 5 provider comparisons are future work. Continue scoring direct, segmented, cleaned and vocabulary output independently and retain a local CPU path.
