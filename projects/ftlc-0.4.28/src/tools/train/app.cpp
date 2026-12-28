// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <csignal>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <ctime>
#include <filesystem>
#include <format>
#include <fstream>
#include <functional>
#include <iostream>
#include <map>
#include <memory>
#include <mutex>
#include <optional>
#include <regex>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <thread>
#include <unordered_map>
#include <variant>
#include <vector>
namespace {
struct Record {
    std::string name;
    std::vector<double> values;
    std::map<std::string, std::string> tags;
};
class Store {
public:
    virtual ~Store() = default;
    virtual void put(const Record& r) = 0;
    virtual size_t size() const = 0;
};
class MemoryStore : public Store {
    std::unordered_map<std::string, Record> items_;
    mutable std::mutex lock_;
public:
    void put(const Record& r) override {
        std::lock_guard g(lock_);
        items_[r.name] = r;
    }
    size_t size() const override {
        std::lock_guard g(lock_);
        return items_.size();
    }
};
std::atomic<int> signals{0};
std::vector<std::string> log_lines;
void on_signal(int) { signals++; }
std::string describe(const Record& r) {
    double sum = 0;
    for (double v : r.values) sum += v;
    std::ostringstream out;
    out << r.name << " n=" << r.values.size() << " sum=" << sum << " mean=" << (r.values.empty() ? 0 : sum / r.values.size());
    return out.str();
}
}
int main(int argc, char** argv) {
    std::signal(SIGINT, on_signal);
    std::atexit([] { std::fflush(stdout); });
    if (argc > 9) throw std::invalid_argument("too many arguments");
    auto store = std::make_unique<MemoryStore>();
    std::vector<std::thread> workers;
    for (int t = 0; t < 2; t++)
        workers.emplace_back([&, t] {
            for (int i = 0; i < 20; i++) {
                Record r{std::format("rec-{}-{}", t, i), {}, {{"kind", t ? "odd" : "even"}}};
                for (int k = 0; k < i; k++) r.values.push_back(std::sqrt(k + 1.0));
                store->put(r);
            }
        });
    for (auto& w : workers) w.join();
    Record probe{"probe", {1, 2, 3.5}, {}};
    std::string text = describe(probe);
    std::regex num(R"(\d+(\.\d+)?)");
    size_t numbers = std::distance(std::sregex_iterator(text.begin(), text.end(), num), std::sregex_iterator());
    std::optional<int> limit = argc > 1 ? std::optional<int>(std::atoi(argv[1])) : std::nullopt;
    std::variant<int, std::string> v = text;
    std::vector<std::string> words = {"delta", "alpha", "charlie", "bravo"};
    std::sort(words.begin(), words.end());
    std::set<std::string_view> unique(words.begin(), words.end());
    std::time_t now = std::time(nullptr);
    char stamp[64];
    std::strftime(stamp, sizeof stamp, "%Y-%m-%d", std::localtime(&now));
    auto path = std::filesystem::temp_directory_path() / "ftlc-train-app.txt";
    {
        std::ofstream out(path);
        out << text << '\n' << stamp << '\n';
    }
    std::ifstream in(path);
    std::string line;
    while (std::getline(in, line)) log_lines.push_back(line);
    std::filesystem::remove(path);
    try {
        if (store->size() == 0) throw std::runtime_error("empty store");
        std::cout << std::format("{} records, {} numbers, {} words, limit {}, {}\n", store->size(), numbers,
                                 unique.size(), limit.value_or(-1), std::get<std::string>(v).size());
    } catch (const std::exception& e) {
        std::cerr << "error: " << e.what() << std::endl;
        return 1;
    }
    std::printf("%s %zu %d\n", words.front().c_str(), log_lines.size(), signals.load());
    auto t0 = std::chrono::steady_clock::now();
    std::cout << (std::chrono::steady_clock::now() - t0).count() * 0 << std::endl;
    return 0;
}
