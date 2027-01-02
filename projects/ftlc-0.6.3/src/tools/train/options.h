// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <cstdlib>
#include <iostream>
#include <map>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>
struct Options {
    std::map<std::string, std::string> values;
    std::vector<std::string> positional;
};
Options parse(int argc, char** argv) {
    Options o;
    for (int i = 1; i < argc; i++) {
        std::string a = argv[i];
        if (a.rfind("--", 0) == 0) {
            auto eq = a.find('=');
            if (eq == std::string::npos) throw std::runtime_error("missing value for " + a);
            o.values[a.substr(2, eq - 2)] = a.substr(eq + 1);
        } else o.positional.push_back(a);
    }
    return o;
}
#ifdef TRAIN_THREADS
#include <thread>
#endif
int main(int argc, char** argv) {
#ifdef TRAIN_THREADS
    std::thread([] { std::cout << "t\n"; }).join();
#endif
    try {
        Options o = parse(argc, argv);
        int n = o.values.count("n") ? std::stoi(o.values["n"]) : 3;
        std::ostringstream out;
        for (int i = 0; i < n; i++) out << i << (i + 1 < n ? "," : "\n");
        std::cout << out.str() << o.positional.size() << ' ' << n * 1.5 << '\n';
    } catch (const std::exception& e) {
        std::cerr << "error: " << e.what() << '\n';
        return EXIT_FAILURE;
    }
    return 0;
}
