// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "cuda/ptx/device.h"

namespace Ftl::Ptx {

static bool is_variable(const Inst* a) { return a->op == Op::Alloca || a->op == Op::GlobalAddr; }

static const Inst* address_root(const Inst* a, int depth = 0) {
    while (depth++ < 12 && (a->op == Op::Add || a->op == Op::Sub)) {
        const Inst *x = a->ops[0], *y = a->ops[1];
        if (is_variable(y)) return y;
        if (a->op == Op::Add && y->op == Op::Add && x->op != Op::Add && !is_variable(x)) {
            const Inst* r = address_root(y, depth);
            if (is_variable(r) || r->op == Op::Arg) return r;
        }
        a = x;
    }
    return a;
}

static bool in_parameter(const Function& f, const Inst* address) {
    const Inst* root = address_root(address);
    return f.kernel && root->op == Op::Arg && f.kernel->params[usize(root->imm)].by_ref;
}

static bool mixed_choice(const Inst* choice) {
    const Inst* first = nullptr;
    bool variable = false, differ = false;
    for (usize k = choice->op == Op::Select; k < choice->ops.size(); ++k) {
        const Inst* r = address_root(choice->ops[k]);
        if (r == choice) return false;
        variable |= is_variable(r);
        differ |= first && r != first;
        if (!first) first = r;
    }
    return variable && differ;
}

static bool read_signed(const Function& f, const Inst* a, i64 at, Ty mem) {
    const auto [base, off] = base_offset(a);
    return any_inst(f, [&](const Inst* i) {
        if (i->op != Op::Load || i->mem != mem || !i->mem_signed) return false;
        const auto [b, o] = base_offset(i->ops[0]);
        return b == base && o == off + at;
    });
}

static u32 local_align(const Inst* a, int depth = 0) {
    if (a->op == Op::Alloca) return 8;
    if (a->op == Op::Add && depth < 12)
        return min(local_align(a->ops[0], depth + 1), local_align(a->ops[1], depth + 1));
    return 1u << min(std::countr_one(known_zero_bits(a)), 3);
}

struct CopySide {
    Inst* address;
    bool local;
    u32 align;

    CopySide(const Inst* copy, usize side) : address(copy->ops[side]), align(copy->align()) {
        const Inst* base = base_offset(address).base;
        local = base->op == Op::Alloca;
        Inst* root = const_cast<Inst*>(address_root(base));
        if (root->op != Op::Alloca) return;
        if (root->align() < 8) root->set_align(8);
        align = max(align, local_align(address));
    }
    u32 widest() const { return local ? align : 8; }
    u32 step(u32 width) const { return min(width, max(align, 1u)); }
};

struct CopiedPart {
    Inst* value;
    u32 width;
};

static Vec<CopiedPart> load_parts(IRBuilder& ib, const CopySide& from, const CopySide& to, u32 size) {
    Vec<CopiedPart> parts;
    for (u32 at = 0; at < size;) {
        u32 width = 8;
        while (width > size - at || width > to.widest() || width > from.widest() || at % width) width >>= 1;
        const u32 step = from.step(width);
        Inst* v = nullptr;
        for (u32 q = 0; q < width; q += step) {
            Inst* x = ib.load(step == 8 ? Ty::I64 : Ty::I32, int_ty_of_width(step), ib.offset(from.address, at + q));
            if (width == 8 && step < 8) x = ib.make(Op::ZExt, Ty::I64, {x});
            if (q) x = ib.make(Op::Shl, x->ty, {x, ib.constant(x->ty, q * 8)});
            v = v ? ib.make(Op::Or, x->ty, {v, x}) : x;
        }
        parts.push_back({v, width});
        at += width;
    }
    return parts;
}

static void store_parts(IRBuilder& ib, const CopySide& to, const Vec<CopiedPart>& parts) {
    u32 at = 0;
    for (const auto& [v, width] : parts) {
        const u32 step = to.step(width);
        const Ty mem = int_ty_of_width(step);
        for (u32 q = 0; q < width; q += step) {
            Inst* x = q ? ib.make(Op::Shr, v->ty, {v, ib.constant(v->ty, q * 8)}) : v;
            if (width == 8 && step < 8) x = ib.make(Op::Trunc, Ty::I32, {x});
            if (to.local && step < 4 && read_signed(ib.f, to.address, at + q, mem))
                x = ib.make(step == 2 ? Op::SExt16 : Op::SExt8, Ty::I32, {x});
            ib.store(mem, ib.offset(to.address, at + q), x);
        }
        at += width;
    }
}

static bool expand_value_copies(Function& f, bool last) {
    const auto still_in_local = [](const Inst* address) {
        const Inst* root = address_root(base_offset(address).base);
        return root->op == Op::Load && address_root(root->ops[0])->op == Op::Alloca;
    };
    bool any = false;
    for (Block* b : f.blocks)
        for (usize k = 0; k < b->insts.size(); ++k) {
            const Inst* copy = b->insts[k];
            if (copy->op != Op::MemCopy || copy->imm <= 0 || copy->imm > device_split_max) continue;
            const CopySide to(copy, 0), from(copy, 1);
            if (!to.local && !from.local) continue;
            if (!last && any_of(copy->ops, still_in_local)) continue;
            b->erase_at(k);
            IRBuilder ib = IRBuilder(f).at(b, k);
            store_parts(ib, to, load_parts(ib, from, to, u32(copy->imm)));
            --k;
            any = true;
        }
    return any;
}

static bool settle_float_accesses(Function& f) {
    bool any = false;
    for (Block* b : f.blocks)
        for (usize k = 0; k < b->insts.size(); ++k) {
            Inst* i = b->insts[k];
            if (i->mem != Ty::F32) continue;
            if (i->op == Op::Store && i->ops[1]->ty == Ty::F64) {
                Inst *v = i->ops[1], *n = f.new_inst(v->op == Op::FConst ? Op::FConst : Op::FTrunc, Ty::F32);
                if (v->op == Op::FConst) n->fimm = v->fimm;
                else n->ops = {v};
                b->insert_at(k++, n);
                set_operand(i, 1, n);
            } else if (i->op == Op::Load && i->ty == Ty::F64) {
                Inst* n = f.new_inst(Op::Load, Ty::F32);
                n->mem = Ty::F32, n->ops = i->ops, n->align_log = i->align_log, n->tbaa = i->tbaa;
                b->insert_at(k++, n);
                forget_access(i);
                set_form(i, Op::FExt, {n});
            } else continue;
            any = true;
        }
    return any;
}

class WordViews {
   public:
    explicit WordViews(Function& f) : f_(f) {}
    bool run() {
        find_uses();
        for (auto& [slot, uses] : uses_)
            if (!escaped_.contains(slot) && slot->imm <= 256) collect_mixed(uses);
        for (const Use& u : work_) {
            IRBuilder ib = IRBuilder(f_).before(u.i);
            if (ty_size(u.i->mem) == 8) split_pair(ib, u);
            else if (u.i->op == Op::Load) load_word(ib, u);
            else store_word(ib, u);
        }
        return !work_.empty();
    }

   private:
    struct Use {
        Inst* i;
        i64 off;
        i64 word() const { return off >> 2; }
    };
    enum View : u32 {
        whole_int = 1, whole_float = 2, in_parts = 4, otherwise = 8, half_of_long = 16, half_of_double = 32
    };

    Function& f_;
    UnorderedMap<const Inst*, Vec<Use>> uses_;
    UnorderedSet<const Inst*> escaped_;
    Vec<Use> work_;

    void find_uses() {
        for (Inst* i : insts_of(f_)) {
            const bool access = i->op == Op::Load || i->op == Op::Store;
            for (usize k = 0; k < i->ops.size(); ++k) {
                if (i->ops[k]->ty != Ty::I64) continue;
                const auto [base, off] = base_offset(i->ops[k]);
                if (base->op != Op::Alloca) continue;
                if (access && k == 0) uses_[base].push_back({i, off});
                else if (i->op != Op::Add || k || !i->ops[1]->is_const()) escaped_.insert(base);
            }
        }
    }

    static bool is_pair(const Use& u) {
        const Inst* value = u.i->op == Op::Load ? u.i : u.i->ops[1];
        return (u.i->mem == Ty::I64 || u.i->mem == Ty::F64) && !(u.off & 7) && value->ty == u.i->mem;
    }
    static u32 view(const Use& u) {
        const i64 n = ty_size(u.i->mem);
        if (is_pair(u)) return u.i->mem == Ty::F64 ? half_of_double : half_of_long;
        if (is_vec_ty(u.i->ty) || n <= 0 || n > 4 || (u.off & (n - 1))) return otherwise;
        return n < 4 ? in_parts : u.i->mem == Ty::F32 ? whole_float : whole_int;
    }

    void collect_mixed(const Vec<Use>& uses) {
        UnorderedMap<i64, u32> views;
        for (const Use& u : uses)
            for (i64 w = u.word(); w <= (u.off + max<i64>(ty_size(u.i->mem), 1) - 1) >> 2; ++w)
                views[w] |= w == u.word() || is_pair(u) ? view(u) : u32(otherwise);
        for (const Use& u : uses) {
            const u32 seen = views[u.word()] | (is_pair(u) ? views[u.word() + 1] : 0);
            const int whole_views = std::popcount(seen & (whole_int | whole_float | in_parts));
            const bool in_double = seen & half_of_double, only_in_long = (seen & half_of_long) && !in_double;
            if (!(seen & otherwise) && !only_in_long && whole_views > (in_double ? 0 : 1)) work_.push_back(u);
            else if (seen == in_parts && different_sizes(uses, u.word())) work_.push_back(u);
        }
    }
    static bool different_sizes(const Vec<Use>& uses, i64 word) {
        u32 sizes = 0;
        for (const Use& u : uses)
            if (u.word() == word) sizes |= u32(ty_size(u.i->mem));
        return std::popcount(sizes) > 1;
    }

    static void split_pair(IRBuilder& ib, const Use& u) {
        Inst *i = u.i, *low = i->ops[0], *high = ib.offset(low, 4);
        if (i->op == Op::Load) {
            Inst* v = ib.make(Op::ZExt, Ty::I64, {ib.load(Ty::I32, Ty::I32, high, true)});
            v = ib.make(Op::Shl, Ty::I64, {v, ib.constant(Ty::I64, 32)});
            v = ib.make(Op::Or, Ty::I64, {v, ib.make(Op::ZExt, Ty::I64, {ib.load(Ty::I32, Ty::I32, low, true)})});
            forget_access(i);
            set_form(i, i->ty == Ty::F64 ? Op::Bitcast : Op::Copy, {v});
            return;
        }
        Inst* v = i->ops[1]->ty == Ty::F64 ? ib.make(Op::Bitcast, Ty::I64, {i->ops[1]}) : i->ops[1];
        Inst* upper = ib.make(Op::Shr, Ty::I64, {v, ib.constant(Ty::I64, 32)});
        ib.store(Ty::I32, high, ib.make(Op::Trunc, Ty::I32, {upper}));
        i->mem = Ty::I32, i->align_log = 2, i->tbaa = 0;
        set_operand(i, 1, ib.make(Op::Trunc, Ty::I32, {v}));
    }

    static void load_word(IRBuilder& ib, const Use& u) {
        Inst* i = u.i;
        const i64 n = ty_size(i->mem), shift = (u.off & 3) * 8;
        Inst* w = ib.load(Ty::I32, Ty::I32, ib.offset(i->ops[0], -(u.off & 3)), true);
        const Op widen = i->mem_signed ? Op::SExt : Op::ZExt;
        if (n == 4 && i->mem == Ty::F32) {
            if (i->ty == Ty::F32) set_form(i, Op::Bitcast, {w});
            else set_form(i, Op::FExt, {ib.make(Op::Bitcast, Ty::F32, {w})});
        } else if (n == 4) {
            set_form(i, i->ty == Ty::I64 ? widen : Op::Copy, {w});
        } else {
            const Op part = i->mem_signed ? n == 1 ? Op::SExt8 : Op::SExt16 : n == 1 ? Op::ZExt8 : Op::ZExt16;
            Inst* x = shift ? ib.make(Op::Shr, Ty::I32, {w, ib.constant(Ty::I32, shift)}) : w;
            if (i->ty == Ty::I64) set_form(i, widen, {ib.make(part, Ty::I32, {x})});
            else set_form(i, part, {x});
        }
        forget_access(i);
    }

    static void store_word(IRBuilder& ib, const Use& u) {
        Inst* i = u.i;
        const i64 n = ty_size(i->mem), shift = (u.off & 3) * 8;
        Inst *at = ib.offset(i->ops[0], -(u.off & 3)), *v = i->ops[1];
        if (v->ty == Ty::F64) v = ib.make(Op::FTrunc, Ty::F32, {v});
        if (v->ty == Ty::F32) v = ib.make(Op::Bitcast, Ty::I32, {v});
        if (v->ty == Ty::I64) v = ib.make(Op::Trunc, Ty::I32, {v});
        if (n < 4) {
            const u32 mask = (1u << (n * 8)) - 1;
            Inst* old = ib.load(Ty::I32, Ty::I32, at, true);
            old = ib.make(Op::And, Ty::I32, {old, ib.constant(Ty::I32, i32(~(mask << shift)))});
            v = ib.make(Op::And, Ty::I32, {v, ib.constant(Ty::I32, i32(mask))});
            if (shift) v = ib.make(Op::Shl, Ty::I32, {v, ib.constant(Ty::I32, shift)});
            v = ib.make(Op::Or, Ty::I32, {old, v});
        }
        i->mem = Ty::I32, i->align_log = 2, i->tbaa = 0;
        set_operands(i, {at, v});
    }
};

static bool settle_word_views(Function& f) { return WordViews(f).run(); }

static bool load_before_choice(Function& f) {
    bool any = false;
    for (usize n = 0; n < f.blocks.size(); ++n) {
        Block* b = f.blocks[n];
        if (b->insts.empty() || b->insts[0]->op != Op::Phi || b->preds.size() > 4 || contains(b->preds, b)) continue;
        const usize size = b->insts.size();
        for (usize k = 0; k < size; ++k) {
            Inst* i = b->insts[k];
            if (has_side_effects(i->op) || is_terminator(i->op)) break;
            if (i->op != Op::Load) continue;
            const auto [p, off] = base_offset(i->ops[0]);
            if (p->op != Op::Phi || p->block != b || p->ops.size() != b->preds.size() || !mixed_choice(p)) continue;
            Vec<Inst*> loads;
            for (usize e = 0; e < p->ops.size(); ++e) {
                Block* from = b->preds[e];
                if (from->succs.size() != 1) from = split_edge(f, from, b);
                IRBuilder ib = IRBuilder(f).before_terminator(from);
                Inst* l = ib.load(i->ty, i->mem, ib.offset(p->ops[e], off), i->mem_signed);
                l->align_log = i->align_log, l->boolean = i->boolean, l->tbaa = i->tbaa;
                loads.push_back(l);
            }
            set_form(i, Op::Phi, {});
            set_operands(i, loads.begin(), loads.end());
            forget_access(i);
            b->erase_at(k);
            b->insert_at(0, i);
            any = true;
        }
    }
    if (any) number_blocks(f);
    return any;
}

class ChosenLocals {
   public:
    explicit ChosenLocals(Function& f) : f_(f), replaced_(f) { uses_.build(f); }
    bool run() {
        find_choices();
        if (choices_.empty()) return false;
        for (const Inst* a : f_.blocks[0]->insts)
            if (a->op == Op::Alloca && !accesses_through(a)) held_.insert(a);
        while (drop_held()) {}
        if (choices_.empty()) return false;
        number_ways();
        for (const Op op : {Op::Load, Op::Store})
            for (const auto& [choice, which] : order_)
                for (const Access& a : accesses_[choice]) {
                    if (a.i->op != op) continue;
                    if (op == Op::Load) load_all(a, choice, which);
                    else store_all(a, choice, which);
                    kill(a.i);
                }
        replaced_.apply(f_, true);
        return true;
    }

   private:
    struct Way {
        Inst* local;
        i64 at;
    };
    struct Access {
        Inst* i;
        i64 off;
    };
    Function& f_;
    UseLists uses_;
    UnorderedMap<Inst*, Vec<Way>> choices_;
    UnorderedMap<Inst*, Vec<Access>> accesses_;
    UnorderedSet<const Inst*> held_;
    Vec<Pair<Inst*, Inst*>> order_;
    Replacer replaced_;

    static Vec<Way> ways_of(const Inst* choice) {
        if (choice->ty != Ty::I64 || (choice->op != Op::Phi && choice->op != Op::Select)) return {};
        Vec<Way> ways;
        for (usize k = choice->op == Op::Select; k < choice->ops.size(); ++k) {
            const auto [base, off] = base_offset(choice->ops[k]);
            if (base->op != Op::Alloca || base->imm > device_split_max || ways.size() == 4) return {};
            ways.push_back({base, off});
        }
        return ways;
    }
    void find_choices() {
        for (Inst* i : insts_of(f_))
            if (Vec<Way> ways = ways_of(i); ways.size() > 1) choices_[i] = std::move(ways);
    }

    Optional<Vec<Access>> accesses_through(const Inst* from) {
        Vec<Access> all;
        Vec<Pair<const Inst*, i64>> work{{from, 0}};
        while (!work.empty()) {
            const auto [a, off] = take_back(work);
            for (Inst* i : uses_.of(a)) {
                const bool access = i->op == Op::Load || (i->op == Op::Store && i->ops[1] != a);
                if (i->op == Op::Add && i->ops[0] == a && i->ops[1]->is_const())
                    work.push_back({i, off + i->ops[1]->imm});
                else if (access && !is_ivec_ty(i->mem)) all.push_back({i, off});
                else if (from->op != Op::Alloca || !choices_.contains(i)) return {};
            }
        }
        return all;
    }

    bool drop_held() {
        bool any = false;
        for (auto it = choices_.begin(); it != choices_.end();) {
            auto& [choice, ways] = *it;
            const Optional<Vec<Access>> all = accesses_through(choice);
            const bool good = all && std::ranges::all_of(ways, [&](const Way& w) {
                return !held_.contains(w.local) && std::ranges::all_of(*all, [&](const Access& a) {
                    return within(w.at + a.off, ty_size(a.i->mem), 0, w.local->imm);
                });
            });
            if (good) {
                accesses_[choice] = *all, ++it;
                continue;
            }
            for (const Way& w : ways) held_.insert(w.local);
            accesses_.erase(choice), it = choices_.erase(it), any = true;
        }
        return any;
    }

    void number_ways() {
        for (Block* b : f_.blocks)
            for (Inst* choice : Vec<Inst*>(b->insts.begin(), b->insts.end())) {
                const auto it = choices_.find(choice);
                if (it == choices_.end()) continue;
                Inst* which = choice->op == Op::Select ? choice->ops[0] : f_.new_inst(Op::Phi, Ty::I32);
                if (choice->op == Op::Phi) {
                    Vec<Inst*> numbers;
                    for (usize k = 0; k < it->second.size(); ++k)
                        numbers.push_back(IRBuilder(f_).entry_const(Ty::I32, i64(k)));
                    set_operands(which, numbers.begin(), numbers.end());
                    b->insert_at(0, which);
                }
                order_.push_back({choice, which});
            }
    }

    static Inst* is_way(IRBuilder& ib, const Inst* choice, Inst* which, usize k) {
        if (choice->op == Op::Select) return ib.cmp(k ? Op::Eq : Op::Ne, which, ib.constant(which->ty, 0));
        return ib.cmp(Op::Eq, which, ib.constant(Ty::I32, i64(k)));
    }
    static Inst* load_way(IRBuilder& ib, const Access& a, const Way& w, Ty type, bool sign) {
        Inst* l = ib.load(type, a.i->mem, ib.offset(w.local, w.at + a.off), sign);
        l->boolean = a.i->boolean;
        return l;
    }
    void load_all(const Access& a, Inst* choice, Inst* which) {
        IRBuilder ib = IRBuilder(f_).before(a.i);
        const Vec<Way>& ways = choices_[choice];
        Inst* v = load_way(ib, a, ways[0], a.i->ty, a.i->mem_signed);
        for (usize k = 1; k < ways.size(); ++k) {
            Inst* chosen = is_way(ib, choice, which, k);
            v = ib.select(chosen, load_way(ib, a, ways[k], a.i->ty, a.i->mem_signed), v);
        }
        replaced_.set(a.i, v);
    }
    void store_all(const Access& a, Inst* choice, Inst* which) {
        IRBuilder ib = IRBuilder(f_).before(a.i);
        const Ty mem = a.i->mem;
        Inst* now = a.i->ops[1];
        if (mem == Ty::F32 && now->ty == Ty::F64) now = ib.make(Op::FTrunc, Ty::F32, {now});
        for (usize k = 0; const Way& w : choices_[choice]) {
            const bool sign = ty_size(mem) < 4 && read_signed(f_, w.local, w.at + a.off, mem);
            Inst* old = load_way(ib, a, w, now->ty, sign);
            Inst* address = ib.offset(w.local, w.at + a.off);
            ib.store(mem, address, ib.select(is_way(ib, choice, which, k++), now, old));
        }
    }
};

static bool access_both_locals(Function& f) { return ChosenLocals(f).run(); }

}
