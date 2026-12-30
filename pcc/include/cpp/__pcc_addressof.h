// C++17 [specialized.addressof]: addressof, which <memory> and <iterator> share.
#ifndef _PCC_CXX_ADDRESSOF
#define _PCC_CXX_ADDRESSOF

#pragma GCC system_header

namespace std {
template<class T> constexpr T *addressof(T &__value) noexcept { return __builtin_addressof(__value); }
template<class T> const T *addressof(const T &&) = delete;
}
#endif
