/* C++17 [func.wrap.func]: std::function for up to five parameters.
 *
 * A function owns a copy of its target on the heap, and three functions that
 * call, copy and destroy it. target, target_type and the deduction of the
 * signature are not provided. Every type is accepted as a target, so a call
 * whose candidates take different std::function types is ambiguous.
 */
#ifndef _PCC_CXX_FUNCTION
#define _PCC_CXX_FUNCTION

#pragma GCC system_header

#include <cstddef>
#include <exception>
#include "__pcc_fixed_exception.h"

namespace std {

_PCC_FIXED_EXCEPTION(bad_function_call, exception, "std::bad_function_call")
#undef _PCC_FIXED_EXCEPTION

/* The layout is not that of another standard library. */
inline namespace __pcc {

template<class> class function;
/* What a function does with a target of type _Fp. */
template<class _Fp, class _Signature> struct __function_target;

/* A target that is a null pointer makes an empty function. */
template<class _Fp> struct __function_null {
    static bool __test(const _Fp &) { return false; }
};
template<class _Fp> struct __function_null<_Fp *> {
    static bool __test(_Fp *__f) { return __f == nullptr; }
};

#define _PCC_COMMA
#define _PCC_TYPES
#define _PCC_SIGNATURE
#define _PCC_PARAMETERS
#define _PCC_PASSED
#include "__pcc_function_arity.h"

#define _PCC_COMMA ,
#define _PCC_TYPES , class _A
#define _PCC_SIGNATURE _A
#define _PCC_PARAMETERS _A __a
#define _PCC_PASSED static_cast<_A &&>(__a)
#include "__pcc_function_arity.h"

#define _PCC_COMMA ,
#define _PCC_TYPES , class _A, class _B
#define _PCC_SIGNATURE _A, _B
#define _PCC_PARAMETERS _A __a, _B __b
#define _PCC_PASSED static_cast<_A &&>(__a), static_cast<_B &&>(__b)
#include "__pcc_function_arity.h"

#define _PCC_COMMA ,
#define _PCC_TYPES , class _A, class _B, class _C
#define _PCC_SIGNATURE _A, _B, _C
#define _PCC_PARAMETERS _A __a, _B __b, _C __c
#define _PCC_PASSED static_cast<_A &&>(__a), static_cast<_B &&>(__b), static_cast<_C &&>(__c)
#include "__pcc_function_arity.h"

#define _PCC_COMMA ,
#define _PCC_TYPES , class _A, class _B, class _C, class _D
#define _PCC_SIGNATURE _A, _B, _C, _D
#define _PCC_PARAMETERS _A __a, _B __b, _C __c, _D __d
#define _PCC_PASSED static_cast<_A &&>(__a), static_cast<_B &&>(__b), static_cast<_C &&>(__c), static_cast<_D &&>(__d)
#include "__pcc_function_arity.h"

#define _PCC_COMMA ,
#define _PCC_TYPES , class _A, class _B, class _C, class _D, class _E
#define _PCC_SIGNATURE _A, _B, _C, _D, _E
#define _PCC_PARAMETERS _A __a, _B __b, _C __c, _D __d, _E __e
#define _PCC_PASSED static_cast<_A &&>(__a), static_cast<_B &&>(__b), static_cast<_C &&>(__c), static_cast<_D &&>(__d), \
    static_cast<_E &&>(__e)
#include "__pcc_function_arity.h"

template<class _Sp> bool operator==(const function<_Sp> &__f, nullptr_t) noexcept { return !__f; }
template<class _Sp> bool operator==(nullptr_t, const function<_Sp> &__f) noexcept { return !__f; }
template<class _Sp> bool operator!=(const function<_Sp> &__f, nullptr_t) noexcept { return !!__f; }
template<class _Sp> bool operator!=(nullptr_t, const function<_Sp> &__f) noexcept { return !!__f; }
template<class _Sp> void swap(function<_Sp> &__f, function<_Sp> &__g) noexcept { __f.swap(__g); }

}
}

#endif
