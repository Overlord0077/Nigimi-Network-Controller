/* Голос для саундпада: берёт настоящий микрофон, убирает из него шум и отдаёт в виртуальный.
 *
 * Отдельная маленькая программа, потому что звук не любит ждать: пока Python занят, голос бы рвался.
 * Nigimi управляет ею строками через стандартный ввод, она отвечает строками в стандартный вывод.
 * Если Nigimi пропала, эта программа сама возвращает в Windows обычный микрофон и закрывается.
 * А если пропал свет, её один раз запускает сама Windows при входе, с ключом --back.
 *
 * Шум убирает RNNoise (Xiph.Org, лицензия BSD). Наружу ничего не уходит и на диск не пишется.
 */
#define COBJMACROS
#define CINTERFACE
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <initguid.h>
#include <mmdeviceapi.h>
#include <audioclient.h>
#include <audiopolicy.h>
#include <avrt.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "clean.h"

#define RATE 48000
#define CUSHION (FRAME * 4) /* запас звука у виртуального микрофона: 40 мс */
#define MOST (FRAME * 10)   /* больше 100 мс запаса не бывает */
#define HOLD 2000000        /* 200 мс в единицах Windows */
#define CONVERT (AUDCLNT_STREAMFLAGS_AUTOCONVERTPCM | AUDCLNT_STREAMFLAGS_SRC_DEFAULT_QUALITY)
#define MARK L"Local\\NigimiVoice"
#define CHECK(call) do { hr = (call); if (FAILED(hr)) goto done; } while (0)

DEFINE_GUID(ID_ENUM, 0xBCDE0395, 0xE52F, 0x467C, 0x8E, 0x3D, 0xC4, 0x57, 0x92, 0x91, 0x69, 0x2E);
DEFINE_GUID(ID_IENUM, 0xA95664D2, 0x9614, 0x4F35, 0xA7, 0x46, 0xDE, 0x8D, 0xB6, 0x36, 0x17, 0xE6);
DEFINE_GUID(ID_ICLIENT, 0x1CB9AD4C, 0xDBFA, 0x4C32, 0xB1, 0x78, 0xC2, 0xF5, 0x68, 0xA7, 0x03, 0xB2);
DEFINE_GUID(ID_ICAPTURE, 0xC8ADBD64, 0xE71E, 0x48A0, 0xA4, 0xDE, 0x18, 0x5C, 0x39, 0x5C, 0xD3, 0x17);
DEFINE_GUID(ID_IRENDER, 0xF294ACFC, 0x3146, 0x4483, 0xA7, 0xBF, 0xAD, 0xDC, 0xA7, 0xC2, 0x60, 0xE2);
DEFINE_GUID(ID_ISESSION2, 0xBFB7FF88, 0x7239, 0x4FC9, 0x8F, 0xA2, 0x07, 0xC9, 0x50, 0xBE, 0x9C, 0x6D);
DEFINE_GUID(ID_ISESSION, 0xF4B1A599, 0x7266, 0x4319, 0xA8, 0xCA, 0xE7, 0x0A, 0xCB, 0x11, 0xE8, 0xCD);
DEFINE_GUID(ID_POLICY, 0x870AF99C, 0x171D, 0x4F9E, 0xAF, 0x0D, 0xE6, 0x3D, 0xF4, 0x0C, 0x2B, 0xC9);
DEFINE_GUID(ID_IPOLICY, 0xF8679F50, 0x850A, 0x41CF, 0x9C, 0x72, 0x43, 0x0F, 0x29, 0x02, 0x90, 0xC8);

/* То, чем пользуется сама панель «Звук». Нужен один метод, остальные только занимают места в таблице. */
typedef struct Policy Policy;
struct Policy {
    struct {
        HRESULT(STDMETHODCALLTYPE *ask)(Policy *, REFIID, void **);
        ULONG(STDMETHODCALLTYPE *hold)(Policy *);
        ULONG(STDMETHODCALLTYPE *drop)(Policy *);
        void *other[10];
        HRESULT(STDMETHODCALLTYPE *choose)(Policy *, LPCWSTR, ERole);
    } *table;
};

static const wchar_t *mic, *entry, *out, *back[3];
static HANDLE stopped;
static UINT32 cushion = CUSHION;
static int flowing;     /* 1: голос уже идёт, и пустой запас значит обрыв */
static int working = 1; /* 0: микрофона нет, и об этом уже сказано */
static volatile LONG clean_on = 1, volume = 1000, duck = 1000; /* громкости в тысячных */

static void say(const char *text) {
    fputs(text, stdout);
    fputc('\n', stdout);
    fflush(stdout);
}

/* Номер микрофона без общего начала: целиком четыре номера в автозапуск Windows не влезают. */
static const wchar_t *tail(const wchar_t *name) {
    const wchar_t *from = wcsrchr(name, L'{');
    return from ? from : L"";
}

/* Nigimi упала или её закрыли силой: в Windows снова обычный микрофон, иначе человека перестанут слышать. */
static void give_back(void) {
    IMMDeviceEnumerator *list = NULL;
    Policy *policy = NULL;
    int role;
    if (FAILED(CoInitializeEx(NULL, COINIT_MULTITHREADED))) return;
    CoCreateInstance(&ID_ENUM, NULL, CLSCTX_ALL, &ID_IENUM, (void **)&list);
    CoCreateInstance(&ID_POLICY, NULL, CLSCTX_ALL, &ID_IPOLICY, (void **)&policy);
    for (role = 0; list && policy && role < 3; role++) {
        IMMDevice *now = NULL;
        LPWSTR name = NULL;
        if (SUCCEEDED(IMMDeviceEnumerator_GetDefaultAudioEndpoint(list, eCapture, (ERole)role, &now))) {
            if (SUCCEEDED(IMMDevice_GetId(now, &name)) && !_wcsicmp(tail(name), tail(out)) && *tail(back[role])) {
                wchar_t whole[96];
                swprintf(whole, 96, L"{0.0.1.00000000}.%ls", tail(back[role]));
                policy->table->choose(policy, whole, (ERole)role);
            }
            CoTaskMemFree(name);
            IMMDevice_Release(now);
        }
    }
    if (policy) policy->table->drop(policy);
    if (list) IMMDeviceEnumerator_Release(list);
    CoUninitialize();
}

static DWORD WINAPI watch_parent(void *parent) {
    HANDLE both[2] = {parent, stopped};
    if (WaitForMultipleObjects(2, both, FALSE, INFINITE) == WAIT_OBJECT_0) {
        give_back();
        ExitProcess(2);
    }
    return 0;
}

static DWORD WINAPI read_orders(void *unused) {
    char line[64], what[16];
    double value;
    (void)unused;
    while (fgets(line, sizeof line, stdin)) {
        value = 0;
        if (sscanf(line, "%15s %lf", what, &value) < 1) continue;
        if (!strcmp(what, "quit")) SetEvent(stopped); /* просто оборвалась связь: это уже дело watch_parent */
        if (value < 0 || value > 4) continue;
        if (!strcmp(what, "clean")) InterlockedExchange(&clean_on, value > 0);
        if (!strcmp(what, "volume")) InterlockedExchange(&volume, (LONG)(value * 1000));
        if (!strcmp(what, "duck")) InterlockedExchange(&duck, (LONG)(value * 1000));
    }
    return 0;
}

static HRESULT open_side(IMMDeviceEnumerator *list, LPCWSTR name, int channels, DWORD flags, IAudioClient **client) {
    WAVEFORMATEX form = {WAVE_FORMAT_IEEE_FLOAT, (WORD)channels, RATE, RATE * channels * 4, (WORD)(channels * 4), 32, 0};
    IMMDevice *device = NULL;
    HRESULT hr;
    CHECK(IMMDeviceEnumerator_GetDevice(list, name, &device));
    CHECK(IMMDevice_Activate(device, &ID_ICLIENT, CLSCTX_ALL, NULL, (void **)client));
    hr = IAudioClient_Initialize(*client, AUDCLNT_SHAREMODE_SHARED, flags | CONVERT, HOLD, 0, &form, NULL);
done:
    if (device) IMMDevice_Release(device);
    return hr;
}

/* Когда включается голосовой чат, Windows глушит остальные звуки на 80%. Наш голос и есть этот чат. */
static void stay_loud(IAudioClient *client) {
    IAudioSessionControl *session = NULL;
    IAudioSessionControl2 *more = NULL;
    if (FAILED(IAudioClient_GetService(client, &ID_ISESSION, (void **)&session))) return;
    if (SUCCEEDED(IAudioSessionControl_QueryInterface(session, &ID_ISESSION2, (void **)&more))) {
        IAudioSessionControl2_SetDuckingPreference(more, TRUE);
        IAudioSessionControl2_Release(more);
    }
    IAudioSessionControl_Release(session);
}

/* Кладёт готовый кусок в виртуальный микрофон и держит запас ровным. У двух устройств свои часы,
 * за час они расходятся, поэтому в тишине лишний кусок выбрасываем, а недостающий добавляем.
 * Запас однажды кончился, и голос оборвался: значит, компьютер занят, и дальше держим больше. */
static HRESULT put(IAudioClient *client, IAudioRenderClient *render, UINT32 size, const float *voice, int quiet) {
    UINT32 waiting, n, i, turns = 1;
    BYTE *place;
    HRESULT hr;
    CHECK(IAudioClient_GetCurrentPadding(client, &waiting));
    if (waiting == 0) {
        if (flowing && cushion < MOST) cushion += FRAME * 2;
        CHECK(IAudioRenderClient_GetBuffer(render, cushion - FRAME, &place));
        CHECK(IAudioRenderClient_ReleaseBuffer(render, cushion - FRAME, AUDCLNT_BUFFERFLAGS_SILENT));
        waiting = cushion - FRAME;
        flowing = 1;
    } else if (quiet && waiting > cushion + FRAME * 2) {
        return S_OK;
    } else if (quiet && waiting < cushion / 2) {
        turns = 2;
    }
    for (n = 0; n < turns && waiting + FRAME <= size; n++, waiting += FRAME) {
        CHECK(IAudioRenderClient_GetBuffer(render, FRAME, &place));
        for (i = 0; i < FRAME; i++) ((float *)place)[i * 2] = ((float *)place)[i * 2 + 1] = voice[i];
        CHECK(IAudioRenderClient_ReleaseBuffer(render, FRAME, 0));
    }
done:
    return hr;
}

static HRESULT work(IMMDeviceEnumerator *list, Cleaner *cleaner) {
    IAudioClient *ear = NULL, *mouth = NULL;
    IAudioCaptureClient *capture = NULL;
    IAudioRenderClient *render = NULL;
    HANDLE ready = CreateEventW(NULL, FALSE, FALSE, NULL), both[2];
    float piece[FRAME];
    UINT32 have = 0, size = 0;
    HRESULT hr;

    CHECK(open_side(list, mic, 1, AUDCLNT_STREAMFLAGS_EVENTCALLBACK, &ear));
    CHECK(open_side(list, entry, 2, 0, &mouth));
    CHECK(IAudioClient_SetEventHandle(ear, ready));
    CHECK(IAudioClient_GetService(ear, &ID_ICAPTURE, (void **)&capture));
    CHECK(IAudioClient_GetService(mouth, &ID_IRENDER, (void **)&render));
    CHECK(IAudioClient_GetBufferSize(mouth, &size));
    stay_loud(mouth);
    CHECK(IAudioClient_Start(mouth));
    CHECK(IAudioClient_Start(ear));
    say("ready");
    working = 1;
    flowing = 0;
    both[0] = stopped;
    both[1] = ready;
    for (;;) {
        UINT32 packet = 0, at;
        DWORD woke = WaitForMultipleObjects(2, both, FALSE, 1000);
        if (woke == WAIT_OBJECT_0) break;
        CHECK(IAudioCaptureClient_GetNextPacketSize(capture, &packet)); /* отключённое устройство скажет об этом здесь */
        while (packet) {
            BYTE *data;
            DWORD flags;
            CHECK(IAudioCaptureClient_GetBuffer(capture, &data, &packet, &flags, NULL, NULL));
            for (at = 0; at < packet; at++) {
                piece[have++] = flags & AUDCLNT_BUFFERFLAGS_SILENT ? 0.0f : ((float *)data)[at];
                if (have == FRAME) {
                    float top = clean_frame(cleaner, piece, clean_on, volume / 1000.0f, duck / 1000.0f);
                    have = 0;
                    hr = put(mouth, render, size, piece, top < 0.004f);
                    if (FAILED(hr)) {
                        IAudioCaptureClient_ReleaseBuffer(capture, packet);
                        goto done;
                    }
                }
            }
            CHECK(IAudioCaptureClient_ReleaseBuffer(capture, packet));
            CHECK(IAudioCaptureClient_GetNextPacketSize(capture, &packet));
        }
    }
    hr = S_OK;
done:
    if (ear) IAudioClient_Stop(ear);
    if (mouth) IAudioClient_Stop(mouth);
    if (capture) IAudioCaptureClient_Release(capture);
    if (render) IAudioRenderClient_Release(render);
    if (ear) IAudioClient_Release(ear);
    if (mouth) IAudioClient_Release(mouth);
    CloseHandle(ready);
    return hr;
}

/* nigimi_voice <PID Nigimi> <микрофон> <вход кабеля> <выход кабеля> <три микрофона, которые вернуть>
 * nigimi_voice --back <выход кабеля> <три микрофона, которые вернуть> */
int wmain(int count, wchar_t **words) {
    IMMDeviceEnumerator *list = NULL;
    Cleaner *cleaner;
    HANDLE parent;
    DWORD number = 0;
    HRESULT hr;

    if (count != 8 && !(count == 6 && !wcscmp(words[1], L"--back"))) return 1;
    out = words[count - 4], back[0] = words[count - 3], back[1] = words[count - 2], back[2] = words[count - 1];
    if (count == 6) {
        /* если метка есть, голос уже идёт: Nigimi запустилась раньше нас */
        if (!OpenMutexW(SYNCHRONIZE, FALSE, MARK) && GetLastError() == ERROR_FILE_NOT_FOUND) give_back();
        return 0;
    }
    mic = words[2], entry = words[3];
    CreateMutexW(NULL, FALSE, MARK);
    stopped = CreateEventW(NULL, TRUE, FALSE, NULL);
    parent = OpenProcess(SYNCHRONIZE, FALSE, wcstoul(words[1], NULL, 10));
    cleaner = clean_open();
    if (!parent || !stopped || !cleaner) return 1;
    CreateThread(NULL, 0, watch_parent, parent, 0, NULL);
    CreateThread(NULL, 0, read_orders, NULL, 0, NULL);
    hr = CoInitializeEx(NULL, COINIT_MULTITHREADED);
    if (SUCCEEDED(hr)) hr = CoCreateInstance(&ID_ENUM, NULL, CLSCTX_ALL, &ID_IENUM, (void **)&list);
    if (FAILED(hr)) return 1;
    AvSetMmThreadCharacteristicsW(L"Pro Audio", &number);
    do {
        hr = work(list, cleaner);
        if (FAILED(hr) && working) { /* микрофон выдернули: говорим об этом один раз и ждём, пока вернётся */
            char line[32];
            snprintf(line, sizeof line, "lost %08lx", (unsigned long)hr);
            say(line);
            working = 0;
        }
    } while (FAILED(hr) && WaitForSingleObject(stopped, 1000) == WAIT_TIMEOUT);
    return 0;
}
