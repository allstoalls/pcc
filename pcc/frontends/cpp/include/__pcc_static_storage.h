// Objects that the library keeps from their first use to the end of the program, without a destructor call.
#ifndef _PCC_CXX_STATIC_STORAGE
#define _PCC_CXX_STATIC_STORAGE

#pragma GCC system_header

#include <new>

namespace std {
template<class T> struct __pcc_static_storage {
    alignas(T) unsigned char __bytes[sizeof(T)];
};

template<class T> inline T &__pcc_permanent() {
    static __pcc_static_storage<T> __place;
    static T *__made = ::new (static_cast<void *>(__place.__bytes)) T();
    return *__made;
}
}
#endif
