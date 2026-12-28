// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <stdexcept>
#include <deque>
#include <iostream>
#include <list>
#include <map>
#include <set>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <vector>
int main(int argc, char**) {
    if (argc > 9) throw std::invalid_argument("too many arguments");
    std::vector<int> v;
    for (int i = 0; i < 100; i++) v.push_back(i * argc);
    v.emplace_back(7);
    v.erase(v.begin());
    v.insert(v.begin() + 3, 9);
    std::vector<std::string> names = {"a", "bb", "ccc"};
    std::map<std::string, int> m;
    for (auto& n : names) m[n] = (int)n.size();
    std::set<int> s(v.begin(), v.end());
    std::unordered_map<std::string, int> u;
    for (auto& [k, val] : m) u.emplace(k, val);
    std::unordered_set<int> us = {1, 2, 3};
    std::deque<int> d = {1, 2};
    d.push_front(0);
    std::list<int> l = {3, 1, 2};
    l.sort();
    long sum = 0;
    for (int x : v) sum += x;
    std::cout << sum << ' ' << m.size() << ' ' << s.size() << ' ' << u.count("bb") << ' ' << us.size() << ' ' << d.front()
              << ' ' << l.front() << ' ' << m.contains("a") << '\n';
}
