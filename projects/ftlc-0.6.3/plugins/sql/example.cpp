// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <cstdio>
#include <vector>

__import("example.sql");

int main() {
    std::vector<users> people = {{1, "Ada", "ada@example.com"}, {2, "Bob", std::nullopt}};
    orders o{.id = 10, .user_id = 2, .total = 9.5};
    for (const users& u : people)
        std::printf("%lld %s %s\n", u.id, u.name.c_str(), u.email ? u.email->c_str() : "-");
    std::printf("order %lld of user %lld: %.2f\n%s\n", o.id, o.user_id, o.total, orders::sql_create);
}
