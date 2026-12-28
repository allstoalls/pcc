// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <filesystem>
#include <fstream>
#include <iostream>
namespace fs = std::filesystem;
int main() {
    fs::path dir = fs::temp_directory_path() / "ftlc-train-fs";
    fs::create_directories(dir / "sub");
    std::ofstream(dir / "sub" / "a.txt") << "hello";
    size_t n = 0;
    for (const auto& e : fs::recursive_directory_iterator(dir)) n += e.is_regular_file();
    std::cout << n << ' ' << fs::file_size(dir / "sub" / "a.txt") << ' ' << (dir / "x.tar.gz").extension() << ' '
              << fs::exists(dir) << '\n';
    fs::remove_all(dir);
}
