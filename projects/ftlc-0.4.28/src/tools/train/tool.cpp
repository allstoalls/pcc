// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <any>
#include <cstdio>
#include <cstring>
#include <functional>
#include <map>
#include <memory>
#include <optional>
#include <sstream>
#include <string>
#include <string_view>
#include <thread>
#include <tuple>
#include <variant>
#include <vector>
template <class... A> std::string cat(A&&... a) {
    std::ostringstream os;
    (os << ... << std::forward<A>(a));
    return os.str();
}
struct Option {
    std::string name;
    std::optional<std::string> value;
};
int main(int argc, char** argv) {
    std::vector<Option> options;
    for (int i = 1; i < argc; i++) {
        std::string_view a = argv[i];
        auto eq = a.find('=');
        options.push_back({std::string(a.substr(0, eq)), eq == a.npos ? std::nullopt : std::optional(std::string(a.substr(eq + 1)))});
    }
    std::map<std::string, std::function<int(int)>> ops = {{"twice", [](int x) { return x * 2; }}, {"square", [](int x) { return x * x; }}};
    std::vector<std::string> results(4);
    std::vector<std::thread> pool;
    for (size_t t = 0; t < results.size(); t++)
        pool.emplace_back([&, t] { results[t] = cat("job ", t, ": ", ops["square"](static_cast<int>(t)), '\n'); });
    for (auto& t : pool) t.join();
    std::any extra = std::string("any");
    std::variant<int, double, std::string> v = 2.5;
    auto [count, label] = std::make_tuple(options.size(), std::string("options"));
    auto shared = std::make_shared<std::vector<int>>(10, argc);
    std::string all;
    for (auto& r : results) all += r;
    std::printf("%s%zu %s %s %g %zu %d\n", all.c_str(), count, label.c_str(), std::any_cast<std::string>(extra).c_str(),
                std::get<double>(v), shared->size(), static_cast<int>(std::strlen(argv[0]) > 0));
}
