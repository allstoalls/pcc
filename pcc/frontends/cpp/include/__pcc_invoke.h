// [func.require]: INVOKE(f, args...), without the pointers to data members that
// the frontend has no value for, and without a reference_wrapper of the object
// of a member function. <functional> names these std::invoke.
#ifndef _PCC_CXX_INVOKE
#define _PCC_CXX_INVOKE

#pragma GCC system_header

#include <type_traits>
#include <utility>

namespace std {
template<class F, class... Args>
constexpr auto __pcc_invoke(F &&__f, Args &&...__args) noexcept(noexcept(std::forward<F>(__f)(std::forward<Args>(__args)...)))
    -> decltype(std::forward<F>(__f)(std::forward<Args>(__args)...)) {
    return std::forward<F>(__f)(std::forward<Args>(__args)...);
}

template<class F, class O, class... Args>
constexpr auto __pcc_invoke(F &&__f, O &&__o, Args &&...__args)
    noexcept(noexcept((std::forward<O>(__o).*std::forward<F>(__f))(std::forward<Args>(__args)...)))
    -> decltype((std::forward<O>(__o).*std::forward<F>(__f))(std::forward<Args>(__args)...)) {
    return (std::forward<O>(__o).*std::forward<F>(__f))(std::forward<Args>(__args)...);
}

template<class F, class O, class... Args>
constexpr auto __pcc_invoke(F &&__f, O &&__o, Args &&...__args)
    noexcept(noexcept(((*std::forward<O>(__o)).*std::forward<F>(__f))(std::forward<Args>(__args)...)))
    -> decltype(((*std::forward<O>(__o)).*std::forward<F>(__f))(std::forward<Args>(__args)...)) {
    return ((*std::forward<O>(__o)).*std::forward<F>(__f))(std::forward<Args>(__args)...);
}
}
#endif
