// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "../event.h"
#include "../transform.h"

namespace thrust {
namespace async {
template <class... A>
device_event transform(A&&... a) { return thrust::transform((A&&)a...), device_event(new_stream); }
}
}
