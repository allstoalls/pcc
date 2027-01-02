// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <cassert>
#include <cstdarg>
#include <cstdio>
#include <cstring>
#include <iostream>
#include <map>
#ifndef TRAIN_NOEXC
#include <stdexcept>
#endif
#include <string>
#include <vector>
struct Entry {
    std::string key;
    std::vector<int> values;
};
static std::vector<Entry> registry;
static std::map<std::string, std::string> settings = {{"mode", "fast"}};
static std::string banner = "train";
static void logf(const char* fmt, ...) {
    char buf[256];
    va_list ap;
    va_start(ap, fmt);
    std::vsnprintf(buf, sizeof buf, fmt, ap);
    va_end(ap);
    std::fputs(buf, stderr);
}
#ifdef TRAIN_THREADS
#include <thread>
#endif
int main(int argc, char** argv) {
#ifdef TRAIN_THREADS
    std::thread([] { registry.reserve(4); }).join();
#endif
    assert(argv[0] != nullptr);
    for (int i = 0; i < 20; i++) registry.push_back({"k" + std::to_string(i), std::vector<int>(static_cast<size_t>(i), i)});
    std::vector<Entry> copy = registry;
    copy.insert(copy.begin(), registry.back());
    copy.reserve(100);
    std::vector<std::string> keys;
    for (const auto& e : copy) keys.push_back(e.key);
    std::vector<std::string> keys2 = keys;
    int eq = std::strcmp(keys[0].c_str(), keys2[1].c_str());
    logf("%s %d %s\n", banner.c_str(), eq, settings["mode"].c_str());
#ifndef TRAIN_NOEXC
    if (argc > 9) throw std::runtime_error("too many");
#endif
    std::cout << copy.size() << ' ' << keys2.size() << ' ' << registry[3].values.size() << '\n';
    return 0;
}
