// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "ir/alias.h"
#include "ir/cfg.h"
#include "ir/passes.h"
#include "ir/util.h"
#include "ir/x86_vops.h"

namespace Ftl::IR {
static Inst* last_phi(Block* b) {
    usize n = b->count_leading(Op::Phi);
    return n ? b->insts[n - 1] : nullptr;
}

namespace SlpQ {

using Addr = AddrTerms;
static Addr addr_of(Inst* a) { return {a, 8}; }
static bool addr_less(const Addr& x, const Addr& y) {
    for (int k = 0; k < 3; ++k) {
        i32 a = x.t[k] ? x.t[k]->id : -1, c = y.t[k] ? y.t[k]->id : -1;
        if (a != c) return a < c;
    }
    return x.off < y.off;
}

struct Node {
    Inst* lane[4];
    i64 imm = 0;
    Inst* anchor = nullptr;
    Block* blk = nullptr;
    Inst* vec = nullptr;
    int kid[3] = {-1, -1, -1};
    enum Kind : u8 { Load, Const, Splat, Bin, Shift, Rot, MulLo, Perm, Gather, Phi, Have, Alternate } kind;
    u8 where = 0;
};

class Pass {
   public:
    Pass(const Module& m, Function& f, bool floats, bool pairs = false) : m_(m), f_(f), floats_(floats), pairs_(pairs) {}

    bool run() {
        bool changed = false;
        if (pairs_) {
            ai_.emplace(m_, f_);
            lanes_ = 2, lane_ = st_ = Ty::F64, w_ = 8, vt_ = Ty::V2F64;
            number();
            for (Block* b : f_.blocks)
                for (int budget = 64; budget-- > 0 && (block(b, Ty::F64) || sums(b));) changed = true;
            if (changed && target_has_neon) pair_products();
            return changed;
        }
        for (usize bi = 0; bi < f_.blocks.size(); ++bi) {
            Block* b = f_.blocks[bi];
            usize n64 = 0, n32 = 0, nf = 0;
            for (Inst* i : b->insts)
                if (i->op == Op::Store)
                    n64 += i->mem == Ty::I64 && computed(i->ops[1]), n32 += i->mem == Ty::I32 && computed(i->ops[1]),
                        nf += i->mem == Ty::F32;
            if (!ai_ && (floats_ ? nf : max(n32, n64)) >= 4) ai_.emplace(m_, f_);
            if (floats_) {
                if (nf >= 4) changed |= block(b, Ty::F32);
                for (int at = 0; at < (target_has_neon ? 3 : 1); ++at) changed |= accumulators(b, at);
                continue;
            }
            if (n64 >= 4 && target_has_x86_vector_ops) changed |= block(b, Ty::I64);
            if (n32 >= 4) changed |= block(b, Ty::I32);
        }
        return changed;
    }
    bool int_sums() {
        bool changed = false;
        for (usize bi = 0; bi < f_.blocks.size(); ++bi)
            for (int at = 0; at < 3; ++at) changed |= accumulators(f_.blocks[bi], at);
        return changed;
    }
    void pair_products() {
        Vec<u32> uses;
        count_operand_uses(f_, uses);
        for (Block* b : f_.blocks)
            for (usize k = 0; k < b->insts.size(); ++k) {
                Inst* i = b->insts[k];
                if (i->op != Op::FAdd || i->ty != Ty::F64) continue;
                Inst *p = i->ops[0], *q = i->ops[1];
                if (p == q || p->op != Op::FMul || q->op != Op::FMul || p->block != b || q->block != b || uses[p->id] != 1 || uses[q->id] != 1) continue;
                auto lanes = [&](const Inst* m, i64 at) {
                    return std::ranges::all_of(m->ops, [&](const Inst* o) { return o->op == Op::VLane && o->imm == at && o->ops[0]->ty == Ty::V2F64; });
                };
                if (!lanes(p, 0)) std::swap(p, q);
                if (!lanes(p, 0) || !lanes(q, 1)) continue;
                Inst *x = p->ops[0]->ops[0], *y = p->ops[1]->ops[0], *u = q->ops[0]->ops[0], *w = q->ops[1]->ops[0];
                if (!(x == u && y == w) && !(x == w && y == u)) continue;
                IRBuilder ib = IRBuilder(f_).at_index(b, k);
                Inst* m = ib.make(Op::FMul, Ty::V2F64, {x, y});
                Inst *lo = ib.make(Op::VLane, Ty::F64, {m}), *hi = ib.make(Op::VLane, Ty::F64, {m});
                hi->imm = 1;
                set_operands(i, {lo, hi});
                uses.resize(usize(f_.next_id), 1);
                k += 3;
            }
    }
    static bool int_seeds(const Function& f) {
        for (const Block* b : f.blocks) {
            usize n64 = 0, n32 = 0;
            for (const Inst* i : b->insts)
                if (i->op == Op::Store)
                    n64 += i->mem == Ty::I64 && computed(i->ops[1]), n32 += i->mem == Ty::I32 && computed(i->ops[1]);
            if ((n64 >= 4 && target_has_x86_vector_ops) || n32 >= 4) return true;
        }
        return false;
    }

   private:
    const Module& m_;
    Function& f_;
    i64 w_ = 8;
    Block* b_ = nullptr;
    Vec<i32> pos_;
    Vec<Inst*> numbered_;
    Vec<i32> member_;
    Vec<Inst*> touched_;
    Vec<Node> nodes_;
    UseLists users_;
    Vec<u8> seed_;
    using Users = UseLists::Range;
    bool has_users(const Inst* x) {
        if (users_.empty()) users_.build(f_);
        return usize(x->id) + 1 < users_.start.size();
    }
    Users users(const Inst* x) { return has_users(x) ? users_.of(x) : Users{nullptr, nullptr}; }
    usize uses(const Inst* x) { return usize(users(x).end() - users(x).begin()); }
    struct Place {
        Block* blk;
        Inst* anchor;
        u8 where;
        Inst* v;
    };
    Vec<Place> placed_;

    void number() {
        if (pos_.size() < usize(f_.next_id)) pos_.resize(usize(f_.next_id), -1);
        for (Inst* i : numbered_) pos_[i->id] = -1;
        numbered_.clear();
        for (Block* b : f_.blocks) {
            if (!pairs_ && b != b_) continue;
            numbered_.insert(numbered_.end(), b->insts.begin(), b->insts.end());
            for (usize k = 0; k < b->insts.size(); ++k) pos_[b->insts[k]->id] = i32(k);
        }
    }
    i32 at(const Inst* i) const { return usize(i->id) < pos_.size() ? pos_[i->id] : -1; }
    i32 member(const Inst* i) const {
        return usize(i->id) < member_.size() ? member_[i->id] : 0;
    }
    void set_member(Inst* i, i32 v) {
        usize id = usize(i->id);
        if (id >= member_.size()) member_.resize(id + 64, 0);
        touched_.push_back(i);
        member_[id] = v;
    }
    void rollback(usize nodes, usize touched) {
        nodes_.resize(nodes);
        for (usize k = touched; k < touched_.size(); ++k) member_[touched_[k]->id] = 0;
        touched_.resize(touched);
    }

    static bool is_index(const Inst* x, int depth) {
        if (x->is_const()) return true;
        if (depth == 0) return false;
        if (x->op == Op::SExt || x->op == Op::ZExt) return x->ops[0]->ty == Ty::I32;
        if (x->op == Op::Phi)
            return std::ranges::all_of(x->ops, [x](const Inst* o) {
                return o->is_const() || (o->op == Op::Add && o->ops[0] == x && o->ops[1]->is_const());
            });
        return (x->op == Op::Shl || x->op == Op::Mul || x->op == Op::Add) && is_index(x->ops[0], depth - 1)
            && is_index(x->ops[1], depth - 1);
    }
    bool restrict_apart(const Addr& x, const Addr& y) const {
        if (!x.ok || !y.ok || !x.n || !y.n) return false;
        const Inst* base = nullptr;
        for (int k = 0; k < x.n; ++k)
            if (const Inst* t = x.t[k]; t->op == Op::Arg && usize(t->imm) < f_.restrict_params.size() && f_.restrict_params[t->imm]) base = t;
        if (!base) return false;
        bool other = false;
        for (int k = 0; k < y.n; ++k) {
            const Inst* t = y.t[k];
            if (t == base) return false;
            if (t->op == Op::Arg) other = true;
            else if (!is_index(t, 4)) return false;
        }
        return other;
    }
    bool may_touch(Inst* i, const Addr& a, i64 bytes, Inst* at = nullptr) const {
        Addr x = addr_of(i->ops[0]);
        if (!x.same_terms(a)) {
            if (!ai_ || !at) return true;
            return !ai_->disjoint(i->ops[0], at) && !restrict_apart(x, a) && !restrict_apart(a, x);
        }
        i64 wx = ty_size(i->mem);
        return x.off < a.off + bytes && a.off < x.off + wx;
    }
    bool conflict(i32 lo, i32 hi, const Addr& a, i64 bytes, bool reads, const Block* b = nullptr, Inst* at = nullptr) const {
        for (i32 p = lo + 1; p < hi; ++p) {
            Inst* i = (b ? b : b_)->insts[p];
            if (writes(i) && i->op != Op::Store) return true;
            if ((i->op == Op::Store || (reads && i->op == Op::Load)) && may_touch(i, a, bytes, at)) return true;
        }
        return false;
    }
    static bool writes(const Inst* i) {
        return i->op == Op::Store || i->op == Op::Call || i->op == Op::Syscall || i->op == Op::MemCopy
            || (i->op == Op::VMem && !is_prefetch(i));
    }
    bool clash(i32 lo, i32 hi, const Array<Inst*, 4>& g) const {
        Addr a[4];
        for (int k = 0; k < lanes_; ++k) a[k] = addr_of(g[k]->ops[0]);
        for (i32 p = lo + 1; p <= hi; ++p) {
            Inst* i = b_->insts[p];
            if (writes(i) && i->op != Op::Store) return true;
            if (i->op != Op::Store && i->op != Op::Load) continue;
            int lane = int(std::find(g.begin(), g.begin() + lanes_, i) - g.begin());
            for (int k = 0; k < lanes_; ++k) {
                bool after = at(g[k]) < p;
                bool moves = lane == lanes_ ? i->op == Op::Store || after : lane < k && after;
                if (moves && may_touch(i, a[k], w_, g[k]->ops[0])) return true;
            }
        }
        return false;
    }
    bool span(Inst* const* l, i32& lo, i32& hi) const {
        lo = INT32_MAX, hi = -1;
        for (int k = 0; k < lanes_; ++k) {
            i32 p = at(l[k]);
            if (p < 0 || l[k]->block != l[0]->block) return false;
            lo = min(lo, p), hi = max(hi, p);
        }
        return true;
    }
    int add(Node n) {
        nodes_.push_back(n);
        return int(nodes_.size()) - 1;
    }
    int add_lanes(Node n) {
        i32 lo, hi;
        span(n.lane, lo, hi);
        n.blk = n.lane[0]->block, n.where = 0;
        n.anchor = n.blk->insts[hi];
        int id = add(n);
        for (int k = 0; k < lanes_; ++k) set_member(n.lane[k], id * 4 + k + 1);
        return id;
    }
    static bool is_low32_mask(Inst* x) {
        return x->op == Op::And && x->ty == Ty::I64 && x->ops[1]->is_const(0xFFFFFFFF);
    }
    bool single_use(Inst* x, Inst* by) {
        Users us = users(x);
        for (Inst* u : us)
            if (u != by) return false;
        return !us.empty();
    }
    int score(Inst* x, Inst* y) const {
        if (x == y) return 3;
        i32 mx = member(x), my = member(y);
        if (mx > 0 && my > 0 && (mx - 1) / 4 == (my - 1) / 4) return 3;
        if (x->is_const() && y->is_const()) return 2;
        return x->op == y->op ? 1 : 0;
    }

    int build(Inst* const* l, int depth) {
        Block* use = use_;
        Block* end = exchange(end_, nullptr);
        if (depth > (pairs_ ? 16 : 400)) return -1;
        Inst* c[4];
        bool subst = false;
        for (int k = 0; k < lanes_; ++k) c[k] = forward(l[k]), subst |= c[k] != l[k];
        if (subst) {
            end_ = end;
            int r = build(c, depth);
            if (r >= 0)
                for (int k = 0; k < lanes_; ++k)
                    if (c[k] != l[k] && member(c[k]) > 0) set_member(l[k], member(c[k]));
            return r;
        }
        Node n{};
        for (int k = 0; k < lanes_; ++k) n.lane[k] = l[k];
        if (end) n.blk = end, n.where = 2;
        i32 m0 = member(l[0]);
        bool any = false, have = pairs_;
        for (int k = 0; k < lanes_; ++k)
            any |= member(l[k]) != 0, have &= l[k]->op == Op::VLane && l[k]->ops[0] == l[0]->ops[0] && l[k]->imm == k;
        if (have) {
            n.kind = Node::Have;
            n.vec = l[0]->ops[0];
            return add(n);
        }
        if (any) {
            if (m0 <= 0) return m0 < 0 ? -1 : gather(n, l, use);
            int src = (m0 - 1) / 4;
            i64 perm = 0, identity = 0;
            u32 seen = 0;
            for (int k = 0; k < lanes_; ++k) {
                i32 mk = member(l[k]);
                if (mk < 0) return -1;
                if (mk == 0 || (mk - 1) / 4 != src) return gather(n, l, use);
                int lane = (mk - 1) % 4;
                seen |= 1u << lane;
                perm |= i64(lane) << (2 * k), identity |= i64(k) << (2 * k);
            }
            if (seen != (1u << lanes_) - 1) return gather(n, l, use);
            if (perm == identity) return src;
            if (pairs_ && !target_has_neon) return -1;
            for (usize k = 0; k < nodes_.size(); ++k)
                if (nodes_[k].kind == Node::Perm && nodes_[k].kid[0] == src && nodes_[k].imm == perm)
                    return int(k);
            n.kind = Node::Perm;
            n.kid[0] = src;
            n.imm = perm;
            n.anchor = nodes_[src].anchor;
            if (pairs_) n.blk = nodes_[src].blk;
            return add(n);
        }
        bool consts = true, same = true;
        for (int k = 0; k < lanes_; ++k)
            consts &= l[k]->op == (floats_ || pairs_ ? Op::FConst : Op::Const)
                && (floats_ ? is_float_exact(l[k]) : l[k]->ty == lane_),
                same &= l[k] == l[0];
        if (consts && !(pairs_ && (same || end))) {
            n.kind = Node::Const;
            return add(n);
        }
        if (same) {
            if (floats_ ? !is_float_exact(l[0]) : l[0]->ty != lane_) return -1;
            n.kind = Node::Splat;
            if (!end && (pairs_ || at(l[0]) >= 0) && l[0]->block) {
                n.blk = l[0]->block;
                n.anchor = l[0]->op == Op::Phi ? last_phi(n.blk) : l[0];
            }
            return add(n);
        }
        Op op = l[0]->op;
        bool iso = true;
        for (int k = 0; k < lanes_; ++k) iso &= at(l[k]) >= 0 && l[k]->op == op && (l[k]->ty == st_ || (floats_ && op == Op::FFma)) && l[k]->block == l[0]->block;
        if (int r = pairs_ && target_has_neon ? complex_node(l, depth, iso) : no_node; r != no_node) return r;
        if (!iso || (op == Op::Phi && (!pairs_ || l[0]->block->preds.size() != 2))) return gather(n, l, use);
        Block* blk = l[0]->block;
        if (op == Op::Load) {
            Addr a[4];
            for (int k = 0; k < lanes_; ++k) {
                if (l[k]->mem != lane_) return -1;
                a[k] = addr_of(l[k]->ops[0]);
            }
            bool whole = true, pairs = lane_ == Ty::I64;
            for (int k = 1; k < lanes_; ++k) whole &= a[k].same_terms(a[0]) && a[k].off == a[0].off + w_ * k;
            whole |= pairs_ && adjacent(l[0], l[1]);
            pairs &= a[1].same_terms(a[0]) && a[1].off == a[0].off + 8 && a[3].same_terms(a[2])
                && a[3].off == a[2].off + 8;
            if ((!whole && !pairs) || (pairs_ && !blk->loop_depth && !dense_ && ai_->arg_based(l[0]->ops[0]))) return gather(n, l, use);
            i32 lo, hi;
            span(l, lo, hi);
            n.kind = Node::Load;
            n.imm = !whole;
            n.blk = blk;
            if (pairs_) {
                Inst* later = at(l[0]) < at(l[1]) ? l[1] : l[0];
                if (conflict(lo, hi, addr_of(later->ops[0]), 8, false, blk, later->ops[0])) return gather(n, l, use);
                int id = add_lanes(n);
                nodes_[id].anchor = blk->insts[lo];
                return id;
            }
            if (whole ? !conflict(lo, hi, a[0], lanes_ * w_, false, blk, l[0]->ops[0])
                      : !conflict(lo, hi, a[0], 16, false) && !conflict(lo, hi, a[2], 16, false))
                return floats_ ? (n.anchor = blk->insts[hi], add(n)) : add_lanes(n);
            if (!floats_ || at(l[0]) != lo) return gather(n, l, use);
            for (i32 p = lo + 1; p < hi; ++p) {
                Inst* x = blk->insts[p];
                if (!writes(x)) continue;
                if (x->op != Op::Store) return gather(n, l, use);
                for (int k = 1; k < lanes_; ++k)
                    if (at(l[k]) > p && may_touch(x, a[k], w_, l[k]->ops[0])) return gather(n, l, use);
            }
            n.anchor = blk->insts[lo], n.where = 3;
            return add(n);
        }
        Inst *x[4], *y[4], *z[4];
        bool third = false;
        auto operands = [&](Inst* const* in, bool commutative, int first = 0) {
            for (int k = 0; k < lanes_; ++k) {
                x[k] = in[k]->ops[first], y[k] = in[k]->ops[first + 1];
                if (k && commutative && score(x[0], y[k]) + score(y[0], x[k]) > score(x[0], x[k]) + score(y[0], y[k]))
                    swap(x[k], y[k]);
            }
        };
        switch (op) {
            case Op::Add:
            case Op::Sub:
            case Op::And:
            case Op::Or:
            case Op::Xor:
                operands(l, op != Op::Sub);
                n.kind = Node::Bin;
                break;
            case Op::FAdd:
            case Op::FSub:
            case Op::FMul:
            case Op::FDiv:
                if (!pairs_) return gather(n, l, use);
                operands(l, false);
                n.kind = Node::Bin;
                break;
            case Op::Select:
                for (int k = 0; k < 4; ++k)
                    if (lane_ != Ty::I32 || !select_minmax(l[k]) || select_minmax(l[k]) != select_minmax(l[0])) return gather(n, l, use);
                operands(l, true, 1);
                n.kind = Node::Bin;
                break;
            case Op::Phi:
                operands(l, false);
                n.kind = Node::Phi;
                break;
            case Op::FRound32: {
                Inst* in[4];
                Op fop = l[0]->ops[0]->op;
                if (!floats_ || (fop != Op::FAdd && fop != Op::FSub && fop != Op::FMul && fop != Op::FDiv)) return gather(n, l, use);
                for (int k = 0; k < 4; ++k) {
                    in[k] = l[k]->ops[0];
                    if (in[k]->op != fop || at(in[k]) < 0 || in[k]->ty != Ty::F64 || uses(l[k]) != 1 || uses(in[k]) != 1)
                        return gather(n, l, use);
                }
                operands(in, fop == Op::FAdd || fop == Op::FMul);
                n.kind = Node::Bin;
                break;
            }
            case Op::Sar:
                if (lane_ != Ty::I32) return gather(n, l, use);
                [[fallthrough]];
            case Op::Shl:
            case Op::Shr:
            case Op::Rotl:
                if (op != Op::Rotl && std::any_of(l, l + 4, [&](const Inst* s) { return !s->ops[1]->is_const(l[0]->ops[1]->imm); })) {
                    if (std::any_of(l, l + 4, [&](const Inst* s) { return s->ops[1]->ty != lane_; })) return gather(n, l, use);
                    operands(l, false);
                    n.kind = Node::Bin;
                    break;
                }
                for (int k = 0; k < 4; ++k) {
                    if (!l[k]->ops[1]->is_const() || l[k]->ops[1]->imm != l[0]->ops[1]->imm) return gather(n, l, use);
                    x[k] = l[k]->ops[0];
                }
                n.imm = l[0]->ops[1]->imm & (8 * w_ - 1);
                if (op != Op::Rotl && n.imm != l[0]->ops[1]->imm) return gather(n, l, use);
                n.kind = op == Op::Rotl ? Node::Rot : Node::Shift;
                break;
            case Op::FExt:
            case Op::FFma:
                if (Inst* fma = op == Op::FExt ? l[0]->ops[0] : l[0]; fma->op == Op::FFma) {
                    if (!target_has_neon && !fma_of(m_.isa, f_)) return gather(n, l, use);
                    for (int k = 0; k < lanes_; ++k) {
                        fma = op == Op::FExt ? l[k]->ops[0] : l[k];
                        if (fma->op != Op::FFma || fma->ty != lane_) return gather(n, l, use);
                        Inst** to[3] = {&x[k], &y[k], &z[k]};
                        for (int j = 0; j < 3; ++j) {
                            Inst* o = fma->ops[j];
                            if (floats_ && o->op != Op::FTrunc && o->op != Op::FConst && o->op != Op::FFma) return gather(n, l, use);
                            *to[j] = o->op == Op::FTrunc ? o->ops[0] : o;
                        }
                    }
                    n.kind = Node::Bin, third = true;
                    break;
                }
                [[fallthrough]];
            case Op::Bitcast:
                for (int k = 0; k < lanes_; ++k)
                    if (!(x[k] = abs_source(l[k], floats_))) return gather(n, l, use);
                n.kind = Node::Shift;
                break;
            case Op::Neg:
            case Op::Not:
            case Op::Bswap:
            case Op::FNeg:
                for (int k = 0; k < lanes_; ++k) x[k] = l[k]->ops[0];
                n.kind = op == Op::Bswap ? Node::Rot : Node::Shift;
                n.imm = 8;
                break;
            case Op::Mul:
                if (lane_ == Ty::I32) {
                    operands(l, true);
                    n.kind = Node::Bin;
                    break;
                }
                if (std::all_of(l, l + 4, [](const Inst* s) { return s->ops[1]->is_const() && u64(s->ops[1]->imm) >> 32 == 0; })) {
                    operands(l, false);
                    n.kind = Node::Bin;
                    break;
                }
                for (int k = 0; k < 4; ++k) {
                    Inst* p = l[k]->ops[0];
                    Inst* q = l[k]->ops[1];
                    if (!is_low32_mask(p) || !is_low32_mask(q) || p == q || !single_use(p, l[k]) || !single_use(q, l[k])
                        || member(p) || member(q))
                        return gather(n, l, use);
                    x[k] = p->ops[0], y[k] = q->ops[0];
                    if (k && score(x[0], y[k]) + score(y[0], x[k]) > score(x[0], x[k]) + score(y[0], y[k]))
                        swap(x[k], y[k]);
                }
                n.kind = Node::MulLo;
                break;
            default: return gather(n, l, use);
        }
        int id = add_lanes(n);
        if (n.kind == Node::MulLo)
            for (int k = 0; k < 4; ++k) set_member(l[k]->ops[0], -1), set_member(l[k]->ops[1], -1);
        bool phi = op == Op::Phi;
        use_ = blk, end_ = phi ? blk->preds[0] : nullptr;
        int kx = build(x, depth + 1);
        if (kx < 0) return -1;
        int ky = -1;
        Node::Kind kind = nodes_[id].kind;
        if (kind == Node::Bin || kind == Node::MulLo || phi) {
            use_ = blk, end_ = phi ? blk->preds[1] : nullptr;
            ky = build(y, depth + 1);
            if (ky < 0) return -1;
        }
        if (third) {
            use_ = blk, end_ = nullptr;
            int kz = build(z, depth + 1);
            if (kz < 0) return -1;
            nodes_[id].kid[2] = kz;
        }
        nodes_[id].kid[0] = kx;
        nodes_[id].kid[1] = ky;
        return id;
    }
    static constexpr int no_node = -2;
    static int alike(const Inst* a, const Inst* b) {
        if (a == b) return 4;
        if (a->op != b->op) return 0;
        int n = 1;
        if (a->op == Op::FMul)
            for (const Inst* x : a->ops) n += contains(b->ops, x);
        return n;
    }
    int complex_node(Inst* const* l, int depth, bool iso) {
        Inst *p = l[0], *q = l[1];
        if (at(p) < 0 || at(q) < 0 || p->block != q->block || p->ty != Ty::F64 || q->ty != Ty::F64) return no_node;
        Block* blk = p->block;
        if (iso && p->op == Op::Load && !adjacent(p, q) && adjacent(q, p)) {
            Inst* r[4] = {q, p};
            int src = build(r, depth + 1);
            if (src < 0 || nodes_[src].kind != Node::Load) return -1;
            Node n{};
            n.lane[0] = p, n.lane[1] = q;
            n.kind = Node::Perm, n.kid[0] = src, n.imm = 1, n.anchor = nodes_[src].anchor, n.blk = blk;
            return add(n);
        }
        bool sum = p->op == Op::FAdd && q->op == Op::FSub, difference = p->op == Op::FSub && q->op == Op::FAdd;
        bool product = iso && p->op == Op::FMul;
        if (!sum && !difference && !product) return no_node;
        Inst *x[4] = {p->ops[0], q->ops[0]}, *y[4] = {p->ops[1], q->ops[1]};
        int s = sum ? 0 : 1;
        if (alike(x[0], y[1]) + alike(y[0], x[1]) > alike(x[0], x[1]) + alike(y[0], y[1])) swap(x[s], y[s]);
        Node n{};
        n.lane[0] = p, n.lane[1] = q;
        n.kind = product ? Node::Bin : Node::Alternate, n.imm = sum;
        int id = add_lanes(n);
        use_ = blk, end_ = nullptr;
        int kx = build(x, depth + 1);
        if (kx < 0) return -1;
        use_ = blk, end_ = nullptr;
        int ky = build(y, depth + 1);
        if (ky < 0) return -1;
        nodes_[id].kid[0] = kx, nodes_[id].kid[1] = ky;
        return id;
    }
    Block* use_ = nullptr;
    Block* end_ = nullptr;
    static bool adjacent(Inst* a, Inst* b) {
        BaseOffset<Inst> x = base_offset(a->ops[0]), y = base_offset(b->ops[0]);
        if (x.base == y.base) return y.off == x.off + 8;
        if (x.off != y.off || x.base->op != Op::Add || y.base->op != Op::Add) return false;
        for (int s = 0; s < 2; ++s)
            for (int t = 0; t < 2; ++t) {
                Inst* u = x.base->ops[1 - s];
                Inst* v = y.base->ops[1 - t];
                if (x.base->ops[s] != y.base->ops[t] || u->op != Op::Shl || v->op != Op::Shl || !u->ops[1]->is_const(3)
                    || !v->ops[1]->is_const(3))
                    continue;
                Inst* i = u->ops[0];
                Inst* j = v->ops[0];
                if (i->op == Op::SExt && j->op == Op::SExt && j->ops[0]->nsw) i = i->ops[0], j = j->ops[0];
                else if (i->op == Op::SExt || j->op == Op::SExt) continue;
                if (j->op == Op::Add && j->ops[0] == i && j->ops[1]->is_const(1)) return true;
            }
        return false;
    }

    bool latency_bound(int scalar, int vector) const {
        Vec<int> sd(nodes_.size(), -1), vd(nodes_.size(), -1);
        int s_path = 0, v_path = 0;
        for (usize k = 0; k < nodes_.size(); ++k) {
            depth(int(k), sd, vd);
            s_path = max(s_path, sd[k]), v_path = max(v_path, vd[k]);
        }
        int s_time = max(4 * s_path, scalar), v_time = max(4 * v_path, 4 * vector / 3);
        return 10 * v_time > 8 * s_time;
    }
    void depth(int k, Vec<int>& sd, Vec<int>& vd) const {
        usize u = usize(k);
        if (sd[u] >= 0) return;
        sd[u] = vd[u] = 0;
        const Node& n = nodes_[u];
        int s = 0, v = 0;
        for (int c : n.kid)
            if (c >= 0) {
                depth(c, sd, vd);
                s = max(s, sd[c]), v = max(v, vd[c]);
            }
        switch (n.kind) {
            case Node::Bin: s += 1 + 2 * (n.lane[0]->op == Op::Mul), v += 1 + (target_has_neon ? 3 : 9) * (n.lane[0]->op == Op::Mul); break;
            case Node::Shift: s += 1, v += 1; break;
            case Node::Rot: s += 1, v += rot_cost(n.imm) == 1 ? 1 : 2; break;
            case Node::MulLo: s += 3, v += 5; break;
            case Node::Perm: v += 1; break;
            case Node::Gather: v += 4; break;
            default: break;
        }
        sd[u] = s, vd[u] = v;
    }
    int gather(Node n, Inst* const* l, Block* use) {
        for (int k = 0; k < lanes_; ++k)
            if ((floats_ ? !is_float_exact(l[k]) : l[k]->ty != lane_) || member(l[k]) != 0) return -1;
        for (usize k = 0; k < nodes_.size() && floats_; ++k)
            if (nodes_[k].kind == Node::Gather && std::equal(l, l + 4, nodes_[k].lane)) return int(k);
        n.kind = Node::Gather;
        if (n.where) return add(n);
        n.blk = use ? use : b_;
        n.anchor = nullptr;
        for (int k = 0; k < lanes_; ++k)
            if (at(l[k]) >= 0 && l[k]->block == n.blk && (!n.anchor || at(l[k]) > at(n.anchor))) n.anchor = l[k];
        if (n.anchor && n.anchor->op == Op::Phi) n.anchor = last_phi(n.blk);
        return add(n);
    }

    struct Ext {
        Inst* s;
        int node, lane;
        Inst* user;
        Block* blk;
        Inst* anchor;
        u8 where;
        int slot;
    };
    bool pairs_next(const Inst* u) {
        if (u->op != Op::FAdd && u->op != Op::FSub) return false;
        Users us = users(u);
        return us.end() - us.begin() == 1 && (*us.begin())->op == Op::Store && (*us.begin())->ops[1] == u;
    }
    bool consumed(const Inst* u) {
        if (member(u) != 0 || gone(u)) return true;
        return (is_int_compare(u->op) || u->op == Op::Bitcast || u->op == Op::And) && has_users(u) && uses(u)
            && std::ranges::all_of(users(u), [&](const Inst* w) { return consumed(w); });
    }
    Vec<const Inst*> twin_;
    bool twin_next(const Inst* u, int depth = 0) {
        if (depth > 8 || u->block != b_ || (u->op != Op::FAdd && u->op != Op::FSub && u->op != Op::FMul && u->op != Op::FDiv)) return false;
        Users us = users(u);
        if (us.end() - us.begin() != 1) return false;
        const Inst* v = *us.begin();
        return v->op == Op::Store ? contains(twin_, v) && v->ops[1] == u : twin_next(v, depth + 1);
    }
    bool plan_extracts(Vec<Ext>& ex, int* cost) {
        ex.clear();
        *cost = 0;
        for (Inst* s : touched_) {
            i32 m = member(s);
            if (m <= 0) continue;
            int node = (m - 1) / 4, lane = (m - 1) % 4;
            const Node& n = nodes_[node];
            bool here = false, other = false;
            if (!has_users(s)) return false;
            for (Inst* u : users(s)) {
                if (consumed(u)) continue;
                if (u->op == Op::Store && seed_[u->id] && u->ops[0] != s) continue;
                if (pairs_ && u->op == Op::Phi) {
                    for (usize k = 0; k < u->ops.size(); ++k)
                        if (u->ops[k] == s) ex.push_back({s, node, lane, u, u->block->preds[k], nullptr, 2, int(k)});
                    other = true;
                } else if (pairs_ && u->block != n.blk) {
                    ex.push_back({s, node, lane, u, u->block, nullptr, 0, -1});
                    other = true;
                } else {
                    bool phi = n.kind == Node::Phi;
                    if (u->op == Op::Phi || u->block != n.blk || (!phi && u != sink_ && at(u) <= at(n.anchor))) return false;
                    ex.push_back({s, node, lane, u, n.blk, phi ? nullptr : n.anchor, 0, -1});
                    here |= !(pairs_ && target_has_neon && (pairs_next(u) || (n.kind == Node::Load && twin_next(u))));
                }
            }
            if (pairs_) *cost += here || (other && n.blk->loop_depth > 0) ? 1 + (lane > 0) : 0;
            else if (here) *cost += 1 + (vt_ == Ty::V256 && lane >= 2);
        }
        return true;
    }
    Inst* forward(Inst* x) const {
        while (target_has_neon && pairs_ && x->op == Op::Phi && x->ops.size() == 1 && member(x) == 0) x = x->ops[0];
        if (pairs_ || x->op != Op::Load || member(x) != 0) return x;
        i32 p = at(x);
        if (p < 0) return x;
        Addr a = addr_of(x->ops[0]);
        for (i32 q = p - 1; q >= 0 && q >= p - 512; --q) {
            Inst* i = b_->insts[q];
            if (i->op == Op::Load && i->ops[0] == x->ops[0] && i->mem == x->mem && i->ty == x->ty)
                return conflict(q, p, a, w_, false, nullptr, x->ops[0]) ? x : forward(i);
        }
        return x;
    }
    static bool computed(const Inst* v) { return v->op != Op::Load && v->op != Op::Const && v->op != Op::Arg; }
    int calls_ = -1;
    Ty lane_ = Ty::I64, vt_ = Ty::V256, st_ = Ty::I64;
    bool floats_;
    bool pairs_;
    bool dense_ = false;
    int lanes_ = 4;
    Optional<AliasInfo> ai_;
    Vec<Inst*> splat_;
    Inst* sink_ = nullptr;
    int calls() {
        if (calls_ < 0) {
            calls_ = 0;
            for (Inst* i : insts_of(f_)) calls_ += i->op == Op::Call || i->op == Op::Ret;
        }
        return calls_;
    }
    int rot_cost(i64 r) const { return (lane_ == Ty::I64 && r == 32) || r % 8 == 0 ? 1 : 3; }

    Inst* make(Op op, Ty ty, InitList<Inst*> ops, Inst* anchor, Block* blk = nullptr, u8 where = 0) {
        Inst* v = f_.new_inst(op, ty);
        set_operands(v, ops);
        v->block = blk ? blk : b_;
        if (is_ivec_ty(ty) && op != Op::VOp && op != Op::VConst && op != Op::Load) v->mem = lane_;
        placed_.push_back({v->block, anchor, where, v});
        return v;
    }
    Inst* to_f32(Inst* s, Inst* anchor, Block* blk = nullptr, u8 where = 0) {
        if (s->op != Op::FConst) return make(Op::FTrunc, Ty::F32, {s}, anchor, blk, where);
        Inst* k = make(Op::FConst, Ty::F32, {}, anchor, blk, where);
        k->fimm = f64(f32(s->fimm));
        return k;
    }
    static constexpr i64 lane_blend_high = 0x0E | 2 << vop_map_shift | vop_has_imm | i64{0xF0} << vop_imm_shift;
    i64 ymm() const { return vt_ == Ty::V256 ? vop_l256 | vop_d256 | vop_x256 | vop_y256 : 0; }
    Vec<Pair<i64, Inst*>> vconsts_;
    Inst* vconst(const u8* bytes) {
        i64 g = pool_constant(m_, f_, bytes, ty_size(vt_));
        for (auto& [k, c] : vconsts_)
            if (k == g) return c;
        Block* e = f_.blocks[0];
        Inst* c = make(Op::VConst, pairs_ ? Ty::V128 : vt_, {}, nullptr, e, e == b_ || pairs_ ? 0 : 2);
        c->imm = g;
        vconsts_.push_back({g, c});
        return c;
    }
    Inst* scalar_const(i64 v) {
        Inst* c = make(Op::Const, Ty::I32, {}, nullptr);
        c->imm = v;
        return c;
    }
    Inst* emit(int ni) {
        Node& n0 = nodes_[ni];
        if (n0.vec) return n0.vec;
        if (n0.kind == Node::Phi) {
            Inst* v = n0.vec = make(Op::Phi, vt_, {}, nullptr, n0.blk, 1);
            set_operands(v, {emit(n0.kid[0]), emit(n0.kid[1])});
            return v;
        }
        Node n = n0;
        Inst* a = n.kid[0] >= 0 ? emit(n.kid[0]) : nullptr;
        Inst* c = n.kid[1] >= 0 ? emit(n.kid[1]) : nullptr;
        Inst* e = n.kid[2] >= 0 ? emit(n.kid[2]) : nullptr;
        if (n0.vec) return n0.vec;
        Inst* v = nullptr;
        switch (n.kind) {
            case Node::Const: {
                u8 bytes[32];
                for (int k = 0; k < lanes_; ++k) {
                    f32 narrow = f32(n.lane[k]->fimm);
                    std::memcpy(bytes + w_ * k, floats_ ? static_cast<const void*>(&narrow) : &n.lane[k]->imm, usize(w_));
                }
                v = vconst(bytes);
                break;
            }
            case Node::Gather: {
                if (pairs_) {
                    v = make(Op::VPack, vt_, {n.lane[0], n.lane[1]}, n.anchor, n.blk, n.where);
                    break;
                }
                Inst* s[4];
                for (int k = 0; k < 4; ++k) {
                    s[k] = make(Op::Splat, Ty::V128, {floats_ ? to_f32(n.lane[k], n.anchor) : n.lane[k]}, n.anchor);
                    s[k]->imm = floats_ ? splat_low_any : splat_low_zero;
                }
                Inst* x = make(Op::VOp, Ty::V128, {s[0], s[1]}, n.anchor);
                Inst* y = make(Op::VOp, Ty::V128, {s[2], s[3]}, n.anchor);
                x->imm = y->imm = floats_ ? x86_vop_unpcklps : lane_ == Ty::I32 ? 0x62 : 0x6C;
                if (lane_ != Ty::I64) {
                    v = make(Op::VOp, Ty::V128, {x, y}, n.anchor);
                    v->imm = floats_ ? 0x14 : 0x6C;
                } else {
                    Inst* x256 = make(Op::VOp, vt_, {x}, n.anchor);
                    x256->imm = 0x6F | vop_unary | vop_vex | vop_d256;
                    v = make(Op::VOp, vt_, {x256, y}, n.anchor);
                    v->imm = x86_vop_inserti128_hi;
                }
                break;
            }
            case Node::Splat:
                if (pairs_ && !n.where && n.blk && n.blk == n.lane[0]->block) {
                    Inst*& s = splat_[n.lane[0]->id];
                    v = s ? s : s = make(Op::Splat, vt_, {n.lane[0]}, n.anchor, n.blk);
                    break;
                }
                v = make(Op::Splat, vt_, {floats_ ? to_f32(n.lane[0], n.anchor, n.blk, n.where) : n.lane[0]}, n.anchor, n.blk, n.where);
                break;
            case Node::Load:
                if (n.imm) {
                    Inst* x = make(Op::Load, Ty::V128, {n.lane[0]->ops[0]}, n.anchor);
                    Inst* y = make(Op::Load, Ty::V128, {n.lane[2]->ops[0]}, n.anchor);
                    x->mem = y->mem = Ty::V128;
                    Inst* x256 = make(Op::VOp, vt_, {x}, n.anchor);
                    x256->imm = 0x6F | vop_unary | vop_vex | vop_d256;
                    v = make(Op::VOp, vt_, {x256, y}, n.anchor);
                    v->imm = x86_vop_inserti128_hi;
                } else {
                    Inst* addr = n.lane[0]->ops[0];
                    if (pairs_ && n.anchor != n.lane[0]) {
                        Inst* k = make(Op::Const, Ty::I64, {}, nullptr, f_.blocks[0]);
                        k->imm = -8;
                        addr = make(Op::Add, Ty::I64, {n.lane[1]->ops[0], k}, n.anchor, n.blk);
                    }
                    v = make(Op::Load, vt_, {addr}, n.anchor, n.blk, n.where);
                    v->mem = vt_;
                }
                break;
            case Node::Bin:
                if (e) {
                    v = make(target_has_neon ? Op::FFma : Op::VOp, vt_, {a, c, e}, n.anchor, n.blk);
                    if (!target_has_neon) v->imm = 0xA8 | 1 << vop_map_shift | vop_dst_src | vop_vex | (pairs_ ? vop_w : 0);
                    break;
                }
                if (Op op = n.lane[0]->op; op == Op::Shl || op == Op::Shr || op == Op::Sar) {
                    u8 bytes[32];
                    for (int j = 0; j < 32; ++j) bytes[j] = j % w_ ? 0 : u8(8 * w_ - 1);
                    bool in_range = std::all_of(n.lane, n.lane + 4, [&](const Inst* s) {
                        const Inst* k = s->ops[1]->op == Op::And ? s->ops[1]->ops[1] : s->ops[1];
                        return k->is_const() && u64(k->imm) < u64(8 * w_);
                    });
                    v = make(Op::VOp, vt_, {a, in_range ? c : make(Op::And, vt_, {c, vconst(bytes)}, n.anchor)}, n.anchor);
                    v->imm = (op == Op::Shl ? 0x47 : op == Op::Shr ? 0x45 : 0x46) | 1 << vop_map_shift | (w_ == 8 ? vop_w : 0) | ymm();
                    break;
                }
                if (n.lane[0]->op == Op::Mul && lane_ == Ty::I64) {
                    Inst* shift = scalar_const(32);
                    Inst* low = make(Op::VOp, vt_, {a, c}, n.anchor);
                    Inst* high = make(Op::VOp, vt_, {make(Op::Shr, vt_, {a, shift}, n.anchor), c}, n.anchor);
                    low->imm = high->imm = 0xF4 | ymm();
                    v = make(Op::Add, vt_, {low, make(Op::Shl, vt_, {high, shift}, n.anchor)}, n.anchor);
                    break;
                }
                if (int m = select_minmax(n.lane[0])) {
                    v = make(Op::VOp, vt_, {a, c}, n.anchor);
                    v->imm = m == 2 || m == -2 ? x86_vop_pmaxminud(m > 0, false) : x86_vop_pmaxminsd(m > 0, false);
                    break;
                }
                v = make(n.lane[0]->op == Op::Mul ? Op::VOp : n.lane[0]->op == Op::FRound32 ? n.lane[0]->ops[0]->op : n.lane[0]->op,
                         vt_, {a, c}, n.anchor, n.blk);
                if (n.lane[0]->op == Op::Mul) v->imm = x86_vop_pmull(false, false);
                break;
            case Node::Shift: {
                Op op = n.lane[0]->op;
                bool abs = op == Op::FExt || op == Op::Bitcast;
                if (abs || op == Op::Neg || op == Op::Not || op == Op::FNeg) {
                    u8 bytes[32];
                    for (int j = 0; j < 32; ++j) bytes[j] = abs ? (j % w_ == w_ - 1 ? 0x7F : 0xFF) : op == Op::Not ? 0xFF : op == Op::FNeg && j % w_ == w_ - 1 ? 0x80 : 0;
                    v = op == Op::Neg ? make(Op::Sub, vt_, {vconst(bytes), a}, n.anchor)
                                      : make(op == Op::Not ? Op::Xor : Op::VOp, vt_, {a, vconst(bytes)}, n.anchor, n.blk);
                    if (abs || op == Op::FNeg) v->imm = x86_vop_logic_xmm(pairs_, abs ? 0 : 3);
                    break;
                }
                v = make(op, vt_, {a, scalar_const(n.imm)}, n.anchor);
                break;
            }
            case Node::MulLo:
                v = make(Op::VOp, vt_, {a, c}, n.anchor);
                v->imm = 0xF4 | ymm();
                break;
            case Node::Alternate: {
                Inst* sub = make(Op::FSub, vt_, {a, c}, n.anchor, n.blk);
                Inst* sum = make(Op::FAdd, vt_, {a, c}, n.anchor, n.blk);
                v = make(Op::VOp, vt_, {n.imm ? sum : sub, n.imm ? sub : sum}, n.anchor, n.blk);
                v->imm = lane_blend_high;
                break;
            }
            case Node::Perm:
                v = make(Op::VOp, vt_, {a}, n.anchor, pairs_ ? n.blk : nullptr);
                if (pairs_)
                    v->imm = 0x70 | vop_unary | vop_has_imm | i64{0x4E} << vop_imm_shift;
                else if (lane_ == Ty::I64)
                    v->imm = 0x00 | 2 << vop_map_shift | vop_w | vop_vex | vop_unary | vop_has_imm | n.imm << vop_imm_shift
                        | vop_l256 | vop_d256 | vop_x256;
                else
                    v->imm = 0x70 | vop_unary | vop_has_imm | n.imm << vop_imm_shift;
                break;
            case Node::Rot: {
                i64 r = n.imm, bits = 8 * w_;
                if (r == 0) {
                    v = a;
                } else if (lane_ == Ty::I64 && r == 32) {
                    v = make(Op::VOp, vt_, {a}, n.anchor);
                    v->imm = 0x70 | vop_unary | vop_has_imm | i64{0xB1} << vop_imm_shift | (ymm() & ~vop_y256);
                } else if (r % 8 == 0) {
                    u8 mask[32];
                    bool swap = n.lane[0]->op == Op::Bswap;
                    for (int j = 0; j < 32; ++j)
                        mask[j] = u8((j % 16) / w_ * w_ + (swap ? w_ - 1 - j % w_ : (j % w_ - r / 8 + w_) % w_));
                    Inst* mk = vconst(mask);
                    v = make(Op::VOp, vt_, {a, mk}, n.anchor);
                    v->imm = 0x00 | 1 << vop_map_shift | ymm();
                } else {
                    Inst* hi = make(Op::Shl, vt_, {a, scalar_const(r)}, n.anchor);
                    Inst* lo = make(Op::Shr, vt_, {a, scalar_const(bits - r)}, n.anchor);
                    v = make(Op::Or, vt_, {hi, lo}, n.anchor);
                }
                break;
            }
            default: break;
        }
        return nodes_[ni].vec = v;
    }

    void rebuild(Block* blk, Vec<Inst*> dropped) {
        sort(dropped);
        Vec<Inst*> out;
        out.reserve(blk->insts.size() + placed_.size());
        usize k = 0;
        Vec<Inst*> after_phis;
        for (Place& p : placed_)
            if (p.blk == blk && p.where == 1) out.push_back(p.v);
        for (; k < blk->insts.size() && blk->insts[k]->op == Op::Phi; ++k) {
            out.push_back(blk->insts[k]);
            for (Place& p : placed_)
                if (p.blk == blk && p.where == 0 && p.anchor == blk->insts[k]) after_phis.push_back(p.v);
        }
        for (Place& p : placed_)
            if (p.blk == blk && p.where == 0 && !p.anchor) out.push_back(p.v);
        for (Inst* v : after_phis) out.push_back(v);
        Vec<Vec<Inst*>> after(blk->insts.size()), before(blk->insts.size());
        for (Place& p : placed_)
            if (p.blk == blk && p.where == 0 && p.anchor && p.anchor->op != Op::Phi)
                after[at(p.anchor)].push_back(p.v);
            else if (p.blk == blk && p.where == 3) before[at(p.anchor)].push_back(p.v);
        for (; k < blk->insts.size(); ++k) {
            Inst* i = blk->insts[k];
            if (is_terminator(i->op))
                for (Place& p : placed_)
                    if (p.blk == blk && p.where == 2) out.push_back(p.v);
            for (Inst* v : before[k]) out.push_back(v);
            if (!std::binary_search(dropped.begin(), dropped.end(), i)) out.push_back(i);
            for (Inst* v : after[k]) out.push_back(v);
        }
        blk->set_insts(std::move(out));
    }

    void emit_extracts(const Vec<Ext>& ex) {
        struct Made {
            const Ext* x;
            Inst* e;
        };
        Vec<Made> made;
        for (const Ext& x : ex) {
            Inst* e = nullptr;
            for (Made& m : made)
                if (m.x->node == x.node && m.x->lane == x.lane && m.x->blk == x.blk && m.x->where == x.where) e = m.e;
            if (!e) {
                Inst* v = nodes_[x.node].vec;
                int lane = x.lane;
                if (pairs_) {
                    e = make(Op::VLane, Ty::F64, {v}, x.anchor, x.blk, x.where);
                    e->imm = lane;
                } else {
                    if (vt_ == Ty::V256) {
                        v = make(Op::VOp, Ty::V128, {v}, x.anchor);
                        v->imm = lane >= 2 ? x86_vop_high128 : x86_vop_low128;
                        lane &= 1;
                    }
                    e = make(Op::VToInt, lane_, {v}, x.anchor);
                    e->imm = lane == 0 ? i64(lane_ == Ty::I64 ? VToIntKind::Low64 : VToIntKind::Low32)
                                       : i64(VToIntKind::Extract) | lane << 8 | w_ << 16;
                }
                made.push_back({&x, e});
            }
            for (usize k = 0; k < x.user->ops.size(); ++k)
                if (x.user->ops[k] == x.s && (x.slot < 0 || x.slot == int(k))) set_operand(x.user, k, e);
        }
    }

    static Inst* first_load(Inst* x, int depth, int& skip) {
        if (x->op == Op::Load && ((x->mem == Ty::F32 && x->ty == Ty::F64) || (x->mem == Ty::I32 && x->ty == Ty::I32))) return skip-- ? nullptr : x;
        if (depth > 12
            || (x->op != Op::Mul && x->op != Op::Add && x->op != Op::Sub && x->op != Op::FRound32 && x->op != Op::FAdd && x->op != Op::FSub
                && x->op != Op::FMul && x->op != Op::FDiv))
            return nullptr;
        for (Inst* o : x->ops)
            if (Inst* l = first_load(o, depth + 1, skip)) return l;
        return nullptr;
    }
    static bool same_value(const Inst* x, const Inst* y) {
        return x == y || (x->op == Op::FConst && y->op == Op::FConst && std::bit_cast<u64>(x->fimm) == std::bit_cast<u64>(y->fimm));
    }
    bool accumulators(Block* b, int nth) {
        if (b->preds.size() != 2 || (b->preds[0] == b) == (b->preds[1] == b) || b->succs.size() != 2 || b == f_.blocks[0])
            return false;
        usize latch = b->preds[0] == b ? 0 : 1;
        Block* pre = b->preds[1 - latch];
        Block* exit = b->succs[0] == b ? b->succs[1] : b->succs[0];
        const Ty sum = floats_ ? Ty::F64 : Ty::I32;
        usize phis = 0;
        for (usize k = 0; k < b->count_leading(Op::Phi); ++k) phis += b->insts[k]->ty == sum;
        if (exit == b || phis < 4) return false;
        b_ = b, lane_ = floats_ ? Ty::F32 : Ty::I32, st_ = sum, w_ = 4, vt_ = Ty::V128;
        number();
        users_.start.clear();
        Vec<u32> in_b;
        in_b.assign(usize(f_.next_id), 0);
        for (Inst* i : b->insts)
            for (Inst* o : i->ops) ++in_b[o->id];
        struct C {
            Inst* phi;
            Inst* upd;
            Inst* x;
            Addr a;
        };
        Vec<C> cand;
        for (Inst* p : b->phis()) {
            if (p->ty != sum || (floats_ && !is_float_exact(p->ops[1 - latch]))) continue;
            Inst* l = p->ops[latch];
            if ((floats_ && l->op != Op::FRound32) || at(l) < 0 || uses(p) != 1 || in_b[l->id] != 1) continue;
            Inst* u = floats_ ? l->ops[0] : l;
            if (at(u) < 0 || (floats_ && uses(u) != 1) || u->ty != sum) continue;
            Inst* x = nullptr;
            if (u->op == Op::FAdd || u->op == Op::FMul || u->op == Op::Add) x = u->ops[0] == p ? u->ops[1] : u->ops[1] == p ? u->ops[0] : nullptr;
            else if ((u->op == Op::FSub || u->op == Op::Sub) && u->ops[0] == p) x = u->ops[1];
            if (!x || x == p) continue;
            int skip = nth;
            Inst* ld = first_load(x, 0, skip);
            if (!ld || at(ld) < 0) continue;
            Addr a = addr_of(ld->ops[0]);
            if (a.ok) cand.push_back({p, l, x, a});
        }
        if (cand.size() < 4) return false;
        stable_sort(cand, [](const C& x, const C& y) { return addr_less(x.a, y.a); });
        bool changed = false;
        Block* mid = nullptr;
        for (usize k = 0; k + 3 < cand.size();) {
            const C* g = &cand[k];
            bool ok = true;
            auto step = [&](const C& c) { return floats_ ? c.upd->ops[0]->op : c.upd->op; };
            Op op = step(g[0]);
            for (int j = 1; j < 4 && ok; ++j)
                ok = g[j].a.same_terms(g[0].a) && g[j].a.off == g[0].a.off + 4 * j && step(g[j]) == op
                    && same_value(g[j].phi->ops[1 - latch], g[0].phi->ops[1 - latch]);
            Inst* xs[4] = {g[0].x, g[1].x, g[2].x, g[3].x};
            rollback(0, 0);
            int r = ok ? build(xs, 0) : -1;
            if (r < 0 || nodes_[r].kind == Node::Splat) {
                ++k;
                continue;
            }
            placed_.clear();
            vconsts_.clear();
            Inst* vphi = f_.new_inst(Op::Phi, Ty::V128);
            vphi->ops.assign(2, nullptr);
            vphi->mem = lane_;
            vphi->block = b;
            Inst* xv = emit(r);
            Inst* v = make(op, Ty::V128, {vphi, xv}, nodes_[r].anchor);
            Inst* init = g[0].phi->ops[1 - latch];
            set_operand(vphi, latch, v);
            set_operand(vphi, 1 - latch, make(Op::Splat, Ty::V128, {floats_ ? to_f32(init, nullptr, pre, 2) : init}, nullptr, pre, 2));
            Vec<Block*> blocks = {b, pre};
            if (pre != f_.blocks[0]) blocks.push_back(f_.blocks[0]);
            for (Place& p : placed_)
                if (!contains(blocks, p.blk)) blocks.push_back(p.blk);
            for (Block* x : blocks) rebuild(x, {});
            b->insert_at(b->count_leading(Op::Phi), vphi);
            number();
            bool live = false;
            for (int j = 0; j < 4; ++j) live |= uses(g[j].upd) > 1;
            if (live) {
                if (!mid) mid = split_edge(f_, b, usize(find(b->succs, exit) - b->succs.begin()));
                IRBuilder mb = IRBuilder(f_).before_terminator(mid);
                Inst* lane[4];
                for (int j = 0; j < 4; ++j) {
                    if (!floats_) {
                        lane[j] = mb.make(Op::VToInt, Ty::I32, {v});
                        set_imm(lane[j], j ? i64(VToIntKind::Extract) | j << 8 | w_ << 16 : i64(VToIntKind::Low32));
                        continue;
                    }
                    Inst* x = v;
                    if (j) {
                        x = mb.make(Op::VOp, Ty::V128, {v, v});
                        set_imm(x, x86_vop_shufps(target_has_neon ? j * 0x55 : j));
                    }
                    Inst* e = mb.make(Op::VToInt, Ty::F32, {x});
                    set_imm(e, i64(VToIntKind::LowF32));
                    lane[j] = mb.make(Op::FExt, Ty::F64, {e});
                }
                for (Block* x : f_.blocks) {
                    if (x == b || x == mid) continue;
                    for (Inst* i : x->insts)
                        for (int j = 0; j < 4; ++j) replace_operand(i, g[j].upd, lane[j]);
                }
            }
            rollback(0, 0);
            users_.start.clear();
            changed = true;
            k += 4;
        }
        return changed;
    }

    bool tree(Inst* const* l, const Array<Inst*, 4>* g) {
        rollback(0, 0);
        usize n = usize(f_.next_id);
        if (seed_.size() < n) seed_.resize(n, 0), gone_.resize(n, 0), splat_.resize(n, nullptr);
        if (g) seed_[(*g)[0]->id] = seed_[(*g)[1]->id] = 1;
        use_ = b_, end_ = nullptr;
        int r = build(l, 0), gain = g && !target_has_neon ? 2 : 0, cost = 0;
        Vec<Ext> ex;
        bool ok = r >= 0 && nodes_[r].kind != Node::Splat && nodes_[r].kind != Node::Gather
            && nodes_[r].kind != Node::Const;
        for (const Node& n : nodes_) {
            if (n.kind == Node::Gather) ok &= member(n.lane[0]) == 0 && member(n.lane[1]) == 0;
            bool out = (n.blk ? n.blk : b_)->loop_depth < b_->loop_depth;
            gain += n.kind == Node::Bin ? (n.lane[0]->op == Op::FDiv ? 6 : 2)
                : n.kind == Node::Load || n.kind == Node::Phi ? (target_has_neon && n.kind == Node::Load ? 0 : 2) : 0;
            gain -= n.kind == Node::Perm || n.kind == Node::Alternate;
            gain -= out ? 0 : n.kind == Node::Gather ? 3 : n.kind == Node::Splat && !splat_[n.lane[0]->id] ? (target_has_neon ? 1 : 2) : 0;
        }
        ok = ok && plan_extracts(ex, &cost) && gain > cost;
        if (ok) {
            placed_.clear();
            Inst* v = emit(r);
            Vec<Inst*> dropped;
            if (g) {
                Inst* last = at((*g)[0]) < at((*g)[1]) ? (*g)[1] : (*g)[0];
                make(Op::Store, Ty::None, {(*g)[0]->ops[0], v}, last)->mem = vt_;
                dropped = {(*g)[0], (*g)[1]};
            }
            emit_extracts(ex);
            if (sink_) {
                const Node& n = nodes_[r];
                placed_.push_back({b_, n.anchor, 0, sink_});
                dropped.push_back(sink_);
            }
            Vec<Block*> blocks = {b_};
            for (Place& p : placed_)
                if (!contains(blocks, p.blk)) blocks.push_back(p.blk);
            for (Block* x : blocks) rebuild(x, dropped);
            for (Inst* s : touched_)
                if (member(s) > 0) gone_[s->id] = 1;
            number();
            users_.start.clear();
        }
        if (g) seed_[(*g)[0]->id] = seed_[(*g)[1]->id] = 0;
        rollback(0, 0);
        return ok;
    }
    bool sums(Block* b) {
        b_ = b;
        for (Inst* y : b->insts) {
            if (y->op != Op::FAdd || y->ty != Ty::F64 || gone(y)) continue;
            for (int s = 0; s < 2; ++s) {
                Inst* x = y->ops[s];
                Inst* p1 = y->ops[1 - s];
                if (x->op != Op::FAdd || x->block != b || gone(x) || x == p1 || live_uses(x) != 1) continue;
                for (int t = 0; t < 2; ++t) {
                    Inst* p0 = x->ops[t];
                    if (p0->op != p1->op || p0->block != b || p0->ty != Ty::F64 || p0 == p1 || at(p0) > at(p1)
                        || (p0->op != Op::FAdd && p0->op != Op::FSub && p0->op != Op::FMul && p0->op != Op::FDiv))
                        continue;
                    sink_ = at(x) < at(p1) ? x : nullptr;
                    Inst* l[4] = {p0, p1};
                    bool ok = tree(l, nullptr);
                    sink_ = nullptr;
                    if (ok) return true;
                }
            }
        }
        return false;
    }
    Vec<u8> gone_;
    bool gone(const Inst* i) const { return usize(i->id) < gone_.size() && gone_[i->id]; }
    usize live_uses(const Inst* x) {
        usize n = 0;
        for (Inst* u : users(x)) n += !gone(u);
        return n;
    }

    bool block(Block* b, Ty lane) {
        b_ = b;
        if (!pairs_) {
            lane_ = lane;
            st_ = floats_ ? Ty::F64 : lane;
            w_ = ty_size(lane);
            vt_ = lane == Ty::I64 ? Ty::V256 : Ty::V128;
            number();
        }
        struct S {
            Inst* st;
            Addr a;
        };
        Vec<S> ss;
        for (Inst* i : b->insts)
            if (i->op == Op::Store && i->mem == lane && i->ops[1]->ty == st_ && (floats_ || pairs_ || computed(i->ops[1])))
                ss.push_back({i, addr_of(i->ops[0])});
        stable_sort(ss, [](const S& x, const S& y) { return addr_less(x.a, y.a); });
        if (pairs_) {
            twin_.clear();
            dense_ = target_has_neon && std::ranges::count_if(b->insts, [](const Inst* i) {
                return i->ty == Ty::F64 && (i->op == Op::FMul || i->op == Op::FAdd || i->op == Op::FSub);
            }) >= 40;
            for (usize k = 0; target_has_neon && k + 1 < ss.size(); ++k)
                if (ss[k].a.ok && ss[k + 1].a.same_terms(ss[k].a) && ss[k + 1].a.off == ss[k].a.off + 8 && ss[k].st->ops[1]->op == ss[k + 1].st->ops[1]->op)
                    twin_.push_back(ss[k].st), twin_.push_back(ss[k + 1].st);
            bool repeated = false;
            auto scan = [&] {
                for (usize k = 1; k < ss.size(); ++k) {
                    const Addr& a = ss[k - 1].a;
                    if (!ss[k].a.same_terms(a)) continue;
                    repeated |= ss[k].a.off == a.off;
                    if (a.off > INT64_MAX - 8 || ss[k].a.off != a.off + 8) continue;
                    Array<Inst*, 4> g = {ss[k - 1].st, ss[k].st, nullptr, nullptr};
                i32 lo, hi;
                span(g.data(), lo, hi);
                Inst* vals[4] = {g[0]->ops[1], g[1]->ops[1]};
                if (!clash(lo, hi, g) && tree(vals, &g)) return true;
            }
            return false;
            };
            if (scan()) return true;
            if (!repeated) return false;
            sort(ss, [&](const S& x, const S& y) { return at(x.st) < at(y.st); });
            return scan();
        }
        Vec<Array<Inst*, 4>> groups;
        Vec<u8> used(ss.size(), 0);
        for (usize k = 0; k + 3 < ss.size();) {
            bool ok = ss[k].a.ok;
            for (usize j = 1; j < 4 && ok; ++j)
                ok = ss[k + j].a.same_terms(ss[k].a) && ss[k + j].a.off == ss[k].a.off + w_ * i64(j);
            if (!ok) {
                ++k;
                continue;
            }
            groups.push_back({ss[k].st, ss[k + 1].st, ss[k + 2].st, ss[k + 3].st});
            used[k] = used[k + 1] = used[k + 2] = used[k + 3] = 1;
            k += 4;
        }
        usize whole = groups.size();
        if (lane == Ty::I64) {
            Vec<usize> pairs;
            for (usize k = 0; k + 1 < ss.size(); ++k)
                if (!used[k] && !used[k + 1] && ss[k].a.same_terms(ss[k + 1].a) && ss[k + 1].a.off == ss[k].a.off + 8)
                    pairs.push_back(k), used[k] = used[k + 1] = 1;
            for (usize k = 0; k + 1 < pairs.size(); k += 2) {
                usize p = pairs[k], q = pairs[k + 1];
                if (at(ss[q].st) < at(ss[p].st)) swap(p, q);
                groups.push_back({ss[p].st, ss[p + 1].st, ss[q].st, ss[q + 1].st});
            }
        }
        if (groups.empty()) return false;
        if (seed_.size() < usize(f_.next_id)) seed_.resize(usize(f_.next_id), 0);
        for (auto& g : groups)
            for (Inst* s : g) seed_[s->id] = 1;
        nodes_.clear();
        rollback(0, 0);
        Vec<Pair<Array<Inst*, 4>, int>> roots;
        Vec<u8> splits;
        for (auto& g : groups) {
            i32 lo, hi;
            span(g.data(), lo, hi);
            bool split = usize(&g - groups.data()) >= whole;
            usize mark = nodes_.size(), tmark = touched_.size();
            Inst* vals[4] = {g[0]->ops[1], g[1]->ops[1], g[2]->ops[1], g[3]->ops[1]};
            int r = clash(lo, hi, g) ? -1 : build(vals, 0);
            Node::Kind rk = r < 0 ? Node::Splat : nodes_[r].kind;
            int gain = 3, cost = 0;
            bool packs = false;
            for (usize k = mark; k < nodes_.size(); ++k) {
                const Node& n = nodes_[k];
                gain += n.kind == Node::Bin || n.kind == Node::Load ? 3 : 0;
                cost += n.kind == Node::Gather ? 4 : n.kind == Node::Splat;
                packs |= n.kind == Node::Gather;
            }
            if (rk == Node::Splat || rk == Node::Const || rk == Node::Gather || (floats_ && packs && cost >= gain)) {
                rollback(mark, tmark);
                for (Inst* s : g) seed_[s->id] = 0;
                continue;
            }
            roots.push_back({g, r});
            splits.push_back(split);
        }
        Vec<Ext> ex;
        int ex_cost = 0;
        bool ok = !roots.empty();
        for (const Node& n : nodes_)
            if (n.kind == Node::Gather)
                for (Inst* x : n.lane) ok &= member(x) == 0;
        if (!floats_) {
        int scalar = 4 * int(roots.size()), vector = int(roots.size());
        bool ops = false;
        for (u8 sp : splits) vector += 3 * sp;
        for (const Node& n : nodes_) {
            switch (n.kind) {
                case Node::Load: scalar += 4, vector += n.imm ? 4 : 1; break;
                case Node::Bin:
                case Node::Shift:
                case Node::Rot:
                    scalar += 4;
                    vector += n.kind == Node::Rot ? rot_cost(n.imm) : 1 + (n.lane[0]->op == Op::Mul) * (lane_ == Ty::I64 ? 4 : 1);
                    break;
                case Node::MulLo: scalar += 12, vector += 1; break;
                case Node::Const:
                case Node::Splat:
                case Node::Perm: vector += 1; break;
                case Node::Gather: vector += target_has_neon ? 12 : vt_ == Ty::V256 ? 8 : 7; break;
                default: break;
            }
            ops |= n.kind != Node::Load && n.kind != Node::Gather;
        }
        ok = ok && ops && 10 * vector <= 7 * scalar;
        ok = ok && (b_->loop_depth || !latency_bound(scalar, vector));
        if (ok && vt_ == Ty::V256) vector += calls();
        ok = ok && 10 * vector <= 7 * scalar && plan_extracts(ex, &ex_cost) && 10 * (vector + ex_cost) <= 7 * scalar;
        }
        if (!ok) {
            rollback(0, 0);
            for (auto& g : groups)
                for (Inst* x : g) seed_[x->id] = 0;
            return false;
        }
        placed_.clear();
        vconsts_.clear();
        Vec<Inst*> dropped;
        for (usize k = 0; k < roots.size(); ++k) {
            auto& [g, r] = roots[k];
            Inst* v = emit(r);
            i32 lo, hi;
            span(g.data(), lo, hi);
            Inst* last = b_->insts[hi];
            if (splits[k]) {
                Inst* x = make(Op::VOp, Ty::V128, {v}, last);
                x->imm = x86_vop_low128;
                Inst* y = make(Op::VOp, Ty::V128, {v}, last);
                y->imm = x86_vop_high128;
                make(Op::Store, Ty::None, {g[0]->ops[0], x}, last)->mem = Ty::V128;
                make(Op::Store, Ty::None, {g[2]->ops[0], y}, last)->mem = Ty::V128;
            } else {
                make(Op::Store, Ty::None, {g[0]->ops[0], v}, last)->mem = vt_;
            }
            for (Inst* s : g) dropped.push_back(s);
        }
        emit_extracts(ex);
        Vec<Block*> blocks = {b_};
        for (Place& p : placed_)
            if (!contains(blocks, p.blk)) blocks.push_back(p.blk);
        for (Block* x : blocks) rebuild(x, dropped);
        rollback(0, 0);
        for (auto& g : groups)
            for (Inst* x : g) seed_[x->id] = 0;
        number();
        if (floats_) users_.start.clear();
        return true;
    }
};

}

bool slp_vectorize(const Module& m, Function& f) {
    compute_rpo(f);
    bool seed = false;
    for (Block* b : f.blocks) {
        int stores = 0;
        for (Inst* i : b->insts) {
            stores += i->op == Op::Store && i->mem == Ty::F64 && i->ops[1]->ty == Ty::F64;
            if (i->op == Op::FAdd && i->ty == Ty::F64)
                for (Inst* o : i->ops) seed |= o->op == Op::FAdd && o->block == b;
        }
        seed |= stores >= 2;
        if (seed) break;
    }
    if (!seed) return false;
    compute_dominators(f);
    compute_loop_depth(f);
    return SlpQ::Pass(m, f, false, true).run();
}

bool slp_vectorize_f32x4(const Module& m, Function& f) {
    if (!SlpQ::Pass(m, f, true).run()) return false;
    compute_rpo(f);
    return true;
}

bool slp_vectorize_int(const Module& m, Function& f) {
    if (!(target_has_neon || (isa_of(m.isa, f) & Avx2))) return false;
    bool sums = target_has_neon && SlpQ::Pass(m, f, false).int_sums();
    if (sums) compute_rpo(f);
    if (!SlpQ::Pass::int_seeds(f)) return sums;
    compute_dominators(f);
    compute_loop_depth(f);
    return SlpQ::Pass(m, f, false).run() || sums;
}

}
