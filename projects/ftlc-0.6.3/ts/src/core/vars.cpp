// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Core {
static HashMap<Str, bool> names(std::initializer_list<Str> list) {
    auto result = make_map<Str, bool>(int(list.size()));
    for (auto name : list) result.set(name, true);
    return result;
}

Sync_::Pool levenshtein_buffers_pool =
    Sync_::Pool{.create = own([]() mutable -> Any { return Any(create<LevenshteinBuffers>()); })};
HashMap<Str, bool> unprefixed_node_core_modules = names({
    "assert", "assert/strict", "async_hooks", "buffer", "child_process", "cluster", "console", "constants", "crypto",
    "dgram", "diagnostics_channel", "dns", "dns/promises", "domain", "events", "fs", "fs/promises", "http", "http2",
    "https", "inspector", "inspector/promises", "module", "net", "os", "path", "path/posix", "path/win32", "perf_hooks",
    "process", "punycode", "querystring", "readline", "readline/promises", "repl", "stream", "stream/consumers",
    "stream/promises", "stream/web", "string_decoder", "sys", "timers", "timers/promises", "tls", "trace_events", "tty",
    "url", "util", "util/types", "v8", "vm", "wasi", "worker_threads", "zlib",
});
HashMap<Str, bool> exclusively_prefixed_node_core_modules = names({
    "node:quic", "node:sea", "node:sqlite", "node:test", "node:test/reporters",
});
Func<HashMap<Str, bool>()> node_core_modules =
    Sync_::once_value<HashMap<Str, bool>>(own([]() mutable -> HashMap<Str, bool> {
        auto node_core_modules =
            make_map<Str, bool>(len(unprefixed_node_core_modules) * 2 + len(exclusively_prefixed_node_core_modules));
        for (auto [unprefixed, _] : unprefixed_node_core_modules) {
            node_core_modules.set(unprefixed, true);
            node_core_modules.set(Str("node:") + unprefixed, true);
        }
        Maps::copy(node_core_modules, exclusively_prefixed_node_core_modules);
        return node_core_modules;
    }));
HashMap<ModuleKind, ModuleResolutionKind> module_kind_to_module_resolution_kind =
    map_of<ModuleKind, ModuleResolutionKind>(
        {{ModuleKindNode16, ModuleResolutionKindNode16}, {ModuleKindNodeNext, ModuleResolutionKindNodeNext}});
Str version_text = "7.2.0-dev";

Str version_of_port = "7.2.0-dev.20261208.1";

Str major_minor_text = []() -> Str {
    bool seen_major = false;
    auto i = Strings::index_func(version_text, [&](rune r) -> bool {
        if (r == '.') {
            if (seen_major) return true;
            seen_major = true;
        }
        return false;
    });
    if (i == -1) panic(Str("invalid version string: ") + version_text);
    return version_text.to(i);
}();

}
