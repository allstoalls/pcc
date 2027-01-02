// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "../event.h"
#include "../sort.h"

namespace thrust {
namespace async {
template <class... A> device_event sort(A&&... a) { return thrust::sort((A&&)a...), device_event(new_stream); }
template <class... A>
device_event stable_sort(A&&... a) { return thrust::stable_sort((A&&)a...), device_event(new_stream); }
}
}
