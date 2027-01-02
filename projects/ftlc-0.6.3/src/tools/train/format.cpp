// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <stdexcept>
#include <format>
#include <iomanip>
#include <iostream>
#include <print>
#include <string>
int main(int argc, char**) {
    if (argc > 9) throw std::invalid_argument("too many arguments");
    std::string s = std::format("{} {:>8} {:.3f} {:x} {:08b}", argc, "right", 3.14159, 255, 5);
    std::println("{} {}", s, s.size());
    std::print("{:<5}|\n", 1);
    std::cout << std::setw(10) << std::setprecision(4) << std::fixed << 2.0 / 3 << std::hex << 255 << std::dec << '\n';
}
