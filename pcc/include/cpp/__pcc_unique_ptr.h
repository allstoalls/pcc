// C++17 [unique.ptr]: std::unique_ptr, std::default_delete and std::make_unique.
#ifndef _PCC_CXX_UNIQUE_PTR
#define _PCC_CXX_UNIQUE_PTR

#pragma GCC system_header

#include <__pcc_hash.h>
#include <cstddef>
#include <iosfwd>
#include <type_traits>
#include <utility>

namespace std {
template<class T> struct default_delete {
    constexpr default_delete() noexcept = default;
    template<class U, class = enable_if_t<is_convertible<U *, T *>::value> >
    default_delete(const default_delete<U> &) noexcept {}
    void operator()(T *__p) const {
        static_assert(sizeof(T) > 0, "a unique_ptr cannot delete an object of an incomplete type");
        delete __p;
    }
};
template<class T> struct default_delete<T[]> {
    constexpr default_delete() noexcept = default;
    template<class U, class = enable_if_t<is_convertible<U (*)[], T (*)[]>::value> >
    default_delete(const default_delete<U[]> &) noexcept {}
    template<class U> enable_if_t<is_convertible<U (*)[], T (*)[]>::value> operator()(U *__p) const { delete[] __p; }
};

// [unique.ptr.single]/3: D::pointer if it exists.
template<class T, class D, class = void> struct __pcc_owned_pointer { using type = T *; };
template<class T, class D> struct __pcc_owned_pointer<T, D, void_t<typename D::pointer> > { using type = typename D::pointer; };

// A pointer and its deleter, which takes no space if it is empty.
template<class P, class D, bool = is_empty<D>::value && !is_final<D>::value> struct __pcc_owned : D {
    P __ptr;
    constexpr explicit __pcc_owned(P __p) noexcept : D(), __ptr(__p) {}
    template<class E> constexpr __pcc_owned(P __p, E &&__e) noexcept : D(std::forward<E>(__e)), __ptr(__p) {}
    constexpr D &__deleter() noexcept { return *this; }
    constexpr const D &__deleter() const noexcept { return *this; }
};
template<class P, class D> struct __pcc_owned<P, D, false> {
    P __ptr;
    D __kept;
    constexpr explicit __pcc_owned(P __p) noexcept : __ptr(__p), __kept() {}
    template<class E> constexpr __pcc_owned(P __p, E &&__e) noexcept : __ptr(__p), __kept(std::forward<E>(__e)) {}
    constexpr D &__deleter() noexcept { return __kept; }
    constexpr const D &__deleter() const noexcept { return __kept; }
};
template<class P, class D> struct __pcc_owned<P, D &, false> {
    P __ptr;
    D &__kept;
    constexpr __pcc_owned(P __p, D &__d) noexcept : __ptr(__p), __kept(__d) {}
    constexpr D &__deleter() const noexcept { return __kept; }
};

template<class T, class D = default_delete<T> > class unique_ptr;

// Whether the owner of a U gives its object to the owner of a T.
template<class From, class To, class E, class D> struct __pcc_takes_owner : bool_constant<
    is_convertible<From, To>::value && (is_reference<D>::value ? is_same<E, D>::value : is_convertible<E, D>::value)> {};

template<class T, class D> class unique_ptr {
public:
    using element_type = T;
    using deleter_type = D;
    using pointer = typename __pcc_owned_pointer<T, remove_reference_t<D> >::type;

    constexpr unique_ptr() noexcept : __owned(pointer()) {
        static_assert(!is_pointer<D>::value, "this unique_ptr needs a deleter");
    }
    constexpr unique_ptr(nullptr_t) noexcept : __owned(pointer()) {
        static_assert(!is_pointer<D>::value, "this unique_ptr needs a deleter");
    }
    explicit unique_ptr(pointer __p) noexcept : __owned(__p) {
        static_assert(!is_pointer<D>::value, "this unique_ptr needs a deleter");
    }
    unique_ptr(pointer __p, conditional_t<is_reference<D>::value, D, const D &> __d) noexcept : __owned(__p, __d) {}
    unique_ptr(pointer __p, remove_reference_t<D> &&__d) noexcept : __owned(__p, std::move(__d)) {
        static_assert(!is_reference<D>::value, "the deleter must outlive this unique_ptr");
    }
    unique_ptr(unique_ptr &&__other) noexcept : __owned(__other.release(), std::forward<D>(__other.get_deleter())) {}
    template<class U, class E, class = enable_if_t<!is_array<U>::value
        && __pcc_takes_owner<typename unique_ptr<U, E>::pointer, typename __pcc_owned_pointer<T, remove_reference_t<D> >::type, E, D>::value> >
    unique_ptr(unique_ptr<U, E> &&__other) noexcept
        : __owned(__other.release(), std::forward<E>(__other.get_deleter())) {}
    unique_ptr(const unique_ptr &) = delete;
    ~unique_ptr() {
        if (__owned.__ptr != nullptr) get_deleter()(__owned.__ptr);
    }

    unique_ptr &operator=(const unique_ptr &) = delete;
    unique_ptr &operator=(unique_ptr &&__other) noexcept {
        reset(__other.release());
        get_deleter() = std::forward<D>(__other.get_deleter());
        return *this;
    }
    template<class U, class E, class = enable_if_t<!is_array<U>::value
        && is_convertible<typename unique_ptr<U, E>::pointer, typename __pcc_owned_pointer<T, remove_reference_t<D> >::type>::value
        && is_assignable<D &, E &&>::value> >
    unique_ptr &operator=(unique_ptr<U, E> &&__other) noexcept {
        reset(__other.release());
        get_deleter() = std::forward<E>(__other.get_deleter());
        return *this;
    }
    unique_ptr &operator=(nullptr_t) noexcept {
        reset();
        return *this;
    }

    add_lvalue_reference_t<T> operator*() const { return *__owned.__ptr; }
    pointer operator->() const noexcept { return __owned.__ptr; }
    pointer get() const noexcept { return __owned.__ptr; }
    remove_reference_t<D> &get_deleter() noexcept { return __owned.__deleter(); }
    const remove_reference_t<D> &get_deleter() const noexcept { return __owned.__deleter(); }
    explicit operator bool() const noexcept { return __owned.__ptr != nullptr; }

    pointer release() noexcept {
        pointer __p = __owned.__ptr;
        __owned.__ptr = pointer();
        return __p;
    }
    void reset(pointer __p = pointer()) noexcept {
        pointer __old = __owned.__ptr;
        __owned.__ptr = __p;
        if (__old != nullptr) get_deleter()(__old);
    }
    void swap(unique_ptr &__other) noexcept {
        std::swap(__owned.__ptr, __other.__owned.__ptr);
        std::swap(get_deleter(), __other.get_deleter());
    }

private:
    __pcc_owned<pointer, D> __owned;
};

template<class T, class D> class unique_ptr<T[], D> {
public:
    using element_type = T;
    using deleter_type = D;
    using pointer = typename __pcc_owned_pointer<T, remove_reference_t<D> >::type;

    constexpr unique_ptr() noexcept : __owned(pointer()) {
        static_assert(!is_pointer<D>::value, "this unique_ptr needs a deleter");
    }
    constexpr unique_ptr(nullptr_t) noexcept : __owned(pointer()) {
        static_assert(!is_pointer<D>::value, "this unique_ptr needs a deleter");
    }
    // [unique.ptr.runtime.ctor]: a pointer to an array of a derived class is not taken.
    template<class U, class = enable_if_t<is_same<U, pointer>::value || is_same<U, nullptr_t>::value
                                          || (is_pointer<U>::value && is_convertible<remove_pointer_t<U> (*)[], T (*)[]>::value)> >
    explicit unique_ptr(U __p) noexcept : __owned(__p) {
        static_assert(!is_pointer<D>::value, "this unique_ptr needs a deleter");
    }
    unique_ptr(pointer __p, conditional_t<is_reference<D>::value, D, const D &> __d) noexcept : __owned(__p, __d) {}
    unique_ptr(pointer __p, remove_reference_t<D> &&__d) noexcept : __owned(__p, std::move(__d)) {
        static_assert(!is_reference<D>::value, "the deleter must outlive this unique_ptr");
    }
    unique_ptr(unique_ptr &&__other) noexcept : __owned(__other.release(), std::forward<D>(__other.get_deleter())) {}
    unique_ptr(const unique_ptr &) = delete;
    ~unique_ptr() {
        if (__owned.__ptr != nullptr) get_deleter()(__owned.__ptr);
    }

    unique_ptr &operator=(const unique_ptr &) = delete;
    unique_ptr &operator=(unique_ptr &&__other) noexcept {
        reset(__other.release());
        get_deleter() = std::forward<D>(__other.get_deleter());
        return *this;
    }
    unique_ptr &operator=(nullptr_t) noexcept {
        reset();
        return *this;
    }

    T &operator[](size_t __i) const { return __owned.__ptr[__i]; }
    pointer get() const noexcept { return __owned.__ptr; }
    remove_reference_t<D> &get_deleter() noexcept { return __owned.__deleter(); }
    const remove_reference_t<D> &get_deleter() const noexcept { return __owned.__deleter(); }
    explicit operator bool() const noexcept { return __owned.__ptr != nullptr; }

    pointer release() noexcept {
        pointer __p = __owned.__ptr;
        __owned.__ptr = pointer();
        return __p;
    }
    void reset(pointer __p = pointer()) noexcept {
        pointer __old = __owned.__ptr;
        __owned.__ptr = __p;
        if (__old != nullptr) get_deleter()(__old);
    }
    void swap(unique_ptr &__other) noexcept {
        std::swap(__owned.__ptr, __other.__owned.__ptr);
        std::swap(get_deleter(), __other.get_deleter());
    }

private:
    __pcc_owned<pointer, D> __owned;
};

template<class T, class D> inline void swap(unique_ptr<T, D> &__x, unique_ptr<T, D> &__y) noexcept { __x.swap(__y); }

template<class T, class D, class U, class E> inline bool operator==(const unique_ptr<T, D> &__x, const unique_ptr<U, E> &__y) {
    return __x.get() == __y.get();
}
template<class T, class D> inline bool operator==(const unique_ptr<T, D> &__x, nullptr_t) noexcept { return !__x; }
#if __cplusplus < 202002L
template<class T, class D> inline bool operator==(nullptr_t, const unique_ptr<T, D> &__x) noexcept { return !__x; }
template<class T, class D, class U, class E> inline bool operator!=(const unique_ptr<T, D> &__x, const unique_ptr<U, E> &__y) {
    return __x.get() != __y.get();
}
template<class T, class D> inline bool operator!=(const unique_ptr<T, D> &__x, nullptr_t) noexcept { return static_cast<bool>(__x); }
template<class T, class D> inline bool operator!=(nullptr_t, const unique_ptr<T, D> &__x) noexcept { return static_cast<bool>(__x); }
#endif
template<class T, class D, class U, class E> inline bool operator<(const unique_ptr<T, D> &__x, const unique_ptr<U, E> &__y) {
    return __x.get() < __y.get();
}
template<class T, class D, class U, class E> inline bool operator>(const unique_ptr<T, D> &__x, const unique_ptr<U, E> &__y) {
    return __y < __x;
}
template<class T, class D, class U, class E> inline bool operator<=(const unique_ptr<T, D> &__x, const unique_ptr<U, E> &__y) {
    return !(__y < __x);
}
template<class T, class D, class U, class E> inline bool operator>=(const unique_ptr<T, D> &__x, const unique_ptr<U, E> &__y) {
    return !(__x < __y);
}

template<class T, class... Args> inline enable_if_t<!is_array<T>::value, unique_ptr<T> > make_unique(Args &&...__args) {
    return unique_ptr<T>(new T(std::forward<Args>(__args)...));
}
template<class T> inline enable_if_t<is_array<T>::value && extent<T>::value == 0, unique_ptr<T> > make_unique(size_t __n) {
    return unique_ptr<T>(new remove_extent_t<T>[__n]());
}
#if __cplusplus >= 202002L
template<class T> inline enable_if_t<!is_array<T>::value, unique_ptr<T> > make_unique_for_overwrite() {
    return unique_ptr<T>(new T);
}
template<class T> inline enable_if_t<is_array<T>::value && extent<T>::value == 0, unique_ptr<T> > make_unique_for_overwrite(size_t __n) {
    return unique_ptr<T>(new remove_extent_t<T>[__n]);
}
#endif

#if __cplusplus >= 202002L
// [unique.ptr.io]
template<class CharT, class Traits, class T, class D>
inline basic_ostream<CharT, Traits> &operator<<(basic_ostream<CharT, Traits> &__out, const unique_ptr<T, D> &__p) {
    return __out << __p.get();
}
#endif

template<class T, class D> struct hash<unique_ptr<T, D> > {
    size_t operator()(const unique_ptr<T, D> &__p) const { return hash<typename unique_ptr<T, D>::pointer>()(__p.get()); }
};
}
#endif
