// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "ir/passes.h"
#include "ir/util.h"

namespace Ftl::IR {

namespace {

bool exact_in_double(const Inst* i) {
    if (i->ty != Ty::I64) return true;
    switch (i->op) {
        case Op::SExt:
        case Op::ZExt: return i->ops[0]->ty != Ty::I64;
        case Op::SExt8:
        case Op::ZExt8:
        case Op::SExt16:
        case Op::ZExt16: return true;
        case Op::Const: return i->imm >= -(i64{1} << 53) && i->imm <= (i64{1} << 53);
        default: return false;
    }
}

bool rounded_arith(Op op) {
#define FTL_ROUNDED(b) (b(Op::FAdd) | b(Op::FSub) | b(Op::FMul) | b(Op::FDiv) | b(Op::FSqrt))
    return op_in(op, FTL_ROUNDED(op_bit_lo), FTL_ROUNDED(op_bit_hi));
#undef FTL_ROUNDED
}

bool exact_const(const Inst* v) {
    if (v->op != Op::FConst && !(v->op == Op::Const && v->ty == Ty::F64)) return false;
    return std::bit_cast<u64>(f64(f32(v->fimm))) == std::bit_cast<u64>(v->fimm);
}

class Narrower {
   public:
    explicit Narrower(Function& f) : f_(f) {}

    bool run() {
        usize n = usize(f_.next_id);
        in_.assign(n, 0);
        bool any_candidate = false;
        bits_leaf_.assign(n, 0);
        for (Inst* i : insts_of(f_))
            if (narrow_float_candidate(i)) {
                in_[i->id] = 1, any_candidate = true;
                if (i->op == Op::Bitcast) mark_bits_leaves(i->ops[0], 0);
            }
        if (!any_candidate) return false;
        uses_.clear();
        uses_.resize(n);
        for (Inst* i : insts_of(f_))
            for (Inst* o : i->ops)
                if (in_[o->id] || rounded_arith(o->op)) uses_[o->id].push_back(i);
        for (bool changed = true; changed;) {
            changed = false;
            for (Inst* i : insts_of(f_))
                if (in_[i->id] && !keep(i)) {
                    in_[i->id] = 0;
                    changed = true;
                }
        }
        Vec<u8> user(n, 0);
        bool any = false;
        for (Inst* v : insts_of(f_))
            if (in_[v->id]) {
                any = true;
                for (Inst* u : uses_[v->id]) user[u->id] = 1;
            }
        if (!any) return false;
        entry_ = f_.blocks[0];
        ext_.assign(n, nullptr);
        Vec<Inst*> all;
        for (Inst* i : insts_of(f_))
            if (in_[i->id] || user[i->id]) all.push_back(i);
        for (Inst* u : all)
            if (!in_[u->id]) fix_user(u);
        for (Inst* v : all)
            if (in_[v->id]) rewrite(v);
        if (!alias_.empty())
            for (Inst* i : insts_of(f_))
                for (usize k = 0; k < i->ops.size(); ++k)
                    while (usize(i->ops[k]->id) < alias_.size() && alias_[i->ops[k]->id])
                        set_operand(i, k, alias_[i->ops[k]->id]);
        return true;
    }

   private:
    Function& f_;
    Vec<u8> in_, bits_leaf_;
    Vec<Vec<Inst*>> uses_;
#if FTLC_CUDA
    Vec<Inst*> ext_, alias_, pending_;
#else
    Vec<Inst*> ext_, alias_;
#endif
    UnorderedMap<u64, Inst*> consts_;
    Block* entry_ = nullptr;
    usize near_ = 0;

    bool member(const Inst* v) const { return usize(v->id) < in_.size() && in_[v->id]; }
    bool floatish(const Inst* v) const { return member(v) || exact_const(v); }

    bool keep(const Inst* i) const {
        switch (i->op) {
            case Op::Bitcast: return sign_bits(i->ops[0]) != Bits::No;
            case Op::FNeg:
            case Op::FRound: return floatish(i->ops[0]);
            case Op::FMin:
            case Op::FMax:
            case Op::FMinNum:
            case Op::FMaxNum: return floatish(i->ops[0]) && floatish(i->ops[1]);
            case Op::Phi: {
                bool var = false;
                for (Inst* o : i->ops) {
                    if (o == i) continue;
                    if (!floatish(o)) return false;
                    var |= member(o);
                }
                if (var) return true;
                [[fallthrough]];
            }
            case Op::Load:
                for (Inst* u : uses_[i->id])
                    if (reads_float(u, i)) return true;
                return false;
            default: return true;
        }
    }
    enum class Bits : u8 { No, Magnitude, SignOnly };
    Bits sign_bits(const Inst* e, int depth = 0) const {
        if (e->ty != Ty::I64 || depth > 4) return Bits::No;
        switch (e->op) {
            case Op::Bitcast: return floatish(e->ops[0]) ? Bits::Magnitude : Bits::No;
            case Op::Const: {
                f64 d = std::bit_cast<f64>(e->imm);
                if (f64(f32(d)) != d) return Bits::No;
                return (e->imm & INT64_MAX) == 0 ? Bits::SignOnly : Bits::Magnitude;
            }
            case Op::And: {
                const Inst* m = sign_mask(e);
                Bits x = m ? sign_bits(e->ops[e->ops[0] == m], depth + 1) : Bits::No;
                return x == Bits::No || m->imm == INT64_MAX ? x : Bits::SignOnly;
            }
            case Op::Or:
            case Op::Xor: {
                Bits a = sign_bits(e->ops[0], depth + 1);
                Bits b = sign_bits(e->ops[1], depth + 1);
                if (a == Bits::No || b == Bits::No || (a == Bits::Magnitude && b == Bits::Magnitude)) return Bits::No;
                return a == Bits::SignOnly ? b : a;
            }
            default: return Bits::No;
        }
    }
    void mark_bits_leaves(const Inst* e, int depth) {
        if (e->ty != Ty::I64 || depth > 4) return;
        if (e->op == Op::Bitcast) bits_leaf_[e->id] = 1;
        if (e->op == Op::And || e->op == Op::Or || e->op == Op::Xor)
            for (const Inst* o : e->ops) mark_bits_leaves(o, depth + 1);
    }
    static const Inst* sign_mask(const Inst* e) {
        for (const Inst* m : e->ops)
            if (m->op == Op::Const && (m->imm == INT64_MAX || m->imm == INT64_MIN)) return m;
        return nullptr;
    }
    Inst* narrow_bits(Inst* e, Inst* before) {
        auto at = [&] { return IRBuilder(f_).before(before); };
        switch (e->op) {
            case Op::Bitcast: {
                Inst* x = e->ops[0];
                x = narrow(x->op == Op::FExt && member(x->ops[0]) ? x->ops[0] : x);
                return at().make(Op::Bitcast, Ty::I32, {x});
            }
            case Op::Const:
                return at().constant(Ty::I32, std::bit_cast<u32>(f32(std::bit_cast<f64>(e->imm))));
            case Op::And: {
                const Inst* m = sign_mask(e);
                Inst* x = narrow_bits(e->ops[e->ops[0] == m], before);
                Inst* m32 = at().constant(Ty::I32, m->imm == INT64_MAX ? INT32_MAX : INT32_MIN);
                return at().make(Op::And, Ty::I32, {x, m32});
            }
            default: {
                Inst* a = narrow_bits(e->ops[0], before);
                Inst* b = narrow_bits(e->ops[1], before);
                return at().make(e->op, Ty::I32, {a, b});
            }
        }
    }

    bool reads_float(const Inst* u, const Inst* v) const {
        if (member(u)) return true;
        if (is_fcompare(u->op)) return floatish(u->ops[0]) && floatish(u->ops[1]);
        if (rounded_arith(u->op))
            return std::ranges::all_of(uses_[u->id], [](const Inst* w) { return w->op == Op::FRound32; })
                && std::ranges::all_of(u->ops, [&](Inst* o) { return floatish(o); });
        switch (u->op) {
            case Op::Store: return u->mem == Ty::F32 && u->ops[1] == v;
            case Op::FToSI:
            case Op::FTrunc: return true;
            case Op::Bitcast: return bits_leaf_[u->id] != 0;
            default: return false;
        }
    }

    Inst* f32_const(Inst* c) {
        u64 bits = std::bit_cast<u64>(c->fimm);
        auto it = consts_.find(bits);
        if (it != consts_.end()) return it->second;
        Inst* k = IRBuilder(f_).at_index(entry_, 0).make(Op::FConst, Ty::F32);
        k->fimm = c->fimm;
        touch(k);
        consts_.emplace(bits, k);
        return k;
    }
    Inst* narrow(Inst* o) { return member(o) ? o : f32_const(o); }

    Inst* ext(Inst* v) {
        if (ext_[v->id]) return ext_[v->id];
        Block* b = v->block;
        Inst* only = nullptr;
        for (Inst* u : uses_[v->id])
            if (!reads_float(u, v) || u->op == Op::Bitcast) only = only || u->op == Op::Phi ? v : u;
        if (only && only != v && only->block->loop_depth == 0 && b->loop_depth > 0)
            return ext_[v->id] = IRBuilder(f_).before(only).make(Op::FExt, Ty::F64, {v});
        IRBuilder at = v->op == Op::Phi ? IRBuilder(f_).after_phis(b)
                                        : IRBuilder(f_).at_index(b, near_ = b->index_near(v, near_) + 1);
        return ext_[v->id] = at.make(Op::FExt, Ty::F64, {v});
    }

    void fix_user(Inst* u) {
        if (u->op == Op::FTrunc && member(u->ops[0])) {
            alias(u, u->ops[0]);
            return;
        }
        if (is_fcompare(u->op) && floatish(u->ops[0]) && floatish(u->ops[1])
            && (member(u->ops[0]) || member(u->ops[1]))) {
            set_operand(u, 0, narrow(u->ops[0]));
            set_operand(u, 1, narrow(u->ops[1]));
            return;
        }
        if (u->op == Op::Store ? u->mem == Ty::F32 && member(u->ops[1]) : u->op == Op::FToSI && member(u->ops[0])) return;
        map_operands(u, [&](Inst* o) { return member(o) ? ext(o) : o; });
    }

    void alias(Inst* v, Inst* x) {
        if (alias_.size() <= usize(v->id)) alias_.resize(usize(f_.next_id), nullptr);
        alias_[v->id] = x;
        set_opcode(v, Op::Copy);
    }

    void rewrite(Inst* v) {
        set_ty(v, Ty::F32);
        switch (v->op) {
            case Op::Load: return;
            case Op::FExt: alias(v, v->ops[0]); return;
            case Op::Bitcast: set_operand(v, 0, narrow_bits(v->ops[0], v)); return;
            case Op::FNeg:
            case Op::FRound:
            case Op::FMin:
            case Op::FMax:
            case Op::FMinNum:
            case Op::FMaxNum:
            case Op::Phi:
                map_operands(v, [&](Inst* o) { return o != v ? narrow(o) : o; });
                return;
            default: break;
        }
        Inst* x = v->ops[0];
        if (member(x)) {
            alias(v, x);
            return;
        }
        if (rounded_arith(x->op) && x->ty == Ty::F64) {
            bool ok = true;
            for (Inst* o : x->ops) ok &= floatish(o) || (o->op == Op::FExt && member(o->ops[0]));
            if (ok) {
                set_form(v, x->op, {});
                for (Inst* o : x->ops) add_operand(v, o->op == Op::FExt ? o->ops[0] : narrow(o));
                return;
            }
        }
        if (x->op == Op::SIToF && exact_in_double(x->ops[0])) {
            set_form(v, Op::SIToF, {x->ops[0]});
            return;
        }
        if (exact_const(x)) return alias(v, f32_const(x));
        set_opcode(v, Op::FTrunc);
    }
};

}

bool narrow_float_candidate(const Inst* i) {
    if (i->ty != Ty::F64) return false;
#define FTL_FLOATISH(b) \
    (b(Op::FExt) | b(Op::FRound32) | b(Op::FNeg) | b(Op::FMin) | b(Op::FMax) | b(Op::FMinNum) | b(Op::FMaxNum) | b(Op::FRound) | b(Op::Phi))
    if (op_in(i->op, FTL_FLOATISH(op_bit_lo), FTL_FLOATISH(op_bit_hi))) return true;
#undef FTL_FLOATISH
    switch (i->op) {
        case Op::Load: return i->mem == Ty::F32;
        case Op::Bitcast: return i->ops[0]->op == Op::And || i->ops[0]->op == Op::Or || i->ops[0]->op == Op::Xor;
        default: return false;
    }
}

bool float_phi_webs(Function& f) {
    auto bits_of_double = [](const Inst* v) { return v->op == Op::Bitcast && v->ops[0]->ty == Ty::F64; };
    auto arith = [](const Inst* v) {
        return v->op == Op::FAdd || v->op == Op::FSub || v->op == Op::FMul || v->op == Op::FDiv || v->op == Op::FNeg
            || v->op == Op::FSqrt || v->op == Op::FMin || v->op == Op::FMax || v->op == Op::FMinNum || v->op == Op::FMaxNum || v->op == Op::FAbs;
    };
    auto computed = [&](const Inst* v) { return bits_of_double(v) && arith(v->ops[0]); };
    bool any = false;
    for (Block* b : f.blocks)
        for (Inst* i : b->phis())
            any |= i->ty == Ty::I64 && any_of(i->ops, computed);
    if (!any) return false;
    Vec<Inst*> phis;
    for (Block* b : f.blocks)
        for (Inst* i : b->phis())
            if (i->ty == Ty::I64) phis.push_back(i);
    InstMap<i32> web(f, -1);
    Vec<i32> up(phis.size(), -1);
    for (usize k = 0; k < phis.size(); ++k) web[phis[k]] = i32(k);
    auto root = [&](i32 k) {
        while (up[k] >= 0 && up[up[k]] >= 0) k = up[k] = up[up[k]];
        return up[k] >= 0 ? up[k] : k;
    };
    for (Inst* p : phis)
        for (Inst* o : p->ops)
            if (i32 a = root(web[p]), c = web[o] >= 0 ? root(web[o]) : a; a != c) up[a] = c;
    Vec<u8> bad(phis.size(), 0), pays(phis.size(), 0);
    for (Inst* p : phis)
        for (Inst* o : p->ops)
            if (web[o] >= 0) continue;
            else if (bits_of_double(o)) pays[root(web[p])] |= computed(o) ? 1 : 0;
            else if (o->op != Op::Const) bad[root(web[p])] = 1;
    InstMap<i32> cast_of(f, -1);
    for (Inst* i : insts_of(f))
        for (usize k = 0; k < i->ops.size(); ++k) {
            i32 w = web[i->ops[k]];
            if (w < 0 || i->op == Op::Phi) continue;
            if (i->op == Op::Bitcast && i->ty == Ty::F64) cast_of[i] = root(w);
            else if (!(i->op == Op::Store && k == 1 && i->mem == Ty::I64)) bad[root(w)] = 1;
        }
    for (Inst* i : insts_of(f))
        if (arith(i))
            for (Inst* o : i->ops)
                if (i32 r = cast_of[o]; r >= 0) pays[r] |= 2;
    bool changed = false;
    for (Inst* p : phis) {
        if (i32 r = root(web[p]); bad[r] || pays[r] != 3) {
            web[p] = -1;
            continue;
        }
        set_ty(p, Ty::F64);
        for (usize k = 0; k < p->ops.size(); ++k)
            if (Inst* o = p->ops[k]; o->op == Op::Bitcast) {
                set_operand(p, k, o->ops[0]);
            } else if (o->op == Op::Const) {
                Inst* c = f.new_inst(Op::FConst, Ty::F64);
                c->imm = o->imm;
                f.blocks[0]->insert_at(0, c);
                set_operand(p, k, c);
            }
        changed = true;
    }
    if (!changed) return false;
    Replacer rep(f);
    for (Inst* i : insts_of(f))
        if (Inst* v = i->ops.empty() || i->op == Op::Phi ? nullptr : i->ops.back(); v && web[v] >= 0) {
            if (i->op == Op::Bitcast) rep.set(i, v);
            else i->mem = Ty::F64, touch(i);
        }
    rep.apply(f);
    return true;
}

bool narrow_floats(Function& f) {
    if (f.blocks.empty()) return false;
    return Narrower(f).run();
}

}
