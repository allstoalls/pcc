// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <sys/wait.h>

namespace Ftl::Ptx {

using namespace Backend;

struct KnownKernel {
    Hash128 key;
    String tag;
    Vec<Function*> funcs;
    Ordinals<i32> globals, strings;
};
static u64 known_name(const Function& f) { return Hasher().add("ptx ").add(f.kernel->name).finish().lo; }

static bool known_key(const Module& m, Function& kernel, StringView settings, KnownKernel& k) {
    KeyWords h;
    Ordinals<Function*> reached;
    reached.ordinal(&kernel);
    for (const KernelParam& p : kernel.kernel->params) {
        key_u64(h, u64(p.size) | u64(p.align) << 32);
        key_u64(h, u64(u8(p.mem)) | u64(p.pointer) << 8 | u64(p.by_ref) << 9 | u64(p.grid_constant) << 10
            | u64(p.sign) << 11);
        key_bytes(h, p.pointers);
    }
    h.field(kernel.kernel->name);
    for (usize n = 0; n < reached.size(); ++n) {
        Function& f = *reached.list[n];
        if (f.dispatch_arg >= 0 || !f.fnptr_table.empty() || (n && f.kernel)) return false;
        key_callee_facts(h, f);
        key_u64(h, u64(f.align) | u64(f.constant_p) << 32 | u64(f.may_rem) << 33);
        h.field(f.ptx ? StringView(f.ptx) : StringView());
        if (f.blocks.empty()) continue;
        CodeRefs refs;
        const Hash128 code = code_key(f, m, {}, {}, refs, true);
        key_u64(h, code.lo), key_u64(h, code.hi);
        for (Function* c : refs.callees.list) key_u64(h, u64(reached.ordinal(c)));
        for (i32 g : refs.globals.list) key_u64(h, u64(k.globals.ordinal(g)));
        for (i32 s : refs.strings.list) key_u64(h, u64(k.strings.ordinal(s)));
        k.funcs.push_back(&f);
    }
    for (usize n = 0; n < k.globals.size(); ++n) {
        const Global& g = m.globals[usize(k.globals.list[n])];
        if (!g.device_name.empty() || g.external || !g.lent.empty()) return false;
        h.field(unnumbered(g.name)), key_bytes(h, g.data);
        key_u64(h, u64(g.size) | u64(g.align) << 32);
        key_u64(h, u64(g.zero) | u64(g.readonly) << 1 | u64(u8(g.space)) << 8);
        for (const Global::Reloc& r : g.relocs) {
            key_u64(h, r.offset), key_u64(h, u64(r.addend));
            if (r.global_index >= 0) key_u64(h, u64(k.globals.ordinal(r.global_index)));
            else key_u64(h, ~u64(k.strings.ordinal(r.string_index))), key_string(h, m, r.string_index);
        }
    }
    const Hash128 code = Hasher().add(StringView(reinterpret_cast<const char*>(h.w.data()), h.w.size() * 8)).finish();
    k.key = Hasher().add_u64(code.lo).add_u64(code.hi).add(settings).finish();
    k.tag = "$" + code.hex().substr(0, 12);
    return true;
}

static String known_settings(const Function& f, int level) {
    return std::format("{} {} {:d}{:d}{:d}{:d}{:d} {} {}", Cuda::target_name(), level, f.rules.fast_math, f.rules.ftz,
        f.rules.contract, signed_wrap, rounding_math, f.kernel->max_registers, sanitize.checks);
}

static void cut_down(Module& m, const KnownKernel& k) {
    m.funcs = k.funcs;
    for (const Function* f : m.funcs)
        for (Inst* i : insts_of(*f))
            if (i->op == Op::GlobalAddr || (i->op == Op::VConst && i->imm >= 0)) i->imm = k.globals.find(i32(i->imm));
            else if (i->op == Op::StrAddr) i->imm = k.strings.find(i32(i->imm));
    Vec<Global> globals;
    for (i32 g : k.globals.list) {
        Global& to = globals.emplace_back(m.globals[usize(g)]);
        for (Global::Reloc& r : to.relocs)
            if (r.global_index >= 0) r.global_index = k.globals.find(r.global_index);
            else r.string_index = k.strings.find(r.string_index);
    }
    Vec<String> strings;
    for (i32 s : k.strings.list) strings.push_back(m.strings[usize(s)]);
    m.globals = std::move(globals), m.strings = std::move(strings);
    m.const_pool.clear(), m.const_pool_index.clear();
}

static void record_known(Module& m, KnownKernel& k, int level, const String& dir, u64 name) {
    const pid_t child = fork();
    if (child > 0) return void(waitpid(child, nullptr, 0));
    cut_down(m, k);
    Cuda::own_names = k.tag;
    optimize_device(m, level);
    Text t = generate(m);
    t.version = needed_version.load();
    for (usize n = 0; n < t.pieces.size(); ++n)
        if (t.pieces[n].name.empty()) t.pieces[n].name = k.tag + "." + std::to_string(n);
    const String text = to_string({&t, 1});
    if (!Cuda::needs_others && Cuda::numbers_asked.empty() && !diag_errors()) {
        write_file_atomically(dir + "/" + k.key.hex() + "." + hash128(text).hex(), text, true);
        write_file_atomically(dir + "/name-" + Hash128{name, 0}.hex().substr(16), k.key.hex(), true);
    }
    _exit(0);
}

Vec<Text> take_known(Module& m, int level) {
    Vec<Text> known;
    FuncMemo memo;
    memo.init();
    if ((!memo.image && memo.record.empty()) || !m.device_links.empty()) return known;
    erase_if(m.funcs, [&](Function* f) {
        if (!f->kernel || f->blocks.empty()) return false;
        const u64 name = known_name(*f);
        if (memo.record.empty() && !std::binary_search(rtmemo_names, rtmemo_names + rtmemo_name_count, name))
            return false;
        KnownKernel k;
        if (!known_key(m, *f, known_settings(*f, level), k)) return false;
        if (!memo.record.empty()) return record_known(m, k, level, memo.record, name), false;
        const RtMemoEntry* e = rtmemo_entry(k.key);
        if (!e) return false;
        known.push_back(from_string({rtmemo_bytes + e->at, e->size}));
        return true;
    });
    return known;
}

}
