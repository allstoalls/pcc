// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "ir/alias.h"
#include "ir/builder.h"
#include "ir/cfg.h"
#include "ir/passes.h"
#include "ir/util.h"

namespace Ftl::Ptx {

using namespace IR;

class Flattener {
   public:
    explicit Flattener(Function& f) : f_(f), same_(f) {}
    bool run() {
        bool any = false;
        loops_ = has_cycle(f_, true);
        if (loops_) number_blocks(f_), compute_rpo(f_), compute_dominators(f_), compute_loop_depth(f_);
        for (bool change = true; change;) {
            change = false;
            for (usize k = 0; k < f_.blocks.size(); ++k) {
                Block* b = f_.blocks[k];
                if (b != f_.blocks[0] && b->preds.empty()) continue;
                if (hoist_same(b)) change = true;
                while (merge_tests(b) || select_arms(b) || select_shared(b)) change = true;
            }
            any |= change;
        }
        if (any) {
            same_.apply(f_, true);
            remove_unreachable(f_), number_blocks(f_);
        }
        return any;
    }

   private:
    static constexpr usize max_test = 5, max_arms = 5, max_selects = 3;
    Function& f_;
    Replacer same_;
    bool loops_ = false;

    static bool cheap(const Inst* i) {
        switch (i->op) {
            case Op::Phi: case Op::Load: case Op::Alloca: case Op::Call: case Op::SDiv: case Op::UDiv: case Op::SRem:
            case Op::URem: case Op::FDiv: case Op::FSqrt: case Op::MemCopy: case Op::Syscall: return false;
            default: return !has_side_effects(i->op) && !is_terminator(i->op);
        }
    }
    static usize pure_size(const Block* b) {
        usize n = 0;
        for (const Inst* i : b->insts) {
            if (is_terminator(i->op)) break;
            if (!cheap(i)) return 1000;
            n += i->op != Op::Const && i->op != Op::FConst;
        }
        return n;
    }
    static void hoist(Block* from, Block* to) {
        while (from->insts.size() > 1) {
            Inst* i = from->insts[0];
            from->erase_at(0);
            to->insert_before_terminator(i);
        }
    }
    Inst* truth(Block* b, Inst* c, bool invert) {
        IRBuilder ib = IRBuilder(f_).before_terminator(b);
        if (is_int_compare(c->op)) return invert ? ib.cmp(inverted_compare(c->op), c->ops[0], c->ops[1]) : c;
        if (is_compare(c->op) && !invert) return c;
        Inst* z = ib.constant(c->ty, 0);
        return ib.cmp(invert ? Op::Eq : Op::Ne, c, z);
    }

    static bool computes(const Inst* i) {
        return !has_side_effects(i->op) && !is_terminator(i->op) && i->op != Op::Phi && i->op != Op::Alloca
            && i->op != Op::Call;
    }
    static bool number(const Inst* i) { return i->is_const() || i->op == Op::FConst; }
    bool alike(const Inst* i, const Inst* x) {
        if (x->op != i->op || x->ty != i->ty || x->mem != i->mem || x->mem_signed != i->mem_signed
            || x->ops.size() != i->ops.size() || x->imm != i->imm)
            return false;
        for (usize k = 0; k < x->ops.size(); ++k) {
            const Inst *p = i->ops[k], *q = same_.resolve(x->ops[k]);
            if (p != q && (!number(p) || p->op != q->op || p->ty != q->ty || p->imm != q->imm)) return false;
        }
        return true;
    }
    bool hoist_same(Block* b) {
        constexpr usize most_looked_at = 24;
        Inst* br = b->terminator();
        if (!br || br->op != Op::CondBr || b->succs[0] == b->succs[1]) return false;
        Block *t = b->succs[0], *e = b->succs[1];
        if (t->preds.size() != 1 || e->preds.size() != 1 || t == b || e == b) return false;
        bool any = false;
        for (usize k = 0; k < t->insts.size() && k < most_looked_at;) {
            Inst* i = t->insts[k];
            if (!computes(i)) break;
            const bool ready = !number(i)
                && std::ranges::all_of(i->ops, [&](const Inst* o) { return o->block != t || number(o); });
            Inst* same = nullptr;
            for (usize j = 0; ready && !same && j < e->insts.size() && j < most_looked_at; ++j) {
                if (!computes(e->insts[j])) break;
                if (alike(i, e->insts[j])) same = e->insts[j];
            }
            if (!same) {
                ++k;
                continue;
            }
            for (Inst* o : i->ops)
                if (o->block == t) {
                    if (t->index_of(o) < k) --k;
                    t->erase_inst(o), b->insert_before_terminator(o);
                }
            i->nsw &= same->nsw;
            i->inbounds &= same->inbounds;
            i->boolean &= same->boolean;
            i->align_log = min(i->align_log, same->align_log);
            if (i->tbaa != same->tbaa) i->tbaa = TbaaAny;
            t->erase_inst(i), b->insert_before_terminator(i);
            e->erase_inst(same);
            same_.set(same, i);
            any = true;
        }
        return any;
    }

    static bool only_numbers(const Block* b) {
        return std::ranges::all_of(b->insts, [](const Inst* i) { return number(i) || i->op == Op::Br; });
    }
    static Block* target(const Block* b, usize k) {
        Block* s = b->succs[k];
        return arm(s, b) && only_numbers(s) && !contains(s->succs[0]->preds, b) ? s->succs[0] : s;
    }
    void lead_directly(Block* b, usize k, Block* to) {
        Block* s = b->succs[k];
        if (s == to) return;
        hoist(s, b);
        to->preds.replace(s, b);
        b->succs.replace(s, to);
        leave(s);
    }
    void leave(Block* s) {
        s->preds = {}, s->succs = {};
        s->take_last();
        s->append(f_.new_inst(Op::Unreachable, Ty::None));
        f_.cfg_changed();
    }
    bool merge_tests(Block* b) {
        Inst* br = b->terminator();
        if (!br || br->op != Op::CondBr || b->succs[0] == b->succs[1]) return false;
        for (usize k = 0; k < 2; ++k) {
            Block *s = b->succs[k], *other = target(b, 1 - k);
            Inst* sb = s->terminator();
            if (s == b || other == s || other == b || s->preds.size() != 1 || !sb || sb->op != Op::CondBr
                || s->succs[0] == s->succs[1])
                continue;
            const usize j = target(s, 0) == other ? 0 : 1;
            Block* next = s->succs[1 - j];
            if (target(s, j) != other || next == s || next == other || pure_size(s) > max_test) continue;
            const Block* from_b = b->succs[1 - k] == other ? b : b->succs[1 - k];
            const Block* from_s = s->succs[j] == other ? s : s->succs[j];
            if (std::ranges::count(other->preds, from_b) != 1 || std::ranges::count(other->preds, from_s) != 1)
                continue;
            const usize kb = pred_index(other, from_b), ks = pred_index(other, from_s);
            auto same = [&](const Inst* p) {
                const Inst *x = p->ops[kb], *y = p->ops[ks];
                return x == y || (x->is_const() && y->is_const() && x->imm == y->imm);
            };
            usize selects = 0;
            bool mixed = false;
            for (const Inst* p : other->phis())
                if (!same(p)) ++selects, mixed |= p->ty == Ty::I64 && mixed_choice(p);
            if (selects > max_selects || mixed) continue;
            const bool leaves_loop = loops_ && min(other->loop_depth, next->loop_depth) < b->loop_depth;
            if (selects && (leaves_loop || any_of(next->insts, [](const Inst* i) { return i->op == Op::Call; })))
                continue;
            lead_directly(b, 1 - k, other), lead_directly(s, j, other);
            hoist(s, b);
            Inst *first = br->ops[0], *second = sb->ops[0];
            for (Inst* p : other->phis()) {
                if (same(p)) continue;
                Inst *yes = p->ops[k ? kb : ks], *no = p->ops[k ? ks : kb];
                set_operand(p, kb, IRBuilder(f_).before_terminator(b).select(first, yes, no));
            }
            const bool first_leads = k == 1, second_leads = j == 0;
            Inst *x = truth(b, first, false), *y = truth(b, second, first_leads != second_leads);
            Inst* c = IRBuilder(f_).before_terminator(b).make(first_leads ? Op::Or : Op::And, Ty::I32, {x, y});
            set_operands(br, {c});
            br->imm = max(br->imm, sb->imm);
            remove_pred(other, s);
            next->preds.replace(s, b);
            if (first_leads) b->succs = {other, next};
            else b->succs = {next, other};
            leave(s);
            return true;
        }
        return false;
    }

    static bool arm(const Block* s, const Block* b) {
        return s != b && s->preds.size() == 1 && s->succs.size() == 1 && s->terminator()->op == Op::Br
            && s->succs[0] != s;
    }
    bool select_shared(Block* b) {
        Inst* br = b->terminator();
        if (!br || br->op != Op::CondBr || b->succs[0] == b->succs[1]) return false;
        auto forwards = [&](const Block* x) {
            return x != b && x->succs.size() == 1 && x->succs[0] != x && only_numbers(x);
        };
        Block *t = b->succs[0], *e = b->succs[1];
        if (!forwards(t) || !forwards(e) || t->succs[0] != e->succs[0] || t->succs[0] == b) return false;
        Block* join = t->succs[0];
        if (std::ranges::count(join->preds, t) != 1 || std::ranges::count(join->preds, e) != 1) return false;
        const usize kt = pred_index(join, t), ke = pred_index(join, e);
        usize selects = 0;
        for (Inst* p : join->phis()) {
            ++selects;
            if (p->ty == Ty::I64 && p->ops[kt] != p->ops[ke] && mixed_choice(p)) return false;
        }
        if (selects > max_selects) return false;
        IRBuilder ib = IRBuilder(f_).before_terminator(b);
        auto here = [&](Inst* v) {
            if (v->block != t && v->block != e) return v;
            if (v->op == Op::Const) return ib.constant(v->ty, v->imm);
            Inst* c = ib.make(Op::FConst, v->ty);
            c->fimm = v->fimm;
            return c;
        };
        for (Inst* p : join->phis()) {
            Inst *x = here(p->ops[kt]), *y = here(p->ops[ke]);
            Vec<Inst*> ops(p->ops.begin(), p->ops.end());
            ops.push_back(x == y ? x : ib.select(br->ops[0], x, y));
            set_operands(p, ops.begin(), ops.end());
        }
        join->preds.push_back(b);
        set_form(br, Op::Br, {});
        br->imm = 0;
        b->succs = {join};
        for (Block* x : {t, e}) {
            remove_pred(x, b);
            if (!x->preds.empty()) continue;
            remove_pred(join, x);
            leave(x);
        }
        f_.cfg_changed();
        return true;
    }

    bool select_arms(Block* b) {
        Inst* br = b->terminator();
        if (!br || br->op != Op::CondBr || b->succs[0] == b->succs[1]) return false;
        Block *t = b->succs[0], *e = b->succs[1], *join = nullptr;
        bool at = arm(t, b), ae = arm(e, b);
        if (at && ae && t->succs[0] == e->succs[0]) join = t->succs[0];
        else if (at && t->succs[0] == e) join = e, ae = false;
        else if (ae && e->succs[0] == t) join = t, at = false;
        else return false;
        if (join == b) return false;
        Block *pt = at ? t : b, *pe = ae ? e : b;
        if (std::ranges::count(join->preds, pt) != 1 || std::ranges::count(join->preds, pe) != 1) return false;
        usize kt = pred_index(join, pt), ke = pred_index(join, pe), selects = 0;
        for (Inst* p : join->phis()) {
            selects += p->ops[kt] != p->ops[ke];
            if (p->ty == Ty::I64 && p->ops[kt] != p->ops[ke] && mixed_choice(p)) return false;
        }
        if (selects > max_selects || (at ? pure_size(t) : 0) + (ae ? pure_size(e) : 0) > max_arms) return false;
        if (at) hoist(t, b);
        if (ae) hoist(e, b);
        IRBuilder ib = IRBuilder(f_).before_terminator(b);
        Inst* c = br->ops[0];
        Vec<Inst*> values;
        for (Inst* p : join->phis()) {
            Inst *yes = p->ops[kt], *no = p->ops[ke];
            values.push_back(yes == no ? yes : ib.select(c, yes, no));
        }
        usize keep = min(kt, ke), drop = max(kt, ke), n = 0;
        for (Inst* p : join->phis()) set_operand(p, keep, values[n++]), erase_operand(p, drop);
        BlockList preds;
        for (usize k = 0; k < join->preds.size(); ++k)
            if (k != drop) preds.push_back(k == keep ? b : join->preds[k]);
        join->preds = preds;
        set_form(br, Op::Br, {});
        br->imm = 0;
        b->succs = {join};
        for (Block* x : {at ? t : nullptr, ae ? e : nullptr})
            if (x) leave(x);
        f_.cfg_changed();
        return true;
    }
};

}
