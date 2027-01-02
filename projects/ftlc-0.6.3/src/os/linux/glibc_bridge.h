// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

struct GlibcBridge {
    static constexpr bool a64 = arch_info.arch == Arch::A64;
    static constexpr StringView loader = a64 ? "/lib/ld-linux-aarch64.so.1" : "/lib64/ld-linux-x86-64.so.2";
    static constexpr u64 abs64_reloc = a64 ? 257 : 1;
    static constexpr char names[] = "\0libc.so.6\0libdl.so.2\0libpthread.so.0\0dlsym";
    static constexpr usize entries = 13;

    u64 addr = 0;
    usize strtab = 0, symtab = 0, rela = 0, dynamic = 0;

    void reserve(Vec<u8>& data, u64 data_addr) {
        while ((data_addr + data.size()) % 16) data.push_back(0);
        addr = data_addr + data.size();
        strtab = loader.size() + 1;
        symtab = (strtab + sizeof names + 7) & ~usize{7};
        rela = symtab + 2 * 24;
        dynamic = rela + 24;
        data.resize(data.size() + dynamic + entries * 16, 0);
    }

    void fill(
        Vec<u8>& data, u64 data_addr, const IR::Module& m, const Vec<u64>& glob_addr, const Vec<u8>& glob_live
    ) const {
        enum : u64 {
            Needed = 1, Strtab = 5, Symtab = 6, Rela = 7, RelaSz = 8, RelaEnt = 9, StrSz = 10, SymEnt = 11, Debug = 21,
            BindNow = 24
        };
        u8* base = data.data() + (addr - data_addr);
        auto put = [&](usize at, auto... v) { ((std::memcpy(base + at, &v, sizeof v), at += sizeof v), ...); };
        auto name = [](StringView n) { return u64(StringView(names, sizeof names).find(n)); };
        std::memcpy(base, loader.data(), loader.size());
        std::memcpy(base + strtab, names, sizeof names);
        put(symtab + 24, u32(name("dlsym")), u8{0x12}, u8{0}, u16{0}, u64{0}, u64{0});
        u64 slot = 0;
        for (usize i = 0; i < m.globals.size(); ++i)
            if (glob_live[i] && m.globals[i].name == "__ftl_glibc_bridge_dlsym") slot = glob_addr[i];
        if (slot) put(rela, slot, u64{1} << 32 | abs64_reloc, u64{0});
        put(dynamic, u64{Needed}, name("libc.so"), u64{Needed}, name("libdl"), u64{Needed}, name("libpthread"),
            u64{Strtab}, addr + strtab, u64{Symtab}, addr + symtab, u64{Rela}, addr + rela, u64{RelaSz},
            u64{slot ? 24u : 0u}, u64{RelaEnt}, u64{24}, u64{StrSz}, u64{sizeof names}, u64{SymEnt}, u64{24},
            u64{BindNow}, u64{0}, u64{Debug}, u64{0});
    }

    static u64 thread_pointer(u64 tls_start, u64 tls_align, u64 tcb_addr) {
        return a64 ? tls_start - ((16 + tls_align - 1) & ~(tls_align - 1)) : tcb_addr;
    }

    template <class Segment>
    void segments(Segment&& segment, u64 file_delta, u64 tls_start, u64 tls_size, u64 tls_align) const {
        constexpr u32 pt_dynamic = 2, pt_interp = 3, pt_tls = 7, pf_w = 2, pf_r = 4;
        segment(pt_interp, pf_r, addr + file_delta, addr, loader.size() + 1, loader.size() + 1, 1);
        segment(pt_dynamic, pf_r | pf_w, addr + dynamic + file_delta, addr + dynamic, entries * 16, entries * 16, 8);
        segment(pt_tls, pf_r, tls_start + file_delta, tls_start, tls_size, tls_size, tls_align);
    }
};
