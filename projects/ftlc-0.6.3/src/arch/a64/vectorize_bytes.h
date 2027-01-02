// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

class ByteReducer {
   public:
    explicit ByteReducer(Function& f, Vec<Block*>* rest = nullptr, int copies = 2) : f_(f), rest_(rest), copies_(copies) {}
    bool run() {
        return each_loop_block(f_, [&](Block* b) { return run_block(b); });
    }
    bool run_block(Block* b) {
        CountedLoop c;
        if (!match(b, c)) return false;
        if (Facts::on) [[unlikely]] Facts::vectorized(f_, b, "narrow counts and extremes");
        if (rest_) rest_->push_back(b);
        return transform(c), true;
    }

   private:
    struct Red {
        Inst *phi, *upd, *val;
        int minmax;
        bool sum = false;
        bool bits = false;
        bool test = false;
        bool product = false;
    };
    Function& f_;
    Vec<Block*>* rest_;
    IRBuilder ib_{f_};
    Vec<Red> reds_;
    Vec<const Inst*> ok_;
    int copies_;
    Ty lane_ = Ty::None;
    bool uns_ = false, wide_count_ = false;

    i64 lane_top() const { return lane_ == Ty::I8 ? 255 : 65535; }
    bool range(const Inst* x, i64& lo, i64& hi) const {
        if (x->is_const()) return lo = hi = x->imm, true;
        bool b8 = x->op == Op::ZExt8 || x->op == Op::SExt8, b16 = x->op == Op::ZExt16 || x->op == Op::SExt16;
        if (x->op == Op::Load && x->ty == Ty::I32 && (x->mem == Ty::I8 || x->mem == Ty::I16)) {
            b8 = x->mem == Ty::I8, b16 = !b8;
            i64 n = b8 ? 128 : 32768;
            lo = x->mem_signed ? -n : 0, hi = x->mem_signed ? n - 1 : 2 * n - 1;
            return true;
        }
        if (b8 || b16) {
            i64 n = b8 ? 128 : 32768;
            bool sg = x->op == Op::SExt8 || x->op == Op::SExt16;
            lo = sg ? -n : 0, hi = sg ? n - 1 : 2 * n - 1;
            return true;
        }
        if (x->op == Op::And && x->ops[1]->is_const() && x->ops[1]->imm >= 0) return lo = 0, hi = x->ops[1]->imm, true;
        return false;
    }
    bool fits(i64 lo, i64 hi) const {
        i64 h = lane_top() / 2;
        return uns_ ? lo >= 0 && hi <= lane_top() : lo >= -h - 1 && hi <= h;
    }
    static i64 logic_vop(Op op) { return op == Op::And ? 0xDB : op == Op::Or ? 0xEB : 0xEF; }
    static bool logic(const Inst* x) { return x->op == Op::And || x->op == Op::Or || x->op == Op::Xor; }
    bool value(const Inst* x, const CountedLoop& c) {
        i64 lo, hi;
        if (uns_ && x->block == c.body && x->ty == Ty::I32 && (logic(x) || x->op == Op::Popcnt)) {
            ok_.push_back(x);
            return std::ranges::all_of(x->ops, [&](const Inst* o) { return value(o, c); });
        }
        if (!range(x, lo, hi) || !fits(lo, hi)) return false;
        if (x->is_const() || x->block != c.body) return true;
        ok_.push_back(x);
        if (x->op == Op::Load) {
            if (x->mem != lane_ || x->mem_signed == uns_) return false;
            ok_.push_back(x->ops[0]);
            if (lane_ == Ty::I16 && x->ops[0]->op == Op::Add)
                for (const Inst* o : x->ops[0]->ops)
                    if (o->op == Op::Shl && o->block == c.body) ok_.push_back(o);
            return base(x->ops[0], c) != nullptr;
        }
        return x->op == Op::And && value(x->ops[0], c);
    }
    bool summand(const Inst* x, const CountedLoop& c) {
        if (x->op != Op::Select) return x->op == Op::Popcnt && value(x, c);
        ok_.push_back(x);
        usize zero = x->ops[1]->is_const(0) ? 1 : 2;
        return uns_ && x->block == c.body && x->ops[zero]->is_const(0) && condition(x->ops[0], c, 4) && value(x->ops[3 - zero], c);
    }
    bool product(const Inst* x, const CountedLoop& c) {
        if (lane_ != Ty::I8 || x->op != Op::Mul || x->block != c.body || uses_in(f_, x) != 1) return false;
        const Inst* d = x->ops[0];
        bool square = d == x->ops[1] && d->op == Op::Sub && d->block == c.body;
        ok_.push_back(x);
        if (square) ok_.push_back(d);
        return std::ranges::all_of(square ? d->ops : x->ops, [&](const Inst* o) { return value(o, c); });
    }
    static const Inst* shifted(const Inst* c) {
        const Inst* s = c->ops[0];
        return (c->op == Op::Ult || c->op == Op::Ule) && c->ops[1]->is_const() && s->op == Op::Add && s->ty == Ty::I32
                && s->ops[1]->is_const() ? s : nullptr;
    }
    bool condition(const Inst* x, const CountedLoop& c, int depth) {
        if (x->block != c.body || x->ty != Ty::I32 || depth == 0 || uses_in(f_, x) != 1) return false;
        ok_.push_back(x);
        if (x->op == Op::And || x->op == Op::Or) return condition(x->ops[0], c, depth - 1) && condition(x->ops[1], c, depth - 1);
        if (!is_int_compare(x->op) || x->ops[0]->ty != Ty::I32) return false;
        if (const Inst* s = shifted(x); s && s->block == c.body) {
            i64 lo, hi, k = x->ops[1]->imm + (x->op == Op::Ule);
            const Inst* v = s->ops[0];
            if (!range(v, lo, hi)) return false;
            lo += s->ops[1]->imm, hi += s->ops[1]->imm;
            ok_.push_back(s);
            return uns_ && x->ops[1]->imm >= 0 && k <= lane_top() && lo >= k - lane_top() - 1 && hi <= lane_top() && value(v, c);
        }
        if (x->op >= Op::Ult && !uns_) return false;
        return value(x->ops[0], c) && value(x->ops[1], c) && x->ops[0]->block == c.body;
    }
    Inst* base(Inst* a, const CountedLoop& c) const {
        IndexAddr d = decompose(a, c.iv, c.body);
        return d.fwd(lane_ == Ty::I8 ? 0 : 1) ? d.base : nullptr;
    }

    bool match(Block* b, CountedLoop& c) {
        reds_.clear(), ok_.clear();
        if (b->preds.size() != 2 || b->succs.size() != 2 || !counted_loop(b, c) || (c.cmp->op != Op::Slt && c.cmp->op != Op::Ult)
            || c.next->ty != Ty::I64 || c.step != 1 || c.bound->ty != Ty::I64)
            return false;
        lane_ = Ty::None;
        for (const Inst* i : b->insts) {
            if (i->op == Op::Store) return false;
            if (i->op != Op::Load) continue;
            if ((i->mem != Ty::I8 && i->mem != Ty::I16) || (lane_ != Ty::None && (lane_ != i->mem || uns_ == i->mem_signed))) return false;
            lane_ = i->mem, uns_ = !i->mem_signed;
        }
        if (lane_ == Ty::None) return false;
        if (c.start->is_const() && c.bound->is_const() && const_span(c.start, c.bound) < 32) return false;
        ok_ = {c.iv, c.next, c.cmp, b->terminator()};
        wide_count_ = false;
        for (Inst* i : b->insts) {
            if (i->op != Op::Phi || i == c.iv) continue;
            Inst* u = i->ops[c.back_idx];
            if (u->block != b || uses_in(b, u) != 1) return false;
            ok_.push_back(i), ok_.push_back(u);
            if (u->op == Op::Select && i->ty == Ty::I32) {
                int m = IntVectorizer::select_minmax(u);
                Inst* v = u->ops[1] == i ? u->ops[2] : u->ops[1];
                if (!m || (u->ops[1] == i) == (u->ops[2] == i) || v->op != Op::Load || ((m == 2 || m == -2) && !uns_) || uses_in(b, i) != 2
                    || uses_in(f_, u->ops[0]) != 1 || !value(v, c))
                    return false;
                ok_.push_back(u->ops[0]);
                reds_.push_back({i, u, v, m});
                continue;
            }
            if (logic(u) && i->ty == Ty::I32 && uns_ && (u->ops[0] == i) != (u->ops[1] == i) && uses_in(b, i) == 1) {
                Inst* v = u->ops[u->ops[0] == i];
                bool test = is_int_compare(v->op);
                if (v->block != b || !(test ? condition(v, c, 1) : value(v, c))) return false;
                reds_.push_back({i, u, v, 0, false, true, test});
                continue;
            }
            if (u->op != Op::Add || (u->ops[0] == i) == (u->ops[1] == i) || uses_in(b, i) != 1) return false;
            Inst* v = u->ops[u->ops[0] == i];
            if (i->ty == Ty::I64) {
                if (v->op != Op::ZExt || v->block != b || uses_in(f_, v) != 1) return false;
                ok_.push_back(v), v = v->ops[0], wide_count_ = true;
            }
            if (i->ty == Ty::I32 && product(v, c)) {
                reds_.push_back({.phi = i, .upd = u, .val = v, .minmax = 0, .sum = true, .product = true});
                continue;
            }
            bool sum = i->ty == Ty::I32 && uses_in(f_, v) == 1 && summand(v, c);
            if (!sum && !condition(v, c, 4)) return false;
            reds_.push_back({i, u, v, 0, sum});
        }
        if (reds_.empty()) return false;
        for (const Inst* i : b->insts)
            if (!contains(ok_, i)) return false;
        bool single = c.exit->preds.size() == 1;
        for (Block* x : f_.blocks)
            if (x != b)
                for (const Inst* i : x->insts)
                    for (const Inst* o : i->ops)
                        if (o->block == b
                            && (none_of(reds_, [o](const Red& r) { return r.upd == o; }) || !(single || (x == c.exit && i->op == Op::Phi))))
                            return false;
        return true;
    }

    void transform(const CountedLoop& c) {
        Block* b = c.body;
        auto [g, v, m, gb, vb, mb] = VectorFrame(f_);
        enter_guard(c, g);
        const i64 lanes = 16 / ty_size(lane_), step = copies_ * lanes;
        const int size = lane_ == Ty::I8 ? 0 : 1;
        Inst* trip = gb.make(Op::Sub, Ty::I64, {c.bound, c.start});
        Inst* ok = guard_trip_wrap(f_, g, gb.make(Op::Sge, Ty::I32, {trip, ib_.entry_const(Ty::I64, step)}), c.bound, c.start);
        if (c.cmp->op == Op::Ult) ok = and_nonnegative(f_, g, ok, c);
        if (wide_count_)
            ok = gb.make(Op::And, Ty::I32, {ok, gb.make(Op::Slt, Ty::I32, {trip, ib_.entry_const(Ty::I64, i64{1} << 33)})});
        gb.end(ok, v, b);
        auto vop = [&](Block* at, InitList<Inst*> ops, i64 enc) {
            Inst* h = ib_.before_terminator(at).make(Op::VOp, Ty::V128, ops);
            h->mem = lane_, h->imm = enc;
            return h;
        };
        ValueMap splats;
        auto splat = [&](Inst* x) {
            if (Inst* s = splats.find(x)) return s;
            Inst* s = gb.make(Op::Splat, Ty::V128, {x});
            s->mem = lane_;
            splats.set(x, s);
            return s;
        };
        auto constant = [&](i64 k) { return splat(ib_.entry_const(Ty::I32, k)); };
        Inst* jv = ib_.at_end(v).make(Op::Phi, Ty::I64);
        v->preds = {g, v};
        Vec<Array<Inst*, 2>> acc;
        i64 h = lane_top() / 2;
        for (const Red& r : reds_) {
            Inst* init = constant(!r.minmax ? -i64(r.bits && r.upd->op == Op::And) : r.minmax > 0 ? (uns_ ? 0 : -h - 1) : uns_ ? lane_top() : h);
            Array<Inst*, 2> a;
            for (Inst*& p : std::span(a).first(usize(copies_)))
                p = ib_.at_end(v).make(Op::Phi, Ty::V128, {init}), p->mem = r.minmax || r.bits ? lane_ : Ty::I32;
            acc.push_back(a);
        }
        Inst* off = size ? vb.make(Op::Shl, Ty::I64, {jv, ib_.entry_const(Ty::I64, 1)}) : jv;
        Vec<Array<Inst*, 2>> next(reds_.size());
        for (int u = 0; u < copies_; ++u) {
            ValueMap made;
            auto lane = [&](auto&& self, Inst* x) -> Inst* {
                if (x->is_const() || x->block != b) return splat(x);
                if (Inst* s = made.find(x)) return s;
                Inst* r;
                if (x->op == Op::Load) {
                    Inst* a = vb.make(Op::Add, Ty::I64, {base(x->ops[0], c), off});
                    if (u) a = vb.make(Op::Add, Ty::I64, {a, ib_.entry_const(Ty::I64, 16)});
                    r = vb.load(Ty::V128, Ty::V128, a);
                } else {
                    Inst* l = self(self, x->ops[0]);
                    r = x->op == Op::Popcnt ? vop(v, {l}, neon_vop_count_bits(size)) : vop(v, {l, self(self, x->ops[1])}, logic_vop(x->op));
                }
                made.set(x, r);
                return r;
            };
            auto mask = [&](auto&& self, Inst* x) -> Inst* {
                if (x->op == Op::And || x->op == Op::Or)
                    return vop(v, {self(self, x->ops[0]), self(self, x->ops[1])}, x->op == Op::And ? 0xDB : 0xEB);
                Inst *l, *r = splat(x->ops[1]);
                if (const Inst* s = shifted(x); s && s->block == b) {
                    l = vop(v, {lane(lane, s->ops[0]), splat(s->ops[1])}, 0xFC + size);
                } else {
                    l = lane(lane, x->ops[0]), r = lane(lane, x->ops[1]);
                }
                Op o = x->op;
                bool eq = o == Op::Eq || o == Op::Ne, swap = o == Op::Slt || o == Op::Sle || o == Op::Ult || o == Op::Ule;
                bool strict = o == Op::Sgt || o == Op::Slt || o == Op::Ugt || o == Op::Ult;
                Inst* k = vop(v, {swap ? r : l, swap ? l : r}, neon_vop(eq || uns_, size, eq ? neon_eq : strict ? neon_gt : neon_ge));
                return o == Op::Ne ? vop(v, {k, constant(-1)}, 0xEF) : k;
            };
            for (usize r = 0; r < reds_.size(); ++r) {
                const Red& d = reds_[r];
                if (d.minmax) {
                    next[r][u] = vop(v, {acc[r][u], lane(lane, d.val)}, neon_vop(uns_, size, d.minmax > 0 ? 12 : 13));
                } else if (d.bits) {
                    next[r][u] = vop(v, {acc[r][u], d.test ? mask(mask, d.val) : lane(lane, d.val)}, logic_vop(d.upd->op));
                } else if (d.product) {
                    const Inst* t = d.val->ops[0];
                    bool gap = t->op == Op::Sub, uns = uns_ || gap;
                    Inst *x = lane(lane, gap ? t->ops[0] : d.val->ops[0]), *y = lane(lane, gap ? t->ops[1] : d.val->ops[1]);
                    if (gap) x = y = vop(v, {x, y}, neon_vop(uns_, 0, neon_abs_diff));
                    next[r][u] = acc[r][u];
                    for (i64 half : {x86_vop_pmovx_xmm(!uns, 0), neon_vop_extend_high(uns, 0)}) {
                        Inst *a = vop(v, {x}, half), *k = vop(v, {a, x == y ? a : vop(v, {y}, half)}, x86_vop_pmull(true, false));
                        k->mem = Ty::I16, next[r][u] = vop(v, {next[r][u], k}, neon_vop_add_pairs(uns, 1));
                    }
                } else {
                    Inst* k = !d.sum ? mask(mask, d.val) : d.val->op == Op::Select ? mask(mask, d.val->ops[0]) : lane(lane, d.val);
                    if (d.sum && d.val->op == Op::Select) {
                        bool other = d.val->ops[1]->is_const(0);
                        k = vop(v, {k, lane(lane, d.val->ops[other ? 2 : 1])}, other ? 0xDF : 0xDB);
                    }
                    if (!size) k = vop(v, {k}, neon_vop_pair_sums(d.sum, 0));
                    next[r][u] = vop(v, {acc[r][u], k}, neon_vop_add_pairs(d.sum, 1));
                }
                add_operand(acc[r][u], next[r][u]);
            }
        }
        Inst* jv2 = vector_latch(f_, c, g, v, m, jv, step, c.bound, step - 1);
        Vec<Inst*> outs, folded;
        for (usize r = 0; r < reds_.size(); ++r) {
            const Red& d = reds_[r];
            Inst* s0 = d.phi->ops[c.pre_idx];
            Inst* e;
            if (d.minmax) {
                Inst* both = copies_ == 1 ? next[r][0] : vop(m, {next[r][0], next[r][1]}, neon_vop(uns_, size, d.minmax > 0 ? 12 : 13));
                Inst* x = vop(m, {both},
                              neon_vop_across(uns_, d.minmax > 0, size));
                e = mb.make(Op::VToInt, Ty::I32, {x});
                e->imm = i64(VToIntKind::Low32);
                e = mb.make(size ? (uns_ ? Op::ZExt16 : Op::SExt16) : uns_ ? Op::ZExt8 : Op::SExt8, Ty::I32, {e});
                bool um = d.minmax == 2 || d.minmax == -2;
                Inst* pick = mb.make(d.minmax > 0 ? (um ? Op::Ugt : Op::Sgt) : um ? Op::Ult : Op::Slt, Ty::I32, {e, s0});
                e = mb.make(Op::Select, Ty::I32, {pick, e, s0});
            } else if (d.bits) {
                Op op = d.upd->op;
                Inst* x = copies_ == 1 ? next[r][0] : vop(m, {next[r][0], next[r][1]}, logic_vop(op));
                for (i64 sh : {0x4E, 0xB1}) x = vop(m, {x, vop(m, {x}, 0x70 | vop_unary | vop_has_imm | sh << vop_imm_shift)}, logic_vop(op));
                e = mb.make(Op::VToInt, Ty::I32, {x});
                e->imm = i64(VToIntKind::Low32);
                for (i64 k = 16; k >= 8 << size; k /= 2) e = mb.make(op, Ty::I32, {e, mb.make(Op::Shr, Ty::I32, {e, ib_.entry_const(Ty::I32, k)})});
                e = mb.make(Op::And, Ty::I32, {e, ib_.entry_const(Ty::I32, d.test ? 1 : lane_top())});
                e = mb.make(op, Ty::I32, {s0, e});
            } else {
                Inst* x = copies_ == 1 ? next[r][0] : mb.make(Op::Add, Ty::V128, {next[r][0], next[r][1]});
                if (copies_ != 1) x->mem = Ty::I32;
                x = vop(m, {x}, neon_vop_pair_sums(false, 2));
                e = mb.make(d.sum ? Op::Add : Op::Sub, d.phi->ty, {s0, d.phi->ty == Ty::I64 ? sum_i64_lanes(f_, m, x)
                                                                         : mb.make(Op::Trunc, Ty::I32, {sum_i64_lanes(f_, m, x)})});
            }
            outs.push_back(d.upd), folded.push_back(e);
        }
        continue_scalar(f_, c, g, m, jv2, Op::Slt, c.bound);
        for (usize r = 0; r < reds_.size(); ++r) add_operand(reds_[r].phi, folded[r]);
        join_exit(f_, c, m, outs, folded);
    }
};
