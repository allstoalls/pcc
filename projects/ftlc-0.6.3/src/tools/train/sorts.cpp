// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <string>
#include <unordered_map>
#include <vector>
int main(int argc, char**) {
    std::vector<uint64_t> a(5000);
    std::vector<int32_t> b(5000);
    std::vector<uint32_t> c(5000);
    uint64_t x = 88172645463325252ull + argc;
    for (size_t i = 0; i < a.size(); i++) {
        x ^= x << 13, x ^= x >> 7, x ^= x << 17;
        a[i] = x, b[i] = static_cast<int32_t>(x >> 33) - (1 << 29), c[i] = static_cast<uint32_t>(x);
    }
    std::sort(a.begin(), a.end());
    std::sort(b.begin(), b.end());
    std::sort(c.begin(), c.end(), std::greater<>());
    std::unordered_map<std::string, int> counts;
    for (size_t i = 0; i < 200; i++) counts["a fairly long key that lives on the heap #" + std::to_string(i % 50)]++;
    std::string text(1000, 'x');
    text[700] = 'y';
    size_t at = text.find('y');
    long double ld = std::stold("1.25e300") + std::strtold("2.5", nullptr);
    std::printf("%llu %d %u %zu %zu %Lg\n", static_cast<unsigned long long>(a[0]), b[0], c[0], counts.size(), at, ld);
}
