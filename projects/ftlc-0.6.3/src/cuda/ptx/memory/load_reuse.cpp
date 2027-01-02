// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "cuda/ptx/device.h"

namespace Ftl::Ptx {

class PartialLoads {
   public:
    explicit PartialLoads(Function& f) : f_(f) {}
    bool run() {
        if (f_.blocks.size() < 3) return false;
        bool any = false;
        const usize most = f_.blocks.size() + 32;
        for (int k = 0; k < 3 && f_.blocks.size() < most && run_once(); ++k) any = true;
        return any;
    }

    bool stores() {
        if (f_.blocks.size() < 3) return false;
        compute_rpo(f_);
        compute_dominators(f_);
        bool any = false;
        const usize blocks = f_.blocks.size();
        for (usize n = 0; n < blocks; ++n) {
            Block* b = f_.blocks[n];
            const usize ways = b->preds.size();
            const bool reached = std::ranges::all_of(b->preds, [&](const Block* p) {
                return p->rpo >= 0 && std::ranges::count(b->preds, p) == 1;
            });
            if (ways < 2 || ways > 12 || b->rpo < 0 || !reached) continue;
            const Vec<Inst*> moved = stores_of_choices(b);
            if (moved.empty()) continue;
            for (usize e = 0; e < ways; ++e) copy_stores(moved, b, e);
            for (const Inst* i : moved) b->erase_inst(i);
            any = true;
        }
        if (any) number_blocks(f_);
        return any;
    }

   private:
    Function& f_;

    static Vec<Inst*> stores_of_choices(const Block* b) {
        Vec<Inst*> found;
        for (Inst* i : b->insts) {
            if (i->op == Op::Phi || (!has_side_effects(i->op) && i->op != Op::Load && i->op != Op::Call)) continue;
            if (i->op != Op::Store || i->lifetime || found.size() > 7 || !is_chosen_place(i->ops[0], b)) break;
            bool can = true;
            for (usize e = 0; e < b->preds.size() && can; ++e)
                for (Inst* o : i->ops) can &= is_ready(o, b, e, b->preds[e]);
            if (!can) break;
            found.push_back(i);
        }
        return found;
    }
    void copy_stores(const Vec<Inst*>& stores, Block* b, usize e) {
        const Block* p = b->preds[e];
        IRBuilder ib = IRBuilder(f_).before_terminator(edge_block(b, e));
        for (const Inst* i : stores) {
            Inst *a = build(ib, i->ops[0], b, e, p), *v = build(ib, i->ops[1], b, e, p), *s = ib.store(i->mem, a, v);
            s->align_log = i->align_log, s->tbaa = i->tbaa, s->boolean = i->boolean;
        }
    }
    static bool is_chosen_place(const Inst* a, const Block* b) {
        const Inst *root = nullptr, *choice = nullptr;
        auto walk = [&](auto& self, const Inst* v, int depth) -> bool {
            if (v->is_const()) return true;
            if (v->op == Op::Alloca) return !exchange(root, v);
            if (v->op == Op::Phi) {
                if (v->block != b || (choice && choice != v)) return false;
                choice = v;
                return std::ranges::all_of(v->ops, [](const Inst* o) { return o->is_const(); });
            }
            return is_simple(v->op) && depth < 6
                && std::ranges::all_of(v->ops, [&](const Inst* o) { return self(self, o, depth + 1); });
        };
        return walk(walk, a, 0) && root && choice;
    }

    bool run_once() {
        compute_rpo(f_);
        compute_dominators(f_);
        bool any = false;
        const usize blocks = f_.blocks.size();
        for (usize n = 0; n < blocks; ++n) {
            Block* b = f_.blocks[n];
            const bool forward = std::ranges::all_of(b->preds, [&](const Block* p) {
                return p->rpo >= 0 && p->rpo < b->rpo && std::ranges::count(b->preds, p) == 1;
            });
            if (b->preds.size() < 2 || b->preds.size() > 4 || b->rpo < 0 || !forward) continue;
            for (usize k = 0; k < b->insts.size() && k < 64; ++k) {
                Inst* i = b->insts[k];
                if (i->op == Op::Load) {
                    if (!i->lifetime && (load_on_edges(b, i) || keep_between_rounds(b, i))) any = true, k = 0;
                } else if (stops(i) || is_terminator(i->op)) {
                    break;
                }
            }
            if (any && f_.blocks.size() > blocks + 32) break;
        }
        if (any) number_blocks(f_);
        return any;
    }
    static bool stops(const Inst* i) { return has_side_effects(i->op) && !is_terminator(i->op) && !pure_call(i); }
    static bool is_simple(Op op) {
        return op == Op::Add || op == Op::Sub || op == Op::Mul || op == Op::Shl || op == Op::SExt || op == Op::ZExt
            || op == Op::Shr || op == Op::And;
    }
    Block* edge_block(Block* b, usize e) {
        Block* p = b->preds[e];
        if (p->succs.size() == 1) return p;
        Block* between = split_edge(f_, p, b);
        between->idom = p, between->rpo = p->rpo;
        return between;
    }

    static Inst* on_edge(Inst* v, const Block* b, usize e) { return v->op == Op::Phi && v->block == b ? v->ops[e] : v; }
    static bool equal(Inst* v, Inst* w, const Block* b, usize e, int depth = 0) {
        v = on_edge(v, b, e);
        if (v == w) return true;
        if (v->op != w->op || v->ty != w->ty) return false;
        if (v->is_const()) return v->imm == w->imm;
        if (!is_simple(v->op) || depth > 5 || v->ops.size() != w->ops.size()) return false;
        for (usize k = 0; k < v->ops.size(); ++k)
            if (!equal(v->ops[k], w->ops[k], b, e, depth + 1)) return false;
        return true;
    }
    static Inst* number_at(const Inst* load, Inst* i, const Block* b, usize e) {
        if (i->mem != load->mem) return nullptr;
        const u32 size = ty_size(i->mem);
        if (i->op == Op::Load && i->ty == load->ty && !i->lifetime
            && (i->mem_signed == load->mem_signed || size >= ty_size(i->ty)) && equal(load->ops[0], i->ops[0], b, e))
            return i;
        if (i->op == Op::Store && i->ops[1]->ty == load->ty && i->mem == load->ty && size >= 4
            && equal(load->ops[0], i->ops[0], b, e))
            return i->ops[1];
        return nullptr;
    }
    static Inst* known(const Inst* load, const Block* b, usize e, const Block* p) {
        for (int steps = 0; p && steps < 6; ++steps) {
            for (Inst* i : std::views::reverse(p->insts)) {
                if (Inst* v = number_at(load, i, b, e)) return v;
                if (stops(i)) return nullptr;
            }
            p = p->preds.size() == 1 ? p->preds[0] : nullptr;
        }
        return nullptr;
    }
    static bool stands(const Inst* v, bool from_phi, const Block* b, const Block* at) {
        return v->is_const() || !v->block || (dominates(v->block, at) && (from_phi || v->block != b));
    }
    static bool is_ready(Inst* v, const Block* b, usize e, const Block* at, int depth = 0) {
        const Inst* was = exchange(v, on_edge(v, b, e));
        if (stands(v, v != was, b, at)) return true;
        if (!is_simple(v->op) || depth > 5) return false;
        return std::ranges::all_of(v->ops, [&](Inst* o) { return is_ready(o, b, e, at, depth + 1); });
    }
    Inst* build(IRBuilder& ib, Inst* v, const Block* b, usize e, const Block* at) {
        const Inst* was = exchange(v, on_edge(v, b, e));
        if (v->is_const()) return ib.constant(v->ty, v->imm);
        if (stands(v, v != was, b, at)) return v;
        Vec<Inst*> ops;
        for (Inst* o : v->ops) ops.push_back(build(ib, o, b, e, at));
        Inst* x = ib.make(v->op, v->ty);
        for (Inst* o : ops) add_operand(x, o);
        x->nsw = v->nsw, x->inbounds = v->inbounds;
        return x;
    }
    Inst* copy(Inst* load, const Block* b, usize e, const Block* at, Block* to) {
        IRBuilder ib = IRBuilder(f_).before_terminator(to);
        Inst* a = build(ib, load->ops[0], b, e, at);
        Inst* l = ib.load(load->ty, load->mem, a, load->mem_signed);
        l->align_log = load->align_log, l->boolean = load->boolean, l->tbaa = load->tbaa;
        return l;
    }
    static void become_phi(Block* b, Inst* load, const Vec<Inst*>& v) {
        b->erase_inst(load);
        set_form(load, Op::Phi, {});
        set_operands(load, v.begin(), v.end());
        forget_access(load);
        b->insert_at(0, load);
    }

    bool load_on_edges(Block* b, Inst* load) {
        const usize n = b->preds.size();
        Vec<Inst*> v(n);
        usize missing = 0;
        for (usize e = 0; e < n; ++e) {
            v[e] = known(load, b, e, b->preds[e]);
            missing += !v[e];
            if (!v[e] && !is_ready(load->ops[0], b, e, b->preds[e])) return false;
        }
        if (missing > 2 || (missing == n && !known_before_arms(b, load))) return false;
        if (n == 2 && missing == 1 && load_before_branch(b, load, v)) return true;
        for (usize e = 0; e < n; ++e) {
            if (v[e]) continue;
            const Block* p = b->preds[e];
            v[e] = copy(load, b, e, p, edge_block(b, e));
        }
        become_phi(b, load, v);
        return true;
    }
    static bool known_before_arms(const Block* b, const Inst* load) {
        bool found = false;
        for (usize e = 0; e < b->preds.size(); ++e) {
            const Block* p = b->preds[e];
            if (p->succs.size() != 1) return false;
            if (p->preds.size() < 2 || p->preds.size() > 4 || any_of(p->insts, stops)) continue;
            usize ways = 0;
            for (const Block* q : p->preds) ways += q->rpo >= 0 && q->rpo < p->rpo && known(load, b, e, q);
            found |= ways > 0 && p->preds.size() - ways <= 2;
        }
        return found;
    }
    bool load_before_branch(Block* b, Inst* load, const Vec<Inst*>& v) {
        const usize e = v[0] ? 0 : 1;
        Block *arm = b->preds[e], *top = b->preds[1 - e];
        if (v[e]->op != Op::Load || v[e]->block != arm || arm->preds.size() != 1 || arm->preds[0] != top) return false;
        if (arm->succs.size() != 1 || top->succs.size() != 2) return false;
        for (const Inst* i : arm->insts) {
            if (i == v[e]) break;
            if (stops(i)) return false;
        }
        if (!equal(load->ops[0], v[e]->ops[0], b, 1 - e) || !is_ready(load->ops[0], b, 1 - e, top)) return false;
        Inst* l = copy(load, b, 1 - e, top, top);
        for (Inst* i : {v[e], load}) set_form(i, Op::Copy, {l}), forget_access(i);
        return true;
    }

    struct Loop {
        Block *h = nullptr, *pre = nullptr, *latch = nullptr;
    };
    static Loop loop_around(const Block* b) {
        Block* h = b->idom;
        for (int steps = 0; h && steps < 24; ++steps, h = h->idom == h ? nullptr : h->idom) {
            if (h->preds.size() != 2) continue;
            const usize back = h->preds[0]->rpo >= h->rpo ? 0 : 1;
            Block* latch = h->preds[back];
            if (latch->rpo >= h->rpo && dominates(h, latch)) return {h, h->preds[1 - back], latch};
        }
        return {};
    }
    static bool is_fixed(const Inst* v, const Block* pre, int depth = 0) {
        if (v->is_const() || !v->block || dominates(v->block, pre)) return true;
        return is_simple(v->op) && depth < 5
            && std::ranges::all_of(v->ops, [&](const Inst* o) { return is_fixed(o, pre, depth + 1); });
    }
    static bool is_calm(const Loop& l, Block* at, const Block* b) {
        Vec<Block*> work{at};
        for (usize k = 0; k < work.size(); ++k) {
            if (work[k] == b) {
                if (at != l.latch) return false;
                continue;
            }
            if (work.size() > 24 || work[k]->rpo < 0 || any_of(work[k]->insts, stops)) return false;
            if (work[k] == l.h) continue;
            for (Block* p : work[k]->preds)
                if (!contains(work, p)) work.push_back(p);
        }
        return true;
    }
    static bool always_passes(const Loop& l, const Block* b) {
        Vec<Block*> body{l.latch};
        for (usize k = 0; k < body.size(); ++k)
            if (body[k] != l.h)
                for (Block* p : body[k]->preds)
                    if (!contains(body, p)) body.push_back(p);
        return std::ranges::all_of(body, [&](const Block* x) {
            return dominates(b, x) || std::ranges::all_of(x->succs, [&](const Block* s) { return contains(body, s); });
        });
    }
    bool keep_between_rounds(Block* b, Inst* load) {
        const Loop l = loop_around(b);
        if (!l.h || l.pre->rpo >= l.h->rpo || !dominates(b, l.latch) || !is_fixed(load->ops[0], l.pre)) return false;
        if (any_of(b->insts, stops) || (l.latch != b && !is_calm(l, l.latch, b))) return false;
        const usize n = b->preds.size(), entry = l.h->preds[0] == l.pre ? 0 : 1;
        Vec<u8> same(n, 0);
        usize kept = 0;
        for (usize e = 0; e < n; ++e) kept += same[e] = is_calm(l, b->preds[e], b);
        if (!kept || kept == n || n - kept > 2) return false;
        Inst* first = known(load, l.h, entry, l.pre);
        if (!first) {
            if (!always_passes(l, b) || !is_ready(load->ops[0], l.h, entry, l.pre)) return false;
            first = copy(load, l.h, entry, l.pre, l.pre);
        }
        Inst* round = f_.new_inst(Op::Phi, load->ty);
        Vec<Inst*> v(n, round);
        for (usize e = 0; e < n; ++e) {
            if (same[e]) continue;
            const Block* p = b->preds[e];
            v[e] = copy(load, b, e, p, edge_block(b, e));
        }
        become_phi(b, load, v);
        for (usize k = 0; k < 2; ++k) add_operand(round, k == entry ? first : load);
        l.h->insert_at(0, round);
        return true;
    }
};

struct Residues {
    struct Fact {
        const Inst* base;
        u64 mod, rest;
    };
    Vec<Fact> facts;

    void note(const Inst* base, i64 off, u64 align) {
        if (align < 8) return;
        const u64 rest = (0 - u64(off)) & (align - 1);
        for (Fact& x : facts)
            if (x.base == base) {
                if (align > x.mod) x.mod = align, x.rest = rest;
                return;
            }
        facts.push_back({base, align, rest});
    }
    void build(const Block* b) {
        facts.clear();
        for (const Inst* i : b->insts)
            if ((i->op == Op::Load || i->op == Op::Store) && i->align() >= 8) {
                auto [base, off] = base_offset(i->ops[0]);
                note(base, off, i->align());
            }
    }
    [[nodiscard]] const Fact* find(const Inst* base) const {
        for (const Fact& x : facts)
            if (x.base == base) return &x;
        return nullptr;
    }
    [[nodiscard]] u64 align_of(const Inst* base, i64 off) const {
        const Fact* x = find(base);
        if (!x) return 1;
        const u64 rest = (x->rest + u64(off)) & (x->mod - 1);
        return rest ? rest & (0 - rest) : x->mod;
    }
    [[nodiscard]] bool apart(const Inst* a, i64 x, i64 wa, const Inst* b, i64 y, i64 wb) const {
        if (a == b) return x + wa <= y || y + wb <= x;
        const Fact *fa = find(a), *fb = find(b);
        if (!fa || !fb) return false;
        const u64 m = min(fa->mod, fb->mod);
        const i64 p = i64((fa->rest + u64(x)) & (m - 1)), q = i64((fb->rest + u64(y)) & (m - 1));
        return u64(p + wa) <= m && u64(q + wb) <= m && (p + wa <= q || q + wb <= p);
    }
};

class Distances {
   public:
    explicit Distances(Function& f) : signs_(f) {}

    bool apart(const Inst* a, i64 wa, const Inst* b, i64 wb, const Block* at) {
        Sum d = sum_of(a);
        if (!d.add(sum_of(b), -1)) return false;
        if (d.n == 0) return d.c >= wb || d.c <= -wa;
        const i64 k = std::abs(d.k[0]);
        if (d.n != 1 || d.v[0]->ty != Ty::I32 || k > INT32_MAX || std::abs(d.c) > INT32_MAX) return false;
        return k + d.c >= wb && d.c - k <= -wa && signs_.nonzero(d.v[0], at);
    }

   private:
    struct Sum {
        Array<const Inst*, 6> v{};
        Array<i64, 6> k{};
        usize n = 0;
        i64 c = 0;
        void add_constant(i64 value, i64 by) { c = i64(u64(c) + u64(value) * u64(by)); }
        bool add(const Inst* i, i64 by) {
            usize e = 0;
            while (e < n && v[e] != i) ++e;
            if (e == v.size()) return false;
            if (e == n) v[n] = i, k[n++] = 0;
            k[e] = i64(u64(k[e]) + u64(by));
            if (!k[e]) --n, v[e] = v[n], k[e] = k[n];
            return true;
        }
        bool add(const Sum& o, i64 by) {
            for (usize e = 0; e < o.n; ++e)
                if (!add(o.v[e], i64(u64(o.k[e]) * u64(by)))) return false;
            add_constant(o.c, by);
            return true;
        }
    };
    Signs signs_;
    UnorderedMap<const Inst*, Sum> sums_;

    Sum sum_of(const Inst* a, int depth = 0) {
        if (const auto at = sums_.find(a); at != sums_.end()) return at->second;
        Sum s;
        bool good = false;
        if (depth <= 48 && a->ty == Ty::I64 && (a->op == Op::Add || a->op == Op::Sub))
            good = s.add(sum_of(a->ops[0], depth + 1), 1)
                && s.add(sum_of(a->ops[1], depth + 1), a->op == Op::Add ? 1 : -1);
        else if (depth <= 48) good = add_parts(a, 1, s, 0, false);
        if (!good) s = Sum{}, s.add(a, 1);
        return sums_[a] = s;
    }
    static bool add_parts(const Inst* v, i64 by, Sum& s, int depth, bool whole) {
        const auto times = [&](i64 k) { return i64(u64(by) * u64(k)); };
        const bool wide = v->ty == Ty::I64;
        if (v->is_const()) return s.add_constant(wide ? v->imm : i32(v->imm), by), true;
        if (depth > 12) return s.add(v, by);
        if (wide && v->op == Op::SExt && v->ops[0]->ty == Ty::I32) return add_parts(v->ops[0], by, s, depth + 1, false);
        if (!wide && !v->nsw && !v->whole && !(whole && v->step)) return s.add(v, by);
        const bool steps = !wide && (v->whole || v->step);
        if (v->op == Op::Add || v->op == Op::Sub)
            return add_parts(v->ops[0], by, s, depth + 1, steps)
                && add_parts(v->ops[1], v->op == Op::Add ? by : times(-1), s, depth + 1, steps);
        if ((v->op == Op::Mul || v->op == Op::Shl) && v->ops[1]->is_const()) {
            const i64 k = wide ? v->ops[1]->imm : i32(v->ops[1]->imm);
            if (v->op == Op::Mul) return add_parts(v->ops[0], times(k), s, depth + 1, steps);
            if (k >= 0 && k < (wide ? 63 : 31)) return add_parts(v->ops[0], times(i64{1} << k), s, depth + 1, steps);
        }
        return s.add(v, by);
    }
};

class MemberValues {
   public:
    MemberValues(const Module& m, Function& f) : f_(f), distances_(f), replacer_(f), alias_(m, f) {}
    bool run() {
        after_.resize(f_.blocks.size());
        Vec<u8> done(f_.blocks.size(), 0);
        Vec<u32> left(f_.blocks.size(), 0);
        bool any = false;
        for (usize at = 0; at < f_.blocks.size(); ++at) {
            Block* b = f_.blocks[at];
            known_.clear();
            if (!b->preds.empty() && std::ranges::all_of(b->preds, [&](const Block* p) { return done[usize(p->id)]; }))
                known_ = known_before(b);
            residues_.build(b);
            for (Inst* i : b->insts) any |= visit(i, b);
            done[usize(b->id)] = 1;
            after_[usize(b->id)] = std::move(known_);
            for (const Block* p : b->preds)
                if (++left[usize(p->id)] == p->succs.size() && p != b) after_[usize(p->id)] = {};
        }
        if (any) replacer_.apply(f_, true);
        return any;
    }

   private:
    struct Known {
        Inst *base, *value, *address;
        i64 off;
        Ty mem;
        bool operator==(const Known& o) const {
            return base == o.base && value == o.value && off == o.off && mem == o.mem;
        }
    };
    static constexpr usize most_known = 512;

    Function& f_;
    Distances distances_;
    Replacer replacer_;
    AliasInfo alias_;
    Residues residues_;
    Vec<Vec<Known>> after_;
    Vec<Known> known_;

    Vec<Known> known_before(const Block* b) const {
        Vec<Known> known = after_[usize(b->preds[0]->id)];
        for (usize k = 1; k < b->preds.size() && !known.empty(); ++k) {
            const Vec<Known>& other = after_[usize(b->preds[k]->id)];
            erase_if(known, [&](const Known& x) { return !contains(other, x); });
        }
        return known;
    }
    bool hidden(const Inst* a, const Inst* b) const {
        const i32 c = alias_.class_of(a);
        if (c == AliasInfo::unknown_class || alias_.class_of(b) != AliasInfo::unknown_class) return false;
        return !alias_.escapes(c) || (!alias_.addressable(c) && !(alias_.roots_of(b) & AliasInfo::class_bit(c)));
    }
    bool in_other_objects(const Inst* a, const Inst* b) const {
        const i32 c = alias_.class_of(a), d = alias_.class_of(b);
        return (c != d && c != AliasInfo::unknown_class && d != AliasInfo::unknown_class) || hidden(a, b)
            || hidden(b, a);
    }

    bool visit(Inst* i, const Block* b) {
        if (i->op != Op::Load && i->op != Op::Store) {
            if (writes(i)) forget_written(i);
            return false;
        }
        const auto [base, off] = base_offset(i->ops[0]);
        const i64 size = ty_size(i->mem);
        if (i->op == Op::Load) {
            for (const Known& x : known_) {
                if (x.base != base || x.off != off || x.mem != i->mem || x.value->ty != i->ty) continue;
                if (size < 4 && x.value->mem_signed != i->mem_signed) continue;
                replacer_.set(i, x.value);
                kill(i);
                return true;
            }
        } else {
            erase_if(known_, [&](const Known& x) { return !apart(i, base, off, x, b); });
        }
        if (known_.size() >= most_known) known_.erase(known_.begin(), known_.begin() + most_known / 2);
        Inst* v = i->op == Op::Load ? i : i->ops[1];
        if (!i->lifetime && (i->op == Op::Load || (i->mem == v->ty && size >= 4)))
            known_.push_back({base, v, i->ops[0], off, i->mem});
        return false;
    }
    bool apart(const Inst* store, const Inst* base, i64 off, const Known& x, const Block* b) {
        const Inst* a = store->ops[0];
        const i64 size = ty_size(store->mem), known_size = ty_size(x.mem);
        if (residues_.apart(base, off, size, x.base, x.off, known_size)) return true;
        return x.base != base
            && (alias_.disjoint(a, x.address) || hidden(a, x.address) || hidden(x.address, a)
                || distances_.apart(a, size, x.address, known_size, b));
    }
    void forget_written(const Inst* i) {
        const bool call = i->op == Op::Call;
        const Function* g = call ? i->callee : nullptr;
        const bool counts = g && g->ptx && g->name.starts_with("__ftl_atom_") && !g->name.starts_with("__ftl_atom_cas")
            && !g->name.starts_with("__ftl_atom_exch");
        const bool params_only = g && (!g->writes_other || counts) && i->ops.size() < 64;
        erase_if(known_, [&](const Known& x) {
            const i32 c = alias_.class_of(x.address);
            if (alias_.frozen(c)) return false;
            if (!call) return true;
            for (usize k = 0; k < i->ops.size(); ++k) {
                const bool written = !params_only || (g->written_params >> k & 1);
                if (written && i->ops[k]->ty == Ty::I64 && !in_other_objects(i->ops[k], x.address)) return true;
            }
            return !params_only && alias_.escapes(c);
        });
    }
};

static bool reuse_member_values(const Module& m, Function& f) {
    number_blocks(f);
    compute_rpo(f);
    return MemberValues(m, f).run();
}

class LoadsOfAllWays {
   public:
    explicit LoadsOfAllWays(Function& f) : f_(f) {}
    bool hoist() {
        constexpr int most_loads = 4;
        if (f_.blocks.size() < 3) return false;
        number_blocks(f_), compute_rpo(f_), compute_dominators(f_);
        bool any = false;
        Vec<Block*> order = f_.blocks;
        stable_sort(order, {}, &Block::rpo);
        for (Block* b : order) {
            if (b->rpo < 0 || b->succs.size() != 2 || b->succs[0] == b->succs[1]) continue;
            for (int k = 0; k < most_loads && hoist_one(b); ++k) any = true;
        }
        return any;
    }

   private:
    Function& f_;
    u32 visits_ = 0;

    static bool stops(const Inst* i) { return has_side_effects(i->op) && !is_terminator(i->op) && !pure_call(i); }
    static bool simple(Op op) {
        return op == Op::Add || op == Op::Sub || op == Op::Mul || op == Op::Shl || op == Op::SExt || op == Op::ZExt
            || op == Op::And;
    }
    static bool ready(const Inst* v, const Block* at, int depth = 0) {
        if (v->is_const() || !v->block || v->block == at || dominates(v->block, at)) return true;
        return simple(v->op) && depth < 5
            && std::ranges::all_of(v->ops, [&](const Inst* o) { return ready(o, at, depth + 1); });
    }
    static bool same_address(const Inst* a, const Inst* b, int depth = 0) {
        if (same_value(a, b)) return true;
        if (a->op != b->op || a->ty != b->ty || !simple(a->op) || depth >= 5) return false;
        for (usize k = 0; k < a->ops.size(); ++k)
            if (!same_address(a->ops[k], b->ops[k], depth + 1)) return false;
        return true;
    }
    static bool alike(const Inst* a, const Inst* b) {
        return a->ty == b->ty && a->mem == b->mem && a->mem_signed == b->mem_signed && !a->lifetime && !b->lifetime
            && same_address(a->ops[0], b->ops[0]);
    }

    bool meet(Block* b, const Block* top, const Inst* l, Vec<Inst*>& found, int depth = 0) {
        if (++visits_ > 64) return false;
        for (Inst* i : b->insts) {
            if (i->op == Op::Load && alike(i, l)) {
                if (!contains(found, i)) found.push_back(i);
                return true;
            }
            if (stops(i)) return false;
        }
        return depth <= 5 && !b->succs.empty() && meet_behind(b, top, l, found, depth + 1);
    }
    bool meet_behind(const Block* b, const Block* top, const Inst* l, Vec<Inst*>& found, int depth) {
        return std::ranges::all_of(b->succs, [&](Block* s) {
            return s->rpo > b->rpo && dominates(top, s) && meet(s, top, l, found, depth);
        });
    }
    static bool calm(const Block* top, const Inst* l) {
        for (const Inst* i : l->block->insts) {
            if (i == l) break;
            if (stops(i)) return false;
        }
        Vec<const Block*> work{l->block};
        for (usize k = 0; k < work.size(); ++k)
            for (const Block* p : work[k]->preds) {
                if (p == top) continue;
                if (p->rpo < 0 || p->rpo >= work[k]->rpo) return false;
                if (contains(work, p)) continue;
                if (work.size() > 32 || any_of(p->insts, stops)) return false;
                work.push_back(p);
            }
        return true;
    }

    bool hoist_one(Block* b) {
        const Block* first = b->succs[0]->preds.size() == 1 ? b->succs[0] : b->succs[1];
        if (first->preds.size() != 1) return false;
        for (const Inst* l : first->insts) {
            if (stops(l)) return false;
            if (l->op != Op::Load || l->lifetime || !ready(l->ops[0], b)) continue;
            Vec<Inst*> found;
            visits_ = 0;
            if (!meet_behind(b, b, l, found, 0) || found.size() < 2) continue;
            if (!std::ranges::all_of(found, [&](const Inst* i) { return calm(b, i); })) continue;
            load_before(b, l, found);
            return true;
        }
        return false;
    }
    Inst* build(IRBuilder& ib, Inst* v, const Block* b) const {
        if (v->is_const()) return ib.constant(v->ty, v->imm);
        if (!v->block || v->block == b || dominates(v->block, b)) return v;
        Vec<Inst*> ops;
        for (Inst* o : v->ops) ops.push_back(build(ib, o, b));
        Inst* x = ib.make(v->op, v->ty);
        for (Inst* o : ops) add_operand(x, o);
        x->nsw = v->nsw, x->inbounds = v->inbounds;
        return x;
    }
    void load_before(Block* b, const Inst* l, const Vec<Inst*>& found) const {
        IRBuilder ib = IRBuilder(f_).before_terminator(b);
        Inst* address = build(ib, l->ops[0], b);
        Inst* n = ib.load(l->ty, l->mem, address, l->mem_signed);
        n->align_log = l->align_log, n->boolean = l->boolean, n->tbaa = l->tbaa;
        for (Inst* i : found) {
            n->align_log = min(n->align_log, i->align_log), n->boolean &= i->boolean;
            if (i->tbaa != n->tbaa) n->tbaa = TbaaAny;
            set_form(i, Op::Copy, {n}), forget_access(i);
        }
    }
};

static bool load_before_branches(Function& f) { return LoadsOfAllWays(f).hoist(); }

}
