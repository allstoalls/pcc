// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <charconv>
#include <cstdio>
#include <string>
#include <system_error>
int main(int argc, char**) {
    char buf[64];
    double d = 3.25 * argc;
    auto r = std::to_chars(buf, buf + sizeof buf, d);
    *r.ptr = 0;
    double back = 0;
    std::from_chars(buf, r.ptr, back);
    long long n = 0;
    auto [p, ec] = std::from_chars("12345", "12345" + 5, n);
    std::printf("%s %g %lld %d\n", buf, back, n, ec == std::errc());
    std::printf("%s\n", std::to_string(d).c_str());
}
