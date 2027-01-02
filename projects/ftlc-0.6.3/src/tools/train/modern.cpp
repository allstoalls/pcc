// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <stdexcept>
#include <chrono>
#include <charconv>
#include <functional>
#include <iostream>
#include <mutex>
#include <optional>
#include <string>
#include <thread>
#include <tuple>
#include <variant>
#include <vector>
int main(int argc, char**) {
    if (argc > 9) throw std::invalid_argument("too many arguments");
    auto t0 = std::chrono::steady_clock::now();
    std::mutex m;
    int counter = 0;
    std::vector<std::thread> ts;
    for (int i = 0; i < 3; i++)
        ts.emplace_back([&] {
            std::lock_guard<std::mutex> g(m);
            counter += argc;
        });
    for (auto& t : ts) t.join();
    std::optional<int> o = argc > 0 ? std::optional<int>(5) : std::nullopt;
    std::variant<int, std::string> var = std::string("v");
    std::function<int(int)> f = [](int x) { return x * 2; };
    auto [a, b] = std::make_tuple(1, 2.0);
    char buf[32];
    auto r = std::to_chars(buf, buf + sizeof buf, 12345);
    int parsed = 0;
    std::from_chars(buf, r.ptr, parsed);
    auto ms = std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now() - t0).count();
    std::cout << counter << ' ' << *o << ' ' << std::get<std::string>(var) << ' ' << f(a) + b << ' ' << parsed << ' '
              << (ms >= 0) << '\n';
}
