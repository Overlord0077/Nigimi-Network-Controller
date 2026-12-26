/* Глаза камеры: откуда берётся картинка.
 *
 * Окно снимает сама Windows (Windows.Graphics.Capture), весь экран отдаёт видеокарта (Desktop Duplication).
 * В чужие программы и игры ничего не внедряется.
 */
#ifndef NIGIMI_LOOK_H
#define NIGIMI_LOOK_H

#include "paint.h"

/* Монитор и видеокарта, к которой он подключён. */
struct Screen {
    HMONITOR handle = nullptr;
    RECT area{};
    ComPtr<IDXGIAdapter1> adapter;
    ComPtr<IDXGIOutput> output;
    bool turned = false; /* повёрнут набок */
    bool hdr = false;
    float white = 1;     /* во сколько раз приглушить HDR, чтобы белый остался белым */

    static Screen find(HMONITOR monitor);
};

class Eye {
public:
    virtual ~Eye() = default;
    /* Кладёт свежий кадр в picture. false: ничего нового. */
    virtual bool look() = 0;

    Sheet picture;     /* всегда обычные цвета, 8 бит */
    int64_t seen = 0;  /* когда картинка менялась в последний раз, 0: ещё ни разу */
    uint64_t frames = 0;
    HRESULT trouble = S_OK; /* почему сейчас не видно */
};

struct Aim {
    HWND window = nullptr;
    HMONITOR monitor = nullptr;
    bool inside = false; /* у окна снимать только середину, без рамки и заголовка */
    bool cursor = true;
    int64_t pace = 0;    /* чаще кадры не нужны */
};

/* Умеет и окно, и монитор. */
std::unique_ptr<Eye> window_eye(Painter &painter, const Aim &aim);
/* Только монитор, зато видит и то, чего не видит первый способ. */
std::unique_ptr<Eye> screen_eye(Painter &painter, const Aim &aim);

/* Умеет ли эта Windows снимать окна и делать это без жёлтой рамки. */
bool can_see_windows();
bool can_hide_border();

/* Где внутри снятого окна его середина. */
bool middle_of(HWND window, UINT width, UINT height, D3D11_BOX &box);

#endif
