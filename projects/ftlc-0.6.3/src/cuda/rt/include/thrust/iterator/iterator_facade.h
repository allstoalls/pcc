// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "iterator_categories.h"
namespace thrust {
class iterator_core_access {
  template <class, class, class, class, class, class> friend class iterator_facade;
  template <class F> static __host__ __device__ decltype(auto) dereference(const F& f) { return f.dereference(); }
  template <class F> static __host__ __device__ void increment(F& f) { f.increment(); }
  template <class F> static __host__ __device__ void decrement(F& f) { f.decrement(); }
  template <class F, class D> static __host__ __device__ void advance(F& f, D n) { f.advance(n); }
  template <class F, class G> static __host__ __device__ bool equal(const F& a, const G& b) { return a.equal(b); }
  template <class F, class G>
  static __host__ __device__ auto distance(const F& from, const G& to) { return from.distance_to(to); }
};
template <class T> struct __ftl_category { using type = T; };
template <class T> requires std::is_base_of_v<incrementable_traversal_tag, T> struct __ftl_category<T> {
  using type =
      std::conditional_t<std::is_base_of_v<random_access_traversal_tag, T>, std::random_access_iterator_tag,
      std::conditional_t<std::is_base_of_v<bidirectional_traversal_tag, T>, std::bidirectional_iterator_tag,
      std::conditional_t<std::is_base_of_v<forward_traversal_tag, T>, std::forward_iterator_tag,
                         std::input_iterator_tag>>>;
};
template <class Derived, class Value, class System, class Traversal, class Reference, class Difference = ptrdiff_t>
class iterator_facade {
  __host__ __device__ Derived& self() { return *static_cast<Derived*>(this); }
  __host__ __device__ const Derived& self() const { return *static_cast<const Derived*>(this); }
  using core = iterator_core_access;

 public:
  using value_type = std::remove_const_t<Value>;
  using reference = Reference;
  using pointer = void;
  using difference_type = Difference;
  using iterator_category = typename __ftl_category<Traversal>::type;
  using __ftl_system = System;
  __host__ __device__ reference operator*() const { return core::dereference(self()); }
  __host__ __device__ reference operator[](difference_type n) const { return *(self() + n); }
  __host__ __device__ Derived& operator++() { return core::increment(self()), self(); }
  __host__ __device__ Derived operator++(int) {
    Derived o = self();
    core::increment(self());
    return o;
  }
  __host__ __device__ Derived& operator--() { return core::decrement(self()), self(); }
  __host__ __device__ Derived operator--(int) {
    Derived o = self();
    core::decrement(self());
    return o;
  }
  __host__ __device__ Derived& operator+=(difference_type n) { return core::advance(self(), n), self(); }
  __host__ __device__ Derived& operator-=(difference_type n) { return core::advance(self(), -n), self(); }
  friend __host__ __device__ Derived operator+(const Derived& a, difference_type n) {
    Derived o = a;
    return o += n;
  }
  friend __host__ __device__ Derived operator+(difference_type n, const Derived& a) {
    Derived o = a;
    return o += n;
  }
  friend __host__ __device__ Derived operator-(const Derived& a, difference_type n) {
    Derived o = a;
    return o -= n;
  }
  friend __host__ __device__ difference_type operator-(const Derived& a, const Derived& b) {
    return core::distance(b, a);
  }
  friend __host__ __device__ bool operator==(const Derived& a, const Derived& b) { return core::equal(a, b); }
  friend __host__ __device__ bool operator!=(const Derived& a, const Derived& b) { return !core::equal(a, b); }
  friend __host__ __device__ bool operator<(const Derived& a, const Derived& b) { return core::distance(a, b) > 0; }
  friend __host__ __device__ bool operator>(const Derived& a, const Derived& b) { return core::distance(a, b) < 0; }
  friend __host__ __device__ bool operator<=(const Derived& a, const Derived& b) { return core::distance(a, b) >= 0; }
  friend __host__ __device__ bool operator>=(const Derived& a, const Derived& b) { return core::distance(a, b) <= 0; }
};
}
