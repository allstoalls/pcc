// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "../detail/thrust.h"

namespace thrust {
using std::conjunction;
using std::conjunction_v;
using std::disjunction;
using std::disjunction_v;
using std::negation;
using std::negation_v;
template <bool... B> struct conjunction_value : std::bool_constant<(B && ...)> {};
template <bool... B> inline constexpr bool conjunction_value_v = (B && ...);
template <bool... B> struct disjunction_value : std::bool_constant<(B || ...)> {};
template <bool... B> inline constexpr bool disjunction_value_v = (B || ...);
template <bool B> struct negation_value : std::bool_constant<!B> {};
template <bool B> inline constexpr bool negation_value_v = !B;
}
