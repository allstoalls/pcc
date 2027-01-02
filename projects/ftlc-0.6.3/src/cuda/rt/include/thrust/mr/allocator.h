// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "memory_resource.h"

namespace thrust {
namespace mr {
template <class T, class Resource> class allocator {
  Resource* resource_;

 public:
  using value_type = T;
  using void_pointer = typename Resource::pointer;
  using pointer = decltype(__ftl_typed<T>(std::declval<void_pointer>()));
  using const_pointer = decltype(__ftl_typed<const T>(std::declval<void_pointer>()));
  using reference = typename std::iterator_traits<pointer>::reference;
  using const_reference = typename std::iterator_traits<const_pointer>::reference;
  using size_type = size_t;
  using difference_type = ptrdiff_t;
  using propagate_on_container_copy_assignment = std::true_type;
  using propagate_on_container_move_assignment = std::true_type;
  using propagate_on_container_swap = std::true_type;
  template <class U> struct rebind { using other = allocator<U, Resource>; };
  allocator() : resource_(mr::get_global_resource<Resource>()) {}
  allocator(Resource* r) : resource_(r) {}
  template <class U> allocator(const allocator<U, Resource>& o) : resource_(o.resource()) {}
  Resource* resource() const { return resource_; }
  size_type max_size() const { return (size_t)-1 / sizeof(T); }
  [[nodiscard]] pointer allocate(size_type n) { return __ftl_typed<T>(resource_->allocate(n * sizeof(T), alignof(T))); }
  void deallocate(pointer p, size_type n) noexcept {
    resource_->deallocate(void_pointer((void*)thrust::raw_pointer_cast(p)), n * sizeof(T), alignof(T));
  }
  friend bool operator==(const allocator& a, const allocator& b) noexcept { return *a.resource_ == *b.resource_; }
};
template <class T, class Resource> struct stateless_resource_allocator : allocator<T, Resource> {
  template <class U> struct rebind { using other = stateless_resource_allocator<U, Resource>; };
  stateless_resource_allocator() = default;
  template <class U> stateless_resource_allocator(const stateless_resource_allocator<U, Resource>&) {}
};
template <class Pointer> class polymorphic_adaptor_resource : public memory_resource<Pointer> {
  memory_resource<Pointer>* upstream_;
  Pointer do_allocate(size_t bytes, size_t alignment) override { return upstream_->allocate(bytes, alignment); }
  void do_deallocate(Pointer p, size_t bytes, size_t alignment) override { upstream_->deallocate(p, bytes, alignment); }
  bool do_is_equal(const memory_resource<Pointer>& o) const noexcept override {
    const auto* other = dynamic_cast<const polymorphic_adaptor_resource*>(&o);
    return upstream_->is_equal(other ? *other->upstream_ : o);
  }

 public:
  polymorphic_adaptor_resource(memory_resource<Pointer>* upstream) : upstream_(upstream) {}
};
template <class T, class Pointer> using polymorphic_allocator = allocator<T, polymorphic_adaptor_resource<Pointer>>;
}
}
