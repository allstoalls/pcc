// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "cuda/ptx/device.h"

namespace Ftl::Ptx {

static bool is_by(const Inst* i, Op op, u32 c) {
    return i->op == op && i->ops[1]->is_const() && u32(i->ops[1]->imm) == c;
}

static bool is_byte_extension(const Inst* i) { return i->op == Op::SExt8 || i->op == Op::ZExt8; }
static bool is_half_extension(const Inst* i) { return i->op == Op::SExt16 || i->op == Op::ZExt16; }

static bool drop_inner_mask(Function& f, Inst* i) {
    const u32 want = u32(i->ops[1]->imm);
    const Inst* s = i->ops[0];
    if ((s->op != Op::Shr && s->op != Op::Sar && s->op != Op::And) || !s->ops[1]->is_const()) return false;
    if (s->op == Op::And) {
        const u32 both = want & u32(s->ops[1]->imm);
        set_operands(i, {s->ops[0], IRBuilder(f).before(i).constant(Ty::I32, i32(both))});
        return true;
    }
    if (s->ops[1]->imm <= 0 || s->ops[1]->imm > 31) return false;
    const u32 n = u32(s->ops[1]->imm);
    if (want >> (32 - n)) return false;
    Inst* x = s->ops[0];
    const bool masked = x->op == Op::And && x->ops[1]->is_const() && (u32(x->ops[1]->imm) & want << n) == want << n;
    if (masked) x = x->ops[0];
    else if (s->op != Op::Sar) return false;
    IRBuilder ib = IRBuilder(f).before(i);
    set_operands(i, {ib.make(Op::Shr, Ty::I32, {x, ib.constant(Ty::I32, n)}), i->ops[1]});
    return true;
}

static bool simplify_extension(Inst* i) {
    const bool byte = is_byte_extension(i), sign = i->op == Op::SExt8 || i->op == Op::SExt16;
    const u32 kept = byte ? 255 : 65535;
    bool any = false;
    while (true) {
        const Inst* x = i->ops[0];
        const bool mask = x->op == Op::And && x->ops[1]->is_const() && (u32(x->ops[1]->imm) & kept) == kept;
        if (!mask && !is_half_extension(x) && !(byte && is_byte_extension(x))) break;
        if (x->ops[0]->ty != x->ty) break;
        set_operands(i, {x->ops[0]}), any = true;
    }
    Inst* x = i->ops[0];
    const bool of_int = i->ty == Ty::I32 && x->ty == Ty::I32;
    const i64 half = byte ? 128 : 32768;
    if (of_int && bounds(x).within(sign ? -half : 0, sign ? half - 1 : 2 * half - 1))
        return set_form(i, Op::Copy, {x}), true;
    const Inst* bits = x;
    while (bits->op == Op::Trunc || bits->op == Op::ZExt) bits = bits->ops[0];
    if (bits->op == Op::Popcnt && i->ty == x->ty) return set_form(i, Op::Copy, {x}), true;
    if (of_int && (x->op == Op::Shr || x->op == Op::Sar) && is_by(x, x->op, byte ? 24 : 16))
        return set_form(i, sign ? Op::Sar : Op::Shr, {x->ops[0], x->ops[1]}), true;
    return any;
}

static bool simplify_mask(Function& f, Inst* i) {
    if (!i->ops[1]->is_const()) return false;
    Inst* x = i->ops[0];
    const bool byte = is_by(i, Op::And, 255);
    if (byte || is_by(i, Op::And, 65535)) {
        if (bounds(x).within(0, i->ops[1]->imm)) return set_form(i, Op::Copy, {x}), true;
        if (is_by(x, Op::Sar, byte ? 24 : 16)) return set_form(i, Op::Shr, {x->ops[0], x->ops[1]}), true;
    }
    return drop_inner_mask(f, i);
}

static bool choose_not_multiply(Function& f, Inst* i) {
    const usize k = is_compare(i->ops[0]->op) ? 0 : 1;
    Inst *test = i->ops[k], *x = i->ops[1 - k];
    if (!is_compare(test->op)) return false;
    if (is_compare(x->op)) set_form(i, Op::And, {test, x});
    else set_form(i, Op::Select, {test, x, IRBuilder(f).before(i).constant(Ty::I32, 0)});
    return true;
}

static bool mask_once(Function& f, Inst* i) {
    const Inst *a = i->ops[0], *b = i->ops[1];
    if (a->op != Op::And || b->op != Op::And || !a->ops[1]->is_const() || !b->ops[1]->is_const()) return false;
    if (a->ops[1]->imm != b->ops[1]->imm) return false;
    Inst* mask = a->ops[1];
    Inst* both = IRBuilder(f).before(i).make(Op::Xor, Ty::I32, {a->ops[0], b->ops[0]});
    set_form(i, Op::And, {both, mask});
    return true;
}

static bool simplify_choice(Function& f, Inst* i) {
    const Inst* test = i->ops[0];
    if (test->op == Op::Ne && test->ops[1]->is_const(0) && i->ops[2]->is_const(0)) {
        const Inst* v = i->ops[1];
        while (v->op == Op::Copy || is_byte_extension(v) || is_half_extension(v) || v->op == Op::Trunc
               || v->op == Op::SExt || v->op == Op::ZExt)
            v = v->ops[0];
        if (v->op != Op::Popcnt || v->ops[0] != test->ops[0]) return false;
        set_form(i, Op::Copy, {i->ops[1]});
        return true;
    }
    if (i->ty != Ty::I32 || !is_compare(test->op) || test->ty != Ty::I32) return false;
    const bool both = is_compare(i->ops[1]->op) && i->ops[2]->is_const(0);
    const bool either = is_compare(i->ops[2]->op) && i->ops[1]->is_const(1);
    if (both) set_form(i, Op::And, {i->ops[0], i->ops[1]});
    else if (!either) return false;
    else if (!join_ranges(f, i, i->ops[0], i->ops[2])) set_form(i, Op::Or, {i->ops[0], i->ops[2]});
    return true;
}

static bool surely_above(const Inst* y, const Inst* x) {
    if ((y->op != Op::Add && y->op != Op::Xor && y->op != Op::Or) || y->ops[0] != x) return false;
    if (!y->ops[1]->is_const() || y->ops[1]->imm <= 0) return false;
    const i64 c = y->ops[1]->imm;
    if (y->op == Op::Add) return bounds(x).within(0, i64{INT32_MAX} - c);
    if (!bounds(x).within(0, INT32_MAX)) return false;
    const u64 zeros = known_zero_bits(x);
    return y->op == Op::Or ? (zeros & u64(c)) == u64(c) : (zeros & std::bit_floor(u64(c))) != 0;
}

static bool simplify_compare(Function& f, Inst* i) {
    Inst *x = i->ops[0], *y = i->ops[1];
    if (x->ty == Ty::I64 && !x->is_const() && known_umax(x) <= UINT32_MAX && known_umax(y) <= UINT32_MAX) {
        IRBuilder ib = IRBuilder(f).before(i);
        auto low = [&](Inst* v) {
            if (v->is_const()) return ib.constant(Ty::I32, i32(v->imm));
            return v->op == Op::ZExt && v->ops[0]->ty == Ty::I32 ? v->ops[0] : ib.make(Op::Trunc, Ty::I32, {v});
        };
        Inst *a = low(x), *b = low(y);
        const Op op = i->op == Op::Slt ? Op::Ult
            : i->op == Op::Sle         ? Op::Ule
            : i->op == Op::Sgt         ? Op::Ugt
            : i->op == Op::Sge         ? Op::Uge
                                       : i->op;
        return set_form(i, op, {a, b}), true;
    }
    if (i->op == Op::Ne && y->is_const(0) && is_compare(x->op) && i->ty == Ty::I32 && x->ty == Ty::I32)
        return set_form(i, Op::Copy, {x}), true;
    if ((i->op == Op::Eq || i->op == Op::Ne) && y->is_const(0) && x->op == Op::Popcnt && x->ops[0]->ty == y->ty)
        return set_operands(i, {x->ops[0], y}), true;
    if (x->ty != Ty::I32 || x->is_const()) return false;
    const bool less = surely_above(y, x), more = surely_above(x, y);
    if (less == more) return false;
    const i64 answer = eval_compare(i->op, less ? 0 : 1, less ? 1 : 0, false);
    return set_form(i, Op::Copy, {IRBuilder(f).before(i).constant(Ty::I32, answer)}), true;
}

static bool simplify_byte_form(Function& f, Inst* i) {
    if (is_byte_extension(i) || is_half_extension(i)) return simplify_extension(i);
    if (i->op == Op::Select) return simplify_choice(f, i);
    if (is_int_compare(i->op)) return simplify_compare(f, i);
    if (is_div(i->op) && i->ops[0]->is_const(0)) return set_form(i, Op::Copy, {i->ops[0]}), true;
    if (i->ty != Ty::I32) return false;
    switch (i->op) {
        case Op::Mul: return choose_not_multiply(f, i);
        case Op::And: return simplify_mask(f, i);
        case Op::Xor: return mask_once(f, i);
        case Op::Or: return is_compare(i->ops[0]->op) && join_ranges(f, i, i->ops[0], i->ops[1]);
        default: return false;
    }
}

static bool simplify_bytes(Function& f) {
    bool any = false;
    for (int k = 0; k < 4; ++k) {
        bool change = false;
        for (Inst* i : listed_insts_of(f)) change |= simplify_byte_form(f, i);
        if (!change) break;
        drop_copies(f), any = true;
    }
    return any;
}

class ByteSelector {
   public:
    explicit ByteSelector(Function& f) : f_(f), gone_(usize(f.next_id), 0) { uses_.build(f); }
    bool run() {
        bool any = false;
        for (Block* b : std::views::reverse(Vec<Block*>(f_.blocks)))
            for (Inst* i : std::views::reverse(Vec<Inst*>(b->insts.begin(), b->insts.end()))) any |= select(i);
        return any;
    }

   private:
    struct Byte {
        Inst* of = nullptr;
        u8 at = 0;
        bool sign = false;
        bool unknown = false;
        bool operator==(const Byte&) const = default;
    };
    using Word = Array<Byte, 8>;
    struct Source {
        Inst* of = nullptr;
        u32 half = 0;
    };
    struct Pick {
        Source sources[2];
        usize count = 0;
        u32 selector = 0;
        bool zeros = false;
    };

    Function& f_;
    UseLists uses_;
    Vec<u8> gone_;
    Vec<Inst*> inner_;
    bool split_ = false;
    bool met_ = false;

    bool select(Inst* v) {
        split_ = true, met_ = false;
        if (select_bytes(v)) return true;
        split_ = false;
        return met_ && select_bytes(v);
    }

    static u32 width(const Inst* v) { return v->ty == Ty::I64 ? 8 : 4; }
    static Word own_bytes(Inst* v) {
        Word w;
        for (u8 k = 0; k < width(v); ++k) w[k] = {v, k};
        return w;
    }
    static bool moves_bytes(const Inst* v) {
        if (v->ty != Ty::I32 && v->ty != Ty::I64) return false;
        switch (v->op) {
            case Op::And: case Op::Or: case Op::Xor: case Op::Add: case Op::Shl: case Op::Shr: case Op::Sar:
            case Op::ZExt8: case Op::ZExt16: case Op::SExt8: case Op::SExt16: case Op::Bswap: return true;
            case Op::Trunc:
            case Op::ZExt: return v->ops[0]->ty == Ty::I32 || v->ops[0]->ty == Ty::I64;
            default: return false;
        }
    }

    Word bytes(Inst* v, int depth = 0) {
        if (v->is_const()) {
            Word w;
            for (u32 k = 0; k < width(v); ++k) w[k].unknown = v->imm >> 8 * k & 255;
            return w;
        }
        if (depth > 8 || !moves_bytes(v) || inner_.size() > 40) return own_bytes(v);
        const usize mark = inner_.size();
        inner_.push_back(v);
        Word w;
        if (combine(v, depth, w)) return w;
        inner_.resize(mark);
        return own_bytes(v);
    }
    bool combine(Inst* v, int depth, Word& w) {
        const Inst* c = v->ops.size() > 1 && v->ops[1]->is_const() ? v->ops[1] : nullptr;
        const u32 n = width(v);
        switch (v->op) {
            case Op::And: return c && mask_bytes(v, c->imm, depth, w);
            case Op::Or:
            case Op::Xor:
            case Op::Add: return join_bytes(v, depth, w);
            case Op::Shl:
            case Op::Shr:
            case Op::Sar:
                if (!c || c->imm <= 0 || c->imm >= 8 * n || c->imm % 8) return false;
                shift_bytes(v, u32(c->imm / 8), depth, w);
                return true;
            default: break;
        }
        const Word x = bytes(v->ops[0], depth + 1);
        if (v->op == Op::Bswap) {
            for (u32 k = 0; k < n; ++k) w[k] = x[n - 1 - k];
            return true;
        }
        const u32 kept = is_byte_extension(v) ? 1 : is_half_extension(v) ? 2 : min(n, width(v->ops[0]));
        for (u32 k = 0; k < kept; ++k) w[k] = x[k];
        if (v->op == Op::SExt8 || v->op == Op::SExt16)
            for (u32 k = kept; k < n; ++k) w[k] = sign_of(x[kept - 1]);
        return true;
    }
    static Byte sign_of(Byte b) {
        b.sign = b.of;
        return b;
    }
    bool mixed(Inst* v, u32 k, Byte& b) {
        met_ = true, b = {v, u8(k)};
        return split_;
    }
    bool mask_bytes(Inst* v, i64 mask, int depth, Word& w) {
        w = bytes(v->ops[0], depth + 1);
        bool good = true;
        for (u32 k = 0; k < width(v); ++k) {
            const i64 m = mask >> 8 * k & 255;
            if (!m) w[k] = {};
            else if (m != 255 && w[k] != Byte{}) good &= mixed(v, k, w[k]);
        }
        return good;
    }
    bool join_bytes(Inst* v, int depth, Word& w) {
        w = bytes(v->ops[0], depth + 1);
        const Word other = bytes(v->ops[1], depth + 1);
        bool good = true;
        for (u32 k = 0; k < width(v); ++k) {
            if (w[k] == Byte{}) w[k] = other[k];
            else if (other[k] != Byte{})
                good &= mixed(v, k, w[k]) && v->op != Op::Add;
        }
        return good;
    }
    void shift_bytes(const Inst* v, u32 by, int depth, Word& w) {
        const Word x = bytes(v->ops[0], depth + 1);
        const u32 n = width(v);
        for (u32 k = 0; k < n; ++k) {
            if (v->op == Op::Shl) w[k] = k < by ? Byte{} : x[k - by];
            else if (k + by < n) w[k] = x[k + by];
            else if (v->op == Op::Sar) w[k] = sign_of(x[n - 1]);
        }
    }

    static bool find_pick(const Inst* v, const Word& w, Pick& p) {
        for (u32 k = 0; k < 4; ++k) {
            const Byte& b = w[k];
            if (b.unknown || b.of == v) return false;
            if (!b.of) {
                p.zeros = true;
                continue;
            }
            const u32 half = b.at / 4;
            usize s = 0;
            while (s < p.count && (p.sources[s].of != b.of || p.sources[s].half != half)) ++s;
            if (s == 2) return false;
            if (s == p.count) p.sources[p.count++] = {b.of, half};
            p.selector |= (u32(s) * 4 + b.at % 4 + (b.sign ? 8 : 0)) << 4 * k;
        }
        if (p.zeros)
            for (u32 k = 0; k < 4; ++k)
                if (!w[k].of) p.selector |= 4u << 4 * k;
        return p.count == 1 || (p.count == 2 && !p.zeros && !w[0].sign);
    }
    static bool is_shift(const Word& w) {
        for (u32 k = 0; k < 4; ++k)
            if (w[k].sign || w[k].at % 4 != (w[0].at % 4 + k) % 4) return false;
        return true;
    }
    Vec<u8> find_dying(const Inst* v, const Pick& p) const {
        Vec<u8> dies(inner_.size(), 0);
        auto is_gone = [&](const Inst* u) {
            const auto at = find(inner_, u);
            return gone_[usize(u->id)] || (at != inner_.end() && dies[usize(at - inner_.begin())]);
        };
        for (bool more = true; more;) {
            more = false;
            for (usize k = 0; k < inner_.size(); ++k) {
                const Inst* i = inner_[k];
                if (dies[k]) continue;
                const bool is_source = i == p.sources[0].of || i == p.sources[1].of;
                if (i == v || (!is_source && std::ranges::all_of(uses_.of(i), is_gone))) dies[k] = 1, more = true;
            }
        }
        return dies;
    }

    bool select_bytes(Inst* v) {
        if (v->ty != Ty::I32 || !moves_bytes(v) || v->op == Op::Bswap || v->op == Op::Trunc) return false;
        if (gone_[usize(v->id)]) return false;
        inner_.clear();
        const Word w = bytes(v);
        Pick p;
        if (inner_.size() < 3 || !find_pick(v, w, p)) return false;
        sort(inner_);
        inner_.erase(std::unique(inner_.begin(), inner_.end()), inner_.end());
        const Vec<u8> dies = find_dying(v, p);
        usize saved = 0;
        for (usize k = 0; k < inner_.size(); ++k)
            saved += dies[k] && inner_[k]->op != Op::Trunc && inner_[k]->op != Op::ZExt;
        if (saved < 3 || (!p.zeros && inner_.size() == 3 && is_shift(w))) return false;

        IRBuilder ib = IRBuilder(f_).before(v);
        auto word = [&](const Source& s) {
            Inst* x = s.of;
            if (x->ty == Ty::I32) return x;
            if (s.half) x = ib.make(Op::Shr, Ty::I64, {x, ib.entry_const(Ty::I64, 32)});
            return ib.make(Op::Trunc, Ty::I32, {x});
        };
        Inst *a = word(p.sources[0]), *b = p.count == 2 ? word(p.sources[1]) : ib.entry_const(Ty::I32, 0);
        for (usize k = 0; k < inner_.size(); ++k)
            if (dies[k]) gone_[usize(inner_[k]->id)] = 1;
        if (p.count == 1 && p.selector == 0x3210) {
            set_form(v, Op::Copy, {a});
        } else {
            set_form(v, Op::Call, {a, b, IRBuilder(f_).entry_const(Ty::I32, p.selector)});
            v->callee = selection();
        }
        return true;
    }
    static Function* selection() {
        static Function* const made = pure_device_function("ptx byte selection", "ptx-pick:", Ty::I32,
            {Ty::I32, Ty::I32, Ty::I32});
        return made;
    }
};

static bool drop_masks(Function& f) {
    Replacer rp(f);
    bool any = false;
    for (Inst* i : insts_of(f)) {
        if ((i->op != Op::ZExt16 && i->op != Op::ZExt8) || i->ty != i->ops[0]->ty) continue;
        if (known_umax(i->ops[0]) > (i->op == Op::ZExt16 ? 65535u : 255u)) continue;
        rp.set(i, i->ops[0]), kill(i), any = true;
    }
    if (any) rp.apply(f, true);
    return any;
}

}
