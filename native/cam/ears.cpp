#include "ears.h"

#include <audioclient.h>
#include <audiopolicy.h>
#include <mmdeviceapi.h>
#include <tlhelp32.h>

#include <algorithm>
#include <cmath>
#include <map>
#include <set>
#include <utility>

extern "C" {
#include "../clean.h"
}

namespace {

constexpr int LATE = RATE * 3 / 10; /* складываем то, что было 0,3 с назад: к этому времени дошло всё */
constexpr int AHEAD = FRAME * 5;    /* на столько голос отстаёт в чистке */
constexpr size_t CROWD = 16;        /* больше программ сразу не слушаем */
constexpr UINT32 CONVERT = 0x80000000u | 0x08000000u; /* AUTOCONVERTPCM и SRC_DEFAULT_QUALITY */

int64_t samples(int64_t time) { return time * RATE / SECOND; }

/* --- время ---------------------------------------------------------------------------------------------- */

/* Полоса времени: звуки ложатся на неё туда, когда прозвучали, и складываются. Пустые места остаются тишиной. */
class Line {
public:
    Line() : data_(ROOM * 2) {}

    void add(int64_t at, const float *pair) {
        if (at < read_ || at >= read_ + ROOM) return; /* опоздал */
        data_[(size_t)(at % ROOM) * 2] += pair[0];
        data_[(size_t)(at % ROOM) * 2 + 1] += pair[1];
    }

    /* Прибавляет к out то, что лежит на полосе, и освобождает место. Возвращает самое громкое. */
    float take(float *out, int64_t from, int count, float was, float now) {
        float top = 0;
        for (int i = 0; i < count; i++) {
            float *place = &data_[(size_t)((from + i) % ROOM) * 2];
            const float loud = was + (now - was) * i / count;
            for (int c = 0; c < 2; c++) {
                const float value = std::exchange(place[c], 0.0f) * loud;
                top = std::max(top, std::fabs(value));
                out[i * 2 + c] += value;
            }
        }
        read_ = from + count;
        return top;
    }

    /* Стирает всё, что после этого места. */
    void wipe(int64_t from) {
        for (int64_t at = std::max(from, read_); at < read_ + ROOM; at++) data_[(size_t)(at % ROOM) * 2] = data_[(size_t)(at % ROOM) * 2 + 1] = 0;
    }

private:
    static constexpr int ROOM = RATE * 4;

    std::vector<float> data_;
    int64_t read_ = 0;
};

/* Кладёт на полосу звук одного источника: подряд, без щелей, хотя время у кусков всегда чуть дрожит. */
class Pen {
public:
    void put(Line &line, const float *data, int64_t count, int64_t at) {
        if (!going_ || std::llabs(at - next_) > RATE / 20) {
            going_ = true; /* звук начался или прерывался */
            next_ = at;
            drift_ = 0;
        }
        /* у звуковой карты свои часы: раз в кусок подгоняем на один отсчёт, этого не слышно */
        drift_ += ((double)(at - next_) - drift_) * 0.05;
        if (drift_ > RATE / 500 && count) line.add(next_++, data), drift_--;
        if (drift_ < -RATE / 500 && count) data += 2, count--, drift_++;
        for (; count > 0; count--, data += 2) line.add(next_++, data);
    }

    void lift() { going_ = false; }

private:
    int64_t next_ = 0;
    double drift_ = 0;
    bool going_ = false;
};

/* --- музыка Nigimi ------------------------------------------------------------------------------------------ */

/* Перекладывает звук с любой частоты на 48 кГц: каждый отсчёт считается по 32 соседям (sinc с окном Кайзера). */
class Stretch {
public:
    explicit Stretch(UINT rate)
        : step_((double)rate / RATE), narrow_(std::min(1.0, 1 / step_)), reach_((int)std::ceil(REACH / narrow_)), wait_((size_t)reach_ * 2),
          at_(reach_), table_(REACH * STEPS + 2) {
        for (int i = 0; i <= REACH * STEPS; i++) {
            const double x = (double)i / STEPS, y = PI * x, edge = x / REACH;
            table_[i] = (float)((i ? std::sin(y) / y : 1) * bessel(9 * std::sqrt(1 - edge * edge)) / bessel(9));
        }
    }

    /* Берёт пары отсчётов, прибавляет готовые к out. Возвращает, на сколько отсчётов позже data они начинаются (бывает и меньше нуля). */
    double put(const int16_t *data, size_t count, UINT channels, float gain, std::vector<float> &out) {
        const size_t had = wait_.size() / 2;
        for (size_t i = 0; i < count; i++, data += channels) {
            wait_.push_back(data[0] * gain / 32768);
            wait_.push_back(data[channels - 1] * gain / 32768);
        }
        const double begin = at_ - (double)had;
        for (const size_t have = wait_.size() / 2; at_ + reach_ < (double)have; at_ += step_) {
            const int64_t middle = (int64_t)at_;
            float left = 0, right = 0;
            for (int64_t i = middle - reach_ + 1; i <= middle + reach_; i++) {
                const float part = weight(std::fabs(i - at_) * narrow_);
                left += wait_[(size_t)i * 2] * part, right += wait_[(size_t)i * 2 + 1] * part;
            }
            out.push_back(left * (float)narrow_), out.push_back(right * (float)narrow_);
        }
        const int64_t done = (int64_t)at_ - reach_;
        wait_.erase(wait_.begin(), wait_.begin() + done * 2);
        at_ -= (double)done;
        return begin / step_;
    }

private:
    static constexpr int REACH = 16, STEPS = 512;
    static constexpr double PI = 3.14159265358979323846;

    static double bessel(double x) {
        double sum = 1, part = 1;
        for (int k = 1; k < 30; k++) part *= x / (2 * k) * (x / (2 * k)), sum += part;
        return sum;
    }

    float weight(double x) const {
        if (x >= REACH) return 0;
        const double place = x * STEPS;
        const int i = (int)place;
        return table_[i] + (table_[i + 1] - table_[i]) * (float)(place - i);
    }

    const double step_, narrow_;
    const int reach_;
    std::vector<float> wait_;
    double at_;
    std::vector<float> table_;
};

/* Музыка приходит прямо из проигрывателя Nigimi, немного заранее. */
class Band {
public:
    void play(const Score &score, Line &line, int64_t zero) {
        const int64_t at = samples(score.when - zero);
        if (score.data.empty()) {
            line.wipe(at);
            pen_.lift();
            stretch_.reset();
            return;
        }
        if (!stretch_ || rate_ != score.rate) stretch_ = std::make_unique<Stretch>(rate_ = score.rate);
        ready_.clear();
        const double begin = stretch_->put(score.data.data(), score.data.size() / score.channels, score.channels, score.gain, ready_);
        pen_.put(line, ready_.data(), (int64_t)ready_.size() / 2, at + std::llround(begin));
    }

private:
    Pen pen_;
    UINT rate_ = 0;
    std::unique_ptr<Stretch> stretch_;
    std::vector<float> ready_;
};

/* --- источники ------------------------------------------------------------------------------------------------ */

/* Windows включает прослушивание одной программы не сразу, а через такой вызов. */
class Ready final : public IActivateAudioInterfaceCompletionHandler, public IAgileObject {
public:
    HRESULT STDMETHODCALLTYPE QueryInterface(REFIID id, void **out) override {
        if (id == __uuidof(IUnknown) || id == __uuidof(IActivateAudioInterfaceCompletionHandler))
            *out = static_cast<IActivateAudioInterfaceCompletionHandler *>(this);
        else if (id == __uuidof(IAgileObject)) *out = static_cast<IAgileObject *>(this);
        else {
            *out = nullptr;
            return E_NOINTERFACE;
        }
        AddRef();
        return S_OK;
    }
    ULONG STDMETHODCALLTYPE AddRef() override { return ++count_; }
    ULONG STDMETHODCALLTYPE Release() override {
        const ULONG left = --count_;
        if (!left) delete this;
        return left;
    }
    HRESULT STDMETHODCALLTYPE ActivateCompleted(IActivateAudioInterfaceAsyncOperation *) override {
        done.set();
        return S_OK;
    }
    Signal done{true};

private:
    std::atomic<ULONG> count_{1};
};

/* Прослушать одну программу вместе с теми, кого она запустила. Есть с Windows 10 2004. */
HRESULT listen_to(DWORD process, ComPtr<IAudioClient> &client) {
    struct { /* AUDIOCLIENT_ACTIVATION_PARAMS */
        int type;
        DWORD process;
        int mode;
    } wish{1, process, 0};
    PROPVARIANT box{};
    box.vt = VT_BLOB;
    box.blob.cbSize = sizeof wish;
    box.blob.pBlobData = (BYTE *)&wish;
    using Activate = HRESULT(WINAPI *)(LPCWSTR, REFIID, PROPVARIANT *, IActivateAudioInterfaceCompletionHandler *,
                                       IActivateAudioInterfaceAsyncOperation **);
    const HMODULE library = GetModuleHandleW(L"mmdevapi.dll");
    const Activate call = library ? (Activate)(void *)GetProcAddress(library, "ActivateAudioInterfaceAsync") : nullptr;
    if (!call) return E_NOTIMPL;
    ComPtr<Ready> ready;
    ready.Attach(new Ready);
    ComPtr<IActivateAudioInterfaceAsyncOperation> operation;
    ComPtr<IUnknown> given;
    HRESULT hr = call(L"VAD\\Process_Loopback", __uuidof(IAudioClient), &box, ready.Get(), &operation), result = E_FAIL;
    if (SUCCEEDED(hr) && !ready->done.wait(2000)) hr = HRESULT_FROM_WIN32(ERROR_TIMEOUT);
    if (SUCCEEDED(hr)) hr = operation->GetActivateResult(&result, &given);
    if (SUCCEEDED(hr)) hr = result;
    return SUCCEEDED(hr) ? given.As(&client) : hr;
}

/* Один источник звука. Пропал или в Windows выбрали другой: сам откроется заново. */
class Source {
public:
    enum Kind { SPEAKERS, PROGRAM, VOICE };

    Source(IMMDeviceEnumerator *list, Kind kind, DWORD program = 0, const std::wstring &mic = L"", bool clean = true)
        : list_(list), kind_(kind), program_(program), mic_(mic), clean_(clean) {}

    ~Source() {
        close();
        if (cleaner_) clean_close(cleaner_);
    }

    /* Забирает всё, что накопилось. */
    void drink(Line &line, int64_t zero) {
        if (now() >= check_) check();
        if (!capture_) return;
        UINT32 count = 0;
        HRESULT hr;
        while (SUCCEEDED(hr = capture_->GetNextPacketSize(&count)) && count) {
            BYTE *data = nullptr;
            DWORD flags = 0;
            UINT64 when = 0;
            if (FAILED(hr = capture_->GetBuffer(&data, &count, &flags, nullptr, &when))) break;
            int64_t moment = (int64_t)when;
            if (flags & AUDCLNT_BUFFERFLAGS_TIMESTAMP_ERROR || std::llabs(now() - moment) > SECOND * 2) moment = now() - count * SECOND / RATE;
            const int64_t at = samples(moment - zero);
            const bool silent = flags & AUDCLNT_BUFFERFLAGS_SILENT;
            if (kind_ == VOICE) speak(line, silent ? nullptr : (float *)data, count, at);
            else if (!silent) pen_.put(line, (float *)data, count, at);
            capture_->ReleaseBuffer(count);
        }
        if (FAILED(hr)) lost(hr);
    }

private:
    /* Голос чистим кусками по 10 мс и кладём туда, где он был до чистки. */
    void speak(Line &line, const float *data, UINT32 count, int64_t at) {
        for (UINT32 i = 0; i < count; i++) {
            if (!have_) piece_at_ = at + i;
            piece_[have_++] = data ? data[i] : 0;
            if (have_ < FRAME) continue;
            have_ = 0;
            clean_frame(cleaner_, piece_, clean_, 1, 1);
            float both[FRAME * 2];
            for (int k = 0; k < FRAME; k++) both[k * 2] = both[k * 2 + 1] = piece_[k];
            pen_.put(line, both, FRAME, piece_at_ - AHEAD - (clean_ ? FRAME : 0));
        }
    }

    void check() {
        check_ = now() + SECOND;
        if (kind_ == PROGRAM) {
            if (!client_) attempt();
            return;
        }
        ComPtr<IMMDevice> device;
        LPWSTR name = nullptr;
        HRESULT hr = !mic_.empty() ? list_->GetDevice(mic_.c_str(), &device)
                                   : list_->GetDefaultAudioEndpoint(kind_ == VOICE ? eCapture : eRender, kind_ == VOICE ? eCommunications : eConsole, &device);
        if (SUCCEEDED(hr)) hr = device->GetId(&name);
        if (FAILED(hr)) return lost(hr);
        const std::wstring fresh = name;
        CoTaskMemFree(name);
        if (client_ && fresh == name_) return;
        name_ = fresh;
        device_ = device;
        attempt();
    }

    void attempt() {
        close();
        const HRESULT hr = open();
        if (FAILED(hr)) return lost(hr);
        if (std::exchange(silent_, false)) say("back %s", word());
    }

    HRESULT open() {
        const WORD channels = kind_ == VOICE ? 1 : 2;
        const WAVEFORMATEX form{WAVE_FORMAT_IEEE_FLOAT, channels, RATE, (DWORD)RATE * channels * 4, (WORD)(channels * 4), 32, 0};
        HRESULT hr = kind_ == PROGRAM ? listen_to(program_, client_)
                                      : device_->Activate(__uuidof(IAudioClient), CLSCTX_ALL, nullptr, (void **)client_.GetAddressOf());
        if (SUCCEEDED(hr))
            hr = client_->Initialize(AUDCLNT_SHAREMODE_SHARED, CONVERT | (kind_ == VOICE ? 0 : AUDCLNT_STREAMFLAGS_LOOPBACK), SECOND, 0, &form, nullptr);
        if (SUCCEEDED(hr)) hr = client_->GetService(IID_PPV_ARGS(&capture_));
        if (SUCCEEDED(hr) && kind_ == VOICE && !cleaner_ && !(cleaner_ = clean_open())) hr = E_OUTOFMEMORY;
        if (SUCCEEDED(hr)) hr = client_->Start();
        have_ = 0;
        return hr;
    }

    void lost(HRESULT hr) {
        close();
        if (!std::exchange(silent_, true)) say("trouble %s %08lx", word(), (unsigned long)hr);
    }

    void close() {
        if (client_) client_->Stop();
        capture_.Reset();
        client_.Reset();
    }

    const char *word() const { return kind_ == VOICE ? "mic" : kind_ == PROGRAM ? "program" : "sound"; }

    IMMDeviceEnumerator *list_;
    const Kind kind_;
    const DWORD program_;
    const std::wstring mic_;
    const bool clean_;
    Pen pen_;
    std::wstring name_;
    ComPtr<IMMDevice> device_;
    ComPtr<IAudioClient> client_;
    ComPtr<IAudioCaptureClient> capture_;
    int64_t check_ = 0;
    bool silent_ = false; /* о пропаже уже сказано */
    Cleaner *cleaner_ = nullptr;
    float piece_[FRAME];
    int have_ = 0;
    int64_t piece_at_ = 0;
};

/* --- кого слушать --------------------------------------------------------------------------------------------- */

/* Кто кого запустил. */
class Family {
public:
    Family() {
        const HANDLE all = CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0);
        PROCESSENTRY32W one{};
        one.dwSize = sizeof one;
        for (BOOL fine = Process32FirstW(all, &one); fine; fine = Process32NextW(all, &one)) parents_[one.th32ProcessID] = one.th32ParentProcessID;
        CloseHandle(all);
    }

    /* one это elder, его ребёнок, внук и так далее. */
    bool within(DWORD one, DWORD elder) const {
        for (int i = 0; one && i < 64; i++) {
            if (one == elder) return true;
            const auto found = parents_.find(one);
            /* номера умерших программ Windows раздаёт заново: настоящий родитель всегда старше */
            if (found == parents_.end() || !parents_.count(found->second) || born(found->second) > born(one)) return false;
            one = found->second;
        }
        return false;
    }

    bool related(DWORD a, DWORD b) const { return a && b && (within(a, b) || within(b, a)); }

private:
    static int64_t born(DWORD process) {
        FILETIME made{}, other;
        if (const HANDLE handle = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, FALSE, process)) {
            GetProcessTimes(handle, &made, &other, &other, &other);
            CloseHandle(handle);
        }
        return (int64_t)made.dwHighDateTime << 32 | made.dwLowDateTime;
    }

    std::map<DWORD, DWORD> parents_;
};

/* Программы, у которых сейчас есть звук. Смотрим там, куда звук идёт по умолчанию: программы вроде VoiceMeeter
 * играют дальше то, что к ним пришло, и вместе с ними всё звучало бы дважды. */
std::set<DWORD> sounding(IMMDeviceEnumerator *list) {
    std::set<DWORD> found;
    for (const ERole role : {eConsole, eCommunications}) {
        ComPtr<IMMDevice> device;
        ComPtr<IAudioSessionManager2> manager;
        ComPtr<IAudioSessionEnumerator> sessions;
        int count = 0;
        if (FAILED(list->GetDefaultAudioEndpoint(eRender, role, &device)) ||
            FAILED(device->Activate(__uuidof(IAudioSessionManager2), CLSCTX_ALL, nullptr, (void **)manager.GetAddressOf())) ||
            FAILED(manager->GetSessionEnumerator(&sessions)) || FAILED(sessions->GetCount(&count)))
            continue;
        for (int i = 0; i < count; i++) {
            ComPtr<IAudioSessionControl> one;
            ComPtr<IAudioSessionControl2> more;
            AudioSessionState state = AudioSessionStateExpired;
            DWORD process = 0;
            if (SUCCEEDED(sessions->GetSession(i, &one)) && SUCCEEDED(one.As(&more)) && more->IsSystemSoundsSession() != S_OK &&
                SUCCEEDED(more->GetState(&state)) && state != AudioSessionStateExpired && SUCCEEDED(more->GetProcessId(&process)) && process)
                found.insert(process);
        }
    }
    return found;
}

/* Слушает игру отдельно, остальные программы отдельно, а Nigimi не слушает совсем. */
class Crowd {
public:
    Crowd(IMMDeviceEnumerator *list, DWORD owner) : list_(list), owner_(owner) {
        ComPtr<IAudioClient> trial;
        apart_ = SUCCEEDED(listen_to(GetCurrentProcessId(), trial));
        if (!apart_) say("together 1"); /* старая Windows: весь звук компьютера идёт вместе */
    }

    /* Раз в секунду: кто появился, кто ушёл. */
    void choose(DWORD game, bool want_game, bool want_rest) {
        std::map<DWORD, Part> wanted;
        if (!apart_) {
            if (want_rest) wanted[0] = DESK;
        } else {
            if (want_game && game) wanted[game] = GAME;
            const std::set<DWORD> all = want_rest ? sounding(list_) : std::set<DWORD>();
            if (all != all_ || game != game_) all_ = all, game_ = game, rest_ = strangers(all, game);
            for (const DWORD one : rest_) {
                if (wanted.size() < CROWD) wanted[one] = DESK;
            }
        }
        for (auto at = heard_.begin(); at != heard_.end();) {
            const auto same = wanted.find(at->first);
            at = same == wanted.end() || same->second != at->second.part ? heard_.erase(at) : std::next(at);
        }
        for (const auto &[process, part] : wanted) {
            if (!heard_.count(process))
                heard_[process] = {part, std::make_unique<Source>(list_, apart_ ? Source::PROGRAM : Source::SPEAKERS, process)};
        }
    }

    void drink(Line *lines, int64_t zero) {
        for (auto &[process, one] : heard_) one.source->drink(lines[one.part], zero);
    }

private:
    struct One {
        Part part = DESK;
        std::unique_ptr<Source> source;
    };

    /* Без игры, без Nigimi и без тех, кто и так слышен вместе с тем, кто их запустил. */
    std::vector<DWORD> strangers(const std::set<DWORD> &all, DWORD game) const {
        std::vector<DWORD> found, elders;
        if (all.empty()) return found;
        const Family family;
        DWORD shell = 0;
        GetWindowThreadProcessId(GetShellWindow(), &shell); /* проводник запустил почти всех: с ним пришло бы всё сразу */
        for (const DWORD one : all) {
            if (one != shell && !family.related(one, game) && !family.related(one, owner_)) found.push_back(one);
        }
        for (const DWORD one : found) {
            const bool child = std::any_of(found.begin(), found.end(), [&](DWORD other) { return other != one && family.within(one, other); });
            if (!child) elders.push_back(one);
        }
        return elders;
    }

    IMMDeviceEnumerator *list_;
    const DWORD owner_;
    bool apart_ = true;
    std::set<DWORD> all_;
    DWORD game_ = 0;
    std::vector<DWORD> rest_;
    std::map<DWORD, One> heard_;
};

/* --- пульт ------------------------------------------------------------------------------------------------------- */

/* Следит, чтобы сумма не хрипела: громкое место видит на кусок раньше и плавно делает тише. */
class Guard {
public:
    /* Берёт новый кусок и отдаёт прошлый. nullptr: прошлого ещё не было. */
    const float *pass(const std::vector<float> &block) {
        float top = 0;
        for (const float value : block) top = std::max(top, std::fabs(value));
        const float next = top > TOP ? TOP / top : 1;
        const bool first = held_.empty();
        const float end = std::min({wish_, next, gain_ + RELEASE});
        for (size_t i = 0; i < held_.size(); i++) held_[i] *= gain_ + (end - gain_) * (float)(i / 2 * 2) / (float)held_.size();
        gain_ = first ? next : end;
        out_ = std::exchange(held_, block);
        wish_ = next;
        return first ? nullptr : out_.data();
    }

private:
    static constexpr float TOP = 0.89f, RELEASE = 0.03f;
    std::vector<float> held_, out_;
    float gain_ = 1, wish_ = 1;
};

void louder(std::atomic<float> &peak, float value) {
    float was = peak;
    while (value > was && !peak.compare_exchange_weak(was, value)) {}
}

}  // namespace

int64_t Ears::block_of(int64_t moment) { return (samples(moment) + BLOCK / 2) / BLOCK; }

Ears::Ears(const Listen &listen, int64_t zero, Press::Take take) : take_(std::move(take)), program_(listen.program) {
    for (int part = 0; part < PARTS; part++) levels_[part] = listen.level[part];
    worker_ = std::thread([this, listen, zero] {
        CoInitializeEx(nullptr, COINIT_MULTITHREADED);
        try {
            work(listen, zero);
        } catch (const Fail &fail) {
            say("trouble %s %08lx", fail.where, (unsigned long)fail.code);
        }
        CoUninitialize();
    });
}

Ears::~Ears() {
    over_.set();
    worker_.join();
}

void Ears::level(int part, float value) { levels_[part] = value; }

void Ears::program(DWORD process) { program_ = process; }

void Ears::music(Score &&score) {
    std::lock_guard<std::mutex> hold(lock_);
    scores_.push_back(std::move(score));
}

void Ears::work(Listen listen, int64_t zero) {
    Hurry hurry(L"Audio");
    ComPtr<IMMDeviceEnumerator> list;
    need(CoCreateInstance(__uuidof(MMDeviceEnumerator), nullptr, CLSCTX_ALL, IID_PPV_ARGS(&list)), "sound");
    const std::unique_ptr<Aac> aac = open_aac(listen.rate);
    Line lines[PARTS];
    Crowd crowd(list.Get(), listen.owner);
    Band band;
    Guard guard;
    std::unique_ptr<Source> voice;
    std::vector<Score> scores;
    std::vector<float> block(BLOCK * 2);
    float was[PARTS];
    bool on[PARTS] = {};
    DWORD program = 0;
    int64_t mixed = 0, check = 0;
    for (int part = 0; part < PARTS; part++) was[part] = levels_[part];
    for (bool last = false; !last;) {
        last = over_.wait(10);
        bool changed = program != program_;
        for (int part = 0; part < PARTS; part++) changed |= on[part] != (levels_[part] > 0);
        if (changed || now() >= check) {
            check = now() + SECOND;
            program = program_;
            for (int part = 0; part < PARTS; part++) on[part] = levels_[part] > 0;
            crowd.choose(program, on[GAME], on[DESK]);
            if (!on[MIC]) voice.reset(); /* выключенный микрофон не держим: Windows показывает, кто его слушает */
            else if (!voice) voice = std::make_unique<Source>(list.Get(), Source::VOICE, 0, listen.mic, listen.clean);
        }
        crowd.drink(lines, zero);
        if (voice) voice->drink(lines[MIC], zero);
        {
            std::lock_guard<std::mutex> hold(lock_);
            scores.swap(scores_);
        }
        for (const Score &score : scores) band.play(score, lines[MUSIC], zero);
        scores.clear();
        const int64_t until = samples(now() - zero) - LATE;
        for (; mixed + BLOCK <= until; mixed += BLOCK) {
            std::fill(block.begin(), block.end(), 0.0f);
            for (int part = 0; part < PARTS; part++) {
                const float level = levels_[part];
                louder(peaks_[part], lines[part].take(block.data(), mixed, BLOCK, was[part], level));
                was[part] = level;
            }
            if (const float *ready = guard.pass(block)) aac->put(ready, take_);
        }
    }
}
