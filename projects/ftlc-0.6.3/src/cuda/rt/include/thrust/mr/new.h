// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "memory_resource.h"

namespace thrust {
namespace mr {
class new_delete_resource final : public memory_resource<> {
  void* do_allocate(size_t bytes, size_t alignment) override {
    return ::operator new(bytes, std::align_val_t(alignment));
  }
  void do_deallocate(void* p, size_t, size_t alignment) override { ::operator delete(p, std::align_val_t(alignment)); }
  bool do_is_equal(const memory_resource<>& o) const noexcept override {
    return dynamic_cast<const new_delete_resource*>(&o);
  }
};
}
}
