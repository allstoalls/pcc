// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "../detail/thrust.h"

namespace thrust {
template <class In, class Out, class I>
struct transform_input_output_iterator
    : __ftl_iter<transform_input_output_iterator<In, Out, I>,
                 std::decay_t<std::invoke_result_t<In, iterator_value_t<I>>>, void> {
  using value_type = std::decay_t<std::invoke_result_t<In, iterator_value_t<I>>>;
  struct proxy {
    I base_;
    In in_;
    Out out_;
    __FTL_T_HD operator value_type() const { return in_((iterator_value_t<I>)*base_); }
    template <class T> __FTL_T_HD const proxy& operator=(const T& v) const { return *base_ = out_(v), *this; }
    __FTL_T_HD const proxy& operator=(const proxy& o) const { return *this = (value_type)o; }
  };
  using reference = proxy;
  I base_;
  In in_;
  Out out_;
  __FTL_T_HD transform_input_output_iterator(I i, In in, Out out) : base_(i), in_(in), out_(out) {}
  __FTL_T_HD transform_input_output_iterator(const transform_input_output_iterator& o)
      : base_(o.base_), in_(o.in_), out_(o.out_) {}
  __FTL_T_HD transform_input_output_iterator& operator=(const transform_input_output_iterator& o) {
    base_ = o.base_;
    __ftl_assign(in_, o.in_);
    __ftl_assign(out_, o.out_);
    return *this;
  }
  __FTL_T_HD const I& base() const { return base_; }
  __FTL_T_HD proxy operator*() const { return {base_, in_, out_}; }
  __FTL_T_HD proxy operator[](ptrdiff_t n) const { return {base_ + n, in_, out_}; }
  __FTL_T_HD void step(ptrdiff_t n) { base_ += n; }
  __FTL_T_HD ptrdiff_t distance(const transform_input_output_iterator& o) const { return base_ - o.base_; }
};
template <class In, class Out, class I>
__FTL_T_HD transform_input_output_iterator<In, Out, I> make_transform_input_output_iterator(I i, In in, Out out) {
  return {i, in, out};
}
template <class In, class Out, class I>
constexpr bool __ftl_on_device<transform_input_output_iterator<In, Out, I>> = __ftl_on_device<I>;
namespace __ftl_dev {
template <class In, class Out, class I>
struct kind<transform_input_output_iterator<In, Out, I>>
    : iterator_kind<kind<I>::system, kind<I>::ok && kind<In>::ok && kind<Out>::ok> {};
}
}
