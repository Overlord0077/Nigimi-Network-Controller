/* Съёмка окон, встроенная в Windows 10 и 11 (Windows.Graphics.Capture).
 *
 * Описания переписаны из Windows SDK только для того, чем мы пользуемся: так сборка не зависит от его версии.
 * Порядок методов менять нельзя, Windows вызывает их по номеру.
 */
#ifndef NIGIMI_WINRT_H
#define NIGIMI_WINRT_H

#include "cam.h"

#include <inspectable.h>
#include <roapi.h>
#include <winstring.h>

namespace winrt {

/* "30D5A829-7FA4-..." превращается в номер ещё при сборке. */
constexpr GUID guid(const char (&text)[37]) {
    unsigned char bytes[16] = {};
    int at = 0;
    for (int i = 0; i < 36; i++) {
        if (text[i] == '-') continue;
        const int digit = text[i] <= '9' ? text[i] - '0' : text[i] - 'A' + 10;
        bytes[at / 2] = (unsigned char)(bytes[at / 2] << 4 | digit);
        at++;
    }
    return {(unsigned long)bytes[0] << 24 | (unsigned long)bytes[1] << 16 | (unsigned long)bytes[2] << 8 | bytes[3],
            (unsigned short)(bytes[4] << 8 | bytes[5]),
            (unsigned short)(bytes[6] << 8 | bytes[7]),
            {bytes[8], bytes[9], bytes[10], bytes[11], bytes[12], bytes[13], bytes[14], bytes[15]}};
}

struct Size {
    INT32 width, height;
};

struct IClosable : IInspectable {
    static constexpr GUID ID = guid("30D5A829-7FA4-4026-83BB-D75BAE4EA99E");
    virtual HRESULT STDMETHODCALLTYPE Close() = 0;
};

/* Наша текстура внутри обёртки WinRT. */
struct IDxgiAccess : IUnknown {
    static constexpr GUID ID = guid("A9B3D012-3DF2-4EE3-B8D1-8695F457D3C1");
    virtual HRESULT STDMETHODCALLTYPE GetInterface(REFIID id, void **out) = 0;
};

/* Что снимаем: окно или монитор. */
struct IItem : IInspectable {
    static constexpr GUID ID = guid("79C3F95B-31F7-4EC2-A464-632EF5D30760");
    virtual HRESULT STDMETHODCALLTYPE get_DisplayName(HSTRING *name) = 0;
    virtual HRESULT STDMETHODCALLTYPE get_Size(Size *size) = 0;
    virtual HRESULT STDMETHODCALLTYPE add_Closed(IUnknown *handler, INT64 *token) = 0;
    virtual HRESULT STDMETHODCALLTYPE remove_Closed(INT64 token) = 0;
};

struct IItemFactory : IUnknown {
    static constexpr GUID ID = guid("3628E81B-3CAC-4C60-B7F4-23CE0E0C3356");
    virtual HRESULT STDMETHODCALLTYPE CreateForWindow(HWND window, REFIID id, void **out) = 0;
    virtual HRESULT STDMETHODCALLTYPE CreateForMonitor(HMONITOR monitor, REFIID id, void **out) = 0;
};

struct IFrame : IInspectable {
    static constexpr GUID ID = guid("FA50C623-38DA-4B32-ACF3-FA9734AD800E");
    virtual HRESULT STDMETHODCALLTYPE get_Surface(IInspectable **surface) = 0;
    virtual HRESULT STDMETHODCALLTYPE get_SystemRelativeTime(INT64 *time) = 0;
    virtual HRESULT STDMETHODCALLTYPE get_ContentSize(Size *size) = 0;
};

struct ISession : IInspectable {
    static constexpr GUID ID = guid("814E42A9-F70F-4AD7-939B-FDDCC6EB880D");
    virtual HRESULT STDMETHODCALLTYPE StartCapture() = 0;
};

struct ISessionCursor : IInspectable {
    static constexpr GUID ID = guid("2C39AE40-7D2E-5044-804E-8B6799D4CF9E");
    virtual HRESULT STDMETHODCALLTYPE get_IsCursorCaptureEnabled(boolean *on) = 0;
    virtual HRESULT STDMETHODCALLTYPE put_IsCursorCaptureEnabled(boolean on) = 0;
};

/* IAsyncOperation<AppCapabilityAccessStatus>: ответ, который приходит не сразу. */
struct IAnswer : IInspectable {
    virtual HRESULT STDMETHODCALLTYPE put_Completed(IUnknown *handler) = 0;
    virtual HRESULT STDMETHODCALLTYPE get_Completed(IUnknown **handler) = 0;
    virtual HRESULT STDMETHODCALLTYPE GetResults(INT32 *result) = 0;
};

/* IAsyncInfo: пришёл ли он уже. */
struct IAnswerState : IInspectable {
    static constexpr GUID ID = guid("00000036-0000-0000-C000-000000000046");
    virtual HRESULT STDMETHODCALLTYPE get_Id(UINT32 *id) = 0;
    virtual HRESULT STDMETHODCALLTYPE get_Status(INT32 *status) = 0;
};

/* Разрешение снимать без жёлтой рамки. Есть с Windows 11. */
struct IAccess : IInspectable {
    static constexpr GUID ID = guid("743ED370-06EC-5040-A58A-901F0F757095");
    virtual HRESULT STDMETHODCALLTYPE RequestAccessAsync(INT32 kind, IAnswer **answer) = 0;
};

/* Жёлтая рамка вокруг того, что снимают. */
struct ISessionBorder : IInspectable {
    static constexpr GUID ID = guid("F2CDD966-22AE-5EA1-9596-3A289344C3BE");
    virtual HRESULT STDMETHODCALLTYPE get_IsBorderRequired(boolean *on) = 0;
    virtual HRESULT STDMETHODCALLTYPE put_IsBorderRequired(boolean on) = 0;
};

/* Как часто нужны кадры. С Windows 11 24H2 их сначала дают не чаще 60 в секунду, и картинка дёргается. */
struct ISessionPace : IInspectable {
    static constexpr GUID ID = guid("67C0EA62-1F85-5061-925A-239BE0AC09CB");
    virtual HRESULT STDMETHODCALLTYPE get_MinUpdateInterval(INT64 *time) = 0;
    virtual HRESULT STDMETHODCALLTYPE put_MinUpdateInterval(INT64 time) = 0;
};

struct IPool : IInspectable {
    static constexpr GUID ID = guid("24EB6D22-1975-422E-82E7-780DBD8DDF24");
    virtual HRESULT STDMETHODCALLTYPE Recreate(IInspectable *device, INT32 format, INT32 count, Size size) = 0;
    virtual HRESULT STDMETHODCALLTYPE TryGetNextFrame(IFrame **frame) = 0;
    virtual HRESULT STDMETHODCALLTYPE add_FrameArrived(IUnknown *handler, INT64 *token) = 0;
    virtual HRESULT STDMETHODCALLTYPE remove_FrameArrived(INT64 token) = 0;
    virtual HRESULT STDMETHODCALLTYPE CreateCaptureSession(IItem *item, ISession **session) = 0;
    virtual HRESULT STDMETHODCALLTYPE get_DispatcherQueue(IInspectable **queue) = 0;
};

struct IPoolFactory : IInspectable {
    static constexpr GUID ID = guid("589B103F-6BBC-5DF5-A991-02E28B3B66D5");
    virtual HRESULT STDMETHODCALLTYPE CreateFreeThreaded(IInspectable *device, INT32 format, INT32 count, Size size, IPool **pool) = 0;
};

/* TypedEventHandler<Direct3D11CaptureFramePool, Object> */
struct IArrived : IUnknown {
    static constexpr GUID ID = guid("51A947F7-79CF-5A3E-A3A5-1289CFA6DFE8");
    virtual HRESULT STDMETHODCALLTYPE Invoke(IPool *pool, IInspectable *args) = 0;
};

template <typename T> HRESULT ask(IUnknown *what, ComPtr<T> &out) {
    return what->QueryInterface(T::ID, (void **)out.ReleaseAndGetAddressOf());
}

template <typename T> HRESULT factory(const wchar_t *name, ComPtr<T> &out) {
    HSTRING_HEADER header;
    HSTRING text = nullptr;
    HRESULT hr = WindowsCreateStringReference(name, (UINT32)wcslen(name), &header, &text);
    return FAILED(hr) ? hr : RoGetActivationFactory(text, T::ID, (void **)out.ReleaseAndGetAddressOf());
}

template <typename T> void close(ComPtr<T> &what) {
    ComPtr<IClosable> door;
    if (what && SUCCEEDED(ask(what.Get(), door))) door->Close();
    what.Reset();
}

}  // namespace winrt

#endif
