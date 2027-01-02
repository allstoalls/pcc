// C++17 [char.traits], and what strings and string views do with characters.
#ifndef _PCC_CXX_CHAR_TRAITS
#define _PCC_CXX_CHAR_TRAITS

#pragma GCC system_header

#include <cstddef>
#include <cstdint>
#include <cwchar>

namespace std {
template<class T> struct hash;

using streamoff = long long;
using streamsize = ptrdiff_t;

// [fpos]
template<class State> class fpos {
    streamoff __offset;
    State __conversion;

public:
    fpos(streamoff __off = 0) : __offset(__off), __conversion() {}
    operator streamoff() const { return __offset; }
    State state() const { return __conversion; }
    void state(State __s) { __conversion = __s; }
    fpos &operator+=(streamoff __n) { __offset += __n; return *this; }
    fpos &operator-=(streamoff __n) { __offset -= __n; return *this; }
    fpos operator+(streamoff __n) const { return fpos(*this) += __n; }
    fpos operator-(streamoff __n) const { return fpos(*this) -= __n; }
};
template<class State> bool operator==(const fpos<State> &__a, const fpos<State> &__b) {
    return streamoff(__a) == streamoff(__b);
}
template<class State> bool operator!=(const fpos<State> &__a, const fpos<State> &__b) {
    return streamoff(__a) != streamoff(__b);
}
template<class State> streamoff operator-(const fpos<State> &__a, const fpos<State> &__b) {
    return streamoff(__a) - streamoff(__b);
}
using streampos = fpos<mbstate_t>;
using wstreampos = fpos<mbstate_t>;
using u16streampos = fpos<mbstate_t>;
using u32streampos = fpos<mbstate_t>;

// `Order` is the type whose values order the characters.
template<class CharT, class Int, class Order, Int End> struct __pcc_char_traits {
    using char_type = CharT;
    using int_type = Int;
    using off_type = streamoff;
    using pos_type = streampos;
    using state_type = mbstate_t;

    static constexpr void assign(CharT &__to, const CharT &__from) noexcept { __to = __from; }
    static constexpr bool eq(CharT __a, CharT __b) noexcept { return __a == __b; }
    static constexpr bool lt(CharT __a, CharT __b) noexcept {
        return static_cast<Order>(__a) < static_cast<Order>(__b);
    }
    static constexpr int compare(const CharT *__a, const CharT *__b, size_t __n) {
        for (; __n != 0; --__n, ++__a, ++__b) {
            if (lt(*__a, *__b)) return -1;
            if (lt(*__b, *__a)) return 1;
        }
        return 0;
    }
    static constexpr size_t length(const CharT *__s) {
        size_t __n = 0;
        while (!eq(__s[__n], CharT())) ++__n;
        return __n;
    }
    static constexpr const CharT *find(const CharT *__s, size_t __n, const CharT &__c) {
        for (; __n != 0; --__n, ++__s)
            if (eq(*__s, __c)) return __s;
        return nullptr;
    }
    static CharT *move(CharT *__to, const CharT *__from, size_t __n) {
        if (__n != 0) __builtin_memmove(__to, __from, __n * sizeof(CharT));
        return __to;
    }
    static CharT *copy(CharT *__to, const CharT *__from, size_t __n) {
        if (__n != 0) __builtin_memcpy(__to, __from, __n * sizeof(CharT));
        return __to;
    }
    static CharT *assign(CharT *__to, size_t __n, CharT __c) {
        if (sizeof(CharT) == 1) {
            if (__n != 0) __builtin_memset(__to, __c, __n);
        } else {
            for (size_t __i = 0; __i != __n; ++__i) __to[__i] = __c;
        }
        return __to;
    }
    static constexpr int_type not_eof(int_type __i) noexcept { return __i == End ? int_type(0) : __i; }
    static constexpr char_type to_char_type(int_type __i) noexcept { return static_cast<char_type>(__i); }
    static constexpr int_type to_int_type(char_type __c) noexcept {
        return static_cast<int_type>(static_cast<Order>(__c));
    }
    static constexpr bool eq_int_type(int_type __a, int_type __b) noexcept { return __a == __b; }
    static constexpr int_type eof() noexcept { return End; }
};

template<class CharT> struct char_traits;
template<> struct char_traits<char> : public __pcc_char_traits<char, int, unsigned char, -1> {};
template<> struct char_traits<wchar_t> : public __pcc_char_traits<wchar_t, wint_t, wchar_t, static_cast<wint_t>(-1)> {};
template<> struct char_traits<char16_t> : public __pcc_char_traits<char16_t, uint_least16_t, char16_t, 0xffff> {};
template<> struct char_traits<char32_t> : public __pcc_char_traits<char32_t, uint_least32_t, char32_t, 0xffffffff> {};

// The searches of basic_string and basic_string_view: `__s` has `__n`
// characters, and a pattern `__p` has `__m`.
template<class CharT, class Traits> struct __pcc_text {
    static constexpr size_t npos = size_t(-1);

    static constexpr int compare(const CharT *__s, size_t __n, const CharT *__p, size_t __m) {
        const int __order = Traits::compare(__s, __p, __n < __m ? __n : __m);
        return __order != 0 ? __order : __n < __m ? -1 : __n > __m ? 1 : 0;
    }
    static constexpr bool equal(const CharT *__s, size_t __n, const CharT *__p, size_t __m) {
        return __n == __m && Traits::compare(__s, __p, __n) == 0;
    }
    static constexpr size_t find(const CharT *__s, size_t __n, const CharT *__p, size_t __pos, size_t __m) {
        if (__pos > __n || __m > __n - __pos) return npos;
        if (__m == 0) return __pos;
        const size_t __last = __n - __m;
        while (__pos <= __last) {
            const CharT *__at = Traits::find(__s + __pos, __last - __pos + 1, *__p);
            if (__at == nullptr) return npos;
            __pos = __at - __s;
            if (Traits::compare(__at, __p, __m) == 0) return __pos;
            ++__pos;
        }
        return npos;
    }
    static constexpr size_t rfind(const CharT *__s, size_t __n, const CharT *__p, size_t __pos, size_t __m) {
        if (__m > __n) return npos;
        size_t __i = __pos < __n - __m ? __pos : __n - __m;
        for (;; --__i) {
            if (Traits::compare(__s + __i, __p, __m) == 0) return __i;
            if (__i == 0) return npos;
        }
    }
    static constexpr size_t first(const CharT *__s, size_t __n, const CharT *__p, size_t __pos, size_t __m, bool __in) {
        for (; __pos < __n; ++__pos)
            if ((Traits::find(__p, __m, __s[__pos]) != nullptr) == __in) return __pos;
        return npos;
    }
    static constexpr size_t last(const CharT *__s, size_t __n, const CharT *__p, size_t __pos, size_t __m, bool __in) {
        for (size_t __i = __pos < __n ? __pos + 1 : __n; __i != 0; --__i)
            if ((Traits::find(__p, __m, __s[__i - 1]) != nullptr) == __in) return __i - 1;
        return npos;
    }
    // [basic.string.hash]: a string and a view of it have the same hash.
    static size_t hashed(const CharT *__s, size_t __n) {
        unsigned long long __h = 14695981039346656037ULL;
        for (size_t __i = 0; __i != __n; ++__i)
            __h = (__h ^ static_cast<unsigned long long>(Traits::to_int_type(__s[__i]))) * 1099511628211ULL;
        return static_cast<size_t>(__h ^ (__h >> 32));
    }
};
}
#endif
