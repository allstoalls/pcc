// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "../../detail/thrust.h"

namespace thrust {
namespace system {
namespace cpp {
template <class T> using pointer = T*;
template <class T> using universal_pointer = T*;
template <class T> using reference = T&;
}
}
namespace cpp {
using system::cpp::pointer;
using system::cpp::reference;
using system::cpp::universal_pointer;
}
}
