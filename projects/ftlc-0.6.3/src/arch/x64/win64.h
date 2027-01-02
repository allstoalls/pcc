// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

static bool is_fp(Ty t) { return t == Ty::F64 || t == Ty::F32; }

template <class Args>
usize host_call(Asm& a, const Args& args, Ty ret, bool is_bool, bool import = false) {
    i32 n = i32(std::size(args)), room = (max(n, 4) * 8 + 15) & ~15, stack = 16;
    a.push(RBP);
    a.mov_rr(RBP, RSP, true);
    a.alu_ri(Alu::Sub, RSP, room, true);
    a.alu_ri(Alu::And, RSP, -16, true);
    int gi = import ? 0 : 1, fi = 0;
    if (!import) a.mov_rr(RAX, RDI, true);
    for (i32 k = 0; k < n; ++k) {
        bool fp = is_fp(args[k]);
        Reg r = next_arg_reg(fp, gi, fi);
        Mem slot{RSP, NoReg, 1, 8 * k};
        if (r == NoReg) a.mov_rm(R10, Mem{RBP, NoReg, 1, stack}, true), stack += 8, r = R10, fp = false;
        if (fp) a.movsd_mr(slot, r);
        else a.mov_mr(slot, r, 8);
    }
    static constexpr Reg regs[] = {RCX, RDX, R8, R9};
    for (i32 k = 0; k < min(n, 4); ++k) {
        Mem slot{RSP, NoReg, 1, 8 * k};
        if (is_fp(args[k])) a.movsd_rm(static_cast<Reg>(XMM0 + k), slot);
        a.mov_rm(regs[k], slot, true);
    }
    a.byte(0xFF), a.byte(import ? 0x15 : 0xD0);
    usize at = import ? a.pos() : 0;
    if (import) a.u32le(0);
    if (is_bool || ret == Ty::I8 || ret == Ty::I16) a.byte(0x0F), a.byte(ret == Ty::I16 ? 0xB7 : 0xB6), a.byte(0xC0);
    else if (ret == Ty::I32) a.byte(0x89), a.byte(0xC0);
    a.byte(0xC9), a.byte(0xC3);
    return at;
}

template <class Params, class Call>
void host_callback(
    Asm& a, const Params& params, Function* target, Function* next, Function* attach, bool fault, Call&& call
) {
    i32 n = i32(std::size(params)), room = (n * 8 + 15) & ~15, xmm = room + 128;
    auto home = [](i32 k) { return Mem{RBP, NoReg, 1, 16 + 8 * k}; };
    auto parks = [&](bool save) {
        for (i32 k = 0; fault && k < 16; ++k) {
            Mem kept{RSP, NoReg, 1, room + 8 * k};
            a.mov_rm(RCX, save ? teb_slot(teb_parks + k) : kept, true);
            a.mov_mr(save ? kept : teb_slot(teb_parks + k), RCX, 8);
        }
    };
    a.push(RBP);
    a.mov_rr(RBP, RSP, true);
    a.push(RDI), a.push(RSI);
    a.alu_ri(Alu::Sub, RSP, xmm + 160, true);
    a.alu_ri(Alu::And, RSP, -16, true);
    for (i32 k = 0; k < 10; ++k) a.movups_mr(Mem{RSP, NoReg, 1, xmm + 16 * k}, static_cast<Reg>(XMM6 + k));
    static constexpr Reg regs[] = {RCX, RDX, R8, R9};
    for (i32 k = 0; k < min(n, 4); ++k)
        if (is_fp(params[k])) a.movsd_mr(home(k), static_cast<Reg>(XMM0 + k));
        else a.mov_mr(home(k), regs[k], 8);
    parks(true);
    if (attach) {
        a.alu_mi(Alu::Cmp, teb_slot(teb_tcb), 0, true);
        a.byte(0x75), a.byte(0x05);
        call(attach);
    }
    for (Function* f : {target, next}) {
        if (!f) continue;
        int gi = 0, fi = 0;
        i32 stack = 0;
        for (i32 k = 0; k < n; ++k) {
            Ty t = params[k];
            Reg r = next_arg_reg(is_fp(t), gi, fi);
            if (r != NoReg && is_fp(t)) a.movsd_rm(r, home(k));
            else if (r != NoReg) a.mov_rm(r, home(k), t != Ty::I32);
            else a.mov_rm(RAX, home(k), true), a.mov_mr(Mem{RSP, NoReg, 1, stack}, RAX, 8), stack += 8;
        }
        call(f);
    }
    parks(false);
    for (i32 k = 0; k < 10; ++k) a.movups_rm(static_cast<Reg>(XMM6 + k), Mem{RSP, NoReg, 1, xmm + 16 * k});
    a.mov_rm(RDI, Mem{RBP, NoReg, 1, -8}, true);
    a.mov_rm(RSI, Mem{RBP, NoReg, 1, -16}, true);
    a.byte(0xC9), a.byte(0xC3);
}

void interrupted(Asm& a, bool avx) {
    static constexpr Reg regs[] = {RAX, RCX, RDX, RBX, RSI, RDI, R8, R9, R10, R11, R12, R13, R14, R15, RBP};
    auto each_vector = [&](bool save) {
        for (int k = 0; k < 16; ++k) {
            Mem slot{RSP, NoReg, 1, 32 + 32 * k};
            Reg x = static_cast<Reg>(XMM0 + k);
            if (avx) a.vex_rm(1, 0, save ? 0x11 : 0x10, x, 0, slot, true);
            else save ? a.movups_mr(slot, x) : a.movups_rm(x, slot);
        }
    };
    a.byte(0x9C);
    for (Reg r : regs) a.push(r);
    a.mov_rr(RBP, RSP, true);
    a.alu_ri(Alu::Sub, RSP, 32 + 32 * 16 + 112, true);
    a.alu_ri(Alu::And, RSP, -32, true);
    each_vector(true);
    for (u8 b : {0xDD, 0xB4, 0x24}) a.byte(b);
    a.u32le(32 + 32 * 16);
    a.byte(0xFC);
    usize over = a.call();
    for (u8 b : {0xDD, 0xA4, 0x24}) a.byte(b);
    a.u32le(32 + 32 * 16);
    each_vector(false);
    a.mov_rr(RSP, RBP, true);
    for (usize k = std::size(regs); k-- > 0;) a.pop(regs[k]);
    a.byte(0x9D), a.byte(0xC3);
    a.patch32(over, u32(a.pos() - over - 4));
}

void host_entries(const Module& m, FuncCode& out, bool avx) {
    static constexpr const char* names[] = {
        "__ftl_host_fault", "__ftl_host_thread", "__ftl_host_console", "__ftl_host_timer", "__ftl_host_interrupt"
    };
    static constexpr Ty param[] = {Ty::I64};
    usize lea[5];
    for (int k = 0; k < 5; ++k) {
        for (u8 b : {u8{0x83}, u8{0xFF}, u8(k), u8{0x75}, u8{0x08}, u8{0x48}, u8{0x8D}, u8{0x05}})
            out.a.byte(b);
        lea[k] = out.a.pos();
        out.a.u32le(0), out.a.byte(0xC3);
    }
    out.a.ud2();
    for (int k = 0; k < 5; ++k) {
        Function* f = find_function(m, names[k]);
        if (!f && (k == 1 || k == 4)) continue;
        if (!f) fatal("internal: x64: the optimizer dropped {}", names[k]);
        out.a.patch32(lea[k], u32(out.a.pos() - lea[k] - 4));
        if (k == 4) interrupted(out.a, avx);
        host_callback(
            out.a, param, f, k == 1 ? find_function(m, "__ftl_thread_main") : nullptr,
            k == 2 || k == 3 ? find_function(m, "__ftl_host_attach") : nullptr, k == 0 || k == 4,
            [&](Function* g) { out.calls.push_back({out.a.call(), g}); }
        );
    }
}

void append_host_thunks(Image& img, IR::Module& m) {
    UnorderedMap<String, usize> libraries;
    auto add = [&](const String& dll) {
        auto [it, fresh] = libraries.emplace(dll, img.link.imports.size());
        if (fresh) img.link.imports.push_back({dll, -1, {}});
        return it->second;
    };
    usize n = img.link.relocs.size();
    for (usize k = 0; k < n; ++k) {
        Function* f = img.link.relocs[k].func;
        RelocKind kind = img.link.relocs[k].kind;
        if ((kind != RelocKind::CallRel32 && kind != RelocKind::CallRel32Off) || !f->undefined || f->text_pos >= 0) continue;
        String dll, name;
        if (auto it = m.host_imports.find(f); it != m.host_imports.end())
            dll = it->second.first, name = it->second.second;
        else
            for (const HostPrefix& p : target_host_prefixes)
                if (f->name.starts_with(p.prefix)) dll = String(p.module), name = f->name.substr(p.prefix.size());
        if (dll.empty()) continue;
        while (img.a.pos() % 16) img.a.byte(0xCC);
        f->text_pos = i64(img.a.pos());
        Span<const Ty> args(f->params.data(), f->params.size());
        if (dll == "*") {
            if (args.empty()) fatal("'{}': import_module(\"*\") needs the address to call as its first parameter", f->name);
            host_call(img.a, args.subspan(1), f->ret_ty, f->ret_bool);
            continue;
        }
        if (dll == "env") dll = String(target_host_prefixes[0].module);
        ImportLibrary& lib = img.link.imports[add(dll)];
        usize at = host_call(img.a, args, f->ret_ty, f->ret_bool, true), slot = lib.names.size();
        lib.names.push_back(name);
        img.link.relocs.push_back(
            {static_cast<u32>(at), RelocKind::Rel32, false, -2 - i32(add(dll)), i64(8 * slot)
            }
        );
    }
    for (ImportLibrary& lib : img.link.imports) {
        IR::Global g;
        g.name = "__ftl_imports", g.size = u32(8 * (lib.names.size() + 1)), g.align = 8, g.zero = false;
        g.data.assign(g.size, 0);
        lib.table = i32(m.globals.size());
        m.globals.push_back(std::move(g));
    }
    for (Reloc& r : img.link.relocs)
        if (r.kind == RelocKind::Rel32 && r.index <= -2 && !r.is_string)
            r.index = img.link.imports[-2 - r.index].table;
    Function* attach = find_function(m, "__ftl_host_attach");
    for (const auto& [f, name] : m.host_exports) {
        while (img.a.pos() % 16) img.a.byte(0xCC);
        img.link.exports.push_back({name, u32(img.a.pos())});
        host_callback(img.a, f->params, f, nullptr, attach, false, [&](Function* g) {
            img.add_call(img.a.call(), g);
        });
    }
}
