// C++17 [default.allocator]. The member template rebind is missing.
#ifndef _PCC_CXX_ALLOCATOR
#define _PCC_CXX_ALLOCATOR

#pragma GCC system_header

#include <cstddef>
#include <new>
#include <type_traits>
#include <utility>

namespace std {
template<class T> class allocator {
public:
    using value_type = T;
    using size_type = size_t;
    using difference_type = ptrdiff_t;
    using propagate_on_container_move_assignment = true_type;
    using is_always_equal = true_type;
#if __cplusplus < 202002L
    using pointer = T *;
    using const_pointer = const T *;
    using reference = T &;
    using const_reference = const T &;
#endif

    constexpr allocator() noexcept {}
    constexpr allocator(const allocator &) noexcept {}
    template<class U> constexpr allocator(const allocator<U> &) noexcept {}
    allocator &operator=(const allocator &) = default;

    T *allocate(size_t __n) {
        if (__n > size_t(-1) / 2 / sizeof(T)) throw bad_array_new_length();
        if constexpr (alignof(T) > __STDCPP_DEFAULT_NEW_ALIGNMENT__)
            return static_cast<T *>(::operator new(__n * sizeof(T), align_val_t(alignof(T))));
        else
            return static_cast<T *>(::operator new(__n * sizeof(T)));
    }
    void deallocate(T *__p, size_t) {
        if constexpr (alignof(T) > __STDCPP_DEFAULT_NEW_ALIGNMENT__)
            ::operator delete(static_cast<void *>(__p), align_val_t(alignof(T)));
        else
            ::operator delete(static_cast<void *>(__p));
    }
};
template<class T, class U> constexpr bool operator==(const allocator<T> &, const allocator<U> &) noexcept { return true; }
template<class T, class U> constexpr bool operator!=(const allocator<T> &, const allocator<U> &) noexcept { return false; }
}
#endif
