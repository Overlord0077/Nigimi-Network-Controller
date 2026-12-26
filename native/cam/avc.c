/* H.264 по кусочкам. Порядок полей взят из стандарта ITU-T H.264: SPS 7.3.2.1.1, VUI E.1.1, PPS 7.3.2.2, начало кадра 7.3.3. */
#include "avc.h"

#include <string.h>

int avc_next(const uint8_t **at, const uint8_t *end, Nal *nal) {
    const uint8_t *p = *at, *start;
    while (p + 3 <= end && (p[0] || p[1] || p[2] != 1)) p++;
    if (p + 3 > end) return 0;
    start = p += 3;
    while (p + 3 <= end && (p[0] || p[1] || p[2] > 1)) p++;
    if (p + 3 > end) p = end;
    *at = p;
    while (p > start && !p[-1]) p--; /* нули между кусками ничьи */
    nal->data = start;
    nal->size = (uint32_t)(p - start);
    return nal->size > 0 || avc_next(at, end, nal);
}

/* --- биты ------------------------------------------------------------------------------------------ */

typedef struct {
    const uint8_t *data;
    uint32_t bits, at;
    int bad;
} Reader;

typedef struct {
    uint8_t *data;
    uint32_t room, at;
    int bad;
} Writer;

static uint32_t get(Reader *r, int count) {
    uint32_t value = 0;
    while (count--) {
        if (r->at >= r->bits) {
            r->bad = 1;
            return 0;
        }
        value = value << 1 | (r->data[r->at >> 3] >> (7 - (r->at & 7)) & 1);
        r->at++;
    }
    return value;
}

static uint32_t golomb(Reader *r) {
    int zeros = 0;
    while (!get(r, 1)) {
        if (r->bad || ++zeros > 31) {
            r->bad = 1;
            return 0;
        }
    }
    return (1u << zeros) - 1 + get(r, zeros);
}

static int signed_golomb(Reader *r) {
    const uint32_t code = golomb(r);
    return code & 1 ? (int)(code / 2 + 1) : -(int)(code / 2);
}

/* Копия куска без вида и без вставных троек: они стоят после двух нулей подряд. */
static uint32_t undress(const uint8_t *from, uint32_t size, uint8_t *out, uint32_t room) {
    uint32_t used = 0, i, zeros = 0;
    for (i = 1; i < size && used < room; i++) {
        if (zeros >= 2 && from[i] == 3) {
            zeros = 0;
            continue;
        }
        zeros = from[i] ? 0 : zeros + 1;
        out[used++] = from[i];
    }
    return used;
}

static void put(Writer *w, uint32_t value, int count) {
    while (count--) {
        if (w->at >> 3 >= w->room) {
            w->bad = 1;
            return;
        }
        if (!(w->at & 7)) w->data[w->at >> 3] = 0;
        w->data[w->at >> 3] |= (value >> count & 1) << (7 - (w->at & 7));
        w->at++;
    }
}

static void copy(Reader *r, Writer *w, uint32_t until) {
    while (r->at < until && !r->bad && !w->bad) put(w, get(r, 1), 1);
}

static void skip_scaling(Reader *r, int size) {
    int last = 8, next = 8, i;
    for (i = 0; i < size && !r->bad; i++) {
        if (next) next = (last + signed_golomb(r)) & 255;
        if (next) last = next;
    }
}

/* Доходит до места, где заголовок говорит, есть ли в нём описание картинки (VUI). По пути запоминает нужное. */
static void read_sps(Reader *r, AvcForm *form) {
    uint32_t profile = get(r, 8), i, count;
    get(r, 16);
    golomb(r);
    form->colours = 1;
    form->planes = 0;
    if (profile == 100 || profile == 110 || profile == 122 || profile == 244 || profile == 44 || profile == 83 || profile == 86 ||
        profile == 118 || profile == 128 || profile == 138 || profile == 139 || profile == 134 || profile == 135) {
        form->colours = (int)golomb(r);
        if (form->colours == 3) form->planes = (int)get(r, 1);
        golomb(r);
        golomb(r);
        get(r, 1);
        if (get(r, 1)) {
            for (i = 0; i < (form->colours == 3 ? 12u : 8u); i++) {
                if (get(r, 1)) skip_scaling(r, i < 6 ? 16 : 64);
            }
        }
    }
    form->number_bits = (int)golomb(r) + 4;
    form->order_kind = (int)golomb(r);
    if (form->order_kind == 0) {
        form->order_bits = (int)golomb(r) + 4;
    } else if (form->order_kind == 1) {
        form->order_fixed = (int)get(r, 1);
        golomb(r);
        golomb(r);
        count = golomb(r);
        for (i = 0; i < count && !r->bad; i++) golomb(r);
    }
    golomb(r);
    get(r, 1);
    golomb(r);
    golomb(r);
    form->frames_only = (int)get(r, 1);
    if (!form->frames_only) get(r, 1);
    get(r, 1);
    if (get(r, 1)) {
        for (i = 0; i < 4; i++) golomb(r);
    }
}

int avc_paint(const uint8_t *sps, uint32_t size, uint8_t *out, uint32_t room) {
    uint8_t plain[256], ready[320];
    uint32_t used, i, zeros, end;
    Reader r = {plain, 0, 0, 0};
    Writer w = {ready, sizeof ready, 0, 0};
    AvcForm form;
    if (size < 5 || size > sizeof plain) return 0;
    used = undress(sps, size, plain, sizeof plain);
    while (used && !plain[used - 1]) used--;
    if (!used) return 0;
    for (end = used * 8 - 1; !(plain[end >> 3] >> (7 - (end & 7)) & 1); end--) {} /* последняя единица закрывает заголовок */
    r.bits = end;
    read_sps(&r, &form);
    if (r.bad) return 0;
    end = r.at;
    r.at = 0;
    copy(&r, &w, end);
    if (get(&r, 1)) {
        put(&w, 1, 1);
        end = r.at;
        if (get(&r, 1) && get(&r, 8) == 255) get(&r, 32); /* форма точек */
        if (get(&r, 1)) get(&r, 1);
        if (r.bad) return 0;
        i = r.at;
        r.at = end;
        copy(&r, &w, i);
        if (get(&r, 1)) { /* прежняя подпись цвета больше не нужна */
            get(&r, 4);
            if (get(&r, 1)) get(&r, 24);
        }
        put(&w, 1, 1);
        put(&w, 5 << 2 | 1, 5);
        put(&w, 0x010101, 24);
        copy(&r, &w, r.bits);
    } else {
        put(&w, 1, 1);
        put(&w, 0, 2);
        put(&w, 1, 1);
        put(&w, 5 << 2 | 1, 5);
        put(&w, 0x010101, 24);
        put(&w, 0, 6); /* остального описания нет */
    }
    put(&w, 1, 1);
    while (w.at & 7) put(&w, 0, 1);
    if (r.bad || w.bad || !room) return 0;
    used = 0;
    out[used++] = sps[0];
    for (i = 0, zeros = 0; i < w.at >> 3; i++) {
        if (used + 2 > room) return 0;
        if (zeros >= 2 && ready[i] <= 3) {
            out[used++] = 3;
            zeros = 0;
        }
        zeros = ready[i] ? 0 : zeros + 1;
        out[used++] = ready[i];
    }
    return (int)used;
}

int avc_head(const Nal *sps, const Nal *pps, uint8_t *out, uint32_t room) {
    uint32_t at = 0;
    int high;
    if (sps->size < 4 || !pps->size || sps->size > 0xFFFF || pps->size > 0xFFFF || room < sps->size + pps->size + 16) return 0;
    out[at++] = 1;
    out[at++] = sps->data[1];
    out[at++] = sps->data[2];
    out[at++] = sps->data[3];
    out[at++] = 0xFF; /* длина каждого куска занимает 4 байта */
    out[at++] = 0xE1;
    out[at++] = (uint8_t)(sps->size >> 8);
    out[at++] = (uint8_t)sps->size;
    memcpy(out + at, sps->data, sps->size);
    at += sps->size;
    out[at++] = 1;
    out[at++] = (uint8_t)(pps->size >> 8);
    out[at++] = (uint8_t)pps->size;
    memcpy(out + at, pps->data, pps->size);
    at += pps->size;
    high = sps->data[1] == 100 || sps->data[1] == 110 || sps->data[1] == 122 || sps->data[1] == 144;
    if (high) { /* цвет 4:2:0, по 8 бит */
        out[at++] = 0xFD;
        out[at++] = 0xF8;
        out[at++] = 0xF8;
        out[at++] = 0;
    }
    return (int)at;
}

/* --- начало кадра ---------------------------------------------------------------------------------- */

void avc_learn(AvcForm *form, const Nal *nal) {
    uint8_t plain[256];
    Reader r = {plain, 0, 0, 0};
    if (nal->size < 2) return;
    r.bits = undress(nal->data, nal->size, plain, sizeof plain) * 8;
    if ((nal->data[0] & 31) == AVC_SPS) {
        read_sps(&r, form);
        form->known = r.bad ? 0 : form->known | 1;
        return;
    }
    golomb(&r);
    golomb(&r);
    form->cabac = (int)get(&r, 1);
    form->order_extra = (int)get(&r, 1);
    form->odd = golomb(&r) != 0; /* кадр порезан на области: такое уже не встречается */
    form->refs[0] = (int)golomb(&r) + 1;
    form->refs[1] = (int)golomb(&r) + 1;
    form->weighted = (int)get(&r, 1);
    form->weighted_both = (int)get(&r, 2);
    form->quality = 26 + signed_golomb(&r);
    signed_golomb(&r);
    signed_golomb(&r);
    get(&r, 2);
    form->repeats = (int)get(&r, 1);
    form->known = r.bad ? 0 : form->known | 2;
}

static void skip_weights(Reader *r, const AvcForm *form, int refs) {
    int i, k;
    for (i = 0; i < refs && !r->bad; i++) {
        if (get(r, 1)) golomb(r), golomb(r);
        if (form->colours && !form->planes && get(r, 1)) {
            for (k = 0; k < 4; k++) golomb(r);
        }
    }
}

int avc_quality(const AvcForm *form, const Nal *nal) {
    enum { P, B, I }; /* виды кадров */
    uint8_t plain[128];
    Reader r = {plain, 0, 0, 0};
    const int key = nal->size && (nal->data[0] & 31) == AVC_KEY;
    int kind, field = 0, refs[2], list, value;
    uint32_t code;
    if (form->known != 3 || form->odd || nal->size < 4 || (!key && (nal->data[0] & 31) != 1)) return -1;
    r.bits = undress(nal->data, nal->size, plain, sizeof plain) * 8;
    if (golomb(&r)) return -1; /* кадр начался в другом куске */
    kind = (int)(golomb(&r) % 5);
    if (kind > I) kind = kind == 3 ? P : I;
    golomb(&r);
    if (form->planes) get(&r, 2);
    get(&r, form->number_bits);
    if (!form->frames_only && (field = (int)get(&r, 1)) != 0) get(&r, 1);
    if (key) golomb(&r);
    if (form->order_kind == 0) {
        get(&r, form->order_bits);
        if (form->order_extra && !field) golomb(&r);
    } else if (form->order_kind == 1 && !form->order_fixed) {
        golomb(&r);
        if (form->order_extra && !field) golomb(&r);
    }
    if (form->repeats) golomb(&r);
    if (kind == B) get(&r, 1);
    refs[0] = form->refs[0], refs[1] = form->refs[1];
    if (kind != I && get(&r, 1)) {
        refs[0] = (int)golomb(&r) + 1;
        if (kind == B) refs[1] = (int)golomb(&r) + 1;
    }
    for (list = 0; list < (kind == B ? 2 : kind == P ? 1 : 0); list++) {
        if (get(&r, 1)) {
            while ((code = golomb(&r)) != 3 && !r.bad) golomb(&r);
        }
    }
    if ((form->weighted && kind == P) || (form->weighted_both == 1 && kind == B)) {
        golomb(&r);
        if (form->colours && !form->planes) golomb(&r);
        skip_weights(&r, form, refs[0]);
        if (kind == B) skip_weights(&r, form, refs[1]);
    }
    if (nal->data[0] >> 5 & 3) { /* на этот кадр будут ссылаться */
        if (key) {
            get(&r, 2);
        } else if (get(&r, 1)) {
            while ((code = golomb(&r)) != 0 && !r.bad) {
                if (code != 5) golomb(&r);
                if (code == 3) golomb(&r);
            }
        }
    }
    if (form->cabac && kind != I) golomb(&r);
    value = form->quality + signed_golomb(&r);
    return r.bad || value < 0 || value > 51 ? -1 : value;
}
