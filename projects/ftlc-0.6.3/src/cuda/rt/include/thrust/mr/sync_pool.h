// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include <mutex>
#include "pool.h"

namespace thrust {
namespace mr {
template <class Upstream> class synchronized_pool_resource : public memory_resource<typename Upstream::pointer> {
  using Pointer = typename Upstream::pointer;
  std::mutex mutex_;
  unsynchronized_pool_resource<Upstream> pool_;
  Pointer do_allocate(size_t bytes, size_t alignment) override {
    std::lock_guard lock(mutex_);
    return pool_.allocate(bytes, alignment);
  }
  void do_deallocate(Pointer p, size_t bytes, size_t alignment) override {
    std::lock_guard lock(mutex_);
    pool_.deallocate(p, bytes, alignment);
  }

 public:
  static pool_options get_default_options() { return unsynchronized_pool_resource<Upstream>::get_default_options(); }
  explicit synchronized_pool_resource(Upstream* u, pool_options o = get_default_options()) : pool_(u, o) {}
  explicit synchronized_pool_resource(pool_options o = get_default_options()) : pool_(o) {}
  void release() {
    std::lock_guard lock(mutex_);
    pool_.release();
  }
};
}
}
