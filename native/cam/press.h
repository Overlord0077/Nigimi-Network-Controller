/* Сжимает картинку в H.264: силами видеокарты, а если она не умеет, силами процессора. */
#ifndef NIGIMI_PRESS_H
#define NIGIMI_PRESS_H

#include "paint.h"

/* Готовый кусок: сжатый кадр или сжатый звук. */
struct Piece {
    bool sound = false, key = false;
    int64_t when = 0;  /* у кадра доли 1/90000 с начала съёмки, у звука номер куска */
    int32_t shift = 0; /* насколько позже кадр показывают */
    std::vector<uint8_t> data;
    std::shared_ptr<const std::vector<uint8_t>> head; /* описание потока, есть у ключевых кадров */
};

struct Shape {
    UINT width = 0, height = 0, fps = 60;
    UINT rate = 0; /* бит в секунду, больше тратить нельзя */
    int calm = 0;  /* не 0: чётче этой грубости (QP) сжимать незачем, спокойная сцена весит меньше */
};

class Press {
public:
    using Take = std::function<void(Piece &&)>;

    virtual ~Press() = default;
    /* Берёт лист размером с видео. false: сжатие не успевает, кадр пропущен. */
    virtual bool put(const Sheet &picture, int64_t number, bool key) = 0;
    /* Отдаёт всё, что ещё внутри. */
    virtual void finish() = 0;

    std::string name;
    bool card = false;         /* сжимает видеокарта */
    std::atomic<int> given{0}; /* столько кадров уже отдано */
};

/* Умеет ли видеокарта сжимать сама. Пусто: не умеет. */
std::string card_press(const Gpu &gpu);

std::unique_ptr<Press> open_press(Painter &painter, const Shape &shape, bool card, Press::Take take);

#endif
