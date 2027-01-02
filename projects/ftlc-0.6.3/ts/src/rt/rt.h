// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include <algorithm>
#include <array>
#include <atomic>
#include <charconv>
#include <cmath>
#include <compare>
#include <condition_variable>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <initializer_list>
#include <mutex>
#include <new>
#include <shared_mutex>
#include <thread>
#include <pthread.h>
#ifdef __AVX2__
#include <immintrin.h>
#endif
#include <tuple>
#include <type_traits>
#include <utility>
#include "version.h"
using i8 = int8_t;
using i16 = int16_t;
using i32 = int32_t;
using i64 = int64_t;
using u8 = uint8_t;
using u16 = uint16_t;
using u32 = uint32_t;
using u64 = uint64_t;
using usize = size_t;
using uptr = uintptr_t;
using rune = i32;
#if defined(__APPLE__) && !defined(FTL_WIDE)
#define FTL_WIDE
#endif
#ifdef FTL_WIDE
using Packed = uptr;
inline char* arena_start = nullptr;
#else
using Packed = u32;
#endif
using std::nullptr_t;
#define INLINE [[gnu::always_inline]] inline
#define SLOW \
    [[gnu::noinline]]
#define COLD [[gnu::cold, gnu::noinline]]
#ifdef __x86_64__
#define FAR_CALL(R, NAME, PARAMETERS, ...) \
    asm(".globl " #NAME "\n" #NAME ": jmp " #NAME "_near\n"); \
    extern "C" R NAME PARAMETERS; \
    extern "C" [[gnu::used]] R NAME##_near PARAMETERS { return __VA_ARGS__; }
#else
#define FAR_CALL(R, NAME, PARAMETERS, ...) \
    INLINE R NAME PARAMETERS { return __VA_ARGS__; }
#endif
template <class F> COLD auto rarely(const F& block) { return block(); }
#define LIKELY(...) __builtin_expect(!!(__VA_ARGS__), 1)
#define UNLIKELY(...) __builtin_expect(!!(__VA_ARGS__), 0)
#define EXPECT(x) \
    do { \
        if (!(x)) __builtin_unreachable(); \
    } while (0)
struct Arena0 {
    char* cur = nullptr;
    char* end = nullptr;
};

inline thread_local Arena0
    tls_arena;
COLD char* arena_slow(usize n);
void take_arena();
void leave_arena();

void use_arena(char* from, usize n);

usize arena_bytes();

usize thread_bytes();
#define GC(x) (void)0
inline void* alloc(usize n) {
    n = (n + 7) & ~usize(7);
    auto& a = tls_arena;
    char* p;
    if (LIKELY(usize(a.end - a.cur) >= n)) {
        p = a.cur;
        a.cur += n;
    } else p = arena_slow(n);
    GC(note(p, n));
    return p;
}

inline usize block_size(usize n) {
    usize s = 64;
    while (s < n) s *= 2;
    return s;
}

inline thread_local void* free_blocks[40];

inline void* alloc_block(usize n) {
    void*& f = free_blocks[__builtin_ctzll(n)];
    if (void* p = f) {
        f = *static_cast<void**>(p);
        GC(note(p, n));
        return p;
    }
    return alloc(n);
}

inline void* alloc_zero(usize n) {
    bool is_used = free_blocks[__builtin_ctzll(n)];
    void* p = alloc_block(n);
    if (is_used) memset(p, 0, n);
    return p;
}

inline void free_block(void* p, usize n) {
    GC(drop(p));
    void*& f = free_blocks[__builtin_ctzll(n)];
    *static_cast<void**>(p) = f;
    f = p;
}

template <class T> T* alloc_n(usize n) { return static_cast<T*>(alloc(n * sizeof(T))); }
template <class T> T* create() {
    static_assert(!std::is_abstract_v<T>, "an interface method is missing");
    return new (alloc(sizeof(T))) T();
}

template <class T, class U> T* alloc(U&& v) { return new (alloc(sizeof(T))) T(static_cast<U&&>(v)); }
template <class T> auto* create(T&& v) {
    using U = std::remove_cvref_t<T>;
    return new (alloc(sizeof(U))) U(static_cast<T&&>(v));
}

template <class T, class F> T* build(F&& f) {
    T* o = create<T>();
    f(*o);
    return o;
}

template <class T, class F> T init(F&& f) {
    T o{};
    f(o);
    return o;
}

inline u64 mix64(u64 a, u64 b) {
    __uint128_t m = __uint128_t(a) * b;
    return u64(m) ^ u64(m >> 64);
}

template <class T, int s = 3> struct P {
    static constexpr bool shifts = sizeof(void*) > sizeof(Packed);
    Packed v = 0;
    constexpr P() = default;
    constexpr P(nullptr_t) {}
    P(T* p) : v(pack(p)) {}
    template <class U>
        requires(!std::is_same_v<U, T> && std::is_convertible_v<U*, T*>)
    P(P<U, s> o) : P(static_cast<T*>(o.get())) {}
    static Packed pack(T* p) {
        auto a = reinterpret_cast<uptr>(p);
        return Packed(shifts ? u64(a) >> s : a);
    }
    INLINE T* get() const { return reinterpret_cast<T*>(shifts ? uptr(u64(v) << s) : uptr(v)); }
    INLINE operator T*() const { return get(); }
    INLINE T* operator->() const { return get(); }
    INLINE auto& operator*() const { return *get(); }
    INLINE P& operator=(T* p) {
        v = pack(p);
        return *this;
    }
    u64 hash() const { return mix64(u64(v) ^ 0x9e3779b97f4a7c15ull, 0xa0761d6478bd642full); }
};

template <class T> struct StoredT {
    using type = T;
};

template <class T>
    requires(!std::is_function_v<T> && !std::is_void_v<T> && !std::is_const_v<T> && !std::is_arithmetic_v<T>)
struct StoredT<T*> {
    using type = P<T>;
};

template <class T> using Stored = typename StoredT<T>::type;
template <class T> inline constexpr bool is_p = false;
template <class T, int S> inline constexpr bool is_p<P<T, S>> = true;
template <class E>
using ElemP = std::conditional_t<std::is_arithmetic_v<E> || std::is_enum_v<E>, E*, P<E, 2>>;

struct Str {
    const char* p = "";
    int n = 0;
    u32 h = 0;
    constexpr Str() = default;
    constexpr Str(const char* s, int len) : p(s), n(len) {}
    template <usize n> constexpr Str(const char (&s)[n]) : p(s), n(int(n) - 1) {}
    u8 operator[](int i) const { return u8(p[i]); }
    Str from(int i) const { return {p + i, n - i}; }
    Str to(int j) const { return {p, j}; }
    Str sub(int i, int j) const { return {p + i, j - i}; }
    Str all() const { return *this; }
    u64 hash() const;
    u32 hash32() const;
    Str hashed() const;
    Str& operator+=(Str b);
};

constexpr int failed_exit_code = 70;
constexpr const char* report_this =
    "This is a bug in ftl-ts " FTL_TS_VERSION ". Please report it, with the code that it was given if you can.";
COLD [[noreturn]] void panic(Str msg);

COLD [[noreturn]] void fail(Str msg);

inline u64 load64(const char* p) {
    u64 v;
    memcpy(&v, p, 8);
    return v;
}

inline u64 load32(const char* p) {
    u32 v;
    memcpy(&v, p, 4);
    return v;
}

inline bool same_bytes(const char* p, const char* q, int n) {
    if (n >= 8) {
        for (int i = 0; i < n - 8; i += 8)
            if (load64(p + i) != load64(q + i)) return false;
        return load64(p + n - 8) == load64(q + n - 8);
    }
    if (n >= 4) return !(load32(p) ^ load32(q) | load32(p + n - 4) ^ load32(q + n - 4));
    return !n || p[0] == q[0] && p[n >> 1] == q[n >> 1] && p[n - 1] == q[n - 1];
}

INLINE u32 bytes_equal(const u8* p, u8 b) {
#ifdef __AVX2__
    return u32(_mm_movemask_epi8(
        _mm_cmpeq_epi8(_mm_loadu_si128(reinterpret_cast<const __m128i*>(p)), _mm_set1_epi8(char(b)))));
#else
    u32 r = 0;
    for (int i = 0; i < 16; ++i) r |= u32(p[i] == b) << i;
    return r;
#endif
}

SLOW inline int find_long(const Packed* p, int n, Packed v) {
    int i = 0;
#if defined(__AVX2__) && !defined(FTL_WIDE)
    for (auto all = _mm256_set1_epi32(int(v)); i + 8 <= n; i += 8)
        if (int found = _mm256_movemask_epi8(
                _mm256_cmpeq_epi32(_mm256_loadu_si256(reinterpret_cast<const __m256i*>(p + i)), all));
            found)
            return i + __builtin_ctz(u32(found)) / 4;
#endif
    for (; i < n; ++i)
        if (p[i] == v) return i;
    return -1;
}

COLD inline bool same_text(Str a, Str b) {
    return same_bytes(a.p, b.p, a.n);
}
inline bool str_eq(Str a, Str b) {
    return a.n == b.n && (a.p == b.p || !(a.h && b.h && a.h != b.h) && same_text(a, b));
}

inline int str_cmp(Str a, Str b) {
    int c = memcmp(a.p, b.p, usize(a.n < b.n ? a.n : b.n));
    return c ? (c < 0 ? -1 : 1) : a.n < b.n ? -1 : a.n > b.n;
}

inline bool operator==(Str a, Str b) { return str_eq(a, b); }
inline bool operator<(Str a, Str b) { return str_cmp(a, b) < 0; }
inline bool operator>(Str a, Str b) { return str_cmp(a, b) > 0; }
inline bool operator<=(Str a, Str b) { return str_cmp(a, b) <= 0; }
inline bool operator>=(Str a, Str b) { return str_cmp(a, b) >= 0; }
Str operator+(Str a, Str b);
Str rune_to_str(rune r);

inline u64 hash_bytes(const char* p, usize n) {
    constexpr u64 k0 = 0xa0761d6478bd642full, k1 = 0xe7037ed1a0b428dbull;
    u64 a, b, h = k0 ^ n;
    if (LIKELY(n <= 16)) {
        if (n >= 8) {
            a = load64(p);
            b = load64(p + n - 8);
        } else if (n >= 4) {
            a = load32(p);
            b = load32(p + n - 4);
        } else if (n) {
            a = u64(u8(p[0])) << 16 | u64(u8(p[n >> 1])) << 8 | u8(p[n - 1]);
            b = 0;
        } else return h;
        return mix64(a ^ k1, b ^ h);
    }
    while (n > 16) {
        h = mix64(load64(p) ^ k1, load64(p + 8) ^ h);
        p += 16;
        n -= 16;
    }
    return mix64(load64(p + n - 16) ^ k1, load64(p + n - 8) ^ h);
}

SLOW inline u32 str_hash(const char* p, int n) {
    u64 x = hash_bytes(p, usize(n));
    u32 r = u32(x ^ x >> 32);
    return r ? r : 1;
}

COLD inline u32 first_hash(Str s) { return str_hash(s.p, s.n); }
INLINE u32 Str::hash32() const { return h ? h : first_hash(*this); }
inline u64 Str::hash() const { return hash32() * 0x9e3779b97f4a7c15ull; }

INLINE Str Str::hashed() const {
    Str s = *this;
    if (!h) s.h = first_hash(s);
    return s;
}

inline u64 mix_hash(u64 a, u64 b) { return mix64(a ^ 0x9e3779b97f4a7c15ull, b ^ 0xe7037ed1a0b428dbull); }
template <class T> u64 hash_of(const T& v) {
    if constexpr (std::is_pointer_v<T>) return mix64(u64(v) ^ 0x9e3779b97f4a7c15ull, 0xa0761d6478bd642full);
    else if constexpr (std::is_floating_point_v<T>) {
        u64 b;
        memcpy(&b, &v, 8);
        if (v == 0) b = 0;
        return mix64(b ^ 0x9e3779b97f4a7c15ull, 0xa0761d6478bd642full);
    } else if constexpr (std::is_integral_v<T> || std::is_enum_v<T>)
        return mix64(u64(v) ^ 0x9e3779b97f4a7c15ull, 0xa0761d6478bd642full);
    else return v.hash();
}

template <class T> u64 mix_in(u64 h, const T& v) {
    if constexpr (std::is_pointer_v<T> || std::is_integral_v<T> || std::is_enum_v<T>) return mix_hash(h, u64(v));
    else if constexpr (is_p<T>) return mix_hash(h, v.v);
    else return mix_hash(h, hash_of(v));
}

template <class... A> u64 hash_all(const A&... a) {
    u64 h = 0;
    ((h = mix_in(h, a)), ...);
    return h;
}

struct Atom {
    u32 h;
    int n;
    const char* chars() const { return reinterpret_cast<const char*>(this + 1); }
};

extern Atom empty_atom;
Atom* find_atom(Str s, u32 hash);
SLOW Atom* add_atom(Str s, u32 hash);

inline bool in_arena(const void* p) {
    auto a = u64(reinterpret_cast<uptr>(p));
#ifdef FTL_WIDE
    return a - u64(reinterpret_cast<uptr>(arena_start)) < u64(12) << 30;
#endif
    return sizeof(void*) == 4 ? a > 1 << 20 : a >= u64(1) << 32 && a < u64(1) << 34;
}

INLINE Atom* atom_of(Str s) {
    if (!s.n) return &empty_atom;
    if (s.h && !(uptr(s.p) & 7) && in_arena(s.p))
        if (auto a = reinterpret_cast<Atom*>(const_cast<char*>(s.p)) - 1; a->h == s.h && a->n == s.n) return a;
    return find_atom(s, s.hash32());
}

struct Name {
    P<Atom> a = &empty_atom;
    Name() = default;
    Name(Str s) : a(atom_of(s)) {}
    template <usize n> Name(const char (&s)[n]) : a(atom_of(Str(s))) {}
    INLINE operator Str() const {
        Str s(a->chars(), a->n);
        s.h = a->h;
        return s;
    }
    int size() const { return a->n; }
    friend bool operator==(Name x, Name y) { return x.a.v == y.a.v || str_eq(x, y); }
    friend bool operator==(Name x, Str y) { return str_eq(x, y); }
    template <usize n> friend bool operator==(Name x, const char (&y)[n]) { return str_eq(x, Str(y)); }
};

inline int len(Name s) { return s.a->n; }
extern char empty_sentinel[16];
template <class T> struct Slice {
    using E = Stored<T>;
    E* p = nullptr;
    int n = 0, c = 0;
    constexpr Slice() = default;
    constexpr Slice(nullptr_t) {}
    constexpr Slice(E* p, int n, int c) : p(p), n(n), c(c) {}
    E& operator[](int i) const { return p[i]; }
    E* begin() const { return p; }
    E* end() const { return p + n; }
    Slice from(int i) const { return {p + i, n - i, c - i}; }
    Slice to(int j) const { return {p, j, c}; }
    Slice sub(int i, int j) const { return {p + i, j - i, c - i}; }
    Slice sub3(int i, int j, int k) const { return {p + i, j - i, k - i}; }
    Slice all() const { return *this; }
    COLD void reserve(int want) {
        if (want <= c && p) return;
        int nc = c < 4 ? 4 : c * 2;
        if (nc < want) nc = want;
        auto& a = tls_arena;
        usize had = (usize(c) * sizeof(E) + 7) & ~usize(7), more = ((usize(nc) * sizeof(E) + 7) & ~usize(7)) - had;
        E* q = p;
        if (q && more && reinterpret_cast<char*>(q) + had == a.cur
            && more <= usize(a.end - a.cur)) {
            a.cur += more;
        } else {
            q = alloc_n<E>(usize(nc));
            if (n) memcpy(static_cast<void*>(q), static_cast<const void*>(begin()), usize(n) * sizeof(E));
            p = q;
        }
        c = nc;
    }
    void push(const T& v) {
        if (UNLIKELY(n >= c)) {
            T t = v;
            reserve(n + 1);
            new (p + n) E(t);
            ++n;
            return;
        }
        new (p + n) E(v);
        ++n;
    }
    void pop() { n--; }
    void push_all(Slice b) {
        if (!b.n) return;
        reserve(n + b.n);
        memmove(static_cast<void*>(p + n), static_cast<const void*>(b.p + 0), usize(b.n) * sizeof(E));
        n += b.n;
    }
};

template <class T> struct Arr {
    using E = Stored<T>;
    ElemP<E> p{};
    int n = 0;
    constexpr Arr() = default;
    constexpr Arr(nullptr_t) {}
    Arr(Slice<T> s) : p(s.p), n(s.n) {}
    INLINE operator Slice<T>() const { return {p, n, n}; }
    E& operator[](int i) const { return p[i]; }
    E* begin() const { return p; }
    E* end() const { return p + n; }
    void push(const T& v) {
        Slice<T> s = *this;
        s.push(v);
        *this = s;
    }
    void push_all(Slice<T> b) {
        Slice<T> s = *this;
        s.push_all(b);
        *this = s;
    }
    Slice<T> from(int i) const { return Slice<T>(*this).from(i); }
    Slice<T> to(int j) const { return Slice<T>(*this).to(j); }
    Slice<T> sub(int i, int j) const { return Slice<T>(*this).sub(i, j); }
};

template <class T> int len(const Arr<T>& s) { return s.n; }
template <class T> bool operator==(Arr<T> a, nullptr_t) { return !a.p; }
template <class T> bool operator==(Slice<T> a, nullptr_t) { return a.p == nullptr; }
template <class T> Slice<T> make_slice(int n, int cap = 0) {
    if (cap < n) cap = n;
    if (!cap) return {reinterpret_cast<Stored<T>*>(empty_sentinel), 0, 0};
    using E = Stored<T>;
    E* p = alloc_n<E>(usize(cap));
    for (int i = 0; i < n; ++i) new (p + i) E();
    return {p, n, cap};
}

template <class T> Slice<T> raw_slice(int n) {
    return n ? Slice<T>(alloc_n<Stored<T>>(usize(n)), n, n) : make_slice<T>(0);
}

template <class T, int n> struct Temp {
    using E = Stored<T>;
    alignas(8) char room[n * sizeof(E)];
    Slice<T> list() { return {reinterpret_cast<E*>(room), 0, n}; }
};

template <class T, int n> struct List : Slice<T> {
    using S = Slice<T>;
    using E = Stored<T>;
    alignas(8) char room[n * sizeof(E)];
    List() {
        S::p = first();
        S::c = n;
    }
    List(const List&) = delete;
    ~List() {
        if (S::p != first()) give_back();
    }
    COLD void give_back() { free_block(S::p, block_size(usize(S::c) * sizeof(E))); }
    E* first() { return reinterpret_cast<E*>(room); }
    COLD void reserve(int want) {
        if (want <= S::c) return;
        usize bytes = block_size(usize(want) * sizeof(E));
        E* q = static_cast<E*>(alloc_block(bytes));
        memcpy(static_cast<void*>(q), static_cast<const void*>(S::p + 0), usize(S::n) * sizeof(E));
        if (S::p != first()) free_block(S::p, block_size(usize(S::c) * sizeof(E)));
        S::p = q;
        S::c = int(bytes / sizeof(E));
    }
    void push(const T& v) {
        if (UNLIKELY(S::n >= S::c)) {
            T t = v;
            reserve(S::n + 1);
            new (S::p + S::n++) E(t);
        } else new (S::p + S::n++) E(v);
    }
    void push_all(S b) {
        reserve(S::n + b.n);
        memcpy(static_cast<void*>(S::p + S::n), static_cast<const void*>(b.p + 0), usize(b.n) * sizeof(E));
        S::n += b.n;
    }
    void insert(int i, const T& v) {
        push(v);
        for (int k = S::n - 1; k > i; --k) S::p[k] = S::p[k - 1];
        S::p[i] = v;
    }
    void cut(int i, int j) {
        memmove(static_cast<void*>(S::p + i), static_cast<const void*>(S::p + j), usize(S::n - j) * sizeof(E));
        S::n -= j - i;
    }
};

template <class T, int n> struct UniqueList : List<T, n> {
    using L = List<T, n>;
    List<u32, 1> index;
    bool add(T v) {
        if (L::n < 12) {
            for (int i = 0; i < L::n; ++i)
                if (L::p[i] == v) return false;
            L::push(v);
            return true;
        }
        if (index.c < L::n * 4) {
            index.reserve(index.c < 64 ? 64 : index.c * 2);
            memset(index.p, 0, usize(index.c) * 4);
            for (int i = 0; i < L::n; ++i) *slot(L::p[i]) = u32(i + 1);
        }
        auto s = slot(v);
        if (*s) return false;
        L::push(v);
        *s = u32(L::n);
        return true;
    }
    bool find(T v) {
        if (!index.c || index.c < 64) {
            for (int i = 0; i < L::n; ++i)
                if (L::p[i] == v) return true;
            return false;
        }
        return *slot(v) != 0;
    }
    u32* slot(T v) {
        u32 mask = u32(index.c - 1), j = u32((reinterpret_cast<uptr>(v) >> 3) * 0x9E3779B97F4A7C15ull >> 32) & mask;
        while (index.p[j] && L::p[index.p[j] - 1] != v) j = (j + 1) & mask;
        return &index.p[j];
    }
};

template <class T, class... A> Slice<T> slice_of(A&&... a) {
    constexpr int n = sizeof...(A);
    if constexpr (n == 0) return {reinterpret_cast<Stored<T>*>(empty_sentinel), 0, 0};
    else {
        using E = Stored<T>;
        E* p = alloc_n<E>(n);
        E* q = p;
        ((new (q++) E(T(static_cast<A&&>(a)))), ...);
        return {p, n, n};
    }
}

template <class T, int n> struct FewT {
    Stored<T> v[n];
    operator Slice<T>() const { return {const_cast<Stored<T>*>(v), n, n}; }
};

template <class T, class... A> FewT<T, sizeof...(A)> few(A&&... a) { return {{Stored<T>(T(static_cast<A&&>(a)))...}}; }
template <class S, class... A> S append(S s, const A&... a) {
    (s.push(a), ...);
    return s;
}

template <class S, class T> S concat(S s, Slice<T> b) {
    s.push_all(b);
    return s;
}

inline Slice<u8> concat(Slice<u8> s, Str b) {
    s.push_all({reinterpret_cast<u8*>(const_cast<char*>(b.p)), b.n, b.n});
    return s;
}

template <class T> int copy(Slice<T> d, Slice<T> s) {
    int n = d.n < s.n ? d.n : s.n;
    if (n) memmove(static_cast<void*>(d.p + 0), static_cast<const void*>(s.p + 0), usize(n) * sizeof(*d.p));
    return n;
}

inline int copy(Slice<u8> d, Str s) {
    int n = d.n < s.n ? d.n : s.n;
    memmove(d.p, s.p, usize(n));
    return n;
}

template <class T> void clear(Slice<T> s) {
    for (auto& x : s) x = Stored<T>();
}

template <class T, int n> struct Array {
    using E = Stored<T>;
    E v[n]{};
    constexpr E& operator[](int i) { return v[i]; }
    constexpr const E& operator[](int i) const { return v[i]; }
    E* begin() { return v; }
    E* end() { return v + n; }
    const E* begin() const { return v; }
    const E* end() const { return v + n; }
    Slice<T> all() { return {v, n, n}; }
    Slice<T> from(int i) { return all().from(i); }
    Slice<T> to(int j) { return all().to(j); }
    Slice<T> sub(int i, int j) { return all().sub(i, j); }
    bool operator==(const Array&) const = default;
    u64 hash() const {
        u64 h = n;
        for (auto& x : v) h = mix_in(h, x);
        return h;
    }
};

inline int len(Str s) { return s.n; }
template <class T> int len(const Slice<T>& s) { return s.n; }
template <class T> int cap(const Slice<T>& s) { return s.c; }
template <class T, int n> constexpr int len(const Array<T, n>&) { return n; }
template <class T> T min(T a, T b) { return b < a ? b : a; }
template <class T> T max(T a, T b) { return a < b ? b : a; }
template <class T> T min(T a, T b, T c) { return min<T>(min<T>(a, b), c); }
template <class T> T max(T a, T b, T c) { return max<T>(max<T>(a, b), c); }
template <class A, class B> struct Tup2 {
    A a{};
    B b{};
    template <class C, class D> operator Tup2<C, D>() const { return {C(a), D(b)}; }
};

template <class A, class B, class C> struct Tup3 {
    A a{};
    B b{};
    C c{};
};

template <class A, class B, class C, class D> struct Tup4 {
    A a{};
    B b{};
    C c{};
    D d{};
};

struct Ignore {
    template <class T> void operator=(T&&) const {}
};

constexpr Ignore ignore{};
template <class A, class B> struct Tie2 {
    A& a;
    B& b;
    template <class T> void operator=(T&& t) {
        a = t.a;
        b = t.b;
    }
};

template <class A, class B, class C> struct Tie3 {
    A& a;
    B& b;
    C& c;
    template <class T> void operator=(T&& t) {
        a = t.a;
        b = t.b;
        c = t.c;
    }
};

template <class A, class B, class C, class D> struct Tie4 {
    A& a;
    B& b;
    C& c;
    D& d;
    template <class T> void operator=(T&& t) {
        a = t.a;
        b = t.b;
        c = t.c;
        d = t.d;
    }
};

template <class A, class B> Tie2<A, B> tie(A& a, B& b) { return {a, b}; }
template <class A, class B, class C> Tie3<A, B, C> tie(A& a, B& b, C& c) { return {a, b, c}; }
template <class A, class B, class C, class D> Tie4<A, B, C, D> tie(A& a, B& b, C& c, D& d) { return {a, b, c, d}; }
struct Unit {
    bool operator==(const Unit&) const = default;
    u64 hash() const { return 0; }
};

template <class K, class V> struct MapRep {
    struct Entry {
        Stored<K> k;
        Stored<V> v;
        u32 h;
        bool dead() const { return h >> 31; }
    };
    P<Entry> e;
    P<u32> idx;
    u32 mask = 0;
    int used = 0, live = 0, cap = 0;
};

template <class K, class V> struct HashMap {
    using Rep = MapRep<K, V>;
    using Entry = typename Rep::Entry;
    static constexpr int linear_max = 8;
    P<Rep> r;
    constexpr HashMap() = default;
    constexpr HashMap(nullptr_t) {}
    explicit HashMap(Rep* r) : r(r) {}
    static u32 hash32(const K& k) {
        if constexpr (std::is_base_of_v<Str, K>) return k.hash32() & 0x7fffffff;
        u64 h = hash_of(k);
        return u32(h ^ h >> 32) & 0x7fffffff;
    }
    Entry* lookup(const K& k) const {
        if (!r || !r->live) return nullptr;
        if (!r->idx) {
            for (Entry *e = r->e, *end = e + r->used; e != end; ++e)
                if (e->k == k && !e->dead()) return e;
            return nullptr;
        }
        return lookup_h(k, hash32(k));
    }
    Entry* lookup_h(const K& k, u32 h) const {
        for (u32 i = h & r->mask;; i = (i + 1) & r->mask) {
            u32 x = r->idx[i];
            if (!x) return nullptr;
            Entry& e = r->e[x - 1];
            if (e.h == h && !e.dead() && e.k == k) return &e;
        }
    }
    COLD void rebuild(int cap) {
        usize bytes = usize(cap) * sizeof(Entry);
        bytes = block_size(bytes);
        cap = int(bytes / sizeof(Entry));
        Entry* ne = static_cast<Entry*>(alloc_block(bytes));
        int n = 0;
        for (int i = 0; i < r->used; ++i)
            if (!r->e[i].dead())
                memcpy(static_cast<void*>(&ne[n++]), static_cast<const void*>(&r->e[i]), sizeof(Entry));
        bool hashed = r->idx != nullptr;
        if (r->cap) free_block(r->e, block_size(usize(r->cap) * sizeof(Entry)));
        if (hashed) free_block(r->idx, usize(r->mask + 1) * sizeof(u32));
        r->e = ne;
        r->used = n;
        r->cap = cap;
        if (cap <= linear_max) return;
        u32 sz = 16;
        while (sz < u32(cap) * 2) sz *= 2;
        r->idx = static_cast<u32*>(alloc_zero(sz * sizeof(u32)));
        r->mask = sz - 1;
        for (int i = 0; i < n; ++i) {
            if (!hashed) ne[i].h = hash32(ne[i].k);
            u32 j = ne[i].h & r->mask;
            while (r->idx[j]) j = (j + 1) & r->mask;
            r->idx[j] = u32(i) + 1;
        }
    }
    COLD static Rep* new_rep() {
        static_assert(sizeof(Rep) <= 32);
        return new (alloc_block(32)) Rep();
    }
    Stored<V>& ref(const K& k) {
        if (UNLIKELY(!r)) r = new_rep();
        u32 h = 0;
        if (r->idx) {
            h = hash32(k);
            if (Entry* e = lookup_h(k, h)) return e->v;
        } else if (Entry* e = lookup(k)) return e->v;
        if (r->used == r->cap) {
            rebuild(r->live * 2 <= r->cap && r->cap ? r->cap : r->cap ? r->cap * 2 : 4);
            if (r->idx && !h) h = hash32(k);
        }
        Entry* e = &r->e[r->used++];
        new (e) Entry{Stored<K>(k), Stored<V>(), h};
        ++r->live;
        if (r->idx) {
            u32 j = h & r->mask;
            while (r->idx[j]) j = (j + 1) & r->mask;
            r->idx[j] = u32(r->used);
        }
        return e->v;
    }
    void set(const K& k, const V& v) {
        if (UNLIKELY(!r)) panic(Str("assignment to entry in nil map"));
        V t = v;
        ref(k) = t;
    }
    V operator[](const K& k) const {
        Entry* e = lookup(k);
        return e ? V(e->v) : V();
    }
    Tup2<V, bool> find(const K& k) const {
        Entry* e = lookup(k);
        return e ? Tup2<V, bool>{V(e->v), true} : Tup2<V, bool>{};
    }
    bool has(const K& k) const { return lookup(k) != nullptr; }
    void del(const K& k) {
        if (Entry* e = lookup(k)) {
            e->h |= 0x80000000;
            --r->live;
            if (e == r->e + r->used - 1 && !r->idx) r->used--;
        }
    }
    void release() {
        if (!r) return;
        if (r->cap) free_block(r->e, block_size(usize(r->cap) * sizeof(Entry)));
        if (r->idx) free_block(r->idx, usize(r->mask + 1) * sizeof(u32));
        free_block(r, 32);
        r = nullptr;
    }
    struct It {
        Rep* r;
        int i;
        void skip() {
            while (r && i < r->used && r->e[i].dead()) i++;
        }
        bool operator!=(const It&) const { return r && i < r->used; }
        void operator++() {
            ++i;
            skip();
        }
        Tup2<K, V> operator*() const { return {r->e[i].k, r->e[i].v}; }
    };
    It begin() const {
        It it{r, 0};
        it.skip();
        return it;
    }
    It end() const { return {r, -1}; }
};

template <class M> struct Release {
    M& m;
    explicit Release(M& m) : m(m) {}
    ~Release() { m.release(); }
    Release(const Release&) = delete;
};

template <class K, class V> struct FlatMap {
    struct Slot {
        Stored<K> k;
        Stored<V> v;
    };
    struct Rep {
        P<Slot> s;
        P<u8> tags;
        u32 mask = 0;
        int live = 0;
    };
    P<Rep> r;
    constexpr FlatMap() = default;
    constexpr FlatMap(nullptr_t) {}
    explicit FlatMap(Rep* r) : r(r) {}
    static constexpr u32 smallest = 2;
    static u32 hash32(const K& k) {
        u64 h = hash_of(k);
        return u32(h ^ h >> 32);
    }
    static u8 tag(u32 h) { return u8(h >> 25 | 128); }
    static usize bytes(u32 slots) { return block_size(usize(slots) * sizeof(Slot)); }
    Slot* lookup(const K& k) const {
        if (!r || !r->live) return nullptr;
        u32 h = hash32(k), mask = r->mask;
        for (u32 i = h & mask;; i = (i + 1) & mask) {
            u8 t = r->tags[i];
            if (t == tag(h) && r->s[i].k == k) return &r->s[i];
            if (!t) return nullptr;
        }
    }
    Slot* place(u32 h) {
        u32 i = h & r->mask;
        while (r->tags[i]) i = (i + 1) & r->mask;
        r->tags[i] = tag(h);
        return &r->s[i];
    }
    COLD void grow() {
        u32 old = r->s ? r->mask + 1 : 0, slots = old ? old * 2 : smallest;
        Slot* o = r->s;
        u8* tags = r->tags;
        r->s = static_cast<Slot*>(alloc_zero(bytes(slots)));
        r->tags = static_cast<u8*>(alloc_zero(block_size(slots)));
        r->mask = slots - 1;
        for (u32 i = 0; i < old; ++i)
            if (tags[i]) *place(hash32(o[i].k)) = o[i];
        if (old) free_block(o, bytes(old)), free_block(tags, block_size(old));
    }
    INLINE Stored<V>& ref(const K& k) {
        if (Slot* s = lookup(k)) return s->v;
        return insert(k);
    }
    Stored<V>& insert(const K& k) {
        if (UNLIKELY(!r)) r = create<Rep>();
        if (!r->s || u32(r->live + 1) * 5 > (r->mask + 1) * 3) grow();
        Slot* s = place(hash32(k));
        s->k = k;
        ++r->live;
        return s->v;
    }
    void set(const K& k, const V& v) {
        V t = v;
        ref(k) = t;
    }
    V operator[](const K& k) const {
        Slot* s = lookup(k);
        return s ? V(s->v) : V();
    }
    Tup2<V, bool> find(const K& k) const {
        Slot* s = lookup(k);
        return s ? Tup2<V, bool>{V(s->v), true} : Tup2<V, bool>{};
    }
    bool has(const K& k) const { return lookup(k) != nullptr; }
    void del(const K& k) {
        Slot* s = lookup(k);
        if (!s) return;
        u32 i = u32(s - r->s);
        for (u32 j = i;;) {
            j = (j + 1) & r->mask;
            if (!r->tags[j]) break;
            if (((j - hash32(r->s[j].k)) & r->mask) >= ((j - i) & r->mask)) {
                r->s[i] = r->s[j];
                r->tags[i] = r->tags[j];
                i = j;
            }
        }
        r->s[i] = Slot();
        r->tags[i] = 0;
        --r->live;
    }
    void clear() {
        if (r && r->live) {
            memset(static_cast<void*>(r->s.get()), 0, usize(r->mask + 1) * sizeof(Slot));
            memset(r->tags, 0, r->mask + 1);
            r->live = 0;
        }
    }
};

template <class K, class V> bool operator==(HashMap<K, V> a, nullptr_t) { return a.r == nullptr; }
template <class K, class V> int len(const HashMap<K, V>& m) { return m.r ? m.r->live : 0; }
template <class K, class V> HashMap<K, V> make_map(int hint = 0) {
    if constexpr (std::is_base_of_v<FlatMap<K, V>, HashMap<K, V>>)
        return HashMap<K, V>(create<typename FlatMap<K, V>::Rep>());
    else {
        HashMap<K, V> m(HashMap<K, V>::new_rep());
        if (hint > 0) m.rebuild(hint < 4 ? 4 : hint);
        return m;
    }
}

template <class K, class V> HashMap<K, V> map_of(std::initializer_list<Tup2<K, V>> l) {
    auto m = make_map<K, V>(int(l.size()));
    for (auto& e : l) m.set(e.a, e.b);
    return m;
}

template <class K, class V> void clear(HashMap<K, V> m) {
    if (!m.r) return;
    if constexpr (std::is_base_of_v<FlatMap<K, V>, HashMap<K, V>>) return m.clear();
    else {
        if (m.r->idx) memset(m.r->idx, 0, usize(m.r->mask + 1) * sizeof(u32));
        m.r->used = m.r->live = 0;
    }
}

template <class F> struct Owned {
    F* f;
    template <class... A> decltype(auto) operator()(A&&... a) const { return (*f)(static_cast<A&&>(a)...); }
};

template <class F> Owned<F> own(F f) { return {new (alloc(sizeof(F))) F(static_cast<F&&>(f))}; }
template <class S> struct Func;
template <class R, class... A> struct Func<R(A...)> {
    void* ctx = nullptr;
    R (*fn)(void*, A...) = nullptr;
    constexpr Func() = default;
    constexpr Func(nullptr_t) {}
    static R call_ptr(void* c, A... a) { return reinterpret_cast<R (*)(A...)>(c)(static_cast<A&&>(a)...); }
    template <class F> static R call(void* c, A... a) { return (*static_cast<F*>(c))(static_cast<A&&>(a)...); }
    Func(R (*f)(A...)) : ctx(reinterpret_cast<void*>(f)), fn(&call_ptr) {}
    template <class F> Func(Owned<F> o) : ctx(o.f), fn(&call<F>) {}
    template <class F>
        requires(!std::is_same_v<std::remove_cvref_t<F>, Func> && !std::is_function_v<std::remove_reference_t<F>>
                 && !std::is_pointer_v<std::remove_cvref_t<F>>)
    Func(const F& f) : ctx(const_cast<void*>(static_cast<const void*>(&f))), fn(&call<F>) {}
    INLINE R operator()(A... a) const { return fn(ctx, static_cast<A&&>(a)...); }
    explicit operator bool() const { return fn != nullptr; }
};

template <class S> bool operator==(const Func<S>& f, nullptr_t) { return f.fn == nullptr; }
struct Later {
    Func<void()> f;
    alignas(8) char room[128];
    template <class F> void set(F g) {
        static_assert(sizeof(F) <= sizeof room);
        f = *new (room) F(g);
    }
    ~Later() {
        if (f != nullptr) f();
    }
    Later() {}
    Later(const Later&) = delete;
};
template <class F> struct Defer {
    F f;
    explicit Defer(F f) : f(f) {}
    ~Defer() { f(); }
    Defer(const Defer&) = delete;
};

struct TypeTag {
    Str (*str)(const void*);
    bool (*eq)(const void*, const void*);
    u64 (*hash)(const void*);
};

template <class T> Str any_str(const void* p);
template <class T> bool any_eq(const void* a, const void* b) {
    if constexpr (std::is_pointer_v<T>) return a == b;
    else if constexpr (requires(const T& x) { x == x; }) return *static_cast<const T*>(a) == *static_cast<const T*>(b);
    else return false;
}

template <class T> u64 any_hash(const void* p) {
    if constexpr (std::is_pointer_v<T>) return hash_of(p);
    else if constexpr (std::is_arithmetic_v<T> || std::is_enum_v<T> || requires(const T& x) { x.hash(); })
        return hash_of(*static_cast<const T*>(p));
    else return 0;
}

template <class T> inline constexpr TypeTag type_tag{any_str<T>, any_eq<T>, any_hash<T>};
struct Any {
    const TypeTag* t = nullptr;
    void* p = nullptr;
    constexpr Any() = default;
    constexpr Any(nullptr_t) {}
    template <class T>
        requires(!std::is_same_v<std::remove_cvref_t<T>, Any>)
    Any(const T& v) {
        if constexpr (is_p<T>) *this = Any(v.get());
        else if constexpr (std::is_array_v<T>) {
            t = &type_tag<Str>;
            p = alloc<Str>(Str(v));
        } else if constexpr (std::is_pointer_v<T>) {
            t = &type_tag<T>;
            p = const_cast<void*>(static_cast<const void*>(v));
        } else {
            t = &type_tag<T>;
            p = alloc<T>(v);
        }
    }
    template <class T> bool is() const { return t == &type_tag<T>; }
    template <class T> T as() const {
        if constexpr (std::is_pointer_v<T>) return static_cast<T>(p);
        else return *static_cast<T*>(p);
    }
    bool operator==(const Any& o) const { return t == o.t && (p == o.p || t && t->eq(p, o.p)); }
    bool operator==(nullptr_t) const { return !t; }
    u64 hash() const { return t ? t->hash(p) : 0; }
};

Str to_string(const Any& a);
struct Args {
    Slice<Any> values;
    template <class... A> Args(const A&... a) : values(slice_of<Any>(Any(a)...)) {}
    operator Slice<Any>() const { return values; }
};

template <class T, class S> T as(const S& x) {
    if constexpr (std::is_same_v<S, Any>) return x.template is<T>() ? x.template as<T>() : T();
    else if constexpr (requires { static_cast<T>(x); }
                       && std::is_base_of_v<std::remove_pointer_t<T>, std::remove_pointer_t<S>>)
        return x;
    else return dynamic_cast<T>(x);
}

template <class T, class S> bool is(const S& x) {
    if constexpr (std::is_same_v<S, Any>) return x.template is<T>();
    else return x && as<T>(x) != nullptr;
}

template <class T, class S> Tup2<T, bool> as_ok(const S& x) {
    if constexpr (std::is_same_v<S, Any>) {
        bool ok = x.template is<T>();
        return {ok ? x.template as<T>() : T(), ok};
    } else {
        T v = as<T>(x);
        return {v, v != nullptr};
    }
}

struct ErrorI {
    virtual Str error() = 0;
};

using Err = ErrorI*;
template <class S> struct EnumRange {
    S s;
    struct It {
        decltype(std::declval<S>().begin()) p;
        int i;
        bool operator!=(const It& o) const { return p != o.p; }
        void operator++() {
            ++p;
            ++i;
        }
        auto operator*() const { return Tup2<int, std::remove_cvref_t<decltype(*p)>>{i, *p}; }
    };
    It begin() { return {s.begin(), 0}; }
    It end() { return {s.end(), 0}; }
};

template <class T> EnumRange<Slice<T>> enumerate(const Slice<T>& s) { return {s}; }
template <class T> EnumRange<Slice<T>> enumerate(const Arr<T>& s) { return {s}; }
template <class T, int n> EnumRange<Slice<T>> enumerate(const Array<T, n>& a) {
    return {Slice<T>(const_cast<Stored<T>*>(a.v), n, n)};
}

struct RuneLen {
    rune r;
    int n;
};

RuneLen decode_rune(const char* p, int n);

struct Runes {
    Str s;
    explicit Runes(Str s) : s(s) {}
    struct It {
        Str s;
        int i;
        RuneLen d;
        void load() {
            if (i < s.n) {
                u8 b = u8(s.p[i]);
                d = b < 0x80 ? RuneLen{b, 1} : decode_rune(s.p + i, s.n - i);
            }
        }
        bool operator!=(const It&) const { return i < s.n; }
        void operator++() {
            i += d.n;
            load();
        }
        Tup2<int, rune> operator*() const { return {i, d.r}; }
    };
    It begin() const {
        It it{s, 0, {}};
        it.load();
        return it;
    }
    It end() const { return {s, s.n, {}}; }
};

Slice<u8> to_bytes(Str s);
Slice<rune> to_runes(Str s);

inline Str to_str(Slice<u8> b) {
    char* p = alloc_n<char>(usize(b.n));
    memcpy(p, b.p, usize(b.n));
    return {p, b.n};
}

Str to_str(Slice<rune> r);

inline Str copy_str(Str s) {
    char* p = alloc_n<char>(usize(s.n));
    memcpy(p, s.p, usize(s.n));
    return {p, s.n};
}

template <class E>
concept IsEnum = std::is_enum_v<E>;
template <IsEnum E> constexpr E operator|(E a, E b) { return E(std::to_underlying(a) | std::to_underlying(b)); }
template <IsEnum E> constexpr E operator&(E a, E b) { return E(std::to_underlying(a) & std::to_underlying(b)); }
template <IsEnum E> constexpr E operator^(E a, E b) { return E(std::to_underlying(a) ^ std::to_underlying(b)); }
template <IsEnum E> constexpr E operator~(E a) { return E(~std::to_underlying(a)); }
template <IsEnum E> constexpr E& operator|=(E& a, E b) { return a = a | b; }
template <IsEnum E> constexpr E& operator&=(E& a, E b) { return a = a & b; }
template <IsEnum E> constexpr E& operator^=(E& a, E b) { return a = a ^ b; }
template <IsEnum auto first, decltype(first)... more> constexpr bool is_any(decltype(first) value) {
    if constexpr (sizeof...(more) < 4) return value == first || ((value == more) || ...);
    constexpr int count = std::max({int(first), int(more)...}) + 1;
    static constexpr auto among = [] {
        std::array<bool, count> all{};
        for (int e : {int(first), int(more)...}) all[usize(e)] = true;
        return all;
    }();
    return unsigned(value) < unsigned(count) && among[usize(value)];
}

#include "std.h"
template <class T> Str any_str(const void* p) {
    if constexpr (std::is_pointer_v<T>) {
        using U = std::remove_pointer_t<T>;
        if constexpr (std::is_same_v<U, void>) return "ptr";
        else if constexpr (requires(U* u) { u->string(); }) return static_cast<U*>(const_cast<void*>(p))->string();
        else return "ptr";
    } else {
        const T& v = *static_cast<const T*>(p);
        if constexpr (std::is_base_of_v<Str, T>) return static_cast<const Str&>(v);
        else if constexpr (std::is_same_v<T, bool>) return v ? Str("true") : Str("false");
        else if constexpr (std::is_floating_point_v<T>) return Fmt::format_double(v);
        else if constexpr (std::is_enum_v<T> && requires { enum_string(v); }) return enum_string(v);
        else if constexpr (std::is_enum_v<T>) return Strconv::format_int(i64(v), 10);
        else if constexpr (std::is_unsigned_v<T>) return Strconv::format_uint(u64(v), 10);
        else if constexpr (std::is_integral_v<T>) return Strconv::format_int(i64(v), 10);
        else if constexpr (requires { const_cast<T&>(v).string(); }) return const_cast<T&>(v).string();
        else return "?";
    }
}
