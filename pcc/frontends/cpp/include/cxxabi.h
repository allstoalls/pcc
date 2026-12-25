// The part of the Itanium C++ ABI's <cxxabi.h> that names types.
#ifndef _PCC_CXX_CXXABI_H
#define _PCC_CXX_CXXABI_H
#include <cstddef>
namespace __cxxabiv1 {
extern "C" char *__cxa_demangle(const char *, char *, std::size_t *, int *);
}
namespace abi = __cxxabiv1;
#endif
