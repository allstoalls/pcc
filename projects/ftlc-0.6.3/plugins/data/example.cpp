// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <cstdio>
#include <optional>
#include <span>
#include <string_view>

struct Limits { int max_items; };
struct Config { std::string_view name; int port; Limits limits; };
constexpr Config config = __load("example.toml");

struct Product { std::string_view sku, title; double price; std::optional<int> stock; };
constexpr Product products[] = __load("example.csv");

constexpr auto money = __load("example.json");

static_assert(config.port == 8080 && sizeof products / sizeof products[0] == 2);

int main() {
    std::printf("%.*s on port %d\n", int(config.name.size()), config.name.data(), config.port);
    for (const Product& p : products)
        std::printf("%.*s: %.2f %.*s, stock %d\n", int(p.title.size()), p.title.data(), p.price * money.rates[1],
                    int(money.currency.size()), money.currency.data(), p.stock.value_or(0));
}
