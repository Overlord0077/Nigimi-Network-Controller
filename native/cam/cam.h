/* Общее для всех частей камеры. */
#ifndef NIGIMI_CAM_H
#define NIGIMI_CAM_H

#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>

#include <d3d11_4.h>
#include <dxgi1_6.h>
#include <wrl/client.h>

#include <atomic>
#include <cstdint>
#include <functional>
#include <memory>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

using Microsoft::WRL::ComPtr;

constexpr int64_t SECOND = 10000000; /* время везде в сотнях наносекунд, как у самой Windows */

struct Fail {
    const char *where;
    HRESULT code;
};

inline void need(HRESULT code, const char *where) {
    if (FAILED(code)) throw Fail{where, code};
}

int64_t now();

/* Строка для Nigimi. Пишет отдельный поток, поэтому съёмка его не ждёт. */
void say(const char *format, ...);
/* Картинка для Nigimi: строка, за ней сразу данные. Прошлая ещё не ушла: эта пропадает. */
void send(const std::string &head, std::vector<uint8_t> data);
void hush(); /* договорить и закончить */

/* Просит Windows не придерживать этот поток. */
class Hurry {
public:
    explicit Hurry(const wchar_t *kind);
    ~Hurry();

private:
    HANDLE task_ = nullptr;
};

/* Событие, которое закроется само. */
class Signal {
public:
    explicit Signal(bool manual = false) : handle_(CreateEventW(nullptr, manual, FALSE, nullptr)) {}
    ~Signal() { CloseHandle(handle_); }
    Signal(const Signal &) = delete;
    Signal &operator=(const Signal &) = delete;
    void set() { SetEvent(handle_); }
    void reset() { ResetEvent(handle_); }
    bool wait(DWORD ms) const { return WaitForSingleObject(handle_, ms) == WAIT_OBJECT_0; }
    operator HANDLE() const { return handle_; }

private:
    HANDLE handle_;
};

/* Видеокарта, которой пользуются все части. */
struct Gpu {
    ComPtr<IDXGIAdapter1> adapter;
    ComPtr<ID3D11Device> device;
    ComPtr<ID3D11DeviceContext> context;
    LUID luid{};
    std::string name;
    bool real = false; /* false: видеокарты нет, рисует процессор */

    /* Берёт ту видеокарту, к которой подключён этот монитор. */
    static std::shared_ptr<Gpu> open(HMONITOR monitor);
};

std::string narrow(const wchar_t *text);
std::wstring widen(const std::string &text);

#endif
