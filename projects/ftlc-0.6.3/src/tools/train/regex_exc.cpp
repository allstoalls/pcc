// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <iostream>
#include <regex>
#include <stdexcept>
#include <string>
#include <vector>
int main(int argc, char**) {
    if (argc > 9) throw std::invalid_argument("too many arguments");
    std::vector<std::string> lines = {"key = value", "# comment", "name=ftlc", "bad line"};
    std::regex kv(R"(^\s*(\w+)\s*=\s*(.*)$)", std::regex::ECMAScript | std::regex::icase);
    std::smatch m;
    int found = 0;
    for (const auto& l : lines)
        if (std::regex_search(l, m, kv)) found++, std::cout << m[1].str() << " -> " << m[2].str() << '\n';
    try {
        std::regex bad("(unclosed");
    } catch (const std::regex_error& e) {
        std::cout << "error " << (e.code() == std::regex_constants::error_paren) << '\n';
    }
    std::cout << found << '\n';
}
