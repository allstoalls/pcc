// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#pragma GCC system_header
#include "../../cub/detail/device.h"

namespace thrust {
struct use_default;
namespace __ftl_dev { struct to_raw; }
template <class T> T* __ftl_change(__ftl_dev::to_raw&, const device_ptr<T>& p) { return p.get(); }
template <class I> using __ftl_seen_by = typename __ftl_seen<typename I::reference>::type;
template <class I> struct __ftl_plain_refs : __ftl_iter<__ftl_plain_refs<I>, typename I::value_type, __ftl_seen_by<I>> {
  I base_;
  __FTL_T_HD explicit __ftl_plain_refs(const I& i) : base_(i) {}
  __FTL_T_HD __ftl_seen_by<I> operator*() const { return raw_reference_cast(*base_); }
  __FTL_T_HD void step(ptrdiff_t n) { base_ += n; }
  __FTL_T_HD ptrdiff_t distance(const __ftl_plain_refs& o) const { return base_ - o.base_; }
};
template <__ftl_from_facade I> requires(!std::is_same_v<__ftl_seen_by<I>, typename I::reference>)
__ftl_plain_refs<I> __ftl_change(__ftl_dev::to_raw&, const I& i) { return __ftl_plain_refs<I>(i); }
namespace __ftl_dev {

namespace cd = ::cub::detail;
using cd::i64;
using cd::u64;
template <class I> using value_t = iterator_value_t<I>;

enum System { Any = 0, Host = 1, Device = 2 };
template <class T> struct kind {
  static constexpr int side = __builtin_ftlc_callable_side(T);
  static constexpr bool iterator = requires { typename std::iterator_traits<T>::iterator_category; };
  static constexpr bool functor = !iterator && side != 0;
  static constexpr System system = iterator ? Host : Any;
  static constexpr bool ok = iterator || ((!functor || (side & 2)) && std::is_trivially_destructible_v<T>);
};
template <class... T>
constexpr System system_of = ((kind<T>::system == Host) || ...)     ? Host
                             : ((kind<T>::system == Device) || ...) ? Device
                                                                    : Any;
template <System S, bool Ok> struct iterator_kind {
  static constexpr bool iterator = true, functor = false, ok = Ok;
  static constexpr System system = S;
};
template <class S>
constexpr System system_named =
    std::is_void_v<S> || std::is_same_v<S, use_default> || std::is_same_v<S, any_system_tag> ? Any
    : std::is_base_of_v<__ftl_device_policy, S>                                              ? Device
                                                                                             : Host;
template <class T> struct kind<T*> : iterator_kind<Host, std::is_trivially_destructible_v<T>> {};
template <class R, class... A> struct kind<R (*)(A...)> {
  static constexpr bool iterator = false, functor = true, ok = false;
  static constexpr System system = Any;
};
template <class T> struct kind<device_ptr<T>> : iterator_kind<Device, std::is_trivially_destructible_v<T>> {};
template <class T> struct kind<universal_ptr<T>> : iterator_kind<Device, std::is_trivially_destructible_v<T>> {};
template <class T, class A, class B, class C>
struct kind<counting_iterator<T, A, B, C>> : iterator_kind<system_named<A>, true> {};
template <class T, class I, class S>
struct kind<constant_iterator<T, I, S>> : iterator_kind<system_named<S>, std::is_trivially_destructible_v<T>> {};
template <__ftl_from_facade I> struct kind<I>
    : iterator_kind<system_named<typename I::__ftl_system>, std::is_trivially_destructible_v<I>> {};
template <class T> struct kind<discard_iterator<T>> : iterator_kind<system_named<T>, true> {};
template <class F, class I, class R, class V> struct kind<transform_iterator<F, I, R, V>>
    : iterator_kind<kind<I>::system, kind<I>::ok && kind<F>::ok> {};
template <class F, class I> struct kind<transform_output_iterator<F, I>>
    : iterator_kind<kind<I>::system, kind<I>::ok && kind<F>::ok> {};
template <class E, class M> struct kind<permutation_iterator<E, M>>
    : iterator_kind<system_of<E, M>, kind<E>::ok && kind<M>::ok> {};
template <class... I> struct kind<zip_iterator<tuple<I...>>> : iterator_kind<system_of<I...>, (kind<I>::ok && ...)> {};
template <class I> struct kind<std::reverse_iterator<I>> : iterator_kind<kind<I>::system, kind<I>::ok> {};
template <class F> struct kind<__ftl_zip_fn<F>> : kind<F> {};
template <class F> struct kind<__ftl_not<F>> : kind<F> {};
}
template <class I> struct iterator_system {
  using type = std::conditional_t<__ftl_dev::kind<I>::system == __ftl_dev::Host, host_system_tag,
               std::conditional_t<__ftl_dev::kind<I>::system == __ftl_dev::Device, device_system_tag, any_system_tag>>;
};
template <class I> using iterator_system_t = typename iterator_system<I>::type;
namespace __ftl_dev {

template <class F, class V> struct usable { static constexpr bool ok = true; };
#define __FTL_T_USABLE(F, Op) \
  template <class T, class V> struct usable<F<T>, V> { \
    typedef std::conditional_t<std::is_void_v<T>, V, T> A; \
    static constexpr bool check() { \
      if constexpr (std::is_class_v<A> && requires(const A& a) { a Op a; }) \
        return __builtin_ftlc_device_ok(std::declval<const A&>() Op std::declval<const A&>()); \
      else return true; \
    } \
    static constexpr bool ok = check(); \
  };
__FTL_T_USABLE(less, <)
__FTL_T_USABLE(greater, >)
__FTL_T_USABLE(less_equal, <=)
__FTL_T_USABLE(greater_equal, >=)
__FTL_T_USABLE(equal_to, ==)
__FTL_T_USABLE(not_equal_to, !=)
__FTL_T_USABLE(plus, +)
__FTL_T_USABLE(minus, -)
__FTL_T_USABLE(multiplies, *)
__FTL_T_USABLE(maximum, <)
__FTL_T_USABLE(minimum, <)
#undef __FTL_T_USABLE
template <class T, class = void> struct value_of { typedef T type; };
template <class T> requires(kind<T>::iterator) struct value_of<T> { typedef iterator_value_t<T> type; };
template <size_t N, class F> struct need {
  template <class... A> static constexpr bool check() {
    if constexpr (N < sizeof...(A))
      return usable<F, typename value_of<std::tuple_element_t<N, std::tuple<A...>>>::type>::ok;
    else return true;
  }
};
template <class... Needs> struct needs {
  template <class First, class... A> static constexpr bool met() {
    typedef typename value_of<First>::type V;
    if (!(kind<First>::ok && ... && kind<A>::ok) || !std::is_trivially_destructible_v<V>) return false;
    if (!(usable<First, V>::ok && ... && usable<A, V>::ok)) return false;
    if constexpr ((kind<A>::functor || ... || false)) return true;
    else return (Needs::template check<First, A...>() && ... && true);
  }
};
template <class Needs, class P, class... A> constexpr bool use_kernels() {
  constexpr bool device = std::is_void_v<P> ? system_of<A...> != Host : std::is_base_of_v<__ftl_device_policy, P>;
  if constexpr (device) return Needs::template met<A...>();
  else return false;
}

struct run {
  cudaStream_t stream = nullptr;
  bool wait = true;
  cudaError_t before = ::cudaPeekAtLastError();
  void* allocator = nullptr;
  void* (*allocate)(void*, size_t) = nullptr;
  void (*deallocate)(void*, void*, size_t) = nullptr;

  run() = default;
  template <class P> explicit run(const P& p) {
    if constexpr (requires { p.stream_; })
      stream = p.stream_, wait = p.wait_, allocator = p.allocator_, allocate = p.allocate_, deallocate = p.deallocate_;
    if constexpr (__ftl_custom<P>) {
      if constexpr (requires(char* buffer) {
        get_temporary_buffer<char>(__ftl_only(p), 1);
        return_temporary_buffer(__ftl_only(p), buffer, 1);
      }) {
        allocator = (void*)&p;
        allocate = [](void* policy, size_t n) -> void* {
          auto buffer = get_temporary_buffer<char>(__ftl_only(*(const P*)policy), (ptrdiff_t)n);
          return (void*)thrust::raw_pointer_cast(buffer.first);
        };
        deallocate = [](void* policy, void* buffer, size_t n) {
          return_temporary_buffer(__ftl_only(*(const P*)policy), (char*)buffer, (ptrdiff_t)n);
        };
      }
    }
  }
  static void check(cudaError_t e) {
    if (e == cudaSuccess) return;
    ::cudaGetLastError();
    thrust::__ftl_fail(e, "thrust");
  }
  void sync() const {
    check(::cudaStreamSynchronize(stream));
    if (const cudaError_t e = ::cudaPeekAtLastError(); e != before) check(e);
  }
  void end() const {
    if (wait) sync();
  }
};
struct scratch {
  const run& context;
  char* data = nullptr;
  size_t bytes;
  scratch(const run& c, size_t n) : context(c), bytes(n ? n : 1) {
    if (c.allocate) data = (char*)c.allocate(c.allocator, bytes);
    else if (::__ftl_cuda_scratch((void**)&data, bytes, c.stream) != cudaSuccess) {
      ::cudaGetLastError();
      throw std::bad_alloc();
    }
  }
  scratch(const scratch&) = delete;
  ~scratch() {
    if (context.allocate) context.deallocate(context.allocator, data, bytes);
    else ::__ftl_cuda_scratch_free(data, context.stream);
  }
};

template <class R, class F> R result_of(const run& c, F call) {
  size_t bytes = 0;
  call(nullptr, bytes, (R*)nullptr);
  bytes = (bytes + 63) & ~(size_t)63;
  scratch t(c, bytes + sizeof(R));
  run::check(call((void*)t.data, bytes, (R*)(t.data + bytes)));
  alignas(R) char out[sizeof(R)];
  run::check(::cudaMemcpyAsync(out, t.data + bytes, sizeof(R), cudaMemcpyDeviceToHost, c.stream));
  c.sync();
  return *(R*)out;
}
template <class F> void with_scratch(const run& c, F call) {
  size_t bytes = 0;
  call(nullptr, bytes);
  scratch t(c, bytes);
  run::check(call((void*)t.data, bytes));
  c.sync();
}

template <class I> I raw(I i) { return i; }
struct to_raw { char unused; };
template <class T> T* raw(device_ptr<T> p) { return p.get(); }
template <class T> T* raw(universal_ptr<T> p) { return p.get(); }
template <class I> requires(__ftl_on_device<I>) auto raw(I i) {
  to_raw m;
  return thrust::__ftl_change(m, i);
}
template <class I> using raw_t = decltype(__ftl_dev::raw(std::declval<I>()));
template <class I> constexpr bool contiguous = std::is_pointer_v<raw_t<I>>;
template <class I, class O> bool overlap(I a, u64 n, O o, u64 m) {
  if constexpr (contiguous<I> && contiguous<O>) {
    const char *p = (const char*)raw(a), *q = (const char*)raw(o);
    return p < (const char*)(raw(o) + m) && q < (const char*)(raw(a) + n);
  }
  return false;
}

template <class Op> constexpr bool commutes = false;
template <class T> constexpr bool commutes<plus<T>> = true;
template <class T> constexpr bool commutes<multiplies<T>> = true;
template <class T> constexpr bool commutes<bit_and<T>> = true;
template <class T> constexpr bool commutes<bit_or<T>> = true;
template <class T> constexpr bool commutes<bit_xor<T>> = true;
template <class T> constexpr bool commutes<maximum<T>> = true;
template <class T> constexpr bool commutes<minimum<T>> = true;
template <> constexpr bool commutes<cub::Sum> = true;
template <> constexpr bool commutes<cub::Min> = true;

template <class A, class In, class Op, class T = A> T reduce_n(const run& c, In in, u64 n, Op op, cd::maybe<T> init) {
  constexpr bool any_order = commutes<Op> && std::is_arithmetic_v<A> && std::is_arithmetic_v<decltype(in(0))>;
  return result_of<T>(c, [&](void* temp, size_t& bytes, T* out) {
    return cd::reduce<A, !any_order>(temp, bytes, in, cd::write_result<T*>{out}, n, op, init, c.stream);
  });
}
template <class T, class I> struct read_as {
  I in;
  __device__ __forceinline__ T operator()(u64 i) { return in[i]; }
};
template <class I, class F> struct read_mapped {
  I in;
  F f;
  __device__ __forceinline__ auto operator()(u64 i) { return f(in[i]); }
};
template <class T, class I, class J, class F> struct read_mapped_pair {
  I in;
  J in2;
  F f;
  __device__ __forceinline__ T operator()(u64 i) { return f(in[i], in2[i]); }
};

template <class F> i64 first_of(const run& c, u64 n, F flag) {
  if (!n) return 0;
  auto index = [=] __device__(u64 i) mutable -> i64 { return flag(i) ? (i64)i : (i64)n; };
  return reduce_n<i64>(c, index, n, cub::Min{}, {(i64)n, true});
}
template <class F> void each(const run& c, u64 n, F f) {
  run::check(cd::for_n(n, f, c.stream));
  c.end();
}

template <class I, class F> I for_each(const run& c, I a, I b, F f) {
  auto p = raw(a);
  return each(c, b - a, [=] __device__(u64 i) mutable { f(p[i]); }), b;
}
template <class I, class N, class F>
I for_each_n(const run& c, I a, N n, F f) { return __ftl_dev::for_each(c, a, a + n, f); }
template <class I, class O> O copy(const run& c, I a, I b, O o) {
  const u64 n = b - a;
  if constexpr (contiguous<I> && contiguous<O> && std::is_trivially_copyable_v<value_t<I>> &&
                std::is_same_v<value_t<I>, value_t<O>>) {
    if (!n) return o;
    void* to = (void*)raw(o);
    const void* from = (const void*)raw(a);
    const size_t bytes = n * sizeof(value_t<I>);
    if (overlap(a, n, o, n)) {
      if (to == from) return o + n;
      scratch t(c, bytes);
      run::check(::cudaMemcpyAsync(t.data, from, bytes, cudaMemcpyDefault, c.stream));
      run::check(::cudaMemcpyAsync(to, t.data, bytes, cudaMemcpyDefault, c.stream));
      c.sync();
    } else {
      run::check(::cudaMemcpyAsync(to, from, bytes, cudaMemcpyDefault, c.stream));
      c.end();
    }
  } else {
    auto p = raw(a);
    auto q = raw(o);
    each(c, n, [=] __device__(u64 i) mutable { q[i] = p[i]; });
  }
  return o + n;
}
template <class I, class N, class O> O copy_n(const run& c, I a, N n, O o) { return __ftl_dev::copy(c, a, a + n, o); }
template <class I, class O> O uninitialized_copy(const run& c, I a, I b, O o) { return __ftl_dev::copy(c, a, b, o); }
template <class I, class T> void fill(const run& c, I a, I b, const T& v) {
  auto p = raw(a);
  const T x = v;
  each(c, b - a, [=] __device__(u64 i) mutable { p[i] = x; });
}
template <class I, class N, class T>
I fill_n(const run& c, I a, N n, const T& v) { return __ftl_dev::fill(c, a, a + n, v), a + n; }
template <class I, class T> void uninitialized_fill(const run& c, I a, I b, const T& v) { __ftl_dev::fill(c, a, b, v); }
template <class I, class N, class T>
I uninitialized_fill_n(const run& c, I a, N n, const T& v) { return __ftl_dev::fill_n(c, a, n, v); }
template <class I, class N, class O>
O uninitialized_copy_n(const run& c, I a, N n, O o) { return __ftl_dev::copy_n(c, a, n, o); }
template <class I> void sequence(const run& c, I a, I b) {
  auto p = raw(a);
  each(c, b - a, [=] __device__(u64 i) mutable { p[i] = (value_t<I>)i; });
}
template <class I, class T> void sequence(const run& c, I a, I b, T first) {
  auto p = raw(a);
  each(c, b - a, [=] __device__(u64 i) mutable { p[i] = first + (T)i; });
}
template <class I, class T> void sequence(const run& c, I a, I b, T first, T step) {
  auto p = raw(a);
  each(c, b - a, [=] __device__(u64 i) mutable { p[i] = first + (T)i * step; });
}
template <class I, class F> void tabulate(const run& c, I a, I b, F f) {
  auto p = raw(a);
  each(c, b - a, [=] __device__(u64 i) mutable { p[i] = f((ptrdiff_t)i); });
}
template <class I, class F> void generate(const run& c, I a, I b, F f) {
  auto p = raw(a);
  each(c, b - a, [=] __device__(u64 i) mutable { p[i] = f(); });
}
template <class I, class N, class F>
I generate_n(const run& c, I a, N n, F f) { return __ftl_dev::generate(c, a, a + n, f), a + n; }
template <class I, class O, class F> O transform(const run& c, I a, I b, O o, F f) {
  auto p = raw(a);
  auto q = raw(o);
  return each(c, b - a, [=] __device__(u64 i) mutable { q[i] = f(p[i]); }), o + (b - a);
}
template <class I, class J, class O, class F> O transform(const run& c, I a, I b, J a2, O o, F f) {
  auto p = raw(a);
  auto p2 = raw(a2);
  auto q = raw(o);
  return each(c, b - a, [=] __device__(u64 i) mutable { q[i] = f(p[i], p2[i]); }), o + (b - a);
}
template <class I, class O, class F, class G> O transform_if(const run& c, I a, I b, O o, F f, G when) {
  auto p = raw(a);
  auto q = raw(o);
  return each(c, b - a, [=] __device__(u64 i) mutable { if (when(p[i])) q[i] = f(p[i]); }), o + (b - a);
}
template <class I, class S, class O, class F, class G> O transform_if(const run& c, I a, I b, S s, O o, F f, G when) {
  auto p = raw(a);
  auto t = raw(s);
  auto q = raw(o);
  return each(c, b - a, [=] __device__(u64 i) mutable { if (when(t[i])) q[i] = f(p[i]); }), o + (b - a);
}
template <class I, class J, class S, class O, class F, class G>
O transform_if(const run& c, I a, I b, J a2, S s, O o, F f, G when) {
  auto p = raw(a);
  auto p2 = raw(a2);
  auto t = raw(s);
  auto q = raw(o);
  return each(c, b - a, [=] __device__(u64 i) mutable { if (when(t[i])) q[i] = f(p[i], p2[i]); }), o + (b - a);
}
template <class M, class I, class O> O gather(const run& c, M a, M b, I in, O o) {
  auto m = raw(a);
  auto p = raw(in);
  auto q = raw(o);
  return each(c, b - a, [=] __device__(u64 i) mutable { q[i] = p[(ptrdiff_t)m[i]]; }), o + (b - a);
}
template <class M, class S, class I, class O, class F> O gather_if(const run& c, M a, M b, S s, I in, O o, F f) {
  auto m = raw(a);
  auto t = raw(s);
  auto p = raw(in);
  auto q = raw(o);
  return each(c, b - a, [=] __device__(u64 i) mutable { if (f(t[i])) q[i] = p[(ptrdiff_t)m[i]]; }), o + (b - a);
}
template <class M, class S, class I, class O>
O gather_if(const run& c, M a, M b, S s, I in, O o) { return __ftl_dev::gather_if(c, a, b, s, in, o, identity<>()); }
template <class I, class M, class O> void scatter(const run& c, I a, I b, M to, O o) {
  auto p = raw(a);
  auto m = raw(to);
  auto q = raw(o);
  each(c, b - a, [=] __device__(u64 i) mutable { q[(ptrdiff_t)m[i]] = p[i]; });
}
template <class I, class M, class S, class O, class F> void scatter_if(const run& c, I a, I b, M to, S s, O o, F f) {
  auto p = raw(a);
  auto m = raw(to);
  auto t = raw(s);
  auto q = raw(o);
  each(c, b - a, [=] __device__(u64 i) mutable { if (f(t[i])) q[(ptrdiff_t)m[i]] = p[i]; });
}
template <class I, class M, class S, class O>
void scatter_if(const run& c, I a, I b, M to, S s, O o) { __ftl_dev::scatter_if(c, a, b, to, s, o, identity<>()); }
template <class I, class F, class T> void replace_if(const run& c, I a, I b, F f, const T& v) {
  auto p = raw(a);
  const T x = v;
  each(c, b - a, [=] __device__(u64 i) mutable { if (f(p[i])) p[i] = x; });
}
template <class I, class S, class F, class T> void replace_if(const run& c, I a, I b, S s, F f, const T& v) {
  auto p = raw(a);
  auto t = raw(s);
  const T x = v;
  each(c, b - a, [=] __device__(u64 i) mutable { if (f(t[i])) p[i] = x; });
}
template <class I, class T> void replace(const run& c, I a, I b, const T& from, const T& to) {
  auto p = raw(a);
  const T x = from, y = to;
  each(c, b - a, [=] __device__(u64 i) mutable { if (p[i] == x) p[i] = y; });
}
template <class I, class S, class O, class F, class T>
O replace_copy_if(const run& c, I a, I b, S s, O o, F f, const T& v) {
  auto p = raw(a);
  auto t = raw(s);
  auto q = raw(o);
  const T x = v;
  each(c, b - a, [=] __device__(u64 i) mutable {
    if (f(t[i])) q[i] = x;
    else q[i] = p[i];
  });
  return o + (b - a);
}
template <class I, class O, class F, class T> O replace_copy_if(const run& c, I a, I b, O o, F f, const T& v) {
  return __ftl_dev::replace_copy_if(c, a, b, a, o, f, v);
}
template <class I, class O, class T> O replace_copy(const run& c, I a, I b, O o, const T& from, const T& to) {
  const T x = from;
  return __ftl_dev::replace_copy_if(c, a, b, a, o, [=] __device__(const auto& e) { return e == x; }, to);
}
template <class I, class O> O reverse_copy(const run& c, I a, I b, O o) {
  auto p = raw(a);
  auto q = raw(o);
  const u64 n = b - a;
  return each(c, n, [=] __device__(u64 i) mutable { q[i] = p[n - 1 - i]; }), o + n;
}
template <class I> void reverse(const run& c, I a, I b) {
  typedef value_t<I> V;
  auto p = raw(a);
  const u64 n = b - a;
  each(c, n / 2, [=] __device__(u64 i) mutable {
    const V x = p[i], y = p[n - 1 - i];
    p[i] = y, p[n - 1 - i] = x;
  });
}
template <class I, class J> J swap_ranges(const run& c, I a, I b, J a2) {
  auto p = raw(a);
  auto q = raw(a2);
  each(c, b - a, [=] __device__(u64 i) mutable {
    const value_t<I> x = p[i];
    const value_t<J> y = q[i];
    p[i] = y, q[i] = x;
  });
  return a2 + (b - a);
}
template <class I, class O, class F> O adjacent_difference(const run& c, I a, I b, O o, F f) {
  typedef value_t<I> V;
  const u64 n = b - a;
  auto q = raw(o);
  auto work = [&](auto p) {
    each(c, n, [=] __device__(u64 i) mutable {
      if (i) q[i] = f((V)p[i], (V)p[i - 1]);
      else q[i] = (V)p[i];
    });
  };
  if constexpr (contiguous<I> && contiguous<O>) {
    if (!overlap(a, n, o, n)) return work(raw(a)), o + n;
  }
  scratch t(c, n * sizeof(V));
  V* copy = (V*)t.data;
  auto p = raw(a);
  each(c, n, [=] __device__(u64 i) mutable { copy[i] = p[i]; });
  work((const V*)copy);
  c.sync();
  return o + n;
}
template <class I, class O> O adjacent_difference(const run& c, I a, I b, O o) {
  return __ftl_dev::adjacent_difference(c, a, b, o, minus<value_t<I>>());
}

template <class T> requires(std::is_default_constructible_v<T>) struct reducible { typedef T type; };
template <class F, class T, class V> using sum_t = std::decay_t<std::invoke_result_t<F&, T&, V>>;
template <class F, class T, class V, class A = sum_t<F, T, V>>
concept adds = std::is_convertible_v<V, A> &&
    std::is_invocable_r_v<A, F&, A&, V> && std::is_invocable_r_v<A, F&, A&, A> && std::is_invocable_r_v<T, F&, T&, A> &&
    std::is_default_constructible_v<A> && std::is_default_constructible_v<T>;
template <class I, class T, class F> requires(adds<F, T, value_t<I>>) T reduce(const run& c, I a, I b, T init, F f) {
  using A = sum_t<F, T, value_t<I>>;
  using Read = cd::reduction_input<value_t<I>, raw_t<I>, read_as<value_t<I>, raw_t<I>>>;
  return reduce_n<A>(c, Read{raw(a)}, b - a, f, cd::maybe<T>{init, true});
}
template <class I, class T> requires(std::is_convertible_v<value_t<I>, T>)
T reduce(const run& c, I a, I b, T init) { return __ftl_dev::reduce(c, a, b, init, plus<T>()); }
template <class I> value_t<I> reduce(const run& c, I a, I b) { return __ftl_dev::reduce(c, a, b, value_t<I>()); }
template <class F, class I> using mapped_t = std::decay_t<std::invoke_result_t<F&, __ftl_ref_t<raw_t<I>>>>;
template <class I, class F, class T, class G> requires(adds<G, T, mapped_t<F, I>>)
T transform_reduce(const run& c, I a, I b, F f, T init, G g) {
  using A = sum_t<G, T, mapped_t<F, I>>;
  return reduce_n<A>(c, read_mapped<raw_t<I>, F>{raw(a), f}, b - a, g, cd::maybe<T>{init, true});
}
template <class I, class J, class T, class F, class G>
requires(std::is_convertible_v<std::invoke_result_t<G&, __ftl_ref_t<raw_t<I>>, __ftl_ref_t<raw_t<J>>>, T> &&
         adds<F, T, T>)
T inner_product(const run& c, I a, I b, J a2, T init, F f, G g) {
  using A = sum_t<F, T, T>;
  using Read = read_mapped_pair<T, raw_t<I>, raw_t<J>, G>;
  return reduce_n<A>(c, Read{raw(a), raw(a2), g}, b - a, f, cd::maybe<T>{init, true});
}
template <class I, class J, class T> T inner_product(const run& c, I a, I b, J a2, T init) {
  return __ftl_dev::inner_product(c, a, b, a2, init, plus<T>(), multiplies<T>());
}
template <class I, class F> ptrdiff_t count_if(const run& c, I a, I b, F f) {
  auto p = raw(a);
  auto one = [=] __device__(u64 i) mutable -> i64 { return f(p[i]) ? 1 : 0; };
  return reduce_n<i64>(c, one, b - a, cub::Sum{}, {0, true});
}
template <class I, class T> ptrdiff_t count(const run& c, I a, I b, const T& v) {
  auto p = raw(a);
  const T x = v;
  auto one = [=] __device__(u64 i) mutable -> i64 { return p[i] == x ? 1 : 0; };
  return reduce_n<i64>(c, one, b - a, cub::Sum{}, {0, true});
}
template <class V> struct indexed {
  i64 index;
  V value;
};
template <bool Max, class I, class F> I extremum(const run& c, I a, I b, F f) {
  typedef indexed<value_t<I>> A;
  const u64 n = b - a;
  if (n < 2) return a;
  auto p = raw(a);
  auto item = [=] __device__(u64 i) mutable -> A { return {(i64)i, p[i]}; };
  auto better = [=] __device__(const A& x, const A& y) mutable -> A {
    return (Max ? (bool)f(x.value, y.value) : (bool)f(y.value, x.value)) ? y : x;
  };
  return a + reduce_n<A>(c, item, n, better, cd::maybe<A>{A{}, false}).index;
}
template <class I, class F = less<>>
I min_element(const run& c, I a, I b, F f = {}) { return extremum<false>(c, a, b, f); }
template <class I, class F = less<>>
I max_element(const run& c, I a, I b, F f = {}) { return extremum<true>(c, a, b, f); }
template <class I, class F = less<>> pair<I, I> minmax_element(const run& c, I a, I b, F f = {}) {
  return {extremum<false>(c, a, b, f), extremum<true>(c, a, b, f)};
}

template <class I, class F> I find_if(const run& c, I a, I b, F f) {
  auto p = raw(a);
  return a + first_of(c, b - a, [=] __device__(u64 i) mutable { return (bool)f(p[i]); });
}
template <class I, class F> I find_if_not(const run& c, I a, I b, F f) {
  auto p = raw(a);
  return a + first_of(c, b - a, [=] __device__(u64 i) mutable { return !f(p[i]); });
}
template <class I, class T> I find(const run& c, I a, I b, const T& v) {
  auto p = raw(a);
  const T x = v;
  return a + first_of(c, b - a, [=] __device__(u64 i) mutable { return (bool)(p[i] == x); });
}
template <class I, class F> bool any_of(const run& c, I a, I b, F f) { return __ftl_dev::find_if(c, a, b, f) != b; }
template <class I, class F> bool all_of(const run& c, I a, I b, F f) { return __ftl_dev::find_if_not(c, a, b, f) == b; }
template <class I, class F> bool none_of(const run& c, I a, I b, F f) { return __ftl_dev::find_if(c, a, b, f) == b; }
template <class I, class J, class F = equal_to<value_t<I>>> bool equal(const run& c, I a, I b, J a2, F f = {}) {
  auto p = raw(a);
  auto q = raw(a2);
  const i64 n = b - a;
  return first_of(c, n, [=] __device__(u64 i) mutable { return !f(p[i], q[i]); }) == n;
}
template <class I, class J, class F = equal_to<value_t<I>>>
pair<I, J> mismatch(const run& c, I a, I b, J a2, F f = {}) {
  auto p = raw(a);
  auto q = raw(a2);
  const i64 at = first_of(c, b - a, [=] __device__(u64 i) mutable { return !f(p[i], q[i]); });
  return {a + at, a2 + at};
}
template <class I, class F = less<>> I is_sorted_until(const run& c, I a, I b, F f = {}) {
  const i64 n = b - a - 1;
  if (n < 1) return b;
  auto p = raw(a);
  return a + 1 + first_of(c, n, [=] __device__(u64 i) mutable { return (bool)f(p[i + 1], p[i]); });
}
template <class I, class F = less<>>
bool is_sorted(const run& c, I a, I b, F f = {}) { return __ftl_dev::is_sorted_until(c, a, b, f) == b; }
template <bool Upper, class I, class V, class F> __device__ u64 bound_of(I p, u64 n, const V& v, F& f) {
  u64 low = 0;
  while (low < n) {
    const u64 middle = (low + n) / 2;
    bool before;
    if constexpr (Upper) before = !f(v, p[middle]);
    else before = (bool)f(p[middle], v);
    if (before) low = middle + 1;
    else n = middle;
  }
  return low;
}
template <bool Upper, class I, class V, class O, class F> O bounds(const run& c, I a, I b, V va, V vb, O o, F f) {
  auto p = raw(a);
  auto v = raw(va);
  auto q = raw(o);
  const u64 n = b - a;
  each(c, vb - va, [=] __device__(u64 i) mutable { q[i] = bound_of<Upper>(p, n, (value_t<V>)v[i], f); });
  return o + (vb - va);
}
template <class I, class V, class O, class F = less<>> requires(kind<V>::iterator && kind<O>::iterator)
O lower_bound(const run& c, I a, I b, V va, V vb, O o, F f = {}) { return bounds<false>(c, a, b, va, vb, o, f); }
template <class I, class V, class O, class F = less<>> requires(kind<V>::iterator && kind<O>::iterator)
O upper_bound(const run& c, I a, I b, V va, V vb, O o, F f = {}) { return bounds<true>(c, a, b, va, vb, o, f); }
template <class I, class V, class O, class F = less<>> requires(kind<V>::iterator && kind<O>::iterator)
O binary_search(const run& c, I a, I b, V va, V vb, O o, F f = {}) {
  auto p = raw(a);
  auto v = raw(va);
  auto q = raw(o);
  const u64 n = b - a;
  each(c, vb - va, [=] __device__(u64 i) mutable {
    const value_t<V> x = v[i];
    const u64 at = bound_of<false>(p, n, x, f);
    q[i] = at < n && !f(x, p[at]);
  });
  return o + (vb - va);
}
template <class F> i64 position(const run& c, F find) {
  return result_of<i64>(c, [&](void* temp, size_t& bytes, i64* out) {
    if (temp) return cd::for_n(1, [=] __device__(u64) mutable { *out = (i64)find(); }, c.stream);
    bytes = 0;
    return cudaSuccess;
  });
}
template <class I, class T, class F = less<>> I lower_bound(const run& c, I a, I b, const T& v, F f = {}) {
  auto find = [=, n = (u64)(b - a), p = raw(a)] __device__() mutable { return bound_of<false>(p, n, v, f); };
  return a + position(c, find);
}
template <class I, class T, class F = less<>> I upper_bound(const run& c, I a, I b, const T& v, F f = {}) {
  auto find = [=, n = (u64)(b - a), p = raw(a)] __device__() mutable { return bound_of<true>(p, n, v, f); };
  return a + position(c, find);
}
template <class I, class T, class F = less<>> bool binary_search(const run& c, I a, I b, const T& v, F f = {}) {
  return position(c, [=, n = (u64)(b - a), p = raw(a)] __device__() mutable {
    const u64 at = bound_of<false>(p, n, v, f);
    return at < n && !f(v, p[at]);
  });
}
template <class I, class T, class F = less<>> pair<I, I> equal_range(const run& c, I a, I b, const T& v, F f = {}) {
  return {__ftl_dev::lower_bound(c, a, b, v, f), __ftl_dev::upper_bound(c, a, b, v, f)};
}
template <class I, class F> I partition_point(const run& c, I a, I b, F f) {
  return a + position(c, [=, n = (u64)(b - a), p = raw(a)] __device__() mutable {
    auto before = [&](const auto& x, int) { return f(x); };
    return bound_of<false>(p, n, 0, before);
  });
}
template <class I, class F> bool is_partitioned(const run& c, I a, I b, F f) {
  const i64 n = b - a - 1;
  if (n < 1) return true;
  auto p = raw(a);
  return first_of(c, n, [=] __device__(u64 i) mutable { return !f(p[i]) && f(p[i + 1]); }) == n;
}

template <class I, class O, class F> requires(std::is_default_constructible_v<value_t<I>>)
O inclusive_scan(const run& c, I a, I b, O o, F f) {
  typedef value_t<I> A;
  const u64 n = b - a;
  if (n) with_scratch(c, [&](void* temp, size_t& bytes) {
    return cd::scan<A>(temp, bytes, read_as<A, raw_t<I>>{raw(a)}, cd::write_after<raw_t<O>>{raw(o)}, n, f,
                       cd::maybe<A>{A{}, false}, c.stream);
  });
  return o + n;
}
template <class I, class O>
O inclusive_scan(const run& c, I a, I b, O o) { return __ftl_dev::inclusive_scan(c, a, b, o, plus<>()); }
template <class I, class O, class T, class F, class A = sum_t<F, T, value_t<I>&>>
requires(std::is_default_constructible_v<A> && std::is_convertible_v<value_t<I>, A> && std::is_convertible_v<T, A>)
O inclusive_scan(const run& c, I a, I b, O o, T init, F f) {
  const u64 n = b - a;
  if (n) with_scratch(c, [&](void* temp, size_t& bytes) {
    return cd::scan<A>(temp, bytes, read_as<A, raw_t<I>>{raw(a)}, cd::write_after<raw_t<O>>{raw(o)}, n, f,
                       cd::maybe<A>{cd::converted<A>(init), true}, c.stream);
  });
  return o + n;
}
template <class I, class O, class T, class F>
requires(std::is_default_constructible_v<T> && std::is_convertible_v<value_t<I>, T>)
O exclusive_scan(const run& c, I a, I b, O o, T init, F f) {
  const u64 n = b - a;
  if (n) with_scratch(c, [&](void* temp, size_t& bytes) {
    return cd::scan<T>(temp, bytes, read_as<T, raw_t<I>>{raw(a)}, cd::write_before<raw_t<O>>{raw(o)}, n, f,
                       cd::maybe<T>{init, true}, c.stream);
  });
  return o + n;
}
template <class I, class O, class T>
O exclusive_scan(const run& c, I a, I b, O o, T init) { return __ftl_dev::exclusive_scan(c, a, b, o, init, plus<>()); }
template <class I, class O>
O exclusive_scan(const run& c, I a, I b, O o) { return __ftl_dev::exclusive_scan(c, a, b, o, value_t<I>(), plus<>()); }
template <class I, class O, class F, class G> O transform_inclusive_scan(const run& c, I a, I b, O o, F f, G g) {
  return __ftl_dev::inclusive_scan(c, thrust::make_transform_iterator(raw(a), f),
                                   thrust::make_transform_iterator(raw(b), f), o, g);
}
template <class I, class O, class F, class T, class G>
O transform_exclusive_scan(const run& c, I a, I b, O o, F f, T init, G g) {
  return __ftl_dev::exclusive_scan(c, thrust::make_transform_iterator(raw(a), f),
                                   thrust::make_transform_iterator(raw(b), f), o, init, g);
}
template <bool Inclusive, class A, class K, class V, class O, class E, class F>
O scan_by_key(const run& c, K a, K b, V v, O o, A init, E same, F f) {
  typedef cd::keyed_in<A, raw_t<K>, raw_t<V>, E> In;
  typedef cd::keyed_scan_out<A, F, raw_t<O>> Out;
  const u64 n = b - a;
  const In in{raw(a), raw(v), same};
  if (n) with_scratch(c, [&](void* temp, size_t& bytes) {
    return cd::scan_by_key(temp, bytes, in, Out{f, raw(o), init, Inclusive}, n, c.stream);
  });
  return o + n;
}
template <class K, class V, class O, class E = equal_to<>, class F = plus<>>
requires(std::is_default_constructible_v<value_t<V>>)
O inclusive_scan_by_key(const run& c, K a, K b, V v, O o, E same = {}, F f = {}) {
  return scan_by_key<true>(c, a, b, v, o, value_t<V>(), same, f);
}
template <class K, class V, class O, class T, class E = equal_to<>, class F = plus<>>
requires(std::is_convertible_v<value_t<V>, T>)
O exclusive_scan_by_key(const run& c, K a, K b, V v, O o, T init, E same = {}, F f = {}) {
  return scan_by_key<false>(c, a, b, v, o, init, same, f);
}
template <class K, class V, class O> O exclusive_scan_by_key(const run& c, K a, K b, V v, O o) {
  return scan_by_key<false>(c, a, b, v, o, value_t<V>(), equal_to<>(), plus<>());
}
template <class K, class V, class KO, class VO, class E = equal_to<>, class F = __ftl_group_sum_t<V, VO>>
requires(std::is_default_constructible_v<value_t<V>>)
pair<KO, VO> reduce_by_key(const run& c, K a, K b, V v, KO ko, VO vo, E same = {}, F f = {}) {
  typedef value_t<V> A;
  typedef cd::keyed<A> S;
  const u64 n = b - a;
  if (!n) return {ko, vo};
  auto work = [&](auto keys, auto values) {
    typedef cd::keyed_in<A, decltype(keys), decltype(values), E> In;
    typedef cd::keyed_reduce_out<A, In, raw_t<KO>, raw_t<VO>, i64*> Out;
    const In in{keys, values, same};
    return result_of<i64>(c, [&](void* temp, size_t& bytes, i64* count) {
      return cd::scan<S, cd::keyed_item<A>>(temp, bytes, in, Out{in, raw(ko), raw(vo), count, n}, n,
                                            cd::keyed_op<F>{f}, cd::maybe<S>{S{}, false}, c.stream);
    });
  };
  i64 groups;
  if (overlap(a, n, ko, n) || overlap(a, n, vo, n) || overlap(v, n, ko, n) || overlap(v, n, vo, n)) {
    typedef value_t<K> Key;
    const size_t at = (n * sizeof(Key) + 63) & ~(size_t)63;
    scratch t(c, at + n * sizeof(A));
    Key* keys = (Key*)t.data;
    A* values = (A*)(t.data + at);
    auto p = raw(a);
    auto q = raw(v);
    each(c, n, [=] __device__(u64 i) mutable { keys[i] = p[i], values[i] = q[i]; });
    groups = work((const Key*)keys, (const A*)values);
  } else groups = work(raw(a), raw(v));
  return {ko + groups, vo + groups};
}

template <class F, class Y, class N> struct split_out {
  Y yes;
  N no;
  i64* count;
  u64 n;
  __device__ void operator()(u64 i, i64 before, bool, i64 after) {
    if (after != before) yes((u64)before, i);
    else no(i - before, i);
    if (i + 1 == n) *count = after;
  }
};
struct nothing {
  __device__ __forceinline__ void operator()(u64, u64) const {}
};
template <class F, class Y, class N> i64 split(const run& c, u64 n, F flag, Y yes, N no) {
  if (!n) return 0;
  return result_of<i64>(c, [&](void* temp, size_t& bytes, i64* count) {
    return cd::scan<i64, unsigned>(temp, bytes, cd::flag_in<F>{flag}, split_out<F, Y, N>{yes, no, count, n}, n,
                                   cub::Sum{}, cd::maybe<i64>{0, true}, c.stream);
  });
}
template <class P, class Q>
auto move_to(P from, Q to) { return [=] __device__(u64 k, u64 i) mutable { to[k] = from[i]; }; }
template <class I, class O, class F> O select_copy(const run& c, I a, u64 n, O o, F flag) {
  if (overlap(a, n, o, n)) {
    typedef value_t<I> V;
    scratch t(c, n * sizeof(V));
    V* v = (V*)t.data;
    const i64 k = split(c, n, flag, move_to(raw(a), v), nothing{});
    __ftl_dev::copy(c, v, v + k, raw(o));
    c.sync();
    return o + k;
  }
  return o + split(c, n, flag, move_to(raw(a), raw(o)), nothing{});
}
template <class I, class F> I select_in_place(const run& c, I a, u64 n, F flag) {
  typedef value_t<I> V;
  if (!n) return a;
  scratch t(c, n * sizeof(V));
  V* v = (V*)t.data;
  const i64 k = split(c, n, flag, move_to(raw(a), v), nothing{});
  __ftl_dev::copy(c, v, v + k, a);
  c.sync();
  return a + k;
}
template <class S, class F> auto flag_yes(S s, F f) { return [=] __device__(u64 i) mutable { return (bool)f(s[i]); }; }
template <class S, class F> auto flag_no(S s, F f) { return [=] __device__(u64 i) mutable { return !f(s[i]); }; }
template <class S, class F>
auto flag_first(S s, F f) { return [=] __device__(u64 i) mutable { return i == 0 || !f(s[i - 1], s[i]); }; }

template <class I, class O, class F>
O copy_if(const run& c, I a, I b, O o, F f) { return select_copy(c, a, b - a, o, flag_yes(raw(a), f)); }
template <class I, class S, class O, class F>
O copy_if(const run& c, I a, I b, S s, O o, F f) { return select_copy(c, a, b - a, o, flag_yes(raw(s), f)); }
template <class I, class O, class F>
O remove_copy_if(const run& c, I a, I b, O o, F f) { return select_copy(c, a, b - a, o, flag_no(raw(a), f)); }
template <class I, class S, class O, class F>
O remove_copy_if(const run& c, I a, I b, S s, O o, F f) { return select_copy(c, a, b - a, o, flag_no(raw(s), f)); }
template <class I, class O, class T> O remove_copy(const run& c, I a, I b, O o, const T& v) {
  const T x = v;
  return __ftl_dev::remove_copy_if(c, a, b, o, [=] __device__(const auto& e) { return e == x; });
}
template <class I, class F>
I remove_if(const run& c, I a, I b, F f) { return select_in_place(c, a, b - a, flag_no(raw(a), f)); }
template <class I, class S, class F>
I remove_if(const run& c, I a, I b, S s, F f) { return select_in_place(c, a, b - a, flag_no(raw(s), f)); }
template <class I, class T> I remove(const run& c, I a, I b, const T& v) {
  auto p = raw(a);
  const T x = v;
  return select_in_place(c, a, b - a, [=] __device__(u64 i) mutable { return !(p[i] == x); });
}
template <class I, class F = equal_to<>>
I unique(const run& c, I a, I b, F same = {}) { return select_in_place(c, a, b - a, flag_first(raw(a), same)); }
template <class I, class O, class F = equal_to<>> O unique_copy(const run& c, I a, I b, O o, F same = {}) {
  return select_copy(c, a, b - a, o, flag_first(raw(a), same));
}
template <class I, class F = equal_to<>> ptrdiff_t unique_count(const run& c, I a, I b, F same = {}) {
  auto first = flag_first(raw(a), same);
  auto one = [=] __device__(u64 i) mutable -> i64 { return first(i); };
  return reduce_n<i64>(c, one, b - a, cub::Sum{}, {0, true});
}
template <class K, class V, class KO, class VO, class F = equal_to<>>
pair<KO, VO> unique_by_key_copy(const run& c, K a, K b, V v, KO ko, VO vo, F same = {}) {
  auto keys = raw(a);
  auto values = raw(v);
  auto keys_out = raw(ko);
  auto values_out = raw(vo);
  auto keep = [=] __device__(u64 k, u64 i) mutable { keys_out[k] = keys[i], values_out[k] = values[i]; };
  const i64 k = split(c, b - a, flag_first(keys, same), keep, nothing{});
  return {ko + k, vo + k};
}
template <class K, class V, class F = equal_to<>> pair<K, V> unique_by_key(const run& c, K a, K b, V v, F same = {}) {
  typedef value_t<K> A;
  typedef value_t<V> B;
  const u64 n = b - a;
  const size_t at = (n * sizeof(A) + 63) & ~(size_t)63;
  scratch t(c, at + n * sizeof(B));
  A* keys = (A*)t.data;
  B* values = (B*)(t.data + at);
  const i64 k = __ftl_dev::unique_by_key_copy(c, a, b, v, keys, values, same).first - keys;
  __ftl_dev::copy(c, keys, keys + k, a);
  __ftl_dev::copy(c, values, values + k, v);
  c.sync();
  return {a + k, v + k};
}
template <class I, class S, class O, class Q, class F>
pair<O, Q> partition_copy(const run& c, I a, I b, S s, O yes, Q no, F f) {
  const i64 n = b - a;
  const i64 k = split(c, n, flag_yes(raw(s), f), move_to(raw(a), raw(yes)), move_to(raw(a), raw(no)));
  return {yes + k, no + (n - k)};
}
template <class I, class O, class Q, class F> pair<O, Q> partition_copy(const run& c, I a, I b, O yes, Q no, F f) {
  return __ftl_dev::partition_copy(c, a, b, a, yes, no, f);
}
template <class... A> auto stable_partition_copy(const run& c, A... a) { return __ftl_dev::partition_copy(c, a...); }
template <class I, class S, class F> I stable_partition(const run& c, I a, I b, S s, F f) {
  typedef value_t<I> V;
  const u64 n = b - a;
  if (!n) return a;
  scratch t(c, 2 * n * sizeof(V));
  V *yes = (V*)t.data, *no = yes + n;
  const u64 k = __ftl_dev::partition_copy(c, a, b, s, yes, no, f).first - yes;
  __ftl_dev::copy(c, yes, yes + k, a);
  __ftl_dev::copy(c, no, no + (n - k), a + k);
  c.sync();
  return a + k;
}
template <class I, class F>
I stable_partition(const run& c, I a, I b, F f) { return __ftl_dev::stable_partition(c, a, b, a, f); }
template <class I, class F> I partition(const run& c, I a, I b, F f) { return __ftl_dev::stable_partition(c, a, b, f); }
template <class I, class S, class F>
I partition(const run& c, I a, I b, S s, F f) { return __ftl_dev::stable_partition(c, a, b, s, f); }

template <class K, class F> constexpr int digits = 0;
template <class K> requires(std::is_arithmetic_v<K> && sizeof(K) <= 8) constexpr int digits<K, less<K>> = 1;
template <class K> requires(std::is_arithmetic_v<K> && sizeof(K) <= 8) constexpr int digits<K, less<void>> = 1;
template <class K> requires(std::is_arithmetic_v<K> && sizeof(K) <= 8) constexpr int digits<K, greater<K>> = 2;
template <class K> requires(std::is_arithmetic_v<K> && sizeof(K) <= 8) constexpr int digits<K, greater<void>> = 2;
template <class K, bool Down> struct digit_less {
  __device__ __forceinline__ bool operator()(const K& a, const K& b) const {
    return cub::RadixBits<K>::get(a, Down) < cub::RadixBits<K>::get(b, Down);
  }
};
template <class K, class V, class F> void sort_raw(const run& c, K* k, V* v, u64 n, F less) {
  constexpr u64 few = 1u << 13;
  constexpr bool descending = digits<K, F> == 2;
  with_scratch(c, [&](void* temp, size_t& bytes) {
    if constexpr (digits<K, F> != 0) {
      if (n >= few)
        return cd::sort<K, V>(temp, bytes, k, k, nullptr, v, v, nullptr, n, 0, sizeof(K) * 8, descending, true, nullptr,
                              c.stream);
      return cd::merge_sort<K, V>(temp, bytes, k, v, n, digit_less<K, descending>{}, c.stream);
    } else return cd::merge_sort<K, V>(temp, bytes, k, v, n, less, c.stream);
  });
}
template <class I, class F> void buffered(const run& c, I a, u64 n, F work) {
  typedef value_t<I> V;
  if constexpr (contiguous<I>) work(raw(a));
  else {
    scratch t(c, n * sizeof(V));
    V* v = (V*)t.data;
    __ftl_dev::copy(c, a, a + n, v);
    work(v);
    __ftl_dev::copy(c, v, v + n, a);
    c.sync();
  }
}
template <class I, class F> void stable_sort(const run& c, I a, I b, F f) {
  const u64 n = b - a;
  if (n > 1) buffered(c, a, n, [&](auto* k) { sort_raw(c, k, (cub::NullType*)nullptr, n, f); });
}
template <class I> void stable_sort(const run& c, I a, I b) { __ftl_dev::stable_sort(c, a, b, less<>()); }
template <class I, class F = less<>> void sort(const run& c, I a, I b, F f = {}) { __ftl_dev::stable_sort(c, a, b, f); }
template <class K, class V, class F = less<>> void stable_sort_by_key(const run& c, K a, K b, V v, F f = {}) {
  const u64 n = b - a;
  if (n > 1) buffered(c, a, n, [&](auto* k) { buffered(c, v, n, [&](auto* w) { sort_raw(c, k, w, n, f); }); });
}
template <class K, class V, class F = less<>>
void sort_by_key(const run& c, K a, K b, V v, F f = {}) { __ftl_dev::stable_sort_by_key(c, a, b, v, f); }
template <class I, class J, class O, class F = less<value_t<I>>>
O merge(const run& c, I a, I b, J a2, J b2, O o, F f = {}) {
  with_scratch(c, [&](void* temp, size_t& bytes) {
    return cub::DeviceMerge::MergeKeys(temp, bytes, raw(a), b - a, raw(a2), b2 - a2, raw(o), f, c.stream);
  });
  return o + (b - a) + (b2 - a2);
}
template <class K, class L, class V, class W, class KO, class VO, class F = less<value_t<K>>>
pair<KO, VO> merge_by_key(const run& c, K a, K b, L a2, L b2, V v, W w, KO ko, VO vo, F f = {}) {
  with_scratch(c, [&](void* temp, size_t& bytes) {
    return cub::DeviceMerge::MergePairs(temp, bytes, a, v, b - a, a2, w, b2 - a2, raw(ko), raw(vo), f, c.stream);
  });
  return {ko + (b - a) + (b2 - a2), vo + (b - a) + (b2 - a2)};
}

}
template <class I> requires(__ftl_on_device<I> || __ftl_universal<I>) auto __ftl_raw(I i) { return __ftl_dev::raw(i); }
}
