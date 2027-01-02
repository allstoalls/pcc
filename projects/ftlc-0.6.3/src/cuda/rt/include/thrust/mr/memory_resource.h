// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "../detail/thrust.h"

#define THRUST_MR_DEFAULT_ALIGNMENT alignof(::std::max_align_t)

namespace thrust {
namespace mr {
template <class Pointer = void*> class memory_resource {
 public:
  using pointer = Pointer;
  virtual ~memory_resource() = default;
  [[nodiscard]] pointer allocate(size_t bytes, size_t alignment = THRUST_MR_DEFAULT_ALIGNMENT) {
    return do_allocate(bytes, alignment);
  }
  void deallocate(pointer p, size_t bytes, size_t alignment = THRUST_MR_DEFAULT_ALIGNMENT) noexcept {
    do_deallocate(p, bytes, alignment);
  }
  bool is_equal(const memory_resource& o) const noexcept { return do_is_equal(o); }
  virtual pointer do_allocate(size_t bytes, size_t alignment) = 0;
  virtual void do_deallocate(pointer p, size_t bytes, size_t alignment) = 0;
  virtual bool do_is_equal(const memory_resource& o) const noexcept { return this == &o; }
  friend bool operator==(const memory_resource& a, const memory_resource& b) noexcept { return a.is_equal(b); }
};
template <class T> T* __ftl_typed(void* p) { return (T*)p; }
template <class T> device_ptr<T> __ftl_typed(device_ptr<void> p) { return device_ptr<T>((T*)p.get()); }
template <class T> universal_ptr<T> __ftl_typed(universal_ptr<void> p) { return universal_ptr<T>((T*)p.get()); }
template <class Resource> Resource* get_global_resource() {
  static Resource resource;
  return &resource;
}

template <class Pointer, auto Allocate, auto Free> class __ftl_resource : public memory_resource<Pointer> {
  Pointer do_allocate(size_t bytes, size_t) override {
    void* p = nullptr;
    if (bytes && Allocate(&p, bytes) != cudaSuccess) {
      ::cudaGetLastError();
      throw std::bad_alloc();
    }
    return Pointer(p);
  }
  void do_deallocate(Pointer p, size_t, size_t) override { Free(thrust::raw_pointer_cast(p)); }
  bool do_is_equal(const memory_resource<Pointer>& o) const noexcept override {
    return dynamic_cast<const __ftl_resource*>(&o);
  }
};
}
}
