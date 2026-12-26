#include "tape.h"

#include <algorithm>

#include "ears.h"
#include "mp4.h"

namespace {

constexpr int64_t PART = MP4_SCALE;       /* долей в секунде */
constexpr int SPARE = 30;                 /* столько лишних секунд помним: пока их пишут в файл, они не затрутся */
constexpr size_t MOST = 64 << 20;         /* больше в памяти не копим: значит, диск встал */
constexpr uint64_t LEFT = 300ull << 20;   /* столько места на диске оставляем человеку */

int64_t block_at(int64_t when) { return Ears::block_of(when * (SECOND / 1000) / (PART / 1000)); }

uint64_t free_space(const std::wstring &path) {
    ULARGE_INTEGER left;
    const size_t cut = path.find_last_of(L"\\/");
    return GetDiskFreeSpaceExW(path.substr(0, cut == std::wstring::npos ? 0 : cut + 1).c_str(), &left, nullptr, nullptr) ? left.QuadPart : ~0ull;
}

std::wstring another(const std::wstring &path, int part) {
    const size_t dot = path.rfind(L'.');
    return path.substr(0, dot) + L" (" + std::to_wstring(part) + L")" + (dot == std::wstring::npos ? L"" : path.substr(dot));
}

Mp4Form form_of(const Reel &reel, const std::vector<uint8_t> &head, int64_t first) {
    Mp4Form form{};
    form.width = (int)reel.shape.width, form.height = (int)reel.shape.height, form.fps = (int)reel.shape.fps;
    form.head = head.data(), form.head_size = (int)head.size();
    form.sound = reel.sound;
    form.made = (uint64_t)(reel.began + first / PART);
    return form;
}

}  // namespace

/* --- файл ------------------------------------------------------------------------------------------- */

struct Tape::Film {
    std::wstring path, base;
    int part = 1;
    FILE *file = nullptr;
    Mp4 *mp4 = nullptr;
    std::shared_ptr<const std::vector<uint8_t>> head;
    int64_t next_sound = 0;
    int64_t until = INT64_MAX, deadline = INT64_MAX; /* когда закончить и сколько ждать опоздавших */
    int64_t check = 0;
};

/* --- последние минуты ------------------------------------------------------------------------------------ */

/* Файл, в котором новое пишется поверх самого старого. Сам исчезает, когда программа закрылась. */
class Tape::Ring {
public:
    struct Entry {
        uint64_t place; /* сквозной номер байта, место в файле это остаток от деления на room */
        int64_t when;
        uint32_t size;
        int32_t shift;
        bool sound, key;
    };

    Ring(const std::wstring &path, uint64_t room) : room_(room) {
        file_ = CreateFileW(path.c_str(), GENERIC_READ | GENERIC_WRITE | DELETE, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, nullptr,
                            CREATE_ALWAYS, FILE_ATTRIBUTE_NOT_CONTENT_INDEXED | FILE_FLAG_DELETE_ON_CLOSE, nullptr);
        if (file_ == INVALID_HANDLE_VALUE) throw Fail{"ring", HRESULT_FROM_WIN32(GetLastError())};
    }
    ~Ring() { CloseHandle(file_); }
    Ring(const Ring &) = delete;
    Ring &operator=(const Ring &) = delete;

    bool put(const Piece &piece) {
        const uint32_t size = (uint32_t)piece.data.size();
        uint64_t place = total_;
        if (place % room_ + size > room_) place += room_ - place % room_; /* в конец не влезло: с начала */
        total_ = place + size;
        while (!entries.empty() && entries.front().place + room_ < total_) entries.pop_front();
        if (!move(place, (void *)piece.data.data(), size, true)) return false;
        entries.push_back({place, piece.when, size, piece.shift, piece.sound, piece.key});
        return true;
    }

    /* Можно звать из другого потока. false: этот кусок уже затёрт. */
    bool get(const Entry &entry, std::vector<uint8_t> &data) {
        data.resize(entry.size);
        return move(entry.place, data.data(), entry.size, false) && entry.place + room_ >= total_;
    }

    std::deque<Entry> entries;
    std::shared_ptr<const std::vector<uint8_t>> head;

private:
    bool move(uint64_t place, void *data, uint32_t size, bool write) {
        OVERLAPPED where{};
        DWORD done = 0;
        where.Offset = (DWORD)(place % room_);
        where.OffsetHigh = (DWORD)(place % room_ >> 32);
        return (write ? WriteFile(file_, data, size, &done, &where) : ReadFile(file_, data, size, &done, &where)) && done == size;
    }

    HANDLE file_;
    const uint64_t room_;
    std::atomic<uint64_t> total_{0};
};

/* --- очередь --------------------------------------------------------------------------------------------- */

Tape::Tape(const Reel &reel) : reel_(reel) {
    if (reel.keep) {
        const uint64_t second = ((uint64_t)reel.shape.rate * 5 / 4 + reel.sound_rate) / 8;
        const uint64_t room = second * (reel.keep + SPARE + 15) + (16 << 20);
        try {
            if (free_space(reel.ring) < room + LEFT) throw Fail{"room", HRESULT_FROM_WIN32(ERROR_DISK_FULL)};
            ring_ = std::make_shared<Ring>(reel.ring, room);
        } catch (const Fail &fail) {
            say("trouble %s %08lx", fail.where, (unsigned long)fail.code);
        }
    }
    worker_ = std::thread([this] { work(); });
}

Tape::~Tape() {
    {
        std::lock_guard<std::mutex> hold(lock_);
        over_ = true;
    }
    ready_.notify_one();
    worker_.join();
}

void Tape::order(Order &&order) {
    std::lock_guard<std::mutex> hold(lock_);
    if (order.what == Order::PIECE) {
        const Piece &piece = order.piece;
        if (waiting_ > MOST && !full_) {
            full_ = true;
            say("trouble slow 0");
        }
        if (full_ && !piece.sound) { /* звук пропускать нельзя, а картинку можно до следующего ключевого кадра */
            if (waiting_ > MOST / 4 || !piece.key) return;
            full_ = false;
        }
        waiting_ += piece.data.size();
    } else {
        busy_ = true;
    }
    queue_.push_back(std::move(order));
    ready_.notify_one();
}

void Tape::put(Piece &&piece) {
    Order one;
    one.piece = std::move(piece);
    order(std::move(one));
}

void Tape::start(const std::wstring &path, int64_t from) { order({Order::START, {}, path, from, 0}); }
void Tape::stop(int64_t until) { order({Order::STOP, {}, L"", until, 0}); }
void Tape::save(int seconds, const std::wstring &path, int64_t until) { order({Order::SAVE, {}, path, until, seconds}); }
void Tape::end(int64_t until) { order({Order::END, {}, L"", until, 0}); }

void Tape::work() {
    for (;;) {
        Order next;
        bool have = false;
        {
            std::unique_lock<std::mutex> hold(lock_);
            if (queue_.empty()) busy_ = film_ || !saves_.empty() || (ended_ && !heard(end_) && now() < last_call_);
            ready_.wait_for(hold, std::chrono::milliseconds(100), [this] { return over_ || !queue_.empty(); });
            if (!queue_.empty()) {
                next = std::move(queue_.front());
                queue_.pop_front();
                waiting_ -= next.piece.data.size();
                have = true;
            } else if (over_) {
                break;
            }
        }
        if (have) obey(next);
        settle();
    }
    if (film_) close();
    for (const Wait &wait : saves_) cut(wait.order);
    for (std::thread &one : savers_) one.join();
}

void Tape::obey(Order &order) {
    switch (order.what) {
    case Order::PIECE:
        if (order.piece.sound) sound(order.piece);
        else picture(order.piece);
        break;
    case Order::START:
        if (film_) close();
        next_path_ = order.path;
        next_from_ = order.when;
        break;
    case Order::STOP:
        if (!next_path_.empty()) say("done 0 0 -"); /* остановили раньше, чем пришёл первый кадр */
        next_path_.clear();
        if (film_) film_->until = std::min(film_->until, order.when), film_->deadline = now() + SECOND * 2;
        break;
    case Order::SAVE:
        saves_.push_back({std::move(order), now() + SECOND * 2});
        break;
    case Order::END:
        ended_ = true;
        end_ = order.when;
        last_call_ = now() + SECOND;
        next_path_.clear();
        if (film_) film_->until = std::min(film_->until, order.when), film_->deadline = std::min(film_->deadline, now() + SECOND);
        break;
    }
}

/* Всё ли, что было до этого момента, уже дошло. */
bool Tape::heard(int64_t until) const {
    return (ended_ || seen_ + PART / (int64_t)reel_.shape.fps >= until) && (!reel_.sound || sounds_ >= block_at(until));
}

void Tape::settle() {
    if (film_ && film_->until != INT64_MAX && (heard(film_->until) || now() > film_->deadline)) close();
    for (size_t i = 0; i < saves_.size();) {
        if (!heard(saves_[i].order.when) && now() < saves_[i].deadline) {
            i++;
            continue;
        }
        cut(saves_[i].order);
        saves_.erase(saves_.begin() + i);
    }
}

void Tape::picture(const Piece &piece) {
    seen_ = piece.when;
    if (!next_path_.empty() && piece.key && piece.head && piece.when >= next_from_) open(piece);
    if (film_ && piece.when < film_->until) {
        if (piece.head && *piece.head != *film_->head) { /* видеокарту сменили на ходу: в одном файле так нельзя */
            const std::wstring base = film_->base;
            const int part = film_->part + 1;
            close();
            next_path_ = another(base, part);
            open(piece);
            if (film_) film_->base = base, film_->part = part;
        }
        if (film_ && !mp4_picture(film_->mp4, piece.data.data(), (uint32_t)piece.data.size(), piece.when, piece.shift, piece.key))
            broken("disk", GetLastError());
        if (film_) {
            length = mp4_length(film_->mp4);
            bytes = mp4_size(film_->mp4);
            if (now() > film_->check) {
                film_->check = now() + SECOND * 5;
                if (free_space(film_->path) < LEFT) broken("room", ERROR_DISK_FULL);
            }
        }
    }
    if (piece.key && piece.head && ring_ && (!ring_->head || *ring_->head != *piece.head)) {
        ring_->entries.clear();
        ring_->head = piece.head;
    }
    keep(piece);
}

void Tape::sound(const Piece &piece) {
    sounds_ = piece.when + 1;
    recent_.push_back(piece);
    if (recent_.size() > 5 * RATE / BLOCK) recent_.pop_front();
    if (film_) write_sound(piece);
    keep(piece);
}

/* --- файл ---------------------------------------------------------------------------------------------------- */

void Tape::open(const Piece &piece) {
    auto film = std::make_unique<Film>();
    film->path = film->base = next_path_;
    film->head = piece.head;
    film->next_sound = std::max<int64_t>(block_at(piece.when), 0);
    next_path_.clear();
    film->file = _wfopen(film->path.c_str(), L"wb");
    if (!film->file) {
        say("trouble open %08lx", (unsigned long)HRESULT_FROM_WIN32(GetLastError()));
        return;
    }
    setvbuf(film->file, nullptr, _IOFBF, 1 << 20);
    const Mp4Form form = form_of(reel_, *piece.head, piece.when);
    film->mp4 = mp4_open(film->file, &form);
    if (!film->mp4) {
        fclose(film->file);
        say("trouble open %08lx", (unsigned long)HRESULT_FROM_WIN32(GetLastError()));
        return;
    }
    film_ = std::move(film);
    say("filming %s", narrow(film_->path.c_str()).c_str());
    for (const Piece &one : recent_) write_sound(one);
}

void Tape::write_sound(const Piece &piece) {
    if (!film_ || piece.when < film_->next_sound || (film_->until != INT64_MAX && piece.when >= block_at(film_->until))) return;
    film_->next_sound = piece.when + 1;
    if (!mp4_sound(film_->mp4, piece.data.data(), (uint32_t)piece.data.size())) broken("disk", GetLastError());
}

void Tape::close() {
    const std::unique_ptr<Film> film = std::move(film_);
    const double seconds = mp4_length(film->mp4);
    const bool fine = mp4_close(film->mp4) != 0;
    _fseeki64(film->file, 0, SEEK_END);
    const long long size = _ftelli64(film->file);
    fclose(film->file);
    length = 0, bytes = 0;
    if (!fine) say("trouble disk %08lx", (unsigned long)HRESULT_FROM_WIN32(ERROR_DISK_FULL));
    say("done %.2f %lld %s", seconds, size, narrow(film->path.c_str()).c_str());
}

/* Диск не принял или кончилось место. Снятое до этого места открывается. */
void Tape::broken(const char *where, DWORD code) {
    say("trouble %s %08lx", where, (unsigned long)HRESULT_FROM_WIN32(code));
    if (film_) close();
}

/* --- последние минуты -------------------------------------------------------------------------------------------- */

void Tape::keep(const Piece &piece) {
    if (!ring_ || !ring_->head) return;
    if (!ring_->put(piece)) {
        say("trouble ring %08lx", (unsigned long)HRESULT_FROM_WIN32(GetLastError()));
        ring_.reset();
        kept = 0;
        return;
    }
    if (piece.sound) return;
    std::deque<Ring::Entry> &entries = ring_->entries;
    const int64_t old = piece.when - (int64_t)(reel_.keep + SPARE) * PART;
    while (!entries.empty() && !entries.front().sound && entries.front().when < old) entries.pop_front();
    while (!entries.empty() && entries.front().sound) entries.pop_front();
    if (!entries.empty()) kept = std::min<double>(reel_.keep, (double)(piece.when - entries.front().when) / PART);
}

/* Отрезает последние секунды и пишет их в файл отдельным потоком. */
void Tape::cut(const Order &order) {
    const auto fail = [](const char *why) { say("trouble %s 0", why); };
    if (!ring_ || !ring_->head) return fail("empty");
    const std::deque<Ring::Entry> &entries = ring_->entries;
    const int64_t wanted = order.when - (int64_t)order.seconds * PART;
    int64_t from = -1, to = 0;
    for (const Ring::Entry &one : entries) {
        if (!one.sound && one.key && one.when < order.when && (from < 0 || one.when <= wanted)) from = one.when;
        if (!one.sound && one.when < order.when) to = one.when + PART / (int64_t)reel_.shape.fps;
    }
    if (from < 0) return fail("empty");
    /* секунда картинки, секунда звука: так файл плавно идёт и с медленного диска */
    std::vector<Ring::Entry> chosen, sounds;
    const int64_t first = std::max<int64_t>(block_at(from), 0), last = block_at(to);
    for (const Ring::Entry &one : entries) {
        if (one.sound && one.when >= first && one.when < last) sounds.push_back(one);
    }
    size_t next = 0;
    int64_t turn = from + PART;
    for (const Ring::Entry &one : entries) {
        if (one.sound || one.when < from || one.when >= to) continue;
        if (one.when >= turn) {
            for (; next < sounds.size() && sounds[next].when < block_at(turn); next++) chosen.push_back(sounds[next]);
            turn += PART;
        }
        chosen.push_back(one);
    }
    for (; next < sounds.size(); next++) chosen.push_back(sounds[next]);

    savers_.emplace_back([this, chosen = std::move(chosen), path = order.path, head = ring_->head, ring = ring_, from] {
        SetThreadPriority(GetCurrentThread(), THREAD_PRIORITY_BELOW_NORMAL);
        const Mp4Form form = form_of(reel_, *head, from);
        FILE *file = _wfopen(path.c_str(), L"wb");
        Mp4 *mp4 = file ? mp4_plan(&form) : nullptr;
        if (!mp4) {
            say("trouble open %08lx", (unsigned long)HRESULT_FROM_WIN32(GetLastError()));
            if (file) fclose(file);
            return;
        }
        setvbuf(file, nullptr, _IOFBF, 1 << 20);
        for (const Ring::Entry &one : chosen) {
            if (one.sound) mp4_plan_sound(mp4, one.size);
            else mp4_plan_picture(mp4, one.size, one.when, one.shift, one.key);
        }
        const double seconds = mp4_length(mp4);
        bool fine = mp4_begin(mp4, file) != 0;
        std::vector<uint8_t> data;
        for (size_t i = 0; fine && i < chosen.size(); i++) fine = ring->get(chosen[i], data) && mp4_data(mp4, data.data(), (uint32_t)data.size());
        fine = mp4_end(mp4) && fine;
        const long long size = _ftelli64(file);
        fine = !fclose(file) && fine;
        if (fine) {
            say("saved %.2f %lld %s", seconds, size, narrow(path.c_str()).c_str());
        } else {
            _wremove(path.c_str());
            say("trouble save %08lx", (unsigned long)HRESULT_FROM_WIN32(GetLastError()));
        }
    });
}
