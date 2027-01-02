// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "sync_pool.h"

namespace thrust {
namespace mr {
template <class Upstream, class Bookkeeper>
struct disjoint_synchronized_pool_resource : synchronized_pool_resource<Upstream> {
  using Base = synchronized_pool_resource<Upstream>;
  using Base::Base;
  disjoint_synchronized_pool_resource(Upstream* u, Bookkeeper*, pool_options o = Base::get_default_options())
      : Base(u, o) {}
};
}
}
