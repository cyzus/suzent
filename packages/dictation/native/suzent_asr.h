#pragma once
#include <stddef.h>
#include <stdint.h>

typedef struct SuzentASR SuzentASR;
// Input buffers are borrowed during the call. One serial owner per session.
SuzentASR *suzent_asr_open(const uint8_t *model, size_t size, const uint8_t *vad, size_t vad_size, const char *language);
// PCM16LE mono at 16 kHz. NULL, 0 finalizes the session. Copy UTF-8 before the next call.
const char *suzent_asr_step(SuzentASR *session, const uint8_t *pcm, size_t size);
void suzent_asr_close(SuzentASR *session);
