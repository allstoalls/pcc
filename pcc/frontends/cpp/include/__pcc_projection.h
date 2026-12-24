// C++20 [func.identity] and [range.cmp], which <functional> also provides, and
// how the range algorithms call a function object.
#ifndef _PCC_CXX_PROJECTION
#define _PCC_CXX_PROJECTION

#pragma GCC system_header

#include <__pcc_invoke.h>
#include <type_traits>
#include <utility>

namespace std {
// [func.identity]
struct identity {
    using is_transparent = void;
    template<class T> constexpr T &&operator()(T &&__t) const noexcept { return std::forward<T>(__t); }
};

namespace ranges {
// [range.cmp]
#define _PCC_RANGE_COMPARISON(name, expression) \
    struct name { \
        using is_transparent = void; \
        template<class T, class U> constexpr bool operator()(T &&__t, U &&__u) const { return expression; } \
    };
_PCC_RANGE_COMPARISON(equal_to, bool(std::forward<T>(__t) == std::forward<U>(__u)))
_PCC_RANGE_COMPARISON(not_equal_to, !bool(std::forward<T>(__t) == std::forward<U>(__u)))
_PCC_RANGE_COMPARISON(less, bool(std::forward<T>(__t) < std::forward<U>(__u)))
_PCC_RANGE_COMPARISON(greater, bool(std::forward<U>(__u) < std::forward<T>(__t)))
_PCC_RANGE_COMPARISON(less_equal, !bool(std::forward<U>(__u) < std::forward<T>(__t)))
_PCC_RANGE_COMPARISON(greater_equal, !bool(std::forward<T>(__t) < std::forward<U>(__u)))
#undef _PCC_RANGE_COMPARISON
}
}
#endif
