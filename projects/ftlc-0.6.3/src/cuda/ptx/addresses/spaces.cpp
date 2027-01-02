// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "cuda/ptx/device.h"

namespace Ftl::Ptx {

static bool from_shared(const Inst* i) { return has_text(i, "ptx:cvta.shared.u64 %0, %1;"); }

static const Inst* named_object(const Inst* a) {
    auto is_index = [](const Inst* x) {
        return x->is_const() || x->op == Op::SExt || x->op == Op::ZExt || x->op == Op::Shl || x->op == Op::Mul;
    };
    for (int depth = 0; depth < 12; ++depth) {
        if (a->op == Op::Arg || a->op == Op::Alloca || a->op == Op::GlobalAddr) return a;
        if (a->op != Op::Add && a->op != Op::Copy) return nullptr;
        const Inst* p = a->ops[0];
        if (a->op == Op::Add) {
            if (is_index(p) == is_index(a->ops[1])) return nullptr;
            if (is_index(p)) p = a->ops[1];
        }
        a = p;
    }
    return nullptr;
}

static bool spread_restrict(const Module& m, Function& f) {
    if (!f.kernel || f.restrict_params.empty()) return false;
    const usize params = f.restrict_params.size();
    auto is_marked = [&](usize param) { return param < params && f.restrict_params[param]; };
    Vec<u8> read(params, 0), written(params, 0);
    for (const Inst* i : insts_of(f)) {
        if (i->op == Op::MemCopy || i->op == Op::Syscall || i->op == Op::VMem) return false;
        if (i->op == Op::Call && writes(i)) return false;
        if ((i->op != Op::Store && i->op != Op::Load) || i->ops[0]->ty != Ty::I64 || i->ops[0]->is_const()) continue;
        const Inst* object = named_object(i->ops[0]);
        const bool store = i->op == Op::Store;
        if (store && (!object || (object->op == Op::GlobalAddr && !in_shared_memory(m, object)))) return false;
        if (!object || object->op != Op::Arg) continue;
        const usize n = usize(object->imm);
        if (store && !is_marked(n)) return false;
        if (store) written[n] = 1;
        else if (n < params && !is_marked(n) && !f.kernel->params[n].by_ref) read[n] = 1;
    }
    if (none_of(read, [](u8 r) { return r != 0; })) return false;
    auto& of_kernel = const_cast<KernelInfo*>(f.kernel)->params;
    const bool by_call = any_of(of_kernel, &KernelParam::by_call);
    for (usize k = 0; k < params; ++k)
        if (read[k] && !written[k]) f.restrict_params[k] = 2, of_kernel[k].by_call |= by_call;
    return true;
}

class SpaceTests {
   public:
    SpaceTests(const Module& m, Function& f) : m_(m), f_(f) {}
    bool run() {
        bool any = false;
        for (Inst* i : listed_insts_of(f_)) {
            const StringView asked = asked_space(i);
            if (asked.empty()) continue;
            found_.clear();
            const StringView space = space_of(i->ops[0]);
            if (space.empty() || space == open) continue;
            set_form(i, Op::Copy, {IRBuilder(f_).entry_const(Ty::I32, asked == space)});
            i->callee = nullptr, any = true;
        }
        return any;
    }

   private:
    static constexpr StringView open = "?";
    const Module& m_;
    Function& f_;
    UnorderedMap<const Inst*, StringView> found_;

    static StringView asked_space(const Inst* i) {
        constexpr StringView prefix = "ptx:{ .reg .pred p; isspacep.", suffix = " p, %1; selp.b32 %0, 1, 0, p; }";
        if (i->op != Op::Call || !i->callee || !i->callee->ptx || i->ty != Ty::I32) return {};
        if (i->ops.size() != 1 || i->ops[0]->ty != Ty::I64) return {};
        const StringView text = i->callee->ptx;
        if (!text.starts_with(prefix) || !text.ends_with(suffix)) return {};
        const StringView asked = text.substr(prefix.size(), text.size() - prefix.size() - suffix.size());
        if (asked == "shared::cta" || asked == "shared::cluster") return "shared";
        const bool known = asked == "global" || asked == "shared" || asked == "local" || asked == "const"
            || asked == "param";
        return known ? asked : StringView{};
    }
    StringView space_of(const Inst* a, int depth = 0) {
        if (a->op == Op::Alloca) return "local";
        if (from_shared(a) || in_shared_memory(m_, a)) return "shared";
        if (a->op == Op::GlobalAddr && a->imm >= 0)
            return m_.globals[usize(a->imm)].space == Cuda::Space::Const ? "const" : "global";
        if (a->op == Op::Arg && f_.kernel) {
            const KernelParam& p = f_.kernel->params[usize(a->imm)];
            return p.pointer && !p.by_ref ? "global" : "";
        }
        if (a->ty != Ty::I64 || depth > 24) return "";
        if (a->op == Op::Copy) return space_of(a->ops[0], depth + 1);
        if (a->op != Op::Add && a->op != Op::Phi && a->op != Op::Select) return "";
        if (const auto [at, fresh] = found_.emplace(a, open); !fresh) return at->second;
        const StringView space = a->op == Op::Add ? space_of_sum(a, depth) : space_of_choice(a, depth);
        return found_[a] = space;
    }
    StringView space_of_sum(const Inst* a, int depth) {
        const StringView x = space_of(a->ops[0], depth + 1), y = space_of(a->ops[1], depth + 1);
        return x.empty() ? y : y.empty() ? x : "";
    }
    StringView space_of_choice(const Inst* a, int depth) {
        StringView all = open;
        for (usize k = a->op == Op::Select; k < a->ops.size() && !all.empty(); ++k) {
            const StringView space = space_of(a->ops[k], depth + 1);
            if (all == open) all = space;
            else if (space != open && space != all) all = "";
        }
        return all;
    }
};

static bool know_spaces(const Module& m, Function& f) { return SpaceTests(m, f).run(); }

struct Place {
    Inst* base;
    i64 off;
};

static Place place_of(Inst* a) {
    i64 off = 0;
    while (a->op == Op::Add && a->ops[1]->is_const() && std::abs(off + a->ops[1]->imm) < (1 << 30))
        off += a->ops[1]->imm, a = a->ops[0];
    return {a, off};
}

class SharedBases {
   public:
    SharedBases(const Module& m, Function& f) : m_(m), f_(f) {}
    bool run() {
        for (Inst* i : insts_of(f_)) {
            if (i->op == Op::Copy && i->ty == Ty::I32 && i->ops[0]->op == Op::GlobalAddr)
                uses_of(i->ops[0]->imm).copies.push_back(i);
            if ((i->op != Op::Load && i->op != Op::Store) || i->ops[0]->ty != Ty::I64) continue;
            const Inst* v = place_of(i->ops[0]).base;
            if (!in_shared_memory(m_, v)) continue;
            order_blocks();
            if (loops_ && i->block->loop_depth > 0) uses_of(v->imm).named.push_back(i);
        }
        bool any = false;
        for (i64 global : order_) any |= share(global, bases_.at(global));
        if (any) simplify(f_), eliminate_dead_code(f_);
        return any;
    }

   private:
    struct Uses {
        Vec<Inst*> copies, named;
    };
    const Module& m_;
    Function& f_;
    UnorderedMap<i64, Uses> bases_;
    Vec<i64> order_;
    bool ordered_ = false, loops_ = false;

    Uses& uses_of(i64 global) {
        auto [it, added] = bases_.try_emplace(global);
        if (added) order_.push_back(global);
        return it->second;
    }
    void order_blocks() {
        if (exchange(ordered_, true)) return;
        compute_rpo(f_);
        compute_dominators(f_);
        loops_ = has_cycle(f_, true);
        if (loops_) compute_loop_depth(f_);
    }
    bool share(i64 global, const Uses& uses) {
        if (uses.named.empty() && (Cuda::arch.sm < 100 || uses.copies.size() < 2)) return false;
        order_blocks();
        Block* at = uses.named.empty() ? uses.copies[0]->block : uses.named[0]->block;
        for (const Vec<Inst*>* list : {&uses.copies, &uses.named})
            for (const Inst* i : *list) at = nearest_common(at, i->block);
        if (!uses.named.empty())
            while (at && at->loop_depth > 0) at = at->idom;
        if (!at) return false;
        IRBuilder ib = IRBuilder(f_).after_phis(at);
        Inst* v = ib.make(Op::GlobalAddr, Ty::I64);
        v->imm = global;
        Inst* base = ib.make(Op::Copy, Ty::I32, {v});
        Inst* wide = uses.named.empty() ? nullptr : ib.make(Op::ZExt, Ty::I64, {base});
        for (Inst* i : uses.copies) set_form(i, Op::Add, {base, IRBuilder(f_).entry_const(Ty::I32, 0)});
        for (Inst* i : uses.named) {
            const i64 off = place_of(i->ops[0]).off;
            set_operand(i, 0, off ? IRBuilder(f_).before(i).offset(wide, off) : wide);
        }
        return true;
    }
};

static bool one_shared_base(const Module& m, Function& f) {
    return Cuda::arch.sm >= 90 && SharedBases(m, f).run();
}

static Vec<u8> loops_with_ways_out(Function& f) {
    compute_rpo(f);
    Vec<u8> all(f.blocks.size(), 0), in;
    for (Block* h : f.blocks) {
        Vec<Block*> latches, body;
        for (Block* p : h->preds)
            if (p->rpo >= h->rpo) latches.push_back(p);
        if (latches.empty()) continue;
        in.assign(all.size(), 0);
        loop_body(h, latches, body, in);
        usize ways = 0;
        for (const Block* b : body)
            for (const Block* s : b->succs) ways += !in[usize(s->id)];
        if (ways < 2) continue;
        for (const Block* b : body) all[usize(b->id)] = 1;
    }
    return all;
}

class ShortAddresses {
   public:
    ShortAddresses(const Module& m, Function& f)
        : m_(m), f_(f), low_(usize(f.next_id), nullptr), short_(low_.size(), -1), holds_(low_.size(), -1) {}
    bool run() {
        bool any = false;
        for (Block* b : f_.blocks)
            for (usize k = 0; k < b->insts.size(); ++k) any |= shorten_access(b, k);
        for (Block* b : f_.blocks)
            for (usize k = 0; k < b->insts.size(); ++k)
                if (b->insts[k]->op != Op::Phi) any |= shorten_casts(b, k);
        return any;
    }

   private:
    const Module& m_;
    Function& f_;
    Vec<Inst*> low_;
    Vec<i8> short_, holds_;
    UnorderedMap<const Inst*, Place> parts_;
    UnorderedMap<const Inst*, Inst*> wide_;
    Vec<u8> searches_;

    bool is_new(const Inst* v) const { return usize(v->id) >= low_.size(); }
    bool is_root(const Inst* i) const { return i->op == Op::Alloca || from_shared(i) || in_shared_memory(m_, i); }
    static bool is_product(const Inst* v) {
        return (v->op == Op::Mul || v->op == Op::Shl) && v->ops[1]->is_const()
            && (v->op == Op::Mul || v->ops[1]->imm < 31);
    }
    bool is_short(const Inst* i, int depth = 0) {
        if (i->is_const() || i->ty != Ty::I64) return false;
        if (is_root(i)) return true;
        if (i->op != Op::Add || depth > 12) return false;
        i8& known = short_[usize(i->id)];
        if (known < 0) known = is_short(i->ops[0], depth + 1) != is_short(i->ops[1], depth + 1);
        return known != 0;
    }
    bool holds_root(const Inst* v, int depth = 0) {
        if (v->is_const() || v->ty != Ty::I64) return false;
        if (is_root(v)) return true;
        if (v->op != Op::Add && v->op != Op::Sub && !is_product(v)) return false;
        if (depth > 12) return true;
        i8& known = holds_[usize(v->id)];
        if (known < 0) known = holds_root(v->ops[0], depth + 1) || holds_root(v->ops[1], depth + 1);
        return known != 0;
    }
    IRBuilder behind(const Inst* v) const {
        if (v->op == Op::Phi) return IRBuilder(f_).after_phis(v->block);
        return IRBuilder(f_).at_index(v->block, v->block->index_of(v) + 1);
    }
    Inst* narrow(Inst* v, int depth = 0) {
        if (v->is_const()) return IRBuilder(f_).entry_const(Ty::I32, wrap_to(Ty::I32, v->imm));
        if (Inst* known = low_[usize(v->id)]) return known;
        Inst* r = nullptr;
        const bool sum = v->op == Op::Add || v->op == Op::Sub || is_product(v);
        if ((v->op == Op::SExt || v->op == Op::ZExt) && v->ops[0]->ty == Ty::I32) {
            r = v->ops[0];
        } else if (is_root(v)) {
            r = behind(v).make(Op::Copy, Ty::I32, {v});
        } else if (depth < 12 && sum && (is_short(v) || !holds_root(v))) {
            Inst *a = narrow(v->ops[0], depth + 1), *b = narrow(v->ops[1], depth + 1);
            r = behind(v).make(v->op, Ty::I32, {a, b});
        } else {
            r = behind(v).make(Op::Trunc, Ty::I32, {v});
        }
        return low_[usize(v->id)] = r;
    }
    Place split(Inst* v) {
        if (const auto p = parts_.find(v); p != parts_.end()) return p->second;
        Place r{v, 0};
        if ((v->op == Op::Add || v->op == Op::Mul || v->op == Op::Shl) && !v->ops[0]->is_const()) {
            const auto [a, x] = split(v->ops[0]);
            const bool sum = v->op == Op::Add, constant = v->ops[1]->is_const();
            const auto [b, y] = constant || !sum ? Place{v->ops[1], 0} : split(v->ops[1]);
            const auto without_constants = [&] {
                return IRBuilder(f_).at_index(v->block, v->block->index_of(v) + 1).make(v->op, Ty::I32, {a, b});
            };
            if (sum && constant) r = {a, wrap_to(Ty::I32, x + b->imm)};
            else if (sum && (x || y)) r = {without_constants(), wrap_to(Ty::I32, x + y)};
            else if (constant && x) {
                const i64 off = v->op == Op::Shl ? i64(u64(x) << (b->imm & 31)) : x * b->imm;
                r = {without_constants(), wrap_to(Ty::I32, off)};
            }
        }
        return parts_[v] = r;
    }
    bool leaves_early(const Block* b) {
        if (searches_.empty()) searches_ = loops_with_ways_out(f_);
        return searches_[usize(b->id)] != 0;
    }

    bool shorten_access(Block* b, usize& k) {
        Inst* i = b->insts[k];
        if (is_new(i) || (i->op != Op::Load && i->op != Op::Store && !is_atomic_text(i))) return false;
        if (i->ops.empty() || i->ops[0]->ty != Ty::I64) return false;
        const auto [a, added] = place_of(i->ops[0]);
        if (is_new(a) || (is_root(a) && a->op != Op::Call) || !is_short(a) || leaves_early(b)) return false;
        const auto [base, more] = split(narrow(a));
        const i64 off = wrap_to(Ty::I32, added + more);
        Inst*& wide = wide_[base];
        if (!wide)
            wide = IRBuilder(f_).at_index(base->block, base->block->index_of(base) + 1).make(Op::ZExt, Ty::I64, {base});
        k = b->index_near(i, k);
        set_operand(i, 0, off ? IRBuilder(f_).at_index(b, k).offset(wide, off) : wide);
        k = b->index_near(i, k);
        return true;
    }
    bool shorten_casts(Block* b, usize& k) {
        Inst* i = b->insts[k];
        bool any = false;
        for (usize n = 0; n < i->ops.size(); ++n) {
            const Inst* t = i->ops[n];
            if (t->op != Op::Trunc || t->ty != Ty::I32 || !has_text(t->ops[0], "ptx:cvta.to.shared.u64 %0, %1;"))
                continue;
            Inst* a = t->ops[0]->ops[0];
            if (is_new(a) || !is_short(a) || leaves_early(b)) continue;
            const auto [base, off] = split(narrow(a));
            k = b->index_near(i, k);
            IRBuilder ib = IRBuilder(f_).at_index(b, k);
            set_operand(i, n, off ? ib.make(Op::Add, Ty::I32, {base, ib.entry_const(Ty::I32, off)}) : base);
            k = b->index_near(i, k);
            any = true;
        }
        return any;
    }
};

static bool short_addresses(const Module& m, Function& f) { return ShortAddresses(m, f).run(); }

struct AsmOperand {
    Inst* i;
    usize n;
};

static bool is_address_in(StringView text, usize n) {
    const String number = std::to_string(n + 1);
    return text.contains("[%" + number + "]") || text.contains("[%{G" + number + "}]");
}

static bool add_beside_accesses(Function& f) {
    number_loops(f);
    auto sides_meet = [](const Block* d, const Block* b) {
        return std::ranges::all_of(d->succs, [&](const Block* s) {
            return s == b || (s->preds.size() == 1 && s->succs.size() == 1 && s->succs[0] == b);
        });
    };
    bool any = false;
    for (Block* b : f.blocks) {
        UnorderedMap<StringView, Vec<AsmOperand>> uses;
        for (Inst* i : b->insts) {
            if (i->op != Op::Call || !i->callee || !i->callee->ptx) continue;
            for (usize n = 0; n < i->ops.size(); ++n) {
                const Inst* a = i->ops[n];
                if (a->op != Op::Add || a->block == b || a->ops[0]->is_const() || !a->ops[1]->is_const()) continue;
                if (is_address_in(i->callee->ptx, n)) uses[i->callee->ptx].push_back({i, n});
            }
        }
        Block* const d = b->idom;
        const bool after_if = d && d->loop_depth == b->loop_depth && sides_meet(d, b);
        for (const auto& [text, all] : uses) {
            UnorderedMap<const Inst*, Inst*> made;
            for (const auto& [i, n] : all) {
                Inst* a = i->ops[n];
                Inst*& sum = made[a];
                if (!sum) {
                    const bool early = all.size() > 1 && after_if && d != a->block;
                    IRBuilder ib = early ? IRBuilder(f).after_phis(d) : IRBuilder(f).before(all[0].i);
                    sum = ib.make(Op::Add, a->ty, {a->ops[0], a->ops[1]});
                }
                set_operand(i, n, sum), any = true;
            }
        }
    }
    return any;
}

static bool many_descriptors_beside_uses(Function& f) {
    constexpr usize uniform_registers = 63;
    Vec<AsmOperand> uses;
    UnorderedSet<const Inst*> waiting;
    for (Inst* i : insts_of(f)) {
        if (i->op != Op::Call || !i->callee || !i->callee->ptx) continue;
        for (usize n = 0; n < i->ops.size(); ++n) {
            const Inst* d = i->ops[n];
            if (d->op != Op::Or || d->block == i->block || !d->ops[1]->is_const()) continue;
            if (d->ops[0]->op != Op::ZExt || d->ops[0]->ops[0]->ty != Ty::I32) continue;
            uses.push_back({i, n}), waiting.insert(d);
        }
    }
    if (2 * waiting.size() <= uniform_registers) return false;
    for (const auto& [i, n] : uses) {
        const Inst* d = i->ops[n];
        IRBuilder ib = IRBuilder(f).before(i);
        Inst* address = d->ops[0]->ops[0];
        if (address->op == Op::Add && address->block != i->block && address->ops[1]->is_const())
            address = ib.make(Op::Add, Ty::I32, {address->ops[0], address->ops[1]});
        set_operand(i, n, ib.make(Op::Or, d->ty, {ib.make(Op::ZExt, Ty::I64, {address}), d->ops[1]}));
    }
    return true;
}

class ThreadParts {
   public:
    explicit ThreadParts(Function& f) : f_(f) {}
    bool run() {
        number_loops(f_);
        count_operand_uses(f_, uses_);
        for (const Inst* i : insts_of(f_))
            if ((i->op == Op::Load || i->op == Op::Store) && i->block->loop_depth) find_sum(i->ops[0]);
        bool any = false;
        for (const Inst* part : order_) {
            if (sums_[part].size() < 2) continue;
            for (Sum& s : sums_[part]) add_last(s);
            any = true;
        }
        return any;
    }

   private:
    struct Step {
        Inst* sum;
        usize on;
    };
    struct Sum {
        Inst *whole, *part;
        Vec<Step> steps;
    };
    Function& f_;
    Vec<u32> uses_;
    UnorderedMap<const Inst*, bool> known_;
    UnorderedMap<const Inst*, Vec<Sum>> sums_;
    Vec<const Inst*> order_;

    bool is_common(const Inst* v) {
        if (v->is_const() || v->op == Op::GlobalAddr) return true;
        if (v->op == Op::Arg) return f_.kernel;
        if (v->op == Op::Load && in_parameter(f_, v->ops[0])) return true;
        if (v->op == Op::Call && v->ops.empty())
            return v->callee && (v->callee->name.starts_with("%nt") || v->callee->name.starts_with("%ct")
                || v->callee->name.starts_with("%nct"));
        const bool asm_text = v->op == Op::Call && v->callee && v->callee->ptx;
        if (!is_pure(v->op) && v->op != Op::Phi && !asm_text) return false;
        auto [at, fresh] = known_.try_emplace(v, true);
        if (!fresh) return at->second;
        bool all = std::ranges::all_of(v->ops, [&](const Inst* o) { return is_common(o); });
        if (v->op == Op::Phi)
            for (const Block* p : v->block->preds)
                if (const Inst* t = p->terminator(); all && t->op == Op::CondBr) all = is_common(t->ops[0]);
        return known_[v] = all;
    }
    void find_sum(Inst* a) {
        if (a->op != Op::Add || a->ty != Ty::I64) return;
        if (a->ops[1]->is_const() && a->ops[0]->op == Op::Add) a = a->ops[0];
        Sum s{a, a, {}};
        while (s.part->op == Op::Add && (s.part == a || uses_[usize(s.part->id)] == 1)) {
            const bool first_common = is_common(s.part->ops[0]);
            if (first_common == is_common(s.part->ops[1])) break;
            const usize on = first_common ? 1 : 0;
            s.steps.push_back({s.part, on}), s.part = s.part->ops[on];
        }
        if (s.steps.size() < 2 || s.steps[1].sum->block->loop_depth >= a->block->loop_depth) return;
        Vec<Sum>& all = sums_[s.part];
        if (any_of(all, [&](const Sum& o) { return o.whole == a; })) return;
        if (all.empty()) order_.push_back(s.part);
        all.push_back(std::move(s));
    }
    void add_last(const Sum& s) {
        const Step last = s.steps.back(), before = s.steps[s.steps.size() - 2];
        set_operand(before.sum, before.on, last.sum->ops[1 - last.on]);
        for (const Step& step : s.steps) step.sum->drop_ub_flags();
        Inst* rest = IRBuilder(f_).before(s.whole).make(Op::Add, Ty::I64, {s.whole->ops[0], s.whole->ops[1]});
        set_operands(s.whole, {rest, s.part});
    }
};

static bool thread_part_last(Function& f) { return has_cycle(f, true) && ThreadParts(f).run(); }

}
