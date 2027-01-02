// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <ftl/json.h>

#include <cstdio>
#include <string>
#include <vector>

struct user {
    long id = 0;
    std::string name;
    std::vector<double> scores;
};
int main() {
    using namespace ftl;
    json::value v = {{"id", 7}, {"name", "Ada"}, {"scores", json::array{1, 2.5}}};
    auto u = json::read<user>(json::write(v));
    auto w = json::parse("[1, tru]");
    std::puts(u ? json::write(*u, 2).c_str() : u.error().c_str());
    std::puts(w ? "" : w.error().c_str());
}
