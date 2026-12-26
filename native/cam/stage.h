/* Сцена: следит, чтобы на видео была картинка, а не чёрный экран.
 *
 * Способов смотреть два, и у каждого свои слепые пятна: то игра в полном экране, то защищённое окно.
 * Один ослеп: сцена сама пробует второй и остаётся на том, который видит.
 * Где Windows не даёт спрятать жёлтую рамку, игру во весь экран снимаем с экрана: там рамки нет.
 */
#ifndef NIGIMI_STAGE_H
#define NIGIMI_STAGE_H

#include <utility>

#include "look.h"

/* Маленькая копия кадра в памяти: её показывает Nigimi, и по ней видно, что экран чёрный. */
class Glance {
public:
    Glance(Painter &painter, UINT width, UINT height, int late) : painter_(painter), back_(painter.gpu, late) {
        canvas_.width = width, canvas_.height = height;
    }
    void put(const Sheet &picture);
    /* Забирает готовую копию, если она уже есть. */
    bool take();

    UINT width() const { return canvas_.width; }
    UINT height() const { return canvas_.height; }
    std::vector<uint8_t> pixels; /* BGRA подряд */
    bool dark = false;

private:
    Painter &painter_;
    Canvas canvas_;
    Back back_;
};

class Stage {
public:
    Stage(Painter &painter, const Aim &aim, bool game);

    /* Берёт свежий кадр. false: ничего нового. */
    bool look();
    /* Последний увиденный кадр, nullptr: его ещё не было. */
    const Sheet *picture() const { return eye_ && eye_->seen ? &eye_->picture : nullptr; }
    /* Раз в полсекунды: чёрная ли картинка. Здесь и решается, не пора ли смотреть по-другому. */
    void judge(bool dark);
    /* Окно закрыли. */
    bool gone() const { return aim_.window && !IsWindow(aim_.window); }
    /* Уже несколько секунд не видно ничего ни одним способом. */
    bool blind() const { return blind_since_ && now() - blind_since_ > SECOND * 4; }
    /* Сколько новых кадров пришло с прошлого вопроса. */
    int fresh() { return std::exchange(fresh_, 0); }
    const char *way() const { return !eye_ ? "none" : by_window_ ? "window" : "screen"; }

private:
    std::unique_ptr<Eye> open(bool by_window);
    bool allowed(bool by_window) const;
    void swap();

    Painter &painter_;
    const Aim aim_;
    const bool game_;
    const bool framed_; /* окно Windows обведёт жёлтой рамкой, и убрать её нельзя: так в Windows 10 */
    bool by_window_;
    std::unique_ptr<Eye> eye_, other_;
    std::unique_ptr<Glance> trial_;
    int64_t opened_ = 0, blind_since_ = 0, tried_ = 0, retry_ = 0, pause_ = SECOND * 4;
    bool frozen_ = false, swapped_ = false;
    int fresh_ = 0;
};

#endif
