// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "cuda/ptx/emit/emitter.h"

namespace Ftl::Ptx {

bool Emitter::has_value(const Inst* phi, const Inst* v) const {
    if (v == phi || !needed_[id(phi)] || contains(moved_early_, phi)) return true;
    return !is_literal(v) && space_[id(v)] == space_[id(phi)] && register_[id(v)]
        && register_[id(v)] == register_[id(phi)];
}

bool Emitter::needs_moves(const Block* from, const Block* to) const {
    if (!has_phis(to)) return false;
    const usize k = pred_index(to, from);
    for (const Inst* p : to->phis())
        if (!has_value(p, p->ops[k])) return true;
    return false;
}

void Emitter::phi_moves(const Block* from, const Block* to) {
    struct Move {
        Ty ty;
        String to, from;
        bool literal;
    };
    Vec<Move> moves;
    const usize k = pred_index(to, from);
    for (Inst* p : to->phis()) {
        const Inst* v = p->ops[k];
        if (v == p || !needed_[id(p)] || contains(moved_early_, p)) continue;
        const String target = reg(p), s = space_[id(p)] > Space::Generic ? in_space(v, space_[id(p)]) : use(v);
        if (target == s) continue;
        moves.push_back({p->ty, target, s, is_literal(v)}), copies_ |= !is_literal(v);
    }
    auto move = [&](Ty ty, const String& target, const String& s) {
        line(String(move_opcode(ty)) + " " + target + ", " + s);
    };
    while (!moves.empty()) {
        const auto next = std::ranges::find_if(moves, [&](const Move& m) {
            return none_of(moves, [&](const Move& o) { return &o != &m && !o.literal && o.from == m.to; });
        });
        if (next != moves.end()) {
            move(next->ty, next->to, next->from);
            moves.erase(next);
            continue;
        }
        const Move& first = moves[0];
        const String old = first.to, aside = fresh(first.ty);
        move(first.ty, aside, old);
        for (Move& m : moves)
            if (!m.literal && m.from == old) m.from = aside;
    }
}

void Emitter::counters_first(const Block* from, const Block* to, const Block* other) {
    const usize k = pred_index(to, from);
    for (Inst* p : to->phis()) {
        if ((p->ty != Ty::I32 && p->ty != Ty::I64) || !needed_[id(p)] || !is_literal(p->ops[k])
            || space_[id(p)] > Space::Generic)
            continue;
        auto alive = [&](const Inst* x) {
            return dominates(x->block, from) || (x->block == other && x->op == Op::Phi);
        };
        Vec<const Inst*> reached = {p};
        auto of_loop = [&] {
            for (usize at = 0, depth = 0; depth <= 4; ++depth)
                for (const usize end = reached.size(); at < end; ++at) {
                    const Block* b = reached[at]->block;
                    if (any_of(b->preds, [&](const Block* q) { return q->rpo >= b->rpo; })) return true;
                    for (const Inst* u : users().of(reached[at]))
                        if (u->op == Op::Phi && !contains(reached, u)) reached.push_back(u);
                }
            return false;
        };
        if (alive(p) || any_of(sharers(p), alive) || !of_loop()) continue;
        instruction(p, move_opcode(p->ty), {use(p->ops[k])});
        moved_early_.push_back(p);
    }
}

bool Emitter::read_only_in(const Inst* v, i32 loop, const Block* from, const Block* other, int depth) {
    if (depth > 4) return false;
    for (const Inst* u : users().of(v)) {
        if (u->op == Op::Phi) {
            for (usize k = 0; k < u->ops.size(); ++k) {
                const Block* way = u->block->preds[k];
                if (u->ops[k] == v && (!in_loop(way, loop) || (u->block == other && way == from))) return false;
            }
            continue;
        }
        if (!in_loop(u->block, loop)) return false;
        switch (u->op) {
            case Op::Add: case Op::Sub: case Op::Mul: case Op::Shl: case Op::Shr: case Op::Sar:
            case Op::ZExt: case Op::SExt: case Op::Trunc: case Op::Copy: case Op::And: case Op::Bitcast:
            case Op::FExt: case Op::FMul: case Op::FNeg:
                if (!read_only_in(u, loop, from, other, depth + 1)) return false;
                break;
            default: break;
        }
    }
    return true;
}

bool Emitter::moves_first(const Block* from, const Block* to, const Block* other) {
    if (to->rpo > from->rpo || !dominates(to, from)) return false;
    const i32 loop = loop_of_[usize(to->id)];
    if (loop < 0 || in_loop(other, loop)) return false;
    auto stays = [&](const Inst* v) { return read_only_in(v, loop, from, other, 0); };
    const usize k = pred_index(to, from);
    for (const Inst* p : to->phis()) {
        const Inst* v = p->ops[k];
        if (v == p || !needed_[id(p)]) continue;
        if (!is_literal(v) && register_[id(v)] && register_[id(v)] == register_[id(p)]
            && register_class(v->ty) == register_class(p->ty))
            continue;
        if (!stays(p)) return false;
        for (const Inst* x : sharers(p))
            if (x != p && !stays(x)) return false;
    }
    return true;
}

bool Emitter::moves_shared(const Block* b) const {
    int loads = 0, stores = 0;
    for (const Inst* i : b->insts)
        if ((i->op == Op::Load || i->op == Op::Store) && known_space(i->ops[0]) == Space::Shared)
            ++(i->op == Op::Load ? loads : stores);
    return loads > 1 && stores > 1;
}

void Emitter::jump(const Block* from, const Block* to, const Block* next) {
    phi_moves(from, to);
    if (to != next) line("bra.uni " + label(to));
}

bool Emitter::asks_for_registers() const {
    return any_inst(f_, [](const Inst* i) {
        return i->op == Op::Call && i->callee && i->callee->ptx && StringView(i->callee->ptx).contains("setmaxnreg");
    });
}

String Emitter::hide_test(const String& p) {
    const String none = hidden_zero(), bit = fresh(Ty::I32), set = fresh_predicate(), own = fresh_predicate();
    line("and.b32 " + bit + ", " + none + ", " + std::to_string(1u << hidden_test_bit_++ % 32));
    line("setp.ne.b32 " + set + ", " + bit + ", 0");
    line("xor.pred " + own + ", " + p + ", " + set);
    return own;
}

void Emitter::branch_if(const String& p, const Block* to) { line("@" + p + " bra " + label(to)); }

static bool compares_again(const Block* b) {
    auto tested = [](const Block* x, bool equal) -> const Inst* {
        const Inst* t = x->terminator();
        const Inst* c = t && t->op == Op::CondBr ? t->ops[0] : nullptr;
        return c && is_int_compare(c->op) && (!equal || c->op == Op::Eq) && c->ops[1]->is_const() ? c->ops[0] : nullptr;
    };
    const Inst* v = tested(b, true);
    if (!v || b->preds.size() != 1 || tested(b->preds[0], false) != v) return false;
    usize cases = 0;
    for (const Block* x : b->fn->blocks) cases += tested(x, true) == v;
    return cases <= 8;
}

void Emitter::conditional_branch(const Block* b, const Inst* i, const Block* next) {
    const Block *yes = b->succs[0], *no = b->succs[1];
    if (yes == no) return jump(b, yes, next);
    String p = as_predicate(i->ops[0]);
    if (hidden_tests_.contains(b)) p = hide_test(p);
    bool yes_moves = needs_moves(b, yes), no_moves = needs_moves(b, no);
    if (yes_moves && moves_first(b, yes, no)) {
        phi_moves(b, yes), branch_if(p, yes);
        return jump(b, no, next);
    }
    if (no_moves && moves_first(b, no, yes)) {
        phi_moves(b, no), branch_if("!" + p, no);
        return jump(b, yes, next);
    }
    if (yes_moves != no_moves) {
        counters_first(b, yes_moves ? yes : no, yes_moves ? no : yes);
        yes_moves = needs_moves(b, yes), no_moves = needs_moves(b, no);
    }
    if (!yes_moves && !no_moves && yes == next) return branch_if("!" + p, no);
    if (!yes_moves && !no_moves && no == next && compares_again(b)) {
        branch_if("!" + p, no);
        return line("bra.uni " + label(yes));
    }
    if (!yes_moves) {
        branch_if(p, yes);
        return jump(b, no, next);
    }
    if (!no_moves) {
        branch_if("!" + p, no);
        return jump(b, yes, next);
    }
    move_on_both_ways(b, p, next);
}

void Emitter::move_on_both_ways(const Block* b, const String& p, const Block* next) {
    const Block *yes = b->succs[0], *no = b->succs[1];
    auto moves_to = [&](const Block* to) {
        const usize begin = out_.size();
        phi_moves(b, to);
        const String moves(StringView(out_).substr(begin));
        out_.resize(begin);
        return moves;
    };
    may_take_pooled_ = false;
    const String first = moves_to(yes), second = moves_to(no);
    may_take_pooled_ = true;
    usize same = 0;
    for (usize k = 0; k < min(first.size(), second.size()) && first[k] == second[k]; ++k)
        if (first[k] == '\n') same = k + 1;
    const StringView one = StringView(first).substr(same), two = StringView(second).substr(same);
    out_ += StringView(first).substr(0, same);
    if (two.empty() && one.empty() && yes == next) return branch_if("!" + p, no);
    if (two.empty() && !one.empty()) {
        branch_if("!" + p, no), out_ += one;
        if (yes != next) line("bra.uni " + label(yes));
        return;
    }
    if (one.empty()) branch_if(p, yes), out_ += two;
    else {
        const String edge = "$L_edge" + std::to_string(++label_count_);
        line("@!" + p + " bra " + edge), out_ += one;
        line("bra.uni " + label(yes));
        out_ += edge + ":\n", out_ += two;
    }
    if (no != next) line("bra.uni " + label(no));
}

void Emitter::emit_terminator(const Block* b, const Inst* i, const Block* next) {
    switch (i->op) {
        case Op::Br: return jump(b, b->succs[0], next);
        case Op::CondBr: return conditional_branch(b, i, next);
        case Op::Ret:
            if (!i->ops.empty() && !f_.kernel)
                line(String("st.param.b") + bits_suffix(f_.ret_ty) + " [func_retval0+0], " + as_register(i->ops[0]));
            return line("ret");
        case Op::Unreachable:
            if (!asks_for_registers()) line("trap");
            return line(f_.kernel ? "exit" : "ret");
        default: unsupported(i, "internal: ptx: a switch was not lowered");
    }
}

}
