// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "backend/backend.h"
#include "support/parallel.h"
#include "support/sha256.h"

namespace Ftl::Backend {

using namespace IR;

namespace {

constexpr u64 image_base = 0x100000000;
constexpr u64 page = os_info.max_page;
constexpr usize headers_size = 4096;
constexpr usize stub_size = 12, sign_page = 4096;
constexpr u32 min_macos = 11 << 16, sdk_macos = 14 << 16;

struct Section {
    StringView name;
    u64 addr, size, off;
    u32 align = 0, flags = 0;
};
struct Segment {
    StringView name;
    u64 addr = 0, vm_size = 0, off = 0, size = 0;
    u32 prot = 0, flags = 0;
    Vec<Section> sections = {};
};
struct Bytes {
    u64 addr;
    Vec<u8> data = {};
    [[nodiscard]] u64 end() const { return addr + data.size(); }
    void align(u64 al) { data.resize((end() + al - 1) / al * al - addr, 0); }
    u64 put(const void* p, usize n) {
        u64 at = end();
        data.insert(data.end(), static_cast<const u8*>(p), static_cast<const u8*>(p) + n);
        return at;
    }
    void set(u64 at, u64 v) { std::memcpy(data.data() + (at - addr), &v, 8); }
};

u64 round_page(u64 n) { return (n + page - 1) & ~(page - 1); }

void put_name16(String& o, StringView s) {
    o += s.substr(0, 16);
    o.append(16 - min<usize>(s.size(), 16), '\0');
}
void put_segment(String& o, const Segment& s) {
    put_le<u32>(o, 0x19), put_le<u32>(o, u32(72 + 80 * s.sections.size()));
    put_name16(o, s.name);
    for (u64 v : {s.addr, s.vm_size, s.off, s.size}) put_le(o, v);
    for (u32 v : {s.prot, s.prot, u32(s.sections.size()), s.flags}) put_le(o, v);
    for (const Section& x : s.sections) {
        put_name16(o, x.name), put_name16(o, s.name);
        put_le(o, x.addr), put_le(o, x.size);
        for (u32 v : {u32(x.off), x.align, 0u, 0u, x.flags, 0u, 0u, 0u}) put_le(o, v);
    }
}
void put_string_command(String& o, u32 cmd, InitList<u32> fields, StringView s) {
    u32 at = u32(12 + 4 * fields.size()), size = (at + u32(s.size()) + 8) & ~7u;
    for (u32 v : {cmd, size, at}) put_le(o, v);
    for (u32 v : fields) put_le(o, v);
    o += s;
    o.append(size - at - s.size(), '\0');
}

String rebase_opcodes(const Vec<u64>& at, const Vec<Segment>& segs) {
    String o = "\x11";
    for (usize i = 0; i < at.size();) {
        usize n = 1;
        while (i + n < at.size() && at[i + n] == at[i] + 8 * n) ++n;
        usize s = 0;
        while (at[i] >= segs[s].addr + segs[s].vm_size) ++s;
        o += char(0x20 | s), put_uleb(o, at[i] - segs[s].addr);
        o += '\x60', put_uleb(o, n);
        i += n;
    }
    return o += '\0';
}
struct Import {
    String symbol;
    usize library;
};
String bind_opcodes(const Vec<Import>& imports, usize seg, u64 off) {
    String o = "\x51";
    o += char(0x70 | seg), put_uleb(o, off);
    for (const Import& i : imports)
        o += '\x20', put_uleb(o, i.library), o += '\x40', o += i.symbol, o += '\0', o += '\x90';
    return o += '\0';
}
void put_export_node(String& o, Span<const Pair<String, u64>> names, usize depth) {
    auto put3 = [](String& to, usize v) {
        for (u32 k = 0; k < 3; ++k) to += char((v >> 7 * k & 127) | (k < 2 ? 128 : 0));
    };
    String leaf;
    if (names[0].first.size() == depth) leaf += '\0', put_uleb(leaf, names[0].second), names = names.subspan(1);
    o += char(leaf.size()), o += leaf;
    usize count = o.size();
    o += '\0';
    Vec<Pair<usize, Span<const Pair<String, u64>>>> children;
    while (!names.empty()) {
        char c = names[0].first[depth];
        usize n = 1;
        while (n < names.size() && names[n].first[depth] == c) ++n;
        o += c, o += '\0', children.push_back({o.size(), names.first(n)}), put3(o, 0);
        ++o[count], names = names.subspan(n);
    }
    for (auto [at, group] : children) {
        String here;
        put3(here, o.size()), o.replace(at, 3, here);
        put_export_node(o, group, depth + 1);
    }
}

usize signature_size(usize file_size, StringView ident) {
    return (20 + 88 + ident.size() + 1 + 32 * ((file_size + sign_page - 1) / sign_page) + 15) & ~usize{15};
}
void put_be32(String& o, u32 v) { put_le(o, std::byteswap(v)); }
void put_be64(String& o, u64 v) { put_le(o, std::byteswap(v)); }
String signature(StringView file, StringView ident, u64 text_size, Vec<Array<u8, 32>>& hashes) {
    usize pages = hashes.size(), hash_off = 88 + ident.size() + 1, cd_size = hash_off + 32 * pages;
    String o;
    for (u32 v : {0xfade0cc0u, u32(20 + cd_size), 1u, 0u, 20u}) put_be32(o, v);
    for (u32 v : {0xfade0c02u, u32(cd_size), 0x20400u, 0x20002u,
                  u32(hash_off), 88u, 0u, u32(pages), u32(file.size())})
        put_be32(o, v);
    o += "\x20\x02", o += '\0', o += '\x0c';
    for (int k = 0; k < 4; ++k) put_be32(o, 0);
    for (u64 v : {u64{0}, u64{0}, text_size, u64{1}}) put_be64(o, v);
    o += ident, o += '\0';
    for (const auto& h : hashes) o.append(reinterpret_cast<const char*>(h.data()), h.size());
    return o;
}

}

usize text_start(const LinkImage& img) { return (headers_size + img.code_align - 1) & ~usize(img.code_align - 1); }

void write_executable(const char* path, LinkImage& img, IR::Module& m) {
    usize text_off = text_start(img);
    u64 text_addr = image_base + text_off;
    Vec<u8> glob_live(m.globals.size(), 0), str_live(m.strings.size(), 0);
    Vec<i32> work;
    auto live = [&](bool is_string, i32 k) {
        u8& l = (is_string ? str_live : glob_live)[k];
        if (!l && !is_string) work.push_back(k);
        l = 1;
    };
    Vec<StringView> libraries{target_host_prefixes[0].module};
    Vec<Import> imports;
    UnorderedMap<const Function*, usize> import_index;
    for (const Reloc& r : img.relocs) {
        if (r.kind != RelocKind::A64Call26) live(r.is_string, r.index);
        else if (auto it = m.host_imports.find(r.func); r.func->text_pos < 0
                 && (it != m.host_imports.end() || target_host_function(r.func->name))
                 && import_index.try_emplace(r.func, imports.size()).second) {
            if (it == m.host_imports.end()) {
                String name = "_" + r.func->name.substr(target_host_prefixes[0].prefix.size());
                if (name == "_realpath") name += "$DARWIN_EXTSN";
                imports.push_back({std::move(name), 1});
                continue;
            }
            StringView library =
                it->second.first == "env" ? libraries[0] : StringView(it->second.first);
            auto at = find(libraries, library);
            imports.push_back({"_" + it->second.second, usize(at - libraries.begin()) + 1});
            if (at == libraries.end()) libraries.push_back(library);
        }
    }
    while (!work.empty())
        for (const auto& r : m.globals[take_back(work)].relocs)
            if (r.global_index >= 0 || r.string_index >= 0)
                live(r.global_index < 0, r.global_index < 0 ? r.string_index : r.global_index);

    enum : u8 { Text, Const, Data };
    Vec<u8> place(m.globals.size(), Data);
    auto constant = [&](usize i) { place[i] = m.globals[i].relocs.empty() ? Text : Const; };
    for (usize i = 0; i < m.globals.size(); ++i)
        if (m.globals[i].readonly && !m.globals[i].zero && !m.globals[i].tls) constant(i);
    for (i32 g : m.const_pool) constant(usize(g));
    Vec<u64> str_addr(m.strings.size(), 0), glob_addr(m.globals.size(), 0);
    auto put_globals = [&](Bytes& to, u8 where) {
        for (usize i = 0; i < m.globals.size(); ++i) {
            const auto& g = m.globals[i];
            if (g.zero || g.tls || !glob_live[i] || i32(i) == img.tcb || place[i] != where) continue;
            to.align(g.align);
            glob_addr[i] = to.put(g.data.data(), g.data.size());
        }
    };
    u64 stubs = (text_addr + img.code_size + 15) & ~u64{15};
    Bytes ro{stubs + imports.size() * stub_size};
    UnorderedMap<StringView, u64> pooled;
    for (usize i = 0; i < m.strings.size(); ++i) {
        if (!str_live[i]) continue;
        auto [it, fresh] = pooled.emplace(StringView(m.strings[i]), ro.end());
        str_addr[i] = it->second;
        if (fresh) ro.put(m.strings[i].c_str(), m.strings[i].size() + 1);
    }
    put_globals(ro, Text);
    Bytes con{round_page(ro.end())};
    u64 got = con.addr;
    con.data.resize(imports.size() * 8, 0);
    put_globals(con, Const);
    Bytes data{round_page(con.end())};
    put_globals(data, Data);
    u32 tls_align = 64;
    for (usize i = 0; i < m.globals.size(); ++i)
        if (m.globals[i].tls && glob_live[i]) {
            if (m.globals[i].align > 4096)
                fatal(
                    "thread-local '%s' is aligned to %u bytes: ftlc supports at most 4096", m.globals[i].name.c_str(),
                    m.globals[i].align
                );
            tls_align = max(tls_align, m.globals[i].align);
        }
    data.align(tls_align);
    u64 tls_start = data.end(), tls_init_start = 0;
    for (bool zero : {true, false})
        for (usize i = 0; i < m.globals.size(); ++i) {
            const auto& g = m.globals[i];
            if (!g.tls || !glob_live[i] || g.zero != zero) continue;
            data.align(g.align);
            glob_addr[i] = data.end();
            if (!zero && !tls_init_start) tls_init_start = glob_addr[i];
            if (zero) data.data.resize(data.data.size() + g.size, 0);
            else data.put(g.data.data(), g.data.size());
        }
    data.align(tls_align);
    u64 tcb = data.end(), tls_size = tcb - tls_start, tls_init = tls_init_start ? tcb - tls_init_start : 0;
    glob_addr[img.tcb] = tcb;
    data.data.resize(data.data.size() + 64 + tls_init, 0);
    u64 tls_image = tcb + 64 - (tls_size - tls_init), bss = data.end();
    for (bool big : {false, true})
        for (usize i = 0; i < m.globals.size(); ++i) {
            const auto& g = m.globals[i];
            if (!g.zero || g.tls || !glob_live[i] || (g.size >= (1u << 20)) != big) continue;
            bss = (bss + g.align - 1) / g.align * g.align;
            glob_addr[i] = bss;
            bss += g.size;
        }

    Vec<u64> pointers;
    auto pointer = [&](u64 at, u64 v) { (at < data.addr ? con : data).set(at, v), pointers.push_back(at); };
    pointer(tcb, tcb);
    for (usize i = 0; i < m.globals.size(); ++i) {
        const auto& g = m.globals[i];
        if (g.zero || !glob_live[i]) continue;
        for (const auto& r : g.relocs) {
            u64 v = (r.global_index >= 0 ? glob_addr[r.global_index]
                                         : str_addr[r.string_index]) + u64(r.addend);
            pointer(glob_addr[i] + r.offset, v);
            if (g.tls) pointer(glob_addr[i] + r.offset + 64 + tls_init, v);
        }
        if (g.name == "__ftl_tls_info" && g.size == 40) {
            pointer(glob_addr[i], tls_image), pointer(glob_addr[i] + 16, tcb);
            data.set(glob_addr[i] + 8, tls_size), data.set(glob_addr[i] + 24, tls_align),
                data.set(glob_addr[i] + 32, tls_init);
        }
    }
    if (tls_init)
        std::memcpy(
            data.data.data() + (tcb + 64 - data.addr), data.data.data() + (tls_init_start - data.addr), tls_init
        );
    sort(pointers);

    auto patch = [](u8* at, u32 bits) {
        u32 w;
        std::memcpy(&w, at, 4);
        w |= bits;
        std::memcpy(at, &w, 4);
    };
    auto adrp = [&](u8* at, u64 pc, u64 addr) {
        i64 pages = i64(addr >> 12) - i64(pc >> 12);
        if (pages >= i64{1} << 20 || pages < -(i64{1} << 20))
            fatal("static data too large: an object lies more than 4 GiB from the code");
        patch(at, u32(pages & 3) << 29 | (u32(pages >> 2) & 0x7FFFF) << 5);
    };
    for (const Reloc& r : img.relocs) {
        u8* at = img.code + r.at;
        u64 pc = text_addr + r.at;
        u64 addr = r.kind == RelocKind::A64Call26
            ? 0
            : (r.is_string ? str_addr : glob_addr)[r.index] + u64(r.addend);
        switch (r.kind) {
            case RelocKind::A64Call26: {
                auto it = import_index.find(r.func);
                if (it != import_index.end()) addr = stubs + it->second * stub_size;
                else if (r.func->text_pos >= 0) addr = text_addr + u64(r.func->text_pos);
                else if (r.func->undefined) break;
                else fatal("internal: call to unemitted function '{}'", r.func->name);
                i64 off = i64(addr - pc);
                if (off >= (i64{1} << 27) || off < -(i64{1} << 27)) fatal("text too large for a64 branches");
                patch(at, u32(off >> 2) & 0x3FFFFFF);
                break;
            }
            case RelocKind::A64MovTpOff32: {
                u32 v = u32(addr - tcb);
                patch(at, (v & 0xFFFF) << 5), patch(at + 4, (v >> 16) << 5);
                break;
            }
            case RelocKind::A64AdrPage21: adrp(at, pc, addr); break;
            case RelocKind::A64Lo12: {
                u32 w;
                std::memcpy(&w, at, 4);
                u32 scale = a64_lo12_scale(w);
                if (addr & ((1u << scale) - 1)) fatal("internal: a misaligned low-12 relocation");
                patch(at, u32((addr & 0xFFF) >> scale) << 10);
                break;
            }
            default: fatal("internal: relocation %d in a Mach-O image", int(r.kind));
        }
    }

    Vec<Segment> segs;
    auto off_of = [](u64 addr) { return addr - image_base; };
    segs.push_back({.name = "__PAGEZERO", .vm_size = image_base});
    segs.push_back(
        {.name = "__TEXT",
         .addr = image_base,
         .vm_size = con.addr - image_base,
         .size = con.addr - image_base,
         .prot = 5}
    );
    segs.back().sections = {
        {"__text", text_addr, img.code_size, text_off, u32(std::countr_zero(img.code_align)), 0x80000400},
        {"__stubs", stubs, ro.addr - stubs, off_of(stubs), 2, 0x80000400},
        {"__const", ro.addr, ro.data.size(), off_of(ro.addr)}
    };
    segs.push_back(
        {"__DATA_CONST", con.addr, data.addr - con.addr, off_of(con.addr), data.addr - con.addr, 3, 0x10, {}}
    );
    segs.back().sections = {{"__const", con.addr, con.data.size(), off_of(con.addr), 3}};
    segs.push_back(
        {"__DATA",
         data.addr,
         round_page(bss) - data.addr,
         off_of(data.addr),
         round_page(data.end()) - data.addr,
         3,
         0,
         {}}
    );
    segs.back().sections = {
        {"__data", data.addr, data.data.size(), off_of(data.addr), 3}, {"__bss", data.end(), bss - data.end(), 0, 0, 1}
    };
    u64 vm_end = round_page(bss);
    String file;
    file.reserve(segs.back().off + segs.back().size + (1 << 16));
    file.append(text_off, '\0');
    auto put_at = [&](u64 off, const void* p, usize n) {
        file.append(off - file.size(), '\0');
        file.append(static_cast<const char*>(p), n);
    };
    put_at(text_off, img.code, img.code_size);
    file.append(off_of(stubs) - file.size(), '\0');
    for (usize k = 0; k < imports.size(); ++k) {
        u64 slot = got + 8 * k;
        u32 w[3] = {0x90000010, 0xF9400210 | u32((slot & 0xFFF) >> 3) << 10, 0xD61F0200};
        adrp(reinterpret_cast<u8*>(w), stubs + k * stub_size, slot);
        file.append(reinterpret_cast<const char*>(w), sizeof w);
    }
    put_at(off_of(ro.addr), ro.data.data(), ro.data.size());
    put_at(off_of(con.addr), con.data.data(), con.data.size());
    put_at(off_of(data.addr), data.data.data(), data.data.size());
    file.append(segs.back().off + segs.back().size - file.size(), '\0');

    String symbols, strings(1, '\0');
    u32 n_local = 0;
    auto symbol = [&](StringView name, u8 type, u8 section, u16 desc, u64 addr) {
        put_le(symbols, u32(strings.size())), put_le(symbols, type), put_le(symbols, section);
        put_le(symbols, desc), put_le(symbols, addr);
        strings += name, strings += '\0';
    };
    auto local = [&](StringView name, u8 section, u64 addr) {
        String shown = "_";
        append_shown_name(shown, name);
        symbol(shown, 0x0e, section, 0, addr), ++n_local;
    };
    enum : u8 { InText = 1, InTextConst = 3, InDataConst = 4, InData = 5, InBss = 6 };
    if (img.debug || img.symbols || debug_env().syms)
        for (const Function* f : m.funcs)
            if (f->text_pos >= 0) local(f->name, InText, text_addr + u64(f->text_pos));
    if (img.debug || img.symbols)
        for (usize i = 0; i < m.globals.size(); ++i) {
            const Global& g = m.globals[i];
            if (!glob_live[i] || g.tls || g.name.empty() || g.name[0] == '.') continue;
            local(
                g.name,
                g.zero                  ? InBss
                    : place[i] == Text  ? InTextConst
                    : place[i] == Const ? InDataConst
                                        : InData,
                glob_addr[i]
            );
        }
    for (const Import& i : imports) symbol(i.symbol, 1, 0, u16(i.library << 8), 0);
    Vec<Pair<String, u64>> exported;
    for (const auto& [f, name] : m.host_exports)
        exported.push_back({"_" + name, text_off + u64(f->text_pos)});
    sort(exported);
    String exports;
    if (!exported.empty()) put_export_node(exports, exported, 0);
    Vec<Pair<const char*, String>> parts;
    if (img.debug) parts = dwarf_sections(img, text_addr, m, glob_addr);
    Vec<String> names;
    for (const auto& part : parts) names.push_back("__" + String(part.first + 1));
    if (img.debug) {
        Segment dwarf{.name = "__DWARF", .addr = vm_end, .off = file.size(), .flags = 4};
        for (usize k = 0; k < parts.size(); ++k) {
            const String& bytes = parts[k].second;
            dwarf.sections.push_back(
                {StringView(names[k]), vm_end + file.size() - dwarf.off, bytes.size(), file.size(), 0, 0x02000000}
            );
            file += bytes;
        }
        dwarf.size = file.size() - dwarf.off;
        file.append(round_page(file.size()) - file.size(), '\0');
        segs.push_back(std::move(dwarf));
    }
    Segment link{.name = "__LINKEDIT", .addr = vm_end, .off = file.size(), .prot = 1};
    auto blob = [&](const String& s) {
        file.append((8 - file.size() % 8) % 8, '\0');
        file += s;
        return u32(file.size() - s.size());
    };
    String rebase = rebase_opcodes(pointers, segs), bind = bind_opcodes(imports, 2, 0);
    u32 rebase_off = blob(rebase), bind_off = blob(bind), exports_off = exports.empty() ? 0 : blob(exports),
        sym_off = blob(symbols), str_off = blob(strings);
    file.append((16 - file.size() % 16) % 16, '\0');
    String ident(StringView(path).substr(StringView(path).rfind('/') + 1));
    usize sign_off = file.size(), sign_size = signature_size(sign_off, ident);
    link.size = sign_off + sign_size - link.off, link.vm_size = round_page(link.size);
    segs.push_back(std::move(link));

    String lc;
    for (const Segment& s : segs) put_segment(lc, s);
    u32 n_imports = u32(imports.size());
    auto words = [&](InitList<u32> l) {
        for (u32 v : l) put_le(lc, v);
    };
    words(
        {0x80000022, 48, rebase_off, u32((rebase.size() + 7) & ~7ull), bind_off, u32((bind.size() + 7) & ~7ull), 0, 0, 0,
         0, exports_off, u32((exports.size() + 7) & ~7ull)}
    );
    words({2, 24, sym_off, n_local + n_imports, str_off, u32(strings.size())});
    words({0xb, 80, 0, n_local, n_local, 0, n_local, n_imports, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0});
    put_string_command(lc, 0xe, {}, "/usr/lib/dyld");
    usize uuid = 32 + lc.size() + 8;
    words({0x1b, 24, 0, 0, 0, 0});
    words({0x32, 24, 1, min_macos, sdk_macos, 0});
    words({0x80000028, 24, u32(text_off), 0, 0, 0});
    for (StringView l : libraries)
        put_string_command(
            lc, 0xc, {2, 0x10000, 0x10000},
            l.contains('/') ? String(l) : "/System/Library/Frameworks/" + String(l) + ".framework/" + String(l)
        );
    words({0x1d, 16, u32(sign_off), u32(sign_size)});
    u32 n_commands = u32(segs.size() + libraries.size()) + 8;
    String head;
    for (u32 v : {0xfeedfacfu, 0x0100000cu, 0u, 2u, n_commands, u32(lc.size()), 0x200085u, 0u})
        put_le(head, v);
    head += lc;
    if (head.size() > headers_size) fatal("internal: the Mach-O load commands take %zu bytes", head.size());
    file.replace(0, head.size(), head);

    Vec<Array<u8, 32>> hashes((sign_off + sign_page - 1) / sign_page);
    static constexpr char zeros[sign_page] = {};
    static const Array<u8, 32> zero_hash = sha256(StringView(zeros, sign_page));
    auto hash_page = [&](usize k) {
        StringView page = StringView(file).substr(k * sign_page, sign_page);
        hashes[k] = page == StringView(zeros, sign_page) ? zero_hash : sha256(page);
    };
    parallel_runs(hashes.size(), 32, hashes.size() * 12000, [&](usize, usize from, usize to) {
        for (usize k = from; k < to; ++k) hash_page(k);
    });
    auto id = sha256(StringView(reinterpret_cast<const char*>(hashes.data()), hashes.size() * 32));
    id[6] = u8((id[6] & 0x0F) | 0x40),
    id[8] = u8((id[8] & 0x3F) | 0x80);
    file.replace(uuid, 16, reinterpret_cast<const char*>(id.data()), 16);
    hash_page(0);
    String sign = signature(file, ident, con.addr - image_base, hashes);
    sign.resize(sign_size, '\0');
    write_output_file(path, {file, sign}, true);
}

constexpr StringView object_magic = "FTLCUNIT";
String object_file(const String& payload) {
    String out;
    for (u32 v : {0xfeedfacfu, 0x0100000cu, 0u, 1u, 1u, 40u, 0u, 0u, 0x31u, 40u}) put_le(out, v);
    put_name16(out, "FTLC");
    put_le(out, u64{72}), put_le(out, u64(object_magic.size() + payload.size()));
    out += object_magic, out += payload;
    return out;
}
StringView object_unit_section(StringView o) {
    if (o.size() >= 72 && get_le<u32>(o, 0) == 0xfeedfacf && o.substr(40, 5) == StringView("FTLC\0", 5))
        o = o.substr(72, get_le<u64>(o, 64));
    return o.starts_with(object_magic) ? o.substr(object_magic.size()) : StringView();
}

}
