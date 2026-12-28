// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "ir/cfg.h"
#include "ir/facts.h"
#include "ir/passes.h"
#include "ir/util.h"
#include "ir/x86_vops.h"

namespace Ftl::IR {
namespace {

constexpr int unroll = 2;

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
    Inst* jv2 = vb.make(Op::Add, Ty::I64, {jv, vb.entry_const(Ty::I64, step)});
    set_operands(jv, {c.start, jv2});
    if (walk) room = step - 1;
    Inst* more = vb.make(Op::Slt, Ty::I32, {jv2, gb.make(Op::Sub, Ty::I64, {bound, gb.entry_const(Ty::I64, room)})});
    vb.end(more, v, m);
    m->preds = {v};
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
                idx_offsets_.push_back({a, x, sh, js});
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
            set_operands(o.a, {o.x, o.sh});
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

class FloatVectorizer : public LoopDriver<FloatVectorizer> {
    friend LoopDriver<FloatVectorizer>;
    static constexpr const char* facts_name = "float lanes";

   public:
    FloatVectorizer(Function& f, bool wide, bool zmm, bool fma) : f_(f), wide_(wide), zmm_(zmm), fma_(fma) {}

   private:
    static i64 cmppd_pred(Op op, bool negated) {
        switch (op) {
            case Op::FEq: return negated ? 0x04 : 0x00;
            case Op::FNe: return negated ? 0x00 : 0x04;
            case Op::FLt: return negated ? 0x05 : 0x01;
            case Op::FLe: return negated ? 0x06 : 0x02;
            case Op::FGt: return negated ? 0x0A : 0x0E;
            default: return negated ? 0x09 : 0x0D;
        }
    }
    Function& f_;
    IRBuilder ib_{f_};
    i64 lanes_ = 0;
    i64 steps_ = 0;
    int unroll_ = unroll;
    i64 shift_ = 3;
    bool wide_, zmm_, fma_;
    Ty vt_ = Ty::None;
    bool f32_ = false;
    bool unsigned_ = false;
    bool walk_ = false;
    bool rev_ = false;
    Vec<Inst*> stores_;
    static constexpr usize max_uni_bases = 4;
    Vec<Inst*> uni_loads_, uni_bases_;
    bool is_uni(const Inst* i) const { return contains(uni_loads_, i); }
    struct Count {
        Inst* phi;
        Inst* upd;
        Inst* z;
        Inst* cmp;
    };
    Vec<Count> counts_;
    bool count_part(const Inst* i) const {
        for (const Count& k : counts_)
            if (i == k.phi || i == k.upd || i == k.z || i == k.cmp) return true;
        return false;
    }
    struct Sum {
        Inst* phi;
        Inst* add;
        Inst* upd;
        Inst* x;
    };
    Vec<Sum> sums_;
    bool sum_part(const Inst* i) const {
        for (const Sum& s : sums_)
            if (i == s.phi || i == s.add || i == s.upd) return true;
        return false;
    }
    bool match_sum(Inst* phi, Block* b, const CountedLoop& c) {
        Inst* u = phi->ops[c.back_idx];
        Inst* a = f32_ && u->op == Op::FRound32 ? u->ops[0] : u;
        if (arms_.arm || zmm_ || phi->ty != Ty::F64 || u->block != b || a->block != b || a->op != Op::FAdd
            || (a != u) != f32_ || (a->ops[0] == phi) == (a->ops[1] == phi))
            return false;
        sums_.push_back({phi, a, u, a->ops[a->ops[0] == phi ? 1 : 0]});
        return true;
    }
    bool match_counts(Block* b, const CountedLoop& c) {
        counts_.clear();
        sums_.clear();
        for (Inst* i : b->insts) {
            if (i->op != Op::Phi || i == c.iv || match_sum(i, b, c)) continue;
            if (arms_.arm || f32_ || !wide_ || zmm_ || i->ty != Ty::I64) return false;
            Inst* u = i->ops[c.back_idx];
            Inst *z, *cm;
            if (u->block == b && u->op == Op::Select && u->ops[2] == i) {
                z = u->ops[1];
                cm = u->ops[0];
                if (z->op != Op::Add || z->block != b || z->ty != Ty::I64 || z->ops[0] != i || !z->ops[1]->is_const(1))
                    return false;
            } else {
                if (u->block != b || u->op != Op::Add || u->ty != Ty::I64 || (u->ops[0] == i) == (u->ops[1] == i))
                    return false;
                z = u->ops[u->ops[0] == i ? 1 : 0];
                if (z->op != Op::ZExt || z->block != b) return false;
                cm = z->ops[0];
            }
            if (cm->block != b || cm->op < Op::FEq || cm->op > Op::FGe || cm->ops[0]->ty != Ty::F64) return false;
            counts_.push_back({i, u, z, cm});
        }
        for (const Sum& k : sums_)
            if (used_outside_block(k.phi) || (k.add != k.upd && used_outside_block(k.add))) return false;
        for (const Count& k : counts_)
            if (used_outside_block(k.phi) || used_outside_block(k.z) || used_outside_block(k.cmp)) return false;
        for (Inst* i : b->insts)
            for (Inst* o : i->ops) {
                for (const Sum& k : sums_)
                    if ((o == k.phi && i != k.add) || (o == k.add && i != k.upd && k.add != k.upd)
                        || (o == k.upd && i != k.phi))
                        return false;
                for (const Count& k : counts_)
                    if ((o == k.phi && i != k.upd && i != k.z) || (o == k.z && i != k.upd)
                        || (o == k.cmp && i != k.z && i != k.upd) || (o == k.upd && i != k.phi))
                        return false;
            }
        return true;
    }

    void set_lanes(bool f32) {
        f32_ = f32;
        shift_ = f32 ? 2 : 3;
        vt_ = f32 ? (wide_ || zmm_ ? Ty::V256 : Ty::V128) : zmm_ ? Ty::V512 : wide_ ? Ty::V256 : Ty::V2F64;
        lanes_ = (f32 ? 4 : 2) * (zmm_ ? (f32 ? 2 : 4) : wide_ ? 2 : 1);
        steps_ = lanes_ * unroll_;
    }

    static Inst* abs_source(Inst* i, bool f32, Inst* pieces[5]) {
        int n = 0;
        if (f32) {
            if (i->op != Op::FExt || i->ty != Ty::F64) return nullptr;
            i = i->ops[0];
            pieces[n++] = i;
        }
        Ty ft = f32 ? Ty::F32 : Ty::F64, it = f32 ? Ty::I32 : Ty::I64;
        if (i->op != Op::Bitcast || i->ty != ft || i->ops[0]->op != Op::And || i->ops[0]->ty != it) return nullptr;
        Inst* a = i->ops[0];
        Inst* x = a->ops[0];
        Inst* m = a->ops[1];
        if (x->op == Op::Const) std::swap(x, m);
        if (m->op != Op::Const || m->imm != (f32 ? INT32_MAX : INT64_MAX) || x->op != Op::Bitcast || x->ty != it
            || x->ops[0]->ty != ft)
            return nullptr;
        pieces[n++] = a;
        pieces[n++] = x;
        x = x->ops[0];
        if (f32) {
            if (x->op != Op::FTrunc || x->ops[0]->ty != Ty::F64) return nullptr;
            pieces[n++] = x;
            x = x->ops[0];
        }
        pieces[n] = nullptr;
        return x;
    }

    bool match(Block* b, CountedLoop& c) {
        clear_offsets();
        bool ok = match_offsets(b, c);
        if (!ok) undo_offsets(b);
        return ok;
    }
    bool match_offsets(Block* b, CountedLoop& c) {
        if (!counted_loop(b, c)) return false;
        refused_ = counter_refusal;
        Inst* t = b->terminator();
        Inst* cmp = c.cmp;
        unsigned_ = cmp->op == Op::Ult;
        walk_ = cmp->op == Op::Ne;
        if (c.next->ty != Ty::I64 || (walk_ ? c.step != 4 && c.step != 8 : c.step != 1)) return false;
        if (c.bound->ty != Ty::I64 || tiny_trip(c.start, c.bound)) return false;
        bool floats = false, f32 = false;
        for (Inst* i : b->insts)
            if ((i->op == Op::Load || i->op == Op::Store) && (i->mem == Ty::F32 || i->mem == Ty::F64)) {
                floats = true, f32 = i->mem == Ty::F32;
                break;
            }
        if (!arms_.arm && floats) offset_addresses(b, c);
        stores_.clear();
        uni_loads_.clear(), uni_bases_.clear();
        InstMap<u8> vec(f_), local(f_);
        for (Inst* i : b->insts) local[i] = 1;
        unroll_ = unroll;
        bool carried = false, rmw = false;
        for (Inst* i : b->insts) {
            carried |= i->op == Op::Phi && i != c.iv;
            if (i->op == Op::Store)
                for (Inst* l : b->insts) rmw |= l->op == Op::Load && l->ops[0] == i->ops[0];
        }
        if (rmw && !carried) unroll_ = 1;
        set_lanes(f32);
        bool short_trip = c.start->is_const() && c.bound->is_const() && const_span(c.start, c.bound) < steps_;
        if (short_trip && unroll_ > 1) unroll_ = 1, set_lanes(f32);
        if (short_trip && const_span(c.start, c.bound) < steps_) return false;
        if (walk_ && c.next->ops[1]->imm != 1 << shift_) return false;
        rev_ = false;
        if (!walk_)
            for (Inst* i : b->insts)
                if ((i->op == Op::Load || i->op == Op::Store) && decompose(i->ops[0], c.iv, b).rev) {
                    rev_ = true;
                    break;
                }
        refused_ = "a value carried across iterations (float lanes take match counts and in-order sums: not reordered)";
        if (!match_counts(b, c) || (rev_ && (!sums_.empty() || arms_.arm))) return false;
        refused_ = "an operation or access without a float lane form (accesses: a[i] of the lane type)";
        Ty mem = f32 ? Ty::F32 : Ty::F64;
        auto indexed = [&](Inst* a, Inst** base) { return address(a, c.iv, b, base); };
        InstMap<u8> rounded_to_float(f_);
        InstMap<u8> int32_lane(f_);
        InstMap<u8> abs_piece(f_), uses(f_);
        bool any_abs = false;
        for (Inst* i : b->insts) {
            Inst* ps[5];
            if (abs_source(i, f32, ps)) {
                for (Inst** p = ps; *p; ++p) abs_piece[(*p)->id] = 1;
                any_abs = true;
            }
        }
        if (any_abs) {
            for (Inst* i : b->insts)
                for (Inst* o : i->ops)
                    if (o->id < i32(uses.size()) && uses[o] < 2) ++uses[o];
            for (Inst* i : b->insts)
                if (abs_piece[i] && uses[i] != 1) return false;
        }
        if constexpr (!target_has_x86_vector_ops)
            if (rev_ || any_abs || arms_.arm || !counts_.empty() || !sums_.empty()) return false;
        auto vec_or_invariant = [&](Inst* v) {
            return vec[v] || ((!local[v] || is_uni(v)) && v->ty == Ty::F64 && (!f32 || is_float_exact(v)));
        };
        for (Inst* i : b->insts) {
            if (i == c.iv || i == c.next || i == cmp || i == t || arm_of(i) == 4) continue;
            refused_at_ = i;
            if constexpr (!target_has_x86_vector_ops)
                if ((i->op != Op::Shl && i->op != Op::Add && i->op != Op::Sub && !(f32 && i->op == Op::FRound32)
                     && !target_vector_op(i->op, f32 ? Ty::V128 : Ty::V2F64, mem))
                    || (i->op == Op::Load && (i->ty != Ty::F64 || i->mem != mem))
                    || (i->op == Op::Store && i->mem != mem))
                    return false;
            if (count_part(i)) {
                if (i->op >= Op::FEq && i->op <= Op::FGe
                    && (!vec_or_invariant(i->ops[0]) || !vec_or_invariant(i->ops[1])
                        || (!vec[i->ops[0]] && !vec[i->ops[1]])))
                    return false;
                continue;
            }
            if (sum_part(i)) continue;
            Inst* base;
            if (any_abs) {
                if (abs_piece[i]) continue;
                Inst* ps[5];
                if (Inst* x = abs_source(i, f32, ps)) {
                    if (!vec[x] || !(wide_ || zmm_)) return false;
                    vec[i] = 1;
                    continue;
                }
            }
            if (is_fcompare(i->op)) {
                if ((i != arms_.cond && i != arms_.cond2) || i->ops[0]->ty != Ty::F64 || !vec_or_invariant(i->ops[0])
                    || !vec_or_invariant(i->ops[1]) || (!vec[i->ops[0]] && !vec[i->ops[1]]))
                    return false;
                continue;
            }
            switch (i->op) {
                case Op::Phi:
                    refused_ = "a value carried across iterations (float lanes take no other reduction: not reordered)";
                    return false;
                case Op::Shl:
                    if (walk_ || i->ops[0] != c.iv || !i->ops[1]->is_const()
                        || (i->ops[1]->imm != shift_ && !(i->ops[1]->imm == 2 && half_ok())))
                        return false;
                    continue;
                case Op::Add:
                    if (!indexed(i, &base) && !half_address(i, c.iv, b, &base)) return false;
                    continue;
                case Op::Sub:
                    if (!rev_ || !indexed(i, &base)) return false;
                    continue;
                case Op::Select:
                    if (!arms_.arm || i->ty != Ty::F64 || i->ops[0] != (arms_.both ? arms_.both : arms_.cond)
                        || !vec_or_invariant(i->ops[1])
                        || !vec_or_invariant(i->ops[2]))
                        return false;
                    vec[i] = 1;
                    continue;
                case Op::SIToF:
                    if (!f32 && i->ty == Ty::F64 && int32_lane[i->ops[0]]) {
                        vec[i] = 1;
                        continue;
                    }
                    if (!f32 || (i->ty != Ty::F64 && i->ty != Ty::F32) || !int32_lane[i->ops[0]]) return false;
                    rounded_to_float[i] = 1;
                    continue;
                case Op::FToSI:
                    if ((!f32 && !half_ok()) || i->ty != Ty::I32 || !vec[i->ops[0]]) return false;
                    int32_lane[i] = 1;
                    continue;
                case Op::FExt:
                    if (!f32 || !(i->ops[0]->op == Op::FFma ? vec[i->ops[0]]
                                  : i->ops[0]->op == Op::SIToF && rounded_to_float[i->ops[0]]))
                        return false;
                    vec[i] = 1;
                    continue;
                case Op::FTrunc:
                    if (!f32 || !(vec[i->ops[0]] || !local[i->ops[0]])) return false;
                    vec[i] = 1;
                    continue;
                case Op::FFma:
                    if (i->ty != (f32 ? Ty::F32 : Ty::F64) || !(vt_ == Ty::V512 || (vt_ == Ty::V256 && fma_)))
                        return false;
                    for (Inst* o : i->ops)
                        if (!vec[o] && (local[o] || o->ty != i->ty)) return false;
                    vec[i] = 1;
                    continue;
                case Op::Load:
                    if (f32 && i->ty == Ty::I32 && i->mem == Ty::I32 && !arm_of(i) && indexed(i->ops[0], &base)) {
                        int32_lane[i] = 1;
                        continue;
                    }
                    if (i->ty == Ty::I32 && i->mem == Ty::I32 && !arm_of(i) && half_address(i->ops[0], c.iv, b, &base)) {
                        for (Inst* st : b->insts)
                            if (Inst* sb; st->op == Op::Store && indexed(st->ops[0], &sb) && sb == base) return false;
                        int32_lane[i] = 1;
                        continue;
                    }
                    if (i->ty == Ty::F64 && i->mem == mem && !local[i->ops[0]] && !arm_of(i) && !walk_ && !rev_) {
                        uni_loads_.push_back(i);
                        add_once(uni_bases_, base_offset(i->ops[0]).base);
                        if (uni_bases_.size() > max_uni_bases) return false;
                        continue;
                    }
                    if (i->ty != Ty::F64 || i->mem != mem || !indexed(i->ops[0], &base))
                        return false;
                    vec[i] = 1;
                    continue;
                case Op::Store:
                    if (f32 && i->mem == Ty::I32 && int32_lane[i->ops[1]] && !arm_of(i) && indexed(i->ops[0], &base)) {
                        stores_.push_back(i);
                        continue;
                    }
                    if (!f32 && i->mem == Ty::I32 && int32_lane[i->ops[1]] && !arm_of(i)
                        && half_address(i->ops[0], c.iv, b, &base)) {
                        stores_.push_back(i);
                        continue;
                    }
                    if (i->mem != mem || !indexed(i->ops[0], &base) || !vec_or_invariant(i->ops[1])
                        || (i->ops[1]->ty != Ty::F64 && !(f32 && vec[i->ops[1]])))
                        return false;
                    stores_.push_back(i);
                    continue;
                case Op::FSqrt:
                    if (i->ty != Ty::F64 || !vec_or_invariant(i->ops[0])) return false;
                    if (f32) {
                        rounded_to_float[i] = 1;
                        continue;
                    }
                    vec[i] = 1;
                    continue;
                case Op::FNeg:
                    if (!(wide_ || zmm_) || i->ty != Ty::F64 || !vec[i->ops[0]]) return false;
                    vec[i] = 1;
                    continue;
                case Op::FAdd:
                case Op::FSub:
                case Op::FMul:
                case Op::FDiv:
                case Op::FMin:
                case Op::FMax:
                    if (i->ty != Ty::F64 || !vec_or_invariant(i->ops[0]) || !vec_or_invariant(i->ops[1])) return false;
                    if (f32 && i->op != Op::FMin && i->op != Op::FMax) {
                        rounded_to_float[i] = 1;
                        continue;
                    }
                    vec[i] = 1;
                    continue;
                case Op::FRound32:
                    if (!f32 || !(rounded_to_float[i->ops[0]] || vec[i->ops[0]])) return false;
                    vec[i] = 1;
                    continue;
                default: return false;
            }
        }
        refused_ = "a sum of a value without lanes or of plain loads";
        for (const Sum& k : sums_)
            if (!vec[k.x] || k.x->op == Op::Load) return false;
        refused_ = "nothing stored, counted or summed", refused_at_ = nullptr;
        if (stores_.empty() && counts_.empty() && sums_.empty()) return false;
        refused_ = "a float operation's unrounded value or a mask used where lanes cannot take it";
        for (Inst* i : b->insts)
            for (usize k = 0; k < i->ops.size(); ++k)
                if ((rounded_to_float[i->ops[k]] && i->op != Op::FRound32 && i->op != Op::FExt)
                    || (arm_of(i) != 4
                        && ((i->ops[k] == arms_.cond && (i->op != Op::Select || k != 0)) || i->ops[k] == arms_.cond2)))
                    return false;
        refused_ = live_out_refusal;
        for (Block* x : f_.blocks) {
            if (x == b) continue;
            for (Inst* i : x->insts)
                for (Inst* o : i->ops) {
                    bool upd = false;
                    for (const Count& k : counts_) upd |= o == k.upd;
                    for (const Sum& k : sums_) upd |= o == k.upd;
                    if (o->id < i32(local.size()) && local[o] && !upd) return false;
                }
        }
        refused_ = "its counter used as a value, not only in addresses";
        Inst* base;
        for (Inst* i : b->insts)
            for (Inst* o : i->ops)
                if (o == c.iv && i != c.next
                    && !(walk_ ? ((i->op == Op::Load || (i->op == Op::Store && i->ops[1] != o)) && i->ops[0] == o)
                                   || (i->op == Op::Add && indexed(i, &base))
                               : i->op == Op::Shl))
                    return false;
        return true;
    }

    bool half_ok() const { return !f32_ && !walk_ && !rev_ && !zmm_ && wide_; }
    bool half_address(Inst* a, Inst* iv, Block* body, Inst** base) const {
        IndexAddr d = decompose(a, iv, body);
        return half_ok() && d.take(d.fwd(2), base);
    }
    bool address(Inst* a, Inst* iv, Block* body, Inst** base) {
        IndexAddr d = decompose(a, iv, body);
        if (!walk_) return d.take(rev_ ? d.rev && d.shift == shift_ : d.fwd(shift_), base);
        *base = a == iv ? ib_.entry_const(Ty::I64, 0) : walk_offset(a, iv, body);
        return *base != nullptr;
    }

    Inst* vec(Block* at, Op op, InitList<Inst*> ops) {
        Inst* x = ib_.before_terminator(at).make(op, vt_, ops);
        if (vt_ != Ty::V2F64) x->mem = f32_ ? Ty::F32 : Ty::F64;
        return x;
    }

    void transform(const CountedLoop& c) {
        Block* b = c.body;
        auto [g, v, m, gb, vb, mb] = VectorFrame(f_);
        enter_guard(c, g);
        Inst* trip = gb.make(Op::Sub, Ty::I64, {c.bound, c.start});
        Inst* ok;
        if (walk_) {
            ok = guard_walk_trip(f_, g, trip, i64{1} << shift_, steps_);
        } else {
            ok = guard_trip_wrap(
                f_, g, gb.make(Op::Sge, Ty::I32, {trip, ib_.entry_const(Ty::I64, steps_)}), c.bound, c.start
            );
        }
        if (unsigned_) ok = and_nonnegative(f_, g, ok, c);
        Vec<Inst*> bases, store_bases, half_bases, half_store_bases;
        auto is_half = [&](const Inst* i) { return !f32_ && i->op == Op::Load && i->ty == Ty::I32; };
        auto is_half_store = [&](const Inst* i) { return !f32_ && i->op == Op::Store && i->mem == Ty::I32; };
        for (Inst* i : b->insts) {
            if ((i->op != Op::Load && i->op != Op::Store) || is_uni(i)) continue;
            Inst* base = nullptr;
            if (is_half(i) || is_half_store(i)) {
                half_address(i->ops[0], c.iv, b, &base);
                add_once(is_half(i) ? half_bases : half_store_bases, base);
                continue;
            }
            address(i->ops[0], c.iv, b, &base);
            add_once(bases, base);
            if (i->op == Op::Store) add_once(store_bases, base);
        }
        SpanPairs pairs;
        for (Inst* s : store_bases) {
            for (Inst* x : bases) {
                if (x == s || (!walk_ && distinct_objects(f_, x, s))) continue;
                bool ahead = !walk_ && !rev_ && !arms_.arm && loads_ahead(b, x, s, [&](const Inst* i) -> const Inst* {
                    Inst* base = nullptr;
                    if (is_half(i) || is_half_store(i)) return nullptr;
                    address(i->ops[0], c.iv, b, &base);
                    return base;
                });
                if (Inst* d = pairs.check(f_, g, x, s, steps_ << shift_, ahead))
                    ok = gb.make(Op::And, Ty::I32, {ok, d});
            }
            for (Inst* x : half_bases)
                ok = and_disjoint(f_, g, ok, x, 4, s, 8, c);
        }
        for (Inst* s : half_store_bases) {
            for (Inst* x : bases)
                ok = and_disjoint(f_, g, ok, x, 8, s, 4, c);
            for (Inst* x : half_bases)
                if (x != s) ok = and_disjoint(f_, g, ok, x, 4, s, 4, c);
            for (Inst* x : half_store_bases)
                if (x != s) ok = and_disjoint(f_, g, ok, x, 4, s, 4, c);
        }
        for (Inst* ub : uni_bases_) {
            i64 lo = INT64_MAX, hi = INT64_MIN;
            for (Inst* l : uni_loads_)
                if (auto [lb, off] = base_offset(l->ops[0]); lb == ub)
                    lo = std::min(lo, off), hi = max(hi, off + i64(ty_size(l->mem)));
            Inst *p = nullptr, *end = nullptr;
            auto check = [&](Inst* sb, i64 size) {
                if (distinct_objects(f_, ub, sb)) return;
                if (!p) {
                    p = gb.make(Op::Add, Ty::I64, {ub, ib_.entry_const(Ty::I64, lo)});
                    end = gb.make(Op::Add, Ty::I64, {ub, ib_.entry_const(Ty::I64, hi)});
                }
                Inst* ss = ib_.entry_const(Ty::I64, size);
                auto at = [&](Inst* j) { return gb.make(Op::Add, Ty::I64, {sb, gb.make(Op::Mul, Ty::I64, {j, ss})}); };
                Inst* ap = ranges_apart(
                    gb, [&] { return p; }, [&] { return end; }, [&] { return at(c.start); }, [&] { return at(c.bound); }
                );
                ok = gb.make(Op::And, Ty::I32, {ok, ap});
            };
            for (Inst* s : store_bases) check(s, i64{1} << shift_);
            for (Inst* s : half_store_bases) check(s, 4);
        }
        gb.end(ok, v, b);
        Inst* jv = ib_.at_end(v).make(Op::Phi, Ty::I64);
        v->preds = {g, v};
        Vec<Vec<Inst*>> cacc(counts_.size());
        Inst* zero = counts_.empty() ? nullptr : gb.make(Op::Splat, Ty::V256, {ib_.entry_const(Ty::I64, 0)});
        if (zero) zero->mem = Ty::I64;
        for (usize k = 0; k < counts_.size(); ++k)
            for (int u = 0; u < unroll_; ++u) {
                Inst* p = ib_.at_end(v).make(Op::Phi, Ty::V256, {zero});
                p->mem = Ty::I64;
                cacc[k].push_back(p);
            }
        Vec<Inst*> sacc, scur;
        for (const Sum& k : sums_) sacc.push_back(ib_.at_end(v).make(Op::Phi, Ty::F64, {k.phi->ops[c.pre_idx]}));
        scur = sacc;
        ValueMap splats;
        auto vec_of = [&](Inst* x) -> Inst* {
            if (Inst* sp = splats.find(x)) return sp;
            Inst* s = x;
            if (is_uni(x)) {
                s = gb.make(Op::Load, x->ty, {x->ops[0]});
                s->mem = x->mem, s->tbaa = x->tbaa;
            }
            if (f32_ && x->op == Op::FConst) {
                s = IRBuilder(f_).at_index(f_.blocks[0], 0).make(Op::FConst, Ty::F32);
                s->fimm = x->fimm;
            } else if (f32_ && x->ty != Ty::F32) {
                s = gb.make(Op::FTrunc, Ty::F32, {s});
            }
            Inst* sp = vec(g, Op::Splat, {s});
            splats.set(x, sp);
            return sp;
        };
        Inst* off = walk_ ? nullptr : vb.make(Op::Shl, Ty::I64, {jv, ib_.entry_const(Ty::I64, shift_)});
        Inst* neg_zero = nullptr;
        auto negative_zero = [&] {
            if (!neg_zero) {
                neg_zero = IRBuilder(f_).at_index(f_.blocks[0], 0).make(Op::FConst, Ty::F64);
                neg_zero->fimm = -0.0;
            }
            return neg_zero;
        };
        Inst* int32_offset = nullptr;
        for (int u = 0; u < unroll_; ++u) {
            auto addr_of = [&](Inst* a) {
                Inst* base = nullptr;
                address(a, c.iv, b, &base);
                if (rev_) {
                    Inst* p = vb.make(Op::Sub, Ty::I64, {base, off});
                    return vb.make(Op::Add, Ty::I64, {p, ib_.entry_const(Ty::I64, -(((lanes_ * (u + 1)) - 1) << shift_))});
                }
                Inst* p = walk_ && base->is_const(0) ? jv : vb.make(Op::Add, Ty::I64, {base, walk_ ? jv : off});
                return u ? vb.make(Op::Add, Ty::I64, {p, ib_.entry_const(Ty::I64, (lanes_ * u) << shift_)}) : p;
            };
            ValueMap copy;
            auto get = [&](Inst* x) -> Inst* { Inst* l = copy.find(x); return l ? l : vec_of(x); };
            auto put = [&](Inst* x, Inst* n) { copy.set(x, n); };
            constexpr i64 ymm3 = vop_l256 | vop_d256 | vop_x256 | vop_y256;
            auto cmp_mask = [&](Inst* cd, bool negated) {
                Inst* mk = vec(v, Op::VOp, {get(cd->ops[0]), get(cd->ops[1])});
                mk->imm = 0xC2 | (f32_ ? 3 << vop_prefix_shift : 0) | vop_has_imm
                    | cmppd_pred(cd->op, negated) << vop_imm_shift | ymm3;
                return mk;
            };
            Inst* arm_masks[3] = {nullptr, nullptr, nullptr};
            auto arm_mask = [&](int side) {
                Inst*& mk = arm_masks[side - 1];
                if (!mk && arms_.both) {
                    mk = vec(v, Op::VOp, {cmp_mask(arms_.cond, side == 2), cmp_mask(arms_.cond2, side == 2)});
                    bool all = (arms_.both->op == Op::And) != (side == 2);
                    mk->imm = (all ? 0x54 : 0x56) | (f32_ ? 3 << vop_prefix_shift : 0) | ymm3;
                }
                if (!mk) mk = cmp_mask(arms_.cond, side == 2);
                return mk;
            };
            for (Inst* i : b->insts) {
                bool arm_mem = (i->op == Op::Load || i->op == Op::Store) && arm_of(i);
                if (arms_.arm && (i == arms_.cond || i == arms_.cond2 || arm_of(i) == 4 || i->op == Op::Select || arm_mem)) {
                    if (i == arms_.cond || i == arms_.cond2 || arm_of(i) == 4) continue;
                    Inst* a = i->op == Op::Select ? nullptr : addr_of(i->ops[0]);
                    if (i->op == Op::Select) {
                        Inst* x = get(i->ops[2]);
                        Inst* y = get(i->ops[1]);
                        Inst* bl = vec(v, Op::VOp, {x, y, arm_mask(1)});
                        bl->imm = (f32_ ? 0x4A : 0x4B) | 2 << vop_map_shift | vop_is4 | ymm3;
                        put(i, bl);
                    } else if (i->op == Op::Load) {
                        Inst* l = vb.make(Op::VMem, vt_, {a, arm_mask(arm_of(i))});
                        l->imm = x86_vop_maskmov(true, !f32_);
                        put(i, l);
                    } else {
                        Inst* mk = arm_mask(arm_of(i));
                        Inst* st = vb.make(Op::VMem, Ty::None, {a, mk, get(i->ops[1])});
                        st->imm = x86_vop_maskmov(true, !f32_);
                    }
                    continue;
                }
                if (is_half(i) || is_half_store(i)) {
                    Inst* base = nullptr;
                    half_address(i->ops[0], c.iv, b, &base);
                    if (!int32_offset) int32_offset = vb.make(Op::Shl, Ty::I64, {jv, ib_.entry_const(Ty::I64, 2)});
                    Inst* p = vb.make(Op::Add, Ty::I64, {base, int32_offset});
                    if (u) p = vb.make(Op::Add, Ty::I64, {p, ib_.entry_const(Ty::I64, (lanes_ * u) << 2)});
                    if (is_half_store(i)) {
                        vb.store(Ty::V128, p, get(i->ops[1]));
                        continue;
                    }
                    Inst* src = vb.load(Ty::V128, Ty::V128, p);
                    put(i, src);
                } else if (i->op == Op::SIToF) {
                    Inst* cv = vec(v, Op::VOp, {get(i->ops[0])});
                    cv->imm = 0xE6 | 2 << vop_prefix_shift | vop_unary | vop_l256 | vop_d256;
                    put(i, cv);
                } else if (i->op == Op::Load && !is_uni(i) && (i->ty == Ty::F64 || i->ty == Ty::I32)) {
                    Inst* l = vb.load(vt_, vt_, addr_of(i->ops[0]));
                    put(i, l);
                } else if ((i->op == Op::FRound32 || i->op == Op::FExt) && i->ops[0]->op == Op::SIToF) {
                    Inst* cv = vec(v, Op::VOp, {get(i->ops[0]->ops[0])});
                    cv->imm = 0x5B | 3 << vop_prefix_shift | vop_unary | (vt_ == Ty::V256 ? ymm3 : 0);
                    put(i, cv);
                } else if (i->op == Op::FToSI && !f32_) {
                    Inst* cv = vb.make(Op::VOp, Ty::V128, {get(i->ops[0])});
                    cv->mem = Ty::I32;
                    cv->imm = 0xE6 | vop_unary | vop_l256 | vop_x256;
                    put(i, cv);
                } else if (i->op == Op::FToSI) {
                    Inst* cv = vec(v, Op::VOp, {get(i->ops[0])});
                    cv->imm = 0x5B | 2 << vop_prefix_shift | vop_unary | (vt_ == Ty::V256 ? ymm3 : 0);
                    put(i, cv);
                } else if (i->op == Op::FRound32) {
                    Inst* x = i->ops[0];
                    if (x->op == Op::FSqrt) put(i, vec(v, Op::FSqrt, {get(x->ops[0])}));
                    else if (x->ops.size() == 2 && x->block == b && x->op != Op::FMin && x->op != Op::FMax)
                        put(i, vec(v, x->op, {get(x->ops[0]), get(x->ops[1])}));
                    else put(i, get(x));
                } else if (f32_
                           && (i->op == Op::FAdd || i->op == Op::FSub || i->op == Op::FMul || i->op == Op::FDiv)) {
                    continue;
                } else if (i->op == Op::FAdd || i->op == Op::FSub || i->op == Op::FMul || i->op == Op::FDiv
                           || i->op == Op::FMin || i->op == Op::FMax) {
                    Inst* a = get(i->ops[0]);
                    Inst* bb = get(i->ops[1]);
                    put(i, vec(v, i->op, {a, bb}));
                } else if (i->op == Op::FFma && vt_ == Ty::V512) {
                    Inst* x = vec(v, Op::VOp, {get(i->ops[2]), get(i->ops[0]), get(i->ops[1])});
                    x->imm = 0xB8 | 1 << vop_map_shift | vop_dst_src | vop_w | vop_evex | vop_l512 | vop_d512
                        | vop_x512 | vop_y512;
                    put(i, x);
                } else if (i->op == Op::FFma) {
                    Inst* x = vec(v, Op::VOp, {get(i->ops[0]), get(i->ops[1]), get(i->ops[2])});
                    x->imm = 0xA8 | 1 << vop_map_shift | vop_dst_src | vop_vex | ymm3 | (f32_ ? 0 : vop_w);
                    put(i, x);
                } else if (i->op == Op::FTrunc || (i->op == Op::FExt && i->ops[0]->op == Op::FFma)) {
                    put(i, get(i->ops[0]));
                } else if (i->op == Op::FSqrt && !f32_) {
                    put(i, vec(v, Op::FSqrt, {get(i->ops[0])}));
                } else if (Inst* ps[5]; (i->op == Op::Bitcast || i->op == Op::FExt) && abs_source(i, f32_, ps)) {
                    Inst* x = vec(v, Op::VOp, {vec_of(negative_zero()), get(abs_source(i, f32_, ps))});
                    x->imm = vt_ == Ty::V512
                        ? 0xDF | vop_w | vop_evex | vop_l512 | vop_d512 | vop_x512 | vop_y512
                        : 0x55 | (f32_ ? 3 << vop_prefix_shift : 0) | vop_l256 | vop_d256 | vop_x256 | vop_y256;
                    put(i, x);
                } else if (i->op == Op::FNeg) {
                    Inst* nz = negative_zero();
                    Inst* x = vec(v, Op::VOp, {get(i->ops[0]), vec_of(nz)});
                    x->imm = vt_ == Ty::V512
                        ? 0xEF | vop_w | vop_evex | vop_l512 | vop_d512 | vop_x512 | vop_y512
                        : 0x57 | (f32_ ? 3 << vop_prefix_shift : 0) | vop_l256 | vop_d256 | vop_x256 | vop_y256;
                    put(i, x);
                } else if (i->op == Op::Store) {
                    Inst* val = get(i->ops[1]);
                    vb.store(vt_, addr_of(i->ops[0]), val);
                }
            }
            for (usize k = 0; k < counts_.size(); ++k) {
                Inst* acc = cacc[k][u];
                Inst* sub = vb.make(Op::VOp, Ty::V256, {acc, cmp_mask(counts_[k].cmp, false)});
                sub->imm = 0xFB | ymm3;
                add_operand(acc, sub);
            }
            for (usize k = 0; k < sums_.size(); ++k) {
                Inst* x = get(sums_[k].x);
                Inst* halves[2] = {x, nullptr};
                if (vt_ == Ty::V256) {
                    halves[1] = vb.make(Op::VOp, Ty::V128, {x});
                    halves[1]->imm = x86_vop_high128;
                }
                for (Inst* h : halves) {
                    if (!h) continue;
                    int n = f32_ ? 4 : 2;
                    Inst* l[4];
                    for (int j = n; j-- > 0;) {
                        Inst* e = h;
                        if (j) {
                            e = vb.make(Op::VOp, Ty::V128, {h, h});
                            e->imm = x86_vop_shufps(f32_ ? j : 0xE);
                        }
                        l[j] = vb.make(Op::VToInt, f32_ ? Ty::F32 : Ty::F64, {e});
                        l[j]->imm = i64(f32_ ? VToIntKind::LowF32 : VToIntKind::LowF64);
                    }
                    for (int j = 0; j < n; ++j) {
                        scur[k] = vb.make(Op::FAdd, Ty::F64, {scur[k], f32_ ? vb.make(Op::FExt, Ty::F64, {l[j]}) : l[j]});
                        if (f32_) scur[k] = vb.make(Op::FRound32, Ty::F64, {scur[k]});
                    }
                }
            }
        }
        for (usize k = 0; k < sums_.size(); ++k) add_operand(sacc[k], scur[k]);
        Inst* jv2 = vector_latch(f_, c, g, v, m, jv, walk_ ? steps_ << shift_ : steps_, c.bound, steps_ - 1, walk_);
        Vec<Inst*> upd, folded;
        if (!counts_.empty()) {
            for (usize k = 0; k < counts_.size(); ++k) {
                Inst* sum = cacc[k][0]->ops[1];
                for (int u = 1; u < unroll_; ++u) {
                    sum = mb.make(Op::VOp, Ty::V256, {sum, cacc[k][u]->ops[1]});
                    sum->imm = 0xD4 | vop_l256 | vop_d256 | vop_x256 | vop_y256;
                }
                Inst* r = mb.make(Op::Add, Ty::I64, {counts_[k].phi->ops[c.pre_idx], sum_i64_lanes(f_, m, sum)});
                upd.push_back(counts_[k].upd);
                folded.push_back(r);
            }
        }
        for (usize k = 0; k < sums_.size(); ++k) upd.push_back(sums_[k].upd), folded.push_back(scur[k]);
        continue_scalar(f_, c, g, m, jv2, walk_ ? Op::Ne : Op::Slt, c.bound);
        for (usize k = 0; k < counts_.size(); ++k) add_operand(counts_[k].phi, folded[k]);
        for (usize k = 0; k < sums_.size(); ++k) add_operand(sums_[k].phi, scur[k]);
        join_exit(f_, c, m, upd, folded);
    }
};

static int abs_sign_of(const Inst* x, const Inst* d, Vec<const Inst*>& parts) {
    auto zsub = [&](const Inst* y, const Inst* p, const Inst* q) {
        return y->op == Op::Sub && y->ty == Ty::I64 && y->ops[0]->op == Op::ZExt && y->ops[1]->op == Op::ZExt
            && y->ops[0]->ops[0] == p && y->ops[1]->ops[0] == q;
    };
    auto neg = [&](const Inst* n, const Inst* v) {
        return (n->op == Op::Neg && n->ops[0] == v)
            || (n->op == Op::Sub && n->ops[0]->is_const(0) && n->ops[1] == v);
    };
    if (x == d) return 1;
    if (neg(x, d)) return parts.push_back(x), -1;
    if (x->ty != Ty::I64 || d->ops.size() != 2) return 0;
    const Inst* a = d->ops[0];
    const Inst* b = d->ops[1];
    if (zsub(x, a, b) || zsub(x, b, a)) {
        parts.insert(parts.end(), {x, x->ops[0], x->ops[1]});
        return zsub(x, a, b) ? 1 : -1;
    }
    if (x->op == Op::SExt) {
        parts.push_back(x);
        if (int k = abs_sign_of(x->ops[0], d, parts); k && x->ops[0]->ty == Ty::I32) return k;
    }
    return 0;
}
static bool is_abs(const Inst* w, const Inst* d, Vec<const Inst*>& parts) {
    if (w->op != Op::Select) return false;
    const Inst* c = w->ops[0];
    int st = abs_sign_of(w->ops[1], d, parts), sf = abs_sign_of(w->ops[2], d, parts);
    bool t_neg = st < 0 && sf > 0, f_neg = st > 0 && sf < 0;
    if ((!t_neg && !f_neg) || c->ops.size() != 2 || c->ops[0] != d || !c->ops[1]->is_const()) return false;
    if (c->op < Op::Slt || c->op > Op::Sge) return false;
    for (i64 x = -2; x <= 2; ++x) {
        i64 v = eval_compare(c->op, x, c->ops[1]->imm, true) == t_neg ? -x : x;
        if (v != (x < 0 ? -x : x)) return false;
    }
    return true;
}

class IntVectorizer : public LoopDriver<IntVectorizer> {
    static constexpr const char* facts_name = "integer lanes";
    friend LoopDriver<IntVectorizer>;

   public:
    IntVectorizer(Function& f, bool wide, bool size = false)
        : f_(f), vector_bytes_(wide ? 32 : 16), vt_(wide ? Ty::V256 : Ty::V128), size_(size) {}

   private:
    struct Reduction {
        Inst* phi;
        Inst* upd;
        Inst* val;
        Op op;
        bool count;
        bool when_true = true;
        int minmax = 0;
        Inst* cmp = nullptr;
        Inst* zext = nullptr;
        Inst* wide = nullptr;
        Inst* cond = nullptr;
        Inst* inner = nullptr;
        Inst* ext = nullptr;
    };
    Function& f_;
    IRBuilder ib_{f_};
    i64 vector_bytes_;
    Ty vt_;
    bool size_;
    bool walk_ = false;
    bool live_out_ = false;
    int walk_load_shift_ = 0;
    bool rev_ = false;
    bool mix_ = false;
    Inst* rkey_of(const Inst* base) const {
        for (auto [rb, k] : rkey_)
            if (rb == base) return k;
        return nullptr;
    }
    bool is_radr(const Inst* i) const { return usize(i->id) < radr_.size() && radr_[i->id]; }
    bool word_ = false;
    bool dword_ = false;
    Vec<const Inst*> tri_;
    static constexpr i64 tri_room = 3;
   public:
    bool run_tri_block(Block* b, const Vec<const Inst*>& tri) {
        tri_ = tri;
        bool ok = run_block(b);
        tri_.clear();
        return ok;
    }
   private:
    bool is_tri(const Inst* i) const { return contains(tri_, i); }
    static Inst* tri_base(Inst* a, const Inst* iv, const Block* b) {
        if (a->op != Op::Add || a->ty != Ty::I64) return nullptr;
        for (int s = 0; s < 2; ++s) {
            Inst* m = a->ops[1 - s];
            if (m->op == Op::Mul && m->ops[0] == iv && m->ops[1]->is_const(3)
                && a->ops[s]->block != b)
                return a->ops[s];
        }
        return nullptr;
    }
    Vec<u8> mask_;
    Vec<u8> radr_;
    Vec<Pair<Inst*, Inst*>> rkey_;
    Pair<Block*, Inst*> rev_perm_{};
    Vec<i32> wlo_, whi_;
    bool is_mask(const Inst* i) const { return usize(i->id) < mask_.size() && mask_[i->id]; }
    static bool inverse_mask(Op o) {
        return o == Op::Sge || o == Op::Sle || o == Op::Ne || o == Op::Uge || o == Op::Ule;
    }
    Vec<u8> bool_value_;
    bool is_bval(const Inst* i) const { return usize(i->id) < bool_value_.size() && bool_value_[i->id]; }
    Vec<u8> uniform_load_;
    bool is_uni(const Inst* i) const { return usize(i->id) < uniform_load_.size() && uniform_load_[i->id]; }
    Ty lane_ = Ty::None;
    Ty vty_ = Ty::None;
    bool narrow_ = false;
    bool fits16(const Inst* x, bool nonneg) const {
        if (x->is_const()) return x->imm >= (nonneg ? 0 : -32768) && x->imm <= 32767;
        if (usize(x->id) >= wlo_.size() || wlo_[x->id] > whi_[x->id]) return false;
        return wlo_[x->id] >= (nonneg ? 0 : -32768) && whi_[x->id] <= 32767;
    }
    bool in_range(const Inst* x, i64 lo, i64 hi) const {
        if (x->is_const()) return x->imm >= lo && x->imm <= hi;
        return usize(x->id) < wlo_.size() && wlo_[x->id] <= whi_[x->id] && wlo_[x->id] >= lo
            && whi_[x->id] <= hi;
    }
    int word_shift(const Inst* i) const {
        if ((i->op != Op::Shr && i->op != Op::Sar) || lane_ != Ty::I16 || word_ || !i->ops[1]->is_const()) return 0;
        i64 k = i->ops[1]->imm;
        const Inst* x = i->ops[0];
        if (k >= 0 && k <= 15 && in_range(x, 0, 65535)) return 1;
        if (k >= 0 && k <= 15 && in_range(x, -32768, 32767)) return 2;
        if (x->op != Op::Mul || k < 16 || k > 31) return 0;
        if (in_range(x->ops[0], 0, 65535) && in_range(x->ops[1], 0, 65535) && (i->op == Op::Shr || k == 16)) return 3;
        if (in_range(x->ops[0], -32768, 32767) && in_range(x->ops[1], -32768, 32767) && (i->op == Op::Sar || k == 16))
            return 4;
        return 0;
    }
    bool is_byte(const Inst* x) const {
        if (x->is_const()) return x->imm >= 0 && x->imm <= 255;
        return !is_mask(x) && usize(x->id) < wlo_.size() && wlo_[x->id] <= whi_[x->id] && wlo_[x->id] >= 0
            && whi_[x->id] <= 255;
    }
    void word_ranges(Block* b) {
        usize n = usize(f_.next_id);
        wlo_.assign(n, 1);
        whi_.assign(n, 0);
        constexpr i64 lim = 1 << 24;
        auto rng = [&](const Inst* x, i64& lo, i64& hi) {
            if (x->is_const()) return lo = hi = x->imm, true;
            if (usize(x->id) >= n || wlo_[x->id] > whi_[x->id]) return false;
            lo = wlo_[x->id], hi = whi_[x->id];
            return true;
        };
        for (Inst* i : b->insts) {
            if (i->ty != Ty::I32) continue;
            i64 lo = 0, hi = -1, a0, a1, b0, b1;
            bool ra = !i->ops.empty() && rng(i->ops[0], a0, a1), rb = i->ops.size() > 1 && rng(i->ops[1], b0, b1);
            switch (i->op) {
                case Op::Load:
                    if (i->mem == Ty::I8) lo = i->mem_signed ? -128 : 0, hi = i->mem_signed ? 127 : 255;
                    if (i->mem == Ty::I16) lo = i->mem_signed ? -32768 : 0, hi = i->mem_signed ? 32767 : 65535;
                    break;
                case Op::ZExt8: lo = 0, hi = 255; break;
                case Op::SExt8: lo = -128, hi = 127; break;
                case Op::ZExt16: lo = 0, hi = 65535; break;
                case Op::SExt16: lo = -32768, hi = 32767; break;
                case Op::Add: if (ra && rb) lo = a0 + b0, hi = a1 + b1; break;
                case Op::Sub: if (ra && rb) lo = a0 - b1, hi = a1 - b0; break;
                case Op::Neg: if (ra) lo = -a1, hi = -a0; break;
                case Op::Mul:
                    if (ra && rb) {
                        i64 p[4] = {a0 * b0, a0 * b1, a1 * b0, a1 * b1};
                        lo = *std::min_element(p, p + 4), hi = *std::max_element(p, p + 4);
                    }
                    break;
                case Op::Select: {
                    i64 c0, c1;
                    if (rng(i->ops[1], a0, a1) && rng(i->ops[2], c0, c1)) lo = std::min(a0, c0), hi = max(a1, c1);
                    break;
                }
                case Op::Eq: case Op::Ne: case Op::Slt: case Op::Sle: case Op::Sgt: case Op::Sge:
                case Op::Ult: case Op::Ule: case Op::Ugt: case Op::Uge: lo = 0, hi = 1; break;
                case Op::Shr:
                case Op::Sar:
                    if (ra && rb && (a0 >= 0 || i->op == Op::Sar) && b0 == b1 && b0 >= 0 && b0 < 31)
                        lo = a0 >> b0, hi = a1 >> b0;
                    break;
                case Op::And:
                    if (rb && b0 == b1 && b0 >= 0) lo = 0, hi = b0;
                    else if (ra && rb && a0 >= 0 && b0 >= 0) lo = 0, hi = std::min(a1, b1);
                    break;
                default: break;
            }
            if (lo <= hi && lo > -lim && hi < lim) wlo_[i->id] = i32(lo), whi_[i->id] = i32(hi);
        }
    }
    bool word_mask_uses(const Inst* i, Block* b, int depth) const {
        if (depth == 0) return false;
        for (Block* x : f_.blocks)
            for (Inst* u : x->insts)
                for (usize k = 0; k < u->ops.size(); ++k) {
                    if (u->ops[k] != i) continue;
                    if (x != b) return false;
                    if (u->op == Op::Select && k == 0) continue;
                    if ((u->op == Op::And || u->op == Op::Or) && word_mask_like(u->ops[1 - k], b, depth - 1)
                        && word_mask_uses(u, b, depth - 1))
                        continue;
                    return false;
                }
        return true;
    }
    bool word_mask_like(const Inst* x, Block* b, int depth) const {
        if (x->block != b || depth == 0) return false;
        if (x->op >= Op::Eq && x->op <= Op::Sge) return true;
        return (x->op == Op::And || x->op == Op::Or) && word_mask_like(x->ops[0], b, depth - 1)
            && word_mask_like(x->ops[1], b, depth - 1);
    }
    bool unsigned_ = false;
    int shift_ = 0;
    struct Induction {
        Inst* val;
        i64 k;
    };
    Vec<Induction> inds_;
    Vec<u8> is_ind_;
    bool is_ind(const Inst* i) const { return usize(i->id) < is_ind_.size() && is_ind_[i->id]; }
    Inst* lane_steps(Block* at, i64 k) {
        u8 bytes[32] = {};
        usize sz = ty_size(lane_);
        for (i64 l = 0; l < vector_bytes_ / i64(sz); ++l) {
            auto x = i64(u64(l) * u64(k));
            std::memcpy(bytes + usize(l) * sz, &x, sz);
        }
        return local_vconst(f_, at, bytes, usize(vector_bytes_), vt_, lane_);
    }
    Vec<Reduction> reds_;

    static int shift_of(Ty mem) { return mem == Ty::I8 ? 0 : mem == Ty::I16 ? 1 : mem == Ty::I32 ? 2 : 3; }
    bool is_lane_address(Inst* a, Inst* iv, Block* body, Inst** base, int shift = -1) const {
        if (shift < 0) shift = shift_;
        if (walk_) {
            *base = a == iv ? IRBuilder(f_).entry_const(Ty::I64, 0) : walk_offset(a, iv, body);
            return *base && shift == walk_load_shift_;
        }
        IndexAddr d = decompose(a, iv, body);
        if (rev_) return d.take(d.rev && d.shift == shift, base);
        return d.take(d.fwd(shift) || (mix_ && d.key && d.shift == shift && shift == shift_ && shift >= 2), base);
    }

    bool narrowing_store(const Inst* i) const {
        return i->op == Op::Store && (i->mem == Ty::I8 || i->mem == Ty::I16) && lane_ == Ty::I32 && vector_bytes_ == 32
            && !narrow_ && !word_ && !walk_ && !rev_ && !arms_.arm;
    }
    Vec<u8> sat_;
    static bool is_ubyte(const Inst* x) {
        return (x->op == Op::Load && x->mem == Ty::I8 && !x->mem_signed) || x->op == Op::ZExt8;
    }
    bool byte_average(const Inst* i, const Vec<u8>& vec) const {
        if (lane_ != Ty::I8 || (i->op != Op::Shr && i->op != Op::Sar) || !i->ops[1]->is_const(1))
            return false;
        const Inst* a = i->ops[0];
        return a->op == Op::Add && a->ty == Ty::I32 && is_ubyte(a->ops[0]) && is_ubyte(a->ops[1]) && vec[a->ops[0]->id]
            && vec[a->ops[1]->id];
    }
    i64 lane_max() const { return lane_ == Ty::I8 ? 255 : 65535; }
    bool lane_unsigned(const Inst* x) const { return narrow_ && in_range(x, 0, lane_max()); }
    int sat_op(const Inst* i, Inst** x, Inst** y) const {
        if (i->op != Op::Select) return 0;
        const Inst* c = i->ops[0];
        if (int m = narrow_ ? select_minmax(i) : 0; m == -1 || m == -2) {
            Inst* s = i->ops[1]->is_const(lane_max()) ? i->ops[2] : i->ops[2]->is_const(lane_max()) ? i->ops[1] : nullptr;
            if (!s || s->op != Op::Add || !lane_unsigned(s->ops[0]) || !lane_unsigned(s->ops[1])) return 0;
            *x = s->ops[0], *y = s->ops[1];
            return 2;
        }
        bool sg = c->op == Op::Sgt || c->op == Op::Sge, sl = c->op == Op::Slt || c->op == Op::Sle;
        bool ge = c->op == Op::Uge || c->op == Op::Ugt || sg, lt = c->op == Op::Ult || c->op == Op::Ule || sl;
        if (!ge && !lt) return 0;
        auto low = [&](const Inst* a) {
            bool e8 = a->op == Op::ZExt8 || a->op == Op::SExt8, e16 = a->op == Op::ZExt16 || a->op == Op::SExt16;
            return narrow_ && ((e8 && lane_ == Ty::I8) || (e16 && lane_ == Ty::I16)) ? a->ops[0] : a;
        };
        const Inst* d = low(ge ? i->ops[1] : i->ops[2]);
        const Inst* z = low(ge ? i->ops[2] : i->ops[1]);
        if (narrow_ && d->op == Op::Sub && z->op == Op::Sub && d->ops[0] == c->ops[0] && d->ops[1] == c->ops[1]
            && z->ops[0] == d->ops[1] && z->ops[1] == d->ops[0]) {
            *x = d->ops[0], *y = d->ops[1];
            if (lane_unsigned(*x) && lane_unsigned(*y)) return 3;
            i64 h = lane_max() / 2;
            return (sg || sl) && in_range(*x, -h - 1, h) && in_range(*y, -h - 1, h) && (lane_ == Ty::I16 || vector_bytes_ == 32)
                ? 4 : 0;
        }
        bool flip = d->is_const(0);
        if (flip) std::swap(d, z);
        if (!z->is_const(0) || d->op != Op::Sub || d->ops[0] != c->ops[flip] || d->ops[1] != c->ops[!flip]) return 0;
        *x = d->ops[0];
        *y = d->ops[1];
        return (sg || sl) && (!lane_unsigned(*x) || !lane_unsigned(*y)) ? 0 : 1;
    }
    static bool clean_u16(const Inst* x) {
        return (x->op == Op::Load && x->mem == Ty::I16 && !x->mem_signed) || x->op == Op::ZExt16;
    }

    static bool reversed_address(Inst* a, Inst* iv, Block* body, Inst** base, int shift) {
        IndexAddr d = decompose(a, iv, body);
        return d.take(d.rev && d.shift == shift, base);
    }

    bool rev_index_address(Inst* a, Inst* iv, Block* body, Inst** base, Inst** k, int shift) const {
        IndexAddr d = decompose(a, iv, body);
        if (!d.key || d.shift != shift || shift != shift_ || shift < 2) return false;
        if (k) *k = d.key;
        return d.take(true, base);
    }
    bool is_rev_access(Inst* a, Inst* iv, Block* body) const {
        Inst* base;
        return mix_ && rev_index_address(a, iv, body, &base, nullptr, shift_);
    }
    Inst* lane_reverse(Block* g, Block* v, Inst* x) {
        bool y = vt_ == Ty::V256, q = lane_ == Ty::I64;
        if (y && q) {
            Inst* r = vmake(v, Op::VOp, {x});
            r->imm = 0x00 | 2 << vop_map_shift | vop_w | vop_unary | vop_has_imm | 0x1B << vop_imm_shift | vop_l256
                | vop_d256 | vop_x256 | vop_vex;
            return r;
        }
        if (y) {
            if (rev_perm_.first != g) {
                u8 w[32];
                for (int l = 0; l < 32; ++l) w[l] = l % 4 ? 0 : u8(7 - l / 4);
                rev_perm_ = {g, local_vconst(f_, g, w, 32, Ty::V256, Ty::I32)};
            }
            Inst* r = vmake(v, Op::VOp, {rev_perm_.second, x});
            r->imm = 0x36 | 1 << vop_map_shift | vop_l256 | vop_d256 | vop_x256 | vop_y256;
            return r;
        }
        Inst* r = vmake(v, Op::VOp, {x});
        r->imm = 0x70 | vop_unary | vop_has_imm | i64{q ? 0x4E : 0x1B} << vop_imm_shift;
        return r;
    }
    bool match_mixed(Block* b, const CountedLoop& c) {
        mix_ = false;
        radr_.clear();
        rkey_.clear();
        if (walk_ || rev_ || arms_.arm || narrow_ || word_ || (lane_ != Ty::I32 && lane_ != Ty::I64)) return false;
        mix_ = true;
        usize n = usize(f_.next_id);
        radr_.assign(n, 0);
        Vec<Inst*> addrs;
        for (Inst* i : b->insts) {
            Inst *base, *k;
            if (i->op != Op::Load && i->op != Op::Store) continue;
            if (i->mem != lane_) return mix_ = false;
            if (!rev_index_address(i->ops[0], c.iv, b, &base, &k, shift_)) continue;
            for (auto [rb, rk] : rkey_)
                if (rb == base && rk != k) return mix_ = false;
            rkey_.push_back({base, k});
            Inst* sh = i->ops[0]->ops[0]->block == b ? i->ops[0]->ops[0] : i->ops[0]->ops[1];
            radr_[sh->id] = radr_[sh->ops[0]->id] = 1;
            addrs.push_back(i->ops[0]);
        }
        if (rkey_.empty()) return mix_ = false;
        for (Inst* u : insts_of(f_))
            for (Inst* o : u->ops)
                if (is_radr(o) && !is_radr(u) && !contains(addrs, u))
                    return mix_ = false;
        for (Inst* st : b->insts) {
            if (st->op != Op::Store) continue;
            Inst* sb;
            bool srev = rev_index_address(st->ops[0], c.iv, b, &sb, nullptr, shift_);
            if (!srev && !is_lane_address(st->ops[0], c.iv, b, &sb, shift_of(st->mem))) continue;
            for (Inst* o : b->insts) {
                if ((o->op != Op::Load && o->op != Op::Store) || o == st) continue;
                Inst* ob;
                bool orev = rev_index_address(o->ops[0], c.iv, b, &ob, nullptr, shift_);
                if (!orev && !is_lane_address(o->ops[0], c.iv, b, &ob, shift_of(o->mem))) continue;
                if (ob == sb && (srev || orev)) return mix_ = false;
            }
        }
        return true;
    }

    static Inst* ext_user(const Inst* ld, const Block* b) {
        if (ld->op != Op::Load || ld->ty != Ty::I32 || ty_size(ld->mem) > 4) return nullptr;
        Inst* e = nullptr;
        for (Inst* i : b->insts)
            for (Inst* o : i->ops)
                if (o == ld) {
                    if (e || (i->op != Op::SExt && i->op != Op::ZExt) || i->ty != Ty::I64) return nullptr;
                    e = i;
                }
        if (e && e->op == Op::ZExt && ty_size(ld->mem) < 4 && ld->mem_signed) return nullptr;
        return e;
    }
    struct Widened {
        Inst* wide_op;
        Inst* narrow_op;
        Op ext;
        Inst* next;
    };
    Vec<Widened> widened_;
    void undo_widened_and_offsets(Block* b) {
        undo_offsets(b);
        unwiden_compares(b);
        for (usize k = widened_.size(); k-- > 0;) {
            const Widened& w = widened_[k];
            b->erase_inst(w.wide_op->ops[0]);
            b->erase_inst(w.wide_op->ops[1]);
            w.wide_op->op = w.ext;
            set_operands(w.wide_op, {w.narrow_op});
            b->insert_at(b->index_of(w.next), w.narrow_op);
        }
        widened_.clear();
    }
    void widen_bitwise_of_loads(Block* b) {
        widened_.clear();
        auto only_use = [&](const Inst* d) {
            if (used_outside_block(d)) return false;
            return uses_in(b, d) == 1;
        };
        for (usize k = 0; k < b->insts.size(); ++k) {
            Inst* e = b->insts[k];
            if ((e->op != Op::SExt && e->op != Op::ZExt) || e->ty != Ty::I64) continue;
            Inst* x = e->ops[0];
            bool zext = e->op == Op::ZExt;
            if ((x->op == Op::And || x->op == Op::Or || x->op == Op::Xor || (x->op == Op::Shr && zext)) && x->block == b
                && x->ops[1]->is_const() && x->ops[0]->op == Op::Load && x->ops[0]->ty == Ty::I32
                && x->ops[0]->mem == Ty::I32 && x->ops[0]->block == b && only_use(x) && only_use(x->ops[0])) {
                i64 v = x->ops[1]->imm;
                Inst* e0 = f_.new_inst(e->op, Ty::I64);
                set_operands(e0, {x->ops[0]});
                widened_.push_back({e, x, e->op, b->insts[b->index_of(x) + 1]});
                e->op = x->op;
                set_operands(e, {e0, ib_.entry_const(Ty::I64, zext ? i64(u32(v)) : v)});
                b->replace_at(b->index_of(x), e0);
                continue;
            }
            if ((x->op != Op::And && x->op != Op::Or && x->op != Op::Xor) || x->ty != Ty::I32 || x->block != b) continue;
            Inst* l0 = x->ops[0];
            Inst* l1 = x->ops[1];
            bool ok = l0 != l1 && only_use(x);
            for (Inst* l : {l0, l1})
                ok = ok && l->op == Op::Load && l->ty == Ty::I32 && l->mem == Ty::I32 && l->block == b && only_use(l);
            if (!ok) continue;
            Inst* e0 = f_.new_inst(e->op, Ty::I64);
            Inst* e1 = f_.new_inst(e->op, Ty::I64);
            set_operands(e0, {l0});
            set_operands(e1, {l1});
            widened_.push_back({e, x, e->op, b->insts[b->index_of(x) + 1]});
            e->op = x->op;
            set_operands(e, {e0, e1});
            b->erase_inst(x);
            usize at = b->index_of(e);
            Inst* pair[] = {e0, e1};
            b->insert_range(at, pair, pair + 2);
            k = at + 2;
        }
    }
    struct WideCmp {
        Inst* cmp;
        Inst* ld;
        Inst* k;
    };
    Vec<WideCmp> wide_cmps_;
    Vec<Pair<Inst*, Inst*>> moved_exts_;
    void widen_compares_of_loads(Block* b) {
        wide_cmps_.clear();
        moved_exts_.clear();
        for (Inst* ld : b->insts) {
            if (ld->op != Op::Load || ld->ty != Ty::I32 || ld->mem != Ty::I32) continue;
            Inst* e = nullptr;
            usize ne = 0;
            Vec<Inst*> cmps;
            bool ok = true;
            for (Inst* u : b->insts)
                for (usize k = 0; k < u->ops.size(); ++k) {
                    if (u->ops[k] != ld) continue;
                    if ((u->op == Op::ZExt || u->op == Op::SExt) && u->ty == Ty::I64) e = u, ++ne;
                    else if (u->op >= Op::Eq && u->op <= Op::Uge && u->ops.size() == 2 && u->ops[1 - k]->is_const()
                             && u->ops[0] != u->ops[1])
                        cmps.push_back(u);
                    else ok = false;
                }
            if (!ok || ne != 1 || cmps.empty() || used_outside_block(ld)) continue;
            bool zext = e->op == Op::ZExt;
            for (Inst* c : cmps)
                ok = ok && (c->op <= Op::Ne || (zext ? c->op >= Op::Ult : c->op < Op::Ult));
            if (!ok) continue;
            moved_exts_.push_back({e, b->insts[b->index_of(e) + 1]});
            b->erase_inst(e);
            b->insert_at(b->index_of(ld) + 1, e);
            for (Inst* c : cmps) {
                usize kc = c->ops[0] == ld ? 1 : 0;
                Inst* k = c->ops[kc];
                i64 v = zext ? i64(u32(k->imm)) : i64(i32(k->imm));
                set_operand(c, 1 - kc, e);
                set_operand(c, kc, ib_.entry_const(Ty::I64, v));
                wide_cmps_.push_back({c, ld, k});
            }
        }
    }
    void unwiden_compares(Block* b) {
        for (usize k = moved_exts_.size(); k-- > 0;) {
            auto [e, next] = moved_exts_[k];
            b->erase_inst(e);
            b->insert_at(b->index_of(next), e);
        }
        moved_exts_.clear();
        for (const WideCmp& w : wide_cmps_) {
            usize kc = w.cmp->ops[1]->is_const() ? 1 : 0;
            set_operand(w.cmp, 1 - kc, w.ld);
            set_operand(w.cmp, kc, w.k);
        }
        wide_cmps_.clear();
    }
    static bool wide_mul(const Inst* m, const Block* b) {
        const Inst* x = m->ops[0];
        const Inst* y = m->ops[1];
        if (x->op != y->op || (x->op != Op::SExt && x->op != Op::ZExt)) return false;
        for (const Inst* e : {x, y})
            if (e->block != b || ty_size(e->ops[0]->mem) != 4 || ext_user(e->ops[0], b) != e) return false;
        return true;
    }
    static bool count_tree(const Inst* x, const Block* b, int depth) {
        if (x->block != b || depth == 0 || x->ty != Ty::I32) return false;
        if (x->op >= Op::Eq && x->op <= Op::Uge) return x->ops[0]->ty == Ty::I32 || x->ops[0]->ty == Ty::I64;
        return (x->op == Op::And || x->op == Op::Or) && count_tree(x->ops[0], b, depth - 1)
            && count_tree(x->ops[1], b, depth - 1);
    }
    Vec<u8> cnt_;
    bool in_count(const Inst* i) const { return usize(i->id) < cnt_.size() && cnt_[i->id]; }
    void mark_count(const Inst* x) {
        cnt_[x->id] = 1;
        if (x->op == Op::And || x->op == Op::Or) mark_count(x->ops[0]), mark_count(x->ops[1]);
    }
    static bool ext_signed(const Inst* ld, const Inst* e) {
        return e && ty_size(ld->mem) == 4 ? e->op == Op::SExt : ld->mem_signed;
    }

    bool is_element_address(Inst* a, Inst* iv, Block* body, Inst** base) const {
        for (int s = shift_; s >= 0; --s)
            if (is_lane_address(a, iv, body, base, s)) return true;
        return false;
    }

    bool match(Block* b, CountedLoop& c) {
        word_ = false;
        if (!counted_loop(b, c)) return false;
        if (match_lanes(b, c)) return true;
        if (vector_bytes_ != 32 || arms_.arm) return false;
        bool bytes = false;
        for (Inst* i : b->insts)
            if (i->op == Op::Load || i->op == Op::Store) {
                if (i->mem != Ty::I8 || (i->op == Op::Load && i->ty != Ty::I32)) return false;
                bytes |= i->op == Op::Store;
            }
        if (!bytes) return false;
        Vec<Inst*> moved, body = b->insts;
        Vec<Pair<Inst*, OpList>> was;
        for (Inst* a : b->insts) {
            if (a->op != Op::Add || a->ty != Ty::I64) continue;
            for (int s = 0; s < 2; ++s) {
                Inst* x = a->ops[s];
                Inst* d = a->ops[1 - s];
                if (x->block == b || d->block != b || (d->op != Op::Sub && d->op != Op::Add) || d->ty != Ty::I64
                    || d->ops[0] != c.iv || d->ops[1]->block == b)
                    continue;
                was.push_back({a, a->ops});
                Inst* nb = ib_.before_terminator(c.pre).make(d->op, Ty::I64, {x, d->ops[1]});
                set_operands(a, {nb, c.iv});
                add_once(moved, d);
                break;
            }
        }
        uses_.invalidate();
        if (!moved.empty())
            b->erase_if([&](Inst* d) {
                return contains(moved, d) && d != c.next
                    && uses_.uses(f_, d) == 0;
            });
        word_ = true;
        word_ranges(b);
        if (match_lanes(b, c)) return true;
        word_ = false;
        dword_ = true;
        bool ok = match_lanes(b, c);
        dword_ = false;
        if (ok || was.empty()) return ok;
        for (auto& [a, ops] : was) c.pre->erase_inst(a->ops[0]), set_operands(a, ops);
        b->set_insts(body);
        uses_.invalidate();
        return false;
    }

    bool match_lanes(Block* b, CountedLoop& c) {
        widened_.clear();
        wide_cmps_.clear();
        moved_exts_.clear();
        clear_offsets();
        bool ok = match_lanes_widened(b, c);
        if (!ok) undo_widened_and_offsets(b);
        return ok;
    }
    bool match_lanes_widened(Block* b, CountedLoop& c) {
        mix_ = false;
        if (b->preds.size() != 2 || b->succs.size() != 2) return false;
        mask_.clear();
        bool_value_.clear();
        if (!counted_loop(b, c)) return false;
        refused_ = counter_refusal;
        Inst* t = b->terminator();
        Inst* cmp = c.cmp;
        unsigned_ = cmp->op == Op::Ult;
        walk_ = cmp->op == Op::Ne;
        const i64 wstep = c.step;
        if (c.next->ty != Ty::I64 || (walk_ ? wstep != 1 && wstep != 2 && wstep != 4 && wstep != 8 : wstep != 1))
            return false;
        if (c.bound->ty != Ty::I64 || tiny_trip(c.start, c.bound)) return false;
        if (!arms_.arm) {
            widen_bitwise_of_loads(b);
            widen_compares_of_loads(b);
            offset_addresses(b, c);
        }
        lane_ = Ty::None;
        for (Inst* i : b->insts)
            if ((i->op == Op::Load && (i->ty == Ty::I32 || i->ty == Ty::I64))
                || (i->op == Op::Store && i->mem != Ty::None)) {
                lane_ = i->mem;
                bool ext = i->op == Op::Load && ext_user(i, b);
                if (i->op == Op::Load && vector_bytes_ == 32 && (ty_size(i->mem) < ty_size(i->ty) || ext)) {
                    lane_ = ext ? Ty::I64 : i->ty;
                    for (Inst* st : b->insts)
                        if (st->op == Op::Store) {
                            if (!dword_) lane_ = st->mem;
                            break;
                        }
                }
                break;
            }
        bool counter_lanes = false;
        if (lane_ == Ty::None && !word_ && !walk_)
            for (Inst* i : b->insts)
                if ((i->op == Op::Trunc && i->ops[0] == c.iv && i->ty == Ty::I32)
                    || (i->op == Op::Phi && i != c.iv && i->ty == Ty::I32)) {
                    lane_ = Ty::I32, counter_lanes = true;
                    break;
                }
        if (word_) {
            if (lane_ != Ty::I8 || walk_) return false;
            lane_ = Ty::I16;
        }
        narrow_ = lane_ == Ty::I8 || lane_ == Ty::I16;
        if (narrow_ && !word_) word_ranges(b);
        rev_ = false;
        if (!walk_)
            for (Inst* i : b->insts) {
                Inst* rb;
                if ((i->op == Op::Load || i->op == Op::Store)
                    && reversed_address(i->ops[0], c.iv, b, &rb, shift_of(i->mem))) {
                    rev_ = true;
                    break;
                }
            }
        refused_ = "no integer lane type (32/64-bit accesses; 8/16-bit ones under AVX2, elementwise)";
        if (lane_ != Ty::I32 && lane_ != Ty::I64 && !narrow_) return false;
        bool reduces = false, stores = false, fills = false;
        for (Inst* i : b->insts) {
            reduces |= i->op == Op::Phi && i != c.iv, stores |= i->op == Op::Store;
            if (Inst* v = i->op == Op::Store ? i->ops[1] : nullptr; v && v->op == Op::Phi && v != c.iv && v->block == b) {
                Inst* u = v->ops[c.back_idx];
                fills |= u->op == Op::Add && (u->ops[0] == v) != (u->ops[1] == v) && u->ops[u->ops[0] == v ? 1 : 0]->is_const();
            }
        }
        if (walk_ && (wstep > i64(ty_size(lane_)) || (wstep > 4 && ((stores && !fills) || !reduces))))
            return false;
        vty_ = narrow_ ? Ty::I32 : lane_;
        shift_ = shift_of(lane_);
        walk_load_shift_ = walk_ ? std::countr_zero(u64(wstep)) : shift_;
        match_mixed(b, c);
        reds_.clear();
        inds_.clear();
        usize n = usize(f_.next_id);
        is_ind_.assign(n, 0);
        Vec<u8> vec(n, 0), local(n, 0), is_red_phi(n, 0), is_red_upd(n, 0);
        for (Inst* i : b->insts) local[i->id] = 1;
        refused_ = "a value carried across iterations that is not a reduction or induction it takes";
        for (Inst* i : b->insts) {
            if (i->op != Op::Phi || i == c.iv) continue;
            refused_at_ = i;
            if (narrow_) return false;
            Inst* u = i->ops[c.back_idx];
            if (u->block != b || u->ty != i->ty) return false;
            if (u->op == Op::Add && i->ty == vty_ && !rev_ && !arms_.arm && (u->ops[0] == i) != (u->ops[1] == i)
                && u->ops[u->ops[0] == i ? 1 : 0]->is_const()) {
                inds_.push_back({i, u->ops[u->ops[0] == i ? 1 : 0]->imm});
                is_ind_[i->id] = 1;
                vec[i->id] = 1;
                continue;
            }
            Reduction r{i, u, nullptr, u->op, false};
            if (u->op == Op::Select) {
                if (i->ty != lane_ || (lane_ != Ty::I32 && (lane_ != Ty::I64 || vector_bytes_ != 32))) return false;
                Inst* cm = u->ops[0];
                Inst* A = u->ops[1];
                Inst* B = u->ops[2];
                if (cm->block != b || cm->ops.size() != 2 || !((A == i) != (B == i))) return false;
                Inst* v = A == i ? B : A;
                if (v->block == b && (v->op == Op::Add || v->op == Op::Xor || v->op == Op::Or)
                    && ((v->ops[0] == i) != (v->ops[1] == i)) && cm->ops[0] != i && cm->ops[1] != i) {
                    if (lane_ != Ty::I32) return false;
                    if (uses_in(f_, v) != 1) return false;
                    r.op = v->op;
                    r.val = v->ops[0] == i ? v->ops[1] : v->ops[0];
                    r.cond = cm;
                    r.inner = v;
                    r.when_true = B == i;
                    reds_.push_back(r);
                    is_red_phi[i->id] = 1;
                    is_red_upd[u->id] = 1;
                    continue;
                }
                r.minmax = select_minmax(u);
                if (!r.minmax || ((r.minmax == 2 || r.minmax == -2) && vector_bytes_ != 32)) return false;
                r.cmp = cm;
                r.val = v;
                reds_.push_back(r);
                is_red_phi[i->id] = 1;
                is_red_upd[u->id] = 1;
                continue;
            }
            if ((u->op == Op::SExt8 || u->op == Op::ZExt8 || u->op == Op::SExt16 || u->op == Op::ZExt16)
                && i->ty == Ty::I32 && lane_ == Ty::I32) {
                Inst* x = u->ops[0];
                if (x->block != b || (x->op != Op::Add && x->op != Op::Xor && x->op != Op::Or && x->op != Op::And)
                    || (x->ops[0] == i) == (x->ops[1] == i))
                    return false;
                if (uses_in(f_, x) != 1) return false;
                r.op = x->op;
                r.val = x->ops[0] == i ? x->ops[1] : x->ops[0];
                r.inner = x;
                r.ext = u;
                reds_.push_back(r);
                is_red_phi[i->id] = 1;
                is_red_upd[u->id] = 1;
                continue;
            }
            if (u->op != Op::Add && u->op != Op::Sub && u->op != Op::Xor && u->op != Op::Or && u->op != Op::And)
                return false;
            if (u->ops[0] == i) r.val = u->ops[1];
            else if (u->ops[1] == i && u->op != Op::Sub) r.val = u->ops[0];
            else return false;
            if (r.val == i) return false;
            if (i->ty == Ty::I64 && (lane_ == Ty::I32 || (lane_ == Ty::I64 && vector_bytes_ == 32)) && u->op == Op::Add
                && r.val->op == Op::ZExt && r.val->block == b && count_tree(r.val->ops[0], b, 6)) {
                r.zext = r.val;
                r.val = r.val->ops[0];
            } else if (!(size_ && vector_bytes_ == 16) && i->ty == Ty::I64 && lane_ == Ty::I32 && !word_
                       && r.val->block == b && (u->op == Op::Add || u->op == Op::Sub)
                       && (r.val->op == Op::SExt || r.val->op == Op::ZExt)) {
                r.wide = r.val;
                r.val = r.val->ops[0];
            } else if (i->ty != lane_ || u->op == Op::Sub) {
                return false;
            }
            if (u->op == Op::Add && !r.wide && (lane_ == Ty::I32 || r.zext) && count_tree(r.val, b, 6)) r.count = true;
            if (r.zext && !r.count) return false;
            reds_.push_back(r);
            is_red_phi[i->id] = 1;
            is_red_upd[u->id] = 1;
        }
        uniform_load_.assign(n, 0);
        auto vec_or_invariant = [&](Inst* v) { return vec[v->id] || (!local[v->id] && v->ty == vty_) || is_uni(v); };
        sat_.assign(usize(f_.next_id), 0);
        for (Inst* i : b->insts) {
            Inst *x, *y;
            if (!sat_op(i, &x, &y)) continue;
            if (uses_in(f_, i->ops[0]) != 1) continue;
            sat_[i->id] = 1;
            sat_[i->ops[0]->id] = 2;
        }
        bool saw_mem = false;
        cnt_.assign(usize(f_.next_id), 0);
        bool any_count = false;
        for (const Reduction& r : reds_)
            if (r.count) mark_count(r.val), any_count = true;
        refused_ = "an operation or access without an integer lane form (accesses: a[i] of the lane type)";
        for (Inst* i : b->insts) {
            if (i == c.iv || i == c.next || i == cmp || i == t || is_red_phi[i->id] || is_ind_[i->id] || arm_of(i) == 4
                || sat_[i->id] == 2 || is_radr(i))
                continue;
            refused_at_ = i;
            Inst* base;
            if (is_red_upd[i->id] || in_count(i)) continue;
            bool is_reduction_part = false;
            for (const Reduction& r : reds_)
                is_reduction_part |= r.zext == i || r.wide == i || (r.minmax && r.cmp == i) || r.inner == i;
            if (is_reduction_part) continue;
            if (is_int_compare(i->op)) {
                bool counted = false;
                for (const Reduction& r : reds_) counted |= r.count && r.val == i;
                if (!counted && i->op >= Op::Ult && word_) return false;
                if (!counted && word_) {
                    if (i->ops[0]->ty != Ty::I32 || !vec_or_invariant(i->ops[0]) || !vec_or_invariant(i->ops[1])
                        || (!vec[i->ops[0]->id] && !vec[i->ops[1]->id]) || !fits16(i->ops[0], false)
                        || !fits16(i->ops[1], false) || !word_mask_uses(i, b, 4))
                        return false;
                    if (mask_.size() <= usize(i->id)) mask_.resize(usize(f_.next_id), 0);
                    mask_[i->id] = 1;
                    continue;
                }
                if (!counted) {
                    bool q = lane_ == Ty::I64 && vector_bytes_ == 32 && i->ops[0]->ty == Ty::I64;
                    if (narrow_ || (lane_ != Ty::I32 && !q) || (i->ops[0]->ty != Ty::I32 && !q) || !vec_or_invariant(i->ops[0])
                        || !vec_or_invariant(i->ops[1]) || (!vec[i->ops[0]->id] && !vec[i->ops[1]->id]))
                        return false;
                    bool as_mask = false, as_value = false;
                    for (Block* x : f_.blocks)
                        for (Inst* u : x->insts)
                            for (usize k = 0; k < u->ops.size(); ++k)
                                if (u->ops[k] == i) {
                                    if ((x == b && u->op == Op::Select && k == 0) || arm_of(u) == 4) as_mask = true;
                                    else if (x == b && !q && i->ty == vty_ && !arms_.arm) as_value = true;
                                    else return false;
                                }
                    if (as_mask && as_value) return false;
                    auto& set = as_value ? bool_value_ : mask_;
                    if (set.size() <= usize(i->id)) set.resize(usize(f_.next_id), 0);
                    set[i->id] = 1;
                    if (as_value) vec[i->id] = 1;
                    continue;
                }
                return false;
            }
            switch (i->op) {
                case Op::Trunc:
                    if (i->ops[0] != c.iv || i->ty != Ty::I32 || (lane_ != Ty::I32 && !narrow_) || word_ || walk_ || rev_
                        || arms_.arm)
                        return false;
                    inds_.push_back({i, 1});
                    is_ind_[i->id] = 1;
                    vec[i->id] = 1;
                    continue;
                case Op::Shl:
                    if (i->ops[0] == c.iv) {
                        if (walk_ || !i->ops[1]->is_const() || i->ops[1]->imm < 0 || i->ops[1]->imm > shift_) return false;
                        continue;
                    }
                    [[fallthrough]];
                case Op::Shr:
                case Op::Sar:
                    if (word_ && i->op != Op::Shl) {
                        if (!i->ops[1]->is_const() || i->ops[1]->imm < 0 || i->ops[1]->imm > 15 || !vec[i->ops[0]->id]
                            || !fits16(i->ops[0], i->op == Op::Shr))
                            return false;
                        vec[i->id] = 1;
                        continue;
                    }
                    if (narrow_ && word_shift(i) && vec[i->ops[0]->id]) {
                        vec[i->id] = 1;
                        continue;
                    }
                    if (narrow_ && byte_average(i, vec)) {
                        vec[i->id] = 1;
                        continue;
                    }
                    if (narrow_ && (i->op != Op::Shl || lane_ != Ty::I16 || !i->ops[1]->is_const())) return false;
                    if (i->ty != vty_ || !vec[i->ops[0]->id] || (i->op == Op::Sar && lane_ == Ty::I64)) return false;
                    if (i->ops[1]->is_const()
                            ? (i->ops[1]->imm < 0 || i->ops[1]->imm >= i64(ty_size(lane_)) * 8)
                            : local[i->ops[1]->id] != 0 && !lane_count(i, vec))
                        return false;
                    vec[i->id] = 1;
                    continue;
                case Op::Not:
                case Op::Neg:
                    if (i->ty != vty_ || !vec[i->ops[0]->id]) return false;
                    vec[i->id] = 1;
                    continue;
                case Op::SExt:
                case Op::ZExt:
                    if (lane_ != Ty::I64 || ext_user(i->ops[0], b) != i || !vec[i->ops[0]->id]) return false;
                    vec[i->id] = 1;
                    continue;
                case Op::SExt8:
                case Op::ZExt8:
                case Op::SExt16:
                case Op::ZExt16:
                    if (word_ && (i->op == Op::SExt8 || i->op == Op::ZExt8) && vec[i->ops[0]->id]) {
                        vec[i->id] = 1;
                        continue;
                    }
                    if (lane_ == Ty::I32 && !narrow_ && !word_ && i->ty == Ty::I32 && vec[i->ops[0]->id]) {
                        vec[i->id] = 1;
                        continue;
                    }
                    if (!narrow_ || !vec[i->ops[0]->id]
                        || ((i->op == Op::SExt8 || i->op == Op::ZExt8) && lane_ != Ty::I8))
                        return false;
                    vec[i->id] = 1;
                    continue;
                case Op::Mul:
                    if (!tri_.empty() && i->ty == Ty::I64 && i->ops[0] == c.iv && i->ops[1]->is_const()
                        && i->ops[1]->imm == 3)
                        continue;
                    if (lane_ == Ty::I64 && vector_bytes_ == 32 && i->ty == Ty::I64 && wide_mul(i, b)) {
                        vec[i->id] = 1;
                        continue;
                    }
                    if (lane_ != Ty::I16 && (lane_ != Ty::I32 || vector_bytes_ != 32) && (lane_ != Ty::I64 || vector_bytes_ != 32)
                        && !two_bit_mul(i))
                        return false;
                    [[fallthrough]];
                case Op::Add:
                    if (i->op == Op::Add && i->ty == Ty::I64
                        && (is_element_address(i, c.iv, b, &base) || (!tri_.empty() && tri_base(i, c.iv, b))))
                        continue;
                    [[fallthrough]];
                case Op::Sub:
                    if (rev_ && i->op == Op::Sub && i->ty == Ty::I64 && is_element_address(i, c.iv, b, &base)) continue;
                    [[fallthrough]];
                case Op::And:
                case Op::Or:
                case Op::Xor:
                    if (word_ && i->op != Op::Xor && is_mask(i->ops[0]) && is_mask(i->ops[1])) {
                        if (!word_mask_uses(i, b, 4)) return false;
                        mask_[i->id] = 1;
                        continue;
                    }
                    if (i->ty != vty_ || !vec_or_invariant(i->ops[0]) || !vec_or_invariant(i->ops[1])) return false;
                    if (!vec[i->ops[0]->id] && !vec[i->ops[1]->id]) return false;
                    vec[i->id] = 1;
                    continue;
                case Op::Select:
                    if (sat_[i->id]) {
                        Inst *x, *y;
                        int k = sat_op(i, &x, &y);
                        bool lanes = (k == 4 || (lane_unsigned(x) && lane_unsigned(y))) && (vec[x->id] || vec[y->id])
                            && (vec[x->id] || x->is_const()) && (vec[y->id] || y->is_const());
                        bool ok = lanes || k > 1 ? lanes
                            : lane_ == Ty::I16 ? vec[x->id] && !local[y->id] && y->ty == Ty::I32 && clean_u16(x)
                            : lane_ == Ty::I32 && vector_bytes_ == 32 && vec[x->id] && vec_or_invariant(y);
                        if (!ok || i->ty != vty_) return false;
                        vec[i->id] = 1;
                        continue;
                    }
                    if (i->ty != vty_ || !(is_mask(i->ops[0]) || (arms_.both && i->ops[0] == arms_.both))
                        || !vec_or_invariant(i->ops[1])
                        || !vec_or_invariant(i->ops[2]))
                        return false;
                    vec[i->id] = 1;
                    continue;
                case Op::Load:
                    if (is_tri(i)) {
                        if (lane_ != Ty::I32 || vector_bytes_ != 32 || narrow_ || walk_ || rev_ || mix_ || arms_.arm
                            || !tri_base(i->ops[0], c.iv, b))
                            return false;
                        vec[i->id] = 1;
                        saw_mem = true;
                        continue;
                    }
                    if (i->ops[0]->block != b && !arm_of(i) && i->mem == lane_ && i->ty == vty_ && !narrow_ && !walk_
                        && !rev_ && !mix_) {
                        uniform_load_[i->id] = 1;
                        continue;
                    }
                    if (arm_of(i) && (vector_bytes_ != 32 || (lane_ != Ty::I32 && lane_ != Ty::I64) || i->mem != lane_ || i->ty != lane_))
                        return false;
                    if (i->mem != lane_) {
                        int by = shift_ - shift_of(i->mem);
                        if ((narrow_ && !word_) || (walk_ && shift_of(i->mem) != walk_load_shift_) || rev_ || vector_bytes_ != 32 || (i->mem != Ty::I8 && i->mem != Ty::I16 && i->mem != Ty::I32)
                            || (by != 1 && by != 2 && (by != 3 || i->mem != Ty::I8)))
                            return false;
                    }
                    if ((i->ty != vty_ && !(lane_ == Ty::I64 && ext_user(i, b)))
                        || !is_lane_address(i->ops[0], c.iv, b, &base, shift_of(i->mem)))
                        return false;
                    vec[i->id] = 1;
                    saw_mem = true;
                    continue;
                case Op::Store:
                    if (narrowing_store(i) && is_lane_address(i->ops[0], c.iv, b, &base, shift_of(i->mem))
                        && vec[i->ops[1]->id]) {
                        saw_mem = true;
                        continue;
                    }
                    if ((word_ ? i->mem != Ty::I8 : i->mem != lane_)
                        || !is_lane_address(i->ops[0], c.iv, b, &base, shift_of(i->mem)) || !vec_or_invariant(i->ops[1]))
                        return false;
                    if (arm_of(i) && (vector_bytes_ != 32 || lane_ != Ty::I32)) return false;
                    saw_mem = true;
                    continue;
                default: return false;
            }
        }
        refused_ = "nothing stored or reduced, or a branch condition that is not a lane mask", refused_at_ = nullptr;
        if ((!saw_mem && !counter_lanes) || (arms_.arm && (!is_mask(arms_.cond) || (arms_.cond2 && !is_mask(arms_.cond2))))) return false;
        refused_ = "an access of another width at a store's base (the distance between them changes)";
        for (Inst* i : b->insts)
            if (i->op == Op::Store && narrowing_store(i)) {
                Inst *nb = nullptr, *ob = nullptr;
                is_lane_address(i->ops[0], c.iv, b, &nb, shift_of(i->mem));
                for (Inst* o : b->insts)
                    if ((o->op == Op::Load || o->op == Op::Store) && o->mem != i->mem
                        && is_lane_address(o->ops[0], c.iv, b, &ob, shift_of(o->mem)) && ob == nb)
                        return false;
            }
        for (Inst* i : b->insts)
            if (i->op == Op::Load && i->mem != lane_ && !word_) {
                Inst *lb = nullptr, *sb = nullptr;
                is_lane_address(i->ops[0], c.iv, b, &lb, shift_of(i->mem));
                for (Inst* st : b->insts)
                    if (st->op == Op::Store && is_lane_address(st->ops[0], c.iv, b, &sb) && sb == lb) return false;
            }
        auto count_tree_ok = [&](auto&& self, const Inst* x) -> bool {
            if (x->op == Op::And || x->op == Op::Or) return self(self, x->ops[0]) && self(self, x->ops[1]);
            Inst* a = x->ops[0];
            Inst* y = x->ops[1];
            return a->ty == vty_ && vec_or_invariant(a) && vec_or_invariant(y) && (vec[a->id] || vec[y->id]);
        };
        for (const Reduction& r : reds_)
            if (r.count ? narrow_ || !count_tree_ok(count_tree_ok, r.val) : !vec[r.val->id] || (r.cond && !is_mask(r.cond)))
                return false;
        refused_ = "a reduction's value used other than by its update";
        for (Inst* i : b->insts)
            for (Inst* o : i->ops) {
                bool mm_use = false;
                for (const Reduction& r : reds_)
                    if (r.minmax)
                        mm_use |=
                            (o == r.phi && i == r.cmp) || (o == r.cmp && i == r.upd) || (o == r.val && i == r.cmp);
                    else if (r.cond)
                        mm_use |= (o == r.phi && (i == r.inner || i == r.upd)) || (o == r.inner && i == r.upd);
                    else if (r.ext)
                        mm_use |= (o == r.phi && i == r.inner) || (o == r.inner && i == r.upd);
                if (mm_use) continue;
                if (is_red_phi[o->id] && !(is_red_upd[i->id] && i->ops[0] != i->ops[1])) return false;
                if (is_red_upd[o->id] && !is_red_phi[i->id]) return false;
                if (is_red_phi[o->id]) {
                    bool own = false;
                    for (const Reduction& r : reds_) own |= r.phi == o && r.upd == i;
                    if (!own) return false;
                }
                Inst* ab;
                if (o == c.iv && i != c.next
                    && (walk_ ? !((i->op == Op::Load || i->op == Op::Store) && i->ops[0] == o
                                  && (i->op == Op::Load || i->ops[1] != o))
                                  && !walk_offset(i, c.iv, b)
                              : !(i->op == Op::Shl && i->ops[0] == c.iv) && !(i->op == Op::Mul && !tri_.empty())
                                  && !is_lane_address(i, c.iv, b, &ab, 0)
                                  && !is_ind_[i->id] && !is_radr(i)))
                    return false;
            }
        for (const Reduction& r : reds_) {
            int uses = 0, zuses = 0;
            for (Inst* i : b->insts)
                for (Inst* o : i->ops) uses += o == r.val, zuses += o == (r.zext ? r.zext : r.wide);
            if (r.count && uses != 1) return false;
            if ((r.zext || r.wide) && zuses != 1) return false;
        }
        if (any_count) {
            InstMap<u8> used(f_);
            for (Inst* i : insts_of(f_))
                for (Inst* o : i->ops)
                    if (in_count(o) && used[o]++) return false;
        }
        live_out_ = false;
        bool red_out = false;
        refused_ = live_out_refusal;
        for (Block* x : f_.blocks) {
            if (x == b) continue;
            for (Inst* i : x->insts)
                for (Inst* o : i->ops)
                    if (usize(o->id) >= n) continue;
                    else if (is_red_upd[o->id]) red_out |= !(x == c.exit && i->op == Op::Phi);
                    else live_out_ |= local[o->id] != 0;
        }
        if (live_out_ && (arms_.arm || walk_)) return false;
        return live_out_ || !red_out || reds_.empty() || c.exit->preds.size() == 1;
    }

    bool lane_count(const Inst* i, const Vec<u8>& vec) const {
        const Inst* n = i->ops[1];
        i64 bits = i64(ty_size(lane_)) * 8;
        return vector_bytes_ == 32 && !narrow_ && !word_ && (lane_ == Ty::I32 || (lane_ == Ty::I64 && i->op != Op::Sar))
            && n->ty == vty_ && vec[n->id] && n->op == Op::And && n->ops[1]->is_const() && n->ops[1]->imm >= 0
            && n->ops[1]->imm < bits;
    }
    Inst* vmake(Block* at, Op op, InitList<Inst*> ops, Ty t = Ty::None) {
        Inst* x = ib_.before_terminator(at).make(op, t == Ty::None ? vt_ : t, ops);
        x->mem = lane_;
        return x;
    }
    Inst* qop(Block* at, i64 enc, Inst* x, Inst* y) {
        Inst* q = vmake(at, Op::VOp, {x, y});
        q->imm = enc | (vt_ == Ty::V256 ? vop_l256 | vop_d256 | vop_x256 | vop_y256 : 0);
        return q;
    }

    static int select_minmax(const Inst* i) {
        if (i->op != Op::Select) return 0;
        const Inst* c = i->ops[0];
        bool same = c->ops.size() == 2 && c->ops[0] == i->ops[1] && c->ops[1] == i->ops[2];
        bool swapped = c->ops.size() == 2 && c->ops[0] == i->ops[2] && c->ops[1] == i->ops[1];
        if (!same && !swapped) return 0;
        int d = 0;
        switch (c->op) {
            case Op::Sgt: case Op::Sge: d = 1; break;
            case Op::Slt: case Op::Sle: d = -1; break;
            case Op::Ugt: case Op::Uge: d = 2; break;
            case Op::Ult: case Op::Ule: d = -2; break;
            default: return 0;
        }
        return same ? d : -d;
    }
    Inst* sign64_ = nullptr;
    Inst* minmax(Block* at, int dir, Inst* a, Inst* x, Ty t = Ty::None) {
        bool l = (t == Ty::None ? vt_ : t) == Ty::V256;
        if (lane_ == Ty::I64) {
            auto ab = ib_.before_terminator(at);
            Inst *ca = a, *cx = x;
            if (dir == 2 || dir == -2) {
                ca = ab.make(Op::VOp, Ty::V256, {a, sign64_});
                cx = ab.make(Op::VOp, Ty::V256, {x, sign64_});
                ca->imm = cx->imm = 0xEF | vop_l256 | vop_d256 | vop_x256 | vop_y256;
            }
            Inst* mask = dir > 0 ? ab.make(Op::VOp, l ? Ty::V256 : Ty::V128, {cx, ca})
                                 : ab.make(Op::VOp, l ? Ty::V256 : Ty::V128, {ca, cx});
            mask->imm = x86_vop_pcmpgtq(l);
            Inst* r = ab.make(Op::VOp, l ? Ty::V256 : Ty::V128, {a, x, mask});
            r->imm = l ? x86_vop_pblendvb_ymm : x86_vop_pblendvb_xmm;
            return r;
        }
        if (vector_bytes_ == 32) {
            Inst* r = ib_.before_terminator(at).make(Op::VOp, l ? Ty::V256 : Ty::V128, {a, x});
            r->imm = dir == 2 || dir == -2 ? x86_vop_pmaxminud(dir > 0, l) : x86_vop_pmaxminsd(dir > 0, l);
            return r;
        }
        Inst* mask = dir > 0 ? vmake(at, Op::Sgt, {x, a}, t) : vmake(at, Op::Sgt, {a, x}, t);
        return vmake(at, Op::Xor, {a, vmake(at, Op::And, {vmake(at, Op::Xor, {a, x}, t), mask}, t)}, t);
    }

    bool two_bit_mul(const Inst* i) const {
        return !size_ && i->op == Op::Mul && lane_ == Ty::I32 && i->ty == Ty::I32 && !word_ && !narrow_
            && i->ops[1]->is_const() && i->ops[1]->imm > 0 && i->ops[1]->imm <= INT32_MAX
            && std::popcount(u64(i->ops[1]->imm)) <= 2;
    }

    void transform(const CountedLoop& c) {
        Block* b = c.body;
        auto [g, v, m, gb, vb, mb] = VectorFrame(f_);
        const i64 lanes = vector_bytes_ / i64(ty_size(lane_));
        bool unsigned_i64_minmax = false;
        for (const Reduction& r : reds_) unsigned_i64_minmax |= lane_ == Ty::I64 && (r.minmax == 2 || r.minmax == -2);
        sign64_ = unsigned_i64_minmax ? vmake(g, Op::Splat, {ib_.entry_const(Ty::I64, INT64_MIN)}) : nullptr;
        bool long_chain = false;
        for (const Reduction& r : reds_) long_chain |= r.minmax && lane_ == Ty::I64;
        bool reduce_only = !reds_.empty() && vector_bytes_ == 32;
        for (Inst* i : b->insts) reduce_only &= i->op != Op::Store;
        bool known = c.start->is_const() && c.bound->is_const();
        bool rest = known && const_span(c.start, c.bound) % (unroll * lanes) >= lanes;
        int copies = (vector_bytes_ == 16 && !(rest && reds_.empty() && !word_)) || long_chain || reduce_only
                || (known && const_span(c.start, c.bound) >= 8 * lanes && !rest)
            ? unroll
            : 1;
        usize narrow = ty_size(lane_);
        for (Inst* i : b->insts)
            if (i->op == Op::Load && !is_uni(i)) narrow = std::min(narrow, usize(ty_size(i->mem)));
        if (reduce_only && !long_chain && narrow * 4 <= ty_size(lane_) && c.start->is_const() && c.bound->is_const()
            && const_span(c.start, c.bound) >= 32 * lanes && const_span(c.start, c.bound) % (4 * lanes) < lanes)
            copies = 4;
        const i64 step = lanes * copies;
        Vec<Inst*> bases, store_bases;
        Vec<Pair<Inst*, Ty>> widened;
        Vec<Inst*> tri_bases;
        for (Inst* i : b->insts) {
            if ((i->op != Op::Load && i->op != Op::Store) || is_uni(i)) continue;
            Inst* base;
            if (is_tri(i)) base = tri_base(i->ops[0], c.iv, b), tri_bases.push_back(base);
            else is_lane_address(i->ops[0], c.iv, b, &base, shift_of(i->mem));
            if (i->op == Op::Load && i->mem != lane_ && !word_) widened.push_back({base, i->mem});
            add_once(bases, base);
            if (i->op == Op::Store) add_once(store_bases, base);
        }
        bool overlap_checks = false;
        for (Inst* s : store_bases) {
            for (Inst* x : bases) overlap_checks |= x != s && (walk_ || !distinct_objects(f_, x, s));
            for (Inst* i : b->insts) overlap_checks |= is_uni(i) && !distinct_objects(f_, i->ops[0], s);
        }
        Block* tg = overlap_checks ? f_.new_block() : g;
        auto tgb = ib_.before_terminator(tg);
        enter_guard(c, tg);
        Inst* trip = tgb.make(Op::Sub, Ty::I64, {c.bound, c.start});
        Inst* ok;
        const i64 esize = i64(ty_size(lane_));
        const i64 walk_elem_size = i64{1} << walk_load_shift_;
        if (walk_) {
            ok = guard_walk_trip(f_, tg, trip, walk_elem_size, step, &trip);
        } else {
            ok = guard_trip_wrap(
                f_, tg, tgb.make(live_out_ ? Op::Sgt : Op::Sge, Ty::I32, {trip, ib_.entry_const(Ty::I64, step + (tri_.empty() ? 0 : tri_room))}),
                c.bound, c.start
            );
        }
        if (unsigned_) ok = and_nonnegative(f_, tg, ok, c);
        bool count32_in_64 = false;
        for (const Reduction& r : reds_) count32_in_64 |= r.zext != nullptr && lane_ == Ty::I32;
        if (count32_in_64)
            ok = tgb.make(
                Op::And, Ty::I32, {ok, tgb.make(Op::Slt, Ty::I32, {trip, ib_.entry_const(Ty::I64, 1LL << 33)})}
            );
        if (tg != g) {
            tgb.end(ok, g, b);
            g->preds = {tg};
            ok = nullptr;
        }
        const i64 span = step * (word_ ? 1 : i64(ty_size(lane_)));
        SpanPairs pairs;
        auto narrowing_store_size = [&](Inst* bs) -> u32 {
            for (Inst* i : b->insts)
                if (Inst* nb;
                    narrowing_store(i) && is_lane_address(i->ops[0], c.iv, b, &nb, shift_of(i->mem)) && nb == bs)
                    return ty_size(i->mem);
            return 0;
        };
        auto pair_check = [&](Inst* x, Inst* s) -> Inst* {
            if (x == s || (!walk_ && distinct_objects(f_, x, s))) return nullptr;
            u32 ns = narrowing_store_size(s), ss = ns ? ns : ty_size(lane_);
            if (contains(tri_bases, x))
                return disjoint(f_, g, x, 3, s, ss, c);
            if (u32 nx = narrowing_store_size(x); ns || nx) {
                u32 xs = nx ? nx : ty_size(lane_);
                for (auto [w, mem] : widened)
                    if (w == x) xs = ty_size(mem);
                return disjoint(f_, g, x, xs, s, ss, c);
            }
            Inst* ap = nullptr;
            for (auto [w, mem] : widened)
                if (w == x) {
                    Inst* d = disjoint(f_, g, x, ty_size(mem), s, ty_size(lane_), c);
                    ap = ap ? gb.make(Op::And, Ty::I32, {ap, d}) : d;
                }
            if (mix_ && (rkey_of(x) || rkey_of(s))) {
                auto range = [&](Inst* bs, Inst** lo, Inst** hi) {
                    auto at = [&](Inst* j) {
                        return gb.make(Op::Add, Ty::I64, {bs, gb.make(Op::Mul, Ty::I64, {j, ib_.entry_const(Ty::I64, esize)})});
                    };
                    if (Inst* k = rkey_of(bs)) {
                        Inst* k1 = gb.make(Op::Add, Ty::I64, {k, ib_.entry_const(Ty::I64, 1)});
                        *lo = at(gb.make(Op::Sub, Ty::I64, {k1, c.bound}));
                        *hi = at(gb.make(Op::Sub, Ty::I64, {k1, c.start}));
                    } else {
                        *lo = at(c.start);
                        *hi = at(c.bound);
                    }
                };
                Inst *xl, *xh, *sl, *sh;
                range(x, &xl, &xh);
                range(s, &sl, &sh);
                ap = ranges_apart(
                    gb, [&] { return xl; }, [&] { return xh; }, [&] { return sl; }, [&] { return sh; }
                );
            }
            if (ap) return ap;
            bool ahead = !walk_ && !mix_ && !arms_.arm && loads_ahead(b, x, s, [&](const Inst* i) {
                Inst* base = nullptr;
                int sh = shift_of(i->mem);
                if (reversed_address(i->ops[0], c.iv, b, &base, sh)) return static_cast<const Inst*>(nullptr);
                base = nullptr;
                is_lane_address(i->ops[0], c.iv, b, &base, sh);
                return static_cast<const Inst*>(base);
            });
            return pairs.check(f_, g, x, s, span, ahead);
        };
        for (Inst* s : store_bases)
            for (Inst* x : bases)
                if (Inst* ap = pair_check(x, s)) ok = ok ? gb.make(Op::And, Ty::I32, {ok, ap}) : ap;
        for (Inst* s : store_bases)
            for (Inst* i : b->insts) {
                if (!is_uni(i) || distinct_objects(f_, i->ops[0], s)) continue;
                const u32 ns = narrowing_store_size(s);
                const i64 store_size = ns ? ns : esize;
                auto at = [&](Inst* j) {
                    return gb.make(Op::Add, Ty::I64, {s, gb.make(Op::Mul, Ty::I64, {j, ib_.entry_const(Ty::I64, store_size)})});
                };
                Inst* p = i->ops[0];
                Inst* end = gb.make(Op::Add, Ty::I64, {p, ib_.entry_const(Ty::I64, esize)});
                Inst* ap = ranges_apart(
                    gb, [&] { return p; }, [&] { return end; }, [&] { return at(c.start); }, [&] { return at(c.bound); }
                );
                ok = ok ? gb.make(Op::And, Ty::I32, {ok, ap}) : ap;
            }
        Vec<Pair<Inst*, Inst*>> kbases;
        for (auto [rb, k] : rkey_)
            kbases.push_back({rb, gb.make(Op::Add, Ty::I64, {rb, gb.make(Op::Shl, Ty::I64, {k, ib_.entry_const(Ty::I64, shift_)})})});
        gb.end(ok, v, b);
        Inst* jv = ib_.at_end(v).make(Op::Phi, Ty::I64);
        v->preds = {g, v};
        Vec<Vec<Inst*>> acc(reds_.size());
        for (usize r = 0; r < reds_.size(); ++r) {
            i64 ident = reds_[r].op == Op::And ? -1 : 0;
            Inst* init = reds_[r].minmax ? vmake(g, Op::Splat, {reds_[r].phi->ops[c.pre_idx]})
                                         : vmake(g, Op::Splat, {ib_.entry_const(lane_, ident)});
            for (int u = 0; u < copies; ++u) {
                Inst* p = ib_.at_index(v, 1).make(Op::Phi, vt_, {init});
                p->mem = lane_;
                acc[r].push_back(p);
            }
        }
        ValueMap splats;
        auto vec_of = [&](Inst* x) -> Inst* {
            if (Inst* hit = splats.find(x)) return hit;
            Inst* sp;
            if (is_uni(x)) {
                Inst* l = gb.make(Op::Load, x->ty, {x->ops[0]});
                l->mem = x->mem, l->tbaa = x->tbaa, l->mem_signed = x->mem_signed;
                sp = vmake(g, Op::Splat, {l});
            } else if (narrow_) {
                bool b8 = lane_ == Ty::I8;
                Inst* lo = gb.make(Op::And, Ty::I32, {x, ib_.entry_const(Ty::I32, b8 ? 0xFF : 0xFFFF)});
                Inst* rep32 = gb.make(Op::Mul, Ty::I32, {lo, ib_.entry_const(Ty::I32, b8 ? 0x01010101 : 0x00010001)});
                sp = gb.make(Op::Splat, vt_, {rep32});
                sp->mem = Ty::I32;
            } else {
                sp = vmake(g, Op::Splat, {x});
            }
            splats.set(x, sp);
            return sp;
        };
        Vec<Inst*> ind_v, ind_s;
        for (const Induction& d : inds_) {
            Inst* x0 = d.val->op == Op::Phi ? d.val->ops[c.pre_idx] : gb.make(Op::Trunc, Ty::I32, {c.start});
            Inst* sx = narrow_ ? vec_of(x0) : vmake(g, Op::Splat, {x0});
            Inst* p = ib_.at_index(v, 1).make(Op::Phi, vt_, {vmake(g, Op::Add, {sx, lane_steps(g, d.k)})});
            p->mem = lane_;
            ind_v.push_back(p);
            ind_s.push_back(d.val->op == Op::Phi ? ib_.at_index(v, 1).make(Op::Phi, d.val->ty, {x0}) : nullptr);
        }
        Inst* off = walk_ ? nullptr : vb.make(Op::Shl, Ty::I64, {jv, ib_.entry_const(Ty::I64, shift_)});
        Inst* base0 = nullptr;
        Vec<Pair<Inst*, Inst*>> sat_y;
        Vec<Vec<Inst*>> acc_next(reds_.size());
        for (int u = 0; u < copies; ++u) {
            auto addr_of = [&](Inst* a, int shift = -1) {
                Inst* base = nullptr;
                is_lane_address(a, c.iv, b, &base, shift);
                if (walk_) {
                    Inst* p = base->is_const(0) ? jv : vb.make(Op::Add, Ty::I64, {base, jv});
                    return u ? vb.make(Op::Add, Ty::I64, {p, ib_.entry_const(Ty::I64, lanes * walk_elem_size * u)}) : p;
                }
                bool own = shift < 0 || shift == shift_;
                if (mix_ && is_rev_access(a, c.iv, b)) {
                    Inst* kb = nullptr;
                    for (auto [rb, kbase] : kbases)
                        if (rb == base) kb = kbase;
                    Inst* p = vb.make(Op::Sub, Ty::I64, {kb, off});
                    return vb.make(Op::Add, Ty::I64, {p, ib_.entry_const(Ty::I64, -(vector_bytes_ * (u + 1) - esize))});
                }
                if (rev_) {
                    Inst* p = vb.make(Op::Sub, Ty::I64, {base, off});
                    return vb.make(Op::Add, Ty::I64, {p, ib_.entry_const(Ty::I64, -(vector_bytes_ * (u + 1) - esize))});
                }
                Inst* p = vb.make(
                    Op::Add, Ty::I64,
                    {base,
                     own         ? off
                         : shift ? vb.make(Op::Shl, Ty::I64, {jv, ib_.entry_const(Ty::I64, shift)})
                                 : jv}
                );
                i64 bytes = own ? vector_bytes_ : lanes << shift;
                return u ? vb.make(Op::Add, Ty::I64, {p, ib_.entry_const(Ty::I64, bytes * u)}) : p;
            };
            ValueMap copy;
            auto get = [&](Inst* x) -> Inst* { Inst* l = copy.find(x); return l ? l : vec_of(x); };
            auto put = [&](Inst* x, Inst* n_i) { copy.set(x, n_i); };
            for (usize k = 0; k < inds_.size(); ++k)
                put(inds_[k].val,
                    u ? vmake(v, Op::Add, {ind_v[k], vec_of(ib_.entry_const(lane_, i64(u64(lanes * u) * u64(inds_[k].k))))}) : ind_v[k]);
            Inst* arm_masks[3] = {nullptr, nullptr, nullptr};
            auto cond_mask = [&](Inst* cd, bool negated) {
                bool inverse = inverse_mask(cd->op);
                Inst* mk = get(cd);
                return negated != inverse ? vmake(v, Op::Xor, {mk, get(ib_.entry_const(lane_, -1))}) : mk;
            };
            auto side_mask = [&](int side) {
                Inst*& mk = arm_masks[side - 1];
                if (!mk && arms_.both) {
                    mk = vmake(v, arms_.both->op, {cond_mask(arms_.cond, false), cond_mask(arms_.cond2, false)});
                    if (side == 2) mk = vmake(v, Op::Xor, {mk, get(ib_.entry_const(lane_, -1))});
                }
                if (!mk) mk = cond_mask(arms_.cond, side == 2);
                return mk;
            };
            auto arm_mask = [&](const Inst* x) { return side_mask(arm_of(x)); };
            auto as_signed = [&](const Inst* x, Op& o, Inst*& l, Inst*& r) {
                bool q = lane_ == Ty::I64;
                Inst* sc = ib_.entry_const(lane_, q ? INT64_MIN : INT32_MIN);
                auto flip = [&](Inst* o, Inst* vo) {
                    if (o->is_const())
                        return get(ib_.entry_const(lane_, q ? o->imm ^ INT64_MIN : i32(o->imm ^ INT32_MIN)));
                    return o->block == b ? vmake(v, Op::Xor, {vo, get(sc)})
                                         : get(ib_.before_terminator(g).make(Op::Xor, lane_, {o, sc}));
                };
                l = flip(x->ops[0], l);
                r = flip(x->ops[1], r);
                o = o == Op::Ult ? Op::Slt : o == Op::Ule ? Op::Sle : o == Op::Ugt ? Op::Sgt : Op::Sge;
            };
            auto count_mask = [&](auto&& self, Inst* x) -> Inst* {
                if (x->op == Op::And || x->op == Op::Or)
                    return vmake(v, x->op, {self(self, x->ops[0]), self(self, x->ops[1])});
                Op o = x->op;
                bool uns = o == Op::Ult || o == Op::Ule || o == Op::Ugt || o == Op::Uge;
                Inst* l = get(x->ops[0]);
                Inst* r = get(x->ops[1]);
                if (uns) as_signed(x, o, l, r);
                bool eq = o == Op::Eq || o == Op::Ne, swap = o == Op::Slt || o == Op::Sge;
                Inst* mk = vmake(v, eq ? Op::Eq : Op::Sgt, {swap ? r : l, swap ? l : r});
                if (o == Op::Ne || o == Op::Sge || o == Op::Sle)
                    mk = vmake(v, Op::Xor, {mk, get(ib_.entry_const(lane_, -1))});
                return mk;
            };
            for (Inst* i : b->insts) {
                if (i->op == Op::Phi || i == c.next || is_terminator(i->op) || i == b->terminator()->ops[0]
                    || arm_of(i) == 4 || is_ind(i) || in_count(i) || is_radr(i) || is_uni(i))
                    continue;
                bool folded_elsewhere = false;
                for (const Reduction& r : reds_)
                    folded_elsewhere |= r.zext == i || r.wide == i || (r.minmax && r.cmp == i) || r.inner == i;
                if (folded_elsewhere) continue;
                usize ri = reds_.size();
                for (usize r = 0; r < reds_.size(); ++r)
                    if (reds_[r].upd == i) ri = r;
                if (ri < reds_.size()) {
                    const Reduction& r = reds_[ri];
                    Inst* a = acc[ri][u];
                    if (r.cond) {
                        Op co = r.cond->op;
                        bool inverse = inverse_mask(co) == r.when_true;
                        Inst* x = get(r.val);
                        Inst* kept = vmake(v, Op::And, {x, get(r.cond)});
                        acc_next[ri].push_back(vmake(v, r.op, {a, inverse ? vmake(v, Op::Xor, {kept, x}) : kept}));
                        continue;
                    }
                    if (r.wide) {
                        Inst* x = get(r.val);
                        Inst* h = r.wide->op == Op::SExt ? vmake(v, Op::Sar, {x, ib_.entry_const(Ty::I32, 31)})
                                                         : get(ib_.entry_const(Ty::I32, 0));
                        acc_next[ri].push_back(qop(v, 0xD4, a, qop(v, 0xD4, qop(v, 0x62, x, h), qop(v, 0x6A, x, h))));
                        continue;
                    }
                    Inst* nv = r.minmax ? minmax(v, r.minmax, a, get(r.val))
                        : r.count       ? vmake(v, Op::Sub, {a, count_mask(count_mask, r.val)})
                                        : vmake(v, r.op, {a, get(r.val)});
                    acc_next[ri].push_back(nv);
                    continue;
                }
                if (i->op == Op::Load && i->mem != lane_) {
                    int ls = shift_of(i->mem);
                    Inst* src;
                    if (lanes << ls == 16) {
                        src = vb.load(Ty::V128, Ty::V128, addr_of(i->ops[0], ls));
                    } else if (lanes << ls == 4) {
                        Inst* q = vb.load(Ty::I32, Ty::I32, addr_of(i->ops[0], ls));
                        src = vb.make(Op::Splat, Ty::V128, {q});
                        src->mem = Ty::I32;
                        src->imm = splat_low_zero;
                    } else {
                        Inst* q = vb.load(Ty::I64, Ty::I64, addr_of(i->ops[0], ls));
                        src = vb.make(Op::Splat, Ty::V128, {q});
                        src->mem = Ty::I64;
                        src->imm = splat_low_zero;
                    }
                    int form = ls == 0 ? shift_ - 1 : ls == 1 ? shift_ + 1 : 5;
                    Inst* w = vmake(v, Op::VOp, {src});
                    w->imm = x86_vop_pmovx_ymm(ext_signed(i, ext_user(i, b)), form);
                    put(i, w);
                } else if (i->op == Op::Load && arm_of(i)) {
                    Inst* a = addr_of(i->ops[0]);
                    Inst* l = vb.make(Op::VMem, vt_, {a, arm_mask(i)});
                    l->imm = x86_vop_maskmov(false, lane_ == Ty::I64);
                    put(i, l);
                } else if (i->op == Op::Store && arm_of(i)) {
                    Inst* a = addr_of(i->ops[0]);
                    Inst* mk = arm_mask(i);
                    Inst* st = vb.make(Op::VMem, Ty::None, {a, mk, get(i->ops[1])});
                    st->imm = x86_vop_maskmov(false, false);
                } else if (is_tri(i)) {
                    Inst* p = vb.make(Op::Add, Ty::I64, {tri_base(i->ops[0], c.iv, b),
                                                         vb.make(Op::Mul, Ty::I64, {jv, ib_.entry_const(Ty::I64, 3)})});
                    if (u) p = vb.make(Op::Add, Ty::I64, {p, ib_.entry_const(Ty::I64, 3 * lanes * u)});
                    Inst* lo = vb.load(Ty::V256, Ty::V256, p);
                    Inst* hi = vb.load(Ty::V128, Ty::V128, vb.make(Op::Add, Ty::I64, {p, ib_.entry_const(Ty::I64, 12)}));
                    Inst* both = vmake(v, Op::VOp, {lo, hi});
                    both->imm = x86_vop_inserti128_hi;
                    u8 sel[32];
                    for (int k = 0; k < 32; ++k) sel[k] = u8((k & 15) / 4 * 3 + (k & 3));
                    Inst* sh = vmake(v, Op::VOp, {both, local_vconst(f_, g, sel, 32, Ty::V256, Ty::I8)});
                    sh->imm = 0x00 | 1 << vop_map_shift | vop_l256 | vop_d256 | vop_x256 | vop_y256;
                    put(i, sh);
                } else if (i->op == Op::Load) {
                    Inst* l = vb.load(vt_, vt_, addr_of(i->ops[0]));
                    put(i, is_rev_access(i->ops[0], c.iv, b) ? lane_reverse(g, v, l) : l);
                } else if (i->op == Op::Store && word_) {
                    Inst* lo8 = is_byte(i->ops[1])
                        ? get(i->ops[1]) : vmake(v, Op::And, {get(i->ops[1]), get(ib_.entry_const(Ty::I32, 0xFF))});
                    Inst* l = vmake(v, Op::VOp, {lo8}, Ty::V128);
                    l->imm = x86_vop_low128;
                    Inst* h = vmake(v, Op::VOp, {lo8}, Ty::V128);
                    h->imm = x86_vop_high128;
                    Inst* pk = vmake(v, Op::VOp, {l, h}, Ty::V128);
                    pk->imm = 0x67;
                    vb.store(Ty::V128, addr_of(i->ops[0], 0), pk);
                } else if (i->op == Op::Store && narrowing_store(i)) {
                    bool b8 = i->mem == Ty::I8;
                    u8 sel[32];
                    for (int k = 0; k < 32; ++k) {
                        int at = k & 15, n = b8 ? 4 : 8;
                        sel[k] = at < n ? u8(b8 ? at * 4 : (at >> 1) * 4 + (at & 1)) : 0x80;
                    }
                    Inst* mk = local_vconst(f_, g, sel, 32, Ty::V256, Ty::I8);
                    Inst* sh = vmake(v, Op::VOp, {get(i->ops[1]), mk});
                    sh->imm = 0x00 | 1 << vop_map_shift | vop_l256 | vop_d256 | vop_x256 | vop_y256;
                    Inst* lo = vmake(v, Op::VOp, {sh}, Ty::V128);
                    lo->imm = x86_vop_low128;
                    Inst* hi = vmake(v, Op::VOp, {sh}, Ty::V128);
                    hi->imm = x86_vop_high128;
                    Inst* both = vmake(v, Op::VOp, {lo, hi}, Ty::V128);
                    both->imm = b8 ? 0x62 : 0x6C;
                    Inst* a = addr_of(i->ops[0], shift_of(i->mem));
                    if (b8) {
                        Inst* q = vb.make(Op::VToInt, Ty::I64, {both});
                        q->imm = i64(VToIntKind::Low64);
                        vb.store(Ty::I64, a, q);
                    } else {
                        vb.store(Ty::V128, a, both);
                    }
                } else if (i->op == Op::Store) {
                    Inst* x = get(i->ops[1]);
                    if (is_rev_access(i->ops[0], c.iv, b)) x = lane_reverse(g, v, x);
                    vb.store(vt_, addr_of(i->ops[0]), x);
                } else if ((i->op == Op::Shl || (i->op == Op::Mul && !tri_.empty())) && i->ops[0] == c.iv) {
                    continue;
                } else if (word_ && (i->op == Op::ZExt8 || (i->op == Op::And && i->ops[1]->is_const(0xFF)))
                           && is_byte(i->ops[0])) {
                    put(i, get(i->ops[0]));
                } else if (word_ && i->op == Op::ZExt8) {
                    put(i, vmake(v, Op::And, {get(i->ops[0]), get(ib_.entry_const(Ty::I32, 0xFF))}));
                } else if (word_ && i->op == Op::SExt8) {
                    Inst* k = ib_.entry_const(Ty::I32, 8);
                    put(i, vmake(v, Op::Sar, {vmake(v, Op::Shl, {get(i->ops[0]), k}), k}));
                } else if (lane_ == Ty::I32 && !narrow_
                           && (i->op == Op::SExt8 || i->op == Op::ZExt8 || i->op == Op::SExt16 || i->op == Op::ZExt16)) {
                    bool b8 = i->op == Op::SExt8 || i->op == Op::ZExt8;
                    if (i->op == Op::ZExt8 || i->op == Op::ZExt16) {
                        put(i, vmake(v, Op::And, {get(i->ops[0]), get(ib_.entry_const(Ty::I32, b8 ? 0xFF : 0xFFFF))}));
                    } else {
                        Inst* k = ib_.entry_const(Ty::I32, b8 ? 24 : 16);
                        put(i, vmake(v, Op::Sar, {vmake(v, Op::Shl, {get(i->ops[0]), k}), k}));
                    }
                } else if (i->op == Op::SExt8 || i->op == Op::ZExt8 || i->op == Op::SExt16 || i->op == Op::ZExt16
                           || i->op == Op::SExt || i->op == Op::ZExt) {
                    put(i, get(i->ops[0]));
                } else if ((i->op == Op::Add || (rev_ && i->op == Op::Sub)) && i->ty == Ty::I64 && lane_ != Ty::I64) {
                    continue;
                } else if (rev_ && i->op == Op::Sub && i->ty == Ty::I64 && is_element_address(i, c.iv, b, &base0)) {
                    continue;
                } else if (i->op == Op::Add && i->ty == Ty::I64) {
                    Inst* base;
                    if (is_element_address(i, c.iv, b, &base)) continue;
                    put(i, vmake(v, i->op, {get(i->ops[0]), get(i->ops[1])}));
                } else if (narrow_ && (i->op == Op::Shr || i->op == Op::Sar) && lane_ == Ty::I8 && i->ops[1]->is_const()
                           && i->ops[1]->imm == 1 && i->ops[0]->op == Op::Add && is_ubyte(i->ops[0]->ops[0])
                           && is_ubyte(i->ops[0]->ops[1])) {
                    Inst* x = get(i->ops[0]->ops[0]);
                    Inst* y = get(i->ops[0]->ops[1]);
                    Inst* avg = vmake(v, Op::VOp, {x, y});
                    avg->imm = 0xE0 | (vt_ == Ty::V256 ? vop_l256 | vop_d256 | vop_x256 | vop_y256 : 0);
                    Inst* odd = vmake(v, Op::And, {vmake(v, Op::Xor, {x, y}), get(ib_.entry_const(Ty::I32, 1))});
                    put(i, vmake(v, Op::Sub, {avg, odd}));
                } else if (i->op == Op::Mul && lane_ == Ty::I64 && !wide_mul(i, b)) {
                    Inst *x = get(i->ops[0]), *z = get(i->ops[1]);
                    Inst* k32 = ib_.entry_const(Ty::I64, 32);
                    auto pmul = [&](Inst* p, Inst* q) {
                        Inst* m = vmake(v, Op::VOp, {p, q});
                        m->imm = x86_vop_pmuldq(false);
                        return m;
                    };
                    Inst* mid = nullptr;
                    for (int k = 0; k < 2; ++k) {
                        Inst* o = i->ops[k];
                        if (o->is_const() && u64(o->imm) >> 32 == 0) continue;
                        Inst* hi = o->is_const()
                            ? vec_of(ib_.entry_const(Ty::I64, i64(u64(o->imm) >> 32)))
                            : o->block != b ? vec_of(gb.make(Op::Shr, Ty::I64, {o, k32}))
                            : is_uni(o)     ? vmake(g, Op::Shr, {k ? z : x, k32})
                                            : vmake(v, Op::Shr, {k ? z : x, k32});
                        Inst* t = pmul(hi, k ? x : z);
                        mid = mid ? vmake(v, Op::Add, {mid, t}) : t;
                    }
                    Inst* lo = pmul(x, z);
                    put(i, mid ? vmake(v, Op::Add, {lo, vmake(v, Op::Shl, {mid, k32})}) : lo);
                } else if (two_bit_mul(i) && vector_bytes_ == 16) {
                    u64 c = u64(i->ops[1]->imm);
                    Inst* x = get(i->ops[0]);
                    auto sh = [&](int k) { return k ? vmake(v, Op::Shl, {x, ib_.entry_const(Ty::I32, k)}) : x; };
                    Inst* r = sh(std::countr_zero(c));
                    c &= c - 1;
                    put(i, c ? vmake(v, Op::Add, {r, sh(std::countr_zero(c))}) : r);
                } else if (i->op == Op::Mul) {
                    Inst* mul = vmake(v, Op::VOp, {get(i->ops[0]), get(i->ops[1])});
                    mul->imm = lane_ == Ty::I64 ? x86_vop_pmuldq(i->ops[0]->op == Op::SExt)
                                                : x86_vop_pmull(lane_ == Ty::I16, vt_ == Ty::V256);
                    put(i, mul);
                } else if (is_mask(i) && word_ && (i->op == Op::And || i->op == Op::Or)) {
                    put(i, vmake(v, i->op, {get(i->ops[0]), get(i->ops[1])}));
                } else if (is_mask(i) && word_) {
                    bool swap = i->op == Op::Slt || i->op == Op::Sge;
                    Inst* mk = vmake(v, i->op == Op::Eq || i->op == Op::Ne ? Op::Eq : Op::Sgt,
                                     {get(i->ops[swap ? 1 : 0]), get(i->ops[swap ? 0 : 1])});
                    if (i->op == Op::Sge || i->op == Op::Sle || i->op == Op::Ne)
                        mk = vmake(v, Op::Xor, {mk, get(ib_.entry_const(Ty::I32, -1))});
                    put(i, mk);
                } else if (is_mask(i) || is_bval(i)) {
                    Op o = i->op;
                    Inst* l = get(i->ops[0]);
                    Inst* r = get(i->ops[1]);
                    if (o >= Op::Ult) as_signed(i, o, l, r);
                    bool swap = o == Op::Slt || o == Op::Sge;
                    Inst* mk = vmake(v, Op::VOp, {swap ? r : l, swap ? l : r});
                    bool eq = o == Op::Eq || o == Op::Ne;
                    mk->imm = lane_ == Ty::I64 ? (eq ? x86_vop_pcmpeqq_ymm : x86_vop_pcmpgtq(true))
                                               : x86_vop_pcmpd(eq, vt_ == Ty::V256);
                    if (is_bval(i))
                        mk = o == Op::Sge || o == Op::Sle || o == Op::Ne
                            ? vmake(v, Op::Add, {mk, get(ib_.entry_const(lane_, 1))})
                            : vmake(v, Op::Sub, {get(ib_.entry_const(lane_, 0)), mk});
                    put(i, mk);
                } else if (sat_[i->id] == 2) {
                    continue;
                } else if (sat_[i->id] == 1) {
                    Inst *x, *y;
                    int k = sat_op(i, &x, &y);
                    i64 ymm = vt_ == Ty::V256 ? vop_l256 | vop_d256 | vop_x256 | vop_y256 : 0;
                    auto op2 = [&](i64 imm, Inst* p, Inst* q) {
                        Inst* r = vmake(v, Op::VOp, {get(p), get(q)});
                        r->imm = imm | ymm;
                        return r;
                    };
                    bool w = lane_ == Ty::I16;
                    if (k == 4) {
                        i64 mx = w ? 0xEE : 0x3C | 1 << vop_map_shift | vop_vex, mn = w ? 0xEA : 0x38 | 1 << vop_map_shift | vop_vex;
                        put(i, vmake(v, Op::Sub, {op2(mx, x, y), op2(mn, x, y)}));
                    } else if (k == 3) {
                        put(i, vmake(v, Op::Or, {op2(0xD8 + w, x, y), op2(0xD8 + w, y, x)}));
                    } else if (lane_unsigned(x) && lane_unsigned(y)) {
                        put(i, op2((k == 2 ? 0xDC : 0xD8) + w, x, y));
                    } else if (lane_ == Ty::I16) {
                        Inst* y16 = nullptr;
                        for (auto [from, to] : sat_y)
                            if (from == y) y16 = to;
                        if (!y16) {
                            auto gb2 = ib_.before_terminator(g);
                            Inst* big = gb2.make(Op::Ugt, Ty::I32, {y, ib_.entry_const(Ty::I32, 0xFFFF)});
                            y16 = gb2.make(Op::Select, Ty::I32, {big, ib_.entry_const(Ty::I32, 0xFFFF), y});
                            sat_y.push_back({y, y16});
                        }
                        Inst* r = vmake(v, Op::VOp, {get(x), get(y16)});
                        r->imm = 0xD9 | (vt_ == Ty::V256 ? vop_l256 | vop_d256 | vop_x256 | vop_y256 : 0);
                        put(i, r);
                    } else {
                        Inst* m = vmake(v, Op::VOp, {get(x), get(y)});
                        m->imm = 0x3F | 1 << vop_map_shift | vop_vex | vop_l256 | vop_d256 | vop_x256 | vop_y256;
                        put(i, vmake(v, Op::Sub, {m, get(y)}));
                    }
                } else if (Vec<const Inst*> parts; i->op == Op::Select && !arms_.both
                           && (lane_ == Ty::I32 || (vector_bytes_ == 32 && (lane_ == Ty::I16 || lane_ == Ty::I8)))
                           && i->ty == i->ops[1]->ty && !i->ops[0]->ops.empty()
                           && is_abs(i, i->ops[0]->ops[0], parts)) {
                    Inst* x = get(i->ops[0]->ops[0]);
                    Inst* s = vector_bytes_ == 16 ? vmake(v, Op::Sar, {x, ib_.entry_const(Ty::I32, 31)}) : nullptr;
                    Inst* r = s ? vmake(v, Op::Sub, {vmake(v, Op::Xor, {x, s}), s}) : vmake(v, Op::VOp, {x});
                    if (!s)
                        r->imm = (lane_ == Ty::I32 ? 0x1E : lane_ == Ty::I16 ? 0x1D : 0x1C) | 1 << vop_map_shift
                            | vop_unary | (vt_ == Ty::V256 ? vop_l256 | vop_d256 | vop_x256 : 0);
                    put(i, r);
                } else if (int d = vector_bytes_ == 32 && lane_ == Ty::I32 && !(arms_.both && i->ops[0] == arms_.both)
                                       ? select_minmax(i)
                                       : 0) {
                    Inst* r = vmake(v, Op::VOp, {get(i->ops[1]), get(i->ops[2])});
                    r->imm = d == 2 || d == -2 ? x86_vop_pmaxminud(d > 0, true) : x86_vop_pmaxminsd(d > 0, true);
                    put(i, r);
                } else if (i->op == Op::Select) {
                    Op co = i->ops[0]->op;
                    bool both = arms_.both && i->ops[0] == arms_.both;
                    bool inverse = !both && !word_ && inverse_mask(co);
                    Inst* x = get(i->ops[inverse ? 2 : 1]);
                    Inst* y = get(i->ops[inverse ? 1 : 2]);
                    Inst* sel_mask = both ? side_mask(1) : get(i->ops[0]);
                    Inst* ys = i->ops[inverse ? 1 : 2];
                    if (ys->is_const(0)) {
                        put(i, vmake(v, Op::And, {x, sel_mask}));
                    } else if (vector_bytes_ == 32) {
                        Inst* bl = vmake(v, Op::VOp, {y, x, sel_mask});
                        bl->imm = x86_vop_pblendvb_ymm;
                        put(i, bl);
                    } else {
                        put(i, vmake(v, Op::Xor, {y, vmake(v, Op::And, {vmake(v, Op::Xor, {x, y}), sel_mask})}));
                    }
                } else if (i->op == Op::Not) {
                    put(i, vmake(v, Op::Xor, {get(i->ops[0]), get(ib_.entry_const(lane_, -1))}));
                } else if (i->op == Op::Neg) {
                    put(i, vmake(v, Op::Sub, {get(ib_.entry_const(lane_, 0)), get(i->ops[0])}));
                } else if (int w = narrow_ ? word_shift(i) : 0) {
                    Inst* x = get(i->ops[0]);
                    i64 k = i->ops[1]->imm;
                    if (w >= 3) {
                        x = vmake(v, Op::VOp, {get(i->ops[0]->ops[0]), get(i->ops[0]->ops[1])});
                        x->imm = (w == 3 ? 0xE4 : 0xE5) | (vt_ == Ty::V256 ? vop_l256 | vop_d256 | vop_x256 | vop_y256 : 0);
                        k -= 16;
                    }
                    put(i, k ? vmake(v, w & 1 ? Op::Shr : Op::Sar, {x, ib_.entry_const(i->ops[1]->ty, k)}) : x);
                } else if ((i->op == Op::Shl || i->op == Op::Shr || i->op == Op::Sar) && !i->ops[1]->is_const()
                           && i->ops[1]->block == b) {
                    Inst* sh = vmake(v, Op::VOp, {get(i->ops[0]), get(i->ops[1])});
                    sh->imm = (i->op == Op::Shl ? 0x47 : i->op == Op::Shr ? 0x45 : 0x46) | 1 << vop_map_shift
                        | (lane_ == Ty::I64 ? vop_w : 0) | vop_l256 | vop_d256 | vop_x256 | vop_y256;
                    put(i, sh);
                } else if (i->op == Op::Shl || i->op == Op::Shr || i->op == Op::Sar) {
                    Inst* n = i->ops[1]->is_const() ? ib_.entry_const(i->ops[1]->ty, i->ops[1]->imm) : i->ops[1];
                    put(i, vmake(v, i->op, {get(i->ops[0]), n}));
                } else {
                    put(i, vmake(v, i->op, {get(i->ops[0]), get(i->ops[1])}));
                }
            }
        }
        for (usize r = 0; r < reds_.size(); ++r)
            for (int u = 0; u < copies; ++u)
                add_operand(acc[r][u], acc_next[r][u]);
        Vec<Inst*> ind_next;
        for (usize k = 0; k < inds_.size(); ++k) {
            auto by = i64(u64(step) * u64(inds_[k].k));
            add_operand(ind_v[k], vmake(v, Op::Add, {ind_v[k], vec_of(ib_.entry_const(lane_, by))}));
            if (Inst* sp = ind_s[k]) {
                ind_next.push_back(vb.make(Op::Add, sp->ty, {sp, ib_.entry_const(sp->ty, by)}));
                add_operand(sp, ind_next.back());
            }
        }
        Inst* jv2 = vector_latch(f_, c, g, v, m, jv, walk_ ? step * walk_elem_size : step, c.bound,
                                 (live_out_ ? step : step - 1) + (tri_.empty() ? 0 : tri_room), walk_);
        Vec<Inst*> folded;
        Inst* slot = nullptr;
        if (!reds_.empty()) {
            slot = lane_slot(f_, vector_bytes_);
        }
        for (usize r = 0; r < reds_.size(); ++r) {
            Op op = reds_[r].count ? Op::Add : reds_[r].op;
            auto fold_lane = [&](Inst* e, Inst* s) {
                if (int d = reds_[r].minmax) {
                    bool u = d == 2 || d == -2;
                    Inst* pick = mb.make(d > 0 ? (u ? Op::Ugt : Op::Sgt) : (u ? Op::Ult : Op::Slt), Ty::I32, {e, s});
                    return mb.make(Op::Select, lane_, {pick, e, s});
                }
                return mb.make(op, reds_[r].phi->ty, {s, e});
            };
            Inst* vsum = acc_next[r][0];
            for (int u = 1; u < copies; ++u)
                vsum = reds_[r].minmax
                    ? minmax(m, reds_[r].minmax, vsum, acc_next[r][u])
                    : reds_[r].wide ? qop(m, 0xD4, vsum, acc_next[r][u])
                    : vmake(m, reds_[r].count ? Op::Add : op, {vsum, acc_next[r][u]});
            i64 n_lanes = lanes;
            if (reds_[r].wide || (reds_[r].zext && lane_ == Ty::I32 && vt_ == Ty::V256)) {
                auto un = [&](Inst* x, Ty t, i64 enc) {
                    Inst* h = mb.make(Op::VOp, t, {x});
                    h->imm = enc;
                    return h;
                };
                auto addq = [&](Inst* x, Inst* y, Ty t) {
                    Inst* a = mb.make(Op::VOp, t, {x, y});
                    a->imm = 0xD4 | (t == Ty::V256 ? vop_l256 | vop_d256 | vop_x256 | vop_y256 : 0);
                    return a;
                };
                Inst* q = reds_[r].wide ? vsum
                    : addq(un(un(vsum, Ty::V128, x86_vop_low128), Ty::V256, x86_vop_pmovx_ymm(false, 5)),
                           un(un(vsum, Ty::V128, x86_vop_high128), Ty::V256, x86_vop_pmovx_ymm(false, 5)), Ty::V256);
                if (q->ty == Ty::V256)
                    q = addq(un(q, Ty::V128, x86_vop_low128), un(q, Ty::V128, x86_vop_high128), Ty::V128);
                q = addq(q, un(q, Ty::V128, 0x70 | vop_unary | vop_has_imm | i64{0x4E} << vop_imm_shift), Ty::V128);
                Inst* e = mb.make(Op::VToInt, Ty::I64, {q});
                e->imm = i64(VToIntKind::Low64);
                folded.push_back(mb.make(op, Ty::I64, {reds_[r].phi->ops[c.pre_idx], e}));
                continue;
            }
            const bool shuffle = !(reds_[r].zext && lane_ == Ty::I32) && !unsigned_i64_minmax;
            if (vt_ == Ty::V256 && shuffle) {
                auto half = [&](i64 enc) {
                    Inst* h = mb.make(Op::VOp, Ty::V128, {vsum});
                    h->imm = enc;
                    return h;
                };
                Inst* lo = half(x86_vop_low128);
                Inst* hi = half(x86_vop_high128);
                vsum =
                    reds_[r].minmax ? minmax(m, reds_[r].minmax, lo, hi, Ty::V128) : vmake(m, op, {lo, hi}, Ty::V128);
                n_lanes = lanes / 2;
            }
            if (shuffle) {
                for (i64 sh : {i64{0x4E}, i64{0xB1}}) {
                    if (sh == 0xB1 && lane_ != Ty::I32) break;
                    Inst* t = mb.make(Op::VOp, Ty::V128, {vsum});
                    t->imm = 0x70 | vop_unary | vop_has_imm | sh << vop_imm_shift;
                    vsum = reds_[r].minmax ? minmax(m, reds_[r].minmax, vsum, t, Ty::V128)
                                           : vmake(m, op, {vsum, t}, Ty::V128);
                }
                Inst* e = mb.make(Op::VToInt, lane_, {vsum});
                e->imm = i64(lane_ == Ty::I64 ? VToIntKind::Low64 : VToIntKind::Low32);
                Inst* s = fold_lane(e, reds_[r].phi->ops[c.pre_idx]);
                if (Inst* x = reds_[r].ext) s = mb.make(x->op, Ty::I32, {s});
                folded.push_back(s);
                continue;
            }
            mb.store(vsum->ty, slot, vsum);
            Inst* s = reds_[r].phi->ops[c.pre_idx];
            for (i64 l = 0; l < n_lanes; ++l) {
                Inst* addr = l
                    ? mb.make(Op::Add, Ty::I64, {slot, ib_.entry_const(Ty::I64, l * i64(ty_size(lane_)))})
                    : slot;
                Inst* ld = mb.load(lane_, lane_, addr);
                if (reds_[r].zext && lane_ == Ty::I32) ld = mb.make(Op::ZExt, Ty::I64, {ld});
                s = fold_lane(ld, s);
            }
            if (Inst* x = reds_[r].ext) s = mb.make(x->op, Ty::I32, {s});
            folded.push_back(s);
        }
        continue_scalar(f_, c, g, m, jv2, walk_ ? Op::Ne : Op::Slt, c.bound, live_out_);
        for (usize r = 0; r < reds_.size(); ++r) add_operand(reds_[r].phi, folded[r]);
        for (usize k = 0, s = 0; k < inds_.size(); ++k)
            if (ind_s[k]) add_operand(inds_[k].val, ind_next[s++]);
        if (tg != g) {
            b->preds.push_back(tg);
            for (Inst* phi : b->phis()) add_operand(phi, phi->ops[c.pre_idx]);
        }
        if (live_out_) return;
        Vec<Inst*> upd;
        for (const auto& red : reds_) upd.push_back(red.upd);
        join_exit(f_, c, m, upd, folded);
    }
};

}

bool collapse_nests(Function& f) {
    bool changed = false;
    auto users = [&](const Inst* v, Vec<Inst*>& out) {
        out.clear();
        for (Block* b : f.blocks) {
            if (b->preds.empty() && b != f.blocks[0]) continue;
            for (Inst* u : b->insts)
                for (Inst* o : u->ops)
                    if (o == v) out.push_back(u);
        }
    };
    auto const_of = [](const Inst* i, i64& v) { return i->is_const() && (v = i->imm, true); };
    for (usize bi = 0; bi < f.blocks.size(); ++bi) {
        Block* in = f.blocks[bi];
        CountedLoop ci;
        if (!counted_loop(in, ci) || ci.step != 1 || ci.cmp->op == Op::Ne || ci.iv->ty != Ty::I64) continue;
        i64 t = 0, z = -1;
        if (!const_of(ci.bound, t) || !const_of(ci.start, z) || z != 0 || t < 1 || (t & (t - 1)) != 0) continue;
        Block* o = ci.pre;
        Block* l = ci.exit;
        if (o->preds.size() != 2 || l->preds.size() != 1 || l->succs.size() != 2 || l->succs[0] != o || l->insts.size() != 3)
            continue;
        usize lo = o->preds[0] == l ? 0 : 1;
        if (o->preds[lo] != l || o->preds[1 - lo] == l) continue;
        Block* p = o->preds[1 - lo];
        Block* e = l->succs[1];
        Inst* lt = l->terminator();
        Inst* lc = lt->ops[0];
        Inst* onext = l->insts[0];
        i64 n = 0, one = 0;
        if (lt->op != Op::CondBr || lc != l->insts[1] || (lc->op != Op::Slt && lc->op != Op::Ult) || lc->ops[0] != onext
            || !const_of(lc->ops[1], n) || n < 1 || n > (i64{1} << 31) || t > (i64{1} << 31) || onext->op != Op::Add
            || !const_of(onext->ops[1], one) || one != 1 || p->succs.size() != 1 || e == o || e == in)
            continue;
        Inst* ov = onext->ops[0];
        i64 ov0 = -1;
        if (ov->op != Op::Phi || ov->block != o || ov->ty != Ty::I64 || ov->ops[lo] != onext || !const_of(ov->ops[1 - lo], ov0)
            || ov0 != 0)
            continue;
        usize np = o->count_leading(Op::Phi);
        if (o->insts.size() != np + 3) continue;
        Inst* sh = o->insts[np];
        Inst* a = o->insts[np + 1];
        i64 k = -1;
        if (sh->op != Op::Shl || sh->ops[0] != ov || !const_of(sh->ops[1], k) || k < 0 || k > 62 || a->op != Op::Add
            || a->ty != Ty::I64 || a->ops[1] != sh || a->ops[0]->block == o || a->ops[0]->block == in
            || a->ops[0]->block == l)
            continue;
        Vec<Inst*> us;
        bool ok = true;
        users(a, us);
        for (Inst* u : us) {
            i64 s = -1;
            Inst* r = u->ops.size() == 2 ? u->ops[1] : nullptr;
            if (r == ci.iv) s = 0;
            else if (!r || r->op != Op::Shl || r->ops[0] != ci.iv || !const_of(r->ops[1], s)) s = -1;
            ok = ok && u->block == in && u->op == Op::Add && u->ops[0] == a && s >= 0 && s < 8 && (t << s) == (i64{1} << k);
        }
        Vec<Inst*> xs;
        users(ci.iv, xs);
        for (Inst* u : xs) {
            if (u == ci.next) continue;
            if (u->op == Op::Add && u->ops[0] == a && u->ops[1] == ci.iv) continue;
            ok = ok && u->op == Op::Shl && u->ops[0] == ci.iv;
            users(u, us);
            for (Inst* w : us) ok = ok && w->op == Op::Add && w->ops[0] == a && w->ops[1] == u;
        }
        users(ci.next, us);
        ok = ok && us.size() == 2;
        users(sh, us);
        ok = ok && us.size() == 1;
        users(ov, us);
        ok = ok && us.size() == 2;
        users(onext, us);
        ok = ok && us.size() == 2;
        for (usize q = 0; ok && q < np; ++q) {
            Inst* op = o->insts[q];
            if (op == ov) continue;
            users(op, us);
            ok = us.size() == 1 && us[0]->op == Op::Phi && us[0]->block == in && us[0]->ops[ci.pre_idx] == op
                 && op->ops[lo] == us[0]->ops[ci.back_idx];
        }
        for (Inst* ip : in->phis())
            ok = ok && (ip == ci.iv || (ip->ops[ci.pre_idx]->op == Op::Phi && ip->ops[ci.pre_idx]->block == o));
        if (!ok) continue;
        for (Inst* ip : in->phis())
            if (ip != ci.iv) set_operand(ip, ci.pre_idx, ip->ops[ci.pre_idx]->ops[1 - lo]);
        users(a, us);
        for (Inst* u : us) set_operand(u, 0, a->ops[0]);
        set_operand(ci.cmp, 1, IRBuilder(f).entry_const(Ty::I64, t * n));
        in->preds.replace(o, p);
        p->succs.replace(o, in);
        in->succs.replace(l, e);
        e->preds.replace(l, in);
        o->preds.clear();
        l->succs = {o};
        o->succs.clear();
        changed = true;
        --bi;
    }
    if (changed) {
        remove_unreachable(f);
        eliminate_dead_code(f);
        compute_rpo(f);
        compute_dominators(f);
    }
    return changed;
}

static bool offset_latch_tests(Function& f) {
    bool any = false;
    for (Block* b : f.blocks) {
        CountedLoop c;
        if (!self_loop(b, c)) continue;
        Inst* t = b->terminator();
        Inst* cmp = t->ops[0];
        Op op = cmp->op;
        if (op != Op::Ult && op != Op::Ule && op != Op::Slt && op != Op::Sle) continue;
        Inst *x = cmp->ops[0], *n = cmp->ops[1];
        if (x->op != Op::Add || !x->ops[1]->is_const() || n->block == b || (x->ty != Ty::I32 && x->ty != Ty::I64)
            || n->ty != x->ty)
            continue;
        usize back = c.back_idx;
        Block* pre = c.pre;
        Inst* iv = x->ops[0];
        i64 d = x->ops[1]->imm;
        if (iv->op == Op::Add && iv->ops[1]->is_const(1)) d += 1, iv = iv->ops[0];
        if (iv->op != Op::Phi || iv->block != b || iv->ops.size() != 2) continue;
        Inst *next = iv->ops[back], *s = iv->ops[1 - back];
        bool plus_one_le = x == next && (op == Op::Ule || op == Op::Sle) && s->block != b;
        if (next->op != Op::Add || next->ops[0] != iv || !next->ops[1]->is_const(1)
            || (!plus_one_le && (!s->is_const() || s->imm < 0 || s->imm >= (i64(1) << 30))) || d < 1
            || d >= (i64(1) << 30))
            continue;
        if (d == 1 && (op == Op::Slt || op == Op::Ult)) continue;
        bool sgn = op == Op::Slt || op == Op::Sle;
        if (op == Op::Ule || op == Op::Sle) {
            if (x->ty == Ty::I32 && !(sgn && x->nsw)) continue;
            d -= 1;
        }
        d -= 1;
        auto exits = [](const Inst* i) { return i->op == Op::Call || i->op == Op::Syscall; };
        if (d < 0 && any_of(b->insts, exits)) continue;
        Inst* bound = n;
        if (d < 0) {
            auto pb = IRBuilder(f).before_terminator(pre);
            bound = pb.make(Op::Add, x->ty, {n, pb.constant(x->ty, 1)});
        } else if (d > 0) {
            auto pb = IRBuilder(f).before_terminator(pre);
            Inst* dc = pb.constant(x->ty, d);
            Inst* ge = pb.make(sgn ? Op::Sge : Op::Uge, Ty::I32, {n, dc});
            Inst* sub = pb.make(Op::Sub, x->ty, {n, dc});
            bound = pb.make(Op::Select, x->ty, {ge, sub, pb.constant(x->ty, 0)});
        }
        set_operand(t, 0, IRBuilder(f).before(t).make(sgn ? Op::Slt : Op::Ult, Ty::I32, {next, bound}));
        any = true;
    }
    return any;
}

static bool select_index_loads(Function& f) {
    struct Addr {
        Inst *base = nullptr, *x = nullptr;
        i64 shift = 0, off = 0;
    };
    auto split = [](Inst* a, Block* b, Addr& r) {
        r = {};
        if (a->op == Op::Add && a->ty == Ty::I64 && a->ops[1]->is_const()) r.off = a->ops[1]->imm, a = a->ops[0];
        if (a->op != Op::Add || a->ty != Ty::I64 || a->ops[0]->block == b) return false;
        r.base = a->ops[0];
        Inst* t = a->ops[1];
        if (t->op == Op::Shl && t->ops[1]->is_const() && t->ops[1]->imm >= 0 && t->ops[1]->imm < 8)
            r.x = t->ops[0], r.shift = t->ops[1]->imm;
        else r.x = t;
        return true;
    };
    bool any = false;
    for (Block* b : f.blocks) {
        if (b->preds.size() != 2 || (b->preds[0] != b && b->preds[1] != b) || b->preds[0] == b->preds[1]) continue;
        usize back = b->preds[0] == b ? 0 : 1;
        Block* pre = b->preds[1 - back];
        if (pre->succs.size() != 1) continue;
        bool writes = false;
        for (Inst* i : b->insts) writes |= has_side_effects(i->op) && !is_terminator(i->op);
        if (writes) continue;
        Vec<Inst*> loads;
        for (Inst* i : b->insts)
            if (i->op == Op::Load) loads.push_back(i);
        for (Inst* l : loads) {
            Addr al, aq;
            if ((l->ty != Ty::I32 && l->ty != Ty::I64) || !split(l->ops[0], b, al)) continue;
            Inst* p = al.x;
            if (p->op != Op::Phi || p->block != b || p->ty != Ty::I64) continue;
            Inst* u = p->ops[back];
            Inst *q = u, *c = nullptr;
            bool q_true = true;
            if (u->op == Op::Select && u->block == b && (u->ops[1] == p) != (u->ops[2] == p))
                c = u->ops[0], q_true = u->ops[2] == p, q = q_true ? u->ops[1] : u->ops[2];
            Inst* lq = nullptr;
            for (Inst* j : b->insts)
                if (j != l && j->op == Op::Load && j->mem == l->mem && j->ty == l->ty && j->mem_signed == l->mem_signed
                    && split(j->ops[0], b, aq) && aq.x == q && aq.base == al.base && aq.shift == al.shift
                    && aq.off == al.off) {
                    lq = j;
                    break;
                }
            if (!lq) continue;
            auto pb = IRBuilder(f).before_terminator(pre);
            Inst* m0 = p->ops[1 - back];
            Inst* ix = al.shift ? pb.make(Op::Shl, Ty::I64, {m0, pb.constant(Ty::I64, al.shift)}) : m0;
            Inst* a0 = pb.make(Op::Add, Ty::I64, {al.base, ix});
            if (al.off) a0 = pb.make(Op::Add, Ty::I64, {a0, pb.constant(Ty::I64, al.off)});
            Inst* l0 = pb.load(l->ty, l->mem, a0, l->mem_signed);
            Inst* v = IRBuilder(f).at_index(b, 0).make(Op::Phi, l->ty);
            Inst* next = lq;
            if (c) {
                auto bb = IRBuilder(f).before_terminator(b);
                next = q_true ? bb.make(Op::Select, l->ty, {c, lq, v}) : bb.make(Op::Select, l->ty, {c, v, lq});
            }
            set_operands(v, back == 0 ? OpList{next, l0} : OpList{l0, next});
            for (Inst* i : insts_of(f)) replace_operand(i, l, v);
            any = true;
        }
    }
    return any;
}

static bool choose_addends(Function& f) {
    bool any = false;
    for (Block* b : f.blocks) {
        if (b->preds.size() != 2 || (b->preds[0] == b) == (b->preds[1] == b)) continue;
        usize back = b->preds[0] == b ? 0 : 1;
        for (usize k = 0; k < b->insts.size() && b->insts[k]->op == Op::Phi; ++k) {
            Inst* p = b->insts[k];
            Inst* u = p->ops[back];
            if (p->ty != Ty::I64 || u->op != Op::Select || u->block != b || (u->ops[1] == p) == (u->ops[2] == p))
                continue;
            bool on_true = u->ops[2] == p;
            Inst* a = u->ops[on_true ? 1 : 2];
            if (a->op != Op::Add || a->block != b || (a->ops[0] == p) == (a->ops[1] == p)) continue;
            Inst* x = a->ops[a->ops[0] == p ? 1 : 0];
            Inst* c = u->ops[0];
            if (x->block != b || c->block != b || !is_int_compare(c->op) || uses_in(f, a) != 1 || uses_in(f, p) != 2)
                continue;
            bool ext = (x->op == Op::SExt || x->op == Op::ZExt) && x->ops[0]->ty == Ty::I32;
            Inst* v = ext ? x->ops[0] : x;
            Inst* zero = IRBuilder(f).entry_const(v->ty, 0);
            auto ib = IRBuilder(f).at_index(b, b->index_of(u));
            Inst* s = ib.make(Op::Select, v->ty, on_true ? InitList<Inst*>{c, v, zero} : InitList<Inst*>{c, zero, v});
            if (ext) s = ib.make(x->op, Ty::I64, {s});
            u->set_op(Op::Add);
            set_operands(u, {p, s});
            any = true;
        }
    }
    return any;
}

static bool merge_second_counters(Function& f) {
    Replacer rp(f);
    bool any = false;
    for (Block* b : f.blocks) {
        CountedLoop c;
        if (!counted_loop(b, c)) continue;
        bool walk = c.cmp->op == Op::Ne;
        if (c.next->ty != Ty::I64 || (walk ? c.step <= 0 : c.step != 1)) continue;
        Inst *next = c.next, *iv = c.iv, *i0 = c.start;
        Block* pre = c.pre;
        usize back = c.back_idx;
        usize first = b->count_leading(Op::Phi);
        for (usize k = 0; k < first; ++k) {
            Inst* j = b->insts[k];
            Inst* jn = j->ops[back];
            if (j == iv || j->ty != Ty::I64 || jn->op != Op::Add || jn->block != b || jn->ops[0] != j
                || !jn->ops[1]->is_const())
                continue;
            i64 s = jn->ops[1]->imm;
            int sh = s == 1 ? 0 : s == 2 ? 1 : s == 4 ? 2 : s == 8 ? 3 : -1;
            if (walk) sh = s == next->ops[1]->imm ? 0 : -1;
            if (sh < 0) continue;
            Inst* d = j->ops[1 - back];
            auto pb = IRBuilder(f).before_terminator(pre);
            if (walk) {
                d = pb.make(Op::Sub, Ty::I64, {d, i0});
            } else if (!i0->is_const(0)) {
                Inst* scaled = sh ? pb.make(Op::Shl, Ty::I64, {i0, pb.entry_const(Ty::I64, sh)}) : i0;
                d = pb.make(Op::Sub, Ty::I64, {d, scaled});
            }
            auto bb = IRBuilder(f).at(b, first);
            Inst* jr =
                bb.make(Op::Add, Ty::I64, {d, sh ? bb.make(Op::Shl, Ty::I64, {iv, bb.entry_const(Ty::I64, sh)}) : iv});
            rp.set(j, jr), any = true;
            b->erase_at(k--);
            --first;
        }
    }
    if (any) rp.apply(f);
    return any;
}

struct FlatLoop {
    Block *h = nullptr, *t = nullptr, *e = nullptr, *j = nullptr;
    Inst *br = nullptr, *cond = nullptr, *cond2 = nullptr;
    Vec<Inst*> tins, eins, jphis, jrest;
    Inst *tbr = nullptr, *ebr = nullptr;
    Vec<OpList> phi_ops;
    BlockList hsuccs;
};

static bool mask_compare(const Inst* c) {
    return ((c->op >= Op::Eq && c->op <= Op::Sge) || is_fcompare(c->op)) && c->ty == Ty::I32;
}

static bool flatten_loop(Block* h, FlatLoop& fl, Vec<u8>& arm, usize n_ids) {
    if (h->preds.size() != 2 || h->succs.size() != 2) return false;
    Inst* br = h->terminator();
    if (!br || br->op != Op::CondBr) return false;
    Inst* c = br->ops[0];
    Inst* c2 = nullptr;
    if ((c->op == Op::And || c->op == Op::Or) && c->block == h && mask_compare(c->ops[0]) && mask_compare(c->ops[1])
        && c->ops[0]->block == h && c->ops[1]->block == h && (c->ops[0]->op >= Op::FEq) == (c->ops[1]->op >= Op::FEq)) {
        c2 = c->ops[1];
        c = c->ops[0];
    }
    if (!mask_compare(c) || c->block != h) return false;
    Block* s0 = h->succs[0];
    Block* s1 = h->succs[1];
    if (s0 == s1 || s0 == h || s1 == h) return false;
    usize mem = 0;
    auto is_arm = [&](Block* x) {
        if (x->preds.size() != 1 || x->succs.size() != 1 || x->succs[0] == h || x->insts.size() > 16) return false;
        for (Inst* i : x->insts) {
            if (i == x->insts.back()) return i->op == Op::Br;
            if (i->op == Op::Phi || (has_side_effects(i->op) && i->op != Op::Store) || (rounding_math && raises_fp_flag(i)))
                return false;
            mem += i->op == Op::Load || i->op == Op::Store;
        }
        return false;
    };
    Block *t = nullptr, *e = nullptr, *j = nullptr;
    bool a0 = is_arm(s0), a1 = is_arm(s1);
    if (a0 && a1 && s0->succs[0] == s1->succs[0]) t = s0, e = s1, j = s0->succs[0];
    else if (a0 && s0->succs[0] == s1) t = s0, j = s1;
    else if (a1 && s1->succs[0] == s0) e = s1, j = s0;
    else return false;
    bool f64_phi = false;
    for (Inst* phi : j->phis()) f64_phi |= phi->ty == Ty::F64;
    if ((!mem && !f64_phi) || j == h || j->preds.size() != 2
        || j->succs.size() != 2 || j->succs[0] != h
        || j->succs[1] == h || (h->preds[0] == j) == (h->preds[1] == j))
        return false;
    Inst* jt = j->terminator();
    if (!jt || jt->op != Op::CondBr) return false;
    Inst* cmp = jt->ops[0];
    if ((cmp->op != Op::Slt && cmp->op != Op::Ult && cmp->op != Op::Ne) || cmp->block != j
        || cmp->ops[0]->op != Op::Add || cmp->ops[0]->ops[0]->op != Op::Phi || cmp->ops[0]->ops[0]->block != h)
        return false;
    bool fp = c->op >= Op::FEq;
    Ty lane = Ty::None;
    for (Block* x : {h, t, e, j}) {
        if (!x) continue;
        for (Inst* i : x->insts) {
            if (c2 && i != br && contains(i->ops, br->ops[0])) return false;
            if (i->op != Op::Load && i->op != Op::Store) {
                if (has_side_effects(i->op) && !is_terminator(i->op)) return false;
                continue;
            }
            if (lane == Ty::None) lane = i->mem;
            if (i->mem != lane || (fp ? lane != Ty::F64 && lane != Ty::F32 : lane != Ty::I32 && lane != Ty::I64)) return false;
        }
    }
    usize kt = pred_index(j, t ? t : h), ke = pred_index(j, e ? e : h);
    if (kt == SIZE_MAX || ke == SIZE_MAX || kt == ke) return false;
    fl = FlatLoop{};
    fl.h = h, fl.t = t, fl.e = e, fl.j = j, fl.br = br, fl.cond = c, fl.cond2 = c2;
    if (arm.size() < n_ids) arm.resize(n_ids, 0);
    h->take_last();
    auto take = [&](Inst* i, u8 side) {
        i->block = h;
        h->append(i);
        arm[i->id] = side;
    };
    if (c2) arm[br->ops[0]->id] = 4;
    if (t) {
        fl.tbr = t->take_last();
        fl.tins = t->insts;
        t->truncate(0);
        for (Inst* i : fl.tins) take(i, 1);
    }
    if (e) {
        fl.ebr = e->take_last();
        fl.eins = e->insts;
        e->truncate(0);
        for (Inst* i : fl.eins) take(i, 2);
    }
    for (Inst* i : j->insts) (i->op == Op::Phi ? fl.jphis : fl.jrest).push_back(i);
    j->truncate(0);
    for (Inst* phi : fl.jphis) {
        fl.phi_ops.push_back(phi->ops);
        set_operands(phi, {br->ops[0], phi->ops[kt], phi->ops[ke]});
        phi->op = Op::Select;
        take(phi, 0);
    }
    for (Inst* i : fl.jrest) take(i, 0);
    fl.hsuccs = h->succs.list();
    h->succs = j->succs.list();
    j->succs[1]->preds.replace(j, h);
    h->preds.replace(j, h);
    return true;
}

static void unflatten_loop(FlatLoop& fl, Vec<u8>& arm) {
    Block* h = fl.h;
    Block* j = fl.j;
    usize tail = fl.tins.size() + fl.eins.size() + fl.jphis.size() + fl.jrest.size();
    h->erase_range(h->insts.size() - tail, tail);
    h->append(fl.br);
    if (fl.cond2) arm[fl.br->ops[0]->id] = 0;
    auto give = [&](Block* b, const Vec<Inst*>& from, Inst* br) {
        for (Inst* i : from) {
            i->block = b;
            b->append(i);
            arm[i->id] = 0;
        }
        if (br) b->append(br);
    };
    if (fl.t) give(fl.t, fl.tins, fl.tbr);
    if (fl.e) give(fl.e, fl.eins, fl.ebr);
    for (usize k = 0; k < fl.jphis.size(); ++k) {
        fl.jphis[k]->op = Op::Phi;
        set_operands(fl.jphis[k], fl.phi_ops[k]);
    }
    give(j, fl.jphis, nullptr);
    give(j, fl.jrest, nullptr);
    Block* x = h->succs[1];
    h->succs = fl.hsuccs;
    x->preds.replace(h, j);
    h->preds.replace(h, j);
}

struct ValueChain {
    Block *h = nullptr, *t = nullptr, *y = nullptr, *z = nullptr, *j = nullptr;
    Inst* tbr = nullptr;
    usize hy = 0, iy = 0, iz = 0;
    Vec<Inst*> phis;
    Vec<Inst*> zops;
    Vec<Inst*> sels;
    BlockList ypreds, tsuccs;
    OpList tops;
    Inst *wide = nullptr, *wide_phi = nullptr;
    Op wide_op = Op::ZExt;
    Vec<Inst*> wide_consts;
};

static bool unchain_value_test(Function& f, Block* h, ValueChain& vc) {
    if (h->preds.size() != 2 || h->succs.size() != 2) return false;
    Inst* br = h->terminator();
    if (!br || br->op != Op::CondBr || !mask_compare(br->ops[0])) return false;
    auto empty_to = [](Block* x) -> Block* {
        return x->insts.size() == 1 && x->insts[0]->op == Op::Br && x->succs.size() == 1 ? x->succs[0] : nullptr;
    };
    for (usize k = 0; k < 2; ++k) {
        Block* t = h->succs[k];
        Block* y = h->succs[1 - k];
        if (t == y || t == h || y == h || t->preds.size() != 1 || t->succs.size() != 2 || y->preds.size() != 2) continue;
        Inst* tbr = t->terminator();
        if (!tbr || tbr->op != Op::CondBr || !mask_compare(tbr->ops[0]) || tbr->ops[0]->block != t) continue;
        usize ty = t->succs[0] == y ? 0 : t->succs[1] == y ? 1 : SIZE_MAX;
        if (ty == SIZE_MAX) continue;
        Block* z = t->succs[1 - ty];
        Block* j = empty_to(y);
        if (!j || z == y || z->preds.size() != 1 || empty_to(z) != j || j == h || j->preds.size() != 2) continue;
        if (t->insts.size() > 16) continue;
        bool ok = true;
        for (Inst* i : t->insts)
            if (i != tbr && (i->op == Op::Phi || (has_side_effects(i->op) && i->op != Op::Load))) ok = false;
        usize iy = pred_index(j, y), iz = pred_index(j, z);
        if (!ok || iy == SIZE_MAX || iz == SIZE_MAX) continue;
        vc = ValueChain{};
        for (Inst* phi : j->phis()) {
            Inst* vy = phi->ops[iy];
            Inst* vz = phi->ops[iz];
            if (phi->ty != Ty::I32 || vy->op != Op::Const || vz->op != Op::Const) {
                ok = false;
                break;
            }
            vc.phis.push_back(phi);
        }
        if (!ok || vc.phis.empty()) continue;
        vc.h = h, vc.t = t, vc.y = y, vc.z = z, vc.j = j, vc.tbr = tbr, vc.hy = 1 - k, vc.iy = iy, vc.iz = iz;
        IRBuilder ib(f);
        Inst* c2 = tbr->ops[0];
        if (c2->ops[0]->ty == Ty::I64 && vc.phis.size() == 1 && j->insts.size() > 1) {
            Inst* p = vc.phis[0];
            Inst* e = j->insts[1];
            if (uses_in(f, p) != 1 || j->insts[0] != p || (e->op != Op::ZExt && e->op != Op::SExt) || e->ops[0] != p || e->ty != Ty::I64) continue;
            auto k64 = [&](Inst* c) {
                Inst* r = ib.entry_const(Ty::I64, e->op == Op::ZExt ? i64(u32(c->imm))
                                                                    : i64(i32(c->imm)));
                vc.wide_consts.push_back(r);
                return r;
            };
            Inst* vy = k64(p->ops[iy]);
            Inst* vz = k64(p->ops[iz]);
            Inst* sel = ib.before(tbr).select(c2, ty ? vz : vy, ty ? vy : vz);
            vc.sels.push_back(sel);
            vc.wide = e, vc.wide_phi = p, vc.wide_op = e->op;
            e->op = Op::Phi;
            set_operands(e, p->ops);
            set_operand(e, iy, vy);
            set_operand(e, iz, sel);
            j->erase_at(0);
            vc.phis.clear();
        }
        for (Inst* phi : vc.phis) {
            Inst* vy = phi->ops[iy];
            Inst* vz = phi->ops[iz];
            Inst* sel = ib.before(tbr).select(tbr->ops[0], ty ? vz : vy, ty ? vy : vz);
            vc.zops.push_back(vz);
            vc.sels.push_back(sel);
            set_operand(phi, iz, sel);
        }
        vc.ypreds = y->preds.list();
        vc.tsuccs = t->succs.list();
        vc.tops = tbr->ops;
        h->succs.set(vc.hy, j);
        tbr->op = Op::Br;
        truncate_operands(tbr, 0);
        t->succs = BlockList{j};
        j->preds.set(iy, h);
        j->preds.set(iz, t);
        y->preds = BlockList{};
        y->succs = BlockList{};
        z->preds = BlockList{};
        z->succs = BlockList{};
        return true;
    }
    return false;
}

static void rechain_value_test(Function& f, ValueChain& vc) {
    for (usize k = 0; k < vc.phis.size(); ++k) set_operand(vc.phis[k], vc.iz, vc.zops[k]);
    vc.t->erase_if([&](Inst* i) { return contains(vc.sels, i); });
    if (vc.wide) {
        vc.wide->op = vc.wide_op;
        set_operands(vc.wide, {vc.wide_phi});
        vc.j->insert_at(0, vc.wide_phi);
        Block* entry = f.blocks[0];
        entry->erase_if([&](Inst* i) {
            return contains(vc.wide_consts, i);
        });
    }
    vc.h->succs.set(vc.hy, vc.y);
    vc.tbr->op = Op::CondBr;
    set_operands(vc.tbr, vc.tops);
    vc.t->succs = vc.tsuccs;
    vc.j->preds.set(vc.iy, vc.y);
    vc.j->preds.set(vc.iz, vc.z);
    vc.y->preds = vc.ypreds;
    vc.y->succs = BlockList{vc.j};
    vc.z->preds = BlockList{vc.t};
    vc.z->succs = BlockList{vc.j};
}

struct LoopRewriteUndo {
    Block *b = nullptr, *pre = nullptr;
    Vec<Inst*> insts, pre_insts;
    struct Operand {
        Inst* inst;
        usize k;
        Inst* old;
    };
    Vec<Operand> ops;
    Inst *br = nullptr, *old_cond = nullptr;
    void reset(Block* blk, Block* pre, Inst* t, Inst* cmp) {
        b = blk, this->pre = pre, insts = blk->insts, pre_insts = pre->insts, br = t, old_cond = cmp;
        ops.clear();
    }
};

struct CallsInLoops {
    int known = -1;
    bool operator()(const Function& f) {
        if (known >= 0) return known != 0;
        known = 0;
        Vec<Block*> blocks;
        i32 ids = 0;
        for (Block* b : f.blocks) {
            ids = max(ids, b->id + 1);
            if (any_of(b->insts, [](const Inst* i) { return i->op == Op::Call; }))
                blocks.push_back(b);
        }
        Vec<u8> seen(usize(ids), 0);
        for (Block* c : blocks) {
            std::fill(seen.begin(), seen.end(), 0);
            Vec<Block*> work(c->succs.begin(), c->succs.end());
            while (!work.empty()) {
                Block* x = take_back(work);
                if (x == c) return known = 1, true;
                if (!exchange(seen[x->id], 1))
                    work.insert(work.end(), x->succs.begin(), x->succs.end());
            }
        }
        return false;
    }
};

struct SelfCounter {
    Inst *t, *cmp, *i, *i1;
    Block* pre;
    usize back, pre_idx;
    i64 step;
};
static bool self_counted_loop(Block* b, SelfCounter& sc) {
    CountedLoop c;
    if (!self_loop(b, c)) return false;
    Inst* t = b->terminator();
    Inst* cmp = t->ops[0];
    if (!is_compare(cmp->op) || cmp->block != b || cmp->ops[1]->block == b) return false;
    Inst* i1 = cmp->ops[0];
    if (i1->op != Op::Add || i1->ty != Ty::I32 || !i1->ops[1]->is_const()) return false;
    Inst* i = i1->ops[0];
    if (i->op != Op::Phi || i->block != b || i->ops[c.back_idx] != i1) return false;
    sc = {t, cmp, i, i1, c.pre, c.back_idx, c.pre_idx, i1->ops[1]->imm};
    return true;
}

static bool down_counted_loop(Function& f, Block* b, const SelfCounter& sc, LoopRewriteUndo& dl) {
    if (sc.step != -1 || sc.cmp->op != Op::Ne || !sc.cmp->ops[1]->is_const() || sc.cmp->ops[1]->imm != 0) return false;
    Inst *t = sc.t, *cmp = sc.cmp, *n = sc.i, *n1 = sc.i1;
    Block* pre = sc.pre;
    usize back = sc.back, pre_idx = sc.pre_idx;
    struct Ptr {
        Inst *p, *p1;
        i64 size;
    };
    Vec<Ptr> ptrs;
    usize mem = 0;
    for (Inst* i : b->insts) {
        if (i->op != Op::Phi || i == n) continue;
        Inst* p1 = i->ops[back];
        if (i->ty != Ty::I64 || p1->op != Op::Add || p1->block != b || p1->ops[0] != i || !p1->ops[1]->is_const())
            continue;
        i64 sz = p1->ops[1]->imm;
        if (sz != -1 && sz != -2 && sz != -4 && sz != -8) return false;
        ptrs.push_back({i, p1, -sz});
    }
    if (ptrs.empty()) return false;
    for (Block* x : f.blocks)
        for (Inst* i : x->insts)
            for (usize k = 0; k < i->ops.size(); ++k) {
                Inst* o = i->ops[k];
                if (o == n || o == n1 || o == cmp) {
                    if (!(x == b && (i == n || i == n1 || i == cmp || i == t))) return false;
                    continue;
                }
                for (const Ptr& q : ptrs)
                    if (o == q.p || o == q.p1) {
                        bool own = x == b && (i == q.p || i == q.p1);
                        bool access = x == b && k == 0 && (i->op == Op::Load || i->op == Op::Store)
                            && i64(ty_size(i->mem)) == q.size
                            && !(i->op == Op::Store && (i->ops[1] == q.p || i->ops[1] == q.p1));
                        if (!own && !access) return false;
                        mem += access;
                    }
            }
    if (!mem) return false;
    dl.reset(b, pre, t, cmp);
    auto pb = IRBuilder(f).before_terminator(pre);
    Inst* trip = pb.make(
        Op::Add, Ty::I64,
        {pb.make(Op::ZExt, Ty::I64, {pb.make(Op::Add, Ty::I32, {n->ops[pre_idx], pb.entry_const(Ty::I32, -1)})}),
         pb.entry_const(Ty::I64, 1)}
    );
    Vec<Inst*> keep;
    for (Inst* i : b->insts) {
        bool old = i == n || i == n1 || i == cmp;
        for (const Ptr& q : ptrs) old |= i == q.p || i == q.p1;
        if (!old) keep.push_back(i);
    }
    b->set_insts(keep);
    usize first = b->count_leading(Op::Phi);
    Inst* iv = IRBuilder(f).at_index(b, 0).make(Op::Phi, Ty::I64);
    ++first;
    auto bb = IRBuilder(f).at_index(b, first);
    Vec<Pair<i64, Inst*>> shifted;
    auto offset = [&](i64 sz) {
        for (auto [z, sh] : shifted)
            if (z == sz) return sh;
        int lg = sz == 1 ? 0 : sz == 2 ? 1 : sz == 4 ? 2 : 3;
        Inst* sh = lg ? bb.make(Op::Shl, Ty::I64, {iv, bb.entry_const(Ty::I64, lg)}) : iv;
        shifted.push_back({sz, sh});
        return sh;
    };
    for (const Ptr& q : ptrs) {
        Inst* p0 = q.p->ops[pre_idx];
        Inst* pm = pb.make(Op::Add, Ty::I64, {p0, pb.entry_const(Ty::I64, -q.size)});
        Inst* a0 = nullptr;
        Inst* a1 = nullptr;
        Vec<Inst*> accesses;
        for (Inst* i : b->insts)
            if ((i->op == Op::Load || i->op == Op::Store) && (i->ops[0] == q.p || i->ops[0] == q.p1))
                accesses.push_back(i);
        for (Inst* i : accesses) {
            Inst*& a = i->ops[0] == q.p ? a0 : a1;
            if (!a) a = bb.make(Op::Sub, Ty::I64, {i->ops[0] == q.p ? p0 : pm, offset(q.size)});
            dl.ops.push_back({i, 0, i->ops[0]});
            set_operand(i, 0, a);
        }
    }
    Inst* i1 = IRBuilder(f).before_terminator(b).make(Op::Add, Ty::I64, {iv, IRBuilder(f).entry_const(Ty::I64, 1)});
    Inst* c = IRBuilder(f).before_terminator(b).make(Op::Slt, Ty::I32, {i1, trip});
    set_operands(iv, back == 0 ? OpList{i1, IRBuilder(f).entry_const(Ty::I64, 0)} : OpList{IRBuilder(f).entry_const(Ty::I64, 0), i1});
    set_operand(t, 0, c);
    return true;
}

static void undo_loop_rewrite(const LoopRewriteUndo& dl) {
    dl.b->set_insts(dl.insts);
    dl.pre->set_insts(dl.pre_insts);
    for (const LoopRewriteUndo::Operand& o : dl.ops) set_operand(o.inst, o.k, o.old);
    set_operand(dl.br, 0, dl.old_cond);
}

static bool capped_short(const Inst* n, const Inst* s0, bool sgn) {
    if (!s0->is_const()) return false;
    auto low = [&](const Inst* k) {
        return k->is_const() && (sgn ? k->imm - s0->imm : i64{u32(k->imm)} - u32(s0->imm)) < 32;
    };
    if (n->op != Op::Select) return low(n);
    const Inst* g = n->ops[0];
    Op lt = sgn ? Op::Slt : Op::Ult, le = sgn ? Op::Sle : Op::Ule, gt = sgn ? Op::Sgt : Op::Ugt, ge = sgn ? Op::Sge : Op::Uge;
    bool min = g->ops.size() == 2
        && (((g->op == lt || g->op == le) && g->ops[0] == n->ops[1] && g->ops[1] == n->ops[2])
            || ((g->op == gt || g->op == ge) && g->ops[0] == n->ops[2] && g->ops[1] == n->ops[1]));
    return min && (low(n->ops[1]) || low(n->ops[2]));
}

static bool widen_constant_counter(
    Function& f, Block* b, const SelfCounter& sc, LoopRewriteUndo& dl, CallsInLoops& calls_in_loops
) {
    if (sc.step != 1 || (sc.cmp->op != Op::Ult && sc.cmp->op != Op::Slt)) return false;
    Inst *t = sc.t, *cmp = sc.cmp, *i = sc.i, *i1 = sc.i1;
    usize back = sc.back;
    Inst* s0 = i->ops[sc.pre_idx];
    bool var = !cmp->ops[1]->is_const();
    if (var && (cmp->op != Op::Ult || !s0->is_const() || s0->imm < 0 || s0->imm >= 0xFFFFFFFFLL || capped_short(cmp->ops[1], s0, false)))
        return false;
    i64 n = var ? 0 : cmp->ops[1]->imm;
    if (!var && (!s0->is_const() || s0->imm < 0 || s0->imm >= n || n >= (i64{1} << 31) || n - s0->imm < 32))
        return false;
    Vec<Inst*> exts, vals;
    for (Block* x : f.blocks)
        for (Inst* u : x->insts)
            for (Inst* o : u->ops) {
                if (o == i1 && !(x == b && (u == cmp || u == i))) return false;
                if (o != i || u == i1) continue;
                if (x != b) return false;
                if ((u->op != Op::ZExt && (u->op != Op::SExt || var)) || u->ty != Ty::I64) vals.push_back(u);
                else exts.push_back(u);
            }
    if (exts.empty()) return false;
    for (Block* x : f.blocks)
        for (Inst* u : x->insts)
            for (Inst* o : u->ops)
                if ((o == cmp && u != t) || (x != b && contains(exts, o)))
                    return false;
    if (!vals.empty() && calls_in_loops(f)) return false;
    dl.reset(b, sc.pre, t, cmp);
    Vec<Inst*> keep;
    for (Inst* x : b->insts)
        if (x != i && x != i1 && x != cmp && !contains(exts, x)) keep.push_back(x);
    b->set_insts(keep);
    IRBuilder ib(f);
    Inst* j = ib.at_index(b, 0).make(Op::Phi, Ty::I64);
    Inst* j1 = ib.before_terminator(b).make(Op::Add, Ty::I64, {j, ib.entry_const(Ty::I64, 1)});
    Inst* bound = var ? ib.before_terminator(sc.pre).make(Op::ZExt, Ty::I64, {cmp->ops[1]}) : ib.entry_const(Ty::I64, n);
    Inst* c = ib.before_terminator(b).make(Op::Slt, Ty::I32, {j1, bound});
    set_operands(j, back == 0 ? OpList{j1, ib.entry_const(Ty::I64, s0->imm)} : OpList{ib.entry_const(Ty::I64, s0->imm), j1});
    for (Inst* u : b->insts)
        for (usize k = 0; k < u->ops.size(); ++k)
            if (contains(exts, u->ops[k])) {
                dl.ops.push_back({u, k, u->ops[k]});
                set_operand(u, k, j);
            }
    Inst* tr = vals.empty() ? nullptr : ib.at_index(b, b->count_leading(Op::Phi)).make(Op::Trunc, Ty::I32, {j});
    for (Inst* u : vals)
        for (usize k = 0; k < u->ops.size(); ++k)
            if (u->ops[k] == i) dl.ops.push_back({u, k, i}), set_operand(u, k, tr);
    set_operand(t, 0, c);
    return true;
}

static bool index_counted_loop(
    Function& f, Block* b, const SelfCounter& sc, LoopRewriteUndo& dl, CallsInLoops& calls_in_loops, UseTable& ut
) {
    if (sc.step != 1 || (sc.cmp->op != Op::Ult && sc.cmp->op != Op::Slt)) return false;
    Inst *t = sc.t, *cmp = sc.cmp, *i = sc.i, *i1 = sc.i1;
    Inst *s0 = i->ops[sc.pre_idx], *n = cmp->ops[1];
    bool sgn = cmp->op == Op::Slt;
    if (n->ty != Ty::I32 || (sgn && !i1->nsw)) return false;
    if (!sgn && !entry_decides(sc.pre, false, [&](const Inst* g, bool taken) {
            return taken && g->op == Op::Ult && g->ops[0] == s0 && g->ops[1] == n ? 1 : -1;
        }))
        return false;
    if (capped_short(n, s0, sgn)) return false;
    if (ut.uses(f, i1) != 2 || ut.outside(f, i1) || ut.uses(f, cmp) != 1 || ut.outside(f, i)) return false;
    bool valued = ut.uses(f, i) >= 2;
    if (!valued || (s0->is_const() && calls_in_loops(f))) return false;
    dl.reset(b, sc.pre, t, cmp);
    b->erase_inst(cmp);
    IRBuilder ib(f);
    Inst* j = ib.at_index(b, 0).make(Op::Phi, Ty::I64);
    Inst* j1 = ib.before_terminator(b).make(Op::Add, Ty::I64, {j, ib.entry_const(Ty::I64, 1)});
    Op ext = sgn ? Op::SExt : Op::ZExt;
    IRBuilder pb = ib.before_terminator(sc.pre);
    bool own = s0->is_const();
    Inst* bound = pb.make(ext, Ty::I64, {n});
    if (!own) bound = pb.make(Op::Sub, Ty::I64, {bound, pb.make(ext, Ty::I64, {s0})});
    Inst* c = ib.before_terminator(b).make(Op::Slt, Ty::I32, {j1, bound});
    Inst* j0 = ib.entry_const(Ty::I64, own ? (sgn ? s0->imm : i64(u32(s0->imm))) : 0);
    set_operands(j, sc.back == 0 ? OpList{j1, j0} : OpList{j0, j1});
    set_operand(t, 0, c);
    if (!own) return true;
    auto is_ext = [&](const Inst* x) { return x->op == ext && x->ty == Ty::I64 && x->ops[0] == i; };
    Vec<Inst*> live;
    if (any_of(b->insts, is_ext))
        for (Block* x : f.blocks)
            for (Inst* u : x->insts)
                for (usize k = 0; k < u->ops.size(); ++k)
                    if (is_ext(u->ops[k])) {
                        if (x != b) live.push_back(u->ops[k]);
                        else dl.ops.push_back({u, k, u->ops[k]}), set_operand(u, k, j);
                    }
    Vec<Inst*> keep;
    for (Inst* x : b->insts)
        if (x != i && x != i1 && (!is_ext(x) || contains(live, x))) keep.push_back(x);
    b->set_insts(keep);
    Inst* tr = nullptr;
    for (Inst* u : keep)
        for (usize k = 0; k < u->ops.size(); ++k)
            if (u->ops[k] == i) {
                if (!tr) tr = ib.at_index(b, b->count_leading(Op::Phi)).make(Op::Trunc, Ty::I32, {j});
                dl.ops.push_back({u, k, i}), set_operand(u, k, tr);
            }
    return true;
}

class SadVectorizer {
   public:
    SadVectorizer(Function& f, bool wide) : f_(f), wide_(wide) {}
    bool run() {
        return each_loop_block(f_, [&](Block* b) { return run_block(b); });
    }
    bool run_block(Block* b) {
        CountedLoop c;
        if (!match(b, c)) return false;
        if (Facts::on) [[unlikely]] Facts::vectorized(f_, b, "sum of absolute differences");
        return transform(c), true;
    }

   private:
    Function& f_;
    IRBuilder ib_{f_};
    i64 vb_ = 16;
    Inst *r_ = nullptr, *r1_ = nullptr, *xa_ = nullptr, *xb_ = nullptr, *m_ = nullptr, *m1_ = nullptr;
    Inst* rn_ = nullptr;
    Inst* tr_ = nullptr;
    bool wide_, max_ = false;
    Ty vt_ = Ty::V128;

    static Pair<Inst*, Inst*> base_of(Inst* a, const CountedLoop& c) {
        if (Inst* x = walk_offset(a, c.iv, c.body)) return {x, nullptr};
        for (usize s = 0; s < 2 && a->op == Op::Add; ++s)
            if (Inst* t = a->ops[1 - s]; a->ops[s]->block != c.body && t->block == c.body)
                if (Inst* r = walk_offset(t, c.iv, c.body)) return {a->ops[s], r};
        return {};
    }
    bool byte_at(const Inst* x, const CountedLoop& c) const {
        if (x->op != Op::Load || x->mem != Ty::I8 || x->mem_signed || x->ty != Ty::I32 || x->block != c.body) return false;
        return x->ops[0]->block == c.body && base_of(x->ops[0], c).first;
    }

    bool match(Block* b, CountedLoop& c) {
        if (!counted_loop(b, c) || (c.cmp->op != Op::Slt && c.cmp->op != Op::Ult) || c.next->ty != Ty::I64
            || c.step != 1 || c.bound->ty != Ty::I64 || tiny_trip(c.start, c.bound))
            return false;
        i64 n = c.start->is_const() && c.bound->is_const() ? c.bound->imm - c.start->imm : INT64_MAX;
        vb_ = n < 16 ? 8 : wide_ && n >= 32 ? 32 : 16;
        vt_ = vb_ == 32 ? Ty::V256 : Ty::V128;
        r_ = m_ = rn_ = nullptr;
        Inst* w = nullptr;
        for (Inst* i : b->insts) {
            if (i->op != Op::Phi || i == c.iv) continue;
            Inst* u = i->ops[c.back_idx];
            if ((i->ty != Ty::I32 && i->ty != Ty::I64) || u->block != b) return false;
            Inst* a = u;
            if ((u->op == Op::ZExt8 || u->op == Op::SExt8 || u->op == Op::ZExt16 || u->op == Op::SExt16) && u->ty == i->ty
                && u->ops[0]->op == Op::Add && u->ops[0]->ty == i->ty && u->ops[0]->block == b)
                a = u->ops[0];
            Inst* v = nullptr;
            if (a->op == Op::Add && !r_ && (a->ops[0] == i) != (a->ops[1] == i)) {
                r_ = i, r1_ = u, rn_ = a == u ? nullptr : a, v = a->ops[a->ops[0] == i ? 1 : 0];
            } else if (u->op == Op::Select && !m_ && (u->ops[1] == i) != (u->ops[2] == i)) {
                Inst* cm = u->ops[0];
                v = u->ops[u->ops[1] == i ? 2 : 1];
                if (cm->block != b || cm->ops.size() != 2 || !((cm->ops[0] == u->ops[1] && cm->ops[1] == u->ops[2])
                                                               || (cm->ops[0] == u->ops[2] && cm->ops[1] == u->ops[1])))
                    return false;
                int dir = cm->op == Op::Sgt || cm->op == Op::Sge || cm->op == Op::Ugt || cm->op == Op::Uge ? 1
                        : cm->op == Op::Slt || cm->op == Op::Sle || cm->op == Op::Ult || cm->op == Op::Ule ? -1
                                                                                                           : 0;
                if (!dir) return false;
                m_ = i, m1_ = u, max_ = (cm->ops[0] == u->ops[1]) == (dir > 0);
            } else {
                return false;
            }
            if (w && v != w) return false;
            w = v;
        }
        if (!w || (m_ && vb_ == 8)) return false;
        Inst* ext = nullptr;
        if (w->ty == Ty::I64 && w->op != Op::Select) {
            if ((w->op != Op::SExt && w->op != Op::ZExt) || w->block != b) return false;
            ext = w;
            w = w->ops[0];
        }
        Vec<const Inst*> ok = {c.iv, c.next, c.cmp, b->terminator(), r_, r1_, rn_, m_, m1_, m1_ ? m1_->ops[0] : nullptr, ext, w};
        auto address = [&](Inst* a) {
            ok.push_back(a);
            if (base_of(a, c).second) ok.push_back(a->ops[a->ops[0]->block == b ? 0 : 1]);
        };
        if (!m_ && byte_at(w, c)) {
            xa_ = w, xb_ = nullptr;
            address(w->ops[0]);
        } else {
            if (w->block != b || w->op != Op::Select) return false;
            Inst* d = w->ops[0]->ops.empty() ? nullptr : w->ops[0]->ops[0];
            ok.insert(ok.end(), {w->ops[0], d});
            if (!d || d->op != Op::Sub || d->ty != Ty::I32 || d->block != b || !is_abs(w, d, ok)) return false;
            xa_ = d->ops[0], xb_ = d->ops[1];
            if (!byte_at(xa_, c) || !byte_at(xb_, c)) return false;
            ok.insert(ok.end(), {xa_, xb_});
            address(xa_->ops[0]), address(xb_->ops[0]);
        }
        tr_ = nullptr;
        for (Inst* i : b->insts)
            if (!contains(ok, i)) {
                if (tr_ || i->op != Op::Trunc || (i->ops[0] != r1_ && i->ops[0] != m1_)) return false;
                tr_ = i;
            }
        bool guarded = c.exit->preds.size() != 1;
        for (Block* x : f_.blocks)
            for (Inst* i : x->insts)
                for (Inst* o : i->ops)
                    if (x != b && o->block == b) {
                        bool sum = o == r1_ || o == m1_ || o == tr_;
                        if (!sum || (guarded && !(x == c.exit && i->op == Op::Phi))) return false;
                    }
        return true;
    }

    void transform(const CountedLoop& c) {
        Block* b = c.body;
        auto [g, v, m, gb, vb, mb] = VectorFrame(f_);
        enter_guard(c, g);
        Inst* trip = gb.make(Op::Sub, Ty::I64, {c.bound, c.start});
        Inst* ok = guard_trip_wrap(
            f_, g, gb.make(Op::Sge, Ty::I32, {trip, ib_.entry_const(Ty::I64, vb_)}), c.bound, c.start
        );
        if (c.cmp->op == Op::Ult) ok = and_nonnegative(f_, g, ok, c);
        gb.end(ok, v, b);
        auto splat = [&](i64 k) {
            Inst* z = gb.make(Op::Splat, vt_, {ib_.entry_const(Ty::I64, k)});
            z->mem = Ty::I64;
            return z;
        };
        Inst* jv = ib_.at_end(v).make(Op::Phi, Ty::I64);
        Inst* acc = r_ ? ib_.at_end(v).make(Op::Phi, vt_) : nullptr;
        Inst* macc = m_ ? ib_.at_end(v).make(Op::Phi, vt_) : nullptr;
        v->preds = {g, v};
        auto load = [&](Inst* x) {
            auto [base, row] = base_of(x->ops[0], c);
            Inst* a = vb.make(Op::Add, Ty::I64, {row ? gb.make(Op::Add, Ty::I64, {base, row}) : base, jv});
            if (vb_ != 8) return vb.load(vt_, vt_, a);
            Inst* l = vb.make(Op::Splat, vt_, {vb.load(Ty::I64, Ty::I64, a)});
            l->mem = Ty::I64, l->imm = splat_low_zero;
            return l;
        };
        i64 wide = vt_ == Ty::V256 ? vop_l256 | vop_d256 | vop_x256 | vop_y256 : 0;
        auto vop = [&](IRBuilder& at, Ty t, InitList<Inst*> ops, i64 enc) {
            Inst* h = at.make(Op::VOp, t, ops);
            h->imm = enc;
            return h;
        };
        Inst* la = load(xa_);
        Inst* lb = xb_ ? load(xb_) : splat(0);
        Vec<Inst*> outs, folded;
        Inst *acc1 = nullptr, *macc1 = nullptr;
        if (r_) {
            acc->mem = Ty::I64;
            Inst* sad = vb.make(Op::VSad, vt_, {la, lb});
            sad->mem = Ty::I8;
            acc1 = vb_ == 8 ? sad : vb.make(Op::Add, vt_, {acc, sad});
            if (vb_ != 8) acc1->mem = Ty::I64;
            set_operands(acc, {splat(0), acc1});
        }
        if (m_) {
            macc->mem = Ty::I8;
            Inst* ad = vop(vb, vt_, {vop(vb, vt_, {la, lb}, 0xD8 | wide), vop(vb, vt_, {lb, la}, 0xD8 | wide)}, 0xEB | wide);
            macc1 = vop(vb, vt_, {macc, ad}, (max_ ? 0xDE : 0xDA) | wide);
            set_operands(macc, {splat(max_ ? 0 : -1), macc1});
        }
        Inst* jv2 = vector_latch(f_, c, g, v, m, jv, vb_, c.bound, vb_ - 1);
        if (vb_ == 8) set_operand(v->terminator(), 0, ib_.entry_const(Ty::I32, 0));
        if (r_) {
            Inst* sum = vb_ == 8 ? mb.make(Op::VToInt, Ty::I64, {acc1}) : sum_i64_lanes(f_, m, acc1);
            if (vb_ == 8) sum->imm = i64(VToIntKind::Low64);
            if (r_->ty == Ty::I32) sum = mb.make(Op::Trunc, Ty::I32, {sum});
            Inst* r = mb.make(Op::Add, r_->ty, {r_->ops[c.pre_idx], sum});
            outs.push_back(r1_), folded.push_back(rn_ ? mb.make(r1_->op, r_->ty, {r}) : r);
        }
        if (m_) {
            Inst* h = macc1;
            i64 op = max_ ? 0xDE : 0xDA;
            if (vt_ == Ty::V256)
                h = vop(mb, Ty::V128, {vop(mb, Ty::V128, {h}, x86_vop_low128), vop(mb, Ty::V128, {h}, x86_vop_high128)}, op);
            for (i64 sh : {8, 4, 2, 1})
                h = vop(mb, Ty::V128, {h, vop(mb, Ty::V128, {h}, 0x73 | vop_ext_form | 3 << vop_ext_shift | vop_has_imm | sh << vop_imm_shift)}, op);
            Inst* e = mb.make(Op::VToInt, Ty::I32, {h});
            e->imm = i64(VToIntKind::Low32);
            e = mb.make(Op::And, Ty::I32, {e, ib_.entry_const(Ty::I32, 255)});
            if (m_->ty == Ty::I64) e = mb.make(Op::ZExt, Ty::I64, {e});
            Inst* m0 = m_->ops[c.pre_idx];
            auto as = [&](Inst* x) { return x == m_ ? m0 : e; };
            Inst* cm = m1_->ops[0];
            Inst* pick = mb.make(cm->op, Ty::I32, {as(cm->ops[0]), as(cm->ops[1])});
            outs.push_back(m1_), folded.push_back(mb.make(Op::Select, m_->ty, {pick, as(m1_->ops[1]), as(m1_->ops[2])}));
        }
        Vec<Inst*> phis_in = folded;
        if (tr_) {
            usize k = tr_->ops[0] == r1_ ? 0 : outs.size() - 1;
            outs.push_back(tr_), folded.push_back(mb.make(Op::Trunc, tr_->ty, {folded[k]}));
        }
        continue_scalar(f_, c, g, m, jv2, Op::Slt, c.bound);
        if (r_) add_operand(r_, phis_in[0]);
        if (m_) add_operand(m_, phis_in.back());
        join_exit(f_, c, m, outs, folded);
    }
};

class SearchVectorizer {
   public:
    SearchVectorizer(Function& f, bool wide) : f_(f), vb_(wide ? 32 : 16), vt_(wide ? Ty::V256 : Ty::V128) {}
    bool run() {
        return each_loop_block(f_, [&](Block* b) {
            if (!match(b)) return false;
            if (Facts::on) [[unlikely]] Facts::vectorized(f_, b, "search");
            return transform(), true;
        });
    }

   private:
    Function& f_;
    IRBuilder ib_{f_};
    i64 vb_;
    Block *h_ = nullptr, *latch_ = nullptr, *pre_ = nullptr;
    Inst *iv_ = nullptr, *base_ = nullptr, *load_ = nullptr, *key_ = nullptr, *bound_ = nullptr;
    usize pre_idx_ = 0;
    int shift_ = 0;
    Ty vt_;
    bool stop_eq_ = false;
    static constexpr int min_shift = 1;
    static constexpr i64 prologue_bytes = 64;
    Inst *lcmp_ = nullptr;
    Block* exit_ = nullptr;

    int address(Inst* a, Inst* v, Block* body, Inst** base) const {
        if (a->op != Op::Add || a->ty != Ty::I64) return -1;
        for (int k = 0; k < 2; ++k) {
            Inst* x = a->ops[1 - k];
            if (a->ops[k]->block == body) continue;
            if (x == v) return *base = a->ops[k], 0;
            if (x->op == Op::Shl && x->ops[0] == v && x->ops[1]->is_const() && x->ops[1]->imm >= 1 && x->ops[1]->imm <= 2)
                return *base = a->ops[k], int(x->ops[1]->imm);
        }
        return -1;
    }

    bool key_compare(Inst* c, bool* true_is_eq) {
        if ((c->op != Op::Eq && c->op != Op::Ne) || c->ops[0] != load_) return false;
        Inst* k = c->ops[1];
        if (k->block == h_ || (latch_ && k->block == latch_) || k->ty != Ty::I32) return false;
        if (shift_ < 2) {
            if (!k->is_const()) return false;
            i64 lo = load_->mem_signed ? -(i64{1} << (8 << shift_) >> 1) : 0;
            i64 hi = load_->mem_signed ? (i64{1} << (8 << shift_) >> 1) - 1 : (i64{1} << (8 << shift_)) - 1;
            if (k->imm < lo || k->imm > hi) return false;
        }
        key_ = k;
        *true_is_eq = c->op == Op::Eq;
        return true;
    }
    bool loaded(Inst* x, Inst* v, Block* body) {
        if (x->op != Op::Load || x->ty != Ty::I32 || (x->mem != Ty::I8 && x->mem != Ty::I16 && x->mem != Ty::I32))
            return false;
        int s = address(x->ops[0], v, body, &base_);
        if (s < 0 || s != shift_of(x->mem)) return false;
        shift_ = s;
        load_ = x;
        return true;
    }
    static int shift_of(Ty m) { return m == Ty::I8 ? 0 : m == Ty::I16 ? 1 : 2; }
    static bool only(Block* b, InitList<const Inst*> ok, const Inst* addr) {
        for (Inst* i : b->insts) {
            bool in = i == addr || (addr && i == addr->ops[0]) || (addr && i == addr->ops[1]);
            for (const Inst* o : ok) in |= i == o;
            if (!in) return false;
        }
        return true;
    }

    bool match(Block* b) {
        latch_ = nullptr;
        if (b->preds.size() != 2) return false;
        Inst* t = b->terminator();
        if (!t || t->op != Op::CondBr || b->succs.size() != 2) return false;
        if (b->preds[0] == b || b->preds[1] == b) return false;
        Block* l = nullptr;
        for (usize k = 0; k < 2; ++k)
            if (b->preds[k]->preds.size() == 1 && b->preds[k]->preds[0] == b) l = b->preds[k], pre_idx_ = 1 - k;
        if (!l || l->succs.size() != 2 || l->succs[0] != b) return false;
        pre_ = b->preds[pre_idx_];
        if (pre_ == b || pre_ == l || pre_->succs.size() != 1) return false;
        if (b->succs[0] != l && b->succs[1] != l) return false;
        Inst* i = nullptr;
        for (Inst* x : b->insts)
            if (x->op == Op::Phi) {
                if (i) return false;
                i = x;
            }
        if (!i || i->ty != Ty::I64) return false;
        usize li = pred_index(b, l);
        Inst* i1 = i->ops[li];
        Inst* lt = l->terminator();
        if (!lt || lt->op != Op::CondBr || i1->op != Op::Add || i1->block != l || i1->ops[0] != i
            || !i1->ops[1]->is_const(1))
            return false;
        Inst* lc = lt->ops[0];
        if (lc->op != Op::Slt || lc->block != l || lc->ops[0] != i1 || lc->ops[1]->block == l || lc->ops[1]->block == b
            || lc->ops[1]->ty != Ty::I64)
            return false;
        if (l->insts.size() != 3) return false;
        latch_ = l;
        lcmp_ = lc;
        exit_ = l->succs[1];
        if (exit_ == b || exit_ == l) return false;
        Inst* c = t->ops[0];
        if (c->block != b) return false;
        h_ = b;
        if (!loaded(c->ops[0], i, b) || shift_ < min_shift) return false;
        bool eq;
        if (!key_compare(c, &eq)) return false;
        bool to_latch_true = b->succs[0] == l;
        stop_eq_ = to_latch_true ? !eq : eq;
        iv_ = i;
        bound_ = lc->ops[1];
        return only(b, {i, load_, c, t}, load_->ops[0]);
    }

    void transform() {
        Block* g = f_.new_block();
        Block* v = f_.new_block();
        Block* fnd = f_.new_block();
        Block* nx = f_.new_block();
        Block* none = f_.new_block();
        const i64 es = i64{1} << shift_;
        auto c64 = [&](i64 x) { return ib_.entry_const(Ty::I64, x); };
        auto c32 = [&](i64 x) { return ib_.entry_const(Ty::I32, x); };
        Inst* S = iv_->ops[pre_idx_];
        auto pb = ib_.before_terminator(pre_);
        i64 P = prologue_bytes / es;
        Inst* okq = pb.make(Op::Sge, Ty::I32, {pb.make(Op::Sub, Ty::I64, {bound_, S}), c64(P + vb_ / es)});
        okq = pb.make(Op::And, Ty::I32, {okq, pb.make(Op::Slt, Ty::I32, {S, bound_})});
        if (shift_)
            okq = pb.make(
                Op::And, Ty::I32,
                {okq, pb.make(Op::Eq, Ty::I32, {pb.make(Op::And, Ty::I64, {base_, c64(es - 1)}), c64(0)})}
            );
        set_operand(lcmp_, 1, pb.make(Op::Select, Ty::I64, {okq, pb.make(Op::Add, Ty::I64, {S, c64(P)}), bound_}));
        Block* l2 = f_.new_block();
        latch_->succs.replace(exit_, l2);
        exit_->preds.replace(latch_, l2);
        l2->preds = {latch_};
        IRBuilder lb(f_, l2);
        lb.end(lb.make(Op::Slt, Ty::I32, {lcmp_->ops[0], bound_}), g, exit_);
        g->preds = {l2};
        S = lcmp_->ops[0];
        auto gb = ib_.before_terminator(g);
        Inst* a0 = gb.make(Op::Add, Ty::I64, {base_, shift_ ? gb.make(Op::Shl, Ty::I64, {S, c64(shift_)}) : S});
        Inst* end = gb.make(Op::Add, Ty::I64, {base_, shift_ ? gb.make(Op::Shl, Ty::I64, {bound_, c64(shift_)}) : bound_});
        Inst* last = gb.make(Op::Add, Ty::I64, {bound_, c64(-1)});
        Inst* blk0 = gb.make(Op::And, Ty::I64, {a0, c64(-vb_)});
        Inst* first = gb.make(
            Op::Shl, Ty::I32, {c32(-1), gb.make(Op::Trunc, Ty::I32, {gb.make(Op::And, Ty::I64, {a0, c64(vb_ - 1)})})}
        );
        i64 lane_bits = 8 << shift_;
        Inst* k32 = key_;
        if (shift_ < 2) {
            i64 m = (i64{1} << lane_bits) - 1;
            i64 rep = shift_ == 0 ? 0x01010101 : 0x00010001;
            k32 = c32((key_->imm & m) * rep);
        }
        Inst* ksplat = gb.make(Op::Splat, vt_, {k32});
        ksplat->mem = Ty::I32;
        gb.end(nullptr, v);
        auto vb = ib_.at_end(v);
        Inst* blk = vb.make(Op::Phi, Ty::I64);
        Inst* fm = vb.make(Op::Phi, Ty::I32);
        Inst* x = vb.load(vt_, vt_, blk);
        Ty lane = shift_ == 0 ? Ty::I8 : shift_ == 1 ? Ty::I16 : Ty::I32;
        Inst* eq = vb.make(Op::Eq, vt_, {x, ksplat});
        eq->mem = lane;
        Inst* bits = vb.make(Op::VToInt, Ty::I32, {eq});
        bits->imm = i64(VToIntKind::MoveMaskB);
        if (!stop_eq_) bits = vb.make(Op::Xor, Ty::I32, {bits, c32(vb_ == 32 ? -1 : 0xFFFF)});
        Inst* stop = vb.make(Op::And, Ty::I32, {bits, fm});
        Inst* blk1 = vb.make(Op::Add, Ty::I64, {blk, c64(vb_)});
        vb.end(vb.make(Op::Ne, Ty::I32, {stop, c32(0)}), fnd, nx);
        set_operands(blk, {blk0, blk1});
        set_operands(fm, {first, c32(-1)});
        v->preds = {g, nx};
        IRBuilder nb(f_, nx);
        nb.end(nb.make(Op::Ult, Ty::I32, {blk1, end}), v, none);
        nx->preds = {v};
        none->preds = {nx};
        IRBuilder(f_, none).end(nullptr, h_);
        IRBuilder fb(f_, fnd);
        fnd->preds = {v};
        Inst* hit = fb.make(Op::Add, Ty::I64, {blk, fb.make(Op::ZExt, Ty::I64, {fb.make(Op::Ctz, Ty::I32, {stop})})});
        Inst* e = fb.make(Op::Sub, Ty::I64, {hit, base_});
        if (shift_) e = fb.make(Op::Sar, Ty::I64, {e, c64(shift_)});
        e = fb.make(Op::Select, Ty::I64, {fb.make(Op::Slt, Ty::I32, {e, bound_}), e, last});
        fb.end(nullptr, h_);
        h_->preds.push_back(fnd);
        add_operand(iv_, e);
        h_->preds.push_back(none);
        add_operand(iv_, last);
    }
};

namespace {
class InterleaveVectorizer {
   public:
    explicit InterleaveVectorizer(Function& f) : f_(f) {}
    bool run() {
        return each_loop_block(f_, [&](Block* b) {
            CountedLoop c;
            if (!match(b, c)) return false;
            if (Facts::on) [[unlikely]] Facts::vectorized(f_, b, "interleaved groups");
            return transform(c), uses_.invalidate(), true;
        });
    }

   private:
    UseTable uses_;
    static constexpr i64 dwords = 8;
    Function& f_;
    IRBuilder ib_{f_};
    i64 s_ = 0, m_ = 0, d_ = 0;
    i64 w_ = 4, lanes_ = 8;
    Inst *r_ = nullptr, *r1_ = nullptr, *base_ = nullptr, *store_ = nullptr, *gsbase_ = nullptr;
    i64 gsf_ = 0;
    Ty lt_ = Ty::I32;
    bool f32_ = false;
    Ty lane_ty(const Inst* o) const { return f32_ && o->ty == Ty::F64 ? Ty::F32 : o->ty; }
    Op op_ = Op::Add;
    Inst* fields_[4] = {};
    Inst* outs_[4] = {};
    Vec<Inst*> leaves_;

    bool match(Block* b, CountedLoop& c) {
        if (!self_loop(b, c)) return false;
        Inst* t = b->terminator();
        c.cmp = t->ops[0];
        if (c.cmp->op != Op::Slt || c.cmp->block != b) return false;
        c.bound = c.cmp->ops[1];
        Inst* lhs = c.cmp->ops[0];
        if (c.bound->block == b || c.bound->ty != Ty::I64 || lhs->op != Op::Add || lhs->block != b
            || !lhs->ops[1]->is_const() || lhs->ops[0]->op != Op::Phi || lhs->ops[0]->block != b)
            return false;
        c.iv = lhs->ops[0];
        c.next = c.iv->ops[c.back_idx];
        if (c.iv->ty != Ty::I64 || c.next->op != Op::Add || c.next->ops[0] != c.iv || !c.next->ops[1]->is_const()
            || c.next->block != b)
            return false;
        c.step = c.next->ops[1]->imm;
        c.start = c.iv->ops[c.pre_idx];
        d_ = lhs->ops[1]->imm - c.step;
        if (c.step < 1 || c.step > 4 || d_ < 0 || d_ > 64) return false;
        r_ = nullptr;
        for (Inst* i : b->insts)
            if (i->op == Op::Phi && i != c.iv) {
                if (r_) return false;
                r_ = i;
            }
        r1_ = r_ ? r_->ops[c.back_idx] : nullptr;
        op_ = r1_ ? r1_->op : Op::Add;
        if (r_ && ((r_->ty != Ty::I32 && r_->ty != Ty::I64) || r1_->block != b || (op_ != Op::Add && op_ != Op::Xor && op_ != Op::Or && op_ != Op::And)))
            return false;
        usize n = usize(f_.next_id);
        auto uses = [&](const Inst* i) { return uses_.uses(f_, i); };
        auto outside = [&](const Inst* i) { return uses_.outside(f_, i); };
        Vec<u8> role(n, 0);
        role[c.iv->id] = role[c.next->id] = role[lhs->id] = role[c.cmp->id] = role[t->id] = 1;
        if (r_) role[r_->id] = 1;
        leaves_.clear();
        int self = 0;
        Vec<Inst*> work;
        if (r1_) work.push_back(r1_);
        while (!work.empty()) {
            Inst* x = take_back(work);
            if (x == r_) {
                ++self;
                continue;
            }
            if (x->op == op_ && x->block == b && (x == r1_ || (uses(x) == 1 && !outside(x)))) {
                role[x->id] = 2;
                for (Inst* o : x->ops) work.push_back(o);
                continue;
            }
            leaves_.push_back(x);
        }
        if (r_ && (self != 1 || leaves_.empty())) return false;
        store_ = gsbase_ = nullptr;
        gsf_ = 0;
        for (Inst*& x : outs_) x = nullptr;
        s_ = 0;
        base_ = nullptr;
        for (Inst*& x : fields_) x = nullptr;
        auto scale = [&](Inst* sh) -> i64 {
            i64 f = 1;
            for (Inst* x = sh; x != c.iv; x = x->ops[0]) {
                if (x->block != b || x->ty != Ty::I64 || (x->op != Op::Shl && x->op != Op::Mul)
                    || !x->ops[1]->is_const() || x->ops[1]->imm < 0 || x->ops[1]->imm > 32 || f > 64)
                    return -1;
                f = x->op == Op::Shl ? f << x->ops[1]->imm : f * x->ops[1]->imm;
                role[x->id] = 1;
            }
            return f;
        };
        for (Inst* i : b->insts) {
            if (i->op == Op::Call) return false;
            auto contiguous = [&](const Inst* x) {
                const Inst* o = x->ops[1];
                return c.step == 1 && o->op == Op::Shl && o->ops[0] == c.iv && o->ops[1]->is_const()
                    && i64{1} << (o->ops[1]->imm & 31) == i64(ty_size(i->mem));
            };
            if (Inst* a = i->op == Op::Store ? i->ops[0] : nullptr; a && a->op == Op::Add && a->block == b
                && !contiguous(a)) {
                i64 k = 0;
                if (a->ops[1]->is_const()) k = a->ops[1]->imm, a = a->ops[0];
                Inst* sh = a->op == Op::Add && a->block == b ? a->ops[1] : nullptr;
                if (!sh || a->ops[0]->block == b || sh->block != b || k < 0 || k >= 32) return false;
                i64 f = scale(sh), sz = i64(ty_size(i->mem));
                if (f < 0 || k % sz || k / sz >= 4 || (gsbase_ && (gsbase_ != a->ops[0] || f != gsf_)) || outs_[k / sz])
                    return false;
                gsbase_ = a->ops[0], gsf_ = f;
                outs_[k / sz] = i;
                role[i->id] = role[a->id] = role[i->ops[0]->id] = 1;
                continue;
            }
            if (i->op == Op::Store) {
                Inst* a = i->ops[0];
                Inst* sh = a->op == Op::Add && a->block == b ? a->ops[1] : nullptr;
                if (store_ || c.step != 1 || (i->mem != Ty::I32 && i->mem != Ty::I64 && i->mem != Ty::F32 && i->mem != Ty::F64) || !sh || a->ops[0]->block == b
                    || sh->op != Op::Shl || sh->ops[0] != c.iv || !sh->ops[1]->is_const()
                    || sh->ops[1]->imm != (ty_size(i->mem) == 4 ? 2 : 3))
                    return false;
                store_ = i;
                role[i->id] = role[a->id] = role[sh->id] = 1;
                continue;
            }
            if (i->op != Op::Load) continue;
            bool narrow = i->ty == Ty::F64 && i->mem == Ty::F32;
            if ((i->ty != Ty::I32 && i->ty != Ty::I64 && i->ty != Ty::F64) || (i->mem != i->ty && !narrow)
                || (base_ && (narrow ? Ty::F32 : i->ty) != lt_))
                return false;
            lt_ = narrow ? Ty::F32 : i->ty, w_ = i64(ty_size(lt_)), f32_ = narrow;
            Inst* a = i->ops[0];
            i64 k = 0;
            if (a->op == Op::Add && a->ops[1]->is_const() && a->ops[0]->block == b) k = a->ops[1]->imm, a = a->ops[0];
            Inst* sh = a->op == Op::Add && a->ty == Ty::I64 && a->block == b ? a->ops[1] : nullptr;
            if (!sh || a->ops[0]->block == b || sh->block != b) return false;
            i64 f = scale(sh), m = f / w_;
            if (f < 0 || f % w_ || m < 1 || m > 4) return false;
            if ((base_ && (base_ != a->ops[0] || m != m_)) || k % w_ || k < 0 || k >= 4 * w_) return false;
            base_ = a->ops[0], m_ = m;
            if (fields_[k / w_]) return false;
            fields_[k / w_] = i;
            role[i->id] = 3;
            role[a->id] = 1;
            if (i->ops[0] != a) role[i->ops[0]->id] = 1;
        }
        if (!base_) return false;
        s_ = m_ * c.step;
        if (s_ < 2 || s_ > 4) return false;
        lanes_ = 32 / w_;
        for (i64 k = 0; k < 4; ++k)
            if ((k < s_) != (fields_[k] != nullptr)) return false;
        for (Inst* i : b->insts) {
            if (role[i->id] == 1 || role[i->id] == 3) {
                if (outside(i)) return false;
                continue;
            }
            if (role[i->id] == 2) {
                if (i != r1_ && outside(i)) return false;
                continue;
            }
            auto lane_or_inv = [&](Inst* o) {
                return lane_ty(o) == lt_ && (o->block != b ? !f32_ || is_float_exact(o) : role[o->id] == 3);
            };
            if (f32_ && i->op == Op::FRound32 && !outside(i) && i->ty == Ty::F64
                && (role[i->ops[0]->id] == 4 || (i->ops[0]->block == b && role[i->ops[0]->id] == 3))) {
                role[i->id] = 3;
                continue;
            }
            if (lane_ty(i) != lt_ || outside(i) || i->ops.size() != 2) return false;
            if ((lt_ == Ty::F64 || lt_ == Ty::F32) != (i->op == Op::FAdd || i->op == Op::FSub || i->op == Op::FMul || i->op == Op::FDiv))
                return false;
            switch (i->op) {
                case Op::FAdd:
                case Op::FSub:
                case Op::FMul:
                case Op::FDiv:
                    if (!lane_or_inv(i->ops[0]) || !lane_or_inv(i->ops[1])) return false;
                    if (f32_) {
                        if (uses(i) != 1) return false;
                        role[i->id] = 4;
                        continue;
                    }
                    break;
                case Op::Add:
                case Op::Sub:
                case Op::Mul:
                case Op::And:
                case Op::Or:
                case Op::Xor:
                    if (!lane_or_inv(i->ops[0]) || !lane_or_inv(i->ops[1])) return false;
                    break;
                case Op::Shl:
                case Op::Shr:
                case Op::Sar:
                    if (!lane_or_inv(i->ops[0]) || !i->ops[1]->is_const() || i->ops[1]->imm < 0
                        || i->ops[1]->imm >= 8 * w_ || (i->op == Op::Sar && lt_ == Ty::I64))
                        return false;
                    break;
                default: return false;
            }
            role[i->id] = 3;
        }
        for (Inst* x : leaves_)
            if (lane_ty(x) != lt_ || (x->block == b && role[x->id] != 3)) return false;
        if (gsbase_) {
            if (store_ || gsf_ != m_ * w_) return false;
            for (i64 k = 0; k < 4; ++k) {
                if ((k < s_) != (outs_[k] != nullptr)) return false;
                if (!outs_[k]) continue;
                Inst* x = outs_[k]->ops[1];
                if (outs_[k]->mem != lt_ || lane_ty(x) != lt_ || (x->block == b ? role[x->id] != 3 : f32_ && !is_float_exact(x)))
                    return false;
            }
        }
        if ((!r_ && !store_ && !gsbase_) || (r_ && (r_->ty != lt_ || lt_ == Ty::F64 || lt_ == Ty::F32))) return false;
        if (store_) {
            Inst* x = store_->ops[1];
            if (store_->mem != lt_ || lane_ty(x) != lt_ || (x->block == b ? role[x->id] != 3 : f32_ && !is_float_exact(x)))
                return false;
        }
        if (r_ && c.exit->preds.size() != 1)
            for (Block* x : f_.blocks)
                for (Inst* i : x->insts)
                    for (Inst* o : i->ops)
                        if (x != b && (o == r1_ || o == r_) && !(x == c.exit && i->op == Op::Phi && o == r1_)) return false;
        return true;
    }

    Inst* vconst(Block* at, const i32 (&w)[dwords]) {
        u8 bytes[32];
        std::memcpy(bytes, w, 32);
        return local_vconst(f_, at, bytes, 32, Ty::V256, Ty::I32);
    }

    void transform(const CountedLoop& c) {
        Block* b = c.body;
        auto [g, v, m, gb, vb, mb] = VectorFrame(f_);
        enter_guard(c, g);
        Inst* nb = d_ ? gb.make(Op::Sub, Ty::I64, {c.bound, ib_.entry_const(Ty::I64, d_)}) : c.bound;
        Inst* trip = gb.make(Op::Sub, Ty::I64, {nb, c.start});
        Inst* ok = gb.make(Op::Sgt, Ty::I32, {trip, ib_.entry_const(Ty::I64, c.step * (lanes_ - 1))});
        if (d_) ok = gb.make(Op::And, Ty::I32, {ok, gb.make(Op::Slt, Ty::I32, {nb, c.bound})});
        ok = guard_trip_wrap(f_, g, ok, nb, c.start);
        Inst* sbase = store_ ? store_->ops[0]->ops[0] : nullptr;
        if (sbase)
            ok = and_disjoint(f_, g, ok, base_, u32(w_ * m_), sbase, u32(w_), c);
        if (gsbase_) {
            CountedLoop cs = c;
            if (c.step > 1) cs.bound = gb.make(Op::Add, Ty::I64, {c.bound, ib_.entry_const(Ty::I64, c.step - 1)});
            ok = and_disjoint(f_, g, ok, base_, u32(gsf_), gsbase_, u32(gsf_), cs);
        }
        gb.end(ok, v, b);
        auto vop = [&](Block* at, InitList<Inst*> ops, i64 enc) {
            Inst* x = ib_.before_terminator(at).make(Op::VOp, Ty::V256, ops);
            x->imm = enc;
            x->mem = lt_;
            return x;
        };
        auto vmake = [&](Block* at, Op op, InitList<Inst*> ops) {
            Inst* x = ib_.before_terminator(at).make(op, Ty::V256, ops);
            x->mem = lt_;
            return x;
        };
        constexpr i64 y = vop_l256 | vop_d256 | vop_x256 | vop_y256 | vop_vex;
        constexpr i64 permd = 0x36 | 1 << vop_map_shift | y;
        auto blendd = [](i64 imm) { return 0x02 | 2 << vop_map_shift | vop_has_imm | imm << vop_imm_shift | y; };
        const bool transpose = s_ == 4 && w_ == 8;
        const bool pair = s_ == 2 && w_ == 8;
        const i64 wd = w_ / 4;
        Inst* idx[4][4] = {};
        i64 msk[4][4] = {};
        for (i64 k = 0; k < s_ && !transpose && !pair; ++k)
            for (i64 q = 0; q < s_; ++q) {
                i32 w[dwords] = {};
                bool any = false;
                for (i64 l = 0; l < lanes_; ++l)
                    if (i64 e = s_ * l + k; e / lanes_ == q) {
                        for (i64 d = 0; d < wd; ++d)
                            w[l * wd + d] = i32(e % lanes_ * wd + d), msk[k][q] |= i64{1} << (l * wd + d);
                        any = true;
                    }
                if (any) idx[k][q] = vconst(g, w);
            }
        Inst* ident = r_ ? vmake(g, Op::Splat, {ib_.entry_const(lt_, op_ == Op::And ? -1 : 0)}) : nullptr;
        Inst* jv = ib_.at_end(v).make(Op::Phi, Ty::I64);
        Inst* acc = r_ ? ib_.at_end(v).make(Op::Phi, Ty::V256) : nullptr;
        if (acc) acc->mem = lt_;
        v->preds = {g, v};
        const i64 f = m_ * w_;
        Inst* off = std::has_single_bit(u64(f))
            ? vb.make(Op::Shl, Ty::I64, {jv, ib_.entry_const(Ty::I64, std::countr_zero(u64(f)))})
            : vb.make(Op::Mul, Ty::I64, {jv, ib_.entry_const(Ty::I64, f)});
        Inst* at = vb.make(Op::Add, Ty::I64, {base_, off});
        Inst* in[4] = {};
        for (i64 q = 0; q < s_; ++q) {
            Inst* a = q ? vb.make(Op::Add, Ty::I64, {at, ib_.entry_const(Ty::I64, 32 * q)}) : at;
            in[q] = vb.load(Ty::V256, Ty::V256, a);
        }
        usize n = usize(f_.next_id);
        Vec<Inst*> map(n, nullptr);
        Vec<Inst*> splats(n, nullptr);
        if (transpose) {
            constexpr i64 lo = 0x6C | y, hi = 0x6D | y;
            auto perm = [](i64 imm) { return 0x46 | 2 << vop_map_shift | vop_has_imm | imm << vop_imm_shift | y; };
            Inst* t[4] = {vop(v, {in[0], in[1]}, lo), vop(v, {in[0], in[1]}, hi), vop(v, {in[2], in[3]}, lo),
                          vop(v, {in[2], in[3]}, hi)};
            for (i64 k = 0; k < 4; ++k)
                map[fields_[k]->id] = vop(v, {t[k & 1], t[2 + (k & 1)]}, perm(k < 2 ? 0x20 : 0x31));
        }
        if (pair) {
            map[fields_[0]->id] = vop(v, {in[0], in[1]}, 0x6C | y);
            map[fields_[1]->id] = vop(v, {in[0], in[1]}, 0x6D | y);
        }
        for (i64 k = 0; k < s_ && !transpose && !pair; ++k) {
            Inst* x = nullptr;
            for (i64 q = 0; q < s_; ++q) {
                if (!idx[k][q]) continue;
                Inst* p = vop(v, {idx[k][q], in[q]}, permd);
                x = x ? vop(v, {x, p}, blendd(msk[k][q])) : p;
            }
            map[fields_[k]->id] = x;
        }
        auto get = [&](Inst* o) -> Inst* {
            if (o->block == b) return map[o->id];
            if (usize(o->id) < n && splats[o->id]) return splats[o->id];
            Inst* e = o->is_const() ? ib_.entry_const(lt_, o->imm) : o;
            if (f32_)
                e = o->op == Op::FExt ? o->ops[0] : ib_.before_terminator(g).make(Op::FTrunc, Ty::F32, {o});
            Inst* sp = vmake(g, Op::Splat, {e});
            if (usize(o->id) < n) splats[o->id] = sp;
            return sp;
        };
        for (Inst* i : b->insts) {
            if (usize(i->id) >= n || map[i->id] || i->op == Op::Load || i->op == Op::Phi) continue;
            auto known = [&](Inst* o) { return o->block != b || map[o->id] != nullptr; };
            if (f32_ && i->op == Op::FRound32) {
                if (i->ops[0]->block == b) map[i->id] = map[i->ops[0]->id];
                continue;
            }
            if (lane_ty(i) != lt_ || i->ops.size() != 2 || i == c.cmp) continue;
            if (!known(i->ops[0])) continue;
            bool shift = i->op == Op::Shl || i->op == Op::Shr || i->op == Op::Sar;
            if (shift) {
                if (!i->ops[1]->is_const()) continue;
                map[i->id] = vmake(v, i->op, {get(i->ops[0]), ib_.entry_const(i->ops[1]->ty, i->ops[1]->imm)});
                continue;
            }
            if (!known(i->ops[1]) || i->ops[0] == r_ || i->ops[1] == r_) continue;
            bool tree = false;
            for (Inst* o : i->ops) tree |= o->block == b && !map[o->id];
            if (tree) continue;
            if (i->op == Op::Mul && lt_ == Ty::I64) {
                Inst *x = get(i->ops[0]), *z = get(i->ops[1]);
                Inst* k32 = ib_.entry_const(Ty::I64, 32);
                Inst* mid = nullptr;
                for (int k = 0; k < 2; ++k) {
                    Inst* o = i->ops[k];
                    if (o->is_const() && u64(o->imm) >> 32 == 0) continue;
                    Inst* hi = o->is_const() ? get(ib_.entry_const(Ty::I64, i64(u64(o->imm) >> 32)))
                                             : vmake(v, Op::Shr, {k ? z : x, k32});
                    Inst* t = k ? vop(v, {x, hi}, x86_vop_pmuldq(false)) : vop(v, {hi, z}, x86_vop_pmuldq(false));
                    mid = mid ? vmake(v, Op::Add, {mid, t}) : t;
                }
                Inst* lo = vop(v, {x, z}, x86_vop_pmuldq(false));
                map[i->id] = mid ? vmake(v, Op::Add, {lo, vmake(v, Op::Shl, {mid, k32})}) : lo;
                continue;
            }
            map[i->id] = i->op == Op::Mul ? vop(v, {get(i->ops[0]), get(i->ops[1])}, x86_vop_pmull(false, true))
                                          : vmake(v, i->op, {get(i->ops[0]), get(i->ops[1])});
        }
        if (store_) {
            Inst* a = vb.make(Op::Add, Ty::I64,
                              {sbase, vb.make(Op::Shl, Ty::I64, {jv, ib_.entry_const(Ty::I64, w_ == 8 ? 3 : 2)})});
            Inst* x = get(store_->ops[1]);
            if (pair)
                x = vop(v, {x}, 0x00 | 2 << vop_map_shift | vop_w | vop_vex | vop_unary | vop_has_imm | 0xD8 << vop_imm_shift
                                   | vop_l256 | vop_d256 | vop_x256);
            vb.store(Ty::V256, a, x);
        }
        if (gsbase_) {
            i64 sigma[4] = {-1, -1, -1, -1};
            bool swizzle = true;
            for (i64 k = 0; k < s_; ++k) {
                for (i64 t = 0; t < s_; ++t)
                    if (outs_[k]->ops[1] == fields_[t]) sigma[k] = t;
                swizzle &= sigma[k] >= 0;
            }
            const bool direct = swizzle || !(transpose || pair);
            Inst* fv[4] = {};
            for (i64 k = 0; k < s_; ++k) fv[k] = sigma[k] >= 0 && direct ? nullptr : get(outs_[k]->ops[1]);
            Inst* outv[4] = {};
            if (pair && !direct) {
                outv[0] = vop(v, {fv[0], fv[1]}, 0x6C | y);
                outv[1] = vop(v, {fv[0], fv[1]}, 0x6D | y);
            } else if (transpose && !direct) {
                constexpr i64 lo = 0x6C | y, hi = 0x6D | y;
                auto perm = [](i64 imm) { return 0x46 | 2 << vop_map_shift | vop_has_imm | imm << vop_imm_shift | y; };
                Inst* t[4] = {vop(v, {fv[0], fv[1]}, lo), vop(v, {fv[0], fv[1]}, hi), vop(v, {fv[2], fv[3]}, lo),
                              vop(v, {fv[2], fv[3]}, hi)};
                for (i64 q = 0; q < 4; ++q) outv[q] = vop(v, {t[q & 1], t[2 + (q & 1)]}, perm(q < 2 ? 0x20 : 0x31));
            } else {
                for (i64 q = 0; q < s_; ++q)
                    for (i64 src = 0; src < 2 * s_; ++src) {
                        i32 w[dwords] = {};
                        i64 mk = 0;
                        bool moved = false;
                        for (i64 p = 0; p < lanes_; ++p) {
                            i64 e = lanes_ * q + p, k = e % s_, from = -1;
                            if (!fv[k]) {
                                if (i64 se = s_ * (e / s_) + sigma[k]; se / lanes_ == src) from = se % lanes_;
                            } else if (src == s_ + k)
                                from = e / s_;
                            if (from < 0) continue;
                            moved |= from != p;
                            for (i64 d = 0; d < wd; ++d)
                                w[p * wd + d] = i32(from * wd + d), mk |= i64{1} << (p * wd + d);
                        }
                        if (!mk) continue;
                        Inst* sv = src < s_ ? in[src] : fv[src - s_];
                        Inst* pv = moved ? vop(v, {vconst(g, w), sv}, permd) : sv;
                        outv[q] = outv[q] ? vop(v, {outv[q], pv}, blendd(mk)) : pv;
                    }
            }
            Inst* sat = vb.make(Op::Add, Ty::I64, {gsbase_, off});
            for (i64 q = 0; q < s_; ++q) {
                Inst* a = q ? vb.make(Op::Add, Ty::I64, {sat, ib_.entry_const(Ty::I64, 32 * q)}) : sat;
                vb.store(Ty::V256, a, outv[q]);
            }
        }
        Inst* sum = nullptr;
        for (Inst* x : leaves_) sum = sum ? vmake(v, op_, {sum, get(x)}) : get(x);
        Inst* acc1 = r_ ? vmake(v, op_, {acc, sum}) : nullptr;
        if (r_) set_operands(acc, {ident, acc1});
        Inst* jv2 = vector_latch(f_, c, g, v, m, jv, c.step * lanes_, nb, c.step * (lanes_ - 1));
        auto half = [&](Inst* x, i64 enc) {
            Inst* h = mb.make(Op::VOp, Ty::V128, {x});
            h->imm = enc;
            return h;
        };
        auto op128 = [&](Inst* x, Inst* z) {
            Inst* r = mb.make(op_, Ty::V128, {x, z});
            r->mem = lt_;
            return r;
        };
        if (!r_) {
            continue_scalar(f_, c, g, m, jv2, Op::Slt, nb);
            join_exit(f_, c, m, {}, {});
            return;
        }
        Inst* h = op128(half(acc1, x86_vop_low128), half(acc1, x86_vop_high128));
        for (i64 sh : {i64{0x4E}, i64{0xB1}})
            if (sh == 0x4E || lt_ == Ty::I32) h = op128(h, half(h, 0x70 | vop_unary | vop_has_imm | sh << vop_imm_shift));
        Inst* e = mb.make(Op::VToInt, lt_, {h});
        e->imm = i64(lt_ == Ty::I64 ? VToIntKind::Low64 : VToIntKind::Low32);
        Inst* folded = mb.make(op_, lt_, {r_->ops[c.pre_idx], e});
        continue_scalar(f_, c, g, m, jv2, Op::Slt, nb);
        add_operand(r_, folded);
        join_exit(f_, c, m, {r1_}, {folded});
    }
};
}

struct Narrowed {
    Block* b;
    usize preds;
    Inst* t;
    Inst* o;
    Inst* x[2];
};
static void narrow_truncated_arith(Function& f, Vec<Narrowed>& done) {
    auto slot = [](Inst* i) -> Inst** {
        bool narrow_store = i->op == Op::Store && (i->mem == Ty::I8 || i->mem == Ty::I16 || i->mem == Ty::I32);
        Inst** at = i->op == Op::Trunc && i->ty == Ty::I32 ? i->ops.data() : narrow_store ? i->ops.data() + 1 : nullptr;
        if (!at) return nullptr;
        const Inst* o = *at;
        bool op = o->op == Op::Add || o->op == Op::Sub || o->op == Op::Mul || o->op == Op::And || o->op == Op::Or
            || o->op == Op::Xor;
        if (!op || o->ty != Ty::I64 || o->block != i->block || o->ops.size() != 2) return nullptr;
        for (const Inst* x : o->ops)
            if (x->is_const() || ((x->op == Op::ZExt || x->op == Op::SExt) && x->ops[0]->ty == Ty::I32)) return at;
        return nullptr;
    };
    auto has_self_edge = [](const Block* b) { return contains(b->succs, b); };
    bool any = false;
    for (const Block* b : f.blocks)
        if (has_self_edge(b))
            for (Inst* i : b->insts) any |= slot(i) != nullptr;
    if (!any) return;
    Vec<u32> uses;
    count_operand_uses(f, uses);
    for (Block* b : f.blocks) {
        if (!has_self_edge(b)) continue;
        for (usize k = 0; k < b->insts.size(); ++k) {
            Inst* t = b->insts[k];
            Inst** at = slot(t);
            if (!at || uses[(*at)->id] != 1) continue;
            Inst* o = *at;
            usize before = b->insts.size();
            IRBuilder ib = IRBuilder(f).at_index(b, k);
            Inst* x[2];
            for (int j = 0; j < 2; ++j) {
                Inst* v = o->ops[j];
                x[j] = v->is_const() ? ib.constant(Ty::I32, v->imm)
                     : (v->op == Op::ZExt || v->op == Op::SExt) && v->ops[0]->ty == Ty::I32 ? v->ops[0]
                                                                                           : ib.make(Op::Trunc, Ty::I32, {v});
            }
            if (t->op == Op::Trunc) {
                t->op = o->op;
                set_operands(t, {x[0], x[1]});
            } else {
                set_operand(t, usize(at - t->ops.data()), ib.make(o->op, Ty::I32, {x[0], x[1]}));
            }
            k += b->insts.size() - before;
            done.push_back({b, b->preds.size(), t, o, {x[0], x[1]}});
        }
    }
    for (const Narrowed& n : done) n.b->erase_inst(n.o);
}
static void undo_narrowing(const Vec<Narrowed>& done) {
    for (const Narrowed& n : done) {
        if (n.b->preds.size() != n.preds) continue;
        bool live = true;
        for (const Inst* x : n.o->ops)
            live &= contains(x->block->insts, x);
        const Inst* w = n.t->op == Op::Store ? n.t->ops[1] : n.t;
        for (usize j = 0; j < 2; ++j)
            live &= w->ops.size() == 2 && w->ops[j] == n.x[j]
                 && (n.x[j]->op != Op::Trunc || n.x[j]->ops[0] == n.o->ops[j]);
        if (!live) continue;
        n.b->insert_at(n.b->index_of(n.t), n.o);
        if (n.t->op == Op::Store) {
            set_operand(n.t, 1, n.o);
        } else {
            n.t->op = Op::Trunc;
            set_operands(n.t, {n.o});
        }
    }
}

struct RecordRewrite {
    Vec<Pair<Inst*, Inst>> saved;
    Vec<Inst*> orig, added, pre_made;
    Vec<const Inst*> tri;
};
static Inst* record_root(Inst* a, const CountedLoop& c, i64* k, i64* stride, Inst** row = nullptr) {
    i64 off = 0;
    while (a->op == Op::Add && a->ty == Ty::I64 && a->ops[1]->is_const()) off += a->ops[1]->imm, a = a->ops[0];
    if (a->op != Op::Add || a->ty != Ty::I64) return nullptr;
    Inst* rx = nullptr;
    auto step = [&](const Inst* x) -> i64 {
        if (x->ops.size() != 2 || !x->ops[1]->is_const()) return 0;
        if (x->op == Op::Shl && x->ops[0] == c.iv && x->ops[1]->imm == 2) return 4;
        if (x->op != Op::Mul || x->ops[1]->imm != 3) return 0;
        const Inst* y = x->ops[0];
        if (y == c.iv) return 3;
        if (y->op != Op::Add || y->ty != Ty::I64 || y->block != c.body) return 0;
        for (int s = 0; s < 2; ++s)
            if (y->ops[s] == c.iv && y->ops[1 - s]->block != c.body)
                return rx = y->ops[1 - s], 3;
        return 0;
    };
    i64 s0 = step(a->ops[0]), s1 = step(a->ops[1]);
    Inst* root = s0 ? a->ops[1] : s1 ? a->ops[0] : nullptr;
    if (!root || root->block == c.body) return nullptr;
    while (root->op == Op::Add && root->ops[1]->is_const()) off += root->ops[1]->imm, root = root->ops[0];
    *k = off, *stride = s0 ? s0 : s1;
    if (row) *row = rx;
    return off >= 0 && off < *stride ? root : nullptr;
}
static bool rewrite_byte_records(Function& f, const CountedLoop& c, RecordRewrite& rw) {
    Block* b = c.body;
    struct Group {
        Inst* root;
        i64 stride;
        Inst* row = nullptr;
        Inst* load = nullptr;
        Inst* last_load = nullptr;
        Inst* stores[4] = {};
        u8 loaded = 0;
    };
    Vec<Group> gs;
    u8 stored_offsets = 0;
    bool other = false;
    auto group = [&](Inst* r, i64 stride) -> Group* {
        for (Group& g : gs)
            if (g.root == r) return g.stride == stride ? &g : nullptr;
        return gs.push_back({r, stride}), &gs.back();
    };
    for (Inst* i : b->insts) {
        if (i->op == Op::Call || i->op == Op::Syscall || i->op == Op::MemCopy || i->op == Op::VMem) return false;
        if (i->op != Op::Load && i->op != Op::Store) continue;
        i64 k, stride;
        Inst* row;
        Inst* r = record_root(i->ops[0], c, &k, &stride, &row);
        if (!r || i->mem != Ty::I8 || (i->op == Op::Load && (i->mem_signed || i->ty != Ty::I32))) {
            other = true;
            continue;
        }
        Group* g = group(r, stride);
        if (!g || (g->load && g->row != row)) return false;
        g->row = row;
        if (i->op == Op::Load) {
            if (stored_offsets >> k & 1) return false;
            if (!g->load) g->load = i;
            g->last_load = i;
            g->loaded |= u8(1 << k);
        } else {
            if (g->stores[k] || stride == 3) return false;
            g->stores[k] = i, stored_offsets |= u8(1 << k);
        }
    }
    bool any_store = false, any_tri = false;
    for (const Group& g : gs) {
        bool st = g.stores[0] || g.stores[1] || g.stores[2] || g.stores[3];
        if (g.stride == 3) {
            if (g.loaded != 7) return false;
            for (auto it = find(b->insts, g.load); *it != g.last_load; ++it)
                if ((*it)->op == Op::Store) return false;
            any_tri = true;
            continue;
        }
        if (other || (st && !(g.stores[0] && g.stores[1] && g.stores[2] && g.stores[3]))) return false;
        if (!st && g.loaded != 15) return false;
        any_store |= st;
    }
    if (!any_store && !any_tri) return false;
    rw.orig = b->insts;
    IRBuilder ib(f);
    auto add = [&](const Inst* at, Op op, Ty t, InitList<Inst*> ops) {
        Inst* x = ib.before(at).make(op, t, ops);
        rw.added.push_back(x);
        return x;
    };
    auto record_addr = [&](const Inst* at, Inst* root, i64 stride) {
        Inst* j = stride == 4 ? add(at, Op::Shl, Ty::I64, {c.iv, ib.entry_const(Ty::I64, 2)})
                              : add(at, Op::Mul, Ty::I64, {c.iv, ib.entry_const(Ty::I64, 3)});
        return add(at, Op::Add, Ty::I64, {root, j});
    };
    for (Group& g : gs) {
        if (g.load) {
            Inst* root = g.root;
            if (g.row) {
                IRBuilder pb = IRBuilder(f).before_terminator(c.pre);
                rw.pre_made.push_back(pb.make(Op::Mul, Ty::I64, {g.row, ib.entry_const(Ty::I64, 3)}));
                root = pb.make(Op::Add, Ty::I64, {root, rw.pre_made.back()});
                rw.pre_made.push_back(root);
            }
            Inst* w = add(g.load, Op::Load, Ty::I32, {record_addr(g.load, root, g.stride)});
            w->mem = Ty::I32;
            if (g.stride == 3) rw.tri.push_back(w);
            for (Inst* i : rw.orig) {
                i64 k, stride;
                if (i->op != Op::Load || i->mem != Ty::I8 || i->mem_signed || i->ty != Ty::I32
                    || record_root(i->ops[0], c, &k, &stride) != g.root)
                    continue;
                rw.saved.push_back({i, *i});
                Inst* x = k == 1 || k == 2 ? add(i, Op::Shr, Ty::I32, {w, ib.entry_const(Ty::I32, 8 * k)}) : w;
                i->mem = Ty::None, i->tbaa = 0, i->boolean = false;
                i->op = k == 3 ? Op::Shr : Op::And;
                set_operands(i, {x, ib.entry_const(Ty::I32, k == 3 ? 24 : 255)});
            }
        }
        if (!g.stores[0]) continue;
        Inst* last = g.stores[0];
        for (Inst* x : g.stores)
            if (b->index_of(x) > b->index_of(last)) last = x;
        const Inst* at = last;
        i64 bits = 0;
        Inst* v = nullptr;
        for (i64 k = 0; k < 4; ++k) {
            Inst* x = g.stores[k]->ops[1];
            if (x->is_const()) {
                bits |= (x->imm & 255) << (8 * k);
                continue;
            }
            if (k < 3) x = add(at, Op::And, Ty::I32, {x, ib.entry_const(Ty::I32, 255)});
            if (k) x = add(at, Op::Shl, Ty::I32, {x, ib.entry_const(Ty::I32, 8 * k)});
            v = v ? add(at, Op::Or, Ty::I32, {v, x}) : x;
        }
        if (bits) v = v ? add(at, Op::Or, Ty::I32, {v, ib.entry_const(Ty::I32, bits)}) : ib.entry_const(Ty::I32, bits);
        Inst* a = record_addr(at, g.root, 4);
        for (Inst* x : g.stores)
            if (x != last) b->erase_inst(x);
        rw.saved.push_back({last, *last});
        set_operands(last, {a, v ? v : ib.entry_const(Ty::I32, 0)});
        last->mem = Ty::I32, last->tbaa = 0;
    }
    for (bool more = true; more;) {
        more = false;
        for (usize k = b->insts.size(); k-- > 0;) {
            Inst* x = b->insts[k];
            if (x->op != Op::Add && x->op != Op::Mul && x->op != Op::Shl) continue;
            if (!any_inst(f, [x](const Inst* u) { return contains(u->ops, x); }))
                b->erase_at(k), more = true;
        }
    }
    return true;
}
static void undo_byte_records(Block* b, RecordRewrite& rw, bool vectorized) {
    for (auto& [x, old] : rw.saved) *x = old, touch(x);
    for (usize k = rw.pre_made.size(); !vectorized && k-- > 0;) rw.pre_made[k]->block->erase_inst(rw.pre_made[k]);
    auto in = [](const Vec<Inst*>& v, const Inst* x) { return contains(v, x); };
    Vec<Inst*> now = b->insts;
    b->set_insts(rw.orig);
    usize phis = b->count_leading(Op::Phi);
    for (Inst* x : now) {
        if (in(rw.orig, x) || in(rw.added, x)) continue;
        usize at = x->op == Op::Phi ? phis++ : b->insts.size() - 1;
        for (usize k = phis; k < at; ++k)
            if (contains(b->insts[k]->ops, x)) at = k;
        b->insert_at(at, x);
    }
    rw = {};
}

bool vectorize_byte_row(Function& f, Block* b) { return SadVectorizer(f, false).run_block(b); }

bool vectorize_loops(Function& f, bool avx2, bool zmm, bool fma, bool size) {
    if (f.rpo_epoch == f.cfg_epoch) {
        auto near = [](const Block* h, const Block* l) {
            return any_of(h->succs, [&](const Block* x) {
                return x == l || contains(x->succs, l);
            });
        };
        if (none_of(f.blocks, [&](const Block* b) {
                return any_of(b->succs, [&](const Block* s) {
                    return s->rpo <= b->rpo && (s == b || (s->preds.size() == 2 && near(s, b)));
                });
            }))
            return false;
    }
    if constexpr (!target_has_x86_vector_ops) return FloatVectorizer(f, false, false, false).run();
    i32 id0 = f.next_id;
    Vec<Narrowed> narrowed;
    narrow_truncated_arith(f, narrowed);
    CallsInLoops calls_in_loops;
    if (avx2 && !zmm) {
        usize calls = 0;
        bool ymm = false;
        for (const Inst* i : insts_of(f)) calls += i->op == Op::Call, ymm |= i->ty == Ty::V256;
        if (!ymm && calls > 64) avx2 = false;
        if (!avx2 || ymm || !calls) calls_in_loops.known = 0;
    } else {
        calls_in_loops.known = 0;
    }

    bool merged = merge_second_counters(f);
    merged |= offset_latch_tests(f);
    merged |= select_index_loads(f);
    if (avx2) merged |= choose_addends(f);
    if (merged) eliminate_dead_code(f);
    bool float_changed = FloatVectorizer(f, avx2, zmm, fma).run();
    bool pattern_changed = SadVectorizer(f, avx2).run();
    if (avx2) pattern_changed |= InterleaveVectorizer(f).run();
    bool int_changed = IntVectorizer(f, avx2, size).run();
    int_changed |= SearchVectorizer(f, avx2).run();
    {
        Optional<IntVectorizer> iv;
        UseTable ut;
        for (usize bi = 0, nb = f.blocks.size(); bi < nb; ++bi) {
            Block* x = f.blocks[bi];
            SelfCounter sc;
            if (!self_counted_loop(x, sc)
                || any_of(x->insts, [](const Inst* i) { return i->op == Op::Call; }))
                continue;
            LoopRewriteUndo dl;
            if (!down_counted_loop(f, x, sc, dl) && !widen_constant_counter(f, x, sc, dl, calls_in_loops)
                && !index_counted_loop(f, x, sc, dl, calls_in_loops, ut))
                continue;
            if (!iv) iv.emplace(f, avx2, size);
            if (iv->run_block(x)) int_changed = true, ut.invalidate();
            else undo_loop_rewrite(dl);
        }
    }
    {
        Optional<IntVectorizer> iv;
        RecordRewrite rw;
        for (usize bi = 0, nb = f.blocks.size(); bi < nb; ++bi) {
            CountedLoop c;
            if (!counted_loop(f.blocks[bi], c) || c.step != 1 || c.iv->ty != Ty::I64 || !rewrite_byte_records(f, c, rw))
                continue;
            if (!iv) iv.emplace(f, avx2, size);
            bool vectorized = iv->run_tri_block(c.body, rw.tri);
            int_changed |= vectorized;
            undo_byte_records(c.body, rw, vectorized);
        }
    }
    if (avx2) {
        Vec<u8> arm;
        FlatLoop fl;
        ValueChain vc;
        bool unchained = false;
        Optional<IntVectorizer> iv;
        Optional<FloatVectorizer> fv;
        for (usize bi = 0, nb = f.blocks.size(); bi < nb; ++bi) {
            if (f.blocks[bi]->preds.size() != 2 || f.blocks[bi]->succs.size() != 2) continue;
            bool chained = unchain_value_test(f, f.blocks[bi], vc);
            if (!flatten_loop(f.blocks[bi], fl, arm, usize(f.next_id))) {
                if (chained) rechain_value_test(f, vc);
                continue;
            }
            bool vectorized = false;
            FlatArms arms{&arm, fl.cond, fl.cond2, fl.cond2 ? fl.br->ops[0] : nullptr};
            if (fl.cond->op < Op::FEq || fl.cond->op > Op::FGe) {
                if (!iv) iv.emplace(f, true, size);
                vectorized = iv->run_flat(fl.h, arms);
            } else if (!zmm) {
                if (!fv) fv.emplace(f, true, false, fma);
                vectorized = fv->run_flat(fl.h, arms);
            }
            unflatten_loop(fl, arm);
            int_changed |= vectorized;
            if (chained && !vectorized) rechain_value_test(f, vc);
            unchained |= chained && vectorized;
        }
        if (unchained) remove_unreachable(f);
    }
    if (!narrowed.empty()) {
        undo_narrowing(narrowed);
        eliminate_dead_code(f);
    }
    bool changed = float_changed || int_changed || pattern_changed || merged || !narrowed.empty();
    for (Block* e = f.blocks[0]; !changed && !e->insts.empty() && e->insts[0]->op == Op::Const && e->insts[0]->id >= id0;)
        e->erase_at(0);
    return changed;
}

}

namespace Ftl::IR {

bool align_fill_loops(Function& f) {
    bool changed = false;
    for (usize bi = 0, nb = f.blocks.size(); bi < nb; ++bi) {
        Block* b = f.blocks[bi];
        CountedLoop c;
        if (!b->vector_loop || !self_loop(b, c, false) || b->insts.size() > 10) continue;
        Inst* cmp = b->terminator()->ops[0];
        if ((cmp->op != Op::Slt && cmp->op != Op::Ult) || cmp->block != b
            || (!cmp->ops[1]->is_const() && cmp->ops[1]->block == b))
            continue;
        Inst* next = cmp->ops[0];
        if (next->op != Op::Add || next->block != b || !next->ops[1]->is_const()) continue;
        Inst* j = next->ops[0];
        if (j->op != Op::Phi || j->block != b || j->ops[c.back_idx] != next || j->ty != Ty::I64) continue;
        Inst* store = nullptr;
        i64 copies = 0;
        bool ok = true;
        for (Inst* i : b->insts)
            if (i->op == Op::Store) ++copies, store = store ? store : i;
            else if (i != b->terminator()) ok &= i->op == Op::Phi ? i == j : is_pure(i->op);
        if (!ok || !store || !is_vec_ty(store->mem) || store->ops[1]->block == b) continue;
        i64 bytes = ty_size(store->mem), step = next->ops[1]->imm;
        Inst* a = store->ops[0];
        auto is_a = [&](const Inst* x) {
            return x == a || (x->op == Op::Add && x->ops[0] == a->ops[0] && x->ops[1] == a->ops[1]);
        };
        i64 copy = 0;
        for (Inst* i : b->insts) {
            if (i->op != Op::Store) continue;
            Inst* x = i->ops[0];
            ok &= i->mem == store->mem && i->ops[1] == store->ops[1]
                && (copy == 0 ? x == a
                              : x->op == Op::Add && is_a(x->ops[0]) && x->ops[1]->is_const()
                                    && x->ops[1]->imm == copy * bytes);
            ++copy;
        }
        if (!ok) continue;
        if (a->op != Op::Add || a->block != b || a->ops[0]->block == b) continue;
        Inst* idx = a->ops[1];
        i64 k = 0;
        if (idx->op == Op::Shl && idx->block == b && idx->ops[0] == j && idx->ops[1]->is_const()) k = idx->ops[1]->imm;
        else if (idx != j) continue;
        if (k < 0 || k > 3 || step << k != copies * bytes) continue;
        Inst* rest = b->succs[1]->terminator();
        if (!rest || rest->op != Op::CondBr || rest->ops[0]->op != cmp->op || rest->ops[0]->ops[0] != next) continue;
        Inst *n = rest->ops[0]->ops[1], *l = cmp->ops[1];
        bool in_range = n->is_const() && l->is_const() ? l->imm <= n->imm - (step - 1)
                                                         : l->op == Op::Add && l->ops[0] == n && l->ops[1]->is_const()
                                                               && l->ops[1]->imm <= -(step - 1);
        Inst* start = j->ops[c.pre_idx];
        if (!in_range || !start->is_const() || !n->is_const() || const_span(start, n) < (64 * bytes) >> k) continue;
        if (a->ops[0]->op == Op::Alloca && a->ops[0]->align() >= bytes && ((start->imm << k) & (bytes - 1)) == 0)
            continue;
        IRBuilder ib = IRBuilder(f).before_terminator(dedicated_preheader(f, b, c.pre));
        auto c64 = [&](i64 v) { return ib.constant(Ty::I64, v); };
        Inst* first = ib.make(Op::Add, Ty::I64, {a->ops[0], k ? ib.make(Op::Shl, Ty::I64, {start, c64(k)}) : start});
        ib.store(store->mem, first, store->ops[1]);
        Inst* skip = ib.make(Op::Sub, Ty::I64, {c64(bytes), ib.make(Op::And, Ty::I64, {first, c64(bytes - 1)})});
        Inst* j0 = ib.make(Op::Add, Ty::I64, {start, k ? ib.make(Op::Shr, Ty::I64, {skip, c64(k)}) : skip});
        set_operand(j, c.pre_idx, ib.select(ib.cmp(cmp->op, j0, cmp->ops[1]), j0, start));
        changed = true;
    }
    return changed;
}

}
