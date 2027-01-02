// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include <cstdarg>
#include <type_traits>

#include "support/containers.h"

namespace Ftl {

enum class FmtKind : u8 { Int, UInt, Long, ULong, Char, Real, CStr, Ptr, Str, Bad };
template <class T>
consteval FmtKind fmt_kind_of() {
    using U = std::remove_cv_t<std::remove_reference_t<T>>;
    if constexpr (std::is_same_v<U, char>) return FmtKind::Char;
    else if constexpr (std::is_array_v<U>)
        return std::is_same_v<std::remove_cv_t<std::remove_extent_t<U>>, char> ? FmtKind::CStr : FmtKind::Ptr;
    else if constexpr (std::is_pointer_v<U>)
        return std::is_same_v<std::remove_cv_t<std::remove_pointer_t<U>>, char> ? FmtKind::CStr : FmtKind::Ptr;
    else if constexpr (std::is_same_v<U, std::nullptr_t>) return FmtKind::Ptr;
    else if constexpr (std::is_floating_point_v<U>) return FmtKind::Real;
    else if constexpr (std::is_enum_v<U>) return fmt_kind_of<std::underlying_type_t<U>>();
    else if constexpr (std::is_integral_v<U>)
        return sizeof(U) <= 4 ? (std::is_signed_v<U> || sizeof(U) < 4 ? FmtKind::Int : FmtKind::UInt)
                              : (std::is_signed_v<U> ? FmtKind::Long : FmtKind::ULong);
    else if constexpr (std::is_convertible_v<const U&, StringView>) return FmtKind::Str;
    else return FmtKind::Bad;
}

struct FmtArg {
    union {
        i64 i;
        u64 u;
        const char* p;
    };
    usize len = 0;
    FmtKind kind;
    template <class T>
    constexpr FmtArg(const T& v) : i(0), kind(fmt_kind_of<T>()) {
        constexpr FmtKind k = fmt_kind_of<T>();
        if constexpr (k == FmtKind::CStr) {
            p = v;
        } else if constexpr (k == FmtKind::Str) {
            StringView s = v;
            p = s.data(), len = s.size();
        } else if constexpr (k == FmtKind::UInt || k == FmtKind::ULong) {
            u = u64(v);
        } else if constexpr (k == FmtKind::Int || k == FmtKind::Long || k == FmtKind::Char) {
            i = i64(v);
        }
    }
};

enum FmtError : u8 { FmtOk, FmtCount, FmtBrace, FmtKindBad, FmtConversion };
consteval u8 fmt_printf_check(const char* s, const FmtKind* k, usize n) {
    usize at = 0;
    for (; *s; ++s) {
        if (*s != '%') continue;
        if (*++s == '%') continue;
        while (*s == '-' || *s == '+' || *s == ' ' || *s == '#' || *s == '0') ++s;
        auto star = [&]() -> u8 {
            if (*s != '*') {
                while (*s >= '0' && *s <= '9') ++s;
                return FmtOk;
            }
            ++s;
            if (at >= n) return FmtCount;
            FmtKind a = k[at++];
            return a == FmtKind::Int || a == FmtKind::UInt ? FmtOk : FmtKindBad;
        };
        if (u8 e = star()) return e;
        if (*s == '.') {
            ++s;
            if (u8 e = star()) return e;
        }
        int wide = 0;
        if (*s == 'h') {
            ++s;
            if (*s == 'h') ++s;
        } else if (*s == 'l' || *s == 'j' || *s == 'z' || *s == 't') {
            wide = 1, ++s;
            if (*s == 'l') ++s;
        }
        if (at >= n) return FmtCount;
        FmtKind a = k[at++];
        switch (*s) {
        case 'd': case 'i': case 'u': case 'x': case 'X': case 'o':
            if (wide ? a != FmtKind::Long && a != FmtKind::ULong
                     : a != FmtKind::Int && a != FmtKind::UInt && a != FmtKind::Char)
                return FmtKindBad;
            break;
        case 'c':
            if (wide || (a != FmtKind::Int && a != FmtKind::UInt && a != FmtKind::Char)) return FmtKindBad;
            break;
        case 's':
            if (wide || a != FmtKind::CStr) return FmtKindBad;
            break;
        case 'f': case 'F': case 'g': case 'G': case 'e': case 'E': case 'a': case 'A':
            if (a != FmtKind::Real) return FmtKindBad;
            break;
        case 'p':
            if (a != FmtKind::Ptr && a != FmtKind::CStr) return FmtKindBad;
            break;
        default: return FmtConversion;
        }
    }
    return at == n ? FmtOk : FmtCount;
}
consteval u8 fmt_braces_check(const char* s, const FmtKind* k, usize n) {
    usize at = 0;
    for (; *s; ++s) {
        if (*s != '{' && *s != '}') continue;
        if (s[1] == *s) {
            ++s;
        } else if (*s == '{' && s[1] == '}') {
            ++s;
            if (at >= n) return FmtCount;
            FmtKind a = k[at++];
            if (a == FmtKind::Real || a == FmtKind::Ptr || a == FmtKind::Bad) return FmtKindBad;
        } else {
            return FmtBrace;
        }
    }
    return at == n ? FmtOk : FmtCount;
}
consteval bool fmt_is_printf(const char* s) {
    for (; *s; ++s)
        if (*s == '%') return true;
    return false;
}
consteval u8 fmt_check(const char* s, const FmtKind* k, usize n) {
    return fmt_is_printf(s) ? fmt_printf_check(s, k, n) : fmt_braces_check(s, k, n);
}

void format_and_arguments_differ_in_number();
void format_holds_a_lone_brace_double_it();
void format_argument_kind_does_not_fit();
void format_has_an_unknown_conversion();

template <FmtKind... K>
struct Fmt {
    const char* text;
    bool is_printf;
    consteval Fmt(const char* s) : text(s), is_printf(fmt_is_printf(s)) {
        constexpr FmtKind kinds[sizeof...(K) + 1] = {K..., FmtKind::Bad};
        switch (fmt_check(s, kinds, sizeof...(K))) {
        case FmtCount: format_and_arguments_differ_in_number(); break;
        case FmtBrace: format_holds_a_lone_brace_double_it(); break;
        case FmtKindBad: format_argument_kind_does_not_fit(); break;
        case FmtConversion: format_has_an_unknown_conversion(); break;
        default: break;
        }
    }
};
template <class... A>
using FmtFor = Fmt<fmt_kind_of<A>()...>;
template <class... A>
inline constexpr bool fmt_c_passable = ((fmt_kind_of<A>() != FmtKind::Str && fmt_kind_of<A>() != FmtKind::Bad) && ...);

template <class Out>
constexpr void fmt_emit(Out& out, const char* fmt, const FmtArg* args) {
    for (const char* s = fmt; *s; ++s) {
        if ((*s == '{' || *s == '}') && s[1] == *s) {
            out.put(s, 1), ++s;
            continue;
        }
        if (*s != '{') {
            const char* e = s;
            while (e[1] && e[1] != '{' && e[1] != '}') ++e;
            out.put(s, usize(e - s + 1)), s = e;
            continue;
        }
        ++s;
        const FmtArg& a = *args++;
        char num[24];
        usize n = 0;
        switch (a.kind) {
        case FmtKind::CStr: {
            const char* p = a.p ? a.p : "(null)";
            usize l = 0;
            while (p[l]) ++l;
            out.put(p, l);
            break;
        }
        case FmtKind::Str: out.put(a.p, a.len); break;
        case FmtKind::Char: num[0] = char(a.i), out.put(num, 1); break;
        default: {
            bool sign = a.kind == FmtKind::Int || a.kind == FmtKind::Long, neg = sign && a.i < 0;
            u64 v = !sign ? a.u : neg ? u64(0) - u64(a.i) : u64(a.i);
            do num[23 - n++] = char('0' + v % 10), v /= 10;
            while (v);
            if (neg) num[23 - n++] = '-';
            out.put(num + 24 - n, n);
        }
        }
    }
}
String fmt_args(const char* fmt, InitList<FmtArg> args);
String vformat(const char* fmt, va_list ap);
String fmt_printf(const char* fmt, ...) __attribute__((format(printf, 1, 2)));

}
