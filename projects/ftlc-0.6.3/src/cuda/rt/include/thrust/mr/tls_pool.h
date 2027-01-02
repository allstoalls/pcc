// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "pool.h"

namespace thrust {
namespace mr {
template <class Upstream, class Bookkeeper> unsynchronized_pool_resource<Upstream>& tls_pool(Upstream* u = nullptr) {
  static thread_local unsynchronized_pool_resource<Upstream> pool(u ? u : mr::get_global_resource<Upstream>());
  return pool;
}
}
}
