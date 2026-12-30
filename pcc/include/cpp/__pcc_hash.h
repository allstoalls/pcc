// [unord.hash]: std::hash of the arithmetic types, enumerations and pointers.
// Every header that specializes hash provides these too. The hash of another
// type is disabled: no object of it can be made.
#ifndef _PCC_CXX_HASH
#define _PCC_CXX_HASH

#pragma GCC system_header

#include <cstddef>
#include <cstdint>
#include <type_traits>

namespace std {
template<class T> struct hash;

template<class T, bool = is_enum<T>::value> struct __pcc_enum_hash {
    __pcc_enum_hash() = delete;
    __pcc_enum_hash(const __pcc_enum_hash &) = delete;
    __pcc_enum_hash &operator=(const __pcc_enum_hash &) = delete;
};
template<class T> struct __pcc_enum_hash<T, true> {
    size_t operator()(T __value) const noexcept { return static_cast<size_t>(__value); }
};
template<class T> struct hash : __pcc_enum_hash<T> {};

template<class T> struct hash<T *> {
    size_t operator()(T *__value) const noexcept { return reinterpret_cast<uintptr_t>(__value); }
};
#ifndef __PCC_CXX_NO_EXTERNAL_ODR // The members of these classes are ordinary inline functions.
template<> struct hash<nullptr_t> {
    size_t operator()(nullptr_t) const noexcept { return 0; }
};

#define _PCC_INTEGER_HASH(type) \
    template<> struct hash<type> { \
        size_t operator()(type __value) const noexcept { return static_cast<size_t>(__value); } \
    };
_PCC_INTEGER_HASH(bool)
_PCC_INTEGER_HASH(char)
_PCC_INTEGER_HASH(signed char)
_PCC_INTEGER_HASH(unsigned char)
_PCC_INTEGER_HASH(wchar_t)
_PCC_INTEGER_HASH(char16_t)
_PCC_INTEGER_HASH(char32_t)
#ifdef __cpp_char8_t
_PCC_INTEGER_HASH(char8_t)
#endif
_PCC_INTEGER_HASH(short)
_PCC_INTEGER_HASH(unsigned short)
_PCC_INTEGER_HASH(int)
_PCC_INTEGER_HASH(unsigned int)
_PCC_INTEGER_HASH(long)
_PCC_INTEGER_HASH(unsigned long)
_PCC_INTEGER_HASH(long long)
_PCC_INTEGER_HASH(unsigned long long)
#ifdef __SIZEOF_INT128__
_PCC_INTEGER_HASH(__int128)
_PCC_INTEGER_HASH(unsigned __int128)
#endif
#undef _PCC_INTEGER_HASH

// Equal values have equal hashes, so both zeros have one.
template<> struct hash<float> {
    size_t operator()(float __value) const noexcept {
        unsigned int __bits = 0;
        if (__value != 0) __builtin_memcpy(&__bits, &__value, sizeof(__value));
        return __bits;
    }
};
template<> struct hash<double> {
    size_t operator()(double __value) const noexcept {
        unsigned long long __bits = 0;
        if (__value != 0) __builtin_memcpy(&__bits, &__value, sizeof(__value));
        return static_cast<size_t>(__bits);
    }
};
#if __LDBL_MANT_DIG__ == 53  // Other formats have padding or no lowering yet.
template<> struct hash<long double> {
    size_t operator()(long double __value) const noexcept {
        unsigned long long __bits = 0;
        if (__value != 0) __builtin_memcpy(&__bits, &__value, sizeof(__value));
        return static_cast<size_t>(__bits);
    }
};
#endif
#endif
}
#endif
