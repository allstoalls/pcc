// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <bits/stdc++.h>
int main() {
    std::vector<int> v = {5, 3, 8, 1};
    std::map<std::string, int> m = {{"one", 1}, {"two", 2}};
    std::multimap<int, std::string> mm = {{1, "a"}, {1, "b"}};
    std::set<int> s(v.begin(), v.end());
    std::multiset<int> ms = {1, 1, 2};
    std::unordered_map<int, std::string> um = {{1, "x"}};
    std::unordered_set<std::string> us = {"p", "q"};
    std::valarray<double> va = {1.0, 2.0, 3.0};
    std::deque<int> dq(v.begin(), v.end());
    std::pair<int, std::string> p{7, "seven"};
    std::sort(v.begin(), v.end());
    std::string joined;
    for (int x : v) joined += std::to_string(x) + ",";
    std::cout << joined << ' ' << m["two"] << ' ' << mm.count(1) << ' ' << s.size() << ' ' << ms.count(1) << ' '
              << um[1] << ' ' << us.size() << ' ' << va.sum() << ' ' << dq.back() << ' ' << p.second << '\n';
}
