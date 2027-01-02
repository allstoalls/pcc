// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

struct PeSection {
    StringView name;
    u64 addr;
    StringView bytes;
    usize size;
    u32 flags;
};

void write_pe(
    const char* path, const LinkImage& img, const IR::Module& m, u64 base, Vec<PeSection> sections,
    const Vec<u64>& glob_addr, const Vec<Pair<const char*, String>>& debug
) {
    constexpr u32 file_align = 512, sect_align = 4096;
    auto round_up = [](u64 v, u64 a) { return (v + a - 1) / a * a; };
    auto next_addr = [&] { return round_up(sections.back().addr + sections.back().size, sect_align); };
    u64 tables_addr = next_addr();
    u32 tables_rva = u32(tables_addr - base);
    String tables((img.imports.size() + 1) * 20, '\0');
    auto here = [&] { return tables_rva + u32(tables.size()); };
    auto put32 = [](String& o, usize at, u32 v) { std::memcpy(o.data() + at, &v, 4); };
    auto text = [&](StringView s) {
        u32 at = here();
        return tables += s, tables += '\0', at;
    };
    u64 iat_lo = ~u64{0}, iat_hi = 0;
    for (usize k = 0; k < img.imports.size(); ++k) {
        const ImportLibrary& lib = img.imports[k];
        put32(tables, 20 * k + 12, text(lib.dll));
        put32(
            tables, 20 * k + 16, u32(glob_addr[lib.table] - base)
        );
        Vec<u64> names;
        for (const String& n : lib.names) {
            tables.append(tables.size() % 2, '\0');
            names.push_back(here());
            tables.append(2, '\0'), text(n);
        }
        names.push_back(0);
        tables.append((8 - tables.size() % 8) % 8, '\0');
        put32(tables, 20 * k, here());
        tables.append(reinterpret_cast<const char*>(names.data()), names.size() * 8);
        u64 at = glob_addr[lib.table];
        iat_lo = min(iat_lo, at), iat_hi = max(iat_hi, at + names.size() * 8);
        for (const PeSection& s : sections)
            if (at >= s.addr && at < s.addr + s.bytes.size())
                std::memcpy(const_cast<char*>(s.bytes.data()) + (at - s.addr), names.data(), names.size() * 8);
    }
    u32 exports = 0, exports_size = 0;
    if (!img.exports.empty()) {
        Vec<Pair<String, u32>> sorted = img.exports;
        sort(sorted);
        tables.append((4 - tables.size() % 4) % 4, '\0');
        u32 n = u32(sorted.size());
        exports = here();
        usize dir = tables.size(), funcs = dir + 40, names = funcs + 4 * n, ordinals = names + 4 * n;
        tables.append(40 + 10 * n, '\0');
        put32(tables, dir + 16, 1), put32(tables, dir + 20, n),
            put32(tables, dir + 24, n);
        for (u32 k = 0; k < 3; ++k)
            put32(tables, dir + 28 + 4 * k, tables_rva + u32(k == 0 ? funcs : k == 1 ? names : ordinals));
        for (u32 k = 0; k < n; ++k) {
            put32(tables, funcs + 4 * k, u32(sections[0].addr - base) + sorted[k].second);
            u32 at = text(sorted[k].first);
            put32(tables, names + 4 * k, at);
            u16 ordinal = u16(k);
            std::memcpy(tables.data() + ordinals + 2 * k, &ordinal, 2);
        }
        u32 at = text(StringView(path).substr(StringView(path).find_last_of("/\\") + 1));
        put32(tables, dir + 12, at);
        exports_size = here() - exports;
    }
    u32 imports_size = u32(20 * (img.imports.size() + 1));
    sections.push_back({".idata", tables_addr, tables, tables.size(), 0x40000040});
    String strings(4, '\0'), symbols;
    Vec<String> long_names;
    long_names.reserve(debug.size());
    for (const auto& [name, bytes] : debug) {
        long_names.push_back("/" + std::to_string(strings.size()));
        strings += name, strings += '\0';
        sections.push_back({long_names.back(), next_addr(), bytes, bytes.size(), 0x42000040});
    }
    u32 n_symbols = 0;
    if (img.debug || img.symbols || debug_env().syms)
        for (const Function* f : m.funcs) {
            if (f->text_pos < 0) continue;
            put_le(symbols, u32{0}), put_le(symbols, u32(strings.size()));
            put_le(symbols, u32(f->text_pos)), put_le(symbols, u16{1}),
                put_le(symbols, u16{0x20});
            symbols += '\x02', symbols += '\0', ++n_symbols;
            append_shown_name(strings, f->name), strings += '\0';
        }
    put32(strings, 0, u32(strings.size()));

    constexpr u32 pe_at = 128;
    String head = "MZ";
    head.resize(64, '\0');
    for (auto [off, v] : {Pair<usize, u32>{2, 0x90}, {4, 3}, {8, 4}, {12, 0xFFFF}, {16, 0xB8}, {24, 0x40}, {60, pe_at}})
        put32(head, off, v);
    head += StringView("\x0E\x1F\xBA\x0E\x00\xB4\x09\xCD\x21\xB8\x01\x4C\xCD\x21", 14);
    head += "This program cannot be run in DOS mode.\r\r\n$";
    head.resize(pe_at, '\0');
    head += StringView("PE\0\0", 4);
    auto put = [&](auto... v) { (put_le(head, v), ...); };
    usize headers = round_up(pe_at + 24 + 240 + 40 * sections.size(), file_align);
    Vec<usize> at;
    at.reserve(sections.size());
    usize end = headers;
    for (const PeSection& s : sections)
        at.push_back(s.bytes.empty() ? 0 : end), end = round_up(end + s.bytes.size(), file_align);
    bool tail = n_symbols || !debug.empty();
    u32 data_size = 0;
    for (usize k = 1; k < sections.size(); ++k) data_size += u32(round_up(sections[k].bytes.size(), file_align));
    put(u16{0x8664}, u16(sections.size()), u32{0}, tail ? u32(end) : 0u, n_symbols, u16{240},
        u16{0x23});
    put(u16{0x20b}, u16{1}, u32(img.code_size), data_size, u32{0}, u32(sections[0].addr - base),
        u32(sections[0].addr - base));
    put(base, sect_align, file_align, u16{6}, u16{2}, u16{0}, u16{0}, u16{6}, u16{2}, u32{0},
        u32(next_addr() - base), u32(headers), u32{0});
    put(u16{windows_gui ? u16{2} : u16{3}}, u16{0x8100}, windows_stack_reserve, u64{65536}, u64{1} << 20, u64{4096}, u32{0},
        u32{16});
    put(exports, exports_size, img.imports.empty() ? 0u : tables_rva, img.imports.empty() ? 0u : imports_size);
    head.resize(pe_at + 24 + 240, '\0');
    if (iat_hi)
        put32(head, pe_at + 24 + 112 + 8 * 12, u32(iat_lo - base)),
            put32(head, pe_at + 24 + 116 + 8 * 12, u32(iat_hi - iat_lo));
    for (usize k = 0; k < sections.size(); ++k) {
        const PeSection& s = sections[k];
        head += s.name;
        head.append(8 - s.name.size(), '\0');
        put(u32(s.size), u32(s.addr - base),
            u32(round_up(s.bytes.size(), file_align)), u32(at[k]), u32{0}, u32{0}, u32{0},
            s.flags);
    }
    String file = std::move(head);
    file.reserve(end + symbols.size() + strings.size());
    file.resize(headers, '\0');
    for (const PeSection& s : sections) file += s.bytes, file.resize(round_up(file.size(), file_align), '\0');
    if (tail) file += symbols, file += strings;
    u32 stamp = 2166136261u;
    for (char c : file) stamp = (stamp ^ u8(c)) * 16777619u;
    put32(file, pe_at + 8, 0x38000000u + stamp % 0x30000000u);
    write_output_file(path, {file}, true);
}
