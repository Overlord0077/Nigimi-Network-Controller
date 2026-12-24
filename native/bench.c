/* Замеры для оценки компьютера: процессор, память и диски.
 *
 * Отдельная программа, потому что на Python такое не измерить: он мерил бы сам себя.
 * Папки, где проверить диск, приходят в командной строке. Ответы уходят строками «название число»
 * в стандартный вывод. На диск пишется один временный файл, и Windows сама стирает его, как только
 * программа закрылась, даже если её остановили посередине.
 */
#define WIN32_LEAN_AND_MEAN
#define _WIN32_WINNT 0x0601
#include <windows.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "work.h"

#define MB (1024u * 1024u)
#define MOST 256        /* потоков больше не бывает у домашних процессоров */
#define LONG_RUN 20     /* секунд под полной нагрузкой: за это время видно, держит ли охлаждение */
#define PIECE (1 * MB)  /* так диск читают игры, когда грузят карту */
#define QUEUE 8
#define FILE_SIZE (768ull * MB)
#define ROOM (4096ull * MB) /* свободного места меньше: диск не трогаем */

static double tick;

static double now(void) {
    LARGE_INTEGER at;
    QueryPerformanceCounter(&at);
    return (double)at.QuadPart * tick;
}

static void say(const char *name, double value) {
    printf("%s %.4f\n", name, value);
    fflush(stdout);
}

/* --- процессор ------------------------------------------------------------------------------------- */

typedef struct {
    volatile LONG64 turns;
    uint32_t seed, junk;
    char apart[112]; /* соседние потоки не должны мешать друг другу */
} Hand;

static volatile LONG stop;

static DWORD WINAPI labour(void *given) {
    Hand *hand = given;
    Work *work = work_new(hand->seed);
    if (!work) return 1;
    while (!stop) {
        hand->junk += work_turn(work);
        hand->turns++;
    }
    work_free(work);
    return 0;
}

static LONG64 total(Hand *hands, int count) {
    LONG64 sum = 0;
    int i;
    for (i = 0; i < count; i++) sum += hands[i].turns;
    return sum;
}

/* Лучший из коротких отрезков: одно ядро часто отвлекают другие программы. */
static void one_core(void) {
    Work *work = work_new(7);
    double best = 0, start, spent;
    uint32_t junk = 0;
    int round, turns;
    if (!work) return;
    SetThreadPriority(GetCurrentThread(), THREAD_PRIORITY_ABOVE_NORMAL);
    for (round = 0; round < 12; round++) {
        turns = 0;
        start = now();
        do {
            junk += work_turn(work);
            turns++;
            spent = now() - start;
        } while (spent < 0.25);
        if (turns / spent > best) best = turns / spent;
        say("at", 0.02 + 0.08 * (round + 1) / 12);
    }
    SetThreadPriority(GetCurrentThread(), THREAD_PRIORITY_NORMAL);
    work_free(work);
    say("single", best);
    if (junk == 1) say("junk", 1);
}

static void all_cores(int count) {
    static Hand hands[MOST];
    HANDLE threads[MOST];
    LONG64 before, after;
    double start, at;
    int i, second;
    for (i = 0; i < count; i++) {
        hands[i].seed = 11 + i;
        threads[i] = CreateThread(0, 0, labour, &hands[i], 0, 0);
        if (threads[i]) SetThreadPriority(threads[i], THREAD_PRIORITY_BELOW_NORMAL); /* окно Nigimi не замирает */
    }
    Sleep(300);
    before = total(hands, count);
    start = now();
    for (second = 0; second < LONG_RUN; second++) {
        Sleep(1000);
        after = total(hands, count);
        at = now();
        say("second", (double)(after - before) / (at - start));
        before = after;
        start = at;
        say("at", 0.10 + 0.45 * (second + 1) / LONG_RUN);
    }
    stop = 1;
    for (i = 0; i < count; i++)
        if (threads[i]) {
            WaitForSingleObject(threads[i], 5000);
            CloseHandle(threads[i]);
        }
}

/* Кэш третьего уровня. У Ryzen X3D он большой только на одной половине, нужен наибольший. */
static void cache(void) {
    DWORD size = 0, at = 0, best = 0;
    char *data;
    GetLogicalProcessorInformationEx(RelationCache, 0, &size);
    data = size ? malloc(size) : 0;
    if (data && GetLogicalProcessorInformationEx(RelationCache, (void *)data, &size))
        while (at < size) {
            SYSTEM_LOGICAL_PROCESSOR_INFORMATION_EX *one = (void *)(data + at);
            if (one->Cache.Level == 3 && one->Cache.CacheSize > best) best = one->Cache.CacheSize;
            at += one->Size;
        }
    free(data);
    if (best) say("cache", best / (double)MB);
}

/* --- память ---------------------------------------------------------------------------------------- */

typedef struct {
    const uint64_t *data;
    uint32_t count;
    volatile LONG64 bytes;
    uint64_t junk;
} Reader;

static DWORD WINAPI reading(void *given) {
    Reader *reader = given;
    while (!stop) {
        reader->junk ^= sum_block(reader->data, reader->count);
        reader->bytes += (LONG64)reader->count * 8;
    }
    return 0;
}

static void memory(int cores) {
    const uint32_t each = 32 * MB; /* больше любого домашнего кэша, если потоков несколько */
    int count = cores < 2 ? 1 : (cores > 8 ? 8 : cores), i;
    uint32_t places = 128 * MB / 4, spot = 0, steps = 0;
    Reader readers[8];
    HANDLE threads[8];
    LONG64 bytes = 0;
    double start, spent;
    char *data = VirtualAlloc(0, (SIZE_T)each * count, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE);
    uint32_t *chain;
    if (data) {
        noise((uint8_t *)data, each, 5);
        for (i = 1; i < count; i++) memcpy(data + (SIZE_T)each * i, data, each);
        stop = 0;
        for (i = 0; i < count; i++) {
            readers[i].data = (const uint64_t *)(data + (SIZE_T)each * i);
            readers[i].count = each / 8;
            readers[i].bytes = 0;
            readers[i].junk = 0;
            threads[i] = CreateThread(0, 0, reading, &readers[i], 0, 0);
        }
        Sleep(100);
        for (i = 0; i < count; i++) bytes -= readers[i].bytes;
        start = now();
        Sleep(1500);
        for (i = 0; i < count; i++) bytes += readers[i].bytes;
        spent = now() - start;
        stop = 1;
        for (i = 0; i < count; i++)
            if (threads[i]) {
                WaitForSingleObject(threads[i], 5000);
                CloseHandle(threads[i]);
            }
        VirtualFree(data, 0, MEM_RELEASE);
        say("read", (double)bytes / spent / 1e9);
    }
    say("at", 0.60);
    chain = VirtualAlloc(0, (SIZE_T)places * 4, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE);
    if (chain) {
        chain_fill(chain, places, 3);
        start = now();
        do {
            spot = chain_walk(chain, spot, 100000);
            steps += 100000;
            spent = now() - start;
        } while (spent < 1.0);
        say("delay", spent / steps * 1e9);
        if (spot == places) say("junk", 1);
        VirtualFree(chain, 0, MEM_RELEASE);
    }
    say("at", 0.65);
}

/* --- диски ----------------------------------------------------------------------------------------- */

/* Одна очередь запросов к файлу. Возвращает мегабайты в секунду или 0. */
static double flow(HANDLE file, char *data, uint64_t size, DWORD piece, int queue, double most, int scatter) {
    OVERLAPPED asks[QUEUE];
    HANDLE done[QUEUE];
    uint64_t place = 0, bytes = 0, pieces = size / piece;
    double start, spent;
    uint32_t seed = 77;
    int i, bad = 0;
    DWORD got;
    memset(asks, 0, sizeof(asks));
    for (i = 0; i < queue; i++) done[i] = asks[i].hEvent = CreateEventW(0, TRUE, FALSE, 0);
    start = now();
    for (i = 0; i < queue; i++) {
        uint64_t where;
        seed = seed * 1664525u + 1013904223u;
        where = scatter ? ((uint64_t)(seed >> 4) % pieces) * piece : place++ % pieces * piece;
        asks[i].Offset = (DWORD)where;
        asks[i].OffsetHigh = (DWORD)(where >> 32);
        if (!ReadFile(file, data + (SIZE_T)i * piece, piece, 0, &asks[i]) && GetLastError() != ERROR_IO_PENDING) {
            SetEvent(done[i]);
            bad = 1;
        }
    }
    for (i = 0; !bad; i = (i + 1) % queue) {
        uint64_t where;
        if (!GetOverlappedResult(file, &asks[i], &got, TRUE) || got != piece) {
            bad = 1;
            break;
        }
        bytes += got;
        if (now() - start > most) break;
        seed = seed * 1664525u + 1013904223u;
        where = scatter ? ((uint64_t)(seed >> 4) % pieces) * piece : place++ % pieces * piece;
        asks[i].Offset = (DWORD)where;
        asks[i].OffsetHigh = (DWORD)(where >> 32);
        ResetEvent(done[i]);
        if (!ReadFile(file, data + (SIZE_T)i * piece, piece, 0, &asks[i]) && GetLastError() != ERROR_IO_PENDING) bad = 1;
    }
    spent = now() - start;
    CancelIo(file);
    for (i = 0; i < queue; i++) {
        GetOverlappedResult(file, &asks[i], &got, TRUE); /* пока диск пишет в память, отдавать её нельзя */
        CloseHandle(done[i]);
    }
    return bad || spent <= 0 ? 0 : (double)bytes / spent / 1e6;
}

static void disk(const wchar_t *folder, int number, double from, double share) {
    wchar_t path[MAX_PATH + 64];
    char name[32];
    ULARGE_INTEGER room;
    LARGE_INTEGER end;
    OVERLAPPED ask;
    HANDLE file;
    uint64_t size = 0;
    double start, spent = 0;
    char *data;
    DWORD got;
    if (wcslen(folder) >= MAX_PATH || !GetDiskFreeSpaceExW(folder, &room, 0, 0) || room.QuadPart < ROOM) return;
    _snwprintf(path, MAX_PATH + 63, L"%ls\\nigimi-%lu.tmp", folder, GetCurrentProcessId());
    path[MAX_PATH + 63] = 0;
    data = VirtualAlloc(0, QUEUE * PIECE, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE);
    if (!data) return;
    noise((uint8_t *)data, QUEUE * PIECE, 9);
    file = CreateFileW(path, GENERIC_READ | GENERIC_WRITE, 0, 0, CREATE_NEW,
                       FILE_FLAG_NO_BUFFERING | FILE_FLAG_OVERLAPPED | FILE_FLAG_DELETE_ON_CLOSE, 0);
    if (file != INVALID_HANDLE_VALUE) {
        end.QuadPart = FILE_SIZE;
        SetFilePointerEx(file, end, 0, FILE_BEGIN);
        SetEndOfFile(file); /* место сразу целиком, чтобы файл лежал одним куском */
        memset(&ask, 0, sizeof(ask));
        ask.hEvent = CreateEventW(0, TRUE, FALSE, 0);
        start = now();
        while (size < FILE_SIZE && spent < 5.0) { /* медленному диску хватит и того, что успел */
            ask.Offset = (DWORD)size;
            ask.OffsetHigh = (DWORD)(size >> 32);
            if (!WriteFile(file, data, QUEUE * PIECE, 0, &ask) && GetLastError() != ERROR_IO_PENDING) break;
            if (!GetOverlappedResult(file, &ask, &got, TRUE) || got != QUEUE * PIECE) break;
            size += got;
            spent = now() - start;
        }
        CloseHandle(ask.hEvent);
        if (size >= 64ull * MB) {
            _snprintf(name, sizeof(name), "write%d", number);
            say(name, (double)size / spent / 1e6);
            say("at", from + share * 0.4);
            _snprintf(name, sizeof(name), "load%d", number);
            say(name, flow(file, data, size, PIECE, QUEUE, 2.0, 0));
            say("at", from + share * 0.7);
            _snprintf(name, sizeof(name), "random%d", number);
            say(name, flow(file, data, size, 4096, 1, 2.0, 1));
        }
        CloseHandle(file);
    }
    VirtualFree(data, 0, MEM_RELEASE);
    say("at", from + share);
}

int wmain(int count, wchar_t **words) {
    LARGE_INTEGER rate;
    SYSTEM_INFO system;
    int threads, i, disks;
    if (count < 2) return 2; /* без списка папок делать нечего */
    QueryPerformanceFrequency(&rate);
    tick = 1.0 / (double)rate.QuadPart;
    GetSystemInfo(&system);
    threads = system.dwNumberOfProcessors > MOST ? MOST : (int)system.dwNumberOfProcessors;
    SetErrorMode(SEM_FAILCRITICALERRORS);
    cache();
    one_core();
    all_cores(threads);
    memory(threads);
    disks = wcscmp(words[1], L"-") ? count - 1 : 0; /* одна черта: диски не проверять */
    for (i = 0; i < disks; i++) disk(words[i + 1], i, 0.65 + 0.35 * i / disks, 0.35 / disks);
    say("done", 1);
    return 0;
}
