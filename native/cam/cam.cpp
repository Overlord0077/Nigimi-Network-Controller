/* Камера Nigimi: снимает игру, окно или весь экран в mp4 и помнит последние минуты.
 *
 * Отдельная маленькая программа, потому что съёмка не любит ждать: пока Python занят, кадры бы терялись.
 * Nigimi запускает её на одну съёмку, управляет строками через стандартный ввод и читает ответы из стандартного вывода.
 * Если Nigimi пропала, камера дописывает файл и закрывается сама.
 *
 * nigimi_cam film ключ=значение ...   съёмка, ключи описаны в struct Wish
 * nigimi_cam pics parent=PID          маленькие картинки окон для выбора
 * nigimi_cam about                    что умеет этот компьютер
 */
#include "cam.h"

#include <dwmapi.h>
#include <fcntl.h>
#include <io.h>
#include <mfapi.h>
#include <roapi.h>
#include <timeapi.h>

#include <algorithm>
#include <cmath>
#include <ctime>
#include <deque>
#include <map>

#include "ears.h"
#include "pics.h"
#include "press.h"
#include "stage.h"
#include "tape.h"

namespace {

constexpr int64_t PART = 90000; /* долей в секунде у ленты */

/* --- что просит Nigimi ------------------------------------------------------------------------------ */

struct Wish {
    DWORD parent = 0;
    HWND window = nullptr;      /* window=число: снимать это окно */
    std::wstring screen;        /* screen=\\.\DISPLAY1: снимать этот монитор */
    UINT height = 0;            /* высота видео, 0: как на экране */
    UINT fps = 60;
    UINT rate = 8000;           /* килобит в секунду */
    int keep = 0;               /* столько последних секунд помнить */
    std::wstring ring;          /* файл для них */
    bool card = true;           /* сжимать видеокартой */
    bool cursor = true;
    bool game = false;          /* окно игры: снимать без рамки и следить за полным экраном */
    int calm = 0;               /* чётче этого (QP) не сжимать, 0: тратить весь битрейт */
    Listen listen;              /* program=PID, mic=номер, clean=1|0, tone=килобит, громкость: level_game, level_desk, level_music, level_mic */
};

const char *const PART_NAMES[PARTS] = {"game", "desk", "music", "mic"};

float loudness(double value) { return (float)std::clamp(value, 0.0, 4.0); }

Wish read(int count, wchar_t **words) {
    std::map<std::wstring, std::wstring> given;
    for (int i = 2; i < count; i++) {
        const std::wstring word = words[i];
        const size_t cut = word.find(L'=');
        if (cut != std::wstring::npos) given[word.substr(0, cut)] = word.substr(cut + 1);
    }
    const auto text = [&](const wchar_t *key, const wchar_t *usual) {
        const auto found = given.find(key);
        return found == given.end() ? std::wstring(usual) : found->second;
    };
    const auto number = [&](const wchar_t *key, double usual) {
        const std::wstring value = text(key, L"");
        return value.empty() ? usual : wcstod(value.c_str(), nullptr);
    };
    Wish wish;
    wish.parent = (DWORD)number(L"parent", 0);
    wish.window = (HWND)(uintptr_t)wcstoull(text(L"window", L"0").c_str(), nullptr, 0);
    wish.screen = text(L"screen", L"");
    wish.height = (UINT)number(L"height", 0);
    wish.fps = (UINT)std::clamp(number(L"fps", 60), 10.0, 240.0);
    wish.rate = (UINT)std::clamp(number(L"rate", 8000), 300.0, 200000.0);
    wish.keep = (int)std::clamp(number(L"keep", 0), 0.0, 3600.0);
    wish.ring = text(L"ring", L"");
    wish.card = number(L"card", 1) != 0;
    wish.cursor = number(L"cursor", 1) != 0;
    wish.game = number(L"game", 0) != 0;
    wish.calm = (int)std::clamp(number(L"calm", 0), 0.0, 51.0);
    wish.listen.owner = wish.parent;
    wish.listen.program = (DWORD)number(L"program", 0);
    wish.listen.mic = text(L"mic", L"");
    wish.listen.clean = number(L"clean", 1) != 0;
    for (int part = 0; part < PARTS; part++)
        wish.listen.level[part] = loudness(number((L"level_" + widen(PART_NAMES[part])).c_str(), wish.listen.level[part]));
    wish.listen.rate = (UINT)number(L"tone", 128) * 1000;
    return wish;
}

/* --- приказы -------------------------------------------------------------------------------------------- */

struct Order {
    std::string what, rest;
    std::vector<uint8_t> data; /* у музыки за строкой идёт сам звук, его размер стоит в строке последним */
    int64_t came = 0;
};

class Orders {
public:
    void listen(DWORD parent) {
        _setmode(_fileno(stdin), _O_BINARY);
        std::thread([this] {
            std::string line;
            for (int c; (c = getchar()) != EOF;) {
                if (c != '\n') {
                    line += (char)c;
                    continue;
                }
                while (!line.empty() && line.back() == '\r') line.pop_back();
                Order order;
                const size_t cut = line.find(' ');
                order.what = line.substr(0, cut);
                order.rest = cut == std::string::npos ? "" : line.substr(cut + 1);
                line.clear();
                if (order.what == "music") {
                    order.data.resize(std::min<size_t>(strtoul(order.rest.c_str() + order.rest.rfind(' ') + 1, nullptr, 10), 16 << 20));
                    if (!order.data.empty() && fread(order.data.data(), 1, order.data.size(), stdin) != order.data.size()) break;
                }
                put(std::move(order));
            }
            finish(); /* Nigimi закрылась */
        }).detach();
        if (!parent) return;
        std::thread([this, parent] {
            const HANDLE process = OpenProcess(SYNCHRONIZE, FALSE, parent);
            if (process) WaitForSingleObject(process, INFINITE);
            finish();
            Sleep(15000); /* этого хватит, чтобы дописать файл */
            ExitProcess(2);
        }).detach();
    }

    bool take(Order &order) {
        std::lock_guard<std::mutex> hold(lock_);
        if (queue_.empty()) return false;
        order = std::move(queue_.front());
        queue_.pop_front();
        return true;
    }

    HANDLE coming() const { return coming_; }

private:
    void finish() {
        Order order;
        order.what = "quit";
        put(std::move(order));
    }

    void put(Order &&order) {
        std::lock_guard<std::mutex> hold(lock_);
        order.came = now();
        queue_.push_back(std::move(order));
        coming_.set();
    }

    std::mutex lock_;
    std::deque<Order> queue_;
    Signal coming_;
};

/* --- съёмка -------------------------------------------------------------------------------------------------- */

/* Будит точно к сроку: обычный Sleep ошибается на целый кадр. */
class Alarm {
public:
    Alarm() {
        timer_ = CreateWaitableTimerExW(nullptr, nullptr, 0x2 /* HIGH_RESOLUTION, есть с Windows 10 1803 */, TIMER_ALL_ACCESS);
        if (timer_) return;
        timeBeginPeriod(1);
        timer_ = CreateWaitableTimerExW(nullptr, nullptr, 0, TIMER_ALL_ACCESS);
    }
    ~Alarm() { CloseHandle(timer_); }

    /* false: раньше срока пришёл приказ. */
    bool wait(int64_t until, HANDLE order) {
        LARGE_INTEGER due;
        due.QuadPart = now() - until;
        const HANDLE both[2] = {order, timer_};
        if (due.QuadPart >= 0) return WaitForSingleObject(order, 0) != WAIT_OBJECT_0;
        SetWaitableTimer(timer_, &due, 0, nullptr, nullptr, FALSE);
        return WaitForMultipleObjects(2, both, FALSE, 1000) != WAIT_OBJECT_0;
    }

private:
    HANDLE timer_;
};

HMONITOR monitor_of(const Wish &wish) {
    if (wish.window) return MonitorFromWindow(wish.window, MONITOR_DEFAULTTONEAREST);
    struct Search {
        const std::wstring &name;
        HMONITOR found;
    } search{wish.screen, nullptr};
    EnumDisplayMonitors(nullptr, nullptr, [](HMONITOR monitor, HDC, LPRECT, LPARAM data) -> BOOL {
        Search &one = *(Search *)data;
        MONITORINFOEXW info{};
        info.cbSize = sizeof info;
        if (GetMonitorInfoW(monitor, &info) && one.name == info.szDevice) one.found = monitor;
        return !one.found;
    }, (LPARAM)&search);
    return search.found ? search.found : MonitorFromPoint({0, 0}, MONITOR_DEFAULTTOPRIMARY);
}

/* Размер видео: не больше, чем есть на экране, и с теми же пропорциями. */
Shape shape_of(const Wish &wish, HMONITOR monitor) {
    MONITORINFO info{};
    info.cbSize = sizeof info;
    GetMonitorInfoW(monitor, &info);
    double wide = std::max(info.rcMonitor.right - info.rcMonitor.left, 64L), tall = std::max(info.rcMonitor.bottom - info.rcMonitor.top, 64L);
    RECT inside{};
    if (wish.window && !IsIconic(wish.window) &&
        (wish.game ? GetClientRect(wish.window, &inside)
                   : SUCCEEDED(DwmGetWindowAttribute(wish.window, DWMWA_EXTENDED_FRAME_BOUNDS, &inside, sizeof inside)))) {
        const LONG w = inside.right - inside.left, h = inside.bottom - inside.top;
        /* игра ещё грузится и показывает маленькую заставку: скоро она займёт весь экран */
        const bool early = wish.game && (h < tall / 2 || w < wide / 2);
        if (!early && w >= 64 && h >= 64) wide = w, tall = h;
    }
    double scale = wish.height && wish.height < tall ? wish.height / tall : 1;
    scale = std::min({scale, 4096 / wide, 2304 / tall}); /* больше видеокарты в H.264 не умеют */
    Shape shape;
    shape.width = std::max((UINT)(wide * scale + 0.01) / 4 * 4, 64u);
    shape.height = std::max((UINT)(tall * scale + 0.01) / 2 * 2, 64u);
    shape.fps = wish.fps;
    shape.rate = wish.rate * 1000;
    shape.calm = wish.calm;
    return shape;
}

/* Всё, что держится за видеокарту. Драйвер перезапустился: собираем заново и снимаем дальше. */
struct Kit {
    std::shared_ptr<Gpu> gpu;
    Painter painter;
    Stage stage;
    Canvas canvas;
    Glance glance;
    std::unique_ptr<Press> press; /* есть, только пока кадры кому-то нужны */
    Sheet night;                  /* пока картинки нет */
    const Sheet *ready = nullptr;

    Kit(const Wish &wish, const Shape &shape, HMONITOR monitor)
        : gpu(Gpu::open(monitor)), painter(gpu),
          stage(painter, {wish.window, monitor, wish.game, wish.cursor, SECOND / wish.fps / 2}, wish.game),
          glance(painter, 640, std::max(640 * shape.height / shape.width / 2 * 2, 2u), 0) {
        canvas.width = shape.width, canvas.height = shape.height;
        night.shape(gpu->device.Get(), shape.width, shape.height, DXGI_FORMAT_B8G8R8A8_UNORM);
        const float black[4] = {0, 0, 0, 1};
        gpu->context->ClearRenderTargetView(night.target.Get(), black);
        ready = &night;
    }

    void look() {
        if (!stage.look()) return;
        const Sheet &picture = *stage.picture();
        ready = &painter.fit(picture, picture.width, picture.height, canvas);
    }
};

class Camera {
public:
    Camera(const Wish &wish, Orders &orders) : wish_(wish), orders_(orders), monitor_(monitor_of(wish)), shape_(shape_of(wish, monitor_)) {}

    void run() {
        Hurry hurry(L"Capture");
        assemble();
        for (const int64_t until = now() + SECOND * 3 / 2; !kit_->stage.picture() && now() < until; Sleep(5)) kit_->look();
        zero_ = now();
        Reel reel;
        reel.shape = shape_;
        reel.sound_rate = wish_.listen.rate;
        reel.keep = wish_.keep;
        reel.ring = wish_.ring;
        reel.began = time(nullptr);
        tape_ = std::make_unique<Tape>(reel);
        filming_ = true;
        ears_ = std::make_unique<Ears>(wish_.listen, zero_, [this](Piece &&piece) { put(std::move(piece)); });
        next_beat_ = next_glance_ = next_loud_ = zero_;
        while (!over_) turn();
        finish();
        for (int i = 0; i < 600 && tape_->busy(); i++) Sleep(10); /* звук приходит чуть позже картинки */
        kit_.reset(); /* лента уходит последней: кодировщики пишут в неё до конца */
        ears_.reset();
        tape_.reset();
    }

private:
    int64_t place() const { return number_ * PART / shape_.fps; }

    void put(Piece &&piece) {
        if (filming_) tape_->put(std::move(piece));
    }

    void assemble() {
        kit_ = std::make_unique<Kit>(wish_, shape_, monitor_);
        roll();
        say("ready %u %u %u", shape_.width, shape_.height, shape_.fps);
        say("way %s", kit_->stage.way());
    }

    /* Сжимать нужно, только пока пишется файл или помним последние минуты. Иначе это просто картинка для страницы. */
    bool rolling() const { return wanted_ || wish_.keep; }

    void roll() {
        if (rolling() == !!kit_->press) return;
        if (kit_->press) {
            kit_->press->finish();
            kit_->press.reset();
            return;
        }
        kit_->press = open_press(kit_->painter, shape_, card_, [this](Piece &&piece) { put(std::move(piece)); });
        rolled_ = now();
        if (zero_) number_ = std::max(number_, (rolled_ - zero_) * shape_.fps / SECOND); /* пока кодировщик просыпался, снимать было нечем */
        say("press %d %s", kit_->press->card, kit_->press->name.c_str());
    }

    void turn() {
        obey();
        if (!kit_) { /* окна больше нет, но последние минуты ещё можно сохранить */
            WaitForSingleObject(orders_.coming(), 500);
            if (ears_ && !tape_->busy()) ears_.reset();
            beat();
            return;
        }
        if (!alarm_.wait(zero_ + number_ * SECOND / shape_.fps, orders_.coming())) return;
        const int64_t behind = (now() - zero_) * shape_.fps / SECOND - number_;
        if (behind > 0) number_ += behind, skipped_ += rolling() ? behind : 0;
        if (behind > (int64_t)shape_.fps * 30) { /* компьютер спал */
            say("trouble sleep 0");
            over_ = true;
            return;
        }
        try {
            shoot();
        } catch (const Fail &fail) {
            recover(fail);
        }
    }

    void shoot() {
        const int64_t time = now();
        roll();
        if (kit_->press || time >= next_glance_) kit_->look();
        if (kit_->press) {
            if (kit_->press->put(*kit_->ready, number_, key_)) key_ = false;
            else skipped_++;
        }
        number_++;
        if (glancing_ && number_ >= glance_due_) {
            glancing_ = false;
            if (kit_->glance.take()) {
                dark_ = kit_->glance.dark;
                if (looking_) {
                    char head[64];
                    snprintf(head, sizeof head, "picture view %u %u %zu", kit_->glance.width(), kit_->glance.height(), kit_->glance.pixels.size());
                    send(head, kit_->glance.pixels);
                }
            }
        }
        if (time >= next_glance_) {
            next_glance_ = time + SECOND / (looking_ ? 8 : 2);
            kit_->glance.put(*kit_->ready);
            glancing_ = true;
            glance_due_ = number_ + 2;
        }
        if (looking_ && time >= next_loud_) {
            next_loud_ = time + SECOND / 10;
            say("loud %.3f %.3f %.3f %.3f", ears_->peak(GAME), ears_->peak(DESK), ears_->peak(MUSIC), ears_->peak(MIC));
        }
        if (time >= next_beat_) {
            beat();
            check();
        }
    }

    void beat() {
        next_beat_ = now() + SECOND / 2;
        const int fresh = kit_ ? kit_->stage.fresh() * 2 : 0;
        say("beat %.1f %llu %d %lld %.0f", (double)tape_->length, (unsigned long long)tape_->bytes, fresh, (long long)skipped_, (double)tape_->kept);
    }

    void check() {
        need(kit_->gpu->device->GetDeviceRemovedReason(), "gpu");
        if (kit_->press && kit_->press->card && !kit_->press->given && now() - rolled_ > SECOND * 3) {
            card_ = false; /* взялся и молчит: дальше сжимает процессор */
            throw Fail{"encoder silent", E_FAIL};
        }
        if (!kit_->press || kit_->press->given > 600) failures_ = 0;
        if (kit_->stage.gone()) {
            say("gone");
            finish();
            kit_.reset();
            return;
        }
        kit_->stage.judge(dark_ || !kit_->stage.picture());
        const bool blind = kit_->stage.blind();
        if (blind != blind_) say("black %d", blind);
        blind_ = blind;
    }

    void recover(const Fail &fail) {
        say("trouble %s %08lx", fail.where, (unsigned long)fail.code);
        if (++failures_ >= 3) card_ = false;
        kit_.reset();
        glancing_ = false;
        key_ = true;
        for (int i = 0; !kit_; i++) {
            Sleep(300);
            try {
                assemble();
            } catch (const Fail &) {
                if (i >= 30) throw;
            }
        }
    }

    void finish() {
        if (!kit_) return;
        try {
            if (kit_->press) kit_->press->finish();
        } catch (const Fail &fail) {
            say("trouble %s %08lx", fail.where, (unsigned long)fail.code);
        }
        tape_->end(place());
    }

    void obey() {
        Order order;
        while (orders_.take(order)) {
            const std::string &what = order.what, &rest = order.rest;
            if (what == "quit") over_ = true;
            if (what == "look") looking_ = rest == "1";
            if (what == "program" && ears_) ears_->program(strtoul(rest.c_str(), nullptr, 10));
            if (what == "level" && ears_) {
                const size_t cut = rest.find(' ');
                for (int part = 0; cut != std::string::npos && part < PARTS; part++) {
                    if (rest.compare(0, cut, PART_NAMES[part]) == 0) ears_->level(part, loudness(strtod(rest.c_str() + cut, nullptr)));
                }
            }
            if (what == "music" && ears_) sing(order);
            if (what == "start" && kit_) {
                key_ = wanted_ = true;
                skipped_ = 0;
                tape_->start(widen(rest), place());
                SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED);
            }
            if (what == "stop") {
                wanted_ = false;
                tape_->stop(place());
                SetThreadExecutionState(ES_CONTINUOUS);
            }
            if (what == "save") {
                const size_t cut = rest.find(' ');
                if (cut != std::string::npos) tape_->save(atoi(rest.c_str()), widen(rest.substr(cut + 1)), place());
            }
        }
    }

    /* music через_мс частота каналов усиление байт, за строкой звук. Просто music: дальше тишина. */
    void sing(Order &order) {
        double later = 0;
        Score score;
        if (sscanf(order.rest.c_str(), "%lf %u %u %f", &later, &score.rate, &score.channels, &score.gain) == 4 &&
            score.rate >= 4000 && score.rate <= 400000 && score.channels >= 1 && score.channels <= 2) {
            score.data.resize(order.data.size() / (score.channels * 2) * score.channels);
            memcpy(score.data.data(), order.data.data(), score.data.size() * 2);
        }
        score.when = order.came + (int64_t)(later * SECOND / 1000);
        ears_->music(std::move(score));
    }

    const Wish wish_;
    Orders &orders_;
    const HMONITOR monitor_;
    const Shape shape_;
    Alarm alarm_;
    std::atomic<bool> filming_{false}; /* лента уже есть */
    std::unique_ptr<Tape> tape_;
    std::unique_ptr<Ears> ears_;
    std::unique_ptr<Kit> kit_;
    int64_t zero_ = 0, rolled_ = 0, number_ = 0, skipped_ = 0;
    int64_t next_beat_ = 0, next_glance_ = 0, next_loud_ = 0, glance_due_ = 0;
    int failures_ = 0;
    bool card_ = wish_.card;
    bool wanted_ = false; /* просили писать файл */
    bool over_ = false, key_ = false, looking_ = false, glancing_ = false, dark_ = false, blind_ = false;
};

/* --- запуск ------------------------------------------------------------------------------------------------------ */

/* Windows любит экономить на программах без окна, а нам нельзя опаздывать. */
void stay_awake() {
    PROCESS_POWER_THROTTLING_STATE state{};
    state.Version = PROCESS_POWER_THROTTLING_CURRENT_VERSION;
    state.ControlMask = PROCESS_POWER_THROTTLING_EXECUTION_SPEED | 0x4 /* IGNORE_TIMER_RESOLUTION, Windows 11 */;
    if (!SetProcessInformation(GetCurrentProcess(), ProcessPowerThrottling, &state, sizeof state)) {
        state.ControlMask = PROCESS_POWER_THROTTLING_EXECUTION_SPEED;
        SetProcessInformation(GetCurrentProcess(), ProcessPowerThrottling, &state, sizeof state);
    }
}

void about() {
    const auto gpu = Gpu::open(MonitorFromPoint({0, 0}, MONITOR_DEFAULTTOPRIMARY));
    const std::string card = card_press(*gpu);
    say("gpu %s", gpu->name.c_str());
    say("card %s", card.empty() ? "-" : card.c_str());
    say("windows %d", can_see_windows());
    say("border %d", !can_hide_border());
}

int work(int count, wchar_t **words) {
    const std::wstring what = count > 1 ? words[1] : L"";
    const Wish wish = read(count, words);
    Orders orders;
    try {
        if (what == L"about") {
            about();
        } else if (what == L"film") {
            orders.listen(wish.parent);
            Camera(wish, orders).run();
        } else if (what == L"pics") {
            orders.listen(wish.parent);
            Order order;
            bool over = false;
            for (Pics pics; !over && WaitForSingleObject(orders.coming(), INFINITE) == WAIT_OBJECT_0;) {
                while (!over && orders.take(order)) {
                    if (order.what == "quit") over = true;
                    else pics.show(order.what, order.rest);
                }
            }
        } else {
            return 1;
        }
    } catch (const Fail &fail) {
        say("trouble %s %08lx", fail.where, (unsigned long)fail.code);
        return 2;
    }
    return 0;
}

}  // namespace

int wmain(int count, wchar_t **words) {
    SetErrorMode(SEM_FAILCRITICALERRORS | SEM_NOGPFAULTERRORBOX | SEM_NOOPENFILEERRORBOX);
    SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
    int code = 3;
    if (!LoadLibraryExW(L"mfplat.dll", nullptr, LOAD_LIBRARY_SEARCH_SYSTEM32)) {
        say("trouble media %08lx", (unsigned long)HRESULT_FROM_WIN32(GetLastError())); /* Windows N без проигрывателя */
    } else if (FAILED(RoInitialize(RO_INIT_MULTITHREADED)) || FAILED(MFStartup(MF_VERSION, MFSTARTUP_LITE))) {
        say("trouble media 0");
    } else {
        stay_awake();
        code = work(count, words);
    }
    say("end");
    hush();
    ExitProcess(code); /* потоки, которые ждут приказов, сами не закончатся */
}
