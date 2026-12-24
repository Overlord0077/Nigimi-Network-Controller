/* Одинаковая работа для любого процессора: по тому, сколько раз он её успел, видно его скорость. */
#ifndef NIGIMI_WORK_H
#define NIGIMI_WORK_H
#include <stdint.h>

typedef struct Work Work;

Work *work_new(uint32_t seed); /* 0, если не хватило памяти */
void work_free(Work *work);
uint32_t work_turn(Work *work); /* один заход, у современного процессора меньше миллисекунды */

/* Кольцо из count мест, где каждое указывает на следующее вразброс: так меряют задержку памяти. */
void chain_fill(uint32_t *place, uint32_t count, uint32_t seed);
uint32_t chain_walk(const uint32_t *place, uint32_t from, uint32_t steps);

uint64_t sum_block(const uint64_t *data, uint32_t count); /* читает подряд, count кратно 8 */
void noise(uint8_t *data, uint32_t size, uint64_t seed);  /* несжимаемые данные, size кратен 8 */
#endif
