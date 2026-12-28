// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <cstdlib>
#include <iostream>
#include <memory>
#include <new>
#include <vector>
struct alignas(64) Block {
    float data[16];
};
int main(int argc, char**) {
    std::vector<Block> blocks(static_cast<size_t>(argc) * 8);
    auto one = std::make_unique<Block>();
    one->data[0] = 1.5f;
    void* raw = std::aligned_alloc(64, 4096);
    Block* b = new Block[4];
    b[0].data[1] = one->data[0];
    std::cout << blocks.size() << ' ' << b[0].data[1] << ' ' << (raw != nullptr) << '\n';
    delete[] b;
    std::free(raw);
}
