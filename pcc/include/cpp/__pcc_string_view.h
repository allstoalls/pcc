// C++17 [string.view], with C++20 prefix and suffix tests and C++23 contains.
#ifndef _PCC_CXX_STRING_VIEW_CLASS
#define _PCC_CXX_STRING_VIEW_CLASS

#pragma GCC system_header

#include <__pcc_char_traits.h>
#include <__pcc_iterator.h>
#include <__pcc_throw.h>
#include <cstddef>
#include <type_traits>
#if __cplusplus >= 202002L
#include <compare>
#endif
#if __cplusplus >= 202302L
#define __cpp_lib_string_contains 202011L
#endif

namespace std {
template<class CharT, class Traits = char_traits<CharT> >
class basic_string_view {
    using __text = __pcc_text<CharT, Traits>;
    const CharT *__base;
    size_t __count;

public:
    using traits_type = Traits;
    using value_type = CharT;
    using pointer = CharT *;
    using const_pointer = const CharT *;
    using reference = CharT &;
    using const_reference = const CharT &;
    using const_iterator = const CharT *;
    using iterator = const_iterator;
    using const_reverse_iterator = std::reverse_iterator<const_iterator>;
    using reverse_iterator = const_reverse_iterator;
    using size_type = size_t;
    using difference_type = ptrdiff_t;
    static constexpr size_type npos = size_type(-1);

    constexpr basic_string_view() noexcept : __base(nullptr), __count(0) {}
    constexpr basic_string_view(const basic_string_view &) noexcept = default;
    constexpr basic_string_view &operator=(const basic_string_view &) noexcept = default;
    constexpr basic_string_view(const CharT *__s, size_type __n) : __base(__s), __count(__n) {}
    constexpr basic_string_view(const CharT *__s) : __base(__s), __count(Traits::length(__s)) {}

    constexpr const_iterator begin() const noexcept { return __base; }
    constexpr const_iterator end() const noexcept { return __count == 0 ? __base : __base + __count; }
    constexpr const_iterator cbegin() const noexcept { return begin(); }
    constexpr const_iterator cend() const noexcept { return end(); }
    constexpr const_reverse_iterator rbegin() const noexcept { return const_reverse_iterator(end()); }
    constexpr const_reverse_iterator rend() const noexcept { return const_reverse_iterator(begin()); }
    constexpr const_reverse_iterator crbegin() const noexcept { return rbegin(); }
    constexpr const_reverse_iterator crend() const noexcept { return rend(); }

    constexpr size_type size() const noexcept { return __count; }
    constexpr size_type length() const noexcept { return __count; }
    constexpr size_type max_size() const noexcept { return size_type(-1) / 2 / sizeof(CharT); }
    constexpr bool empty() const noexcept { return __count == 0; }

    constexpr const_reference operator[](size_type __i) const { return __base[__i]; }
    constexpr const_reference at(size_type __i) const {
        if (__i >= __count) std::__pcc_throw_out_of_range("basic_string_view::at: position is past the end");
        return __base[__i];
    }
    constexpr const_reference front() const { return *__base; }
    constexpr const_reference back() const { return __base[__count - 1]; }
    constexpr const_pointer data() const noexcept { return __base; }

    constexpr void remove_prefix(size_type __n) {
        if (__n != 0) __base += __n;
        __count -= __n;
    }
    constexpr void remove_suffix(size_type __n) { __count -= __n; }
    constexpr void swap(basic_string_view &__other) noexcept {
        const basic_string_view __saved = *this;
        *this = __other;
        __other = __saved;
    }

    size_type copy(CharT *__s, size_type __n, size_type __pos = 0) const {
        const size_type __length = __rest(__pos, __n);
        Traits::copy(__s, __base + __pos, __length);
        return __length;
    }
    constexpr basic_string_view substr(size_type __pos = 0, size_type __n = npos) const {
        const size_type __length = __rest(__pos, __n);
        return basic_string_view(__base + __pos, __length);
    }

    constexpr int compare(basic_string_view __s) const noexcept {
        return __text::compare(__base, __count, __s.__base, __s.__count);
    }
    constexpr int compare(size_type __pos, size_type __n, basic_string_view __s) const {
        return substr(__pos, __n).compare(__s);
    }
    constexpr int compare(size_type __pos, size_type __n, basic_string_view __s, size_type __at, size_type __m) const {
        return substr(__pos, __n).compare(__s.substr(__at, __m));
    }
    constexpr int compare(const CharT *__s) const { return compare(basic_string_view(__s)); }
    constexpr int compare(size_type __pos, size_type __n, const CharT *__s) const {
        return substr(__pos, __n).compare(basic_string_view(__s));
    }
    constexpr int compare(size_type __pos, size_type __n, const CharT *__s, size_type __m) const {
        return substr(__pos, __n).compare(basic_string_view(__s, __m));
    }

    constexpr bool starts_with(basic_string_view __s) const noexcept {
        return __count >= __s.__count && Traits::compare(__base, __s.__base, __s.__count) == 0;
    }
    constexpr bool starts_with(CharT __c) const noexcept { return __count != 0 && Traits::eq(*__base, __c); }
    constexpr bool starts_with(const CharT *__s) const { return starts_with(basic_string_view(__s)); }
    constexpr bool ends_with(basic_string_view __s) const noexcept {
        return __count >= __s.__count && Traits::compare(__base + (__count - __s.__count), __s.__base, __s.__count) == 0;
    }
    constexpr bool ends_with(CharT __c) const noexcept { return __count != 0 && Traits::eq(back(), __c); }
    constexpr bool ends_with(const CharT *__s) const { return ends_with(basic_string_view(__s)); }
#if __cplusplus > 202002L
    constexpr bool contains(basic_string_view __s) const noexcept { return find(__s) != npos; }
    constexpr bool contains(CharT __c) const noexcept { return find(__c) != npos; }
    constexpr bool contains(const CharT *__s) const { return find(__s) != npos; }
#endif

#define _PCC_VIEW_SEARCH(name, from, call) \
    constexpr size_type name(basic_string_view __s, size_type __pos = from) const noexcept { \
        return name(__s.__base, __pos, __s.__count); \
    } \
    constexpr size_type name(CharT __c, size_type __pos = from) const noexcept { return name(&__c, __pos, 1); } \
    constexpr size_type name(const CharT *__s, size_type __pos, size_type __n) const { return call; } \
    constexpr size_type name(const CharT *__s, size_type __pos = from) const { \
        return name(__s, __pos, Traits::length(__s)); \
    }
    _PCC_VIEW_SEARCH(find, 0, __text::find(__base, __count, __s, __pos, __n))
    _PCC_VIEW_SEARCH(rfind, npos, __text::rfind(__base, __count, __s, __pos, __n))
    _PCC_VIEW_SEARCH(find_first_of, 0, __text::first(__base, __count, __s, __pos, __n, true))
    _PCC_VIEW_SEARCH(find_last_of, npos, __text::last(__base, __count, __s, __pos, __n, true))
    _PCC_VIEW_SEARCH(find_first_not_of, 0, __text::first(__base, __count, __s, __pos, __n, false))
    _PCC_VIEW_SEARCH(find_last_not_of, npos, __text::last(__base, __count, __s, __pos, __n, false))
#undef _PCC_VIEW_SEARCH

private:
    constexpr size_type __rest(size_type __pos, size_type __n) const {
        if (__pos > __count) std::__pcc_throw_out_of_range("basic_string_view: position is past the end");
        return __n < __count - __pos ? __n : __count - __pos;
    }
};

// [string.view.comparison]: one of the operands can be another type that
// converts to a view.
template<class T, class View>
using __pcc_other_view = enable_if_t<!is_same<T, View>::value && is_convertible<const T &, View>::value, int>;
#define _PCC_VIEW_COMPARISON(type, op, expression) \
template<class CharT, class Traits> \
constexpr type operator op(basic_string_view<CharT, Traits> __a, basic_string_view<CharT, Traits> __b) noexcept { \
    return expression; \
} \
template<class CharT, class Traits, class T, __pcc_other_view<T, basic_string_view<CharT, Traits> > = 0> \
constexpr type operator op(basic_string_view<CharT, Traits> __a, const T &__t) { \
    const basic_string_view<CharT, Traits> __b = __t; \
    return expression; \
}
#if __cplusplus >= 202002L && !defined(__PCC_CXX_NO_EXTERNAL_ODR)
_PCC_VIEW_COMPARISON(bool, ==, __a.size() == __b.size() && __a.compare(__b) == 0)
_PCC_VIEW_COMPARISON(strong_ordering, <=>, __a.compare(__b) <=> 0)
#else
#define _PCC_VIEW_COMPARISONS(op, expression) \
_PCC_VIEW_COMPARISON(bool, op, expression) \
template<class CharT, class Traits, class T, __pcc_other_view<T, basic_string_view<CharT, Traits> > = 0> \
constexpr bool operator op(const T &__t, basic_string_view<CharT, Traits> __b) { \
    const basic_string_view<CharT, Traits> __a = __t; \
    return expression; \
}
_PCC_VIEW_COMPARISONS(==, __a.size() == __b.size() && __a.compare(__b) == 0)
_PCC_VIEW_COMPARISONS(!=, __a.size() != __b.size() || __a.compare(__b) != 0)
_PCC_VIEW_COMPARISONS(<, __a.compare(__b) < 0)
_PCC_VIEW_COMPARISONS(<=, __a.compare(__b) <= 0)
_PCC_VIEW_COMPARISONS(>, __a.compare(__b) > 0)
_PCC_VIEW_COMPARISONS(>=, __a.compare(__b) >= 0)
#undef _PCC_VIEW_COMPARISONS
#endif
#undef _PCC_VIEW_COMPARISON

using string_view = basic_string_view<char>;
using wstring_view = basic_string_view<wchar_t>;
using u16string_view = basic_string_view<char16_t>;
using u32string_view = basic_string_view<char32_t>;

template<class CharT> struct hash<basic_string_view<CharT> > {
    using argument_type = basic_string_view<CharT>;
    using result_type = size_t;
    size_t operator()(basic_string_view<CharT> __s) const noexcept {
        return __pcc_text<CharT, char_traits<CharT> >::hashed(__s.data(), __s.size());
    }
};

#ifndef __PCC_CXX_NO_EXTERNAL_ODR
inline namespace literals {
inline namespace string_view_literals {
constexpr string_view operator""sv(const char *__s, size_t __n) noexcept { return string_view(__s, __n); }
constexpr wstring_view operator""sv(const wchar_t *__s, size_t __n) noexcept { return wstring_view(__s, __n); }
constexpr u16string_view operator""sv(const char16_t *__s, size_t __n) noexcept { return u16string_view(__s, __n); }
constexpr u32string_view operator""sv(const char32_t *__s, size_t __n) noexcept { return u32string_view(__s, __n); }
}
}
#endif
}
#endif
