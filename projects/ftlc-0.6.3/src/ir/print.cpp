// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "ir/cfg.h"
#include "ir/ir.h"

namespace Ftl::IR {

static const char* op_names[] = {
#define X(n) #n,
    FTL_IR_OPS(X)
#undef X
};

const char* op_name(Op op) { return op_names[int(op)]; }

static const char* ty_name(Ty t) {
    static constexpr const char* names[] = {
        "void", "i8", "i16", "i32", "i64", "f64", "v2f64", "f32", "v128", "v256", "v512"};
    static_assert(sizeof names / sizeof *names == usize(Ty::V512) + 1);
    return names[u8(t)];
}

static void print_operand(const Inst* o, FILE* out) {
    if (!o) std::fprintf(out, "<null>");
    else if (o->op == Op::Const) std::fprintf(out, "%lld", static_cast<long long>(o->imm));
    else if (o->op == Op::FConst) std::fprintf(out, "%.17g", o->fimm);
    else std::fprintf(out, "%%%d", o->id);
}

void print(const Module& m, FILE* out) {
    for (const Function* f : m.funcs) print(*f, out);
}

void print(const Function& f, FILE* out) {
    std::fprintf(out, "func %s(", f.name.c_str());
    for (usize i = 0; i < f.params.size(); ++i) std::fprintf(out, "%s%s", i ? ", " : "", ty_name(f.params[i]));
    std::fprintf(out, ") -> %s {\n", ty_name(f.ret_ty));
    for (const Block* b : f.blocks) {
        std::fprintf(out, "b%d:", b->id);
        if (!b->preds.empty()) {
            std::fprintf(out, "  ; preds");
            for (const Block* p : b->preds) std::fprintf(out, " b%d", p->id);
        }
        std::fprintf(out, "\n");
        for (const Inst* i : b->insts) {
            if (i->op == Op::Const || i->op == Op::FConst) continue;
            std::fprintf(out, "  ");
            if (i->ty != Ty::None) std::fprintf(out, "%%%d:%s = ", i->id, ty_name(i->ty));
#if FTLC_CUDA
            std::fprintf(out, "%s%s", op_name(i->op), i->nsw ? "!" : "");
#else
            std::fprintf(out, "%s", op_name(i->op));
#endif
            if (i->op == Op::Load || i->op == Op::Store) std::fprintf(out, ".%s%s", i->mem_signed && i->op == Op::Load ? "s" : "", ty_name(i->mem));
            if (i->tbaa) std::fprintf(out, "!t%d", i->tbaa);
            if (i->op == Op::Call) std::fprintf(out, " @%s", i->callee->name.c_str());
            if (i->op == Op::Arg || i->op == Op::Alloca || i->op == Op::GlobalAddr || i->op == Op::StrAddr
                || i->op == Op::MemCopy || i->op == Op::VConst || i->op == Op::FRound)
                std::fprintf(out, " #%lld", static_cast<long long>(i->imm));
            for (usize k = 0; k < i->ops.size(); ++k) {
                std::fprintf(out, k ? ", " : " ");
                if (i->op == Op::Phi) std::fprintf(out, "[b%d: ", k < b->preds.size() ? b->preds[k]->id : -1);
                print_operand(i->ops[k], out);
                if (i->op == Op::Phi) std::fprintf(out, "]");
            }
            if (i->op == Op::VOp || i->op == Op::VMem)
                std::fprintf(out, " [%llx]", static_cast<unsigned long long>(i->imm));
            auto succ = [b](usize k) { return k < b->succs.size() ? b->succs[k]->id : -1; };
            if (i->op == Op::Br) std::fprintf(out, " b%d", succ(0));
            if (i->op == Op::CondBr) std::fprintf(out, ", b%d, b%d", succ(0), succ(1));
            if (i->op == Op::Switch) {
                std::fprintf(out, ", default b%d", succ(0));
                for (auto [c, end] = switch_cases(f, i); c != end; ++c) {
                    std::fprintf(out, ", %llu", static_cast<unsigned long long>(c->lo));
                    if (c->hi != c->lo) std::fprintf(out, "...%llu", static_cast<unsigned long long>(c->hi));
                    std::fprintf(out, ": b%d", succ(c->succ));
                }
            }
            std::fprintf(out, "\n");
        }
    }
    std::fprintf(out, "}\n\n");
}

void verify(const Function& f) {
    const char* fn = f.name.c_str();
    usize n = usize(f.next_id);
    Scratch<Vec<u32>> pos;
    pos.assign(n, 0);
    for (const Block* b : f.blocks)
        for (usize k = 0; k < b->insts.size(); ++k) {
            const Inst* i = b->insts[k];
            if (i->id < 0 || usize(i->id) >= n) fatal("ir verify: %s %%%d: id beyond next_id", fn, i->id);
            if (pos[i->id]) fatal("ir verify: %s %%%d: id defined twice", fn, i->id);
            if (i->block != b) fatal("ir verify: %s %%%d: in b%d, its block pointer elsewhere", fn, i->id, b->id);
            pos[i->id] = u32(k + 1);
        }
    for (const Block* b : f.blocks) {
        const Inst* t = b->terminator();
        if (!t || !is_terminator(t->op)) fatal("ir verify: %s b%d lacks a terminator", fn, b->id);
        usize nsucc = t->op == Op::Br ? 1 : t->op == Op::CondBr ? 2 : 0;
        if (t->op == Op::Switch) {
            nsucc = b->succs.size();
            if (!nsucc || t->imm < 0 || usize(t->imm) >= f.switches.size())
                fatal("ir verify: %s b%d: a Switch without its default or case table", fn, b->id);
            for (auto [c, end] = switch_cases(f, t); c != end; ++c)
                if (c->succ >= nsucc || c->lo > c->hi) fatal("ir verify: %s b%d: a bad Switch case", fn, b->id);
        }
        if (b->succs.size() != nsucc)
            fatal("ir verify: %s b%d: %s with %zu successors", fn, b->id, op_name(t->op), b->succs.size());
        bool phis = true;
        for (usize k = 0; k < b->insts.size(); ++k) {
            const Inst* i = b->insts[k];
            if (k + 1 < b->insts.size() && is_terminator(i->op))
                fatal("ir verify: %s %%%d: a terminator inside b%d", fn, i->id, b->id);
            if (i->op == Op::Phi) {
                if (!phis) fatal("ir verify: %s phi %%%d after a non-phi in b%d", fn, i->id, b->id);
                if (i->ops.size() != b->preds.size()) fatal("ir verify: %s phi %%%d arity mismatch", fn, i->id);
            } else {
                phis = false;
            }
            if (i->op == Op::Select && is_vec_ty(i->ty)) fatal("ir verify: %s %%%d: a Select of vectors", fn, i->id);
            for (const Inst* o : i->ops) {
                if (!o) fatal("ir verify: %s %%%d: a null operand", fn, i->id);
                if (o->id < 0 || usize(o->id) >= n || !pos[o->id] || o->block->insts[pos[o->id] - 1] != o)
                    fatal("ir verify: %s %%%d uses %%%d, not in the function", fn, i->id, o->id);
                if (o->block == b && i->op != Op::Phi && pos[o->id] > k)
                    fatal("ir verify: %s %%%d uses %%%d before its definition", fn, i->id, o->id);
                if (is_fcompare(i->op) && o->ty != Ty::F64 && o->ty != Ty::F32)
                    fatal("ir verify: %s %%%d: a floating compare of the non-float %%%d", fn, i->id, o->id);
            }
        }
        for (const Block* s : b->succs)
            if (!contains(s->preds, b))
                fatal("ir verify: %s edge b%d->b%d missing pred", fn, b->id, s->id);
        for (const Block* p : b->preds)
            if (!contains(p->succs, b))
                fatal("ir verify: %s b%d has pred b%d, not its successor", fn, b->id, p->id);
    }
}

void check_edits([[maybe_unused]] Function& f, [[maybe_unused]] const char* where) {
#ifdef FTL_CHECKED
    usize n = max(f.inst_hashes.size(), usize(f.next_id));
    f.inst_hashes.resize(n), f.op_hashes.resize(n), f.inst_stamps.resize(n);
    for (Block* b : f.blocks) {
        if (b->fn != &f) fatal("internal: %s b%d: its fn is another function", f.name.c_str(), b->id);
        u64 bh = insts_hash(b);
        if (b->insts_hash && b->insts_hash != bh)
            fatal("internal: %s b%d: its instructions changed without the edit interface (by %s)", f.name.c_str(),
                  b->id, where);
        b->insts_hash = bh;
        for (const Inst* i : b->insts) {
            u64 &h = f.inst_hashes[i->id], &oh = f.op_hashes[i->id];
            u64 now = content_hash(i), ops_now = operands_hash(i);
            if (h && (i->id >= f.edits_checked_ids ? oh != ops_now : h != now))
                fatal("internal: %s %%%d (%s): changed without the edit interface (by %s)", f.name.c_str(), i->id,
                      op_name(i->op), where);
            h = now, oh = ops_now;
        }
    }
    f.edits_checked_ids = f.next_id;
#endif
}

void verify_dominance(const Function& f, const char* after) {
    if (f.rpo_epoch != f.cfg_epoch || f.dom_epoch != f.cfg_epoch) return;
    const char* fn = f.name.c_str();
    Scratch<Vec<u32>> pos;
    pos.assign(usize(f.next_id), 0);
    for (const Block* b : f.blocks)
        for (usize k = 0; k < b->insts.size(); ++k)
            if (const Inst* i = b->insts[k]; i->id >= 0 && i->id < f.next_id) pos[i->id] = u32(k + 1);
    for (const Block* b : f.blocks)
        for (usize k = 0; k < b->insts.size(); ++k) {
            const Inst* i = b->insts[k];
            for (usize j = 0; j < i->ops.size(); ++j) {
                const Inst* o = i->ops[j];
                if (!o || o->id < 0 || o->id >= f.next_id || !pos[o->id] || o->block->insts[pos[o->id] - 1] != o)
                    fatal("ir verify: %s %%%d uses %%%d, not in the function", fn, i->id, o ? o->id : -1);
                const Block* at = i->op == Op::Phi ? b->preds[j] : b;
                bool ok = o->block == at ? (i->op == Op::Phi || pos[o->id] <= k) : dominates(o->block, at);
                if (!ok)
                    fatal("ir verify%s%s: %s %%%d (b%d) uses %%%d of b%d, which does not dominate it", after ? " after " : "",
                          after ? after : "", fn, i->id, b->id, o->id, o->block->id);
            }
        }
}

bool verify_enabled() {
    static const bool on = std::getenv("FTLC_VERIFY_IR") != nullptr;
    return on;
}

}
