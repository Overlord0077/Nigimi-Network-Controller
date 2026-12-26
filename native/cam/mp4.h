/* Складывает сжатую картинку и звук в файл mp4.
 *
 * Живая запись идёт короткими кусками: выключился компьютер, а всё снятое до последних секунд открывается.
 * Когда запись закончили, в конец дописывается обычное оглавление, и файл понимают монтажные программы и сайты.
 * Готовый отрезок (последние минуты) пишется сразу с оглавлением в начале.
 */
#ifndef NIGIMI_MP4_H
#define NIGIMI_MP4_H

#include <stdint.h>
#include <stdio.h>

#ifdef __cplusplus
extern "C" {
#endif

#define MP4_SCALE 90000   /* столько долей в секунде у картинки */
#define MP4_RATE 48000    /* и у звука */
#define MP4_PIECE 1024    /* сэмплов в одном куске AAC */

typedef struct Mp4 Mp4;

typedef struct {
    int width, height, fps;
    const uint8_t *head; /* avcC */
    int head_size;
    int sound;     /* 1: есть звук, AAC-LC, 48 кГц, стерео */
    uint64_t made; /* когда снято: секунды с 1970 года */
} Mp4Form;

/* Живая запись. Файл остаётся за тем, кто его открыл: закрывать его надо после mp4_close. */
Mp4 *mp4_open(FILE *file, const Mp4Form *form);
/* when: момент в долях секунды, по порядку сжатия. shift: насколько позже кадр показывают (обычно 0). */
int mp4_picture(Mp4 *mp4, const void *data, uint32_t size, int64_t when, int32_t shift, int key);
int mp4_sound(Mp4 *mp4, const void *data, uint32_t size);
/* Дописывает оглавление. 0, если диск не принял: снятое при этом всё равно открывается. */
int mp4_close(Mp4 *mp4);

/* Готовый отрезок: сначала перечислить все куски по порядку, потом записать начало и в том же порядке сами данные. */
Mp4 *mp4_plan(const Mp4Form *form);
void mp4_plan_picture(Mp4 *mp4, uint32_t size, int64_t when, int32_t shift, int key);
void mp4_plan_sound(Mp4 *mp4, uint32_t size);
int mp4_begin(Mp4 *mp4, FILE *file);
int mp4_data(Mp4 *mp4, const void *data, uint32_t size);
int mp4_end(Mp4 *mp4);

uint64_t mp4_size(const Mp4 *mp4);  /* сколько уже в файле */
double mp4_length(const Mp4 *mp4);  /* секунд картинки */

#ifdef __cplusplus
}
#endif
#endif
