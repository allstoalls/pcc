// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "ir/passes.h"

#include "ir/alias.h"
#include "ir/cfg.h"
#include "ir/util.h"
#include "ir/x86_vops.h"

namespace Ftl::IR {

namespace {

constexpr i64 span_max = 64;

struct Piece {
    Inst* st;
    i64 off;
    i64 w;
    u64 bits;
};

bool const_bits(const Inst* s, i64& w, u64& bits) {
    const Inst* v = s->ops[1];
    switch (s->mem) {
    case Ty::I8: w = 1; break;
    case Ty::I16: w = 2; break;
    case Ty::I32: w = 4; break;
    case Ty::I64: w = 8; break;
    case Ty::F32:
        if (v->op != Op::FConst) return false;
        w = 4;
        bits = std::bit_cast<u32>(f32_value(v->fimm));
        return true;
    case Ty::F64:
        if (v->op != Op::FConst || v->ty != Ty::F64) return false;
        w = 8;
        bits = std::bit_cast<u64>(v->fimm);
        return true;
    default: return false;
    }
    if (v->op != Op::Const) return false;
    bits = u64(v->imm);
    return true;
}

}

#if FTLC_CUDA
bool merge_constant_stores(Function& f, bool* fresh_loads, bool narrow_locals) {
#else
bool merge_constant_stores(Function& f, bool* fresh_loads) {
#endif
    bool changed = false;
#if FTLC_CUDA
    UnorderedSet<const Inst*> in_words;
    if (narrow_locals)
        for (const Block* b : f.blocks)
            for (const Inst* i : b->insts)
                if ((i->op == Op::Load || i->op == Op::Store) && ty_size(i->mem) > 2)
                    if (const Inst* a = base_offset(i->ops[0], true, 1).base; a->op == Op::Alloca) in_words.insert(a);
    if (narrow_locals && in_words.empty()) return false;
#endif
    Vec<Piece> group;
    Inst* gbase = nullptr;
    i64 lo = 0, hi = 0;
    struct Ins {
        Inst* anchor;
        Vec<Inst*> insts;
    };
    Vec<Ins> ins;
    u8 val[span_max];
    bool known[span_max];
    auto flush = [&](Block* b) {
        if (group.size() >= 2) {
            std::fill(known, known + (hi - lo), false);
            for (const Piece& p : group)
                for (i64 k = 0; k < p.w; ++k) {
                    val[p.off - lo + k] = u8(p.bits >> (8 * k));
                    known[p.off - lo + k] = true;
                }
            struct Chunk {
                i64 off, w;
                u64 bits;
            };
#if FTLC_CUDA
            i64 modulus = 8, residue = 0;
            if (!machine.any_alignment && !(gbase->op == Op::Alloca && gbase->imm >= 8)) {
                modulus = 1;
                for (const Piece& p : group)
                    if (p.w > modulus) modulus = p.w, residue = (p.w - (p.off % p.w + p.w) % p.w) % p.w;
            }
#endif
            Chunk chunks[span_max];
            usize nc = 0;
            usize cost = 0;
            for (i64 p = 0; p < hi - lo;) {
                if (!known[p]) {
                    ++p;
                    continue;
                }
                i64 end = p;
                while (end < hi - lo && known[end]) ++end;
                while (p < end) {
                    i64 w = word_width(end - p);
#if FTLC_CUDA
                    if (!machine.any_alignment)
                        while (w > modulus || (lo + p + residue) % w) w >>= 1;
#endif
                    u64 bits = 0;
                    for (i64 k = w; k-- > 0;) bits = bits << 8 | val[p + k];
                    cost += w == 8 && i64(bits) != i32(bits) ? 2 : 1;
                    chunks[nc++] = {lo + p, w, bits};
                    p += w;
                }
            }
            if (cost < group.size()) {
                Ins in{group.back().st, {}};
                IRBuilder ib = IRBuilder(f).collect(b, in.insts);
                for (usize c = 0; c < nc; ++c) {
                    const Chunk& ch = chunks[c];
                    Inst* addr = ch.off ? nullptr : gbase;
                    for (const Piece& p : group)
                        if (!addr && p.off == ch.off) addr = p.st->ops[0];
                    if (!addr) addr = ib.offset(gbase, ch.off);
                    Inst* v = ib.constant(ch.w == 8 ? Ty::I64 : Ty::I32, i64(ch.bits));
                    ib.store(int_ty_of_width(ch.w), addr, v)->tbaa = TbaaAny;
                }
                for (const Piece& p : group) kill(p.st);
                ins.push_back(std::move(in));
                changed = true;
            }
        }
        group.clear();
        gbase = nullptr;
    };
    for (Block* b : f.blocks) {
        ins.clear();
        for (Inst* i : b->insts) {
            switch (i->op) {
            case Op::Store: {
                i64 w;
                u64 bits;
                if (i->lifetime || !const_bits(i, w, bits)) {
                    if (gbase) flush(b);
                    continue;
                }
                auto [a, off] = base_offset(i->ops[0], true, 1);
#if FTLC_CUDA
                if (!ends_by(off, w, INT64_MAX) || (narrow_locals && (w > 2 || !in_words.contains(a)))) {
#else
                if (!ends_by(off, w, INT64_MAX)) {
#endif
                    if (gbase) flush(b);
                    continue;
                }
                if (gbase && (a != gbase || u64(max(hi, off + w)) - u64(min(lo, off)) > span_max)) flush(b);
                if (!gbase) gbase = a, lo = off, hi = off + w;
                lo = min(lo, off);
                hi = max(hi, off + w);
                group.push_back({i, off, w, bits});
                continue;
            }
            case Op::Load: {
                if (!gbase || !fresh_loads || *fresh_loads || gbase->op != Op::Alloca || gbase->imm > 64) {
                    if (gbase) flush(b);
                    continue;
                }
                auto [a, off] = base_offset(i->ops[0], false, 1);
                *fresh_loads = a == gbase && off < hi && !ends_by(off, ty_size(i->mem), lo);
                flush(b);
                continue;
            }
            default:
#define FTL_BARRIER(b) \
    (b(Op::Call) | b(Op::Syscall) | b(Op::MemCopy) | b(Op::VMem) | b(Op::VOp) | b(Op::Br) | b(Op::CondBr) | b(Op::Ret))
                if (gbase && op_in(i->op, FTL_BARRIER(op_bit_lo), FTL_BARRIER(op_bit_hi))) flush(b);
#undef FTL_BARRIER
                continue;
            }
        }
        if (gbase) flush(b);
        if (ins.empty()) continue;
        Vec<Inst*> out;
        out.reserve(b->insts.size() + 8 * ins.size());
        usize n = 0;
        for (Inst* i : b->insts) {
            if (n < ins.size() && i == ins[n].anchor) {
                out.insert(out.end(), ins[n].insts.begin(), ins[n].insts.end());
                ++n;
            }
            if (!(i->op == Op::Store && i->dead)) out.push_back(i);
        }
        b->set_insts(std::move(out));
    }
    return changed;
}

constexpr i64 zero_fill_aligned_min = 256;
bool merge_zero_stores(Function& f, bool avx2) {
    bool any = false;
    struct Z {
        Inst* base;
        i64 off;
        Inst* st;
    };
    Vec<Z> run;
    auto split = [](Inst* a, i64& off) -> Inst* {
        off = 0;
        if (a->op == Op::Add && a->ty == Ty::I64 && a->ops[1]->op == Op::Const) off = a->ops[1]->imm, a = a->ops[0];
        return a;
    };
    for (Block* b : f.blocks) {
        const Vec<Inst*>& v = b->insts;
        Inst* zb = nullptr;
        Inst* zb256 = nullptr;
        usize scanned = 0;
        bool call_after_zb = false;
        for (usize k = 0; k < v.size(); ++k) {
            run.clear();
            usize first = k, j = k;
            for (; j < v.size(); ++j) {
                Inst* i = v[j];
                if (i->op == Op::Add || i->op == Op::Const) continue;
                if (i->op != Op::Store || i->lifetime || i->ops[1]->op != Op::Const || i->ops[1]->imm != 0
                    || is_vec_ty(i->mem))
                    break;
                if (i->mem != Ty::I64) continue;
                i64 off;
                Inst* bs = split(i->ops[0], off);
                if (run.empty()) first = j;
                run.push_back({bs, off, i});
            }
            bool reuse = zb && !run.empty() && target_has_x86_vector_ops;
            if (reuse) {
                for (; !call_after_zb && scanned < first; ++scanned) call_after_zb = v[scanned]->op == Op::Call;
                reuse = !call_after_zb;
            }
            if (run.size() < 2 && !reuse) {
                k = j;
                continue;
            }
            stable_sort(run, [](const Z& x, const Z& y) {
                return x.base->id != y.base->id ? x.base->id < y.base->id : x.off < y.off;
            });
            auto pair_at = [&](usize r) { return run[r + 1].base == run[r].base && run[r + 1].off == run[r].off + 8; };
            auto quad_at = [&](usize r) { return r + 3 < run.size() && pair_at(r) && pair_at(r + 1) && pair_at(r + 2); };
            usize quads = 0;
            if (avx2)
                for (usize r = 0; r < run.size(); ++r)
                    if (quad_at(r)) ++quads, r += 3;
            bool use256 = quads >= 4;
            usize pairs = 0;
            for (usize r = 0; r + 1 < run.size(); ++r)
                if (pair_at(r)) ++pairs, ++r;
            if (pairs < 1 && !reuse) {
                k = j;
                continue;
            }
            usize n0 = v.size();
            auto zeros = [&](Ty t) {
                Inst* s = f.new_inst(Op::Splat, t);
                set_operands(s, {run[0].st->ops[1]});
                s->mem = Ty::I64;
                s->block = b;
                return s;
            };
            Inst* z = reuse ? zb : zeros(Ty::V128);
            if (!reuse) zb256 = nullptr;
            Inst* z256 = nullptr;
            Inst* last = v[j - 1];
            Vec<Inst*> aligned;
            for (usize r = 0; r < run.size(); ++r) {
                Inst* s0 = run[r].st;
                if (use256 && quad_at(r)) {
                    if (!(z256 = zb256)) b->insert_at(first, z256 = zb256 = zeros(Ty::V256));
                    usize e = r + 1;
                    while (e < run.size() && pair_at(e - 1)) ++e;
                    i64 len = i64(e - r) * 8 / 32 * 32;
                    if (len >= zero_fill_aligned_min) {
                        auto ib = IRBuilder(f).collect(b, aligned);
                        Inst* a = s0->ops[0];
                        Inst* p = ib.make(Op::And, Ty::I64, {ib.offset(a, 31), ib.constant(Ty::I64, -32)});
                        ib.store(Ty::V256, a, z256);
                        for (i64 o = 0; o + 32 < len; o += 32) ib.store(Ty::V256, ib.offset(p, o), z256);
                        ib.store(Ty::V256, ib.offset(a, len - 32), z256);
                        for (usize q = r; q < r + usize(len / 8); ++q) kill(run[q].st);
                        r += usize(len / 8) - 1;
                        continue;
                    }
                    s0->mem = Ty::V256;
                    s0->tbaa = 0;
                    set_operand(s0, 1, z256);
                    for (usize q = 1; q < 4; ++q) kill(run[r + q].st);
                    r += 3;
                } else if (r + 1 < run.size() && pair_at(r)) {
                    s0->mem = Ty::V128;
                    s0->tbaa = 0;
                    set_operand(s0, 1, z);
                    kill(run[r + 1].st);
                    ++r;
                } else if constexpr (target_has_x86_vector_ops) {
                    s0->mem = Ty::F64;
                    s0->tbaa = 0;
                    set_operand(s0, 1, z);
                }
            }
            if (!aligned.empty()) {
                usize at = first;
                while (v[at] != last) ++at;
                b->insert_range(at + 1, aligned.begin(), aligned.end());
            }
            if (!reuse) {
                b->insert_at(first, z);
                zb = z, scanned = first + 1, call_after_zb = false;
            }
            b->edit_insts([&](Vec<Inst*>& w) {
                auto end = w.begin() + (j + (w.size() - n0));
                auto dead = [](Inst* i) { return i->dead; };
                w.erase(std::remove_if(w.begin() + first, end, dead), end);
            });
            any = true;
            k = first;
        }
    }
    if (any) eliminate_dead_code(f);
    return any;
}

bool merge_narrow_stores(Function& f) {
    struct Pending {
        Inst* store;
        Inst* base;
        i64 off;
        u64 zero;
    };
    bool changed = false;
    Vec<Pending> pend;
    for (Block* b : f.blocks) {
        pend.clear();
        for (usize k = 0; k < b->insts.size(); ++k) {
            Inst* i = b->insts[k];
            if (i->op == Op::Load || (has_side_effects(i->op) && i->op != Op::Store)) {
                pend.clear();
                continue;
            }
            if (i->op != Op::Store) continue;
            auto [base, off] = base_offset(i->ops[0], false, 1);
            if (i->lifetime) {
                pend.clear();
                continue;
            }
            if (!pend.empty() && pend[0].base != base && (base->op != Op::Alloca || pend[0].base->op != Op::Alloca))
                pend.clear();
            i64 w = ty_size(i->mem);
            Pending* hit = nullptr;
            for (usize j = pend.size(); j-- > 0;) {
                Pending& p = pend[j];
                if (p.base != base || off + w <= p.off || p.off + 8 <= off) continue;
                bool part = i->mem == Ty::F32
                    ? i->ops[1]->ty == Ty::F32 || i->ops[1]->ty == Ty::F64
                    : (i->mem == Ty::I32 || i->mem == Ty::I16 || i->mem == Ty::I8)
                        && (i->ops[1]->ty == Ty::I32 || i->ops[1]->is_const());
                if (part && off >= p.off && off + w <= p.off + 8 && !hit) {
                    hit = &p;
                } else {
                    pend.erase(pend.begin() + j);
                    hit = nullptr;
                }
            }
            if (hit) {
                u32 shift = u32(8 * (off - hit->off));
                u64 mask = (w == 4 ? 0xffffffffull : w == 2 ? 0xffffull : 0xffull) << shift;
                Inst* old = hit->store->ops[1];
                Inst* x = i->ops[1];
                Inst* v;
                auto ib = IRBuilder(f).at(b, k);
                auto cst = [&](u64 c) { return ib.constant(Ty::I64, i64(c)); };
                if (i->mem == Ty::F32) {
                    if (x->ty == Ty::F64) x = ib.make(Op::FTrunc, Ty::F32, {x});
                    x = ib.make(Op::Bitcast, Ty::I32, {x});
                }
                if (x->op == Op::Const && old->op == Op::Const) {
                    v = cst((u64(old->imm) & ~mask) | ((u64(x->imm) << shift) & mask));
                } else {
                    if (x->op == Op::Const) {
                        v = cst((u64(x->imm) << shift) & mask);
                    } else {
                        if (w < 4) x = ib.make(w == 1 ? Op::ZExt8 : Op::ZExt16, Ty::I32, {x});
                        v = ib.make(Op::ZExt, Ty::I64, {x});
                        if (shift) v = ib.make(Op::Shl, Ty::I64, {v, cst(shift)});
                    }
                    if (old->op != Op::Const)
                        v = ib.make(
                            Op::Or, Ty::I64, {~hit->zero & mask ? ib.make(Op::And, Ty::I64, {old, cst(~mask)}) : old, v}
                        );
                    else if (u64(old->imm) & ~mask)
                        v = ib.make(Op::Or, Ty::I64, {v, cst(u64(old->imm) & ~mask)});
                }
                i->mem = Ty::I64;
                i->tbaa = TbaaAny;
                set_operands(i, {hit->store->ops[0], v});
                kill(hit->store);
                changed = true;
                hit->store = i;
                hit->zero =
                    (hit->zero & ~mask) | (x->op == Op::Const ? mask & ~(u64(x->imm) << shift) : 0);
            } else if (i->mem == Ty::I64 && i->ops[1]->ty == Ty::I64) {
                if (pend.size() == 4) pend.erase(pend.begin());
                pend.push_back({i, base, off, i->ops[1]->op == Op::Const ? ~u64(i->ops[1]->imm) : 0});
            }
        }
        if (changed)
            b->erase_if([](Inst* i) { return i->op == Op::Store && i->dead; });
    }
    return changed;
}

bool split_combined_stores(Function& f) {
    auto low = [](Inst* v) { return v->op == Op::ZExt && v->ops[0]->ty == Ty::I32 ? v->ops[0] : nullptr; };
    auto high = [&](Inst* v) -> Inst* {
        return v->op == Op::Shl && v->ops[1]->is_const(32) ? low(v->ops[0]) : nullptr;
    };
    struct Cand {
        Inst* store;
        Inst* lo;
        Inst* hi;
    };
    Vec<Cand> cands;
    for (Inst* i : insts_of(f)) {
        if (i->op != Op::Store || i->mem != Ty::I64 || i->lifetime || i->ops[1]->op != Op::Or) continue;
        Inst* a = i->ops[0];
        if (a->op == Op::Add && a->ops[1]->is_const()) a = a->ops[0];
        if (a->op == Op::Alloca) continue;
        Inst* x = i->ops[1]->ops[0];
        Inst* y = i->ops[1]->ops[1];
        if (high(x)) swap(x, y);
        Inst* lo = low(x);
        Inst* hi = high(y);
        bool ok = (lo && hi) || (lo && y->is_const() && !(u64(y->imm) & 0xffffffff))
            || (hi && x->is_const() && !(u64(x->imm) >> 32));
        if (ok) cands.push_back({i, lo, hi});
    }
    if (cands.empty()) return false;
    Vec<u32> nuses;
    count_operand_uses(f, nuses);
    bool changed = false;
    for (const Cand& c : cands) {
        Inst* st = c.store;
        Inst* v = st->ops[1];
        if (nuses[v->id] != 1) continue;
        bool single = true;
        for (Inst* o : v->ops) {
            if (o->is_const()) continue;
            single &= nuses[o->id] == 1;
            if (o->op == Op::Shl) single &= nuses[o->ops[0]->id] == 1;
        }
        if (!single) continue;
        Inst* k = v->ops[0]->is_const() ? v->ops[0] : v->ops[1]->is_const() ? v->ops[1] : nullptr;
        Block* b = st->block;
        usize at = b->index_of(st);
        auto ib = IRBuilder(f).at(b, at);
        Inst* lo = c.lo ? c.lo : ib.constant(Ty::I32, k->imm);
        Inst* hi = c.hi ? c.hi : ib.constant(Ty::I32, i64(u64(k->imm) >> 32));
        Inst* addr = ib.offset(st->ops[0], 4);
        Inst* s2 = ib.at_index(b, at + 1).store(Ty::I32, addr, hi);
        s2->tbaa = st->tbaa;
        st->mem = Ty::I32;
        set_operand(st, 1, lo);
        for (Inst* part : {st, s2}) {
            Inst* v32 = part->ops[1];
            if (v32->op == Op::Bitcast && v32->ops[0]->ty == Ty::F32 && nuses[v32->id] == 1)
                part->mem = Ty::F32, set_operand(part, 1, v32->ops[0]);
        }
        changed = true;
    }
    return changed;
}

bool split_reloaded_copies(Function& f) {
    if (none_of(f.blocks[0]->insts, [](Inst* i) { return i->op == Op::Alloca; })) return false;
    Vec<u32> nuses;
    bool counted = false, changed = false;
    for (Block* b : f.blocks) {
        usize narrow = SIZE_MAX;
        for (usize k = 0; k < b->insts.size(); ++k) {
            Inst* l = b->insts[k];
            if (l->op == Op::Store && ty_size(l->mem) < 8) narrow = k;
            if (l->op != Op::Load || l->mem != Ty::I64 || l->ty != Ty::I64 || narrow == SIZE_MAX || k - narrow > 16)
                continue;
            auto [base, off] = base_offset(l->ops[0], false, 1);
            if (base->op != Op::Alloca || base->block != f.blocks[0]) continue;
            usize s = k + 1;
            while (s < b->insts.size() && s < k + 16 && !(b->insts[s]->op == Op::Store && b->insts[s]->ops[1] == l)) ++s;
            if (s == b->insts.size() || s == k + 16 || b->insts[s]->mem != Ty::I64 || b->insts[s]->ops[0] == l) continue;
            Inst* src[8] = {};
            usize nst = 0;
            for (usize j = k, steps = 0; j-- > 0 && steps < 16; ++steps) {
                Inst* x = b->insts[j];
                if (x->op == Op::Load || !has_side_effects(x->op)) continue;
                if (x->op != Op::Store || x->lifetime) break;
                auto [xb, xo] = base_offset(x->ops[0], false, 1);
                if (xb != base) {
                    if (xb->op != Op::Alloca) break;
                    continue;
                }
                i64 w = ty_size(x->mem);
                if (xo + w <= off || off + 8 <= xo) continue;
                if (w >= 8 || !within(xo, w, off, 8)) break;
                bool fresh = true;
                for (i64 c = xo - off; c < xo - off + w; ++c) fresh &= !src[c];
                if (!fresh) break;
                for (i64 c = xo - off; c < xo - off + w; ++c) src[c] = x;
                ++nst;
            }
            if (!nst) continue;
            if (!counted) count_operand_uses(f, nuses), counted = true;
            if (l->id >= i32(nuses.size()) || nuses[l->id] != 1) continue;
            auto clear = [&](i64 c, i64 w) {
                if ((off + c) % w != 0 || c + w > 8) return false;
                for (i64 d = c; d < c + w; ++d)
                    if (src[d]) return false;
                return true;
            };
            struct Part {
                i64 at, w;
                Inst* v;
                Ty mem;
            } parts[7];
            usize n = 0;
            for (i64 c = 0; c < 8 && n < 7; c += parts[n++].w) {
                i64 w = 4;
                while (!src[c] && w > 1 && !clear(c, w)) w /= 2;
                parts[n] = src[c] ? Part{c, ty_size(src[c]->mem), src[c]->ops[1], src[c]->mem}
                                  : Part{c, w, nullptr, int_ty_of_width(w)};
            }
            if (n > 6) continue;
            Inst* st = b->insts[s];
            usize at = k;
            auto ib = IRBuilder(f).at(b, at);
            for (usize p = 0; p < n; ++p)
                if (!parts[p].v) parts[p].v = ib.load(Ty::I32, parts[p].mem, ib.offset(l->ops[0], parts[p].at));
            s += at - k;
            auto sb = IRBuilder(f).at(b, s);
            for (usize p = 0; p < n; ++p) sb.store(parts[p].mem, sb.offset(st->ops[0], parts[p].at), parts[p].v);
            kill(st);
            k = s;
            changed = true;
            auto once = [&](Inst* a) {
                return a == base || (a->op == Op::Add && a->ops[0] == base && usize(a->id) < nuses.size() && nuses[a->id] == 1);
            };
            if (n <= 2 || n != nst || !once(l->ops[0])) continue;
            usize seen = 1;
            for (Inst* x : b->insts) seen += x->op == Op::Store && !x->dead && once(x->ops[0]);
            if (seen != nuses[base->id]) continue;
            for (Inst* x : b->insts)
                if (x->op == Op::Store && !x->dead && once(x->ops[0])) kill(x);
        }
        if (changed) b->erase_if([](Inst* i) { return i->op == Op::Store && i->dead; });
    }
    return changed;
}

namespace {
struct ByteLeaves {
    Inst* load[8] = {};
    int n = 0;
    Ty ty = Ty::I32;
    bool collect(Inst* v, const Block* b, int depth, i64 base = 0) {
        if (v->op == Op::Or && v->ty == ty && v->ops[1]->is_const() && !v->ops[1]->imm)
            return collect(v->ops[0], b, depth, base);
        if (v->op == Op::Or && v->ty == ty && depth < 8)
            return collect(v->ops[0], b, depth + 1, base) && collect(v->ops[1], b, depth + 1, base);
        if (v->op == Op::Shl && v->ty == ty && v->ops[1]->is_const() && v->ops[0]->op == Op::Or && depth < 8)
            return collect(v->ops[0], b, depth, base + v->ops[1]->imm);
        i64 sh = base;
        if (v->op == Op::Shl && v->ops[1]->is_const()) sh += v->ops[1]->imm, v = v->ops[0];
        if (v->is_const() && !v->imm) return true;
        if (v->op == Op::ZExt && ty == Ty::I64 && v->ops[0]->ty == Ty::I32) v = v->ops[0];
        if (v->op != Op::Load || v->mem != Ty::I8 || v->mem_signed || v->block != b) return false;
        i64 top = ty == Ty::I64 ? 56 : 24;
        if (sh < 0 || sh > top || sh % 8 || load[sh / 8]) return false;
        load[sh / 8] = v;
        ++n;
        return true;
    }
};
}
bool combine_byte_loads(Function& f) {
    bool changed = false;
    Vec<Pair<Inst*, usize>> ors;
    for (Block* b : f.blocks) {
        ors.clear();
        for (usize k = 0; k < b->insts.size(); ++k)
            if (Inst* i = b->insts[k]; i->op == Op::Or && (i->ty == Ty::I32 || i->ty == Ty::I64))
                ors.push_back({i, k});
        for (usize r = ors.size(); r-- > 0;) {
            Inst* i = ors[r].first;
            ByteLeaves lv;
            lv.ty = i->ty;
            if (i->op != Op::Or || !lv.collect(i, b, 0) || (lv.n != 2 && lv.n != 4 && (lv.n != 8 || i->ty != Ty::I64)))
                continue;
            bool all = true;
            for (int j = 0; j < lv.n; ++j) all &= lv.load[j] != nullptr;
            if (!all) continue;
            AddrTerms a0(lv.load[0]->ops[0], 3);
            if (!a0.ok) continue;
            int dir = 0;
            for (int j = 1; j < lv.n; ++j) {
                AddrTerms a(lv.load[j]->ops[0], 3);
                i64 d = a.same_terms(a0) ? a.off - a0.off : 0;
                if (j == 1 && (d == 1 || d == -1)) dir = int(d);
                if (!dir || d != dir * j) dir = 0;
            }
            if (!dir) continue;
            usize k = b->index_near(i, ors[r].second);
            usize first = k, last = 0;
            int seen = 0;
            for (usize j = k; j-- > 0 && seen < lv.n;)
                for (int q = 0; q < lv.n; ++q)
                    if (b->insts[j] == lv.load[q]) first = j, last = max(last, j), ++seen;
            bool clean = seen == lv.n;
            for (usize j = first; j < last && clean; ++j) clean = !has_side_effects(b->insts[j]->op);
            if (!clean) continue;
            Inst* at = b->insts[last];
            Inst* lowest = lv.load[dir > 0 ? 0 : lv.n - 1]->ops[0];
            Ty mem = lv.n == 2 ? Ty::I16 : lv.n == 4 ? Ty::I32 : Ty::I64;
            Inst* w = IRBuilder(f).at_index(b, last).load(i->ty, mem, lowest);
            w->tbaa = at->tbaa;
            ++k;
            i64 width = i->ty == Ty::I64 ? 64 : 32;
            if (dir > 0) {
                i->op = Op::Add;
                set_operands(i, {w, IRBuilder(f).at(b, k).constant(i->ty, 0)});
            } else if (lv.n * 8 == width) {
                i->op = Op::Bswap;
                set_operands(i, {w});
            } else {
                auto ib = IRBuilder(f).at(b, k);
                Inst* sw = ib.make(Op::Bswap, i->ty, {w});
                i->op = Op::Shr;
                set_operands(i, {sw, ib.constant(i->ty, width - 8 * lv.n)});
            }
            changed = true;
        }
    }
    return changed;
}

namespace {
struct StorePiece {
    Inst* store;
    Inst* root;
    i64 off;
    i64 sh;
    i64 bytes;
};
Inst* piece_root(Inst* v, i64 bytes, i64& sh) {
    sh = 0;
    for (int depth = 0; depth < 6; ++depth) {
        i64 width = v->ty == Ty::I64 ? 64 : v->ty == Ty::I32 ? 32 : 0;
        if (!width || sh + 8 * bytes > width) return nullptr;
        if ((v->op == Op::Shr || v->op == Op::Sar) && v->ops[1]->is_const() && v->ops[1]->imm > 0
            && v->ops[1]->imm < width) {
            sh += v->ops[1]->imm;
            v = v->ops[0];
        } else if ((v->op == Op::Trunc && v->ops[0]->ty == Ty::I64) || (v->op == Op::ZExt && v->ops[0]->ty == Ty::I32)
                   || (v->op == Op::ZExt8 && sh + 8 * bytes <= 8)
                   || (v->op == Op::ZExt16 && sh + 8 * bytes <= 16)) {
            v = v->ops[0];
        } else if (v->op == Op::And && v->ops[1]->is_const()) {
            u64 need = (bytes == 8 ? ~0ull : (1ull << (8 * bytes)) - 1) << sh;
            if ((u64(v->ops[1]->imm) & need) != need) return v;
            v = v->ops[0];
        } else {
            return v;
        }
    }
    return v;
}
}

bool combine_byte_stores(Function& f) {
    bool changed = false;
    Vec<StorePiece> run;
    AddrTerms base;
    usize pos = 0;
    auto flush = [&](Block* b) {
        usize n = run.size(), size0 = b->insts.size();
        if (n < 2) return run.clear();
        Vec<usize> ord(n);
        for (usize k = 0; k < n; ++k) ord[k] = k;
        sort(ord, [&](usize a, usize c) { return run[a].off != run[c].off ? run[a].off < run[c].off : a < c; });
        const StorePiece& lo = run[ord[0]];
        i64 total = 0;
        bool le = true, be = true;
        for (usize k = 0; k < n; ++k) {
            const StorePiece& p = run[ord[k]];
            if (p.off != lo.off + total) le = be = false;
            if (p.sh != lo.sh + 8 * total) le = false;
            total += p.bytes;
        }
        const StorePiece& hi = run[ord[n - 1]];
        for (usize k = 0; k < n && be; ++k) {
            const StorePiece& p = run[ord[k]];
            be = p.bytes == 1 && p.sh == hi.sh + 8 * (hi.off - p.off);
        }
        Inst* root = lo.root;
        i64 sh = le ? lo.sh : hi.sh, width = root->ty == Ty::I64 ? 64 : 32;
        if ((le || be) && (total == 2 || total == 4 || total == 8) && sh + 8 * total <= width) {
            Inst* last = run[n - 1].store;
            usize at = b->index_of(last);
            auto ib = IRBuilder(f).at_index(b, at);
            Ty ty = total == 8 ? Ty::I64 : Ty::I32;
            Inst* v = root;
            if (sh) v = ib.make(Op::Shr, root->ty, {v, ib.constant(root->ty, sh)});
            if (v->ty != ty) v = ib.make(Op::Trunc, ty, {v});
            if (!le) {
                v = ib.make(Op::Bswap, ty, {v});
                if (total * 8 < (ty == Ty::I64 ? 64 : 32)) v = ib.make(Op::Shr, ty, {v, ib.constant(ty, 32 - 8 * total)});
            }
            Ty mem = total == 2 ? Ty::I16 : total == 4 ? Ty::I32 : Ty::I64;
            Inst* st = IRBuilder(f).before(last).store(mem, lo.store->ops[0], v);
            st->tbaa = run[0].store->tbaa;
            for (const StorePiece& p : run) {
                if (p.store->tbaa != st->tbaa) st->tbaa = TbaaAny;
                kill(p.store);
            }
            changed = true;
        }
        pos += b->insts.size() - size0;
        run.clear();
    };
    for (Block* b : f.blocks) {
        for (pos = 0; pos < b->insts.size(); ++pos) {
            Inst* i = b->insts[pos];
            if (i->op != Op::Store) {
                if (!run.empty() && (i->op == Op::Load || has_side_effects(i->op))) flush(b);
                continue;
            }
            i64 bytes = i->mem == Ty::I8 ? 1 : i->mem == Ty::I16 ? 2 : i->mem == Ty::I32 ? 4 : 0;
            i64 sh = 0;
            Inst* root = bytes && !i->lifetime ? piece_root(i->ops[1], bytes, sh) : nullptr;
            AddrTerms a;
            if (root) a.add(i->ops[0], 3);
            if (!root || !a.ok) {
                if (!run.empty()) flush(b);
                continue;
            }
            bool fits = run.empty() || (root == run[0].root && a.same_terms(base));
            for (usize q = 0; q < run.size() && fits; ++q) fits = a.off + bytes <= run[q].off || run[q].off + run[q].bytes <= a.off;
            if (!fits) flush(b);
            if (run.empty()) base = a;
            run.push_back({i, root, a.off, sh, bytes});
        }
        flush(b);
        if (changed)
            b->erase_if([](Inst* i) { return i->op == Op::Store && i->dead; });
    }
    return changed;
}

}
