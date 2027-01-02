// C++17 [basic.string], with starts_with, ends_with and erase of C++20.
// A string keeps up to 15 bytes of text inside the object.
#ifndef _PCC_CXX_STRING_CLASS
#define _PCC_CXX_STRING_CLASS

#pragma GCC system_header

#include <__pcc_algorithm_base.h>
#include <__pcc_allocator.h>
#include <__pcc_string_view.h>
#include <initializer_list>

namespace std {
extern "C" long long pcc_buffer_capacity(long long, long long, long long, long long);
template<class T, class CharT, class Traits>
inline constexpr bool __pcc_is_view = is_convertible<const T &, basic_string_view<CharT, Traits> >::value
    && !is_convertible<const T &, const CharT *>::value;

template<class CharT, class Traits = char_traits<CharT>, class Allocator = allocator<CharT> >
class basic_string {
    static_assert(is_same<Allocator, allocator<CharT> >::value, "custom string allocators are not supported");
    using __text = __pcc_text<CharT, Traits>;
    using __view = basic_string_view<CharT, Traits>;
#define _PCC_VIEW(T) enable_if_t<__pcc_is_view<T, CharT, Traits>, int> = 0
#define _PCC_ITERATOR(I) class = typename iterator_traits<I>::iterator_category

    static constexpr size_t __max = size_t(-1) / 2 / sizeof(CharT) - 1;
    static constexpr size_t __local_size = 16 / sizeof(CharT);
    union __room_type {
        size_t __capacity;
        CharT __local[__local_size];
    };
    CharT *__base;
    size_t __count;
    __room_type __room;

    bool __is_local() const noexcept { return __base == __room.__local; }
    void __reset() noexcept {
        __base = __room.__local;
        __finish(0);
    }
    void __finish(size_t __n) noexcept {
        __count = __n;
        Traits::assign(__base[__n], CharT());
    }
    void __release() noexcept {
        if (!__is_local()) allocator<CharT>().deallocate(__base, __room.__capacity + 1);
    }
    // Uninitialized room for `__n` characters. The caller sets the size.
    void __begin_with(size_t __n) {
        __base = __room.__local;
        if (__n < __local_size) return;
        if (__n > __max) std::__pcc_throw_length_error("basic_string: the text is too long");
        __base = allocator<CharT>().allocate(__n + 1);
        __room.__capacity = __n;
    }
    void __init(const CharT *__s, size_t __n) {
        __begin_with(__n);
        Traits::copy(__base, __s, __n);
        __finish(__n);
    }
    void __init(size_t __n, CharT __c) {
        __begin_with(__n);
        Traits::assign(__base, __n, __c);
        __finish(__n);
    }
    void __take(basic_string &__other) noexcept {
        __base = __room.__local;
        if (__other.__is_local()) {
            Traits::copy(__base, __other.__base, __other.__count + 1);
        } else {
            __base = __other.__base;
            __room.__capacity = __other.__room.__capacity;
        }
        __count = __other.__count;
        __other.__reset();
    }
    size_t __checked(size_t __pos) const {
        if (__pos > __count) std::__pcc_throw_out_of_range("basic_string: position is past the end");
        return __pos;
    }
    size_t __limited(size_t __pos, size_t __n) const { return __n < __count - __pos ? __n : __count - __pos; }

    static size_t __grown(size_t __n, size_t __old) noexcept {
        // __resized and reserve have already checked __n against __max.
        return static_cast<size_t>(pcc_buffer_capacity(__old, __n, 0, __max));
    }
    // New storage with a gap of `__fresh` at `__pos` in place of `__cut` characters.
    // The old text stays valid until __finish_growth, because the source can be part of it.
    CharT *__regrow(size_t __n, size_t __pos, size_t __cut, size_t __fresh) const {
        CharT *__next = allocator<CharT>().allocate(__n + 1);
        Traits::copy(__next, __base, __pos);
        Traits::copy(__next + __pos + __fresh, __base + __pos + __cut, __count - __pos - __cut);
        return __next;
    }
    void __finish_growth(CharT *__next, size_t __capacity, size_t __size) noexcept {
        __release();
        __base = __next;
        __room.__capacity = __capacity;
        __finish(__size);
    }
    size_t __resized(size_t __cut, size_t __n) const {
        if (__n > __max - (__count - __cut)) std::__pcc_throw_length_error("basic_string: the text is too long");
        return __count - __cut + __n;
    }
    // Replaces `__cut` characters at `__pos`. The source can be a part of this string.
    basic_string &__splice(size_t __pos, size_t __cut, const CharT *__s, size_t __n) {
        const size_t __size = __resized(__cut, __n);
        if (__size > capacity()) {
            const size_t __capacity = __grown(__size, capacity());
            CharT *__next = __regrow(__capacity, __pos, __cut, __n);
            Traits::copy(__next + __pos, __s, __n);
            __finish_growth(__next, __capacity, __size);
            return *this;
        }
        const size_t __tail = __count - __pos - __cut;
        CharT *__at = __base + __pos;
        if (__tail != 0 && __n != __cut) {
            if (__n != 0 && __s >= __base && __s <= __base + __count) return __splice_copy(__pos, __cut, __s, __n);
            Traits::move(__at + __n, __at + __cut, __tail);
        }
        Traits::move(__at, __s, __n);
        __finish(__size);
        return *this;
    }
    basic_string &__splice_copy(size_t __pos, size_t __cut, const CharT *__s, size_t __n) {
        const basic_string __copy(__s, __n);
        return __splice(__pos, __cut, __copy.__base, __n);
    }
    basic_string &__fill(size_t __pos, size_t __cut, size_t __n, CharT __c) {
        const size_t __size = __resized(__cut, __n);
        if (__size > capacity()) {
            const size_t __capacity = __grown(__size, capacity());
            CharT *__next = __regrow(__capacity, __pos, __cut, __n);
            Traits::assign(__next + __pos, __n, __c);
            __finish_growth(__next, __capacity, __size);
            return *this;
        }
        CharT *__at = __base + __pos;
        Traits::move(__at + __n, __at + __cut, __count - __pos - __cut);
        Traits::assign(__at, __n, __c);
        __finish(__size);
        return *this;
    }
    template<class I> void __append_each(I __first, I __last) {
        for (; __first != __last; ++__first) push_back(*__first);
    }

public:
    using traits_type = Traits;
    using value_type = CharT;
    using allocator_type = Allocator;
    using size_type = size_t;
    using difference_type = ptrdiff_t;
    using reference = CharT &;
    using const_reference = const CharT &;
    using pointer = CharT *;
    using const_pointer = const CharT *;
    using iterator = CharT *;
    using const_iterator = const CharT *;
    using reverse_iterator = std::reverse_iterator<iterator>;
    using const_reverse_iterator = std::reverse_iterator<const_iterator>;
    static constexpr size_t npos = size_t(-1);

    // [string.cons]
    basic_string() noexcept { __reset(); }
    explicit basic_string(const Allocator &) noexcept { __reset(); }
    basic_string(const basic_string &__s) { __init(__s.__base, __s.__count); }
    basic_string(basic_string &&__s) noexcept { __take(__s); }
    basic_string(const basic_string &__s, const Allocator &) { __init(__s.__base, __s.__count); }
    basic_string(basic_string &&__s, const Allocator &) { __take(__s); }
    basic_string(const basic_string &__s, size_type __pos, size_type __n, const Allocator & = Allocator()) {
        __init(__s.__base + __s.__checked(__pos), __s.__limited(__pos, __n));
    }
    basic_string(const basic_string &__s, size_type __pos, const Allocator & = Allocator()) {
        __init(__s.__base + __s.__checked(__pos), __s.__limited(__pos, npos));
    }
    basic_string(const CharT *__s, size_type __n, const Allocator & = Allocator()) { __init(__s, __n); }
    basic_string(const CharT *__s, const Allocator & = Allocator()) { __init(__s, Traits::length(__s)); }
    basic_string(size_type __n, CharT __c, const Allocator & = Allocator()) { __init(__n, __c); }
    basic_string(initializer_list<CharT> __list, const Allocator & = Allocator()) { __init(__list.begin(), __list.size()); }
    template<class I, _PCC_ITERATOR(I)> basic_string(I __first, I __last, const Allocator & = Allocator()) {
        __reset();
        __append_each(__first, __last);
    }
    template<class T, _PCC_VIEW(T)> explicit basic_string(const T &__t, const Allocator & = Allocator()) {
        const __view __s = __t;
        __init(__s.data(), __s.size());
    }
    template<class T, _PCC_VIEW(T)>
    basic_string(const T &__t, size_type __pos, size_type __n, const Allocator & = Allocator()) {
        const __view __s = __view(__t).substr(__pos, __n);
        __init(__s.data(), __s.size());
    }
    ~basic_string() { __release(); }

    basic_string &operator=(const basic_string &__s) {
        if (this == &__s) return *this;
        return __splice(0, __count, __s.__base, __s.__count);
    }
    basic_string &operator=(basic_string &&__s) noexcept {
        if (this == &__s) return *this;
        __release();
        __take(__s);
        return *this;
    }
    basic_string &operator=(const CharT *__s) { return assign(__s); }
    basic_string &operator=(CharT __c) { return assign(&__c, 1); }
    basic_string &operator=(initializer_list<CharT> __list) { return assign(__list.begin(), __list.size()); }
    template<class T, _PCC_VIEW(T)> basic_string &operator=(const T &__t) { return assign(__t); }

    // [string.iterators]
    iterator begin() noexcept { return __base; }
    const_iterator begin() const noexcept { return __base; }
    iterator end() noexcept { return __base + __count; }
    const_iterator end() const noexcept { return __base + __count; }
    reverse_iterator rbegin() noexcept { return reverse_iterator(end()); }
    const_reverse_iterator rbegin() const noexcept { return const_reverse_iterator(end()); }
    reverse_iterator rend() noexcept { return reverse_iterator(begin()); }
    const_reverse_iterator rend() const noexcept { return const_reverse_iterator(begin()); }
    const_iterator cbegin() const noexcept { return begin(); }
    const_iterator cend() const noexcept { return end(); }
    const_reverse_iterator crbegin() const noexcept { return rbegin(); }
    const_reverse_iterator crend() const noexcept { return rend(); }

    // [string.capacity]
    size_type size() const noexcept { return __count; }
    size_type length() const noexcept { return __count; }
    size_type max_size() const noexcept { return __max; }
    size_type capacity() const noexcept {
        if (__is_local()) return __local_size - 1;
        return __room.__capacity;
    }
    bool empty() const noexcept { return __count == 0; }
    void resize(size_type __n, CharT __c) {
        if (__n > __count) __fill(__count, 0, __n - __count, __c);
        else __finish(__n);
    }
    void resize(size_type __n) { resize(__n, CharT()); }
    void reserve(size_type __n) {
        if (__n <= capacity()) return;
        if (__n > __max) std::__pcc_throw_length_error("basic_string::reserve: the capacity is too large");
        __reallocate(__n);
    }
    void reserve() { shrink_to_fit(); }
    void shrink_to_fit() {
        if (__is_local() || __room.__capacity == __count) return;
        if (__count >= __local_size) {
            __reallocate(__count);
            return;
        }
        CharT *__previous = __base;
        const size_t __old = __room.__capacity;
        __base = __room.__local;
        Traits::copy(__base, __previous, __count + 1);
        allocator<CharT>().deallocate(__previous, __old + 1);
    }
    void clear() noexcept { __finish(0); }

    // [string.access]
    reference operator[](size_type __i) { return __base[__i]; }
    const_reference operator[](size_type __i) const { return __base[__i]; }
    reference at(size_type __i) {
        if (__i >= __count) std::__pcc_throw_out_of_range("basic_string::at: position is past the end");
        return __base[__i];
    }
    const_reference at(size_type __i) const {
        if (__i >= __count) std::__pcc_throw_out_of_range("basic_string::at: position is past the end");
        return __base[__i];
    }
    reference front() { return *__base; }
    const_reference front() const { return *__base; }
    reference back() { return __base[__count - 1]; }
    const_reference back() const { return __base[__count - 1]; }
    const CharT *c_str() const noexcept { return __base; }
    const CharT *data() const noexcept { return __base; }
    CharT *data() noexcept { return __base; }
    operator basic_string_view<CharT, Traits>() const noexcept { return __view(__base, __count); }
    allocator_type get_allocator() const noexcept { return Allocator(); }

    // [string.append] and [string.assign]
    basic_string &append(const basic_string &__s) { return append(__s.__base, __s.__count); }
    basic_string &append(const basic_string &__s, size_type __pos, size_type __n = npos) {
        return append(__s.__base + __s.__checked(__pos), __s.__limited(__pos, __n));
    }
    basic_string &append(const CharT *__s, size_type __n) { return __splice(__count, 0, __s, __n); }
    basic_string &append(const CharT *__s) { return append(__s, Traits::length(__s)); }
    basic_string &append(size_type __n, CharT __c) { return __fill(__count, 0, __n, __c); }
    basic_string &append(initializer_list<CharT> __list) { return append(__list.begin(), __list.size()); }
    template<class I, _PCC_ITERATOR(I)> basic_string &append(I __first, I __last) {
        const basic_string __s(__first, __last);
        return append(__s);
    }
    template<class T, _PCC_VIEW(T)> basic_string &append(const T &__t) {
        const __view __s = __t;
        return append(__s.data(), __s.size());
    }
    template<class T, _PCC_VIEW(T)> basic_string &append(const T &__t, size_type __pos, size_type __n = npos) {
        const __view __s = __view(__t).substr(__pos, __n);
        return append(__s.data(), __s.size());
    }
    basic_string &operator+=(const basic_string &__s) { return append(__s); }
    basic_string &operator+=(const CharT *__s) { return append(__s); }
    basic_string &operator+=(CharT __c) { push_back(__c); return *this; }
    basic_string &operator+=(initializer_list<CharT> __list) { return append(__list.begin(), __list.size()); }
    template<class T, _PCC_VIEW(T)> basic_string &operator+=(const T &__t) { return append(__t); }
    void push_back(CharT __c) {
        if (__count == capacity()) {
            __fill(__count, 0, 1, __c);
            return;
        }
        Traits::assign(__base[__count], __c);
        __finish(__count + 1);
    }
    void pop_back() { __finish(__count - 1); }

    basic_string &assign(const basic_string &__s) { return *this = __s; }
    basic_string &assign(basic_string &&__s) noexcept { return *this = std::move(__s); }
    basic_string &assign(const basic_string &__s, size_type __pos, size_type __n = npos) {
        return assign(__s.__base + __s.__checked(__pos), __s.__limited(__pos, __n));
    }
    basic_string &assign(const CharT *__s, size_type __n) { return __splice(0, __count, __s, __n); }
    basic_string &assign(const CharT *__s) { return assign(__s, Traits::length(__s)); }
    basic_string &assign(size_type __n, CharT __c) { return __fill(0, __count, __n, __c); }
    basic_string &assign(initializer_list<CharT> __list) { return assign(__list.begin(), __list.size()); }
    template<class I, _PCC_ITERATOR(I)> basic_string &assign(I __first, I __last) {
        return *this = basic_string(__first, __last);
    }
    template<class T, _PCC_VIEW(T)> basic_string &assign(const T &__t) {
        const __view __s = __t;
        return assign(__s.data(), __s.size());
    }
    template<class T, _PCC_VIEW(T)> basic_string &assign(const T &__t, size_type __pos, size_type __n = npos) {
        const __view __s = __view(__t).substr(__pos, __n);
        return assign(__s.data(), __s.size());
    }

    // [string.insert]
    basic_string &insert(size_type __pos, const basic_string &__s) { return insert(__pos, __s.__base, __s.__count); }
    basic_string &insert(size_type __pos, const basic_string &__s, size_type __at, size_type __n = npos) {
        return insert(__pos, __s.__base + __s.__checked(__at), __s.__limited(__at, __n));
    }
    basic_string &insert(size_type __pos, const CharT *__s, size_type __n) {
        return __splice(__checked(__pos), 0, __s, __n);
    }
    basic_string &insert(size_type __pos, const CharT *__s) { return insert(__pos, __s, Traits::length(__s)); }
    basic_string &insert(size_type __pos, size_type __n, CharT __c) { return __fill(__checked(__pos), 0, __n, __c); }
    template<class T, _PCC_VIEW(T)> basic_string &insert(size_type __pos, const T &__t) {
        const __view __s = __t;
        return insert(__pos, __s.data(), __s.size());
    }
    template<class T, _PCC_VIEW(T)>
    basic_string &insert(size_type __pos, const T &__t, size_type __at, size_type __n = npos) {
        const __view __s = __view(__t).substr(__at, __n);
        return insert(__pos, __s.data(), __s.size());
    }
    iterator insert(const_iterator __p, CharT __c) { return insert(__p, size_type(1), __c); }
    iterator insert(const_iterator __p, size_type __n, CharT __c) {
        const size_type __pos = __p - __base;
        __fill(__pos, 0, __n, __c);
        return __base + __pos;
    }
    iterator insert(const_iterator __p, initializer_list<CharT> __list) {
        const size_type __pos = __p - __base;
        __splice(__pos, 0, __list.begin(), __list.size());
        return __base + __pos;
    }
    template<class I, _PCC_ITERATOR(I)> iterator insert(const_iterator __p, I __first, I __last) {
        const size_type __pos = __p - __base;
        const basic_string __s(__first, __last);
        __splice(__pos, 0, __s.__base, __s.__count);
        return __base + __pos;
    }

    // [string.erase]
    basic_string &erase(size_type __pos = 0, size_type __n = npos) {
        __checked(__pos);
        return __splice(__pos, __limited(__pos, __n), nullptr, 0);
    }
    iterator erase(const_iterator __p) { return erase(__p, __p + 1); }
    iterator erase(const_iterator __first, const_iterator __last) {
        const size_type __pos = __first - __base;
        __splice(__pos, __last - __first, nullptr, 0);
        return __base + __pos;
    }

    // [string.replace]
    basic_string &replace(size_type __pos, size_type __cut, const basic_string &__s) {
        return replace(__pos, __cut, __s.__base, __s.__count);
    }
    basic_string &replace(size_type __pos, size_type __cut, const basic_string &__s, size_type __at, size_type __n = npos) {
        return replace(__pos, __cut, __s.__base + __s.__checked(__at), __s.__limited(__at, __n));
    }
    basic_string &replace(size_type __pos, size_type __cut, const CharT *__s, size_type __n) {
        __checked(__pos);
        return __splice(__pos, __limited(__pos, __cut), __s, __n);
    }
    basic_string &replace(size_type __pos, size_type __cut, const CharT *__s) {
        return replace(__pos, __cut, __s, Traits::length(__s));
    }
    basic_string &replace(size_type __pos, size_type __cut, size_type __n, CharT __c) {
        __checked(__pos);
        return __fill(__pos, __limited(__pos, __cut), __n, __c);
    }
    template<class T, _PCC_VIEW(T)> basic_string &replace(size_type __pos, size_type __cut, const T &__t) {
        const __view __s = __t;
        return replace(__pos, __cut, __s.data(), __s.size());
    }
    template<class T, _PCC_VIEW(T)>
    basic_string &replace(size_type __pos, size_type __cut, const T &__t, size_type __at, size_type __n = npos) {
        const __view __s = __view(__t).substr(__at, __n);
        return replace(__pos, __cut, __s.data(), __s.size());
    }
    basic_string &replace(const_iterator __first, const_iterator __last, const basic_string &__s) {
        return __splice(__first - __base, __last - __first, __s.__base, __s.__count);
    }
    basic_string &replace(const_iterator __first, const_iterator __last, const CharT *__s, size_type __n) {
        return __splice(__first - __base, __last - __first, __s, __n);
    }
    basic_string &replace(const_iterator __first, const_iterator __last, const CharT *__s) {
        return __splice(__first - __base, __last - __first, __s, Traits::length(__s));
    }
    basic_string &replace(const_iterator __first, const_iterator __last, size_type __n, CharT __c) {
        return __fill(__first - __base, __last - __first, __n, __c);
    }
    basic_string &replace(const_iterator __first, const_iterator __last, initializer_list<CharT> __list) {
        return __splice(__first - __base, __last - __first, __list.begin(), __list.size());
    }
    template<class T, _PCC_VIEW(T)>
    basic_string &replace(const_iterator __first, const_iterator __last, const T &__t) {
        const __view __s = __t;
        return __splice(__first - __base, __last - __first, __s.data(), __s.size());
    }
    template<class I, _PCC_ITERATOR(I)>
    basic_string &replace(const_iterator __first, const_iterator __last, I __from, I __to) {
        const basic_string __s(__from, __to);
        return __splice(__first - __base, __last - __first, __s.__base, __s.__count);
    }

    size_type copy(CharT *__s, size_type __n, size_type __pos = 0) const {
        __checked(__pos);
        const size_type __length = __limited(__pos, __n);
        Traits::copy(__s, __base + __pos, __length);
        return __length;
    }
    void swap(basic_string &__other) noexcept {
        basic_string __saved(std::move(*this));
        __take(__other);
        __other.__take(__saved);
    }

    // [string.ops]
    // Each unit has its own copy, because no other unit can call a function
    // that returns a string on every target yet.
    __attribute__((internal_linkage)) basic_string substr(size_type __pos = 0, size_type __n = npos) const {
        __checked(__pos);
        return basic_string(__base + __pos, __limited(__pos, __n));
    }
    int compare(const basic_string &__s) const noexcept {
        return __text::compare(__base, __count, __s.__base, __s.__count);
    }
    int compare(size_type __pos, size_type __n, const basic_string &__s) const {
        return compare(__pos, __n, __s.__base, __s.__count);
    }
    int compare(size_type __pos, size_type __n, const basic_string &__s, size_type __at, size_type __m = npos) const {
        return compare(__pos, __n, __s.__base + __s.__checked(__at), __s.__limited(__at, __m));
    }
    int compare(const CharT *__s) const { return __text::compare(__base, __count, __s, Traits::length(__s)); }
    int compare(size_type __pos, size_type __n, const CharT *__s) const {
        return compare(__pos, __n, __s, Traits::length(__s));
    }
    int compare(size_type __pos, size_type __n, const CharT *__s, size_type __m) const {
        __checked(__pos);
        return __text::compare(__base + __pos, __limited(__pos, __n), __s, __m);
    }
    template<class T, _PCC_VIEW(T)> int compare(const T &__t) const { return __view(*this).compare(__view(__t)); }
    template<class T, _PCC_VIEW(T)> int compare(size_type __pos, size_type __n, const T &__t) const {
        return __view(*this).substr(__pos, __n).compare(__view(__t));
    }
    template<class T, _PCC_VIEW(T)>
    int compare(size_type __pos, size_type __n, const T &__t, size_type __at, size_type __m = npos) const {
        return __view(*this).substr(__pos, __n).compare(__view(__t).substr(__at, __m));
    }
#if __cplusplus >= 202002L
    bool starts_with(__view __s) const noexcept { return __view(*this).starts_with(__s); }
    bool starts_with(CharT __c) const noexcept { return __view(*this).starts_with(__c); }
    bool starts_with(const CharT *__s) const { return __view(*this).starts_with(__s); }
    bool ends_with(__view __s) const noexcept { return __view(*this).ends_with(__s); }
    bool ends_with(CharT __c) const noexcept { return __view(*this).ends_with(__c); }
    bool ends_with(const CharT *__s) const { return __view(*this).ends_with(__s); }
#endif
#if __cplusplus > 202002L
    bool contains(__view __s) const noexcept { return __view(*this).contains(__s); }
    bool contains(CharT __c) const noexcept { return __view(*this).contains(__c); }
    bool contains(const CharT *__s) const { return __view(*this).contains(__s); }
#endif

#define _PCC_STRING_SEARCH(name, from, call) \
    size_type name(const basic_string &__s, size_type __pos = from) const noexcept { \
        return name(__s.__base, __pos, __s.__count); \
    } \
    size_type name(CharT __c, size_type __pos = from) const noexcept { return name(&__c, __pos, 1); } \
    size_type name(const CharT *__s, size_type __pos, size_type __n) const { return call; } \
    size_type name(const CharT *__s, size_type __pos = from) const { return name(__s, __pos, Traits::length(__s)); } \
    template<class T, _PCC_VIEW(T)> size_type name(const T &__t, size_type __pos = from) const { \
        const __view __s = __t; \
        return name(__s.data(), __pos, __s.size()); \
    }
    _PCC_STRING_SEARCH(find, 0, __text::find(__base, __count, __s, __pos, __n))
    _PCC_STRING_SEARCH(rfind, npos, __text::rfind(__base, __count, __s, __pos, __n))
    _PCC_STRING_SEARCH(find_first_of, 0, __text::first(__base, __count, __s, __pos, __n, true))
    _PCC_STRING_SEARCH(find_last_of, npos, __text::last(__base, __count, __s, __pos, __n, true))
    _PCC_STRING_SEARCH(find_first_not_of, 0, __text::first(__base, __count, __s, __pos, __n, false))
    _PCC_STRING_SEARCH(find_last_not_of, npos, __text::last(__base, __count, __s, __pos, __n, false))
#undef _PCC_STRING_SEARCH
#undef _PCC_VIEW
#undef _PCC_ITERATOR

private:
    void __reallocate(size_t __n) {
        CharT *__next = __regrow(__n, __count, 0, 0);
        __finish_growth(__next, __n, __count);
    }
};

template<class _Iter, class _Alloc = allocator<typename iterator_traits<_Iter>::value_type>, class = typename iterator_traits<_Iter>::iterator_category>
basic_string(_Iter, _Iter, _Alloc = _Alloc()) -> basic_string<typename iterator_traits<_Iter>::value_type, char_traits<typename iterator_traits<_Iter>::value_type>, _Alloc>;
template<class _CharT, class _Traits, class _Alloc = allocator<_CharT> >
explicit basic_string(basic_string_view<_CharT, _Traits>, const _Alloc & = _Alloc())
    -> basic_string<_CharT, _Traits, _Alloc>;

#define _PCC_STRING basic_string<CharT, Traits, Allocator>
#define _PCC_STRING_TEMPLATE template<class CharT, class Traits, class Allocator>

// [string.op.plus]
_PCC_STRING_TEMPLATE inline _PCC_STRING __pcc_joined(const CharT *__a, size_t __n, const CharT *__b, size_t __m) {
    _PCC_STRING __result;
    __result.reserve(__n + __m);
    __result.append(__a, __n);
    __result.append(__b, __m);
    return __result;
}
#define _PCC_STRING_PLUS(left, right, expression) \
_PCC_STRING_TEMPLATE inline _PCC_STRING operator+(left __a, right __b) { return expression; }
#define _PCC_JOIN(a, n, b, m) std::__pcc_joined<CharT, Traits, Allocator>(a, n, b, m)
_PCC_STRING_PLUS(const _PCC_STRING &, const _PCC_STRING &, _PCC_JOIN(__a.data(), __a.size(), __b.data(), __b.size()))
_PCC_STRING_PLUS(const _PCC_STRING &, const CharT *, _PCC_JOIN(__a.data(), __a.size(), __b, Traits::length(__b)))
_PCC_STRING_PLUS(const _PCC_STRING &, CharT, _PCC_JOIN(__a.data(), __a.size(), &__b, 1))
_PCC_STRING_PLUS(const CharT *, const _PCC_STRING &, _PCC_JOIN(__a, Traits::length(__a), __b.data(), __b.size()))
_PCC_STRING_PLUS(CharT, const _PCC_STRING &, _PCC_JOIN(&__a, 1, __b.data(), __b.size()))
_PCC_STRING_PLUS(_PCC_STRING &&, const _PCC_STRING &, std::move(__a.append(__b)))
_PCC_STRING_PLUS(_PCC_STRING &&, _PCC_STRING &&, std::move(__a.append(__b)))
_PCC_STRING_PLUS(_PCC_STRING &&, const CharT *, std::move(__a.append(__b)))
_PCC_STRING_PLUS(_PCC_STRING &&, CharT, std::move(__a.append(1, __b)))
_PCC_STRING_PLUS(const _PCC_STRING &, _PCC_STRING &&, std::move(__b.insert(0, __a)))
_PCC_STRING_PLUS(const CharT *, _PCC_STRING &&, std::move(__b.insert(0, __a)))
_PCC_STRING_PLUS(CharT, _PCC_STRING &&, std::move(__b.insert(size_t(0), 1, __a)))
#undef _PCC_STRING_PLUS
#undef _PCC_JOIN

// [string.cmp]
#define _PCC_STRING_COMPARISON(op, reversed) \
_PCC_STRING_TEMPLATE inline bool operator op(const _PCC_STRING &__a, const _PCC_STRING &__b) noexcept { \
    return __a.compare(__b) op 0; \
} \
_PCC_STRING_TEMPLATE inline bool operator op(const _PCC_STRING &__a, const CharT *__b) { return __a.compare(__b) op 0; } \
_PCC_STRING_TEMPLATE inline bool operator op(const CharT *__a, const _PCC_STRING &__b) { \
    return __b.compare(__a) reversed 0; \
}
_PCC_STRING_COMPARISON(==, ==)
_PCC_STRING_COMPARISON(!=, !=)
_PCC_STRING_COMPARISON(<, >)
_PCC_STRING_COMPARISON(<=, >=)
_PCC_STRING_COMPARISON(>, <)
_PCC_STRING_COMPARISON(>=, <=)
#undef _PCC_STRING_COMPARISON

_PCC_STRING_TEMPLATE inline void swap(_PCC_STRING &__a, _PCC_STRING &__b) noexcept { __a.swap(__b); }

#if __cplusplus >= 202002L
// [string.erasure]
template<class CharT, class Traits, class Allocator, class F>
inline typename _PCC_STRING::size_type erase_if(_PCC_STRING &__s, F __f) {
    const size_t __size = __s.size();
    size_t __kept = 0;
    for (size_t __i = 0; __i != __size; ++__i)
        if (!__f(__s[__i])) Traits::assign(__s[__kept++], __s[__i]);
    __s.resize(__kept);
    return __size - __kept;
}
template<class CharT, class Traits, class Allocator, class T>
inline typename _PCC_STRING::size_type erase(_PCC_STRING &__s, const T &__value) {
    return std::erase_if(__s, [&](const CharT &__c) { return __c == __value; });
}
#endif

template<class CharT, class Allocator> struct hash<basic_string<CharT, char_traits<CharT>, Allocator> > {
    using argument_type = basic_string<CharT, char_traits<CharT>, Allocator>;
    using result_type = size_t;
    size_t operator()(const argument_type &__s) const noexcept {
        return __pcc_text<CharT, char_traits<CharT> >::hashed(__s.data(), __s.size());
    }
};
#undef _PCC_STRING
#undef _PCC_STRING_TEMPLATE

using string = basic_string<char>;
using wstring = basic_string<wchar_t>;
using u16string = basic_string<char16_t>;
using u32string = basic_string<char32_t>;
}
#endif
