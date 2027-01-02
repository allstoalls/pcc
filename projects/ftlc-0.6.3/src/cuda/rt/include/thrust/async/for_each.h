// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "../event.h"
#include "../for_each.h"

namespace thrust {
namespace async {
template <class... A> device_event for_each(A&&... a) { return thrust::for_each((A&&)a...), device_event(new_stream); }
}
}
