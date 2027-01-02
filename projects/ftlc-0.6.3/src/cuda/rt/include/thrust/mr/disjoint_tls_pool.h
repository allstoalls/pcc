// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "disjoint_pool.h"

namespace thrust {
namespace mr {
template <class Upstream, class Bookkeeper>
disjoint_unsynchronized_pool_resource<Upstream, Bookkeeper>&
tls_disjoint_pool(Upstream* u = nullptr, Bookkeeper* b = nullptr) {
  using Pool = disjoint_unsynchronized_pool_resource<Upstream, Bookkeeper>;
  static thread_local Pool pool(u ? u : mr::get_global_resource<Upstream>(), b);
  return pool;
}
}
}
