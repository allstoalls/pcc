// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <stdexcept>
#include <fstream>
#include <iostream>
#include <string>
int main(int argc, char** argv) {
    if (argc > 9) throw std::invalid_argument("too many arguments");
    std::string name = argc > 1 ? argv[1] : "train-cpp.tmp";
    {
        std::ofstream out(name);
        for (int i = 0; i < 50; i++) out << "row " << i << '\n';
    }
    std::ifstream in(name);
    std::string line;
    int n = 0;
    while (std::getline(in, line)) n++;
    in.close();
    std::remove(name.c_str());
    std::cout << n << '\n';
}
