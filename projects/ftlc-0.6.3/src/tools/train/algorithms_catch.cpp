// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <bits/stdc++.h>
int main(int argc, char**) {
    std::vector<std::string> names = {"delta", "alpha", "echo", "bravo", "charlie"};
    std::sort(names.begin(), names.end());
    std::map<std::string, std::vector<int>> groups;
    for (size_t i = 0; i < names.size(); i++) groups[names[i].substr(0, 1)].push_back(static_cast<int>(i) * argc);
    std::vector<int> all;
    for (auto& [k, v] : groups) all.insert(all.end(), v.begin(), v.end());
    std::multimap<int, std::string> by_len;
    for (auto& n : names) by_len.emplace(static_cast<int>(n.size()), n);
    std::set<std::string> uniq(names.begin(), names.end());
    try {
        std::cout << groups.at("z").size() << '\n';
    } catch (const std::out_of_range& e) {
        std::cout << "no z: " << e.what() << '\n';
    }
    std::vector<std::string> copy = names;
    copy.insert(copy.begin() + 1, "inserted");
    copy.resize(10, "pad");
    std::cout << all.size() << ' ' << by_len.count(5) << ' ' << uniq.size() << ' ' << copy.back() << ' ' << copy[1] << '\n';
}
