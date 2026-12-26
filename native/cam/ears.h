/* Уши камеры: игра, музыка Nigimi, остальной компьютер и микрофон. Громкость у каждого своя, а в файл идёт одна дорожка. */
#ifndef NIGIMI_EARS_H
#define NIGIMI_EARS_H

#include "aac.h"

enum Part { GAME, DESK, MUSIC, MIC, PARTS };

struct Listen {
    DWORD program = 0; /* игра: её звук и звук тех, кого она запустила, идёт отдельно. 0: игры нет */
    DWORD owner = 0;   /* Nigimi: её музыка приходит прямо из проигрывателя, а не из колонок */
    std::wstring mic;  /* номер микрофона, пусто: тот, что выбран в Windows */
    bool clean = true; /* убирать из голоса шум */
    float level[PARTS] = {1, 1, 1, 0}; /* громкость, 0: не слушать совсем */
    UINT rate = 128000;
};

/* Кусок музыки, который зазвучит в момент when. Без данных: после этого момента музыки нет. */
struct Score {
    int64_t when = 0;
    UINT rate = RATE, channels = 2;
    float gain = 1;
    std::vector<int16_t> data;
};

class Ears {
public:
    /* zero: момент, с которого начинается съёмка. Куски идут подряд с нулевого. */
    Ears(const Listen &listen, int64_t zero, Press::Take take);
    ~Ears();

    /* В каком куске слышно то, что прозвучало в этот момент (в сотнях наносекунд от начала). */
    static int64_t block_of(int64_t moment);

    /* Это можно менять на ходу. */
    void level(int part, float value);
    void program(DWORD process);
    void music(Score &&score);

    /* Самое громкое с прошлого вопроса, от 0 до 1. */
    float peak(int part) { return peaks_[part].exchange(0); }

private:
    void work(Listen listen, int64_t zero);

    Press::Take take_;
    std::atomic<float> levels_[PARTS], peaks_[PARTS] = {};
    std::atomic<DWORD> program_;
    std::mutex lock_;
    std::vector<Score> scores_;
    Signal over_{true};
    std::thread worker_;
};

#endif
