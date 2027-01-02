// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
namespace Cmp {
template <class T> int compare(T a, T b) { return a < b ? -1 : b < a ? 1 : 0; }

}
namespace Iter {
template <class T> using Seq = Func<void(Func<bool(T)>)>;

}
namespace Errors {
struct Simple : ErrorI {
    Str s;
    explicit Simple(Str s) : s(s) {}
    Str error() override { return s; }
};

inline Err create(Str s) { return ::alloc<Simple>(s); }
}
namespace Utf8 {
constexpr rune rune_error = 0xFFFD, rune_self = 0x80;

inline Tup2<rune, int> decode_rune_in_string(Str s) {
    if (!s.n) return {rune_error, 0};
    if (s[0] < rune_self) return {s[0], 1};
    auto d = decode_rune(s.p, s.n);
    return {d.r, d.n};
}

Tup2<rune, int> decode_last_rune_in_string(Str s);
int rune_count_in_string(Str s);
bool valid_string(Str s);
inline bool rune_start(u8 b) { return (b & 0xC0) != 0x80; }
int encode_rune(char* p, rune r);

}
namespace Utf16 {
inline bool is_surrogate(rune r) { return r >= 0xD800 && r < 0xE000; }

inline int rune_len(rune r) {
    return r >= 0x10000 && r <= 0x10FFFF ? 2 : is_surrogate(r) || r > 0x10FFFF || r < 0 ? -1 : 1;
}

inline rune decode_rune(rune a, rune b) {
    return a >= 0xD800 && a < 0xDC00 && b >= 0xDC00 && b < 0xE000 ? ((a - 0xD800) << 10 | (b - 0xDC00)) + 0x10000
                                                                  : 0xFFFD;
}

inline Tup2<rune, rune> encode_rune(rune r) {
    if (r < 0x10000 || r > 0x10FFFF) return {0xFFFD, 0xFFFD};
    r -= 0x10000;
    return {0xD800 + (r >> 10), 0xDC00 + (r & 0x3FF)};
}

}
namespace Unicode {
constexpr rune max_ascii = 0x7F;
bool is_space_separator(rune r);
bool is_space(rune r);
rune to_lower(rune r);
rune to_upper(rune r);

}
namespace Strings {
inline bool has_prefix(Str s, Str p) { return s.n >= p.n && memcmp(s.p, p.p, usize(p.n)) == 0; }
inline bool has_suffix(Str s, Str p) { return s.n >= p.n && memcmp(s.p + s.n - p.n, p.p, usize(p.n)) == 0; }

inline int index_byte(Str s, u8 c) {
    auto* q = s.n ? static_cast<const char*>(memchr(s.p, c, usize(s.n))) : nullptr;
    return q ? int(q - s.p) : -1;
}

int last_index_byte(Str s, u8 c);
int index(Str s, Str t);
int last_index(Str s, Str t);
int index_any(Str s, Str chars);
int last_index_any(Str s, Str chars);
inline bool contains(Str s, Str t) { return index(s, t) >= 0; }
inline bool contains_any(Str s, Str c) { return index_any(s, c) >= 0; }
bool contains_rune(Str s, rune r);
int count(Str s, Str t);
inline Str trim_suffix(Str s, Str p) { return has_suffix(s, p) ? s.to(s.n - p.n) : s; }
inline Str trim_prefix(Str s, Str p) { return has_prefix(s, p) ? s.from(p.n) : s; }

inline Tup2<Str, bool> cut_prefix(Str s, Str p) {
    return has_prefix(s, p) ? Tup2<Str, bool>{s.from(p.n), true} : Tup2<Str, bool>{s, false};
}

inline Tup3<Str, Str, bool> cut(Str s, Str p) {
    int i = index(s, p);
    return i >= 0 ? Tup3<Str, Str, bool>{s.to(i), s.from(i + p.n), true} : Tup3<Str, Str, bool>{s, Str(), false};
}

Str trim_left(Str s, Str cut);
Str trim_right(Str s, Str cut);
Str trim_space(Str s);
template <class F> Str trim_left_func(Str s, const F& f) {
    while (s.n) {
        auto [r, n] = Utf8::decode_rune_in_string(s);
        if (!f(r)) break;
        s = s.from(n);
    }
    return s;
}

template <class F> Str trim_right_func(Str s, const F& f) {
    while (s.n) {
        auto [r, n] = Utf8::decode_last_rune_in_string(s);
        if (!f(r)) break;
        s = s.to(s.n - n);
    }
    return s;
}

template <class F> Str trim_func(Str s, const F& f) { return trim_right_func(trim_left_func(s, f), f); }
template <class F> int index_func(Str s, const F& f) {
    for (auto [i, r] : Runes(s))
        if (f(r)) return i;
    return -1;
}

template <class F> bool contains_func(Str s, const F& f) { return index_func(s, f) >= 0; }
Slice<Str> split(Str s, Str sep);
Str to_lower(Str s);
Str to_upper(Str s);
Str replace(Str s, Str a, Str b, int n);
inline Str replace_all(Str s, Str a, Str b) { return replace(s, a, b, -1); }
Str repeat(Str s, int n);
bool equal_fold(Str a, Str b);
inline int compare(Str a, Str b) { return str_cmp(a, b); }
inline Str clone(Str s) { return copy_str(s); }
template <class S> Str join(const S& parts, Str sep) {
    int n = 0;
    for (auto& s : parts) n += s.n + sep.n;
    if (!n) return "";
    n -= sep.n;
    char* p = alloc_n<char>(usize(n));
    char* q = p;
    bool first = true;
    for (auto& s : parts) {
        if (!first) {
            memcpy(q, sep.p, usize(sep.n));
            q += sep.n;
        }
        first = false;
        memcpy(q, s.p, usize(s.n));
        q += s.n;
    }
    return {p, n};
}

struct Builder;

}
namespace Io {
struct Writer {
    virtual void write_string(Str s) = 0;
};

}
namespace Strings {
struct Builder : Io::Writer {
    List<char, 120> b;
    Builder() {}
    Builder(const Builder&) = delete;
    Builder& operator=(const Builder& o) {
        reset();
        write_string(o.view());
        return *this;
    }
    void need(int n) {
        if (b.n + n > b.c) b.reserve(b.n + n);
    }
    void write_string(Str s) override {
        need(s.n);
        memcpy(b.p + b.n, s.p, usize(s.n));
        b.n += s.n;
    }
    void write_byte(u8 c) {
        need(1);
        b.p[b.n++] = char(c);
    }
    int write_rune(rune r) {
        need(4);
        int n = Utf8::encode_rune(b.p + b.n, r);
        b.n += n;
        return n;
    }
    void grow(int n) { need(n); }
    int len() const { return b.n; }
    Str view() const { return b.n ? Str(b.p, b.n) : Str(); }
    Str string() const { return copy_str(view()); }
    void reset() { b.n = 0; }
};

template <class F> Str map(const F& f, Str s) {
    Builder b;
    for (auto [i, r] : Runes(s)) {
        rune m = f(r);
        if (m >= 0) b.write_rune(m);
    }
    return b.string();
}

}
namespace Strconv {
Str format_int(i64 v, int base);
Str format_uint(u64 v, int base);
inline Str itoa(i64 v) { return format_int(v, 10); }
Tup2<i64, Err> parse_int(Str s, int base, int bits);
Tup2<u64, Err> parse_uint(Str s, int base, int bits);
Tup2<int, Err> atoi(Str s);

}
namespace Fmt {
Str format_double(double d);
Str sprintf(Str f, Slice<Any> a);
inline void fprintf(Io::Writer* w, Str f, Slice<Any> a) { w->write_string(sprintf(f, a)); }

}
namespace Math {
constexpr int max_int = 0x7fffffff, min_int = -0x7fffffff - 1, max_int32 = 0x7fffffff;
inline double nan() { return __builtin_nan(""); }
inline double inf(int s) { return s >= 0 ? __builtin_inf() : -__builtin_inf(); }
inline bool is_na_n(double d) { return d != d; }
inline bool is_inf(double d, int s) { return s >= 0 && d == __builtin_inf() || s <= 0 && d == -__builtin_inf(); }
inline double trunc(double d) { return ::trunc(d); }
inline double floor(double d) { return ::floor(d); }
inline double ceil(double d) { return ::ceil(d); }
inline double abs(double d) { return ::fabs(d); }
inline double mod(double a, double b) { return ::fmod(a, b); }
inline double sqrt(double a) { return ::sqrt(a); }
inline double min(double a, double b) { return is_na_n(a) || is_na_n(b) ? nan() : a < b ? a : b; }

inline u64 float64bits(double d) {
    u64 v;
    memcpy(&v, &d, 8);
    return v;
}

}
namespace Bits {
inline int trailing_zeros(u64 v) { return v ? __builtin_ctzll(v) : 64; }
inline int ones_count(u64 v) { return __builtin_popcountll(v); }
inline int len(u64 v) { return v ? 64 - __builtin_clzll(v) : 0; }

}
namespace Sort {
template <class T, class F>
void merge_runs(T* a, int m, int n, T* tmp, const F& less) {
    if (!less(a[m], a[m - 1])) return;
    if (int k = n - m; k * 6 < m) {
        memcpy(static_cast<void*>(tmp), static_cast<const void*>(a + m), usize(k) * sizeof(T));
        for (int end = m, to = n; k--;) {
            int i = 0, j = end;
            while (i < j) {
                int h = i + (j - i) / 2;
                if (less(tmp[k], a[h])) j = h;
                else i = h + 1;
            }
            to -= end - i;
            memmove(static_cast<void*>(a + to), static_cast<const void*>(a + i), usize(end - i) * sizeof(T));
            a[--to] = tmp[k];
            end = i;
        }
        return;
    }
    memcpy(static_cast<void*>(tmp), static_cast<const void*>(a), usize(m) * sizeof(T));
    int i = 0, j = m, k = 0;
    while (i < m && j < n)
        if (less(a[j], tmp[i])) a[k++] = a[j++];
        else a[k++] = tmp[i++];
    while (i < m) a[k++] = tmp[i++];
}

template <class T, class F> void merge(T* a, int n, T* tmp, const F& less) {
    if (n <= 12) {
        for (int i = 1; i < n; ++i) {
            T v = a[i];
            int j = i;
            for (; j > 0 && less(v, a[j - 1]); --j) a[j] = a[j - 1];
            a[j] = v;
        }
        return;
    }
    int m = n / 2;
    merge(a, m, tmp, less);
    merge(a + m, n - m, tmp, less);
    merge_runs(a, m, n, tmp, less);
}

template <class T, class F> void stable(::Slice<T> s, const F& less) {
    if (s.n <= 12) return merge(s.p, s.n, s.p, less);
    constexpr int most = 8;
    int at[most + 1], runs = 0;
    at[0] = 0;
    for (int i = 1; i < s.n && runs < most; ++i)
        if (less(s.p[i], s.p[i - 1])) at[++runs] = i;
    if (!runs) return;
    ::List<T, 1> t;
    t.reserve(s.n);
    if (runs == most) return merge(s.p, s.n, t.p, less);
    for (int r = 1; r <= runs; ++r) merge_runs(s.p, at[r], r < runs ? at[r + 1] : s.n, t.p, less);
}

template <class T, class F> void slice(::Slice<T> s, const F& less) {
    for (int i = 1; i < s.n; ++i)
        for (int j = i; j > 0 && less(j, j - 1); --j) std::swap(s.p[j], s.p[j - 1]);
}

}
namespace Slices {
template <class S, class T> int index(const S& s, const T& v) {
    for (int i = 0; i < s.n; ++i)
        if (s.p[i] == v) return i;
    return -1;
}

template <class S, class T> bool contains(const S& s, const T& v) { return index(s, v) >= 0; }
template <class S, class F> int index_func(const S& s, const F& f) {
    for (int i = 0; i < s.n; ++i)
        if (f(s.p[i])) return i;
    return -1;
}

template <class S, class F> bool contains_func(const S& s, const F& f) { return index_func(s, f) >= 0; }
template <class S> S clone(const S& s) {
    S r = s;
    r.c = 0;
    if (!s.n && r.p) r.p = reinterpret_cast<decltype(r.p)>(empty_sentinel);
    if (s.n) {
        r.p = alloc_n<std::remove_reference_t<decltype(s[0])>>(usize(s.n));
        r.c = s.n;
        memcpy(static_cast<void*>(r.p), static_cast<const void*>(s.p), usize(s.n) * sizeof(*s.p));
    }
    return r;
}

template <class T> Slice<T> clone(const Arr<T>& s) { return clone(Slice<T>(s)); }
template <class S> S clip(S s) {
    s.c = s.n;
    return s;
}

template <class S> S grow(S s, int n) {
    if (s.n + n > s.c) {
        int m = max(s.n + n, s.c + s.c / 2);
        S r = s;
        r.p = nullptr;
        r.n = 0;
        r.c = 0;
        r.reserve(m);
        for (int i = 0; i < s.n; ++i) r.push(s.p[i]);
        for (int i = s.n; i < r.c; ++i) new (r.p + i) std::remove_reference_t<decltype(s[0])>();
        return r;
    }
    return s;
}

template <class T> Slice<T> concat(Slice<Slice<T>> l) {
    Slice<T> r;
    int n = 0;
    for (auto& s : l) n += s.n;
    if (!n) return r;
    r.reserve(n);
    for (auto& s : l) r.push_all(s);
    return r;
}

template <class S> S delete_(S s, int i, int j) {
    if (i == j) return s;
    memmove(static_cast<void*>(s.p + i), static_cast<const void*>(s.p + j), usize(s.n - j) * sizeof(*s.p));
    s.n -= j - i;
    return s;
}

template <class S, class F> S delete_func(S s, const F& f) {
    int k = 0;
    for (int i = 0; i < s.n; ++i)
        if (!f(s.p[i])) s.p[k++] = s.p[i];
    s.n = k;
    return s;
}

template <class S, class T> S insert(S s, int i, Slice<T> v) {
    auto size = sizeof(*s.p);
    s.reserve(s.n + v.n);
    memmove(static_cast<void*>(s.p + i + v.n), static_cast<const void*>(s.p + i), usize(s.n - i) * size);
    memcpy(static_cast<void*>(s.p + i), static_cast<const void*>(v.p), usize(v.n) * size);
    s.n += v.n;
    return s;
}

template <class S> bool equal(const S& a, const S& b) {
    if (a.n != b.n) return false;
    for (int i = 0; i < a.n; ++i)
        if (!(a.p[i] == b.p[i])) return false;
    return true;
}

template <class A, class B, class F> bool equal_func(const A& a, const B& b, const F& f) {
    if (a.n != b.n) return false;
    for (int i = 0; i < a.n; ++i)
        if (!f(a.p[i], b.p[i])) return false;
    return true;
}

template <class S> int compare(const S& a, const S& b) {
    for (int i = 0; i < a.n && i < b.n; ++i)
        if (int c = Cmp::compare(a.p[i], b.p[i])) return c;
    return Cmp::compare(a.n, b.n);
}

template <class A, class B, class F> int compare_func(const A& a, const B& b, const F& f) {
    for (int i = 0; i < a.n && i < b.n; ++i)
        if (int c = f(a.p[i], b.p[i])) return c;
    return Cmp::compare(a.n, b.n);
}

template <class S, class F> void sort_func(const S& s, const F& f) {
    Sort::stable(s.all(), [&](const auto& a, const auto& b) { return f(a, b) < 0; });
}

template <class S, class F> void sort_stable_func(const S& s, const F& f) { sort_func(s, f); }
template <class S> void sort(const S& s) {
    Sort::stable(s.all(), [](const auto& a, const auto& b) { return a < b; });
}

template <class S, class T, class F> Tup2<int, bool> binary_search_func(const S& s, const T& t, const F& f) {
    int i = 0, j = s.n;
    while (i < j) {
        int h = i + (j - i) / 2;
        if (f(s.p[h], t) < 0) i = h + 1;
        else j = h;
    }
    return {i, i < s.n && f(s.p[i], t) == 0};
}

template <class S, class F> S compact_func(S s, const F& eq) {
    if (s.n < 2) return s;
    int k = 1;
    for (int i = 1; i < s.n; ++i)
        if (!eq(s.p[k - 1], s.p[i])) s.p[k++] = s.p[i];
    s.n = k;
    return s;
}

template <class S> S compact(S s) {
    return compact_func(s, [](const auto& a, const auto& b) { return a == b; });
}

template <class S> S repeat(const S& s, int n) {
    S r;
    r.reserve(s.n * n + 1);
    while (n-- > 0) r.push_all(s);
    return r;
}

template <class S> void reverse(const S& s) {
    for (int i = 0, j = s.n - 1; i < j; i++, --j) std::swap(s.p[i], s.p[j]);
}

template <class T> Iter::Seq<T> values(Slice<T> s) {
    return own([=](Func<bool(T)> y) {
        for (auto& x : s)
            if (!y(x)) return;
    });
}

template <class T> Slice<T> collect(Iter::Seq<T> q) {
    Slice<T> r;
    q([&](T v) -> bool {
        r.push(v);
        return true;
    });
    return r;
}

template <class T, class Q> Slice<T> append_seq(Slice<T> r, const Q& q) {
    q([&](T v) -> bool {
        r.push(v);
        return true;
    });
    return r;
}

template <class T> Slice<T> sorted(Iter::Seq<T> q) {
    auto r = collect(q);
    sort(r);
    return r;
}

template <class T, class F> Slice<T> sorted_func(Iter::Seq<T> q, const F& f) {
    auto r = collect(q);
    sort_func(r, f);
    return r;
}

}
namespace Maps {
template <class K, class V> Iter::Seq<K> keys(HashMap<K, V> m) {
    return own([=](Func<bool(K)> y) {
        for (auto [k, v] : m)
            if (!y(k)) return;
    });
}

template <class K, class V> Iter::Seq<V> values(HashMap<K, V> m) {
    return own([=](Func<bool(V)> y) {
        for (auto [k, v] : m)
            if (!y(v)) return;
    });
}

template <class K, class V> void copy(HashMap<K, V> d, HashMap<K, V> s) {
    for (auto [k, v] : s) d.set(k, v);
}

template <class K, class V> HashMap<K, V> clone(HashMap<K, V> s) {
    if (s == nullptr) return nullptr;
    auto d = make_map<K, V>(len(s));
    copy(d, s);
    return d;
}

}
namespace Atomic {
template <class T> struct Num {
    std::atomic<T> v{};
    Num() = default;
    Num(T x) : v(x) {}
    Num(const Num& o) : v(o.v.load(std::memory_order_relaxed)) {}
    Num& operator=(const Num& o) {
        v.store(o.v.load(std::memory_order_relaxed), std::memory_order_relaxed);
        return *this;
    }
    T load() const { return v.load(std::memory_order_acquire); }
    void store(T x) { v.store(x, std::memory_order_release); }
    T add(T x) { return v.fetch_add(x) + x; }
    bool compare_and_swap(T a, T b) { return v.compare_exchange_strong(a, b); }
};

using Uint64 = Num<u64>;
using Uint32 = Num<u32>;
using Int32 = Num<i32>;
using Int64 = Num<i64>;
using Bool = Num<bool>;
template <class T> using Pointer = Num<T*>;

}
namespace Sync_ {
struct Mutex;
}

template <> struct StoredT<Sync_::Mutex*> {
    using type = Sync_::Mutex*;
};
namespace Sync_ {
inline void pause_thread() {
#if defined(__x86_64__)
    __builtin_ia32_pause();
#endif
}

struct Mutex {
    std::atomic<bool> l{false};
    Mutex() = default;
    Mutex(const Mutex&) {}
    Mutex& operator=(const Mutex&) { return *this; }
    void lock() {
        for (int i = 0; l.load(std::memory_order_relaxed) || l.exchange(true, std::memory_order_acquire); ++i)
            if (i > 64) std::this_thread::yield();
            else pause_thread();
    }
    void unlock() { l.store(false, std::memory_order_release); }
};

struct RWMutex : Mutex {
    void r_lock() { lock(); }
    void r_unlock() { unlock(); }
};

struct Once {
    std::atomic<bool> done{false};
    Mutex mu;
    Once() = default;
    Once(const Once& o) : done(o.done.load()) {}
    Once& operator=(const Once& o) {
        done = o.done.load();
        return *this;
    }
    template <class F> void run(const F& f) {
        if (LIKELY(done.load(std::memory_order_acquire))) return;
        mu.lock();
        if (!done.load()) {
            f();
            done.store(true, std::memory_order_release);
        }
        mu.unlock();
    }
};

struct Pool {
    static constexpr int most = 8;
    static inline int count = 0;
    static inline thread_local Slice<Any> free[most];
    Func<Any()> create;
    int id = count++;
    Any get() {
        auto& mine = free[id];
        return mine.n ? mine.p[--mine.n] : create();
    }
    void put(Any a) { free[id].push(a); }
};

template <class T> Func<T()> once_value(Func<T()> f) {
    struct S {
        Once o;
        T v{};
    };
    S* s = ::create<S>();
    return own([=]() -> T {
        s->o.run([&] { s->v = f(); });
        return s->v;
    });
}

}
namespace Xxh3 {
struct Uint128 {
    u64 hi = 0, lo = 0;
    bool operator==(const Uint128&) const = default;
    u64 hash() const { return lo; }
};

Uint128 hash_string128(Str s);

}
namespace Strconv {
inline Str quote(Str s) { return Str("\"") + s + Str("\""); }

}
