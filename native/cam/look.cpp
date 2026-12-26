#include "look.h"

#include <dwmapi.h>
#include <windows.graphics.directx.direct3d11.interop.h>

#include <algorithm>
#include <utility>

#include "winrt.h"

/* --- монитор ---------------------------------------------------------------------------------------- */

/* Насколько ярким человек сделал обычный белый на экране с HDR. */
static float dim(const wchar_t *device) {
    UINT32 paths = 0, modes = 0;
    if (GetDisplayConfigBufferSizes(QDC_ONLY_ACTIVE_PATHS, &paths, &modes)) return 1;
    std::vector<DISPLAYCONFIG_PATH_INFO> path(paths);
    std::vector<DISPLAYCONFIG_MODE_INFO> mode(modes);
    if (QueryDisplayConfig(QDC_ONLY_ACTIVE_PATHS, &paths, path.data(), &modes, mode.data(), nullptr)) return 1;
    for (UINT32 i = 0; i < paths; i++) {
        DISPLAYCONFIG_SOURCE_DEVICE_NAME name{};
        name.header = {DISPLAYCONFIG_DEVICE_INFO_GET_SOURCE_NAME, sizeof name, path[i].sourceInfo.adapterId, path[i].sourceInfo.id};
        if (DisplayConfigGetDeviceInfo(&name.header) || wcscmp(name.viewGdiDeviceName, device)) continue;
        DISPLAYCONFIG_SDR_WHITE_LEVEL level{};
        level.header = {DISPLAYCONFIG_DEVICE_INFO_GET_SDR_WHITE_LEVEL, sizeof level, path[i].targetInfo.adapterId, path[i].targetInfo.id};
        if (!DisplayConfigGetDeviceInfo(&level.header) && level.SDRWhiteLevel) return 1000.0f / level.SDRWhiteLevel;
    }
    return 1;
}

Screen Screen::find(HMONITOR monitor) {
    ComPtr<IDXGIFactory1> factory;
    need(CreateDXGIFactory1(IID_PPV_ARGS(&factory)), "dxgi");
    Screen out;
    for (UINT a = 0; SUCCEEDED(factory->EnumAdapters1(a, out.adapter.ReleaseAndGetAddressOf())); a++) {
        for (UINT o = 0; SUCCEEDED(out.adapter->EnumOutputs(o, out.output.ReleaseAndGetAddressOf())); o++) {
            DXGI_OUTPUT_DESC desc;
            if (FAILED(out.output->GetDesc(&desc)) || desc.Monitor != monitor) continue;
            out.handle = monitor;
            out.area = desc.DesktopCoordinates;
            out.turned = desc.Rotation > DXGI_MODE_ROTATION_IDENTITY;
            ComPtr<IDXGIOutput6> more;
            DXGI_OUTPUT_DESC1 colour;
            if (SUCCEEDED(out.output.As(&more)) && SUCCEEDED(more->GetDesc1(&colour)))
                out.hdr = colour.ColorSpace == DXGI_COLOR_SPACE_RGB_FULL_G2084_NONE_P2020;
            if (out.hdr) out.white = dim(desc.DeviceName);
            return out;
        }
    }
    out.adapter.Reset();
    out.output.Reset();
    return out;
}

/* --- видеокарта ------------------------------------------------------------------------------------------ */

/* Игра забирает видеокарту целиком, поэтому просим пропускать наши короткие задания вперёд. */
static void go_first(ID3D11Device *device) {
    using Choose = LONG(WINAPI *)(HANDLE, int);
    const HMODULE gdi = GetModuleHandleW(L"gdi32.dll");
    const Choose choose = gdi ? (Choose)(void *)GetProcAddress(gdi, "D3DKMTSetProcessSchedulingPriorityClass") : nullptr;
    if (choose) choose(GetCurrentProcess(), 4); /* HIGH: выше только REALTIME, с ним часть драйверов зависает */
    ComPtr<IDXGIDevice> dxgi;
    if (SUCCEEDED(device->QueryInterface(IID_PPV_ARGS(&dxgi)))) dxgi->SetGPUThreadPriority(7);
}

std::shared_ptr<Gpu> Gpu::open(HMONITOR monitor) {
    static const D3D_FEATURE_LEVEL levels[] = {D3D_FEATURE_LEVEL_11_1, D3D_FEATURE_LEVEL_11_0, D3D_FEATURE_LEVEL_10_1, D3D_FEATURE_LEVEL_10_0};
    constexpr UINT usual = D3D11_CREATE_DEVICE_BGRA_SUPPORT;
    auto gpu = std::make_shared<Gpu>();
    const auto create = [&](IDXGIAdapter *adapter, D3D_DRIVER_TYPE type, UINT flags) {
        return D3D11CreateDevice(adapter, type, nullptr, flags, levels, ARRAYSIZE(levels), D3D11_SDK_VERSION, &gpu->device, nullptr, &gpu->context);
    };
    const Screen screen = Screen::find(monitor);
    HRESULT hr = E_FAIL;
    if (screen.adapter) {
        hr = create(screen.adapter.Get(), D3D_DRIVER_TYPE_UNKNOWN, usual | D3D11_CREATE_DEVICE_VIDEO_SUPPORT);
        if (FAILED(hr)) hr = create(screen.adapter.Get(), D3D_DRIVER_TYPE_UNKNOWN, usual);
    }
    if (FAILED(hr)) need(create(nullptr, D3D_DRIVER_TYPE_WARP, usual), "gpu");

    ComPtr<ID3D11Multithread> threads;
    if (SUCCEEDED(gpu->context.As(&threads))) threads->SetMultithreadProtected(TRUE); /* кодировщик работает в своём потоке */
    ComPtr<IDXGIDevice> dxgi;
    ComPtr<IDXGIAdapter> adapter;
    DXGI_ADAPTER_DESC1 desc{};
    need(gpu->device.As(&dxgi), "gpu");
    need(dxgi->GetAdapter(&adapter), "gpu");
    need(adapter.As(&gpu->adapter), "gpu");
    need(gpu->adapter->GetDesc1(&desc), "gpu");
    gpu->luid = desc.AdapterLuid;
    gpu->name = narrow(desc.Description);
    gpu->real = !(desc.Flags & DXGI_ADAPTER_FLAG_SOFTWARE);
    go_first(gpu->device.Get());
    return gpu;
}

/* --- окно ------------------------------------------------------------------------------------------------ */

bool can_see_windows() {
    ComPtr<winrt::IItemFactory> items;
    ComPtr<winrt::IPoolFactory> pools;
    return SUCCEEDED(winrt::factory(L"Windows.Graphics.Capture.GraphicsCaptureItem", items)) &&
           SUCCEEDED(winrt::factory(L"Windows.Graphics.Capture.Direct3D11CaptureFramePool", pools));
}

bool middle_of(HWND window, UINT width, UINT height, D3D11_BOX &box) {
    RECT whole, inner;
    POINT corner{};
    if (IsIconic(window) || !GetClientRect(window, &inner) || !ClientToScreen(window, &corner) ||
        FAILED(DwmGetWindowAttribute(window, DWMWA_EXTENDED_FRAME_BOUNDS, &whole, sizeof whole)))
        return false;
    const LONG left = std::max(0L, corner.x - whole.left), top = std::max(0L, corner.y - whole.top);
    const LONG right = std::min((LONG)width, left + inner.right), bottom = std::min((LONG)height, top + inner.bottom);
    if (right - left < 16 || bottom - top < 16) return false;
    box = {(UINT)left, (UINT)top, 0, (UINT)right, (UINT)bottom, 1};
    return true;
}

namespace {

constexpr INT32 USUAL = 87, LIGHT = 10; /* B8G8R8A8UIntNormalized и R16G16B16A16Float */

/* Windows сама зовёт нас, когда у окна появился новый кадр. */
class Arrived final : public winrt::IArrived {
public:
    explicit Arrived(std::function<void(winrt::IPool *)> use) : use_(std::move(use)) {}

    void forget() { /* после этого вызовов точно не будет */
        std::lock_guard<std::mutex> hold(lock_);
        use_ = nullptr;
    }
    HRESULT STDMETHODCALLTYPE QueryInterface(REFIID id, void **out) override {
        if (id != __uuidof(IUnknown) && id != __uuidof(IAgileObject) && id != winrt::IArrived::ID) {
            *out = nullptr;
            return E_NOINTERFACE;
        }
        AddRef();
        *out = static_cast<winrt::IArrived *>(this);
        return S_OK;
    }
    ULONG STDMETHODCALLTYPE AddRef() override { return ++count_; }
    ULONG STDMETHODCALLTYPE Release() override {
        const ULONG left = --count_;
        if (!left) delete this;
        return left;
    }
    HRESULT STDMETHODCALLTYPE Invoke(winrt::IPool *pool, IInspectable *) override {
        std::lock_guard<std::mutex> hold(lock_);
        if (use_) use_(pool);
        return S_OK;
    }

private:
    std::atomic<ULONG> count_{1};
    std::mutex lock_;
    std::function<void(winrt::IPool *)> use_;
};

class WindowEye final : public Eye {
public:
    WindowEye(Painter &painter, const Aim &aim) : painter_(painter), aim_(aim) {
        ComPtr<winrt::IItemFactory> items;
        ComPtr<winrt::IPoolFactory> pools;
        need(winrt::factory(L"Windows.Graphics.Capture.GraphicsCaptureItem", items), "capture item");
        need(winrt::factory(L"Windows.Graphics.Capture.Direct3D11CaptureFramePool", pools), "capture pool");
        need(aim.window ? items->CreateForWindow(aim.window, winrt::IItem::ID, (void **)item_.GetAddressOf())
                        : items->CreateForMonitor(aim.monitor, winrt::IItem::ID, (void **)item_.GetAddressOf()),
             "capture target");
        const Screen screen = Screen::find(aim.window ? MonitorFromWindow(aim.window, MONITOR_DEFAULTTONEAREST) : aim.monitor);
        white_ = screen.white;
        format_ = screen.hdr ? LIGHT : USUAL;

        ComPtr<IDXGIDevice> device;
        need(painter.gpu->device.As(&device), "dxgi device");
        need(CreateDirect3D11DeviceFromDXGIDevice(device.Get(), &device_), "winrt device");
        need(item_->get_Size(&size_), "capture size");
        size_.width = std::max(size_.width, 16), size_.height = std::max(size_.height, 16);
        need(pools->CreateFreeThreaded(device_.Get(), format_, 2, size_, &pool_), "frame pool");
        arrived_.Attach(new Arrived([this](winrt::IPool *pool) { arrived(pool); }));
        need(pool_->add_FrameArrived(arrived_.Get(), &token_), "frame event");
        need(pool_->CreateCaptureSession(item_.Get(), &session_), "capture session");

        ComPtr<winrt::ISessionCursor> cursor;
        ComPtr<winrt::ISessionBorder> border;
        ComPtr<winrt::ISessionPace> pace;
        if (SUCCEEDED(winrt::ask(session_.Get(), cursor))) cursor->put_IsCursorCaptureEnabled(aim.cursor);
        can_hide_border(); /* без вопроса просьбу убрать рамку Windows пропускает мимо ушей */
        if (SUCCEEDED(winrt::ask(session_.Get(), border))) border->put_IsBorderRequired(FALSE);
        if (aim.pace && SUCCEEDED(winrt::ask(session_.Get(), pace))) pace->put_MinUpdateInterval(aim.pace);
        need(session_->StartCapture(), "capture start");
    }

    ~WindowEye() override {
        arrived_->forget();
        pool_->remove_FrameArrived(token_);
        winrt::close(session_);
        winrt::close(fresh_);
        winrt::close(pool_);
    }

    bool look() override {
        ComPtr<winrt::IFrame> frame;
        {
            std::lock_guard<std::mutex> hold(lock_);
            frame.Swap(fresh_);
        }
        if (!frame) return false;
        const bool fine = take(frame.Get());
        winrt::close(frame); /* место в очереди нужно следующему кадру */
        if (fine) seen = now(), frames++;
        return fine;
    }

private:
    void arrived(winrt::IPool *pool) {
        for (;;) { /* нужен только самый новый */
            ComPtr<winrt::IFrame> next;
            if (FAILED(pool->TryGetNextFrame(&next)) || !next) return;
            {
                std::lock_guard<std::mutex> hold(lock_);
                next.Swap(fresh_);
            }
            winrt::close(next);
        }
    }

    bool take(winrt::IFrame *frame) {
        winrt::Size size{};
        ComPtr<IInspectable> surface;
        ComPtr<winrt::IDxgiAccess> access;
        ComPtr<ID3D11Texture2D> texture;
        if (FAILED(frame->get_ContentSize(&size)) || FAILED(frame->get_Surface(&surface)) || FAILED(winrt::ask(surface.Get(), access)) ||
            FAILED(access->GetInterface(IID_PPV_ARGS(&texture))))
            return false;
        D3D11_TEXTURE2D_DESC desc;
        texture->GetDesc(&desc);
        D3D11_BOX box{0, 0, 0, std::min(desc.Width, (UINT)std::max(size.width, 1)), std::min(desc.Height, (UINT)std::max(size.height, 1)), 1};
        if (aim_.window && aim_.inside) middle_of(aim_.window, box.right, box.bottom, box);
        ID3D11Device *device = painter_.gpu->device.Get();
        Sheet &to = format_ == LIGHT ? light_ : picture;
        to.shape(device, box.right - box.left, box.bottom - box.top, desc.Format);
        painter_.gpu->context->CopySubresourceRegion(to.texture.Get(), 0, 0, 0, 0, texture.Get(), 0, &box);
        if (format_ == LIGHT) painter_.tame(light_, white_, picture);
        if ((size.width != size_.width || size.height != size_.height) && size.width > 0 && size.height > 0) {
            size_ = size;
            pool_->Recreate(device_.Get(), format_, 2, size); /* окно растянули */
        }
        return true;
    }

    Painter &painter_;
    const Aim aim_;
    INT32 format_ = USUAL;
    float white_ = 1;
    winrt::Size size_{};
    INT64 token_ = 0;
    ComPtr<IInspectable> device_;
    ComPtr<winrt::IItem> item_;
    ComPtr<winrt::IPool> pool_;
    ComPtr<winrt::ISession> session_;
    ComPtr<Arrived> arrived_;
    std::mutex lock_;
    ComPtr<winrt::IFrame> fresh_;
    Sheet light_;
};

/* --- весь экран ---------------------------------------------------------------------------------------------- */

/* Стрелка мыши: в снимке экрана её нет, видеокарта рисует её отдельно. */
class Pointer {
public:
    /* true: что-то изменилось с прошлого раза. */
    bool look(Gpu &gpu, const RECT &area) {
        CURSORINFO info{};
        info.cbSize = sizeof info;
        const bool shown = GetCursorInfo(&info) && info.flags == CURSOR_SHOWING && info.hCursor;
        if (!shown) return std::exchange(shown_, false);
        const bool same = shown_ && info.hCursor == cursor_ && info.ptScreenPos.x == at_.x && info.ptScreenPos.y == at_.y;
        if (same) return false;
        if (info.hCursor != cursor_) {
            cursor_ = info.hCursor;
            ready_ = shape(gpu, info.hCursor);
        }
        shown_ = true;
        at_ = info.ptScreenPos;
        x_ = at_.x - area.left - hot_.x;
        y_ = at_.y - area.top - hot_.y;
        return ready_;
    }

    void draw(Painter &painter, Sheet &out) {
        if (shown_ && ready_) painter.put(sprite_, x_, y_, out);
    }

private:
    /* Рисует значок на чёрном и на белом: разница между ними и есть прозрачность. Так выходит любой вид стрелок. */
    bool shape(Gpu &gpu, HCURSOR cursor) {
        ICONINFO info{};
        BITMAP map{};
        if (!GetIconInfo(cursor, &info)) return false;
        const bool colour = info.hbmColor != nullptr;
        GetObjectW(colour ? info.hbmColor : info.hbmMask, sizeof map, &map);
        const int wide = map.bmWidth, tall = colour ? map.bmHeight : map.bmHeight / 2;
        if (info.hbmColor) DeleteObject(info.hbmColor);
        if (info.hbmMask) DeleteObject(info.hbmMask);
        if (wide < 1 || tall < 1 || wide > 512 || tall > 512) return false;
        hot_ = {(LONG)info.xHotspot, (LONG)info.yHotspot};

        BITMAPINFO form{};
        form.bmiHeader = {sizeof(BITMAPINFOHEADER), wide, -tall * 2, 1, 32, BI_RGB, 0, 0, 0, 0, 0};
        uint8_t *bits = nullptr;
        HDC dc = CreateCompatibleDC(nullptr);
        HBITMAP page = CreateDIBSection(dc, &form, DIB_RGB_COLORS, (void **)&bits, nullptr, 0);
        const size_t half = (size_t)wide * tall * 4;
        bool fine = false;
        if (page) {
            HGDIOBJ old = SelectObject(dc, page);
            memset(bits, 0, half);
            memset(bits + half, 255, half);
            fine = DrawIconEx(dc, 0, 0, cursor, wide, tall, 0, nullptr, DI_NORMAL) && DrawIconEx(dc, 0, tall, cursor, wide, tall, 0, nullptr, DI_NORMAL);
            GdiFlush();
            for (size_t i = 0; fine && i < half; i += 4) {
                const uint8_t *black = bits + i, *white = bits + half + i;
                const int seen = 255 - (white[1] - black[1]); /* больше 255: точка переворачивает цвет под собой */
                for (int c = 0; c < 3; c++) bits[i + c] = seen > 255 ? 128 : seen > 0 ? (uint8_t)std::min(255, black[c] * 255 / seen) : 0;
                bits[i + 3] = (uint8_t)std::clamp(seen, 0, 255);
            }
            if (fine) {
                sprite_.shape(gpu.device.Get(), wide, tall, DXGI_FORMAT_B8G8R8A8_UNORM);
                gpu.context->UpdateSubresource(sprite_.texture.Get(), 0, nullptr, bits, wide * 4, 0);
            }
            SelectObject(dc, old);
            DeleteObject(page);
        }
        DeleteDC(dc);
        return fine;
    }

    HCURSOR cursor_ = nullptr;
    POINT at_{}, hot_{};
    int x_ = 0, y_ = 0;
    bool shown_ = false, ready_ = false;
    Sheet sprite_;
};

class ScreenEye final : public Eye {
public:
    ScreenEye(Painter &painter, const Aim &aim) : painter_(painter), aim_(aim) { need(open(), "duplicate"); }

    bool look() override {
        if (!copy_) { /* режим экрана сменился, или Windows показывала экран входа: пробуем снова */
            if (now() < again_ || FAILED(open())) return false;
        }
        DXGI_OUTDUPL_FRAME_INFO info{};
        ComPtr<IDXGIResource> resource;
        const HRESULT hr = copy_->AcquireNextFrame(0, &info, &resource);
        bool fresh = false;
        if (SUCCEEDED(hr)) {
            const bool real = info.LastPresentTime.QuadPart != 0;
            if (real || !clean_.texture) fresh = take(resource.Get());
            if (real) doubt_ = 0;
            else if (fresh) doubt_ = now() + SECOND * 3 / 10; /* самый первый снимок бывает ещё пустым: немного ждём настоящего */
            copy_->ReleaseFrame();
        } else if (hr != DXGI_ERROR_WAIT_TIMEOUT) {
            copy_.Reset();
            trouble = hr;
            again_ = now() + SECOND / 4;
        }
        if (doubt_) {
            if (now() < doubt_) return false;
            doubt_ = 0;
            fresh = true;
        }
        if (fresh) seen = now(), frames++;
        const bool moved = aim_.cursor && pointer_.look(*painter_.gpu, screen_.area);
        if (!clean_.texture || (!fresh && !moved)) return false;
        picture.shape(painter_.gpu->device.Get(), clean_.width, clean_.height, clean_.format);
        painter_.gpu->context->CopyResource(picture.texture.Get(), clean_.texture.Get());
        if (aim_.cursor) pointer_.draw(painter_, picture);
        return true;
    }

private:
    HRESULT open() {
        again_ = now() + SECOND / 4;
        screen_ = Screen::find(aim_.monitor);
        if (!screen_.output) return trouble = DXGI_ERROR_NOT_FOUND;
        if (screen_.turned) return trouble = DXGI_ERROR_UNSUPPORTED; /* повёрнутый экран снимаем первым способом */
        ComPtr<IDXGIOutput5> five;
        ComPtr<IDXGIOutput1> one;
        HRESULT hr = E_NOINTERFACE;
        if (SUCCEEDED(screen_.output.As(&five))) {
            const DXGI_FORMAT formats[2] = {screen_.hdr ? DXGI_FORMAT_R16G16B16A16_FLOAT : DXGI_FORMAT_B8G8R8A8_UNORM, DXGI_FORMAT_B8G8R8A8_UNORM};
            hr = five->DuplicateOutput1(painter_.gpu->device.Get(), 0, screen_.hdr ? 2 : 1, formats, &copy_);
        }
        if (FAILED(hr) && SUCCEEDED(screen_.output.As(&one))) hr = one->DuplicateOutput(painter_.gpu->device.Get(), &copy_);
        if (FAILED(hr)) copy_.Reset();
        return trouble = hr;
    }

    bool take(IDXGIResource *resource) {
        ComPtr<ID3D11Texture2D> texture;
        if (FAILED(resource->QueryInterface(IID_PPV_ARGS(&texture)))) return false;
        D3D11_TEXTURE2D_DESC desc;
        texture->GetDesc(&desc);
        const bool light = desc.Format == DXGI_FORMAT_R16G16B16A16_FLOAT;
        Sheet &to = light ? light_ : clean_;
        to.shape(painter_.gpu->device.Get(), desc.Width, desc.Height, desc.Format);
        painter_.gpu->context->CopyResource(to.texture.Get(), texture.Get());
        if (light) painter_.tame(light_, screen_.white, clean_);
        return true;
    }

    Painter &painter_;
    const Aim aim_;
    Screen screen_;
    ComPtr<IDXGIOutputDuplication> copy_;
    int64_t again_ = 0, doubt_ = 0;
    Sheet clean_, light_;
    Pointer pointer_;
};

}  // namespace

std::unique_ptr<Eye> window_eye(Painter &painter, const Aim &aim) { return std::make_unique<WindowEye>(painter, aim); }

std::unique_ptr<Eye> screen_eye(Painter &painter, const Aim &aim) { return std::make_unique<ScreenEye>(painter, aim); }

bool can_hide_border() {
    static const bool can = [] {
        constexpr INT32 BORDERLESS = 0, WAITING = 0, ALLOWED = 4;
        ComPtr<winrt::IAccess> access;
        ComPtr<winrt::IAnswer> answer;
        ComPtr<winrt::IAnswerState> state;
        INT32 status = WAITING, result = 0;
        if (FAILED(winrt::factory(L"Windows.Graphics.Capture.GraphicsCaptureAccess", access)) ||
            FAILED(access->RequestAccessAsync(BORDERLESS, &answer)) || FAILED(winrt::ask(answer.Get(), state)))
            return false;
        for (int turn = 0; turn < 200 && SUCCEEDED(state->get_Status(&status)) && status == WAITING; turn++) Sleep(10);
        return SUCCEEDED(answer->GetResults(&result)) && result == ALLOWED;
    }();
    return can;
}
