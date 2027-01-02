// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "ir/cfg.h"
#include "ir/facts.h"
#include "ir/lane_shuffle.h"
#include "ir/loop_driver.h"
#include "ir/passes.h"
#include "ir/util.h"

namespace Ftl::IR {
namespace {

class GroupVectorizer : ByteGather {
   public:
    explicit GroupVectorizer(Function& f) : f_(f) {}
    bool run() {
        return each_loop_block(f_, [&](Block* b) {
            CountedLoop c;
            if (!match(b, c)) return false;
            if (Facts::on) [[unlikely]] Facts::vectorized(f_, b, bits_.width ? "bit masks" : nodes_.empty() ? "byte permutation" : "float groups");
            return transform(c), uses_.invalidate(), true;
        });
    }

   private:
    static constexpr int max_streams = 6, max_group = 64, max_terms = 4;
    struct Linear {
        i64 coef = 0, off = 0;
        int n = 0;
        Pair<Inst*, i64> term[max_terms];
    };
    struct Stream {
        Linear at;
        i64 step = 0;
        i64 lo = INT64_MAX, hi = INT64_MIN;
        i64 out_lo = INT64_MAX, out_hi = INT64_MIN;
        bool reads() const { return lo < hi; }
        bool writes() const { return out_lo < out_hi; }
        i64 low() const { return min(lo, out_lo); }
        i64 high() const { return max(hi, out_hi); }
        Inst* base = nullptr;
        Inst* cursor = nullptr;
    };
    struct Access {
        Inst* i;
        int stream;
        i64 off;
    };
    struct Plan {
        i64 iterations = 0, needed = 0;
        i64 per_lane = 0;
        bool crossed = false;
        f64 cost = 0;
        Vec<Out> outs;
        Vec<Part> shared;
    };

    Function& f_;
    UseTable uses_;
    Vec<Stream> streams_;
    Vec<Access> loads_, stores_;
    Vec<Byte> group_[max_streams];
    Vec<Pair<int, int>> checks_;
    Plan plan_;
    int budget_ = 0;

    bool linear(Inst* x, i64 k, const CountedLoop& c, Linear& l, int depth = 0) {
        if (x->ty != Ty::I64 || k > 1 << 20 || k < -(1 << 20) || depth > 8) return false;
        if (x == c.iv) return l.coef += k, true;
        if (x->is_const()) {
            i64 add = 0;
            return !__builtin_mul_overflow(x->imm, k, &add) && !__builtin_add_overflow(l.off, add, &l.off)
                && l.off < 1 << 28 && l.off > -(1 << 28);
        }
        bool inside = x->block == c.body;
        if (x->op == Op::Add && (inside || x->ops[1]->is_const()))
            return linear(x->ops[0], k, c, l, depth + 1) && linear(x->ops[1], k, c, l, depth + 1);
        if (inside) {
            if (x->op == Op::Sub) return linear(x->ops[0], k, c, l, depth + 1) && linear(x->ops[1], -k, c, l, depth + 1);
            if (!x->ops.empty() && x->ops.size() == 2 && x->ops[1]->is_const()) {
                i64 m = x->ops[1]->imm;
                if (x->op == Op::Shl && m >= 0 && m < 16) return linear(x->ops[0], k << m, c, l, depth + 1);
                if (x->op == Op::Mul && m > -(1 << 16) && m < 1 << 16) return linear(x->ops[0], k * m, c, l, depth + 1);
            }
            return false;
        }
        int at = 0;
        while (at < l.n && l.term[at].first->id < x->id) ++at;
        if (at < l.n && l.term[at].first == x) return l.term[at].second += k, true;
        if (l.n == max_terms) return false;
        for (int j = l.n++; j > at; --j) l.term[j] = l.term[j - 1];
        l.term[at] = {x, k};
        return true;
    }
    static bool same_terms(const Linear& a, const Linear& b) {
        return a.n == b.n && std::equal(a.term, a.term + a.n, b.term);
    }
    int stream_of(Inst* addr, const CountedLoop& c, i64& off) {
        Linear l;
        if (!linear(addr, 1, c, l) || !l.n || l.coef > max_group || l.coef < -max_group) return -1;
        off = l.off;
        for (usize k = 0; k < streams_.size(); ++k)
            if (same_terms(streams_[k].at, l) && streams_[k].at.coef == l.coef) return int(k);
        if (streams_.size() == max_streams) return -1;
        l.off = 0;
        Stream s;
        s.at = l;
        s.step = l.coef * c.step;
        streams_.push_back(s);
        return int(streams_.size() - 1);
    }

    bool byte_of(Inst* v, int j, const Block* b, Byte& r) {
        if (--budget_ < 0) return false;
        auto fixed = [&](i64 k) { return r = Byte{From::Constant, 0, i32(k & 255), nullptr}, true; };
        int size = int(ty_size(v->ty));
        if (v->is_const()) return fixed(v->imm >> (8 * min(j, 7)));
        if (v->block != b) {
            if (j >= size || (v->ty != Ty::I32 && v->ty != Ty::I64)) return false;
            return r = Byte{From::Invariant, 0, j, v}, true;
        }
        if (j >= size) return false;
        auto by_const = [&](i64& k) { return v->ops[1]->is_const() && (k = v->ops[1]->imm, true); };
        auto top_zero = [&](Inst* x, int bytes) {
            Byte t;
            return byte_of(x, bytes - 1, b, t) && t.from == From::Constant && t.off < 128;
        };
        i64 k = 0;
        switch (v->op) {
            case Op::Load: {
                int w = int(ty_size(v->mem));
                if (j >= w) return !v->mem_signed && fixed(0);
                for (const Access& a : loads_)
                    if (a.i == v) return r = Byte{From::Memory, i16(a.stream), i32(a.off + j), nullptr}, true;
                return false;
            }
            case Op::ZExt8: return j < 1 ? byte_of(v->ops[0], j, b, r) : fixed(0);
            case Op::ZExt16: return j < 2 ? byte_of(v->ops[0], j, b, r) : fixed(0);
            case Op::ZExt: return j < 4 ? byte_of(v->ops[0], j, b, r) : fixed(0);
            case Op::SExt8:
            case Op::SExt16:
            case Op::SExt: {
                int w = v->op == Op::SExt8 ? 1 : v->op == Op::SExt16 ? 2 : 4;
                return j < w ? byte_of(v->ops[0], j, b, r) : top_zero(v->ops[0], w) && fixed(0);
            }
            case Op::Trunc:
            case Op::Copy: return byte_of(v->ops[0], j, b, r);
            case Op::Bswap: return byte_of(v->ops[0], size - 1 - j, b, r);
            case Op::Rotl:
                return by_const(k) && k >= 0 && k < 8 * size && k % 8 == 0
                    && byte_of(v->ops[0], int(j - k / 8 + size) % size, b, r);
            case Op::Shl:
                if (!by_const(k) || k < 0 || k >= 8 * size || k % 8) return false;
                return j < k / 8 ? fixed(0) : byte_of(v->ops[0], int(j - k / 8), b, r);
            case Op::Shr:
            case Op::Sar:
                if (!by_const(k) || k < 0 || k >= 8 * size || k % 8) return false;
                if (j + k / 8 < size) return byte_of(v->ops[0], int(j + k / 8), b, r);
                return (v->op == Op::Shr || top_zero(v->ops[0], size)) && fixed(0);
            case Op::And:
            case Op::Or:
            case Op::Xor: {
                Byte x, y;
                if (!byte_of(v->ops[1], j, b, y)) return false;
                if (v->op == Op::And && y.from == From::Constant && !y.off) return fixed(0);
                if (!byte_of(v->ops[0], j, b, x)) return false;
                if (x.from == From::Constant) std::swap(x, y);
                if (y.from != From::Constant) return false;
                if (x.from == From::Constant)
                    return fixed(v->op == Op::And ? x.off & y.off : v->op == Op::Or ? x.off | y.off : x.off ^ y.off);
                if (v->op == Op::And ? y.off == 0 : v->op == Op::Or && y.off == 255) return fixed(y.off);
                return y.off == (v->op == Op::And ? 255 : 0) && (r = x, true);
            }
            default: return false;
        }
    }

    bool match(Block* b, CountedLoop& c) {
        if (b->vector_loop || b->insts.size() > 512 || !counted_loop(b, c, op_bit_lo(Op::Slt)) || c.iv->ty != Ty::I64
            || c.step < 1 || c.step > max_group || tiny_trip(c.start, c.bound))
            return false;
        streams_.clear(), loads_.clear(), stores_.clear(), checks_.clear();
        for (Inst* i : b->insts) {
            if (i == b->terminator() || i == c.iv) continue;
            i64 off = 0;
            if (i->op == Op::Load || i->op == Op::Store) {
                if (is_vec_ty(i->mem)) return false;
                int s = stream_of(i->ops[0], c, off);
                if (s < 0) return false;
                Stream& t = streams_[s];
                i64 w = ty_size(i->mem);
                if (i->op == Op::Load) t.lo = min(t.lo, off), t.hi = max(t.hi, off + w), loads_.push_back({i, s, off});
                else t.out_lo = min(t.out_lo, off), t.out_hi = max(t.out_hi, off + w), stores_.push_back({i, s, off});
            } else if (!is_pure(i->op)) {
                return false;
            }
        }
        if (stores_.empty()) return false;
        auto whole = [&](const Access& a) { return i64(ty_size(a.i->mem)) == std::abs(streams_[a.stream].step); };
        if (stores_.size() == 1 && loads_.size() == 1 && whole(stores_[0]) && whole(loads_[0])) return false;
        if (stores_.size() == 1 && (stores_[0].i->ops[1]->op == Op::Load || loads_.empty())
            && (loads_.empty() || loads_[0].i->mem == stores_[0].i->mem)
            && (loads_.empty() || (loads_.size() == 1 && streams_[loads_[0].stream].step == streams_[stores_[0].stream].step)))
            return false;
        bits_.width = 0;
        nodes_.clear(), roots_.clear(), sources.clear();
        for (const Stream& t : streams_) sources.push_back({t.step, t.lo, t.hi});
        if (!groups_full() || !may_batch(b)) return false;
        for (const Inst* i : b->insts)
            if (uses_.outside(f_, i)) return false;
        return bytes_known(b) ? choose() : floats_known(b) || bits_known(b, c);
    }
    bool groups_full() const {
        for (const Stream& t : streams_)
            if ((t.reads() && t.hi - t.lo > 64) || (t.writes() && (t.out_hi - t.out_lo != std::abs(t.step) || t.out_hi - t.out_lo > max_group))) return false;
        return true;
    }

    bool bytes_known(const Block* b) {
        budget_ = 1024;
        for (usize s = 0; s < streams_.size(); ++s) {
            const Stream& t = streams_[s];
            group_[s].clear();
            if (!t.writes()) continue;
            group_[s].assign(usize(t.out_hi - t.out_lo), Byte{});
        }
        u64 written[max_streams] = {};
        for (const Access& a : stores_) {
            Inst* v = a.i->ops[1];
            i64 at = a.off - streams_[a.stream].out_lo;
            for (int j = 0; j < int(ty_size(a.i->mem)); ++j) {
                if (written[a.stream] >> (at + j) & 1) return false;
                written[a.stream] |= u64{1} << (at + j);
                Byte& r = group_[a.stream][usize(at + j)];
                if (is_float(v->ty)) {
                    if (v->op != Op::Load || v->block != b || v->mem != a.i->mem) return false;
                    for (const Access& l : loads_)
                        if (l.i == v) r = Byte{From::Memory, i16(l.stream), i32(l.off + j), nullptr};
                } else if (!byte_of(v, j, b, r)) {
                    return false;
                }
                if (r.from == From::Invariant && r.off != j) return false;
            }
        }
        for (usize s = 0; s < streams_.size(); ++s)
            if (streams_[s].writes() && std::popcount(written[s]) != int(group_[s].size())) return false;
        return true;
    }
    static bool is_float(Ty t) { return t == Ty::F64 || t == Ty::F32; }

    bool may_batch(const Block* b) {
        for (const Access& s : stores_)
            for (const Access& l : loads_) {
                if (l.stream != s.stream) continue;
                const Stream& t = streams_[s.stream];
                if (t.lo < t.out_lo || t.hi > t.out_hi) return false;
                bool overlap = l.off < s.off + i64(ty_size(s.i->mem)) && s.off < l.off + i64(ty_size(l.i->mem));
                if (overlap && b->index_of(l.i) > b->index_of(s.i)) return false;
            }
        for (int s = 0; s < int(streams_.size()); ++s)
            for (int t = 0; t < int(streams_.size()); ++t) {
                if (s == t || !streams_[s].writes() || (streams_[t].writes() && t < s)) continue;
                if (same_terms(streams_[s].at, streams_[t].at)) return false;
                if (streams_[s].at.n == 1 && streams_[t].at.n == 1 && streams_[s].at.term[0].second == 1
                    && streams_[t].at.term[0].second == 1
                    && distinct_objects(f_, streams_[s].at.term[0].first, streams_[t].at.term[0].first))
                    continue;
                checks_.push_back({s, t});
            }
        return checks_.size() <= 6;
    }

    Byte wanted(int s, i64 iterations, i64 at) const {
        const i64 size = i64(group_[s].size());
        i64 it = at / size;
        if (streams_[s].step < 0) it = iterations - 1 - it;
        Byte r = group_[s][usize(at % size)];
        if (r.from == From::Memory) r.off += i32(it * streams_[r.stream].step);
        return r;
    }
    bool build(Plan& p, bool shared) {
        p.needed = p.iterations;
        Cost cost;
        i64 bytes = 0;
        for (int s = 0; s < int(streams_.size()); ++s) {
            const Stream& t = streams_[s];
            if (!t.writes()) continue;
            const i64 size = i64(group_[s].size()), all = p.iterations * size;
            const i64 lane = p.per_lane ? p.per_lane * size : 16, n = all / (2 * lane);
            const i64 low = t.out_lo + min<i64>(0, t.step * (p.iterations - 1));
            bytes += all;
            for (i64 v = 0; v < n; ++v) {
                Out o{};
                o.stream = s;
                Byte want[32];
                for (int l = 0; l < 2; ++l) {
                    i64 q = lane * (p.crossed ? v + l * n : 2 * v + l);
                    o.at[l] = low + 2 * lane * v + l * lane;
                    for (int k = 0; k < 16; ++k) want[16 * l + k] = k < lane ? wanted(s, p.iterations, q + k) : Byte{};
                }
                if (!plan_vector(want, o) || (p.per_lane && o.parts > 1) || p.outs.size() == 16) return false;
                cost.stores += p.per_lane ? 2 : 1;
                cost.shuffles += p.crossed && n > 1;
                p.needed = max(p.needed, reach(o));
                p.outs.push_back(o);
            }
            if (p.per_lane) p.needed = max(p.needed, (all - lane + 16 + size - 1) / size);
        }
        Vec<Part> windows;
        for (Out& o : p.outs) price(o, cost, windows, p.crossed, shared ? &p.shared : nullptr);
        p.cost = cost.cycles() / f64(bytes);
        return true;
    }
    bool choose() {
        i64 vf = 1, largest = 1;
        int written = 0, one = -1;
        for (int s = 0; s < int(streams_.size()); ++s) {
            if (!streams_[s].writes()) continue;
            i64 size = i64(group_[s].size());
            vf = max<i64>(vf, 32 >> std::countr_zero(u64(size)));
            largest = max(largest, size);
            ++written, one = s;
        }
        if (vf * largest <= 32) vf *= 2;
        plan_ = {};
        auto consider = [&](i64 iterations, i64 per_lane, bool crossed, bool shared) {
            Plan p;
            p.iterations = iterations, p.per_lane = per_lane, p.crossed = crossed;
            if (!build(p, shared)) return false;
            if (!plan_.iterations || p.cost < plan_.cost * 0.99) plan_ = std::move(p);
            return true;
        };
        if (written == 1 && largest <= 8 && 16 % largest && streams_[one].step > 0 && !streams_[one].reads())
            for (i64 q = 16 / largest; q > 0 && !consider(4 * q, q, false, false); --q) {}
        for (bool blocks : {false, true})
            for (bool crossed : {false, true}) {
                blocks_only = blocks;
                if (consider(vf, 0, crossed, false) && vf * largest == 96) consider(vf, 0, crossed, true);
            }
        blocks_only = false;
        return plan_.iterations && plan_.needed < never;
    }

    void transform(const CountedLoop& c) {
        auto [g, v, m, gb, vb, mb] = VectorFrame(f_);
        enter_guard(c, g);
        auto num = [&](i64 k) { return gb.entry_const(Ty::I64, k); };
        const i64 room = (plan_.needed - 1) * c.step;
        Inst* trip = gb.make(Op::Sub, Ty::I64, {c.bound, c.start});
        Inst* ok = gb.make(Op::Sgt, Ty::I32, {trip, num(room)});
        ok = guard_trip_wrap(f_, g, ok, c.bound, c.start);
        for (Stream& s : streams_) {
            for (int k = 0; k < s.at.n; ++k) {
                auto [x, mul] = s.at.term[k];
                if (mul == -1 && s.base) {
                    s.base = gb.make(Op::Sub, Ty::I64, {s.base, x});
                    continue;
                }
                if (mul != 1) x = gb.make(Op::Mul, Ty::I64, {x, num(mul)});
                s.base = s.base ? gb.make(Op::Add, Ty::I64, {s.base, x}) : x;
            }
        }
        for (auto [a, b] : checks_) {
            auto end = [&](const Stream& s, bool high) {
                Inst* i = (s.step > 0) == high ? gb.make(Op::Add, Ty::I64, {c.bound, num(-1)}) : c.start;
                Inst* p = gb.make(Op::Add, Ty::I64, {s.base, gb.make(Op::Mul, Ty::I64, {i, num(s.at.coef)})});
                return gb.offset(p, high ? s.high() : s.low());
            };
            const Stream &x = streams_[a], &y = streams_[b];
            Inst* apart = ranges_apart(
                gb, [&] { return end(x, false); }, [&] { return end(x, true); }, [&] { return end(y, false); },
                [&] { return end(y, true); }
            );
            ok = gb.make(Op::And, Ty::I32, {ok, apart});
        }
        gb.end(ok, v, c.body);
        Inst* jv = IRBuilder(f_).at_end(v).make(Op::Phi, Ty::I64);
        v->preds = {g, v};
        for (Stream& s : streams_) {
            i64 k = s.at.coef;
            Inst* off = k == 1 ? jv
                : k > 0 && std::has_single_bit(u64(k)) ? vb.make(Op::Shl, Ty::I64, {jv, num(std::countr_zero(u64(k)))})
                                                      : vb.make(Op::Mul, Ty::I64, {jv, num(k)});
            s.cursor = vb.make(Op::Add, Ty::I64, {s.base, off});
        }
        LaneShuffler sh(f_, v, g);
        struct Window {
            int stream;
            i64 lo, hi;
            Inst* v;
        };
        Vec<Window> windows;
        auto address = [&](int s, i64 off) { return off ? vb.make(Op::Add, Ty::I64, {streams_[s].cursor, num(off)}) : streams_[s].cursor; };
        auto window = [&](const Part& p, bool own) {
            for (const Window& w : windows)
                if (!own && w.stream == p.stream && w.lo == p.at[0] && w.hi == p.at[1]) return w.v;
            Inst* x;
            if (p.at[1] == p.at[0] + 16) {
                x = vb.load(Ty::V256, Ty::V256, address(p.stream, p.at[0]));
            } else {
                Inst* lo = vb.load(Ty::V128, Ty::V128, address(p.stream, p.at[0]));
                Inst* hi = p.at[1] == p.at[0] ? lo : vb.load(Ty::V128, Ty::V128, address(p.stream, p.at[1]));
                x = sh.vop({lo, hi}, x86_vop_inserti128_hi);
            }
            if (!own) windows.push_back({p.stream, p.at[0], p.at[1], x});
            return x;
        };
        shared_parts.clear();
        for (const Part& p : plan_.shared) shared_parts.push_back(sh.permute(window(p, false), p.sel));
        Vec<Inst*> made;
        if (bits_.width) store_masks(sh, address, vb);
        else if (nodes_.empty())
            for (const Out& o : plan_.outs) made.push_back(assemble(o, sh, window, gb));
        else compute(made, sh, window, gb, vb);
        if (plan_.crossed) {
            Vec<Inst*> crossed;
            for (usize k = 0; k < made.size();) {
                usize n = 1;
                while (k + n < made.size() && plan_.outs[k + n].stream == plan_.outs[k].stream) ++n;
                for (usize j = 0; j < n; ++j) crossed.push_back(sh.in_order(made.data() + k, n, j));
                k += n;
            }
            swap(made, crossed);
        }
        for (usize k = 0; k < made.size(); ++k) {
            const Out& o = plan_.outs[k];
            if (!plan_.per_lane) {
                vb.store(Ty::V256, address(o.stream, o.at[0]), made[k]);
                continue;
            }
            vb.store(Ty::V128, address(o.stream, o.at[0]), sh.vop({made[k]}, x86_vop_low128, Ty::V128));
            vb.store(Ty::V128, address(o.stream, o.at[1]), sh.vop({made[k]}, x86_vop_high128, Ty::V128));
        }
        Inst* jv2 = vector_latch(f_, c, g, v, m, jv, c.step * plan_.iterations, c.bound, room);
        continue_scalar(f_, c, g, m, jv2, Op::Slt, c.bound);
        join_exit(f_, c, m, {}, {});
    }

    struct BitMask {
        i64 k = 0;
        int width = 0;
        int from = 0;
        u8 at[32] = {};
        Op op = Op::Eq;
        bool is_signed = false;
    } bits_;
    bool bits_known(const Block* b, const CountedLoop& c) {
        if (stores_.size() != 1 || c.step != 1) return false;
        const Access& st = stores_[0];
        const int bits = 8 * int(ty_size(st.i->mem));
        const Stream& to = streams_[st.stream];
        if (bits > 32 || is_float(st.i->mem) || to.step != bits / 8 || i64(loads_.size()) != bits) return false;
        const int from = loads_[0].stream;
        const Stream& src = streams_[from];
        if (from == st.stream || src.step != bits || src.hi - src.lo != bits) return false;
        u32 seen = 0, read = 0;
        bool first = true;
        BitMask m;
        Vec<Pair<Inst*, int>> work{{st.i->ops[1], 0}};
        while (!work.empty()) {
            auto [x, shift] = take_back(work);
            if (x->is_const(0)) continue;
            if (x->block != b || work.size() > 40) return false;
            if (x->op == Op::Or) {
                work.push_back({x->ops[0], shift}), work.push_back({x->ops[1], shift});
                continue;
            }
            if (x->op == Op::Shl && x->ops[1]->is_const() && u64(x->ops[1]->imm) < 32) {
                work.push_back({x->ops[0], shift + int(x->ops[1]->imm)});
                continue;
            }
            if (x->op == Op::ZExt || (x->op == Op::ZExt8 && bits == 8 && !shift) || (x->op == Op::ZExt16 && bits == 16 && !shift)) {
                work.push_back({x->ops[0], shift});
                continue;
            }
            if (shift >= bits || (seen >> shift & 1)) return false;
            seen |= u32{1} << shift;
            Op op = x->op;
            const Inst* l = x->ops.empty() ? nullptr : x->ops[0];
            if (x->ops.size() != 2 || !x->ops[1]->is_const()) return false;
            i64 k = x->ops[1]->imm;
            if (op == Op::Shr || op == Op::Sar) {
                if (k != 7 || l->op != Op::Load || l->mem_signed) return false;
                op = Op::Sgt, k = 127;
            } else if (op != Op::Eq && op != Op::Ne && op != Op::Sgt && op != Op::Sge && op != Op::Slt && op != Op::Sle) {
                return false;
            }
            if (op == Op::Sge) op = Op::Sgt, --k;
            if (op == Op::Sle) op = Op::Slt, ++k;
            if (l->op != Op::Load || l->mem != Ty::I8 || l->block != b) return false;
            if (l->mem_signed ? k < -128 || k > 127 : k < 0 || k > 255) return false;
            if (!first && (op != m.op || k != m.k || l->mem_signed != m.is_signed)) return false;
            first = false;
            m.op = op, m.k = k, m.is_signed = l->mem_signed;
            for (const Access& a : loads_)
                if (a.i == l) m.at[shift] = u8(a.off - src.lo);
            if (m.at[shift] / 16 != shift / 16) return false;
            read |= u32{1} << m.at[shift];
        }
        const u32 all = bits == 32 ? ~u32{0} : (u32{1} << bits) - 1;
        if (seen != all || read != all) return false;
        m.width = bits / 8, m.from = from;
        bits_ = m;
        plan_ = {};
        plan_.iterations = plan_.needed = 8 / m.width;
        return true;
    }
    template <class A>
    void store_masks(LaneShuffler& sh, A& address, IRBuilder& vb) {
        const int bits = 8 * bits_.width;
        LaneBytes order;
        for (int k = 0; k < 32; ++k) order.b[k] = u8((k / bits * bits + bits_.at[k % bits]) & 15);
        auto same = [&](i64 v) {
            LaneBytes c;
            std::memset(c.b, int(v & 255), 32);
            return sh.constant(c);
        };
        for (int half = 0; half < 2; ++half) {
            Inst* x = vb.load(Ty::V256, Ty::V256, address(bits_.from, streams_[usize(bits_.from)].lo + 32 * half));
            x = sh.permute(x, order);
            constexpr i64 y = LaneShuffler::ymm;
            const i64 k = bits_.k;
            bool inverted = bits_.op == Op::Ne;
            if (bits_.op == Op::Eq || bits_.op == Op::Ne) {
                x = sh.vop({x, same(k)}, 0x74 | y);
            } else if (bits_.is_signed) {
                if (bits_.op == Op::Sgt) x = sh.vop({x, same(k)}, 0x64 | y);
                else if (k) x = sh.vop({same(k), x}, 0x64 | y);
            } else {
                const i64 least = bits_.op == Op::Sgt ? k + 1 : k;
                inverted = bits_.op == Op::Slt;
                if (least == 256) x = same(0);
                else if (least != 128) x = sh.vop({sh.vop({x, same(least)}, 0xDE | y), x}, 0x74 | y);
            }
            Inst* m = vb.make(Op::VToInt, Ty::I32, {x});
            m->imm = i64(VToIntKind::MoveMaskB);
            if (inverted) m = vb.make(Op::Xor, Ty::I32, {m, vb.entry_const(Ty::I32, -1)});
            vb.store(Ty::I32, address(stores_[0].stream, stores_[0].off + 4 * half), m);
        }
    }

    struct Lane {
        Inst* x = nullptr;
        i64 it = 0;
        bool operator==(const Lane& o) const { return x == o.x && it == o.it; }
    };
    struct Node {
        enum Kind : u8 { Leaf, Invariant, Arith } kind = Leaf;
        Op op = Op::FAdd;
        i64 other_op = 0;
        int a = -1, b = -1;
        Lane lane[8];
        Out leaf;
    };
    Vec<Node> nodes_;
    Vec<int> roots_;
    Ty lt_ = Ty::F64;
    Inst* two_ = nullptr;
    int lanes_ = 4;
    Cost work_;
    Vec<Part> seen_;

    bool floats_known(const Block* b) {
        lt_ = stores_[0].i->mem;
        if (!is_float(lt_)) return false;
        const i64 w = ty_size(lt_);
        lanes_ = int(32 / w);
        bool grouped = false;
        for (const Access& a : stores_)
            if (a.i->mem != lt_ || (a.off - streams_[a.stream].out_lo) % w || a.i->ops[1]->ty != Ty::F64) return false;
        for (const Access& a : loads_)
            if (a.i->mem != lt_ || a.i->ty != Ty::F64) return false;
        i64 vf = 1, largest = 1;
        for (const Stream& s : streams_) {
            grouped |= s.step && std::abs(s.step) != w;
            if (!s.writes()) continue;
            i64 size = std::abs(s.step);
            vf = max<i64>(vf, 32 >> min(5, std::countr_zero(u64(size))));
            largest = max(largest, size);
        }
        if (!grouped) return false;
        if (vf * largest <= 32) vf *= 2;
        f64 scalar = 0;
        for (const Inst* i : b->insts) scalar += is_arith(i->op) + (i->op == Op::Store);
        const bool loose = float_plan(b, vf);
        const f64 cost = loose ? work_.cycles() : 1e9;
        Plan plan = std::move(plan_);
        Vec<Node> nodes = std::move(nodes_);
        Vec<int> roots = std::move(roots_);
        blocks_only = true;
        const bool blocks = float_plan(b, vf) && work_.cycles() < cost;
        blocks_only = false;
        if (!blocks) plan_ = std::move(plan), nodes_ = std::move(nodes), roots_ = std::move(roots);
        return (loose || blocks) && plan_.needed < never && (blocks ? work_.cycles() : cost) * 2 < scalar * f64(vf);
    }
    bool float_plan(const Block* b, i64 vf) {
        const i64 w = ty_size(lt_);
        plan_ = {};
        plan_.iterations = plan_.needed = vf;
        nodes_.clear(), roots_.clear();
        two_ = nullptr;
        work_ = {};
        seen_.clear();
        for (int s = 0; s < int(streams_.size()); ++s) {
            const Stream& t = streams_[s];
            if (!t.writes()) continue;
            const i64 size = (t.out_hi - t.out_lo) / w;
            if (i64(stores_.size()) < size) return false;
            Vec<Inst*> slot(usize(size), nullptr);
            for (const Access& a : stores_)
                if (a.stream == s) slot[usize((a.off - t.out_lo) / w)] = a.i->ops[1];
            if (contains(slot, nullptr)) return false;
            const i64 low = t.out_lo + min<i64>(0, t.step * (vf - 1));
            for (i64 v = 0; v < vf * size / lanes_; ++v) {
                Lane l[8];
                for (int k = 0; k < lanes_; ++k) {
                    i64 e = v * lanes_ + k;
                    l[k] = {slot[usize(e % size)], t.step > 0 ? e / size : vf - 1 - e / size};
                }
                int root = node(l, b, 0, true);
                if (root < 0) return false;
                Out o{};
                o.stream = s, o.at[0] = low + 32 * v;
                plan_.outs.push_back(o);
                roots_.push_back(root);
                ++work_.stores;
            }
        }
        return true;
    }
    static bool is_arith(Op op) { return op == Op::FAdd || op == Op::FSub || op == Op::FMul || op == Op::FDiv; }

    static int likeness(const Inst* x, const Inst* y, int depth) {
        if (x->op == Op::FRound32) x = x->ops[0];
        if (y->op == Op::FRound32) y = y->ops[0];
        if (x == y) return 64;
        if (x->op == Op::Load && y->op == Op::Load) return 4;
        bool sums = (x->op == Op::FAdd || x->op == Op::FSub) && (y->op == Op::FAdd || y->op == Op::FSub);
        if (!is_arith(x->op) || (x->op != y->op && !sums)) return 0;
        return 1 + (depth ? likeness(x->ops[0], y->ops[0], depth - 1) + likeness(x->ops[1], y->ops[1], depth - 1) : 0);
    }
    int node(Lane (&l)[8], const Block* b, int depth, bool rounds_after = false) {
        if (depth > 12 || nodes_.size() > 96) return -1;
        const bool f32 = lt_ == Ty::F32;
        int invariants = 0, loads = 0;
        for (int k = 0; k < lanes_; ++k) {
            Inst*& x = l[k].x;
            if (x->ty != Ty::F64) return -1;
            if (x->block != b || x->op == Op::FConst) {
                ++invariants, l[k].it = 0;
                if (f32 && !is_float_exact(x)) return -1;
                continue;
            }
            if (f32 && x->op == Op::FRound32) x = x->ops[0];
            else if (f32 && x->op != Op::Load && !rounds_after) return -1;
            if (x->block != b || x->op == Op::FRound32) return -1;
            loads += x->op == Op::Load;
        }
        for (usize n = 0; n < nodes_.size(); ++n)
            if (std::equal(l, l + lanes_, nodes_[n].lane)) return int(n);
        Node n;
        std::copy(l, l + 8, n.lane);
        auto add = [&] { return nodes_.push_back(n), int(nodes_.size() - 1); };
        if (invariants) {
            if (invariants < lanes_) return -1;
            n.kind = Node::Invariant;
            return add();
        }
        if (loads) {
            if (loads < lanes_) return -1;
            Byte want[32];
            const int w = 32 / lanes_;
            for (int k = 0; k < 32; ++k) {
                const Lane& e = l[k / w];
                for (const Access& a : loads_)
                    if (a.i == e.x)
                        want[k] = Byte{From::Memory, i16(a.stream), i32(a.off + k % w + e.it * streams_[a.stream].step), nullptr};
            }
            if (!plan_vector(want, n.leaf)) return -1;
            plan_.needed = max(plan_.needed, reach(n.leaf));
            price(n.leaf, work_, seen_, false, nullptr);
            return add();
        }
        n.kind = Node::Arith;
        int adds = 0;
        bool scaled = false;
        for (int k = 0; k < lanes_; ++k) scaled |= l[k].x->op == Op::FMul;
        auto is_mul = [&](const Inst* x) { return x->op == Op::FMul || (scaled && x->op == Op::FAdd && x->ops[0] == x->ops[1]); };
        n.op = scaled ? Op::FMul : l[0].x->op;
        if (!is_arith(n.op)) return -1;
        bool same = true;
        for (int k = 0; k < lanes_; ++k) {
            Op op = is_mul(l[k].x) ? Op::FMul : l[k].x->op;
            same &= op == n.op;
            if (op == Op::FAdd) adds |= 1 << k;
            else if (op != Op::FSub && op != n.op) return -1;
        }
        if (!same) {
            if (n.op != Op::FAdd && n.op != Op::FSub) return -1;
            const bool alternate = adds == (lanes_ == 8 ? 0xAA : 0xA);
            n.other_op = alternate ? -1 : adds;
            work_.other += alternate ? 0 : 2;
        }
        ++work_.other;
        Lane x[8], y[8];
        for (int k = 0; k < lanes_; ++k) {
            Inst *p = l[k].x->ops[0], *q = l[k].x->ops[1];
            if (scaled && l[k].x->op == Op::FAdd) {
                if (!two_) two_ = f_.new_inst(Op::FConst, Ty::F64), two_->fimm = 2;
                q = two_;
            }
            if (k && (l[k].x->op == Op::FAdd || l[k].x->op == Op::FMul)
                && likeness(x[0].x, q, 2) + likeness(y[0].x, p, 2) > likeness(x[0].x, p, 2) + likeness(y[0].x, q, 2))
                std::swap(p, q);
            x[k] = {p, l[k].it}, y[k] = {q, l[k].it};
        }
        if ((n.a = node(x, b, depth + 1)) < 0 || (n.b = node(y, b, depth + 1)) < 0) return -1;
        return add();
    }
    template <class W>
    void compute(Vec<Inst*>& made, LaneShuffler& sh, W& window, IRBuilder& gb, IRBuilder& vb) {
        Vec<Inst*> value;
        for (const Node& n : nodes_)
            for (const Lane& l : n.lane)
                if (l.x && l.x->op == Op::FConst && !l.x->block) f_.blocks[0]->insert_at(0, l.x);
        for (const Node& n : nodes_) {
            auto vec = [&](IRBuilder& at, Op op, InitList<Inst*> ops) {
                Inst* x = at.make(op, Ty::V256, ops);
                x->mem = lt_;
                return x;
            };
            if (n.kind == Node::Leaf) {
                value.push_back(assemble(n.leaf, sh, window, gb));
            } else if (n.kind == Node::Invariant) {
                Inst* r = nullptr;
                for (int k = 0; k < lanes_; ++k) {
                    Inst* x = n.lane[k].x;
                    int mask = 0, first = k;
                    const int wide = 8 / lanes_, unit = (1 << wide) - 1;
                    for (int j = 0; j < lanes_; ++j)
                        if (n.lane[j].x == x) first = min(first, j), mask |= unit << (wide * j);
                    if (first < k) continue;
                    if (lt_ == Ty::F32) x = x->op == Op::FExt ? x->ops[0] : gb.make(Op::FTrunc, Ty::F32, {x});
                    Inst* s = vec(gb, Op::Splat, {x});
                    if (r) {
                        r = gb.make(Op::VOp, Ty::V256, {r, s});
                        r->imm = LaneShuffler::map2(0x02, mask);
                        r->mem = Ty::I32;
                    } else {
                        r = s;
                    }
                }
                value.push_back(r);
            } else {
                Inst *x = value[usize(n.a)], *y = value[usize(n.b)];
                if (n.other_op < 0) {
                    value.push_back(sh.vop({x, y}, 0xD0 | i64{lt_ == Ty::F32} << vop_prefix_shift | LaneShuffler::ymm));
                } else if (n.other_op) {
                    int mask = 0;
                    for (int j = 0; j < 8; ++j) mask |= int(n.other_op >> (j * lanes_ / 8) & 1) << j;
                    value.push_back(sh.vop({vec(vb, Op::FSub, {x, y}), vec(vb, Op::FAdd, {x, y})}, LaneShuffler::map2(0x02, mask)));
                } else {
                    value.push_back(vec(vb, n.op, {x, y}));
                }
            }
        }
        for (int r : roots_) made.push_back(value[usize(r)]);
    }
};

class BitExpander {
   public:
    explicit BitExpander(Function& f) : f_(f) {}
    bool run() {
        return each_loop_block(f_, [&](Block* b) {
            CountedLoop c;
            if (!match(b, c)) return false;
            if (Facts::on) [[unlikely]] Facts::vectorized(f_, b, "bitmap expansion");
            return transform(c), uses_.invalidate(), true;
        });
    }

   private:
    Function& f_;
    UseTable uses_;
    Inst *bits_ = nullptr, *to_ = nullptr;
    i64 bits_off_ = 0, to_off_ = 0, yes_ = 0, no_ = 0;
    bool high_first_ = false;

    static const Inst* counter(const Inst* x) {
        while (x->op == Op::Trunc || x->op == Op::ZExt || x->op == Op::SExt) x = x->ops[0];
        return x;
    }
    static bool strided(const Inst* x, const CountedLoop& c) {
        return (x->op == Op::Sar || x->op == Op::Shr) && x->ops[1]->is_const(3) && counter(x->ops[0]) == c.iv;
    }
    template <class Ok>
    static Inst* split(Inst* a, const Block* b, i64& off, Ok index) {
        off = 0;
        if (a->op == Op::Add && a->block == b && a->ops[1]->is_const()) off = a->ops[1]->imm, a = a->ops[0];
        if (a->op != Op::Add || a->block != b) return nullptr;
        for (int k = 0; k < 2; ++k)
            if (a->ops[k]->block != b && index(a->ops[1 - k])) return a->ops[k];
        return nullptr;
    }
    bool bit_index(const Inst* x, const CountedLoop& c, bool& flipped) const {
        flipped = false;
        if (x->op == Op::Sub && x->ops[0]->is_const(7)) flipped = true, x = x->ops[1];
        else if (x->op == Op::Xor && x->ops[1]->is_const(7)) flipped = true, x = x->ops[0];
        if (x->op == Op::Trunc || x->op == Op::ZExt) x = x->ops[0];
        return x->op == Op::And && x->ops[1]->is_const(7) && counter(x->ops[0]) == c.iv;
    }

    bool match(Block* b, CountedLoop& c) {
        if (b->vector_loop || b->insts.size() > 24 || !counted_loop(b, c, op_bit_lo(Op::Slt)) || c.iv->ty != Ty::I64 || c.step != 1
            || !c.start->is_const() || c.start->imm < 0 || c.start->imm > 1 << 20 || c.start->imm % 8 || tiny_trip(c.start, c.bound))
            return false;
        const Inst* n = c.bound;
        if (n->is_const() ? n->imm > INT32_MAX : n->op != Op::SExt || n->ops[0]->ty != Ty::I32) return false;
        Inst *load = nullptr, *store = nullptr;
        for (Inst* i : b->insts) {
            if (i->op == Op::Load ? std::exchange(load, i) != nullptr : i->op == Op::Store && std::exchange(store, i) != nullptr)
                return false;
            if (i->op == Op::Phi ? i != c.iv : i->op != Op::Load && i->op != Op::Store && i != b->terminator() && !is_pure(i->op))
                return false;
            if (uses_.outside(f_, i)) return false;
        }
        if (!load || !store || load->mem != Ty::I8 || store->mem != Ty::I8) return false;
        bits_ = split(load->ops[0], b, bits_off_, [&](const Inst* x) { return strided(counter(x), c); });
        to_ = split(store->ops[0], b, to_off_, [&](const Inst* x) { return x == c.iv; });
        if (!bits_ || !to_) return false;
        Inst* v = store->ops[1];
        while (v->op == Op::ZExt8 || v->op == Op::SExt8 || v->op == Op::Trunc || v->op == Op::ZExt) v = v->ops[0];
        yes_ = 1, no_ = 0;
        if (v->op == Op::Select && v->ops[1]->is_const() && v->ops[2]->is_const())
            yes_ = v->ops[1]->imm, no_ = v->ops[2]->imm, v = v->ops[0];
        bool mask = false;
        if ((v->op == Op::Ne || v->op == Op::Eq) && v->ops[1]->is_const(0)) {
            if (v->op == Op::Eq) std::swap(yes_, no_);
            v = v->ops[0], mask = true;
        }
        if (v->op != Op::And) return false;
        for (int k = 0; k < 2; ++k) {
            const Inst *x = v->ops[k], *y = v->ops[1 - k];
            if (y->is_const(1) && (x->op == Op::Sar || x->op == Op::Shr) && x->ops[0] == load && !load->mem_signed)
                return bit_index(x->ops[1], c, high_first_);
            if (mask && x == load && !load->mem_signed && y->op == Op::Shl && y->ops[0]->is_const(1))
                return bit_index(y->ops[1], c, high_first_);
        }
        return false;
    }
    void transform(const CountedLoop& c) {
        auto [g, v, m, gb, vb, mb] = VectorFrame(f_);
        enter_guard(c, g);
        auto num = [&](i64 k) { return gb.entry_const(Ty::I64, k); };
        Inst* ok = gb.make(Op::Sgt, Ty::I32, {gb.make(Op::Sub, Ty::I64, {c.bound, c.start}), num(31)});
        if (!distinct_objects(f_, bits_, to_)) {
            Inst* last = gb.make(Op::Shr, Ty::I64, {gb.make(Op::Add, Ty::I64, {c.bound, num(-1)}), num(3)});
            Inst* apart = ranges_apart(
                gb, [&] { return gb.offset(bits_, bits_off_ + (c.start->imm >> 3)); },
                [&] { return gb.offset(gb.make(Op::Add, Ty::I64, {bits_, last}), bits_off_ + 1); },
                [&] { return gb.offset(to_, to_off_ + c.start->imm); },
                [&] { return gb.offset(gb.make(Op::Add, Ty::I64, {to_, c.bound}), to_off_); }
            );
            ok = gb.make(Op::And, Ty::I32, {ok, apart});
        }
        gb.end(ok, v, c.body);
        Inst* jv = IRBuilder(f_).at_end(v).make(Op::Phi, Ty::I64);
        v->preds = {g, v};
        LaneShuffler sh(f_, v, g);
        LaneBytes spread, bit, yes, no;
        for (int k = 0; k < 32; ++k) {
            spread.b[k] = u8(k / 8), bit.b[k] = u8(1 << (high_first_ ? 7 - k % 8 : k % 8));
            yes.b[k] = u8(yes_ ^ no_), no.b[k] = u8(no_);
        }
        auto at = [&](Inst* p, i64 off) { return off ? vb.make(Op::Add, Ty::I64, {p, num(off)}) : p; };
        Inst* from = vb.make(Op::Add, Ty::I64, {bits_, vb.make(Op::Shr, Ty::I64, {jv, num(3)})});
        Inst* x = vb.make(Op::Splat, Ty::V256, {vb.load(Ty::I32, Ty::I32, at(from, bits_off_))});
        x->mem = Ty::I32;
        x = sh.vop({x, sh.constant(spread)}, LaneShuffler::map1(0x00));
        x = sh.keep(x, bit);
        x = sh.vop({x, sh.constant(bit)}, 0x74 | LaneShuffler::ymm);
        if (u8(yes_ ^ no_) != 0xFF) x = sh.keep(x, yes);
        if (u8(no_)) x = sh.vop({x, sh.constant(no)}, 0xEF | LaneShuffler::ymm);
        vb.store(Ty::V256, at(vb.make(Op::Add, Ty::I64, {to_, jv}), to_off_), x);
        Inst* jv2 = vector_latch(f_, c, g, v, m, jv, 32, c.bound, 31);
        continue_scalar(f_, c, g, m, jv2, Op::Slt, c.bound);
        join_exit(f_, c, m, {}, {});
    }
};

}

static bool permute_candidate(const Block* b) {
    if (b->succs.size() != 2 || b->succs[0] != b || b->preds.size() != 2 || b->vector_loop || b->insts.size() > 512) return false;
    const Inst* t = b->terminator();
    if (t->op != Op::CondBr || t->ops[0]->op != Op::Slt) return false;
    int phis = 0;
    bool stores = false;
    for (const Inst* i : b->insts) {
        if (i == t) continue;
        if (i->op == Op::Phi) {
            if (++phis > 1) return false;
        } else if (i->op == Op::Store) {
            stores = true;
        } else if (i->op != Op::Load && !is_pure(i->op)) {
            return false;
        }
    }
    return stores;
}

bool vectorize_permutations(Function& f) {
    if (f.c_runtime || none_of(f.blocks, [](const Block* b) { return permute_candidate(b); })) return false;
    const bool groups = GroupVectorizer(f).run();
    return BitExpander(f).run() || groups;
}

}
