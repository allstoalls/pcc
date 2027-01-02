// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <ftl/web.h>

#include <cstdio>

int main() {
#if defined(__linux__) || defined(__APPLE__)
    using namespace ftl;
    web::server s;
    s.identity = tls::identity::self_signed({"localhost"});
    s.get("/hello/{name}",
          [](const web::request& r) { return web::response::text("Hello, " + r.parameters.at("name")); });
    s.post("/echo", [](const web::request& r) { return web::response::json(r.body); });
    s.get("/files/{file...}", web::files("."));
    std::string error = s.listen("127.0.0.1", 0);
    if (!error.empty()) return std::puts(error.c_str()), 1;
    std::thread t([&] { s.run(1); });
    auto r = web::fetch("https://localhost:" + std::to_string(s.port()) + "/hello/you",
        {.timeout = std::chrono::seconds(1), .proxy = ""});
    std::puts(r ? r->body.c_str() : r.error().c_str());
    s.stop();
    t.join();
#endif
}
