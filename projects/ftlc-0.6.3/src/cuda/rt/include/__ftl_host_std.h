// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#pragma GCC system_header
#include <iterator>
#include <new>
#include <stdexcept>
#include <typeinfo>
#ifndef __GLIBCXX__
#define __GLIBCXX__ 20240801
#define _GLIBCXX_RELEASE 14
#define _GLIBCXX_USE_CXX11_ABI 0
#define _GLIBCXX_INLINE_VERSION 0
#define _GLIBCXX_BEGIN_NAMESPACE_VERSION
#define _GLIBCXX_END_NAMESPACE_VERSION
#define _GLIBCXX_VISIBILITY(V)
namespace std {
template <class I> using __iterator_traits = __ftl_iter_traits<I>;
#define __FTL_THROW(E) [[noreturn]] inline void __throw_##E(const char* what) { throw E(what); }
__FTL_THROW(logic_error) __FTL_THROW(domain_error) __FTL_THROW(invalid_argument) __FTL_THROW(length_error)
__FTL_THROW(out_of_range)
__FTL_THROW(runtime_error) __FTL_THROW(range_error) __FTL_THROW(overflow_error) __FTL_THROW(underflow_error)
#undef __FTL_THROW
[[noreturn]] inline void __throw_bad_alloc() { throw bad_alloc(); }
[[noreturn]] inline void __throw_bad_array_new_length() { throw bad_array_new_length(); }
[[noreturn]] inline void __throw_bad_cast() { throw bad_cast(); }
}
namespace __gnu_cxx {
template <class I, class C> class __normal_iterator;
}
#endif
