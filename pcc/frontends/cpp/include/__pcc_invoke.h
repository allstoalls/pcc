// [func.require]: INVOKE(f, args...), without the pointers to members that
// the frontend has no value for. <functional> names these std::invoke.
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
}
#endif
