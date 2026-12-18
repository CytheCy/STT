// Compile against the pinned header. Only opaque pointers and primitives cross ctypes.
#include "whisper.h"
#include <cstring>

extern "C" {
const char *stt_version() { return whisper_version(); }

whisper_context *stt_load(const char *path) {
    try {
        whisper_log_set([](ggml_log_level, const char *, void *) {}, nullptr);
        auto p = whisper_context_default_params();
        p.use_gpu = false;
        return whisper_init_from_file_with_params(path, p);
    } catch (...) { return nullptr; }
}

void stt_free(whisper_context *ctx) { whisper_free(ctx); }

int stt_decode(whisper_context *ctx, const float *samples, int count, int threads, bool suppress) {
    try {
        auto p = whisper_full_default_params(WHISPER_SAMPLING_GREEDY);
        p.n_threads = threads;
        p.greedy.best_of = 1;
        p.language = "en";
        p.detect_language = p.translate = false;
        p.no_context = true;
        p.temperature = p.temperature_inc = 0;
        p.print_progress = p.print_realtime = p.print_timestamps = p.print_special = false;
        p.suppress_nst = suppress;
        if (whisper_full(ctx, p, samples, count) != 0) return -1;
        return whisper_full_n_segments(ctx);
    } catch (...) { return -1; }
}

const char *stt_segment(whisper_context *ctx, int i, int64_t *begin, int64_t *end) {
    *begin = whisper_full_get_segment_t0(ctx, i);
    *end = whisper_full_get_segment_t1(ctx, i);
    return whisper_full_get_segment_text(ctx, i);
}
}
