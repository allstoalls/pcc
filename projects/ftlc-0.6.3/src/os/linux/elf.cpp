// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "backend/backend.h"

namespace Ftl::Backend {

using namespace IR;

namespace {

#if FTLC_CUDA
#if defined(FTL_OS_LINUX)
u64 fixed_image_base = 0x400000;
#else
constexpr u64 fixed_image_base = 0x400000;
#endif
#else
constexpr u64 fixed_image_base = 0x400000;
#endif
constexpr u64 page = os_info.max_page;

struct Relative {
    Vec<u64> relr, rela;
};
Relative encode_relative(Vec<u64> at) {
    Relative out;
    sort(at);
    auto odd = std::stable_partition(at.begin(), at.end(), [](u64 a) { return a % 8 == 0; });
    out.rela.assign(odd, at.end());
    at.erase(odd, at.end());
    for (usize i = 0; i < at.size();) {
        out.relr.push_back(at[i]);
        for (u64 next = at[i++] + 8;; next += 63 * 8) {
            u64 bits = 0;
            for (; i < at.size() && at[i] - next < 63 * 8; ++i) bits |= u64{2} << (at[i] - next) / 8;
            if (!bits) break;
            out.relr.push_back(bits | 1);
        }
    }
    return out;
}

struct SymbolData {
    u64 image_base;
    usize text_off, data_off, data_size, bss_end;
    u64 data_addr;
    usize ro_off, ro_size;
    u64 ro_addr;
    usize relro_off, relro_size;
    u64 relro_addr;
    usize dynamic_size;
    const Vec<u64>* glob_addr;
    const Vec<u8>* glob_live;
#if FTLC_CUDA
    u64 last_addr;
    usize last_size;
    u64 last_align;
#endif
};
#if FTLC_CUDA
#include "cuda/os/last_object.h"
#endif
[[maybe_unused]] void append_symbols(
#if FTLC_CUDA
    Vec<u8>& head, Vec<u8>& tail, usize base, LinkImage& img, const IR::Module& m, const SymbolData& sd, bool named
#else
    Vec<u8>& head, Vec<u8>& tail, usize base, LinkImage& img, const IR::Module& m, const SymbolData& sd
#endif
) {
    auto pad = [&](usize a) {
        while ((base + tail.size()) % a) tail.push_back(0);
    };
    auto put = [&](const void* v, usize n) {
        tail.insert(tail.end(), static_cast<const u8*>(v), static_cast<const u8*>(v) + n);
    };
    auto put_v = [&](auto... v) { (put(&v, sizeof v), ...); };
    usize text_off = sd.text_off;
    u64 image_base = sd.image_base;
    Vec<Pair<usize, Function*>> fs;
    for (Function* f : m.funcs)
#if FTLC_CUDA
        if (named && f->text_pos >= 0) fs.push_back({usize(f->text_pos), f});
#else
        if (f->text_pos >= 0) fs.push_back({usize(f->text_pos), f});
#endif
    stable_sort(fs, [](auto& a, auto& b) { return a.first < b.first; });
    enum : u16 { ShText = 1, ShData = 2, ShBss = 3, ShSymtab = 4, ShStrtab = 5, ShRodata = 6, ShRelro = 7 };
    String strtab(1, '\0');
    pad(8);
    usize sym_off = base + tail.size();
    u8 zero[24] = {};
    put(zero, 24);
    struct Sym {
        StringView name;
        u8 type;
        u16 shndx;
        u64 addr, size;
    };
    Vec<Sym> syms;
    for (usize k = 0; k < fs.size(); ++k) {
        u64 addr = image_base + text_off + fs[k].first;
        u64 size = (k + 1 < fs.size() ? fs[k + 1].first : img.code_size) - fs[k].first;
        syms.push_back({fs[k].second->name, 2, ShText, addr, size});
    }
    if (img.debug || img.symbols)
        for (usize i = 0; i < m.globals.size(); ++i) {
            const Global& g = m.globals[i];
            if (!(*sd.glob_live)[i] || g.tls || g.name.empty() || g.name[0] == '.') continue;
            u64 addr = (*sd.glob_addr)[i];
            u16 sec = addr - sd.ro_addr < sd.ro_size ? ShRodata : addr - sd.relro_addr < sd.relro_size ? ShRelro : g.zero ? ShBss : ShData;
#if FTLC_CUDA
            if (g.last) sec = u16(ShRelro + (sd.relro_size != 0) + 2 * (sd.dynamic_size != 0));
            syms.push_back({g.name, 1, sec, addr, g.last ? 0 : g.size});
#else
            syms.push_back({g.name, 1, sec, addr, g.size});
#endif
        }
    UnorderedMap<StringView, u32> uses;
    for (const Sym& s : syms) ++uses[s.name];
    auto local = [&](const Sym& s) {
        StringView n = s.name;
        usize dot = n.rfind('.');
        bool numbered = dot != StringView::npos && dot + 1 < n.size()
            && std::all_of(n.begin() + dot + 1, n.end(), [](char c) { return c >= '0' && c <= '9'; });
        return uses[n] > 1 || numbered || n.find("(anonymous") != StringView::npos;
    };
    u32 n_local = 1;
    for (int pass = 0; pass < 2; ++pass)
        for (const Sym& s : syms) {
            if (local(s) != (pass == 0)) continue;
            n_local += pass == 0;
            u32 at = u32(strtab.size());
            append_shown_name(strtab, s.name);
            strtab += '\0';
            put_v(at, u8((pass == 0 ? 0x00 : 0x10) | s.type), u8{0}, s.shndx, s.addr, s.size);
        }
    usize sym_size = base + tail.size() - sym_off;
    usize str_off = base + tail.size();
    put(strtab.data(), strtab.size());
    Vec<Pair<const char*, String>> dwarf;
    if (img.debug) dwarf = dwarf_sections(img, image_base + text_off, m, *sd.glob_addr);
    Vec<usize> dwarf_off;
    for (auto& [name, bytes] : dwarf) {
        dwarf_off.push_back(base + tail.size());
        put(bytes.data(), bytes.size());
    }
    String shstr(1, '\0');
    auto shname = [&](const char* n) {
        u32 at = u32(shstr.size());
        shstr += n;
        shstr += '\0';
        return at;
    };
    usize shstr_off = base + tail.size();
    u32 n_text = shname(".text"), n_data = shname(".data"), n_bss = shname(".bss"), n_sym = shname(".symtab"),
        n_str = shname(".strtab"), n_ro = shname(".rodata");
    u32 n_relro = sd.relro_size ? shname(".data.rel.ro") : 0, n_dynamic = sd.dynamic_size ? shname(".dynamic") : 0;
    u32 n_dynstr = sd.dynamic_size ? shname(".dynstr") : 0;
    Vec<u32> n_dwarf;
    for (auto& d : dwarf) n_dwarf.push_back(shname(d.first));
#if FTLC_CUDA
    u32 n_last = sd.last_size ? shname(".nv_ptx") : 0, n_shstr = shname(".shstrtab");
#else
    u32 n_shstr = shname(".shstrtab");
#endif
    put(shstr.data(), shstr.size());
    pad(8);
    usize sh_off = base + tail.size();
    auto sh = [&](u32 name, u32 type, u64 flags, u64 addr, u64 off, u64 size, u32 link, u32 info, u64 align,
                  u64 entsize) {
        put_v(name, type, flags, addr, off, size, link, info, align, entsize);
    };
    sh(0, 0, 0, 0, 0, 0, 0, 0, 0, 0);
    sh(n_text, 1, 6, image_base + text_off, text_off, img.code_size, 0, 0, img.code_align, 0);
    usize data_size = sd.data_size - sd.dynamic_size;
    sh(n_data, 1, 3, sd.data_addr, sd.data_off, data_size - (sd.dynamic_size ? 8 : 0), 0, 0, 8, 0);
    sh(n_bss, 8, 3, sd.data_addr + sd.data_size, sd.data_off + sd.data_size, sd.bss_end - sd.data_size, 0, 0, 8,
       0);
    sh(n_sym, 2, 0, 0, sym_off, sym_size, ShStrtab, n_local, 8, 24);
    sh(n_str, 3, 0, 0, str_off, strtab.size(), 0, 0, 1, 0);
    sh(n_ro, 1, 2, sd.ro_addr, sd.ro_off, sd.ro_size, 0, 0, 8, 0);
    if (sd.relro_size) sh(n_relro, 1, 3, sd.relro_addr, sd.relro_off, sd.relro_size, 0, 0, 8, 0);
    if (sd.dynamic_size) {
        u32 dynstr = ShRelro + (sd.relro_size != 0);
        sh(n_dynstr, 3, 2, sd.data_addr + data_size - 8, sd.data_off + data_size - 8, 1, 0, 0, 1, 0);
        sh(n_dynamic, 6, 3, sd.data_addr + data_size, sd.data_off + data_size, sd.dynamic_size, dynstr, 0, 8, 16);
    }
#if FTLC_CUDA
    const u16 shnum = u16(8 + (sd.relro_size != 0) + 2 * (sd.dynamic_size != 0) + (sd.last_size != 0) + dwarf.size());
    if (sd.last_size) sh(n_last, 1, 2, sd.last_addr, last_offset(sh_off + 64 * shnum, sd.last_align), sd.last_size, 0, 0, 16, 0);
#endif
    for (usize k = 0; k < dwarf.size(); ++k) sh(n_dwarf[k], 1, 0, 0, dwarf_off[k], dwarf[k].second.size(), 0, 0, 1, 0);
    sh(n_shstr, 3, 0, 0, shstr_off, shstr.size(), 0, 0, 1, 0);
#if !FTLC_CUDA
    u16 shnum = u16(8 + (sd.relro_size != 0) + 2 * (sd.dynamic_size != 0) + dwarf.size());
#endif
    auto patch = [&](usize at, auto v) { std::memcpy(&head[at], &v, sizeof v); };
    patch(40, u64{sh_off}), patch(58, u16{64});
    patch(60, shnum), patch(62, u16(shnum - 1));
}

}

#if defined(FTL_OS_WINDOWS)
#include "os/windows/pe.h"
#endif

#include "os/linux/glibc_bridge.h"

[[gnu::always_inline]] static inline void mark_live(const LinkImage& img, const IR::Module& m, Vec<u8>& glob_live,
                                                   Vec<u8>& str_live) {
    Vec<i32> work;
    for (auto& r : img.relocs) {
        if (r.kind != RelocKind::Abs32 && r.kind != RelocKind::Rel32 && r.kind != RelocKind::TpOff32
            && r.kind != RelocKind::A64MovAbs32 && r.kind != RelocKind::ImageOff32
            && r.kind != RelocKind::A64Adr21 && r.kind != RelocKind::A64Literal19
            && r.kind != RelocKind::A64MovTpOff32 && r.kind != RelocKind::A64AdrPage21
            && r.kind != RelocKind::A64TpSub12)
            continue;
        if (img.pie && r.kind == RelocKind::Abs32)
            fatal("an asm block uses the absolute address of '{}', which -pie does not allow: make it rip-relative or "
                  "link with -no-pie", r.is_string ? StringView("a string") : StringView(m.globals[r.index].name));
        if (r.is_string) str_live[r.index] = 1;
        else if (!glob_live[r.index]) {
            glob_live[r.index] = 1;
            work.push_back(r.index);
        }
    }
    while (!work.empty()) {
        i32 g = take_back(work);
        for (auto& r : m.globals[g].relocs) {
            if (r.global_index >= 0) {
                if (!glob_live[r.global_index]) {
                    glob_live[r.global_index] = 1;
                    work.push_back(r.global_index);
                }
            } else if (r.string_index >= 0) {
                str_live[r.string_index] = 1;
            }
        }
    }
}

static bool tls_info(const Global& g) { return g.size == 40 && g.name == "__ftl_tls_info"; }

StartFixups start_fixups(const LinkImage& img, const IR::Module& m) {
    StartFixups need;
    if (!img.pie) return need;
    Vec<u8> glob_live(m.globals.size(), 0), str_live(m.strings.size(), 0);
    mark_live(img, m, glob_live, str_live);
    for (usize i = 0; i < m.globals.size(); ++i) {
        const Global& g = m.globals[i];
        if (!glob_live[i]) continue;
        need.align = max(need.align, g.align);
        if (g.zero) continue;
        need.words |= tls_info(g);
        if (g.relocs.empty()) continue;
        need.relro |= g.readonly && !g.tls;
        bool aligned = g.align >= 8 && std::ranges::all_of(g.relocs, [](const auto& r) { return r.offset % 8 == 0; });
        need.words = true, need.odd |= !aligned || g.tls;
    }
    return need;
}

#if !FTLC_CUDA
usize text_start(const LinkImage& img) {
#endif
#if FTLC_CUDA
static usize most_headers(const LinkImage& img) { return (img.pie ? 8 : 4) + 3 * glibc_bridge; }
static usize text_behind(const LinkImage& img, usize headers) {
    usize align = max<usize>(img.code_align, 16);
#else
    usize align = max<usize>(img.code_align, 16), headers = (img.pie ? 8 : 4) + 3 * glibc_bridge;
#endif
    return target_os_windows ? page : (64 + headers * 56 + align - 1) & ~(align - 1);
}
#if FTLC_CUDA
usize text_start(const LinkImage& img) { return text_behind(img, most_headers(img)); }
#endif

void write_executable(const char* path, LinkImage& img, IR::Module& m) {
    const u64 image_base = img.pie ? 0 : fixed_image_base;
    const StartFixups need = start_fixups(img, m);
#if FTLC_CUDA
    const Global* last = nullptr;
    for (const Global& g : m.globals)
        if (g.last) last = &g;
    [[maybe_unused]] const u16 headers = u16(4 + 3 * glibc_bridge + img.pie + need.relocates() + 2 * need.relro + (last != nullptr));
    usize text_off = last ? text_behind(img, most_headers(img) + 1) : text_start(img);
#else
    [[maybe_unused]] const u16 headers = u16(4 + 3 * glibc_bridge + img.pie + need.relocates() + 2 * need.relro);
    usize text_off = text_start(img);
#endif
    usize text_end = text_off + img.code_size;
    const u64 segment_align = img.pie ? need.image_align() : page;
    auto next_segment = [&](u64 prev_end, usize off) {
        return ((prev_end + segment_align - 1) & ~(segment_align - 1)) + (target_os_windows ? 0 : off & (segment_align - 1));
    };
    usize ro_off = (text_end + 15) & ~usize(15);
    u64 ro_addr = next_segment(image_base + text_end, ro_off);
    usize relro_off = 0, data_off = 0;
    u64 relro_addr = 0, data_addr = 0;
    Vec<u8> glob_live(m.globals.size(), 0), str_live(m.strings.size(), 0);
    mark_live(img, m, glob_live, str_live);
    enum : u8 { Data, Ro, Relro };
    Vec<u8> ro_glob(m.globals.size(), 0);
    for (usize i = 0; i < m.globals.size(); ++i)
        if (m.globals[i].readonly && !m.globals[i].zero && !m.globals[i].tls)
            ro_glob[i] = img.pie && !m.globals[i].relocs.empty() ? Relro : Ro;
    for (i32 g : m.const_pool) ro_glob[g] = Ro;
    Vec<u8> ro, relro, data;
    {
        usize ro_bytes = 0, bytes = 64 + 64 + 64;
        for (usize i = 0; i < m.strings.size(); ++i)
            if (str_live[i]) ro_bytes += m.strings[i].size() + 1;
        for (usize i = 0; i < m.globals.size(); ++i)
            if (glob_live[i] && !(m.globals[i].zero && !m.globals[i].tls))
                (ro_glob[i] ? ro_bytes : bytes) +=
                    (m.globals[i].tls ? 2 * usize{m.globals[i].size} : m.globals[i].data.size()) + m.globals[i].align;
        ro.reserve(ro_bytes);
        data.reserve(bytes);
        prefault(data.data(), bytes);
    }
    Vec<u64> str_addr(m.strings.size(), 0), glob_addr(m.globals.size(), 0);
#if FTLC_CUDA
    StringView lent;
#endif
    UnorderedMap<StringView, u64> pooled;
    for (usize i = 0; i < m.strings.size(); ++i) {
        if (!str_live[i]) continue;
        auto [it, fresh] = pooled.emplace(StringView(m.strings[i]), ro_addr + ro.size());
        str_addr[i] = it->second;
        if (!fresh) continue;
        ro.insert(ro.end(), m.strings[i].begin(), m.strings[i].end());
        ro.push_back(0);
    }
    for (u8 part : {Ro, Relro, Data}) {
        if (part == Relro) {
#if FTLC_CUDA
            relro_off = (ro_off + ro.size() + lent.size() + 15) & ~usize(15);
            relro_addr = next_segment(ro_addr + ro.size() + lent.size(), relro_off);
#else
            relro_off = (ro_off + ro.size() + 15) & ~usize(15);
            relro_addr = next_segment(ro_addr + ro.size(), relro_off);
#endif
            if (!img.pie) continue;
        } else if (part == Data) {
            data_off = (relro_off + relro.size() + 15) & ~usize(15);
            data_addr = relro.empty() ? relro_addr : next_segment(relro_addr + relro.size(), data_off);
        }
        Vec<u8>& buf = part == Ro ? ro : part == Relro ? relro : data;
        u64 base = part == Ro ? ro_addr : part == Relro ? relro_addr : data_addr;
        for (usize i = 0; i < m.globals.size(); ++i) {
            auto& g = m.globals[i];
#if FTLC_CUDA
            if (g.zero || g.tls || !glob_live[i] || i32(i) == img.tcb || ro_glob[i] != part || !g.lent.empty() || g.last) continue;
#else
            if (g.zero || g.tls || !glob_live[i] || i32(i) == img.tcb || ro_glob[i] != part) continue;
#endif
            while ((base + buf.size()) % g.align) buf.push_back(0);
            glob_addr[i] = base + buf.size();
            buf.insert(buf.end(), g.data.begin(), g.data.end());
        }
#if FTLC_CUDA
        for (usize i = 0; part == Ro && i < m.globals.size(); ++i) {
            const auto& g = m.globals[i];
            if (g.lent.empty() || !glob_live[i] || g.last) continue;
            if (!lent.empty()) fatal("internal: two lent objects");
            while ((base + ro.size()) % g.align) ro.push_back(0);
            glob_addr[i] = base + ro.size(), lent = g.lent;
        }
#endif
    }
    auto align_data = [&](u32 al) {
        while ((data_addr + data.size()) % al) data.push_back(0);
    };
    auto image_at = [&](u64 addr) {
        return addr >= data_addr ? data.data() + (addr - data_addr)
             : addr >= relro_addr ? relro.data() + (addr - relro_addr) : ro.data() + (addr - ro_addr);
    };
    u32 tls_align = 64;
    for (usize i = 0; i < m.globals.size(); ++i)
        if (m.globals[i].tls && glob_live[i]) {
            if (m.globals[i].align > 4096)
                fatal("thread-local '%s' is aligned to %u bytes: ftlc supports at most 4096", m.globals[i].name.c_str(),
                      m.globals[i].align);
            tls_align = max(tls_align, m.globals[i].align);
        }
    align_data(tls_align);
    u64 tls_start = data_addr + data.size(), tls_init_start = 0;
    for (bool zero : {true, false})
        for (usize i = 0; i < m.globals.size(); ++i) {
            auto& g = m.globals[i];
            if (!g.tls || !glob_live[i] || g.zero != zero) continue;
            align_data(g.align);
            glob_addr[i] = data_addr + data.size();
            if (!zero && !tls_init_start) tls_init_start = glob_addr[i];
            if (g.zero) data.resize(data.size() + g.size, 0);
            else data.insert(data.end(), g.data.begin(), g.data.end());
        }
    align_data(tls_align);
    u64 tcb_addr = data_addr + data.size(), tls_size = tcb_addr - tls_start;
    u64 tls_init = tls_init_start ? tcb_addr - tls_init_start : 0;
    glob_addr[img.tcb] = tcb_addr;
    data.resize(data.size() + 64, 0);
    std::memcpy(data.data() + (tcb_addr - data_addr), &tcb_addr, 8);
    u64 tls_image = data_addr + data.size() - (tls_size - tls_init);
    data.resize(data.size() + tls_init, 0);
    GlibcBridge bridge;
    if (glibc_bridge) bridge.reserve(data, data_addr);
#if FTLC_CUDA
#else
    const bool syms = img.debug || img.symbols || debug_env().syms != nullptr;
#endif
    Relative relative;
    u64 relr_addr = 0, rela_addr = 0, dynamic_addr = 0;
    usize dynamic_size = 0;
    if (need.relocates()) {
        Vec<u64> at;
        for (usize i = 0; i < m.globals.size(); ++i) {
            const auto& g = m.globals[i];
            if (g.zero || !glob_live[i]) continue;
            for (auto& r : g.relocs) {
                at.push_back(glob_addr[i] + r.offset);
                if (g.tls) at.push_back(at.back() + tls_init + 64);
            }
            if (tls_info(g)) at.push_back(glob_addr[i]), at.push_back(glob_addr[i] + 16);
        }
        relative = encode_relative(std::move(at));
        align_data(8);
        relr_addr = data_addr + data.size(), rela_addr = relr_addr + 8 * relative.relr.size();
#if FTLC_CUDA
        dynamic_addr = rela_addr + 24 * relative.rela.size() + 48;
#else
        dynamic_addr = rela_addr + 24 * relative.rela.size() + (syms ? 48 : 40);
#endif
        dynamic_size = 16 * (relative.rela.empty() ? 11 : 14);
        data.resize(data.size() + (dynamic_addr + dynamic_size - relr_addr), 0);
    }
    usize bss = data.size();
    for (int big = 0; big < 2; ++big)
        for (usize i = 0; i < m.globals.size(); ++i) {
            auto& g = m.globals[i];
            if (!g.zero || g.tls || !glob_live[i] || (g.size >= (1u << 20)) != (big == 1)) continue;
            bss = (data_addr + bss + g.align - 1) / g.align * g.align - data_addr;
            glob_addr[i] = data_addr + bss;
            bss += g.size;
        }
#if FTLC_CUDA
    const u64 last_addr = (data_addr + max<usize>(bss, 1) + segment_align - 1) & ~(segment_align - 1);
    if (last) glob_addr[static_cast<usize>(last - m.globals.data())] = last_addr;
#endif
    for (usize i = 0; i < m.globals.size(); ++i) {
        const auto& g = m.globals[i];
        if (g.zero || !glob_live[i]) continue;
        for (auto& r : g.relocs) {
            u64 v = (r.global_index >= 0 ? glob_addr[r.global_index] : str_addr[r.string_index])
                + u64(r.addend);
            std::memcpy(image_at(glob_addr[i]) + r.offset, &v, 8);
        }
    }
    if (tls_init)
        std::memcpy(data.data() + (tcb_addr + 64 - data_addr), data.data() + (tcb_addr - tls_init - data_addr), tls_init);
    for (usize i = 0; i < m.globals.size(); ++i)
        if (glob_live[i] && !m.globals[i].zero && tls_info(m.globals[i])) {
            u64 info[5] = {tls_image, tls_size, tcb_addr, tls_align, tls_init};
            std::memcpy(image_at(glob_addr[i]), info, 40);
            break;
        }
    if (glibc_bridge) bridge.fill(data, data_addr, m, glob_addr, glob_live);
    if (need.relocates()) {
        auto put = [&, to = image_at(relr_addr)](auto... v) mutable { ((std::memcpy(to, &v, 8), to += 8), ...); };
        for (u64 v : relative.relr) put(v);
        for (u64 at : relative.rela) {
            u64 v;
            std::memcpy(&v, image_at(at), 8);
            put(at, u64{arch_info.arch == Arch::A64 ? 1027u : 8u}, v);
        }
        u64 no_symbols = rela_addr + 24 * relative.rela.size();
        put(u64{1} << 32 | 1, u64{0}, u64{0}, u64{0}, u64{0});
#if FTLC_CUDA
        put(u64{0});
#else
        if (syms) put(u64{0});
#endif
        constexpr u64 dt_hash = 4, dt_strtab = 5, dt_symtab = 6, dt_strsz = 10, dt_syment = 11;
#if FTLC_CUDA
        put(dt_hash, no_symbols, dt_symtab, no_symbols + 16, dt_syment, u64{24}, dt_strtab, dynamic_addr - 8, dt_strsz, u64{1});
#else
        put(dt_hash, no_symbols, dt_symtab, no_symbols + 16, dt_syment, u64{24}, dt_strtab, syms ? dynamic_addr - 8 : no_symbols + 16, dt_strsz, u64{1});
#endif
        constexpr u64 dt_rela = 7, dt_flags = 30, dt_relrsz = 35, dt_relr = 36, dt_relrent = 37, dt_flags_1 = 0x6ffffffb;
        put(dt_relr, relr_addr, dt_relrsz, u64{8 * relative.relr.size()}, dt_relrent, u64{8});
        if (!relative.rela.empty()) put(dt_rela, rela_addr, dt_rela + 1, u64{24 * relative.rela.size()}, dt_rela + 2, u64{24});
        put(dt_flags, u64{8}, dt_flags_1, u64{0x08000001}, u64{0}, u64{0});
    }
    static_assert(std::endian::native == std::endian::little, "patch32 stores the word's host bytes");
    auto patch32 = [&](u32 at, u32 v) { std::memcpy(img.code + at, &v, 4); };
    auto patch_or = [&](u32 at, u32 bits) {
        u32 w;
        std::memcpy(&w, img.code + at, 4);
        w |= bits;
        std::memcpy(img.code + at, &w, 4);
    };
    auto patch_i32 = [&](u32 at, i64 v, const char* what) {
        if (v != i32(v)) fatal("{} too large for 32-bit addressing", what);
        patch32(at, u32(v));
    };
    const u64 tp = glibc_bridge ? GlibcBridge::thread_pointer(tls_start, tls_align, tcb_addr) : tcb_addr;
    for (const Reloc& r : img.relocs) {
        switch (r.kind) {
            case RelocKind::A64Call26: {
                if (r.func->text_pos < 0 && r.func->undefined) break;
                if (r.func->text_pos < 0) fatal("internal: call to unemitted function '{}'", r.func->name);
                i64 off = r.func->text_pos - i64(r.at);
                if (off >= (i64{1} << 27) || off < -(i64{1} << 27)) fatal("text too large for a64 branches");
                patch_or(r.at, u32(off >> 2) & 0x3FFFFFF);
                break;
            }
            case RelocKind::A64MovAbs32:
            case RelocKind::A64MovTpOff32: {
                u64 addr = (r.is_string ? str_addr[r.index] : glob_addr[r.index]) + u64(r.addend);
                if (r.kind == RelocKind::A64MovTpOff32 && i64(addr - tp) != i32(addr - tp))
                    fatal("thread-local data too large for 32-bit addressing");
                u32 v = r.kind == RelocKind::A64MovTpOff32 ? u32(addr - tp) : u32(addr);
                if (r.kind == RelocKind::A64MovAbs32 && addr > 0xffffffff) fatal("data segment too large for absolute addressing");
                patch_or(r.at, (v & 0xFFFF) << 5);
                patch_or(r.at + 4, (v >> 16) << 5);
                break;
            }
            case RelocKind::A64Adr21:
            case RelocKind::A64Literal19: {
                i64 off = i64((r.is_string ? str_addr[r.index] : glob_addr[r.index]) + u64(r.addend)) - i64(image_base + text_off + r.at);
                if (off >= (i64{1} << 20) || off < -(i64{1} << 20)) fatal("internal: data too far for adr");
                if (r.kind == RelocKind::A64Literal19 && (off & 3)) fatal("internal: a misaligned literal");
                patch_or(r.at, u32(off & 3) << 29 | (u32(off >> 2) & 0x7FFFF) << 5);
                break;
            }
            case RelocKind::A64TpSub12: {
                u64 below = tp - glob_addr[r.index];
                u32 w, before;
                std::memcpy(&w, img.code + r.at, 4);
                std::memcpy(&before, img.code + r.at - 4, 4);
                bool high = w >> 22 & 1;
                if (below >> (high || before >> 22 == 0xD1400000u >> 22 ? 24 : 12)) fatal("internal: thread-local data out of range");
                if (u32 nop = 0xD503201Fu; high && below < 4096) std::memcpy(img.code + r.at, &nop, 4);
                else patch_or(r.at, u32(high ? below >> 12 : below & 0xFFF) << 10);
                break;
            }
            case RelocKind::A64AdrPage21:
            case RelocKind::A64Lo12: {
                if constexpr (arch_info.arch != Arch::A64) break;
                u64 addr = (r.is_string ? str_addr[r.index] : glob_addr[r.index]) + u64(r.addend);
                if (r.kind == RelocKind::A64AdrPage21) {
                    i64 pages = i64(addr >> 12) - i64((image_base + text_off + r.at) >> 12);
                    if (pages >= i64{1} << 20 || pages < -(i64{1} << 20)) fatal("data segment too far for adrp");
                    patch_or(r.at, u32(pages & 3) << 29 | (u32(pages >> 2) & 0x7FFFF) << 5);
                    break;
                }
                u32 w;
                std::memcpy(&w, img.code + r.at, 4);
                u32 scale = a64_lo12_scale(w);
                if (addr & ((1u << scale) - 1)) fatal("internal: a misaligned low-12 relocation");
                patch_or(r.at, u32((addr & 0xFFF) >> scale) << 10);
                break;
            }
            case RelocKind::CallRel32: {
                if (r.func->text_pos < 0 && r.func->undefined) break;
                if (r.func->text_pos < 0) fatal("internal: call to unemitted function '{}'", r.func->name);
                patch_i32(r.at, r.func->text_pos - i64(r.at + 4), "text");
                break;
            }
            case RelocKind::CallRel32Off:
                patch_i32(r.at, r.func->text_pos + r.addend - i64(r.at + 4), "text");
                break;
            case RelocKind::ImageOff32:
                patch_i32(r.at, i64((r.is_string ? str_addr[r.index] : glob_addr[r.index]) + u64(r.addend) - image_base),
                          "static data");
                break;
            case RelocKind::FuncTable64: {
                if (r.func->text_pos < 0) fatal("internal: table entry of unemitted function '{}'", r.func->name);
                i64 v = r.func->text_pos - r.addend;
                std::memcpy(img.code + r.at, &v, 8);
                break;
            }
            case RelocKind::TableRel32:
                patch_i32(r.at, r.func->table_pos - i64(r.at + 4), "text");
                break;
            case RelocKind::ImageMark: {
                u64 rela_end = rela_addr + 24 * relative.rela.size();
                u64 relro_start = arch_info.arch == Arch::A64 ? relro_addr : relro_addr & ~(page - 1);
                u64 to[] = {0, relr_addr, rela_addr, rela_addr, rela_end, relro_start, relro_addr + relro.size()};
                if constexpr (arch_info.arch == Arch::A64) {
                    i64 pages = i64(to[r.index] >> 12) - i64((text_off + r.at) >> 12);
                    patch_or(r.at, u32(pages & 3) << 29 | (u32(pages >> 2) & 0x7FFFF) << 5);
                    patch_or(r.at + 4, u32(to[r.index] & 0xFFF) << 10);
                } else {
                    patch_i32(r.at, i64(to[r.index]) - i64(text_off + r.at + 4), "image");
                }
                break;
            }
            case RelocKind::FuncAbs32:
            case RelocKind::TableAbs32: {
                i64 pos = r.kind == RelocKind::FuncAbs32 ? r.func->text_pos : r.func->table_pos;
                if (pos < 0) fatal("internal: table entry of unemitted function '{}'", r.func->name);
                patch_i32(r.at, i64(image_base + text_off + u64(pos)), "text");
                break;
            }
            case RelocKind::Abs32Code:
                if (img.pie)
                    fatal("an asm block uses the absolute address of a label, which -pie does not allow: make it rip-relative or "
                          "link with -no-pie");
                patch_i32(r.at, i64(image_base + text_off + u64(r.addend)), "text");
                break;
            case RelocKind::TpOff32:
            case RelocKind::Rel32:
            case RelocKind::Abs32: {
                u64 addr = (r.is_string ? str_addr[r.index] : glob_addr[r.index]) + u64(r.addend);
                if (r.kind == RelocKind::Rel32) {
                    i64 rel = i64(addr - (image_base + text_off + r.at + 4));
                    if (rel != i32(rel))
                        fatal("static data too large: an object lies more than 2 GiB from the code (rip-relative "
                              "addressing of the small code model)");
                    patch32(r.at, u32(rel));
                    break;
                }
                if (r.kind == RelocKind::TpOff32) {
                    patch_i32(r.at, i64(addr - tcb_addr), "thread-local data");
                    break;
                }
                if (addr > 0x7fffffff) fatal("data segment too large for absolute addressing");
                patch32(r.at, u32(addr));
                break;
            }
        }
    }
#if defined(FTL_OS_WINDOWS)
    Vec<Pair<const char*, String>> debug;
    if (img.debug) debug = dwarf_sections(img, image_base + text_off, m, glob_addr);
    auto view = [](const void* p, usize n) { return StringView(static_cast<const char*>(p), n); };
    write_pe(path, img, m, image_base,
                    {{".text", image_base + text_off, view(img.code, img.code_size), img.code_size, 0x60000020},
                     {".rdata", ro_addr, view(ro.data(), ro.size()), ro.size(), 0x40000040},
                     {".data", data_addr, view(data.data(), data.size()), max<usize>(bss, 1), 0xC0000040}},
                    glob_addr, debug);
#else
#if FTLC_CUDA
    const usize ro_size = ro.size() + lent.size();
#endif
    Vec<u8> out(text_off, 0), tail;
    auto put = [&](usize at, auto... v) { ((std::memcpy(&out[at], &v, sizeof v), at += sizeof v), ...); };
    const u8 ident[16] = {0x7f, 'E', 'L', 'F', 2, 1, 1, 0};
    std::memcpy(out.data(), ident, 16);
    put(16, u16(img.pie ? 3 : 2), u16{arch_info.elf_machine}, u32{1}, u64{image_base + text_off + img.entry}, u64{64});
    put(52, u16{64}, u16{56}, headers);
    constexpr u32 pt_load = 1, pt_dynamic = 2, pt_phdr = 6, pt_gnu_stack = 0x6474e551, pt_gnu_relro = 0x6474e552,
                  pf_x = 1, pf_w = 2, pf_r = 4;
    usize ph = 64;
    auto segment = [&](u32 type, u32 flags, u64 off, u64 addr, u64 file_size, u64 mem_size, u64 align) {
        put(ph, type, flags, off, addr, addr, file_size, mem_size, align);
        ph += 56;
    };
    if (glibc_bridge) bridge.segments(segment, data_off - data_addr, tls_start, tls_size, tls_align);
    if (img.pie) segment(pt_phdr, pf_r, 64, 64, headers * 56, headers * 56, 8);
    segment(pt_load, pf_r | pf_x, 0, image_base, text_end, text_end, segment_align);
#if FTLC_CUDA
    segment(pt_load, pf_r, ro_off, ro_addr, ro_size, ro_size, segment_align);
#else
    segment(pt_load, pf_r, ro_off, ro_addr, ro.size(), ro.size(), segment_align);
#endif
    if (!relro.empty()) segment(pt_load, pf_r | pf_w, relro_off, relro_addr, relro.size(), relro.size(), segment_align);
    segment(pt_load, pf_r | pf_w, data_off, data_addr, data.size(), max<usize>(bss, 1), segment_align);
    if (dynamic_size)
        segment(pt_dynamic, pf_r | pf_w, data_off + (dynamic_addr - data_addr), dynamic_addr, dynamic_size, dynamic_size, 8);
    if (!relro.empty()) segment(pt_gnu_relro, pf_r, relro_off, relro_addr, relro.size(), relro.size(), 1);
#if FTLC_CUDA
    const usize last_header = ph;
    if (last) ph += 56;
#endif
    segment(pt_gnu_stack, pf_r | pf_w, 0, 0, 0, 0, 16);
#if FTLC_CUDA
    append_symbols(out, tail, data_off + data.size(), img, m,
                   {image_base, text_off, data_off, data.size(), max<usize>(bss, data.size()), data_addr, ro_off,
                    ro_size, ro_addr, relro_off, relro.size(), relro_addr, dynamic_size, &glob_addr, &glob_live, last_addr, last ? last->lent.size() : 0, segment_align},
                   img.debug || img.symbols || debug_env().syms != nullptr);
#else
    if (syms)
        append_symbols(out, tail, data_off + data.size(), img, m,
                       {image_base, text_off, data_off, data.size(), max<usize>(bss, data.size()), data_addr, ro_off,
                        ro.size(), ro_addr, relro_off, relro.size(), relro_addr, dynamic_size, &glob_addr, &glob_live});
#endif
    const u8 pad[16] = {};
    auto bytes = [](const void* p, usize n) { return StringView(static_cast<const char*>(p), n); };
#if FTLC_CUDA
    const usize cpu_end = data_off + data.size() + tail.size(), last_off = last ? last_offset(cpu_end, segment_align) : cpu_end;
    if (last) ph = last_header, segment(pt_load, pf_r, last_off, last_addr, last->lent.size(), last->lent.size(), segment_align);
    tail.resize(tail.size() + last_off - cpu_end, 0);
    const StringView cpu[] = {bytes(out.data(), out.size()), bytes(img.code, img.code_size), bytes(pad, ro_off - text_end), bytes(ro.data(), ro.size()), lent,
                              bytes(pad, relro_off - ro_off - ro_size), bytes(relro.data(), relro.size()), bytes(pad, data_off - relro_off - relro.size()),
                              bytes(data.data(), data.size()), bytes(tail.data(), tail.size())};
    const bool exchangeable = last && m.key != Hash128{};
    const Trailer trailer = exchangeable ? make_trailer(m.key, cpu, last_off) : Trailer{};
    write_output_file(path, {cpu[0], cpu[1], cpu[2], cpu[3], cpu[4], cpu[5], cpu[6], cpu[7], cpu[8], cpu[9], last ? last->lent : StringView(),
                             exchangeable ? bytes(&trailer, sizeof trailer) : StringView()}, true);
#else
    write_output_file(path,
                      {bytes(out.data(), out.size()), bytes(img.code, img.code_size), bytes(pad, ro_off - text_end),
                       bytes(ro.data(), ro.size()), bytes(pad, relro_off - ro_off - ro.size()),
                       bytes(relro.data(), relro.size()), bytes(pad, data_off - relro_off - relro.size()),
                       bytes(data.data(), data.size()), bytes(tail.data(), tail.size())},
                      true);
#endif
#endif
}

String object_file(const String& payload) {
    const char shstr[] = "\0.ftlc.tu\0.shstrtab";
    u64 data = 64, strtab = data + payload.size(), shoff = (strtab + sizeof shstr + 7) & ~u64{7};
    String out;
    out.reserve(shoff + 3 * 64);
    auto put = [&](auto... v) { (put_le(out, v), ...); };
    out +=
        "\x7f"
        "ELF";
    out += '\x02', out += '\x01', out += '\x01', out += '\0';
    out.append(8, '\0');
    put(u16{1}, u16{arch_info.elf_machine}, u32{1}, u64{0}, u64{0}, shoff, u32{0});
    put(u16{64}, u16{0}, u16{0}, u16{64}, u16{3}, u16{2});
    out += payload;
    out.append(shstr, sizeof shstr);
    out.append(shoff - out.size(), '\0');
    auto section = [&](u32 name, u32 type, u64 off, u64 size) {
        put(name, type, u64{0}, u64{0}, off, size, u32{0}, u32{0}, u64{1}, u64{0});
    };
    out.append(64, '\0');
    section(1, 1, data, payload.size());
    section(10, 3, strtab, sizeof shstr);
    return out;
}

StringView object_unit_section(StringView o) {
    if (o.size() < 64
        || !o.starts_with("\x7f"
                          "ELF")
        || get_le<u16>(o, 16) != 1)
        return {};
    u64 shoff = get_le<u64>(o, 40);
    u16 shnum = get_le<u16>(o, 60), shstrndx = get_le<u16>(o, 62);
    if (shoff > o.size() || u64{shnum} * 64 > o.size() - shoff || shstrndx >= shnum) return {};
    auto sh = [&](u32 k, u32 field) { return shoff + u64{k} * 64 + field; };
    u64 str_off = get_le<u64>(o, sh(shstrndx, 24));
    for (u32 k = 1; k < shnum; ++k) {
        u64 name = str_off + get_le<u32>(o, sh(k, 0)), off = get_le<u64>(o, sh(k, 24)),
            size = get_le<u64>(o, sh(k, 32));
        if (name < o.size() && o.substr(name).starts_with(StringView(".ftlc.tu\0", 9)) && off <= o.size()
            && size <= o.size() - off)
            return o.substr(off, size);
    }
    return {};
}

}
