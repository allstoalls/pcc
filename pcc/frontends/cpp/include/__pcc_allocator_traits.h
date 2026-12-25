// C++17 [pointer.traits] and [allocator.traits]. An optional member of a
// pointer or an allocator is used if the class has it.
#ifndef _PCC_CXX_ALLOCATOR_TRAITS
#define _PCC_CXX_ALLOCATOR_TRAITS

#pragma GCC system_header

#include <__pcc_addressof.h>
#include <cstddef>
#include <new>
#include <type_traits>
#include <utility>

namespace std {
// The first type argument of a specialization, and the specialization for another one.
template<class T> struct __pcc_first_argument {};
template<template<class, class...> class C, class T, class... Rest> struct __pcc_first_argument<C<T, Rest...>> {
    using type = T;
};
template<class T, class U> struct __pcc_other_argument {};
template<template<class, class...> class C, class T, class... Rest, class U>
struct __pcc_other_argument<C<T, Rest...>, U> { using type = C<U, Rest...>; };

template<class P, class = void> struct __pcc_pointer_element : __pcc_first_argument<P> {};
template<class P> struct __pcc_pointer_element<P, void_t<typename P::element_type>> {
    using type = typename P::element_type;
};
template<class P, class = void> struct __pcc_pointer_difference { using type = ptrdiff_t; };
template<class P> struct __pcc_pointer_difference<P, void_t<typename P::difference_type>> {
    using type = typename P::difference_type;
};
template<class P, class U, class = void> struct __pcc_pointer_rebind : __pcc_other_argument<P, U> {};
template<class P, class U> struct __pcc_pointer_rebind<P, U, void_t<typename P::template rebind<U>>> {
    using type = typename P::template rebind<U>;
};

template<class P> struct pointer_traits {
    using pointer = P;
    using element_type = typename __pcc_pointer_element<P>::type;
    using difference_type = typename __pcc_pointer_difference<P>::type;
    template<class U> using rebind = typename __pcc_pointer_rebind<P, U>::type;

    static pointer pointer_to(conditional_t<is_void<element_type>::value, char, element_type> &__r) {
        return P::pointer_to(__r);
    }
};
template<class T> struct pointer_traits<T *> {
    using pointer = T *;
    using element_type = T;
    using difference_type = ptrdiff_t;
    template<class U> using rebind = U *;

    static pointer pointer_to(conditional_t<is_void<T>::value, char, T> &__r) noexcept { return std::addressof(__r); }
};

template<class A, class = void> struct __pcc_allocator_pointer { using type = typename A::value_type *; };
template<class A> struct __pcc_allocator_pointer<A, void_t<typename A::pointer>> { using type = typename A::pointer; };
template<class A, class P, class = void> struct __pcc_allocator_const_pointer {
    using type = typename pointer_traits<P>::template rebind<const typename A::value_type>;
};
template<class A, class P> struct __pcc_allocator_const_pointer<A, P, void_t<typename A::const_pointer>> {
    using type = typename A::const_pointer;
};
template<class A, class P, class = void> struct __pcc_allocator_void_pointer {
    using type = typename pointer_traits<P>::template rebind<void>;
};
template<class A, class P> struct __pcc_allocator_void_pointer<A, P, void_t<typename A::void_pointer>> {
    using type = typename A::void_pointer;
};
template<class A, class P, class = void> struct __pcc_allocator_const_void_pointer {
    using type = typename pointer_traits<P>::template rebind<const void>;
};
template<class A, class P> struct __pcc_allocator_const_void_pointer<A, P, void_t<typename A::const_void_pointer>> {
    using type = typename A::const_void_pointer;
};
template<class A, class P, class = void> struct __pcc_allocator_difference {
    using type = typename pointer_traits<P>::difference_type;
};
template<class A, class P> struct __pcc_allocator_difference<A, P, void_t<typename A::difference_type>> {
    using type = typename A::difference_type;
};
template<class A, class D, class = void> struct __pcc_allocator_size { using type = make_unsigned_t<D>; };
template<class A, class D> struct __pcc_allocator_size<A, D, void_t<typename A::size_type>> {
    using type = typename A::size_type;
};
template<class A, class = void> struct __pcc_allocator_on_copy { using type = false_type; };
template<class A> struct __pcc_allocator_on_copy<A, void_t<typename A::propagate_on_container_copy_assignment>> {
    using type = typename A::propagate_on_container_copy_assignment;
};
template<class A, class = void> struct __pcc_allocator_on_move { using type = false_type; };
template<class A> struct __pcc_allocator_on_move<A, void_t<typename A::propagate_on_container_move_assignment>> {
    using type = typename A::propagate_on_container_move_assignment;
};
template<class A, class = void> struct __pcc_allocator_on_swap { using type = false_type; };
template<class A> struct __pcc_allocator_on_swap<A, void_t<typename A::propagate_on_container_swap>> {
    using type = typename A::propagate_on_container_swap;
};
template<class A, class = void> struct __pcc_allocator_equal { using type = typename is_empty<A>::type; };
template<class A> struct __pcc_allocator_equal<A, void_t<typename A::is_always_equal>> {
    using type = typename A::is_always_equal;
};
template<class A, class U, class = void> struct __pcc_allocator_rebind : __pcc_other_argument<A, U> {};
template<class A, class U> struct __pcc_allocator_rebind<A, U, void_t<typename A::template rebind<U>::other>> {
    using type = typename A::template rebind<U>::other;
};

template<class A> struct allocator_traits {
    using allocator_type = A;
    using value_type = typename A::value_type;
    using pointer = typename __pcc_allocator_pointer<A>::type;
    using const_pointer = typename __pcc_allocator_const_pointer<A, pointer>::type;
    using void_pointer = typename __pcc_allocator_void_pointer<A, pointer>::type;
    using const_void_pointer = typename __pcc_allocator_const_void_pointer<A, pointer>::type;
    using difference_type = typename __pcc_allocator_difference<A, pointer>::type;
    using size_type = typename __pcc_allocator_size<A, difference_type>::type;
    using propagate_on_container_copy_assignment = typename __pcc_allocator_on_copy<A>::type;
    using propagate_on_container_move_assignment = typename __pcc_allocator_on_move<A>::type;
    using propagate_on_container_swap = typename __pcc_allocator_on_swap<A>::type;
    using is_always_equal = typename __pcc_allocator_equal<A>::type;
    template<class U> using rebind_alloc = typename __pcc_allocator_rebind<A, U>::type;
    template<class U> using rebind_traits = allocator_traits<rebind_alloc<U>>;

    static pointer allocate(A &__a, size_type __n) { return __a.allocate(__n); }
    static pointer allocate(A &__a, size_type __n, const_void_pointer __hint) { return __hinted(__a, __n, __hint, 0); }
    static void deallocate(A &__a, pointer __p, size_type __n) { __a.deallocate(__p, __n); }
    template<class T, class... Args> static void construct(A &__a, T *__p, Args &&...__args) {
        __construct(0, __a, __p, std::forward<Args>(__args)...);
    }
    template<class T> static void destroy(A &__a, T *__p) { __destroy(__a, __p, 0); }
    static size_type max_size(const A &__a) noexcept { return __max_size(__a, 0); }
    static A select_on_container_copy_construction(const A &__a) { return __select(__a, 0); }

private:
    // The `int` parameter prefers the member of the allocator to the default.
    template<class B> static auto __hinted(B &__a, size_type __n, const_void_pointer __hint, int)
        -> decltype(__a.allocate(__n, __hint)) { return __a.allocate(__n, __hint); }
    template<class B> static pointer __hinted(B &__a, size_type __n, const_void_pointer, long) {
        return __a.allocate(__n);
    }
    template<class B, class T, class... Args> static auto __construct(int, B &__a, T *__p, Args &&...__args)
        -> decltype(__a.construct(__p, std::forward<Args>(__args)...)) {
        return __a.construct(__p, std::forward<Args>(__args)...);
    }
    template<class B, class T, class... Args> static void __construct(long, B &, T *__p, Args &&...__args) {
        ::new (static_cast<void *>(__p)) T(std::forward<Args>(__args)...);
    }
    template<class B, class T> static auto __destroy(B &__a, T *__p, int) -> decltype(__a.destroy(__p)) {
        return __a.destroy(__p);
    }
    template<class B, class T> static void __destroy(B &, T *__p, long) { __p->~T(); }
    template<class B> static auto __max_size(const B &__a, int) noexcept -> decltype(__a.max_size()) {
        return __a.max_size();
    }
    template<class B> static size_type __max_size(const B &, long) noexcept {
        return static_cast<size_type>(-1) / sizeof(value_type);  // size_type is unsigned.
    }
    template<class B> static auto __select(const B &__a, int) -> decltype(__a.select_on_container_copy_construction()) {
        return __a.select_on_container_copy_construction();
    }
    template<class B> static B __select(const B &__a, long) { return __a; }
};
}
#endif
