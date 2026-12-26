/* Коробки mp4 описаны в ISO/IEC 14496-12 (сам файл), 14496-15 (H.264 в нём) и 14496-14 (AAC в нём). */
#include "mp4.h"

#include <stdlib.h>
#include <string.h>

#define FRAGMENT MP4_SCALE /* кусок живой записи не короче секунды */
#define KEY 0x80000000u    /* пометка в размере: с этого кадра можно начинать показ */

/* --- растущий кусок памяти ------------------------------------------------------------------------- */

typedef struct {
    uint8_t *data;
    size_t size, room;
    int bad;
} Heap;

static int grow(Heap *h, size_t more) {
    size_t room = h->room ? h->room : 4096;
    uint8_t *data;
    if (h->bad) return 0;
    while (room < h->size + more) room *= 2;
    if (room != h->room) {
        data = realloc(h->data, room);
        if (!data) {
            h->bad = 1;
            return 0;
        }
        h->data = data;
        h->room = room;
    }
    return 1;
}

static void raw(Heap *h, const void *data, size_t size) {
    if (!size || !grow(h, size)) return;
    memcpy(h->data + h->size, data, size);
    h->size += size;
}

static void num(Heap *h, uint64_t value, int bytes) {
    uint8_t out[8];
    int i;
    for (i = 0; i < bytes; i++) out[i] = (uint8_t)(value >> 8 * (bytes - 1 - i));
    raw(h, out, bytes);
}

static void nums(Heap *h, int count, const uint32_t *values) {
    while (count--) num(h, *values++, 4);
}

static size_t box(Heap *h, const char *name) {
    size_t at = h->size;
    num(h, 0, 4);
    raw(h, name, 4);
    return at;
}

static size_t full(Heap *h, const char *name, uint32_t version_flags) {
    size_t at = box(h, name);
    num(h, version_flags, 4);
    return at;
}

static void patch(Heap *h, size_t at, uint32_t value) {
    int i;
    if (h->bad) return;
    for (i = 0; i < 4; i++) h->data[at + i] = (uint8_t)(value >> 8 * (3 - i));
}

static void end(Heap *h, size_t at) { patch(h, at, (uint32_t)(h->size - at)); }

/* --- дорожки ----------------------------------------------------------------------------------------- */

typedef struct {
    uint32_t size, length; /* в size верхний бит: ключевой */
    int32_t shift;
} Piece;

typedef struct {
    uint64_t place;
    uint32_t count;
} Chunk;

typedef struct {
    Heap pieces, chunks; /* Piece и Chunk подряд */
    uint64_t length, sent; /* вся длина и сколько из неё уже в кусках живой записи */
    size_t written;        /* столько кусков уже в файле */
    Heap data;             /* а эти ещё нет */
} Track;

struct Mp4 {
    FILE *file;
    Mp4Form form;
    uint8_t *head;
    Track picture, sound;
    int64_t first, last;  /* время первого и последнего кадра */
    uint64_t place;       /* столько байт уже в файле */
    uint64_t hole;        /* здесь лежит заготовка, которая потом спрячет куски */
    uint32_t number;
    int last_track, failed, moved;
};

#define PIECES(t) ((Piece *)(t)->pieces.data)
#define COUNT(t) ((t)->pieces.size / sizeof(Piece))
#define CHUNKS(t) ((Chunk *)(t)->chunks.data)
#define CHUNK_COUNT(t) ((t)->chunks.size / sizeof(Chunk))

static void add(Track *t, uint32_t size, uint32_t length, int32_t shift) {
    Piece piece;
    piece.size = size, piece.length = length, piece.shift = shift;
    raw(&t->pieces, &piece, sizeof piece);
    t->length += length;
}

static void add_chunk(Track *t, uint64_t place, uint32_t count) {
    Chunk chunk;
    memset(&chunk, 0, sizeof chunk);
    chunk.place = place, chunk.count = count;
    raw(&t->chunks, &chunk, sizeof chunk);
}

/* Длина кадра известна, только когда пришёл следующий. */
static void next_frame(Mp4 *m, uint32_t size, int64_t when, int32_t shift, int key) {
    Track *t = &m->picture;
    size_t count = COUNT(t);
    if (count && !t->pieces.bad) {
        Piece *last = PIECES(t) + count - 1;
        int64_t length = when - m->last;
        if (length < 1) length = 1; /* время не ходит назад */
        t->length += (uint32_t)length - last->length;
        last->length = (uint32_t)length;
        when = m->last + length;
    } else {
        m->first = when;
    }
    m->last = when;
    add(t, size | (key ? KEY : 0), MP4_SCALE / m->form.fps, shift);
}

/* --- оглавление ----------------------------------------------------------------------------------------- */

static void matrix(Heap *h) {
    static const uint32_t one[9] = {0x10000, 0, 0, 0, 0x10000, 0, 0, 0, 0x40000000};
    nums(h, 9, one);
}

static void descriptor(Heap *h, int tag, int size) {
    num(h, tag, 1);
    num(h, size, 1);
}

static void picture_entry(Heap *h, const Mp4 *m) {
    size_t at = box(h, "avc1"), inner;
    num(h, 1, 8);
    num(h, 0, 8);
    num(h, 0, 8);
    num(h, m->form.width, 2);
    num(h, m->form.height, 2);
    num(h, 0x00480000, 4);
    num(h, 0x00480000, 4);
    num(h, 0, 4);
    num(h, 1, 2);
    {
        uint8_t name[32] = {0};
        raw(h, name, sizeof name);
    }
    num(h, 0x0018FFFF, 4);
    inner = box(h, "avcC");
    raw(h, m->head, m->form.head_size);
    end(h, inner);
    inner = box(h, "colr");
    raw(h, "nclx", 4);
    num(h, 0x000100010001, 6); /* BT.709 */
    num(h, 0, 1);              /* обычный размах 16-235 */
    end(h, inner);
    inner = box(h, "pasp");
    num(h, 1, 4);
    num(h, 1, 4);
    end(h, inner);
    end(h, at);
}

static void sound_entry(Heap *h) {
    size_t at = box(h, "mp4a"), inner;
    num(h, 1, 8);
    num(h, 0, 8);
    num(h, 2, 2);
    num(h, 16, 2);
    num(h, 0, 4);
    num(h, (uint32_t)MP4_RATE << 16, 4);
    inner = full(h, "esds", 0);
    descriptor(h, 3, 25);
    num(h, 0, 3);
    descriptor(h, 4, 17);
    num(h, 0x4015, 2);
    num(h, 0, 3);
    num(h, 0, 4);
    num(h, 0, 4);
    descriptor(h, 5, 2);
    num(h, 0x1190, 2); /* AAC-LC, 48 кГц, два канала */
    descriptor(h, 6, 1);
    num(h, 2, 1);
    end(h, inner);
    end(h, at);
}

/* Одинаковые соседи хранятся одной строкой. */
static void times(Heap *h, const Track *t, int shifts) {
    size_t at = full(h, shifts ? "ctts" : "stts", 0), count_at = h->size, i, n = COUNT(t);
    uint32_t rows = 0, run = 0, value = 0;
    num(h, 0, 4);
    for (i = 0; i < n; i++) {
        uint32_t now = shifts ? (uint32_t)PIECES(t)[i].shift : PIECES(t)[i].length;
        if (run && now == value) {
            run++;
            continue;
        }
        if (run) num(h, run, 4), num(h, value, 4), rows++;
        run = 1, value = now;
    }
    if (run) num(h, run, 4), num(h, value, 4), rows++;
    patch(h, count_at, rows);
    end(h, at);
}

static void sizes(Heap *h, const Track *t) {
    size_t at = full(h, "stsz", 0), i, n = COUNT(t);
    num(h, 0, 4);
    num(h, n, 4);
    for (i = 0; i < n; i++) num(h, PIECES(t)[i].size & ~KEY, 4);
    end(h, at);
}

static void keys(Heap *h, const Track *t) {
    size_t at = full(h, "stss", 0), count_at = h->size, i, n = COUNT(t);
    uint32_t rows = 0;
    num(h, 0, 4);
    for (i = 0; i < n; i++) {
        if (PIECES(t)[i].size & KEY) num(h, i + 1, 4), rows++;
    }
    patch(h, count_at, rows);
    end(h, at);
}

static void chunks(Heap *h, const Track *t, uint64_t base) {
    size_t at = full(h, "stsc", 0), count_at = h->size, i, n = CHUNK_COUNT(t);
    uint32_t rows = 0, last = 0;
    int wide = n && base + CHUNKS(t)[n - 1].place > 0xFFFFFFFFu;
    num(h, 0, 4);
    for (i = 0; i < n; i++) {
        if (CHUNKS(t)[i].count == last) continue;
        last = CHUNKS(t)[i].count;
        num(h, i + 1, 4);
        num(h, last, 4);
        num(h, 1, 4);
        rows++;
    }
    patch(h, count_at, rows);
    end(h, at);
    at = full(h, wide ? "co64" : "stco", 0);
    num(h, n, 4);
    for (i = 0; i < n; i++) num(h, base + CHUNKS(t)[i].place, wide ? 8 : 4);
    end(h, at);
}

static int shifted(const Track *t) {
    size_t i, n = COUNT(t);
    for (i = 0; i < n; i++) {
        if (PIECES(t)[i].shift) return 1;
    }
    return 0;
}

static void dates(Heap *h, const Mp4 *m) {
    uint64_t made = m->form.made ? m->form.made + 2082844800u : 0; /* в mp4 время идёт с 1904 года */
    num(h, made, 8);
    num(h, made, 8);
}

/* whole 0: только описание дорожек, сами куски идут следом. */
static void track(Heap *h, const Mp4 *m, int sound, int whole, uint64_t base) {
    const Track *t = sound ? &m->sound : &m->picture;
    uint32_t scale = sound ? MP4_RATE : MP4_SCALE;
    uint64_t length = whole ? t->length : 0;
    size_t at = box(h, "trak"), media, info, inner, table;
    inner = full(h, "tkhd", 0x01000003); /* времена по 8 байт */
    dates(h, m);
    num(h, sound ? 2 : 1, 4);
    num(h, 0, 4);
    num(h, length * 1000 / scale, 8);
    num(h, 0, 8);
    num(h, 0, 4);
    num(h, sound ? 0x01000000 : 0, 4);
    matrix(h);
    num(h, sound ? 0 : (uint32_t)m->form.width << 16, 4);
    num(h, sound ? 0 : (uint32_t)m->form.height << 16, 4);
    end(h, inner);
    media = box(h, "mdia");
    inner = full(h, "mdhd", 0x01000000);
    dates(h, m);
    num(h, scale, 4);
    num(h, length, 8);
    num(h, 0x55C40000, 4); /* язык не указан */
    end(h, inner);
    inner = full(h, "hdlr", 0);
    num(h, 0, 4);
    raw(h, sound ? "soun" : "vide", 4);
    num(h, 0, 8);
    num(h, 0, 4);
    raw(h, sound ? "Sound" : "Video", 6);
    end(h, inner);
    info = box(h, "minf");
    inner = full(h, sound ? "smhd" : "vmhd", sound ? 0 : 1);
    num(h, 0, sound ? 4 : 8);
    end(h, inner);
    inner = box(h, "dinf");
    table = full(h, "dref", 0);
    num(h, 1, 4);
    end(h, full(h, "url ", 1));
    end(h, table);
    end(h, inner);
    table = box(h, "stbl");
    inner = full(h, "stsd", 0);
    num(h, 1, 4);
    if (sound) sound_entry(h);
    else picture_entry(h, m);
    end(h, inner);
    if (whole) {
        times(h, t, 0);
        if (!sound && shifted(t)) times(h, t, 1);
        if (!sound) keys(h, t);
        chunks(h, t, base);
        sizes(h, t);
    } else {
        static const char *const empty[4] = {"stts", "stsc", "stsz", "stco"};
        int i;
        for (i = 0; i < 4; i++) {
            inner = full(h, empty[i], 0);
            num(h, 0, i == 2 ? 8 : 4);
            end(h, inner);
        }
    }
    end(h, table);
    end(h, info);
    end(h, media);
    end(h, at);
}

static void movie(Heap *h, const Mp4 *m, int whole, uint64_t base) {
    size_t at = box(h, "moov"), inner, one;
    uint64_t length = whole ? m->picture.length * 1000 / MP4_SCALE : 0;
    int i, count = m->form.sound ? 2 : 1;
    inner = full(h, "mvhd", 0x01000000);
    dates(h, m);
    num(h, 1000, 4);
    num(h, length, 8);
    num(h, 0x00010000, 4);
    num(h, 0x0100, 2);
    num(h, 0, 8);
    num(h, 0, 2);
    matrix(h);
    for (i = 0; i < 6; i++) num(h, 0, 4);
    num(h, count + 1, 4);
    end(h, inner);
    for (i = 0; i < count; i++) track(h, m, i, whole, base);
    if (!whole) {
        inner = box(h, "mvex");
        for (i = 0; i < count; i++) {
            one = full(h, "trex", 0);
            num(h, i + 1, 4);
            num(h, 1, 4);
            num(h, 0, 8);
            num(h, 0, 4);
            end(h, one);
        }
        end(h, inner);
    }
    end(h, at);
}

static void type(Heap *h, int live) {
    size_t at = box(h, "ftyp");
    raw(h, "isom", 4);
    num(h, 0x200, 4);
    raw(h, live ? "isomiso6iso2avc1mp41" : "isomiso2avc1mp41", live ? 20 : 16);
    end(h, at);
}

/* --- живая запись ------------------------------------------------------------------------------------------ */

static int store(Mp4 *m, const void *data, size_t size) {
    if (m->failed) return 0;
    if (size && fwrite(data, 1, size, m->file) != size) {
        m->failed = 1;
        return 0;
    }
    m->place += size;
    return 1;
}

static Mp4 *make(const Mp4Form *form) {
    Mp4 *m = calloc(1, sizeof *m);
    if (!m) return NULL;
    m->form = *form;
    m->head = malloc(form->head_size ? form->head_size : 1);
    m->last_track = -1;
    if (!m->head) {
        free(m);
        return NULL;
    }
    memcpy(m->head, form->head, form->head_size);
    return m;
}

static int destroy(Mp4 *m) {
    int fine = !m->failed;
    free(m->picture.pieces.data);
    free(m->picture.chunks.data);
    free(m->picture.data.data);
    free(m->sound.pieces.data);
    free(m->sound.chunks.data);
    free(m->sound.data.data);
    free(m->head);
    free(m);
    return fine;
}

Mp4 *mp4_open(FILE *file, const Mp4Form *form) {
    Mp4 *m = make(form);
    Heap h = {0};
    if (!m) return NULL;
    m->file = file;
    type(&h, 1);
    m->hole = h.size;
    num(&h, 16, 4); /* пустая коробка: в конце она превратится в одну большую с данными внутри */
    raw(&h, "free", 4);
    num(&h, 0, 8);
    movie(&h, m, 0, 0);
    if (h.bad || !store(m, h.data, h.size) || fflush(file)) {
        free(h.data);
        destroy(m);
        return NULL;
    }
    free(h.data);
    return m;
}

static size_t part(Heap *h, const Mp4 *m, int sound, size_t *data_at) {
    const Track *t = sound ? &m->sound : &m->picture;
    size_t i, n = COUNT(t), at, inner;
    int shift = !sound && m->moved;
    at = box(h, "traf");
    inner = full(h, "tfhd", 0x020000);
    num(h, sound ? 2 : 1, 4);
    end(h, inner);
    inner = full(h, "tfdt", 0x01000000);
    num(h, t->sent, 8);
    end(h, inner);
    inner = full(h, "trun", (shift ? 0x01000000u : 0) | 0x000701 | (shift ? 0x800 : 0));
    num(h, n - t->written, 4);
    *data_at = h->size;
    num(h, 0, 4);
    for (i = t->written; i < n; i++) {
        const Piece *p = PIECES(t) + i;
        num(h, p->length, 4);
        num(h, p->size & ~KEY, 4);
        num(h, sound || p->size & KEY ? 0x02000000 : 0x01010000, 4);
        if (shift) num(h, (uint32_t)p->shift, 4);
    }
    end(h, inner);
    end(h, at);
    return n - t->written;
}

/* Всё, что накопилось, уходит в файл одним куском. */
static int flush(Mp4 *m) {
    Heap h = {0};
    size_t at, inner, first = 0, second = 0, pictures, sounds = 0;
    uint64_t start = m->place;
    if (m->picture.pieces.bad || m->sound.pieces.bad || m->picture.data.bad || m->sound.data.bad) m->failed = 1;
    if (m->failed) return 0;
    if (COUNT(&m->picture) == m->picture.written && COUNT(&m->sound) == m->sound.written) return 1;
    at = box(&h, "moof");
    inner = full(&h, "mfhd", 0);
    num(&h, ++m->number, 4);
    end(&h, inner);
    pictures = part(&h, m, 0, &first);
    if (m->form.sound && COUNT(&m->sound) > m->sound.written) sounds = part(&h, m, 1, &second);
    end(&h, at);
    patch(&h, first, (uint32_t)(h.size + 8));
    if (second) patch(&h, second, (uint32_t)(h.size + 8 + m->picture.data.size));
    start += h.size + 8;
    num(&h, 8 + m->picture.data.size + m->sound.data.size, 4);
    raw(&h, "mdat", 4);
    if (h.bad) m->failed = 1;
    store(m, h.data, h.size);
    free(h.data);
    store(m, m->picture.data.data, m->picture.data.size);
    store(m, m->sound.data.data, m->sound.data.size);
    if (!m->failed && fflush(m->file)) m->failed = 1;
    if (pictures) add_chunk(&m->picture, start, (uint32_t)pictures);
    if (sounds) add_chunk(&m->sound, start + m->picture.data.size, (uint32_t)sounds);
    m->picture.written = COUNT(&m->picture), m->picture.sent = m->picture.length, m->picture.data.size = 0;
    m->sound.written = COUNT(&m->sound), m->sound.sent = m->sound.length, m->sound.data.size = 0;
    return !m->failed;
}

int mp4_picture(Mp4 *m, const void *data, uint32_t size, int64_t when, int32_t shift, int key) {
    Track *t = &m->picture;
    size_t count = COUNT(t);
    int fine = 1;
    if (!count && !key) return 1; /* с середины показ не начать */
    if (shift) m->moved = 1;
    next_frame(m, size, when, shift, key);
    if (key && count > t->written && t->length - t->sent - MP4_SCALE / m->form.fps >= FRAGMENT) {
        Piece fresh = PIECES(t)[count];
        t->pieces.size -= sizeof fresh; /* новый кадр открывает уже следующий кусок */
        t->length -= fresh.length;
        fine = flush(m);
        add(t, fresh.size, fresh.length, fresh.shift);
    }
    raw(&t->data, data, size);
    return fine && !m->failed;
}

int mp4_sound(Mp4 *m, const void *data, uint32_t size) {
    if (!m->form.sound) return 1;
    add(&m->sound, size, MP4_PIECE, 0);
    raw(&m->sound.data, data, size);
    return !m->failed;
}

int mp4_close(Mp4 *m) {
    Heap h = {0};
    uint64_t whole;
    if (flush(m) && COUNT(&m->picture)) {
        movie(&h, m, 1, 0);
        whole = m->place - m->hole;
        if (h.bad) m->failed = 1;
        store(m, h.data, h.size);
        free(h.data);
        if (!m->failed && fflush(m->file)) m->failed = 1;
        if (!m->failed) { /* оглавление уже на месте, теперь прячем куски: одна запись в 16 байт */
            Heap cover = {0};
            num(&cover, 1, 4);
            raw(&cover, "mdat", 4);
            num(&cover, whole, 8);
#ifdef _WIN32
            if (cover.bad || _fseeki64(m->file, (int64_t)m->hole, SEEK_SET)) m->failed = 1;
#else
            if (cover.bad || fseeko(m->file, (off_t)m->hole, SEEK_SET)) m->failed = 1;
#endif
            if (!m->failed && (fwrite(cover.data, 1, 16, m->file) != 16 || fflush(m->file))) m->failed = 1;
            free(cover.data);
        }
    }
    return destroy(m);
}

/* --- готовый отрезок ------------------------------------------------------------------------------------------ */

Mp4 *mp4_plan(const Mp4Form *form) { return make(form); }

static void plan(Mp4 *m, int sound, uint32_t size) {
    Track *t = sound ? &m->sound : &m->picture;
    if (m->last_track != sound) add_chunk(t, m->place, 0);
    if (!t->chunks.bad) CHUNKS(t)[CHUNK_COUNT(t) - 1].count++;
    m->last_track = sound;
    m->place += size;
}

void mp4_plan_picture(Mp4 *m, uint32_t size, int64_t when, int32_t shift, int key) {
    if (!COUNT(&m->picture) && !key) return;
    next_frame(m, size, when, shift, key);
    plan(m, 0, size);
}

void mp4_plan_sound(Mp4 *m, uint32_t size) {
    if (!m->form.sound) return;
    add(&m->sound, size, MP4_PIECE, 0);
    plan(m, 1, size);
}

int mp4_begin(Mp4 *m, FILE *file) {
    Heap h = {0};
    uint64_t data = m->place;
    size_t before = 0;
    int turn;
    m->file = file;
    m->place = 0;
    for (turn = 0; turn < 4; turn++) { /* места зависят от размера оглавления, а он от мест */
        h.size = 0;
        type(&h, 0);
        movie(&h, m, 1, before + 16);
        if (h.size == before) break;
        before = h.size;
    }
    num(&h, 1, 4);
    raw(&h, "mdat", 4);
    num(&h, data + 16, 8);
    if (h.bad || m->picture.pieces.bad || m->sound.pieces.bad || m->picture.chunks.bad || m->sound.chunks.bad) m->failed = 1;
    store(m, h.data, h.size);
    free(h.data);
    return !m->failed;
}

int mp4_data(Mp4 *m, const void *data, uint32_t size) { return store(m, data, size); }

int mp4_end(Mp4 *m) {
    if (!m->failed && fflush(m->file)) m->failed = 1;
    return destroy(m);
}

uint64_t mp4_size(const Mp4 *m) { return m->place + m->picture.data.size + m->sound.data.size; }

double mp4_length(const Mp4 *m) { return (double)m->picture.length / MP4_SCALE; }
