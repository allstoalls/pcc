// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once

#include "ir/cfg.h"
#include "ir/facts.h"
#include "ir/passes.h"
#include "ir/util.h"
#include "ir/x86_vops.h"

namespace Ftl::IR {
namespace {

static const Inst* object_root(const Function& f, const Inst* p) {
    auto scaled = [](const Inst* x) { return (x->op == Op::Shl || x->op == Op::Mul) && x->ops[1]->is_const(); };
    for (int k = 0; k < 4; ++k) {
        p = base_offset(p, false).base;
        if (p->op != Op::Add || p->ty != Ty::I64 || p->int_addr) break;
        if (scaled(p->ops[1]) && !scaled(p->ops[0])) p = p->ops[0];
        else if (scaled(p->ops[0]) && !scaled(p->ops[1])) p = p->ops[1];
        else break;
    }
    if (p->op == Op::Arg) return usize(p->imm) < f.restrict_params.size() && f.restrict_params[p->imm] ? p : nullptr;
    return p->op == Op::Alloca || p->op == Op::GlobalAddr || p->op == Op::StrAddr ? p : nullptr;
}
static bool distinct_objects(const Function& f, const Inst* a, const Inst* b) {
    const Inst* x = object_root(f, a);
    const Inst* y = object_root(f, b);
    if (!x || !y) return false;
    if (x->op == Op::Alloca || y->op == Op::Alloca || x->op == Op::Arg || y->op == Op::Arg) return x != y;
    return x->op != y->op || x->imm != y->imm;
}

static void merge_live_outs(Function& f, Block* b, Block* exit, const Vec<Inst*>& upd, const Vec<Inst*>& folded) {
    Vec<Inst*> phi(upd.size(), nullptr);
    auto index = [&](const Inst* o) { return usize(find(upd, o) - upd.begin()); };
    auto uses = [&](auto&& at) {
        for (Block* x : f.blocks) {
            if (x == b) continue;
            for (Inst* i : x->insts) {
                if (x == exit && i->op == Op::Phi) continue;
                for (usize k = 0; k < i->ops.size(); ++k)
                    if (usize r = index(i->ops[k]); r < upd.size()) at(i, k, r);
            }
        }
    };
    uses([&](Inst*, usize, usize r) { phi[r] = upd[r]; });
    bool any = false;
    for (usize r = 0; r < upd.size(); ++r)
        if (phi[r]) {
            phi[r] = IRBuilder(f).at_index(exit, 0).make(Op::Phi, upd[r]->ty, {upd[r], folded[r]});
            any = true;
        }
    if (any) uses([&](Inst* i, usize k, usize r) { set_operand(i, k, phi[r]); });
}

struct VectorFrame {
    Block *g, *v, *m;
    IRBuilder gb, vb, mb;
    explicit VectorFrame(Function& f)
        : g(f.new_block()), v(f.new_block()), m(f.new_block()), gb(IRBuilder(f).before_terminator(g)),
          vb(IRBuilder(f).before_terminator(v)), mb(IRBuilder(f).before_terminator(m)) {
        v->vector_loop = true;
    }
};

static void continue_scalar(
    Function& f, const CountedLoop& c, Block* g, Block* m, Inst* jv2, Op rest_op, Inst* bound, bool always = false
) {
    Block* b = c.body;
    IRBuilder mb(f, m);
    if (always) mb.end(nullptr, b);
    else mb.end(mb.make(rest_op, Ty::I32, {jv2, bound}), b, c.exit);
    b->preds.set(c.pre_idx, g);
    b->preds.push_back(m);
    add_operand(c.iv, jv2);
}

static Inst* vector_latch(
    Function& f, const CountedLoop& c, Block* g, Block* v, Block* m, Inst* jv, i64 step, Inst* bound, i64 room,
    bool walk = false
) {
    auto gb = IRBuilder(f).before_terminator(g);
    auto vb = IRBuilder(f).before_terminator(v);
    const i64 factor = walk ? room + 1 : step;
    Inst* jv2 = vb.make(Op::Add, Ty::I64, {jv, vb.entry_const(Ty::I64, step)});
    set_operands(jv, {c.start, jv2});
    if (walk) room = step - 1;
    Inst* more = vb.make(Op::Slt, Ty::I32, {jv2, gb.make(Op::Sub, Ty::I64, {bound, gb.entry_const(Ty::I64, room)})});
    vb.end(more, v, m);
    m->preds = {v};
    split_loop_count(f, g, v, m, c.body, factor);
    return jv2;
}

static Inst* local_vconst(Function& f, Block* at, const u8* bytes, usize n, Ty vt, Ty lane) {
    f.local_consts.emplace_back(bytes, bytes + n);
    Inst* c = IRBuilder(f).before_terminator(at).make(Op::VConst, vt, {});
    c->imm = -i64(f.local_consts.size());
    c->mem = lane;
    return c;
}

static Inst* lane_slot(Function& f, i64 bytes) {
    Inst* slot = IRBuilder(f).at_index(f.blocks[0], 0).make(Op::Alloca, ptr_ty);
    slot->imm = bytes;
    slot->set_align(16);
    return slot;
}

#if FTLC_CUDA
static Inst* ordered_sum(IRBuilder& vb, Inst* sum, Inst* x, bool single) {
    Inst* halves[2] = {x, nullptr};
    if (x->ty == Ty::V256) {
        halves[1] = vb.make(Op::VOp, Ty::V128, {x});
        halves[1]->imm = x86_vop_high128;
    }
    for (Inst* h : halves) {
        if (!h) continue;
        const int n = single ? 4 : 2;
        Inst* lanes[4];
        for (int j = n; j-- > 0;) {
            Inst* e = h;
            if (target_has_neon && !single) {
                lanes[j] = vb.make(Op::VLane, Ty::F64, {h});
                lanes[j]->imm = j;
                continue;
            }
            if (j) {
                e = vb.make(Op::VOp, Ty::V128, {h, h});
                e->imm = x86_vop_shufps(!single ? 0xE : target_has_neon ? j * 0x55 : j);
            }
            lanes[j] = vb.make(Op::VToInt, single ? Ty::F32 : Ty::F64, {e});
            lanes[j]->imm = i64(single ? VToIntKind::LowF32 : VToIntKind::LowF64);
        }
        for (int j = 0; j < n; ++j) {
            sum = vb.make(Op::FAdd, Ty::F64, {sum, single ? vb.make(Op::FExt, Ty::F64, {lanes[j]}) : lanes[j]});
            if (single) sum = vb.make(Op::FRound32, Ty::F64, {sum});
        }
    }
    return sum;
}

#endif
static Inst* sum_i64_lanes(Function& f, Block* m, Inst* x) {
    auto mb = IRBuilder(f).before_terminator(m);
    auto vop = [&](Ty t, InitList<Inst*> ops, i64 enc) {
        Inst* h = mb.make(Op::VOp, t, ops);
        h->imm = enc;
        return h;
    };
    Inst* h = x;
    if (x->ty == Ty::V256) h = vop(Ty::V128, {vop(Ty::V128, {x}, x86_vop_low128), vop(Ty::V128, {x}, x86_vop_high128)}, 0xD4);
    h = vop(Ty::V128, {h, vop(Ty::V128, {h}, 0x70 | vop_unary | vop_has_imm | i64{0x4E} << vop_imm_shift)}, 0xD4);
    Inst* e = mb.make(Op::VToInt, Ty::I64, {h});
    e->imm = i64(VToIntKind::Low64);
    return e;
}

static Inst* and_nonnegative(Function& f, Block* g, Inst* ok, const CountedLoop& c) {
    auto gb = IRBuilder(f).before_terminator(g);
    Inst* both = c.start->is_const() && c.start->imm == 0 ? c.bound : gb.make(Op::Or, Ty::I64, {c.start, c.bound});
    return gb.make(Op::And, Ty::I32, {ok, gb.make(Op::Sge, Ty::I32, {both, gb.entry_const(Ty::I64, 0)})});
}

template <class B, class XL, class XH, class SL, class SH>
static Inst* ranges_apart(B& gb, XL xl_of, XH xh_of, SL sl_of, SH sh_of) {
    if constexpr (target_ptr_size == 4) {
        Inst *xl = xl_of(), *xh = xh_of(), *sl = sl_of(), *sh = sh_of();
        Inst* mask = gb.entry_const(Ty::I64, 0xFFFFFFFF);
        Inst* xn = gb.make(Op::Sub, Ty::I64, {xh, xl});
        Inst* sn = gb.make(Op::Sub, Ty::I64, {sh, sl});
        xl = gb.make(Op::And, Ty::I64, {xl, mask});
        sl = gb.make(Op::And, Ty::I64, {sl, mask});
        xh = gb.make(Op::Add, Ty::I64, {xl, xn});
        sh = gb.make(Op::Add, Ty::I64, {sl, sn});
        return gb.make(Op::Or, Ty::I32, {gb.make(Op::Ule, Ty::I32, {xh, sl}), gb.make(Op::Ule, Ty::I32, {sh, xl})});
    } else {
        return gb.make(Op::Or, Ty::I32,
                       {gb.make(Op::Ule, Ty::I32, {xh_of(), sl_of()}), gb.make(Op::Ule, Ty::I32, {sh_of(), xl_of()})});
    }
}

static Inst* same_or_span_apart(Function& f, Block* g, Inst* x, Inst* s, i64 span, bool x_loads_first = false) {
    auto gb = IRBuilder(f).before_terminator(g);
    Inst* d = gb.make(Op::Sub, Ty::I64, {x, s});
    if constexpr (target_ptr_size == 4) d = gb.make(Op::SExt, Ty::I64, {gb.make(Op::Trunc, Ty::I32, {d})});
    Inst* same = gb.make(x_loads_first ? Op::Sge : Op::Eq, Ty::I32, {d, gb.entry_const(Ty::I64, 0)});
    Inst* far = gb.make(
        Op::Uge, Ty::I32,
        {gb.make(Op::Add, Ty::I64, {d, gb.entry_const(Ty::I64, span - 1)}), gb.entry_const(Ty::I64, 2 * span - 1)}
    );
    return gb.make(Op::Or, Ty::I32, {same, far});
}

template <class BaseOf>
static bool loads_ahead(const Block* b, Inst* x, Inst* s, BaseOf base_of) {
    if (base_offset(x, false).base != base_offset(s, false).base) return false;
    bool stored = false, loaded = false;
    for (const Inst* i : b->insts) {
        if (i->op != Op::Load && i->op != Op::Store) continue;
        const Inst* bs = base_of(i);
        if (!bs) return false;
        if (i->op == Op::Store && bs == x) return false;
        if (i->op == Op::Store && bs == s) stored = true;
        if (i->op == Op::Load && bs == x) {
            if (stored) return false;
            loaded = true;
        }
    }
    return loaded;
}

inline bool many_ranges(const Block* b) {
    if (b->insts.size() < 90) return false;
    usize stores = 0, accesses = 0;
    for (const Inst* i : b->insts) stores += i->op == Op::Store, accesses += i->op == Op::Store || i->op == Op::Load;
    return stores * accesses > 8192;
}

struct SpanPairs {
    Vec<Pair<Inst*, Inst*>> tested;
    Inst* check(Function& f, Block* g, Inst* x, Inst* s, i64 span, bool ahead) {
        if (!ahead) {
            if (find(tested, Pair<Inst*, Inst*>{s, x}) != tested.end()) return nullptr;
            tested.push_back({x, s});
        }
        return same_or_span_apart(f, g, x, s, span, ahead);
    }
};

static void add_once(Vec<Inst*>& v, Inst* x) {
    if (!contains(v, x)) v.push_back(x);
}

static Inst* disjoint(Function& f, Block* g, Inst* x, u32 xs, Inst* s, u32 ss, const CountedLoop& c) {
    auto gb = IRBuilder(f).before_terminator(g);
    auto at = [&](Inst* base, Inst* j, u32 size) {
        return gb.make(Op::Add, Ty::I64, {base, gb.make(Op::Mul, Ty::I64, {j, gb.entry_const(Ty::I64, size)})});
    };
    return ranges_apart(
        gb, [&] { return at(x, c.start, xs); }, [&] { return at(x, c.bound, xs); }, [&] { return at(s, c.start, ss); },
        [&] { return at(s, c.bound, ss); }
    );
}

static Inst* and_disjoint(Function& f, Block* g, Inst* ok, Inst* x, u32 xs, Inst* s, u32 ss, const CountedLoop& c) {
    if (distinct_objects(f, x, s)) return ok;
    Inst* d = disjoint(f, g, x, xs, s, ss, c);
    return ok ? IRBuilder(f).before_terminator(g).make(Op::And, Ty::I32, {ok, d}) : d;
}

static void join_exit(Function& f, const CountedLoop& c, Block* m, const Vec<Inst*>& upd, const Vec<Inst*>& folded) {
    usize k = pred_index(c.exit, c.body);
    bool single_pred = c.exit->preds.size() == 1;
    c.exit->preds.push_back(m);
    for (Inst* phi : c.exit->phis()) {
        Inst* o = phi->ops[k];
        for (usize r = 0; r < upd.size(); ++r)
            if (o == upd[r]) o = folded[r];
        add_operand(phi, o);
    }
    if (single_pred && !upd.empty()) merge_live_outs(f, c.body, c.exit, upd, folded);
}

struct IndexAddr {
    Inst* base = nullptr;
    Inst* key = nullptr;
    i64 shift = 0;
    bool rev = false;
    bool fwd(i64 s) const { return base && !rev && !key && shift == s; }
    bool take(bool ok, Inst** out) const {
        if (ok) *out = base;
        return ok;
    }
};
static IndexAddr decompose(Inst* a, const Inst* iv, const Block* body) {
    IndexAddr d;
    auto unshifted = [&](Inst* x) {
        if (x->op == Op::Shl && x->ops[1]->is_const()) return d.shift = x->ops[1]->imm, x->ops[0];
        return d.shift = 0, x;
    };
    if (a->ty != Ty::I64) return d;
    if (a->op == Op::Sub && a->ops[0]->block != body && unshifted(a->ops[1]) == iv) d.base = a->ops[0], d.rev = true;
    if (a->op != Op::Add) return d;
    for (usize s = 0; s < 2 && !d.base; ++s) {
        Inst* x = a->ops[s]->block == body ? nullptr : unshifted(a->ops[1 - s]);
        if (x == iv) d.base = a->ops[s];
        else if (x && x->op == Op::Sub && x->ty == Ty::I64 && x->ops[1] == iv && x->ops[0]->block != body)
            d.base = a->ops[s], d.key = x->ops[0];
    }
    return d;
}

static Inst* walk_offset(Inst* a, const Inst* iv, const Block* body) {
    IndexAddr d = decompose(a, iv, body);
    return d.fwd(0) ? d.base : nullptr;
}

constexpr const char* counter_refusal
    = "its counter or bound (a 64-bit counter stepping by 1, or a pointer by the element size; 8 or more iterations)";
constexpr const char* live_out_refusal = "a value computed in the body used after the loop";

bool tiny_trip(Inst* start, Inst* bound) {
    i64 n = 0;
    return start->is_const() && bound->is_const() && (__builtin_sub_overflow(bound->imm, start->imm, &n) || n < 8);
}

template <class Try>
bool each_loop_block(Function& f, Try try_block) {
    bool changed = false;
    for (usize bi = 0, nb = f.blocks.size(); bi < nb; ++bi) {
        Block* b = f.blocks[bi];
        bool shaped = b->preds.size() == 2 && b->succs.size() == 2;
        if (!shaped && !verify_memos()) continue;
        if (try_block(b) && (changed = true, !shaped)) [[unlikely]]
            fatal("internal: %s: a vectorizer took a block of %zu predecessors", f.name.c_str(), b->preds.size());
    }
    return changed;
}

struct FlatArms {
    const Vec<u8>* arm = nullptr;
    Inst* cond = nullptr;
    Inst* cond2 = nullptr;
    Inst* both = nullptr;
};

class UseTable {
   public:
    void invalidate() { n_ = 0; }
    u32 uses(const Function& f, const Inst* i) { return at(f, i), uses_[i->id]; }
    bool outside(const Function& f, const Inst* i) { return at(f, i), outside_[i->id] != 0; }

   private:
    usize n_ = 0;
    Vec<u32> uses_;
    Vec<u8> outside_;
    void at(const Function& f, const Inst* i) {
        if (usize(i->id) < n_) return;
        n_ = usize(f.next_id);
        uses_.assign(n_, 0);
        outside_.assign(n_, 0);
        for (const Block* x : f.blocks)
            for (const Inst* u : x->insts)
                for (const Inst* o : u->ops) {
                    ++uses_[o->id];
                    if (o->block != x) outside_[o->id] = 1;
                }
    }
};

template <class V>
class LoopDriver {
   public:
    bool run() {
        uses_.invalidate();
        return each_loop_block(self().f_, [&](Block* b) { return try_block(b); });
    }
    bool run_block(Block* b) {
        uses_.invalidate();
        return try_block(b);
    }
    bool run_flat(Block* h, const FlatArms& arms) {
        arms_ = arms;
        bool ok = run_block(h);
        arms_ = {};
        return ok;
    }

   protected:
    FlatArms arms_;
    UseTable uses_;
    const char* refused_ = nullptr;
    const Inst* refused_at_ = nullptr;
    bool used_outside_block(const Inst* i) { return uses_.outside(self().f_, i); }
    int arm_of(const Inst* i) const {
        usize id = usize(i->id);
        return arms_.arm && id < arms_.arm->size() ? (*arms_.arm)[id] : 0;
    }

    struct Offset {
        Inst* a;
        Inst* y;
        Inst* x;
        bool dropped;
        bool x_first = false;
        bool nsw = false;
        Inst* y_next = nullptr;
    };
    Vec<Offset> offsets_;
    Vec<Inst*> made_;
    void offset_addresses(Block* b, const CountedLoop& c) {
        auto is_offset = [&](const Inst* sh) {
            return sh == c.iv || (sh->op == Op::Shl && sh->ops[0] == c.iv && sh->ops[1]->is_const());
        };
        for (Inst* a : b->insts) {
            if (a->op == Op::Add && a->ty == Ty::I64 && (a->ops[0]->block != b) != (a->ops[1]->block != b)) {
                Inst* x = a->ops[a->ops[0]->block == b ? 1 : 0];
                Inst* y = a->ops[a->ops[0]->block == b ? 0 : 1];
                if (y->op == Op::Add && y->ty == Ty::I64 && (y->ops[0]->block != b) != (y->ops[1]->block != b)) {
                    Inst* k = y->ops[y->ops[0]->block == b ? 1 : 0];
                    Inst* sh = y->ops[y->ops[0]->block == b ? 0 : 1];
                    if (is_offset(sh)) {
                        Inst* nb = IRBuilder(self().f_).before_terminator(c.pre).make(Op::Add, Ty::I64, x->is_const() ? InitList<Inst*>{k, x} : InitList<Inst*>{x, k});
                        made_.push_back(nb);
                        bool x_first = a->ops[0] == x;
                        set_operands(a, {nb, sh});
                        offsets_.push_back({a, y, x, false, x_first, a->nsw});
                        a->nsw = false;
                        touch(a);
                    }
                }
            }
        }
        if (offsets_.empty()) return index_offsets(b, c);
        auto is_used = [&](const Inst* v) {
            return used_outside_block(v) || any_of(b->insts, [&](const Inst* u) {
                       return contains(u->ops, v);
                   });
        };
        for (Offset& o : offsets_) {
            if (!is_used(o.y) && b->index_of(o.y) < b->insts.size()) {
                o.y_next = b->insts[b->index_of(o.y) + 1];
                b->erase_inst(o.y);
                o.dropped = true;
            }
        }
        index_offsets(b, c);
    }
    struct IndexOffset {
        Inst* a;
        Inst* x;
        Inst* sh;
        Inst* js;
        bool x_first;
    };
    Vec<IndexOffset> idx_offsets_;
    Vec<Pair<Inst*, Inst*>> idx_dropped_;
    void index_offsets(Block* b, const CountedLoop& c) {
        for (usize n = 0; n < b->insts.size(); ++n) {
            Inst* a = b->insts[n];
            if (a->op != Op::Add || a->ty != Ty::I64) continue;
            for (int s = 0; s < 2; ++s) {
                Inst* x = a->ops[s];
                Inst* sh = a->ops[1 - s];
                if (x->block == b || sh->block != b || sh->op != Op::Shl || !sh->ops[1]->is_const()) continue;
                Inst* d = sh->ops[0];
                if (d->block != b || (d->op != Op::Add && d->op != Op::Sub) || d->ty != Ty::I64) continue;
                Inst* k = d->ops[0] == c.iv ? d->ops[1] : d->op == Op::Add && d->ops[1] == c.iv ? d->ops[0] : nullptr;
                if (!k || k->block == b || k->is_const()) continue;
                IRBuilder pb = IRBuilder(self().f_).before_terminator(c.pre);
                Inst* ks = pb.make(Op::Shl, Ty::I64, {k, IRBuilder(self().f_).entry_const(Ty::I64, sh->ops[1]->imm)});
                Inst* nb = pb.make(d->op, Ty::I64, {x, ks});
                Inst* js = IRBuilder(self().f_).at_index(b, n).make(Op::Shl, Ty::I64, {c.iv, IRBuilder(self().f_).entry_const(Ty::I64, sh->ops[1]->imm)});
                made_.insert(made_.end(), {js->ops[1], ks->ops[1], ks, nb});
                ++n;
                idx_offsets_.push_back({a, x, sh, js, s == 0});
                set_operands(a, {nb, js});
                break;
            }
        }
        if (idx_offsets_.empty()) return;
        auto used = [&](const Inst* v) {
            for (const Inst* u : insts_of(self().f_))
                if (contains(u->ops, v)) return true;
            for (const Offset& o : offsets_)
                if (o.y == v || (o.dropped && contains(o.y->ops, v))) return true;
            return false;
        };
        for (const IndexOffset& o : idx_offsets_)
            for (Inst* v : {o.sh, o.sh->ops[0]})
                if (auto at = find(b->insts, v); at != b->insts.end() && !used(v)) {
                    idx_dropped_.push_back({v, *(at + 1)});
                    b->erase_at(usize(at - b->insts.begin()));
                }
    }
    void clear_offsets() {
        offsets_.clear();
        idx_offsets_.clear();
        idx_dropped_.clear();
        made_.clear();
    }
    void undo_offsets(Block* b) {
        undo_index_offsets(b);
        for (usize k = offsets_.size(); k-- > 0;) {
            Offset& o = offsets_[k];
            set_operands(o.a, o.x_first ? OpList{o.x, o.y} : OpList{o.y, o.x});
            o.a->nsw |= o.nsw;
            touch(o.a);
            if (o.dropped) b->insert_at(b->index_of(o.y_next), o.y);
        }
        offsets_.clear();
        for (usize k = made_.size(); k-- > 0;) made_[k]->block->erase_inst(made_[k]);
        made_.clear();
    }
    void undo_index_offsets(Block* b) {
        for (usize k = idx_dropped_.size(); k-- > 0;) {
            auto [v, before] = idx_dropped_[k];
            b->insert_at(b->index_of(before), v);
        }
        for (usize k = idx_offsets_.size(); k-- > 0;) {
            IndexOffset& o = idx_offsets_[k];
            set_operands(o.a, o.x_first ? OpList{o.x, o.sh} : OpList{o.sh, o.x});
            b->erase_inst(o.js);
        }
        idx_dropped_.clear();
        idx_offsets_.clear();
    }

   private:
    LoopDriver() = default;
    friend V;
    V& self() { return static_cast<V&>(*this); }
    bool try_block(Block* b) {
        if (many_ranges(b)) return false;
        CountedLoop c;
        refused_ = nullptr, refused_at_ = nullptr;
        if (!self().match(b, c)) {
            if (Facts::on && refused_) [[unlikely]] Facts::not_vectorized(self().f_, b, V::facts_name, refused_, refused_at_);
            return false;
        }
        if (Facts::on) [[unlikely]] Facts::vectorized(self().f_, b, V::facts_name);
        self().transform(c);
        uses_.invalidate();
        return true;
    }
};

}
}
