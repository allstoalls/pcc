// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "../detail/thrust.h"

namespace thrust {
template <class T> inline constexpr bool is_execution_policy_v = __ftl_is_policy<T>;
template <class T> struct is_execution_policy : std::bool_constant<is_execution_policy_v<T>> {};
}
