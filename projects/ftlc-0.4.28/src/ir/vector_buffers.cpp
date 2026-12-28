// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "ir/builder.h"
#include "ir/cfg.h"
#include "ir/passes.h"

namespace Ftl::IR {
namespace {

bool is_zero_const(const Inst* v) {
    if (v->op == Op::Const) return v->imm == 0;
    if (v->op == Op::FConst) return std::bit_cast<u64>(v->fimm) == 0;
    if (v->op == Op::Splat) return is_zero_const(v->ops[0]);
    return false;
}

bool is_runtime_named(const Function* g, StringView n) { return g && g->is_runtime && StringView(g->name) == n; }

constexpr i64 vs_budget = 64;

}

bool promote_vector_buffers(Function& f) {
    auto candidate = [](const Inst* i) {
        if (i->op != Op::Call || i->ops.size() != 4 || i->ops[0]->op != Op::Alloca || i->ops[0]->imm != 24
            || !i->ops[2]->is_const() || !i->ops[3]->is_const() || !i->callee->vec_alloc)
            return false;
        i64 cnt = i->ops[2]->imm, esz = i->ops[3]->imm;
        return cnt > 0 && esz > 0 && cnt <= vs_budget && esz <= vs_budget && cnt * esz <= vs_budget;
    };
    if (!f.calls_vec_alloc) return false;
    Vec<Inst*> heads;
    for (Inst* i : insts_of(f))
        if (i->op == Op::Call) {
            if (i->callee == &f) return false;
            if (candidate(i) && !contains(heads, i->ops[0]))
                heads.push_back(i->ops[0]);
        }
    if (heads.empty()) return false;
    auto drop = [&](const Inst* a) { std::erase(heads, a); };
    auto is_head = [&](const Inst* v) {
        return v->op == Op::Alloca && contains(heads, v);
    };
    for (Inst* i : insts_of(f))
        for (usize k = 0; k < i->ops.size(); ++k) {
            Inst* o = i->ops[k];
            bool head = is_head(o);
            if (!head && !(o->op == Op::Add && o->ops[1]->is_const() && is_head(o->ops[0]))) continue;
            bool fine = (i->op == Op::Load || i->op == Op::Store) && k == 0;
            if (head)
                fine |= (i->op == Op::Add && k == 0 && i->ops[1]->is_const())
                    || (i->op == Op::Call && k == 0
                        && (i->callee->vec_alloc || is_runtime_named(i->callee, "__ftl_vec_free")));
            if (!fine) drop(head ? o : o->ops[0]);
        }
    if (heads.empty()) return false;
    simplify_cfg(f);
    simplify(f);
    eliminate_dead_code(f);
    Vec<Inst*> allocas;
    for (Inst* i : insts_of(f))
        if (candidate(i) && !contains(allocas, i->ops[0]))
            allocas.push_back(i->ops[0]);
    if (allocas.empty()) return true;
    UseLists ul;
    ul.build(f);
    usize n = usize(f.next_id);
    auto uses = [&](const Inst* v) { return ul.of(v); };
    i64 used = 0;
    bool changed = false;
    for (Inst* a : allocas) {
        Vec<Pair<Inst*, i64>> hdr{{a, 0}};
        Vec<Inst*> grows, frees, data;
        bool ok = true;
        for (Inst* u : uses(a))
            if (u->op == Op::Add && u->ops[0] == a && u->ops[1]->is_const()
                && (u->ops[1]->imm == 8 || u->ops[1]->imm == 16))
                hdr.push_back({u, u->ops[1]->imm});
        auto offset_of = [&](const Inst* h) -> i64 {
            for (auto [x, off] : hdr)
                if (x == h) return off;
            return -1;
        };
        for (auto [h, off] : hdr) {
            for (Inst* u : uses(h)) {
                if (h == a && offset_of(u) > 0) continue;
                if (u->op == Op::Load && u->ops[0] == h) {
                    if (u->mem != Ty::I64) ok = false;
                    else if (off == 0) data.push_back(u);
                } else if (u->op == Op::Store && u->ops[0] == h && u->ops[1] != h) {
                    i64 w = ty_size(u->mem);
                    if (!ends_by(off, w, 24)) ok = false;
                    else if ((off < 8 || !ends_by(off, w, 16)) && !is_zero_const(u->ops[1])) ok = false;
                } else if (u->op == Op::Call && h == a && u->ops.size() == 4 && u->ops[0] == a
                           && u->callee->vec_alloc) {
                    grows.push_back(u);
                } else if (u->op == Op::Call && h == a && u->ops.size() == 1
                           && is_runtime_named(u->callee, "__ftl_vec_free")) {
                    frees.push_back(u);
                } else {
                    ok = false;
                }
                if (!ok) break;
            }
            if (!ok) break;
        }
        if (!ok || grows.empty()) continue;
        i64 bytes = 0;
        for (Inst* g : grows) {
            for (int k = 1; k < 4; ++k) {
                Inst* c = g->ops[k];
                if (!c->is_const() || c->imm <= 0) ok = false;
            }
            if (!ok) break;
            i64 cap = g->ops[1]->imm, cnt = g->ops[2]->imm, esz = g->ops[3]->imm;
            if (cnt > cap || cap > vs_budget || esz > vs_budget || cap * esz > vs_budget) {
                ok = false;
                break;
            }
            bytes = max(bytes, (cap * esz + 7) & ~i64{7});
            u32 zero = 0, known = 0;
            Block* b = g->block;
            usize k = b->index_of(g);
            while (k-- > 0 && (known & 0xFFFF) != 0xFFFF) {
                Inst* x = b->insts[k];
                if (x->op == Op::Call && !x->ops.empty() && x->ops[0] == a) {
                    if (is_runtime_named(x->callee, "__ftl_vec_free")) zero |= ~known & 0xFFFFFF, known = 0xFFFFFF;
                    break;
                }
                if (x->op != Op::Store) continue;
                i64 off = offset_of(x->ops[0]);
                if (off < 0) continue;
                u32 m = ((1u << ty_size(x->mem)) - 1) << off;
                if (is_zero_const(x->ops[1])) zero |= m & ~known;
                known |= m;
            }
            if ((zero & 0xFFFF) != 0xFFFF) ok = false;
            if (!ok) break;
        }
        if (!ok || used + bytes > vs_budget) continue;
        Vec<u8> in_d(n, 0);
        Vec<Inst*> work = data;
        for (Inst* d : data) in_d[d->id] = 1;
        while (ok && !work.empty()) {
            Inst* d = take_back(work);
            for (Inst* u : uses(d)) {
                bool derived = false;
                switch (u->op) {
                    case Op::Load: ok = u->ops[0] == d; break;
                    case Op::Store: ok = u->ops[0] == d && u->ops[1] != d; break;
                    case Op::MemCopy: ok = u->ops.size() < 3 || u->ops[2] != d; break;
                    case Op::Add:
                    case Op::Phi:
                    case Op::Select:
                    case Op::Copy: derived = true; break;
                    case Op::Sub:
                        derived = !(in_d[u->ops[1]->id] && u->ops[0] != u->ops[1]
                                    && in_d[u->ops[0]->id]);
                        break;
                    default: ok = is_compare(u->op); break;
                }
                if (!ok) break;
                if (derived && !in_d[u->id]) {
                    in_d[u->id] = 1;
                    work.push_back(u);
                }
            }
        }
        if (!ok) continue;
        used += bytes;
        Inst* buf = f.new_inst(Op::Alloca, ptr_ty);
        buf->imm = bytes;
        buf->set_align(16);
        f.blocks[0]->insert_at(0, buf);
        auto replace = [&](Inst* call, auto&& emit) {
            Block* b = call->block;
            usize k = b->index_of(call);
            IRBuilder ib = IRBuilder(f).at(b, k);
            emit(ib);
            b->erase_at(k);
            kill(call);
        };
        for (Inst* g : grows) {
            i64 cap = g->ops[1]->imm, fill = g->ops[2]->imm * g->ops[3]->imm;
            replace(g, [&](IRBuilder& ib) {
                ib.store(Ty::I64, a, buf);
                ib.store(Ty::I64, ib.offset(a, 16), ib.constant(Ty::I64, cap));
                Inst* zero = ib.constant(Ty::I64, 0);
                for (i64 o = 0; o < fill; o += 8) ib.store(Ty::I64, ib.offset(buf, o), zero);
            });
        }
        for (Inst* fr : frees)
            replace(fr, [&](IRBuilder& ib) {
                Inst* zero = ib.constant(Ty::I64, 0);
                for (i64 o = 0; o < 24; o += 8) ib.store(Ty::I64, ib.offset(a, o), zero);
            });
        changed = true;
        f.stack_vectors = true;
    }
    return changed;
}

}
