// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "cuda/ptx/device.h"

#include <optional>

namespace Ftl::Ptx {

class GroupKeeper {
   public:
    explicit GroupKeeper(Function& f) : f_(f) {}
    bool run() {
        for (const Block* b : f_.blocks) find_groups(b);
        if (groups_.size() < 2) return false;
        bool any = false;
        for (const Group& g : groups_)
            if (must_differ(g)) hide_constant(g), any = true;
        return any;
    }

   private:
    struct Group {
        Inst *at, *first;
        usize operand;
        const Function* callee;
        const Inst* partner;
        u64 bits, partner_bits;
        i64 place;
        Ty ty;
        bool same(const Group& g) const {
            return callee == g.callee && partner == g.partner && bits == g.bits && partner_bits == g.partner_bits
                && place == g.place && ty == g.ty;
        }
    };
    struct Stored {
        Inst* i;
        const Inst* base;
        i64 offset;
    };
    Function& f_;
    Vec<Group> groups_;
    std::optional<Vec<LoopBlocks>> loops_;
    Inst* zero_ = nullptr;

    static u64 bits_of(const Inst* c) {
        if (c->is_const()) return u64(c->imm);
        return c->ty == Ty::F32 ? std::bit_cast<u32>(f32_value(c->fimm)) : std::bit_cast<u64>(c->fimm);
    }
    static bool takes_group(const Inst* i) {
        if (i->op != Op::Call || !i->callee || !i->callee->ptx) return false;
        const StringView text = i->callee->ptx;
        return any_of(Array<StringView, 5>{".cas.", "sust.", "suld.", "tex.", "tld4."}, [&](StringView op) {
            return text.contains(op);
        });
    }
    static bool may_be_register(const Inst* i, usize operand) {
        const StringView text = i->callee->ptx;
        const String n = std::to_string(operand + 1) + "}";
        return !text.contains("%{C" + n) && !text.contains("%{W" + n);
    }

    void find_groups(const Block* b) {
        Vec<Stored> stores;
        for (Inst* i : b->insts) {
            const bool whole = i->mem == Ty::I32 || i->mem == Ty::F32 || i->mem == Ty::I64 || i->mem == Ty::F64;
            if (i->op == Op::Store && whole && i->ops[1]->ty == i->mem) {
                const Inst* a = i->ops[0];
                i64 offset = 0;
                for (; a->op == Op::Add && a->ops[1]->is_const(); a = a->ops[0]) offset += a->ops[1]->imm;
                stores.push_back({i, a, offset});
            } else if (takes_group(i)) {
                add_operands(i);
            }
        }
        for (const Stored& c : stores)
            for (const Stored& p : stores) {
                const bool beside = c.offset != p.offset && std::abs(c.offset - p.offset) < 16;
                if (!is_literal(c.i->ops[1]) || !beside || c.base != p.base || c.i->mem != p.i->mem) continue;
                const Inst* x = p.i->ops[1];
                const bool constant = is_literal(x);
                groups_.push_back({
                    .at = c.i,
                    .first = find(stores, c.base, &Stored::base)->i,
                    .operand = 1,
                    .callee = nullptr,
                    .partner = constant ? nullptr : x,
                    .bits = bits_of(c.i->ops[1]),
                    .partner_bits = constant ? bits_of(x) : 0,
                    .place = c.offset - p.offset,
                    .ty = c.i->mem,
                });
            }
    }
    void add_operands(Inst* i) {
        for (usize c = 0; c < i->ops.size(); ++c) {
            if (!is_literal(i->ops[c]) || !may_be_register(i, c)) continue;
            for (usize p = 0; p < i->ops.size(); ++p) {
                if (is_literal(i->ops[p])) continue;
                groups_.push_back({
                    .at = i,
                    .first = i,
                    .operand = c,
                    .callee = i->callee,
                    .partner = i->ops[p],
                    .bits = bits_of(i->ops[c]),
                    .partner_bits = 0,
                    .place = i64(c) - i64(p),
                    .ty = i->ops[c]->ty,
                });
            }
        }
    }

    bool must_differ(const Group& g) {
        const Block* b = g.at->block;
        if (!is_literal(g.at->ops[g.operand])) return false;
        const bool arm = b->preds.size() == 1 && b->succs.size() == 1 && b->insts.size() <= 64;
        if (!g.partner && !arm) return false;
        return any_of(groups_, [&](const Group& o) {
            if (o.at == g.at || !g.same(o)) return false;
            if (!loops_) loops_ = loops_of(f_);
            return any_of(*loops_, [&](const LoopBlocks& l) {
                if (!l.has(o.at->block) || l.has(b)) return false;
                return dominates(b, l.head) ? g.partner != nullptr : arm && b->rpo < l.head->rpo;
            });
        });
    }
    void hide_constant(const Group& g) {
        static Function* const hidden_zero = [] {
            const char* text = "ptx:{ .reg .b32 a; mov.u32 a, %clock; mad.lo.s32 a, a, a, a; and.b32 %0, a, 1; }";
            Function* f = device_function("__hidden_zero", text, Ty::I32, {});
            f->attrs = FnAttr::Const;
            return f;
        }();
        Block* b = g.at->block;
        IRBuilder ib = IRBuilder(f_).before(g.first);
        if (!zero_ || zero_->block != b || b->index_of(zero_) > b->index_of(g.first))
            zero_ = ib.make(Op::Call, Ty::I32), zero_->callee = hidden_zero;
        const bool wide = g.ty == Ty::I64 || g.ty == Ty::F64;
        const Ty whole = wide ? Ty::I64 : Ty::I32;
        Inst* z = wide ? ib.make(Op::ZExt, Ty::I64, {zero_}) : zero_;
        Inst* v = ib.make(Op::Add, whole, {z, ib.constant(whole, i64(g.bits))});
        if (g.ty != whole) v = ib.make(Op::Bitcast, g.ty, {v});
        set_operand(g.at, g.operand, v);
    }
};

static bool keep_groups_apart(Function& f) { return GroupKeeper(f).run(); }

}
