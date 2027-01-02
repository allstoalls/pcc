// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#pragma GCC system_header
#include <algorithm>
#include <cmath>
#include <complex>
#include <cstring>
#include <functional>
#include <iterator>
#include <limits>
#include <memory>
#include <new>
#include <numeric>
#include <stdexcept>
#include <string>
#include <tuple>
#include <type_traits>
#include <utility>
#include <vector>
#include "../../cuda_runtime.h"

#define THRUST_VERSION 300000
#define THRUST_MAJOR_VERSION 3
#define THRUST_MINOR_VERSION 0
#define THRUST_SUBMINOR_VERSION 0
#define THRUST_HOST_SYSTEM_CPP 1
#define THRUST_HOST_SYSTEM_OMP 2
#define THRUST_HOST_SYSTEM_TBB 3
#ifndef THRUST_HOST_SYSTEM
#define THRUST_HOST_SYSTEM THRUST_HOST_SYSTEM_CPP
#endif
#define THRUST_DEVICE_SYSTEM_CUDA 1
#define THRUST_DEVICE_SYSTEM_OMP 2
#define THRUST_DEVICE_SYSTEM_TBB 3
#define THRUST_DEVICE_SYSTEM_CPP 4
#ifndef THRUST_DEVICE_SYSTEM
#define THRUST_DEVICE_SYSTEM THRUST_DEVICE_SYSTEM_CUDA
#endif
#define THRUST_NAMESPACE_BEGIN namespace thrust {
#define THRUST_NAMESPACE_END }
#define THRUST_NS_QUALIFIER ::thrust
#define __FTL_T_HD __host__ __device__
#define __THRUST_CX __host__ __device__ constexpr

namespace thrust {

#ifdef __CUDA_ARCH__
__ftl_hd void __ftl_wait() {}
#else
__ftl_hd void __ftl_wait() {
  if (::__ftl_cuda_work.given != ::__ftl_cuda_work.waited_for) ::__ftl_cuda_host_sync();
}
#endif

using std::get;
using std::make_pair;
using std::make_tuple;
using std::pair;
using std::swap;
using std::tie;
using std::tuple;
using std::tuple_element;
using std::tuple_size;
template <class T> struct alignas(2 * sizeof(T)) complex {
  using value_type = T;
  T __re, __im;
  __THRUST_CX complex() : __re(), __im() {}
  __THRUST_CX complex(const T& re) : __re(re), __im() {}
  __THRUST_CX complex(const T& re, const T& im) : __re(re), __im(im) {}
  complex(const complex&) = default;
  template <class U> __THRUST_CX complex(const complex<U>& o) : __re(T(o.real())), __im(T(o.imag())) {}
  template <class U> __THRUST_CX complex(const std::complex<U>& o) : __re(T(o.real())), __im(T(o.imag())) {}
  complex& operator=(const complex&) = default;
  __THRUST_CX complex& operator=(const T& re) { __re = re, __im = T(); return *this; }
  template <class U>
  __THRUST_CX complex& operator=(const complex<U>& o) { __re = T(o.real()), __im = T(o.imag()); return *this; }
  template <class U>
  __THRUST_CX complex& operator=(const std::complex<U>& o) { __re = T(o.real()), __im = T(o.imag()); return *this; }
  __THRUST_CX T real() const { return __re; }
  __THRUST_CX T imag() const { return __im; }
  __THRUST_CX T real() const volatile { return __re; }
  __THRUST_CX T imag() const volatile { return __im; }
  __THRUST_CX void real(T v) { __re = v; }
  __THRUST_CX void imag(T v) { __im = v; }
  __THRUST_CX operator std::complex<T>() const { return std::complex<T>(__re, __im); }
  template <class U> __THRUST_CX complex& operator+=(const complex<U>& o) { return *this = *this + o; }
  template <class U> __THRUST_CX complex& operator-=(const complex<U>& o) { return *this = *this - o; }
  template <class U> __THRUST_CX complex& operator*=(const complex<U>& o) { return *this = *this * o; }
  template <class U> __THRUST_CX complex& operator/=(const complex<U>& o) { return *this = *this / o; }
  template <class U> requires std::is_arithmetic_v<U> __THRUST_CX complex& operator+=(const U& o) {
    __re += o;
    return *this;
  }
  template <class U> requires std::is_arithmetic_v<U> __THRUST_CX complex& operator-=(const U& o) {
    __re -= o;
    return *this;
  }
  template <class U> requires std::is_arithmetic_v<U> __THRUST_CX complex& operator*=(const U& o) {
    __re *= o, __im *= o;
    return *this;
  }
  template <class U> requires std::is_arithmetic_v<U> __THRUST_CX complex& operator/=(const U& o) {
    __re /= o, __im /= o;
    return *this;
  }
};
template <class A, class B> using __cx_t = std::common_type_t<A, B>;
template <class T>
__THRUST_CX std::complex<T> __cx_std(const complex<T>& z) { return std::complex<T>(z.real(), z.imag()); }
#define __FTL_CX_OPS(OP) \
  template <class A, class B> requires std::is_arithmetic_v<B> \
  __THRUST_CX complex<__cx_t<A, B>> operator OP(const complex<A>& a, const B& b) { \
    using T = __cx_t<A, B>; \
    return complex<T>(std::complex<T>(T(a.real()), T(a.imag())) OP T(b)); \
  } \
  template <class A, class B> requires std::is_arithmetic_v<A> \
  __THRUST_CX complex<__cx_t<A, B>> operator OP(const A& a, const complex<B>& b) { \
    using T = __cx_t<A, B>; \
    return complex<T>(T(a) OP std::complex<T>(T(b.real()), T(b.imag()))); \
  }
__FTL_CX_OPS(+) __FTL_CX_OPS(-) __FTL_CX_OPS(*)
#undef __FTL_CX_OPS
#define __FTL_CX_OP(OP, RE, IM) \
  template <class A, class B> \
  __THRUST_CX complex<__cx_t<A, B>> operator OP(const complex<A>& a, const complex<B>& b) { \
    using T = __cx_t<A, B>; \
    const T ar = a.real(), ai = a.imag(), br = b.real(), bi = b.imag(); \
    return complex<T>(RE, IM); \
  }
__FTL_CX_OP(+, ar + br, ai + bi) __FTL_CX_OP(-, ar - br, ai - bi) __FTL_CX_OP(*, ar * br - ai * bi, ar * bi + ai * br)
#undef __FTL_CX_OP
template <class A, class B> __THRUST_CX complex<__cx_t<A, B>> operator/(const complex<A>& a, const complex<B>& b) {
  using T = __cx_t<A, B>;
  const T k = T(1) / (std::abs(T(b.real())) + std::abs(T(b.imag())));
  const T ar = a.real() * k, ai = a.imag() * k, br = b.real() * k, bi = b.imag() * k, n = T(1) / (br * br + bi * bi);
  return complex<T>((ar * br + ai * bi) * n, (ai * br - ar * bi) * n);
}
template <class A, class B> requires std::is_arithmetic_v<B>
__THRUST_CX complex<__cx_t<A, B>> operator/(const complex<A>& a, const B& b) {
  using T = __cx_t<A, B>;
  return complex<T>(T(a.real()) / T(b), T(a.imag()) / T(b));
}
template <class A, class B> requires std::is_arithmetic_v<A>
__THRUST_CX complex<__cx_t<A, B>> operator/(const A& a, const complex<B>& b) {
  using T = __cx_t<A, B>;
  return complex<T>(T(a)) / complex<T>(b);
}
template <class T> __THRUST_CX complex<T> operator+(const complex<T>& z) { return z; }
template <class T> __THRUST_CX complex<T> operator-(const complex<T>& z) { return complex<T>(-z.real(), -z.imag()); }
template <class A, class B> __THRUST_CX bool operator==(const complex<A>& a, const complex<B>& b) {
  return a.real() == b.real() && a.imag() == b.imag();
}
template <class A, class B> __THRUST_CX bool operator==(const complex<A>& a, const std::complex<B>& b) {
  return a.real() == b.real() && a.imag() == b.imag();
}
template <class A, class B> requires std::is_arithmetic_v<B>
__THRUST_CX bool operator==(const complex<A>& a, const B& b) {
  return a.real() == b && a.imag() == A();
}
template <class T> __THRUST_CX T abs(const complex<T>& z) { return std::abs(__cx_std(z)); }
template <class T> __THRUST_CX T arg(const complex<T>& z) { return std::arg(__cx_std(z)); }
template <class T> __THRUST_CX T norm(const complex<T>& z) { return z.real() * z.real() + z.imag() * z.imag(); }
template <class T> __THRUST_CX complex<T> conj(const complex<T>& z) { return complex<T>(z.real(), -z.imag()); }
template <class T> __THRUST_CX complex<T> proj(const complex<T>& z) { return complex<T>(std::proj(__cx_std(z))); }
template <class A, class B> __THRUST_CX complex<__cx_t<A, B>> polar(const A& m, const B& t) {
  return complex<__cx_t<A, B>>(std::polar(__cx_t<A, B>(m), __cx_t<A, B>(t)));
}
template <class T> __THRUST_CX complex<T> polar(const T& m) { return complex<T>(m); }
#define __FTL_CX_FN(F) \
  template <class T> __THRUST_CX complex<T> F(const complex<T>& z) { return complex<T>(std::F(__cx_std(z))); }
__FTL_CX_FN(exp) __FTL_CX_FN(log) __FTL_CX_FN(log10) __FTL_CX_FN(sqrt)
__FTL_CX_FN(sin) __FTL_CX_FN(cos) __FTL_CX_FN(tan)
__FTL_CX_FN(sinh) __FTL_CX_FN(cosh) __FTL_CX_FN(tanh)
__FTL_CX_FN(asin) __FTL_CX_FN(acos) __FTL_CX_FN(atan)
__FTL_CX_FN(asinh) __FTL_CX_FN(acosh) __FTL_CX_FN(atanh)
#undef __FTL_CX_FN
template <class A, class B> __THRUST_CX complex<__cx_t<A, B>> pow(const complex<A>& x, const complex<B>& y) {
  using T = __cx_t<A, B>;
  return complex<T>(std::pow(std::complex<T>(__cx_std(x)), std::complex<T>(__cx_std(y))));
}
template <class A, class B> requires std::is_arithmetic_v<B>
__THRUST_CX complex<__cx_t<A, B>> pow(const complex<A>& x, const B& y) {
  using T = __cx_t<A, B>;
  return complex<T>(std::pow(std::complex<T>(__cx_std(x)), T(y)));
}
template <class A, class B> requires std::is_arithmetic_v<A>
__THRUST_CX complex<__cx_t<A, B>> pow(const A& x, const complex<B>& y) {
  using T = __cx_t<A, B>;
  return complex<T>(std::pow(T(x), std::complex<T>(__cx_std(y))));
}
template <class T, class C, class R>
std::basic_ostream<C, R>& operator<<(std::basic_ostream<C, R>& os, const complex<T>& z) { return os << __cx_std(z); }
template <class T, class C, class R> std::basic_istream<C, R>& operator>>(std::basic_istream<C, R>& is, complex<T>& z) {
  std::complex<T> t;
  is >> t;
  z = t;
  return is;
}

struct __ftl_policy {};
struct __ftl_host_policy : __ftl_policy {};
struct __ftl_device_policy : __ftl_policy {};
template <class Derived> struct host_execution_policy : __ftl_host_policy {};
template <class Derived> struct device_execution_policy : __ftl_device_policy {};
struct host_system_tag : host_execution_policy<host_system_tag> { using __ftl_own = host_system_tag; };
struct any_system_tag : device_execution_policy<any_system_tag> { using __ftl_own = any_system_tag; };
inline constexpr host_system_tag host{};
inline constexpr host_system_tag seq{};
namespace cuda {
inline char* __ftl_bytes(char* p) { return p; }
template <class A> struct __ftl_par_with;
struct par_t : device_execution_policy<par_t> {
  using __ftl_own = par_t;
  cudaStream_t stream_ = nullptr;
  bool wait_ = true;
  void* allocator_ = nullptr;
  void* (*allocate_)(void*, size_t) = nullptr;
  void (*deallocate_)(void*, void*, size_t) = nullptr;
  constexpr par_t() = default;
  constexpr explicit par_t(bool wait) : wait_(wait) {}
  constexpr par_t on(cudaStream_t s) const {
    par_t p = *this;
    return p.stream_ = s, p;
  }
  template <class A> par_t operator()(A& a) const {
    par_t p = *this;
    if constexpr (requires { __ftl_bytes(a.allocate(1)); a.deallocate(a.allocate(1), 1); }) {
      p.allocator_ = (void*)&a;
      p.allocate_ = [](void* allocator, size_t n) -> void* { return __ftl_bytes(((A*)allocator)->allocate(n)); };
      p.deallocate_ = [](void* allocator, void* data, size_t n) {
        using Pointer = decltype(((A*)allocator)->allocate(1));
        ((A*)allocator)->deallocate((Pointer)((char*)data), n);
      };
    }
    return p;
  }
  template <class A> requires std::is_empty_v<A> par_t operator()(const A&) const {
    static A same;
    return (*this)(same);
  }
  template <class A> requires(!std::is_empty_v<A> && !std::is_reference_v<A>)
  auto operator()(A&& a) const { return __ftl_par_with<A>(*this, a); }
  template <class... D> constexpr par_t after(D&&...) const { return *this; }
};
template <class A> struct __ftl_par_with : par_t {
  using __ftl_own = __ftl_par_with;
  A kept_;
  __ftl_par_with(const par_t& p, const A& a) : par_t(p), kept_(a) { par_t::operator=(p(kept_)); }
  __ftl_par_with(const __ftl_par_with& o) : __ftl_par_with(o, o.kept_) {}
  __ftl_par_with on(cudaStream_t s) const { return {par_t::on(s), kept_}; }
};
inline constexpr par_t par{};
inline constexpr par_t par_nosync{false};
inline cudaStream_t get_stream(const par_t& p) { return p.stream_; }
struct tag : device_execution_policy<tag> { using __ftl_own = tag; };
}
struct device_system_tag : device_execution_policy<device_system_tag> {
  using __ftl_own = device_system_tag;
  constexpr cuda::par_t on(cudaStream_t s) const { return cuda::par.on(s); }
  template <class A> auto operator()(A&& a) const { return cuda::par((A&&)a); }
  template <class... D> constexpr cuda::par_t after(D&&...) const { return cuda::par; }
};
inline constexpr device_system_tag device{};
namespace cuda { namespace experimental {} }
namespace cpp {
inline constexpr host_system_tag par{};
}
namespace system {
namespace cuda {
using ::thrust::cuda::par;
namespace experimental = ::thrust::cuda::experimental;
}
}
template <class P> struct __ftl_as : P { using __ftl_own = void; };
template <class P> constexpr bool __ftl_is_as = false;
template <class P> constexpr bool __ftl_is_as<__ftl_as<P>> = true;
template <class I> concept __ftl_not_policy = !std::is_base_of_v<__ftl_policy, std::remove_cvref_t<I>>;
template <class P>
concept __ftl_is_policy = std::is_base_of_v<__ftl_policy, std::remove_cvref_t<P>> &&
    !__ftl_is_as<std::remove_cvref_t<P>>;
template <class P> concept __ftl_own_policy = requires { requires std::is_same_v<typename P::__ftl_own, P>; };
template <class P> concept __ftl_custom = __ftl_is_policy<P> && !__ftl_own_policy<P>;
template <class P> __ftl_as<P>& __ftl_only(const P& p) { return static_cast<__ftl_as<P>&>(const_cast<P&>(p)); }

namespace system {
template <class> struct __ftl_code;
class system_error : public std::runtime_error {
  int value_;
  const void* category_ = nullptr;

 public:
  system_error(const char* what, cudaError_t e)
      : std::runtime_error(std::string(what) + ": " + ::cudaGetErrorName(e) + ": " + ::cudaGetErrorString(e)),
        value_(e) {}
  template <class Category> system_error(int e, const Category& c, const std::string& what = "")
      : std::runtime_error(what.empty() ? c.message(e) : what + ": " + c.message(e)), value_(e), category_(&c) {}
  template <class Code> requires(!std::is_base_of_v<system_error, Code>)
  system_error(Code e, const std::string& what = "")
      : system_error(__ftl_code<Code>::from(e).value(), __ftl_code<Code>::from(e).category(), what) {}
  template <class T = void> auto code() const { return __ftl_code<T>::of(value_, category_); }
};
}
using system::system_error;
[[noreturn, gnu::noinline]] inline void __ftl_fail(cudaError_t e, const char* what) { throw system_error(what, e); }
inline void __ftl_check(cudaError_t e, const char* what) {
  if (e != cudaSuccess) thrust::__ftl_fail(e, what);
}

inline void __ftl_bytes(void* to, const void* from, size_t n) {
  if (n) thrust::__ftl_check(::cudaMemcpy(to, from, n, cudaMemcpyDefault), "thrust: cannot copy");
}
template <class T> class device_ptr;
template <class T> class device_reference {
  T* pointer_;
  using V = std::remove_cv_t<T>;

 public:
  using value_type = V;
  using pointer = device_ptr<T>;
  __FTL_T_HD explicit device_reference(T* p, int) : pointer_(p) {}
  __FTL_T_HD explicit device_reference(const device_ptr<T>& p);
  device_reference(const device_reference&) = default;
  template <class U> requires(!std::is_same_v<U, T> && std::is_convertible_v<U*, T*>)
  __FTL_T_HD device_reference(const device_reference<U>& o) : pointer_(o.__raw()) {}
  __FTL_T_HD T* __raw() const { return pointer_; }
  __FTL_T_HD device_ptr<T> operator&() const;
  __FTL_T_HD V __get() const {
#ifdef __CUDA_ARCH__
    return *pointer_;
#else
    alignas(V) unsigned char b[sizeof(V)];
    __ftl_bytes(b, (const void*)pointer_, sizeof(V));
    return *(V*)b;
#endif
  }
  __FTL_T_HD void __set(const V& v) const {
#ifdef __CUDA_ARCH__
    *(V*)pointer_ = v;
#else
    __ftl_bytes((void*)pointer_, (const void*)std::addressof(v), sizeof(V));
#endif
  }
  __FTL_T_HD operator V() const { return __get(); }
  __FTL_T_HD const device_reference& operator=(const V& v) const requires(!std::is_const_v<T>) {
    return __set(v), *this;
  }
  __FTL_T_HD const device_reference& operator=(const device_reference& o) const requires(!std::is_const_v<T>) {
    return __set(o.__get()), *this;
  }
  __FTL_T_HD device_reference& operator=(const device_reference& o) requires(!std::is_const_v<T>) {
    return __set(o.__get()), *this;
  }
  template <class U> requires(!std::is_same_v<U, T> && !std::is_const_v<T> && std::is_convertible_v<U, V>)
  __FTL_T_HD const device_reference& operator=(const device_reference<U>& o) const {
    return __set((V)o.__get()), *this;
  }
#define __FTL_T_OP(OP) \
  template <class U> \
  __FTL_T_HD const device_reference& operator OP##=(const U& u) const requires(!std::is_const_v<T>) { \
    V v = __get(); \
    v OP##= u; \
    return __set(v), *this; \
  }
  __FTL_T_OP(+)
  __FTL_T_OP(-)
  __FTL_T_OP(*)
  __FTL_T_OP(/)
  __FTL_T_OP(%)
  __FTL_T_OP(&)
  __FTL_T_OP(|)
  __FTL_T_OP(^)
  __FTL_T_OP(<<)
  __FTL_T_OP(>>)
#undef __FTL_T_OP
  __FTL_T_HD const device_reference& operator++() const { return *this += 1; }
  __FTL_T_HD const device_reference& operator--() const { return *this -= 1; }
  __FTL_T_HD V operator++(int) const {
    const V v = __get();
    return *this += 1, v;
  }
  __FTL_T_HD V operator--(int) const {
    const V v = __get();
    return *this -= 1, v;
  }
  __FTL_T_HD void swap(device_reference o) const {
    const V v = __get();
    __set(o.__get()), o.__set(v);
  }
  friend __FTL_T_HD void swap(device_reference a, device_reference b) { a.swap(b); }
  template <class C, class R>
  friend std::basic_ostream<C, R>& operator<<(std::basic_ostream<C, R>& s, const device_reference& r) {
    return s << r.__get();
  }
};
template <class T> class device_ptr {
  T* pointer_ = nullptr;

 public:
  using element_type = T;
  using value_type = std::remove_cv_t<T>;
  using difference_type = ptrdiff_t;
  using pointer = device_ptr;
  using reference = std::conditional_t<std::is_void_v<T>, void, device_reference<T>>;
  using raw_pointer = T*;
  using iterator_category = std::random_access_iterator_tag;
  device_ptr() = default;
  __FTL_T_HD device_ptr(std::nullptr_t) {}
  template <class U> requires std::is_convertible_v<U*, T*> __FTL_T_HD explicit device_ptr(U* p) : pointer_(p) {}
  template <class U> requires std::is_convertible_v<U*, T*>
  __FTL_T_HD device_ptr(const device_ptr<U>& o) : pointer_(o.get()) {}
  __FTL_T_HD T* get() const { return pointer_; }
  __FTL_T_HD reference operator*() const requires(!std::is_void_v<T>) { return reference(pointer_, 0); }
#ifdef __CUDA_ARCH__
  __FTL_T_HD T* operator->() const { return pointer_; }
#endif
  __FTL_T_HD reference operator[](ptrdiff_t i) const requires(!std::is_void_v<T>) { return reference(pointer_ + i, 0); }
  __FTL_T_HD explicit operator bool() const { return pointer_ != nullptr; }
  __FTL_T_HD device_ptr& operator+=(ptrdiff_t n) { return pointer_ += n, *this; }
  __FTL_T_HD device_ptr& operator-=(ptrdiff_t n) { return pointer_ -= n, *this; }
  __FTL_T_HD device_ptr& operator++() { return ++pointer_, *this; }
  __FTL_T_HD device_ptr& operator--() { return --pointer_, *this; }
  __FTL_T_HD device_ptr operator++(int) { return device_ptr(pointer_++); }
  __FTL_T_HD device_ptr operator--(int) { return device_ptr(pointer_--); }
  friend __FTL_T_HD device_ptr operator+(device_ptr a, ptrdiff_t n) { return a += n; }
  friend __FTL_T_HD device_ptr operator+(ptrdiff_t n, device_ptr a) { return a += n; }
  friend __FTL_T_HD device_ptr operator-(device_ptr a, ptrdiff_t n) { return a -= n; }
  friend __FTL_T_HD ptrdiff_t operator-(device_ptr a, device_ptr b) { return a.pointer_ - b.pointer_; }
  friend __FTL_T_HD bool operator==(device_ptr a, device_ptr b) { return a.pointer_ == b.pointer_; }
  friend __FTL_T_HD auto operator<=>(device_ptr a, device_ptr b) { return a.pointer_ <=> b.pointer_; }
};
inline char* __ftl_bytes(const device_ptr<char>& p) { return p.get(); }
template <class T> __FTL_T_HD device_reference<T>::device_reference(const device_ptr<T>& p) : pointer_(p.get()) {}
template <class T> __FTL_T_HD device_ptr<T> device_reference<T>::operator&() const { return device_ptr<T>(pointer_); }
template <class R> struct __ftl_seen { using type = R; };
template <class T> struct __ftl_seen<device_reference<T>> { using type = T&; };
template <class T> __FTL_T_HD device_ptr<T> device_pointer_cast(T* p) { return device_ptr<T>(p); }
template <class T> __FTL_T_HD device_ptr<T> device_pointer_cast(const device_ptr<T>& p) { return p; }
template <class T> __FTL_T_HD T* raw_pointer_cast(T* p) { return p; }
template <class P> __FTL_T_HD auto raw_pointer_cast(P p) -> decltype(p.get()) { return p.get(); }
template <class T> __FTL_T_HD T& raw_reference_cast(T& r) { return r; }
template <class T> __FTL_T_HD T& raw_reference_cast(const device_reference<T>& r) { return *r.__raw(); }

inline void* __ftl_device_alloc(size_t bytes) {
  void* p = nullptr;
  if (bytes && ::cudaMalloc(&p, bytes) != cudaSuccess) {
    ::cudaGetLastError();
    throw std::bad_alloc();
  }
  return p;
}
inline device_ptr<void> device_malloc(size_t bytes) { return device_ptr<void>(__ftl_device_alloc(bytes)); }
template <class T>
device_ptr<T> device_malloc(size_t n) { return device_ptr<T>((T*)__ftl_device_alloc(n * sizeof(T))); }
template <class T> void device_free(device_ptr<T> p) { ::cudaFree((void*)p.get()); }
template <class T> struct __ftl_staged {
  T* data;
  explicit __ftl_staged(size_t n) : data((T*)::operator new((n ? n : 1) * sizeof(T), std::align_val_t(64))) {}
  __ftl_staged(const __ftl_staged&) = delete;
  ~__ftl_staged() { ::operator delete((void*)data, std::align_val_t(64)); }
};
template <class T> device_ptr<T> device_new(size_t n = 1) {
  T* p = (T*)__ftl_device_alloc(n * sizeof(T));
  __ftl_staged<T> v(n);
  std::uninitialized_value_construct_n(v.data, n);
  __ftl_bytes((void*)p, v.data, n * sizeof(T));
  return device_ptr<T>(p);
}
template <class T> void device_delete(device_ptr<T> p, size_t n = 1) { ::cudaFree((void*)p.get()); }
template <class D, class V, class R> struct __ftl_iter {
  using value_type = V;
  using reference = R;
  using difference_type = ptrdiff_t;
  using pointer = void;
  using iterator_category = std::random_access_iterator_tag;
  __FTL_T_HD D& self() { return *(D*)this; }
  __FTL_T_HD const D& self() const { return *(const D*)this; }
  __FTL_T_HD D& operator++() { return self().step(1), self(); }
  __FTL_T_HD D& operator--() { return self().step(-1), self(); }
  __FTL_T_HD D operator++(int) {
    D o = self();
    self().step(1);
    return o;
  }
  __FTL_T_HD D operator--(int) {
    D o = self();
    self().step(-1);
    return o;
  }
  __FTL_T_HD D& operator+=(ptrdiff_t n) { return self().step(n), self(); }
  __FTL_T_HD D& operator-=(ptrdiff_t n) { return self().step(-n), self(); }
  __FTL_T_HD R operator[](ptrdiff_t n) const { return *(self() + n); }
  friend __FTL_T_HD D operator+(D a, ptrdiff_t n) { return a.step(n), a; }
  friend __FTL_T_HD D operator+(ptrdiff_t n, D a) { return a.step(n), a; }
  friend __FTL_T_HD D operator-(D a, ptrdiff_t n) { return a.step(-n), a; }
  friend __FTL_T_HD ptrdiff_t operator-(const D& a, const D& b) { return a.distance(b); }
  friend __FTL_T_HD bool operator==(const D& a, const D& b) { return a.distance(b) == 0; }
  friend __FTL_T_HD bool operator!=(const D& a, const D& b) { return a.distance(b) != 0; }
  friend __FTL_T_HD bool operator<(const D& a, const D& b) { return a.distance(b) < 0; }
  friend __FTL_T_HD bool operator>(const D& a, const D& b) { return a.distance(b) > 0; }
  friend __FTL_T_HD bool operator<=(const D& a, const D& b) { return a.distance(b) <= 0; }
  friend __FTL_T_HD bool operator>=(const D& a, const D& b) { return a.distance(b) >= 0; }
};
template <class T>
struct universal_ptr : __ftl_iter<universal_ptr<T>, std::remove_cv_t<T>, std::add_lvalue_reference_t<T>> {
  using element_type = T;
  using pointer = universal_ptr;
  T* pointer_ = nullptr;
  universal_ptr() = default;
  __FTL_T_HD universal_ptr(std::nullptr_t) {}
  template <class U> requires std::is_convertible_v<U*, T*> __FTL_T_HD explicit universal_ptr(U* p) : pointer_(p) {}
  template <class U> requires std::is_convertible_v<U*, T*>
  __FTL_T_HD universal_ptr(const universal_ptr<U>& o) : pointer_(o.pointer_) {}
  __FTL_T_HD T* get() const { return pointer_; }
  __FTL_T_HD std::add_lvalue_reference_t<T> operator*() const { return *pointer_; }
  __FTL_T_HD T* operator->() const { return pointer_; }
  __FTL_T_HD std::add_lvalue_reference_t<T> operator[](ptrdiff_t i) const { return pointer_[i]; }
  __FTL_T_HD explicit operator bool() const { return pointer_ != nullptr; }
  __FTL_T_HD void step(ptrdiff_t n) { pointer_ += n; }
  __FTL_T_HD ptrdiff_t distance(const universal_ptr& o) const { return pointer_ - o.pointer_; }
};
#define __FTL_T_ALLOCATOR(NAME, POINTER, REFERENCE, ALLOCATE, FREE) \
  template <class T> struct NAME { \
    using value_type = T; \
    using pointer = POINTER<T>; \
    using const_pointer = POINTER<const T>; \
    using reference = REFERENCE<T>; \
    using const_reference = REFERENCE<const T>; \
    using size_type = size_t; \
    using difference_type = ptrdiff_t; \
    template <class U> struct rebind { using other = NAME<U>; }; \
    NAME() = default; \
    template <class U> NAME(const NAME<U>&) {} \
    pointer allocate(size_t n) { \
      void* p = nullptr; \
      if (n && ALLOCATE != cudaSuccess) ::cudaGetLastError(), throw std::bad_alloc(); \
      return pointer((T*)p); \
    } \
    void deallocate(pointer p, size_t) { ::FREE((void*)thrust::raw_pointer_cast(p)); } \
    size_t max_size() const { return (size_t)-1 / sizeof(T); } \
    bool operator==(const NAME&) const { return true; } \
  };
template <class T> using __ftl_pointer = T*;
template <class T> using __ftl_reference = T&;
__FTL_T_ALLOCATOR(device_malloc_allocator, device_ptr, device_reference, ::cudaMalloc(&p, n * sizeof(T)), cudaFree)
__FTL_T_ALLOCATOR(universal_allocator, universal_ptr, __ftl_reference, ::cudaMallocManaged(&p, n * sizeof(T)), cudaFree)
__FTL_T_ALLOCATOR(universal_host_pinned_allocator, universal_ptr, __ftl_reference, ::cudaMallocHost(&p, n * sizeof(T)),
                  cudaFreeHost)
namespace cuda {
namespace experimental {
__FTL_T_ALLOCATOR(pinned_allocator, __ftl_pointer, __ftl_reference, ::cudaMallocHost(&p, n * sizeof(T)), cudaFreeHost)
}
}
#undef __FTL_T_ALLOCATOR
template <class T> using device_allocator = device_malloc_allocator<T>;

template <class I> using iterator_value_t = typename std::iterator_traits<I>::value_type;
template <class V, class O, class T = iterator_value_t<O>>
using __ftl_group_sum_t =
    plus<std::conditional_t<std::is_arithmetic_v<iterator_value_t<V>> && std::is_arithmetic_v<T>, T, void>>;

struct no_init_t {};
inline constexpr no_init_t no_init{};
using default_init_t = no_init_t;
inline constexpr no_init_t default_init{};

template <class I> struct __ftl_plain { static constexpr bool is = false; };
template <class T>
struct __ftl_plain<T*> {
  static constexpr bool is = true;
  static const void* at(T* p) { return (const void*)p; }
};
template <class T>
struct __ftl_plain<device_ptr<T>> {
  static constexpr bool is = true;
  static const void* at(device_ptr<T> p) { return (const void*)p.get(); }
};
template <class T>
struct __ftl_plain<universal_ptr<T>> {
  static constexpr bool is = true;
  static const void* at(universal_ptr<T> p) { return (const void*)p.get(); }
};
template <class I> requires(std::is_class_v<I> && std::contiguous_iterator<I>) struct __ftl_plain<I> {
  static constexpr bool is = true;
  static const void* at(I p) { return (const void*)std::to_address(p); }
};
template <class I> concept __ftl_from_facade = requires { typename I::__ftl_system; };
template <class I> constexpr bool __ftl_on_device = false;
template <class T> constexpr bool __ftl_on_device<device_ptr<T>> = true;
template <__ftl_from_facade I>
constexpr bool __ftl_on_device<I> = std::is_base_of_v<__ftl_device_policy, typename I::__ftl_system>;
template <class I> concept __ftl_input = requires { typename std::iterator_traits<I>::iterator_category; };
template <class I> constexpr bool __ftl_universal = false;
template <class T> constexpr bool __ftl_universal<universal_ptr<T>> = true;
template <class I, class O> void __ftl_copy_late(I a, I b, O o);

enum __ftl_memory { OnHost, OnDevice, Universal };
template <class T, __ftl_memory M, class Alloc> class __ftl_vector {
  static constexpr bool Device = M == OnDevice;
  static constexpr bool FilledAsBytes = Device || (M == Universal && std::is_trivially_copyable_v<T>);
  using Allocator = typename std::allocator_traits<Alloc>::template rebind_alloc<T>;
  T* data_ = nullptr;
  size_t size_ = 0, capacity_ = 0;
  [[no_unique_address]] Allocator allocator_;

  T* allocate(size_t n) { return thrust::raw_pointer_cast(allocator_.allocate(n)); }
  void deallocate(T* p) {
    if (p) allocator_.deallocate(typename std::allocator_traits<Allocator>::pointer(p), capacity_);
  }
  void reallocate(size_t capacity) {
    __ftl_wait();
#ifndef __CUDA_ARCH__
    if (M == Universal && size_) ::__ftl_cuda_other_contexts_sync();
#endif
    T* moved = capacity ? allocate(capacity) : nullptr;
    if constexpr (Device) {
      __ftl_bytes((void*)moved, (const void*)data_, size_ * sizeof(T));
    } else {
      std::uninitialized_move_n(data_, size_, moved);
      std::destroy_n(data_, size_);
    }
    deallocate(data_);
    data_ = moved, capacity_ = capacity;
  }
  static void copy_through_host(T* to, const void* from, size_t n) {
    __ftl_staged<T> items(n);
    __ftl_bytes((void*)items.data, from, n * sizeof(T));
    __ftl_bytes((void*)to, (const void*)items.data, n * sizeof(T));
  }
  void assign_plain(const void* from, size_t n, bool both_on_host) {
    if (n > capacity_) reallocate(n);
    size_ = n;
    __ftl_wait();
    if (both_on_host) {
      if (n) memmove((void*)data_, from, n * sizeof(T));
    } else if (from >= data_ && from < data_ + capacity_) {
      copy_through_host(data_, from, n);
    } else {
      __ftl_bytes((void*)data_, from, n * sizeof(T));
    }
  }
  template <class F> void on_host(size_t from, size_t room, F edit) {
    const size_t count = size_ - from;
    __ftl_staged<T> items(count + room);
    __ftl_bytes((void*)items.data, (const void*)(data_ + from), count * sizeof(T));
    const size_t new_count = edit(items.data, count);
    if (from + new_count > capacity_) reallocate(std::max(from + new_count, capacity_ * 2));
    __ftl_bytes((void*)(data_ + from), (const void*)items.data, new_count * sizeof(T));
    size_ = from + new_count;
  }
  void fill_new(size_t n, const T& value) {
    const size_t count = n - size_;
    if constexpr (std::is_trivially_copyable_v<T>) {
      const unsigned char* bytes = (const unsigned char*)std::addressof(value);
      if (std::all_of(bytes, bytes + sizeof(T), [&](unsigned char byte) { return byte == bytes[0]; })) {
        if (!count) return;
        thrust::__ftl_check(::cudaMemset((void*)(data_ + size_), bytes[0], count * sizeof(T)), "thrust: cannot fill");
        return;
      }
    }
    const size_t part = std::min(count, std::max<size_t>(1, (1u << 20) / sizeof(T)));
    __ftl_staged<T> items(part);
    std::uninitialized_fill_n(items.data, part, value);
    for (size_t i = 0; i < count; i += part)
      __ftl_bytes((void*)(data_ + size_ + i), (const void*)items.data, std::min(part, count - i) * sizeof(T));
  }

 public:
  using value_type = T;
  using allocator_type = Allocator;
  using size_type = size_t;
  using difference_type = ptrdiff_t;
  using reference = std::conditional_t<Device, device_reference<T>, T&>;
  using const_reference = std::conditional_t<Device, device_reference<const T>, const T&>;
  using iterator = std::conditional_t<Device, device_ptr<T>, std::conditional_t<M == Universal, universal_ptr<T>, T*>>;
  using const_iterator = std::conditional_t<Device, device_ptr<const T>,
                                            std::conditional_t<M == Universal, universal_ptr<const T>, const T*>>;
  using pointer = std::conditional_t<Device, device_ptr<T>, std::conditional_t<M == Universal, universal_ptr<T>, T*>>;
  using const_pointer = std::conditional_t<Device, device_ptr<const T>,
                                           std::conditional_t<M == Universal, universal_ptr<const T>, const T*>>;
  using reverse_iterator = std::reverse_iterator<iterator>;
  using const_reverse_iterator = std::reverse_iterator<const_iterator>;

  __ftl_vector() = default;
  explicit __ftl_vector(size_t n) { resize(n); }
  __ftl_vector(size_t n, no_init_t) { resize(n); }
  __ftl_vector(size_t n, const T& v) { resize(n, v); }
  template <__ftl_input I> __ftl_vector(I a, I b) { assign(a, b); }
  __ftl_vector(std::initializer_list<T> l) { assign(l.begin(), l.end()); }
  __ftl_vector(const __ftl_vector& o) : allocator_(o.allocator_) { assign(o.begin(), o.end()); }
  __ftl_vector(__ftl_vector&& o) noexcept : allocator_(o.allocator_) { swap(o); }
  template <class U, __ftl_memory N, class A> requires(!std::is_same_v<__ftl_vector<U, N, A>, __ftl_vector>)
  explicit(!std::is_same_v<U, T>) __ftl_vector(const __ftl_vector<U, N, A>& o) { assign(o.begin(), o.end()); }
  explicit __ftl_vector(const Allocator& a) : allocator_(a) {}
  __ftl_vector(size_t n, const Allocator& a) : allocator_(a) { resize(n); }
  __ftl_vector(size_t n, const T& v, const Allocator& a) : allocator_(a) { resize(n, v); }
  template <__ftl_input I> __ftl_vector(I first, I last, const Allocator& a) : allocator_(a) { assign(first, last); }
  __ftl_vector(const __ftl_vector& o, const Allocator& a) : allocator_(a) { assign(o.begin(), o.end()); }
  template <class U, class A> __ftl_vector(const std::vector<U, A>& o) { assign(o.begin(), o.end()); }
  ~__ftl_vector() {
    if constexpr (!Device) std::destroy_n(data_, size_);
    deallocate(data_);
  }
  __ftl_vector& operator=(const __ftl_vector& o) {
    if (this != &o) assign(o.begin(), o.end());
    return *this;
  }
  __ftl_vector& operator=(__ftl_vector&& o) noexcept { return swap(o), *this; }
  template <class U, __ftl_memory N, class A>
  __ftl_vector& operator=(const __ftl_vector<U, N, A>& o) { return assign(o.begin(), o.end()), *this; }
  template <class U, class A>
  __ftl_vector& operator=(const std::vector<U, A>& o) { return assign(o.begin(), o.end()), *this; }
  __ftl_vector& operator=(std::initializer_list<T> l) { return assign(l.begin(), l.end()), *this; }

  template <__ftl_input I> void assign(I a, I b) {
    clear();
    if constexpr (__ftl_plain<I>::is && std::is_trivially_copyable_v<T> && std::is_same_v<iterator_value_t<I>, T>) {
      const bool both_on_host = M == OnHost && !__ftl_on_device<I> && !__ftl_universal<I>;
      return assign_plain(__ftl_plain<I>::at(a), (size_t)(b - a), both_on_host);
    }
    if constexpr (__ftl_on_device<I>) return resize((size_t)(b - a)), __ftl_copy_late(a, b, begin());
    if constexpr (Device) {
      __ftl_vector<T, OnHost, std::allocator<T>> v;
      v.assign(a, b);
      if (v.size() > capacity_) reallocate(v.size());
      size_ = v.size();
      return __ftl_bytes((void*)data_, (const void*)v.data(), size_ * sizeof(T));
    }
    if constexpr (std::random_access_iterator<I>) reserve((size_t)(b - a));
    for (; a != b; ++a) push_back((T)*a);
  }
  void assign(size_t n, const T& v) {
    clear();
    resize(n, v);
  }
  void reserve(size_t n) {
    if (n > capacity_) reallocate(n);
  }
  void resize(size_t n) {
    __ftl_wait();
    if (n > capacity_) reallocate(n);
    if (n > size_) {
      if constexpr (!FilledAsBytes) {
        std::uninitialized_value_construct_n(data_ + size_, n - size_);
      } else if constexpr (std::is_trivially_default_constructible_v<T> && !std::is_member_pointer_v<T>) {
        thrust::__ftl_check(::cudaMemset((void*)(data_ + size_), 0, (n - size_) * sizeof(T)), "thrust: cannot fill");
      } else {
        fill_new(n, T());
      }
    } else if constexpr (!Device) {
      std::destroy_n(data_ + n, size_ - n);
    }
    size_ = n;
  }
  void resize(size_t n, no_init_t) { resize(n); }
  void resize(size_t n, const T& v) {
    __ftl_wait();
    const T x = v;
    if (n > capacity_) reallocate(n);
    if constexpr (FilledAsBytes) {
      if (n > size_) fill_new(n, x);
    } else if (n > size_) {
      std::uninitialized_fill_n(data_ + size_, n - size_, x);
    } else {
      std::destroy_n(data_ + n, size_ - n);
    }
    size_ = n;
  }
  void shrink_to_fit() {
    if (capacity_ > size_) reallocate(size_);
  }
  void clear() {
    if constexpr (!Device) std::destroy_n(data_, size_);
    size_ = 0;
  }
  void push_back(const T& v) {
    __ftl_wait();
    const T x = v;
    if (size_ == capacity_) reallocate(capacity_ ? capacity_ * 2 : 16);
    if constexpr (Device) __ftl_bytes((void*)(data_ + size_), (const void*)std::addressof(x), sizeof(T));
    else ::new ((void*)(data_ + size_)) T(x);
    ++size_;
  }
  void pop_back() {
    --size_;
    if constexpr (!Device) std::destroy_at(data_ + size_);
  }
  iterator insert(const_iterator at, const T& v) {
    if constexpr (Device) {
      return insert(at, 1, v);
    } else {
      const size_t i = (size_t)(at - cbegin());
      push_back(v);
      std::rotate(data_ + i, data_ + size_ - 1, data_ + size_);
      return begin() + i;
    }
  }
  iterator insert(const_iterator at, size_t m, const T& v) {
    const size_t i = (size_t)(at - cbegin());
    const T x = v;
    if constexpr (Device) {
      on_host(i, m, [&](T* p, size_t k) {
        memmove((void*)(p + m), (const void*)p, k * sizeof(T));
        std::uninitialized_fill_n(p, m, x);
        return k + m;
      });
    } else {
      resize(size_ + m, x);
      std::rotate(data_ + i, data_ + size_ - m, data_ + size_);
    }
    return begin() + i;
  }
  template <__ftl_input I> void insert(const_iterator at, I a, I b) {
    const size_t i = (size_t)(at - cbegin()), old = size_;
    if constexpr (Device) {
      __ftl_vector<T, OnHost, std::allocator<T>> v;
      v.assign(a, b);
      const size_t m = v.size();
      on_host(i, m, [&](T* p, size_t k) {
        memmove((void*)(p + m), (const void*)p, k * sizeof(T));
        memcpy((void*)p, (const void*)v.data(), m * sizeof(T));
        return k + m;
      });
    } else {
      for (; a != b; ++a) push_back((T)*a);
      std::rotate(data_ + i, data_ + old, data_ + size_);
    }
  }
  iterator erase(const_iterator a, const_iterator b) {
    const size_t i = (size_t)(a - cbegin()), k = (size_t)(b - a);
    if constexpr (Device) {
      const size_t rest = size_ - i - k;
      if (k && rest) copy_through_host(data_ + i, data_ + i + k, rest);
    } else {
      if (k) std::move(data_ + i + k, data_ + size_, data_ + i);
      std::destroy_n(data_ + size_ - k, k);
    }
    size_ -= k;
    return begin() + i;
  }
  iterator erase(const_iterator a) { return erase(a, a + 1); }
  void swap(__ftl_vector& o) noexcept {
    std::swap(data_, o.data_);
    std::swap(size_, o.size_);
    std::swap(capacity_, o.capacity_);
    std::swap(allocator_, o.allocator_);
  }
  Allocator get_allocator() const { return allocator_; }

  size_t size() const { return size_; }
  size_t capacity() const { return capacity_; }
  size_t max_size() const { return (size_t)-1 / sizeof(T); }
  bool empty() const { return size_ == 0; }
  reference operator[](size_t i) {
    if constexpr (Device) return reference(data_ + i, 0);
    else return data_[i];
  }
  const_reference operator[](size_t i) const {
    if constexpr (Device) return const_reference(data_ + i, 0);
    else return data_[i];
  }
  reference at(size_t i) {
    if (i >= size_) throw std::out_of_range("thrust vector::at");
    return (*this)[i];
  }
  const_reference at(size_t i) const {
    if (i >= size_) throw std::out_of_range("thrust vector::at");
    return (*this)[i];
  }
  reference front() { return (*this)[0]; }
  reference back() { return (*this)[size_ - 1]; }
  const_reference front() const { return (*this)[0]; }
  const_reference back() const { return (*this)[size_ - 1]; }
  pointer data() { return pointer(data_); }
  const_pointer data() const { return const_pointer(data_); }
  iterator begin() { return iterator(data_); }
  iterator end() { return iterator(data_ + size_); }
  const_iterator begin() const { return const_iterator(data_); }
  const_iterator end() const { return const_iterator(data_ + size_); }
  const_iterator cbegin() const { return const_iterator(data_); }
  const_iterator cend() const { return const_iterator(data_ + size_); }
  reverse_iterator rbegin() { return reverse_iterator(end()); }
  reverse_iterator rend() { return reverse_iterator(begin()); }
  const_reverse_iterator rbegin() const { return const_reverse_iterator(end()); }
  const_reverse_iterator rend() const { return const_reverse_iterator(begin()); }
};
template <class T, __ftl_memory M, class A> auto __ftl_here(const __ftl_vector<T, M, A>& v) {
  return __ftl_vector<T, OnHost, std::allocator<T>>(v.begin(), v.end());
}
template <class T, class A>
const __ftl_vector<T, OnHost, A>& __ftl_here(const __ftl_vector<T, OnHost, A>& v) { return v; }
template <class T, __ftl_memory M, class A, __ftl_memory N, class B>
bool operator==(const __ftl_vector<T, M, A>& a, const __ftl_vector<T, N, B>& b) {
  if (a.size() != b.size()) return false;
  const auto &x = __ftl_here(a), &y = __ftl_here(b);
  return std::equal(x.begin(), x.end(), y.begin());
}
template <class T, __ftl_memory M, class A> bool operator==(const __ftl_vector<T, M, A>& a, const std::vector<T>& b) {
  if (a.size() != b.size()) return false;
  const auto& x = __ftl_here(a);
  return std::equal(b.begin(), b.end(), x.begin());
}
template <class T, __ftl_memory M, class A>
bool operator==(const std::vector<T>& b, const __ftl_vector<T, M, A>& a) { return a == b; }
#define __FTL_T_VECTOR(NAME, MEMORY, ALLOCATOR) \
  template <class T, class Alloc = ALLOCATOR<T>> class NAME : public __ftl_vector<T, MEMORY, Alloc> { \
   public: \
    using __ftl_vector<T, MEMORY, Alloc>::__ftl_vector; \
    using __ftl_vector<T, MEMORY, Alloc>::operator=; \
    NAME() = default; \
    template <class U, __ftl_memory N, class A> \
    NAME(const __ftl_vector<U, N, A>& o) { this->assign(o.begin(), o.end()); } \
  };
__FTL_T_VECTOR(host_vector, OnHost, std::allocator)
__FTL_T_VECTOR(device_vector, OnDevice, device_allocator)
__FTL_T_VECTOR(universal_vector, Universal, universal_allocator)
template <class T> using universal_host_pinned_vector = universal_vector<T, universal_host_pinned_allocator<T>>;
#undef __FTL_T_VECTOR

using std::bit_and;
using std::bit_or;
using std::bit_xor;
using std::divides;
using std::equal_to;
using std::greater;
using std::greater_equal;
using std::less;
using std::less_equal;
using std::logical_and;
using std::logical_not;
using std::logical_or;
using std::minus;
using std::modulus;
using std::multiplies;
using std::negate;
using std::not_equal_to;
using std::plus;
template <class T> struct numeric_limits : std::numeric_limits<T> {};
template <class T, class F> __FTL_T_HD T min(const T& a, const T& b, F less) { return less(b, a) ? b : a; }
template <class T> __FTL_T_HD T min(const T& a, const T& b) { return b < a ? b : a; }
template <class T, class F> __FTL_T_HD T max(const T& a, const T& b, F less) { return less(a, b) ? b : a; }
template <class T> __FTL_T_HD T max(const T& a, const T& b) { return a < b ? b : a; }
namespace placeholders {
template <int Index> struct Argument {
  template <class... Args> __FTL_T_HD constexpr decltype(auto) operator()(Args&&... args) const {
    return std::get<Index>(std::forward_as_tuple(std::forward<Args>(args)...));
  }
};
inline constexpr Argument<0> _1{};
inline constexpr Argument<1> _2{};
inline constexpr Argument<2> _3{};
inline constexpr Argument<3> _4{};
inline constexpr Argument<4> _5{};
inline constexpr Argument<5> _6{};
inline constexpr Argument<6> _7{};
inline constexpr Argument<7> _8{};
inline constexpr Argument<8> _9{};
inline constexpr Argument<9> _10{};

template <class Function> struct Expression {
  Function apply;
  template <class... Args> __FTL_T_HD constexpr decltype(auto) operator()(Args&&... args) const {
    return apply(std::forward<Args>(args)...);
  }
};
template <class T> inline constexpr bool is_expression = false;
template <int Index> inline constexpr bool is_expression<Argument<Index>> = true;
template <class Function> inline constexpr bool is_expression<Expression<Function>> = true;

template <class T, class... Args> __FTL_T_HD constexpr decltype(auto) evaluate(const T& operand, Args&... args) {
  if constexpr (is_expression<T>) return operand(args...);
  else return (operand);
}

#define __FTL_T_BINARY(OP) \
  template <class Left, class Right> requires(is_expression<Left> || is_expression<Right>) \
  __FTL_T_HD constexpr auto operator OP(Left left, Right right) { \
    return Expression{[=] __host__ __device__ (auto&&... args) { \
      return evaluate(left, args...) OP evaluate(right, args...); \
    }}; \
  }
__FTL_T_BINARY(+)
__FTL_T_BINARY(-)
__FTL_T_BINARY(*)
__FTL_T_BINARY(/)
__FTL_T_BINARY(%)
__FTL_T_BINARY(==)
__FTL_T_BINARY(!=)
__FTL_T_BINARY(<)
__FTL_T_BINARY(>)
__FTL_T_BINARY(<=)
__FTL_T_BINARY(>=)
__FTL_T_BINARY(&)
__FTL_T_BINARY(|)
__FTL_T_BINARY(^)
__FTL_T_BINARY(<<)
__FTL_T_BINARY(>>)
__FTL_T_BINARY(&&)
__FTL_T_BINARY(||)
#undef __FTL_T_BINARY

#define __FTL_T_UNARY(OP) \
  template <class T> requires(is_expression<T>) __FTL_T_HD constexpr auto operator OP(T operand) { \
    return Expression{[=] __host__ __device__ (auto&&... args) { return OP evaluate(operand, args...); }}; \
  }
__FTL_T_UNARY(+)
__FTL_T_UNARY(-)
__FTL_T_UNARY(!)
__FTL_T_UNARY(~)
#undef __FTL_T_UNARY
}

template <class T = void> struct identity {
  __FTL_T_HD constexpr const T& operator()(const T& v) const { return v; }
  template <class U> requires(!std::is_lvalue_reference_v<U> ||
                              !std::is_convertible_v<std::remove_reference_t<U>*, const T*>)
  __FTL_T_HD constexpr T operator()(U&& v) const { return (U&&)v; }
};
template <> struct identity<void> {
  template <class U> __FTL_T_HD constexpr U&& operator()(U&& v) const { return (U&&)v; }
};
template <class T = void> struct maximum {
  __FTL_T_HD constexpr T operator()(const T& a, const T& b) const { return a < b ? b : a; }
};
template <> struct maximum<void> {
  template <class T, class U>
  __FTL_T_HD constexpr auto operator()(const T& a, const U& b) const { return a < b ? b : a; }
};
template <class T = void> struct minimum {
  __FTL_T_HD constexpr T operator()(const T& a, const T& b) const { return a < b ? a : b; }
};
template <> struct minimum<void> {
  template <class T, class U>
  __FTL_T_HD constexpr auto operator()(const T& a, const U& b) const { return a < b ? a : b; }
};
template <class T = void> struct square {
  __FTL_T_HD constexpr T operator()(const T& a) const { return a * a; }
};
template <> struct square<void> {
  template <class T> __FTL_T_HD constexpr T operator()(const T& a) const { return a * a; }
};
template <class A, class R> struct unary_function {
  using argument_type = A;
  using result_type = R;
};
template <class A, class B, class R> struct binary_function {
  using first_argument_type = A;
  using second_argument_type = B;
  using result_type = R;
};
template <class F> struct __ftl_not {
  F function;
  template <class... A> __FTL_T_HD bool operator()(A&&... a) { return !function((A&&)a...); }
  template <class... A> __FTL_T_HD bool operator()(A&&... a) const { return !function((A&&)a...); }
};
template <class F> __FTL_T_HD __ftl_not<F> not_fn(F f) { return {f}; }

template <class I> using iterator_traits = std::iterator_traits<I>;
template <class I> struct iterator_value { using type = iterator_value_t<I>; };
template <class I> struct iterator_difference { using type = ptrdiff_t; };
template <class I> struct iterator_pointer { using type = typename std::iterator_traits<I>::pointer; };
template <class I> struct iterator_reference { using type = std::iter_reference_t<I>; };
template <class I> using iterator_difference_t = ptrdiff_t;
template <class I> using iterator_pointer_t = typename iterator_pointer<I>::type;
template <class I> using iterator_reference_t = typename iterator_reference<I>::type;
template <class I> using __ftl_ref_t = decltype(*std::declval<const I&>());

template <class T, class S = void, class A = void, class B = void>
struct counting_iterator : __ftl_iter<counting_iterator<T, S, A, B>, T, T> {
  T value_{};
  counting_iterator() = default;
  __FTL_T_HD explicit counting_iterator(T value) : value_(value) {}
  __FTL_T_HD T operator*() const { return value_; }
  __FTL_T_HD void step(ptrdiff_t n) { value_ = (T)(value_ + (T)n); }
  __FTL_T_HD ptrdiff_t distance(const counting_iterator& o) const {
    if constexpr (std::is_floating_point_v<T>) return (ptrdiff_t)(value_ - o.value_);
    else return (ptrdiff_t)value_ - (ptrdiff_t)o.value_;
  }
};
template <class T> __FTL_T_HD counting_iterator<T> make_counting_iterator(T v) { return counting_iterator<T>(v); }

template <class T, class I = ptrdiff_t, class S = void>
struct constant_iterator : __ftl_iter<constant_iterator<T, I, S>, T, T> {
  T value_{};
  ptrdiff_t index_ = 0;
  constant_iterator() = default;
  __FTL_T_HD constant_iterator(T value, ptrdiff_t index = 0) : value_(value), index_(index) {}
  __FTL_T_HD T operator*() const { return value_; }
  __FTL_T_HD void step(ptrdiff_t n) { index_ += n; }
  __FTL_T_HD ptrdiff_t distance(const constant_iterator& o) const { return index_ - o.index_; }
};
template <class T> __FTL_T_HD constant_iterator<T> make_constant_iterator(T v, ptrdiff_t i = 0) { return {v, i}; }

template <class F> __FTL_T_HD void __ftl_assign(F& to, const F& from) {
  if constexpr (std::is_copy_assignable_v<F>) to = from;
  else if (&to != &from) to.~F(), ::new ((void*)&to) F(from);
}
template <class I> using __ftl_seen_t = typename __ftl_seen<__ftl_ref_t<I>>::type;
template <class F, class A> using __ftl_callee_t = std::conditional_t<requires(F& f, A&& a) { f((A&&)a); }, F, const F>;
template <class F, class I,
          class R = decltype(std::declval<__ftl_callee_t<F, __ftl_seen_t<I>>&>()(std::declval<__ftl_seen_t<I>>())),
          class V = std::remove_cvref_t<R>>
struct transform_iterator : __ftl_iter<transform_iterator<F, I, R, V>, V, R> {
  I base_{};
  F function_;
  __FTL_T_HD transform_iterator(I i, F g) : base_(i), function_(g) {}
  __FTL_T_HD transform_iterator(const transform_iterator& o) : base_(o.base_), function_(o.function_) {}
  __FTL_T_HD transform_iterator& operator=(const transform_iterator& o) {
    return base_ = o.base_, __ftl_assign(function_, o.function_), *this;
  }
  __FTL_T_HD R operator*() const {
    auto& g = const_cast<__ftl_callee_t<F, __ftl_seen_t<I>>&>(function_);
    if constexpr (std::is_same_v<__ftl_ref_t<I>, __ftl_seen_t<I>>) return g(*base_);
    else {
#ifdef __CUDA_ARCH__
      return g(*(*base_).__raw());
#else
      iterator_value_t<I> x = *base_;
      return g(x);
#endif
    }
  }
  __FTL_T_HD const I& base() const { return base_; }
  __FTL_T_HD void step(ptrdiff_t n) { base_ += n; }
  __FTL_T_HD ptrdiff_t distance(const transform_iterator& o) const { return base_ - o.base_; }
};
template <class F, class I> __FTL_T_HD transform_iterator<F, I> make_transform_iterator(I i, F f) { return {i, f}; }

template <class E, class M>
struct permutation_iterator : __ftl_iter<permutation_iterator<E, M>, iterator_value_t<E>, __ftl_ref_t<E>> {
  E elements_{};
  M map_{};
  permutation_iterator() = default;
  __FTL_T_HD permutation_iterator(E elements, M map) : elements_(elements), map_(map) {}
  __FTL_T_HD __ftl_ref_t<E> operator*() const { return *(elements_ + (ptrdiff_t)*map_); }
  __FTL_T_HD void step(ptrdiff_t n) { map_ += n; }
  __FTL_T_HD ptrdiff_t distance(const permutation_iterator& o) const { return map_ - o.map_; }
};
template <class E, class M> __FTL_T_HD permutation_iterator<E, M> make_permutation_iterator(E e, M m) { return {e, m}; }

template <class T> struct zip_iterator;
template <class... I> struct zip_iterator<tuple<I...>>
    : __ftl_iter<zip_iterator<tuple<I...>>, tuple<iterator_value_t<I>...>, tuple<__ftl_ref_t<I>...>> {
  tuple<I...> iterators_;
  zip_iterator() = default;
  __FTL_T_HD zip_iterator(tuple<I...> iterators) : iterators_(iterators) {}
  __FTL_T_HD tuple<__ftl_ref_t<I>...> operator*() const {
    return std::apply([](const I&... i) { return tuple<__ftl_ref_t<I>...>(*i...); }, iterators_);
  }
  __FTL_T_HD const tuple<I...>& get_iterator_tuple() const { return iterators_; }
  __FTL_T_HD void step(ptrdiff_t n) { std::apply([n](I&... i) { ((i += n), ...); }, iterators_); }
  __FTL_T_HD ptrdiff_t distance(const zip_iterator& o) const {
    return std::get<0>(iterators_) - std::get<0>(o.iterators_);
  }
};
template <class... I> __FTL_T_HD zip_iterator<tuple<I...>> make_zip_iterator(tuple<I...> t) { return {t}; }
template <class... I> __FTL_T_HD zip_iterator<tuple<I...>> make_zip_iterator(I... i) { return {tuple<I...>(i...)}; }
template <class F> struct __ftl_zip_fn {
  F function;
  template <class T> __FTL_T_HD decltype(auto) operator()(T&& t) const { return std::apply(function, (T&&)t); }
};
template <class F> __FTL_T_HD __ftl_zip_fn<F> make_zip_function(F f) { return {f}; }

struct __ftl_any_sink {
  template <class T> __FTL_T_HD const __ftl_any_sink& operator=(const T&) const { return *this; }
};
template <class S = void> struct discard_iterator : __ftl_iter<discard_iterator<S>, __ftl_any_sink, __ftl_any_sink> {
  ptrdiff_t index_ = 0;
  __FTL_T_HD discard_iterator(ptrdiff_t index = 0) : index_(index) {}
  __FTL_T_HD __ftl_any_sink operator*() const { return {}; }
  __FTL_T_HD void step(ptrdiff_t n) { index_ += n; }
  __FTL_T_HD ptrdiff_t distance(const discard_iterator& o) const { return index_ - o.index_; }
};
inline __FTL_T_HD discard_iterator<> make_discard_iterator(ptrdiff_t i = 0) { return {i}; }

template <class F, class I> struct transform_output_iterator : __ftl_iter<transform_output_iterator<F, I>, void, void> {
  struct proxy {
    I base_;
    F function_;
    template <class T> __FTL_T_HD const proxy& operator=(const T& v) const { return *base_ = function_(v), *this; }
  };
  I base_;
  F function_;
  __FTL_T_HD transform_output_iterator(I i, F g) : base_(i), function_(g) {}
  __FTL_T_HD transform_output_iterator(const transform_output_iterator& o) : base_(o.base_), function_(o.function_) {}
  __FTL_T_HD transform_output_iterator& operator=(const transform_output_iterator& o) {
    return base_ = o.base_, __ftl_assign(function_, o.function_), *this;
  }
  __FTL_T_HD proxy operator*() const { return {base_, function_}; }
  __FTL_T_HD proxy operator[](ptrdiff_t n) const { return {base_ + n, function_}; }
  __FTL_T_HD void step(ptrdiff_t n) { base_ += n; }
  __FTL_T_HD ptrdiff_t distance(const transform_output_iterator& o) const { return base_ - o.base_; }
};
template <class F, class I> transform_output_iterator<F, I> make_transform_output_iterator(I i, F f) { return {i, f}; }
template <class I> using reverse_iterator = std::reverse_iterator<I>;
template <class F, class I, class R, class V>
constexpr bool __ftl_on_device<transform_iterator<F, I, R, V>> = __ftl_on_device<I>;
template <class F, class I> constexpr bool __ftl_on_device<transform_output_iterator<F, I>> = __ftl_on_device<I>;
template <class E, class M>
constexpr bool __ftl_on_device<permutation_iterator<E, M>> = __ftl_on_device<E> || __ftl_on_device<M>;
template <class... I> constexpr bool __ftl_on_device<zip_iterator<tuple<I...>>> = (__ftl_on_device<I> || ...);
template <class I> constexpr bool __ftl_on_device<std::reverse_iterator<I>> = __ftl_on_device<I>;

class __ftl_mirrors {
  struct block {
    const char* first;
    size_t bytes;
    char* copy;
    bool written;
  };
  std::vector<block> all_;
  block now_{};
  char* find(const char* p, bool write) {
    for (block& b : all_)
      if ((size_t)(p - b.first) < b.bytes) return b.written |= write, now_ = b, b.copy + (p - b.first);
    void* base = nullptr;
    size_t bytes = 0;
    thrust::__ftl_check(::__ftl_cuda_range(p, &base, &bytes), "thrust: an iterator is outside of device memory");
    if (!bytes) return (char*)p;
    char* c = (char*)::operator new(bytes, std::align_val_t(64));
    all_.push_back({(const char*)base, bytes, c, write}), now_ = all_.back();
    __ftl_bytes(c, base, bytes);
    return c + (p - (const char*)base);
  }

 public:
  __ftl_mirrors() { __ftl_wait(); }
  __ftl_mirrors(const __ftl_mirrors&) = delete;
  template <class T> T* at(T* p) {
    constexpr bool write = !std::is_const_v<T>;
    if ((size_t)((const char*)p - now_.first) < now_.bytes && now_.written >= write)
      return (T*)(now_.copy + ((const char*)p - now_.first));
    return (T*)find((const char*)p, write);
  }
  void store() {
    for (block& b : all_)
      if (b.written) __ftl_bytes((void*)b.first, b.copy, b.bytes), b.written = false;
  }
  ~__ftl_mirrors() {
    for (block& b : all_) ::operator delete((void*)b.copy, std::align_val_t(64));
  }
  static bool only_device(const void* p) {
    void* base = nullptr;
    size_t bytes = 0;
    return p && (::__ftl_cuda_range(p, &base, &bytes) != cudaSuccess || bytes ||
                 (::__ftl_cuda_range((const char*)p - 1, &base, &bytes) == cudaSuccess && bytes));
  }
};
template <bool Raw> struct __ftl_mirrors_for : __ftl_mirrors {};
template <class T, class P = device_ptr<T>>
struct __ftl_mirror_ptr : __ftl_iter<__ftl_mirror_ptr<T, P>, std::remove_cv_t<T>, T&> {
  T* pointer_ = nullptr;
  __ftl_mirrors* mirrors_ = nullptr;
  __ftl_mirror_ptr() = default;
  __ftl_mirror_ptr(T* pointer, __ftl_mirrors* mirrors) : pointer_(pointer), mirrors_(mirrors) {}
  operator T*() const requires(std::is_pointer_v<P>) { return pointer_; }
  T& operator*() const { return mirrors_ ? *mirrors_->at(pointer_) : *pointer_; }
  void step(ptrdiff_t n) { pointer_ += n; }
  ptrdiff_t distance(const __ftl_mirror_ptr& o) const { return pointer_ - o.pointer_; }
};
template <class M, class X> const X& __ftl_change(M&, const X& x) { return x; }
template <bool Raw, class T>
__ftl_mirror_ptr<T> __ftl_change(__ftl_mirrors_for<Raw>& m, const device_ptr<T>& p) { return {p.get(), &m}; }
template <class T> requires std::is_object_v<T>
__ftl_mirror_ptr<T, T*> __ftl_change(__ftl_mirrors_for<true>& m, T* const& p) {
  return {p, m.only_device(p) ? &m : nullptr};
}
struct __ftl_back {};
template <class T, class P> P __ftl_change(__ftl_back&, const __ftl_mirror_ptr<T, P>& p) { return P(p.pointer_); }
template <class M, class F, class I, class R, class V> auto __ftl_change(M& m, const transform_iterator<F, I, R, V>& i);
template <class M, class F, class I> auto __ftl_change(M& m, const transform_output_iterator<F, I>& i);
template <class M, class E, class P> auto __ftl_change(M& m, const permutation_iterator<E, P>& i);
template <class M, class... I> auto __ftl_change(M& m, const zip_iterator<tuple<I...>>& i);
template <class M, class I> auto __ftl_change(M& m, const std::reverse_iterator<I>& i);
template <class M, class A, class B> auto __ftl_change(M& m, const pair<A, B>& i);
template <class M, class X>
using __ftl_changed = std::remove_cvref_t<decltype(thrust::__ftl_change(std::declval<M&>(), std::declval<const X&>()))>;
template <class M, class F, class I, class R, class V>
auto __ftl_change(M& m, const transform_iterator<F, I, R, V>& i) {
  return transform_iterator<F, __ftl_changed<M, I>, R, V>(thrust::__ftl_change(m, i.base_), i.function_);
}
template <class M, class F, class I> auto __ftl_change(M& m, const transform_output_iterator<F, I>& i) {
  return transform_output_iterator<F, __ftl_changed<M, I>>(thrust::__ftl_change(m, i.base_), i.function_);
}
template <class M, class E, class P> auto __ftl_change(M& m, const permutation_iterator<E, P>& i) {
  return permutation_iterator<__ftl_changed<M, E>, __ftl_changed<M, P>>(thrust::__ftl_change(m, i.elements_),
      thrust::__ftl_change(m, i.map_));
}
template <class M, class... I> auto __ftl_change(M& m, const zip_iterator<tuple<I...>>& i) {
  return std::apply([&](const I&... x) {
    return zip_iterator<tuple<__ftl_changed<M, I>...>>(tuple<__ftl_changed<M, I>...>(thrust::__ftl_change(m, x)...));
  }, i.iterators_);
}
template <class M, class I> auto __ftl_change(M& m, const std::reverse_iterator<I>& i) {
  return std::reverse_iterator<__ftl_changed<M, I>>(thrust::__ftl_change(m, i.base()));
}
template <class M, class A, class B> auto __ftl_change(M& m, const pair<A, B>& i) {
  return pair<__ftl_changed<M, A>, __ftl_changed<M, B>>(thrust::__ftl_change(m, i.first),
                                                        thrust::__ftl_change(m, i.second));
}
template <class P = void, class W, class... A> auto __ftl_loop(W work, A&&... a) {
#ifdef __CUDA_ARCH__
  return work((A&&)a...);
#else
  constexpr bool raw = std::is_base_of_v<__ftl_device_policy, P>;
  if constexpr (raw || (__ftl_on_device<std::remove_cvref_t<A>> || ...)) {
    __ftl_mirrors_for<raw> m;
    auto pass = [&]<class X>(X&& x) -> decltype(auto) {
      if constexpr (__ftl_on_device<std::remove_cvref_t<X>> ||
                    (raw && requires { typename std::iterator_traits<std::decay_t<X>>::iterator_category; }))
        return thrust::__ftl_change(m, x);
      else return (X&&)x;
    };
    if constexpr (std::is_void_v<decltype(work(pass((A&&)a)...))>) work(pass((A&&)a)...), m.store();
    else {
      auto r = work(pass((A&&)a)...);
      m.store();
      __ftl_back back;
      auto out = thrust::__ftl_change(back, r);
      return out;
    }
  } else return __ftl_wait(), work((A&&)a...);
#endif
}
template <class I> reverse_iterator<I> make_reverse_iterator(I i) { return reverse_iterator<I>(i); }

namespace __ftl_host {
template <class I> std::vector<iterator_value_t<I>> __ftl_take(I a, I b) {
  std::vector<iterator_value_t<I>> v;
  v.reserve((size_t)(b - a));
  for (; a != b; ++a) v.push_back((iterator_value_t<I>)*a);
  return v;
}
template <class V, class O> O __ftl_put(const V& v, O o) {
  for (const auto& x : v) *o = x, ++o;
  return o;
}

template <class I, class O> O copy(I a, I b, O o) {
  for (; a != b; ++a, ++o) *o = *a;
  return o;
}
template <class I, class N, class O> O copy_n(I a, N n, O o) {
  for (N i = 0; i < n; ++i, ++a, ++o) *o = *a;
  return o;
}
template <class I, class O, class F> O copy_if(I a, I b, O o, F f) {
  for (; a != b; ++a)
    if (f(*a)) *o = *a, ++o;
  return o;
}
template <class I, class S, class O, class F> O copy_if(I a, I b, S s, O o, F f) {
  for (; a != b; ++a, ++s)
    if (f(*s)) *o = *a, ++o;
  return o;
}
template <class I, class T> void fill(I a, I b, const T& v) {
  for (; a != b; ++a) *a = v;
}
template <class I, class N, class T> I fill_n(I a, N n, const T& v) {
  for (N i = 0; i < n; ++i, ++a) *a = v;
  return a;
}
template <class I, class T> void uninitialized_fill(I a, I b, const T& v) { __ftl_host::fill(a, b, v); }
template <class I, class N, class T>
I uninitialized_fill_n(I a, N n, const T& v) { return __ftl_host::fill_n(a, n, v); }
template <class I, class O> O uninitialized_copy(I a, I b, O o) { return __ftl_host::copy(a, b, o); }
template <class I, class N, class O> O uninitialized_copy_n(I a, N n, O o) { return __ftl_host::copy_n(a, n, o); }
template <class I> void sequence(I a, I b) {
  for (ptrdiff_t i = 0; a != b; ++a, ++i) *a = (iterator_value_t<I>)i;
}
template <class I, class T> void sequence(I a, I b, T first) {
  for (ptrdiff_t i = 0; a != b; ++a, ++i) *a = first + (T)i;
}
template <class I, class T> void sequence(I a, I b, T first, T step) {
  for (ptrdiff_t i = 0; a != b; ++a, ++i) *a = first + (T)i * step;
}
template <class I, class F> void tabulate(I a, I b, F f) {
  for (ptrdiff_t i = 0; a != b; ++a, ++i) *a = f(i);
}
template <class I, class F> void generate(I a, I b, F f) {
  for (; a != b; ++a) *a = f();
}
template <class I, class N, class F> I generate_n(I a, N n, F f) {
  for (N i = 0; i < n; ++i, ++a) *a = f();
  return a;
}
template <class I, class F> I for_each(I a, I b, F f) {
  for (; a != b; ++a) f(*a);
  return a;
}
template <class I, class N, class F> I for_each_n(I a, N n, F f) {
  for (N i = 0; i < n; ++i, ++a) f(*a);
  return a;
}
template <class I, class O, class F> O transform(I a, I b, O o, F f) {
  for (; a != b; ++a, ++o) *o = f(*a);
  return o;
}
template <class I, class J, class O, class F> O transform(I a, I b, J c, O o, F f) {
  for (; a != b; ++a, ++c, ++o) *o = f(*a, *c);
  return o;
}
template <class I, class O, class F, class G> O transform_if(I a, I b, O o, F f, G when) {
  for (; a != b; ++a, ++o)
    if (when(*a)) *o = f(*a);
  return o;
}
template <class I, class S, class O, class F, class G> O transform_if(I a, I b, S s, O o, F f, G when) {
  for (; a != b; ++a, ++s, ++o)
    if (when(*s)) *o = f(*a);
  return o;
}
template <class I, class J, class S, class O, class F, class G> O transform_if(I a, I b, J c, S s, O o, F f, G when) {
  for (; a != b; ++a, ++c, ++s, ++o)
    if (when(*s)) *o = f(*a, *c);
  return o;
}

template <class I, class T, class F> T reduce(I a, I b, T init, F f) {
  for (; a != b; ++a) init = (T)f(init, *a);
  return init;
}
template <class I, class T> T reduce(I a, I b, T init) { return __ftl_host::reduce(a, b, init, plus<T>()); }
template <class I> iterator_value_t<I> reduce(I a, I b) { return __ftl_host::reduce(a, b, iterator_value_t<I>()); }
template <class I, class F, class T, class G> T transform_reduce(I a, I b, F f, T init, G g) {
  for (; a != b; ++a) {
    T x = f(*a);
    init = (T)g(init, x);
  }
  return init;
}
template <class I, class J, class T, class F, class G> T inner_product(I a, I b, J c, T init, F f, G g) {
  for (; a != b; ++a, ++c) {
    T product = g(*a, *c);
    init = (T)f(init, product);
  }
  return init;
}
template <class I, class J, class T> T inner_product(I a, I b, J c, T init) {
  return __ftl_host::inner_product(a, b, c, init, plus<T>(), multiplies<T>());
}
template <class K, class V, class KO, class VO, class E, class F>
pair<KO, VO> reduce_by_key(K a, K b, V v, KO ko, VO vo, E same, F f) {
  while (a != b) {
    const iterator_value_t<K> key = *a;
    iterator_value_t<V> sum = *v;
    for (++a, ++v; a != b && same(key, (iterator_value_t<K>)*a); ++a, ++v) sum = f(sum, *v);
    *ko = key, *vo = sum;
    ++ko, ++vo;
  }
  return {ko, vo};
}
template <class K, class V, class KO, class VO, class E>
pair<KO, VO> reduce_by_key(K a, K b, V v, KO ko, VO vo, E same) {
  return __ftl_host::reduce_by_key(a, b, v, ko, vo, same, __ftl_group_sum_t<V, VO>());
}
template <class K, class V, class KO, class VO> pair<KO, VO> reduce_by_key(K a, K b, V v, KO ko, VO vo) {
  return __ftl_host::reduce_by_key(a, b, v, ko, vo, equal_to<>());
}

template <class I, class O, class F> O inclusive_scan(I a, I b, O o, F f) {
  if (a == b) return o;
  iterator_value_t<I> sum = *a;
  *o = sum;
  for (++a, ++o; a != b; ++a, ++o) sum = f(sum, *a), *o = sum;
  return o;
}
template <class I, class O> O inclusive_scan(I a, I b, O o) { return __ftl_host::inclusive_scan(a, b, o, plus<>()); }
template <class I, class O, class T, class F> O inclusive_scan(I a, I b, O o, T init, F f) {
  if (a == b) return o;
  std::decay_t<std::invoke_result_t<F&, T&, iterator_value_t<I>&>> sum = f(init, *a);
  *o = sum;
  for (++a, ++o; a != b; ++a, ++o) sum = f(sum, *a), *o = sum;
  return o;
}
template <class I, class O, class T, class F> O exclusive_scan(I a, I b, O o, T init, F f) {
  for (; a != b; ++a, ++o) {
    T item = *a, next = f(init, item);
    *o = init;
    init = next;
  }
  return o;
}
template <class I, class O, class T>
O exclusive_scan(I a, I b, O o, T init) { return __ftl_host::exclusive_scan(a, b, o, init, plus<>()); }
template <class I, class O>
O exclusive_scan(I a, I b, O o) { return __ftl_host::exclusive_scan(a, b, o, iterator_value_t<I>(), plus<>()); }
template <class I, class O, class F, class G> O transform_inclusive_scan(I a, I b, O o, F f, G g) {
  return __ftl_host::inclusive_scan(thrust::make_transform_iterator(a, f), thrust::make_transform_iterator(b, f), o, g);
}
template <class I, class O, class F, class T, class G> O transform_exclusive_scan(I a, I b, O o, F f, T init, G g) {
  return __ftl_host::exclusive_scan(thrust::make_transform_iterator(a, f), thrust::make_transform_iterator(b, f), o,
                                    init, g);
}
template <class K, class V, class O, class E = equal_to<>, class F = plus<>>
O inclusive_scan_by_key(K a, K b, V v, O o, E same = {}, F f = {}) {
  if (a == b) return o;
  iterator_value_t<K> key = *a;
  iterator_value_t<V> sum = *v;
  *o = sum;
  for (++a, ++v, ++o; a != b; ++a, ++v, ++o) {
    iterator_value_t<K> k = *a;
    if (same(key, k)) sum = f(sum, *v);
    else sum = *v;
    key = k, *o = sum;
  }
  return o;
}
template <class K, class V, class O, class T, class E = equal_to<>, class F = plus<>>
O exclusive_scan_by_key(K a, K b, V v, O o, T init, E same = {}, F f = {}) {
  if (a == b) return o;
  iterator_value_t<K> key = *a;
  T sum = init;
  for (; a != b; ++a, ++v, ++o) {
    iterator_value_t<K> k = *a;
    if (!same(key, k)) sum = init;
    T item = *v, next = f(sum, item);
    *o = sum, sum = next, key = k;
  }
  return o;
}
template <class K, class V, class O> O exclusive_scan_by_key(K a, K b, V v, O o) {
  return __ftl_host::exclusive_scan_by_key(a, b, v, o, iterator_value_t<V>(), equal_to<>(), plus<>());
}
template <class I, class O, class F> O adjacent_difference(I a, I b, O o, F f) {
  if (a == b) return o;
  iterator_value_t<I> last = *a;
  *o = last;
  for (++a, ++o; a != b; ++a, ++o) {
    iterator_value_t<I> v = *a;
    *o = f(v, last), last = v;
  }
  return o;
}
template <class I, class O>
O adjacent_difference(I a, I b, O o) { return __ftl_host::adjacent_difference(a, b, o, minus<iterator_value_t<I>>()); }

#ifdef __CUDA_ARCH__
struct __ftl_nothing {
  __device__ __ftl_nothing operator+(ptrdiff_t) const { return {}; }
  __device__ void swap(ptrdiff_t, ptrdiff_t) const {}
};
template <class I> struct __ftl_along {
  I at;
  __device__ __ftl_along operator+(ptrdiff_t n) const { return {at + n}; }
  __device__ void swap(ptrdiff_t i, ptrdiff_t j) const {
    iterator_value_t<I> x = at[i], y = at[j];
    at[i] = y, at[j] = x;
  }
};
template <class I, class W> __device__ void __ftl_reverse(I a, W w, ptrdiff_t from, ptrdiff_t to) {
  for (; from < --to; ++from) __ftl_along<I>{a}.swap(from, to), w.swap(from, to);
}
template <class I, class W, class F>
__device__ void __ftl_merge_in_place(I a, W w, ptrdiff_t first, ptrdiff_t middle, ptrdiff_t last, F& f) {
  struct part { ptrdiff_t first, middle, last; } waiting[48];
  for (int waiting_count = 0;;) {
    if (first >= middle || middle >= last) {
      if (!waiting_count) return;
      const part& next = waiting[--waiting_count];
      first = next.first, middle = next.middle, last = next.last;
      continue;
    }
    ptrdiff_t begin, end;
    const bool split_left = middle - first >= last - middle;
    if (split_left) {
      begin = first + (middle - first) / 2;
      const iterator_value_t<I> value = a[begin];
      ptrdiff_t n = last - middle;
      for (end = middle; n > 0;)
        if (const ptrdiff_t half = n / 2; f((iterator_value_t<I>)a[end + half], value)) end += half + 1, n -= half + 1;
        else n = half;
    } else {
      end = middle + (last - middle) / 2 + 1;
      const iterator_value_t<I> value = a[end - 1];
      ptrdiff_t n = middle - first;
      for (begin = first; n > 0;)
        if (const ptrdiff_t half = n / 2; !f(value, (iterator_value_t<I>)a[begin + half])) {
          begin += half + 1, n -= half + 1;
        } else n = half;
    }
    __ftl_reverse(a, w, begin, middle);
    __ftl_reverse(a, w, middle, end);
    __ftl_reverse(a, w, begin, end);
    const ptrdiff_t cut = begin + (end - middle);
    const part left{first, begin, split_left ? cut : cut - 1}, right{split_left ? cut + 1 : cut, end, last};
    const bool left_first = left.last - left.first <= right.last - right.first;
    waiting[waiting_count++] = left_first ? right : left;
    const part& next = left_first ? left : right;
    first = next.first, middle = next.middle, last = next.last;
  }
}
template <class I, class W, class F> __device__ void __ftl_device_sort(I a, I b, W w, F f) {
  constexpr ptrdiff_t run = 8;
  const ptrdiff_t n = b - a;
  for (ptrdiff_t s = 0; s < n; s += run)
    for (ptrdiff_t i = s + 1; i < n && i < s + run; ++i)
      for (ptrdiff_t j = i; j > s && f((iterator_value_t<I>)a[j], (iterator_value_t<I>)a[j - 1]); --j) {
        __ftl_along<I>{a}.swap(j - 1, j);
        w.swap(j - 1, j);
      }
  for (ptrdiff_t k = run; k < n; k *= 2)
    for (ptrdiff_t s = 0; s + k < n; s += 2 * k)
      __ftl_merge_in_place(a, w, s, s + k, s + 2 * k < n ? s + 2 * k : n, f);
}
#endif
template <class I, class F> void stable_sort(I a, I b, F f) {
#ifdef __CUDA_ARCH__
  __ftl_device_sort(a, b, __ftl_nothing{}, f);
#else
  auto v = __ftl_host::__ftl_take(a, b);
  std::stable_sort(v.begin(), v.end(), f);
  __ftl_host::__ftl_put(v, a);
#endif
}
template <class I> void stable_sort(I a, I b) { __ftl_host::stable_sort(a, b, less<>()); }
template <class I, class F> void sort(I a, I b, F f) { __ftl_host::stable_sort(a, b, f); }
template <class I> void sort(I a, I b) { __ftl_host::stable_sort(a, b, less<>()); }
template <class K, class V, class F> void stable_sort_by_key(K a, K b, V v, F f) {
#ifdef __CUDA_ARCH__
  __ftl_device_sort(a, b, __ftl_along<V>{v}, f);
#else
  auto keys = __ftl_host::__ftl_take(a, b);
  auto values = __ftl_host::__ftl_take(v, v + (b - a));
  std::vector<size_t> at(keys.size());
  std::iota(at.begin(), at.end(), size_t(0));
  std::stable_sort(at.begin(), at.end(), [&](size_t i, size_t j) { return (bool)f(keys[i], keys[j]); });
  for (size_t i : at) *a = keys[i], *v = values[i], ++a, ++v;
#endif
}
template <class K, class V>
void stable_sort_by_key(K a, K b, V v) { __ftl_host::stable_sort_by_key(a, b, v, less<>()); }
template <class K, class V, class F>
void sort_by_key(K a, K b, V v, F f) { __ftl_host::stable_sort_by_key(a, b, v, f); }
template <class K, class V> void sort_by_key(K a, K b, V v) { __ftl_host::stable_sort_by_key(a, b, v, less<>()); }
template <class I, class F = less<>> I is_sorted_until(I a, I b, F f = {}) {
  if (a == b) return b;
  for (I n = a + 1; n != b; ++n, ++a)
    if (f(*n, *a)) return n;
  return b;
}
template <class I, class F = less<>>
bool is_sorted(I a, I b, F f = {}) { return __ftl_host::is_sorted_until(a, b, f) == b; }

template <class I, class T> ptrdiff_t count(I a, I b, const T& v) {
  ptrdiff_t n = 0;
  for (; a != b; ++a) n += *a == v;
  return n;
}
template <class I, class F> ptrdiff_t count_if(I a, I b, F f) {
  ptrdiff_t n = 0;
  for (; a != b; ++a) n += f(*a) ? 1 : 0;
  return n;
}
template <class I, class F> I min_element(I a, I b, F f) {
  I r = a;
  for (; a != b; ++a)
    if (f(*a, *r)) r = a;
  return r;
}
template <class I> I min_element(I a, I b) { return __ftl_host::min_element(a, b, less<>()); }
template <class I, class F> I max_element(I a, I b, F f) {
  I r = a;
  for (; a != b; ++a)
    if (f(*r, *a)) r = a;
  return r;
}
template <class I> I max_element(I a, I b) { return __ftl_host::max_element(a, b, less<>()); }
template <class I, class F> pair<I, I> minmax_element(I a, I b, F f) {
  return {__ftl_host::min_element(a, b, f), __ftl_host::max_element(a, b, f)};
}
template <class I> pair<I, I> minmax_element(I a, I b) { return __ftl_host::minmax_element(a, b, less<>()); }
template <class I, class F> I find_if(I a, I b, F f) {
  while (a != b && !f(*a)) ++a;
  return a;
}
template <class I, class F> I find_if_not(I a, I b, F f) {
  while (a != b && f(*a)) ++a;
  return a;
}
template <class I, class T> I find(I a, I b, const T& v) {
  while (a != b && !(*a == v)) ++a;
  return a;
}
template <class I, class F> bool any_of(I a, I b, F f) { return __ftl_host::find_if(a, b, f) != b; }
template <class I, class F> bool all_of(I a, I b, F f) { return __ftl_host::find_if_not(a, b, f) == b; }
template <class I, class F> bool none_of(I a, I b, F f) { return __ftl_host::find_if(a, b, f) == b; }
template <class I, class J, class F> bool equal(I a, I b, J c, F f) {
  for (; a != b; ++a, ++c)
    if (!f(*a, *c)) return false;
  return true;
}
template <class I, class J> bool equal(I a, I b, J c) { return __ftl_host::equal(a, b, c, equal_to<>()); }
template <class I, class J, class F = equal_to<>> pair<I, J> mismatch(I a, I b, J c, F f = {}) {
  while (a != b && f(*a, *c)) ++a, ++c;
  return {a, c};
}

template <class M, class I, class O> O gather(M a, M b, I in, O o) {
  for (; a != b; ++a, ++o) *o = in[(ptrdiff_t)*a];
  return o;
}
template <class M, class S, class I, class O, class F> O gather_if(M a, M b, S s, I in, O o, F f) {
  for (; a != b; ++a, ++s, ++o)
    if (f(*s)) *o = in[(ptrdiff_t)*a];
  return o;
}
template <class M, class S, class I, class O> O gather_if(M a, M b, S s, I in, O o) {
  return __ftl_host::gather_if(a, b, s, in, o, identity<>());
}
template <class I, class M, class O> void scatter(I a, I b, M m, O o) {
  for (; a != b; ++a, ++m) o[(ptrdiff_t)*m] = *a;
}
template <class I, class M, class S, class O, class F> void scatter_if(I a, I b, M m, S s, O o, F f) {
  for (; a != b; ++a, ++m, ++s)
    if (f(*s)) o[(ptrdiff_t)*m] = *a;
}
template <class I, class M, class S, class O> void scatter_if(I a, I b, M m, S s, O o) {
  __ftl_host::scatter_if(a, b, m, s, o, identity<>());
}

template <class I, class F> I remove_if(I a, I b, F f) {
  I o = a;
  for (; a != b; ++a)
    if (!f(*a)) {
      if (o != a) *o = *a;
      ++o;
    }
  return o;
}
template <class I, class S, class F> I remove_if(I a, I b, S s, F f) {
  I o = a;
  for (; a != b; ++a, ++s)
    if (!f(*s)) {
      if (o != a) *o = *a;
      ++o;
    }
  return o;
}
template <class I, class T> I remove(I a, I b, const T& v) {
  const T x = v;
  return __ftl_host::remove_if(a, b, [&](const auto& e) { return e == x; });
}
template <class I, class O, class F> O remove_copy_if(I a, I b, O o, F f) {
  for (; a != b; ++a)
    if (!f(*a)) *o = *a, ++o;
  return o;
}
template <class I, class S, class O, class F> O remove_copy_if(I a, I b, S s, O o, F f) {
  for (; a != b; ++a, ++s)
    if (!f(*s)) *o = *a, ++o;
  return o;
}
template <class I, class O, class T> O remove_copy(I a, I b, O o, const T& v) {
  return __ftl_host::remove_copy_if(a, b, o, [&](const auto& e) { return e == v; });
}
template <class I, class S, class O, class F, class T> O replace_copy_if(I a, I b, S s, O o, F f, const T& v) {
  for (; a != b; ++a, ++s, ++o) {
    if (f(*s)) *o = v;
    else *o = *a;
  }
  return o;
}
template <class I, class O, class F, class T>
O replace_copy_if(I a, I b, O o, F f, const T& v) { return __ftl_host::replace_copy_if(a, b, a, o, f, v); }
template <class I, class O, class T> O replace_copy(I a, I b, O o, const T& from, const T& to) {
  return __ftl_host::replace_copy_if(a, b, a, o, [&](const auto& e) { return e == from; }, to);
}
template <class I, class F, class T> void replace_if(I a, I b, F f, const T& v) {
  for (; a != b; ++a)
    if (f(*a)) *a = v;
}
template <class I, class S, class F, class T> void replace_if(I a, I b, S s, F f, const T& v) {
  for (; a != b; ++a, ++s)
    if (f(*s)) *a = v;
}
template <class I, class T> void replace(I a, I b, const T& from, const T& to) {
  const T x = from, y = to;
  for (; a != b; ++a)
    if (*a == x) *a = y;
}
template <class I, class F> I unique(I a, I b, F same) {
  if (a == b) return a;
  iterator_value_t<I> last = *a;
  I o = ++a;
  for (; a != b; ++a) {
    iterator_value_t<I> v = *a;
    if (!same(last, v)) *o = v, ++o, last = v;
  }
  return o;
}
template <class I> I unique(I a, I b) { return __ftl_host::unique(a, b, equal_to<>()); }
template <class I, class O, class F = equal_to<>> O unique_copy(I a, I b, O o, F same = {}) {
#ifdef __CUDA_ARCH__
  return std::unique_copy(a, b, o, same);
#else
  auto v = __ftl_host::__ftl_take(a, b);
  v.erase(std::unique(v.begin(), v.end(), same), v.end());
  return __ftl_host::__ftl_put(v, o);
#endif
}
template <class I, class F = equal_to<>> ptrdiff_t unique_count(I a, I b, F same = {}) {
  ptrdiff_t n = a != b;
  if (n) for (I next = a + 1; next != b; ++a, ++next) n += !same(*a, *next);
  return n;
}
template <class K, class V, class F> pair<K, V> unique_by_key(K a, K b, V v, F same) {
  if (a == b) return {a, v};
  iterator_value_t<K> last = *a;
  K ko = ++a;
  V vo = ++v;
  for (; a != b; ++a, ++v) {
    iterator_value_t<K> k = *a;
    if (!same(last, k)) *ko = k, *vo = *v, ++ko, ++vo, last = k;
  }
  return {ko, vo};
}
template <class K, class V>
pair<K, V> unique_by_key(K a, K b, V v) { return __ftl_host::unique_by_key(a, b, v, equal_to<>()); }
template <class K, class V, class KO, class VO, class F>
pair<KO, VO> unique_by_key_copy(K a, K b, V v, KO ko, VO vo, F same) {
  if (a == b) return {ko, vo};
  iterator_value_t<K> last = *a;
  *ko = last, *vo = *v, ++ko, ++vo;
  for (++a, ++v; a != b; ++a, ++v) {
    iterator_value_t<K> k = *a;
    if (!same(last, k)) *ko = k, *vo = *v, ++ko, ++vo, last = k;
  }
  return {ko, vo};
}
template <class K, class V, class KO, class VO> pair<KO, VO> unique_by_key_copy(K a, K b, V v, KO ko, VO vo) {
  return __ftl_host::unique_by_key_copy(a, b, v, ko, vo, equal_to<>());
}
#ifdef __CUDA_ARCH__
template <class Iterator, class Stencil, class Predicate>
Iterator partition(Iterator first, Iterator last, Stencil stencil, Predicate select) {
  if constexpr (requires { --last; --stencil; }) {
    Stencil end = stencil;
    std::advance(end, std::distance(first, last));
    for (; first != last; ++first, ++stencil) {
      if (select(*stencil)) continue;
      do {
        --last;
        --end;
        if (first == last) return first;
      } while (!select(*end));
      std::iter_swap(first, last);
    }
    return first;
  } else {
    Iterator middle = first;
    for (; first != last; ++first, ++stencil) {
      if (!select(*stencil)) continue;
      if (middle != first) std::iter_swap(middle, first);
      ++middle;
    }
    return middle;
  }
}
template <class Iterator, class Predicate>
Iterator partition(Iterator first, Iterator last, Predicate select) {
  return __ftl_host::partition(first, last, first, select);
}
template <class Iterator, class Stencil, class Predicate>
Iterator stable_partition(Iterator first, Iterator last, Stencil stencil, Predicate select) {
  using Element = typename std::iterator_traits<Iterator>::value_type;
  auto* const rest = static_cast<Element*>(malloc(std::distance(first, last) * sizeof(Element)));
  Element* end = rest;
  Iterator middle = first;
  for (; first != last; ++first, ++stencil) {
    if (!select(*stencil)) {
      new (end++) Element(*first);
      continue;
    }
    if (middle != first) *middle = *first;
    ++middle;
  }
  Iterator out = middle;
  for (Element* each = rest; each != end; ++each, ++out) {
    *out = std::move(*each);
    each->~Element();
  }
  free(rest);
  return middle;
}
template <class Iterator, class Predicate>
Iterator stable_partition(Iterator first, Iterator last, Predicate select) {
  return __ftl_host::stable_partition(first, last, first, select);
}
#else
template <class I, class S, class F> I stable_partition(I a, I b, S s, F f) {
  auto v = __ftl_host::__ftl_take(a, b);
  I o = a;
  S t = s;
  for (const auto& x : v) {
    if (f(*t)) *o = x, ++o;
    ++t;
  }
  I mid = o;
  for (const auto& x : v) {
    if (!f(*s)) *o = x, ++o;
    ++s;
  }
  return mid;
}
template <class I, class F> I stable_partition(I a, I b, F f) {
  auto v = __ftl_host::__ftl_take(a, b);
  return __ftl_host::stable_partition(a, b, v.begin(), f);
}
template <class I, class F> I partition(I a, I b, F f) { return __ftl_host::stable_partition(a, b, f); }
template <class I, class S, class F>
I partition(I a, I b, S s, F f) { return __ftl_host::stable_partition(a, b, s, f); }
#endif
template <class I, class S, class O, class Q, class F> pair<O, Q> partition_copy(I a, I b, S s, O yes, Q no, F f) {
  for (; a != b; ++a, ++s) {
    if (f(*s)) *yes = *a, ++yes;
    else *no = *a, ++no;
  }
  return {yes, no};
}
template <class I, class O, class Q, class F> pair<O, Q> partition_copy(I a, I b, O yes, Q no, F f) {
  return __ftl_host::partition_copy(a, b, a, yes, no, f);
}
template <class... A> auto stable_partition_copy(A... a) { return __ftl_host::partition_copy(a...); }
template <class I> void reverse(I a, I b) {
#ifdef __CUDA_ARCH__
  while (a != b && a != --b) {
    std::iter_swap(a, b);
    ++a;
  }
#else
  auto v = __ftl_host::__ftl_take(a, b);
  for (size_t i = v.size(); i-- > 0; ++a) *a = v[i];
#endif
}
template <class I, class O> O reverse_copy(I a, I b, O o) {
  while (b != a) *o = *--b, ++o;
  return o;
}
template <class I, class J> J swap_ranges(I a, I b, J c) {
  for (; a != b; ++a, ++c) {
    iterator_value_t<I> t = *a;
    *a = *c, *c = t;
  }
  return c;
}

template <class I, class T, class F> __FTL_T_HD I __ftl_bound(I a, I b, const T& v, F before) {
  ptrdiff_t n = b - a;
  while (n > 0) {
    ptrdiff_t h = n / 2;
    if (before(a[h], v)) a += h + 1, n -= h + 1;
    else n = h;
  }
  return a;
}
#define __FTL_T_BOUND(NAME, TEST) \
  template <class I, class T, class F> requires(!std::is_convertible_v<T, I>) I NAME(I a, I b, const T& v, F f) { \
    return __ftl_host::__ftl_bound(a, b, v, [&](const auto& x, const T& y) { return TEST; }); \
  } \
  template <class I, class T> requires(!std::is_convertible_v<T, I>) I NAME(I a, I b, const T& v) { \
    return __ftl_host::NAME(a, b, v, less<>()); \
  } \
  template <class I, class V, class O, class F> O NAME(I a, I b, V va, V vb, O o, F f) { \
    for (; va != vb; ++va, ++o) *o = __ftl_host::NAME(a, b, (iterator_value_t<V>)*va, f) - a; \
    return o; \
  } \
  template <class I, class V, class O> \
  O NAME(I a, I b, V va, V vb, O o) { return __ftl_host::NAME(a, b, va, vb, o, less<>()); }
__FTL_T_BOUND(lower_bound, f(x, y))
__FTL_T_BOUND(upper_bound, !f(y, x))
#undef __FTL_T_BOUND
template <class I, class T, class F> bool binary_search(I a, I b, const T& v, F f) {
  I p = __ftl_host::lower_bound(a, b, v, f);
  return p != b && !f(v, *p);
}
template <class I, class T>
bool binary_search(I a, I b, const T& v) { return __ftl_host::binary_search(a, b, v, less<>()); }
template <class I, class V, class O, class F> O binary_search(I a, I b, V va, V vb, O o, F f) {
  for (; va != vb; ++va, ++o) *o = __ftl_host::binary_search(a, b, (iterator_value_t<V>)*va, f);
  return o;
}
template <class I, class V, class O>
O binary_search(I a, I b, V va, V vb, O o) { return __ftl_host::binary_search(a, b, va, vb, o, less<>()); }
template <class I, class T, class F> pair<I, I> equal_range(I a, I b, const T& v, F f) {
  return {__ftl_host::lower_bound(a, b, v, f), __ftl_host::upper_bound(a, b, v, f)};
}
template <class I, class T>
pair<I, I> equal_range(I a, I b, const T& v) { return __ftl_host::equal_range(a, b, v, less<>()); }
template <class I, class F> I partition_point(I a, I b, F f) {
  return __ftl_host::__ftl_bound(a, b, 0, [&](const auto& x, int) { return f(x); });
}
template <class I, class F>
bool is_partitioned(I a, I b, F f) { return __ftl_host::find_if(__ftl_host::find_if_not(a, b, f), b, f) == b; }

template <class I, class J, class O, class F = less<iterator_value_t<I>>> O merge(I a, I b, J c, J d, O o, F f = {}) {
  for (; a != b || c != d; ++o) {
    if (a == b || (c != d && f(*c, *a))) *o = *c, ++c;
    else *o = *a, ++a;
  }
  return o;
}
template <class K, class L, class V, class W, class KO, class VO, class F = less<iterator_value_t<K>>>
pair<KO, VO> merge_by_key(K a, K b, L c, L d, V v, W w, KO ko, VO vo, F f = {}) {
  for (; a != b || c != d; ++ko, ++vo) {
    if (a == b || (c != d && f(*c, *a))) *ko = *c, *vo = *w, ++c, ++w;
    else *ko = *a, *vo = *v, ++a, ++v;
  }
  return {ko, vo};
}

}

}
#include "../../cub/util_device.cuh"
#include "device.h"
namespace thrust {

#define __FTL_T_ALGORITHM(NAME, ...) \
  template <__ftl_not_policy I, class... A> auto NAME(I a, A&&... r) { \
    if constexpr (__ftl_dev::use_kernels<__ftl_dev::needs<__VA_ARGS__>, void, I, std::decay_t<A>...>() && \
                  requires { __ftl_dev::NAME(__ftl_dev::run(), a, (A&&)r...); }) \
      return __ftl_dev::NAME(__ftl_dev::run(), a, (A&&)r...); \
    else return __ftl_loop([](auto&&... x) { return __ftl_host::NAME((decltype(x))x...); }, a, (A&&)r...); \
  } \
  template <__ftl_is_policy P, class I, class... A> auto NAME(const P& p, I a, A&&... r) { \
    if constexpr (requires { requires __ftl_custom<P>; NAME(__ftl_only(p), a, (A&&)r...); }) \
      return NAME(__ftl_only(p), a, (A&&)r...); \
    else if constexpr (__ftl_dev::use_kernels<__ftl_dev::needs<__VA_ARGS__>, P, I, std::decay_t<A>...>() && \
                       requires { __ftl_dev::NAME(__ftl_dev::run(p), a, (A&&)r...); }) \
      return __ftl_dev::NAME(__ftl_dev::run(p), a, (A&&)r...); \
    else return __ftl_loop<P>([](auto&&... x) { return __ftl_host::NAME((decltype(x))x...); }, a, (A&&)r...); \
  }
template <class I, class O> constexpr bool __ftl_plain_copy = [] {
  if constexpr (__ftl_dev::contiguous<I> && __ftl_dev::contiguous<O>)
    return std::is_trivially_copyable_v<iterator_value_t<I>> &&
        std::is_same_v<iterator_value_t<I>, iterator_value_t<O>>;
  else return false;
}();
template <__ftl_not_policy I, class O> auto copy(I a, I b, O o) {
  constexpr __ftl_dev::System from = __ftl_dev::system_of<I>, to = __ftl_dev::system_of<O>;
  using V = iterator_value_t<I>;
  if constexpr (((from == __ftl_dev::Device || to == __ftl_dev::Device) && __ftl_plain_copy<I, O>) ||
                __ftl_dev::use_kernels<__ftl_dev::needs<>, void, I, O>()) {
    if constexpr (__ftl_plain_copy<I, O>) __ftl_wait();
    return __ftl_dev::copy(__ftl_dev::run(), a, b, o);
  } else if constexpr (from == __ftl_dev::Device && to == __ftl_dev::Host && !__ftl_dev::contiguous<I> &&
                       std::is_trivially_copyable_v<V> && std::is_default_constructible_v<V> &&
                       __ftl_dev::use_kernels<__ftl_dev::needs<>, void, I, device_ptr<V>>()) {
    const device_vector<V> values(a, b);
    return thrust::copy(values.begin(), values.end(), o);
  } else return __ftl_loop([](auto&&... x) { return __ftl_host::copy((decltype(x))x...); }, a, b, o);
}
template <__ftl_is_policy P, class I, class O> auto copy(const P& p, I a, I b, O o) {
  if constexpr (requires { requires __ftl_custom<P>; copy(__ftl_only(p), a, b, o); })
    return copy(__ftl_only(p), a, b, o);
  else if constexpr (__ftl_dev::use_kernels<__ftl_dev::needs<>, P, I, O>())
    return __ftl_dev::copy(__ftl_dev::run(p), a, b, o);
  else return __ftl_loop<P>([](auto&&... x) { return __ftl_host::copy((decltype(x))x...); }, a, b, o);
}
template <class I, class O> void __ftl_copy_late(I a, I b, O o) { thrust::copy(a, b, o); }
template <__ftl_is_policy P, __ftl_is_policy Q, class I, class O>
auto copy(const P&, const Q&, I a, I b, O o) { return thrust::copy(a, b, o); }
__FTL_T_ALGORITHM(copy_n)
__FTL_T_ALGORITHM(copy_if)
__FTL_T_ALGORITHM(fill)
__FTL_T_ALGORITHM(fill_n)
__FTL_T_ALGORITHM(uninitialized_fill)
__FTL_T_ALGORITHM(uninitialized_fill_n)
__FTL_T_ALGORITHM(uninitialized_copy)
__FTL_T_ALGORITHM(uninitialized_copy_n)
__FTL_T_ALGORITHM(sequence)
__FTL_T_ALGORITHM(tabulate)
__FTL_T_ALGORITHM(generate)
__FTL_T_ALGORITHM(generate_n)
__FTL_T_ALGORITHM(for_each)
__FTL_T_ALGORITHM(for_each_n)
__FTL_T_ALGORITHM(transform)
__FTL_T_ALGORITHM(transform_if)
__FTL_T_ALGORITHM(reduce, __ftl_dev::need<0, plus<>>)
__FTL_T_ALGORITHM(transform_reduce)
__FTL_T_ALGORITHM(inner_product, __ftl_dev::need<0, multiplies<>>, __ftl_dev::need<0, plus<>>)
__FTL_T_ALGORITHM(reduce_by_key, __ftl_dev::need<0, equal_to<>>, __ftl_dev::need<2, plus<>>)
__FTL_T_ALGORITHM(inclusive_scan, __ftl_dev::need<0, plus<>>)
__FTL_T_ALGORITHM(exclusive_scan, __ftl_dev::need<0, plus<>>)
__FTL_T_ALGORITHM(transform_inclusive_scan)
__FTL_T_ALGORITHM(transform_exclusive_scan)
__FTL_T_ALGORITHM(inclusive_scan_by_key, __ftl_dev::need<0, equal_to<>>, __ftl_dev::need<2, plus<>>)
__FTL_T_ALGORITHM(exclusive_scan_by_key, __ftl_dev::need<0, equal_to<>>, __ftl_dev::need<2, plus<>>)
__FTL_T_ALGORITHM(adjacent_difference, __ftl_dev::need<0, minus<>>)
__FTL_T_ALGORITHM(stable_sort, __ftl_dev::need<0, less<>>)
__FTL_T_ALGORITHM(sort, __ftl_dev::need<0, less<>>)
__FTL_T_ALGORITHM(stable_sort_by_key, __ftl_dev::need<0, less<>>)
__FTL_T_ALGORITHM(sort_by_key, __ftl_dev::need<0, less<>>)
__FTL_T_ALGORITHM(is_sorted, __ftl_dev::need<0, less<>>)
__FTL_T_ALGORITHM(is_sorted_until, __ftl_dev::need<0, less<>>)
__FTL_T_ALGORITHM(count, __ftl_dev::need<0, equal_to<>>)
__FTL_T_ALGORITHM(count_if)
__FTL_T_ALGORITHM(min_element, __ftl_dev::need<0, less<>>)
__FTL_T_ALGORITHM(max_element, __ftl_dev::need<0, less<>>)
__FTL_T_ALGORITHM(minmax_element, __ftl_dev::need<0, less<>>)
__FTL_T_ALGORITHM(find_if)
__FTL_T_ALGORITHM(find_if_not)
__FTL_T_ALGORITHM(find, __ftl_dev::need<0, equal_to<>>)
__FTL_T_ALGORITHM(any_of)
__FTL_T_ALGORITHM(all_of)
__FTL_T_ALGORITHM(none_of)
__FTL_T_ALGORITHM(equal, __ftl_dev::need<0, equal_to<>>)
__FTL_T_ALGORITHM(mismatch, __ftl_dev::need<0, equal_to<>>)
__FTL_T_ALGORITHM(gather)
__FTL_T_ALGORITHM(gather_if)
__FTL_T_ALGORITHM(scatter)
__FTL_T_ALGORITHM(scatter_if)
__FTL_T_ALGORITHM(remove_if)
__FTL_T_ALGORITHM(remove, __ftl_dev::need<0, equal_to<>>)
__FTL_T_ALGORITHM(remove_copy_if)
__FTL_T_ALGORITHM(remove_copy, __ftl_dev::need<0, equal_to<>>)
__FTL_T_ALGORITHM(replace_if)
__FTL_T_ALGORITHM(replace_copy_if)
__FTL_T_ALGORITHM(replace_copy, __ftl_dev::need<0, equal_to<>>)
__FTL_T_ALGORITHM(replace, __ftl_dev::need<0, equal_to<>>)
__FTL_T_ALGORITHM(unique, __ftl_dev::need<0, equal_to<>>)
__FTL_T_ALGORITHM(unique_copy, __ftl_dev::need<0, equal_to<>>)
__FTL_T_ALGORITHM(unique_count, __ftl_dev::need<0, equal_to<>>)
__FTL_T_ALGORITHM(unique_by_key, __ftl_dev::need<0, equal_to<>>)
__FTL_T_ALGORITHM(unique_by_key_copy, __ftl_dev::need<0, equal_to<>>)
__FTL_T_ALGORITHM(stable_partition)
__FTL_T_ALGORITHM(partition)
__FTL_T_ALGORITHM(partition_copy)
__FTL_T_ALGORITHM(stable_partition_copy)
__FTL_T_ALGORITHM(reverse)
__FTL_T_ALGORITHM(reverse_copy)
__FTL_T_ALGORITHM(swap_ranges)
__FTL_T_ALGORITHM(binary_search, __ftl_dev::need<0, less<>>)
__FTL_T_ALGORITHM(lower_bound, __ftl_dev::need<0, less<>>)
__FTL_T_ALGORITHM(upper_bound, __ftl_dev::need<0, less<>>)
__FTL_T_ALGORITHM(equal_range, __ftl_dev::need<0, less<>>)
__FTL_T_ALGORITHM(partition_point)
__FTL_T_ALGORITHM(is_partitioned)
__FTL_T_ALGORITHM(merge, __ftl_dev::need<0, less<>>)
__FTL_T_ALGORITHM(merge_by_key, __ftl_dev::need<0, less<>>)
template <class I> __FTL_T_HD ptrdiff_t distance(I a, I b) { return b - a; }
template <class I, class N> __FTL_T_HD void advance(I& a, N n) { a += n; }
template <class I> __FTL_T_HD I next(I a, ptrdiff_t n = 1) { return a + n; }
template <class I> __FTL_T_HD I prev(I a, ptrdiff_t n = 1) { return a - n; }

}

#if THRUST_DEVICE_SYSTEM == THRUST_DEVICE_SYSTEM_OMP
#include "../system/omp/execution_policy.h"
#endif
