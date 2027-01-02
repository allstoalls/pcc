// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "ir/cfg.h"
#include "ir/passes.h"
#include "ir/util.h"
#include "ir/x86_vops.h"

namespace Ftl::IR {

#define FTL_EXT_OPS(b) (b(Op::SExt) | b(Op::ZExt) | b(Op::SExt8) | b(Op::ZExt8) | b(Op::SExt16) | b(Op::ZExt16))
static bool is_ext(Op op) { return op_in(op, FTL_EXT_OPS(op_bit_lo), FTL_EXT_OPS(op_bit_hi)); }

namespace {

class ExtFolder {
   public:
    explicit ExtFolder(Function& f) : f_(f) {}

    bool run() {
        constexpr u64 lo = FTL_EXT_OPS(op_bit_lo) | op_bit_lo(Op::Store);
        constexpr u64 hi = FTL_EXT_OPS(op_bit_hi) | op_bit_hi(Op::Store);
        for (Inst* i : insts_of(f_))
            if (op_in(i->op, lo, hi)
                && (i->op != Op::Store || ((i->mem == Ty::I8 || i->mem == Ty::I16) && is_ext(i->ops[1]->op))))
                work_.push_back(i);
        if (work_.empty()) return false;
        n_ = usize(f_.next_id);
        known_zero_.assign(n_, 0);
        st_.assign(n_, 0);
        budget_ = 2000 + 32 * i64(work_.size());
        bool changed = rewrite();
        n_ = usize(f_.next_id);
        changed |= sink();
        return changed;
    }

   private:
    Function& f_;
    usize n_ = 0;
    Vec<u64> known_zero_;
    Vec<Inst*> work_;
    Vec<u8> st_;
    Vec<u32> log_;
    i64 budget_ = 0;

    static bool is_int(Ty t) { return t == Ty::I32 || t == Ty::I64; }
    static u64 full(Ty t) { return t == Ty::I64 ? ~0ull : 0xffffffffull; }
    static int width(Ty t) { return t == Ty::I64 ? 64 : 32; }
    static int known_leading_zeros(u64 kz, Ty t) {
        int w = width(t), n = 0;
        while (n < w && (kz >> (w - 1 - n) & 1)) ++n;
        return n;
    }
    static u64 top_bits(int n, Ty t) {
        int w = width(t);
        if (n <= 0) return 0;
        if (n >= w) return full(t);
        return full(t) & ~((1ull << (w - n)) - 1);
    }
    u64 known_zero(const Inst* v, int depth = 0) {
        usize id = usize(v->id);
        if (id >= n_ || !is_int(v->ty)) return 0;
        if (st_[id] == 2 || st_[id] == 1) return known_zero_[id];
        if (depth > 12 || budget_ <= 0) return 0;
        --budget_;
        u64 k = 0;
        if (v->op == Op::Phi) {
            usize mark = log_.size();
            u64 assume = full(v->ty);
            for (int tries = 0;; ++tries) {
                st_[id] = 1;
                known_zero_[id] = assume;
                k = full(v->ty);
                for (const Inst* o : v->ops)
                    if (o != v && !(k &= known_zero(o, depth + 1))) break;
                if ((k & assume) == assume) break;
                for (usize j = mark; j < log_.size(); ++j) st_[log_[j]] = 0;
                log_.resize(mark);
                assume = tries >= 1 || budget_ <= 0 ? 0 : k & assume;
            }
        } else {
            st_[id] = 1;
            known_zero_[id] = 0;
            k = transfer(v, depth + 1);
        }
        known_zero_[id] = k;
        st_[id] = 2;
        log_.push_back(u32(id));
        return k;
    }

    static bool urem_shape(const Inst* v, u64& d) {
        if (v->op != Op::Sub) return false;
        const Inst* x = v->ops[0];
        const Inst* m = v->ops[1];
        if (m->op != Op::Mul || !m->ops[1]->is_const() || m->ops[1]->imm <= 1) return false;
        bool narrow = v->ty == Ty::I32;
        d = narrow ? u32(m->ops[1]->imm) : u64(m->ops[1]->imm);
        const Inst* q = m->ops[0];
        if (narrow) {
            if (q->op != Op::Trunc) return false;
            q = q->ops[0];
        }
        i64 s = 0, z = 0;
        if (q->op == Op::Shr && q->ops[1]->is_const()) {
            s = q->ops[1]->imm;
            q = q->ops[0];
        }
        if (q->op != Op::MulHU || !q->ops[1]->is_const()) return false;
        const Inst* n = q->ops[0];
        if (!narrow && n->op == Op::Shr && n->ops[1]->is_const()) {
            z = n->ops[1]->imm;
            n = n->ops[0];
            if (z <= 0 || z >= 64 || ((d >> z) << z) != d) return false;
        }
        if ((narrow ? !(n->op == Op::ZExt && n->ops[0] == x) : n != x) || (d >> z) < 2) return false;
        u64 mm = 0;
        int ss = 0;
        bool add = false;
        unsigned_magic64(d >> z, (narrow ? 32 : 64) - int(z), &mm, &ss, &add);
        return !add && mm == u64(q->ops[1]->imm) && ss == s;
    }

    u64 transfer(const Inst* i, int depth) {
        Ty t = i->ty;
        u64 F = full(t);
        auto c = [&](int k) { return known_zero(i->ops[k], depth); };
        auto shift_amt = [&](int& s) {
            if (!i->ops[1]->is_const()) return false;
            s = int(i->ops[1]->imm & (width(t) - 1));
            return true;
        };
        switch (i->op) {
            case Op::Const: return ~u64(i->imm) & F;
            case Op::Load:
                if (i->boolean) return F & ~1ull;
                if (!i->mem_signed && (i->mem == Ty::I8 || i->mem == Ty::I16 || (i->mem == Ty::I32 && t == Ty::I64)))
                    return F & ~((1ull << (8 * ty_size(i->mem))) - 1);
                return 0;
            case Op::Copy: return c(0);
            case Op::VOp: {
                int lanes = x86_vop_mask_lanes(i->imm);
                return lanes && lanes < 64 ? F & ~((1ull << lanes) - 1) : 0;
            }
            case Op::ZExt: return c(0) | 0xffffffff00000000ull;
            case Op::SExt: return c(0) >> 31 & 1 ? c(0) | 0xffffffff00000000ull : c(0) & 0x7fffffffull;
            case Op::Trunc: return c(0) & 0xffffffffull;
            case Op::ZExt8: return (c(0) & 0xff) | (F & ~0xffull);
            case Op::ZExt16: return (c(0) & 0xffff) | (F & ~0xffffull);
            case Op::SExt8: return c(0) >> 7 & 1 ? (c(0) & 0xff) | (F & ~0xffull) : c(0) & 0x7f;
            case Op::SExt16: return c(0) >> 15 & 1 ? (c(0) & 0xffff) | (F & ~0xffffull) : c(0) & 0x7fff;
            case Op::And: return c(0) | c(1);
            case Op::Or:
            case Op::Xor: return c(0) & c(1);
            case Op::Select: return c(1) & c(2);
            case Op::Shr: {
                int s = 0;
                if (!shift_amt(s)) return top_bits(known_leading_zeros(c(0), t), t);
                return ((c(0) >> s) | top_bits(s, t)) & F;
            }
            case Op::Sar: {
                int s = 0;
                if (!shift_amt(s)) return top_bits(known_leading_zeros(c(0), t), t);
                u64 k = c(0);
                bool sign0 = k >> (width(t) - 1) & 1;
                return ((k >> s) | (sign0 ? top_bits(s, t) : 0)) & F;
            }
            case Op::Shl: {
                int s = 0;
                if (!shift_amt(s)) return 0;
                return ((c(0) << s) | ((1ull << s) - 1)) & F;
            }
            case Op::Clz:
            case Op::Ctz:
            case Op::Popcnt: return F & ~127ull;
            case Op::Add: {
                int l = min(known_leading_zeros(c(0), t), known_leading_zeros(c(1), t));
                u64 low = c(0) & c(1);
                int tz = low == ~0ull ? 63 : __builtin_ctzll(~low);
                return (top_bits(l - 1, t) | ((1ull << min(tz, width(t) - 1)) - 1)) & F;
            }
            case Op::Mul: {
                int l = known_leading_zeros(c(0), t) + known_leading_zeros(c(1), t) - width(t);
                return top_bits(l, t);
            }
            case Op::UDiv: return top_bits(known_leading_zeros(c(0), t), t);
            case Op::URem: return top_bits(max(known_leading_zeros(c(0), t), known_leading_zeros(c(1), t)), t);
            case Op::Sub: {
                u64 d = 0;
                if (urem_shape(i, d)) return top_bits(width(t) - (64 - __builtin_clzll(d - 1)), t);
                return 0;
            }
            default:
                if (is_compare(i->op)) return F & ~1ull;
                return 0;
        }
    }

    static bool widenable(const Inst* v) {
        return v->op == Op::Trunc || v->op == Op::And || v->op == Op::Or || v->op == Op::Xor || v->op == Op::Add
            || v->op == Op::Shr || v->op == Op::Sar;
    }
    Inst* wide(Inst* v, Block* at, usize& pos, const Vec<u32>& uses, int depth) {
        if (v->op == Op::Trunc && v->ops[0]->ty == Ty::I64 && (known_zero(v->ops[0]) >> 32) == 0xffffffffull)
            return v->ops[0];
        if (v->is_const()) return nullptr;
        if (depth > 3 || uses[v->id] != 1) return nullptr;
        Op op = v->op;
        bool bin = op == Op::And || op == Op::Or || op == Op::Xor || op == Op::Add;
        bool sh = (op == Op::Shr || (op == Op::Sar && (known_zero(v->ops[0]) >> 31 & 1))) && v->ops[1]->is_const();
        if (!bin && !sh) return nullptr;
        if (op == Op::Add && !((known_zero(v->ops[0]) >> 31 & 1) && (known_zero(v->ops[1]) >> 31 & 1))) return nullptr;
        Inst* a = wide(v->ops[0], at, pos, uses, depth + 1);
        if (!a) return nullptr;
        Inst* b = nullptr;
        auto ib = IRBuilder(f_).at(at, pos);
        if (sh) {
            b = ib.constant(Ty::I64, v->ops[1]->imm & 31);
        } else if (v->ops[1]->is_const()) {
            b = ib.constant(Ty::I64, i64(u32(v->ops[1]->imm)));
        } else if (!(b = wide(v->ops[1], at, pos, uses, depth + 1))) {
            return nullptr;
        }
        return ib.make(sh ? Op::Shr : op, Ty::I64, {a, b});
    }

    static bool low_byte_sum(const Inst* x) {
        return x->ops.size() == 2 && x->ty == Ty::I32 && (x->op == Op::Add || x->op == Op::Sub);
    }
    bool narrow_operands(Inst* i, Inst* x, Vec<u32>& uses, Vec<Inst*>& stripped) {
        if (usize(x->id) >= uses.size() || uses[x->id] != 1) return false;
        bool changed = false;
        for (usize k = 0; k < x->ops.size(); ++k)
            if (Inst* o = x->ops[k]; (o->op == Op::ZExt8 || o->op == Op::SExt8 || o->op == Op::ZExt16 || o->op == Op::SExt16)
                && o->ty == Ty::I32 && o->ops[0]->ty == Ty::I32 && o != i) {
                stripped.push_back(o);
                set_operand(x, k, o = o->ops[0]);
                if (usize(o->id) < uses.size()) ++uses[o->id];
                changed = true;
            }
        return changed;
    }

    void fold_constant_chains(Vec<Inst*>& unused) {
        for (Block* b : f_.blocks)
            for (usize k = 0; k < b->insts.size(); ++k) {
                Inst* u = b->insts[k];
                if ((u->op != Op::And && u->op != Op::Or) || !u->ops[1]->is_const()) continue;
                Inst* y = u->ops[0];
                if (y->op != u->op || y->ty != u->ty || !y->ops[1]->is_const()) continue;
                i64 c1 = y->ops[1]->imm, c2 = u->ops[1]->imm;
                Inst* c = IRBuilder(f_).at(b, k).constant(u->ty, u->op == Op::And ? c1 & c2 : c1 | c2);
                set_operands(u, {y->ops[0], c});
                unused.push_back(y);
            }
    }

    bool rewrite() {
        Vec<u32> uses;
        Replacer rep(f_);
        bool changed = false;
        Vec<Inst*> replaced, stripped;
        auto counted = [&](const Inst* v) { return usize(v->id) < uses.size(); };
        auto count_uses = [&] {
            if (!uses.empty()) return;
            count_operand_uses(f_, uses);
            for (Inst* r : replaced)
                if (Inst* w = rep.to[r->id]; counted(r) && counted(w)) uses[w->id] += uses[r->id];
        };
        bool chains = false;
        auto replace = [&](Inst* i, Inst* with) {
            chains |= (with->op == Op::And || with->op == Op::Or) && with->ops[1]->is_const();
            rep.set(i, with);
            replaced.push_back(i);
            if (counted(i) && counted(with)) uses[with->id] += uses[i->id];
            changed = true;
        };
        Block* hb = nullptr;
        usize hp = 0;
        for (Inst* i : work_) {
            rep.resolve_ops(i);
            if (i->op == Op::Store && (i->mem == Ty::I8 || i->mem == Ty::I16) && i->ops.size() == 2) {
                Inst* v = i->ops[1];
                while (v->ty == Ty::I32 && v->ops.size() == 1 && v->ops[0]->ty == Ty::I32
                       && ((i->mem == Ty::I8 && (v->op == Op::SExt8 || v->op == Op::ZExt8))
                           || v->op == Op::SExt16 || v->op == Op::ZExt16))
                    v = v->ops[0];
                if (v != i->ops[1]) {
                    stripped.push_back(i->ops[1]);
                    set_operand(i, 1, v);
                    if (counted(v)) ++uses[v->id];
                    changed = true;
                }
                continue;
            }
            if (!is_ext(i->op) || usize(i->id) >= n_) continue;
            Inst* x = i->ops[0];
            if (i->op != Op::SExt && i->op != Op::ZExt && (i->ty != Ty::I32 || x->ty != Ty::I32)) continue;
            u64 k0 = known_zero(x);
            switch (i->op) {
                case Op::SExt:
                    if (x->ty == Ty::I32 && (k0 >> 31 & 1)) {
                        set_opcode(i, Op::ZExt);
                        changed = true;
                    } else {
                        break;
                    }
                    [[fallthrough]];
                case Op::ZExt: {
                    if (x->ty != Ty::I32 || !widenable(x)) break;
                    count_uses();
                    Block* b = i->block;
                    usize pos = b->index_near(i, b == hb ? hp : 0);
                    hb = b, hp = pos;
                    if (Inst* w = wide(x, b, pos, uses, 0)) replace(i, w);
                    break;
                }
                case Op::ZExt8:
                    if ((k0 & 0xffffff00ull) == 0xffffff00ull) replace(i, x);
                    else if (low_byte_sum(x)) count_uses(), changed |= narrow_operands(i, x, uses, stripped);
                    break;
                case Op::ZExt16:
                    if ((k0 & 0xffff0000ull) == 0xffff0000ull) replace(i, x);
                    break;
                case Op::SExt8:
                    if ((k0 & 0xffffff80ull) == 0xffffff80ull) replace(i, x);
                    else if (low_byte_sum(x)) count_uses(), changed |= narrow_operands(i, x, uses, stripped);
                    break;
                case Op::SExt16:
                    if ((k0 & 0xffff8000ull) == 0xffff8000ull) replace(i, x);
                    break;
                default: break;
            }
        }
        if (replaced.empty() && stripped.empty()) return changed;
        rep.apply(f_);
        replaced.insert(replaced.end(), stripped.begin(), stripped.end());
        if (chains) fold_constant_chains(replaced);
        count_operand_uses(f_, uses);
        auto pure = [](Op op) {
            return is_ext(op) || op == Op::Trunc || op == Op::Const || op == Op::And || op == Op::Or || op == Op::Xor
                || op == Op::Shr || op == Op::Sar || op == Op::Shl || op == Op::Add || op == Op::Sub || op == Op::Mul
                || op == Op::MulHU || op == Op::Ctz || op == Op::Clz || op == Op::Popcnt;
        };
        while (!replaced.empty()) {
            Inst* d = take_back(replaced);
            if (d->dead || uses[d->id] || !pure(d->op)) continue;
            kill(d);
            for (Inst* o : d->ops)
                if (--uses[o->id] == 0) replaced.push_back(o);
        }
        drop_dead(f_);
        return true;
    }

    bool sink() {
        Vec<Block*> where(n_, nullptr);
        Vec<u8> cand(n_, 0);
        bool any = false;
        for (Inst* i : work_)
            if (is_ext(i->op) && !i->dead && usize(i->id) < n_
                && i->op != Op::SExt && i->op != Op::ZExt)
                cand[i->id] = 1, any = true;
        if (!any) return false;
        Block* bad = reinterpret_cast<Block*>(&where);
        for (Block* b : f_.blocks)
            for (Inst* i : b->insts)
                for (Inst* o : i->ops) {
                    if (usize(o->id) >= n_ || !cand[o->id]) continue;
                    Block*& w = where[o->id];
                    if (i->op == Op::Phi || b == o->block || (w && w != b)) w = bad;
                    else if (!w) w = b;
                }
        any = false;
        for (Inst* i : work_)
            if (usize(i->id) < n_ && cand[i->id] && where[i->id] && where[i->id] != bad) any = true;
        if (!any) return false;
        compute_rpo(f_);
        compute_dominators(f_);
        auto header = [](const Block* h) {
            for (const Block* p : h->preds)
                if (dominates(h, p)) return true;
            return false;
        };
        bool changed = false;
        for (Block* b : f_.blocks) {
            for (usize k = 0; k < b->insts.size(); ++k) {
                Inst* i = b->insts[k];
                if (!cand[i->id]) continue;
                cand[i->id] = 0;
                Block* u = where[i->id];
                if (!u || u == bad || !dominates(b, u)) continue;
                bool ok = true;
                for (Block* p = u; p && p != b; p = p->idom)
                    if (header(p)) {
                        ok = false;
                        break;
                    }
                if (!ok) continue;
                usize at = 0;
                while (at < u->insts.size()
                       && !contains(u->insts[at]->ops, i))
                    ++at;
                b->erase_at(k);
                --k;
                u->insert_at(at, i);
                changed = true;
            }
        }
        return changed;
    }
};

}

bool fold_extensions(Function& f) {
    return ExtFolder(f).run();
}

static bool narrowable(const Inst* v) {
    if (v->ty != Ty::I64) return false;
    if (v->op == Op::Shl) return v->ops[1]->is_const() && v->ops[1]->imm >= 0 && v->ops[1]->imm < 32;
#define FTL_NARROWABLE(b) \
    (b(Op::Add) | b(Op::Sub) | b(Op::Mul) | b(Op::And) | b(Op::Or) | b(Op::Xor) | b(Op::Neg) | b(Op::Not))
    return op_in(v->op, FTL_NARROWABLE(op_bit_lo), FTL_NARROWABLE(op_bit_hi));
#undef FTL_NARROWABLE
}
static bool widened(const Inst* o) {
    return ((o->op == Op::SExt || o->op == Op::ZExt) && o->ops[0]->ty == Ty::I32)
        || (o->op == Op::Load && o->mem == Ty::I32 && o->ty == Ty::I64);
}
static bool low_half_root(const Inst* u) {
    const Inst* v = u->op == Op::Trunc && u->ty == Ty::I32           ? u->ops[0]
                    : u->op == Op::Store && ty_size(u->mem) <= 4 ? u->ops[1]
                                                                   : nullptr;
    if (!v || !narrowable(v)) return false;
    for (const Inst* o : v->ops)
        if (widened(o) || (narrowable(o) && (widened(o->ops[0]) || (o->ops.size() > 1 && widened(o->ops[1])))))
            return true;
    return false;
}

static bool sext_loadable(const Inst* l) {
    return l->mem == Ty::I32 || (l->mem_signed && (l->mem == Ty::I8 || l->mem == Ty::I16));
}
bool load_extension_candidate(const Inst* i) {
    return is_ext(i->op) && i->ops[0]->op == Op::Load;
}
bool fold_load_extensions(Function& f, bool& exts, bool& low_half_roots) {
    Vec<Inst*> cands;
    InstMap<u32> uses(f);
    u32* cnt = uses.data();
    bool ext = false, roots = false;
    for (Inst* i : insts_of(f)) {
        for (Inst* o : i->ops)
            if (o->op == Op::Load) ++cnt[o->id];
        if ((i->op == Op::Trunc || i->op == Op::Store) && !roots) roots = low_half_root(i);
        if (is_ext(i->op)) {
            ext = true;
            if (i->ops[0]->op == Op::Load) cands.push_back(i);
        }
    }
    exts = ext, low_half_roots = roots;
    return fold_load_extensions(f, cands, uses);
}
bool fold_load_extensions(Function& f, const Vec<Inst*>& cands, const Vec<u32>& uses, bool cross) {
    if (cands.empty()) return false;
    Replacer rep(f);
    bool changed = false;
    Vec<u8> folded(cands.size(), 0);
    for (usize c = 0; c < cands.size(); ++c) {
        Inst* i = cands[c];
        Inst* l = i->ops[0];
        if ((i->op == Op::SExt || i->op == Op::ZExt) && i->ty == Ty::I64 && l->ty == Ty::I32 && uses[l->id] == 1
            && (l->mem == Ty::I32 || i->op == Op::SExt || !l->mem_signed)) {
            if (l->mem == Ty::I32) l->mem_signed = i->op == Op::SExt;
            set_ty(l, Ty::I64);
            rep.set(i, l);
            kill(i);
            folded[c] = changed = true;
            continue;
        }
        bool z8 = i->op == Op::ZExt8, s8 = i->op == Op::SExt8, z16 = i->op == Op::ZExt16, s16 = i->op == Op::SExt16;
        if (!(z8 || s8 || z16 || s16)) continue;
        if (uses[l->id] != 1 || l->ty != Ty::I32 || i->ty != Ty::I32
            || l->mem != ((z8 || s8) ? Ty::I8 : Ty::I16)) continue;
        l->mem_signed = s8 || s16;
        touch(l);
        rep.set(i, l);
        kill(i);
        folded[c] = changed = true;
    }
    if (changed && cross) {
        rep.to.resize(max(rep.to.size(), usize(f.next_id)), nullptr);
        bool any = false;
        Block* last = nullptr;
        for (usize c = 0; c < cands.size(); ++c)
            if (Block* b = cands[c]->block; folded[c] && b != last) {
                last = b;
                b->erase_if([](const Inst* x) { return x->dead; });
                for (Inst* x : b->insts) Replacer::resolve_all(f, rep.to.data(), x, any);
            }
        for (Inst* x : f.cross_users) Replacer::resolve_all(f, rep.to.data(), x, any);
    } else if (changed) {
        rep.apply(f, true);
    }
    bool candidates = false;
    for (usize c = 0; c < cands.size() && !candidates; ++c)
        if (const Inst* i = cands[c]; !folded[c] && i->op == Op::SExt && i->ty == Ty::I64
            && i->ops[0]->op == Op::Load && i->ops[0]->ty == Ty::I32 && uses[i->ops[0]->id] > 1
            && sext_loadable(i->ops[0]))
            candidates = true;
    if (candidates) {
        usize n = usize(f.next_id);
        Vec<u8> bad(n, 0);
        Vec<u32> sext(n, 0);
        for (Inst* i : insts_of(f))
            for (usize k = 0; k < i->ops.size(); ++k) {
                Inst* l = i->ops[k];
                if (l->op != Op::Load || l->ty != Ty::I32 || !sext_loadable(l)) continue;
                if (i->op == Op::SExt && i->ty == Ty::I64) ++sext[l->id];
                else if (!((is_int_compare(i->op) && i->ops.size() == 2 && i->ops[0] != i->ops[1])
                           || (i->op == Op::Store && k == 1 && i->ops[0] != l)))
                    bad[l->id] = 1;
            }
        Vec<Inst*> wide(n, nullptr);
        bool any = false;
        for (Block* b : f.blocks)
            for (usize k = 0; k < b->insts.size(); ++k) {
                Inst* l = b->insts[k];
                if (l->op != Op::Load || l->ty != Ty::I32 || !sext_loadable(l) || !sext[l->id] || bad[l->id]) continue;
                Inst* w = wide[l->id] = IRBuilder(f).at_index(b, k + 1).make(Op::Trunc, Ty::I32, {l});
                if (l->crossing) w->crossing = true, f.cross_users.push_back(w);
                l->mem_signed = true;
                set_ty(l, Ty::I64);
                any = true;
                ++k;
            }
        if (any) {
            for (Inst* i : insts_of(f)) {
                if (i->op == Op::Trunc && i->ops[0]->id < i32(n) && wide[i->ops[0]->id] == i)
                    continue;
                for (usize k = 0; k < i->ops.size(); ++k) {
                    Inst* o = i->ops[k];
                    if (usize(o->id) >= n || !wide[o->id]) continue;
                    if (i->op == Op::SExt) {
                        set_opcode(i, Op::Copy);
                        continue;
                    }
                    set_operand(i, k, wide[o->id]);
                }
            }
            Replacer r2(f);
            for (Inst* i : insts_of(f))
                if (i->op == Op::Copy && i->ops.size() == 1 && i->ops[0]->op == Op::Load && wide[i->ops[0]->id]) {
                    r2.set(i, i->ops[0]);
                    kill(i);
                }
            r2.apply(f, true);
            changed = true;
        }
    }
    return changed;
}

static bool reads_low_bits(const Inst* u, const Inst* v, int w) {
    switch (u->op) {
        case Op::And:
            for (usize k = 0; k < 2; ++k)
                if (u->ops[k] != v && u->ops[k]->is_const() && u->ops[k]->imm >= 0 && u->ops[k]->imm < (i64{1} << w))
                    return true;
            return false;
        case Op::ZExt8: return true;
        case Op::ZExt16: return w >= 16;
        case Op::Store: return u->ops[1] == v && u->ops[0] != v && ty_size(u->mem) * 8 <= usize(w);
        default: return false;
    }
}

bool narrow_low_half_arith(Function& f) {
    usize n = usize(f.next_id);
    Vec<u8> low(n, 0);
    Vec<u32> uses(n, 0), low_uses(n, 0);
    Vec<Inst*> cands, work;
    auto reads_low = [&](const Inst* u, usize j) {
        if (u->op == Op::Trunc) return u->ty == Ty::I32;
        if (u->op == Op::Store) return j == 1 && u->ops[0] != u->ops[1] && ty_size(u->mem) <= 4;
        return narrowable(u) && !(u->op == Op::Shl && j == 1);
    };
    for (Inst* u : insts_of(f)) {
        if (narrowable(u)) low[u->id] = 1, cands.push_back(u);
        for (usize j = 0; j < u->ops.size(); ++j) {
            usize id = usize(u->ops[j]->id);
            ++uses[id];
            low_uses[id] += reads_low(u, j);
        }
    }
    for (Inst* v : cands)
        if (low_uses[v->id] != uses[v->id]) work.push_back(v);
    while (!work.empty()) {
        Inst* v = take_back(work);
        if (!low[v->id]) continue;
        low[v->id] = 0;
        for (usize j = 0; j < v->ops.size(); ++j) {
            usize id = usize(v->ops[j]->id);
            if (!(v->op == Op::Shl && j == 1) && --low_uses[id] != uses[id] && low[id]) work.push_back(v->ops[j]);
        }
    }
    auto free_low = [&](const Inst* o) {
        if (o->op == Op::SExt || o->op == Op::ZExt) return o->ops[0]->ty == Ty::I32;
        return o->op == Op::Load && o->mem == Ty::I32 && o->ty == Ty::I64 && uses[o->id] == 1;
    };
    Vec<u8> worth(n, 0);
    auto worth_of = [&](const Inst* o) { return usize(o->id) < n && worth[o->id]; };
    erase_if(cands, [&](const Inst* v) { return !low[v->id]; });
    bool some = false;
    for (bool again = true; again;) {
        again = false;
        for (Inst* v : cands) {
            usize id = usize(v->id);
            if (worth[id]) continue;
            bool gain = false, ok = true;
            for (const Inst* o : v->ops) {
                gain |= free_low(o) || worth_of(o);
                ok &= o->is_const() || free_low(o) || worth_of(o) || uses[o->id] == 1;
            }
            if (gain && ok) worth[id] = 1, again = some = true;
        }
    }
    if (!some) return false;
    for (bool again = true; again;) {
        again = false;
        for (usize k = cands.size(); k-- > 0;)
            if (Inst* u = cands[k]; !worth_of(u))
                for (Inst* o : u->ops)
                    if (worth_of(o)) worth[o->id] = 0, again = true;
    }
    Vec<Inst*> made(n, nullptr);
    auto after = [&](Inst* v) {
        usize k = v->block->index_of(v);
        auto leads_block = [](const Inst* i) { return i->op == Op::Phi || i->op == Op::Arg || i->op == Op::Alloca; };
        for (++k; k < v->block->insts.size() && leads_block(v->block->insts[k]);) ++k;
        return IRBuilder(f).at_index(v->block, k);
    };
    auto narrow = [&](auto& self, Inst* v) -> Inst* {
        usize id = usize(v->id);
        if (id < n && made[id]) return made[id];
        if (v->is_const()) return IRBuilder(f).entry_const(Ty::I32, v->imm);
        if ((v->op == Op::SExt || v->op == Op::ZExt) && v->ops[0]->ty == Ty::I32) return v->ops[0];
        if (free_low(v)) {
            set_ty(v, Ty::I32);
            return v;
        }
        if (id >= n || !worth[id]) return after(v).make(Op::Trunc, Ty::I32, {v});
        Inst* a = self(self, v->ops[0]);
        Inst* b = v->ops.size() > 1 ? self(self, v->ops[1]) : nullptr;
        Inst* r = after(v).make(v->op, Ty::I32, {a});
        if (b) add_operand(r, b);
        return made[id] = r;
    };
    Vec<Inst*> roots;
    for (Inst* u : insts_of(f))
        if ((u->op == Op::Trunc && worth[u->ops[0]->id])
            || (u->op == Op::Store && worth[u->ops[1]->id]))
            roots.push_back(u);
    Replacer rep(f);
    for (Inst* u : roots) {
        if (u->op == Op::Trunc) {
            rep.set(u, narrow(narrow, u->ops[0]));
            kill(u);
        } else {
            set_operand(u, 1, narrow(narrow, u->ops[1]));
        }
    }
    rep.apply(f, true);
    eliminate_dead_code(f);
    return true;
}

bool zero_extend_unread_signs(Function& f) {
    auto width = [](const Inst* v) {
        if (v->op == Op::Load && v->mem_signed && !v->boolean && (v->ty == Ty::I32 || v->ty == Ty::I64)) {
            if (v->mem == Ty::I8 || v->mem == Ty::I16) return v->mem == Ty::I8 ? 8 : 16;
            if (v->mem == Ty::I32 && v->ty == Ty::I64) return 32;
        }
        if (v->op == Op::SExt && v->ty == Ty::I64 && v->ops[0]->ty == Ty::I32) return 32;
        return 0;
    };
    auto low_only = [&](const Inst* u, const Inst* v, int w) {
        switch (u->op) {
            case Op::Eq:
            case Op::Ne:
                for (const Inst* o : u->ops)
                    if (o != v && !(o->is_const() ? o->imm >= 0 && o->imm < (i64{1} << (w - 1)) : width(o) == w))
                        return false;
                return u->ops[0]->ty == v->ty && u->ops[1]->ty == v->ty;
            case Op::Trunc: return w == 32;
            default: return reads_low_bits(u, v, w);
        }
    };
    bool any = false;
    for (usize bi = 0; bi < f.blocks.size() && !any; ++bi)
        for (const Inst* i : f.blocks[bi]->insts)
            if (i->op == Op::And || i->op == Op::ZExt8 || i->op == Op::ZExt16 || i->op == Op::Trunc
                || i->op == Op::Store)
                for (const Inst* o : i->ops) any |= width(o) && low_only(i, o, width(o));
    if (!any) return false;
    usize n = usize(f.next_id);
    Vec<u32> uses(n, 0), low(n, 0);
    for (Inst* i : insts_of(f))
        for (Inst* o : i->ops)
            if (int w = width(o))
                ++uses[o->id], low[o->id] += low_only(i, o, w);
    auto converted = [&](const Inst* v) {
        usize id = usize(v->id);
        return id < n && low[id] && low[id] == uses[id];
    };
    for (bool again = true; again;) {
        again = false;
        for (Inst* i : insts_of(f))
            if ((i->op == Op::Eq || i->op == Op::Ne) && converted(i->ops[0]) != converted(i->ops[1])
                && !i->ops[0]->is_const() && !i->ops[1]->is_const()) {
                low[i->ops[converted(i->ops[0]) ? 0 : 1]->id] = 0;
                again = true;
            }
    }
    bool changed = false;
    for (Inst* i : insts_of(f)) {
        usize id = usize(i->id);
        if (id >= n || !converted(i)) continue;
        if (i->op == Op::SExt) set_opcode(i, Op::ZExt);
        else i->mem_signed = false, touch(i);
        changed = true;
    }
    if (!changed) return false;
    Replacer rep(f);
    bool drop = false;
    for (Inst* i : insts_of(f)) {
        if (i->ops.empty()) continue;
        Inst* l = i->ops[0];
        if (i->op == Op::And && l->op == Op::ZExt && i->ops[1]->is_const(0xffffffffLL)) {
            rep.set(i, l);
            kill(i);
            drop = true;
            continue;
        }
        if (l->op != Op::Load || l->mem_signed || l->ty != i->ty || (l->mem != Ty::I8 && l->mem != Ty::I16))
            continue;
        i64 m = l->mem == Ty::I8 ? 0xff : 0xffff;
        if ((i->op == Op::And && i->ops[1]->is_const(m))
            || (i->op == (l->mem == Ty::I8 ? Op::ZExt8 : Op::ZExt16))) {
            rep.set(i, l);
            kill(i);
            drop = true;
        }
    }
    if (drop) rep.apply(f, true);
    return true;
}

bool split_chain_sign_loads(Function& f) {
    auto narrow_signed = [](const Inst* l) {
        return l->op == Op::Load && l->mem_signed && (l->mem == Ty::I8 || l->mem == Ty::I16)
            && (l->ty == Ty::I32 || l->ty == Ty::I64) && !l->boolean;
    };
    bool any = false;
    for (usize bi = 0; bi < f.blocks.size() && !any; ++bi)
        for (const Inst* i : f.blocks[bi]->phis())
            for (const Inst* o : i->ops) any |= narrow_signed(o);
    if (!any) return false;
    usize n = usize(f.next_id);
    UseLists uses;
    uses.build(f);
    auto users_of = [&](const Inst* v) { return uses.of(v); };
    struct Low {
        Inst* u;
        Inst* t;
    };
    Vec<Low> lows;
    auto collect = [&](const Inst* v, int w) {
        lows.clear();
        auto [b, e] = users_of(v);
        for (Inst* const* q = b; q != e; ++q) {
            Inst* u = *q;
            if (u == v) continue;
            if (u->op == Op::Trunc) {
                auto [tb, te] = users_of(u);
                for (Inst* const* x = tb; x != te; ++x)
                    if (reads_low_bits(*x, u, w)
                        && none_of(lows, [&](const Low& l) { return l.u == *x; }))
                        lows.push_back({*x, u});
            } else if (reads_low_bits(u, v, w)
                       && none_of(lows, [&](const Low& l) { return l.u == u; })) {
                lows.push_back({u, nullptr});
            }
        }
    };
    auto retarget = [&](Inst* from, Inst* to, Block* at_b, usize at_k) {
        Vec<Pair<Inst*, Inst*>> truncs;
        for (const Low& l : lows) {
            Inst* old = l.t ? l.t : from;
            Inst* now = to;
            if (l.t) {
                now = nullptr;
                for (auto& [a, b] : truncs)
                    if (a == l.t) now = b;
                if (!now) {
                    now = IRBuilder(f).at_index(at_b, at_k).make(Op::Trunc, Ty::I32, {to});
                    truncs.push_back({l.t, now});
                }
            }
            replace_operand(l.u, old, now);
        }
    };
    int budget = 0;
    auto reaches = [&](const Inst* a, auto& self, int depth) -> bool {
        if (any_of(lows, [&](const Low& l) { return l.u == a; })) return true;
        if (depth >= 16 || --budget < 0) return false;
        if (a->op == Op::Load) return (a->mem == Ty::I8 || a->mem == Ty::I16) && self(a->ops[0], self, depth + 1);
#define FTL_REACH(b) \
    (b(Op::SExt8) | b(Op::SExt16) | b(Op::Add) | b(Op::Sub) | b(Op::Shl) | b(Op::Mul) | b(Op::And) | b(Op::Or) \
     | b(Op::ZExt) | b(Op::SExt) | b(Op::Trunc) | b(Op::ZExt8) | b(Op::ZExt16))
        return op_in(a->op, FTL_REACH(op_bit_lo), FTL_REACH(op_bit_hi))
            && any_of(a->ops, [&](const Inst* o) { return self(o, self, depth + 1); });
#undef FTL_REACH
    };
    auto feeds_link = [&](const Inst* v, Ty mem, auto& self, int depth) -> bool {
        if (usize(v->id) >= n) return false;
        auto [b, e] = users_of(v);
        for (Inst* const* q = b; q != e; ++q) {
            const Inst* u = *q;
            if (u->op == Op::Load && u->ops[0] == v && u->mem == mem) return true;
            if (depth < 4 && (u->op == Op::Add || u->op == Op::Shl || u->op == Op::Mul || u->op == Op::ZExt
                              || u->op == Op::SExt || u->op == Op::And || u->op == Op::Or)
                && self(u, mem, self, depth + 1))
                return true;
        }
        return false;
    };
    auto narrow_link = [&](const Inst* x) {
        if (x->op == Op::Trunc) x = x->ops[0];
        if ((x->op == Op::SExt8 || x->op == Op::SExt16) && x->ops[0]->op == Op::Load) x = x->ops[0];
        auto narrow = [](const Inst* l) { return l->op == Op::Load && (l->mem == Ty::I8 || l->mem == Ty::I16); };
        if (narrow(x)) return true;
        return x->op == Op::Phi && any_of(x->ops, [&](const Inst* o) {
                   return narrow(o) || ((o->op == Op::SExt8 || o->op == Op::SExt16) && narrow(o->ops[0]));
               });
    };
    auto link_addr = [&](const Inst* a, auto& self, int depth) -> bool {
        if (depth >= 6) return false;
        if (a->op == Op::And || a->op == Op::ZExt8 || a->op == Op::ZExt16)
            for (const Inst* o : a->ops)
                if (!o->is_const() && narrow_link(o)) return true;
#define FTL_LINK(b) \
    (b(Op::And) | b(Op::ZExt8) | b(Op::ZExt16) | b(Op::Add) | b(Op::Sub) | b(Op::Shl) | b(Op::Mul) | b(Op::Or) \
     | b(Op::ZExt) | b(Op::SExt) | b(Op::Trunc))
        return op_in(a->op, FTL_LINK(op_bit_lo), FTL_LINK(op_bit_hi))
            && any_of(a->ops, [&](const Inst* o) { return self(o, self, depth + 1); });
#undef FTL_LINK
    };
    bool changed = false;
    Vec<Inst*> phis, loads;
    for (Inst* i : insts_of(f)) {
        if (i->op == Op::Phi) phis.push_back(i);
        else if (narrow_signed(i)) loads.push_back(i);
    }
    auto zero_load = [&](Inst* l, Op sx) {
        usize lk = l->block->index_of(l);
        Inst* s = IRBuilder(f).at_index(l->block, lk + 1).make(sx, l->ty, {l});
        l->mem_signed = false;
        touch(l);
        auto [lb, le] = users_of(l);
        for (Inst* const* q = lb; q != le; ++q) {
            for (usize k = 0; k < (*q)->ops.size(); ++k)
                if ((*q)->ops[k] == l) set_operand(*q, k, s);
            if ((*q)->op == Op::SExt && (*q)->ty == Ty::I64 && s->ty == Ty::I32) {
                set_opcode(*q, sx);
                set_operand(*q, 0, l);
            }
        }
        return s;
    };
    for (Inst* l : loads) {
        int w = l->mem == Ty::I8 ? 8 : 16;
        if (!link_addr(l->ops[0], link_addr, 0)) continue;
        collect(l, w);
        if (none_of(lows,
                         [&](const Low& x) { return feeds_link(x.u, l->mem, feeds_link, 0); }))
            continue;
        Inst* s = zero_load(l, w == 8 ? Op::SExt8 : Op::SExt16);
        for (Low& x : lows)
            replace_operand(x.u, s, l);
        usize sk = s->block->index_of(s);
        retarget(l, l, s->block, sk + 1);
        changed = true;
    }
    for (Inst* p : phis) {
        int w = 0;
        for (const Inst* o : p->ops) {
            if ((o->op == Op::SExt8 || o->op == Op::SExt16) && o->ops[0]->op == Op::Load && !o->ops[0]->mem_signed
                && o->ops[0]->mem == (o->op == Op::SExt8 ? Ty::I8 : Ty::I16))
                o = o->ops[0];
            else if (!narrow_signed(o))
                continue;
            if (!w && o->ty == p->ty) w = o->mem == Ty::I8 ? 8 : 16;
        }
        if (!w) continue;
        Ty mem = w == 8 ? Ty::I8 : Ty::I16;
        Op sx = w == 8 ? Op::SExt8 : Op::SExt16, zx = w == 8 ? Op::ZExt8 : Op::ZExt16;
        collect(p, w);
        if (lows.empty()) continue;
        bool chain = false;
        for (const Inst* o : p->ops) {
            if (o->op == sx && o->ops[0]->op == Op::Load && !o->ops[0]->mem_signed && o->ops[0]->mem == mem)
                o = o->ops[0];
            budget = 64;
            chain |= o->op == Op::Load && o->mem == mem && reaches(o->ops[0], reaches, 0);
        }
        if (!chain) continue;
        Block* h = p->block;
        for (Inst* o : p->ops)
            if (narrow_signed(o) && o->mem == mem && o->ty == p->ty && usize(o->id) < n)
                zero_load(o, sx);
        Inst* pz = f.new_inst(Op::Phi, p->ty);
        h->insert_at(0, pz);
        for (usize k = 0; k < p->ops.size(); ++k) {
            Inst* v = p->ops[k];
            Inst* z;
            if (v->op == sx && v->ops[0]->op == Op::Load && !v->ops[0]->mem_signed && v->ops[0]->mem == mem)
                z = v->ops[0];
            else if (v == p) z = pz;
            else if (v->is_const())
                z = IRBuilder(f).before_terminator(h->preds[k]).constant(
                    v->ty, w == 8 ? i64{u8(v->imm)} : i64{u16(v->imm)});
            else z = IRBuilder(f).before_terminator(h->preds[k]).make(zx, v->ty, {v});
            add_operand(pz, z);
        }
        usize hk = h->count_leading(Op::Phi);
        retarget(p, pz, h, hk);
        changed = true;
    }
    if (changed) eliminate_dead_code(f);
    return changed;
}

bool drop_undemanded_extensions(Function& f) {
    auto extends = [](const Inst* o) {
        return o->op == Op::ZExt8 || o->op == Op::ZExt16 || (target_has_neon && (o->op == Op::SExt8 || o->op == Op::SExt16));
    };
    bool any = false;
    for (const Inst* u : insts_of(f))
        if (u->op == Op::Phi || u->op == Op::Shl || u->op == Op::Shr || u->op == Op::Sar || u->op == Op::Xor
            || u->op == Op::Or || u->op == Op::Add || u->op == Op::Sub || u->op == Op::Mul)
            for (const Inst* o : u->ops) any |= extends(o);
    if (!any) return false;
    usize n = usize(f.next_id);
    Vec<u64> dem(n, 0);
    auto full = [](const Inst* v) { return v->ty == Ty::I64 ? ~0ull : v->ty == Ty::I32 ? 0xffffffffull : 0ull; };
    auto below = [](u64 d) { return d ? ~0ull >> std::countl_zero(d) : 0; };
    auto reads = [&](const Inst* u, usize j, u64 d) -> u64 {
        const Inst* o = u->ops[j];
        u64 F = full(o);
        auto shift = [&]() { return u->ops[1]->is_const() && j == 0 ? int(u->ops[1]->imm & (u->ty == Ty::I64 ? 63 : 31)) : -1; };
        switch (u->op) {
            case Op::And:
                if (u->ops[1 - j]->is_const()) return d & u64(u->ops[1 - j]->imm) & F;
                return d & F;
            case Op::Or: case Op::Xor: case Op::Not: case Op::Copy: case Op::Phi: case Op::Trunc: return d & F;
            case Op::Add: case Op::Sub: case Op::Mul: case Op::Neg: return below(d) & F;
            case Op::ZExt8: return d & 0xff;
            case Op::ZExt16: return d & 0xffff;
            case Op::SExt8: return !target_has_neon ? F : d ? 0xff : 0;
            case Op::SExt16: return !target_has_neon ? F : d & ~0xffffull ? 0xffff : d;
            case Op::ZExt: return d & 0xffffffffull;
            case Op::Select: return j == 0 ? F : d & F;
            case Op::Shl: {
                int k = shift();
                return k < 0 ? F : (d >> k) & F;
            }
            case Op::Shr:
            case Op::Sar: {
                int k = shift();
                if (k < 0) return F;
                int w = u->ty == Ty::I64 ? 64 : 32;
                u64 r = (d << k) & F;
                if (u->op == Op::Sar && k && (d >> (w - k)) != 0) r |= u64{1} << (w - 1);
                return r;
            }
            case Op::Store:
                if (j == 1 && (u->mem == Ty::I8 || u->mem == Ty::I16 || u->mem == Ty::I32 || u->mem == Ty::I64))
                    return F & (u->mem == Ty::I64 ? ~0ull : (u64{1} << (8 * ty_size(u->mem))) - 1);
                return F;
            default: return F;
        }
    };
    Vec<u8> done(n, 0);
    Vec<Inst*> work;
    Vec<Pair<Inst*, usize>> cand;
    auto visit = [&](Inst* u, bool first) {
        u64 d = dem[u->id];
        for (usize j = 0; j < u->ops.size(); ++j) {
            Inst* o = u->ops[j];
            usize id = usize(o->id);
            if (id >= n || (o->ty != Ty::I32 && o->ty != Ty::I64)) continue;
            if (first && extends(o)) cand.push_back({u, j});
            u64 r = reads(u, j, d);
            if ((dem[id] | r) == dem[id]) continue;
            dem[id] |= r;
            if (done[id]) work.push_back(o);
        }
    };
    for (usize bi = f.blocks.size(); bi-- > 0;) {
        Block* b = f.blocks[bi];
        for (usize k = b->insts.size(); k-- > 0;) {
            Inst* u = b->insts[k];
            if (usize(u->id) >= n) continue;
            visit(u, true);
            done[u->id] = 1;
        }
    }
    while (!work.empty()) {
        Inst* u = take_back(work);
        visit(u, false);
    }
    bool changed = false;
    for (auto [u, j] : cand) {
        Inst* e = u->ops[j];
        if (!extends(e) || e->ops[0]->ty != e->ty) continue;
        u64 keep = e->op == Op::ZExt8 || e->op == Op::SExt8 ? 0xff : 0xffff;
        if (reads(u, j, dem[u->id]) & ~keep) continue;
        u->nsw = false;
        set_operand(u, j, e->ops[0]);
        changed = true;
    }
    if (changed && target_has_neon)
        for (Inst* i : insts_of(f))
            if (i->nsw && usize(i->id) < n && dem[i->id] <= 0xffff) i->nsw = false, touch(i);
    if (changed) eliminate_dead_code(f);
    return changed;
}

#undef FTL_EXT_OPS

}
