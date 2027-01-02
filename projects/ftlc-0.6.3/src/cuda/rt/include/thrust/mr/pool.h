// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include <bit>
#include <map>
#include "pool_options.h"

namespace thrust {
namespace mr {
template <class Upstream> class unsynchronized_pool_resource : public memory_resource<typename Upstream::pointer> {
  using Pointer = typename Upstream::pointer;
  struct Chunk {
    Pointer start;
    size_t bytes, alignment;
  };
  Upstream* upstream_;
  pool_options options_;
  std::map<size_t, std::vector<void*>> free_;
  std::map<size_t, size_t> next_count_;
  std::vector<Chunk> chunks_;
  std::multimap<size_t, Chunk> oversized_;
  std::map<void*, Chunk> large_;

  Pointer do_allocate(size_t bytes, size_t alignment) override {
    if (bytes > options_.largest_block_size || alignment > options_.alignment) return allocate_large(bytes, alignment);
    const size_t size = std::bit_ceil(std::max(bytes, options_.smallest_block_size));
    auto& blocks = free_[size];
    if (blocks.empty()) {
      const size_t first_count = std::max(options_.min_blocks_per_chunk, options_.min_bytes_per_chunk / size);
      size_t& next_count = next_count_.try_emplace(size, first_count).first->second;
      const size_t limit = std::min(options_.max_blocks_per_chunk, options_.max_bytes_per_chunk / size);
      const size_t count = std::max<size_t>(std::min(next_count, limit), 1);
      const Pointer chunk = upstream_->allocate(count * size, options_.alignment);
      chunks_.push_back({chunk, count * size, options_.alignment});
      for (size_t k = count; k-- > 0;) blocks.push_back((char*)(void*)thrust::raw_pointer_cast(chunk) + k * size);
      next_count = 2 * count;
    }
    void* block = blocks.back();
    blocks.pop_back();
    return Pointer(block);
  }
  bool fits(const Chunk& cached, size_t alignment) const {
    return cached.alignment >= alignment &&
        cached.alignment / options_.cached_alignment_cutoff_factor <= alignment;
  }
  Pointer allocate_large(size_t bytes, size_t alignment) {
    if (options_.cache_oversized) {
      for (auto cached = oversized_.lower_bound(bytes);
           cached != oversized_.end() && cached->first / options_.cached_size_cutoff_factor <= bytes; ++cached) {
        if (!fits(cached->second, alignment)) continue;
        const Chunk found = cached->second;
        oversized_.erase(cached);
        large_[thrust::raw_pointer_cast(found.start)] = found;
        return found.start;
      }
    }
    const Pointer p = upstream_->allocate(bytes, alignment);
    large_[thrust::raw_pointer_cast(p)] = {p, bytes, alignment};
    return p;
  }
  void do_deallocate(Pointer p, size_t bytes, size_t) override {
    void* raw = thrust::raw_pointer_cast(p);
    if (const auto entry = large_.find(raw); entry != large_.end()) {
      const Chunk chunk = entry->second;
      large_.erase(entry);
      if (options_.cache_oversized) oversized_.emplace(chunk.bytes, chunk);
      else give_back(chunk);
    } else if (raw) free_[std::bit_ceil(std::max(bytes, options_.smallest_block_size))].push_back(raw);
  }
  void give_back(const Chunk& c) { upstream_->deallocate(c.start, c.bytes, c.alignment); }

 public:
  static pool_options get_default_options() {
    return {16, 1024, (size_t)1 << 20, (size_t)1 << 30, alignof(std::max_align_t), (size_t)1 << 20,
            alignof(std::max_align_t), true, 16, 16};
  }
  explicit unsynchronized_pool_resource(Upstream* u, pool_options o = get_default_options())
      : upstream_(u), options_(o) {}
  explicit unsynchronized_pool_resource(pool_options o = get_default_options())
      : upstream_(mr::get_global_resource<Upstream>()), options_(o) {}
  unsynchronized_pool_resource(const unsynchronized_pool_resource&) = delete;
  ~unsynchronized_pool_resource() { release(); }
  void release() {
    for (const Chunk& chunk : chunks_) give_back(chunk);
    for (const auto& [bytes, chunk] : oversized_) give_back(chunk);
    for (const auto& [start, chunk] : large_) give_back(chunk);
    chunks_.clear();
    oversized_.clear();
    large_.clear();
    free_.clear();
    next_count_.clear();
  }
};
}
}
