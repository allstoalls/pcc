// C++17 [util.smartptr]: std::shared_ptr, weak_ptr, enable_shared_from_this,
// owner_less and the pointer casts.
//
// The owners of an object share a record on the heap that counts them. One
// function of the record destroys the object, frees the record and finds the
// deleter. The layout is not that of another standard library, so the classes
// are members of an inline namespace.
#ifndef _PCC_CXX_SHARED_PTR
#define _PCC_CXX_SHARED_PTR

#pragma GCC system_header

#include <__pcc_addressof.h>
#include <__pcc_fixed_exception.h>
#include <__pcc_hash.h>
#include <__pcc_unique_ptr.h>
#include <cstddef>
#include <exception>
#include <iosfwd>
#include <new>
#include <type_traits>
#include <utility>

namespace std {
_PCC_FIXED_EXCEPTION(bad_weak_ptr, exception, "bad_weak_ptr")
#undef _PCC_FIXED_EXCEPTION

inline namespace __pcc {

enum class __pcc_owner_request { __dispose, __free, __deleter };

struct __pcc_owners {
    long __strong;
    long __weak;  // The weak owners, and one for all strong owners.
    void *(*__serve)(__pcc_owners *, __pcc_owner_request, void (*)());

    void __add() noexcept { __atomic_fetch_add(&__strong, 1, __ATOMIC_RELAXED); }
    void __add_weak() noexcept { __atomic_fetch_add(&__weak, 1, __ATOMIC_RELAXED); }
    bool __lock() noexcept {
        long __n = __atomic_load_n(&__strong, __ATOMIC_RELAXED);
        while (__n != 0)
            if (__atomic_compare_exchange_n(&__strong, &__n, __n + 1, true, __ATOMIC_ACQ_REL, __ATOMIC_RELAXED)) return true;
        return false;
    }
    // The last owner must see every write that the other owners made.
    void __drop() noexcept {
        if (__atomic_fetch_sub(&__strong, 1, __ATOMIC_ACQ_REL) == 1) {
            __serve(this, __pcc_owner_request::__dispose, nullptr);
            __drop_weak();
        }
    }
    void __drop_weak() noexcept {
        if (__atomic_fetch_sub(&__weak, 1, __ATOMIC_ACQ_REL) == 1) __serve(this, __pcc_owner_request::__free, nullptr);
    }
};

// The address of this function stands for a type.
template<class T> struct __pcc_type_mark {
    static void __mark() {}
};

template<class P, class D> struct __pcc_pointer_owners : __pcc_owners {
    __pcc_owned<P, D> __owned;

    __pcc_pointer_owners(P __p, D &&__d) : __owned(__p, std::move(__d)) {
        __strong = __weak = 1;
        __serve = &__pcc_pointer_owners<P, D>::__answer;
    }
    static void *__answer(__pcc_owners *__base, __pcc_owner_request __request, void (*__type)()) {
        __pcc_pointer_owners *__self = static_cast<__pcc_pointer_owners *>(__base);
        if (__request == __pcc_owner_request::__dispose) {
            __self->__owned.__deleter()(__self->__owned.__ptr);
        } else if (__request == __pcc_owner_request::__free) {
            delete __self;
        } else if (__type == &__pcc_type_mark<D>::__mark) {
            return static_cast<void *>(std::addressof(__self->__owned.__deleter()));
        }
        return nullptr;
    }
};

// The deleter of a unique_ptr that has only a reference to it.
template<class D> struct __pcc_by_reference {
    D *__object;
    explicit __pcc_by_reference(D &__d) noexcept : __object(std::addressof(__d)) {}
    template<class P> void operator()(P __p) const { (*__object)(__p); }
};

// The object of make_shared is a part of the record.
template<class T> struct __pcc_object_owners : __pcc_owners {
    alignas(T) unsigned char __storage[sizeof(T)];

    template<class... Args> explicit __pcc_object_owners(int, Args &&...__args) {
        ::new (static_cast<void *>(__storage)) T(std::forward<Args>(__args)...);
        __strong = __weak = 1;
        __serve = &__pcc_object_owners<T>::__answer;
    }
    T *__object() noexcept { return reinterpret_cast<T *>(__storage); }
    static void *__answer(__pcc_owners *__base, __pcc_owner_request __request, void (*)()) {
        __pcc_object_owners *__self = static_cast<__pcc_object_owners *>(__base);
        if (__request == __pcc_owner_request::__dispose) __self->__object()->~T();
        if (__request == __pcc_owner_request::__free) delete __self;
        return nullptr;
    }
};

template<class T> class shared_ptr;
template<class T> class weak_ptr;
template<class T> class enable_shared_from_this;

template<class D, class T> D *get_deleter(const shared_ptr<T> &__p) noexcept;
template<class T, class... Args> shared_ptr<T> __pcc_make_shared(Args &&...__args);

// [util.smartptr.shared.const]: whether a shared_ptr<T> can own what a Y * points to.
template<class Y, class T> struct __pcc_shares : is_convertible<Y *, T *> {};
template<class Y, class T> struct __pcc_shares<Y, T[]> : is_convertible<Y (*)[], T (*)[]> {};
// Whether shared_ptr<Y> converts to shared_ptr<T>.
template<class Y, class T> struct __pcc_shares_with : is_convertible<Y *, T *> {};
template<class Y, class T> struct __pcc_shares_with<Y[], T[]> : is_convertible<Y (*)[], T (*)[]> {};
template<class Y, class T> struct __pcc_shares_with<Y[], T> : false_type {};
template<class Y, class T> struct __pcc_shares_with<Y, T[]> : false_type {};

template<class Y, class = void> struct __pcc_shares_itself : false_type {};
template<class Y> struct __pcc_shares_itself<Y, void_t<typename Y::__pcc_shared_base> >
    : is_convertible<Y *, const typename Y::__pcc_shared_base *> {};

template<class T> class shared_ptr {
public:
    using element_type = remove_extent_t<T>;
    using weak_type = weak_ptr<T>;

    constexpr shared_ptr() noexcept : __ptr(nullptr), __owners(nullptr) {}
    constexpr shared_ptr(nullptr_t) noexcept : __ptr(nullptr), __owners(nullptr) {}
    template<class Y, class = enable_if_t<__pcc_shares<Y, T>::value> >
    explicit shared_ptr(Y *__p) : __ptr(__p), __owners(nullptr) {
        if constexpr (is_array<T>::value) __own(__p, default_delete<Y[]>());
        else __own(__p, default_delete<Y>());
        __introduce(__p);
    }
    template<class Y, class D, class = enable_if_t<__pcc_shares<Y, T>::value && is_invocable<D &, Y *&>::value> >
    shared_ptr(Y *__p, D __d) : __ptr(__p), __owners(nullptr) {
        __own(__p, std::move(__d));
        __introduce(__p);
    }
    template<class Y, class D, class A, class = enable_if_t<__pcc_shares<Y, T>::value && is_invocable<D &, Y *&>::value> >
    shared_ptr(Y *__p, D __d, A) : shared_ptr(__p, std::move(__d)) {}
    template<class D> shared_ptr(nullptr_t, D __d) : __ptr(nullptr), __owners(nullptr) { __own(nullptr, std::move(__d)); }
    template<class Y> shared_ptr(const shared_ptr<Y> &__other, element_type *__p) noexcept
        : __ptr(__p), __owners(__other.__owners) {
        if (__owners) __owners->__add();
    }
    template<class Y> shared_ptr(shared_ptr<Y> &&__other, element_type *__p) noexcept
        : __ptr(__p), __owners(__other.__owners) {
        __other.__ptr = nullptr;
        __other.__owners = nullptr;
    }
    shared_ptr(const shared_ptr &__other) noexcept : __ptr(__other.__ptr), __owners(__other.__owners) {
        if (__owners) __owners->__add();
    }
    template<class Y, class = enable_if_t<__pcc_shares_with<Y, T>::value> >
    shared_ptr(const shared_ptr<Y> &__other) noexcept : __ptr(__other.__ptr), __owners(__other.__owners) {
        if (__owners) __owners->__add();
    }
    shared_ptr(shared_ptr &&__other) noexcept : __ptr(__other.__ptr), __owners(__other.__owners) {
        __other.__ptr = nullptr;
        __other.__owners = nullptr;
    }
    template<class Y, class = enable_if_t<__pcc_shares_with<Y, T>::value> >
    shared_ptr(shared_ptr<Y> &&__other) noexcept : __ptr(__other.__ptr), __owners(__other.__owners) {
        __other.__ptr = nullptr;
        __other.__owners = nullptr;
    }
    template<class Y, class = enable_if_t<__pcc_shares_with<Y, T>::value> >
    explicit shared_ptr(const weak_ptr<Y> &__other) : __ptr(__other.__ptr), __owners(__other.__owners) {
        if (!__owners || !__owners->__lock()) {
            __owners = nullptr;
            throw bad_weak_ptr();
        }
    }
    template<class Y, class D, class = enable_if_t<__pcc_shares_with<Y, T>::value
        && is_convertible<typename unique_ptr<Y, D>::pointer, remove_extent_t<T> *>::value> >
    shared_ptr(unique_ptr<Y, D> &&__other) : __ptr(__other.get()), __owners(nullptr) {
        if (!__other) return;
        auto __p = __other.get();
        if constexpr (is_reference<D>::value)
            __owners = new __pcc_pointer_owners<decltype(__p), __pcc_by_reference<remove_reference_t<D> > >(
                __p, __pcc_by_reference<remove_reference_t<D> >(__other.get_deleter()));
        else
            __owners = new __pcc_pointer_owners<decltype(__p), D>(__p, std::move(__other.get_deleter()));
        __other.release();
        if constexpr (!is_array<T>::value) __introduce(__p);
    }
    ~shared_ptr() {
        if (__owners) __owners->__drop();
    }

    shared_ptr &operator=(const shared_ptr &__other) noexcept {
        shared_ptr(__other).swap(*this);
        return *this;
    }
    template<class Y, class = enable_if_t<__pcc_shares_with<Y, T>::value> >
    shared_ptr &operator=(const shared_ptr<Y> &__other) noexcept {
        shared_ptr(__other).swap(*this);
        return *this;
    }
    shared_ptr &operator=(shared_ptr &&__other) noexcept {
        shared_ptr(std::move(__other)).swap(*this);
        return *this;
    }
    template<class Y, class = enable_if_t<__pcc_shares_with<Y, T>::value> >
    shared_ptr &operator=(shared_ptr<Y> &&__other) noexcept {
        shared_ptr(std::move(__other)).swap(*this);
        return *this;
    }
    template<class Y, class D, class = enable_if_t<__pcc_shares_with<Y, T>::value> >
    shared_ptr &operator=(unique_ptr<Y, D> &&__other) {
        shared_ptr(std::move(__other)).swap(*this);
        return *this;
    }

    void swap(shared_ptr &__other) noexcept {
        std::swap(__ptr, __other.__ptr);
        std::swap(__owners, __other.__owners);
    }
    void reset() noexcept { shared_ptr().swap(*this); }
    template<class Y, class = enable_if_t<__pcc_shares<Y, T>::value> > void reset(Y *__p) { shared_ptr(__p).swap(*this); }
    template<class Y, class D, class = enable_if_t<__pcc_shares<Y, T>::value> > void reset(Y *__p, D __d) {
        shared_ptr(__p, std::move(__d)).swap(*this);
    }

    element_type *get() const noexcept { return __ptr; }
    template<class U = T, class = enable_if_t<!is_void<U>::value && !is_array<U>::value> > U &operator*() const noexcept { return *__ptr; }
    element_type *operator->() const noexcept { return __ptr; }
    template<class U = T, class = enable_if_t<is_array<U>::value> > remove_extent_t<U> &operator[](ptrdiff_t __i) const {
        return __ptr[__i];
    }
    long use_count() const noexcept { return __owners ? __atomic_load_n(&__owners->__strong, __ATOMIC_RELAXED) : 0; }
#if __cplusplus < 202002L
    bool unique() const noexcept { return use_count() == 1; }
#endif
    explicit operator bool() const noexcept { return __ptr != nullptr; }
    template<class Y> bool owner_before(const shared_ptr<Y> &__other) const noexcept { return __owners < __other.__owners; }
    template<class Y> bool owner_before(const weak_ptr<Y> &__other) const noexcept { return __owners < __other.__owners; }

private:
    template<class> friend class shared_ptr;
    template<class> friend class weak_ptr;
    template<class D, class Y> friend D *get_deleter(const shared_ptr<Y> &) noexcept;
    template<class Y, class... Args> friend shared_ptr<Y> __pcc_make_shared(Args &&...);

    // [util.smartptr.shared.const]: the object is deleted if there is no memory for the record.
    template<class P, class D> void __own(P __p, D __d) {
        try {
            __owners = new __pcc_pointer_owners<P, D>(__p, std::move(__d));
        } catch (...) {
            __d(__p);
            throw;
        }
    }
    template<class Y> void __introduce(Y *__p) {
        if constexpr (__pcc_shares_itself<Y>::value)
            if (__p) static_cast<const typename Y::__pcc_shared_base *>(__p)->__pcc_owned_by(*this, __p);
    }

    element_type *__ptr;
    __pcc_owners *__owners;
};

template<class T> class weak_ptr {
public:
    using element_type = remove_extent_t<T>;

    constexpr weak_ptr() noexcept : __ptr(nullptr), __owners(nullptr) {}
    weak_ptr(const weak_ptr &__other) noexcept : __ptr(__other.__ptr), __owners(__other.__owners) {
        if (__owners) __owners->__add_weak();
    }
    // The object may be gone, and with it the place of a virtual base, so the
    // pointer converts while the object is kept alive.
    template<class Y, class = enable_if_t<__pcc_shares_with<Y, T>::value> >
    weak_ptr(const weak_ptr<Y> &__other) noexcept : __ptr(__other.lock().get()), __owners(__other.__owners) {
        if (__owners) __owners->__add_weak();
    }
    template<class Y, class = enable_if_t<__pcc_shares_with<Y, T>::value> >
    weak_ptr(const shared_ptr<Y> &__other) noexcept : __ptr(__other.__ptr), __owners(__other.__owners) {
        if (__owners) __owners->__add_weak();
    }
    weak_ptr(weak_ptr &&__other) noexcept : __ptr(__other.__ptr), __owners(__other.__owners) {
        __other.__ptr = nullptr;
        __other.__owners = nullptr;
    }
    template<class Y, class = enable_if_t<__pcc_shares_with<Y, T>::value> >
    weak_ptr(weak_ptr<Y> &&__other) noexcept : __ptr(__other.lock().get()), __owners(__other.__owners) {
        __other.__ptr = nullptr;
        __other.__owners = nullptr;
    }
    ~weak_ptr() {
        if (__owners) __owners->__drop_weak();
    }

    weak_ptr &operator=(const weak_ptr &__other) noexcept {
        weak_ptr(__other).swap(*this);
        return *this;
    }
    template<class Y, class = enable_if_t<__pcc_shares_with<Y, T>::value> > weak_ptr &operator=(const weak_ptr<Y> &__other) noexcept {
        weak_ptr(__other).swap(*this);
        return *this;
    }
    template<class Y, class = enable_if_t<__pcc_shares_with<Y, T>::value> > weak_ptr &operator=(const shared_ptr<Y> &__other) noexcept {
        weak_ptr(__other).swap(*this);
        return *this;
    }
    weak_ptr &operator=(weak_ptr &&__other) noexcept {
        weak_ptr(std::move(__other)).swap(*this);
        return *this;
    }
    template<class Y, class = enable_if_t<__pcc_shares_with<Y, T>::value> > weak_ptr &operator=(weak_ptr<Y> &&__other) noexcept {
        weak_ptr(std::move(__other)).swap(*this);
        return *this;
    }

    void swap(weak_ptr &__other) noexcept {
        std::swap(__ptr, __other.__ptr);
        std::swap(__owners, __other.__owners);
    }
    void reset() noexcept { weak_ptr().swap(*this); }
    long use_count() const noexcept { return __owners ? __atomic_load_n(&__owners->__strong, __ATOMIC_RELAXED) : 0; }
    bool expired() const noexcept { return use_count() == 0; }
    shared_ptr<T> lock() const noexcept {
        shared_ptr<T> __locked;
        if (__owners && __owners->__lock()) {
            __locked.__ptr = __ptr;
            __locked.__owners = __owners;
        }
        return __locked;
    }
    template<class Y> bool owner_before(const shared_ptr<Y> &__other) const noexcept { return __owners < __other.__owners; }
    template<class Y> bool owner_before(const weak_ptr<Y> &__other) const noexcept { return __owners < __other.__owners; }

private:
    template<class> friend class shared_ptr;
    template<class> friend class weak_ptr;

    element_type *__ptr;
    __pcc_owners *__owners;
};

template<class T> shared_ptr(weak_ptr<T>) -> shared_ptr<T>;
template<class T, class D> shared_ptr(unique_ptr<T, D>) -> shared_ptr<T>;
template<class T> weak_ptr(shared_ptr<T>) -> weak_ptr<T>;

template<class T> class enable_shared_from_this {
public:
    using __pcc_shared_base = enable_shared_from_this;

    shared_ptr<T> shared_from_this() { return shared_ptr<T>(__self); }
    shared_ptr<const T> shared_from_this() const { return shared_ptr<const T>(__self); }
    weak_ptr<T> weak_from_this() noexcept { return __self; }
    weak_ptr<const T> weak_from_this() const noexcept { return __self; }

    // The first owner of the object calls this one.
    template<class Y, class U> void __pcc_owned_by(const shared_ptr<Y> &__owner, U *__object) const {
        if (__self.expired()) __self = shared_ptr<T>(__owner, const_cast<T *>(static_cast<const T *>(__object)));
    }

protected:
    constexpr enable_shared_from_this() noexcept : __self() {}
    enable_shared_from_this(const enable_shared_from_this &) noexcept : __self() {}
    enable_shared_from_this &operator=(const enable_shared_from_this &) noexcept { return *this; }
    ~enable_shared_from_this() {}

private:
    mutable weak_ptr<T> __self;
};

template<class T, class... Args> inline shared_ptr<T> __pcc_make_shared(Args &&...__args) {
    using __object = remove_cv_t<T>;
    __pcc_object_owners<__object> *__owners = new __pcc_object_owners<__object>(0, std::forward<Args>(__args)...);
    shared_ptr<T> __made;
    __made.__ptr = __owners->__object();
    __made.__owners = __owners;
    __made.__introduce(__owners->__object());
    return __made;
}
template<class T, class... Args> inline enable_if_t<!is_array<T>::value, shared_ptr<T> > make_shared(Args &&...__args) {
    return __pcc::__pcc_make_shared<T>(std::forward<Args>(__args)...);
}
#if __cplusplus >= 202002L
template<class T> inline enable_if_t<is_array<T>::value && extent<T>::value == 0, shared_ptr<T> > make_shared(size_t __n) {
    return shared_ptr<T>(new remove_extent_t<T>[__n]());
}
#endif
template<class T, class A, class... Args>
inline enable_if_t<!is_array<T>::value, shared_ptr<T> > allocate_shared(const A &, Args &&...__args) {
    return __pcc::__pcc_make_shared<T>(std::forward<Args>(__args)...);
}

template<class D, class T> inline D *get_deleter(const shared_ptr<T> &__p) noexcept {
    if (!__p.__owners) return nullptr;
    return static_cast<D *>(__p.__owners->__serve(__p.__owners, __pcc_owner_request::__deleter, &__pcc_type_mark<D>::__mark));
}

template<class T> inline void swap(shared_ptr<T> &__x, shared_ptr<T> &__y) noexcept { __x.swap(__y); }
template<class T> inline void swap(weak_ptr<T> &__x, weak_ptr<T> &__y) noexcept { __x.swap(__y); }

template<class T, class U> inline bool operator==(const shared_ptr<T> &__x, const shared_ptr<U> &__y) noexcept {
    return __x.get() == __y.get();
}
template<class T> inline bool operator==(const shared_ptr<T> &__x, nullptr_t) noexcept { return !__x; }
#if __cplusplus < 202002L
template<class T> inline bool operator==(nullptr_t, const shared_ptr<T> &__x) noexcept { return !__x; }
template<class T, class U> inline bool operator!=(const shared_ptr<T> &__x, const shared_ptr<U> &__y) noexcept {
    return __x.get() != __y.get();
}
template<class T> inline bool operator!=(const shared_ptr<T> &__x, nullptr_t) noexcept { return static_cast<bool>(__x); }
template<class T> inline bool operator!=(nullptr_t, const shared_ptr<T> &__x) noexcept { return static_cast<bool>(__x); }
#endif
template<class T, class U> inline bool operator<(const shared_ptr<T> &__x, const shared_ptr<U> &__y) noexcept {
    return __x.get() < __y.get();
}
template<class T, class U> inline bool operator>(const shared_ptr<T> &__x, const shared_ptr<U> &__y) noexcept { return __y < __x; }
template<class T, class U> inline bool operator<=(const shared_ptr<T> &__x, const shared_ptr<U> &__y) noexcept { return !(__y < __x); }
template<class T, class U> inline bool operator>=(const shared_ptr<T> &__x, const shared_ptr<U> &__y) noexcept { return !(__x < __y); }

template<class T, class U> inline shared_ptr<T> static_pointer_cast(const shared_ptr<U> &__p) noexcept {
    return shared_ptr<T>(__p, static_cast<typename shared_ptr<T>::element_type *>(__p.get()));
}
template<class T, class U> inline shared_ptr<T> const_pointer_cast(const shared_ptr<U> &__p) noexcept {
    return shared_ptr<T>(__p, const_cast<typename shared_ptr<T>::element_type *>(__p.get()));
}
template<class T, class U> inline shared_ptr<T> reinterpret_pointer_cast(const shared_ptr<U> &__p) noexcept {
    return shared_ptr<T>(__p, reinterpret_cast<typename shared_ptr<T>::element_type *>(__p.get()));
}
#ifdef __cpp_rtti
template<class T, class U> inline shared_ptr<T> dynamic_pointer_cast(const shared_ptr<U> &__p) noexcept {
    auto *__q = dynamic_cast<typename shared_ptr<T>::element_type *>(__p.get());
    return __q ? shared_ptr<T>(__p, __q) : shared_ptr<T>();
}
#endif

template<class T = void> struct owner_less;
template<class T> struct owner_less<shared_ptr<T> > {
    bool operator()(const shared_ptr<T> &__x, const shared_ptr<T> &__y) const noexcept { return __x.owner_before(__y); }
    bool operator()(const shared_ptr<T> &__x, const weak_ptr<T> &__y) const noexcept { return __x.owner_before(__y); }
    bool operator()(const weak_ptr<T> &__x, const shared_ptr<T> &__y) const noexcept { return __x.owner_before(__y); }
};
template<class T> struct owner_less<weak_ptr<T> > {
    bool operator()(const weak_ptr<T> &__x, const weak_ptr<T> &__y) const noexcept { return __x.owner_before(__y); }
    bool operator()(const shared_ptr<T> &__x, const weak_ptr<T> &__y) const noexcept { return __x.owner_before(__y); }
    bool operator()(const weak_ptr<T> &__x, const shared_ptr<T> &__y) const noexcept { return __x.owner_before(__y); }
};
template<> struct owner_less<void> {
    using is_transparent = void;
    template<class X, class Y> bool operator()(const X &__x, const Y &__y) const noexcept { return __x.owner_before(__y); }
};
}

// [util.smartptr.shared.io]
template<class CharT, class Traits, class T>
inline basic_ostream<CharT, Traits> &operator<<(basic_ostream<CharT, Traits> &__out, const shared_ptr<T> &__p) {
    return __out << __p.get();
}

template<class T> struct hash<shared_ptr<T> > {
    size_t operator()(const shared_ptr<T> &__p) const noexcept { return hash<typename shared_ptr<T>::element_type *>()(__p.get()); }
};
}
#endif
