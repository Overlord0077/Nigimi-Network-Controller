/* Сжимает звук в AAC-LC: 48 кГц, стерео. Кодировщик Windows звук не сдвигает: проверено щелчком в известном месте. */
#ifndef NIGIMI_AAC_H
#define NIGIMI_AAC_H

#include "press.h"

constexpr int RATE = 48000, BLOCK = 1024; /* отсчётов в секунду и в одном куске */

class Aac {
public:
    virtual ~Aac() = default;
    /* Берёт BLOCK пар отсчётов и отдаёт куски по мере готовности. */
    virtual void put(const float *sound, const Press::Take &take) = 0;
};

/* rate: 96, 128, 160 или 192 тысячи бит в секунду. */
std::unique_ptr<Aac> open_aac(UINT rate);

#endif
