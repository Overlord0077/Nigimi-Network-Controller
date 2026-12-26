#include "pics.h"

#include <algorithm>

namespace {

constexpr int WIDE = 320, TALL = 180;

/* Уменьшает до карточки, не меняя пропорций. */
void card(int wide, int tall, int &w, int &h) {
    const double scale = std::min({1.0, (double)WIDE / wide, (double)TALL / tall});
    w = std::max((int)(wide * scale) / 2 * 2, 2);
    h = std::max((int)(tall * scale) / 2 * 2, 2);
}

}  // namespace

void Pics::show(const std::string &what, const std::string &which) {
    bool fine = false;
    try {
        fine = what == "window" ? window((HWND)(uintptr_t)strtoull(which.c_str(), nullptr, 0)) : screen(widen(which));
    } catch (const Fail &) {
        gpu_.reset(); /* в следующий раз начнём с чистого листа */
        painter_.reset();
    }
    if (!fine) return say("nothing %s", which.c_str());
    char size[64];
    snprintf(size, sizeof size, " %d %d %zu", width_, height_, pixels_.size());
    send("picture " + which + size, std::move(pixels_));
}

bool Pics::window(HWND window) {
    if (!IsWindow(window) || IsIconic(window) || IsHungAppWindow(window)) return false;
    /* в Windows 10 вокруг окна, которое снимают, мигает жёлтая рамка: просим окно нарисовать себя само */
    if (!can_hide_border() || !can_see_windows()) return shot(window);
    if (!gpu_) {
        gpu_ = Gpu::open(MonitorFromWindow(window, MONITOR_DEFAULTTONEAREST));
        painter_ = std::make_unique<Painter>(gpu_);
    }
    Aim aim;
    aim.window = window;
    aim.inside = true;
    aim.cursor = false;
    const std::unique_ptr<Eye> eye = window_eye(*painter_, aim);
    for (const int64_t until = now() + SECOND * 6 / 10; !eye->look();) {
        if (now() > until) return false;
        Sleep(5);
    }
    card((int)eye->picture.width, (int)eye->picture.height, width_, height_);
    Glance glance(*painter_, width_, height_, 0);
    glance.put(eye->picture);
    if (!glance.take() || glance.dark) return false;
    pixels_ = std::move(glance.pixels);
    return true;
}

bool Pics::shrink(HDC from, int x, int y, int wide, int tall) {
    card(wide, tall, width_, height_);
    BITMAPINFO form{};
    form.bmiHeader = {sizeof(BITMAPINFOHEADER), width_, -height_, 1, 32, BI_RGB, 0, 0, 0, 0, 0};
    void *bits = nullptr;
    const HDC to = CreateCompatibleDC(from);
    const HBITMAP page = CreateDIBSection(to, &form, DIB_RGB_COLORS, &bits, nullptr, 0);
    bool fine = false;
    if (page) {
        const HGDIOBJ old = SelectObject(to, page);
        SetStretchBltMode(to, HALFTONE);
        SetBrushOrgEx(to, 0, 0, nullptr);
        fine = StretchBlt(to, 0, 0, width_, height_, from, x, y, wide, tall, SRCCOPY) != 0;
        GdiFlush();
        if (fine) pixels_.assign((uint8_t *)bits, (uint8_t *)bits + (size_t)width_ * height_ * 4);
        SelectObject(to, old);
        DeleteObject(page);
    }
    DeleteDC(to);
    return fine;
}

bool Pics::shot(HWND window) {
    RECT area;
    if (!GetClientRect(window, &area) || area.right < 16 || area.bottom < 16) return false;
    const HDC screen = GetDC(nullptr), page = CreateCompatibleDC(screen);
    const HBITMAP map = CreateCompatibleBitmap(screen, area.right, area.bottom);
    const HGDIOBJ old = SelectObject(page, map);
    const bool fine = PrintWindow(window, page, PW_CLIENTONLY | 0x2 /* RENDERFULLCONTENT */) && shrink(page, 0, 0, area.right, area.bottom);
    SelectObject(page, old);
    DeleteObject(map);
    DeleteDC(page);
    ReleaseDC(nullptr, screen);
    return fine && std::any_of(pixels_.begin(), pixels_.end(), [](uint8_t one) { return one > 12 && one < 255; });
}

bool Pics::screen(const std::wstring &name) {
    const HDC from = CreateDCW(name.c_str(), name.c_str(), nullptr, nullptr);
    if (!from) return false;
    const bool fine = shrink(from, 0, 0, GetDeviceCaps(from, DESKTOPHORZRES), GetDeviceCaps(from, DESKTOPVERTRES));
    DeleteDC(from);
    return fine;
}
