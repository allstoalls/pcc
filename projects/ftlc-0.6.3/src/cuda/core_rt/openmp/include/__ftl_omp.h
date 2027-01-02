// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#pragma GCC system_header

struct __ftl_omp_loop {
  long begin, end, count, chunk;
  int kind;
  int ordered;
  int last;
  int started;
  void* shared;
  long ordered_at;
  struct __ftl_omp_loop* around;
};

#if defined(__cplusplus) && defined(__CUDA_ARCH__)
#include "/__ftlc__/cuda/include/__ftl_omp_device.h"
#else
#define __FTL_OMP static inline
#define __FTL_OMP_MEMBER
struct __ftl_omp_team;
struct __ftl_omp_member {
  struct __ftl_omp_team* team;
  int id, size;
  unsigned singles, loops;
  struct __ftl_omp_loop* loop;
  int threads, levels, dynamic, kind;
  long chunk;
};
#ifdef __cplusplus
extern "C" {
extern thread_local struct __ftl_omp_member __ftl_omp_me;
#else
extern _Thread_local struct __ftl_omp_member __ftl_omp_me;
#endif
void __ftl_omp_fork(int threads, int condition, void (*body)(void*), void* closure);
void __ftl_omp_loop_schedule(struct __ftl_omp_loop* l, int kind, long chunk, int ordered);
void __ftl_omp_loop_start(struct __ftl_omp_loop* l, long count);
int __ftl_omp_loop_next(struct __ftl_omp_loop* l);
void __ftl_omp_loop_end(struct __ftl_omp_loop* l);
void __ftl_omp_iteration(struct __ftl_omp_loop* l, long k);
void __ftl_omp_iteration_end(struct __ftl_omp_loop* l);
void __ftl_omp_ordered(void);
void __ftl_omp_barrier(void);
int __ftl_omp_single(void);
void* __ftl_omp_broadcast(void* p);
int* __ftl_omp_critical(const char* name);
void __ftl_omp_lock(int* lock);
void __ftl_omp_unlock(int* lock);
void __ftl_omp_team_lock(void);
void __ftl_omp_team_unlock(void);
void* __ftl_omp_allocate(unsigned long size);
void __ftl_omp_release(void* p);
#ifdef __cplusplus
}
#endif
#endif

__FTL_OMP long __ftl_omp_iterations(int enters, long first, long end, long unit, int inclusive, long step) {
  unsigned long low = (unsigned long)(step < 0 ? end : first), high = (unsigned long)(step < 0 ? first : end);
  unsigned long by = (unsigned long)(step < 0 ? -step : step);
  return enters ? (long)(((high - low) / (unsigned long)unit + (unsigned long)inclusive - 1) / by + 1) : 0;
}

#ifdef __cplusplus
namespace __ftl_omp {
template <class T, class F> __FTL_OMP void build(T* to, T* from, unsigned long n, const F& start) {
  struct Built {
    T* at;
    unsigned long n;
    __FTL_OMP_MEMBER ~Built() { while (n) at[--n].~T(); }
  } built{to, 0};
  for (unsigned long k = 0; k < n; ++k, ++built.n) start((void*)(to + k), from[k]);
  built.n = 0;
}
template <class T> struct Buffer {
  struct Room { alignas(T) unsigned char bytes[sizeof(T)]; };
  Room* room;
  T* at;
  unsigned long n;
  template <class F>
  __FTL_OMP_MEMBER Buffer(T* from, unsigned long size, const F& start) : room(new Room[size]), at((T*)room), n(0) {
    ::__ftl_omp::build(at, from, size, start);
    n = size;
  }
  Buffer(const Buffer&) = delete;
  __FTL_OMP_MEMBER ~Buffer() {
    while (n) at[--n].~T();
    delete[] room;
  }
};
template <class... F> struct Overloads : F... {
  using F::operator()...;
};
template <class... F> Overloads(F...) -> Overloads<F...>;

template <class I, class E>
__FTL_OMP long iterations(bool enters, const I& first, const E& end, int inclusive, long step) {
  if constexpr (__is_class(I)) return __ftl_omp_iterations(enters, 0, end - first, 1, inclusive, step);
  else return __ftl_omp_iterations(enters, (long)first, (long)end, (long)(decltype(first + 0){} + 1), inclusive, step);
}
template <class I> __FTL_OMP I advance(const I& first, long by) { return static_cast<I>(first + by); }
template <class T, unsigned long n> __FTL_OMP T* first(T (&range)[n]) { return range; }
template <class R> __FTL_OMP auto first(R& range) { return range.begin(); }
template <class T, unsigned long n> __FTL_OMP long count(T (&)[n]) { return (long)n; }
template <class R> __FTL_OMP long count(R& range) { return range.end() - range.begin(); }

template <class F> __FTL_OMP void parallel(int threads, bool condition, F&& body) {
#ifdef __FTL_OMP_ONE_THREAD
  body();
#else
  __ftl_omp_fork(threads, condition, [](void* closure) { (*static_cast<F*>(closure))(); }, (void*)&body);
#endif
}

template <class T, class V> __FTL_OMP void add(T* at, const V& by, T& before, T& after) {
  if constexpr (__is_integral(T) && __is_integral(V) && !__is_same(T, bool)) {
    before = __atomic_fetch_add(at, (T)by, 5), after = (T)(before + by);
  } else {
    __atomic_load(at, &before, 0);
    do after = (T)(before + by);
    while (!__atomic_compare_exchange(at, &before, &after, 0, 5, 0));
  }
}

template <class T> struct Limits;
#define __FTL_OMP_LIMITS(T, lowest, highest) \
  template <> struct Limits<T> { static constexpr T low = lowest, high = highest; };
__FTL_OMP_LIMITS(char, (char)-1 < 0 ? (char)-128 : (char)0, (char)-1 < 0 ? (char)127 : (char)255)
__FTL_OMP_LIMITS(signed char, -128, 127)
__FTL_OMP_LIMITS(unsigned char, 0, 255)
__FTL_OMP_LIMITS(short, -__SHRT_MAX__ - 1, __SHRT_MAX__)
__FTL_OMP_LIMITS(unsigned short, 0, 65535)
__FTL_OMP_LIMITS(int, -__INT_MAX__ - 1, __INT_MAX__)
__FTL_OMP_LIMITS(unsigned, 0, ~0u)
__FTL_OMP_LIMITS(long, -__LONG_MAX__ - 1, __LONG_MAX__)
__FTL_OMP_LIMITS(unsigned long, 0, ~0ul)
__FTL_OMP_LIMITS(long long, -__LONG_LONG_MAX__ - 1, __LONG_LONG_MAX__)
__FTL_OMP_LIMITS(unsigned long long, 0, ~0ull)
__FTL_OMP_LIMITS(float, -__builtin_inff(), __builtin_inff())
__FTL_OMP_LIMITS(double, -__builtin_inf(), __builtin_inf())
__FTL_OMP_LIMITS(long double, -__builtin_infl(), __builtin_infl())
#undef __FTL_OMP_LIMITS
}

#define __FTL_OMP_REDUCTION(name, start, join) \
  template <class T> __FTL_OMP void __ftl_omp_init_##name(void* to, const T&) { ::new (to) T(start); } \
  template <class T> __FTL_OMP void __ftl_omp_combine_##name(T& x, const T& y) { join; } \
  template <class T, unsigned long n> __FTL_OMP void __ftl_omp_combine_##name(T (&x)[n], T (&y)[n]) { \
    for (unsigned long k = 0; k < n; ++k) __ftl_omp_combine_##name(x[k], y[k]); \
  }
__FTL_OMP_REDUCTION(add, T(), x = x + y)
__FTL_OMP_REDUCTION(mul, T(1), x = x * y)
__FTL_OMP_REDUCTION(and, T(~T()), x = x & y)
__FTL_OMP_REDUCTION(or, T(), x = x | y)
__FTL_OMP_REDUCTION(xor, T(), x = x ^ y)
__FTL_OMP_REDUCTION(all, T(1), x = x && y)
__FTL_OMP_REDUCTION(any, T(), x = x || y)
__FTL_OMP_REDUCTION(min, ::__ftl_omp::Limits<T>::high, if (y < x) x = y)
__FTL_OMP_REDUCTION(max, ::__ftl_omp::Limits<T>::low, if (x < y) x = y)
#undef __FTL_OMP_REDUCTION
#endif
#undef __FTL_OMP
