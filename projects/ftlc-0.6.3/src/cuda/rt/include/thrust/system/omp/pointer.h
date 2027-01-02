// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "execution_policy.h"

namespace thrust {
namespace system {
namespace omp {
template <class T> using pointer = T*;
template <class T> using universal_pointer = T*;
template <class T> using reference = T&;
}
}
}
