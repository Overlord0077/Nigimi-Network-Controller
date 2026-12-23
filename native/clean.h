/* Обработка голоса, одна и та же на любой системе. Кусок: 10 мс, 480 отсчётов от -1 до 1. */
#ifndef NIGIMI_CLEAN_H
#define NIGIMI_CLEAN_H

#define FRAME 480

typedef struct Cleaner Cleaner;

Cleaner *clean_open(void);
void clean_close(Cleaner *it);
/* Обрабатывает кусок на месте и возвращает его громкость. duck: во сколько раз тише, пока играет звук. */
float clean_frame(Cleaner *it, float *piece, int on, float volume, float duck);

#endif
