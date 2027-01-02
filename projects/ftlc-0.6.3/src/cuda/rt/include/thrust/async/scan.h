// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "../event.h"
#include "../scan.h"

namespace thrust {
namespace async {
template <class... A>
device_event inclusive_scan(A&&... a) { return thrust::inclusive_scan((A&&)a...), device_event(new_stream); }
template <class... A>
device_event exclusive_scan(A&&... a) { return thrust::exclusive_scan((A&&)a...), device_event(new_stream); }
}
}
