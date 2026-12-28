// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <stdexcept>
#include <algorithm>
#include <iostream>
#include <numeric>
#include <random>
#include <string>
#include <vector>
int main(int argc, char**) {
    if (argc > 9) throw std::invalid_argument("too many arguments");
    std::mt19937 gen(42);
    std::uniform_int_distribution<int> dist(0, 1000);
    std::vector<int> v(200);
    for (int& x : v) x = dist(gen);
    std::sort(v.begin(), v.end());
    std::stable_sort(v.begin(), v.end(), std::greater<int>());
    auto it = std::lower_bound(v.begin(), v.end(), 500, std::greater<int>());
    std::reverse(v.begin(), v.end());
    v.erase(std::unique(v.begin(), v.end()), v.end());
    int total = std::accumulate(v.begin(), v.end(), 0);
    auto [lo, hi] = std::minmax_element(v.begin(), v.end());
    std::vector<std::string> words = {"pear", "apple", "fig"};
    std::sort(words.begin(), words.end());
    bool any = std::any_of(v.begin(), v.end(), [](int x) { return x > 900; });
    std::cout << total << ' ' << *lo << ' ' << *hi << ' ' << (it - v.begin()) << ' ' << words[0] << ' ' << any << '\n';
}
