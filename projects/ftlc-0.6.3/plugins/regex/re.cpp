// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "plugin/plugin.h"

namespace Ftl::Plugins::Re {

inline constexpr const char* support = R"(namespace re {
struct Found {
    std::size_t begin = 0, end = 0;
    std::string_view text;
    bool found = false;
    explicit operator bool() const { return found; }
};
template <std::size_t N> struct Groups {
    std::string_view g[N];
    bool found = false;
    explicit operator bool() const { return found; }
    std::string_view operator[](std::size_t k) const { return g[k]; }
    static constexpr std::size_t size() { return N; }
    const std::string_view* begin() const { return g; }
    const std::string_view* end() const { return g + N; }
};
struct Bt {
    struct Job { unsigned pc; long pos; long undo; };
    const unsigned char *__re_b, *__re_e, *__re_s, *__re_m;
    long* __re_caps;
    std::size_t len, words;
    unsigned long long local_seen[32];
    unsigned long long* seen_;
    Job local[64];
    Job* stack = local;
    std::size_t top = 0, cap = 64;
    Bt(const unsigned char* b0, const unsigned char* e0, const unsigned char* s0, const unsigned char* m0, long* c,
       std::size_t splits)
        : __re_b(b0), __re_e(e0), __re_s(s0), __re_m(m0), __re_caps(c), len(static_cast<std::size_t>(m0 - s0) + 1),
          words((splits * len + 63) / 64) {
        seen_ = words <= 32 ? local_seen : new unsigned long long[words];
        for (std::size_t k = 0; k < words; ++k) seen_[k] = 0;
    }
    ~Bt() {
        if (seen_ != local_seen) delete[] seen_;
        if (stack != local) delete[] stack;
    }
    Bt(const Bt&) = delete;
    Bt& operator=(const Bt&) = delete;
    bool __re_seen(unsigned k, const unsigned char* p) {
        std::size_t bit = k * len + static_cast<std::size_t>(p - __re_s);
        unsigned long long& w = seen_[bit / 64];
        unsigned long long mask = 1ULL << (bit % 64);
        if (w & mask) return true;
        w |= mask;
        return false;
    }
    void push(Job j) {
        if (top == cap) {
            Job* bigger = new Job[cap * 2];
            for (std::size_t k = 0; k < top; ++k) bigger[k] = stack[k];
            if (stack != local) delete[] stack;
            stack = bigger, cap *= 2;
        }
        stack[top++] = j;
    }
    void __re_alt(unsigned pc, const unsigned char* p) { push(Job{pc, p - __re_b, -1}); }
    void __re_save(unsigned slot, const unsigned char* p) {
        push(Job{0, __re_caps[slot], static_cast<long>(slot)});
        __re_caps[slot] = p - __re_b;
    }
    bool __re_pop(unsigned& pc, const unsigned char*& p) {
        while (top) {
            Job j = stack[--top];
            if (j.undo >= 0) {
                __re_caps[j.undo] = j.pos;
                continue;
            }
            pc = j.pc, p = __re_b + j.pos;
            return true;
        }
        return false;
    }
};
inline const unsigned char* skip_to(const unsigned char* p, const unsigned char* e, unsigned char c) {
    std::size_t k = std::string_view(reinterpret_cast<const char*>(p), static_cast<std::size_t>(e - p)).find(static_cast<char>(c));
    return k == std::string_view::npos ? nullptr : p + k;
}
inline const unsigned char* skip_to_any(const unsigned char* p, const unsigned char* e, unsigned char a, unsigned char b,
                                        unsigned char c) {
    const char set[3] = {static_cast<char>(a), static_cast<char>(b), static_cast<char>(c)};
    std::size_t k = std::string_view(reinterpret_cast<const char*>(p), static_cast<std::size_t>(e - p))
                        .find_first_of(std::string_view(set, 3));
    return k == std::string_view::npos ? nullptr : p + k;
}
inline const unsigned char* skip_lit(const unsigned char* p, const unsigned char* e, const char* lit, std::size_t n) {
    std::size_t k = std::string_view(reinterpret_cast<const char*>(p), static_cast<std::size_t>(e - p))
                        .find(std::string_view(lit, n));
    return k == std::string_view::npos ? nullptr : p + k;
}
inline const unsigned char* run_to(const unsigned char* p, const unsigned char* e, unsigned char c) {
    for (int k = 0; k < 8; ++k, ++p)
        if (p == e || *p == c) return p;
    const unsigned char* q = skip_to(p, e, c);
    return q ? q : e;
}
struct Hit {
    const unsigned char *b = nullptr, *e = nullptr;
};
struct Dead {
    const unsigned char* b;
    std::size_t states, words, limit, work = 0;
    unsigned long long* __re_bits = nullptr;
    Dead(const unsigned char* b0, const unsigned char* e0, std::size_t n)
        : b(b0), states(n), words((n * (static_cast<std::size_t>(e0 - b0) / 32 + 1) + 63) / 64),
          limit(8192 + 2 * words) {}
    ~Dead() { delete[] __re_bits; }
    Dead(const Dead&) = delete;
    Dead& operator=(const Dead&) = delete;
    [[gnu::noinline]] void __re_failed(const unsigned char* from, const unsigned char* end) {
        if (end - from <= 32 || __re_bits) return;
        work += static_cast<std::size_t>(end - from);
        if (work > limit + 8 * static_cast<std::size_t>(from - b)) __re_bits = new unsigned long long[words]();
    }
    [[gnu::noinline]] bool __re_seen(unsigned k, const unsigned char* p) {
        std::size_t at = static_cast<std::size_t>(p - b);
        if (at % 32) return false;
        std::size_t bit = at / 32 * states + k;
        unsigned long long &w = __re_bits[bit / 64], mask = 1ULL << (bit % 64);
        if (w & mask) return true;
        w |= mask;
        return false;
    }
};
template <bool Back>
const unsigned char* table_dfa(const unsigned char* cls, const short* next, const unsigned char* flags, unsigned k,
                               int s0, int s1, const unsigned char* p, const unsigned char* end, bool bol, bool z,
                               const unsigned* skips = nullptr, Dead* dead = nullptr) {
    const unsigned char* m = nullptr;
    const unsigned char* from = p;
    const bool record = dead && dead->__re_bits;
    for (int s = bol ? s0 : s1; s >= 0;) {
        unsigned f = flags[s];
        if (f & 4) return p;
        if (f & 1) m = p;
        if (!Back && (f & 8) && p != end && !record) {
            unsigned w = skips[s];
            const unsigned char* q =
                (w & 255) == 1 ? skip_to(p, end, static_cast<unsigned char>(w >> 8))
                               : skip_to_any(p, end, static_cast<unsigned char>(w >> 8),
                                             static_cast<unsigned char>(w >> 16), static_cast<unsigned char>(w >> 24));
            p = q ? q : end;
        }
        if (p == end) {
            if (dead) dead->__re_failed(from, p);
            return (f & 1) || ((f & 2) && z) ? p : m;
        }
        if (!Back && (f & 16) && record && !m && dead->__re_seen(static_cast<unsigned>(s), p)) return nullptr;
        unsigned c = Back ? *--p : *p++;
        s = next[static_cast<unsigned>(s) * k + cls[c]];
    }
    if (dead) dead->__re_failed(from, p);
    return m;
}
template <class R> struct All {
    const R* r;
    std::string_view s;
    struct It {
        const R* r;
        std::string_view s;
        Found f;
        Found operator*() const { return f; }
        It& operator++() {
            std::size_t at = f.end > f.begin ? f.end : f.end + 1;
            f = at <= s.size() ? r->search(s, at) : Found{};
            return *this;
        }
        bool operator!=(const It&) const { return f.found; }
    };
    It begin() const { return It{r, s, r->search(s)}; }
    It end() const { return It{r, s, Found{}}; }
};
template <std::size_t N, std::size_t Slots, std::size_t Splits, int Mode, class Whole, class First, class Caps>
struct Regex {
    static constexpr bool Linear = Mode == 1 || Mode == 2, OnePass = Mode == 2, Needs = Mode == 3;
    Whole whole_;
    First first_;
    Caps caps_;
    unsigned dfa_states = 0;
    unsigned char skip_n = 0, skip_a = 0, skip_b = 0, skip_c = 0;
    const char* need = nullptr;
    unsigned need_n = 0, need_w = 0;
    static constexpr std::size_t groups = N;
    static const unsigned char* bytes(std::string_view s) {
        return reinterpret_cast<const unsigned char*>(s.data() ? s.data() : "");
    }
    bool match(std::string_view s) const {
        const unsigned char* b = bytes(s);
        if constexpr (Linear) return whole_(b + s.size(), b, true, true) == b;
        else return whole_(b, b + s.size()) != nullptr;
    }
    Found search(std::string_view s, std::size_t from = 0) const {
        const unsigned char *b = bytes(s), *e = b + s.size();
        auto found = [&](const unsigned char* begin, const unsigned char* end) {
            std::size_t i = static_cast<std::size_t>(begin - b), j = static_cast<std::size_t>(end - b);
            return Found{i, j, s.substr(i, j - i), true};
        };
        if (from > s.size()) return Found{};
        if constexpr (OnePass) {
            Hit h = first_(b + from, e, from == 0);
            return h.e ? found(h.b, h.e) : Found{};
        } else if constexpr (Linear) {
            const unsigned char* m = first_(b + from, e, from == 0);
            return m ? found(whole_(m, b + from, m == e, from == 0), m) : Found{};
        } else {
            Dead dead(b + from, e, dfa_states);
            const unsigned char* hit = nullptr;
            for (std::size_t i = from; i <= s.size(); ++i) {
                if constexpr (Needs)
                    if (!hit || hit < b + i) {
                        if (!(hit = skip_lit(b + i, e, need, need_n))) return Found{};
                        std::size_t at = static_cast<std::size_t>(hit - b);
                        if (at - i > need_w) i = at - need_w;
                    }
                if (skip_n) {
                    const unsigned char* q =
                        skip_n == 1 ? skip_to(b + i, e, skip_a) : skip_to_any(b + i, e, skip_a, skip_b, skip_c);
                    if (!q) return Found{};
                    i = static_cast<std::size_t>(q - b);
                }
                if (const unsigned char* m = first_(b + i, e, i == 0, dead)) return found(b + i, m);
            }
            return Found{};
        }
    }
    All<Regex> find_all(std::string_view s) const { return All<Regex>{this, s}; }
    std::size_t count(std::string_view s) const {
        std::size_t n = 0;
        for (Found f : find_all(s)) n += f.found;
        return n;
    }
    Groups<N> groups_at(std::string_view s, std::size_t begin, std::size_t end) const {
        Groups<N> out;
        const unsigned char* b = bytes(s);
        long caps[Slots];
        for (long& c : caps) c = -1;
        Bt t(b, b + s.size(), b + begin, b + end, caps, Splits);
        if (!caps_(t)) return out;
        out.found = true;
        caps[0] = static_cast<long>(begin), caps[1] = static_cast<long>(end);
        for (std::size_t k = 0; k < N; ++k)
            if (caps[2 * k] >= 0 && caps[2 * k + 1] >= 0)
                out.g[k] = s.substr(static_cast<std::size_t>(caps[2 * k]),
                                    static_cast<std::size_t>(caps[2 * k + 1] - caps[2 * k]));
        return out;
    }
    Groups<N> match_groups(std::string_view s) const {
        return match(s) ? groups_at(s, 0, s.size()) : Groups<N>{};
    }
    Groups<N> search_groups(std::string_view s, std::size_t from = 0) const {
        Found f = search(s, from);
        return f ? groups_at(s, f.begin, f.end) : Groups<N>{};
    }
};
template <std::size_t N, std::size_t Slots, std::size_t Splits, int Mode, class Whole, class First, class Caps>
constexpr Regex<N, Slots, Splits, Mode, Whole, First, Caps> make(Whole a, First b, Caps c, unsigned states = 0,
                                                                 unsigned char skip_n = 0, unsigned char sa = 0,
                                                                 unsigned char sb = 0, unsigned char sc = 0,
                                                                 const char* need = nullptr, unsigned need_n = 0,
                                                                 unsigned need_w = 0) {
    return Regex<N, Slots, Splits, Mode, Whole, First, Caps>{a, b, c, states, skip_n, sa, sb, sc, need, need_n, need_w};
}
}
)";

using Ftl::Plugin::LiteralIn;
using Ftl::Plugin::Out;

struct Bits {
    Array<u32, 8> w{};
    void set(u32 c) { w[c / 32] |= 1u << (c % 32); }
    bool has(u32 c) const { return w[c / 32] >> (c % 32) & 1; }
    void add(const Bits& o) {
        for (usize i = 0; i < 8; ++i) w[i] |= o.w[i];
    }
    void invert() {
        for (u32& x : w) x = ~x;
    }
    void range(u32 lo, u32 hi) {
        for (u32 c = lo; c <= hi; ++c) set(c);
    }
};

struct Node {
    enum class Kind : u8 { Empty, Class, Cat, Alt, Repeat, Group, Bol, Eol };
    Bits cls;
    Vec<u32> kids;
    i32 min = 0, max = 0;
    i32 group = -1;
    Kind kind = Kind::Empty;
    bool greedy = true;
};
Node mk(Node::Kind kind, Bits cls, Vec<u32> kids) {
    Node n;
    n.kind = kind, n.cls = cls, n.kids = std::move(kids);
    return n;
}

constexpr i32 max_count = 1000;
constexpr usize max_insts = 20000;
constexpr usize max_states = 3000;
constexpr usize max_coded_states = 256;

struct Parser {
    StringView s;
    Out& out;
    usize i = 0;
    Vec<Node> nodes;
    i32 groups = 0;
    bool icase = false;
    bool failed = false;

    u32 add(Node n) {
        nodes.push_back(std::move(n));
        return static_cast<u32>(nodes.size() - 1);
    }
    void fail(usize at, StringView msg, usize len = 1) {
        if (!failed) out.error(static_cast<u32>(at), msg, static_cast<u32>(len));
        failed = true;
    }
    Bits fold(Bits b) const {
        if (!icase) return b;
        for (u32 c = 'a'; c <= 'z'; ++c)
            if (b.has(c) || b.has(c - 32)) b.set(c), b.set(c - 32);
        return b;
    }
    u32 byte_class(Bits b) { return add(mk(Node::Kind::Class, fold(b), {})); }

    static Bits named(char c) {
        Bits b;
        char lower = static_cast<char>(c | 0x20);
        if (lower == 'd') b.range('0', '9');
        if (lower == 'w') b.range('0', '9'), b.range('a', 'z'), b.range('A', 'Z'), b.set('_');
        if (lower == 's') b.range('\t', '\r'), b.set(' ');
        if (c != lower) b.invert();
        return b;
    }
    static int hex(char c) {
        if (c >= '0' && c <= '9') return c - '0';
        if ((c | 0x20) >= 'a' && (c | 0x20) <= 'f') return (c | 0x20) - 'a' + 10;
        return -1;
    }
    i32 escape(Bits& cls, bool in_class) {
        usize at = i - 1;
        if (i >= s.size()) {
            fail(at, "\\ at end of pattern");
            return 0;
        }
        char c = s[i++];
        switch (c) {
            case 'd': case 'D': case 'w': case 'W': case 's': case 'S': cls = named(c); return -1;
            case 'n': return '\n';  case 'r': return '\r';  case 't': return '\t';
            case 'f': return '\f';  case 'v': return '\v';  case '0': return 0;
            case 'x': {
                int h = i + 1 < s.size() ? hex(s[i]) : -1, l = h >= 0 ? hex(s[i + 1]) : -1;
                if (l < 0) {
                    fail(at, "\\x needs two hex digits", 2);
                    return 0;
                }
                i += 2;
                return h * 16 + l;
            }
            case 'b':
                if (in_class) return '\b';
                fail(at, "word boundaries (\\b) are not supported", 2);
                return 0;
            case 'B': fail(at, "word boundaries (\\B) are not supported", 2); return 0;
            default: break;
        }
        if (c >= '1' && c <= '9') {
            fail(at, "backreferences are not supported (a DFA cannot express them)", 2);
            return 0;
        }
        if ((c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z')) {
            fail(at, "unknown escape \\" + String(1, c), 2);
            return 0;
        }
        return static_cast<u8>(c);
    }
    u32 klass() {
        usize open = i++;
        Bits b;
        bool neg = i < s.size() && s[i] == '^';
        if (neg) ++i;
        for (;;) {
            if (i >= s.size()) {
                fail(open, "unterminated character class");
                return 0;
            }
            if (s[i] == ']') break;
            usize at = i;
            auto item = [&](Bits& set) -> i32 {
                u8 c = static_cast<u8>(s[i++]);
                if (c == '\\') return escape(set, true);
                if (c >= 0x80) fail(i - 1, "non-ASCII character in a class (classes match single bytes)");
                return c;
            };
            Bits set;
            i32 lo = item(set);
            if (failed) return 0;
            if (lo >= 0 && i + 1 < s.size() && s[i] == '-' && s[i + 1] != ']') {
                ++i;
                Bits set2;
                i32 hi = item(set2);
                if (failed) return 0;
                if (hi < 0) {
                    b.set(static_cast<u32>(lo)), b.set('-'), b.add(set2);
                    continue;
                }
                if (hi < lo) {
                    fail(at, "invalid range " + String(s.substr(at, i - at)), i - at);
                    return 0;
                }
                b.range(static_cast<u32>(lo), static_cast<u32>(hi));
                continue;
            }
            if (lo >= 0) b.set(static_cast<u32>(lo));
            else b.add(set);
        }
        ++i;
        b = fold(b);
        if (neg) b.invert();
        return add(mk(Node::Kind::Class, b, {}));
    }
    bool counted(i32& lo, i32& hi) {
        usize j = i + 1;
        auto number = [&](i32& v) {
            usize st = j;
            i64 n = 0;
            while (j < s.size() && s[j] >= '0' && s[j] <= '9') n = std::min<i64>(n * 10 + (s[j++] - '0'), 1 << 30);
            v = static_cast<i32>(n);
            return j > st;
        };
        if (!number(lo)) return false;
        hi = lo;
        if (j < s.size() && s[j] == ',') {
            ++j;
            if (!number(hi)) hi = -1;
        }
        if (j >= s.size() || s[j] != '}') return false;
        usize at = i;
        i = j + 1;
        if (hi >= 0 && hi < lo) fail(at, "numbers out of order in {} quantifier", i - at);
        else if (std::max(lo, hi) > max_count) fail(at, "repeat count too large (at most 1000)", i - at);
        return true;
    }
    bool quantifier_at() {
        if (i >= s.size()) return false;
        if (s[i] == '*' || s[i] == '+' || s[i] == '?') return true;
        if (s[i] != '{') return false;
        usize save = i;
        i32 lo, hi;
        bool q = counted(lo, hi);
        i = save;
        return q;
    }
    u32 depth = 0;
    u32 atom() {
        usize at = i;
        u8 c = static_cast<u8>(s[i]);
        if (c == '(') {
            ++i;
            i32 g = -1;
            if (i < s.size() && s[i] == '?') {
                if (i + 1 < s.size() && s[i + 1] == ':') i += 2;
                else if (i + 1 < s.size() && (s[i + 1] == '=' || s[i + 1] == '!'))
                    return fail(at, "lookahead is not supported", 3), 0;
                else if (i + 1 < s.size() && s[i + 1] == '<')
                    return fail(at, "lookbehind and named groups are not supported", 3), 0;
                else return fail(at, "invalid group", 2), 0;
            } else {
                g = ++groups;
            }
            if (++depth > 256) return fail(at, "groups nested deeper than 256", 1), 0;
            u32 inner = alt();
            --depth;
            if (failed) return 0;
            if (i >= s.size()) return fail(at, "missing ')'"), 0;
            ++i;
            Node n = mk(Node::Kind::Group, {}, {inner});
            n.group = g;
            return add(n);
        }
        if (c == '[') return klass();
        if (c == '.') {
            ++i;
            Bits b;
            b.invert();
            b.w[0] &= ~((1u << '\n') | (1u << '\r'));
            return add(mk(Node::Kind::Class, b, {}));
        }
        if (c == '^') return ++i, add(mk(Node::Kind::Bol, {}, {}));
        if (c == '$') return ++i, add(mk(Node::Kind::Eol, {}, {}));
        if (c == '\\') {
            ++i;
            Bits cls;
            i32 v = escape(cls, false);
            if (failed) return 0;
            if (v >= 0) cls = {}, cls.set(static_cast<u32>(v));
            return byte_class(cls);
        }
        if (quantifier_at()) return fail(at, "nothing to repeat"), 0;
        ++i;
        Bits b;
        b.set(c);
        if (c < 0xC0) return byte_class(b);
        Node cat = mk(Node::Kind::Cat, {}, {byte_class(b)});
        while (i < s.size() && (static_cast<u8>(s[i]) & 0xC0) == 0x80) {
            Bits t;
            t.set(static_cast<u8>(s[i++]));
            cat.kids.push_back(byte_class(t));
        }
        return add(cat);
    }
    u32 cat() {
        Node n = mk(Node::Kind::Cat, {}, {});
        while (!failed && i < s.size() && s[i] != '|' && s[i] != ')') {
            u32 a = atom();
            if (failed) return 0;
            Node::Kind k = nodes[a].kind;
            while (quantifier_at()) {
                usize qat = i;
                if (k == Node::Kind::Bol || k == Node::Kind::Eol || k == Node::Kind::Repeat)
                    return fail(qat, "nothing to repeat"), 0;
                i32 lo = 0, hi = -1;
                if (s[i] == '{') counted(lo, hi);
                else lo = s[i] == '+' ? 1 : 0, hi = s[i] == '?' ? 1 : -1, ++i;
                if (failed) return 0;
                Node r = mk(Node::Kind::Repeat, {}, {a});
                r.min = lo, r.max = hi;
                if (i < s.size() && s[i] == '?') r.greedy = false, ++i;
                a = add(r);
                k = Node::Kind::Repeat;
            }
            n.kids.push_back(a);
        }
        return add(n);
    }
    u32 alt() {
        Node n = mk(Node::Kind::Alt, {}, {cat()});
        while (!failed && i < s.size() && s[i] == '|') {
            ++i;
            n.kids.push_back(cat());
        }
        return n.kids.size() == 1 ? n.kids[0] : add(n);
    }
};

enum Op : u32 { OpClass, OpSplit, OpJump, OpSave, OpBol, OpEol, OpMatch, OpMark, OpCheck };
struct Inst {
    u32 op, a = 0, b = 0;
};
struct Nfa {
    const Vec<Node>& nodes;
    Vec<Inst> insts;
    Vec<Bits> classes;
    Vec<u32> region_of;
    Vec<u32> parent;
    u32 region = 0;
    bool reverse = false;
    bool too_big = false;

    u32 emit(Inst in) {
        if (insts.size() >= max_insts) too_big = true;
        insts.push_back(in);
        region_of.push_back(region);
        return static_cast<u32>(insts.size() - 1);
    }
    bool nullable(u32 n) const {
        const Node& x = nodes[n];
        switch (x.kind) {
            case Node::Kind::Class: return false;
            case Node::Kind::Cat:
                for (u32 k : x.kids)
                    if (!nullable(k)) return false;
                return true;
            case Node::Kind::Alt:
                for (u32 k : x.kids)
                    if (nullable(k)) return true;
                return false;
            case Node::Kind::Repeat: return x.min == 0 || nullable(x.kids[0]);
            case Node::Kind::Group: return nullable(x.kids[0]);
            default: return true;
        }
    }
    u32 klass(const Bits& b) {
        for (usize k = 0; k < classes.size(); ++k)
            if (classes[k].w == b.w) return static_cast<u32>(k);
        classes.push_back(b);
        return static_cast<u32>(classes.size() - 1);
    }
    void gen(u32 n) {
        if (too_big) return;
        const Node& x = nodes[n];
        u32 next_pc = 0;
        switch (x.kind) {
            case Node::Kind::Empty: return;
            case Node::Kind::Class: {
                u32 k = klass(x.cls);
                u32 pc = emit({OpClass, k});
                insts[pc].b = pc + 1;
                return;
            }
            case Node::Kind::Cat:
                for (usize k = 0; k < x.kids.size(); ++k) gen(x.kids[reverse ? x.kids.size() - 1 - k : k]);
                return;
            case Node::Kind::Alt: {
                Vec<u32> jumps;
                for (usize k = 0; k < x.kids.size(); ++k) {
                    u32 split = 0;
                    if (k + 1 < x.kids.size()) split = emit({OpSplit});
                    gen(x.kids[k]);
                    if (k + 1 < x.kids.size()) {
                        jumps.push_back(emit({OpJump}));
                        insts[split].a = split + 1, insts[split].b = static_cast<u32>(insts.size());
                    }
                }
                for (u32 j : jumps) insts[j].a = static_cast<u32>(insts.size());
                return;
            }
            case Node::Kind::Group:
                if (x.group >= 0 && !reverse)
                    next_pc = emit({OpSave, static_cast<u32>(2 * x.group)}), insts[next_pc].b = next_pc + 1;
                gen(x.kids[0]);
                if (x.group >= 0 && !reverse)
                    next_pc = emit({OpSave, static_cast<u32>(2 * x.group + 1)}), insts[next_pc].b = next_pc + 1;
                return;
            case Node::Kind::Bol:
            case Node::Kind::Eol:
                next_pc = emit({(x.kind == Node::Kind::Bol) != reverse ? OpBol : OpEol});
                insts[next_pc].a = next_pc + 1;
                return;
            case Node::Kind::Repeat: {
                for (i32 k = 0; k < x.min && !too_big; ++k) gen(x.kids[0]);
                auto split_to = [&](u32 split, u32 body, u32 out) {
                    insts[split].a = x.greedy ? body : out, insts[split].b = x.greedy ? out : body;
                };
                bool check = !reverse && nullable(x.kids[0]);
                auto iteration = [&] {
                    if (!check) return gen(x.kids[0]);
                    u32 id = static_cast<u32>(parent.size());
                    parent.push_back(region);
                    region = id + 1;
                    u32 mark = emit({OpMark, id});
                    insts[mark].b = mark + 1;
                    gen(x.kids[0]);
                    u32 chk = emit({OpCheck, id});
                    insts[chk].b = chk + 1;
                    region = parent[id];
                };
                if (x.max < 0) {
                    u32 l = emit({OpSplit});
                    iteration();
                    u32 j = emit({OpJump, l});
                    split_to(l, l + 1, j + 1);
                    return;
                }
                Vec<u32> splits;
                for (i32 k = x.min; k < x.max && !too_big; ++k) {
                    splits.push_back(emit({OpSplit}));
                    iteration();
                }
                for (u32 sp : splits) split_to(sp, sp + 1, static_cast<u32>(insts.size()));
                return;
            }
        }
    }
};

struct Dfa {
    enum class Kind : u8 { Full, First, Back };
    struct State {
        Vec<u32> leaves;
        bool bol;
        bool accept = false;
        bool accept_end = false;
        Array<i32, 256> next{};
    };
    const Nfa& nfa;
    usize limit = max_states;
    Vec<State> states;
    OrderedMap<Pair<Vec<u32>, bool>, i32> index;
    i32 start_bol = -1, start_mid = -1;
    Array<u8, 256> rep{};
    Kind kind;
    bool too_big = false;
    bool any_bol = false;
    bool memo = false;
    bool one_pass = false;
    String literal;
    Vec<Vec<u32>> old;
    Vec<Array<bool, 256>> begins;

    Vec<u32> closure(const Vec<u32>& pcs, bool bol, bool at_end) const {
        Vec<u32> leaves;
        Vec<u8> seen(nfa.insts.size());
        Vec<Pair<u32, u64>> seen_fresh;
        auto leaf = [&](u32 pc) {
            if (seen_fresh.empty() || std::find(leaves.begin(), leaves.end(), pc) == leaves.end())
                leaves.push_back(pc);
        };
        Vec<Pair<u32, u64>> stack;
        for (usize k = pcs.size(); k-- > 0;) stack.push_back({pcs[k], 0});
        while (!stack.empty()) {
            Pair<u32, u64> item = stack.back();
            stack.pop_back();
            auto [pc, fresh] = item;
            if (fresh ? std::find(seen_fresh.begin(), seen_fresh.end(), item) != seen_fresh.end() : seen[pc]) continue;
            if (fresh) seen_fresh.push_back(item);
            else seen[pc] = 1;
            const Inst& in = nfa.insts[pc];
            switch (in.op) {
                case OpSplit: stack.push_back({in.b, fresh}), stack.push_back({in.a, fresh}); break;
                case OpJump: stack.push_back({in.a, fresh}); break;
                case OpSave: stack.push_back({in.b, fresh}); break;
                case OpMark: stack.push_back({in.b, fresh | 1ull << in.a}); break;
                case OpCheck:
                    if (!(fresh >> in.a & 1)) stack.push_back({in.b, fresh});
                    break;
                case OpBol:
                    if (bol) stack.push_back({in.a, fresh});
                    break;
                case OpEol:
                    if (at_end) stack.push_back({in.a, fresh});
                    else leaf(pc);
                    break;
                default:
                    leaf(pc);
                    if (in.op == OpMatch && kind == Kind::First) return leaves;
            }
        }
        return leaves;
    }
    i32 state(Vec<u32> leaves, bool bol) {
        bol &= any_bol;
        if (leaves.empty()) return -1;
        if (kind != Kind::First) {
            std::sort(leaves.begin(), leaves.end());
            leaves.erase(std::unique(leaves.begin(), leaves.end()), leaves.end());
        }
        auto key = std::make_pair(leaves, bol);
        auto it = index.find(key);
        if (it != index.end()) return it->second;
        if (states.size() >= limit) {
            too_big = true;
            return -1;
        }
        i32 id = static_cast<i32>(states.size());
        index.emplace(key, id);
        State st{leaves, bol};
        for (u32 pc : leaves) {
            if (nfa.insts[pc].op == OpMatch) st.accept = st.accept_end = true;
            if (nfa.insts[pc].op == OpEol) {
                for (u32 l : closure({nfa.insts[pc].a}, bol, true))
                    if (nfa.insts[l].op == OpMatch) st.accept_end = true;
            }
        }
        states.push_back(st);
        return id;
    }
    void build(u32 start) {
        for (u32 c = 1; c < 256; ++c) {
            rep[c] = static_cast<u8>(c);
            bool same = true;
            for (const Bits& b : nfa.classes) same &= b.has(c) == b.has(c - 1);
            if (same) rep[c] = rep[c - 1];
        }
        start_bol = state(closure({start}, true, false), true);
        start_mid = state(closure({start}, false, false), false);
        OrderedMap<Vec<u32>, i32> targets;
        for (usize k = 0; k < states.size() && !too_big; ++k) {
            for (u32 c = 0; c < 256; ++c) {
                if (rep[c] != c) {
                    states[k].next[c] = states[k].next[rep[c]];
                    continue;
                }
                Vec<u32> pcs;
                for (u32 pc : states[k].leaves) {
                    const Inst& in = nfa.insts[pc];
                    if (in.op == OpMatch && kind == Kind::First) break;
                    if (in.op == OpClass && nfa.classes[in.a].has(c)) pcs.push_back(in.b);
                }
                auto [it, fresh] = targets.try_emplace(pcs, -1);
                if (fresh) it->second = state(closure(pcs, false, false), false);
                states[k].next[c] = it->second;
            }
        }
    }
    bool find_begins(u32 loop_class) {
        old.assign(states.size(), {}), begins.assign(states.size(), {});
        Vec<u8> known(states.size());
        Vec<i32> work;
        for (i32 k : {start_bol, start_mid})
            if (k >= 0 && !known[static_cast<usize>(k)]) known[static_cast<usize>(k)] = 1, work.push_back(k);
        while (!work.empty()) {
            usize k = static_cast<usize>(work.back());
            work.pop_back();
            for (u32 c = 0; c < 256; ++c) {
                if (rep[c] != c) {
                    begins[k][c] = begins[k][rep[c]];
                    continue;
                }
                i32 to = states[k].next[c];
                if (to < 0) continue;
                Vec<u32> from_old, from_new;
                for (u32 pc : states[k].leaves) {
                    const Inst& in = nfa.insts[pc];
                    if (in.op == OpMatch) break;
                    if (in.op != OpClass || pc == loop_class || !nfa.classes[in.a].has(c)) continue;
                    bool is_old = std::find(old[k].begin(), old[k].end(), pc) != old[k].end();
                    (is_old ? from_old : from_new).push_back(in.b);
                }
                Vec<u32> now = closure(from_old, false, false);
                if (now.empty()) {
                    now = closure(from_new, false, false);
                    begins[k][c] = !now.empty();
                } else if (nfa.insts[now.back()].op != OpMatch) {
                    for (u32 pc : closure(from_new, false, false))
                        if (std::find(now.begin(), now.end(), pc) == now.end()) return false;
                }
                std::sort(now.begin(), now.end());
                usize t = static_cast<usize>(to);
                if (!known[t]) known[t] = 1, old[t] = now, work.push_back(to);
                else if (old[t] != now) return false;
            }
        }
        return one_pass = true;
    }
    String begin_of(usize k) const {
        for (u32 pc : states[k].leaves) {
            u32 op = nfa.insts[pc].op;
            if (op == OpEol) {
                bool ends = false;
                for (u32 l : closure({nfa.insts[pc].a}, states[k].bol, true)) ends |= nfa.insts[l].op == OpMatch;
                if (!ends) continue;
            } else if (op != OpMatch) continue;
            return std::find(old[k].begin(), old[k].end(), pc) != old[k].end() ? "b" : "p";
        }
        return "p";
    }
    Vec<u8> endless() const {
        Vec<u8> on(states.size(), 1), entered(states.size());
        for (bool changed = true; changed;) {
            changed = false;
            for (usize k = states.size(); k-- > 0;) {
                if (!on[k]) continue;
                bool any = false;
                for (i32 to : states[k].next) any |= to >= 0 && on[static_cast<usize>(to)];
                if (!any) on[k] = 0, changed = true;
            }
            std::fill(entered.begin(), entered.end(), u8(0));
            for (usize k = 0; k < states.size(); ++k)
                for (i32 to : states[k].next)
                    if (on[k] && to >= 0) entered[static_cast<usize>(to)] = 1;
            for (usize k = 0; k < states.size(); ++k)
                if (on[k] && !entered[k]) on[k] = 0, changed = true;
        }
        return on;
    }
    struct Range { u32 lo, hi; };
    static String test(Range r) {
        if (r.lo == r.hi) return "c == " + std::to_string(r.lo) + "u";
        if (r.lo == 0) return "c <= " + std::to_string(r.hi) + "u";
        if (r.hi == 255) return "c >= " + std::to_string(r.lo) + "u";
        return "c - " + std::to_string(r.lo) + "u <= " + std::to_string(r.hi - r.lo) + "u";
    }
    template <class Go>
    static String tests(const Array<i32, 256>& next, Vec<Bits>& sets, Go go) {
        struct Target {
            i32 to;
            Vec<Range> ranges;
            Bits bytes;
        };
        Vec<Target> targets;
        for (u32 lo = 0; lo < 256;) {
            u32 hi = lo;
            while (hi + 1 < 256 && next[hi + 1] == next[lo]) ++hi;
            usize t = 0;
            while (t < targets.size() && targets[t].to != next[lo]) ++t;
            if (t == targets.size()) targets.push_back({next[lo], {}, {}});
            targets[t].ranges.push_back({lo, hi}), targets[t].bytes.range(lo, hi);
            lo = hi + 1;
        }
        usize rest = 0;
        for (usize t = 1; t < targets.size(); ++t)
            if (targets[t].ranges.size() > targets[rest].ranges.size()) rest = t;
        String c;
        for (usize t = 0; t < targets.size(); ++t) {
            if (t == rest) continue;
            const Target& x = targets[t];
            String cond;
            if (x.ranges.size() < 3) {
                for (Range r : x.ranges) cond += (cond.empty() ? "" : " || ") + test(r);
            } else {
                usize k = 0;
                while (k < sets.size() && sets[k].w != x.bytes.w) ++k;
                if (k == sets.size()) sets.push_back(x.bytes);
                cond = "in" + std::to_string(k / 8) + "[c] & " + std::to_string(1u << (k % 8)) + "u";
            }
            c += "if (" + cond + ") { " + go(x.to) + "} ";
        }
        return c + go(targets[rest].to);
    }
    static bool terminal(const State& st) { return st.accept && st.leaves.size() == 1; }
    String signature() const {
        String params = kind == Kind::Full ? "const unsigned char* e"
            : kind == Kind::First          ? (memo ? "const unsigned char* e, bool bol, re::Dead& dead"
                                                         : "const unsigned char* e, bool bol")
                                           : "const unsigned char* lo, bool bol, bool z";
        return "[](const unsigned char* p, " + params + ") noexcept -> "
            + (one_pass ? "re::Hit { " : "const unsigned char* { ");
    }
    String table() const {
        auto list = [](auto&& items, auto&& item) {
            String l;
            for (const auto& x : items) l += std::to_string(item(x)) + ",";
            return l;
        };
        Vec<u32> cls(256), reps;
        for (u32 c = 0; c < 256; ++c) {
            if (rep[c] == c) reps.push_back(c);
            cls[c] = static_cast<u32>(reps.size() - 1);
        }
        Vec<i32> next;
        for (const State& st : states)
            for (u32 r : reps) next.push_back(st.next[r]);
        bool full = kind == Kind::Full;
        Vec<u32> skips(states.size());
        bool any_skip = false;
        Vec<u8> loops = memo ? endless() : Vec<u8>(states.size());
        for (usize k = 0; k < states.size() && kind == Kind::First; ++k) {
            const State& st = states[k];
            if (st.accept || terminal(st)) continue;
            u32 n = 0, w = 0;
            for (u32 b = 0; b < 256 && n <= 3; ++b)
                if (st.next[b] != static_cast<i32>(k) && ++n <= 3) w |= b << (8 * n);
            if (n < 1 || n > 3) continue;
            if (n == 2) w |= (w >> 16 & 255) << 24;
            skips[k] = w | n;
            any_skip = true;
        }
        String c = signature() + "static const unsigned char cls[] = {" + list(cls, [](u32 x) { return x; })
            + "}; static const short next[] = {" + list(next, [](i32 x) { return x; })
            + "}; static const unsigned char flags[] = {" + list(states, [&](const State& st) {
                       if (full) return st.accept_end ? 2 : 0;
                       return (st.accept ? 1 : 0) | (st.accept_end ? 2 : 0) | (terminal(st) ? 4 : 0)
                           | (loops[static_cast<usize>(&st - states.data())] ? 16 : 0)
                           | (skips[static_cast<usize>(&st - states.data())] ? 8 : 0);
                   });
        if (any_skip) c += "}; static const unsigned skips[] = {" + list(skips, [](u32 x) { return x; });
        c += "}; return re::table_dfa<" + String(kind == Kind::Back ? "true" : "false") + ">(cls, next, flags, "
            + std::to_string(reps.size()) + "u, " + std::to_string(start_bol) + ", " + std::to_string(start_mid)
            + ", p, ";
        if (kind == Kind::Full) return c + "e, true, true); }";
        if (kind == Kind::First)
            return c + "e, bol, true" + (any_skip ? ", skips" : memo ? ", nullptr" : "") + (memo ? ", &dead" : "")
                + "); }";
        return c + "lo, bol, z); }";
    }
    String code() const {
        bool back = kind == Kind::Back, full = kind == Kind::Full;
        if (states.size() > max_coded_states) return table();
        bool uses_m = false;
        for (const State& st : states) uses_m |= !full && st.accept && !terminal(st);
        String none = one_pass ? uses_m ? "re::Hit{b, m}" : "re::Hit{}" : uses_m ? "m" : "nullptr";
        Vec<u8> loops = memo ? endless() : Vec<u8>(states.size()), scanned = loops;
        for (bool changed = memo; changed;) {
            changed = false;
            for (usize k = 0; k < states.size(); ++k)
                for (i32 to : states[k].next)
                    if (scanned[k] && to >= 0 && !scanned[static_cast<usize>(to)])
                        scanned[static_cast<usize>(to)] = 1, changed = true;
        }
        bool reports = false;
        String c = signature();
        if (uses_m) c += "const unsigned char* m = nullptr; ";
        if (one_pass) c += "const unsigned char* b = p; (void)b; ";
        auto hopeless = [&](i32 k) {
            const State& st = states[static_cast<usize>(k)];
            if (st.accept || st.accept_end) return false;
            for (i32 to : st.next)
                if (to != k) return false;
            return true;
        };
        if (memo) c += "const unsigned char* from = p; (void)from; ";
        auto go = [&](i32 to) {
            if (to < 0) return reports ? String("goto fail; ") : "return " + none + "; ";
            return String(to & 1 ? "b = p - 1; " : "") + "goto s" + std::to_string(to >> 1) + "; ";
        };
        auto start = [&](i32 k) { return go(k < 0 || hopeless(k) ? -1 : 2 * k); };
        if (!full && start_mid != start_bol) c += "if (!bol) " + start(start_mid);
        c += start(start_bol);
        auto edge = [&](usize k, u32 b) {
            i32 to = states[k].next[b];
            return to < 0 || hopeless(to) ? -1 : 2 * to + (one_pass && begins[k][b]);
        };
        Vec<Bits> sets;
        String body;
        for (usize k = 0; k < states.size(); ++k) {
            const State& st = states[k];
            String& c = body;
            c += "s" + std::to_string(k) + ": ";
            reports = scanned[k];
            String begin = one_pass ? begin_of(k) : String();
            auto at = [&](const String& end) { return one_pass ? "re::Hit{" + begin + ", " + end + "}" : end; };
            if (!full && terminal(st)) {
                c += "return " + at("p") + "; ";
                continue;
            }
            u32 leaves = 0, last = 0;
            Vec<Range> exits;
            for (u32 b = 0; b < 256; ++b) {
                if (st.next[b] == static_cast<i32>(k) && !(one_pass && begins[k][b])) continue;
                ++leaves, last = b;
                if (!exits.empty() && exits.back().hi + 1 == b) exits.back().hi = b;
                else exits.push_back({b, b});
            }
            bool scan = kind == Kind::First && !memo;
            if (!full && st.accept) {
                if (one_pass && begin == "p") c += "b = p; ";
                if (scan && leaves == 1) c += "p = re::run_to(p, e, " + std::to_string(last) + "); ";
                c += "m = p; ";
            }
            String at_end = st.accept ? at("p") : !st.accept_end ? none : back ? "z ? p : " + none : at("p");
            String ends = at_end == none ? go(-1) : "return " + at_end + "; ";
            c += String("if (p == ") + (back ? "lo" : "e") + ") { " + ends + "} ";
            if (loops[k] && !st.accept)
                c += String(uses_m ? "if (dead.bits && !m && " : "if (dead.bits && ") + "dead.seen(" + std::to_string(k)
                    + "u, p)) return nullptr; ";
            bool searching = static_cast<i32>(k) == start_mid && !st.accept_end;
            if (scan && searching && literal.size() > 1) {
                i32 to = start_mid;
                String bytes;
                for (char ch : literal) {
                    to = states[static_cast<usize>(to)].next[static_cast<u8>(ch)];
                    bytes += (bytes.empty() ? "" : ",")
                        + String("char(") + std::to_string(static_cast<int>(static_cast<unsigned char>(ch))) + ")";
                }
                c += "{ static const char lit[] = {" + bytes
                    + "}; if (!(p = re::skip_lit(p, e, lit, sizeof lit))) return " + none + "; } "
                    + (one_pass ? "b = p; " : "") + "p += " + std::to_string(literal.size()) + "; goto s"
                    + std::to_string(to) + "; ";
                continue;
            }
            if (kind == Kind::First && !st.accept) {
                String set;
                for (Range r : exits)
                    for (u32 b = r.lo; b <= r.hi && leaves <= 3; ++b)
                        set += (set.empty() ? "" : ", ") + std::to_string(b);
                if (leaves == 2) set += ", " + std::to_string(last);
                if (leaves >= 1 && leaves <= 3) {
                    c += String(memo ? "if (!dead.bits) { " : "")
                         + (leaves == 1 ? "if (!(p = re::skip_to(p, e, " : "if (!(p = re::skip_to_any(p, e, ") + set
                         + "))) { p = e; " + ends + "} " + (memo ? "} " : "");
                }
            }
            Array<i32, 256> edges;
            for (u32 b = 0; b < 256; ++b) edges[b] = edge(k, b);
            bool reads = std::any_of(edges.begin(), edges.end(), [&](i32 to) { return to != edges[0]; });
            c += String(reads ? "{ unsigned c = *" : "{ ") + (back ? "--p; " : "p++; ") + tests(edges, sets, go) + "} ";
        }
        for (usize t = 0; t < sets.size(); t += 8) {
            c.insert(c.find("{ ") + 2, [&] {
                String l = "static const unsigned char in" + std::to_string(t / 8) + "[] = {";
                for (u32 b = 0; b < 256; ++b) {
                    u32 v = 0;
                    for (usize j = t; j < sets.size() && j < t + 8; ++j)
                        v |= static_cast<u32>(sets[j].has(b)) << (j - t);
                    l += std::to_string(v) + ",";
                }
                return l + "}; ";
            }());
        }
        if (std::find(scanned.begin(), scanned.end(), 1) != scanned.end())
            body += "fail: dead.failed(from, p); return " + none + "; ";
        return c + body + "}";
    }
};

String literal_prefix(const Nfa& nfa) {
    Dfa d{.nfa = nfa, .kind = Dfa::Kind::First};
    String lit;
    for (Vec<u32> at = d.closure({0}, false, false); at.size() == 1 && lit.size() < 64;) {
        const Inst& in = nfa.insts[at[0]];
        if (in.op != OpClass) break;
        u32 n = 0, byte = 0;
        for (u32 b = 0; b < 256; ++b)
            if (nfa.classes[in.a].has(b)) ++n, byte = b;
        if (n != 1) break;
        lit += static_cast<char>(byte);
        at = d.closure({in.b}, false, false);
    }
    return lit;
}

constexpr u32 any_width = 1u << 30;
u32 max_width(const Vec<Node>& nodes, u32 n) {
    const Node& x = nodes[n];
    u64 w = 0;
    switch (x.kind) {
        case Node::Kind::Class: return 1;
        case Node::Kind::Cat:
            for (u32 k : x.kids) w = std::min<u64>(w + max_width(nodes, k), any_width);
            break;
        case Node::Kind::Alt:
            for (u32 k : x.kids) w = std::max<u64>(w, max_width(nodes, k));
            break;
        case Node::Kind::Repeat:
            if (x.max < 0) return max_width(nodes, x.kids[0]) ? any_width : 0;
            w = u64(max_width(nodes, x.kids[0])) * u64(x.max);
            break;
        case Node::Kind::Group: return max_width(nodes, x.kids[0]);
        default: break;
    }
    return static_cast<u32>(std::min<u64>(w, any_width));
}
void flatten(const Vec<Node>& nodes, u32 n, Vec<u32>& out) {
    const Node& x = nodes[n];
    if (x.kind == Node::Kind::Cat || x.kind == Node::Kind::Group)
        for (u32 k : x.kids) flatten(nodes, k, out);
    else out.push_back(n);
}
struct Needed {
    String lit;
    u32 before = 0;
};
Needed needed_literal(const Vec<Node>& nodes, u32 root) {
    Vec<u32> seq;
    flatten(nodes, root, seq);
    Needed best, cur;
    u64 w = 0;
    for (u32 n : seq) {
        if (w >= any_width) break;
        const Node& x = nodes[n];
        u32 count = 0, byte = 0;
        if (x.kind == Node::Kind::Class)
            for (u32 b = 0; b < 256 && count < 2; ++b)
                if (x.cls.has(b)) ++count, byte = b;
        if (count != 1 || cur.lit.size() == 64) {
            if (cur.lit.size() > best.lit.size()) best = cur;
            cur.lit.clear();
        }
        if (count == 1) {
            if (cur.lit.empty()) cur.before = static_cast<u32>(w);
            cur.lit += static_cast<char>(byte);
        }
        w = std::min<u64>(w + max_width(nodes, n), any_width);
    }
    return cur.lit.size() > best.lit.size() ? cur : best;
}

String cond(const Bits& b) {
    String e;
    for (u32 lo = 0; lo < 256;) {
        if (!b.has(lo)) {
            ++lo;
            continue;
        }
        u32 hi = lo;
        while (hi + 1 < 256 && b.has(hi + 1)) ++hi;
        if (!e.empty()) e += " || ";
        if (lo == hi) e += "c == " + std::to_string(lo) + "u";
        else if (lo == 0) e += "c <= " + std::to_string(hi) + "u";
        else if (hi == 255) e += "c >= " + std::to_string(lo) + "u";
        else e += "c - " + std::to_string(lo) + "u <= " + std::to_string(hi - lo) + "u";
        lo = hi + 1;
    }
    return e.empty() ? String("false") : e;
}

bool reads_first(const Nfa& nfa, u32 pc0, Bits& first) {
    Vec<u8> seen(nfa.insts.size());
    Vec<u32> stack{pc0};
    while (!stack.empty()) {
        u32 pc = stack.back();
        stack.pop_back();
        if (seen[pc]) continue;
        seen[pc] = 1;
        const Inst& x = nfa.insts[pc];
        switch (x.op) {
            case OpClass: first.add(nfa.classes[x.a]); break;
            case OpSplit: stack.push_back(x.a), stack.push_back(x.b); break;
            case OpJump: stack.push_back(x.a); break;
            case OpSave: stack.push_back(x.b); break;
            default: return false;
        }
    }
    return true;
}

String backtracker(const Nfa& nfa, u32 marks, u32& memo) {
    auto label = [](u32 pc) { return "i" + std::to_string(pc); };
    auto go = [&](u32 pc, u32 next) { return next == pc + 1 ? String() : "goto " + label(next) + "; "; };
    usize n = nfa.insts.size();
    Vec<u8> plain(n), skipped(n), resumed(n);
    for (u32 pc = 0; pc + 3 < n; ++pc) {
        const Inst& x = nfa.insts[pc];
        if (x.op != OpSplit) continue;
        const Inst &body = nfa.insts[pc + 1], &back = nfa.insts[pc + 2];
        u32 out = x.a == pc + 1 ? x.b : x.a;
        if (body.op != OpClass || body.b != pc + 2 || back.op != OpJump || back.a != pc || out != pc + 3) continue;
        Bits next;
        if (!reads_first(nfa, out, next)) continue;
        bool disjoint = true;
        for (usize w = 0; w < 8; ++w) disjoint &= !(next.w[w] & nfa.classes[body.a].w[w]);
        if (disjoint) plain[pc] = skipped[pc + 1] = skipped[pc + 2] = 1;
    }
    for (u32 pc = 0; pc < n; ++pc)
        if (nfa.insts[pc].op == OpSplit && !plain[pc]) resumed[nfa.insts[pc].b] = 1;
    String c =
        "[](re::Bt& t) noexcept -> bool { const unsigned char* p = t.s; unsigned pc = 0; goto i0; "
        "fail: if (!t.pop(pc, p)) return false; switch (pc) { ";
    for (usize k = 0; k < n; ++k)
        if (resumed[k]) c += "case " + std::to_string(k) + "u: goto " + label(static_cast<u32>(k)) + "; ";
    c += "default: return false; } ";
    auto slot = [&](u32 region) { return std::to_string(marks + region) + "u"; };
    memo = 0;
    for (u32 pc = 0; pc < n; ++pc) {
        const Inst& x = nfa.insts[pc];
        if (skipped[pc]) continue;
        c += label(pc) + ": ";
        if (plain[pc]) {
            c += "while (p != t.m) { unsigned c = *p; if (!(" + cond(nfa.classes[nfa.insts[pc + 1].a])
                + ")) break; ++p; } " + go(pc, pc + 3);
            continue;
        }
        switch (x.op) {
            case OpClass:
                if (cond(nfa.classes[x.a]) == "false") c += "goto fail; ";
                else
                    c += "if (p == t.m) goto fail; { unsigned c = *p; if (!(" + cond(nfa.classes[x.a])
                        + ")) goto fail; } ++p; " + go(pc, x.b);
                break;
            case OpSplit: {
                String entry = std::to_string(memo++) + "u";
                for (u32 r = nfa.region_of[pc]; r; r = nfa.parent[r - 1], ++memo)
                    entry += " + (p - t.b == t.caps[" + slot(r - 1) + "])";
                c += "if (t.seen(" + entry + ", p)) goto fail; t.alt(" + std::to_string(x.b) + "u, p); " + go(pc, x.a);
                break;
            }
            case OpJump: c += go(pc, x.a); break;
            case OpSave:
                if (x.a > 1) c += "t.save(" + std::to_string(x.a) + "u, p); ";
                c += go(pc, x.b);
                break;
            case OpBol: c += "if (p != t.b) goto fail; " + go(pc, x.a); break;
            case OpEol: c += "if (p != t.e) goto fail; " + go(pc, x.a); break;
            case OpMark: c += "t.save(" + slot(x.a) + ", p); " + go(pc, x.b); break;
            case OpCheck: c += "if (p - t.b == t.caps[" + slot(x.a) + "]) goto fail; " + go(pc, x.b); break;
            default: c += "if (p != t.m) goto fail; return true; ";
        }
    }
    return c + "}";
}

String reserved_names(StringView code) {
    static constexpr StringView keep[] = {"bool", "break", "case", "char", "const", "default", "false", "goto", "if",
                                          "long", "noexcept", "nullptr", "re", "return", "short", "sizeof", "static",
                                          "switch", "true", "unsigned", "void", "while"};
    auto word = [](char x) {
        return (x >= 'a' && x <= 'z') || (x >= 'A' && x <= 'Z') || (x >= '0' && x <= '9') || x == '_';
    };
    String out;
    out.reserve(code.size() + code.size() / 4);
    for (usize i = 0; i < code.size();) {
        if (!word(code[i])) {
            out += code[i++];
            continue;
        }
        usize j = i;
        while (j < code.size() && word(code[j])) ++j;
        StringView w = code.substr(i, j - i);
        bool number = w[0] >= '0' && w[0] <= '9', scoped = i >= 2 && code[i - 1] == ':' && code[i - 2] == ':';
        if (!number && !scoped && std::find(std::begin(keep), std::end(keep), w) == std::end(keep)) out += "__re_";
        out += w;
        i = j;
    }
    return out;
}

void literal(const LiteralIn& in, Out& out) {
    for (const LiteralIn::Part& p : in.parts)
        if (p.hole) {
            out.error(p.begin, "a regex literal takes no holes (the pattern is compiled while building)");
            return;
        }
    Parser ps{in.text, out};
    if (in.text.starts_with("(?i)")) ps.icase = true, ps.i = 4;
    u32 root = ps.alt();
    if (!ps.failed && ps.i < in.text.size()) ps.fail(ps.i, "unmatched ')'");
    if (ps.failed) return;
    Nfa nfa{ps.nodes};
    u32 s0 = nfa.emit({OpSave, 0});
    nfa.insts[s0].b = 1;
    nfa.gen(root);
    u32 s1 = nfa.emit({OpSave, 1});
    nfa.insts[s1].b = s1 + 1;
    nfa.emit({OpMatch});
    if (nfa.too_big) {
        out.error(
            0, "pattern too large (more than 20000 NFA instructions; lower the repeat counts)",
            static_cast<u32>(in.text.size())
        );
        return;
    }
    if (nfa.parent.size() > 64) {
        out.error(
            0, "pattern too complex: more than 64 optional repeats that can match the empty string",
            static_cast<u32>(in.text.size())
        );
        return;
    }
    Nfa any = nfa, rev{.nodes = ps.nodes, .reverse = true};
    rev.gen(root);
    rev.emit({OpMatch});
    u32 loop = any.emit({OpSplit, 0, static_cast<u32>(any.insts.size() + 1)});
    Bits all;
    all.invert();
    any.emit({OpClass, any.klass(all), loop});
    Dfa back{.nfa = rev, .kind = Dfa::Kind::Back};
    back.build(0);
    Dfa first{.nfa = any, .limit = std::min(max_states, 4 * back.states.size() + 256), .kind = Dfa::Kind::First};
    if (!back.too_big) first.build(loop);
    u32 groups = static_cast<u32>(ps.groups + 1), memo = 0;
    String caps = backtracker(nfa, 2 * groups, memo);
    String code = "re::make<" + std::to_string(groups) + "UL, " + std::to_string(2 * groups + nfa.parent.size())
        + "UL, " + std::to_string(memo) + "UL, ";
    if (!back.too_big && !first.too_big) {
        bool has_bol = false;
        for (const Inst& in : nfa.insts) has_bol |= in.op == OpBol;
        if (!has_bol) first.literal = literal_prefix(nfa);
        bool one = first.states.size() <= max_coded_states && first.find_begins(static_cast<u32>(any.insts.size() - 1));
        code += String(one ? "2" : "1") + ">(" + back.code() + ", " + first.code() + ", ";
    } else {
        Dfa full{.nfa = nfa, .kind = Dfa::Kind::Full}, anchored{.nfa = nfa, .kind = Dfa::Kind::First, .memo = true};
        full.build(0);
        if (!full.too_big) anchored.build(0);
        if (full.too_big || anchored.too_big) {
            out.error(0, "pattern too complex: its DFA needs more than 3000 states", static_cast<u32>(in.text.size()));
            return;
        }
        String mode = "0", lambdas = full.code() + ", " + anchored.code() + ", ";
        caps += ", " + std::to_string(anchored.states.size()) + "u";
        Bits first_bytes;
        u32 nb = 0;
        String set;
        if (reads_first(nfa, 0, first_bytes))
            for (u32 b = 0; b < 256; ++b)
                if (first_bytes.has(b)) set += ", " + std::to_string(b) + "u", ++nb;
        if (nb >= 1 && nb <= 3) {
            if (nb == 2) set += set.substr(set.rfind(','));
            caps += ", " + std::to_string(nb) + "u" + set;
        } else if (Needed need = needed_literal(ps.nodes, root); !need.lit.empty()) {
            mode = "3";
            caps += ", 0u, 0u, 0u, 0u, \"";
            for (char ch : need.lit) {
                u32 c = static_cast<u8>(ch);
                caps += "\\" + std::to_string(c >> 6) + std::to_string(c >> 3 & 7) + std::to_string(c & 7);
            }
            caps += "\", " + std::to_string(need.lit.size()) + "u, " + std::to_string(need.before) + "u";
        }
        code += mode + ">(" + lambdas;
    }
    code += caps + ")";
    out.code("(" + reserved_names(code) + ")", 0);
}

}

FTLC_PLUGIN(
    {.name = "re", .support = Ftl::Plugins::Re::support, .literals = {"re"},
     .literal = Ftl::Plugins::Re::literal}
);
