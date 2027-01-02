// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "../event.h"
#include "../reduce.h"

namespace thrust {
namespace async {
template <class... A>
auto reduce(A&&... a) { return device_future<decltype(thrust::reduce((A&&)a...))>(thrust::reduce((A&&)a...)); }
template <__ftl_not_policy I, class O, class... A> device_event reduce_into(I a, I b, O o, A&&... x) {
  return *o = thrust::reduce(a, b, (A&&)x...), device_event(new_stream);
}
template <__ftl_is_policy P, class I, class O, class... A>
device_event reduce_into(const P& p, I a, I b, O o, A&&... x) {
  return *o = thrust::reduce(p, a, b, (A&&)x...), device_event(new_stream);
}
}
}
