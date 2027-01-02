// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "../copy.h"
#include "../event.h"

namespace thrust {
namespace async {
template <__ftl_not_policy I, class O>
device_event copy(I a, I b, O o) { return thrust::copy(a, b, o), device_event(new_stream); }
template <__ftl_is_policy P, class I, class O>
device_event copy(const P& p, I a, I b, O o) { return thrust::copy(p, a, b, o), device_event(new_stream); }
template <__ftl_is_policy P, __ftl_is_policy Q, class I, class O>
device_event copy(const P&, const Q&, I a, I b, O o) { return thrust::copy(a, b, o), device_event(new_stream); }
}
}
