// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "ir/builder.h"
#include "ir/passes.h"
#include "support/hash.h"

namespace Ftl::IR {

namespace {

bool counted(const Function* f) { return !f->is_runtime && !f->blocks.empty() && !f->naked_asm; }

String describe(const Module& m, StringView digest, u64& counters) {
    Hasher h;
    String fns;
    u64 nf = 0;
    counters = 0;
    for (const Function* f : m.funcs) {
        if (!counted(f)) continue;
        h.field(f->name).add_u64(f->blocks.size());
        for (const Block* b : f->blocks) {
            h.add_u64(b->insts.size() << 8 | b->succs.size());
            for (const Inst* i : b->insts)
                h.add_u64(u64(i->op) | u64(i->ty) << 8 | u64(i->mem) << 16
                          | i->ops.size() << 24 | (i->op == Op::Call ? 0 : u64(i->imm) << 32));
        }
        fns += std::to_string(f->blocks.size()) + " " + f->name + "\n";
        counters += f->blocks.size(), ++nf;
    }
    String d = "FTLPROF1 " + String(digest) + " " + h.finish().hex() + " " + std::to_string(nf) + " "
        + std::to_string(counters) + "\n" + fns;
    d.resize((d.size() + 7) / 8 * 8, ' ');
    return d;
}

}

void instrument_profile(Module& m, const String& path, StringView digest) {
    m.global_uses_ready = false;
    for (Function* f : m.funcs) f->lowered_scan = 0;
    UnorderedMap<StringView, Function*> rt;
    for (Function* f : m.funcs)
        if (f->is_runtime && f->name.starts_with("__ftl_")) rt[f->name] = f;
    Function *write = rt["__ftl_prof_write"], *exit = rt["__ftl_exit"];
    if (!write || !exit || !m.main) return;
    u64 n = 0;
    String d = describe(m, digest, n);
    auto global = [&](const char* name, u64 size) {
        Global g;
        g.name = name;
        g.size = u32(size);
        m.globals.push_back(std::move(g));
        return i64(m.globals.size() - 1);
    };
    i64 counts = global("__ftl_prof_counts", 8 * (n + 1)), total = global("__ftl_prof_total", 8 * (n + 1));
    i64 desc = global("__ftl_prof_desc", d.size()), str = i64(m.strings.size());
    m.globals[counts].tls = true;
    m.globals.back().data.assign(d.begin(), d.end());
    m.globals.back().zero = false, m.globals.back().readonly = true;
    m.strings.push_back(path);
    m.string_used.push_back(true);
    auto addr = [](IRBuilder& B, Op op, i64 index) {
        Inst* a = B.make(op, ptr_ty);
        set_imm(a, index);
        return a;
    };
    auto start = [](Block* b) {
        usize at = 0;
        while (at < b->insts.size() && (b->insts[at]->op == Op::Phi || b->insts[at]->op == Op::Alloca)) ++at;
        for (usize i = at; i < b->insts.size(); ++i)
            if (b->insts[i]->op == Op::Arg) at = i + 1;
        return at;
    };
    auto call = [&](Function* f, Inst* before, Function* callee, StringView args) {
        if (!f || !callee) return;
        IRBuilder B = before ? IRBuilder(*f).before(before) : IRBuilder(*f).at_index(f->blocks[0], start(f->blocks[0]));
        Vec<Inst*> ops;
        for (char a : args)
            ops.push_back(a == 'c'   ? addr(B, Op::GlobalAddr, counts)
                             : a == 't' ? addr(B, Op::GlobalAddr, total)
                             : a == 'd' ? addr(B, Op::GlobalAddr, desc)
                             : a == 'p' ? addr(B, Op::StrAddr, str)
                                        : B.constant(Ty::I64, i64(a == 'n' ? n : d.size())));
        Inst* c = B.make(Op::Call, Ty::None);
        c->callee = callee;
        set_operands(c, ops.begin(), ops.end());
    };
    u64 k = 0;
    for (Function* f : m.funcs) {
        if (!counted(f)) continue;
        for (Block* b : f->blocks) {
            IRBuilder B = IRBuilder(*f).at_index(b, start(b));
            Inst* p = B.offset(addr(B, Op::GlobalAddr, counts), i64(8 * k++));
            B.store(Ty::I64, p, B.make(Op::Add, Ty::I64, {B.load(Ty::I64, Ty::I64, p), B.constant(Ty::I64, 1)}));
        }
    }
    call(m.main, nullptr, rt["__ftl_prof_thread"], "cn");
    call(rt["__ftl_thread_main"], nullptr, rt["__ftl_prof_thread"], "cn");
    call(rt["__ftl_thread_exit"], nullptr, rt["__ftl_prof_thread_exit"], "ctn");
    for (Inst* i : insts_of(*exit))
        if (i->op == Op::Syscall || (i->op == Op::Call && i->callee && i->callee->name == "__FTL_NR_exit_group"))
            return call(exit, i, write, "dstnp");
}

int attach_profile(Module& m, const String& path, StringView digest) {
    u64 n = 0;
    String d = describe(m, digest, n), file;
    read_regular_file(path, file);
    bool match = file.size() == d.size() + 8 * n && StringView(file).starts_with(d);
    if (const char* e = std::getenv("FTLC_PGO_DEBUG"); e && *e)
        std::fprintf(stderr, "ftlc: profile %s: %s\n", path.c_str(),
                     match ? "used" : file.empty() ? "absent" : "ignored (not this program's)");
    if (!match) return file.empty() ? 1 : 2;
    const char* c = file.data() + d.size();
    for (Function* f : m.funcs) {
        if (!counted(f)) continue;
        f->profiled = true;
        for (Block* b : f->blocks) std::memcpy(&b->count, c, 8), c += 8;
    }
    return 0;
}

}
