// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <chrono>
#include <format>
#include <iostream>
int main() {
    using namespace std::chrono;
    auto t = sys_days{year{2024} / 3 / 15} + hours{13} + minutes{5};
    auto d = milliseconds{1500};
    std::cout << std::format("{:%Y-%m-%d %H:%M}", t) << ' ' << duration_cast<seconds>(d).count() << ' ' << d << '\n';
    auto start = steady_clock::now();
    std::cout << (steady_clock::now() - start >= nanoseconds{0}) << '\n';
}
