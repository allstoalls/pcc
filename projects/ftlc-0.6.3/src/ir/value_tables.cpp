// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "ir/builder.h"
#include "ir/cfg.h"
#include "ir/passes.h"
#include "ir/util.h"

namespace Ftl::IR {
namespace {

struct ValueTables {
    const Module& m;
    Function& f;
    bool signed_cut = false, unsigned_cut = false;

    struct Exit {
        Block* to = nullptr;
        Block* from = nullptr;
        bool operator==(const Exit&) const = default;
    };
    struct Val {
        u64 bits = 0;
        bool operator==(const Val&) const = default;
    };
    struct Slot {
        Inst* phi = nullptr;
        usize ret_op = 0;
        Inst* same = nullptr;
        Inst* base = nullptr;
        Vec<Val> vals;
        Val out;
        Inst* out_inst = nullptr;
        Ty ty = Ty::None;
        bool based = false;
        bool dyn = false;
    };

    Inst* v = nullptr;
    i64 x = 0;
    Vec<u8> in_tree;
    Vec<Block*> nodes, work;
    Vec<i64> cuts;
    usize tests = 0;
    i64 fuel = 0;

    struct Memo {
        Vec<u32> pure_at, eval_at;
        Vec<u8> pure_memo;
        Vec<i64> eval_memo;
        u32 pure_stamp = 0, eval_stamp = 0;
    };
    static Memo& memo() {
        thread_local Memo t;
        return t;
    }
    Memo& mm = memo();
    Vec<u32>& pure_at = mm.pure_at;
    Vec<u32>& eval_at = mm.eval_at;
    Vec<u8>& pure_memo = mm.pure_memo;
    Vec<i64>& eval_memo = mm.eval_memo;
    u32& pure_stamp = mm.pure_stamp;
    u32& eval_stamp = mm.eval_stamp;

    void size_marks() {
        i32 ids = 0;
        for (const Block* b : f.blocks) ids = max(ids, b->id + 1);
        in_tree.assign(usize(ids), 0);
        nodes.clear();
    }
    bool wide() const { return v->ty == Ty::I64; }
    i64 wrap(i64 k) const { return wide() ? k : i64(i32(k)); }

    static bool pure_op(Op op) {
        switch (op) {
            case Op::Select: case Op::ZExt: case Op::SExt: case Op::Trunc: case Op::ZExt8: case Op::SExt8:
            case Op::ZExt16: case Op::SExt16: case Op::Add: case Op::Sub: case Op::Mul: case Op::And: case Op::Or:
            case Op::Xor: case Op::Shl: case Op::Shr: case Op::Sar: return true;
            default: return is_int_compare(op);
        }
    }
    bool pure(const Inst* i, int depth = 0) {
        if (i == v || i->op == Op::Const) return true;
        auto id = usize(i->id);
        if (id >= pure_at.size()) return false;
        if (pure_at[id] == pure_stamp) return pure_memo[id];
        bool r = depth <= 12 && (i->ty == Ty::I32 || i->ty == Ty::I64) && pure_op(i->op)
            && std::all_of(i->ops.begin(), i->ops.end(), [&](const Inst* o) { return pure(o, depth + 1); });
        pure_at[id] = pure_stamp, pure_memo[id] = r;
        return r;
    }
    bool eval(const Inst* i, i64& r, int depth = 0) {
        if (i == v) return r = x, true;
        if (i->op == Op::Const) return r = i->imm, true;
        auto id = usize(i->id);
        if (id < eval_at.size() && eval_at[id] == eval_stamp) return r = eval_memo[id], true;
        if (!eval_raw(i, r, depth)) return false;
        if (id < eval_at.size()) eval_at[id] = eval_stamp, eval_memo[id] = r;
        return true;
    }
    bool eval_raw(const Inst* i, i64& r, int depth) {
        if (depth > 12 || (i->ty != Ty::I32 && i->ty != Ty::I64) || !pure_op(i->op)) return false;
        i64 a = 0, b = 0;
        if (i->op == Op::Select) return eval(i->ops[0], a, depth + 1) && eval(i->ops[a ? 1 : 2], r, depth + 1);
        if (!eval(i->ops[0], a, depth + 1)) return false;
        if (i->ops.size() == 1) return r = wrap_to(i->ty, fold_int_unary(i->op, a)), true;
        if (!eval(i->ops[1], b, depth + 1) || !fold_int_binary(i->op, a, b, i->ops[0]->ty == Ty::I64, r)) return false;
        return r = wrap_to(i->ty, r), true;
    }

    bool shifted(const Inst* o, i64& c) const {
        if (o == v) return c = 0, true;
        if ((o->op != Op::Add && o->op != Op::Sub) || o->ty != v->ty || o->ops[0] != v || !o->ops[1]->is_const())
            return false;
        c = o->op == Op::Add ? o->ops[1]->imm : i64(0 - u64(o->ops[1]->imm));
        return true;
    }
    void cut(u64 at) {
        i64 k = wrap(i64(at));
        if (!contains(cuts, k)) cuts.push_back(k);
    }
    bool collect(const Inst* e, int depth = 0) {
        if (e->is_const()) return true;
        if (depth > 8 || cuts.size() > 256) return false;
        i64 c = 0;
        if (is_int_compare(e->op) && e->ops[1]->is_const() && shifted(e->ops[0], c)) {
            u64 k = u64(e->ops[1]->imm) - u64(c);
            switch (e->op) {
                case Op::Eq: case Op::Ne: return cut(k), cut(k + 1), true;
                case Op::Slt: case Op::Sge: case Op::Ult: case Op::Uge: cut(k); break;
                default: cut(k + 1); break;
            }
            bool sgn = e->op == Op::Slt || e->op == Op::Sge || e->op == Op::Sle || e->op == Op::Sgt;
            if (c) cut((sgn ? (wide() ? u64(INT64_MIN) : u64(i64(INT32_MIN))) : 0) - u64(c));
            else (sgn ? signed_cut : unsigned_cut) = true;
            return true;
        }
        if (e->op == Op::Select) {
            const Inst* u = e->ops[0];
            const Inst* d = e->ops[1];
            const Inst* s = d->op == Op::ZExt && v->ty == Ty::I32 ? d->ops[0] : d;
            if (u->op == Op::Ult && (u->ops[0] == d || u->ops[0] == s) && u->ops[1]->is_const() && e->ops[2]->is_const()
                && u->ops[1]->imm > 0 && u->ops[1]->imm <= 4096 && shifted(s, c)) {
                cut(0 - u64(c)), cut(u64(u->ops[1]->imm) - u64(c));
                return true;
            }
        }
        if (e->op != Op::Select && !pure_op(e->op)) return false;
        return std::all_of(e->ops.begin(), e->ops.end(), [&](const Inst* o) { return collect(o, depth + 1); });
    }

    bool inner(const Block* b) const { return usize(b->id) < in_tree.size() && in_tree[b->id]; }
    bool made_inside(const Inst* i, const Block* root) const { return i->block && i->block != root && inner(i->block); }

    bool grow(Block* root) {
        for (const Block* b : nodes) in_tree[b->id] = 0;
        nodes.clear(), work.clear();
        tests = 0;
        nodes.push_back(root), in_tree[root->id] = 1;
        for (usize at = 0; at < nodes.size(); ++at) {
            Block* b = nodes[at];
            const Inst* t = b->terminator();
            if (t->op == Op::Switch) {
                auto [c, e] = switch_cases(f, t);
                tests += usize(e - c);
            } else if (t->op == Op::CondBr) ++tests;
            for (Block* s : b->succs) {
                if (inner(s) || s == f.blocks[0] || s->insts.empty() || s->insts[0]->op == Op::Phi) continue;
                const Inst* st = s->terminator();
                if (!st || nodes.size() > 96) continue;
                if (st->op != Op::Br && !((st->op == Op::CondBr || st->op == Op::Switch) && pure(st->ops[0]))) continue;
                if (!std::ranges::all_of(s->preds, [&](const Block* p) { return inner(p); })) continue;
                if (any_of(s->insts, [&](const Inst* i) { return i != st && has_side_effects(i->op); })) continue;
                nodes.push_back(s), in_tree[s->id] = 1;
            }
        }
        return true;
    }
    bool walk(Block* root, i64 at, Exit& out) {
        x = at, ++eval_stamp;
        Block* b = root;
        fuel -= 1;
        for (int steps = 0; steps < 200; ++steps, --fuel) {
            const Inst* t = b->terminator();
            Block* n = b->succs[0];
            if (t->op != Op::Br) {
                i64 c = 0;
                if (!eval(t->ops[0], c)) return false;
                n = b->succs[t->op == Op::Switch ? switch_succ(f, t, c) : c ? 0 : 1];
            }
            if (t->op == Op::Switch) fuel -= i64(b->succs.size() / 4);
            if (!inner(n) || n == root) return out = {n, b}, true;
            b = n;
        }
        return false;
    }

    static bool is_ret(const Block* b) {
        return b->insts.back()->op == Op::Ret
            && std::all_of(b->insts.begin(), b->insts.end() - 1, [](const Inst* i) {
                   return !has_side_effects(i->op) && i->op != Op::Phi;
               });
    }
    static bool is_undefined(const Block* b) { return b->insts.size() == 1 && b->insts[0]->op == Op::Unreachable; }

    Inst* slot_inst(const Slot& s, Exit e) const {
        return s.phi ? s.phi->ops[pred_index(e.to, e.from)] : e.to->insts.back()->ops[s.ret_op];
    }
    bool value(const Slot& s, const Inst* o, Val& r) {
        if (s.based) {
            if (o == s.base) return r = {}, true;
            if (o->op != Op::Add || o->ops[0] != s.base || !o->ops[1]->is_const()) return false;
            return r = {u64(o->ops[1]->imm)}, true;
        }
        if (o->op == Op::FConst) {
            if (o->ty != Ty::F64 && o->ty != Ty::F32) return false;
            r = {o->ty == Ty::F32 ? u64(std::bit_cast<u32>(f32_value(o->fimm))) : std::bit_cast<u64>(o->fimm)};
            return true;
        }
        i64 k = 0;
        if (!pure(o) || !eval(o, k)) return false;
        return r = {u64(k)}, true;
    }

    bool form(Block* root);
    bool plan_domain(Block* root, i64& lo, u64& n, bool& all);
    Inst* table(IRBuilder& ib, const Vec<Val>& vals, Ty ty, Inst* idx);
};

bool ValueTables::plan_domain(Block* root, i64& lo, u64& n, bool& all) {
    cuts.clear(), signed_cut = unsigned_cut = false;
    bool exact = true;
    for (const Block* b : nodes) {
        const Inst* t = b->terminator();
        if (t->op == Op::CondBr) exact = exact && collect(t->ops[0]);
        else if (t->op == Op::Switch) {
            i64 c = 0;
            if (!shifted(t->ops[0], c)) exact = false;
            else
                for (auto [k, e] = switch_cases(f, t); k != e; ++k) cut(k->lo - u64(c)), cut(k->hi + 1 - u64(c));
        }
    }
    u64 hull = 0;
    if (exact && !cuts.empty()) {
        auto [a, b] = std::minmax_element(cuts.begin(), cuts.end());
        lo = *a, hull = u64(*b) - u64(*a);
    }
    i64 dlo = 0;
    u64 dn = 0;
    if (v->op == Op::SExt8 || (v->op == Op::Load && v->mem == Ty::I8 && v->mem_signed)) dlo = -128, dn = 256;
    else if (u64 m = known_umax(v); m < 1024) dn = m + 1;
    if (dn && (!hull || hull > 1024 || dn <= 2 * hull + 16 || (dn <= 256 && root->loop_depth > 0)))
        return lo = dlo, n = dn, all = true, true;
    n = hull, all = false;
    return n && n <= 1024;
}

Inst* ValueTables::table(IRBuilder& ib, const Vec<Val>& vals, Ty ty, Inst* idx) {
    bool flt = ty == Ty::F32 || ty == Ty::F64, w64 = ty == Ty::I64 || ty == Ty::F64;
    auto fits = [&](int bits, bool sgn) {
        return std::ranges::all_of(vals, [&](const Val& k) {
            i64 r = w64 ? i64(k.bits) : sgn ? i64(i32(u32(k.bits))) : i64(u32(k.bits));
            return sgn ? r >= -(i64{1} << (bits - 1)) && r < (i64{1} << (bits - 1)) : r >= 0 && r < (i64{1} << bits);
        });
    };
    int bytes = w64 ? 8 : 4;
    bool sgn = false;
    if (!flt)
        for (int b : {1, 2, 4})
            if (b < bytes && (fits(8 * b, false) || fits(8 * b, true))) {
                sgn = !fits(8 * b, false), bytes = b;
                break;
            }
    Vec<u8> data(vals.size() * usize(bytes));
    for (usize e = 0; e < vals.size(); ++e)
        for (int j = 0; j < bytes; ++j) data[e * usize(bytes) + usize(j)] = u8(vals[e].bits >> (8 * j));
    Inst* ga = ib.make(Op::GlobalAddr, Ty::I64);
    set_imm(ga, pool_constant(m, f, data.data(), u32(data.size())));
    Inst* off = bytes == 1 ? idx : ib.make(Op::Shl, Ty::I64, {idx, ib.constant(Ty::I64, std::countr_zero(u32(bytes)))});
    Ty mem = flt ? ty : bytes == 1 ? Ty::I8 : bytes == 2 ? Ty::I16 : bytes == 4 ? Ty::I32 : Ty::I64;
    return ib.load(ty, mem, ib.make(Op::Add, Ty::I64, {ga, off}), sgn);
}

bool ValueTables::form(Block* root) {
    Inst* term = root->terminator();
    if (!term || term->op != Op::Switch || root->cold || term->ops[0]->op == Op::Phi) return false;
    Inst* a = term->ops[0];
    if ((a->op == Op::Add || a->op == Op::Sub) && a->ops[1]->is_const()) a = a->ops[0];
    v = a;
    if (v->is_const() || (v->ty != Ty::I32 && v->ty != Ty::I64)) return false;
    usize ids = usize(f.next_id);
    if (pure_at.size() < ids) pure_at.resize(ids, 0), eval_at.resize(ids, 0), pure_memo.resize(ids), eval_memo.resize(ids);
    ++pure_stamp;
    if (!pure(term->ops[0]) || !grow(root)) return false;
    if (tests < 3) return false;
    i64 lo = 0;
    u64 n = 0;
    bool all = false;
    if (!plan_domain(root, lo, n, all)) return false;
    usize keys = max(tests, cuts.size() / 2);

    {
        Block* exits[2] = {};
        usize plain = 0, count = 0;
        for (const Block* b : nodes)
            for (Block* s : b->succs) {
                if (inner(s) || is_ret(s) || is_undefined(s) || s == exits[0] || s == exits[1]) continue;
                if (count == 2) return false;
                exits[count++] = s, plain += s->insts[0]->op != Op::Phi;
            }
        if (plain > 1) return false;
    }
    Vec<Exit> at;
    Exit out{};
    auto run = [&] {
        at.clear(), out = {};
        for (u64 k = 0; k < n; ++k) {
            Exit e;
            if (!walk(root, wrap(i64(u64(lo) + k)), e)) return false;
            at.push_back(e);
        }
        return true;
    };
    auto same_exit = [](Exit p, Exit q) {
        if (p.to != q.to) return false;
        for (const Inst* i : p.to->phis())
            if (!same_value(i->ops[pred_index(p.to, p.from)], i->ops[pred_index(p.to, q.from)])) return false;
        return true;
    };
    Vec<i64> probes;
    auto place_probes = [&] {
        probes.clear();
        i64 least = wide() ? INT64_MIN : INT32_MIN, most = wide() ? INT64_MAX : INT32_MAX;
        for (i64 p : {i64(u64(lo) - 1), i64(u64(lo) + n), least, most, i64{0}, i64{-1}}) {
            p = wrap(p);
            u64 d = u64(p) - u64(lo);
            if (!wide()) d = u32(d);
            if (d >= n) probes.push_back(p);
        }
        all = probes.empty();
    };
    if (!run()) return false;
    bool two_sided = false, signed_order = signed_cut;
    if (!all) {
        place_probes();
        for (i64 p : probes) {
            Exit e;
            if (!walk(root, p, e)) return false;
            if (is_undefined(e.to)) continue;
            if (out.to && !same_exit(e, out)) two_sided = true;
            else out = e;
        }
    }
    if (two_sided) {
        if (signed_cut == unsigned_cut) return false;
        auto less = [&](i64 p, i64 q) {
            return signed_order ? p < q : wide() ? u64(p) < u64(q) : u32(p) < u32(q);
        };
        i64 below = wrap(i64(u64(lo) - 1)), above = wrap(i64(u64(lo) + n));
        if (!less(below, lo) || !less(lo, above)) return false;
        Vec<Pair<i64, Exit>> seen;
        for (i64 p : probes) {
            Exit e;
            if (!walk(root, p, e)) return false;
            seen.push_back({p, e});
        }
        lo = below, n += 2;
        if (!run()) return false;
        for (auto& [p, e] : seen)
            if (!same_exit(e, less(p, above) ? at[0] : at[n - 1])) return false;
        out = {}, probes.clear();
        ++keys;
    }
    Block* join = nullptr;
    bool rets = false;
    Vec<u8> hole(n, 0);
    usize defined = 0;
    for (u64 k = 0; k < n; ++k) {
        Exit e = at[k];
        if (is_undefined(e.to) || (out.to && same_exit(e, out))) continue;
        bool r = is_ret(e.to);
        if (!r && e.to->insts[0]->op != Op::Phi) return false;
        if (join && (rets != r || (!r && join != e.to))) return false;
        rets = r, join = e.to, ++defined;
    }
    if (!join || join == root || defined < 3) return false;
    bool out_joins = out.to && (rets ? is_ret(out.to) : out.to == join);
    if (!out_joins)
        for (u64 k = 0; k < n; ++k) hole[k] = out.to && same_exit(at[k], out);
    auto lands = [&](u64 k) { return !hole[k] && !is_undefined(at[k].to); };

    for (const Block* p : join->preds)
        if (!rets && inner(p) && std::ranges::count(join->preds, p) != 1) return false;
    for (const Block* b : nodes)
        if (b->succs.size() > 1)
            for (const Block* s : b->succs)
                if (std::ranges::count(b->succs, s) != 1) return false;
    for (const Block* b : f.blocks) {
        if (inner(b)) continue;
        bool ret = rets && b != out.to && is_ret(b)
            && std::ranges::all_of(b->preds, [&](const Block* p) { return inner(p); });
        if (ret) continue;
        for (const Inst* i : b->insts)
            for (usize k = 0; k < i->ops.size(); ++k)
                if (made_inside(i->ops[k], root) && !(b == join && !rets && i->op == Op::Phi && inner(b->preds[k])))
                    if (!(b == out.to && out_joins && rets)) return false;
    }

    Vec<Slot> slots;
    usize arity = rets ? join->insts.back()->ops.size() : join->count_leading(Op::Phi);
    if (!arity || arity > 12) return false;
    for (usize k = 0; k < arity; ++k) {
        Slot& s = slots.emplace_back();
        if (rets) s.ret_op = k;
        else s.phi = join->insts[k];
    }
    if (rets && any_of(at, [&](Exit e) { return is_ret(e.to) && e.to->insts.back()->ops.size() != arity; })) return false;
    if (rets && out_joins && out.to->insts.back()->ops.size() != arity) return false;

    usize varying = 0, dynamic = 0;
    auto ready = [&](const Inst* o) {
        return !made_inside(o, root) && !(rets && o->block && o->block != root && is_ret(o->block));
    };
    for (Slot& s : slots) {
        Inst* first = nullptr;
        bool same = true, plain = true;
        for (u64 k = 0; k <= n; ++k) {
            if (k == n ? !out_joins : !lands(k)) continue;
            Inst* o = slot_inst(s, k == n ? out : at[k]);
            if (!first) first = o, s.ty = o->ty;
            if (o->ty != s.ty) return false;
            same = same && same_value(o, first);
            plain = plain && (k == n || (out.to && same_exit(at[k], out)) || o->op == Op::FConst
                              || pure(o));
        }
        if (same && ready(first)) {
            s.same = first;
            continue;
        }
        if (s.ty != Ty::I32 && s.ty != Ty::I64 && s.ty != Ty::F32 && s.ty != Ty::F64) return false;
        ++varying;
        auto fill = [&] {
            s.vals.clear();
            for (u64 k = 0; k < n; ++k) {
                Val r;
                if (lands(k)) {
                    x = wrap(i64(u64(lo) + k)), ++eval_stamp;
                    if (!value(s, slot_inst(s, at[k]), r)) {
                        if (s.based || !out.to || !same_exit(at[k], out)) return false;
                        hole[k] = 1;
                    }
                }
                s.vals.push_back(r);
            }
            return true;
        };
        if (two_sided && plain)
            for (u64 k : {u64{0}, n - 1})
                if (lands(k))
                    if (const Inst* o = slot_inst(s, at[k]); !o->is_const() && o->op != Op::FConst)
                        return false;
        if (plain) {
            if (!fill()) return false;
        } else {
            if (s.ty != Ty::I32 && s.ty != Ty::I64) return false;
            s.based = true;
            bool found = false;
            for (Inst* b : {first, first->op == Op::Add ? first->ops[0] : first}) {
                s.base = b;
                if (found = ready(b) && fill(); found) break;
            }
            if (!found) return false;
        }
        if (out_joins) {
            s.out_inst = slot_inst(s, out);
            bool known = true, first_probe = true;
            if (!s.based && s.out_inst->op != Op::FConst && !s.out_inst->is_const()) {
                usize had = cuts.size();
                bool sc = signed_cut, uc = unsigned_cut;
                known = pure(s.out_inst) && collect(s.out_inst);
                for (usize c = had; known && c < cuts.size(); ++c) {
                    u64 d = u64(cuts[c]) - u64(lo);
                    if (!wide()) d = u32(d);
                    known = d <= n;
                }
                cuts.resize(had), signed_cut = sc, unsigned_cut = uc;
            }
            for (i64 p : probes) {
                Val r;
                Exit e;
                if (!walk(root, p, e) || is_undefined(e.to)) continue;
                x = p, ++eval_stamp;
                if (!known || !value(s, slot_inst(s, e), r) || (!first_probe && !(r == s.out))) { known = false; break; }
                s.out = r, first_probe = false;
            }
            s.dyn = !known;
            if (s.dyn) {
                if (s.based) return false;
                ++dynamic;
            }
        }
    }
    if (!varying || varying > 8) return false;

    bool holes = contains(hole, u8{1});
    bool escapes = out.to && (!out_joins || holes);
    bool guarded = out.to && (escapes || dynamic);
    Exit esc = out;
    if (guarded && out.from != root && out.from->terminator()->op == Op::Br && out.to != root) {
        bool own = true;
        for (const Inst* i : out.from->insts)
            for (const Inst* o : i->ops) own = own && (!made_inside(o, root) || o->block == out.from);
        for (const Inst* i : out.to->phis()) {
            const Inst* o = i->ops[pred_index(out.to, out.from)];
            own = own && (!made_inside(o, root) || o->block == out.from);
        }
        if (own) esc = {out.from, nullptr};
    }
    bool selects = guarded && !escapes && dynamic <= 2;
    for (const Slot& s : slots)
        if (selects && s.dyn && !ready(s.out_inst)) selects = false;
    if (guarded && !selects) {
        if (esc.from)
            for (const Inst* i : esc.to->phis())
                if (made_inside(i->ops[pred_index(esc.to, esc.from)], root)) return false;
        if (rets && out_joins)
            for (const Inst* i : out.to->insts)
                for (const Inst* o : i->ops)
                    if (made_inside(o, root)) return false;
    }

    i64 mark = -1;
    Slot* marked = nullptr;
    if (holes) {
        for (Slot& s : slots)
            if (!s.same && (s.ty == Ty::I32 || s.ty == Ty::I64)) {
                marked = &s;
                break;
            }
        if (!marked) return false;
        for (mark = 0; mark < 2048; ++mark) {
            bool used = false;
            for (u64 k = 0; k < n; ++k) used |= lands(k) && marked->vals[k].bits == u64(mark);
            if (!used) break;
        }
        for (u64 k = 0; k < n; ++k)
            if (hole[k]) marked->vals[k] = {u64(mark)};
        marked->out = {u64(mark)}, marked->dyn = false;
    }

    usize entry = 0;
    struct Shape {
        bool linear = false;
        u64 a = 0, b = 0;
        bool bits = false;
        Val one, zero;
        u64 mask = 0;
        Vec<Pair<u64, u64>> runs;
    };
    Vec<Shape> shapes(slots.size());
    usize range_tests = 0;
    for (usize j = 0; j < slots.size(); ++j) {
        Slot& s = slots[j];
        if (s.same) continue;
        Shape& h = shapes[j];
        u64 wmask = s.ty == Ty::I64 ? ~u64{0} : 0xffffffffu;
        bool whole = !holes && none_of(at, [&](Exit e) { return is_undefined(e.to); });
        if ((s.ty == Ty::I32 || s.ty == Ty::I64) && whole && n >= 3) {
            u64 d = (s.vals[1].bits - s.vals[0].bits) & wmask;
            h.linear = true;
            for (u64 k = 1; k < n && h.linear; ++k) h.linear = ((s.vals[k].bits - s.vals[k - 1].bits) & wmask) == d;
            if (h.linear) {
                h.a = d, h.b = (s.vals[0].bits - d * u64(lo)) & wmask;
                continue;
            }
        }
        Val p{}, q{};
        int kinds = 0;
        auto see = [&](const Val& k) {
            if (!kinds) p = k, kinds = 1;
            else if (!(k == p) && kinds == 1) q = k, kinds = 2;
            else if (!(k == p) && !(k == q)) kinds = 3;
        };
        for (const Val& k : s.vals) see(k);
        if (out_joins && !s.dyn) see(s.out);
        if (kinds == 2 && n <= 63 && (s.ty == Ty::I32 || s.ty == Ty::I64) && !holes) {
            h.bits = true;
            Val z = out_joins && !s.dyn ? s.out : p;
            h.zero = z, h.one = z == p ? q : p;
            for (u64 k = 0; k < n; ++k) h.mask |= u64(s.vals[k] == h.one) << k;
            continue;
        }
        if (root->loop_depth > 0 && s.based && kinds == 2 && !holes && varying > 1) {
            Val z = out_joins ? s.out : p;
            Val o = z == p ? q : p;
            Vec<Pair<u64, u64>> runs;
            for (u64 k = 0; k < n && runs.size() <= 6; ++k) {
                if (!(s.vals[k] == o)) continue;
                if (!runs.empty() && runs.back().second + 1 == k) runs.back().second = k;
                else runs.push_back({k, k});
            }
            if (runs.size() <= 6 && range_tests + runs.size() <= 12) {
                range_tests += runs.size();
                h.zero = z, h.one = o, h.runs = std::move(runs);
                continue;
            }
        }
        bool w64 = s.ty == Ty::I64 || s.ty == Ty::F64;
        usize e = w64 ? 8 : 4;
        if (s.ty == Ty::I32 || s.ty == Ty::I64) {
            auto narrow = [&](i64 l, i64 r) {
                auto in = [&](const Val& k) {
                    i64 z = w64 ? i64(k.bits) : i64(i32(u32(k.bits)));
                    return z >= l && z <= r;
                };
                return std::ranges::all_of(s.vals, in) && (s.dyn || in(s.out));
            };
            e = narrow(-128, 127) || narrow(0, 255) ? 1 : narrow(-32768, 32767) || narrow(0, 65535) ? 2 : e;
        }
        entry += e;
    }
    if (varying > 4 && entry) return false;
    if (entry * n > (all && keys >= 4 ? 1024 : 64 + 16 * keys)) return false;

    IRBuilder pre = IRBuilder(f).before_terminator(root);
    Ty vt = v->ty;
    Inst* arg = v;
    if (two_sided) {
        Inst* least = pre.constant(vt, lo);
        Inst* most = pre.constant(vt, wrap(i64(u64(lo) + n - 1)));
        Op lt = signed_order ? Op::Slt : Op::Ult;
        arg = pre.select(pre.cmp(lt, arg, most), arg, most);
        arg = pre.select(pre.cmp(lt, least, arg), arg, least);
    }
    bool outside = out.to != nullptr;
    bool consts_out = outside && out_joins && !dynamic && !holes;
    bool down = lo > 0 && lo <= 8 && u64(lo) <= n / 2 + 2 && (consts_out || !outside || holes);
    for (const Shape& h : shapes) down = down && !h.linear && (!h.bits || n + u64(lo) <= 63);
    if (down) {
        for (usize j = 0; j < slots.size(); ++j) {
            if (!slots[j].same) slots[j].vals.insert(slots[j].vals.begin(), usize(lo), slots[j].out);
            for (auto& [a, z] : shapes[j].runs) a += u64(lo), z += u64(lo);
            shapes[j].mask <<= lo;
        }
        n += u64(lo), lo = 0;
    }
    Inst* d = lo ? pre.make(Op::Sub, vt, {arg, pre.constant(vt, lo)}) : arg;
    Inst* in = nullptr;
    auto in_range = [&] { return in ? in : in = pre.cmp(Op::Ult, d, pre.constant(vt, i64(n))); };
    Block* body = root;
    bool branch_first = guarded && !selects && !holes;
    if (branch_first) {
        in_range();
        body = f.new_block();
        body->loop_depth = root->loop_depth, body->in_handler = root->in_handler;
    }
    IRBuilder ib = branch_first ? IRBuilder(f, body) : IRBuilder(f).before_terminator(root);
    bool clamp = outside && !branch_first;
    Inst* clamped[2] = {};
    auto index = [&](bool bit) {
        Inst*& c = clamped[clamp && bit];
        if (c) return c;
        Inst* i = d;
        if (clamp && !bit) {
            Inst* r = in_range();
            i = ib.select(r, d, ib.constant(vt, i64(n)));
        }
        if (vt == Ty::I32) i = ib.make(Op::ZExt, Ty::I64, {i});
        if (clamp && bit) i = ib.select(ib.cmp(Op::Ult, i, ib.constant(Ty::I64, 64)), i, ib.constant(Ty::I64, 63));
        return c = i;
    };
    auto constant = [&](Ty ty, const Val& k) {
        if (ty == Ty::I32 || ty == Ty::I64) return ib.constant(ty, i64(k.bits));
        Inst* c = ib.make(Op::FConst, ty);
        c->fimm = ty == Ty::F32 ? f32_as_f64(std::bit_cast<f32>(u32(k.bits))) : std::bit_cast<f64>(k.bits);
        touch(c);
        return c;
    };
    Vec<Inst*> results;
    Inst* missing = nullptr;
    for (usize j = 0; j < slots.size(); ++j) {
        Slot& s = slots[j];
        const Shape& h = shapes[j];
        if (s.same) {
            results.push_back(s.same);
            continue;
        }
        Inst* r;
        bool guard_const = clamp && !s.dyn;
        if (h.linear) {
            Inst* y = arg;
            if (s.ty != vt) y = ib.make(s.ty == Ty::I64 ? Op::ZExt : Op::Trunc, s.ty, {s.ty == Ty::I64 ? d : arg});
            u64 b = s.ty == Ty::I64 && vt == Ty::I32 ? s.vals[0].bits : h.b;
            if (h.a == 0) r = ib.constant(s.ty, i64(b));
            else {
                r = h.a == 1 ? y : ib.make(Op::Mul, s.ty, {y, ib.constant(s.ty, i64(h.a))});
                if (b) r = ib.make(Op::Add, s.ty, {r, ib.constant(s.ty, i64(b))});
            }
            if (guard_const) r = ib.select(in_range(), r, constant(s.ty, s.out));
        } else if (!h.runs.empty()) {
            Inst* hit = nullptr;
            for (auto [a, z] : h.runs) {
                Inst* t = a == z ? ib.cmp(Op::Eq, d, ib.constant(vt, i64(a)))
                                 : ib.cmp(Op::Ult, a ? ib.make(Op::Sub, vt, {d, ib.constant(vt, i64(a))}) : d,
                                          ib.constant(vt, i64(z - a + 1)));
                hit = hit ? ib.make(Op::Or, Ty::I32, {hit, t}) : t;
            }
            r = ib.select(hit, constant(s.ty, h.one), constant(s.ty, h.zero));
        } else if (h.bits) {
            Inst* bit = ib.make(Op::And, Ty::I64, {ib.make(Op::Shr, Ty::I64, {ib.constant(Ty::I64, i64(h.mask)), index(true)}),
                                                  ib.constant(Ty::I64, 1)});
            if (h.one == Val{1} && h.zero == Val{0}) r = s.ty == Ty::I64 ? bit : ib.make(Op::Trunc, Ty::I32, {bit});
            else r = ib.select(ib.cmp(Op::Ne, bit, ib.constant(Ty::I64, 0)), constant(s.ty, h.one), constant(s.ty, h.zero));
        } else {
            if (clamp) s.vals.push_back(s.dyn ? s.vals.back() : s.out);
            r = table(ib, s.vals, s.ty, index(false));
            if (&s == marked) missing = ib.cmp(Op::Eq, r, ib.constant(s.ty, mark));
        }
        if (s.based) r = ib.make(Op::Add, s.ty, {s.base, r});
        if (clamp && s.dyn && !holes) r = ib.select(in_range(), r, s.out_inst);
        results.push_back(r);
    }
    if (missing) {
        in = missing;
        body = f.new_block();
        body->loop_depth = root->loop_depth, body->in_handler = root->in_handler;
    }
    Vec<Inst*> esc_vals;
    if (esc.to && esc.from)
        for (const Inst* i : esc.to->phis()) esc_vals.push_back(i->ops[pred_index(esc.to, esc.from)]);
    for (Block* s : root->succs) remove_pred(s, root);
    root->take_last();
    root->succs.clear();
    if (body != root) {
        bool hit = !missing;
        IRBuilder(f, root).end(in, hit ? body : esc.to, hit ? esc.to : body);
        body->preds.push_back(root), esc.to->preds.push_back(root);
        for (usize k = 0; k < esc_vals.size(); ++k) add_operand(esc.to->insts[k], esc_vals[k]);
    }
    IRBuilder done(f, body);
    if (rets) {
        Inst* r = done.make(Op::Ret, Ty::None);
        set_operands(r, results.begin(), results.end());
    } else {
        done.make(Op::Br, Ty::None);
        body->succs.push_back(join), join->preds.push_back(body);
        for (usize k = 0; k < slots.size(); ++k) add_operand(slots[k].phi, results[k]);
    }
    return true;
}

bool table_candidate(const Function& f, const Block* b) {
    const Inst* t = b->terminator();
    if (!t || t->op != Op::Switch || b->cold || t->ops[0]->op == Op::Phi || b->succs.size() < 3) return false;
    auto plain = [](const Block* s) {
        return s->insts.size() <= 16 && std::all_of(s->insts.begin(), s->insts.end() - 1, [](const Inst* i) {
            return !has_side_effects(i->op) && i->op != Op::Phi;
        });
    };
    const Block* join = nullptr;
    auto [c, e] = switch_cases(f, t);
    usize other = 0, outcomes = 0, tests = usize(e - c);
    for (const Block* s : b->succs) {
        const Block* to = s;
        Op op = s->insts.back()->op;
        if (s->insts[0]->op != Op::Phi) {
            if (!plain(s)) to = nullptr;
            else if (op == Op::Br) to = s->succs[0];
            else if (op == Op::Ret || ((op == Op::CondBr || op == Op::Switch) && s->preds.size() == 1)) {
                tests += op != Op::Ret;
                ++outcomes;
                continue;
            } else to = nullptr;
            if (to && to->insts[0]->op != Op::Phi) {
                if (to->insts.back()->op != Op::Ret || !plain(to)) to = nullptr;
                else {
                    ++outcomes;
                    continue;
                }
            }
        }
        if (to && (!join || join == to)) join = to, ++outcomes;
        else if (++other > 1) return false;
    }
    return outcomes >= 3 && tests >= 3;
}
}

static void renumber_if_needed(Function& f) {
    for (usize i = 0; i < f.blocks.size(); ++i)
        if (f.blocks[i]->id != i32(i)) {
            number_blocks(f);
            f.cfg_changed();
            return;
        }
}

bool switch_table_candidates(const Function& f) {
    return std::ranges::any_of(f.blocks, [&](const Block* b) { return table_candidate(f, b); });
}

bool form_switch_tables(const Module& m, Function& f) {
    if (has_cycle(f, true)) compute_rpo(f), compute_dominators(f), compute_loop_depth(f);
    renumber_if_needed(f);
    ValueTables t{m, f};
    t.size_marks();
    bool changed = false;
    t.fuel = 100000 + 200 * i64(f.blocks.size());
    for (usize k = 0; k < f.blocks.size() && t.fuel > 0; ++k) {
        Block* root = f.blocks[k];
        if (!table_candidate(f, root) || !t.form(root)) continue;
        changed = true;
        f.cfg_changed();
        remove_unreachable(f);
        renumber_if_needed(f);
        t.size_marks();
        k = usize(find(f.blocks, root) - f.blocks.begin());
    }
    return changed;
}

bool drop_single_phis(Function& f) {
    Replacer rep(f);
    bool any = false;
    for (Block* b : f.blocks)
        if (b->preds.size() == 1)
            for (Inst* p : b->phis())
                if (p->ops[0] != p) rep.set(p, p->ops[0]), kill(p), any = true;
    if (any) rep.apply(f, true);
    return any;
}

}
