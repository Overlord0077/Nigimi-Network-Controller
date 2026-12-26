/* Разговор с Nigimi: строки и картинки уходят в стандартный вывод отдельным потоком. */
#include "cam.h"

#include <avrt.h>

#include <algorithm>
#include <condition_variable>
#include <cstdarg>
#include <cstdio>
#include <deque>

namespace {

class Talk {
public:
    Talk() : worker_([this] { work(); }) {}

    void put(std::string text, std::vector<uint8_t> data = {}) {
        std::lock_guard<std::mutex> hold(lock_);
        if (!data.empty()) {
            if (picture_) return; /* прошлую картинку ещё не забрали */
            picture_ = true;
        }
        queue_.push_back({std::move(text), std::move(data)});
        ready_.notify_one();
    }

    void finish() {
        {
            std::lock_guard<std::mutex> hold(lock_);
            over_ = true;
        }
        ready_.notify_one();
        if (worker_.joinable()) worker_.join();
    }

private:
    struct Item {
        std::string text;
        std::vector<uint8_t> data;
    };

    void work() {
        const HANDLE out = GetStdHandle(STD_OUTPUT_HANDLE);
        for (;;) {
            Item item;
            {
                std::unique_lock<std::mutex> hold(lock_);
                ready_.wait(hold, [this] { return over_ || !queue_.empty(); });
                if (queue_.empty()) return;
                item = std::move(queue_.front());
                queue_.pop_front();
            }
            item.text += '\n';
            write(out, item.text.data(), item.text.size());
            if (item.data.empty()) continue;
            write(out, item.data.data(), item.data.size());
            std::lock_guard<std::mutex> hold(lock_);
            picture_ = false;
        }
    }

    static void write(HANDLE out, const void *data, size_t size) {
        DWORD done = 0;
        for (const char *at = (const char *)data; size; at += done, size -= done) {
            if (!WriteFile(out, at, (DWORD)size, &done, nullptr) || !done) return; /* Nigimi уже закрылась */
        }
    }

    std::mutex lock_;
    std::condition_variable ready_;
    std::deque<Item> queue_;
    bool picture_ = false, over_ = false;
    std::thread worker_;
};

Talk &talk() {
    static Talk *const one = new Talk; /* живёт до конца программы: договорить могут и последние потоки */
    return *one;
}

}  // namespace

void say(const char *format, ...) {
    va_list words, again;
    va_start(words, format);
    va_copy(again, words);
    std::string text((size_t)std::max(0, vsnprintf(nullptr, 0, format, words)), ' ');
    vsnprintf(text.data(), text.size() + 1, format, again);
    va_end(again);
    va_end(words);
    talk().put(std::move(text));
}

void send(const std::string &head, std::vector<uint8_t> data) { talk().put(head, std::move(data)); }

void hush() { talk().finish(); }

int64_t now() {
    static const int64_t frequency = [] {
        LARGE_INTEGER value;
        QueryPerformanceFrequency(&value);
        return value.QuadPart;
    }();
    LARGE_INTEGER value;
    QueryPerformanceCounter(&value);
    return value.QuadPart / frequency * SECOND + value.QuadPart % frequency * SECOND / frequency;
}

Hurry::Hurry(const wchar_t *kind) {
    DWORD number = 0;
    task_ = AvSetMmThreadCharacteristicsW(kind, &number);
}

Hurry::~Hurry() {
    if (task_) AvRevertMmThreadCharacteristics(task_);
}

std::string narrow(const wchar_t *text) {
    const int size = WideCharToMultiByte(CP_UTF8, 0, text, -1, nullptr, 0, nullptr, nullptr);
    std::string out((size_t)std::max(size, 1), '\0');
    WideCharToMultiByte(CP_UTF8, 0, text, -1, out.data(), size, nullptr, nullptr);
    out.pop_back();
    return out;
}

std::wstring widen(const std::string &text) {
    const int size = MultiByteToWideChar(CP_UTF8, 0, text.c_str(), -1, nullptr, 0);
    std::wstring out((size_t)std::max(size, 1), L'\0');
    MultiByteToWideChar(CP_UTF8, 0, text.c_str(), -1, out.data(), size);
    out.pop_back();
    return out;
}
