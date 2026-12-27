// [utility.swap], [declval] and the swappable traits of [meta.unary.prop].
#ifndef _PCC_CXX_SWAP
#define _PCC_CXX_SWAP

#pragma GCC system_header

#include <__pcc_constexpr20.h>
#include <type_traits>

namespace std {

template <class _Tp>
typename add_rvalue_reference<_Tp>::type declval() noexcept;

template <class _Tp> struct is_swappable;
template <class _Tp> struct is_nothrow_swappable;

template <class _Tp>
_PCC_CONSTEXPR20 enable_if_t<is_move_constructible<_Tp>::value && is_move_assignable<_Tp>::value>
swap(_Tp &__left, _Tp &__right)
    noexcept(is_nothrow_move_constructible<_Tp>::value && is_nothrow_move_assignable<_Tp>::value) {
  _Tp __temporary = static_cast<_Tp &&>(__left);
  __left = static_cast<_Tp &&>(__right);
  __right = static_cast<_Tp &&>(__temporary);
}
template <class _Tp, decltype(sizeof(0)) _Size>
_PCC_CONSTEXPR20 enable_if_t<is_swappable<_Tp>::value>
swap(_Tp (&__left)[_Size], _Tp (&__right)[_Size]) noexcept(is_nothrow_swappable<_Tp>::value) {
  for (decltype(sizeof(0)) __index = 0; __index < _Size; ++__index)
    swap(__left[__index], __right[__index]);
}

// Whether `swap(t, u)` and `swap(u, t)` name a function of std or one that the arguments find.
template <class _Tp, class _Up, class = void>
struct __pcc_swappable_with {
  static constexpr bool __value = false;
  static constexpr bool __nothrow = false;
};
template <class _Tp, class _Up>
struct __pcc_swappable_with<_Tp, _Up, void_t<decltype(swap(std::declval<_Tp>(), std::declval<_Up>())),
                                             decltype(swap(std::declval<_Up>(), std::declval<_Tp>()))>> {
  static constexpr bool __value = true;
  static constexpr bool __nothrow = noexcept(swap(std::declval<_Tp>(), std::declval<_Up>()))
                                    && noexcept(swap(std::declval<_Up>(), std::declval<_Tp>()));
};
template <class _Tp, class _Up>
struct is_swappable_with : bool_constant<__pcc_swappable_with<_Tp, _Up>::__value> {};
template <class _Tp, class _Up>
struct is_nothrow_swappable_with : bool_constant<__pcc_swappable_with<_Tp, _Up>::__nothrow> {};
template <class _Tp>
struct is_swappable : is_swappable_with<typename add_lvalue_reference<_Tp>::type,
                                        typename add_lvalue_reference<_Tp>::type> {};
template <class _Tp>
struct is_nothrow_swappable : is_nothrow_swappable_with<typename add_lvalue_reference<_Tp>::type,
                                                        typename add_lvalue_reference<_Tp>::type> {};
template <class _Tp, class _Up>
inline constexpr bool is_swappable_with_v = is_swappable_with<_Tp, _Up>::value;
template <class _Tp, class _Up>
inline constexpr bool is_nothrow_swappable_with_v = is_nothrow_swappable_with<_Tp, _Up>::value;
template <class _Tp>
inline constexpr bool is_swappable_v = is_swappable<_Tp>::value;
template <class _Tp>
inline constexpr bool is_nothrow_swappable_v = is_nothrow_swappable<_Tp>::value;

}
#endif
