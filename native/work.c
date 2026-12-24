/* Четыре занятия, из которых состоит обычная игра: разобрать данные, посчитать картинку, навести
 * порядок в списках и собрать нужное из разных мест памяти. Поровну, чтобы ни одно не решало всё.
 */
#include "work.h"

#include <stdlib.h>
#include <string.h>

#define TEXT 16384
#define SLOTS 4096
#define POINTS 1024
#define ITEMS 1536
#define PLACES 262144 /* 1 МБ: не влезает в ближний кэш, но у игровых процессоров лежит недалеко */
#define STEPS 4000

struct Work {
    uint8_t text[TEXT];
    uint16_t slots[SLOTS];
    float in[POINTS][4], out[POINTS][4], turn[16];
    uint32_t sorted[ITEMS];
    uint32_t places[PLACES];
    uint32_t at, seed;
};

static uint32_t next(uint32_t *seed) {
    uint32_t x = *seed;
    x ^= x << 13;
    x ^= x >> 17;
    x ^= x << 5;
    return *seed = x;
}

void chain_fill(uint32_t *place, uint32_t count, uint32_t seed) {
    uint32_t i, j, keep;
    seed |= 1;
    for (i = 0; i < count; i++) place[i] = i;
    for (i = count - 1; i > 0; i--) { /* перестановка Саттоло: всегда одно кольцо на все места */
        j = next(&seed) % i;
        keep = place[i];
        place[i] = place[j];
        place[j] = keep;
    }
}

uint32_t chain_walk(const uint32_t *place, uint32_t from, uint32_t steps) {
    while (steps--) from = place[from];
    return from;
}

uint64_t sum_block(const uint64_t *data, uint32_t count) {
    uint64_t a = 0, b = 0, c = 0, d = 0;
    uint32_t i;
    for (i = 0; i < count; i += 8) {
        a += data[i] ^ data[i + 4];
        b += data[i + 1] ^ data[i + 5];
        c += data[i + 2] ^ data[i + 6];
        d += data[i + 3] ^ data[i + 7];
    }
    return a ^ b ^ c ^ d;
}

void noise(uint8_t *data, uint32_t size, uint64_t seed) {
    uint32_t i;
    seed |= 1;
    for (i = 0; i < size; i += 8) {
        seed ^= seed << 13;
        seed ^= seed >> 7;
        seed ^= seed << 17;
        memcpy(data + i, &seed, 8);
    }
}

Work *work_new(uint32_t seed) {
    Work *w = calloc(1, sizeof(Work));
    uint32_t i;
    if (!w) return 0;
    w->seed = seed | 1;
    for (i = 0; i < TEXT; i++) { /* слова повторяются, как в настоящих данных */
        if (i > 64 && next(&w->seed) % 5) w->text[i] = w->text[i - 1 - next(&w->seed) % 48];
        else w->text[i] = (uint8_t)(97 + next(&w->seed) % 26);
    }
    for (i = 0; i < POINTS; i++) {
        w->in[i][0] = (float)(next(&w->seed) % 1000) * 0.01f;
        w->in[i][1] = (float)(next(&w->seed) % 1000) * 0.01f;
        w->in[i][2] = (float)(next(&w->seed) % 1000) * 0.01f;
        w->in[i][3] = 1.0f;
    }
    for (i = 0; i < 16; i++) w->turn[i] = (i % 5 ? 0.02f : 0.98f) + (float)i * 0.001f;
    chain_fill(w->places, PLACES, seed ^ 0x9E3779B9u);
    return w;
}

void work_free(Work *work) { free(work); }

static uint32_t parse(Work *w) { /* ищет повторы, как упаковщик файлов */
    uint32_t i = 0, found = 0;
    memset(w->slots, 0, sizeof(w->slots));
    while (i + 8 < TEXT) {
        uint32_t word, key, from, same = 0;
        memcpy(&word, w->text + i, 4);
        key = (word * 2654435761u) >> 20;
        from = w->slots[key];
        w->slots[key] = (uint16_t)i;
        if (from < i)
            while (i + same + 4 < TEXT && same < 64 && w->text[from + same] == w->text[i + same]) same++;
        if (same >= 4) {
            found += same;
            i += same;
        } else {
            i++;
        }
    }
    return found;
}

static uint32_t draw(Work *w) { /* поворачивает точки и приводит их к единичной длине */
    const float *m = w->turn;
    float all = 0;
    uint32_t i, answer;
    int pass;
    for (pass = 0; pass < 20; pass++)
        for (i = 0; i < POINTS; i++) {
            const float *p = w->in[i];
            float *o = w->out[i];
            float x = p[0] * m[0] + p[1] * m[4] + p[2] * m[8] + p[3] * m[12];
            float y = p[0] * m[1] + p[1] * m[5] + p[2] * m[9] + p[3] * m[13];
            float z = p[0] * m[2] + p[1] * m[6] + p[2] * m[10] + p[3] * m[14];
            float k = 1.0f / (x * x + y * y + z * z + 0.5f);
            o[0] = x * k;
            o[1] = y * k;
            o[2] = z * k;
            o[3] = k + o[3] * 0.5f;
        }
    for (i = 0; i < POINTS; i++) all += w->out[i][0] + w->out[i][3];
    memcpy(&answer, &all, 4);
    return answer;
}

static uint32_t sort(Work *w) { /* пирамида: сравнения, которые нельзя угадать заранее */
    uint32_t *a = w->sorted, n = ITEMS, start = ITEMS / 2, i;
    for (i = 0; i < ITEMS; i++) a[i] = next(&w->seed);
    while (n > 1) {
        uint32_t root, value;
        if (start) {
            value = a[--start];
        } else {
            value = a[--n];
            a[n] = a[0];
        }
        root = start;
        for (;;) {
            uint32_t child = root * 2 + 1;
            if (child >= n) break;
            if (child + 1 < n && a[child + 1] > a[child]) child++;
            if (a[child] <= value) break;
            a[root] = a[child];
            root = child;
        }
        a[root] = value;
    }
    return a[ITEMS / 2];
}

uint32_t work_turn(Work *w) {
    uint32_t answer = parse(w) + parse(w) + draw(w) + sort(w);
    w->at = chain_walk(w->places, w->at, STEPS);
    return answer + w->at;
}
