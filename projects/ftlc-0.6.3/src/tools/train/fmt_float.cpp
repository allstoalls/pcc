// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <cstdio>
#include <format>
#include <string>
int main(int argc, char**) {
    double x = 1.5 * argc, y = 0.1 + argc;
    std::string s = std::format("{} {} {} {:.2f} {:e} {:g}", x, argc, y, x, y, x / 3);
    std::puts(s.c_str());
    std::puts(std::format("{:>10.3f}|{:<8}|{:^6}", y, argc, "c").c_str());
}
