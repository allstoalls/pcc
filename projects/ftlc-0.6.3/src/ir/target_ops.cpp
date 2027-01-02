// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "ir/builder.h"
#include "ir/neon_vops.h"
#include "ir/passes.h"
#include "ir/util.h"

namespace Ftl::IR {

#if defined(FTL_ARCH_A64)
#include "arch/a64/fp_to_int.h"
#endif

static bool is_shift(const Inst* i) { return i->op == Op::Shl || i->op == Op::Shr || i->op == Op::Sar || i->op == Op::Rotl; }
static bool is_sign(const Inst* s, const Inst* v) {
    if (v->is_const()) return false;
    if (s->op == Op::Sar) return s->ops[0] == v && s->ops[1]->is_const(63);
    if (s->op == Op::Sub && s->ops[0]->is_const(0)) s = s->ops[1];
    else if (s->op == Op::Neg) s = s->ops[0];
    else return false;
    if (s->op == Op::Shr) return s->ops[0] == v && s->ops[1]->is_const(63);
    if (s->op == Op::ZExt) s = s->ops[0];
    return s->op == Op::Slt && s->ops[0] == v && s->ops[1]->is_const(0);
}
static bool form_signed_mulh(Function& f, Block* b, usize& k) {
    Inst* i = b->insts[k];
    Vec<Inst*> leaves, work{i};
    while (!work.empty() && leaves.size() < 8) {
        Inst* x = take_back(work);
        if (x->op == Op::Add && x->ty == Ty::I64 && (x == i || work.size() + leaves.size() < 6)) work.push_back(x->ops[0]), work.push_back(x->ops[1]);
        else leaves.push_back(x);
    }
    if (!work.empty() || leaves.size() < 2) return false;
    for (Inst* h : leaves) {
        if (h->op != Op::MulHU || h->ty != Ty::I64) continue;
        Inst *x = h->ops[0], *y = h->ops[1];
        if (x->is_const()) swap(x, y);
        Inst *p = nullptr, *q = nullptr;
        for (Inst* m : leaves)
            if (m->op == Op::Mul)
                for (int s : {0, 1})
                    if (!p && m->ops[s] == y && is_sign(m->ops[1 - s], x)) p = m;
                    else if (!q && m != p && m->ops[s] == x && is_sign(m->ops[1 - s], y)) q = m;
        if (!p || (!q && !(y->is_const() && y->imm >= 0))) continue;
        IRBuilder ib = IRBuilder(f).at(b, k);
        Inst* sum = ib.make(Op::MulHS, Ty::I64, {x, y});
        for (Inst* l : leaves)
            if (l != h && l != p && l != q) sum = ib.make(Op::Add, Ty::I64, {sum, l});
        set_form(i, sum->op, {sum->ops[0], sum->ops[1]});
        k = b->index_of(i);
        return true;
    }
    return false;
}
bool drop_shift_masks(Function& f) {
    bool changed = false, high = any_of(f.blocks, [](const Block* b) { return any_of(b->insts, [](const Inst* i) { return i->op == Op::MulHU; }); });
    Vec<u32> uses;
    for (Block* b : f.blocks)
        for (usize k = 0; k < b->insts.size(); ++k) {
            Inst* i = b->insts[k];
            if (is_shift(i) && (i->ty == Ty::I32 || i->ty == Ty::I64) && !i->ops[1]->is_const()) {
                i64 w = i->ty == Ty::I64 ? 64 : 32;
                if (Inst* c = i->ops[1]; i->op == Op::Shr && w == 64 && i->ops[0]->is_const() && i->ops[0]->imm >= 0 && c->op == Op::Select
                    && c->ops[0]->op == Op::Ult && c->ops[0]->ops[0] == c->ops[1] && c->ops[0]->ops[1]->is_const(64) && c->ops[2]->is_const(63)) {
                    Inst* x = IRBuilder(f).at(b, k).make(Op::Shr, Ty::I64, {i->ops[0], c->ops[1]});
                    set_form(i, Op::Select, {c->ops[0], x, IRBuilder(f).entry_const(Ty::I64, 0)});
                    k = b->index_of(i);
                    changed = true;
                    continue;
                }
                Inst *y = i->ops[1], *z = y->op == Op::ZExt || y->op == Op::SExt ? y->ops[0] : y;
                bool negate = false;
                for (Inst* was = nullptr; was != z;) {
                    was = z;
                    if (z->op == Op::And && z->ops[1]->is_const() && (z->ops[1]->imm & (w - 1)) == w - 1) z = z->ops[0];
                    else if (z->op == Op::Add && z->ops[1]->is_const() && z->ops[1]->imm % w == 0) z = z->ops[0];
                }
                if (z->op == Op::Sub && z->ops[0]->is_const() && z->ops[0]->imm % w == 0) z = z->ops[1], negate = true;
                if (z->is_const() || (z == y && !negate) || (!negate && z == y->ops[0] && y->op != Op::And && y->op != Op::Add)) continue;
                IRBuilder ib = IRBuilder(f).at(b, k);
                if (negate) z = ib.make(Op::Neg, z->ty, {z});
                if (z->ty != y->ty) z = ib.make(Op::ZExt, y->ty, {z});
                set_operand(i, 1, z);
                k = b->index_of(i);
                changed = true;
            } else if (high && i->op == Op::Add && i->ty == Ty::I64) {
                changed |= form_signed_mulh(f, b, k);
            } else if ((i->op == Op::Eq || i->op == Op::Ne) && i->ops[1]->is_const(0) && i->ops[0]->op == Op::And && i->ops[0]->block == b) {
                Inst* a = i->ops[0];
                for (usize s : {0, 1}) {
                    Inst* one = a->ops[s];
                    if (one->op != Op::Shl || !one->ops[0]->is_const(1) || one->ops[1]->is_const() || one->block != b || a->ops[1 - s] == one) continue;
                    if (uses.empty()) count_operand_uses(f, uses);
                    if (usize(a->id) >= uses.size() || usize(one->id) >= uses.size() || uses[a->id] != 1) break;
                    for (Block* arm : b->succs)
                        if (auto u = std::ranges::find_if(arm->insts, [&](const Inst* x) { return contains(x->ops, one); });
                            uses[one->id] == 2 && arm->preds.size() == 1 && u != arm->insts.end() && (*u)->ops.size() == 2) {
                            Inst* reader = *u;
                            set_operand(
                                reader, reader->ops[0] != one, IRBuilder(f).before(reader).make(Op::Shl, one->ty, {one->ops[0], one->ops[1]})),
                                uses[one->id] = 1;
                        }
                    if (uses[one->id] != 1) break;
                    usize at = b->index_of(a);
                    IRBuilder ib = IRBuilder(f).at(b, at);
                    Inst* x = ib.make(Op::Shr, a->ty, {a->ops[1 - s], one->ops[1]});
                    set_operands(a, {x, ib.entry_const(a->ty, 1)});
                    k = b->index_of(i);
                    changed = true;
                    break;
                }
            }
        }
    return changed;
}
bool merge_equal_addresses(Function& f) {
    InstMap<Inst*> same(f, nullptr);
    UnorderedMap<u64, Inst*> seen;
    bool changed = false;
    for (Block* b : f.blocks) {
        seen.clear();
        for (Inst* i : b->insts) {
            for (usize k = 0; k < i->ops.size(); ++k)
                if (Inst* s = same[i->ops[k]]) set_operand(i, k, s);
            if (i->op != Op::Add && i->op != Op::Shl && i->op != Op::SExt) continue;
            u64 key = u64(i->op) * 31 + u64(i->ty);
            for (const Inst* o : i->ops) key = key * 0x9E3779B97F4A7C15ull + (o->is_const() ? u64(o->imm) << 1 : u64(o->id) << 1 | 1);
            Inst*& first = seen[key];
            auto equal = [](const Inst* x, const Inst* y) { return x == y || (x->is_const() && y->is_const() && x->imm == y->imm && x->ty == y->ty); };
            if (first && first->op == i->op && first->ty == i->ty && first->imm == i->imm && first->ops.size() == i->ops.size()
                && equal(first->ops[0], i->ops[0]) && (i->ops.size() < 2 || equal(first->ops[1], i->ops[1]))) {
                first->nsw &= i->nsw;
                same[i] = first, changed = true;
            } else {
                first = i;
            }
        }
    }
    if (!changed) return false;
    for (Inst* i : insts_of(f))
        for (usize k = 0; k < i->ops.size(); ++k)
            if (Inst* s = same[i->ops[k]]) set_operand(i, k, s);
    return true;
}
bool compare_tested_bits(Function& f) {
    bool changed = false;
    Vec<u32> uses;
    for (Block* b : f.blocks)
        for (usize k = 0; k < b->insts.size(); ++k) {
            Inst* i = b->insts[k];
            auto single = [&](const Inst* x) {
                if (uses.empty()) count_operand_uses(f, uses);
                return usize(x->id) < uses.size() && uses[x->id] == 1;
            };
            if (const Inst* m = i->op == Op::Splat && !i->imm ? i->ops[0] : nullptr; m && m->op == Op::Mul && m->ty == Ty::I32)
                for (auto [ext, times, lane] : {std::tuple{Op::ZExt8, 0x01010101, Ty::I8}, {Op::ZExt16, 0x00010001, Ty::I16}})
                    if (m->ops[1]->is_const(times) && m->ops[0]->op == ext) set_operand(i, 0, m->ops[0]->ops[0]), i->mem = lane, touch(i), changed = true;
            for (int w = 1; w < 4 && i->op == Op::VOp && (i->imm & ~vop_vex) == x86_vop_pmull(w == 1, false); w += w)
                for (int n : {0, 1}) {
                    Inst *e = i->ops[n], *s = i->ops[1 - n];
                    if (e->op != Op::VOp || e->ops.size() != 1 || s->op != Op::Splat || s->imm || !s->ops[0]->is_const()
                        || i64(ty_size(i->mem)) != 2 * w || !single(e))
                        continue;
                    auto extends = [&](bool sign) {
                        return (e->imm & ~vop_vex) == x86_vop_pmovx_xmm(sign, w == 1 ? 0 : 3) || e->imm == neon_vop_extend_high(!sign, w - 1);
                    };
                    i64 factor = i32(s->ops[0]->imm), top = i64{1} << (8 * w);
                    if (!(extends(true) && factor >= -top / 2 && factor < top / 2) && !(extends(false) && factor >= 0 && factor < top)) continue;
                    usize at = s->block->index_of(s);
                    Inst* narrow = at ? s->block->insts[at - 1] : nullptr;
                    if (Ty lane = w == 1 ? Ty::I8 : Ty::I16; !narrow || narrow->op != Op::Splat || narrow->ops[0] != s->ops[0] || narrow->mem != lane)
                        narrow = IRBuilder(f).before(s).make(Op::Splat, Ty::V128, {s->ops[0]}), narrow->mem = lane;
                    Inst* x = IRBuilder(f).before(i).make(Op::VOp, Ty::V128, {narrow});
                    x->imm = e->imm, x->mem = e->mem, set_operand(i, 1 - n, x), changed = true;
                    break;
                }
            for (int lane = 0; lane < 3 && i->op == Op::VOp && i->ops.size() == 2; ++lane) {
                i64 k = i->imm >> vop_imm_shift & 255;
                if (!k || i->imm != neon_vop_shift_narrow(lane, k)) continue;
                auto half = [&](const Inst* x) {
                    const Inst* s = x->op == Op::Add && ty_size(x->mem) == 2u << lane ? x->ops[1] : nullptr;
                    return s && s->op == Op::Splat && !s->imm && s->mem == x->mem && s->ops[0]->is_const(i64{1} << (k - 1));
                };
                if (half(i->ops[0]) && half(i->ops[1])) set_operands(i, {i->ops[0]->ops[0], i->ops[1]->ops[0]}), i->imm |= 1 << 7, touch(i), changed = true;
            }
            if (i->op == Op::FMul && i->ops[1]->op == Op::FConst && (i->ops[0]->op == Op::SIToF || i->ops[0]->op == Op::UIToF)
                && !i->ops[0]->imm && i->ops[0]->ty == i->ty && single(i->ops[0])) {
                Inst* n = i->ops[0];
                int e = 0;
                f64 m = std::frexp(i->ops[1]->fimm, &e);
                if (m == 0.5 && e <= 0 && 1 - e <= (n->ops[0]->ty == Ty::I64 ? 64 : 32)) {
                    set_form(i, n->op, {n->ops[0]});
                    set_imm(i, 1 - e);
                    changed = true;
                }
                continue;
            }
            if ((i->op == Op::Eq || i->op == Op::Ne) && i->ops[1]->is_const(0) && i->ops[0]->op == Op::Or && i->ops[0]->block == b) {
                Vec<Inst*> parts, work{i->ops[0]};
                bool all = true;
                while (!work.empty() && parts.size() < 5) {
                    Inst* x = take_back(work);
                    if (!(all = single(x) && x->block == b)) break;
                    if (x->op == Op::Or) work.push_back(x->ops[1]), work.push_back(x->ops[0]);
                    else if (x->op == Op::Xor && !x->ops[1]->is_const()) parts.push_back(x);
                    else {
                        all = false;
                        break;
                    }
                }
                if (!all || !work.empty() || parts.size() < 2 || parts.size() > 4) continue;
                IRBuilder ib = IRBuilder(f).at(b, k);
                Inst* sum = nullptr;
                for (Inst* x : parts) {
                    Inst* c = ib.cmp(i->op, x->ops[0], x->ops[1]);
                    sum = sum ? ib.make(i->op == Op::Eq ? Op::And : Op::Or, Ty::I32, {sum, c}) : c;
                }
                set_form(i, sum->op, {sum->ops[0], sum->ops[1]});
                k = b->index_of(i);
                changed = true;
                continue;
            }
            if (i->op != Op::CondBr && i->op != Op::Select) continue;
            Inst* a = i->ops[0];
            if (a->op != Op::And || a->block != b || !a->ops[1]->is_const() || (a->ty != Ty::I32 && a->ty != Ty::I64)
                || !std::has_single_bit(a->ty == Ty::I32 ? u64(u32(a->ops[1]->imm)) : u64(a->ops[1]->imm)))
                continue;
            if (!single(a)) continue;
            IRBuilder ib = IRBuilder(f).at(b, k);
            set_operand(i, 0, ib.cmp(Op::Ne, a, ib.entry_const(a->ty, 0)));
            k = b->index_of(i);
            changed = true;
        }
    return changed;
}

bool lower_target_ops(Function& f, bool optimized) {
    TargetOps ops = target_ops();
    if (ops.all() && (!target_fp_to_int_saturates || none_of(f.blocks, [](const Block* b) { return any_of(b->insts, [](const Inst* i) { return i->op == Op::FToSI; }); }))) return false;
    auto expand_mulh = [](IRBuilder& ib, Inst* i) {
        Inst* x = i->ops[0];
        Inst* y = i->ops[1];
        Inst* m32 = ib.constant(Ty::I64, 0xffffffffll);
        Inst* s32 = ib.constant(Ty::I64, 32);
        auto op = [&](Op o, Inst* a, Inst* b) { return ib.make(o, Ty::I64, {a, b}); };
        Inst* xl = op(Op::And, x, m32);
        Inst* xh = op(Op::Shr, x, s32);
        Inst* yl = op(Op::And, y, m32);
        Inst* yh = op(Op::Shr, y, s32);
        Inst* p1 = op(Op::Mul, xl, yh);
        Inst* p2 = op(Op::Mul, xh, yl);
        Inst* carry = op(Op::Shr, op(Op::Mul, xl, yl), s32);
        Inst* mid = op(Op::Add, carry, op(Op::And, p1, m32));
        mid = op(Op::Add, mid, op(Op::And, p2, m32));
        Inst* hi = op(Op::Mul, xh, yh);
        hi = op(Op::Add, hi, op(Op::Shr, p1, s32));
        hi = op(Op::Add, hi, op(Op::Shr, p2, s32));
        if (i->op == Op::MulHU) {
            set_form(i, Op::Add, {hi, op(Op::Shr, mid, s32)});
            return;
        }
        Inst* s63 = ib.constant(Ty::I64, 63);
        hi = op(Op::Add, hi, op(Op::Shr, mid, s32));
        hi = op(Op::Sub, hi, op(Op::And, op(Op::Sar, x, s63), y));
        set_form(i, Op::Sub, {hi, op(Op::And, op(Op::Sar, y, s63), x)});
    };
    auto to_u64 = [](const Inst* i) -> Inst* {
        auto converts = [](const Inst* c) { return c->op == Op::FToSI && c->ty == Ty::I64 && c->imm != fp_to_u64; };
        for (usize k : {0, 1}) {
            Inst* low = i->ops[k];
            const Inst* both = i->ops[1 - k];
            if (!converts(low) || both->op != Op::And) continue;
            for (usize j : {0, 1}) {
                const Inst *hi = both->ops[j], *sign = both->ops[1 - j];
                if (sign->op != Op::Sar || sign->ops[0] != low || !sign->ops[1]->is_const(63) || !converts(hi)) continue;
                const Inst *d = hi->ops[0], *x = low->ops[0];
                f64 bias = d->op == Op::FAdd ? -0x1p63 : 0x1p63;
                if ((d->op == Op::FSub || d->op == Op::FAdd)
                    && (d->ops[0] == x || (d->ops[0]->op == Op::FExt && d->ops[0]->ops[0] == x))
                    && d->ops[1]->op == Op::FConst && d->ops[1]->fimm == bias)
                    return low->ops[0];
            }
        }
        return nullptr;
    };
    auto has = [&](Op o) {
        return any_of(f.blocks, [&](const Block* b) {
            return any_of(b->insts, [&](const Inst* i) { return i->op == o; });
        });
    };
    bool changed = false;
    if (!ops.overflow_flags && has(Op::Ovf)) expand_ovf(f), changed = true;
    for (Block* b : f.blocks)
        for (usize k = 0; k < b->insts.size(); ++k) {
            Inst* i = b->insts[k];
            usize before = b->insts.size();
            IRBuilder ib = IRBuilder(f).at_index(b, k);
            if ((i->op == Op::MulHU || i->op == Op::MulHS) && !ops.mulh && i->ty == Ty::I64) {
                expand_mulh(ib, i);
            } else if ((i->op == Op::FMin || i->op == Op::FMax) && !ops.min_x86) {
                Inst* c = ib.cmp(i->op == Op::FMin ? Op::FLt : Op::FGt, i->ops[0], i->ops[1]);
                set_form(i, Op::Select, {c, i->ops[0], i->ops[1]});
            } else if (Inst* x = (target_has_fp_to_u64 || target_fp_to_int_saturates) && i->op == Op::Or && i->ty == Ty::I64 ? to_u64(i) : nullptr) {
                set_form(i, Op::FToSI, {x});
                set_imm(i, fp_to_u64);
            } else continue;
            k += b->insts.size() - before;
            changed = true;
        }
#if defined(FTL_ARCH_A64)
    lower_fp_to_int(f, optimized, changed);
#endif
    if (changed) canonicalize_constants(f);
    return changed;
}

}
