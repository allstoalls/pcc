// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <stdexcept>
#include <iostream>
#include <sstream>
#include <string>
#include <string_view>
int main(int argc, char** argv) {
    if (argc > 9) throw std::invalid_argument("too many arguments");
    std::string s = argv[0];
    s += "-suffix";
    s.insert(0, "pre-");
    std::string t = s.substr(2, 5) + std::to_string(argc) + std::to_string(2.5) + std::to_string(123456789LL);
    size_t at = s.find("suf");
    s.replace(0, 3, "PRE");
    std::string_view v = s;
    int n = std::stoi("42") + (int)std::stol("7") + (int)std::stod("1.5");
    std::ostringstream out;
    out << s << ' ' << t << ' ' << at << ' ' << n << ' ' << v.substr(0, 3) << ' ' << (s == t) << ' ' << s.compare(t);
    std::istringstream in("1 2 3 word");
    int a, b, c;
    std::string w;
    in >> a >> b >> c >> w;
    std::string line;
    std::getline(std::cin, line);
    std::cout << out.str() << a + b + c << w << line.size() << '\n';
}
