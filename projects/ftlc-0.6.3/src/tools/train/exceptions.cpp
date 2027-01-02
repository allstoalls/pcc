// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <iostream>
#include <memory>
#include <stdexcept>
#include <string>
#include <vector>
struct Node {
    std::string name;
    std::vector<std::unique_ptr<Node>> kids;
};
int depth(const Node& n) {
    int d = 0;
    for (auto& k : n.kids) d = std::max(d, depth(*k));
    return d + 1;
}
int main(int argc, char**) {
    auto root = std::make_unique<Node>();
    root->kids.push_back(std::make_unique<Node>());
    std::shared_ptr<int> shared = std::make_shared<int>(argc);
    try {
        if (argc > 0) throw std::runtime_error("boom");
    } catch (const std::exception& e) {
        std::cout << e.what() << '\n';
    }
    try {
        std::vector<int> v;
        (void)v.at(3);
    } catch (const std::out_of_range&) {
        std::cout << "range\n";
    }
    try {
        throw 42;
    } catch (int x) {
        std::cout << x << ' ' << depth(*root) << ' ' << *shared << '\n';
    }
}
