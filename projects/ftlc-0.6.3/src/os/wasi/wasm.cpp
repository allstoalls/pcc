// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "arch/wasm/eh.h"
#include "arch/wasm/wasm.h"

namespace Ftl::Backend {

using namespace IR;
using namespace Wasm;

namespace {

constexpr StringView entry_export = "_start", reactor_export = "_initialize", memory_export = "memory";

void put_name(Vec<u8>& out, StringView s) {
    put_uleb(out, s.size());
    out.insert(out.end(), s.begin(), s.end());
}
void put_section(Vec<u8>& out, u8 id, const Vec<u8>& body) {
    out.push_back(id);
    put_uleb(out, body.size());
    out.insert(out.end(), body.begin(), body.end());
}
void put_sig(Vec<u8>& out, const Sig& s) {
    out.push_back(0x60);
    put_uleb(out, s.params.size());
    for (ValType t : s.params) out.push_back(u8(t));
    put_uleb(out, s.results.size());
    for (ValType t : s.results) out.push_back(u8(t));
}
void put_addr_init(Vec<u8>& out, u64 v) {
    out.push_back(addr_type == ValType::I64 ? Opc::I64Const : Opc::I32Const);
    put_sleb(out, i64(v));
    out.push_back(Opc::End);
}

}

namespace Wasm {
Pair<StringView, StringView> host_import(StringView name) {
    for (const HostPrefix& r : target_host_prefixes)
        if (name.starts_with(r.prefix))
            return {r.module, r.module.empty() ? StringView() : name.substr(r.prefix.size())};
    return {};
}

void write_module(const char* path, Image& img, Module& m) {
    Vec<u8> glob_live(m.globals.size(), 0), str_live(m.strings.size(), 0);
    Vec<i32> work;
    auto live = [&](i32 g) {
        if (g >= 0 && !glob_live[g]) glob_live[g] = 1, work.push_back(g);
    };
    live(img.tcb);
    for (auto& [f, fc] : img.funcs)
        for (const Fix& x : fc->fixes)
            if (x.kind == Fix::Addr || x.kind == Fix::TlsOff) {
                if (x.is_string) str_live[x.index] = 1;
                else live(x.index);
            }
    while (!work.empty()) {
        i32 g = take_back(work);
        for (auto& r : m.globals[g].relocs) {
            if (r.global_index >= 0) live(r.global_index);
            else if (r.string_index >= 0) str_live[r.string_index] = 1;
        }
    }
    const u64 base = stack_top;
    Vec<u8> data;
    Vec<u64> str_addr(m.strings.size(), 0), glob_addr(m.globals.size(), 0);
    auto align_to = [&](u32 al) {
        while ((base + data.size()) % al) data.push_back(0);
    };
    UnorderedMap<StringView, u64> pooled;
    for (usize i = 0; i < m.strings.size(); ++i) {
        if (!str_live[i]) continue;
        auto [it, fresh] = pooled.emplace(StringView(m.strings[i]), base + data.size());
        str_addr[i] = it->second;
        if (!fresh) continue;
        data.insert(data.end(), m.strings[i].begin(), m.strings[i].end());
        data.push_back(0);
    }
    Vec<u8> ro_glob(m.globals.size(), 0);
    for (usize i = 0; i < m.globals.size(); ++i) ro_glob[i] = m.globals[i].readonly && !m.globals[i].zero;
    for (i32 g : m.const_pool) ro_glob[g] = 1;
    for (bool read_only : {true, false})
        for (usize i = 0; i < m.globals.size(); ++i) {
            auto& g = m.globals[i];
            bool here = !g.zero && !g.tls && glob_live[i] && i32(i) != img.tcb && ro_glob[i] == read_only;
            if (!here) continue;
            align_to(g.align);
            glob_addr[i] = base + data.size();
            data.insert(data.end(), g.data.begin(), g.data.end());
        }
    u32 tls_align = 64;
    for (usize i = 0; i < m.globals.size(); ++i)
        if (m.globals[i].tls && glob_live[i]) tls_align = max(tls_align, m.globals[i].align);
    align_to(tls_align);
    for (usize i = 0; i < m.globals.size(); ++i) {
        auto& g = m.globals[i];
        if (!g.tls || !glob_live[i]) continue;
        align_to(g.align);
        glob_addr[i] = base + data.size();
        if (g.zero) data.resize(data.size() + g.size, 0);
        else data.insert(data.end(), g.data.begin(), g.data.end());
    }
    align_to(tls_align);
    u64 tcb_addr = base + data.size();
    glob_addr[img.tcb] = tcb_addr;
    data.resize(data.size() + 64, 0);
    std::memcpy(data.data() + (tcb_addr - base), &tcb_addr, target_ptr_size);
    u64 bss = base + data.size();
    for (int big = 0; big < 2; ++big)
        for (usize i = 0; i < m.globals.size(); ++i) {
            auto& g = m.globals[i];
            if (!g.zero || g.tls || !glob_live[i] || (g.size >= (1u << 20)) != (big == 1)) continue;
            u64 al = g.align;
            bss = (bss + al - 1) / al * al;
            glob_addr[i] = bss;
            bss += g.size;
        }
    u64 heap_base = (bss + os_info.max_page - 1) & ~u64{os_info.max_page - 1};
    u64 limit = target_ptr_size == 4 ? (u64{1} << 31) - 1 : u64{1} << 32;
    if (heap_base > limit)
        fatal("static data too large: WASI needs it below {}", target_ptr_size == 4 ? "2 GiB" : "4 GiB");
    for (usize i = 0; i < m.globals.size(); ++i) {
        const auto& g = m.globals[i];
        if (g.zero || !glob_live[i] || i32(i) == img.tcb) continue;
        for (auto& r : g.relocs) {
            u64 v = (r.global_index >= 0 ? glob_addr[r.global_index]
                                         : str_addr[r.string_index])
                + u64(r.addend);
            std::memcpy(data.data() + (glob_addr[i] - base) + r.offset, &v, target_ptr_size);
        }
    }

    Vec<Function*> dispatchers;
    UnorderedMap<const Function*, u32> table_base;
    u32 table_size = 0;
    for (auto& [f, fc] : img.funcs)
        for (const Fix& x : fc->fixes)
            if (x.kind == Fix::TableBase && table_base.try_emplace(x.func, table_size).second) {
                table_size += u32(x.func->fnptr_table.size());
                dispatchers.push_back(x.func);
            }

    auto import_of = [&](const Function* f) -> Pair<StringView, StringView> {
        auto it = m.host_imports.find(f);
        return it != m.host_imports.end() ? Pair<StringView, StringView>{it->second.first, it->second.second}
                                          : host_import(f->name);
    };
    Vec<Function*> imports;
    UnorderedMap<const Function*, u32> index;
    for (auto& [f, fc] : img.funcs)
        for (const Fix& x : fc->fixes)
            if (x.kind == Fix::Func && x.func->undefined && !index.contains(x.func)) {
                if (import_of(x.func).first.empty())
                    fatal("internal: wasm: a call of '{}', which the program does not define", x.func->name);
                index.emplace(x.func, u32(imports.size()));
                imports.push_back(x.func);
            }
    for (usize k = 0; k < img.funcs.size(); ++k)
        if (img.funcs[k].first) index.emplace(img.funcs[k].first, u32(imports.size() + k));
    Vec<u32> elements;
    for (Function* g : dispatchers) {
        Sig s = sig_of(*g);
        for (usize k = 0; k < g->fnptr_table.size(); ++k) {
            Function* t = g->fnptr_table[k];
            auto it = index.find(t);
            if (it == index.end() || !(sig_of(*t) == s))
                fatal("internal: wasm: entry '{}' of the table of '{}' (not emitted, or of another type)",
                      t->name, g->name);
            elements.push_back(it->second);
        }
    }
    Vec<Sig> types;
    auto type_index = [&](const Sig& s) {
        for (usize k = 0; k < types.size(); ++k)
            if (types[k] == s) return u32(k);
        types.push_back(s);
        return u32(types.size() - 1);
    };
    Vec<u32> import_type, func_type;
    for (Function* f : imports) import_type.push_back(type_index(sig_of(*f)));
    for (auto& [f, fc] : img.funcs) func_type.push_back(type_index(fc->sig));
    bool jumps =
        any_of(m.funcs, [](const Function* f) { return f->calls_setjmp || f->name == "longjmp"; });
    u32 jmp_type = jumps ? type_index(Eh::jmp_sig()) : 0;

    for (auto& [f, fc] : img.funcs) {
        Vec<u8> body;
        usize from = 0;
        std::ranges::sort(fc->fixes, {}, &Fix::at);
        for (const Fix& x : fc->fixes) {
            body.insert(body.end(), fc->body.begin() + from, fc->body.begin() + x.at);
            from = x.at + fixed_width;
            switch (x.kind) {
                case Fix::Func: {
                    auto it = index.find(x.func);
                    if (it == index.end())
                        fatal("internal: wasm: call of unemitted function '{}'", x.func->name);
                    put_uleb(body, it->second);
                    break;
                }
                case Fix::Addr: {
                    u64 addr = (x.is_string ? str_addr : glob_addr)[x.index];
                    put_sleb(body, i64(addr) + x.addend);
                    break;
                }
                case Fix::TlsOff:
                    put_sleb(body, i64(glob_addr[x.index] - tcb_addr) + x.addend);
                    break;
                case Fix::HeapBase: put_sleb(body, i64(heap_base)); break;
                case Fix::Type: put_uleb(body, type_index(sig_of(*x.func))); break;
                case Fix::TableBase: put_sleb(body, table_base.at(x.func)); break;
            }
        }
        body.insert(body.end(), fc->body.begin() + from, fc->body.end());
        fc->body = std::move(body);
        fc->fixes.clear();
    }

    Vec<u8> out = {0x00, 'a', 's', 'm', 0x01, 0x00, 0x00, 0x00}, sec;
    put_uleb(sec, types.size());
    for (const Sig& s : types) put_sig(sec, s);
    put_section(out, 1, sec);
    sec.clear();
    put_uleb(sec, imports.size());
    for (usize k = 0; k < imports.size(); ++k) {
        auto [module, name] = import_of(imports[k]);
        put_name(sec, module);
        put_name(sec, name);
        sec.push_back(0x00);
        put_uleb(sec, import_type[k]);
    }
    put_section(out, 2, sec);
    sec.clear();
    put_uleb(sec, func_type.size());
    for (u32 t : func_type) put_uleb(sec, t);
    put_section(out, 3, sec);
    sec.clear();
    if (table_size) {
        put_uleb(sec, 1);
        sec.push_back(0x70);
        sec.push_back(0x00);
        put_uleb(sec, table_size);
        put_section(out, 4, sec);
        sec.clear();
    }
    if (m.max_memory && m.max_memory < heap_base)
        fatal("-Wl,--max-memory=%llu: the program needs %llu bytes before it allocates any",
              (unsigned long long)m.max_memory, (unsigned long long)heap_base);
    put_uleb(sec, 1);
    sec.push_back(u8((addr_type == ValType::I64 ? 0x04 : 0x00) | (m.max_memory ? 0x01 : 0x00)));
    put_uleb(sec, heap_base / os_info.max_page);
    if (m.max_memory) put_uleb(sec, m.max_memory / os_info.max_page);
    put_section(out, 5, sec);
    sec.clear();
    if (jumps) {
        put_uleb(sec, 1);
        sec.push_back(Eh::TagAttribute);
        put_uleb(sec, jmp_type);
        put_section(out, Eh::TagSection, sec);
        sec.clear();
    }
    put_uleb(sec, 3);
    for (u64 init : {stack_top, tcb_addr, stack_floor}) {
        sec.push_back(u8(addr_type));
        sec.push_back(0x01);
        put_addr_init(sec, init);
    }
    put_section(out, 6, sec);
    sec.clear();
    put_uleb(sec, 2 + m.host_exports.size());
    put_name(sec, m.reactor ? reactor_export : entry_export);
    sec.push_back(0x00);
    put_uleb(sec, imports.size());
    for (const auto& [f, name] : m.host_exports) {
        put_name(sec, name);
        sec.push_back(0x00);
        put_uleb(sec, index.at(f));
    }
    put_name(sec, memory_export);
    sec.push_back(0x02);
    put_uleb(sec, 0);
    put_section(out, 7, sec);
    sec.clear();
    if (table_size) {
        put_uleb(sec, 1);
        sec.push_back(0x00);
        sec.insert(sec.end(), {Opc::I32Const, 0, Opc::End});
        put_uleb(sec, elements.size());
        for (u32 e : elements) put_uleb(sec, e);
        put_section(out, 9, sec);
        sec.clear();
    }
    put_uleb(sec, img.funcs.size());
    auto put_body = [&](const FuncCode& fc) {
        put_uleb(sec, fc.body.size());
        sec.insert(sec.end(), fc.body.begin(), fc.body.end());
    };
    for (auto& [f, fc] : img.funcs) put_body(*fc);
    put_section(out, 10, sec);
    sec.clear();
    constexpr usize zero_run = 64, max_segments = 4096;
    usize last = data.size();
    while (last > 0 && data[last - 1] == 0) --last;
    Vec<Pair<usize, usize>> segments;
    for (usize at = 0; at < last;) {
        while (data[at] == 0) ++at;
        usize end = at, zeros = 0;
        if (segments.size() + 1 == max_segments) {
            end = last;
        } else {
            for (; end < last && zeros < zero_run; ++end) zeros = data[end] ? 0 : zeros + 1;
            end -= zeros;
        }
        segments.push_back({at, end});
        at = end;
    }
    put_uleb(sec, segments.size());
    for (auto [begin, end] : segments) {
        sec.push_back(0x02);
        put_uleb(sec, 0);
        put_addr_init(sec, base + begin);
        put_uleb(sec, end - begin);
        sec.insert(sec.end(), data.begin() + begin, data.begin() + end);
    }
    put_section(out, 11, sec);
    sec.clear();
    put_name(sec, "name");
    Vec<u8> names;
    put_uleb(names, imports.size() + img.funcs.size());
    for (usize k = 0; k < imports.size(); ++k) {
        put_uleb(names, k);
        put_name(names, imports[k]->name);
    }
    for (usize k = 0; k < img.funcs.size(); ++k) {
        put_uleb(names, imports.size() + k);
        const Function* f = img.funcs[k].first;
        put_name(names, f ? StringView(f->name) : m.reactor ? reactor_export : entry_export);
    }
    sec.push_back(1);
    put_uleb(sec, names.size());
    sec.insert(sec.end(), names.begin(), names.end());
    if (!m.strip) put_section(out, 0, sec);
    write_output_file(path, {StringView(reinterpret_cast<const char*>(out.data()), out.size())}, false);
}
}

String object_file(const String& payload) {
    constexpr StringView name = "ftlc.tu";
    static_assert(name.size() < 128);
    String out("\0asm\1\0\0\0", 8);
    out += '\0';
    put_uleb(out, 1 + name.size() + payload.size());
    put_uleb(out, name.size());
    out += name;
    out += payload;
    return out;
}

StringView object_unit_section(StringView o) {
    if (o.size() < 8 || o.substr(0, 4) != StringView("\0asm", 4)) return {};
    usize at = 8;
    auto uleb = [&](u64& v) {
        v = 0;
        for (u32 shift = 0; at < o.size() && shift < 64; shift += 7) {
            u8 b = u8(o[at++]);
            v |= u64{b & 0x7Fu} << shift;
            if (!(b & 0x80)) return true;
        }
        return false;
    };
    while (at < o.size()) {
        u8 id = u8(o[at++]);
        u64 size = 0, name = 0;
        if (!uleb(size) || size > o.size() - at) return {};
        usize end = at + size;
        if (id == 0 && uleb(name) && name <= end - at && o.substr(at, name) == "ftlc.tu")
            return o.substr(at + name, end - at - name);
        at = end;
    }
    return {};
}

}
