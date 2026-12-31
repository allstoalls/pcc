// [refwrap]: std::reference_wrapper, std::ref and std::cref.
#ifndef _PCC_CXX_REFERENCE_WRAPPER
#define _PCC_CXX_REFERENCE_WRAPPER

#pragma GCC system_header

#include <__pcc_addressof.h>
#include <__pcc_invoke.h>
#include <type_traits>
#include <utility>

namespace std {
template<class T> class reference_wrapper {
public:
    using type = T;

    constexpr reference_wrapper(T &__t) noexcept : __object(std::addressof(__t)) {}
    reference_wrapper(T &&) = delete;

    constexpr operator T &() const noexcept { return *__object; }
    constexpr T &get() const noexcept { return *__object; }
    template<class... Args> constexpr invoke_result_t<T &, Args...> operator()(Args &&...__args) const {
        return std::__pcc_invoke(*__object, std::forward<Args>(__args)...);
    }

private:
    T *__object;
};

template<class T> reference_wrapper(T &) -> reference_wrapper<T>;

template<class T> constexpr reference_wrapper<T> ref(T &__t) noexcept { return reference_wrapper<T>(__t); }
template<class T> constexpr reference_wrapper<const T> cref(const T &__t) noexcept { return reference_wrapper<const T>(__t); }
template<class T> void ref(const T &&) = delete;
template<class T> void cref(const T &&) = delete;
template<class T> constexpr reference_wrapper<T> ref(reference_wrapper<T> __t) noexcept { return ref(__t.get()); }
template<class T> constexpr reference_wrapper<const T> cref(reference_wrapper<T> __t) noexcept { return cref(__t.get()); }
}
#endif
