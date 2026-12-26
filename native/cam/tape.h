/* Лента: складывает сжатое в файл и помнит последние минуты.
 *
 * Всё, что связано с диском, делает отдельный поток, поэтому медленный диск съёмку не тормозит.
 */
#ifndef NIGIMI_TAPE_H
#define NIGIMI_TAPE_H

#include <condition_variable>
#include <deque>

#include "press.h"

struct Reel {
    Shape shape;
    bool sound = true;
    UINT sound_rate = 128000;
    int keep = 0;       /* столько последних секунд помнить, 0: не помнить */
    std::wstring ring;  /* файл, в котором они лежат */
    int64_t began = 0;  /* когда началась съёмка: секунды с 1970 года */
};

class Tape {
public:
    explicit Tape(const Reel &reel);
    ~Tape(); /* дописывает всё, что начато */

    /* Моменты здесь в долях 1/90000 от начала съёмки. */
    void put(Piece &&piece);
    void start(const std::wstring &path, int64_t from); /* с первого ключевого кадра не раньше from */
    void stop(int64_t until);
    void save(int seconds, const std::wstring &path, int64_t until);
    void end(int64_t until); /* картинки больше не будет */

    /* Ещё есть что дописать. */
    bool busy() const { return busy_; }

    /* Для Nigimi: длина и размер файла, сколько секунд помним. */
    std::atomic<double> length{0}, kept{0};
    std::atomic<uint64_t> bytes{0};

private:
    struct Order {
        enum What { PIECE, START, STOP, SAVE, END } what = PIECE;
        Piece piece;
        std::wstring path;
        int64_t when = 0;
        int seconds = 0;
    };
    struct Film;
    class Ring;

    void order(Order &&order);
    void work();
    void obey(Order &order);
    void picture(const Piece &piece);
    void sound(const Piece &piece);
    void open(const Piece &piece);
    void write_sound(const Piece &piece);
    void close();
    void broken(const char *where, DWORD code);
    void settle();
    void keep(const Piece &piece);
    void cut(const Order &order);
    bool heard(int64_t until) const;

    const Reel reel_;
    std::mutex lock_;
    std::condition_variable ready_;
    std::deque<Order> queue_;
    size_t waiting_ = 0;
    bool full_ = false, over_ = false;
    std::atomic<bool> busy_{false};

    /* Дальше всё трогает только поток ленты. */
    std::unique_ptr<Film> film_;
    std::shared_ptr<Ring> ring_;
    std::wstring next_path_;
    int64_t next_from_ = 0;
    int64_t seen_ = -1, sounds_ = 0; /* последний кадр и число пришедших кусков звука */
    bool ended_ = false;
    int64_t end_ = 0, last_call_ = 0; /* где картинка кончилась и сколько ещё ждать звук */
    std::deque<Piece> recent_;       /* последние секунды звука: картинка может прийти позже него */
    struct Wait {
        Order order;
        int64_t deadline;
    };
    std::vector<Wait> saves_;
    std::vector<std::thread> savers_;
    std::thread worker_;
};

#endif
