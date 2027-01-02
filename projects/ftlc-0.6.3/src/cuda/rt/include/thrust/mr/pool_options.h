// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "memory_resource.h"

namespace thrust {
namespace mr {
struct pool_options {
  size_t min_blocks_per_chunk, min_bytes_per_chunk, max_blocks_per_chunk, max_bytes_per_chunk;
  size_t smallest_block_size, largest_block_size, alignment;
  bool cache_oversized;
  size_t cached_size_cutoff_factor, cached_alignment_cutoff_factor;

  bool validate() const {
    auto power = [](size_t n) { return n && !(n & (n - 1)); };
    return power(smallest_block_size) && power(largest_block_size) && power(alignment) &&
        smallest_block_size <= largest_block_size && alignment <= smallest_block_size &&
        min_blocks_per_chunk && min_blocks_per_chunk <= max_blocks_per_chunk &&
        min_bytes_per_chunk <= max_bytes_per_chunk &&
        smallest_block_size * min_blocks_per_chunk <= max_bytes_per_chunk &&
        largest_block_size * max_blocks_per_chunk >= min_bytes_per_chunk;
  }
};
}
}
