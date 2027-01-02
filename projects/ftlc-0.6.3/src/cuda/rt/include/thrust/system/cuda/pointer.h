// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "../../detail/thrust.h"

namespace thrust {
namespace system {
namespace cuda {
template <class T> using pointer = device_ptr<T>;
template <class T> using reference = device_reference<T>;
template <class T> using universal_pointer = universal_ptr<T>;
}
}
namespace cuda {
using system::cuda::pointer;
using system::cuda::reference;
using system::cuda::universal_pointer;
}
}
