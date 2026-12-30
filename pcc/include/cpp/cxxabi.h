// The part of the Itanium C++ ABI's <cxxabi.h> that names types.
#ifndef _PCC_CXX_CXXABI_H
#define _PCC_CXX_CXXABI_H
#include <cstddef>
#include <__pcc_demangle.h>
namespace __cxxabiv1 {
extern "C" inline char *__cxa_demangle(const char *name, char *buffer, std::size_t *size, int *status) {
    return __pcc_demangle::__demangle(name, buffer, size, status);
}
}
namespace abi = __cxxabiv1;
#endif
