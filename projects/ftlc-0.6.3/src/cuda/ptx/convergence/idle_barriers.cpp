// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "cuda/ptx/device.h"

namespace Ftl::Ptx {

class IdleBarriers {
   public:
    explicit IdleBarriers(Function& f) : f_(f) {}
    bool drop() {
        if (!f_.kernel || !find_barriers()) return false;
        number_blocks(f_), compute_rpo(f_), compute_dominators(f_), compute_loop_depth(f_);
        for (const Inst* a : barriers_)
            for (const Inst* b : barriers_)
                if (!dominates(a->block, b->block) && !dominates(b->block, a->block)) return false;
        bool any = false;
        for (Inst* x : barriers_) {
            if (x->block->loop_depth || (!idle(x, true) && !idle(x, false))) continue;
            x->block->erase_inst(x), any = true;
        }
        return any;
    }

   private:
    Function& f_;
    Vec<Inst*> barriers_;
    Vec<u8> seen_;
    Vec<const Block*> work_;

    static bool barrier(const Inst* i) {
        return i->op == Op::Call && i->callee && i->callee->ptx && StringView(i->callee->ptx) == "ptx:bar.sync 0;";
    }
    static bool quiet(const Inst* i) {
        if (i->op == Op::Load || i->op == Op::Store) return address_root(i->ops[0])->op == Op::Alloca;
        if (i->op == Op::Call) return pure_call(i) && i->callee->ptx && (i->callee->attrs & FnAttr::Const);
        return !has_side_effects(i->op) || is_terminator(i->op);
    }
    bool find_barriers() {
        for (Inst* i : insts_of(f_)) {
            if (i->op != Op::Call) continue;
            if (!i->callee || !i->callee->ptx) return false;
            if (barrier(i)) barriers_.push_back(i);
            else if (StringView(i->callee->ptx).contains("bar")) return false;
        }
        return !barriers_.empty();
    }

    bool idle(const Inst* x, bool on) {
        seen_.assign(f_.blocks.size(), 0), work_.clear();
        const usize at = x->block->index_of(x);
        if (!pass(x->block, on ? at + 1 : at, on)) return false;
        while (!work_.empty()) {
            const Block* b = take_back(work_);
            if (!pass(b, on ? 0 : b->insts.size(), on)) return false;
        }
        return true;
    }
    bool pass(const Block* b, usize k, bool on) {
        for (; on ? k < b->insts.size() : k-- > 0; k += on) {
            if (barrier(b->insts[k])) return true;
            if (!quiet(b->insts[k])) return false;
        }
        const auto add = [&](const Block* s) {
            if (!exchange(seen_[s->id], 1)) work_.push_back(s);
        };
        if (on) std::ranges::for_each(b->succs, add);
        else std::ranges::for_each(b->preds, add);
        return true;
    }
};

static bool drop_idle_barriers(Function& f) { return IdleBarriers(f).drop(); }

}
