// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <iostream>
#include <sstream>
#include <string>
int main() {
    std::wstring w = L"wide text";
    std::wostringstream out;
    out << w << L' ' << 42 << L' ' << 2.5;
    std::wcout << out.str() << L'\n';
    std::wstring back = std::to_wstring(7) + w.substr(0, 4);
    std::wcout << back.size() << std::endl;
}
