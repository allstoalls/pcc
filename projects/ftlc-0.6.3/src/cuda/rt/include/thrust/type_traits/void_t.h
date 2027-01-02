// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "../detail/thrust.h"

namespace thrust {
template <class...> struct voider { using type = void; };
template <class... T> using void_t = typename voider<T...>::type;
}
