#include "clean.h"

#include <math.h>
#include <stdlib.h>
#include <string.h>

#include "rnnoise.h"

#define AHEAD 5       /* на столько кусков смотрим вперёд, чтобы не съесть начало слова */
#define STAY 30       /* столько кусков после звонкого звука голос ещё идёт: 0,3 с */
#define SPEECH 0.55f  /* с такой уверенностью RNNoise это речь */
#define RINGS 0.7f    /* насколько звук повторяет сам себя: у голоса это высота, у дыхания и клавиш её нет */
#define SHUT 0.03f    /* шум, который остался, делаем в 30 раз тише */
#define WHISPER 0.18f /* похоже на речь, но без высоты: шёпот или громкий вдох */
#define TOP 0.89f     /* выше этого уровня звук мягко прижимаем, чтобы не хрипел */

/* Высоту ищем в сжатом звуке: 8000 отсчётов в секунду, голос от 70 до 400 герц. */
#define SMALL (FRAME / 6)
#define WINDOW (SMALL * 3)
#define SHORTEST 20
#define LONGEST 114

struct Cleaner {
    DenoiseState *noise;
    float later[AHEAD][FRAME];
    float past[LONGEST + WINDOW];
    int turn, voice, whisper;
    float gain;
};

Cleaner *clean_open(void) {
    Cleaner *it = calloc(1, sizeof *it);
    if (it && !(it->noise = rnnoise_create(NULL))) {
        free(it);
        return NULL;
    }
    return it;
}

void clean_close(Cleaner *it) {
    rnnoise_destroy(it->noise);
    free(it);
}

static float soft(float value) {
    float size = fabsf(value);
    if (size > TOP) size = TOP + (1 - TOP) * tanhf((size - TOP) / (1 - TOP));
    return value < 0 ? -size : size;
}

/* Есть ли у звука высота: сравниваем последние 30 мс с тем же звуком чуть раньше. */
static float rings(Cleaner *it, const float *piece) {
    const float *now = it->past + LONGEST;
    float power = 0, best = 0;
    int i, n, lag;
    memmove(it->past, it->past + SMALL, sizeof it->past - SMALL * sizeof(float));
    for (i = 0; i < SMALL; i++) {
        float sum = 0;
        for (n = 0; n < 6; n++) sum += piece[i * 6 + n];
        it->past[LONGEST + WINDOW - SMALL + i] = sum / 6;
    }
    for (i = 0; i < WINDOW; i++) power += now[i] * now[i];
    for (lag = SHORTEST; lag <= LONGEST; lag++) {
        float same = 0, old = 0;
        for (i = 0; i < WINDOW; i++) {
            same += now[i] * now[i - lag];
            old += now[i - lag] * now[i - lag];
        }
        same /= sqrtf(power * old + 1e-9f);
        if (same > best) best = same;
    }
    return best;
}

/* Чистит кусок и решает, чей он: голос, шёпот или шум. */
static void listen(Cleaner *it, float *piece) {
    int i;
    float speech, tone;
    for (i = 0; i < FRAME; i++) piece[i] *= 32768.0f; /* RNNoise считает в 16-битных числах */
    speech = rnnoise_process_frame(it->noise, piece, piece);
    for (i = 0; i < FRAME; i++) piece[i] /= 32768.0f;
    tone = rings(it, piece);
    if (it->voice) it->voice--;
    if (it->whisper) it->whisper--;
    if (speech > SPEECH) {
        it->whisper = AHEAD * 2;
        if (tone > RINGS) it->voice = STAY + AHEAD;
    }
}

float clean_frame(Cleaner *it, float *piece, int on, float volume, float duck) {
    float fresh[FRAME], wanted, step, top = 0;
    int i;
    memcpy(fresh, piece, sizeof fresh);
    if (on) listen(it, fresh);
    memcpy(piece, it->later[it->turn], sizeof fresh);
    memcpy(it->later[it->turn], fresh, sizeof fresh);
    it->turn = (it->turn + 1) % AHEAD;
    wanted = (!on || it->voice ? 1 : it->whisper ? WHISPER : SHUT) * volume * duck;
    /* громче сразу, тише плавно, и всегда без щелчков */
    step = (wanted - it->gain) * (wanted > it->gain ? 0.7f : 0.12f);
    for (i = 0; i < FRAME; i++) {
        float value = soft(piece[i] * (it->gain + step * i / FRAME));
        piece[i] = value;
        if (fabsf(value) > top) top = fabsf(value);
    }
    it->gain += step;
    return top;
}
