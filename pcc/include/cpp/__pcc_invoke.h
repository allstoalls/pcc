// [func.require]: INVOKE(f, args...). <functional> names it std::invoke.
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

#define _PCC_INVOKE_MEMBER(parameter, object) \
    template<class F, class O, class... Args> \
    constexpr auto __pcc_invoke(F &&__f, parameter __o, Args &&...__args) \
        noexcept(noexcept(((object).*std::forward<F>(__f))(std::forward<Args>(__args)...))) \
        -> decltype(((object).*std::forward<F>(__f))(std::forward<Args>(__args)...)) { \
        return ((object).*std::forward<F>(__f))(std::forward<Args>(__args)...); \
    } \
    template<class F, class O> \
    constexpr auto __pcc_invoke(F &&__f, parameter __o) noexcept(noexcept((object).*std::forward<F>(__f))) \
        -> decltype((object).*std::forward<F>(__f)) { \
        return (object).*std::forward<F>(__f); \
    }
_PCC_INVOKE_MEMBER(O &&, std::forward<O>(__o))
_PCC_INVOKE_MEMBER(O &&, *std::forward<O>(__o))
_PCC_INVOKE_MEMBER(reference_wrapper<O>, __o.get())
#undef _PCC_INVOKE_MEMBER
}
#endif
