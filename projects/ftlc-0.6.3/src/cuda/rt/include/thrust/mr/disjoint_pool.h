// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "pool.h"

namespace thrust {
namespace mr {
template <class Upstream, class Bookkeeper>
struct disjoint_unsynchronized_pool_resource : unsynchronized_pool_resource<Upstream> {
  using Base = unsynchronized_pool_resource<Upstream>;
  using Base::Base;
  disjoint_unsynchronized_pool_resource(Upstream* u, Bookkeeper*, pool_options o = Base::get_default_options())
      : Base(u, o) {}
};
}
}
