// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "ir/passes.h"

#include "ir/alias.h"
#include "ir/cfg.h"
#include "ir/util.h"

namespace Ftl::IR {

static void call_becomes(Inst* i, Op op, InitList<Inst*> ops) {
    i->callee = nullptr;
    set_form(i, op, ops);
}

static bool same_angle(const Inst* a, const Inst* b) {
    return a == b || (a->op == b->op && a->op == Op::FTrunc && a->ops[0] == b->ops[0]);
}
static bool on_cycle(Block* b);
static bool combine_sincos_f64(Function& f, Block* b, Function* both, Replacer& rep) {
    Vec<Inst*> sins, coss;
    for (Inst* i : b->insts)
        if (i->op == Op::Call && i->callee && i->callee->is_runtime && !i->callee->user_body && i->ops.size() == 1
            && i->ty == Ty::F64) {
            if (i->callee->name == "sin") sins.push_back(i);
            else if (i->callee->name == "cos") coss.push_back(i);
        }
    if (sins.empty() || coss.empty()) return false;
    auto quiet = [](const Inst* k) {
        if (k->op == Op::Store) return k->mem == Ty::F64 || k->mem == Ty::F32;
        return !has_side_effects(k->op) || pure_call(k);
    };
    bool any = false;
    for (Inst* s : sins) {
        Inst* x = s->ops[0];
        if (x->op == Op::FConst || (x->block != b && on_cycle(b))) continue;
        Inst* c = nullptr;
        for (Inst* k : coss)
            if (k->op == Op::Call && k->ops[0] == x) c = k;
        if (!c) continue;
        usize ks = b->index_of(s), kc = b->index_of(c), lo = min(ks, kc), hi = max(ks, kc);
        bool clear = true;
        for (usize k = lo + 1; k < hi && clear; ++k) clear = quiet(b->insts[k]);
        if (!clear) continue;
        Inst* slot = IRBuilder(f).at_index(f.blocks[0], 0).make(Op::Alloca, ptr_ty);
        set_imm(slot, 8);
        slot->set_align(8);
        Inst* r = IRBuilder(f).at_index(b, lo + (b == f.blocks[0])).make(Op::Call, Ty::F64, {x, slot});
        r->callee = both;
        Inst* cv = IRBuilder(f).before(c).load(Ty::F64, Ty::F64, slot);
        call_becomes(s, Op::Copy, {r});
        call_becomes(c, Op::Copy, {cv});
        rep.set(s, r), rep.set(c, cv);
        any = true;
    }
    return any;
}
bool combine_sincos(Function& f, Function* const* both) {
    if (!both[0] && !both[1]) return false;
    bool any = false;
    Replacer rep(f);
    for (Block* b : f.blocks) {
        if (both[1]) any |= combine_sincos_f64(f, b, both[1], rep);
        if (!both[0]) continue;
        Vec<Inst*> sins, coss;
        for (Inst* i : b->insts)
            if (i->op == Op::Call && i->callee && i->callee->is_runtime && !i->callee->user_body
                && i->ops.size() == 1) {
                if (i->callee->name == "sinf") sins.push_back(i);
                else if (i->callee->name == "cosf") coss.push_back(i);
            }
        for (Inst* s : sins) {
            Inst* c = nullptr;
            for (Inst* k : coss)
                if (k->op == Op::Call && same_angle(k->ops[0], s->ops[0])) c = k;
            if (!c) continue;
            usize ks = b->index_of(s), kc = b->index_of(c);
            Inst* x = ks < kc ? s->ops[0] : c->ops[0];
            Inst* r = IRBuilder(f).at_index(b, min(ks, kc)).make(Op::Call, Ty::I64, {x});
            r->callee = both[0];
            Inst* k32 = IRBuilder(f).entry_const(Ty::I64, 32);
            for (Inst* v : {s, c}) {
                IRBuilder vb = IRBuilder(f).before(v);
                Inst* w = v == c ? vb.make(Op::Shr, Ty::I64, {r, k32}) : r;
                Inst* t = vb.make(Op::Trunc, Ty::I32, {w});
                call_becomes(v, Op::Bitcast, {t});
            }
            any = true;
        }
        Vec<Inst*> seen;
        for (Inst* i : b->insts) {
            if (i->op != Op::Call || i->callee != both[0]) continue;
            Inst* first = nullptr;
            for (Inst* p : seen)
                if (same_angle(p->ops[0], i->ops[0])) first = p;
            if (!first) {
                seen.push_back(i);
                continue;
            }
            call_becomes(i, Op::Copy, {first});
            rep.set(i, first);
            any = true;
        }
    }
    rep.apply(f);
    return any;
}

static i64 known_length(const Inst* c) {
    const Inst* n = c->ops[2];
    if (n->op == Op::Const) return n->imm;
    if ((n->op == Op::SExt || n->op == Op::ZExt) && n->ops[0]->op == Op::Const)
        return i32(n->ops[0]->imm);
    const Inst* narrow = n->op == Op::ZExt ? n->ops[0] : nullptr;
    i64 len = -1;
    entry_decides(c->block, false, [&](const Inst* cond, bool taken) {
        if (!((cond->op == Op::Eq && taken) || (cond->op == Op::Ne && !taken)) || cond->ops.size() != 2) return -1;
        const Inst *x = cond->ops[0], *k = cond->ops[1];
        if (x->op == Op::Const) swap(x, k);
        bool same = x == n || (narrow && x == narrow)
            || (narrow && x->op == Op::ZExt && x->ops[0] == narrow && x->ty == n->ty);
        if (k->op != Op::Const || !same) return -1;
        len = x == narrow && x->ty == Ty::I32 ? i64(u32(k->imm)) : k->imm;
        return 1;
    });
    return len;
}

static bool literal_word(const Module& m, const Inst* base, i64 off, i64 w, u64& out) {
    auto bo = base_offset(base, false);
    base = bo.base;
    off += bo.off;
    if (base->op != Op::StrAddr || base->imm < 0 || usize(base->imm) >= m.strings.size()) return false;
    const String& t = m.strings[base->imm];
    if (!within(off, w, 0, i64(t.size()) + 1)) return false;
    out = 0;
    for (i64 k = w; k-- > 0;) {
        usize at = usize(off + k);
        out = out << 8 | (at < t.size() ? u8(t[at]) : 0);
    }
    return true;
}

static bool lower_small_memcmp(const Module& m, Function& f, Vec<Inst*>& cand) {
    erase_if(cand, [&](const Inst* i) {
        i64 len = i->ty == Ty::I32 ? known_length(i) : -1;
#if FTLC_CUDA
        return len < 1 || len > (m.optimize_size || !machine.tuned_for_cpus ? 16 : 64);
#else
        return len < 1 || len > (m.optimize_size ? 16 : 64);
#endif
    });
    if (cand.empty()) return false;
    UnorderedSet<const Inst*> bad;
    for (const Inst* c : cand) bad.insert(c);
    UnorderedSet<const Inst*> other;
    for (Inst* u : insts_of(f))
        for (usize j = 0; j < u->ops.size(); ++j) {
            const Inst* o = u->ops[j];
            if (o->op != Op::Call || !bad.contains(o)) continue;
            const Inst* z = u->ops.size() == 2 ? u->ops[1 - j] : nullptr;
            if ((u->op != Op::Eq && u->op != Op::Ne) || !z || z->op != Op::Const || z->imm != 0) other.insert(o);
        }
    bool any = false;
    for (Inst* c : cand) {
        if (other.contains(c)) continue;
        Block* b = c->block;
        usize at = b->index_of(c);
        i64 len = known_length(c), w = word_width(len);
#if FTLC_CUDA
        auto aligned = [&](const Inst* p) {
            u64 word;
            auto [base, off] = base_offset(p);
            i64 align = base->op != Op::Alloca ? 1 : base->imm >= 8 ? 8 : base->imm >= 4 ? 4 : 1;
            return literal_word(m, p, 0, w, word) || (w <= align && off % w == 0 && len % w == 0);
        };
        if (!machine.any_alignment && !(aligned(c->ops[0]) && aligned(c->ops[1]))) continue;
#endif
        Ty ty = w == 8 ? Ty::I64 : Ty::I32;
        Vec<Inst*> seq;
        auto sb = IRBuilder(f).collect(b, seq);
        auto word = [&](Inst* base, i64 off) {
            u64 lit;
            if (literal_word(m, base, off, w, lit))
                return sb.constant(ty, i64(lit));
            return sb.load(ty, int_ty_of_width(w), sb.offset(base, off));
        };
        Inst* acc = nullptr;
        for (i64 k = 0; k < len; k += w) {
            i64 off = min(k, len - w);
            Inst* x = sb.make(Op::Xor, ty, {word(c->ops[0], off), word(c->ops[1], off)});
            acc = acc ? sb.make(Op::Or, ty, {acc, x}) : x;
        }
        if (w == 1) acc = sb.make(Op::And, ty, {acc, sb.constant(ty, 0xff)});
        Inst* zero = sb.constant(ty, 0);
        b->insert_range(at, seq.begin(), seq.end());
        call_becomes(c, Op::Ne, {acc, zero});
        any = true;
    }
    return any;
}

static bool const_float(const Inst* v, f64& out) {
    if (v->op == Op::FTrunc && v->ops.size() == 1) v = v->ops[0];
    if (v->op != Op::FConst) return false;
    out = v->fimm;
    return true;
}

static bool const_float_tree(const Inst* v, f64& out, int depth = 0) {
    if (v->op == Op::FConst) return out = v->fimm, true;
    if (v->op == Op::SIToF && v->ops[0]->is_const()) {
        i64 k = v->ops[0]->ty == Ty::I32 ? i64(i32(v->ops[0]->imm)) : v->ops[0]->imm;
        return out = v->ty == Ty::F32 ? f64(f32(k)) : f64(k), true;
    }
    auto is_fp = [](Ty t) { return t == Ty::F64 || t == Ty::F32; };
    f64 x = 0, y = 0;
    if (depth == 4 || v->ops.empty() || v->ops.size() > 2 || !is_fp(v->ty) || !is_fp(v->ops[0]->ty)
        || !const_float_tree(v->ops[0], x, depth + 1)
        || (v->ops.size() == 2 && (!is_fp(v->ops[1]->ty) || !const_float_tree(v->ops[1], y, depth + 1))))
        return false;
    switch (v->op) {
        case Op::FAdd: out = x + y; break;
        case Op::FSub: out = x - y; break;
        case Op::FMul: out = x * y; break;
        case Op::FDiv: out = x / y; break;
        case Op::FNeg: out = -x; break;
        case Op::FExt: out = x; break;
        case Op::FTrunc:
        case Op::FRound32: out = f64(f32(x)); break;
        default: return false;
    }
    if (v->ty == Ty::F32) out = f64(f32(out));
    return std::isfinite(out);
}

static bool fold_float_math_call(Inst* i) {
    usize n = i->ops.size();
    f64 x = 0, y = 0;
    if (n < 1 || n > 2 || rounding_math || i->callee->user_body || i->ops[0]->ty != Ty::F32
        || !const_float_tree(i->ops[0], x))
        return false;
    if (n == 2 && (i->ops[1]->ty != Ty::F32 || !const_float_tree(i->ops[1], y))) return false;
    const String& name = i->callee->name;
    if (name.size() < 4 || name.back() != 'f') return false;
    struct Fn {
        StringView name;
        f64 (*eval)(f64, f64);
        bool binary, may_vanish, arm;
    };
#define FTL_FN1(fn, vanish, arm) {#fn "f", [](f64 v, f64) { return std::fn(v); }, false, vanish, arm}
#define FTL_FN2(fn, arm) {#fn "f", [](f64 v, f64 w) { return std::fn(v, w); }, true, true, arm}
    static constexpr Fn table[] = {
        FTL_FN1(sin, true, false),   FTL_FN1(cos, true, false),   FTL_FN1(tan, true, false),
        FTL_FN1(asin, true, false),  FTL_FN1(acos, true, false),  FTL_FN1(atan, true, false),
        FTL_FN1(sinh, true, false),  FTL_FN1(cosh, true, false),  FTL_FN1(tanh, true, false),
        FTL_FN1(exp, false, false),  FTL_FN1(exp2, false, false), FTL_FN1(expm1, true, false),
        FTL_FN1(log10, true, false), FTL_FN1(log1p, true, false), FTL_FN1(cbrt, true, false),
        FTL_FN1(log, true, true),    FTL_FN1(log2, true, true),   FTL_FN2(pow, true),
        FTL_FN2(atan2, false),       FTL_FN2(hypot, false)};
#undef FTL_FN1
#undef FTL_FN2
    const Fn* fn = nullptr;
    for (const Fn& t : table)
        if (t.binary == (n == 2) && t.name == name) fn = &t;
    if (!fn) return false;
    f64 e = fn->eval(x, y);
    f32 r = f32(e);
    if (!std::isfinite(e) || !std::isfinite(r)) return false;
    if (e == 0 ? !fn->may_vanish : std::fabs(r) < 0x1p-126f) return false;
    if (e != 0) {
        f64 below = f64(r) - f64(std::nextafter(r, -INFINITY)), above = f64(std::nextafter(r, INFINITY)) - f64(r);
        if (std::fabs(e - f64(r)) > (fn->arm ? 0.08 : 0.35) * min(below, above)) return false;
    }
    i->callee = nullptr;
    become_fconst(i, f64(r));
    return true;
}

static i64 literal_length_at(const Module& m, const Inst* a) {
    auto bo = base_offset(a, false);
    const Inst* base = bo.base;
    if (base->op != Op::StrAddr || base->imm < 0 || usize(base->imm) >= m.strings.size()) return -1;
    const String& t = m.strings[base->imm];
    if (bo.off < 0 || u64(bo.off) > t.size()) return -1;
    usize k = usize(bo.off);
    while (k < t.size() && t[k] != 0) ++k;
    return i64(k) - bo.off;
}

constexpr i64 mem_copy_inline_max = 128, mem_move_inline_max = 32, mem_set_inline_max = 64;
constexpr i64 loop_memset_inline = 2048;
static bool on_cycle(Block* b) {
    Vec<Block*> work(b->succs.begin(), b->succs.end());
    UnorderedSet<Block*> seen;
    while (!work.empty()) {
        Block* x = take_back(work);
        if (x == b) return true;
        if (!seen.insert(x).second) continue;
        for (Block* s : x->succs) work.push_back(s);
    }
    return false;
}
static void splice(Block* b, usize& k, const Vec<Inst*>& seq) {
    b->erase_at(k);
    b->insert_range(k, seq.begin(), seq.end());
    k += seq.size();
    --k;
}

static i64 literal_strcmp_bytes(const Module& m, const Inst* c) {
    bool lit0 = literal_length_at(m, c->ops[0]) >= 0, lit1 = literal_length_at(m, c->ops[1]) >= 0;
    if (!lit0 && !lit1) return 0;
    i64 len = literal_length_at(m, c->ops[lit1 ? 1 : 0]);
    i64 n = len + 1;
    if (c->ops.size() == 3) {
        if (!c->ops[2]->is_const()) return 0;
        n = c->ops[2]->imm;
        if (n < 1 || n > len + 1) return 0;
    }
    return n <= 8 ? n : 0;
}

bool lowers_with_literal(const Module& m, const Inst* c) {
    const Function* g = c->callee;
    if (!g || !g->is_runtime) return false;
    if (c->ty == Ty::I32 && ((c->ops.size() == 2 && g->name == "strcmp") || (c->ops.size() == 3 && g->name == "strncmp")))
        return literal_strcmp_bytes(m, c) > 0;
    if (c->ops.size() == 2 && (g->name == "strcpy" || g->name == "stpcpy")) {
        i64 len = literal_length_at(m, c->ops[1]);
        return len >= 0 && len + 1 <= mem_copy_inline_max;
    }
    return false;
}

static bool no_percent(const Module& m, const Inst* a, i64 len) {
    auto bo = base_offset(a, false);
    const String& t = m.strings[bo.base->imm];
    for (i64 j = 0; j < len; ++j)
        if (t[bo.off + j] == '%') return false;
    return true;
}

static bool lower_literal_strcmp(const Module& m, Function& f, Inst* c) {
    i64 n = literal_strcmp_bytes(m, c);
    if (n == 0) return false;
    bool lit1 = literal_length_at(m, c->ops[1]) >= 0;
    Inst* lit = c->ops[lit1 ? 1 : 0];
    Inst* s = c->ops[lit1 ? 0 : 1];
    auto bo = base_offset(lit, false);
    const String& t = m.strings[bo.base->imm];
    Block* b = c->block;
    usize k = b->index_of(c);
    Block* tail = f.new_block();
    tail->count = b->count;
    tail->set_insts(Vec<Inst*>(b->insts.begin() + k, b->insts.end()));
    for (Inst* i : tail->insts) i->block = tail;
    b->truncate(k);
    tail->succs = b->succs.list();
    for (Block* x : tail->succs) x->preds.replace(b, tail);
    b->succs = BlockList{};
    Vec<Inst*> ds;
    Block* cur = b;
    for (i64 j = 0; j < n; ++j) {
        IRBuilder ib = IRBuilder(f).at_end(cur);
        usize at = usize(bo.off + j);
        Inst* byte = ib.constant(Ty::I32, at < t.size() ? u8(t[at]) : 0);
        Inst* sb = ib.load(Ty::I32, Ty::I8, ib.offset(s, j));
        Inst* d = lit1 ? ib.make(Op::Sub, Ty::I32, {sb, byte}) : ib.make(Op::Sub, Ty::I32, {byte, sb});
        ds.push_back(d);
        if (j + 1 < n) {
            Block* next = f.new_block();
            ib.branch(d, tail, next);
            cur = next;
        } else {
            ib.branch(nullptr, tail);
        }
    }
    c->set_op(Op::Phi);
    c->callee = nullptr;
    set_operands(c, ds.begin(), ds.end());
    return true;
}

static bool lower_zero_tested_string_calls(const Module& m, Function& f, const Vec<Inst*>& cand) {
    UnorderedMap<const Inst*, Vec<Inst*>> users;
    for (const Inst* c : cand) users[c];
    for (Inst* i : insts_of(f))
        for (Inst* o : i->ops)
            if (auto it = o->op == Op::Call ? users.find(o) : users.end(); it != users.end()) it->second.push_back(i);
    bool any = false;
    for (Inst* c : cand) {
        const Vec<Inst*>& us = users[c];
        bool len = c->callee->name == "strlen";
        auto zero_test = [&](const Inst* u) {
            if (u->ops.size() != 2 || u->ops[0] == u->ops[1]) return false;
            const Inst* other = u->ops[0] == c ? u->ops[1] : u->ops[0];
            if (other->op != Op::Const || other->imm != 0) return false;
            return u->op == Op::Eq || u->op == Op::Ne || (len && u->op == Op::Ugt && u->ops[0] == c);
        };
        if (us.empty() || !std::all_of(us.begin(), us.end(), zero_test)) continue;
        IRBuilder ib = IRBuilder(f).before(c);
        Inst* found = nullptr;
        if (len) {
            found = ib.load(Ty::I32, Ty::I8, c->ops[0]);
        } else {
            auto bo = base_offset(c->ops[0], false);
            const String& t = m.strings[bo.base->imm];
            i64 end = c->ops.size() == 3 ? bo.off + c->ops[2]->imm : bo.off + literal_length_at(m, c->ops[0]) + 1;
            if (c->ops.size() == 3 && (c->ops[2]->imm < 1 || end > i64(t.size()) + 1)) continue;
            u64 set[4] = {};
            for (i64 k = bo.off; k < end; ++k) {
                u8 v = usize(k) < t.size() ? u8(t[k]) : 0;
                set[v / 64] |= u64{1} << (v % 64);
            }
            int count = 0, lo = 256, hi = -1;
            for (int v = 0; v < 256; ++v)
                if (set[v / 64] >> (v % 64) & 1) ++count, lo = min(lo, v), hi = max(hi, v);
            if (count > 8 && hi - lo >= 64) continue;
            Inst* x = ib.make(Op::ZExt8, Ty::I32, {c->ops[1]});
            if (count <= 3 || hi - lo >= 64) {
                for (int v = lo; v <= hi; ++v)
                    if (set[v / 64] >> (v % 64) & 1) {
                        Inst* e = ib.cmp(Op::Eq, x, ib.constant(Ty::I32, v));
                        found = found ? ib.make(Op::Or, Ty::I32, {found, e}) : e;
                    }
            } else {
                u64 mask = 0;
                for (int v = lo; v <= hi; ++v)
                    if (set[v / 64] >> (v % 64) & 1) mask |= u64{1} << (v - lo);
                Inst* w = ib.make(Op::Sub, Ty::I32, {x, ib.constant(Ty::I32, lo)});
                Inst* in = ib.cmp(Op::Ult, w, ib.constant(Ty::I32, 64));
                Inst* sh = ib.make(Op::ZExt, Ty::I64, {ib.make(Op::And, Ty::I32, {w, ib.constant(Ty::I32, 63)})});
                Inst* bit = ib.make(Op::Shr, Ty::I64, {ib.constant(Ty::I64, i64(mask)), sh});
                bit = ib.make(Op::Trunc, Ty::I32, {ib.make(Op::And, Ty::I64, {bit, ib.constant(Ty::I64, 1)})});
                found = ib.make(Op::And, Ty::I32, {in, bit});
            }
        }
        Inst* z = ib.constant(Ty::I32, 0);
        for (Inst* u : us) {
            if (u->op == Op::Ugt) u->op = Op::Ne;
            set_operands(u, {found, z});
        }
        become_const(c, 0);
        any = true;
    }
    return any;
}

static int lower_bit_builtin(const Module& m, Function& f, Block* b, usize& k, Inst* i) {
    const String& n = i->callee->name;
    if (i->ops.size() == 2 && i->ty == Ty::I64 && (n == "__builtin_ftl_mulhi_u64" || n == "__builtin_ftl_mulhi_s64")) {
        call_becomes(i, n == "__builtin_ftl_mulhi_u64" ? Op::MulHU : Op::MulHS, {i->ops[0], i->ops[1]});
        return 1;
    }
    if (i->ops.size() == 2 && (n == "__builtin_ftl_fminnum" || n == "__builtin_ftl_fmaxnum")) {
        call_becomes(i, n == "__builtin_ftl_fminnum" ? Op::FMinNum : Op::FMaxNum, {i->ops[0], i->ops[1]});
        return 1;
    }
    if (i->ops.empty() && (n == "__builtin_ftl_avx2" || n == "__builtin_ftl_gfni")) {
        if (!(isa_of(m.isa, f) & (n[14] == 'a' ? Avx2 : Gfni))) return -1;
        become_const(i, 1);
        return 1;
    }
    bool pop = (isa_of(m.isa, f) & Popcnt) && !f.no_popcnt && n.starts_with("__builtin_popcount");
    if (i->ops.size() == 1 && i->ty == Ty::I32
        && (pop || (n.size() > 13 && (n.starts_with("__builtin_ctz") || n.starts_with("__builtin_clz"))))) {
        StringView suf = StringView(n).substr(pop ? 18 : 13);
        Op op = pop ? Op::Popcnt : n[11] == 't' ? Op::Ctz : Op::Clz;
        Inst* x = i->ops[0];
        if ((suf == "ll" || suf == "l") && x->ty == Ty::I64) {
            Inst* c = IRBuilder(f).at(b, k).make(op, Ty::I64, {x});
            call_becomes(i, Op::Trunc, {c});
            return 1;
        }
        if (suf.empty() && x->ty == Ty::I32) {
            call_becomes(i, op, {x});
            return 1;
        }
        return -1;
    }
    return 0;
}
bool lower_bit_builtins(const Module& m, Function& f) {
    bool any = false;
    for (Block* b : f.blocks)
        for (usize k = 0; k < b->insts.size(); ++k)
            if (Inst* i = b->insts[k]; i->op == Op::Call && i->callee && i->callee->is_runtime)
                any |= lower_bit_builtin(m, f, b, k, i) > 0;
    return any;
}

static bool lower_mem_call(Function& f, Block* b, usize& k, Inst* i, Replacer& rep, bool loops) {
    const String& n = i->callee->name;
    if (i->ops.size() != 3 || i->callee->params.size() != 3 || !i->ops[2]->is_const() || i->callee->user_body)
        return false;
    i64 len = i->ops[2]->imm;
#if FTLC_CUDA
    if (n == "memcpy" && len >= 0
        && (len <= mem_copy_inline_max || splits_on_device(i->ops[0], len) || splits_on_device(i->ops[1], len))) {
#else
    if (n == "memcpy" && len >= 0 && len <= mem_copy_inline_max) {
#endif
        Inst* d = i->ops[0];
        if (i->ty != Ty::None) rep.set(i, d);
        if (len == 0) {
            b->erase_at(k);
            --k;
        } else {
            call_becomes(i, Op::MemCopy, {d, i->ops[1]});
            set_ty(i, Ty::None), set_imm(i, len);
        }
        return true;
    }
    if (n == "memmove" && len >= 0 && len <= mem_move_inline_max) {
        Inst* d = i->ops[0];
        Inst* s = i->ops[1];
        if (i->ty != Ty::None) rep.set(i, d);
        Vec<Inst*> seq;
        Vec<Pair<i64, Inst*>> loads;
        auto sb = IRBuilder(f).collect(b, seq);
        for (i64 off = 0; off < len;) {
            i64 w = word_width(len - off);
#if FTLC_CUDA
            if (!machine.any_alignment) w = std::min(device_width(s, off, w), device_width(d, off, w));
#endif
            loads.push_back({off, sb.load(w == 8 ? Ty::I64 : Ty::I32, int_ty_of_width(w), sb.offset(s, off))});
            off += w;
        }
        for (auto& [off, l] : loads) sb.store(l->mem, sb.offset(d, off), l);
        splice(b, k, seq);
        return true;
    }
    if (n == "memset" && len >= 0
#if FTLC_CUDA
               && (len <= mem_set_inline_max || splits_on_device(i->ops[0], len)
#else
               && (len <= mem_set_inline_max
#endif
                   || (loops && len <= loop_memset_inline && i->ops[1]->is_const() && on_cycle(b)))) {
        Inst* d = i->ops[0];
        Inst* c = i->ops[1];
        if (i->ty != Ty::None) rep.set(i, d);
        Vec<Inst*> seq;
        auto sb = IRBuilder(f).collect(b, seq);
        Inst* byte = nullptr;
        Inst* word = nullptr;
        if (len > 0) {
            if (c->is_const()) {
                u64 bv = u8(c->imm);
                byte = sb.constant(Ty::I32, i64(bv));
                word = len >= 4 ? sb.constant(Ty::I64, i64(bv * 0x0101010101010101ULL)) : nullptr;
            } else {
                Inst* z = sb.make(Op::ZExt8, Ty::I32, {c});
                byte = z;
                if (len >= 4)
                    word = sb.make(
                        Op::Mul, Ty::I64,
                        {sb.make(Op::ZExt, Ty::I64, {z}), sb.constant(Ty::I64, 0x0101010101010101LL)}
                    );
            }
        }
        for (i64 off = 0; off < len;) {
#if FTLC_CUDA
            i64 w = device_width(d, off, word_width(len - off));
#else
            i64 w = word_width(len - off);
#endif
            Inst* a = sb.offset(d, off);
            Inst* v = w >= 4 ? word : byte;
            if (w == 2) v = sb.make(Op::Mul, Ty::I32, {byte, sb.constant(Ty::I32, 0x0101)});
            if (w == 4) v = sb.make(Op::Trunc, Ty::I32, {word});
            sb.store(int_ty_of_width(w), a, v);
            off += w;
        }
        splice(b, k, seq);
        return true;
    }
    return false;
}

static bool fold_pow(Function& f, Block* b, usize k, Inst* i, Replacer& rep) {
    const String& n = i->callee->name;
    f64 e = 0;
    if (i->ops.size() != 2 || (n != "pow" && n != "powf" && !n.starts_with("pow<"))
        || (i->ty != Ty::F64 && i->ty != Ty::F32))
        return false;
    Inst* x = i->ops[0];
    Inst* y = i->ops[1];
    if (y->is_const() && (y->ty == Ty::I32 || y->ty == Ty::I64)) {
        StringView t = StringView(n).substr(n.rfind(',') + 1);
        bool sgn = t == "int>" || t == "long>" || t == "long long>" || t == "short>" || t == "signed char>";
        e = y->imm < 0 && !sgn ? 3 : f64(y->imm);
    } else if (!const_float(y, e)) {
        return false;
    }
    if ((e != 2 && e != -1 && e != 1 && e != 0) || (x->ty != i->ty && !(x->ty == Ty::F32 && i->ty == Ty::F64)))
        return false;
    if (x->ty != i->ty) x = IRBuilder(f).at(b, k).make(Op::FExt, Ty::F64, {x});
    i->callee = nullptr;
    if (e == 0) {
        become_fconst(i, 1.0);
    } else if (e == 1) {
        i->op = Op::Copy;
        set_operands(i, {x});
        rep.set(i, x);
    } else if (e == 2) {
        i->op = Op::FMul;
        set_operands(i, {x, x});
    } else {
        Inst* one = IRBuilder(f).at(b, k).make(Op::FConst, i->ty);
        one->fimm = 1.0;
        i->op = Op::FDiv;
        set_operands(i, {one, x});
    }
    return true;
}

bool lower_mem_builtins(Function& f) {
    bool any = false;
    Replacer rep(f);
    for (Block* b : f.blocks)
        for (usize k = 0; k < b->insts.size(); ++k)
            if (Inst* i = b->insts[k]; i->op == Op::Call && i->callee && i->callee->is_runtime)
                any |= fold_pow(f, b, k, i, rep) || lower_mem_call(f, b, k, i, rep, false);
    if (any) rep.apply(f);
    return any;
}

bool lower_builtin_calls(const Module& m, Function& f) {
    bool any = false;
    Vec<Inst*> memcmps, strcmps, tested;
    Function* fd_write = nullptr;
    Replacer rep(f);
    for (Block* b : f.blocks)
        for (usize k = 0;; ++k) {
            {
                Inst* const* v = b->insts.data();
                usize n = b->insts.size();
                while (k < n && v[k]->op != Op::Call) ++k;
                if (k >= n) break;
            }
            Inst* i = b->insts[k];
            if (!i->callee || !i->callee->is_runtime) continue;
            const String& n = i->callee->name;
            if (i->ops.size() == 3 && n == "memcmp") {
                memcmps.push_back(i);
                continue;
            }
            if (i->ty == Ty::I32 && ((i->ops.size() == 2 && n == "strcmp")
                                                             || (i->ops.size() == 3 && n == "strncmp"))) {
                strcmps.push_back(i);
                continue;
            }
            if (arch_info.arch == Arch::A64 && i->ty == Ty::I64 && i->ops.size() == 1 && n == "strlen")
                if (i64 len = literal_length_at(m, i->ops[0]); len >= 0) {
                    become_const(i, len);
                    any = true;
                    continue;
                }
            if (i->ty == Ty::I64
                && ((i->ops.size() == 1 && n == "strlen")
                    || (i->ops.size() == 2 && n == "strchr" && literal_length_at(m, i->ops[0]) >= 0)
                    || (i->ops.size() == 3 && n == "memchr" && i->ops[2]->is_const()
                        && literal_length_at(m, i->ops[0]) >= 0))) {
                tested.push_back(i);
                continue;
            }
            if (int r = lower_bit_builtin(m, f, b, k, i); r) {
                any |= r > 0;
                continue;
            }
            if (i->ty == Ty::F32 && fold_float_math_call(i)) {
                any = true;
                continue;
            }
            if (fma_of(m.isa, f) && target_ops().fma && i->ops.size() == 3
                && (i->ty == Ty::F64 ? n == "fma" || n == "__builtin_fma" || n == "fmal"
                                      : i->ty == Ty::F32 && (n == "fmaf" || n == "__builtin_fmaf"))) {
                call_becomes(i, Op::FFma, {i->ops[0], i->ops[1], i->ops[2]});
                any = true;
                continue;
            }
            if (i->ty == Ty::F64
                && ((i->ops.size() == 1 && n == "exp2") || (i->ops.size() == 2 && n == "pow"))) {
                f64 base = 0;
                Inst* e = i->ops.back();
                if ((n == "exp2" || (const_float(i->ops[0], base) && base == 2)) && e->op == Op::SIToF
                    && e->ops[0]->ty == Ty::I32) {
                    Inst* x = e->ops[0];
                    IRBuilder ib = IRBuilder(f).at(b, k);
                    auto k32 = [&](i64 v) { return ib.constant(Ty::I32, v); };
                    auto k64 = [&](i64 v) { return ib.constant(Ty::I64, v); };
                    Inst* normal = ib.make(Op::Shl, Ty::I64,
                                           {ib.make(Op::SExt, Ty::I64, {ib.make(Op::Add, Ty::I32, {x, k32(1023)})}),
                                            k64(52)});
                    Inst* sh = ib.make(Op::And, Ty::I32, {ib.make(Op::Add, Ty::I32, {x, k32(1074)}), k32(63)});
                    Inst* sub = ib.make(Op::Shl, Ty::I64, {k64(1), ib.make(Op::ZExt, Ty::I64, {sh})});
                    Inst* bits = ib.select(ib.cmp(Op::Sge, x, k32(-1074)), sub, k64(0));
                    bits = ib.select(ib.cmp(Op::Sge, x, k32(-1022)), normal, bits);
                    bits = ib.select(ib.cmp(Op::Sgt, x, k32(1023)), k64(0x7ff0000000000000LL), bits);
                    call_becomes(i, Op::Bitcast, {bits});
                    any = true;
                    continue;
                }
            }
            if (i->ops.size() == 2 && n[0] == 'p' && fold_pow(f, b, k, i, rep)) {
                any = true;
                continue;
            }
            if (i->ops.size() == 2 && (n == "strcpy" || n == "stpcpy")) {
                i64 len = literal_length_at(m, i->ops[1]);
                if (len >= 0 && len + 1 <= mem_copy_inline_max) {
                    Inst* d = i->ops[0];
                    if (i->ty != Ty::None) rep.set(i, n == "strcpy" ? d : IRBuilder(f).at(b, k).offset(d, len));
                    call_becomes(i, Op::MemCopy, {d, i->ops[1]});
                    set_ty(i, Ty::None), set_imm(i, len + 1);
                    any = true;
                    continue;
                }
            }
            if (i->ty == Ty::I32 && n == "fprintf" && i->ops.size() == 3) {
                i64 len = literal_length_at(m, i->ops[1]);
                bool plain = len > 0 && no_percent(m, i->ops[1], len);
                if (plain && !fd_write)
                    for (Function* g : m.funcs)
                        if (g->is_runtime && g->name == "__ftl_fd_write" && g->params.size() == 3) fd_write = g;
                if (plain && fd_write) {
                    IRBuilder ib = IRBuilder(f).at(b, k);
                    Inst* w = ib.make(Op::Call, Ty::I64, {i->ops[0], i->ops[1], ib.constant(Ty::I64, len)});
                    w->callee = fd_write;
                    Inst* ok = ib.cmp(Op::Eq, w, ib.constant(Ty::I64, len));
                    Inst* r = ib.select(ok, ib.constant(Ty::I32, len), ib.constant(Ty::I32, -1));
                    call_becomes(i, Op::Copy, {r});
                    rep.set(i, r);
                    any = true;
                    continue;
                }
            }
            if (i->ty == Ty::I32
                && ((n == "sprintf" && i->ops.size() == 3)
                    || (n == "snprintf" && i->ops.size() == 4 && i->ops[1]->is_const()))) {
                Inst* src = i->ops[n == "sprintf" ? 1 : 2];
                i64 len = literal_length_at(m, src);
                bool plain = len >= 0 && len + 1 <= mem_copy_inline_max && (n == "sprintf" || i->ops[1]->imm > len)
                    && no_percent(m, src, len);
                if (plain) {
                    Inst* d = i->ops[0];
                    rep.set(i, IRBuilder(f).at(b, k).constant(Ty::I32, len));
                    call_becomes(i, Op::MemCopy, {d, src});
                    set_ty(i, Ty::None), set_imm(i, len + 1);
                    any = true;
                    continue;
                }
            }
            if (lower_mem_call(f, b, k, i, rep, true)) any = true;
        }
    if (any) rep.apply(f);
    if (!memcmps.empty() && lower_small_memcmp(m, f, memcmps)) any = true;
    for (usize k = strcmps.size(); k-- > 0;) any |= lower_literal_strcmp(m, f, strcmps[k]);
    if (!tested.empty() && lower_zero_tested_string_calls(m, f, tested)) any = true;
    return any;
}

}
