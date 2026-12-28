// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "ir/builder.h"
#include "ir/cfg.h"
#include "ir/passes.h"
#include "ir/util.h"

namespace Ftl::IR {
namespace {

struct SwitchLowering {
    Function& f;
    Block* cur = nullptr;
    Vec<Pair<Block*, Vec<Inst*>>> phi_vals;
    u32 line = 0;
    bool bit_tests = false;
    usize min_bits = 5;
    usize ncases = 0;
    const SwitchCase* cases = nullptr;
    Vec<u8> like_dflt;
    Vec<SwitchCase> kept;

    u32* count = nullptr;
    Inst* counted = nullptr;

    Inst* emit(Op op, Ty ty, InitList<Inst*> ops = {}) {
        if (count) return *count += op != Op::Const, counted;
        Inst* i = f.new_lowered_inst(op, ty);
        if (ops.size() <= 2) i->ops.init_inline(ops.begin(), ops.size());
        else set_operands(i, ops.begin(), ops.end());
        if (cur->insts.capacity() == 0) cur->insts.reserve(8);
        cur->append(i);
        if (line) {
            if (f.lines.size() <= usize(i->id)) f.lines.resize(usize(i->id) + 1, 0);
            f.lines[i->id] = line;
        }
        return i;
    }
    Inst* iconst(i64 v, Ty ty) {
        Inst* i = emit(Op::Const, ty);
        if (!count) set_imm(i, ty == Ty::I32 ? i32(v) : v);
        return i;
    }
    void link(Block* to) {
        if (count) return;
        cur->succs.push_back(to);
        to->preds.push_back(cur);
        for (auto& [t, vals] : phi_vals)
            if (t == to)
                for (usize k = 0; k < vals.size(); ++k) add_operand(to->insts[k], vals[k]);
    }
    void br(Block* to) {
        if (count) return;
        emit(Op::Br, Ty::None);
        link(to);
    }
    void cond_br(Inst* c, Block* t, Block* e) {
        emit(Op::CondBr, Ty::None, {c});
        link(t);
        link(e);
    }
    Block* new_block() { return count ? cur : f.new_block(); }
    BlockList targets;
    Block* target(usize k) const { return targets[cases[k].succ]; }

    static i64 key_const(const Inst* v, u64 k) {
        return v->ty == Ty::I64 ? i64(k) : i64(i32(u32(k)));
    }
    void dispatch(Inst* v, Block* dflt) {
        usize n = ncases;
        bool table_like = false;
        if (n >= 5) {
            u64 range = cases[n - 1].hi - cases[0].lo + 1, values = 0;
            Vec<u32> ts;
            for (usize i = 0; i < n; ++i) {
                values += std::min<u64>(cases[i].hi - cases[i].lo, 4096) + 1;
                if (ts.size() <= 3 && !contains(ts, cases[i].succ))
                    ts.push_back(cases[i].succ);
            }
            table_like = range != 0 && range <= 4096 && range <= 3 * values + 8 && ts.size() > 3;
        }
        bit_tests = !table_like;
        if (!table_like && !like_dflt.empty()) {
            for (usize i = 0; i < n; ++i)
                if (!like_dflt[cases[i].succ]) kept.push_back(cases[i]);
            cases = kept.data(), n = ncases = kept.size();
        }
        dispatch(v, 0, n, dflt, 0, v->ty == Ty::I64 ? ~0ull : 0xffffffffull);
    }
    bool bit_test(Inst* v, usize lo, usize hi, Block* dflt, u64 vlo, u64 vhi) {
        if (hi - lo < min_bits) return false;
        u64 base = cases[lo].lo, span = cases[hi - 1].hi - base + 1, lim = span > 64 ? 128 : 64;
        Block* t = target(lo);
        if (span > 128 || span == 0) return false;
        u64 mask[2] = {};
        for (usize k = lo; k < hi; ++k) {
            if (target(k) != t) return false;
            for (u64 j = cases[k].lo - base; j <= cases[k].hi - base; ++j) mask[j >> 6] |= 1ull << (j & 63);
        }
        Inst* d = base ? emit(Op::Sub, v->ty, {v, iconst(key_const(v, base), v->ty)}) : v;
        bool bounded = vlo >= base && vhi - base < lim;
        if (u64(std::popcount(mask[0])) + u64(std::popcount(mask[1])) == span) {
            cond_br(emit(Op::Ult, Ty::I32, {d, iconst(i64(span), v->ty)}), t, dflt);
            return true;
        }
        Inst* d64 = v->ty == Ty::I32 ? emit(Op::ZExt, Ty::I64, {d}) : d;
        if (!bounded && span < lim) {
            Inst* in_range = emit(Op::Ult, Ty::I32, {d64, iconst(i64(lim), Ty::I64)});
            d64 = emit(Op::Select, Ty::I64, {in_range, d64, iconst(i64(lim - 1), Ty::I64)});
        } else if (!bounded) {
            Block* in = new_block();
            cond_br(emit(Op::Ult, Ty::I32, {d64, iconst(i64(lim), Ty::I64)}), in, dflt);
            cur = in;
        }
        Inst* m = iconst(i64(mask[0]), Ty::I64);
        if (lim == 128) {
            Inst* low = emit(Op::Ult, Ty::I32, {d64, iconst(64, Ty::I64)});
            m = emit(Op::Select, Ty::I64, {low, m, iconst(i64(mask[1]), Ty::I64)});
            d64 = emit(Op::And, Ty::I64, {d64, iconst(63, Ty::I64)});
        }
        Inst* bit = emit(Op::And, Ty::I64, {emit(Op::Shr, Ty::I64, {m, d64}), iconst(1, Ty::I64)});
        cond_br(emit(Op::Ne, Ty::I32, {bit, iconst(0, Ty::I64)}), t, dflt);
        return true;
    }
    void dispatch(Inst* v, usize lo, usize hi, Block* dflt, u64 vlo, u64 vhi) {
        if (bit_tests && bit_test(v, lo, hi, dflt, vlo, vhi)) return;
        usize m = lo;
        while (bit_tests && m < hi && target(m) == target(lo) && cases[m].hi - cases[lo].lo < 128) ++m;
        if (m - lo >= min_bits && m < hi && std::all_of(cases + m, cases + hi, [&](auto& c) { return c.succ == cases[lo].succ; })) {
            Block* rest = new_block();
            bit_test(v, lo, m, rest, vlo, vhi);
            cur = rest;
            return dispatch(v, m, hi, dflt, vlo, vhi);
        }
        if (hi - lo <= 4) {
            for (usize k = lo; k < hi; ++k) {
                const SwitchCase& c = cases[k];
                if (c.lo != c.hi && c.lo <= vlo && c.hi >= vhi) {
                    br(target(k));
                    return;
                }
                bool last = k + 1 == hi && target(k) != dflt;
                Block* next_test = last ? dflt : new_block();
                Inst* t;
                if (c.lo == c.hi) {
                    t = emit(Op::Eq, Ty::I32, {v, iconst(key_const(v, c.lo), v->ty)});
                } else if (c.lo <= vlo) {
                    t = emit(Op::Ult, Ty::I32, {v, iconst(key_const(v, c.hi + 1), v->ty)});
                } else if (c.hi >= vhi) {
                    t = emit(Op::Uge, Ty::I32, {v, iconst(key_const(v, c.lo), v->ty)});
                } else {
                    Inst* d = emit(Op::Sub, v->ty, {v, iconst(key_const(v, c.lo), v->ty)});
                    t = emit(Op::Ult, Ty::I32, {d, iconst(key_const(v, c.hi - c.lo + 1), v->ty)});
                }
                cond_br(t, target(k), next_test);
                if (last) return;
                cur = next_test;
                vlo = c.lo <= vlo ? c.hi + 1 : vlo;
                if (c.hi >= vhi) vhi = c.lo - 1;
            }
            br(dflt);
            return;
        }
        usize mid = lo + (hi - lo) / 2;
        Block* left = new_block();
        Block* right = new_block();
        cond_br(emit(Op::Ult, Ty::I32, {v, iconst(key_const(v, cases[mid].lo), v->ty)}), left, right);
        cur = left;
        dispatch(v, lo, mid, dflt, vlo, cases[mid].lo - 1);
        cur = right;
        dispatch(v, mid, hi, dflt, cases[mid].lo, vhi);
    }
};

}

static bool phis_agree(const Block* s, const Block* p, const Block* q) {
    usize kp = pred_index(s, p), kq = pred_index(s, q);
    if (kp == SIZE_MAX || kq == SIZE_MAX) return false;
    for (const Inst* i : s->phis())
        if (!same_value(i->ops[kp], i->ops[kq])) return false;
    return true;
}

bool same_successor(const Block* b, const Block* x, const Block* d) {
    auto br = [](const Block* y) { return y->insts.size() == 1 && y->insts[0]->op == Op::Br ? y->succs[0] : nullptr; };
    if (x == d) return true;
    const Block* sx = br(x);
    const Block* sd = br(d);
    if (sx && sx == d && d != b) return phis_agree(d, x, b);
    if (sd && sd == x && x != b) return phis_agree(x, d, b);
    if (sx && sx == sd && sx != x && sx != d) return phis_agree(sx, x, d);
    if (x->insts.size() != 1 || d->insts.size() != 1) return false;
    const Inst* a = x->insts[0];
    const Inst* c = d->insts[0];
    return a->op == Op::Ret && c->op == Op::Ret && a->ops.size() == c->ops.size()
        && std::equal(a->ops.begin(), a->ops.end(), c->ops.begin(), [](const Inst* p, const Inst* q) {
               return same_value(p, q);
           });
}

static void lower_switch(Function& f, Block* b, Inst* t, usize min_bits = 5) {
    const SwitchTable& sw = f.switches[t->imm];
    SwitchLowering s{f};
    s.min_bits = min_bits;
    s.cases = f.switch_cases.data() + sw.begin, s.ncases = sw.end - sw.begin;
    s.like_dflt.assign(b->succs.size(), 0);
    for (usize k = 0; k < b->succs.size(); ++k) s.like_dflt[k] = same_successor(b, b->succs[k], b->succs[0]);
    if (usize(t->id) < f.lines.size()) s.line = f.lines[t->id];
    s.targets = b->succs;
    for (Block* x : s.targets) {
        if (x->preds.size() == 1 && (x->insts.empty() || x->insts[0]->op != Op::Phi)) {
            x->preds.clear();
            continue;
        }
        usize k = usize(find(x->preds, b) - x->preds.begin());
        usize nphi = x->count_leading(Op::Phi);
        if (nphi) {
            Vec<Inst*>& vals = s.phi_vals.emplace_back(x, Vec<Inst*>{}).second;
            for (usize p = 0; p < nphi; ++p) {
                Inst* phi = x->insts[p];
                vals.push_back(phi->ops[k]);
                erase_operand(phi, k);
            }
        }
        x->preds.erase(x->preds.begin() + k);
    }
    b->succs.clear();
    b->take_last();
    s.cur = b;
    s.dispatch(t->ops[0], s.targets[0]);
}

bool dense_switch(const Function& f, const Inst* t) {
    auto [first, last] = switch_cases(f, t);
    usize ranges = usize(last - first);
    if (ranges < 4 || t->block->succs.size() < 8) return false;
    u64 span = last[-1].hi - first->lo;
    return span < 1024 && span < 8 * ranges;
}

void lower_switches(Function& f, bool keep_dense) {
    if (f.switches.empty()) return;
    if (verify_enabled()) verify(f);
    bool kept = false;
    for (usize k = 0, n = f.blocks.size(); k < n; ++k)
        if (Inst* t = f.blocks[k]->terminator(); t && t->op == Op::Switch) {
            if (target_has_jump_tables && keep_dense && dense_switch(f, t)) kept = true;
            else lower_switch(f, f.blocks[k], t);
        }
    if (!kept) {
        f.switches.clear();
        f.switch_cases.clear();
        f.switch_weights.clear();
    }
    f.cfg_changed();
    remove_unreachable(f);
}

u32 switch_tree_size(const Function& f, const Inst* t) {
    const SwitchTable& sw = f.switches[t->imm];
    u32 n = 0;
    SwitchLowering s{const_cast<Function&>(f)};
    s.count = &n, s.counted = t->ops[0];
    s.cases = f.switch_cases.data() + sw.begin, s.ncases = sw.end - sw.begin;
    s.targets = t->block->succs;
    s.dispatch(t->ops[0], s.targets[0]);
    return n;
}

i64 switch_value(const Function& f, const Inst* t, u32 succ) {
    auto [first, last] = switch_cases(f, t);
    u64 v = 0;
    for (const SwitchCase* c = first; c != last; ++c) {
        if (c->succ == succ) {
            v = c->lo;
            break;
        }
        if (!succ && c->lo == v) v = c->hi + 1;
    }
    return t->ops[0]->ty == Ty::I64 ? i64(v) : i32(u32(v));
}

bool switches_to_branches(Function& f) {
    bool changed = false;
    for (Block* b : f.blocks) {
        Inst* t = b->terminator();
        if (!t || t->op != Op::Switch || b->succs.size() != 2) continue;
        const SwitchCase* one = nullptr;
        usize spans = 0;
        for (auto [c, end] = switch_cases(f, t); c != end; ++c)
            if (c->succ == 1) one = c, ++spans;
        Inst* v = t->ops[0];
        if (spans != 1 || one->hi - one->lo == (v->ty == Ty::I64 ? ~0ull : 0xffffffffull)) continue;
        IRBuilder ib = IRBuilder(f).before(t);
        auto k = [&](u64 x) { return ib.entry_const(v->ty, i64(x)); };
        Inst* d = one->lo && one->lo != one->hi ? ib.make(Op::Sub, v->ty, {v, k(one->lo)}) : v;
        t->op = Op::CondBr;
        t->imm = 0;
        set_operands(t, {one->lo == one->hi ? ib.make(Op::Eq, Ty::I32, {v, k(one->lo)})
                                            : ib.make(Op::Ult, Ty::I32, {d, k(one->hi - one->lo + 1)})});
        b->succs = {b->succs[1], b->succs[0]};
        changed = true;
    }
    return changed;
}

u32 switch_succ(const Function& f, const Inst* t, i64 x) {
    u64 u = t->ops[0]->ty == Ty::I64 ? u64(x) : u32(x);
    for (auto [c, end] = switch_cases(f, t); c != end; ++c)
        if (c->lo <= u && u <= c->hi) return c->succ;
    return 0;
}

namespace {

struct BitNode {
    Inst* o = nullptr;
    Inst* chain[5] = {};
    u64 mask = 0;
};

struct SwitchFormer {
    Function& f;
    Vec<u32> uses;
    Vec<u8> dead;
    Vec<u64> keys;
    Vec<Pair<u64, u64>> spans;
    Vec<Block*> work, seen;
    Vec<u32> in_tree;
    u32 stamp = 0;
    bool bit_nodes = true;
    bool bits = false;

    bool bit_node(const Inst* c, BitNode* bn = nullptr) const {
        if (!bit_nodes || (c->op != Op::Ne && c->op != Op::Eq) || c->ops[0]->op != Op::And) return false;
        if (!c->ops[1]->is_const(0) || !is_bit_test(c->ops[0])) return false;
        Inst* sh = c->ops[0]->ops[0];
        Inst* idx = sh->ops[1];
        if (!sh->ops[0]->is_const() || idx->op != Op::Select || !idx->ops[2]->is_const(63))
            return false;
        Inst* d = idx->ops[1];
        Inst* u = idx->ops[0];
        if (u->op != Op::Ult || u->ops[0] != d || !u->ops[1]->is_const(64) || d->ty != Ty::I64)
            return false;
        u64 m = u64(sh->ops[0]->imm);
        if (!m || (m >> 63)) return false;
        Inst* o = d->op == Op::ZExt && d->ops[0]->ty == Ty::I32 ? d->ops[0] : d;
        if (o->is_const()) return false;
        if (bn) *bn = {o, {c->ops[0], sh, idx, u, o != d ? d : nullptr}, m};
        return true;
    }
    Inst* node_operand(const Inst* c) const {
        BitNode bn;
        return bit_node(c, &bn) ? bn.o : c->ops[0];
    }
    bool local(const Inst* i, const Block* b) const {
        return uses_in(b, i) == uses[i->id];
    }
    Inst* dispatch_compare(Block* b, bool is_root = false) {
        if (dead[b->id]) return nullptr;
        Inst* t = b->terminator();
        if (!t || t->op != Op::CondBr) return nullptr;
        Inst* c = t->ops[0];
        if (c->block != b || uses[c->id] != 1 || !is_int_compare(c->op)) return nullptr;
        if (!c->ops[1]->is_const() || c->ops[0]->is_const() || (c->ops[0]->ty != Ty::I32 && c->ops[0]->ty != Ty::I64))
            return nullptr;
        if (!is_root) {
            BitNode bn;
            bool bit = bit_node(c, &bn);
            Inst* o = bit ? bn.o : c->ops[0];
            for (Inst* i : b->insts)
                if (i != c && i != t && i->op != Op::Const
                    && !(i == o && i->op != Op::Phi && (bit ? local(i, b) : uses[i->id] == 1))
                    && !(bit && contains(bn.chain, i)
                         && local(i, b)))
                    return nullptr;
        }
        return c;
    }
    static bool tests_value(const Inst* o, const Inst* v) {
        if (o == v) return true;
        if (o->ops.empty() || o->ops[0] != v) return false;
        if ((o->op == Op::Add || o->op == Op::Sub) && o->ty == v->ty && o->ops[1]->is_const()) return true;
        return (o->op == Op::ZExt || o->op == Op::SExt) && v->ty == Ty::I32 && o->ty == Ty::I64;
    }
    [[maybe_unused]] static u64 tested_value(const Inst* o, const Inst* v, u64 x) {
        if (o == v) return v->ty == Ty::I64 ? x : u32(x);
        u64 k = o->ops.size() > 1 ? u64(o->ops[1]->imm) : 0;
        u64 r = o->op == Op::Add ? x + k
            : o->op == Op::Sub   ? x - k
            : o->op == Op::ZExt  ? u32(x)
                                 : u64(i64(i32(u32(x))));
        return o->ty == Ty::I64 ? r : u32(r);
    }
    static Block* table_dest(Block* b) {
        for (int hops = 0; hops < 8; ++hops) {
            if (b->insts.size() != 1 || b->insts[0]->op != Op::Br) break;
            Block* s = b->succs[0];
            if (s == b || (!s->insts.empty() && s->insts[0]->op == Op::Phi)) break;
            b = s;
        }
        return b;
    }
    [[maybe_unused]] bool in_tree_now(const Block* b) const {
        return usize(b->id) < in_tree.size() && in_tree[b->id] == stamp;
    }
    [[maybe_unused]] Pair<Block*, Block*> dispatch_target(Block* root, Inst* v, u64 x, int* depth = nullptr) {
        Block* b = root;
        Block* from = nullptr;
        for (int steps = 0; steps < 256; ++steps) {
            Inst* c = dispatch_compare(b, steps == 0);
            BitNode bn;
            if (c && bit_node(c, &bn)) {
                if (!tests_value(bn.o, v) || (steps > 0 && !in_tree_now(b))) return {b, from};
                u64 d = tested_value(bn.o, v, x);
                bool hit = (bn.mask >> (d < 64 ? d : 63)) & 1;
                from = b;
                b = b->succs[hit == (c->op == Op::Ne) ? 0 : 1];
                if (depth) *depth = steps + 1;
                continue;
            }
            if (!c || !tests_value(c->ops[0], v) || (steps > 0 && !in_tree_now(b))) return {b, from};
            bool r = eval_compare(c->op, i64(tested_value(c->ops[0], v, x)), c->ops[1]->imm,
                                  c->ops[0]->ty == Ty::I64);
            from = b;
            b = b->succs[r ? 0 : 1];
            if (depth) *depth = steps + 1;
        }
        return {b, from};
    }
    static u64 value_bound(Inst* v, Vec<Inst*>& visiting) {
        switch (v->op) {
            case Op::And:
                if (v->ops[1]->is_const() && v->ops[1]->imm >= 0) return u64(v->ops[1]->imm);
                return ~0ULL;
            case Op::Const: return v->imm >= 0 ? u64(v->imm) : ~0ULL;
            case Op::SExt:
            case Op::ZExt: {
                u64 b = value_bound(v->ops[0], visiting);
                return b <= INT32_MAX ? b : ~0ULL;
            }
            case Op::Phi: {
                if (contains(visiting, v)) return 0;
                if (visiting.size() >= 8) return ~0ULL;
                visiting.push_back(v);
                u64 b = 0;
                for (Inst* x : v->ops) b = max(b, value_bound(x, visiting));
                visiting.pop_back();
                return b;
            }
            default: return ~0ULL;
        }
    }
    [[maybe_unused]] bool small_region(Block* root) {
        Vec<Block*> region;
        work.clear();
        for (Block* x : seen)
            for (Block* t : x->succs) work.push_back(t);
        while (!work.empty()) {
            Block* b = take_back(work);
            if (b == root || b->loop_depth < root->loop_depth || contains(region, b)
                || contains(seen, b))
                continue;
            if (b->loop_depth > root->loop_depth || region.size() >= 48) return false;
            region.push_back(b);
            for (Block* s : b->succs) work.push_back(s);
        }
        return true;
    }

    [[maybe_unused]] bool form(Block* root);
    __attribute__((unused)) void rewrite(Block* root, Inst* v, i64 min, u64 range, Block* dflt, Block* dflt_from,
                                         bool in_range, const Vec<Pair<Block*, Block*>>& targets);
};

bool SwitchFormer::form(Block* root) {
    bits = false;
    Inst* rc = dispatch_compare(root, true);
    if (!rc) return false;
    Inst* v = node_operand(rc);
    if (v->op != Op::Phi && !v->ops.empty() && !v->ops[0]->is_const() && tests_value(v, v->ops[0])) {
        Inst* x = v->ops[0];
        for (Block* s : root->succs)
            if (Inst* c = s->preds.size() == 1 ? dispatch_compare(s) : nullptr; c
                && (node_operand(c) == x
                    || (node_operand(c) != v && c->block == s && node_operand(c)->block == s
                        && tests_value(node_operand(c), x)))) {
                v = x;
                break;
            }
    }
    if (v->op == Op::Trunc && v->ops[0]->ty == Ty::I64) return false;
    if (root->preds.size() == 1) {
        Inst* pc = dispatch_compare(root->preds[0]);
        if (pc && tests_value(node_operand(pc), v)) {
            bits = bit_node(pc);
            return false;
        }
    }
    bool w = v->ty == Ty::I64;
    keys.clear(), spans.clear(), work.clear(), seen.clear();
    if (in_tree.size() != f.blocks.size()) in_tree.assign(f.blocks.size(), 0);
    ++stamp;
    int eqs = 0, uns = 0, sgn = 0;
    u64 cover = 0;
    bool bad = false;
    auto from_tree = [&](const Block* b) {
        return std::ranges::all_of(b->preds, [&](const Block* p) { return in_tree[p->id] == stamp; });
    };
    Vec<Block*> joins;
    work.push_back(root);
    while (seen.size() < 512) {
        for (usize j = 0; work.empty() && j < joins.size(); ++j)
            if (in_tree[joins[j]->id] != stamp && from_tree(joins[j])) work.push_back(joins[j]);
        if (work.empty()) break;
        Block* b = take_back(work);
        if (in_tree[b->id] == stamp) continue;
        Inst* c = dispatch_compare(b, b == root);
        if (!c || !tests_value(node_operand(c), v)) continue;
        if (b != root && b->preds.size() != 1 && !from_tree(b)) {
            joins.push_back(b);
            continue;
        }
        seen.push_back(b);
        in_tree[b->id] = stamp;
        Inst* o = c->ops[0];
        u64 k = u64(c->ops[1]->imm);
        u64 vmask = w ? ~0ULL : 0xffffffffULL;
        if (BitNode bn; bit_node(c, &bn)) {
            o = bn.o;
            u64 d = o == v || o->op == Op::ZExt || o->op == Op::SExt ? 0 : u64(o->ops[1]->imm);
            if (o->op == Op::Sub) d = 0 - d;
            u64 lo = (u64(__builtin_ctzll(bn.mask)) - d) & vmask;
            u64 hi = (u64(63 - __builtin_clzll(bn.mask)) - d) & vmask;
            keys.push_back(lo);
            keys.push_back(hi);
            spans.push_back({lo, hi});
            bits = true;
            eqs += __builtin_popcountll(bn.mask), cover += u64(__builtin_popcountll(bn.mask));
            work.push_back(b->succs[0]);
            work.push_back(b->succs[1]);
            continue;
        }
        bool eq = c->op == Op::Eq || c->op == Op::Ne;
        bool unsigned_cmp = c->op == Op::Ult || c->op == Op::Ule || c->op == Op::Ugt || c->op == Op::Uge;
        if (o == v) {
            keys.push_back(k & vmask);
            eq ? (++eqs, ++cover) : unsigned_cmp ? ++uns : ++sgn;
        } else if (o->op == Op::Add || o->op == Op::Sub) {
            u64 d = u64(o->ops[1]->imm);
            if (o->op == Op::Sub) d = 0 - d;
            u64 n = (k & vmask) + (c->op == Op::Ule || c->op == Op::Ugt ? 1 : 0);
            if (eq) {
                keys.push_back((k - d) & vmask);
                ++eqs, ++cover;
            } else if (!unsigned_cmp || n == 0 || n > vmask) {
                bad = true;
                break;
            } else {
                u64 lo = (0 - d) & vmask, hi = (lo + n - 1) & vmask;
                keys.push_back(lo);
                keys.push_back(hi);
                spans.push_back({lo, hi});
                ++eqs, cover += n;
            }
        } else {
            bool zext = o->op == Op::ZExt;
            i64 sk = i64(k);
            bool fits = zext ? sk >= 0 && sk <= i64(UINT32_MAX) : fits_i32(sk);
            if (eq) {
                if (fits) keys.push_back(k & 0xffffffffULL), ++eqs, ++cover;
            } else if (!fits) {
                bad = true;
                break;
            } else {
                keys.push_back(k & 0xffffffffULL);
                zext || unsigned_cmp ? ++uns : ++sgn;
            }
        }
        work.push_back(b->succs[0]);
        work.push_back(b->succs[1]);
    }
    if (bad || keys.empty() || eqs < 4 || (uns && sgn)) return false;
    bool signed_order = sgn > 0;
    auto key = [&](u64 k) -> i64 {
        return signed_order ? (w ? i64(k) : i32(k)) : i64(k);
    };
    i64 lo = key(keys[0]), hi = key(keys[0]);
    u64 ulo = keys[0], uhi = keys[0];
    for (u64 k : keys) {
        if (signed_order) {
            lo = std::min(lo, key(k));
            hi = max(hi, key(k));
        } else {
            ulo = std::min(ulo, k);
            uhi = max(uhi, k);
        }
    }
    u64 range = signed_order ? u64(hi) - u64(lo) + 1 : uhi - ulo + 1;
    i64 min = signed_order ? lo : i64(ulo);
    if (!std::all_of(spans.begin(), spans.end(), [&](const Pair<u64, u64>& sp) {
            return signed_order ? key(sp.first) <= key(sp.second) : sp.first <= sp.second;
        }))
        return false;
    if (range == 0 || range > 4096 || range > (bits ? 10 : 3) * cover + 8) return false;
    if (bits && !small_region(root)) return false;
    if (w && !fits_i32(min)) return false;
    u64 umin = u64(min), umax = umin + range - 1;
    u64 wmask = w ? ~0ULL : 0xffffffffULL;
    bool has_below = signed_order ? (w ? min != INT64_MIN : i32(min) != INT32_MIN) : (umin & wmask) != 0;
    bool has_above = signed_order ? (w ? i64(umax) != INT64_MAX : i32(umax) != INT32_MAX)
                                  : (umax & wmask) != wmask;
    Pair<Block*, Block*> below_raw = has_below ? dispatch_target(root, v, umin - 1) : Pair<Block*, Block*>{};
    Pair<Block*, Block*> above_raw = has_above ? dispatch_target(root, v, umax + 1) : Pair<Block*, Block*>{};
    Block* below = below_raw.first ? table_dest(below_raw.first) : nullptr;
    Block* above = above_raw.first ? table_dest(above_raw.first) : nullptr;
    auto alike = [](Pair<Block*, Block*> p, Pair<Block*, Block*> q) {
        return p.first != q.first ? same_successor(nullptr, p.first, q.first)
                                  : !p.first->count_leading(Op::Phi) || phis_agree(p.first, p.second, q.second);
    };
    if (below && above && !alike({below, below_raw.second}, {above, above_raw.second})) return false;
    Block* dflt = below ? below : above;
    if (!dflt) return false;
    Block* dflt_from = below ? below_raw.second : above_raw.second;
    Vec<Pair<Block*, Block*>> targets;
    int max_depth = 0;
    for (u64 k = 0; k < range; ++k) {
        int d = 0;
        auto [t, from] = dispatch_target(root, v, umin + k, &d);
        targets.push_back({table_dest(t), from});
        max_depth = max(max_depth, d);
    }
    if (max_depth < (bits ? 4 : 3)) return false;
    if (!bits && eqs + uns + sgn <= 5 && !(f.is_runtime && !f.user_body)) {
        Vec<Pair<Block*, Block*>> kinds{{dflt, dflt_from}};
        for (auto& t : targets)
            if (kinds.size() <= 3 && !any_of(kinds, [&](const Pair<Block*, Block*>& q) { return alike(t, q); }))
                kinds.push_back(t);
        if (kinds.size() > 3) return false;
    }
    if (!bits && range > 2 * cover && range > cover + 3 * u64(eqs)
        && root->loop_depth == 0 && (root->in_handler || f.name.starts_with("__ftl_exc_")))
        return false;
    Vec<Inst*> visiting;
    u64 bound = value_bound(v, visiting);
    auto covers = [&] { return umin <= umax && bound >= umax && bound < 512 && bound + 1 <= 2 * range + 64; };
    usize first = 0;
    if (!covers())
        while (first + 2 < targets.size() && alike(targets[first], {dflt, dflt_from})) ++first;
    if (first && (min || first * 8 >= range) && (!w || fits_i32(min + i64(first)))) {
        targets.erase(targets.begin(), targets.begin() + first);
        min += i64(first);
        range -= first;
        umin = u64(min);
    }
    bool in_range = false;
    if (covers()) {
        u64 n = bound + 1;
        Vec<Pair<Block*, Block*>> all(n, {dflt, dflt_from});
        for (u64 k = 0; k < range; ++k) all[umin + k] = targets[k];
        targets = std::move(all);
        min = 0;
        range = n;
        in_range = true;
    }
    auto in = [&](const Block* b) { return b != root && in_tree[b->id] == stamp; };
    if (in(dflt) || any_of(targets, [&](const Pair<Block*, Block*>& t) { return in(t.first); }))
        return false;
    rewrite(root, v, min, range, dflt, dflt_from, in_range, targets);
    return true;
}

void SwitchFormer::rewrite(Block* root, Inst* v, i64 min, u64 range, Block* dflt, Block* dflt_from, bool in_range,
                           const Vec<Pair<Block*, Block*>>& targets) {
    struct Edge {
        Block* to;
        Block* t;
        Vec<Inst*> vals;
    };
    Vec<Edge> edges;
    Vec<Pair<Block*, u32>> merged;
    auto succ_of = [&](Block* t, Block* from) -> u32 {
        Vec<Inst*> vals;
        usize nphi = t->count_leading(Op::Phi);
        if (nphi) {
            usize k = pred_index(t, from);
            for (usize p = 0; p < nphi; ++p) vals.push_back(t->insts[p]->ops[k]);
        }
        for (usize e = 0; e < edges.size(); ++e) {
            if (edges[e].t == t && equal(edges[e].vals, vals, same_value)) return u32(e);
            if (!nphi && edges[e].t->insts[0]->op != Op::Phi && same_successor(nullptr, edges[e].t, t)) {
                merged.push_back({t, u32(e)});
                return u32(e);
            }
        }
        bool taken = any_of(edges, [&](const Edge& e) { return e.to == t; });
        Block* to = t;
        if (taken) {
            to = f.new_block();
            IRBuilder(f, to).make(Op::Br, Ty::None);
            to->succs.push_back(t);
            t->preds.push_back(to);
            for (usize p = 0; p < nphi; ++p) add_operand(t->insts[p], vals[p]);
            vals.clear();
            dead.push_back(0);
        }
        edges.push_back({to, t, std::move(vals)});
        return u32(edges.size() - 1);
    };
    succ_of(dflt, dflt_from);
    Vec<SwitchCase>& cases = f.switch_cases;
    auto begin = u32(cases.size());
    u64 wmask = v->ty == Ty::I64 ? ~0ULL : 0xffffffffULL;
    for (u64 k = 0; k < range; ++k) {
        u32 s = succ_of(targets[k].first, targets[k].second);
        u64 x = (u64(min) + k) & wmask;
        if (x && cases.size() > begin && cases.back().succ == s && cases.back().hi + 1 == x) cases.back().hi = x;
        else cases.push_back({x, x, s});
    }
    std::sort(cases.begin() + begin, cases.end(), [](const SwitchCase& a, const SwitchCase& b) { return a.lo < b.lo; });
    auto wbegin = u32(f.switch_weights.size());
    f.switch_weights.resize(wbegin + edges.size(), 0.0f);
    Vec<f32> reach(in_tree.size(), 0.0f);
    reach[root->id] = 1.0f;
    for (Block* b : seen) {
        for (Block* x : b->succs) {
            f32 q = reach[b->id] / f32(b->succs.size());
            if (x != root && in_tree[x->id] == stamp) {
                reach[x->id] += q;
                continue;
            }
            Block* to = table_dest(x);
            auto e = find(edges, to, &Edge::t);
            auto m = find(merged, to, &Pair<Block*, u32>::first);
            u32 k = e != edges.end() ? u32(e - edges.begin()) : m != merged.end() ? m->second : 0;
            f.switch_weights[wbegin + k] += q;
        }
    }
    for (Block* x : seen) {
        for (Block* s : x->succs) remove_pred(s, x);
        x->succs.clear();
        if (x != root) dead[x->id] = 1;
    }
    Inst* br = root->take_last();
    for (Inst* o : br->ops) --uses[o->id];
    for (Block* x : seen)
        if (x != root)
            for (Inst* i : x->insts)
                for (Inst* o : i->ops) --uses[o->id];
    for (bool again = true; again;) {
        again = false;
        for (usize k = root->insts.size(); k-- > 0;) {
            Inst* i = root->insts[k];
            if (uses[i->id] || has_side_effects(i->op) || i->op == Op::Phi || i == v) continue;
            for (Inst* o : i->ops) --uses[o->id];
            root->erase_at(k);
            again = true;
        }
    }
    for (Edge& e : edges) {
        root->succs.push_back(e.to);
        e.to->preds.push_back(root);
        for (usize p = 0; p < e.vals.size(); ++p) add_operand(e.to->insts[p], e.vals[p]);
    }
    if (edges.size() == 1) {
        cases.resize(begin), f.switch_weights.resize(wbegin);
        IRBuilder(f, root).make(Op::Br, Ty::None);
        return;
    }
    Inst* t = IRBuilder(f, root).make(Op::Switch, Ty::None, {v});
    ++uses[v->id];
    set_imm(t, i64(f.switches.size()));
    f.switches.push_back({begin, u32(cases.size()), in_range, wbegin});
}

}

bool form_switches(Function& f) {
    SwitchFormer s{f};
    Vec<const Inst*> tested;
    bool any_bits = false, handler = f.name.starts_with("__ftl_exc_");
    for (const Block* b : f.blocks)
        if (const Inst* t = b->terminator(); t && t->op == Op::CondBr && is_int_compare(t->ops[0]->op)
            && t->ops[0]->ops[1]->is_const()) {
            BitNode bn;
            bool bit = s.bit_node(t->ops[0], &bn);
            any_bits |= bit, handler |= b->in_handler;
            const Inst* o = bit ? bn.o : t->ops[0]->ops[0];
            bool derived = (o->op == Op::Add || o->op == Op::Sub || o->op == Op::ZExt || o->op == Op::SExt)
                && !o->ops[0]->is_const();
            tested.push_back(o);
            if (derived) tested.push_back(o->ops[0]);
        }
    sort(tested);
    Vec<const Inst*> hot;
    for (usize k = 2; k < tested.size(); ++k)
        if (tested[k] == tested[k - 2] && (hot.empty() || hot.back() != tested[k])) hot.push_back(tested[k]);
    if (hot.empty()) return false;
    auto is_hot = [&](const Inst* x) { return std::ranges::binary_search(hot, x); };
    if (any_bits || handler) {
        compute_rpo(f);
        compute_dominators(f);
        compute_loop_depth(f);
    }
    count_operand_uses(f, s.uses);
    s.dead.assign(f.blocks.size(), 0);
    bool formed = false;
    usize nb = f.blocks.size();
    for (usize k = 0; k < nb; ++k) {
        Block* root = f.blocks[k];
        const Inst* t = root->terminator();
        if (!t || t->op != Op::CondBr || !is_int_compare(t->ops[0]->op)) continue;
        s.bit_nodes = true;
        const Inst* o = s.node_operand(t->ops[0]);
        if (!is_hot(o) && (o->ops.empty() || !is_hot(o->ops[0]))) continue;
        s.bit_nodes = any_bits;
        bool ok = s.form(root);
        if (!ok && s.bits) {
            s.bit_nodes = false;
            ok = s.form(root);
        }
        formed |= ok;
    }
    if (!formed) return false;
    erase_if(f.blocks, [&](const Block* b) { return usize(b->id) < s.dead.size() && s.dead[b->id]; });
    number_blocks(f);
    f.cfg_changed();
    switches_to_branches(f);
    for (usize k = 0; k < f.blocks.size(); ++k)
        if (Block* b = f.blocks[k]; b->succs.size() <= 3 && b->terminator() && b->terminator()->op == Op::Switch) {
            usize n = f.blocks.size();
            lower_switch(f, b, b->terminator(), 3);
            std::rotate(f.blocks.begin() + k + 1, f.blocks.begin() + n,
                        f.blocks.end());
            k += f.blocks.size() - n;
        }
    number_blocks(f);
    return true;
}

}
