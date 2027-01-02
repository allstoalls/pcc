// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "../detail/thrust.h"

namespace thrust {
template <class Tag, class I> __FTL_T_HD auto reinterpret_tag(I i) {
  if constexpr (!requires { thrust::raw_pointer_cast(i); }) return i;
  else if constexpr (std::is_base_of_v<__ftl_device_policy, Tag>)
    return thrust::device_pointer_cast(thrust::raw_pointer_cast(i));
  else return thrust::raw_pointer_cast(i);
}
template <class Tag, class I> __FTL_T_HD auto retag(I i) { return thrust::reinterpret_tag<Tag>(i); }
}
