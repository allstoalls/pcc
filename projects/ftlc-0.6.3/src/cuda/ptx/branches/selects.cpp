// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "cuda/ptx/device.h"

namespace Ftl::Ptx {

static bool truth_value(const Inst* i, int depth = 0) {
    if (i->ty != Ty::I32) return false;
    if (is_compare(i->op)) return true;
    return (i->op == Op::And || i->op == Op::Or || i->op == Op::Xor) && depth < 6 && truth_value(i->ops[0], depth + 1)
        && truth_value(i->ops[1], depth + 1);
}

static void join_conditions(Function& f) {
    for (Block* b : f.blocks)
        for (usize k = 0; k < b->insts.size(); ++k) {
            Inst* i = b->insts[k];
            if (i->op != Op::Select || i->ty != Ty::I32 || !truth_value(i->ops[0])) continue;
            for (usize s = 1; s < 3; ++s) {
                Inst *q = i->ops[s], *c = i->ops[3 - s];
                if (!truth_value(q) || !c->is_const() || (c->imm != 0 && c->imm != 1)) continue;
                Inst* p = i->ops[0];
                const bool direct = (c->imm == 1) == (s == 2);
                if (!direct) {
                    IRBuilder ib = IRBuilder(f).at(b, k);
                    Inst* zero = ib.entry_const(Ty::I32, 0);
                    p = ib.make(Op::Eq, Ty::I32, {p, zero});
                }
                set_form(i, c->imm ? Op::Or : Op::And, {p, q});
                break;
            }
        }
}

static void count_conditions(Function& f) {
    join_conditions(f);
    Vec<u32> uses;
    for (Block* b : f.blocks)
        for (usize k = 0; k < b->insts.size(); ++k) {
            Inst* i = b->insts[k];
            if ((i->op != Op::Add && i->op != Op::Sub) || i->ty != Ty::I32) continue;
            for (usize s = i->op == Op::Add ? 0 : 1; s < 2; ++s) {
                Inst *c = i->ops[s], *x = i->ops[1 - s];
                if (!truth_value(c) || x->is_const() || truth_value(x)) continue;
                if (uses.empty()) count_operand_uses(f, uses);
                if (usize(c->id) >= uses.size() || uses[usize(c->id)] != 1) continue;
                IRBuilder ib = IRBuilder(f).at(b, k);
                Inst* one = ib.entry_const(Ty::I32, i->op == Op::Add ? 1 : -1);
                Inst* t = ib.make(Op::Add, Ty::I32, {x, one});
                set_form(i, Op::Select, {c, t, x});
                i->nsw = false;
                break;
            }
        }
}

static bool settle_choices(Function& f) {
    compute_rpo(f);
    compute_dominators(f);
    bool any = false;
    for (Block* b : f.blocks)
        for (usize at = 0; at < b->insts.size(); ++at) {
            Inst* i = b->insts[at];
            if (i->op != Op::Select || b->rpo < 0) continue;
            Inst* c = i->ops[0];
            bool no = false;
            if ((c->op == Op::Ne || c->op == Op::Eq) && c->ops[1]->is_const() && c->ops[1]->imm == 0)
                no = c->op == Op::Eq, c = c->ops[0];
            if (c->op != Op::Phi || !std::ranges::all_of(c->ops, [](const Inst* o) { return o->is_const(); })) continue;
            Block* j = c->block;
            Vec<Inst*> v;
            for (usize e = 0; e < c->ops.size(); ++e) {
                Inst* o = i->ops[(c->ops[e]->imm != 0) != no ? 1 : 2];
                if (o->op == Op::Phi && o->block == j) o = o->ops[e];
                else if (o->block && !o->is_const() && (o->block == j || !dominates(o->block, j))) break;
                if (o == i) break;
                v.push_back(o);
            }
            if (v.size() != c->ops.size()) continue;
            b->erase_at(at);
            set_form(i, Op::Phi, {});
            for (Inst* o : v) add_operand(i, o);
            j->insert_at(0, i);
            if (j != b) --at;
            any = true;
        }
    return any;
}

static bool choose_sums(Function& f) {
    compute_rpo(f);
    Replacer rp(f);
    Vec<u32> uses;
    count_operand_uses(f, uses);
    auto once = [&](const Inst* v) { return usize(v->id) < uses.size() && uses[usize(v->id)] == 1; };
    auto not_zero = [](const Inst* v) { return v->is_const() && v->imm; };
    auto arms_meet = [](const Block* b) {
        return b->preds.size() == 2 && std::ranges::all_of(b->preds, [&](const Block* p) {
            return p->succs.size() == 1 && b->rpo > p->rpo;
        });
    };
    bool any = false;
    for (Block* b : f.blocks)
        for (usize k = 0; k < b->insts.size(); ++k) {
            Inst* i = b->insts[k];
            if (i->ty != Ty::I32 || i->ops.size() != 2) continue;
            for (usize s = 0; s < 2; ++s) {
                Inst *c = i->ops[s], *x = i->ops[1 - s];
                if (x->is_const() || c->is_const() || !once(c)) continue;
                IRBuilder ib = IRBuilder(f).at(b, k);
                if (i->op == Op::Add && c->op == Op::Select && not_zero(c->ops[1]) && not_zero(c->ops[2])) {
                    Inst* first = ib.make(Op::Add, Ty::I32, {x, c->ops[1]});
                    Inst* second = ib.make(Op::Add, Ty::I32, {x, c->ops[2]});
                    set_form(i, Op::Select, {c->ops[0], first, second});
                    i->nsw = false;
                } else if ((i->op == Op::Ne || i->op == Op::Eq) && truth_value(c) && x->ty == Ty::I32 && !truth_value(x)
                    && known_umax(x) <= 1) {
                    Inst* zero = ib.constant(Ty::I32, 0);
                    set_operand(i, 1 - s, ib.make(Op::Ne, Ty::I32, {x, zero}));
                } else if (i->op == Op::Add && c->op == Op::Phi && c->block == b && x->block != b && arms_meet(b)
                    && std::ranges::all_of(c->ops, not_zero)) {
                    for (usize p = 0; p < 2; ++p) {
                        IRBuilder in_arm = IRBuilder(f).before_terminator(b->preds[p]);
                        set_operand(c, p, in_arm.make(Op::Add, Ty::I32, {x, c->ops[p]}));
                    }
                    rp.set(i, c), kill(i), any = true;
                    break;
                } else continue;
                k = b->index_of(i), any = true;
                break;
            }
        }
    if (any) rp.apply(f, true);
    return any;
}

static bool test_when_needed(Function& f) {
    const auto from_asm = [](const Inst* v) {
        return v->op == Op::Call && v->callee && v->callee->name.starts_with("__ftl_device_asm");
    };
    Vec<u32> uses;
    count_operand_uses(f, uses);
    Replacer rp(f);
    Vec<Pair<Inst*, Inst*>> tests;
    for (Block* b : f.blocks)
        for (usize k = 0, n = b->count_leading(Op::Phi); k < n; ++k) {
            Inst* phi = b->insts[k];
            const Inst* first = phi->ops[0];
            if (!is_int_compare(first->op) || !first->ops[1]->is_const()) continue;
            if (!std::ranges::all_of(phi->ops, [&](const Inst* t) {
                return t->op == first->op && uses[t->id] == 1 && from_asm(t->ops[0])
                    && t->ops[1]->ty == first->ops[1]->ty && t->ops[1]->is_const(first->ops[1]->imm);
            }))
                continue;
            Inst* test = IRBuilder(f).after_phis(b).make(first->op, Ty::I32, {phi, first->ops[1]});
            for (usize j = 0; j < phi->ops.size(); ++j) set_operand(phi, j, phi->ops[j]->ops[0]);
            phi->ty = test->ops[1]->ty;
            rp.set(phi, test), tests.push_back({test, phi});
        }
    if (tests.empty()) return false;
    rp.apply(f, true);
    for (const auto& [test, phi] : tests) set_operand(test, 0, phi);
    return true;
}

static bool choose_behind_arm(Function& f) {
    constexpr usize largest_arm = 8;
    Vec<u32> uses;
    count_operand_uses(f, uses);
    Replacer rp(f);
    bool any = false;
    for (Block* a : f.blocks) {
        if (a->preds.size() != 1 || a->succs.size() != 1 || a->insts.size() > largest_arm) continue;
        Block *b = a->preds[0], *join = a->succs[0];
        if (join == a || join == b || join->preds.size() != 2 || !contains(b->succs, join)
            || b->succs[0] == b->succs[1])
            continue;
        if (none_of(a->insts, [](const Inst* i) { return i->op == Op::Load; })
            || any_of(a->insts, [](const Inst* i) { return has_side_effects(i->op) && !is_terminator(i->op); }))
            continue;
        const usize in = pred_index(join, a);
        Vec<Inst*> phis;
        Inst *test = nullptr, *sum = nullptr;
        usize keeps = 0;
        auto fits = [&](Inst* p) {
            Inst *s = p->ops[in], *old = p->ops[1 - in];
            if (s == old) return true;
            if (s->op != Op::Select || s->block != a || uses[usize(s->id)] != 1 || s->ops[0]->block != a
                || !is_boolean(s->ops[0]))
                return false;
            const usize k = s->ops[1] == old ? 1 : 2;
            if (s->ops[k] != old || (test && (test != s->ops[0] || keeps != k))) return false;
            test = s->ops[0], keeps = k, phis.push_back(p);
            Inst* made = s->ops[3 - k];
            if (made->block != a || made->is_const() || made->op == Op::FConst) return true;
            const bool from_before = std::ranges::all_of(made->ops, [&](const Inst* o) {
                return o->block != a || o->is_const();
            });
            if (sum || made->op != Op::Add || !from_before) return false;
            sum = made;
            return true;
        };
        bool good = true;
        for (Inst* p : join->phis()) good = good && fits(p);
        if (!good || !test) continue;
        Inst* flag = f.new_inst(Op::Phi, Ty::I32);
        join->insert_at(0, flag);
        IRBuilder entry(f);
        for (usize k = 0; k < 2; ++k) add_operand(flag, k == in ? test : entry.entry_const(Ty::I32, keeps == 1));
        IRBuilder ib = IRBuilder(f).after_phis(join);
        Inst* holds = ib.cmp(Op::Ne, flag, entry.entry_const(Ty::I32, 0));
        auto before_arm = [&](Inst* i) {
            if (i->block == a) a->erase_inst(i), b->insert_before_terminator(i);
        };
        for (Inst* p : phis) {
            const Inst* s = p->ops[in];
            for (usize k = 1; k < 3; ++k) {
                if (s->ops[k] == sum) std::ranges::for_each(sum->ops, before_arm);
                before_arm(s->ops[k]);
            }
            rp.set(p, ib.select(holds, s->ops[1], s->ops[2]));
        }
        for (Inst* p : phis) kill(p);
        any = true;
    }
    if (any) rp.apply(f, true);
    return any;
}

static bool join_work_of_arms(Function& f, bool settled) {
    auto costly = [&](const Inst* i) {
        if (i->op == Op::FDiv) return settled;
        return i->op == Op::Call && i->callee && i->callee->name.starts_with("__ftl_dev_") && i->ty != Ty::None
            && std::ranges::all_of(i->ops, [](const Inst* o) { return o->ty != Ty::I64; });
    };
    auto one = [](const Inst* i) { return i->op == Op::FDiv && i->ops[0]->op == Op::FConst && i->ops[0]->fimm == 1; };
    auto early = [](auto& self, const Inst* v, const Block* arm, int depth) -> bool {
        if (v->block != arm || v->is_const() || v->op == Op::FConst) return true;
        const bool simple = v->op == Op::FNeg || v->op == Op::FAbs || v->op == Op::FAdd || v->op == Op::FSub
            || v->op == Op::FMul || v->op == Op::FTrunc || v->op == Op::FExt || v->op == Op::FRound32;
        return simple && depth < 6 && std::ranges::all_of(v->ops, [&](const Inst* o) {
            return self(self, o, arm, depth + 1);
        });
    };
    auto move = [](auto& self, Inst* v, Block* arm, Block* to) -> void {
        if (v->block != arm) return;
        for (Inst* o : v->ops) self(self, o, arm, to);
        arm->erase_at(arm->index_of(v)), to->insert_before_terminator(v);
    };
    bool any = false;
    for (Block* b : f.blocks) {
        const Inst* br = b->terminator();
        if (!br || br->op != Op::CondBr || b->succs[0] == b->succs[1]) continue;
        Block *yes = b->succs[0], *no = b->succs[1];
        if (yes == b || no == b || yes->preds.size() != 1 || no->preds.size() != 1) continue;
        auto ready = [&](const Inst* i, const Block* arm) {
            return costly(i) && std::ranges::all_of(i->ops, [&](const Inst* o) { return early(early, o, arm, 0); });
        };
        for (usize k = 0; k < yes->insts.size();) {
            Inst* i = yes->insts[k++];
            if (!ready(i, yes)) continue;
            const auto same = find_if(no->insts, [&](const Inst* j) {
                return j->op == i->op && j->ty == i->ty && j->callee == i->callee && j->ops.size() == i->ops.size()
                    && (i->ty != Ty::F64 || one(i) == one(j)) && ready(j, no);
            });
            if (same == no->insts.end()) continue;
            Inst* j = *same;
            for (usize n = 0; n < i->ops.size(); ++n) {
                Inst *x = i->ops[n], *y = j->ops[n];
                move(move, x, yes, b), move(move, y, no, b);
                if (x != y)
                    set_operand(i, n, IRBuilder(f).before_terminator(b).make(Op::Select, x->ty, {br->ops[0], x, y}));
            }
            yes->erase_at(yes->index_of(i)), b->insert_before_terminator(i);
            set_form(j, Op::Copy, {i}), j->callee = nullptr;
            any = true, k = 0;
        }
    }
    return any;
}

static void test_ahead(Function& f) {
    auto equality = [](const Block* b) -> Inst* {
        const Inst* t = b->terminator();
        Inst* c = t && t->op == Op::CondBr ? t->ops[0] : nullptr;
        return c && (c->op == Op::Eq || c->op == Op::Ne) && c->ops[1]->is_const() ? c : nullptr;
    };
    for (Block* b : f.blocks) {
        if (b->preds.size() != 1 || b->insts.size() != 2) continue;
        Block* before = b->preds[0];
        Inst *c = equality(b), *first = equality(before);
        if (!c || !first || c->block != b || c->ops[0] != first->ops[0]) continue;
        b->erase_inst(c), before->insert_at(before->insts.size() - 1, c);
    }
}

}
