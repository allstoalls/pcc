// [arithmetic.operations], [comparisons], [logical.operations], [bitwise.operations].
#ifndef _PCC_CXX_FUNCTION_OBJECTS
#define _PCC_CXX_FUNCTION_OBJECTS

#pragma GCC system_header

#include <utility>

namespace std {

// The form for void takes operands of any types and is transparent.
#if __cplusplus < 202002L
#define _PCC_ARGUMENT_TYPES typedef T first_argument_type; typedef T second_argument_type;
#define _PCC_ARGUMENT_TYPE typedef T argument_type;
#else
#define _PCC_ARGUMENT_TYPES
#define _PCC_ARGUMENT_TYPE
#endif
#define _PCC_BINARY_FUNCTION(name, result, op) \
    template<class T = void> struct name { \
        _PCC_ARGUMENT_TYPES \
        typedef result result_type; \
        constexpr result operator()(const T &__x, const T &__y) const { return __x op __y; } \
    }; \
    template<> struct name<void> { \
        using is_transparent = void; \
        template<class T, class U> constexpr auto operator()(T &&__t, U &&__u) const \
            noexcept(noexcept(std::forward<T>(__t) op std::forward<U>(__u))) \
            -> decltype(std::forward<T>(__t) op std::forward<U>(__u)) { \
            return std::forward<T>(__t) op std::forward<U>(__u); \
        } \
    };
#define _PCC_UNARY_FUNCTION(name, result, op) \
    template<class T = void> struct name { \
        _PCC_ARGUMENT_TYPE \
        typedef result result_type; \
        constexpr result operator()(const T &__x) const { return op __x; } \
    }; \
    template<> struct name<void> { \
        using is_transparent = void; \
        template<class T> constexpr auto operator()(T &&__t) const noexcept(noexcept(op std::forward<T>(__t))) \
            -> decltype(op std::forward<T>(__t)) { \
            return op std::forward<T>(__t); \
        } \
    };
_PCC_BINARY_FUNCTION(plus, T, +)
_PCC_BINARY_FUNCTION(minus, T, -)
_PCC_BINARY_FUNCTION(multiplies, T, *)
_PCC_BINARY_FUNCTION(divides, T, /)
_PCC_BINARY_FUNCTION(modulus, T, %)
_PCC_UNARY_FUNCTION(negate, T, -)
_PCC_BINARY_FUNCTION(equal_to, bool, ==)
_PCC_BINARY_FUNCTION(not_equal_to, bool, !=)
_PCC_BINARY_FUNCTION(greater, bool, >)
_PCC_BINARY_FUNCTION(less, bool, <)
_PCC_BINARY_FUNCTION(greater_equal, bool, >=)
_PCC_BINARY_FUNCTION(less_equal, bool, <=)
_PCC_BINARY_FUNCTION(logical_and, bool, &&)
_PCC_BINARY_FUNCTION(logical_or, bool, ||)
_PCC_UNARY_FUNCTION(logical_not, bool, !)
_PCC_BINARY_FUNCTION(bit_and, T, &)
_PCC_BINARY_FUNCTION(bit_or, T, |)
_PCC_BINARY_FUNCTION(bit_xor, T, ^)
_PCC_UNARY_FUNCTION(bit_not, T, ~)
#undef _PCC_UNARY_FUNCTION
#undef _PCC_BINARY_FUNCTION
#undef _PCC_ARGUMENT_TYPES
#undef _PCC_ARGUMENT_TYPE

}

#endif
