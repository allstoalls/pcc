// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "iterator_facade.h"
namespace thrust {
struct use_default {};
template <class T, class D> using __ftl_or = std::conditional_t<std::is_same_v<T, use_default>, D, T>;
template <class Derived, class Base, class Value, class System, class Traversal, class Reference, class Difference>
using __ftl_adaptor_facade = iterator_facade<
    Derived, __ftl_or<Value, std::iter_value_t<Base>>, __ftl_or<System, iterator_system_t<Base>>,
    __ftl_or<Traversal, typename std::iterator_traits<Base>::iterator_category>,
    __ftl_or<Reference, std::conditional_t<std::is_same_v<Value, use_default>, std::iter_reference_t<Base>, Value&>>,
    __ftl_or<Difference, std::iter_difference_t<Base>>>;

template <class Derived, class Base, class Value = use_default, class System = use_default,
          class Traversal = use_default, class Reference = use_default, class Difference = use_default>
class iterator_adaptor
    : public __ftl_adaptor_facade<Derived, Base, Value, System, Traversal, Reference, Difference> {
  Base base_{};
  friend class iterator_core_access;

 protected:
  using super_t = iterator_adaptor;

 public:
  using base_type = Base;
  using __ftl_facade = __ftl_adaptor_facade<Derived, Base, Value, System, Traversal, Reference, Difference>;
  using typename __ftl_facade::difference_type;
  using typename __ftl_facade::reference;
  __host__ __device__ iterator_adaptor() {}
  __host__ __device__ explicit iterator_adaptor(const Base& b) : base_(b) {}
  __host__ __device__ const Base& base() const { return base_; }

 protected:
  __host__ __device__ const Base& base_reference() const { return base_; }
  __host__ __device__ Base& base_reference() { return base_; }

 private:
  __host__ __device__ reference dereference() const { return *base_; }
  template <class D, class B, class V, class S, class T, class R, class N>
  __host__ __device__ bool equal(const iterator_adaptor<D, B, V, S, T, R, N>& o) const { return base_ == o.base(); }
  __host__ __device__ void increment() { ++base_; }
  __host__ __device__ void decrement() { --base_; }
  __host__ __device__ void advance(difference_type n) { base_ += n; }
  template <class D, class B, class V, class S, class T, class R, class N>
  __host__ __device__ difference_type distance_to(const iterator_adaptor<D, B, V, S, T, R, N>& o) const {
    return o.base() - base_;
  }
};
}
