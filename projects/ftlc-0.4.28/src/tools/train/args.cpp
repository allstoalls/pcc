// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <cstdio>
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>
int main(int argc, char** argv) {
    std::vector<std::string> args(argv, argv + argc);
    int total = 0;
    for (const auto& a : args) total += static_cast<int>(a.size());
    std::cout << "args " << args.size() << " chars " << total << ' ' << -total << ' ' << total * 2u << ' ' << 1.0 / 3 << '\n';
    std::cout << std::to_string(total) + "!" << std::endl;
    std::printf("%d %s\n", total, args[0].c_str());
    if (total < 0) throw std::runtime_error("negative");
    return 0;
}
