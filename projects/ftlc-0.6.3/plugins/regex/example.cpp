// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <cstdio>
#include <string_view>

int main() {
    std::string_view log = "2026-12-23 GET /index.html 200 12ms\n2026-12-24 POST /api/users 201 340ms\n";
    auto line = re`(\d{4})-(\d\d)-(\d\d) (GET|POST) (\S+) (\d{3}) (\d+)ms`;
    for (re::Found f : re`[^\n]+`.find_all(log))
        if (auto g = line.match_groups(f.text))
            std::printf("%.*s %.*s took %.*s ms\n", int(g[4].size()), g[4].data(), int(g[5].size()), g[5].data(),
                        int(g[7].size()), g[7].data());
    std::printf("%d %zu\n", re`\d+(\.\d+)?`.match("3.14"), re`\d+`.count(log));
}
