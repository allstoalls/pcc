// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <cstdio>
#include <mutex>
#include <print>
#include <thread>
#include <vector>
int main(int argc, char**) {
    std::mutex m;
    std::vector<std::thread> ts;
    for (int i = 0; i < 4; i++)
        ts.emplace_back([&, i] {
            std::lock_guard g(m);
            std::println("worker {} of {} {:.2f}", i, argc, i * 0.5);
        });
    for (auto& t : ts) t.join();
    std::print(stderr, "{}\n", ts.size());
    std::FILE* f = std::fopen("/dev/null", "w");
    if (f) std::println(f, "{}", 1), std::fclose(f);
}
