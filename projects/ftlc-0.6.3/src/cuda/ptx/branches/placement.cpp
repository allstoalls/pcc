// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "cuda/ptx/device.h"

namespace Ftl::Ptx {

static bool reads_launch_size(const Inst* i) {
    return i->op == Op::Call && i->ops.empty() && i->callee && i->callee->ptx
        && (i->callee->name.starts_with("%nct") || i->callee->name.starts_with("%nt"));
}

static bool hoist_registers(Function& f) {
    if (!has_cycle(f, true)) return false;
    number_blocks(f);
    compute_rpo(f);
    compute_dominators(f);
    bool any = false;
    Vec<Block*> order = f.blocks;
    stable_sort(order, {}, [](const Block* b) { return -b->rpo; });
    for (Block* h : order) {
        SimpleLoop l;
        if (!l.find(h)) continue;
        l.find_body(f);
        for (Block* b : l.body)
            for (usize k = 0; k < b->insts.size(); ++k) {
                Inst* i = b->insts[k];
                if (!reads_launch_size(i)) continue;
                b->erase_at(k--);
                l.pre->insert_before_terminator(i);
                any = true;
            }
    }
    return any;
}

constexpr usize condition_registers = 7;

class TestsBehindLoops {
   public:
    explicit TestsBehindLoops(Function& f) : f_(f) {}
    bool run() {
        number_loops(f_);
        for (Inst* i : insts_of(f_))
            for (Inst* o : i->ops)
                if (is_int_compare(o->op)) readers_[o].push_back(i);
        if (readers_.size() <= condition_registers) return false;
        find_candidates();
        if (candidates_.empty()) return false;
        bool any = false;
        for (Block* h : f_.blocks)
            if (h->loop_depth == 1 && loop_header(h)) any |= clear_loop(h);
        return any;
    }

   private:
    Function& f_;
    UnorderedMap<const Inst*, Vec<Inst*>> readers_;
    Vec<Inst*> candidates_;
    Vec<u8> in_, after_;

    static const Inst* number(const Inst* c) {
        const Inst* x = c->ops[0];
        return x->op == Op::Add && x->ops[1]->is_const() ? x->ops[0] : x;
    }
    void find_candidates() {
        UnorderedMap<const Inst*, usize> tests;
        for (const auto& [c, r] : readers_) ++tests[number(c)];
        for (Inst* c : insts_of(f_)) {
            if (!readers_.contains(c) || tests[number(c)] <= condition_registers) continue;
            if (c->ops[1]->is_const() || (f_.kernel && c->ops[1]->op == Op::Arg)) candidates_.push_back(c);
        }
    }
    bool behind(const Block* b) const { return after_[usize(b->id)] && !in_[usize(b->id)]; }

    bool find_after(Block* h) {
        Vec<Block*> latches, body;
        for (Block* p : h->preds)
            if (dominates(h, p)) latches.push_back(p);
        in_.assign(f_.blocks.size(), 0);
        loop_body(h, latches, body, in_);
        after_ = in_;
        bool around = false;
        while (!body.empty()) {
            const Block* b = take_back(body);
            for (Block* s : b->succs) {
                around |= in_[usize(s->id)] && !in_[usize(b->id)];
                if (!after_[usize(s->id)]) after_[usize(s->id)] = 1, body.push_back(s);
            }
        }
        return !around;
    }
    bool crosses(const Inst* c) {
        if (after_[usize(c->block->id)]) return false;
        bool read_behind = false;
        for (const Inst* u : readers_[c]) {
            if (u->op == Op::Phi || in_[usize(u->block->id)]) return false;
            if (!behind(u->block)) continue;
            if (u->block->loop_depth) return false;
            read_behind = true;
        }
        return read_behind;
    }
    bool clear_loop(Block* h) {
        Vec<Inst*> before;
        for (Inst* c : candidates_)
            if (c->block != h && dominates(c->block, h)) before.push_back(c);
        if (before.size() <= condition_registers || !find_after(h)) return false;
        UnorderedMap<const Inst*, usize> tests;
        Vec<Inst*> kept;
        for (Inst* c : before)
            if (crosses(c)) kept.push_back(c), ++tests[number(c)];
        bool any = false;
        for (Inst* c : kept)
            if (tests[number(c)] > condition_registers) test_again(c), any = true;
        return any;
    }
    void test_again(Inst* c) {
        UnorderedMap<const Block*, Inst*> again;
        erase_if(readers_[c], [&](Inst* u) {
            if (!behind(u->block)) return false;
            Inst*& mine = again[u->block];
            if (!mine) {
                IRBuilder ib = IRBuilder(f_).after_phis(u->block);
                Inst* x = c->ops[0];
                if (x != number(c)) x = ib.make(Op::Add, x->ty, {x->ops[0], x->ops[1]});
                mine = ib.make(c->op, c->ty, {x, c->ops[1]});
            }
            replace_operand(u, c, mine);
            return true;
        });
    }
};

static bool test_again_behind_loops(Function& f) { return TestsBehindLoops(f).run(); }

static Block* one_way_in(Function& f, Block* h) {
    const Vec<Block*> preds(h->preds.begin(), h->preds.end());
    auto enters = [&](usize k) { return !dominates(h, preds[k]); };
    Block* m = f.new_block();
    IRBuilder ib(f, m);
    for (Inst* p : h->phis()) {
        Vec<Inst*> in, rest;
        for (usize k = 0; k < preds.size(); ++k) (enters(k) ? in : rest).push_back(p->ops[k]);
        Inst* v = in[0];
        if (any_of(in, [&](const Inst* o) { return o != in[0]; }))
            v = ib.make(Op::Phi, p->ty), set_operands(v, in.begin(), in.end());
        rest.push_back(v);
        set_operands(p, rest.begin(), rest.end());
    }
    ib.make(Op::Br, Ty::None);
    h->preds.clear();
    for (usize k = 0; k < preds.size(); ++k) (enters(k) ? m : h)->preds.push_back(preds[k]);
    for (Block* p : m->preds) p->succs.replace(h, m);
    h->preds.push_back(m), m->succs.push_back(h);
    m->idom = h->idom, m->rpo = h->idom->rpo, m->loop_depth = h->loop_depth - 1, h->idom = m;
    return m;
}

class TestsBetweenLoops {
   public:
    explicit TestsBetweenLoops(Function& f) : f_(f) {}
    bool run() {
        number_loops(f_);
        find_loops();
        if (loops_.size() < 2) return false;
        for (Inst* i : insts_of(f_))
            for (Inst* o : i->ops)
                if (o->block && is_int_compare(o->op)) {
                    Vec<Inst*>& r = readers_[o];
                    if (r.empty()) tests_.push_back(o);
                    r.push_back(i);
                }
        bool any = false;
        for (const Loop& l : loops_) any |= test_again_before(l);
        return any;
    }

   private:
    struct Loop {
        Block* h;
        Vec<u8> in;
        bool has(const Block* b) const { return usize(b->id) < in.size() && in[usize(b->id)]; }
    };
    Function& f_;
    Vec<Loop> loops_;
    UnorderedMap<const Inst*, Vec<Inst*>> readers_;
    Vec<Inst*> tests_;

    void find_loops() {
        for (Block* h : f_.blocks) {
            Vec<Block*> latches, body;
            for (Block* p : h->preds)
                if (h->rpo >= 0 && p->rpo >= h->rpo && dominates(h, p)) latches.push_back(p);
            if (latches.empty()) continue;
            Loop& l = loops_.emplace_back(h, Vec<u8>(f_.blocks.size(), 0));
            loop_body(h, latches, body, l.in);
        }
    }
    bool read_in(const Inst* c, const Loop& l) {
        return any_of(readers_[c], [&](const Inst* i) { return l.has(i->block); });
    }
    static bool stands_before(const Inst* c, const Loop& l) {
        return !l.has(c->block) && dominates(c->block, l.h) && l.h->loop_depth == c->block->loop_depth + 1;
    }
    void drop_costly(Vec<Inst*>& again, const Loop& second) const {
        UnorderedSet<const Inst*> read, kept;
        for (const Inst* i : insts_of(f_))
            if (!is_int_compare(i->op) && second.has(i->block)) read.insert(i->ops.begin(), i->ops.end());
        const auto is_held = [&](const Inst* v) { return uniform(f_, v) || read.contains(v); };
        usize words = 0;
        for (const Inst* c : again)
            for (const Inst* v : c->ops)
                if (!is_held(v) && kept.insert(v).second) words += (ty_size(v->ty) + 3) / 4;
        if (words < again.size()) return;
        erase_if(again, [&](const Inst* c) { return !std::ranges::all_of(c->ops, is_held); });
    }
    Vec<u8> blocks_before(const Block* b) const {
        Vec<u8> leads(f_.blocks.size(), 0);
        Vec<const Block*> work{b};
        while (!work.empty())
            for (const Block* p : take_back(work)->preds)
                if (!exchange(leads[usize(p->id)], u8(1))) work.push_back(p);
        return leads;
    }
    bool test_again_before(const Loop& second) {
        Vec<u8> leads;
        Vec<Inst*> again;
        for (Inst* c : tests_) {
            if (!stands_before(c, second) || !read_in(c, second)) continue;
            if (any_of(readers_[c], [](const Inst* i) { return i->op == Op::Phi; })) continue;
            auto keeps = [&](const Loop& l) {
                if (l.h->rpo >= second.h->rpo) return false;
                if (leads.empty()) leads = blocks_before(second.h);
                return leads[usize(l.h->id)] && !l.has(second.h) && stands_before(c, l) && read_in(c, l);
            };
            if (any_of(loops_, keeps)) again.push_back(c);
        }
        if (!again.empty()) drop_costly(again, second);
        if (again.empty()) return false;
        Block* pre = one_way_in(f_, second.h);
        for (Inst* c : again) {
            Inst* mine = IRBuilder(f_).before_terminator(pre).make(c->op, c->ty, {c->ops[0], c->ops[1]});
            erase_if(readers_[c], [&](Inst* i) {
                if (!second.has(i->block)) return false;
                replace_operand(i, c, mine);
                return true;
            });
        }
        return true;
    }
};

static bool test_again_between_loops(Function& f) { return TestsBetweenLoops(f).run(); }

class TestRenewer {
   public:
    explicit TestRenewer(Function& f) : f_(f) {}
    bool run() {
        if (f_.blocks.size() < 8) return false;
        number_blocks(f_);
        for (Inst* i : insts_of(f_))
            if (is_truth(i)) truths_.push_back(i);
        if (truths_.size() < 7) return false;
        find_uses();
        find_live();
        bool any = false;
        for (Inst* c : truths_) any |= renew(c);
        return any;
    }

   private:
    struct Uses {
        Vec<Inst*> by;
        bool phi = false;
    };
    static constexpr u32 most_kept = 5;
    Function& f_;
    Vec<Inst*> truths_;
    UnorderedMap<const Inst*, Uses> uses_;
    UnorderedMap<const Inst*, Vec<u8>> live_;
    Vec<u32> kept_;

    static bool is_truth(const Inst* i) {
        return i->block && i->ty == Ty::I32
            && (is_compare(i->op) || ((i->op == Op::And || i->op == Op::Or) && is_boolean(i)));
    }
    static bool tests_low_bit(const Inst* c) {
        const Inst* x = c->ops[0];
        if (!c->ops[1]->is_const(0) || x->op != Op::And || !x->ops[1]->is_const()) return false;
        const i64 mask = x->ops[1]->imm;
        return mask > 0 && mask <= 64 && !(mask & (mask - 1));
    }

    void find_uses() {
        for (Inst* i : insts_of(f_))
            for (const Inst* o : i->ops) {
                if (!is_truth(o)) continue;
                Uses& u = uses_[o];
                u.by.push_back(i), u.phi |= i->op == Op::Phi;
            }
    }
    void find_live() {
        const usize n = f_.blocks.size();
        kept_.assign(n, 0);
        for (const Inst* c : truths_) {
            const auto u = uses_.find(c);
            if (u == uses_.end()) continue;
            Vec<u8> in(n, 0);
            Vec<const Block*> work;
            const auto need = [&](const Block* b) {
                if (b != c->block && !exchange(in[b->id], 1)) work.push_back(b);
            };
            for (const Inst* i : u->second.by) {
                if (i->op != Op::Phi) need(i->block);
                else
                    for (usize k = 0; k < i->ops.size(); ++k)
                        if (i->ops[k] == c) need(i->block->preds[k]);
            }
            while (!work.empty()) std::ranges::for_each(take_back(work)->preds, need);
            for (usize k = 0; k < n; ++k) kept_[k] += in[k];
            live_[c] = std::move(in);
        }
    }
    bool renew(const Inst* c) {
        const auto live = live_.find(c);
        if (live == live_.end() || !is_int_compare(c->op) || !c->ops[1]->is_const()) return false;
        if (c->ops[0]->is_const() || c->ops[0]->ty != Ty::I32 || tests_low_bit(c)) return false;
        const Uses& uses = uses_[c];
        const Vec<u8>& in = live->second;
        bool full = false;
        for (usize k = 0; k < in.size(); ++k) full |= in[k] && kept_[k] > most_kept;
        if (!full || uses.phi) return false;
        UnorderedMap<const Block*, Inst*> made;
        for (Inst* i : uses.by) {
            if (i->block == c->block) continue;
            Inst*& test = made[i->block];
            if (!test) {
                const Inst* first = i;
                for (const Inst* o : uses.by)
                    if (o->block == i->block && i->block->index_of(o) < i->block->index_of(first)) first = o;
                test = IRBuilder(f_).before(first).cmp(c->op, c->ops[0], c->ops[1]);
            }
            for (usize k = 0; k < i->ops.size(); ++k)
                if (i->ops[k] == c) set_operand(i, k, test);
        }
        for (usize k = 0; k < in.size(); ++k) kept_[k] -= in[k];
        return true;
    }
};

static bool renew_tests(Function& f) { return TestRenewer(f).run(); }

class Sinker {
   public:
    Sinker(const Module& m, Function& f) : m_(m), f_(f) {}
    bool run() {
        if (f_.blocks.size() < 3) return false;
        number_loops(f_);
        order_ = f_.blocks;
        stable_sort(order_, {}, &Block::rpo);
        find_depths();
        bool any = move_with_loads();
        count_loads();
        for (const Block* b : order_)
            for (const Inst* p : b->phis())
                for (usize k = 0; k < p->ops.size(); ++k) read(p->ops[k], b->preds[k]);
        for (Block* b : std::views::reverse(order_)) any |= sink_from(b);
        for (Block* b : order_) any |= raise_places(b);
        return any;
    }

   private:
    static constexpr usize most_held = 96;
    static constexpr usize most_loads = 8;
    static constexpr int most_steps = 4;
    static constexpr usize most_sums = 4;
    using Insts = UnorderedSet<const Inst*>;

    const Module& m_;
    Function& f_;
    Vec<Block*> order_;
    Vec<i32> depth_;
    UnorderedMap<const Inst*, usize> loads_;
    UnorderedMap<const Inst*, int> steps_;
    UnorderedMap<const Inst*, Block*> at_;
    Insts awaited_, indices_;

    void find_depths() {
        depth_.resize(f_.blocks.size());
        for (const Block* b : order_) depth_[usize(b->id)] = b->loop_depth;
        if (Cuda::arch.sm < 100) return;
        Vec<Block*> latches, body;
        Vec<u8> mark(f_.blocks.size(), 0);
        for (Block* h : order_) {
            latches.clear();
            for (Block* p : h->preds)
                if (dominates(h, p)) latches.push_back(p);
            if (latches.empty() || !goes_round_once(h)) continue;
            loop_body(h, latches, body, mark);
            const bool many = words_held(body, mark) > most_held;
            for (const Block* b : body) mark[usize(b->id)] = 0, depth_[usize(b->id)] -= many;
        }
    }
    static usize words_held(const Vec<Block*>& body, const Vec<u8>& in) {
        Insts held;
        usize words = 0;
        for (const Block* b : body)
            for (const Inst* i : b->insts)
                for (const Inst* o : i->ops) {
                    if (!o->block || in[usize(o->block->id)] || o->is_const() || o->op == Op::Arg) continue;
                    if (held.insert(o).second) words += (ty_size(o->ty) + 3) / 4;
                }
        return words;
    }
    bool deeper(const Block* a, const Block* b) const { return depth_[usize(a->id)] > depth_[usize(b->id)]; }

    static bool may_move(const Inst* i) {
        switch (i->op) {
            case Op::Add: case Op::Sub: case Op::Mul: case Op::MulHU: case Op::MulHS: case Op::Shl: case Op::Shr:
            case Op::Sar: case Op::And: case Op::Or: case Op::Xor: case Op::Neg: case Op::Not: case Op::SExt:
            case Op::ZExt: case Op::Trunc: case Op::SExt8: case Op::ZExt8: case Op::SExt16: case Op::ZExt16:
            case Op::SDiv: case Op::UDiv: case Op::SRem: case Op::URem: case Op::FAdd: case Op::FSub: case Op::FMul:
            case Op::FFma: case Op::FNeg: case Op::FDiv: case Op::FMin: case Op::FMax: case Op::FAbs: case Op::FSqrt:
            case Op::FRound: case Op::SIToF: case Op::UIToF: case Op::FExt: case Op::FTrunc: case Op::Bitcast:
            case Op::Select: return true;
            case Op::Call:
                return i->callee && i->callee->ptx
                    && (((i->callee->attrs & FnAttr::Const) && is_float(i->ty))
                        || (i->callee->name.starts_with("%") && i->ops.empty()));
            default: return is_compare(i->op);
        }
    }
    static bool costly(const Inst* i) {
        return i->op == Op::FSqrt || i->op == Op::FDiv || i->op == Op::Call || is_div(i->op);
    }
    bool avoidable(Block* from, const Block* to) const {
        Vec<u8> seen(f_.blocks.size(), 0);
        Vec<Block*> work{from};
        while (!work.empty()) {
            Block* b = take_back(work);
            if (b->succs.empty()) return b->terminator()->op != Op::Unreachable;
            for (Block* s : b->succs) {
                if (s == to || seen[usize(s->id)]) continue;
                if (s == from) return true;
                seen[usize(s->id)] = 1, work.push_back(s);
            }
        }
        return false;
    }

    bool move_with_loads() {
        UseLists uses;
        uses.build(f_);
        bool any = false;
        Vec<Inst*> along;
        for (Block* b : order_)
            for (Block* arm : b->succs) {
                if (b->succs.size() < 2 || arm->preds.size() != 1 || deeper(arm, b)) continue;
                along.clear();
                for (usize k = b->insts.size() - 1; k-- > 0;) {
                    Inst* i = b->insts[k];
                    if (i->op == Op::Phi || writes_memory(i)) break;
                    const auto inside = [&](const Inst* u) { return read_inside(i, u, arm, along); };
                    if ((i->op == Op::Load || may_move(i) || pure_call(i)) && std::ranges::all_of(uses.of(i), inside))
                        along.push_back(i);
                }
                if (usize(count_if(along, [](const Inst* i) { return i->op == Op::Load; })) <= most_loads) continue;
                for (Inst* i : along) move_to(i, arm);
                any = true;
            }
        return any;
    }
    static bool writes_memory(const Inst* i) { return has_side_effects(i->op) && !pure_call(i); }
    static bool read_inside(const Inst* i, const Inst* u, const Block* arm, const Vec<Inst*>& along) {
        if (u->op != Op::Phi) return contains(along, u) || dominates(arm, u->block);
        for (usize o = 0; o < u->ops.size(); ++o)
            if (u->ops[o] == i && !dominates(arm, u->block->preds[o])) return false;
        return true;
    }
    static void move_to(Inst* i, Block* to) {
        i->block->erase_inst(i);
        to->insert_at(to->count_leading(Op::Phi), i);
    }

    void count_loads() {
        for (const Block* b : order_)
            for (const Inst* i : b->insts) {
                usize n = i->op == Op::Load;
                if (!n && i->op != Op::Phi)
                    for (const Inst* o : i->ops)
                        if (const auto l = loads_.find(o); l != loads_.end() && o->block == b) n += l->second;
                if (n) loads_[i] = min(n, most_loads + 1);
            }
    }
    void read(const Inst* o, Block* in) {
        if (!o->block || o->is_const() || !may_move(o)) return;
        auto [p, fresh] = at_.try_emplace(o, in);
        if (!fresh) p->second = p->second ? nearest_common(p->second, in) : nullptr;
    }

    static Vec<const Inst*> parts(const Inst* address) {
        Insts met{address};
        Vec<const Inst*> open{address}, found;
        while (!open.empty()) {
            const Inst* a = take_back(open);
            const bool product = (a->op == Op::Mul || a->op == Op::Shl) && a->ops[1]->is_const();
            if (a->op == Op::Add || a->op == Op::SExt || a->op == Op::ZExt || product) {
                for (const Inst* o : a->ops)
                    if (met.insert(o).second) open.push_back(o);
            } else if (!a->is_const()) {
                found.push_back(a);
            }
        }
        return found;
    }
    bool is_near(const Inst* a) const {
        if (a->op == Op::Arg) return f_.kernel && f_.kernel->params[usize(a->imm)].by_ref;
        return a->op == Op::Alloca
            || (a->op == Op::GlobalAddr && a->imm >= 0 && m_.globals[usize(a->imm)].space != Cuda::Space::Global);
    }
    Insts far_loads(const Inst* value) const {
        Insts met{value}, found;
        Vec<const Inst*> open{value};
        while (!open.empty()) {
            const Inst* i = take_back(open);
            if (i->block != value->block || i->op == Op::Phi) continue;
            if (i->op != Op::Load) {
                for (const Inst* o : i->ops)
                    if (loads_.contains(o) && met.insert(o).second) open.push_back(o);
            } else if (none_of(parts(i->ops[0]), [&](const Inst* a) { return is_near(a); })) {
                found.insert(i);
            }
        }
        return found;
    }
    static Vec<const Inst*> indices_of(const Inst* load) {
        Vec<const Inst*> found = parts(load->ops[0]);
        erase_if(found, [&](const Inst* a) {
            return a->op == Op::Arg || a->op == Op::GlobalAddr || (a->op == Op::Load && a->block != load->block);
        });
        return found;
    }
    bool comes_along(const Inst* load) const {
        return std::ranges::all_of(indices_of(load), [&](const Inst* x) {
            return x->op != Op::Load && indices_.contains(x);
        });
    }
    void find_awaited(const Block* b) {
        awaited_.clear(), indices_.clear();
        if (Cuda::arch.sm >= 90 && b->succs.size() > 1 && !b->terminator()->ops.empty())
            awaited_ = far_loads(b->terminator()->ops[0]);
        if (awaited_.empty()) return;
        usize waits = 0, extra = 0;
        for (const Inst* l : awaited_) {
            waits += usize(ty_size(l->mem));
            for (const Inst* x : indices_of(l)) indices_.insert(x);
        }
        for (const Inst* l : b->insts)
            if (l->op == Op::Load && !awaited_.contains(l) && far_loads(l).contains(l) && comes_along(l))
                extra += usize(ty_size(l->mem));
        if (extra > waits) awaited_.clear();
    }
    bool stays_with_branch(const Inst* i, const Block* b, Block* to) const {
        if (awaited_.empty() || costly(i) || !loads_.contains(i) || !contains(b->succs, to)) return false;
        Insts more = far_loads(i);
        for (const Inst* l : awaited_) more.erase(l);
        return !more.empty() && std::ranges::all_of(more, [&](const Inst* l) { return comes_along(l); });
    }

    Block* place_for(const Inst* i, Block* b, int steps_after) const {
        const auto p = at_.find(i);
        Block* to = p != at_.end() && p->second ? p->second : b;
        while (to && to != b && deeper(to, b)) to = to->idom;
        if (!to || to == b || steps_after == most_steps) return b;
        if (const auto l = loads_.find(i); l != loads_.end() && l->second > most_loads) return b;
        if (!dominates(b, to) || !avoidable(b, to) || stays_with_branch(i, b, to)) return b;
        return to;
    }
    bool sink_from(Block* b) {
        find_awaited(b);
        bool any = false;
        for (usize k = b->insts.size(); k-- > 0;) {
            Inst* i = b->insts[k];
            if (i->op == Op::Phi) break;
            const int after = costly(i) ? 0 : steps_[i];
            Block* to = place_for(i, b, after);
            if (to != b) b->erase_at(k), to->insert_at(to->count_leading(Op::Phi), i), any = true;
            for (const Inst* o : i->ops) {
                read(o, to);
                if (to != b) steps_[o] = max(steps_[o], after + 1);
            }
        }
        return any;
    }

    static bool raise_places(Block* b) {
        Block* x = b->preds.size() == 1 ? b->preds[0] : nullptr;
        if (!x || x->succs.size() < 2) return false;
        auto sum = [](const Inst* i) { return (is_int_alu(i->op) && !is_compare(i->op)) || i->op == Op::Mul; };
        Vec<Inst*> place;
        auto need = [&](Inst* o) {
            if (o->block == b && !contains(place, o)) place.push_back(o);
        };
        for (Inst* i : std::views::reverse(b->insts)) {
            const bool needed = contains(place, i);
            if (i->op == Op::Store) need(i->ops[0]);
            if (needed)
                for (Inst* o : i->ops) need(o);
            const bool stores = i->op == Op::Store || is_int_compare(i->op) || is_terminator(i->op);
            if ((!sum(i) && (needed || !stores)) || place.size() > most_sums) return false;
        }
        bool any = false;
        for (usize k = 0; k < b->insts.size();) {
            Inst* i = b->insts[k];
            if (contains(place, i)) b->erase_at(k), x->insert_before_terminator(i), any = true;
            else ++k;
        }
        return any;
    }
};

static bool sink_to_uses(const Module& m, Function& f) { return Sinker(m, f).run(); }

class LateCopies {
   public:
    explicit LateCopies(Function& f) : f_(f) {}
    void run() {
        Vec<Inst*> copies;
        for (Inst* i : insts_of(f_))
            if (i->op == Op::Bitcast && is_result(i->ops[0]) && !waited(i)) copies.push_back(i);
        if (copies.empty()) return;
        compute_rpo(f_);
        compute_dominators(f_);
        users_.build(f_);
        for (Inst* i : std::views::reverse(copies)) move(i);
    }

   private:
    Function& f_;
    UseLists users_;
    std::map<Pair<Block*, Block*>, Block*> places_;

    static bool is_result(const Inst* v) {
        return v->op == Op::Call && v->callee
            && (v->callee->name.starts_with("__ftl_device_asm") || v->callee->name.starts_with("__ftl_device_res"));
    }
    static bool waited(const Inst* i) {
        for (usize k = i->block->index_of(i); k-- > 0;) {
            const Inst* o = i->block->insts[k];
            if (o == i->ops[0]) return false;
            if (o->op == Op::Call && o->callee && o->callee->ptx && o->ty == Ty::None) return true;
        }
        return false;
    }
    static bool leads(const Block* a, const Block* b, const Block* without) {
        Vec<const Block*> seen, work{a};
        while (!work.empty())
            for (const Block* s : take_back(work)->succs) {
                if (s == b) return true;
                if (s != without && !contains(seen, s)) seen.push_back(s), work.push_back(s);
            }
        return false;
    }
    bool changed_before(const Inst* v, const Block* to) const {
        Vec<const Inst*> same{v};
        for (usize n = 0; n < same.size(); ++n)
            for (const Inst* u : users_.of(same[n])) {
                const bool statement = u->op == Op::Call && u->callee && u->callee->ptx
                    && !u->callee->name.starts_with("__ftl_device_res");
                if (statement && (u->block == to || leads(u->block, to, v->block))) return true;
                if ((u->op == Op::Phi || u->op == Op::Select) && !contains(same, u)) same.push_back(u);
            }
        return false;
    }
    Block* where_read(const Inst* i) const {
        Block* to = nullptr;
        for (const Inst* u : users_.of(i))
            for (usize k = 0; k < u->ops.size(); ++k) {
                if (u->ops[k] != i) continue;
                Block* in = u->op == Op::Phi ? u->block->preds[k] : u->block;
                to = to ? common_dominator(to, in) : in;
            }
        return to;
    }
    void move(Inst* i) {
        Block *from = i->block, *to = where_read(i);
        if (!to) return;
        const auto [at, fresh] = places_.try_emplace({from, to}, to);
        if (fresh)
            while (at->second != from && leads(at->second, at->second, from)) at->second = at->second->idom;
        to = at->second;
        if (to != from && changed_before(i->ops[0], to)) return;
        from->erase_inst(i);
        const auto reader = find_if(to->insts, [&](const Inst* u) {
            return is_terminator(u->op) || (u->op != Op::Phi && contains(u->ops, i));
        });
        to->insert_at(usize(reader - to->insts.begin()), i);
    }
};

static void copy_results_late(Function& f) { LateCopies(f).run(); }

class LoadsBeforeQuotients {
   public:
    LoadsBeforeQuotients(const Module& m, Function& f) : m_(m), f_(f) {}
    bool run() {
        bool any = false;
        for (Block* b : f_.blocks) any |= move(b);
        return any;
    }

   private:
    static constexpr usize most_words = 8;
    static constexpr usize most_unrolled_words = 16;
    struct Needs {
        usize loads = 0;
        bool quotient = false;
    };
    const Module& m_;
    Function& f_;
    std::optional<AliasInfo> alias_;
    Vec<Inst*> loads_, behind_;
    usize words_ = 0;

    static bool is_slow(const Inst* i) { return i->op == Op::FDiv || i->op == Op::FSqrt; }

    void add_load(Inst* i) { loads_.push_back(i), words_ += (ty_size(i->mem) + 3) / 4; }

    bool find_loads(const Block* b, usize at) {
        UnorderedMap<const Inst*, Needs> needs;
        const auto note = [&](const Inst* i) {
            Needs n{0, i == b->insts[at]};
            if (i->op != Op::Phi)
                for (const Inst* o : i->ops)
                    if (const auto p = needs.find(o); p != needs.end()) {
                        n.loads = max(n.loads, p->second.loads + (o->op == Op::Load));
                        n.quotient |= p->second.quotient;
                    }
            return needs[i] = n;
        };
        for (usize k = 0; k < at; ++k) note(b->insts[k]);
        const usize most = note(b->insts[at]).loads;
        bool several = false, open = true;
        for (usize k = at + 1; k < b->insts.size(); ++k) {
            Inst* i = b->insts[k];
            const Needs n = note(i);
            several |= is_slow(i) && !n.quotient;
            open = open && !is_terminator(i->op) && (!has_side_effects(i->op) || pure_call(i));
            if (!open || n.quotient) continue;
            behind_.push_back(i);
            if (i->op == Op::Load && n.loads <= most) add_load(i);
        }
        return several;
    }
    void find_neighbors(const Block* b, usize at) {
        UnorderedSet<const Inst*> bases;
        for (usize k = 0; k < at; ++k)
            if (Inst* i = b->insts[k]; i->op == Op::Load) bases.insert(base_offset(i->ops[0]).base);
        if (bases.empty()) return;
        for (usize k = at + 1; k < b->insts.size(); ++k) {
            Inst* i = b->insts[k];
            if (has_side_effects(i->op) && i->op != Op::Store) break;
            if (i->op == Op::Add) behind_.push_back(i);
            if (i->op != Op::Load || !bases.contains(base_offset(i->ops[0]).base)) continue;
            if (!alias_) alias_.emplace(m_, f_);
            if (!alias_->frozen(alias_->class_of(i->ops[0]))) continue;
            if (words_ + (ty_size(i->mem) + 3) / 4 > most_unrolled_words) break;
            add_load(i), behind_.push_back(i);
        }
    }
    bool move(Block* b) {
        const auto first = find_if(b->insts, is_slow);
        if (first == b->insts.end()) return false;
        Inst* const quotient = *first;
        const usize at = usize(first - b->insts.begin());
        const auto forget = [&] { loads_.clear(), behind_.clear(), words_ = 0; };
        forget();
        if (find_loads(b, at)) {
            forget();
            if (f_.kernel && !f_.restrict_params.empty()) find_neighbors(b, at);
        } else if (words_ > most_words) {
            return false;
        }
        if (loads_.empty()) return false;
        UnorderedSet<const Inst*> with(loads_.begin(), loads_.end());
        for (const Inst* i : std::views::reverse(behind_))
            if (with.contains(i)) with.insert(i->ops.begin(), i->ops.end());
        for (Inst* i : behind_)
            if (with.contains(i)) b->erase_inst(i), b->insert_at(b->index_of(quotient), i);
        return true;
    }
};

static bool loads_before_quotients(const Module& m, Function& f) { return LoadsBeforeQuotients(m, f).run(); }

static bool products_beside_sums(Function& f) {
    if (!Cuda::function_rules.contract || f.blocks.size() < 2) return false;
    compute_loop_depth(f);
    Vec<u32> uses;
    count_operand_uses(f, uses);
    const auto holds_two_numbers = [&](const Inst* m) {
        return count_if(m->ops, [&](const Inst* o) {
            return !o->is_const() && o->op != Op::FConst && uses[usize(o->id)] == 1;
        }) > 1;
    };
    bool any = false;
    for (Block* b : f.blocks)
        for (usize k = 0; k < b->insts.size(); ++k) {
            const Inst* sum = b->insts[k];
            if (sum->op != Op::FAdd && sum->op != Op::FSub) continue;
            for (Inst* m : sum->ops) {
                if (m->op != Op::FMul || m->block == b || uses[usize(m->id)] != 1) continue;
                if (b->loop_depth > m->block->loop_depth || holds_two_numbers(m)) continue;
                m->block->erase_inst(m);
                b->insert_at(k++, m);
                any = true;
                break;
            }
        }
    return any;
}

}
