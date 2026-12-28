// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <cstdio>
#include <cstring>
#include <stdexcept>
#include <string>
#include <vector>
std::string fmt(const char* f, double x, int i) {
    char buf[128];
    int n = std::snprintf(buf, sizeof buf, f, x, i);
    if (n < 0) throw std::runtime_error("format");
    return std::string(buf, std::strlen(buf));
}
int main(int argc, char**) {
    std::vector<std::string> out;
    for (int i = 0; i < 10; i++) out.push_back(fmt("%.3f %d", i * 0.5, i * argc));
    for (auto& s : out) std::printf("%s\n", s.c_str());
    std::fprintf(stderr, "%zu\n", out.size());
    std::puts("end");
}
