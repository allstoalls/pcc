// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <stdexcept>
#include <string>
std::string slurp(const char* path) {
    FILE* f = std::fopen(path, "rb");
    if (!f) throw std::runtime_error(std::string("cannot open ") + path);
    std::fseek(f, 0, SEEK_END);
    long n = std::ftell(f);
    std::fseek(f, 0, SEEK_SET);
    std::string s(static_cast<size_t>(n > 0 ? n : 0), '\0');
    size_t got = std::fread(s.data(), 1, s.size(), f);
    std::fclose(f);
    s.resize(got);
    return s;
}
int main(int argc, char** argv) {
    std::string text = slurp(argv[0]);
    char* copy = static_cast<char*>(std::malloc(text.size() + 1));
    std::memcpy(copy, text.data(), text.size());
    copy[text.size()] = 0;
    size_t lines = 0;
    for (const char* p = copy; (p = std::strchr(p, '\n')); ++p) lines++;
    FILE* out = std::fopen("/dev/null", "w");
    if (out) {
        std::fwrite(copy, 1, text.size(), out);
        std::fputs("x", out);
        std::fclose(out);
    }
    std::free(copy);
    std::printf("%zu %zu %d\n", text.size(), lines, argc);
    return std::memcmp(text.data(), "x", 1) == 0;
}
