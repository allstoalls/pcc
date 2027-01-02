// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "../detail/thrust.h"

namespace thrust {
template <class F, class System = any_system_tag, class D = ptrdiff_t>
struct tabulate_output_iterator : __ftl_iter<tabulate_output_iterator<F, System, D>, void, void> {
  struct proxy {
    F function_;
    D index_;
    template <class T> __FTL_T_HD const proxy& operator=(const T& v) const { return function_(index_, v), *this; }
  };
  F function_;
  D index_ = 0;
  tabulate_output_iterator() = default;
  __FTL_T_HD explicit tabulate_output_iterator(F f) : function_(f) {}
  __FTL_T_HD tabulate_output_iterator(const tabulate_output_iterator& o) : function_(o.function_), index_(o.index_) {}
  __FTL_T_HD tabulate_output_iterator& operator=(const tabulate_output_iterator& o) {
    return index_ = o.index_, __ftl_assign(function_, o.function_), *this;
  }
  __FTL_T_HD proxy operator*() const { return {function_, index_}; }
  __FTL_T_HD proxy operator[](ptrdiff_t n) const { return {function_, (D)(index_ + n)}; }
  __FTL_T_HD void step(ptrdiff_t n) { index_ += (D)n; }
  __FTL_T_HD ptrdiff_t distance(const tabulate_output_iterator& o) const { return index_ - o.index_; }
};
template <class F>
__FTL_T_HD tabulate_output_iterator<F> make_tabulate_output_iterator(F f) { return tabulate_output_iterator<F>(f); }
namespace __ftl_dev {
template <class F, class S, class D>
struct kind<tabulate_output_iterator<F, S, D>> : iterator_kind<system_named<S>, kind<F>::ok> {};
}
}
