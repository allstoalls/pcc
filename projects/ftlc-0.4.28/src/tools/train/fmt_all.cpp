// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <cstdio>
#include <format>
#include <iterator>
#include <string>
#include <string_view>
#include <vector>
template <class... A> static void show(std::format_string<A...> f, A&&... a) {
    std::string s = std::format(f, std::forward<A>(a)...);
    std::printf("%zu %s\n", std::formatted_size(f, std::forward<A>(a)...), s.c_str());
}
int main(int argc, char**) {
    int i = -42 * argc;
    unsigned u = 7;
    long long big = 1234567890123LL;
    double d = 3.14159;
    std::string s = "hello";
    std::string_view sv = "view";
    show("{} {:+08d} {:#x} {:#b} {:^20}", i, i, u, big, big);
    show("{:*<12} {:>{}} {:.{}f} {:{}.{}e} {:g} {:a}", s, s, 30, d, 7, d, 20, 3, 2.5f, d);
    show("{} {:d} {:>6} {:^9} {:.3} {}", true, false, 'x', sv, "cstr", static_cast<void*>(nullptr));
    show("{0}-{0}-{1} {{}} {2:L} {3:?} {4}", i, s, 1234, s, std::vector<int>{1, 2, 3});
    char buf[16];
    auto r = std::format_to_n(buf, 10, "{:>6}|{}", 42, "abc");
    std::string out;
    std::format_to(std::back_inserter(out), "{}-{}", 1, d);
    std::string fmt = "{}+{}";
    std::vformat_to(std::back_inserter(out), fmt, std::make_format_args(fmt, fmt));
    std::printf("%ld %.10s %s\n", static_cast<long>(r.size), buf, out.c_str());
    try {
        (void)std::vformat("{:{}}", std::make_format_args(i, i));
    } catch (const std::format_error& e) {
        std::puts(e.what());
    }
}
