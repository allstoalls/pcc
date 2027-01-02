// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "rt.h"
#if !defined(__wasm__)
#include <sys/mman.h>
#ifdef __APPLE__
#define MAP_FIXED_NOREPLACE 0
#define MADV_HUGEPAGE MADV_NORMAL
#endif
#endif
#include <unistd.h>
alignas(16) char empty_sentinel[16];
static std::atomic<usize> used{0};
namespace Core {
double memory_limit();
}

usize arena_bytes() { return used; }

static char* chunk(usize n) {
#if defined(__wasm__)
    auto p = static_cast<char*>(calloc(1, n));
    if (!p) fail("out of memory");
    return p;
#else
    constexpr uptr from = uptr(1) << 32;
    constexpr usize all = (usize(3) << 32) - (usize(64) << 20);
    static usize room = all;
    static char* const base = [] {
        for (; room >= usize(64) << 20; room /= 2) {
            void* r = mmap(reinterpret_cast<void*>(from), room, PROT_READ | PROT_WRITE,
                           MAP_PRIVATE | MAP_ANONYMOUS | MAP_NORESERVE | MAP_FIXED_NOREPLACE, -1, 0);
            if (r == MAP_FAILED) continue;
#ifdef FTL_WIDE
            arena_start = static_cast<char*>(r);
#else
            if (r != reinterpret_cast<void*>(from)) break;
#endif
            if (room < all) {
                room /= 2;
                munmap(static_cast<char*>(r) + room, room);
            }
            madvise(r, room, MADV_HUGEPAGE);
            return static_cast<char*>(r);
        }
        fail("cannot reserve memory");
    }();
    usize at = used.fetch_add(n);
    if (at + n
        > usize(128) << 20)
        if (static const auto most =
                [] {
                    double limit = Core::memory_limit();
                    return usize(limit - min(limit * .15, 256e6));
                }();
            at + n > most)
            fail("out of memory: the program needs nearly all that this machine or container has");
    if (at + n > room)
        fail(room < all ? Str("out of memory: the system allows it too little")
                        : Str("out of memory: the program needs more than 12 GB"));
    return base + at;
#endif
}

static thread_local usize used_here = 0;
usize thread_bytes() { return used_here; }

char* arena_slow(usize n) {
    constexpr usize first = 1 << 18, most = usize(1) << 20;
    static thread_local usize next = first;
    usize sz = next;
    used_here += max(n, sz);
    if (n > sz / 4) return chunk((n + 65535) & ~usize(65535));
    if (next < most) next *= 2;
    auto& a = tls_arena;
    char* p = chunk(sz);
    a.cur = p + n;
    a.end = p + sz;
    return p;
}

alignas(8) Atom empty_atom{str_hash("", 0), 0};

struct AtomTable {
    struct Slot {
        P<Atom> a;
        u32 h;
    };
    Slot* slots = nullptr;
    u32 mask = 0, live = 0;
};

static thread_local AtomTable atoms;
static thread_local Arena0 names;

SLOW static Atom* new_atom(Str s, u32 h) {
    auto& room = names;
    usize size = (sizeof(Atom) + usize(s.n) + 7) & ~usize(7);
    if (UNLIKELY(usize(room.end - room.cur) < size)) {
        usize more = max<usize>(size, 1 << 14);
        room.cur = static_cast<char*>(alloc(more));
        room.end = room.cur + more;
    }
    auto a = reinterpret_cast<Atom*>(room.cur);
    room.cur += size;
    a->h = h;
    a->n = s.n;
    memcpy(a + 1, s.p, usize(s.n));
    return a;
}

SLOW static void grow_atoms(AtomTable& t) {
    u32 old = t.slots ? t.mask + 1 : 0, size = old ? old * 2 : 1024;
    auto slots = static_cast<AtomTable::Slot*>(alloc_zero(size * sizeof(AtomTable::Slot)));
    for (u32 i = 0; i < old; ++i)
        if (auto from = t.slots[i]; from.a) {
            u32 j = from.h & (size - 1);
            while (slots[j].a) j = (j + 1) & (size - 1);
            slots[j] = from;
        }
    if (old) free_block(t.slots, old * sizeof(AtomTable::Slot));
    t.slots = slots;
    t.mask = size - 1;
}

Atom* find_atom(Str s, u32 h) {
    auto& t = atoms;
    if (UNLIKELY(s.n > 64 || t.live * 2 >= t.mask)) return add_atom(s, h);
    for (u32 i = h;; ++i) {
        auto slot = t.slots[i & t.mask];
        if (!slot.a) return add_atom(s, h);
        if (Atom* a = slot.a; slot.h == h && a->n == s.n) return same_bytes(a->chars(), s.p, s.n) ? a : add_atom(s, h);
    }
}

Atom* add_atom(Str s, u32 h) {
    if (s.n > 64) return new_atom(s, h);
    auto& t = atoms;
    if (t.live * 2 >= t.mask) grow_atoms(t);
    for (u32 i = h;; ++i) {
        auto& slot = t.slots[i & t.mask];
        if (!slot.a) {
            ++t.live;
            slot = {new_atom(s, h), h};
            return slot.a;
        }
        if (Atom* a = slot.a; slot.h == h && a->n == s.n && same_bytes(a->chars(), s.p, s.n)) return a;
    }
}

static std::mutex spare_mu;

static struct {
    Arena0 a;
    void* blocks[40];
    AtomTable atoms;
} spares[64];

static int spare_count = 0;

void take_arena() {
    std::lock_guard l(spare_mu);
    if (!spare_count) return;
    tls_arena = spares[--spare_count].a;
    atoms = spares[spare_count].atoms;
    memcpy(free_blocks, spares[spare_count].blocks, sizeof free_blocks);
}

void use_arena(char* from, usize n) {
    tls_arena = {from, from + n};
    atoms = {};
    names = {};
    memset(free_blocks, 0, sizeof free_blocks);
}

void leave_arena() {
    std::lock_guard l(spare_mu);
    if (spare_count == 64) return;
    spares[spare_count].a = tls_arena;
    spares[spare_count].atoms = atoms;
    memcpy(spares[spare_count++].blocks, free_blocks, sizeof free_blocks);
}

void fail(Str m) {
    fprintf(stderr, "ftl-ts: %.*s\n", m.n, m.p);
    fflush(stderr);
    _exit(failed_exit_code);
}

void panic(Str m) {
    fprintf(stderr, "ftl-ts: internal error: %.*s\n%s\n", m.n, m.p, report_this);
    fflush(stderr);
    _exit(failed_exit_code);
}

Str operator+(Str a, Str b) {
    if (!b.n) return a;
    if (!a.n) return b;
    char* p = alloc_n<char>(usize(a.n + b.n));
    memcpy(p, a.p, usize(a.n));
    memcpy(p + a.n, b.p, usize(b.n));
    return {p, a.n + b.n};
}

Str& Str::operator+=(Str b) { return *this = *this + b; }

RuneLen decode_rune(const char* s, int n) {
    auto u = [&](int i) { return u8(s[i]); };
    u8 b = u(0);
    if (b < 0x80) return {b, 1};
    auto cont = [&](int i) { return i < n && (u(i) & 0xC0) == 0x80; };
    if (b >= 0xC2 && b < 0xE0) return cont(1) ? RuneLen{(b & 31) << 6 | (u(1) & 63), 2} : RuneLen{0xFFFD, 1};
    if (b >= 0xE0 && b < 0xF0) {
        if (!cont(1) || !cont(2)) return {0xFFFD, 1};
        rune r = (b & 15) << 12 | (u(1) & 63) << 6 | (u(2) & 63);
        return r < 0x800 || r >= 0xD800 && r < 0xE000 ? RuneLen{0xFFFD, 1} : RuneLen{r, 3};
    }
    if (b >= 0xF0 && b < 0xF5) {
        if (!cont(1) || !cont(2) || !cont(3)) return {0xFFFD, 1};
        rune r = (b & 7) << 18 | (u(1) & 63) << 12 | (u(2) & 63) << 6 | (u(3) & 63);
        return r < 0x10000 || r > 0x10FFFF ? RuneLen{0xFFFD, 1} : RuneLen{r, 4};
    }
    return {0xFFFD, 1};
}

int Utf8::encode_rune(char* p, rune r) {
    if (u32(r) < 0x80) {
        p[0] = char(r);
        return 1;
    }
    if (u32(r) < 0x800) {
        p[0] = char(0xC0 | r >> 6);
        p[1] = char(0x80 | (r & 63));
        return 2;
    }
    if (u32(r) > 0x10FFFF || r >= 0xD800 && r < 0xE000) r = 0xFFFD;
    if (r < 0x10000) {
        p[0] = char(0xE0 | r >> 12);
        p[1] = char(0x80 | (r >> 6 & 63));
        p[2] = char(0x80 | (r & 63));
        return 3;
    }
    p[0] = char(0xF0 | r >> 18);
    p[1] = char(0x80 | (r >> 12 & 63));
    p[2] = char(0x80 | (r >> 6 & 63));
    p[3] = char(0x80 | (r & 63));
    return 4;
}

Tup2<rune, int> Utf8::decode_last_rune_in_string(Str s) {
    if (!s.n) return {rune_error, 0};
    int i = s.n - 1;
    for (int k = 0; k < 3 && i > 0 && !rune_start(s[i]); ++k) i--;
    auto d = decode_rune(s.p + i, s.n - i);
    if (i + d.n != s.n) return {rune_error, 1};
    return {d.r, d.n};
}

int Utf8::rune_count_in_string(Str s) {
    int n = 0;
    for (auto [i, r] : Runes(s)) n++;
    return n;
}

bool Utf8::valid_string(Str s) {
    for (int i = 0; i < s.n;) {
        if (s[i] < 0x80) {
            ++i;
            continue;
        }
        auto d = decode_rune(s.p + i, s.n - i);
        if (d.r == rune_error && d.n == 1) return false;
        i += d.n;
    }
    return true;
}

Str rune_to_str(rune r) {
    char* p = alloc_n<char>(4);
    return {p, Utf8::encode_rune(p, r)};
}

Slice<u8> to_bytes(Str s) {
    auto r = make_slice<u8>(s.n);
    memcpy(r.p, s.p, usize(s.n));
    return r;
}

Slice<rune> to_runes(Str s) {
    Slice<rune> r;
    r.reserve(s.n + 1);
    for (auto [i, c] : Runes(s)) r.push(c);
    return r;
}

Str to_str(Slice<rune> r) {
    Strings::Builder b;
    for (auto c : r) b.write_rune(c);
    return b.string();
}

Str to_string(const Any& a) { return a.t ? a.t->str(a.p) : Str("<nil>"); }

bool Unicode::is_space_separator(rune r) {
    return r == 0x20 || r == 0xa0 || r == 0x1680 || r >= 0x2000 && r <= 0x200a || r == 0x202f || r == 0x205f
        || r == 0x3000;
}

bool Unicode::is_space(rune r) {
    return r == ' ' || r >= 9 && r <= 13 || r == 0x85 || r > 0x7f && is_space_separator(r) || r == 0x2028
        || r == 0x2029;
}

rune Unicode::to_lower(rune r) {
    if (r < 0x80) return r >= 'A' && r <= 'Z' ? r + 32 : r;
    if (r >= 0xC0 && r <= 0xDE && r != 0xD7) return r + 32;
    if (r >= 0x391 && r <= 0x3A9 && r != 0x3A2) return r + 32;
    if (r >= 0x410 && r <= 0x42F) return r + 32;
    if (r >= 0x400 && r <= 0x40F) return r + 80;
    if (r >= 0x100 && r < 0x130 || r >= 0x132 && r < 0x138 || r >= 0x14A && r < 0x178 || r >= 0x1E00 && r < 0x1E96
        || r >= 0x460 && r < 0x482)
        return r | 1;
    if (r == 0x130) return 'i';
    if (r >= 0x139 && r < 0x149 || r >= 0x179 && r < 0x17F) return r + (r & 1);
    return r;
}

rune Unicode::to_upper(rune r) {
    return r >= 'a' && r <= 'z' ? r - 32 : r >= 0xE0 && r <= 0xFE && r != 0xF7 ? r - 32 : r;
}

namespace Strings {
int last_index_byte(Str s, u8 c) {
    for (int i = s.n - 1; i >= 0; --i)
        if (s[i] == c) return i;
    return -1;
}

int index(Str s, Str t) {
    if (t.n < 2) return t.n ? index_byte(s, u8(t.p[0])) : 0;
    if (t.n > s.n) return -1;
    const char *p = s.p, *end = s.p + s.n - t.n + 1;
#ifdef __AVX2__
    for (; end - p >= 16; p += 16)
        for (u32 at = bytes_equal(reinterpret_cast<const u8*>(p), t[0])
                 & bytes_equal(reinterpret_cast<const u8*>(p + t.n - 1), t[t.n - 1]);
             at; at &= at - 1)
            if (auto q = p + __builtin_ctz(at); memcmp(q, t.p, usize(t.n)) == 0) return int(q - s.p);
#endif
    while (p < end) {
        p = static_cast<const char*>(memchr(p, t.p[0], usize(end - p)));
        if (!p) return -1;
        if (memcmp(p, t.p, usize(t.n)) == 0) return int(p - s.p);
        ++p;
    }
    return -1;
}

int last_index(Str s, Str t) {
    for (int i = s.n - t.n; i >= 0; --i)
        if ((!t.n || s[i] == t[0]) && memcmp(s.p + i, t.p, usize(t.n)) == 0) return i;
    return -1;
}

int index_any(Str s, Str c) {
    int r = -1;
    for (int i = 0; i < c.n; ++i)
        if (int k = index_byte(r < 0 ? s : s.to(r), c[i]); k >= 0) r = k;
    return r;
}

int last_index_any(Str s, Str c) {
    int i = s.n - 1;
    while (i >= 0 && index_byte(c, s[i]) < 0) i--;
    return i;
}

bool contains_rune(Str s, rune r) {
    for (auto [i, c] : Runes(s))
        if (c == r) return true;
    return false;
}

int count(Str s, Str t) {
    if (!t.n) return Utf8::rune_count_in_string(s) + 1;
    int n = 0;
    for (int i; (i = index(s, t)) >= 0; ++n) s = s.from(i + t.n);
    return n;
}

Str trim_left(Str s, Str cut) {
    return trim_left_func(s, [&](rune r) { return contains_rune(cut, r); });
}

Str trim_right(Str s, Str cut) {
    return trim_right_func(s, [&](rune r) { return contains_rune(cut, r); });
}

Str trim_space(Str s) { return trim_func(s, Unicode::is_space); }

Slice<Str> split(Str s, Str sep) {
    Slice<Str> r;
    if (!sep.n) {
        for (auto [i, c] : Runes(s)) r.push(s.sub(i, i + decode_rune(s.p + i, s.n - i).n));
        return r;
    }
    for (int i; (i = index(s, sep)) >= 0; s = s.from(i + sep.n)) r.push(s.to(i));
    r.push(s);
    return r;
}

template <class F> static Str map_case(Str s, F f, u8 lo, u8 hi) {
    bool ascii = true, change = false;
    for (int i = 0; i < s.n; ++i) {
        u8 c = s[i];
        ascii &= c < 0x80;
        change |= c >= lo && c <= hi;
    }
    if (ascii) {
        if (!change) return s;
        char* p = alloc_n<char>(usize(s.n));
        for (int i = 0; i < s.n; ++i) {
            u8 c = s[i];
            p[i] = char(c >= lo && c <= hi ? c ^ 32 : c);
        }
        return {p, s.n};
    }
    return map(f, s);
}

Str to_lower(Str s) { return map_case(s, Unicode::to_lower, 'A', 'Z'); }
Str to_upper(Str s) { return map_case(s, Unicode::to_upper, 'a', 'z'); }

Str replace(Str s, Str a, Str b, int n) {
    if (index(s, a) < 0 || !n) return s;
    Builder o;
    for (int i; n && (i = index(s, a)) >= 0; --n) {
        o.write_string(s.to(i));
        o.write_string(b);
        s = s.from(i + a.n);
    }
    o.write_string(s);
    return o.string();
}

Str repeat(Str s, int n) {
    if (n <= 0 || !s.n) return "";
    char* p = alloc_n<char>(usize(s.n) * usize(n));
    for (int i = 0; i < n; ++i) memcpy(p + i * s.n, s.p, usize(s.n));
    return {p, s.n * n};
}

bool equal_fold(Str a, Str b) {
    int i = 0, j = 0;
    while (i < a.n && j < b.n) {
        auto x = decode_rune(a.p + i, a.n - i), y = decode_rune(b.p + j, b.n - j);
        if (x.r != y.r && Unicode::to_lower(x.r) != Unicode::to_lower(y.r)) return false;
        i += x.n;
        j += y.n;
    }
    return i == a.n && j == b.n;
}

}
Str Strconv::format_uint(u64 v, int base) {
    char b[65];
    return copy_str({b, int(std::to_chars(b, b + 65, v, base).ptr - b)});
}

Str Strconv::format_int(i64 v, int base) {
    char b[65];
    return copy_str({b, int(std::to_chars(b, b + 65, v, base).ptr - b)});
}

template <class T> static Tup2<T, Err> parse_number(Str s, int base, T least, T most) {
    static Err wrong = Errors::create("not a number, or too large");
    if (s.n > 1 && s[0] == '+' && s[1] != '-') s = s.from(1);
    T v{};
    auto [end, error] = std::from_chars(s.p, s.p + s.n, v, base);
    if (error == std::errc::invalid_argument || end != s.p + s.n) return {0, wrong};
    if (error != std::errc() || v < least || v > most) return {s[0] == '-' ? least : most, wrong};
    return {v, nullptr};
}

Tup2<u64, Err> Strconv::parse_uint(Str s, int base, int bits) {
    return parse_number<u64>(s, base, 0, UINT64_MAX >> (64 - bits));
}

Tup2<i64, Err> Strconv::parse_int(Str s, int base, int bits) {
    return parse_number<i64>(s, base, INT64_MIN >> (64 - bits), INT64_MAX >> (64 - bits));
}

Tup2<int, Err> Strconv::atoi(Str s) {
    auto [v, e] = parse_int(s, 10, 32);
    return {int(v), e};
}

namespace JsNum {
Str number_string(double n);
}

Str Fmt::format_double(double d) { return JsNum::number_string(d); }

Str Fmt::sprintf(Str f, Slice<Any> a) {
    Strings::Builder b;
    int k = 0;
    for (int i = 0; i < f.n; ++i) {
        if (f[i] != '%') {
            b.write_byte(f[i]);
            continue;
        }
        if (++i < f.n && f[i] == '%') {
            b.write_byte('%');
            continue;
        }
        char pad = ' ';
        int width = 0;
        while (i < f.n && (f[i] == '#' || f[i] == '+' || f[i] == '-')) i++;
        if (i < f.n && f[i] == '0') pad = '0';
        while (i < f.n && f[i] >= '0' && f[i] <= '9') width = width * 10 + f[i++] - '0';
        if (i < f.n && f[i] == '*' && k < a.n) {
            width = Strconv::atoi(to_string(a[k++])).a;
            ++i;
        }
        if (k >= a.n) break;
        Any v = a[k++];
        Str s = to_string(v);
        char c = char(f[i]);
        if (c == 'x' || c == 'X') {
            auto [n, e] = Strconv::parse_int(s, 10, 64);
            if (!e) s = Strconv::format_uint(u64(n), 16);
            if (c == 'X') s = Strings::to_upper(s);
        }
        if (c == 'c') {
            auto [n, e] = Strconv::parse_int(s, 10, 32);
            if (!e) s = rune_to_str(rune(n));
        }
        if (c == 'q') s = Str("\"") + s + Str("\"");
        for (int w = s.n; w < width; ++w) b.write_byte(u8(pad));
        b.write_string(s);
    }
    return b.string();
}

Xxh3::Uint128 Xxh3::hash_string128(Str s) {
    u64 a = hash_bytes(s.p, usize(s.n));
    return {mix64(a ^ u64(s.n), 0x8ebc6af09c88c6e3ull), a};
}
