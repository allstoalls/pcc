// C++17 [specialized.algorithms] without execution policies: objects made in
// and removed from raw storage. If a constructor throws, the objects that the
// call has made are destroyed.
#ifndef _PCC_CXX_UNINITIALIZED
#define _PCC_CXX_UNINITIALIZED

#pragma GCC system_header

#include <__pcc_addressof.h>
#include <__pcc_iterator.h>
#include <cstddef>
#include <new>
#include <type_traits>
#include <utility>

namespace std {
template<class T> inline void destroy_at(T *__p) { __p->~T(); }

template<class Iterator> inline void destroy(Iterator __first, Iterator __last) {
    if constexpr (!is_trivially_destructible<typename iterator_traits<Iterator>::value_type>::value)
        for (; __first != __last; ++__first) std::destroy_at(std::addressof(*__first));
}
template<class Iterator, class Size> inline Iterator destroy_n(Iterator __first, Size __n) {
    for (; __n > 0; ++__first, (void)--__n) std::destroy_at(std::addressof(*__first));
    return __first;
}

// The objects from __first to __last, until `release`.
template<class Iterator> struct __pcc_unfinished {
    Iterator __first, __last;
    bool __owned;

    explicit __pcc_unfinished(Iterator __i) : __first(__i), __last(__i), __owned(true) {}
    __pcc_unfinished(const __pcc_unfinished &) = delete;
    ~__pcc_unfinished() { if (__owned) std::destroy(__first, __last); }
    void *__place() { return const_cast<void *>(static_cast<const volatile void *>(std::addressof(*__last))); }
    Iterator __release() {
        __owned = false;
        return __last;
    }
};

// Whether the objects of a range can be copied as bytes into raw storage.
template<class From, class To> struct __pcc_bytewise : false_type {};
template<class T> struct __pcc_bytewise<T *, T *> : bool_constant<__is_trivially_copyable(T) && !is_volatile<T>::value> {};
template<class T> struct __pcc_bytewise<const T *, T *> : bool_constant<__is_trivially_copyable(T) && !is_volatile<T>::value> {};

template<class From, class To> inline To uninitialized_copy(From __first, From __last, To __to) {
    using T = typename iterator_traits<To>::value_type;
    if constexpr (__pcc_bytewise<From, To>::value) {
        const size_t __n = static_cast<size_t>(__last - __first);
        if (__n) __builtin_memmove(static_cast<void *>(__to), static_cast<const void *>(__first), __n * sizeof(T));
        return __to + __n;
    } else {
        __pcc_unfinished<To> __made(__to);
        for (; __first != __last; ++__first, (void)++__made.__last) ::new (__made.__place()) T(*__first);
        return __made.__release();
    }
}
template<class From, class Size, class To> inline To uninitialized_copy_n(From __first, Size __n, To __to) {
    using T = typename iterator_traits<To>::value_type;
    __pcc_unfinished<To> __made(__to);
    for (; __n > 0; ++__first, (void)++__made.__last, --__n) ::new (__made.__place()) T(*__first);
    return __made.__release();
}
template<class From, class To> inline To uninitialized_move(From __first, From __last, To __to) {
    using T = typename iterator_traits<To>::value_type;
    if constexpr (__pcc_bytewise<From, To>::value) {
        return std::uninitialized_copy(__first, __last, __to);
    } else {
        __pcc_unfinished<To> __made(__to);
        for (; __first != __last; ++__first, (void)++__made.__last) ::new (__made.__place()) T(std::move(*__first));
        return __made.__release();
    }
}
template<class From, class Size, class To> pair<From, To> uninitialized_move_n(From __first, Size __n, To __to) {
    using T = typename iterator_traits<To>::value_type;
    __pcc_unfinished<To> __made(__to);
    for (; __n > 0; ++__first, (void)++__made.__last, --__n) ::new (__made.__place()) T(std::move(*__first));
    return pair<From, To>(__first, __made.__release());
}
template<class Iterator, class U> inline void uninitialized_fill(Iterator __first, Iterator __last, const U &__value) {
    using T = typename iterator_traits<Iterator>::value_type;
    __pcc_unfinished<Iterator> __made(__first);
    for (; __made.__last != __last; ++__made.__last) ::new (__made.__place()) T(__value);
    __made.__release();
}
template<class Iterator, class Size, class U> inline Iterator uninitialized_fill_n(Iterator __first, Size __n, const U &__value) {
    using T = typename iterator_traits<Iterator>::value_type;
    __pcc_unfinished<Iterator> __made(__first);
    for (; __n > 0; ++__made.__last, (void)--__n) ::new (__made.__place()) T(__value);
    return __made.__release();
}
template<class Iterator> inline void uninitialized_default_construct(Iterator __first, Iterator __last) {
    using T = typename iterator_traits<Iterator>::value_type;
    __pcc_unfinished<Iterator> __made(__first);
    for (; __made.__last != __last; ++__made.__last) ::new (__made.__place()) T;
    __made.__release();
}
template<class Iterator, class Size> inline Iterator uninitialized_default_construct_n(Iterator __first, Size __n) {
    using T = typename iterator_traits<Iterator>::value_type;
    __pcc_unfinished<Iterator> __made(__first);
    for (; __n > 0; ++__made.__last, (void)--__n) ::new (__made.__place()) T;
    return __made.__release();
}
template<class Iterator> inline void uninitialized_value_construct(Iterator __first, Iterator __last) {
    using T = typename iterator_traits<Iterator>::value_type;
    __pcc_unfinished<Iterator> __made(__first);
    for (; __made.__last != __last; ++__made.__last) ::new (__made.__place()) T();
    __made.__release();
}
template<class Iterator, class Size> inline Iterator uninitialized_value_construct_n(Iterator __first, Size __n) {
    using T = typename iterator_traits<Iterator>::value_type;
    __pcc_unfinished<Iterator> __made(__first);
    for (; __n > 0; ++__made.__last, (void)--__n) ::new (__made.__place()) T();
    return __made.__release();
}
}
#endif
