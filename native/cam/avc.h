/* Разбор сжатой картинки H.264: ровно столько, сколько нужно, чтобы сложить её в mp4. */
#ifndef NIGIMI_AVC_H
#define NIGIMI_AVC_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

enum { AVC_KEY = 5, AVC_SPS = 7, AVC_PPS = 8, AVC_MARK = 9 };

typedef struct {
    const uint8_t *data;
    uint32_t size;
} Nal;

/* Следующий кусок потока с отметками 00 00 01. at двигается сам, 0 значит, что куски кончились. */
int avc_next(const uint8_t **at, const uint8_t *end, Nal *nal);

/* Переписывает главный заголовок (SPS): цвета в нём подписаны как BT.709 с обычным размахом.
 * Без подписи плееры считают маленькое видео старым телевизионным, и цвета уезжают. Возвращает размер или 0. */
int avc_paint(const uint8_t *sps, uint32_t size, uint8_t *out, uint32_t room);

/* Описание потока для mp4 (avcC). Возвращает размер или 0. */
int avc_head(const Nal *sps, const Nal *pps, uint8_t *out, uint32_t room);

/* То из заголовков, без чего не прочитать начало кадра. Сначала всё по нулям. */
typedef struct {
    int number_bits, order_kind, order_bits, order_fixed, frames_only, planes, colours;     /* из SPS */
    int cabac, order_extra, refs[2], weighted, weighted_both, quality, repeats, odd, known; /* из PPS */
} AvcForm;

void avc_learn(AvcForm *form, const Nal *nal); /* SPS или PPS */
/* Насколько грубо сжат кадр (QP): 0 как есть, 51 одни квадраты. -1: непонятно или это не начало кадра. */
int avc_quality(const AvcForm *form, const Nal *nal);

#ifdef __cplusplus
}
#endif
#endif
