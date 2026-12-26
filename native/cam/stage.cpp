#include "stage.h"

#include <shellapi.h>

#include <algorithm>
#include <utility>

namespace {

constexpr int NIGHT = 12; /* всё темнее этого считаем чёрным */

/* Окно впереди и закрывает весь монитор: только тогда снимок экрана показывает именно его. */
bool on_top(HWND window, HMONITOR monitor) {
    MONITORINFO info{};
    RECT area;
    POINT corner{};
    info.cbSize = sizeof info;
    if (GetForegroundWindow() != window || IsIconic(window) || !GetClientRect(window, &area) || !ClientToScreen(window, &corner) ||
        !GetMonitorInfoW(monitor, &info))
        return false;
    const RECT &all = info.rcMonitor;
    return corner.x <= all.left && corner.y <= all.top && corner.x + area.right >= all.right && corner.y + area.bottom >= all.bottom;
}

/* Какая-то игра забрала экран себе целиком. */
bool taken() {
    QUERY_USER_NOTIFICATION_STATE state;
    return SUCCEEDED(SHQueryUserNotificationState(&state)) && state == QUNS_RUNNING_D3D_FULL_SCREEN;
}

}  // namespace

void Glance::put(const Sheet &picture) { back_.put(painter_.fit(picture, picture.width, picture.height, canvas_).texture.Get(), 0); }

bool Glance::take() {
    return back_.take([this](const D3D11_MAPPED_SUBRESOURCE &from, int64_t) {
        const size_t row = (size_t)canvas_.width * 4;
        uint8_t top = 0;
        pixels.resize(row * canvas_.height);
        for (UINT y = 0; y < canvas_.height; y++) {
            uint8_t *line = &pixels[row * y];
            memcpy(line, (const uint8_t *)from.pData + (size_t)y * from.RowPitch, row);
            for (size_t x = 0; x < row; x += 4) top = std::max({top, line[x], line[x + 1], line[x + 2]});
        }
        dark = top < NIGHT;
    });
}

Stage::Stage(Painter &painter, const Aim &aim, bool game)
    : painter_(painter), aim_(aim), game_(game), framed_(game && aim.window && !can_hide_border()),
      by_window_(aim.window && !(framed_ && allowed(false))) {
    try {
        eye_ = open(by_window_);
    } catch (const Fail &fail) { /* первый способ не завёлся совсем: сразу второй */
        say("trouble %s %08lx", fail.where, (unsigned long)fail.code);
        by_window_ = !by_window_;
        eye_ = open(by_window_);
    }
    opened_ = now();
}

std::unique_ptr<Eye> Stage::open(bool by_window) { return by_window ? window_eye(painter_, aim_) : screen_eye(painter_, aim_); }

/* Окно можно снимать с экрана, только пока на экране нет ничего другого. */
bool Stage::allowed(bool by_window) const { return by_window || !aim_.window || on_top(aim_.window, aim_.monitor); }

bool Stage::look() {
    if (other_ && allowed(!by_window_)) other_->look();
    const bool swapped = std::exchange(swapped_, false); /* картинка теперь в другом месте */
    if (!allowed(by_window_) || !eye_->look()) return swapped;
    fresh_++;
    return true;
}

void Stage::judge(bool dark) {
    const int64_t time = now();
    const bool back = framed_ && by_window_ && allowed(false); /* игра снова впереди: с экрана её видно без рамки */
    if (!allowed(by_window_)) { /* человек свернул игру: пробуем вернуться к самому окну */
        blind_since_ = 0;
        frozen_ = true;
    } else {
        frozen_ = game_ && eye_->seen && time - eye_->seen > SECOND * 3 && taken();
        const bool nothing = !eye_->seen && time - opened_ > SECOND * 3 / 2;
        const bool blind = nothing || (eye_->seen && dark);
        if (!blind) blind_since_ = 0;
        else if (!blind_since_) blind_since_ = time;
        if (!blind && !back) pause_ = SECOND * 4;
    }

    if (other_) {
        if (trial_->take() && !trial_->dark && (!frozen_ || other_->frames >= 5 || !allowed(by_window_))) return swap();
        if (time - tried_ > SECOND * 3 / 2) { /* и второй ничего не видит */
            other_.reset();
            trial_.reset();
            retry_ = time + pause_;
            pause_ = std::min<int64_t>(pause_ * 2, SECOND * 30);
        } else if (other_->seen) {
            trial_->put(other_->picture);
        }
        return;
    }
    if ((blind_since_ && time - blind_since_ >= SECOND) || frozen_ || back) {
        if (time < retry_ || !allowed(!by_window_)) return;
        tried_ = time;
        try {
            other_ = open(!by_window_);
            trial_ = std::make_unique<Glance>(painter_, 64, 36, 0);
        } catch (const Fail &) {
            other_.reset();
            retry_ = time + SECOND * 30;
        }
    }
}

void Stage::swap() {
    eye_ = std::move(other_);
    trial_.reset();
    by_window_ = !by_window_;
    opened_ = now();
    blind_since_ = 0;
    frozen_ = false;
    swapped_ = true;
    pause_ = SECOND * 4;
    say("way %s", way());
}
