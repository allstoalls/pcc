// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

    void inner_loops(const Block* h, const Vec<Block*>& body, Vec<u8>& deeper) {
        deeper.assign(f_.blocks.size() + 1, 0);
        for (Block* b : body) {
            if (b == h) continue;
            Vec<Block*> back, inner;
            for (Block* p : b->preds)
                if (p->rpo >= b->rpo && dominates(b, p)) back.push_back(p);
            if (back.empty()) continue;
            Vec<u8> in(f_.blocks.size() + 1, 0);
            loop_body(b, back, inner, in);
            for (const Block* x : inner) deeper[x->id] = 1;
        }
    }
    bool used_anyway(Inst* a, Ty mem, const Block* h, const Block* pre, const Vec<Block*>& body) const {
        const auto [base, off] = base_offset(a);
        auto there = [&](const Inst* x) {
            if ((x->op != Op::Load && x->op != Op::Store) || x->mem != mem || x->lifetime) return false;
            const auto [q, at] = base_offset(x->ops[0]);
            return q == base && at == off;
        };
        for (const Block* b : f_.blocks) {
            if (b->rpo < 0 || contains(body, b) || none_of(b->insts, there)) continue;
            if (dominates(b, pre)) return true;
            Vec<const Block*> work{h};
            bool round_it = false;
            for (usize k = 0; k < work.size() && !round_it; ++k) {
                round_it = work[k]->succs.empty();
                for (const Block* t : work[k]->succs)
                    if (t != b && !contains(work, t)) work.push_back(t);
            }
            if (!round_it) return true;
        }
        return false;
    }
    static bool written_before(const Inst* a, Ty mem, const Block* b) {
        for (int step = 0; step < 8; ++step) {
            for (usize k = b->insts.size(); k-- > 0;) {
                const Inst* i = b->insts[k];
                if (i->op == Op::Store && i->ops[0] == a && i->mem == mem) return true;
                if ((i->op == Op::Call && !pure_call(i)) || i->op == Op::Syscall || i->op == Op::VMem
                    || i->op == Op::MemCopy)
                    return false;
            }
            if (b->preds.size() != 1) return false;
            b = b->preds[0];
        }
        return false;
    }
    void store_if(Block* b, Block* e, Inst* flag, auto&& write_to) {
        Block* write = f_.new_block();
        IRBuilder tb(f_, b);
        tb.make(Op::CondBr, Ty::None, {tb.load(Ty::I32, Ty::I32, flag)});
        b->succs = {write, e};
        write->preds = {b}, write->succs = {e};
        e->preds.push_back(write);
        const usize from = pred_index(e, b);
        for (Inst* p : e->phis()) add_operand(p, p->ops[from]);
        IRBuilder wb(f_, write);
        write_to(wb);
        wb.make(Op::Br, Ty::None);
    }
    struct Place {
        Inst* address;
        Ty mem;
        const Block *h, *before;
        const Vec<Block*>& body;
        const Vec<Inst*>& accesses;
        const Vec<u8>& deeper;
    };
    bool stored_somewhere(const Place& p, bool hot, bool may_read) const {
        auto in_inner_loop = [&](const Inst* x) {
            return usize(x->block->id) < p.deeper.size() && p.deeper[x->block->id];
        };
        return (hot || any_of(p.accesses, in_inner_loop))
            && (may_read || used_anyway(p.address, p.mem, p.h, p.before, p.body));
    }
