// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <bit>
#include <optional>

#include "ir/builder.h"
#include "ir/cfg.h"
#include "ir/passes.h"
#include "ir/util.h"

namespace Ftl::IR {
namespace {

struct ArmLimits {
    usize arm_insts, total_insts, selects;
};
constexpr ArmLimits arm_limits = {5, 8, 4};
constexpr ArmLimits unpredictable_limits = {16, 24, 8};

bool hoistable(const Inst* i, bool floats = false, bool wide = true) {
    if (rounding_math && raises_fp_flag(i)) return false;
    if (!wide && (i->ty == Ty::V256 || i->ty == Ty::V512)) return false;
    if (is_int_alu(i->op)) return true;
#define FTL_FLOAT_OPS(b) (b(Op::FAdd) | b(Op::FSub) | b(Op::FMul) | b(Op::FNeg) | b(Op::FAbs) | b(Op::FConst))
    if (floats && (i->ty == Ty::F32 || i->ty == Ty::F64)
        && op_in(i->op, FTL_FLOAT_OPS(op_bit_lo), FTL_FLOAT_OPS(op_bit_hi)))
        return true;
#undef FTL_FLOAT_OPS
    if (floats && i->op == Op::FToSI && (i->ops[0]->ty == Ty::F32 || i->ops[0]->ty == Ty::F64))
        return true;
#define FTL_SAFE(b) \
    (b(Op::Mul) | b(Op::Ctz) | b(Op::Clz) | b(Op::FMin) | b(Op::FMax) | b(Op::FMinNum) | b(Op::FMaxNum) | b(Op::Const) | b(Op::GlobalAddr) \
     | b(Op::StrAddr) | b(Op::Select))
    return op_in(i->op, FTL_SAFE(op_bit_lo), FTL_SAFE(op_bit_hi));
#undef FTL_SAFE
}

bool converts_to_int(const Block* arm) {
    return arm && any_of(arm->insts, [](const Inst* i) { return i->op == Op::FToSI; });
}

Inst* select_offset(IRBuilder& ab, Inst* cond, Inst* vt, Inst* ve, const Block* a, const Block* j) {
    auto offset = [&](const Inst* v, f64& k) -> Inst* {
        if (v->op != Op::FToSI || v->ty != vt->ty || v->ops[0]->ty != vt->ops[0]->ty) return nullptr;
        const Inst* x = v->ops[0];
        if ((x->op != Op::FAdd && x->op != Op::FSub) || x->ops[1]->op != Op::FConst) return nullptr;
        k = x->op == Op::FSub ? -x->ops[1]->fimm : x->ops[1]->fimm;
        usize uses = 0;
        for (const Block* b : {a, j}) uses += uses_in(b, v);
        return uses == 1 ? x->ops[0] : nullptr;
    };
    f64 kt, ke;
    Inst* x = offset(vt, kt);
    if (!x || offset(ve, ke) != x) return nullptr;
    Ty fty = x->ty;
    Inst *ct = ab.make(Op::FConst, fty), *ce = ab.make(Op::FConst, fty);
    ct->fimm = kt, ce->fimm = ke;
    touch(ct), touch(ce);
    return ab.make(Op::FToSI, vt->ty, {ab.make(Op::FAdd, fty, {x, ab.select(cond, ct, ce)})});
}

bool is_arm(Block* b, Block* a, usize& count, usize max_insts, bool floats, bool wide) {
    if (b->preds.size() != 1 || b->preds[0] != a || b->succs.size() != 1) return false;
    count = 0;
    for (Inst* i : b->insts) {
        if (i->op == Op::Br) continue;
        if (!hoistable(i, floats, wide)) return false;
        if (i->op != Op::Const && i->op != Op::FConst) ++count;
    }
    return count <= max_insts;
}

Op min_max(const Inst* c, const Inst* vt, const Inst* ve, bool& swap) {
    if ((c->op != Op::FLt && c->op != Op::FGt) || c->ops[0]->ty != vt->ty) return Op::Br;
    Inst* x = c->ops[0];
    Inst* y = c->ops[1];
    bool lt = c->op == Op::FLt;
    if (vt == x && ve == y) {
        swap = false;
        return lt ? Op::FMin : Op::FMax;
    }
    if (vt == y && ve == x) {
        swap = true;
        return lt ? Op::FMax : Op::FMin;
    }
    return Op::Br;
}

Op f64_choice(const Inst* c, Inst* vt, Inst* ve, Inst*& p, Inst*& q) {
    bool swap;
    Op op = min_max(c, vt, ve, swap);
    if (op != Op::Br) {
        p = c->ops[swap ? 1 : 0], q = c->ops[swap ? 0 : 1];
        return op;
    }
    if ((c->op != Op::FLt && c->op != Op::FGt) || (ve->op != Op::FMin && ve->op != Op::FMax)) return Op::Br;
    bool below = c->op == Op::FLt;
    Inst* x = c->ops[0];
    Inst* b = c->ops[1];
    if (b != vt) {
        std::swap(x, b);
        below = !below;
    }
    if (b != vt || b->op != Op::FConst || (below ? ve->op != Op::FMin : ve->op != Op::FMax)) return Op::Br;
    Inst* other = ve->ops[0] == x ? ve->ops[1] : ve->ops[1] == x ? ve->ops[0] : nullptr;
    if (!other || other->op != Op::FConst || (below ? b->fimm > other->fimm : b->fimm < other->fimm)) return Op::Br;
    if (!(b->fimm == b->fimm && other->fimm == other->fimm)) return Op::Br;
    p = b, q = ve;
    return below ? Op::FMax : Op::FMin;
}

struct RareChains {
    static bool few_values(const Inst* x) {
        for (int depth = 0; depth < 4; ++depth) {
            if (is_int_compare(x->op)) return true;
            if (x->op == Op::And && x->ops[1]->is_const())
                return __builtin_popcountll(u64(x->ops[1]->imm)) <= 2;
            if (x->op != Op::ZExt && x->op != Op::SExt && x->op != Op::ZExt8 && x->op != Op::ZExt16) return false;
            x = x->ops[0];
        }
        return false;
    }
    static bool reduction(const Inst* c, bool true_arm) {
        bool ge = c->op == Op::Uge || c->op == Op::Ugt;
        if (!(ge || c->op == Op::Ult || c->op == Op::Ule) || ge != true_arm || !c->ops[1]->is_const()) return false;
        const Inst* x = c->ops[0];
        u64 m = u64(c->ops[1]->imm) >> 6;
        return x->op == Op::Add && m >= 64 && (known_umax(x->ops[1]) <= m || known_umax(x->ops[0]) <= m);
    }
    static bool rare_side(const Inst* c, bool true_arm, const Block* at) {
        if (reduction(c, true_arm)) return true;
        if (c->op != Op::Eq && c->op != Op::Ne) return false;
        const Inst *x = c->ops[0], *k = c->ops[1];
        if (x->is_const()) return false;
        if (!k->is_const()) {
            auto outside = [&](const Inst* y) { return y->block->loop_depth < at->loop_depth; };
            if (outside(x) == outside(k)) return false;
            if (outside(x)) std::swap(x, k);
        }
        if (few_values(x)) return false;
        return (c->op == Op::Eq) == true_arm;
    }
    static bool on_cycle(const Inst* phi, const Inst* v, const Inst* other, bool arith = false) {
        const Inst* seen[32];
        usize m = 0;
        auto add = [&](const Inst* x) {
            bool through = x->op == Op::Phi || x->op == Op::Select
                || (arith && (x->op == Op::Add || x->op == Op::Sub || x->op == Op::Mul || x->op == Op::MulHU
                              || x->op == Op::And || x->op == Op::Or || x->op == Op::Shl || x->op == Op::Shr));
            if (m < 32 && through && std::find(seen, seen + m, x) == seen + m) seen[m++] = x;
        };
        add(other);
        for (usize k = 0; v && k < v->ops.size() && k < 2; ++k) add(v->ops[k]);
        for (usize k = 0; k < m; ++k) {
            if (seen[k] == phi) return true;
            for (const Inst* o : seen[k]->ops) add(o);
        }
        return false;
    }
    static int extreme(const Inst* c, const Inst* phi, usize k_t, usize k_e) {
        if (!is_int_compare(c->op) || c->op == Op::Eq || c->op == Op::Ne) return 0;
        const Inst *vt = phi->ops[k_t], *ve = phi->ops[k_e];
        if (!((c->ops[0] == vt && c->ops[1] == ve) || (c->ops[0] == ve && c->ops[1] == vt))) return 0;
        int side = on_cycle(phi, nullptr, ve) ? 1 : on_cycle(phi, nullptr, vt) ? 2 : 0;
        return side && !counter_based(side == 1 ? vt : ve) ? side : 0;
    }
    static bool counter(const Inst* x) {
        if (x->op != Op::Phi) return false;
        for (const Inst* o : x->ops)
            if (o->op == Op::Add && o->ops[0] == x && o->ops[1]->is_const()) return true;
        return false;
    }
    static bool counter_based(const Inst* x) {
        for (int depth = 0; depth < 6; ++depth) {
            if (x->op == Op::ZExt || x->op == Op::SExt || (x->op == Op::Phi && x->ops.size() == 1)) {
                x = x->ops[0];
                continue;
            }
            if (x->op != Op::Add && x->op != Op::Sub) return counter(x);
            if (counter(x->ops[0]) || counter(x->ops[1])) return true;
            x = x->ops[1]->is_const() ? x->ops[0] : x->ops[0]->op == Op::Load ? x->ops[1] : x->ops[0];
        }
        return false;
    }
};

bool retested(const Block* a, const Inst* c) {
    if (!is_int_compare(c->op) || c->ops.size() != 2) return false;
    auto phi_of_a = [&](const Inst* x) { return x->op == Op::Phi && x->block == a; };
    if (!phi_of_a(c->ops[0]) && !phi_of_a(c->ops[1])) return false;
    for (usize j = 0; j < a->preds.size(); ++j) {
        const Inst* t = a->preds[j]->terminator();
        auto on_edge = [&](const Inst* x) { return phi_of_a(x) ? x->ops[j] : x; };
        if (t && t->op == Op::CondBr && compares_pair(t->ops[0], on_edge(c->ops[0]), on_edge(c->ops[1]))) return true;
    }
    return false;
}

bool hoist_common_arm_code(Function& f) {
    Replacer rep(f);
    bool changed = false;
    Vec<Pair<Inst*, Inst*>> pairs;
    for (Block* a : f.blocks) {
        Inst* br = a->terminator();
        if (!br || br->op != Op::CondBr || a->succs[0] == a->succs[1]) continue;
        Block *t = a->succs[0], *e = a->succs[1];
        if (t->preds.size() != 1 || e->preds.size() != 1 || t == a || e == a || t->succs.size() != 1
            || e->succs.size() != 1 || t->succs[0] != e->succs[0] || t->insts.size() > 32 || e->insts.size() > 32)
            continue;
        Inst* cond = br->ops[0];
        pairs.clear();
        auto mate_of = [&](const Inst* y) -> const Inst* {
            for (auto [p, q] : pairs)
                if (q == y) return p;
            return y;
        };
        auto matched = [&](const Inst* x) {
            for (auto [p, q] : pairs)
                if (p == x || q == x) return true;
            return false;
        };
        auto same = [&](const Inst* x, const Inst* y) {
            if (x->op != y->op || x->ty != y->ty || x->mem != y->mem || x->mem_signed != y->mem_signed
                || x->imm != y->imm || x->tbaa != y->tbaa || x->boolean != y->boolean || x->align_log != y->align_log
                || x->ops.size() != y->ops.size())
                return false;
            for (usize k = 0; k < x->ops.size(); ++k)
                if (x->ops[k] != mate_of(y->ops[k])) return false;
            return true;
        };
        usize e_effect = 0;
        while (e_effect < e->insts.size() && !has_side_effects(e->insts[e_effect]->op)) ++e_effect;
        for (Inst* x : t->insts) {
            if (has_side_effects(x->op)) break;
            if (!(is_pure(x->op) || x->op == Op::Load) || x->op == Op::Const || x->op == Op::FConst) continue;
            bool local = false;
            for (const Inst* o : x->ops) local |= (o->block == t && !matched(o)) || o == cond;
            if (local) continue;
            for (usize j = 0; j < e_effect; ++j)
                if (!matched(e->insts[j]) && same(x, e->insts[j])) {
                    pairs.push_back({x, e->insts[j]});
                    break;
                }
        }
        if (pairs.empty()) continue;
        const ArmLimits& lim = br->unpredictable ? unpredictable_limits : arm_limits;
        usize total = 0;
        bool convertible = true;
        for (Block* arm : {t, e}) {
            usize n = 0;
            for (const Inst* i : arm->insts)
                if (i->op != Op::Br && !matched(i)) {
                    convertible &= hoistable(i);
                    n += i->op != Op::Const;
                }
            convertible &= n <= lim.arm_insts;
            total += n;
        }
        if (!convertible || total > lim.total_insts) continue;
        bool before_cond = a->insts.size() >= 2 && a->insts[a->insts.size() - 2] == cond && cond->op != Op::Phi
            && !has_side_effects(cond->op);
        for (auto [x, y] : pairs) {
            x->nsw = x->nsw && y->nsw;
            x->inbounds = x->inbounds && y->inbounds;
            x->int_addr = x->int_addr || y->int_addr;
            kill(y);
            rep.set(y, x);
            t->erase_at(t->index_of(x));
            a->insert_at(a->insts.size() - (before_cond ? 2 : 1), x);
        }
        e->erase_if([](const Inst* i) { return i->dead; });
        changed = true;
    }
    if (changed) rep.apply(f);
    return changed;
}

}

static bool score_update(const Block* j, const Inst* c, usize k_t, usize k_e) {
    if (c->op < Op::FEq || c->op > Op::FGe) return false;
    bool reads_old = false;
    for (const Inst* phi : j->phis()) {
        const Inst *vt = phi->ops[k_t], *ve = phi->ops[k_e];
        if (vt == ve) continue;
        for (const Inst* side : c->ops) {
            if (side == vt || side == ve) return false;
            if (side->op == Op::FMul || side->op == Op::FAdd || side->op == Op::FSub)
                for (const Inst* o : side->ops) reads_old |= (o == vt || o == ve) && o->op == Op::Phi;
        }
    }
    return reads_old;
}

bool blend_condition(const Inst* c, Ty ty) {
    return c->op >= Op::FEq && c->op <= Op::FGe && (c->ops[0]->ty == ty || c->ops[0]->ty == Ty::F64);
}

bool clamp_conversions(Function& f) {
    bool changed = false;
    for (Block* a : f.blocks) {
        Inst* br = a->terminator();
        if (!br || br->op != Op::CondBr || a->succs[0] == a->succs[1]) continue;
        const Inst* c = br->ops[0];
        if (c->op < Op::FLt || c->op > Op::FGe || c->ops[1]->op != Op::FConst) continue;
        Inst* x = c->ops[0];
        f64 at = c->ops[1]->fimm;
        Block *w = a->succs[1], *t = a->succs[0], *j = w->succs.size() == 1 ? w->succs[0] : nullptr;
        bool top = c->op == Op::FGt || c->op == Op::FGe;
        if (!j || w->preds.size() != 1
            || (t != j
                && (t->preds.size() != 1 || t->succs.size() != 1 || t->succs[0] != j
                    || any_of(t->insts, [](const Inst* q) { return q->op != Op::Const && q->op != Op::Br; })))
            || j->insts.empty() || j->insts[0]->op != Op::Phi)
            continue;
        if (j->insts.size() > 1 && j->insts[1]->op == Op::Phi) continue;
        Inst* phi = j->insts[0];
        usize from = pred_index(j, t == j ? a : t), other = pred_index(j, w);
        const Inst *k = phi->ops[from], *v = phi->ops[other], *e = v;
        if (!k->is_const() || k->ty != Ty::I32 || f64(i32(k->imm)) != at) continue;
        if (e->op == Op::ZExt8 || e->op == Op::SExt8 || e->op == Op::ZExt16 || e->op == Op::SExt16) e = e->ops[0];
        i64 i = i32(k->imm),
            kept = v->op == Op::ZExt8 ? i64(u8(i))
            : v->op == Op::SExt8      ? i64(i8(i))
            : v->op == Op::ZExt16     ? i64(u16(i))
            : v->op == Op::SExt16     ? i64(i16(i))
                                      : i;
        if (e->op != Op::FToSI || e->ty != Ty::I32 || kept != i) continue;
        const Inst *y = e->ops[0], *limit = nullptr;
        if (y != x && (y->op == Op::FMin || y->op == Op::FMax) && y->ops[0]->op == Op::FConst && y->ops[1] == x && (y->op == Op::FMax) == top)
            limit = y->ops[0], y = x;
        if (y != x || (limit && (top ? limit->fimm > at : limit->fimm < at))) continue;
        if (any_of(w->insts,
                [&](const Inst* q) { return q != v && q != e && q != e->ops[0] && q->op != Op::FConst && q->op != Op::Const && q->op != Op::Br; }))
            continue;
        auto ib = IRBuilder(f).before_terminator(a);
        auto keep = [&](bool most, f64 with, Inst* of) {
            Inst* q = ib.make(Op::FConst, x->ty);
            q->fimm = with, touch(q);
            return ib.make(most ? Op::FMin : Op::FMax, x->ty, {q, of});
        };
        Inst* r = limit ? keep(!top, limit->fimm, x) : x;
        r = ib.make(Op::FToSI, Ty::I32, {keep(top, at, r)});
        if (e != v) r = ib.make(v->op, Ty::I32, {r});
        set_operand(phi, from, r), set_operand(phi, other, r);
        set_operand(br, 0, ib.constant(Ty::I32, 1));
        changed = true;
    }
    return changed;
}

static Inst* computed_in(Block* a, const Inst* i) {
    if (!is_int_alu(i->op) && i->op != Op::Select) return nullptr;
    auto same = [](const Inst* x, const Inst* y) {
        return x == y || (x->op == Op::Const && y->op == Op::Const && x->ty == y->ty && x->imm == y->imm);
    };
    for (usize k = a->insts.size(), n = 0; k-- > 0 && n < 16; ++n) {
        Inst* x = a->insts[k];
        if (x->op != i->op || x->ty != i->ty || x->imm != i->imm || x->ops.size() != i->ops.size()) continue;
        bool all = true;
        for (usize q = 0; q < x->ops.size(); ++q) all = all && same(x->ops[q], i->ops[q]);
        if (all) return x->drop_ub_flags(), x;
    }
    return nullptr;
}

static Op extremum(const Inst* s, Inst*& x, Inst*& y) {
    if (s->op != Op::Select || (s->ty != Ty::I32 && s->ty != Ty::I64) || !is_int_compare(s->ops[0]->op)) return Op::Br;
    const Inst* c = s->ops[0];
    x = s->ops[1], y = s->ops[2];
    bool swapped = c->ops[0] == y && c->ops[1] == x;
    if (c->ops[0]->ty != s->ty || (!swapped && (c->ops[0] != x || c->ops[1] != y))) return Op::Br;
    switch (swapped ? mirrored_compare(c->op) : c->op) {
        case Op::Slt: case Op::Sle: return Op::Slt;
        case Op::Sgt: case Op::Sge: return Op::Sgt;
        case Op::Ult: case Op::Ule: return Op::Ult;
        case Op::Ugt: case Op::Uge: return Op::Ugt;
        default: return Op::Br;
    }
}

static bool split_carried_extremum(Function& f, Block* b, Vec<u32>& uses) {
    auto depends = [&](auto& self, const Inst* v, const Inst* on, int depth) -> bool {
        if (v == on) return true;
        if (v->block != b || v->op == Op::Phi) return false;
        return depth == 0 || any_of(v->ops, [&](const Inst* o) { return self(self, o, on, depth - 1); });
    };
    usize back = pred_index(b, b);
    for (Inst* p : b->phis()) {
        Inst *x, *g, *a, *q;
        Inst* v = p->ops[back];
        Op kind = v->block == b ? extremum(v, x, g) : Op::Br;
        if (kind == Op::Br) continue;
        if (uses.empty()) count_operand_uses(f, uses);
        if (usize(p->id) >= uses.size() || uses[p->id] != 2) continue;
        for (Inst* m : b->insts) {
            if (m == v || m->op != Op::Select || !contains(m->ops, p) || extremum(m, a, q) != kind) continue;
            if (a == p) swap(a, q);
            if (a == p || usize(m->ops[0]->id) >= uses.size() || uses[m->ops[0]->id] != 1) break;
            if (depends(depends, x, m, 6)) swap(x, g);
            if (depends(depends, x, m, 6) || !depends(depends, g, m, 6)) break;
            auto carry = [&](Inst* next) {
                Inst* phi = IRBuilder(f).at_index(b, 0).make(Op::Phi, p->ty);
                phi->ops = p->ops;
                return set_operand(phi, back, next), phi;
            };
            Inst *px = carry(x), *pg = carry(g);
            IRBuilder ib = IRBuilder(f).before(m);
            Inst* t = ib.select(ib.cmp(kind, a, px), a, px);
            set_operands(m, {ib.cmp(kind, t, pg), t, pg});
            return true;
        }
    }
    return false;
}

bool fold_nested_minimums(Function& f) {
    bool changed = false;
    Vec<u32> uses;
    auto nested = [](const Inst* s) { return s->op == Op::Select && s->ops[1]->op == Op::Select; };
    for (Block* b : f.blocks)
        for (usize k = any_of(b->insts, nested) ? 0 : SIZE_MAX, n = b->insts.size(); k < n; ++k) {
            Inst* s = b->insts[k];
            if (s->op != Op::Select || (s->ty != Ty::I32 && s->ty != Ty::I64)) continue;
            Inst *ab = s->ops[0], *x = s->ops[1], *y = s->ops[2];
            if (!is_int_compare(ab->op) || ab->op == Op::Eq || ab->op == Op::Ne || x->op != Op::Select
                || y->op != Op::Select || x == y || ab->ops[0]->ty != s->ty)
                continue;
            Inst *p = ab->ops[0], *q = ab->ops[1], *r = x->ops[2], *pr = x->ops[0], *qr = y->ops[0];
            auto picks = [&](const Inst* sel, const Inst* c, const Inst* v) {
                return c->op == ab->op && c->ops[0] == v && c->ops[1] == r && sel->ops[1] == v && sel->ops[2] == r;
            };
            if (!picks(x, pr, p) || !picks(y, qr, q)) continue;
            if (uses.empty()) count_operand_uses(f, uses);
            if (usize(x->id) >= uses.size() || usize(y->id) >= uses.size() || uses[x->id] != 1 || uses[y->id] != 1)
                continue;
            auto carried = [&](const Inst* v) {
                return any_of(v->ops, [&](const Inst* o) { return o->op == Op::Phi && contains(o->ops, s); });
            };
            if (carried(p)) swap(p, r);
            else if (carried(q)) swap(q, r);
            IRBuilder ib = IRBuilder(f).at(b, k);
            Inst* m = ib.select(ib.cmp(ab->op, p, q), p, q);
            set_operands(s, {ib.cmp(ab->op, m, r), m, r});
            n = b->insts.size();
            changed = true;
        }
    if (changed) uses.clear();
    for (Block* b : f.blocks)
        if (b->preds.size() == 2 && contains(b->succs, b)) changed |= split_carried_extremum(f, b, uses);
    return changed;
}

bool if_convert(Function& f, bool wide, bool floats, bool extremes) {
    bool changed = !floats && !extremes && hoist_common_arm_code(f), depths = false;
    for (usize bi = 0; bi < f.blocks.size(); ++bi) {
        Block* a = f.blocks[bi];
        Inst* br = a->terminator();
        if (!br || br->op != Op::CondBr) continue;
        Block* t = a->succs[0];
        Block* e = a->succs[1];
        if (t == e) continue;
        usize nt = 0, ne = 0;
        const ArmLimits& lim = br->unpredictable ? unpredictable_limits : arm_limits;
        bool arm_t = is_arm(t, a, nt, lim.arm_insts, floats, wide), arm_e = is_arm(e, a, ne, lim.arm_insts, floats, wide);
        Block* j = nullptr;
        Block* from_t = nullptr;
        Block* from_e = nullptr;
        if (arm_t && arm_e && t->succs[0] == e->succs[0]) {
            j = t->succs[0];
            from_t = t;
            from_e = e;
        } else if (arm_t && t->succs[0] == e) {
            j = e;
            from_t = t;
            from_e = a;
            arm_e = false;
        } else if (arm_e && e->succs[0] == t) {
            j = t;
            from_t = a;
            from_e = e;
            arm_t = false;
        } else {
            continue;
        }
        if (j == a || nt * arm_t + ne * arm_e > lim.total_insts) continue;
        usize k_t = pred_index(j, from_t), k_e = pred_index(j, from_e);
        if (k_t == SIZE_MAX || k_e == SIZE_MAX || k_t == k_e) continue;
        if (floats && (!(arm_t && arm_e) || nt == 0 || ne == 0) && !br->unpredictable
            && !(nt + ne == 0 && score_update(j, br->ops[0], k_t, k_e)))
            continue;
        if (!br->unpredictable && retested(a, br->ops[0])) continue;
        const Inst* c = br->ops[0];
        auto keeps_extreme = [&](const Inst* phi) {
            return phi->op == Op::Phi && compares_pair(c, phi->ops[k_t], phi->ops[k_e]);
        };
        if (extremes && (c->op == Op::Eq || c->op == Op::Ne || none_of(j->insts, keeps_extreme)))
            continue;
        auto converts = [&] { return converts_to_int(arm_t ? t : nullptr) || converts_to_int(arm_e ? e : nullptr); };
        bool float_choice = false;
        for (const Inst* p : j->phis())
            float_choice |= (p->ty == Ty::F32 || p->ty == Ty::F64) && p->ops[k_t] != p->ops[k_e];
        if (floats && !float_choice && !converts()) continue;
        if (!depths && ((arm_t && nt > 0) || (arm_e && ne > 0)) && !br->unpredictable
            && (c->op == Op::Eq || c->op == Op::Ne) && !c->ops[0]->is_const() && !c->ops[1]->is_const()) {
            if (changed) remove_unreachable(f);
            compute_rpo(f);
            compute_dominators(f);
            compute_loop_depth(f);
            depths = true;
            bi = SIZE_MAX;
            continue;
        }
        usize selects = 0, float_selects = 0;
        bool ok = true;
        bool rare_t = arm_t && nt > 0 && !br->unpredictable && RareChains::rare_side(br->ops[0], true, a);
        bool rare_e = arm_e && ne > 0 && !br->unpredictable && RareChains::rare_side(br->ops[0], false, a);
        for (Inst* phi : j->phis()) {
            if (phi->ops[k_t] == phi->ops[k_e]) continue;
            if (rare_t || rare_e) {
                Inst* v = phi->ops[rare_t ? k_t : k_e];
                Inst* other = phi->ops[rare_t ? k_e : k_t];
                bool counts = v->op == Op::Add && v->ops[0] == other && v->ops[1]->is_const() && contains(j->succs, a);
                if (!counts && v->block == (rare_t ? t : e)
                    && RareChains::on_cycle(phi, v, other, RareChains::reduction(br->ops[0], rare_t)))
                    ok = false;
            }
            Inst *p, *q;
            if (phi->ty == Ty::F32 || phi->ty == Ty::F64) {
                if (phi->ty == Ty::F32 && !floats) ok = false;
                else if (f64_choice(br->ops[0], phi->ops[k_t], phi->ops[k_e], p, q) == Op::Br) {
                    if (!floats || !blend_condition(br->ops[0], phi->ty)) ok = false;
                    ++float_selects;
                }
            } else if (is_vec_ty(phi->ty)) {
                ok = false;
            }
            ++selects;
        }
        if (ok && selects >= 2 && !br->unpredictable)
            for (Inst* phi : j->phis()) {
                int side = phi->ops[k_t] != phi->ops[k_e] ? RareChains::extreme(br->ops[0], phi, k_t, k_e) : 0;
                if (!side) continue;
                bool swap = any_of(j->insts, [&](const Inst* q) {
                    return q->op == Op::Phi && q != phi && q->ops[k_t] == phi->ops[k_e] && q->ops[k_e] == phi->ops[k_t];
                });
                if (swap) continue;
                ok = false;
                break;
            }
        if (ok && selects >= 2 && !br->unpredictable)
            for (const Inst* phi : j->phis())
                for (const Inst* v : {phi->ops[k_t], phi->ops[k_e]})
                    ok &= phi->ops[k_t] == phi->ops[k_e] || v->op != Op::Const || v->ty != Ty::I64
                        || v->imm == i64(i32(v->imm));
        if (!ok || selects > lim.selects || (selects == 0 && !arm_t && !arm_e)
            || (floats && float_selects == 0 && !converts()))
            continue;
        Inst* cond = br->ops[0];
        IRBuilder ab = IRBuilder(f).before_terminator(a);
        if (cond->ty != Ty::I32) cond = ab.cmp(Op::Ne, cond, ab.constant(cond->ty, 0));
        for (Block* arm : {arm_t ? t : nullptr, arm_e ? e : nullptr}) {
            if (!arm) continue;
            Vec<Pair<Inst*, Inst*>> known;
            auto resolve = [&](Inst* o) {
                for (auto& [x, y] : known)
                    if (x == o) return y;
                return o;
            };
            for (Inst* i : arm->insts)
                if (i->op != Op::Br) {
#if FTLC_CUDA
                    i->leave_branch(machine.never_traps);
#else
                    i->drop_ub_flags();
#endif
                    if (!known.empty()) map_operands(i, resolve);
                    if (Inst* same = arm == e && arm_t ? computed_in(a, i) : nullptr) known.push_back({i, same});
                    else a->insert_before_terminator(i);
                }
            arm->truncate(0);
            if (!known.empty())
                for (Inst* phi : j->phis()) map_operands(phi, resolve);
        }
        Vec<Inst*> merged;
        for (Inst* phi : j->phis()) {
            Inst* vt = phi->ops[k_t];
            Inst* ve = phi->ops[k_e];
            Inst* v = vt;
            Inst *p, *q;
            Op op = vt != ve && (phi->ty == Ty::F32 || phi->ty == Ty::F64) ? f64_choice(br->ops[0], vt, ve, p, q) : Op::Br;
            if (op != Op::Br) {
                v = ab.make(op, phi->ty, {p, q});
            } else if (Inst* r = floats && vt != ve ? select_offset(ab, cond, vt, ve, a, j) : nullptr) {
                v = r;
            } else if (vt != ve) {
                v = ab.make(Op::Select, phi->ty, {cond, vt, ve});
            }
            merged.push_back(v);
        }
        usize keep = min(k_t, k_e), drop = max(k_t, k_e);
        for (usize p = 0; p < merged.size(); ++p) {
            Inst* phi = j->insts[p];
            set_operand(phi, keep, merged[p]);
            erase_operand(phi, drop);
        }
        j->preds.set(keep, a);
        j->preds.erase(j->preds.begin() + drop);
        set_form(br, Op::Br, {});
        a->succs = {j};
        for (Block* arm : {t, e})
            if (arm != j) {
                arm->preds.clear();
                arm->succs.clear();
            }
        changed = true;
    }
    if (changed) remove_unreachable(f);
    return changed;
}

bool extreme_update(const Block* s) {
    if (s->preds.size() != 1 || s->succs.size() != 1) return false;
    const Block* a = s->preds[0];
    const Inst* br = a->terminator();
    if (!br || br->op != Op::CondBr || a->succs.size() != 2 || br->unpredictable) return false;
    const Block* j = s->succs[0];
    const Block* o = a->succs[0] == s ? a->succs[1] : a->succs[0];
    const Block* from_o = a;
    if (o != j) {
        if (o->preds.size() != 1 || o->succs.size() != 1 || o->succs[0] != j || o->insts.size() != 1) return false;
        from_o = o;
    }
    usize ks = pred_index(j, s), ko = pred_index(j, from_o);
    if (ks == SIZE_MAX || ko == SIZE_MAX || ks == ko) return false;
    for (const Inst* phi : j->phis()) {
        if (phi->ops[ks] == phi->ops[ko] || RareChains::extreme(br->ops[0], phi, ks, ko) != 1) continue;
        const Inst* seen[16] = {phi->ops[ko]};
        usize n = 1;
        for (usize k = 0; k < n; ++k) {
            const Inst* v = seen[k];
            if (v->op != Op::Phi) {
                if (!v->is_const() && v->block && v->block->loop_depth > 0 && v->block->loop_depth < j->loop_depth)
                    return false;
                continue;
            }
            if (v == phi) continue;
            for (const Inst* o : v->ops)
                if (std::find(seen, seen + n, o) == seen + n) {
                    if (n == 16) return false;
                    seen[n++] = o;
                }
        }
        return true;
    }
    return false;
}

bool fold_branch_selects(Function& f) {
    bool changed = false;
    for (Block* b : f.blocks) {
        Inst* t = b->terminator();
        if (!t || t->op != Op::CondBr || b->succs[0] == b->succs[1]) continue;
        Inst* r = t->ops[0];
        if (r->op == Op::Select && r->ops[1]->is_const() && r->ops[2]->is_const()
            && (r->ops[1]->imm != 0) != (r->ops[2]->imm != 0)) {
            set_operand(t, 0, r->ops[0]);
            if (!r->ops[1]->imm) {
                Block* s0 = b->succs[0];
                b->succs.set(0, b->succs[1]);
                b->succs.set(1, s0);
                if (f32 x = taken_share(t); x >= 0) set_taken_share(t, 1 - x);
            }
            changed = true;
        }
        Inst* c = t->ops[0];
        for (usize k = 0; k < 2; ++k) {
            Block* s = b->succs[k];
            usize ks = pred_index(s, b);
            for (Inst* phi : s->phis()) {
                Inst* x = phi->ops[ks];
                if (x->op == Op::Select && x->ops[0] == c) {
                    set_operand(phi, ks, x->ops[k + 1]);
                    changed = true;
                }
            }
        }
    }
    return changed;
}

namespace {
template <usize N, bool Dedup, class Visit> bool walk_operands(const Inst* from, Visit visit) {
    const Inst* work[N];
    usize n = 0, seen = 0;
    work[n++] = from;
    while (seen < n) {
        const Inst* x = work[seen++];
        if (int v = visit(x); v != 0) {
            if (v > 0) return true;
            continue;
        }
        for (const Inst* o : x->ops)
            if (n < N && !o->is_const() && (!Dedup || std::find(work, work + n, o) == work + n)) work[n++] = o;
    }
    return false;
}
struct LoadedStep {
    static bool chain_op(Op op) { return is_int_alu(op) || op == Op::Mul; }
    static bool reaches(const Inst* from, const Inst* s) {
        return walk_operands<32, true>(from, [&](const Inst* x) {
            return x == s ? 1 : chain_op(x->op) || x->op == Op::Select || x->op == Op::Phi ? 0 : -1;
        });
    }
    static bool loaded(const Inst* c) {
        return walk_operands<16, false>(c, [](const Inst* x) {
            return x->op == Op::Load ? 1 : chain_op(x->op) ? 0 : -1;
        });
    }
    static bool stored_from(const Function& f, Vec<const Inst*>& stores, const Inst* a, const Inst* s) {
        if (stores.empty()) {
            for (const Inst* i : insts_of(f))
                if (i->op == Op::Store) stores.push_back(i);
            if (stores.empty()) stores.push_back(nullptr);
        }
        for (const Inst* i : stores)
            if (i && i->ops[0] == a && reaches(i->ops[1], s)) return true;
        return false;
    }
    static int on_loaded_chain(const Function& f, Vec<const Inst*>& stores, const Inst* c, const Inst* s) {
        struct Item {
            const Inst* v;
            bool loaded;
        };
        Item work[32];
        usize n = 0, seen = 0;
        work[n++] = {c, false};
        while (seen < n) {
            Item it = work[seen++];
            const Inst* x = it.v;
            if (x->op == Op::Phi) {
                if (it.loaded)
                    for (const Inst* o : x->ops)
                        if (reaches(o, s)) return 1;
                continue;
            }
            bool load = x->op == Op::Load;
            if (load && it.loaded && stored_from(f, stores, x->ops[0], s)) return 2;
            if (!load && !chain_op(x->op)) continue;
            for (const Inst* o : x->ops) {
                if (o->is_const() || n == 32) continue;
                bool l = it.loaded || load;
                if (std::none_of(work, work + n, [&](const Item& w) { return w.v == o && w.loaded == l; }))
                    work[n++] = {o, l};
            }
        }
        return 0;
    }
};
}

static bool chased(const Inst* s) {
    for (int k = 1; k <= 2; ++k) {
        const Inst* l = s->ops[k];
        const Inst* p = s->ops[3 - k];
        if (l->op != Op::Load || p->op != Op::Phi) continue;
        if (walk_operands<16, false>(l->ops[0], [&](const Inst* x) {
                return x == p ? 1 : LoadedStep::chain_op(x->op) || x->op == Op::Load ? 0 : -1;
            }))
            return true;
    }
    return false;
}

bool branch_loaded_steps(Function& f) {
#if FTLC_CUDA
    auto candidate = [](const Inst* s) -> const Inst* {
        if (s->op != Op::Select || (s->ty != Ty::I32 && s->ty != Ty::I64)) return nullptr;
        const Inst* cmp = s->ops[0];
        if (is_int_compare(cmp->op) && ((s->ops[1]->is_const() && s->ops[2]->is_const()) || chased(s)))
            return LoadedStep::loaded(cmp) ? cmp : nullptr;
        if (!is_compare(cmp->op)) return nullptr;
        const Inst *load = cmp->ops[0], *key = cmp->ops[1];
        if (key->op == Op::Load) std::swap(load, key);
        if (load->op != Op::Load) return nullptr;
        if (key->op == Op::FTrunc || key->op == Op::FExt) key = key->ops[0];
        const auto fixed = [](const Inst* x) { return x->is_const() || x->op == Op::FConst; };
        if (!fixed(key) && !(key->op == Op::Phi && key->block != s->block && any_of(key->ops, fixed))) return nullptr;
        for (int k : {1, 2}) {
            const Inst* prior = s->ops[k];
            if (prior->op == Op::Phi && prior->block == s->block && contains(prior->ops, s)) return load;
        }
        return nullptr;
#else
    auto candidate = [](const Inst* i) {
        return i->op == Op::Select && (i->ty == Ty::I32 || i->ty == Ty::I64) && is_int_compare(i->ops[0]->op)
            && ((i->ops[1]->is_const() && i->ops[2]->is_const()) || chased(i));
#endif
    };
    bool changed = false;
    Vec<const Inst*> stores;
    bool depths = false;
    bool rescan = false;
    for (usize bi = 0; bi < f.blocks.size(); ++bi) {
        Block* b = f.blocks[bi];
        for (usize k = 0; k < b->insts.size(); ++k) {
            Inst* s = b->insts[k];
#if FTLC_CUDA
            const Inst* source = candidate(s);
            if (!source) continue;
            int chain = LoadedStep::on_loaded_chain(f, stores, source, s);
#else
            if (!candidate(s) || !LoadedStep::loaded(s->ops[0])) continue;
            int chain = LoadedStep::on_loaded_chain(f, stores, s->ops[0], s);
#endif
            if (chain == 0 || (chain == 2 && !s->ops[1]->is_const())) continue;
            if (chain == 2) {
                if (!depths) {
                    compute_rpo(f);
                    compute_dominators(f);
                    compute_loop_depth(f);
                    depths = true;
                    rescan = true;
                }
                if (b->loop_depth == 0) continue;
            }
            Block* t = f.new_block();
            Block* e = f.new_block();
            Block* j = f.new_block();
            j->count = b->count;
            Inst* c = s->ops[0];
            Inst* x = s->ops[1];
            Inst* y = s->ops[2];
            j->set_insts(Vec<Inst*>(b->insts.begin() + k, b->insts.end()));
            b->truncate(k);
            for (Inst* i : j->insts) i->block = j;
            s->set_op(Op::Phi);
            set_operands(s, {x, y});
            usize np = 1;
            for (usize q = 1; q < j->insts.size(); ++q) {
                Inst* i = j->insts[q];
                if (i->op != Op::Select || i->ops[0] != c || i->ops[1]->block == j || i->ops[2]->block == j)
                    continue;
                i->set_op(Op::Phi);
                set_operands(i, {i->ops[1], i->ops[2]});
                j->erase_at(q);
                j->insert_at(np++, i);
            }
            j->succs = b->succs;
            for (Block* q : j->succs) q->preds.replace(b, j);
            IRBuilder(f, b).make(Op::CondBr, Ty::None, {c});
            IRBuilder(f, t).make(Op::Br, Ty::None);
            IRBuilder(f, e).make(Op::Br, Ty::None);
            b->succs = {t, e};
            t->preds = {b}, e->preds = {b};
            t->succs = {j}, e->succs = {j};
            j->preds = {t, e};
            t->loop_depth = e->loop_depth = j->loop_depth = b->loop_depth;
            changed = true;
            break;
        }
        if (rescan) rescan = false, bi = usize(-1);
    }
    return changed;
}

namespace {
struct Recurrence {
    static constexpr int none = -100;
    static int depth(const Inst* x, const Inst* p, const Block* b, int budget) {
        if (x == p) return 0;
        if (x->block != b || budget == 0) return none;
        bool sel = x->op == Op::Select;
        if (!sel && !LoadedStep::chain_op(x->op)) return none;
        int d = none;
        for (const Inst* o : x->ops) d = max(d, o->is_const() ? none : depth(o, p, b, budget - 1));
        return d == none ? none : d + (x->op == Op::Mul ? 3 : 1);
    }
    static bool counted_loop(const Block* b) {
        const Inst* br = b->terminator();
        if (!br || br->op != Op::CondBr || (b->succs[0] != b && b->succs[1] != b)) return false;
        const Inst* c = br->ops[0];
        if (!is_int_compare(c->op)) return false;
        for (int k = 0; k < 2; ++k) {
            const Inst* x = c->ops[k];
            const Inst* bound = c->ops[1 - k];
            if (bound->block == b && !bound->is_const()) continue;
            if (x->op == Op::Add && x->block == b && x->ops[1]->is_const() && x->ops[0]->op == Op::Phi
                && x->ops[0]->block == b)
                return true;
        }
        return false;
    }
    static int rare_side(const Inst* s, auto in) {
        if (!in(s->block)) return -1;
        if (s->op != Op::Select || (s->ty != Ty::I32 && s->ty != Ty::I64)) return -1;
        const Inst* c = s->ops[0];
        if (!is_int_compare(c->op) || c->op == Op::Eq || c->op == Op::Ne || c->block != s->block) return -1;
        int side = -1;
        walk_operands<16, true>(c, [&](const Inst* x) {
            if (x->op == Op::Phi && in(x->block)) {
                int dc = depth(c, x, s->block, 6);
                int d1 = depth(s->ops[1], x, s->block, 6), d2 = depth(s->ops[2], x, s->block, 6);
                const Inst* p_arm = d1 == none ? s->ops[2] : s->ops[1];
                bool threshold = any_of(c->ops, [&](const Inst* o) {
                    return o->is_const() || (o->block != s->block && !in(o->block));
                });
                if ((d1 == none) != (d2 == none) && dc != none && max(dc, max(d1, d2)) + 1 - max(d1, d2) >= 2
                    && (p_arm == x || threshold)
                    && (!compares_pair(c, s->ops[1], s->ops[2]) || RareChains::on_cycle(s, nullptr, x))
                    && any_of(x->ops, [&](const Inst* o) { return LoadedStep::reaches(o, s); }))
                    return side = d1 == none ? 1 : 0, 1;
                return -1;
            }
            return x->block == s->block && (LoadedStep::chain_op(x->op) || x->op == Op::Select) ? 0 : -1;
        });
        return side;
    }
};
}

bool recurrent_select(const Inst* s) {
    const Block* b = s->block;
    return Recurrence::counted_loop(b) && Recurrence::rare_side(s, [b](const Block* x) { return x == b; }) >= 0;
}

bool branch_recurrent_selects(Function& f) {
    bool changed = false;
    Vec<u32> uses;
    Vec<u8> eligible;
    for (Block* b : f.blocks)
        if (Recurrence::counted_loop(b)) {
            if (eligible.size() <= usize(b->id)) eligible.resize(usize(b->id) + 1, 0);
            eligible[b->id] = 1;
        }
    if (eligible.empty()) return false;
    auto in = [&](const Block* x) { return usize(x->id) < eligible.size() && eligible[x->id]; };
    for (usize bi = 0; bi < f.blocks.size(); ++bi) {
        Block* b = f.blocks[bi];
        Inst* c = nullptr;
        int rare = -1;
        for (Inst* i : b->insts)
            if ((rare = Recurrence::rare_side(i, in)) >= 0) {
                c = i->ops[0];
                break;
            }
        if (!c) continue;
        usize k = 0;
        while (b->insts[k]->op != Op::Select || b->insts[k]->ops[0] != c) ++k;
        Block* t = f.new_block();
        Block* j = f.new_block();
        j->count = b->count;
        Vec<Inst*> phis, rest;
        for (usize q = k; q < b->insts.size(); ++q) {
            Inst* i = b->insts[q];
            bool outside = i->op == Op::Select && i->ops[0] == c
                && i->ops[1]->block != j && i->ops[2]->block != j;
            if (outside) {
                i->set_op(Op::Phi);
                Inst* x = i->ops[rare ? 1 : 2];
                Inst* y = i->ops[rare ? 2 : 1];
                set_operands(i, {x, y});
            }
            i->block = j;
            (outside ? phis : rest).push_back(i);
        }
        b->truncate(k);
        j->edit_insts([&](Vec<Inst*>& v) { v = phis, v.insert(v.end(), rest.begin(), rest.end()); });
        j->succs = b->succs;
        for (Block* q : j->succs) q->preds.replace(b, j);
        IRBuilder(f, b).make(Op::CondBr, Ty::None, {c});
        IRBuilder(f, t).make(Op::Br, Ty::None);
        b->succs = rare ? BlockList{t, j} : BlockList{j, t};
        t->preds = {b};
        t->succs = {j};
        j->preds = {t, b};
        t->loop_depth = j->loop_depth = b->loop_depth;
        t->cold = true;
        if (eligible.size() <= usize(j->id)) eligible.resize(usize(j->id) + 1, 0);
        eligible[j->id] = 1;
        if (uses.empty()) count_operand_uses(f, uses);
        for (Inst* phi : phis) {
            Inst* x = phi->ops[0];
            if (x->block != b || uses.size() <= usize(x->id) || uses[x->id] != 1 || is_compare(x->op)
                || !LoadedStep::chain_op(x->op))
                continue;
            b->erase_at(b->index_of(x));
            t->insert_at(0, x);
        }
        for (usize q = 0; rare && q < b->insts.size(); ++q) {
            Inst* i = b->insts[q];
            if (i->op != Op::Add || i->ops[0] == c) continue;
            Inst* bit = i->ops[1];
            bool zx = bit->op == Op::ZExt && bit->ops[0] == c;
            auto reads_i = [&](const Inst* u) { return contains(u->ops, i); };
            if ((bit != c && !zx) || std::any_of(b->insts.begin() + q + 1, b->insts.end(), reads_i)
                || any_of(t->insts, reads_i))
                continue;
            b->erase_at(q);
            IRBuilder tb = IRBuilder(f).before_terminator(t);
            Inst* a = i->ops[0];
            Inst* x1 = tb.make(Op::Add, i->ty, {a, tb.constant(i->ty, 1)});
            i->set_op(Op::Phi);
            set_operands(i, {x1, a});
            for (Inst* p : j->insts)
                for (usize e = 0; p->op == Op::Phi && e < 2; ++e)
                    if (p->ops[e] == i) set_operand(p, e, e == 0 ? x1 : a);
            j->insert_at(0, i);
            if (zx && bit->block == b && uses.size() > usize(bit->id) && uses[bit->id] == 1)
                b->erase_if([&](const Inst* x) { return x == bit; });
            q = SIZE_MAX;
        }
        changed = true;
    }
    return changed;
}

namespace {
struct Linear {
    i64 coef, lo, hi;
};
Optional<Linear> linear_in(const Inst* x, const Inst* p, int depth, int& budget) {
    if (x == p) return Linear{1, 0, 0};
    if (x->is_const()) return Linear{0, x->imm, x->imm};
    if (depth == 0 || --budget < 0 || (x->ty != Ty::I64 && x->ty != Ty::I32)) return std::nullopt;
    auto scaled = [](Optional<Linear> a, i64 c) -> Optional<Linear> {
        if (!a || c <= 0 || c > 64 || a->coef > 64) return std::nullopt;
        i64 lo, hi;
        if (__builtin_mul_overflow(a->lo, c, &lo) | __builtin_mul_overflow(a->hi, c, &hi)) return std::nullopt;
        return Linear{a->coef * c, lo, hi};
    };
    switch (x->op) {
        case Op::Add: {
            auto a = linear_in(x->ops[0], p, depth - 1, budget);
            if (!a) return std::nullopt;
            auto b = linear_in(x->ops[1], p, depth - 1, budget);
            if (!b) return std::nullopt;
            i64 coef, lo, hi;
            if (__builtin_add_overflow(a->coef, b->coef, &coef) | __builtin_add_overflow(a->lo, b->lo, &lo)
                | __builtin_add_overflow(a->hi, b->hi, &hi))
                return std::nullopt;
            return Linear{coef, lo, hi};
        }
        case Op::Shl:
            if (!x->ops[1]->is_const() || x->ops[1]->imm < 0 || x->ops[1]->imm > 6) return std::nullopt;
            return scaled(linear_in(x->ops[0], p, depth - 1, budget), i64{1} << x->ops[1]->imm);
        case Op::Mul:
            if (!x->ops[1]->is_const()) return std::nullopt;
            return scaled(linear_in(x->ops[0], p, depth - 1, budget), x->ops[1]->imm);
        case Op::ZExt:
        case Op::SExt:
            if (is_int_compare(x->ops[0]->op)) return Linear{0, 0, 1};
            return linear_in(x->ops[0], p, depth - 1, budget);
        case Op::Trunc: return linear_in(x->ops[0], p, depth - 1, budget);
        case Op::Select:
        case Op::Phi: {
            if (x->op == Op::Phi && x->block == p->block) return std::nullopt;
            Optional<Linear> r;
            for (usize k = x->op == Op::Select ? 1 : 0; k < x->ops.size(); ++k) {
                auto a = linear_in(x->ops[k], p, depth - 1, budget);
                if (!a || (r && a->coef != r->coef)) return std::nullopt;
                r = r ? Linear{r->coef, min(r->lo, a->lo), max(r->hi, a->hi)} : a;
            }
            return r;
        }
        default: return std::nullopt;
    }
}
}

bool prefetch_tree_descents(Function& f) {
    auto small = [](i64 v) { return v >= -(i64{1} << 16) && v <= i64{1} << 16; };
    auto geometric = [&](const Inst* p, const Inst* v) {
        int budget = 64;
        auto l = linear_in(v, p, 8, budget);
        return l && l->coef >= 2 && small(l->coef) && l->hi > l->lo && small(l->lo) && small(l->hi) ? l : std::nullopt;
    };
    bool any = false;
    for (Block* b : f.blocks)
        for (Inst* i : b->phis())
            if (i->ty == Ty::I64 || i->ty == Ty::I32)
                for (Inst* o : i->ops) any |= o != i && geometric(i, o).has_value();
    if (!any) return false;
    compute_rpo(f);
    compute_dominators(f);
    bool changed = false;
    Vec<Block*> latches, outside, body;
    Vec<u8> mark(f.blocks.size(), 0);
    for (Block* h : f.blocks) {
        loop_entries(h, latches, outside);
        if (latches.empty() || outside.size() != 1) continue;
        body.clear();
        for (Inst* p : h->phis()) {
            if (p->ty != Ty::I64 && p->ty != Ty::I32) continue;
            Optional<Linear> step;
            for (Block* l : latches)
                if (auto s = geometric(p, p->ops[pred_index(h, l)]); s && !step) step = s;
            if (!step) continue;
            Inst* base = nullptr;
            i64 ks = 0, first = 0, last = 0;
            if (body.empty()) {
                loop_body(h, latches, body, mark);
                sort(body, [](Block* a, Block* b) { return a->id < b->id; });
                for (Block* b : body) mark[b->id] = 0;
            }
            for (Block* b : body) {
                if (!dominates(h, b)) continue;
                for (Inst* ld : b->insts) {
                    if (ld->op != Op::Load) continue;
                    AddrForm a = address_form(ld->ops[0]);
                    int budget = 64;
                    auto li = a.idx ? linear_in(a.idx, p, 4, budget) : std::nullopt;
                    if (!li || li->coef < 1 || !small(li->coef) || li->lo != li->hi || !small(li->lo) || !small(a.scale)
                        || !small(a.off) || !a.base->block || a.base->block == h
                        || !dominates(a.base->block, h) || (base && (a.base != base || li->coef * a.scale != ks)))
                        continue;
                    i64 at = (li->coef * step->lo + li->lo) * a.scale + a.off;
                    if (!base) base = a.base, ks = li->coef * a.scale, first = last = at;
                    first = min(first, at), last = max(last, at + (step->hi - step->lo) * ks + ty_size(ld->mem));
                }
            }
            if (!base || last - first > 64) continue;
            IRBuilder ib = IRBuilder(f).after_phis(h);
            i64 m = step->coef * ks;
            for (;;) {
                i64 lo = first + step->lo * m, hi = last + step->hi * m;
                if (hi - lo > 64 || !small(m * step->coef) || !small(lo) || !small(hi)) break;
                first = lo, last = hi, m *= step->coef;
            }
            Inst* wide = p->ty == Ty::I64 ? p : ib.make(Op::SExt, Ty::I64, {p});
            Inst* idx = (m & (m - 1)) == 0 ? ib.make(Op::Shl, Ty::I64, {wide, ib.constant(Ty::I64, std::countr_zero(u64(m)))})
                                           : ib.make(Op::Mul, Ty::I64, {wide, ib.constant(Ty::I64, m)});
            Inst* at = ib.make(Op::Add, Ty::I64, {base, idx});
            for (i64 k = first;; k = min(k + 64, last - 1)) {
                Inst* pf = ib.make(Op::VMem, Ty::None, {ib.offset(at, k)});
            set_imm(pf, 3);
                if (k == last - 1 || last - first <= 16) break;
            }
            changed = true;
        }
    }
    return changed;
}

bool prefetch_search_probes(Function& f) {
    bool sel = false, halving = false;
    for (Inst* i : insts_of(f)) {
        sel |= i->op == Op::Select;
        halving |= i->op == Op::Shr && i->ops[0]->op == Op::Phi && i->ops[1]->is_const(1)
            && contains(i->ops[0]->ops, i);
    }
    if (!sel || !halving) return false;
    compute_rpo(f);
    compute_dominators(f);
    bool changed = false;
    Vec<Block*> latches, outside;
    for (Block* h : f.blocks) {
        loop_entries(h, latches, outside);
        if (latches.size() != 1 || outside.size() != 1) continue;
        UnorderedSet<const Block*> body{h};
        Vec<Block*> work{latches[0]};
        while (!work.empty() && body.size() <= 8) {
            Block* x = take_back(work);
            if (!body.insert(x).second) continue;
            for (Block* p : x->preds) work.push_back(p);
        }
        if (body.size() > 8) continue;
        auto header_phi = [&](const Inst* v) { return v->op == Op::Phi && v->block == h; };
        auto cheap = [&](auto& self, const Inst* v, int depth) -> bool {
            if (v->is_const() || header_phi(v)) return true;
            if (!v->block || !body.contains(v->block)) return v->op != Op::Phi || dominates(v->block, h);
            if (depth == 0 || (v->ty != Ty::I64 && v->ty != Ty::I32)) return false;
#define FTL_CHEAP(b) \
    (b(Op::Add) | b(Op::Sub) | b(Op::Mul) | b(Op::Shl) | b(Op::Shr) | b(Op::And) | b(Op::SExt) | b(Op::ZExt) \
     | b(Op::Trunc))
            return op_in(v->op, FTL_CHEAP(op_bit_lo), FTL_CHEAP(op_bit_hi))
                && std::all_of(v->ops.begin(), v->ops.end(), [&](const Inst* o) { return self(self, o, depth - 1); });
#undef FTL_CHEAP
        };
        auto candidates = [&](auto& self, Inst* v, int k, const Inst*& cond, Vec<Inst*>& out, int depth) -> bool {
            if (cheap(cheap, v, 6)) {
                if (!contains(out, v)) out.push_back(v);
                return out.size() <= 2;
            }
            if (depth == 0 || !v->block || !body.contains(v->block) || header_phi(v)) return false;
            if (v->op == Op::Select) {
                if (!cond) cond = v->ops[0];
                return v->ops[0] == cond && self(self, v->ops[k == 0 ? 1 : 2], k, cond, out, depth - 1);
            }
            if (v->op != Op::Phi) return false;
            for (Inst* o : v->ops)
                if (!self(self, o, k, cond, out, depth - 1)) return false;
            return true;
        };
        auto reads = [&](auto& self, const Inst* v, const Inst* ld, int depth) -> bool {
            if (v == ld) return true;
            if (depth == 0 || !v->block || !body.contains(v->block) || v->op == Op::Phi) return false;
            return any_of(v->ops, [&](const Inst* o) { return self(self, o, ld, depth - 1); });
        };
        usize latch_at = pred_index(h, latches[0]);
        for (const Block* b : f.blocks) {
            if (!body.contains(b)) continue;
            for (Inst* ld : b->insts) {
                if (ld->op != Op::Load || !cheap(cheap, ld->ops[0], 6)) continue;
                Vec<Inst*> phis;
                Vec<Vec<Inst*>> per[2];
                const Inst* cond = nullptr;
                for (Inst* p : h->phis()) {
                    const Inst* c0 = cond;
                    Vec<Inst*> c[2];
                    bool ok = true;
                    for (int k = 0; k < 2 && ok; ++k) ok = candidates(candidates, p->ops[latch_at], k, cond, c[k], 6);
                    if (!ok) {
                        cond = c0;
                        continue;
                    }
                    phis.push_back(p);
                    for (int k = 0; k < 2; ++k) per[k].push_back(std::move(c[k]));
                }
                if (!cond || !reads(reads, cond, ld, 6)) continue;
                Vec<Vec<Inst*>> tuples;
                bool ok = true;
                for (int k = 0; k < 2 && ok; ++k) {
                    Vec<Vec<Inst*>> part{{}};
                    for (const Vec<Inst*>& vs : per[k]) {
                        if (part.size() * vs.size() > 2) {
                            ok = false;
                            break;
                        }
                        Vec<Vec<Inst*>> grown;
                        for (const Vec<Inst*>& t : part)
                            for (Inst* v : vs) {
                                grown.push_back(t);
                                grown.back().push_back(v);
                            }
                        part = std::move(grown);
                    }
                    if (!ok) break;
                    for (Vec<Inst*>& t : part)
                        if (!contains(tuples, t)) tuples.push_back(std::move(t));
                    ok = tuples.size() <= 2;
                }
                if (!ok || tuples.size() != 2) continue;
                auto uses = [&](auto& self, const Inst* v, const Inst* p, int depth) -> bool {
                    if (v == p) return true;
                    if (depth == 0 || header_phi(v) || !v->block || !body.contains(v->block)) return false;
                    return any_of(v->ops, [&](const Inst* o) { return self(self, o, p, depth - 1); });
                };
                usize differ = 0;
                bool read = false;
                for (usize j = 0; j < phis.size(); ++j)
                    if (tuples[0][j] != tuples[1][j]) ++differ, read = uses(uses, ld->ops[0], phis[j], 7);
                if (differ != 1 || !read) continue;
                bool halves = false;
                for (Inst* p : phis) {
                    const Inst* nv = p->ops[latch_at];
                    halves |= nv->op == Op::Shr && nv->ops[0] == p && nv->ops[1]->is_const(1)
                        && uses(uses, ld->ops[0], p, 7);
                }
                if (!halves) continue;
                IRBuilder ib = IRBuilder(f).after_phis(h);
                auto clone = [&](auto& self, Inst* v, UnorderedMap<const Inst*, Inst*>& phis,
                                 UnorderedMap<const Inst*, Inst*>& memo) -> Inst* {
                    if (header_phi(v)) {
                        auto it = phis.find(v);
                        return it == phis.end() ? nullptr : it->second;
                    }
                    if (v->is_const() || !v->block || !body.contains(v->block)) return v;
                    if (auto it = memo.find(v); it != memo.end()) return it->second;
                    Vec<Inst*> ops;
                    for (Inst* o : v->ops) {
                        Inst* c = self(self, o, phis, memo);
                        if (!c) return nullptr;
                        ops.push_back(c);
                    }
                    Inst* r = ops.size() == 1 ? ib.make(v->op, v->ty, {ops[0]}) : ib.make(v->op, v->ty, {ops[0], ops[1]});
                    set_imm(r, v->imm);
                    memo[v] = r;
                    return r;
                };
                UnorderedMap<const Inst*, Inst*> same, top;
                for (Inst* p : h->insts)
                    if (p->op == Op::Phi) same[p] = p;
                Inst* pfs[2] = {};
                for (int k = 0; k < 2 && ok; ++k) {
                    UnorderedMap<const Inst*, Inst*> there, memo;
                    for (usize j = 0; j < phis.size(); ++j) there[phis[j]] = clone(clone, tuples[k][j], same, top);
                    pfs[k] = clone(clone, ld->ops[0], there, memo);
                    ok = pfs[k] != nullptr;
                }
                if (!ok) goto next_loop;
                for (Inst* a : pfs) {
                    Inst* pf = ib.make(Op::VMem, Ty::None, {a});
                    set_imm(pf, 3);
                }
                changed = true;
                goto next_loop;
            }
        }
    next_loop:;
    }
    return changed;
}

}
