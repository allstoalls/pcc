// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#if !defined(__wasm__)
#include <fcntl.h>
#include <signal.h>
#if defined(__linux__)
#include <sys/sysinfo.h>
#elif defined(__APPLE__)
#include <sys/sysctl.h>
#endif
#include <unistd.h>
#endif
namespace Diagnostics {
Str format(Str text, Slice<Str> args) {
    if (!args.n) return text;
    Strings::Builder b;
    for (int i = 0; i < text.n; ++i) {
        int j = i + 1, k = 0;
        if (text[i] == '{')
            while (j < text.n && text[j] >= '0' && text[j] <= '9') k = k * 10 + text[j++] - '0';
        if (text[i] == '{' && j > i + 1 && j < text.n && text[j] == '}') {
            if (k < args.n) b.write_string(args[k]);
            i = j;
        } else b.write_byte(text[i]);
    }
    return b.string();
}

}
namespace StringUtil {
Str unquote_string(Str s) {
    Str t = s.sub(1, s.n - 1);
    if (Strings::index_byte(t, '\\') < 0) return t;
    Strings::Builder b;
    for (int i = 0; i < t.n; ++i) {
        if (t[i] == '\\' && i + 1 < t.n) i++;
        b.write_byte(t[i]);
    }
    return b.string();
}

}
struct Big {
    Slice<u32> d;
    void mul_add(u64 m, u32 a) {
        unsigned __int128 c = a;
        for (auto& x : d) {
            c += static_cast<unsigned __int128>(x) * m;
            x = u32(c);
            c >>= 32;
        }
        for (; c; c >>= 32) d.push(u32(c));
    }
    double to_double() const {
        int n = d.n;
        if (!n) return 0;
        int top = 32 - __builtin_clz(d[n - 1]), bits_n = (n - 1) * 32 + top;
        auto bit = [&](int i) { return i >= 0 ? d[i >> 5] >> (i & 31) & 1 : 0u; };
        if (bits_n <= 64) {
            u64 v = 0;
            for (int i = n - 1; i >= 0; --i) v = v << 32 | d[i];
            return double(v);
        }
        u64 v = 0;
        for (int i = 0; i < 63; ++i) v = v << 1 | bit(bits_n - 1 - i);
        bool sticky = false;
        for (int i = bits_n - 64; i >= 0 && !sticky; --i) sticky = bit(i);
        return ldexp(double(v << 1 | u64(sticky)), bits_n - 64);
    }
    Str to_dec() const {
        Slice<u32> q = Slices::clone(d);
        Slice<char> o;
        while (q.n) {
            u64 r = 0;
            for (int i = q.n - 1; i >= 0; --i) {
                r = r << 32 | q[i];
                q[i] = u32(r / 10);
                r %= 10;
            }
            o.push(char('0' + r));
            while (q.n && !q[q.n - 1]) q.n--;
        }
        if (!o.n) return "0";
        Slices::reverse(o);
        return {o.p, o.n};
    }
};

static bool parse_big(Str s, Big& b) {
    u32 base = 10;
    if (s.n > 2 && s[0] == '0') {
        int c = s[1] | 32;
        base = c == 'x' ? 16 : c == 'o' ? 8 : c == 'b' ? 2 : 10;
        if (base != 10) s = s.from(2);
    }
    if (!s.n) return false;
    for (int i = 0; i < s.n; ++i) {
        int c = s[i];
        if (c == '_') continue;
        u32 v = c >= '0' && c <= '9' ? u32(c - '0') : (c | 32) >= 'a' ? u32((c | 32) - 'a' + 10) : 99;
        if (v >= base) return false;
        b.mul_add(base, v);
    }
    return true;
}

namespace JsNum {
Number number_exponentiate(Number b, Number e) {
    if ((b == 1 || b == -1) && Math::is_inf(e, 0) || b == 1 && Math::is_na_n(e)) return nan();
    if (fabs(b) < 9.2e18 && b == trunc(b) && e >= 0 && e == trunc(e) && !Math::is_inf(e, 0)) {
        if (double mag = e * log2(fabs(b)); mag > 53 && mag <= 1024) {
            Big r;
            r.d.push(1);
            for (int i = 0; i < int(e); ++i) r.mul_add(u64(fabs(b)), 0);
            double v = r.to_double();
            return b < 0 && fmod(e, 2) == 1 ? -v : v;
        }
    }
    return pow(b, e);
}

Str parse_pseudo_big_int(Str s) {
    s = Strings::trim_suffix(s, "n");
    if (int c = s.n > 1 ? s[1] | 32 : 0; c != 'b' && c != 'o' && c != 'x') {
        s = Strings::trim_left(s, "0");
        return s.n ? s : Str("0");
    }
    Big b;
    if (!parse_big(s, b)) panic(Str("bad bigint literal"));
    return b.to_dec();
}

Str number_string(Number n) {
    if (n != n) return "NaN";
    if (Math::is_inf(n, 0)) return n < 0 ? Str("-Infinity") : Str("Infinity");
    if (fabs(n) <= 9007199254740991.0 && double(i64(n)) == n) return Strconv::format_int(i64(n), 10);
    char buf[40], dig[24];
    *std::to_chars(buf, buf + sizeof buf, fabs(n), std::chars_format::scientific).ptr = 0;
    int k = 0;
    const char* q = buf;
    for (; *q != 'e'; ++q)
        if (*q != '.') dig[k++] = *q;
    int ex = atoi(q + 1);
    int pt = ex + 1;
    Strings::Builder b;
    if (n < 0) b.write_byte('-');
    Str ds(dig, k);
    if (k <= pt && pt <= 21) {
        b.write_string(ds);
        for (int i = k; i < pt; ++i) b.write_byte('0');
    } else if (0 < pt && pt <= 21) {
        b.write_string(ds.to(pt));
        b.write_byte('.');
        b.write_string(ds.from(pt));
    } else if (-6 < pt && pt <= 0) {
        b.write_string("0.");
        for (int i = pt; i < 0; ++i) b.write_byte('0');
        b.write_string(ds);
    } else {
        b.write_string(ds.to(1));
        if (k > 1) {
            b.write_byte('.');
            b.write_string(ds.from(1));
        }
        b.write_string(ex < 0 ? "e-" : "e+");
        b.write_string(Strconv::itoa(ex < 0 ? -ex : ex));
    }
    return b.string();
}

}
namespace Core {
static void write_json(Strings::Builder& b, Str s) {
    b.write_byte('"');
    for (int i = 0; i < s.n; ++i) {
        int c = s[i];
        int at = Strings::index_byte("\"\\\b\f\n\r\t", c);
        if (at >= 0) b.write_string(Str("\\\"\\\\\\b\\f\\n\\r\\t").sub(at * 2, at * 2 + 2));
        else if (u8(c) < ' ') b.write_string(Fmt::sprintf("\\u%04x", Args(int(c))));
        else b.write_byte(u8(c));
    }
    b.write_byte('"');
}

static void write_json(Strings::Builder& b, const Any& v) {
    auto list = [&](const auto& items) {
        b.write_byte('[');
        for (auto [i, item] : enumerate(items)) {
            if (i) b.write_byte(',');
            write_json(b, item);
        }
        b.write_byte(']');
    };
    if (v.is<Str>()) write_json(b, v.as<Str>());
    else if (v.is<PathPattern>()) write_json(b, Str(v.as<PathPattern>()));
    else if (v.is<Slice<Str>>()) list(v.as<Slice<Str>>());
    else if (v.is<Slice<PathPattern>>()) list(v.as<Slice<PathPattern>>());
    else if (v.is<Slice<Any>>()) list(v.as<Slice<Any>>());
    else if (v.is<TsOptions::JsonMap*>()) {
        b.write_byte('{');
        bool first = true;
        for (auto [key, value] : Collections::each(v.as<TsOptions::JsonMap*>())) {
            if (!first) b.write_byte(',');
            first = false;
            write_json(b, key);
            b.write_byte(':');
            write_json(b, value);
        }
        b.write_byte('}');
    } else b.write_string(v == nullptr ? Str("null") : to_string(v));
}

Str stringify_json(const Any& v) {
    Strings::Builder b;
    write_json(b, v);
    return b.string();
}

}
static thread_local char* stack_top = nullptr;
constexpr usize stack_size = usize(512) << 20;
#if !defined(__wasm__)
bool is_stack_overflow(const void* at) {
    const char *end = stack_top - stack_size, *p = static_cast<const char*>(at);
    return stack_top && p > end - (1 << 20) && p < end + (1 << 16);
}

static void use_signal_stack() {
    constexpr usize size = 1 << 16;
    stack_t s{};
    s.ss_sp = alloc(size);
    s.ss_size = size;
    sigaltstack(&s, nullptr);
}
#else
static void use_signal_stack() {}
#endif
bool BigThread::start(Func<void()> f) {
    fn = f;
    pthread_attr_t a;
    pthread_attr_init(&a);
    pthread_attr_setstacksize(&a, stack_size);
    return !pthread_create(
        &t, &a,
        [](void* p) -> void* {
            char here;
            stack_top = &here;
            take_arena();
            use_signal_stack();
            static_cast<BigThread*>(p)->fn();
            leave_arena();
            return nullptr;
        },
        this);
}

namespace Core {
template <class F> static bool soon(const F& is_there) {
    for (int i = 0; i < 2000; ++i) {
        if (is_there()) return true;
        Sync_::pause_thread();
    }
    return false;
}

struct WorkerPool : WorkGroup {
    std::mutex mu;
    std::condition_variable cv;
    Slice<Func<void()>> q;
    int head = 0;
    std::atomic<int> unclaimed{0}, undone{0};
    std::atomic<int> waiting{0}, asleep{0};
    int threads, helpers = 0;
    i64 last_help = 0;
    explicit WorkerPool(int n) : threads(n) {}
    void queue(Func<void()> f) override {
        ++undone;
        mu.lock();
        q.push(f);
        mu.unlock();
        ++unclaimed;
        if (asleep) wake(false);
    }
    void wake(bool all) {
        std::lock_guard l(mu);
        all ? cv.notify_all() : cv.notify_one();
    }
    bool claim() {
        for (int n = unclaimed; n > 0;)
            if (unclaimed.compare_exchange_weak(n, n - 1)) return true;
        return false;
    }
    bool needs_help(bool is_new) {
        if (head == q.n || waiting || helpers >= threads - 1) return false;
        timespec t;
        clock_gettime(CLOCK_MONOTONIC, &t);
        i64 now = i64(t.tv_sec) * 1000000 + t.tv_nsec / 1000;
        if (!is_new && now - last_help < 40) return false;
        last_help = now;
        ++helpers;
        return true;
    }
    bool run_next(bool is_new) {
        if (!claim()) return false;
        mu.lock();
        auto f = q[head++];
        if (head == q.n) head = q.n = 0;
        bool help = needs_help(is_new);
        mu.unlock();
        if (help) call_helper();
        auto before = working;
        working = this;
        f();
        if (working) done();
        working = before;
        return true;
    }
    bool run_next() override { return run_next(false); }
    void work() {
        for (bool is_new = true;; is_new = false) {
            if (run_next(is_new)) continue;
            else if (!undone) return;
            else {
                ++waiting;
                auto is_over = [&] { return unclaimed > 0 || !undone; };
                if (!soon(is_over)) {
                    std::unique_lock l(mu);
                    ++asleep;
                    while (!is_over()) cv.wait(l);
                    --asleep;
                }
                --waiting;
            }
        }
    }
    void done() {
        if (--undone == 0 && asleep) wake(true);
    }
    void run_and_wait() override { work(); }
    void call_helper();
    static thread_local WorkerPool* working;
};

thread_local WorkerPool* WorkerPool::working = nullptr;

void do_not_wait() {
    if (WorkerPool::working) WorkerPool::working->done();
    WorkerPool::working = nullptr;
}

bool is_awaited() { return WorkerPool::working; }

static void own_file_table() {
#if defined(__linux__) && defined(SYS_close_range)
    constexpr unsigned first = 3, last = ~0u, unshare = 2;
    syscall(SYS_close_range, first, last, unshare);
#endif
}

struct Helper {
    BigThread thread;
    std::condition_variable cv;
    std::atomic<WorkerPool*> pool{nullptr};
    Helper* next = nullptr;
    bool is_asleep = false;
};

static std::mutex helper_mu;
static Helper* waiting_helpers = nullptr;
static int helper_count = 0;

static void help(Helper* h) {
    for (;;) {
        if (h->pool) h->pool.load()->work();
        std::unique_lock l(helper_mu);
        h->pool = nullptr;
        h->next = waiting_helpers;
        waiting_helpers = h;
        l.unlock();
        if (soon([&] { return h->pool != nullptr; })) continue;
        l.lock();
        h->is_asleep = true;
        while (!h->pool) h->cv.wait(l);
        h->is_asleep = false;
    }
}

static void start_helper(WorkerPool* pool, int more) {
    auto h = new (alloc(sizeof(Helper))) Helper();
    h->pool = pool;
    h->thread.start(own([h, more] {
        own_file_table();
        if (more > 0) start_helper(nullptr, (more - 1) / 2);
        if (more > 1) start_helper(nullptr, more / 2 - 1);
        help(h);
    }));
}

void start_helpers() {
    if (helper_count) return;
    helper_count = thread_count() - 1;
    if (helper_count) start_helper(nullptr, helper_count - 1);
}

void WorkerPool::call_helper() {
    std::unique_lock l(helper_mu);
    if (auto h = waiting_helpers) {
        waiting_helpers = h->next;
        h->pool = this;
        if (h->is_asleep) h->cv.notify_one();
        return;
    }
    bool is_new = helper_count < thread_count() - 1;
    if (is_new) helper_count++;
    l.unlock();
    if (is_new) return start_helper(this, 0);
    mu.lock();
    --helpers;
    mu.unlock();
}

#if !defined(__wasm__)
int fork_alone() {
    std::scoped_lock l(helper_mu, spare_mu);
    int process = fork();
    if (!process) waiting_helpers = nullptr, helper_count = 0;
    return process;
}
#endif

int worker_threads = 0;
#if defined(__linux__)
static bool read_text(const char* path, char* text, usize size) {
    int fd = open(path, O_RDONLY | O_CLOEXEC);
    if (fd < 0) return false;
    ssize_t n = read(fd, text, size - 1);
    close(fd);
    text[max<ssize_t>(n, 0)] = 0;
    return n > 0;
}

template <class F> static double group_limit(const char* controller, const F& limit_in) {
    char groups[1 << 14] = "", directory[PATH_MAX + 32], old[32];
    snprintf(old, sizeof old, "/sys/fs/cgroup/%s", controller);
    double limit = limit_in(old);
    read_text("/proc/self/cgroup", groups, sizeof groups);
    char* rest = groups;
    while (char* line = strsep(&rest, "\n")) {
        char* names = strchr(line, ':');
        char* group = names ? strchr(names + 1, ':') : nullptr;
        if (!group) continue;
        *group++ = 0;
        if (names[1] && !strstr(names, controller)) continue;
        while (true) {
            snprintf(directory, sizeof directory, "%s%s", names[1] ? old : "/sys/fs/cgroup", group);
            if (double l = limit_in(directory); l && (!limit || l < limit)) limit = l;
            char* slash = strrchr(group, '/');
            if (!slash) break;
            *slash = 0;
        }
    }
    return limit;
}

static bool read_limit(const char* directory, const char* name, char (&text)[64]) {
    char path[PATH_MAX + 64];
    snprintf(path, sizeof path, "%s/%s", directory, name);
    return read_text(path, text, sizeof text);
}

static double cpu_limit() {
    return group_limit("cpu", [](const char* directory) {
        char text[64];
        long long quota = 0, period = 0;
        if (read_limit(directory, "cpu.max", text))
            sscanf(text, "%lld %lld", &quota, &period);
        else if (read_limit(directory, "cpu.cfs_quota_us", text)) {
            quota = atoll(text);
            period = read_limit(directory, "cpu.cfs_period_us", text) ? atoll(text) : 0;
        }
        return quota > 0 && period > 0 ? double(quota) / double(period) : 0;
    });
}

static double find_memory_limit() {
    double group = group_limit("memory", [](const char* directory) {
        char text[64];
        bool known = read_limit(directory, "memory.max", text) || read_limit(directory, "memory.limit_in_bytes", text);
        return known ? atof(text) : 0;
    });
    struct sysinfo info;
    double machine = sysinfo(&info) ? 1e18 : double(info.totalram + info.totalswap) * info.mem_unit;
    return group ? min(group, machine) : machine;
}

double memory_limit() {
    static const double limit = find_memory_limit();
    return limit;
}
#else
static double cpu_limit() { return 0; }

double memory_limit() {
#ifdef __APPLE__
    u64 bytes = 0;
    if (usize size = sizeof bytes; !sysctlbyname("hw.memsize", &bytes, &size, nullptr, 0)) return double(bytes);
#endif
    return 1e18;
}
#endif
int thread_count() {
    if (worker_threads) return worker_threads;
    static const int cpus = [] {
        int n = int(std::thread::hardware_concurrency());
        double limit = n > 2 ? cpu_limit() : 0;
        return limit ? min<int>(n, max<int>(int(ceil(limit)), 2)) : n;
    }();
    int n = cpus;
    return n < 1 ? 1 : n > 64 ? 64 : n;
}

WorkGroup* new_work_group(int concurrency) { return alloc<WorkerPool>(concurrency ? concurrency : thread_count()); }

}
