// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "plugin/load.h"
#include "plugin/plugin.h"

#include <charconv>
#include <cmath>

namespace Ftl::Plugins::Si {
using Ftl::Plugin::LiteralIn;
using Ftl::Plugin::Out;

// A quantity is a double in base units (m, kg, s, A, K, mol); its type carries the exponent of each.
inline constexpr const char* support = R"(namespace si {
template <int M, int Kg, int S, int A, int K, int Mol> struct Q {
    double v = 0;
    constexpr Q operator+() const { return *this; }
    constexpr Q operator-() const { return Q{-v}; }
    constexpr Q operator+(Q o) const { return Q{v + o.v}; }
    constexpr Q operator-(Q o) const { return Q{v - o.v}; }
    constexpr Q operator*(double k) const { return Q{v * k}; }
    constexpr Q operator/(double k) const { return Q{v / k}; }
    constexpr Q& operator+=(Q o) { return v += o.v, *this; }
    constexpr Q& operator-=(Q o) { return v -= o.v, *this; }
    constexpr Q& operator*=(double k) { return v *= k, *this; }
    constexpr Q& operator/=(double k) { return v /= k, *this; }
    constexpr bool operator==(const Q&) const = default;
    constexpr auto operator<=>(const Q&) const = default;
    constexpr double in(Q unit) const { return v / unit.v; }
};
template <int M, int Kg, int S, int A, int K, int Mol>
constexpr Q<M, Kg, S, A, K, Mol> operator*(double k, Q<M, Kg, S, A, K, Mol> q) { return {k * q.v}; }
template <int M, int Kg, int S, int A, int K, int Mol>
constexpr Q<-M, -Kg, -S, -A, -K, -Mol> operator/(double k, Q<M, Kg, S, A, K, Mol> q) { return {k / q.v}; }
template <int M, int Kg, int S, int A, int K, int Mol, int M2, int Kg2, int S2, int A2, int K2, int Mol2>
constexpr auto operator*(Q<M, Kg, S, A, K, Mol> a, Q<M2, Kg2, S2, A2, K2, Mol2> b) {
    if constexpr (M + M2 == 0 && Kg + Kg2 == 0 && S + S2 == 0 && A + A2 == 0 && K + K2 == 0 && Mol + Mol2 == 0)
        return a.v * b.v;
    else
        return Q<M + M2, Kg + Kg2, S + S2, A + A2, K + K2, Mol + Mol2>{a.v * b.v};
}
template <int M, int Kg, int S, int A, int K, int Mol, int M2, int Kg2, int S2, int A2, int K2, int Mol2>
constexpr auto operator/(Q<M, Kg, S, A, K, Mol> a, Q<M2, Kg2, S2, A2, K2, Mol2> b) {
    if constexpr (M == M2 && Kg == Kg2 && S == S2 && A == A2 && K == K2 && Mol == Mol2)
        return a.v / b.v;
    else
        return Q<M - M2, Kg - Kg2, S - S2, A - A2, K - K2, Mol - Mol2>{a.v / b.v};
}
using Length = Q<1, 0, 0, 0, 0, 0>;
using Mass = Q<0, 1, 0, 0, 0, 0>;
using Time = Q<0, 0, 1, 0, 0, 0>;
using Current = Q<0, 0, 0, 1, 0, 0>;
using Temperature = Q<0, 0, 0, 0, 1, 0>;
using Amount = Q<0, 0, 0, 0, 0, 1>;
using Area = Q<2, 0, 0, 0, 0, 0>;
using Volume = Q<3, 0, 0, 0, 0, 0>;
using Frequency = Q<0, 0, -1, 0, 0, 0>;
using Velocity = Q<1, 0, -1, 0, 0, 0>;
using Acceleration = Q<1, 0, -2, 0, 0, 0>;
using Momentum = Q<1, 1, -1, 0, 0, 0>;
using Force = Q<1, 1, -2, 0, 0, 0>;
using Pressure = Q<-1, 1, -2, 0, 0, 0>;
using Energy = Q<2, 1, -2, 0, 0, 0>;
using Power = Q<2, 1, -3, 0, 0, 0>;
using Charge = Q<0, 0, 1, 1, 0, 0>;
using Voltage = Q<2, 1, -3, -1, 0, 0>;
using Resistance = Q<2, 1, -3, -2, 0, 0>;
}
)";

using Dim = Array<int, 6>;  // the exponents of m, kg, s, A, K, mol
constexpr const char* base_units[] = {"m", "kg", "s", "A", "K", "mol"};

struct Unit {
    StringView name;
    f64 scale;  // in base units
    Dim d;
    bool prefixes = true;  // km, mA, GHz; not kh or Mft
};
// clang-format off
constexpr Unit units[] = {
    {"m",   1,               {1}},                {"g",   1e-3,              {0, 1}},
    {"s",   1,               {0, 0, 1}},          {"A",   1,                 {0, 0, 0, 1}},
    {"K",   1,               {0, 0, 0, 0, 1}},    {"mol", 1,                 {0, 0, 0, 0, 0, 1}},
    {"Hz",  1,               {0, 0, -1}},         {"N",   1,                 {1, 1, -2}},
    {"Pa",  1,               {-1, 1, -2}},        {"J",   1,                 {2, 1, -2}},
    {"W",   1,               {2, 1, -3}},         {"C",   1,                 {0, 0, 1, 1}},
    {"V",   1,               {2, 1, -3, -1}},     {"F",   1,                 {-2, -1, 4, 2}},
    {"ohm", 1,               {2, 1, -3, -2}},     {"H",   1,                 {2, 1, -2, -2}},
    {"T",   1,               {0, 1, -2, -1}},     {"Wh",  3600,              {2, 1, -2}},
    {"eV",  1.602176634e-19, {2, 1, -2}},         {"L",   1e-3,              {3}},
    {"bar", 1e5,             {-1, 1, -2}},        {"t",   1e3,               {0, 1}},
    {"min", 60,              {0, 0, 1}, false},   {"h",   3600,              {0, 0, 1}, false},
    {"day", 86400,           {0, 0, 1}, false},   {"in",  0.0254,            {1}, false},
    {"ft",  0.3048,          {1}, false},         {"mi",  1609.344,          {1}, false},
    {"nmi", 1852,            {1}, false},         {"kn",  1852.0 / 3600,     {1, 0, -1}, false},
    {"lb",  0.45359237,      {0, 1}, false},      {"psi", 6894.757293168361, {-1, 1, -2}, false},
    {"atm", 101325,          {-1, 1, -2}, false}, {"rad", 1,                 {}, false},
};
// clang-format on
struct Prefix {
    StringView name;
    f64 scale;
};
constexpr Prefix prefixes[] = {{"T", 1e12}, {"G", 1e9}, {"M", 1e6}, {"k", 1e3}, {"h", 1e2}, {"d", 1e-1},
                               {"c", 1e-2}, {"m", 1e-3}, {"u", 1e-6}, {"\xC2\xB5", 1e-6}, {"n", 1e-9}, {"p", 1e-12}};

// A name as written, a prefix and all: "km" is 1000 m, "min" a minute (a whole name before a prefixed one).
const Unit* find_unit(StringView n, f64& scale) {
    scale = 1;
    for (const Unit& u : units)
        if (n == u.name) return &u;
    for (const Prefix& p : prefixes)
        if (n.starts_with(p.name))
            for (const Unit& u : units)
                if (u.prefixes && n.substr(p.name.size()) == u.name) return scale = p.scale, &u;
    return nullptr;
}

usize distance(StringView a, StringView b) {
    Vec<usize> row(b.size() + 1);
    for (usize j = 0; j <= b.size(); ++j) row[j] = j;
    for (usize i = 1; i <= a.size(); ++i) {
        usize diag = row[0];
        row[0] = i;
        for (usize j = 1; j <= b.size(); ++j) {
            usize up = row[j];
            row[j] = std::min({row[j] + 1, row[j - 1] + 1, diag + (a[i - 1] != b[j - 1])});
            diag = up;
        }
    }
    return row[b.size()];
}
// The closest unit or prefixed SI unit: the name in other case ("l": 'L'), else one or two edits away.
String did_you_mean(StringView n) {
    usize best = std::min<usize>(n.size(), 3);
    String hit;
    auto consider = [&](const String& name) {
        bool same_letters = name.size() == n.size();
        for (usize k = 0; same_letters && k < n.size(); ++k) same_letters = (name[k] | 0x20) == (n[k] | 0x20);
        if (usize d = same_letters ? 0 : distance(n, name); d < best) best = d, hit = name;
    };
    for (const Unit& u : units) {
        consider(String(u.name));
        if (u.prefixes)
            for (const Prefix& p : prefixes)
                if (p.name.size() == 1) consider(String(p.name) + String(u.name));
    }
    return hit.empty() ? String() : "; did you mean '" + hit + "'?";
}
// Why a name is no unit: a prefix on one that takes none ("kh"), else the closest name.
String why_unknown(StringView n) {
    for (const Prefix& p : prefixes)
        for (const Unit& u : units)
            if (!u.prefixes && n.starts_with(p.name) && n.substr(p.name.size()) == u.name)
                return ": '" + String(u.name) + "' takes no prefix";
    return did_you_mean(n);
}

bool letter(char c) { return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || static_cast<u8>(c) >= 0x80; }
bool digit(char c) { return c >= '0' && c <= '9'; }
bool space(char c) { return c == ' ' || c == '\t' || c == '\n' || c == '\r'; }

// A dimension's exponent as computed, if an int holds it (nested exponents and products: no wrap to a plain number)
bool fits(i64 x) { return x >= INT32_MIN && x <= INT32_MAX; }

struct Parsed {
    f64 scale = 1;
    Dim d{};
};

// unit := factor (('*' | '.' | '/' | ' ') factor)*     factor := (name | '(' unit ')') ('^' '-'? digits | digits)?
struct Reader {
    StringView s;
    Out& out;
    u32 i;
    bool ok = true;

    char at() const { return i < s.size() ? s[i] : '\0'; }
    void skip_space() {
        while (space(at())) ++i;
    }
    void fail(u32 where, StringView msg, u32 len = 1) {
        if (ok) out.error(where, msg, len);
        ok = false;
    }
    Parsed factor() {
        skip_space();
        Parsed p;
        u32 b = i;
        if (at() == '(') {
            ++i;
            p = product();
            skip_space();
            if (ok && at() != ')') fail(b, "this '(' is not closed");
            ++i;
        } else {
            while (letter(at())) ++i;
            StringView n = s.substr(b, i - b);
            if (n.empty() && at() == '^') return fail(b, "'^' goes right after its unit: m^2"), p;
            if (n.empty()) return fail(b, "expected a unit such as m, kg, km/h or N*m"), p;
            f64 k;
            const Unit* u = find_unit(n, k);
            if (!u) return fail(b, "unknown unit '" + String(n) + "'" + why_unknown(n), static_cast<u32>(n.size())), p;
            p.scale = u->scale * k, p.d = u->d;
        }
        bool caret = at() == '^';  // m^2, s^-1; m2 is m^2 too
        u32 e_at = i + caret;
        if (!caret && !digit(at())) return p;
        i = e_at;
        bool neg = at() == '-';
        i += neg;
        int e = 0;
        u32 digits = i;
        while (digit(at())) e = std::min(e * 10 + (s[i++] - '0'), 100);
        if (i == digits) return fail(e_at, "expected a whole number after '^'"), p;
        if (e > 9) return fail(e_at, "an exponent is at most 9", i - e_at), p;
        if (neg) e = -e;
        p.scale = std::pow(p.scale, e);
        for (int& x : p.d) {
            if (!fits(i64(x) * e)) return fail(e_at, "this exponent puts a dimension out of range", i - e_at), p;
            x *= e;
        }
        return p;
    }
    Parsed product() {
        Parsed p = factor();
        while (ok) {
            skip_space();
            if (i >= s.size() || at() == ')') break;
            bool divide = at() == '/';
            u32 op = i;
            if (divide || at() == '*' || at() == '.') {
                ++i;
                skip_space();
                if (i >= s.size()) return fail(op, "expected a unit after this '" + String(1, s[op]) + "'"), p;
            }
            Parsed q = factor();
            p.scale = divide ? p.scale / q.scale : p.scale * q.scale;
            for (usize k = 0; k < 6; ++k) {
                i64 x = i64(p.d[k]) + (divide ? -i64(q.d[k]) : i64(q.d[k]));
                if (!fits(x)) return fail(op, "this product puts a dimension out of range"), p;
                p.d[k] = int(x);
            }
        }
        return p;
    }
};

// The number a quantity starts with: 9.81, 1_000, 6.02e23 (not the e of "3 eV").
u32 number_length(StringView s) {
    u32 i = 0;
    auto digits = [&] {
        u32 b = i;
        while (i < s.size() && (digit(s[i]) || (s[i] == '_' && i > b && i + 1 < s.size() && digit(s[i + 1])))) ++i;
        return i > b;
    };
    if (i < s.size() && (s[i] == '-' || s[i] == '+')) ++i;
    bool whole = digits();
    if (i < s.size() && s[i] == '.') {
        ++i;
        if (!digits() && !whole) return 0;
    } else if (!whole) {
        return 0;
    }
    if (i + 1 < s.size() && (s[i] | 0x20) == 'e') {
        u32 b = i++;
        if (s[i] == '-' || s[i] == '+') ++i;
        if (!digits()) i = b;
    }
    return i;
}

String real(f64 v) {
    char b[40];
    String s(b, std::to_chars(b, b + sizeof b, v).ptr);
    if (s.find_first_of(".en") == String::npos) s += ".0";
    return s;
}

// si`9.81 m/s^2`, si`${x} km`, si`km/h` (one of the unit: v.in(si`km/h`))
void literal(const LiteralIn& in, Out& out) {
    const LiteralIn::Part* hole = nullptr;
    for (const LiteralIn::Part& p : in.parts)
        if (p.hole) {
            if (hole) return out.error(p.begin, "a quantity takes one ${} value");
            hole = &p;
        }
    StringView s = in.text;
    u32 i = 0;
    while (i < s.size() && space(s[i])) ++i;
    f64 value = 1;
    if (hole) {
        if (hole->begin != i + 2) return out.error(hole->begin, "the ${} value comes first: si`${x} km/h`");
        i = hole->end + 1;
    } else if (u32 n = number_length(s.substr(i))) {
        String text;
        for (char c : s.substr(i, n))
            if (c != '_' && c != '+') text += c;
        if (!Ftl::Plugin::parse_double(text, &value))
            return out.error(i, "this number is out of range of a double", n);
        i += n;
    }
    u32 number_end = i;
    Reader r{s, out, i};
    r.skip_space();
    if (r.i >= s.size()) return out.error(number_end ? number_end - 1 : 0, "a quantity needs a unit: si`9.81 m/s^2`");
    Parsed p = r.product();
    if (r.ok && r.i < s.size()) r.fail(r.i, "expected '*', '/' or another unit here");
    if (!r.ok) return;
    f64 base = value * p.scale;  // in base units
    if (!std::isfinite(p.scale) || p.scale == 0 || !std::isfinite(base) || (value != 0 && base == 0))
        return out.error(number_end, "this unit's scale is out of range of a double", r.i - number_end);
    bool plain = p.d == Dim{};  // rad, m/km: a plain double
    String type = "::si::Q<";
    for (usize k = 0; k < 6; ++k) type += (k ? "," : "") + std::to_string(p.d[k]);
    String open = plain ? "(" : type + ">{", close = plain ? ")" : "}";
    if (hole) {
        out.code(open + "static_cast<double>(", 0);
        out.source(hole->begin, hole->end);
        out.code(")*" + real(p.scale) + close, 0);
    } else {
        out.code(open + real(base) + close, 0);
    }
}

// si::Q<1, 0, -1, 0, 0, 0> as "velocity (m/s)"
String describe(const Dim& d) {
    struct Named {
        const char* name;
        Dim d;
    };
    static constexpr Named named[] = {
        {"length", {1}}, {"mass", {0, 1}}, {"time", {0, 0, 1}}, {"current", {0, 0, 0, 1}},
        {"temperature", {0, 0, 0, 0, 1}}, {"amount", {0, 0, 0, 0, 0, 1}}, {"area", {2}}, {"volume", {3}},
        {"frequency", {0, 0, -1}}, {"velocity", {1, 0, -1}}, {"acceleration", {1, 0, -2}}, {"momentum", {1, 1, -1}},
        {"force", {1, 1, -2}}, {"pressure", {-1, 1, -2}}, {"energy", {2, 1, -2}}, {"power", {2, 1, -3}},
        {"charge", {0, 0, 1, 1}}, {"voltage", {2, 1, -3, -1}}, {"resistance", {2, 1, -3, -2}}};
    String up, down;
    for (usize k = 0; k < 6; ++k) {
        int e = d[k] < 0 ? -d[k] : d[k];
        if (e == 0) continue;
        String& to = d[k] < 0 ? down : up;
        to += (to.empty() ? "" : "*") + String(base_units[k]) + (e > 1 ? "^" + std::to_string(e) : "");
    }
    String u = (up.empty() ? "1" : up) + (down.empty() ? "" : "/" + down);
    for (const Named& n : named)
        if (n.d == d) return String(n.name) + " (" + u + ")";
    return "a quantity in " + u;
}
// Every si::Q<...> in a type's or a message's text, described; false: none.
bool describe_all(StringView text, String& out, Vec<String>* found = nullptr) {
    bool any = false;
    for (usize i = 0; i < text.size();) {
        usize at = text.find("si::Q<", i), close = at == StringView::npos ? at : text.find('>', at);
        if (close == StringView::npos) {
            out += text.substr(i);
            break;
        }
        Dim d{};
        usize k = 0;
        for (usize p = at + 6; k < 6 && p < close; ++k) {
            while (p < close && (text[p] == ' ' || text[p] == ',')) ++p;
            auto r = std::from_chars(text.data() + p, text.data() + close, d[k]);
            if (r.ec != std::errc{}) break;
            p = static_cast<usize>(r.ptr - text.data());
        }
        out += text.substr(i, at - i);
        if (k == 6) {
            out += describe(d), any = true;
            if (found) found->push_back(describe(d));
        } else {
            out += text.substr(at, close + 1 - at);
        }
        i = close + 1;
    }
    return any;
}

void explain(const Ftl::Plugin::Diag& d, Ftl::Plugin::Explain& e) {
    Vec<String> kinds;
    for (const Ftl::Plugin::Diag::Entity& x : d.entities) {
        String ignored;
        describe_all(x.shown, ignored, &kinds);
    }
    for (usize k = 1; k < kinds.size(); ++k)
        if (kinds[k] == kinds[0]) kinds.erase(kinds.begin() + static_cast<i64>(k--));
    String message;
    if (kinds.size() >= 2) e.message(d.at, "units do not match: " + kinds[0] + " and " + kinds[1]);
    else if (describe_all(d.message, message)) e.message(d.at, message);
    else return;
    if (d.kind == Ftl::DiagKind::InvalidOperands)
        e.note("+, - and comparisons need the same units; * and / combine them");
}

}

FTLC_PLUGIN({.name = "si", .support = Ftl::Plugins::Si::support, .literals = {"si"}, .named_use = true,
             .literal = Ftl::Plugins::Si::literal, .explain = Ftl::Plugins::Si::explain});
