/* Маленькие картинки окон и мониторов: по ним выбирают, что снимать. */
#ifndef NIGIMI_PICS_H
#define NIGIMI_PICS_H

#include "stage.h"

class Pics {
public:
    /* what: window и номер окна или screen и имя монитора. Ответ: картинка или строка nothing. */
    void show(const std::string &what, const std::string &which);

private:
    bool window(HWND window);
    bool screen(const std::wstring &name);
    bool shrink(HDC from, int x, int y, int wide, int tall);
    bool shot(HWND window);

    std::shared_ptr<Gpu> gpu_;
    std::unique_ptr<Painter> painter_;
    std::vector<uint8_t> pixels_;
    int width_ = 0, height_ = 0;
};

#endif
