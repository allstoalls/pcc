// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <atomic>
#include <cstdint>
#include <cstdio>

// As first written: layout.svg shows where its padding is.
struct [[layout::show]] Trade {
    char side;
    double price;
    bool open;
    std::int64_t id;
    std::uint16_t venue;
    std::uint32_t quantity;
};
// The same fields, largest first: without padding, or the build fails.
struct [[layout::tight]] PackedTrade {
    double price;
    std::int64_t id;
    std::uint32_t quantity;
    std::uint16_t venue;
    char side;
    bool open;
};
// A B-tree node that must fit one cache line.
struct [[layout::fits(64)]] Node {
    Node* children[5];
    std::uint32_t keys[4];
    std::uint16_t count;
    bool leaf;
};
// A queue's two ends, each on a cache line of its own: the producer and the consumer do not slow each other down.
struct alignas(64) Ring {
    alignas(64) [[layout::alone]] std::atomic<std::uint64_t> head;
    alignas(64) [[layout::alone]] std::atomic<std::uint64_t> tail;
};

int main() {
    std::printf("Trade %zu bytes, PackedTrade %zu, Node %zu, Ring %zu\n", sizeof(Trade), sizeof(PackedTrade),
                sizeof(Node), sizeof(Ring));
}
