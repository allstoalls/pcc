// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "ir/passes.h"

#include "ir/alias.h"
#include "ir/builder.h"
#include "ir/cfg.h"
#include "ir/util.h"
#include "ir/x86_vops.h"

namespace Ftl::IR {

template <class P>
static void offsets_from_bases(Function& f, Vec<P>& base, Vec<i64>& off) {
    auto candidate = [&](const Inst* i) {
        return i->op == Op::Add && i->ty == Ty::I64 && !base[i->id] && i->ops[1]->is_const();
    };
    auto take = [&](Inst* i) {
        base[i->id] = base[i->ops[0]->id];
        off[i->id] = off[i->ops[0]->id] + i->ops[1]->imm;
    };
    Vec<Inst*> waiting;
    for (Inst* i : insts_of(f)) {
        if (!candidate(i)) continue;
        if (base[i->ops[0]->id]) take(i);
        else if (i->ops[0]->op == Op::Add) waiting.push_back(i);
    }
    for (bool more = !waiting.empty(); more;) {
        more = false;
        usize w = 0;
        for (Inst* i : waiting) {
            if (base[i->ops[0]->id]) {
                take(i);
                more = true;
            } else {
                waiting[w++] = i;
            }
        }
        waiting.resize(w);
    }
}

bool expand_small_mem_copies(Function& f, bool fields_only, bool vectors_only) {
    bool any = false;
    InstMap<u8> vec_local_kind(f);
    bool any_v128 = false, any_wide = false, any_small_copy = false;
    auto local_base = [](const Inst* a) -> const Inst* {
        if (a->op == Op::Alloca) return a;
        if (a->op == Op::Add && a->ops[0]->op == Op::Alloca && a->ops[1]->is_const()) return a->ops[0];
        return nullptr;
    };
    Vec<u8> vec_array;
    bool vec_copies = false;
    auto small_copy = [&](const Inst* m) {
        if (m->op != Op::MemCopy || m->imm <= 0 || (vectors_only && m->align() < 16)) return false;
        if (m->imm <= (m->align() == 64 ? 64 : 32)) return true;
        if (m->imm > split_local_max) return false;
        if (m->align() < 16) return local_base(m->ops[0]) || local_base(m->ops[1]);
        if (vec_array.empty()) return vec_copies = true, false;
        const Inst *d = local_base(m->ops[0]), *s = local_base(m->ops[1]);
        return m->imm % m->align() == 0 && ((d && vec_array[d->id]) || (s && vec_array[s->id]));
    };
    Vec<Block*> copy_blocks;
    for (Inst* i : insts_of(f)) {
        if (i->op != Op::Load && i->op != Op::Store && i->op != Op::MemCopy) continue;
        any_small_copy |= small_copy(i);
        if (i->op == Op::MemCopy && i->imm > 0 && (copy_blocks.empty() || copy_blocks.back() != i->block))
            copy_blocks.push_back(i->block);
        if ((i->op == Op::Load || i->op == Op::Store) && i->mem == Ty::V128 && i->ops[0]->op == Op::Alloca)
            vec_local_kind[i->ops[0]] = 1, any_v128 = true;
        else if ((i->op == Op::Load || i->op == Op::Store) && i->mem == Ty::V256 && i->ops[0]->op == Op::Alloca)
            vec_local_kind[i->ops[0]] = 2, any_wide = true;
        else if ((i->op == Op::Load || i->op == Op::Store) && i->mem == Ty::V512 && i->ops[0]->op == Op::Alloca)
            vec_local_kind[i->ops[0]] = 3, any_wide = true;
        else if (i->op == Op::MemCopy && i->align() == 16 && i->imm == 16)
            for (Inst* o : i->ops)
                if (o->op == Op::Alloca) vec_local_kind[o] = 1, any_v128 = true;
    }
    for (bool more = (any_v128 || any_wide) && !copy_blocks.empty(); more;) {
        more = false;
        for (Block* b : copy_blocks)
            for (const Inst* m : b->insts) {
                if (m->op != Op::MemCopy || (m->imm != 16 && m->imm != 32 && m->imm != 64)
                    || m->ops[0]->op != Op::Alloca || m->ops[1]->op != Op::Alloca)
                    continue;
                u8 vk = m->imm == 16 ? 1 : m->imm == 32 ? 2 : 3;
                u8 &d = vec_local_kind[m->ops[0]], &s = vec_local_kind[m->ops[1]];
                if ((d == vk) != (s == vk) && !(d && s)) d = s = vk, more = true, any_v128 |= vk == 1;
            }
    }
    for (Block* b : f.blocks) {
        if (!target_has_vec128_int || !any_v128) break;
        const Vec<Inst*>& v = b->insts;
        for (usize k = 0; k < v.size(); ++k) {
            auto zero_at = [&](const Inst* st, i64& off) -> Inst* {
                if (st->op != Op::Store || st->lifetime || !st->ops[1]->is_const(0)
                    || (st->mem != Ty::I8 && st->mem != Ty::I16 && st->mem != Ty::I32 && st->mem != Ty::I64))
                    return nullptr;
                Inst* a = st->ops[0];
                off = 0;
                if (a->op == Op::Add && a->ops[1]->is_const()) off = a->ops[1]->imm, a = a->ops[0];
                return a->op == Op::Alloca && vec_local_kind[a] == 1 && within(off, ty_size(st->mem), 0, 16) ? a : nullptr;
            };
            i64 off;
            Inst* a = zero_at(v[k], off);
            if (!a) continue;
            u32 mask = 0;
            usize last = k, j = k;
            for (; j < v.size(); ++j) {
                Inst* x = v[j];
                i64 o;
                if (zero_at(x, o) == a) {
                    mask |= ((1u << ty_size(x->mem)) - 1) << o;
                    last = j;
                    if (mask == 0xFFFF) break;
                } else if (x->op != Op::Add && !x->is_const()) {
                    break;
                }
            }
            if (mask != 0xFFFF) continue;
            Inst* s0 = v[k];
            for (usize t = k + 1; t <= last; ++t) {
                i64 o;
                if (zero_at(v[t], o) == a) kill(v[t]);
            }
            b->erase_if([](const Inst* x) { return x->op == Op::Store && x->dead; });
            Inst* zero = IRBuilder(f).entry_const(Ty::I64, 0);
            Inst* z = f.new_inst(Op::Splat, Ty::V128);
            set_operands(z, {zero});
            z->mem = Ty::I64;
            s0->mem = Ty::V128;
            s0->tbaa = 0;
            set_operands(s0, {a, z});
            k = b->index_of(s0);
            b->insert_at(k, z);
            ++k;
            any = true;
        }
    }
    if (vec_copies) {
        vec_array.resize(usize(f.next_id), 0);
        Vec<const Inst*> copies;
        for (Inst* i : insts_of(f))
            if ((i->op == Op::Load || i->op == Op::Store) && is_ivec_ty(i->mem)) {
                if (const Inst* a = local_base(i->ops[0])) vec_array[a->id] = 1;
            } else if (i->op == Op::MemCopy && i->align() >= 16 && i->imm > 32 && i->imm <= split_local_max) {
                copies.push_back(i);
            }
        for (bool more = true; more;) {
            more = false;
            for (const Inst* m : copies) {
                const Inst *d = local_base(m->ops[0]), *s = local_base(m->ops[1]);
                if (d && s && vec_array[d->id] != vec_array[s->id]) vec_array[d->id] = vec_array[s->id] = 1, more = true;
            }
        }
        if (!any_small_copy) any_small_copy = any_of(copies, small_copy);
    }
    if (!any_small_copy) return any;
    usize nid = usize(f.next_id);
    Vec<const Inst*> base(nid, nullptr);
    Vec<i64> base_off(nid, 0);
    struct Local {
        Vec<Pair<i64, Ty>> fields;
        Vec<Pair<i64, i64>> reads;
    };
    Vec<Local> field_widths;
    Vec<u32> lno(nid, 0);
    for (Inst* i : f.blocks[0]->insts)
        if (i->op == Op::Alloca && i->imm <= split_local_max)
            base[i->id] = i, lno[i->id] = u32(field_widths.size()), field_widths.emplace_back();
    offsets_from_bases(f, base, base_off);
    Vec<u8> escapes(nid, 0);
    Vec<u8> read_all(nid, 0);
    enum : u8 { OnlyFloatAccess = 1, OtherUse = 2 };
    Vec<u8> floats(nid, 0);
    auto float_local_of = [](const Inst* a) -> const Inst* {
        if (a->op == Op::Alloca) return a;
        if (a->op == Op::Add && a->ops[0]->op == Op::Alloca && a->ops[1]->is_const() && a->ops[1]->imm % 4 == 0)
            return a->ops[0];
        return nullptr;
    };
    for (Inst* i : insts_of(f)) {
        Inst* const* iops = i->ops.data();
        bool fuse = i->op != Op::MemCopy && !(i->op == Op::Add && float_local_of(i));
        for (usize k = 0, nk = i->ops.size(); k < nk; ++k) {
            if (fuse)
                if (const Inst* l = float_local_of(iops[k])) {
                    bool fp = k == 0 && (i->op == Op::Load || i->op == Op::Store) && i->mem == Ty::F32;
                    floats[l->id] |= fp ? OnlyFloatAccess : OtherUse;
                }
            const Inst* a = base[iops[k]->id];
            if (!a) continue;
            bool access = (i->op == Op::Load || i->op == Op::Store) && k == 0;
            if (!access && i->op != Op::MemCopy && !(i->op == Op::Add && k == 0 && base[i->id] == a))
                escapes[a->id] = 1;
            if (i->op == Op::MemCopy && k == 1) read_all[a->id] = 1;
            if (!access) continue;
            i64 o = base_off[i->ops[0]->id];
            if (o < 0 || !ty_size(i->mem)) {
                read_all[a->id] |= i->op == Op::Load;
                continue;
            }
            Local& l = field_widths[lno[a->id]];
            if (i->op == Op::Load) l.reads.push_back({o, i64(ty_size(i->mem))});
            if (is_ivec_ty(i->mem)) continue;
            auto& v = l.fields;
            if (none_of(v, [&](const auto& fl) {
                    return fl.first == o && ty_size(fl.second) == ty_size(i->mem);
                }))
                v.push_back({o, i->mem});
        }
    }
    auto field_at = [&](const Inst* a, i64& at) -> const Inst* {
        if (usize(a->id) >= nid || !base[a->id] || escapes[base[a->id]->id]) return nullptr;
        at = base_off[a->id];
        return base[a->id];
    };
    auto field_access = [&](const Inst* p, i64 off, i64 size) -> Ty {
        i64 o = 0;
        const Inst* a = field_at(p, o);
        if (!a) return Ty::None;
        const Local& l = field_widths[lno[a->id]];
        if (l.fields.empty()) return Ty::None;
        Ty t = Ty::None;
        i64 next_field = size;
        for (auto& [fo, ft] : l.fields) {
            if (fo == o + off && ty_size(ft) <= size - off && (t == Ty::None || ty_size(ft) > ty_size(t))) t = ft;
            if (fo > o + off && fo - o < next_field) next_field = fo - o;
        }
        if (t != Ty::None) return t;
        i64 gap = next_field - off;
        return gap >= 8 ? Ty::None : gap >= 4 ? Ty::I32 : gap >= 2 ? Ty::I16 : Ty::I8;
    };
    auto unread = [&](const Inst* p, i64 off, i64 w) {
        i64 o = 0;
        const Inst* a = field_at(p, o);
        if (!a || read_all[a->id]) return false;
        for (auto& [ro, rw] : field_widths[lno[a->id]].reads)
            if (ro < o + off + w && o + off < ro + rw) return false;
        return true;
    };
    for (Block* b : copy_blocks) {
        auto copy = [&](const Inst* m) { return m->op == Op::MemCopy && small_copy(m); };
        if (none_of(b->insts, copy)) continue;
        Vec<Inst*> out;
        out.reserve(b->insts.size());
        for (usize k = 0; k < b->insts.size(); ++k) {
            Inst* m = b->insts[k];
            if (m->op != Op::MemCopy || !small_copy(m)) {
                out.push_back(m);
                continue;
            }
            for (u8 vk = 1; vk <= 3; ++vk)
                if (m->imm == 8 << vk && m->align() < m->imm
                    && (vec_local_kind[m->ops[0]] == vk || vec_local_kind[m->ops[1]] == vk))
                    m->set_align(u64(m->imm));
            Inst* dst = m->ops[0];
            Inst* src = m->ops[1];
            if (m->imm > 64) {
                i64 o;
                auto param = [](const Inst* p) {
                    return p->op == Op::Arg || (p->op == Op::Add && p->ops[0]->op == Op::Arg && p->ops[1]->is_const());
                };
                bool ld = field_at(dst, o), ls = field_at(src, o);
                if (!(ld || ls) || !(ld || param(dst)) || !(ls || param(src))) {
                    out.push_back(m);
                    continue;
                }
            }
            Vec<Inst*> seq;
            Vec<Pair<i64, Inst*>> vals;
            auto sb = IRBuilder(f).collect(b, seq);
            bool vec = target_has_vec128_int && m->align() >= 16 && m->imm % m->align() == 0;
            Ty vt = m->align() == 64 ? Ty::V512 : m->align() == 32 ? Ty::V256 : Ty::V128;
#if FTLC_CUDA
            bool fl = !vec && !(!machine.any_alignment && m->align() < 4) && m->imm % 4 == 0 && m->imm <= 16
#else
            bool fl = !vec && m->imm % 4 == 0 && m->imm <= 16
#endif
                && ((dst->op == Op::Alloca && floats[dst->id] == OnlyFloatAccess)
                   || (src->op == Op::Alloca && floats[src->id] == OnlyFloatAccess));
            struct Word {
                i64 off, w;
                Ty ft;
            };
            SmallVec<Word, 8> words;
            bool known = true;
#if FTLC_CUDA
            auto allowed = [&](const Inst* p, i64 off, i64 w) {
                const Inst* l = local_base(p);
                const bool in_place = l && (off + (p == l ? 0 : p->ops[1]->imm)) % w == 0;
                if (l && l->imm >= 8) return in_place;
                return w <= static_cast<i64>(m->align()) || (in_place && l->imm >= w);
            };
#endif
            for (i64 off = 0; off < m->imm;) {
                i64 w = vec             ? m->align()
                    : fl                ? 4
                    : m->imm - off >= 8 ? 8
                    : m->imm - off >= 4 ? 4
                    : m->imm - off >= 2 ? 2
                                        : 1;
                Ty ft = Ty::None;
                if (!vec && !fl) {
                    ft = field_access(dst, off, m->imm);
                    Ty st = field_access(src, off, m->imm);
                    if (ft == Ty::None || (st != Ty::None && ty_size(st) < ty_size(ft))) ft = st;
                    if (ft != Ty::None) w = ty_size(ft);
#if FTLC_CUDA
                    if (!machine.any_alignment && !(allowed(dst, off, w) && allowed(src, off, w))) {
                        ft = Ty::None;
                        while (w > 1 && !(allowed(dst, off, w) && allowed(src, off, w))) w >>= 1;
                    }
#endif
                    known &= ft != Ty::None;
                }
                words.push_back({off, w, ft});
                off += w;
            }
            if (fields_only && !known) {
                out.push_back(m);
                continue;
            }
            for (auto [off, w, ft] : words) {
                if (unread(dst, off, w)) continue;
                bool fp = ft == Ty::F32 || ft == Ty::F64;
                Ty lt = vec ? vt : fl || fp ? Ty::F64 : w == 8 ? Ty::I64 : Ty::I32;
                vals.push_back(
                    {off,
                     sb.load(
                         lt,
                         vec      ? vt
                             : fl ? Ty::F32
                             : fp ? ft
                                  : int_ty_of_width(w),
                         sb.offset(src, off)
                     )}
                );
            }
            for (auto& [off, l] : vals) l->tbaa = m->tbaa, sb.store(l->mem, sb.offset(dst, off), l)->tbaa = m->tbaa;
            out.insert(out.end(), seq.begin(), seq.end());
            any = true;
        }
        b->set_insts(std::move(out));
    }
    return any;
}

bool split_copy_words(Function& f) {
    usize nid = usize(f.next_id);
    Vec<const Inst*> base(nid, nullptr);
    Vec<i64> off(nid, 0);
    bool any_local = false;
    for (Inst* i : f.blocks[0]->insts)
        if (i->op == Op::Alloca && i->imm <= 64 && i->imm % 4 == 0) base[i->id] = i, any_local = true;
    if (!any_local) return false;
    offsets_from_bases(f, base, off);
    Vec<u32> uses;
    count_operand_uses(f, uses);
    enum : u8 { Unseen, Fits, Refused };
    Vec<u8> state(nid, Unseen);
    auto local_of = [&](const Inst* a) { return usize(a->id) < nid ? base[a->id] : nullptr; };
    auto copy_store = [&](const Inst* st) {
        return st->op == Op::Store && st->mem == Ty::I64 && st->ops[1]->op == Op::Load && st->ops[1]->mem == Ty::I64
            && st->ops[1]->block == st->block && uses[st->ops[1]->id] == 1;
    };
    auto halves = [](const Inst* v, Inst*& lo, Inst*& hi) {
        auto low = [](const Inst* z) { return z->op == Op::ZExt && z->ops[0]->ty == Ty::I32 ? z->ops[0] : nullptr; };
        auto high = [&](const Inst* s) {
            return s->op == Op::Shl && s->ops[1]->is_const(32) ? low(s->ops[0]) : nullptr;
        };
        if (v->op != Op::Or) return false;
        for (int k = 0; k < 2; ++k)
            if ((lo = low(v->ops[k])) && (hi = high(v->ops[1 - k]))) return true;
        return false;
    };
    Vec<u8> words(nid, 0);
    Vec<Inst*> cands;
    for (Inst* i : insts_of(f)) {
        for (usize k = 0; k < i->ops.size(); ++k) {
            const Inst* a = local_of(i->ops[k]);
            if (!a) continue;
            u8& st = state[a->id];
            bool access = (i->op == Op::Load || i->op == Op::Store) && k == 0;
            bool addr = i->op == Op::Add && k == 0 && local_of(i) == a;
            if (addr) continue;
            if (!access) { st = Refused; continue; }
            i64 o = off[i->ops[0]->id];
            if (o % 4) { st = Refused; continue; }
            if (i->mem == Ty::I32 || i->mem == Ty::F32) {
                if (st == Unseen) st = Fits;
                continue;
            }
            Inst *lo = nullptr, *hi = nullptr;
            if (i->op != Op::Store || i->mem != Ty::I64
                || !(copy_store(i) || i->ops[1]->is_const() || halves(i->ops[1], lo, hi))) {
                st = Refused;
                continue;
            }
            if (st == Unseen) st = Fits;
            if (!i->ops[1]->is_const()) words[a->id] = 1;
            cands.push_back(i);
        }
    }
    bool changed = false;
    for (Inst* s : cands) {
        Inst* l = s->ops[1];
        const Inst* a = local_of(s->ops[0]);
        if (!a || state[a->id] != Fits || (l->is_const() && !words[a->id])) continue;
        Inst* half[2];
        if (l->is_const()) {
            u64 w = u64(l->imm);
            for (int h = 0; h < 2; ++h) half[h] = IRBuilder(f).entry_const(Ty::I32, i32(w >> (32 * h)));
        } else if (!halves(l, half[0], half[1])) {
            auto lb = IRBuilder(f).before(l);
            for (int h = 0; h < 2; ++h) {
                half[h] = lb.load(Ty::I32, Ty::I32, lb.offset(l->ops[0], 4 * h));
                half[h]->tbaa = l->tbaa;
            }
        }
        auto sb = IRBuilder(f).before(s);
        for (int h = 0; h < 2; ++h) sb.store(Ty::I32, sb.offset(s->ops[0], 4 * h), half[h])->tbaa = s->tbaa;
        kill(s);
        changed = true;
    }
    if (!changed) return false;
    for (Block* b : f.blocks) b->erase_if([](const Inst* i) { return i->op == Op::Store && i->dead; });
    eliminate_dead_code(f);
    return true;
}

static bool index_bounds(const Inst* v, i64& lo, i64& hi, int depth = 0) {
    constexpr i64 cap = i64{1} << 20;
    auto ok = [&] { return lo <= hi && lo > -cap && hi < cap; };
    if (v->is_const()) {
        lo = hi = v->imm;
        return ok();
    }
    if (depth > 6) return false;
    const Inst* x = v->ops.empty() ? nullptr : v->ops[0];
    const Inst* c = v->ops.size() == 2 && v->ops[1]->is_const() ? v->ops[1] : nullptr;
    switch (v->op) {
        case Op::And:
            if (!c || c->imm < 0) return false;
            lo = 0, hi = c->imm;
            return ok();
        case Op::URem:
            if (!c || c->imm <= 0) return false;
            lo = 0, hi = c->imm - 1;
            return ok();
        case Op::ZExt8: lo = 0, hi = 255; return true;
        case Op::ZExt16: lo = 0, hi = 65535; return true;
        case Op::SExt: return index_bounds(x, lo, hi, depth + 1);
        case Op::ZExt:
            return index_bounds(x, lo, hi, depth + 1) && lo >= 0;
        case Op::Add:
            if (!c || !index_bounds(x, lo, hi, depth + 1) || c->imm <= -cap || c->imm >= cap) return false;
            lo += c->imm, hi += c->imm;
            return ok();
        case Op::Shl:
            if (!c || c->imm < 0 || c->imm > 8 || !index_bounds(x, lo, hi, depth + 1)) return false;
            lo *= i64{1} << c->imm, hi *= i64{1} << c->imm;
            return ok();
        case Op::Mul:
            if (!c || c->imm <= 0 || c->imm > 256 || !index_bounds(x, lo, hi, depth + 1)) return false;
            lo *= c->imm, hi *= c->imm;
            return ok();
        default: return false;
    }
}

struct LocalScan {
    struct Access {
        Inst* i;
        Inst* a;
        i32 at, size;
    };
    struct Region {
        Inst* a;
        i64 lo, hi;
        bool var;
    };
    usize n = 0;
    Vec<Inst*> slot;
    Vec<i64> off;
    Vec<u8> bad;
    Vec<Inst*> allocas;
    Vec<Access> acc;
    Vec<Region> keep;
    UnorderedMap<i32, Pair<i64, i64>> var_index;
    static constexpr int bad_use = 1, bounded_var_use = 2, rechecking = 4, vector_use = 8;
    static constexpr u8 vector_local = 5;
    UnorderedMap<Inst*, Vec<Access>> moved;
    void note(Function& f, Inst* old, Inst* i, Inst* a, i64 at) {
        if (slot.size() < usize(f.next_id)) {
            slot.resize(usize(f.next_id), nullptr);
            off.resize(usize(f.next_id), 0);
        }
        if (Inst* p = i->ops[0]; !slot[p->id]) slot[p->id] = a, off[p->id] = at;
        moved[old].push_back({i, a, i32(at), i32(ty_size(i->mem))});
    }
    void update(Function& f) {
        if (moved.empty()) return;
        Vec<Access> out;
        out.reserve(acc.size() + moved.size());
        for (const Access& x : acc)
            if (auto it = moved.find(x.i); it == moved.end()) out.push_back(x);
            else out.insert(out.end(), it->second.begin(), it->second.end());
        acc = std::move(out);
        moved.clear();
        n = usize(f.next_id);
        slot.resize(n, nullptr), off.resize(n, 0);
    }
};
static constexpr i64 var_offset = INT64_MIN;
static bool array_extent(const Inst* i, i64 at, i64& n) {
    if (i->op != Op::Add || !i->extent || !i->inbounds || (i->imm >> 32) != at) return false;
    n = i->imm & 0xffffffff;
    return true;
}
[[gnu::noinline]] static u8 refused_use(const Inst* i) {
    i64 lo, hi;
    if (i->op == Op::Add)
        return i->ty == Ty::I64 && (index_bounds(i->ops[1], lo, hi) || i->extent) ? LocalScan::bounded_var_use
                                                                                 : LocalScan::bad_use;
    return is_ivec_ty(i->mem) ? LocalScan::vector_use : LocalScan::bad_use;
}
[[gnu::noinline]] static void other_local_use(LocalScan& s, Vec<Inst*>& var_adds, Inst* i, usize k, Inst* o,
                                              Inst* a) {
    bool mem = (i->op == Op::Load || i->op == Op::Store) && k == 0 && !i->lifetime && ty_size(i->mem);
    i64 at = s.off[o->id], lo, hi, n;
    if (mem && is_ivec_ty(i->mem) && within(at, ty_size(i->mem), 0, a->imm)) {
        s.keep.push_back({a, at, at + ty_size(i->mem), false});
    } else if (i->op == Op::Add && k == 0 && i->ty == Ty::I64 && !s.slot[i->id] && !i->ops[1]->is_const()
               && (index_bounds(i->ops[1], lo, hi) || array_extent(i, at, n))) {
        var_adds.push_back(i);
    } else {
        s.bad[a->id] = LocalScan::bad_use;
        return;
    }
    if (s.bad[a->id] != LocalScan::bad_use) s.bad[a->id] = LocalScan::bounded_var_use;
}
static bool vector_sized(i64 size) { return size > 16 && size <= 512 && size % 8 == 0; }
#if FTLC_CUDA
static bool scan_all_local_accesses(Function& f, i64 min_size, LocalScan& s, bool vectors, i64 largest) {
#else
static bool scan_all_local_accesses(Function& f, i64 min_size, LocalScan& s, bool vectors) {
#endif
    s.n = usize(f.next_id);
    for (Inst* i : f.blocks[0]->insts)
#if FTLC_CUDA
        if (i->op == Op::Alloca && ((i->imm >= min_size && i->imm <= largest) || vector_sized(i->imm)))
#else
        if (i->op == Op::Alloca && ((i->imm >= min_size && i->imm <= split_local_max) || vector_sized(i->imm)))
#endif
            s.allocas.push_back(i);
    if (s.allocas.empty()) return false;
    s.slot.assign(s.n, nullptr);
    for (Inst* a : s.allocas) s.slot[a->id] = a;
    s.off.assign(s.n, 0);
    offsets_from_bases(f, s.slot, s.off);
    s.bad.assign(s.n, 0);
    Inst** slot = s.slot.data();
    i64* off = s.off.data();
    for (Inst* i : insts_of(f)) {
        Inst* const* iops = i->ops.data();
        for (usize k = 0, nk = i->ops.size(); k < nk; ++k) {
            Inst* o = iops[k];
            Inst* a = slot[o->id];
            if (!a) continue;
            if (i->op == Op::Add && slot[i->id] == a && k == 0) continue;
            bool ok = (i->op == Op::Load || i->op == Op::Store) && k == 0 && !i->lifetime && ty_size(i->mem)
                && !is_ivec_ty(i->mem) && within(off[o->id], ty_size(i->mem), 0, a->imm);
            if (!ok) {
                u8 r = k ? LocalScan::bad_use : refused_use(i);
                if (r == LocalScan::vector_use
                    && (!(i->op == Op::Load || i->op == Op::Store) || i->lifetime
                        || !within(off[o->id], ty_size(i->mem), 0, a->imm)))
                    r = LocalScan::bad_use;
                s.bad[a->id] |= r;
                if (r != LocalScan::vector_use) continue;
            }
            s.acc.push_back({i, a, i32(off[o->id]), i32(ty_size(i->mem))});
        }
    }
    bool recheck = false;
    for (Inst* a : s.allocas) {
        u8& b = s.bad[a->id];
        if (b == LocalScan::vector_use && vectors && vector_sized(a->imm)) {
            b = LocalScan::vector_local;
#if FTLC_CUDA
        } else if (a->imm > largest) {
#else
        } else if (a->imm > split_local_max) {
#endif
            b = 1;
        } else if (b) {
            b = (b & LocalScan::bad_use) || !(b & LocalScan::bounded_var_use) ? LocalScan::bad_use
                                                                              : LocalScan::rechecking;
            recheck |= b == LocalScan::rechecking;
        }
    }
    if (!recheck) return true;
    Vec<Inst*> var_adds;
    for (Inst* i : insts_of(f))
        for (usize k = 0, nk = i->ops.size(); k < nk; ++k) {
            Inst* o = i->ops[k];
            Inst* a = slot[o->id];
            if (!a || (s.bad[a->id] != LocalScan::rechecking && s.bad[a->id] != LocalScan::bounded_var_use)) continue;
            if (i->op == Op::Add && slot[i->id] == a && k == 0) continue;
            bool ok = (i->op == Op::Load || i->op == Op::Store) && k == 0 && !i->lifetime && ty_size(i->mem)
                && !is_ivec_ty(i->mem) && within(off[o->id], ty_size(i->mem), 0, a->imm);
            if (!ok) other_local_use(s, var_adds, i, k, o, a);
        }
    for (Inst* a : s.allocas)
        if (s.bad[a->id] == LocalScan::rechecking) s.bad[a->id] = LocalScan::bounded_var_use;
    usize m = 0;
    for (Inst* i : var_adds)
        if (s.bad[slot[i->ops[0]->id]->id] != 1) var_adds[m++] = i;
    var_adds.resize(m);
    if (var_adds.empty()) return true;
    for (Inst* i : var_adds) {
        i64 lo, hi, at = off[i->ops[0]->id], n = 0;
        slot[i->id] = slot[i->ops[0]->id];
        if (index_bounds(i->ops[1], lo, hi)) s.var_index[i->id] = {at + lo, at + hi};
        else if (array_extent(i, at, n)) s.var_index[i->id] = {at, at - n};
        off[i->id] = var_offset;
    }
    for (Inst* i : insts_of(f))
        for (usize k = 0, nk = i->ops.size(); k < nk; ++k) {
            Inst* o = i->ops[k];
            Inst* a = slot[o->id];
            if (!a || off[o->id] != var_offset) continue;
            if ((i->op == Op::Load || i->op == Op::Store) && k == 0 && !i->lifetime && ty_size(i->mem)) {
                auto [lo, hi] = s.var_index[o->id];
                hi = hi < lo ? (ty_size(i->mem) <= lo - hi ? 2 * lo - hi : INT64_MAX) : hi + ty_size(i->mem);
                if (lo >= 0 && hi <= a->imm) {
                    s.keep.push_back({a, lo, hi, true});
                    continue;
                }
            }
            s.bad[a->id] = LocalScan::bad_use;
        }
    return true;
}
static bool split_scalar_allocas_scanned(Function& f, LocalScan& sc) {
    usize n = sc.n;
    const Vec<Inst*>& slot = sc.slot;
    const Vec<i64>& off = sc.off;
    Vec<u8>& bad = sc.bad;
    using Access = LocalScan::Access;
    using Fields = Vec<Pair<i64, Ty>>;
    UnorderedMap<i32, Fields> fields;
    auto same_field = [](Ty& ft, Ty mem) {
        auto pun = [](Ty t) { return t == Ty::I32 || t == Ty::I64 || t == Ty::F32 || t == Ty::F64; };
        if (ft == mem) return true;
        if (!pun(ft) || !pun(mem)) return false;
        if (ty_size(mem) > ty_size(ft)) ft = mem;
        return true;
    };
    auto add_field = [&](Inst* a, i64 at, Ty mem) {
        auto& fs = fields[a->id];
        for (auto& [fo, ft] : fs)
            if (fo == at) {
                if (!same_field(ft, mem) || (bad[a->id] == LocalScan::vector_local && ty_size(ft) != ty_size(mem)))
                    bad[a->id] = LocalScan::bad_use;
                return;
            }
        fs.push_back({at, mem});
    };
    UnorderedMap<i32, Pair<i64, i64>> kept;
    for (const LocalScan::Region& r : sc.keep)
        if (r.var && bad[r.a->id] == LocalScan::bounded_var_use) kept.insert({r.a->id, {r.lo, r.hi}});
    if (!kept.empty()) {
        for (const LocalScan::Region& r : sc.keep)
            if (auto it = kept.find(r.a->id); it != kept.end())
                it->second = {min(it->second.first, r.lo), max(it->second.second, r.hi)};
        for (bool more = true; more;) {
            more = false;
            for (const Access& x : sc.acc)
                if (auto it = kept.find(x.a->id); it != kept.end()) {
                    auto& [lo, hi] = it->second;
                    if (x.at < hi && x.at + x.size > lo && (x.at < lo || x.at + x.size > hi)) {
                        lo = min<i64>(lo, x.at), hi = max<i64>(hi, x.at + x.size);
                        more = true;
                    }
                }
        }
    }
    auto splits = [&](const Access& x) {
        u8 b = bad[x.a->id];
        if (b == 0 || b == LocalScan::vector_local) return true;
        auto it = b == 2 ? kept.find(x.a->id) : kept.end();
        return it != kept.end() && !(x.at < it->second.second && x.at + x.size > it->second.first);
    };
    auto const_bytes = [](const Inst* i, u64& v) {
        if (i->op != Op::Store) return false;
        const Inst* c = i->ops[1];
        v = u64(c->imm);
        if (is_ivec_ty(i->mem))
            return c->op == Op::Splat && !c->imm && c->ops[0]->op == Op::Const && !(v = u64(c->ops[0]->imm));
        return is_int_ty(i->mem) && c->op == Op::Const && c->ty != Ty::F64;
    };
    Vec<const Access*> const_stores;
    for (const Access& x : sc.acc) {
        u64 v;
        if (!splits(x)) continue;
        if (bad[x.a->id] == LocalScan::vector_local && ((!is_int_ty(x.i->mem) && !is_ivec_ty(x.i->mem)) || x.at % x.size))
            bad[x.a->id] = LocalScan::bad_use;
        if (const_bytes(x.i, v) && (x.i->mem != Ty::I8 || bad[x.a->id] == LocalScan::vector_local))
            const_stores.push_back(&x);
        else add_field(x.a, x.at, x.i->mem);
    }
    UnorderedSet<Inst*> to_fit;
    Vec<i32> fit_locals;
    for (const Access* x : const_stores) {
        u64 v;
        const_bytes(x->i, v);
        i64 tiled = 0, end = x->at + x->size;
        usize over = 0;
        bool exact = false;
        for (auto& [fo, ft] : fields[x->a->id]) {
            i64 fe = fo + i64(ty_size(ft));
            if (fo >= end || x->at >= fe) continue;
            ++over;
            exact |= fo == x->at && fe == end;
            tiled += fo >= x->at && fe <= end && (ft == Ty::I8 || ft == Ty::I16 || ft == Ty::I32) ? fe - fo : x->size + 1;
        }
        bool fit = bad[x->a->id] == LocalScan::vector_local ? !exact && !v : over >= 2 && tiled == x->size;
        if (!fit) {
            add_field(x->a, x->at, x->i->mem);
        } else {
            if (!contains(fit_locals, x->a->id))
                fit_locals.push_back(x->a->id);
            to_fit.insert(x->i);
        }
    }
    for (auto& [aid, fs] : fields) {
        sort(fs, [](const auto& x, const auto& y) { return x.first < y.first; });
        for (usize k = 0; k + 1 < fs.size(); ++k)
            if (fs[k].first + ty_size(fs[k].second) > fs[k + 1].first) bad[aid] = LocalScan::bad_use;
    }
    UnorderedMap<Inst*, Vec<Pair<usize, u64>>> fits;
    if (!fit_locals.empty()) {
        Vec<u64> covered, value;
        UnorderedMap<i32, Vec<const Access*>> of_local;
        for (i32 aid : fit_locals) of_local[aid];
        for (const Access& x : sc.acc)
            if (auto it = of_local.find(x.a->id); it != of_local.end() && splits(x)) it->second.push_back(&x);
        for (i32 aid : fit_locals) {
            const Fields& fs = fields[aid];
            const Vec<const Access*>& xs = of_local[aid];
            Block* b = nullptr;
            u8 was = bad[aid];
            covered.assign(fs.size(), 0), value.assign(fs.size(), 0);
            for (usize j = 0; j <= xs.size() && bad[aid] == was; ++j) {
                const Access* x = j < xs.size() ? xs[j] : nullptr;
                if (!x || x->i->block != b) {
                    for (u64 c : covered) bad[aid] = c ? LocalScan::bad_use : bad[aid];
                    std::fill(covered.begin(), covered.end(), 0);
                    if (!x) break;
                    b = x->i->block;
                }
                u64 v = 0;
                bool fit = to_fit.contains(x->i) && const_bytes(x->i, v);
                if (fit) fits.try_emplace(x->i);
                for (usize h = 0; h < fs.size(); ++h) {
                    auto [fo, ft] = fs[h];
                    i64 fsz = ty_size(ft), end = x->at + x->size;
                    if (fo >= end || x->at >= fo + fsz) continue;
                    if (!fit) {
                        if (x->i->op == Op::Load && covered[h]) bad[aid] = LocalScan::bad_use;
                        covered[h] = 0;
                        continue;
                    }
                    for (i64 p = max<i64>(x->at, fo); p < min(end, fo + fsz); ++p) {
                        u64 byte = p - x->at < 8 ? (v >> (8 * (p - x->at))) & 0xff : 0;
                        if (!is_int_ty(ft) && (!is_ivec_ty(ft) || byte)) bad[aid] = LocalScan::bad_use;
                        covered[h] |= 1ULL << (p - fo);
                        if (p - fo < 8) value[h] = (value[h] & ~(0xffULL << (8 * (p - fo)))) | byte << (8 * (p - fo));
                    }
                    if (covered[h] == (fsz == 64 ? ~0ULL : (1ULL << fsz) - 1)) {
                        fits[x->i].push_back({h, value[h]});
                        covered[h] = 0;
                    }
                }
            }
        }
    }
    UnorderedMap<i32, Vec<Inst*>> parts;
    Vec<Inst*> made;
    for (Inst* a : sc.allocas) {
        auto it = fields.find(a->id);
        u8 b = bad[a->id];
        bool part_of = b == 2 && kept.contains(a->id);
        if ((b && b != LocalScan::vector_local && !part_of) || it == fields.end()
            || it->second.size() < (b ? 1u : 2u))
            continue;
        Vec<Inst*>& part = parts[a->id];
        for (auto& [fo, ft] : it->second) {
            Inst* p = f.new_inst(Op::Alloca, ptr_ty);
            p->imm = ty_size(ft);
            p->set_align(min<u32>(ty_size(ft), 16));
            made.push_back(p);
            part.push_back(p);
        }
    }
    if (made.empty()) return false;
    for (Block* b : f.blocks) {
        bool any_fit = false;
        for (Inst* i : b->insts)
            if ((i->op == Op::Load || i->op == Op::Store) && usize(i->ops[0]->id) < n
                && slot[i->ops[0]->id]) {
                auto it = parts.find(slot[i->ops[0]->id]->id);
                if (it == parts.end()) continue;
                if (i->op == Op::Store && to_fit.contains(i)) {
                    any_fit = true;
                    continue;
                }
                const Fields& fs = fields[slot[i->ops[0]->id]->id];
                i64 at = off[i->ops[0]->id];
                for (usize h = 0; h < fs.size(); ++h)
                    if (fs[h].first == at) set_operand(i, 0, it->second[h]);
            }
        if (!any_fit) continue;
        Vec<Inst*> out;
        auto ob = IRBuilder(f).collect(b, out);
        for (Inst* i : b->insts) {
            auto it = i->op == Op::Store && to_fit.contains(i) ? parts.find(slot[i->ops[0]->id]->id) : parts.end();
            if (it == parts.end()) {
                out.push_back(i);
                continue;
            }
            const Fields& fs = fields[slot[i->ops[0]->id]->id];
            for (auto [h, v] : fits[i]) {
                Ty ft = fs[h].second;
                Inst* c;
                if (is_ivec_ty(ft)) {
                    c = ob.make(Op::Splat, ft, {ob.constant(Ty::I64, 0)});
                    c->mem = Ty::I64;
                } else {
                    c = ob.constant(ft == Ty::I64 ? Ty::I64 : Ty::I32, i64(ft == Ty::I64 ? v : v & 0xffffffff));
                }
                ob.store(ft, it->second[h], c)->tbaa = i->tbaa;
            }
        }
        b->set_insts(std::move(out));
    }
    reverse(made);
    f.blocks[0]->insert_range(0, made.begin(), made.end());
    return true;
}

static Inst* or_part(Inst* v, i32 at, i32 bits) {
#if FTLC_CUDA
    Inst* parts[8];
#else
    Inst* parts[4];
#endif
    usize n = 0;
#if FTLC_CUDA
    Inst* stack[8] = {v};
#else
    Inst* stack[4] = {v};
#endif
    usize ns = 1;
    while (ns) {
        Inst* x = stack[--ns];
#if FTLC_CUDA
        if (x->op == Op::Or && ns + 2 <= 8) {
#else
        if (x->op == Op::Or && ns + 2 <= 4) {
#endif
            stack[ns++] = x->ops[0];
            stack[ns++] = x->ops[1];
#if FTLC_CUDA
        } else if (n < 8) {
#else
        } else if (n < 4) {
#endif
            parts[n++] = x;
        } else {
            return nullptr;
        }
    }
    Inst* hit = nullptr;
    for (usize k = 0; k < n; ++k) {
        Inst* x = parts[k];
        i32 sh = 0;
        if (x->op == Op::Shl && x->ops[1]->is_const()) {
            sh = i32(x->ops[1]->imm);
            x = x->ops[0];
        }
        if (x->op == Op::ZExt && x->ty == Ty::I64) x = x->ops[0];
        else if (sh || x->ty != Ty::I32) return nullptr;
        i32 w = x->op == Op::ZExt8 ? 8 : x->op == Op::ZExt16 ? 16 : 32;
        if (x->ty != Ty::I32) return nullptr;
        if (sh == at && w == bits) {
            if (hit) return nullptr;
            hit = x;
        }
        else if (sh < at + bits && at < sh + w) return nullptr;
    }
    return hit;
}

static bool widen_slices(Vec<const LocalScan::Access*>& as, UnorderedMap<Inst*, Pair<i32, i32>>& widen) {
    using Access = LocalScan::Access;
    stable_sort(as, [](const Access* x, const Access* y) {
        return x->at != y->at ? x->at < y->at : x->size > y->size;
    });
    bool ok = true, any = false;
    Vec<Pair<Inst*, Pair<i32, i32>>> mine;
    for (usize k = 0; k < as.size() && ok;) {
        i32 lo = as[k]->at, hi = lo + as[k]->size;
        usize e = k + 1;
        for (; e < as.size() && as[e]->at < hi; ++e) hi = max(hi, as[e]->at + as[e]->size);
        bool same = true;
        for (usize j = k; j < e; ++j) same &= as[j]->at == lo && as[j]->size == hi - lo;
        if (!same) {
            i32 w = hi - lo;
            ok = (w == 4 || w == 8) && as[k]->size == w;
            for (usize j = k; j < e && ok; ++j) {
                const Access& x = *as[j];
                Inst* i = x.i;
                if (x.size == w) continue;
                if (i->op == Op::Store) {
                    Ty vt = i->ops[1]->ty;
                    ok = w == 8 && x.at == lo && ((i->mem == Ty::I32 && vt == Ty::I32) || (i->mem == Ty::F32 && vt != Ty::I32 && vt != Ty::I64));
                } else {
                    ok = i->mem == Ty::I8 || i->mem == Ty::I16 || i->mem == Ty::I32 || i->mem == Ty::F32;
                    if (ok) mine.push_back({i, {lo, w}});
                }
            }
            any = true;
        }
        k = e;
    }
    if (!ok || !any || mine.size() > 4) return false;
    for (auto& [i, sl] : mine) widen.insert({i, sl});
    return true;
}

#if FTLC_CUDA
static bool split_mixed_width_accesses(Function& f, LocalScan& sc, bool small, bool every, bool& widened) {
#else
static bool split_mixed_width_accesses(Function& f, LocalScan& sc, bool small, bool& widened) {
#endif
    widened = false;
    if (sc.allocas.empty()) return false;
    using Access = LocalScan::Access;
    UnorderedMap<Inst*, Pair<i32, i32>> widen;
    Vec<const Access*> sorted;
    const Vec<u8>& bad = sc.bad;
    UnorderedMap<i32, Vec<Access>> acc;
    for (const Access& x : sc.acc)
        if (!bad[x.a->id]) acc[x.a->id].push_back(x);
    if (acc.empty()) return false;
    auto int_of = [](i32 size) { return size == 1 ? Ty::I8 : size == 2 ? Ty::I16 : size == 4 ? Ty::I32 : Ty::I64; };
    struct Split {
        Inst* a = nullptr;
        i32 np = 0;
#if FTLC_CUDA
        i32 bounds[9] = {};
        u8 sign[8] = {};
#else
        i32 bounds[5] = {};
        u8 sign[4] = {};
#endif
    };
    UnorderedMap<Inst*, Split> todo;
    Vec<Pair<Inst*, bool>> narrow_stores;
    Vec<i32> cuts;
    UnorderedSet<Inst*> stored16;
    bool stored16_built = false;
    auto stored16_contains = [&](Inst* x) {
        if (!stored16_built) {
            stored16_built = true;
            Vec<Inst*> work16;
            for (Inst* i : insts_of(f))
                if (i->op == Op::Store && i->mem == Ty::I16) work16.push_back(i->ops[1]);
            while (!work16.empty()) {
                Inst* v = take_back(work16);
                if (!stored16.insert(v).second) continue;
                if (v->op == Op::Phi) work16.insert(work16.end(), v->ops.begin(), v->ops.end());
                else if (v->op == Op::Select) work16.push_back(v->ops[1]), work16.push_back(v->ops[2]);
            }
        }
        return stored16.contains(x);
    };
    for (auto& [aid, as] : acc) {
        Inst* a = as.front().a;
        if (!small && a->imm >= 4 && f.blocks.size() <= 1000) {
            sorted.clear();
            for (const Access& x : as) sorted.push_back(&x);
            if (widen_slices(sorted, widen)) continue;
        }
#if FTLC_CUDA
        if (a->imm < 5 || as.size() > (every ? 8192 : 256)) continue;
#else
        if (a->imm < 5 || as.size() > 256) continue;
#endif
        cuts.clear();
        for (const Access& x : as) {
            cuts.push_back(x.at);
            cuts.push_back(x.at + x.size);
        }
        sort_unique(cuts);
        for (usize k = 0; k + 1 < cuts.size(); ++k) {
            i32 lo = cuts[k], s = cuts[k + 1] - lo;
            if (s >= 8 || (s & (s - 1)) == 0) continue;
            i32 step = lo & 1 ? 1 : lo & 2 ? 2 : 4;
            while (step > s) step >>= 1;
            cuts.insert(cuts.begin() + k + 1, lo + step);
        }
        auto pieces = [&](const Access& x, i32& first) {
            first = i32(std::lower_bound(cuts.begin(), cuts.end(), x.at) - cuts.begin());
            i32 last = i32(std::lower_bound(cuts.begin(), cuts.end(), x.at + x.size) - cuts.begin());
            return last - first;
        };
        bool ok = true, any_multi = false, wide_load = false, joined_stores = true;
        Vec<u8> in_multi(cuts.size(), 0), non_int(cuts.size(), 0), psign(cuts.size(), 0), read(cuts.size(), 0);
        for (const Access& x : as)
            if (x.i->op == Op::Load) {
                i32 first = 0, np = pieces(x, first);
                for (i32 p = first; p < first + np; ++p) read[p] = 1;
            }
        for (const Access& x : as) {
            i32 first = 0, np = pieces(x, first);
            for (i32 p = first; p < first + np; ++p) {
                i32 s = cuts[usize(p) + 1] - cuts[p];
                ok &= s == 1 || s == 2 || s == 4 || s == 8;
                if (np > 1) in_multi[p] = 1;
                if (!is_int_ty(x.i->mem)) non_int[p] = 1;
                if (np == 1 && x.i->op == Op::Load && x.i->mem_signed && x.size < 4) psign[p] = 1;
            }
            if (np == 1) continue;
            any_multi = true;
            Inst* i = x.i;
#if !FTLC_CUDA
            ok &= np <= 2 || (np <= 4 && i->op == Op::Store && (i->ops[1]->is_const() || i->ops[1]->op == Op::Or));
#endif
#if FTLC_CUDA
            const bool joined = i->op == Op::Store && (i->ops[1]->is_const() || i->ops[1]->op == Op::Or);
            ok &= np <= 2 || every || (np <= 4 && joined);
            if (i->op == Op::Load && !wide_load && !every)
#else
            if (i->op == Op::Load && !wide_load)
#endif
                for (const Access& y : as)
                    wide_load |= y.i->op == Op::Store && y.size < x.size && y.at < x.at + x.size && x.at < y.at + y.size;
            if (i->op == Op::Store) {
                Ty vt = i->ops[1]->ty;
                i32 read_pieces = 0;
                for (i32 p = first; p < first + np; ++p) read_pieces += read[p];
                joined_stores &= i->ops[1]->op == Op::Or || (i->ops[1]->is_const() && read_pieces <= 1);
                ok &= (i->mem == Ty::I16 || i->mem == Ty::I32 || i->mem == Ty::I64)
                    && (vt == Ty::I32 || vt == Ty::I64) && ty_size(vt) >= ty_size(i->mem);
            } else {
                ok &= (i->mem == Ty::I64 && i->ty == Ty::I64) || (i->mem == Ty::I32 && i->ty == Ty::I32)
                    || (i->mem == Ty::I32 && i->ty == Ty::I64) || (i->mem == Ty::I16 && i->ty == Ty::I32 && !i->mem_signed && !stored16_contains(i));
            }
        }
#if !FTLC_CUDA
        for (usize p = 0; p < cuts.size(); ++p) ok &= !(in_multi[p] && non_int[p]);
#endif
#if FTLC_CUDA
        for (usize p = 0; p < cuts.size(); ++p) ok &= every || !(in_multi[p] && non_int[p]);
        if (!ok || !any_multi || !(wide_load || joined_stores || every)) continue;
#else
        if (!ok || !any_multi || !(wide_load || joined_stores)) continue;
#endif
        for (const Access& x : as) {
            i32 first = 0, np = pieces(x, first);
            if (np == 1 && x.i->op == Op::Store && x.size < 4 && in_multi[first]
                && x.i->ops[1]->ty == Ty::I32 && !x.i->ops[1]->is_const())
                narrow_stores.push_back({x.i, psign[first] != 0});
            if (np < 2) continue;
            Split& s = todo[x.i];
            s.a = a;
            s.np = np;
            for (i32 p = 0; p <= np; ++p) s.bounds[p] = cuts[usize(first) + usize(p)];
            for (i32 p = 0; p < np; ++p) s.sign[p] = psign[usize(first) + usize(p)];
        }
    }
    if (todo.empty() && widen.empty()) return false;
    widened = !widen.empty();
    Replacer rp(f);
    for (auto [st, sign] : narrow_stores) {
        bool byte = st->mem == Ty::I8;
        Inst* e = f.new_inst(byte ? (sign ? Op::SExt8 : Op::ZExt8) : (sign ? Op::SExt16 : Op::ZExt16), Ty::I32);
        set_operands(e, {st->ops[1]});
        st->block->insert_at(st->block->index_of(st), e);
        set_operand(st, 1, e);
    }
    for (Block* b : f.blocks) {
        bool any = false;
        for (Inst* i : b->insts)
            any |= (i->op == Op::Load || i->op == Op::Store) && (todo.contains(i) || widen.contains(i));
        if (!any) continue;
        Vec<Inst*> out;
        out.reserve(b->insts.size() + 16);
        auto ob = IRBuilder(f).collect(b, out);
        for (Inst* i : b->insts) {
            if (auto wi = i->op == Op::Load ? widen.find(i) : widen.end(); wi != widen.end()) {
                auto [lo, w] = wi->second;
                Inst* a = sc.slot[i->ops[0]->id];
                i32 r = i32(sc.off[i->ops[0]->id]) - lo, size = i32(ty_size(i->mem));
                Ty vt = w == 8 ? Ty::I64 : Ty::I32;
                Inst* v = ob.load(vt, vt, ob.offset(a, lo));
                sc.note(f, i, v, a, lo);
                if (r) v = ob.make(Op::Shr, vt, {v, ob.constant(vt, 8 * r)});
                if (vt == Ty::I64) v = ob.make(Op::Trunc, Ty::I32, {v});
                bool sgn = i->mem_signed;
                if (i->mem == Ty::F32) {
                    v = ob.make(Op::Bitcast, Ty::F32, {v});
                    if (i->ty != Ty::F32) v = ob.make(Op::FExt, i->ty, {v});
                } else {
                    if (size == 1) v = ob.make(sgn ? Op::SExt8 : Op::ZExt8, Ty::I32, {v});
                    if (size == 2) v = ob.make(sgn ? Op::SExt16 : Op::ZExt16, Ty::I32, {v});
                    if (i->ty == Ty::I64) v = ob.make(sgn ? Op::SExt : Op::ZExt, Ty::I64, {v});
                }
                rp.set(i, v);
                continue;
            }
            auto it = (i->op == Op::Load || i->op == Op::Store) ? todo.find(i) : todo.end();
            if (it == todo.end()) {
                out.push_back(i);
                continue;
            }
            const Split& s = it->second;
            i32 at = s.bounds[0];
            if (i->op == Op::Store) {
                Inst* v = i->ops[1];
                Ty vt = v->ty;
                for (i32 p = 0; p < s.np; ++p) {
                    i32 r = s.bounds[p] - at, size = s.bounds[p + 1] - s.bounds[p];
                    Ty pm = int_of(size);
                    Inst* w;
                    if (v->op == Op::Const) {
                        u64 bits = u64(v->imm) >> (8 * r);
                        i64 x = i64(bits);
                        if (size == 1) x = s.sign[p] ? i8(bits) : u8(bits);
                        if (size == 2) x = s.sign[p] ? i16(bits) : u16(bits);
                        w = ob.constant(size == 8 ? Ty::I64 : Ty::I32, x);
                    } else {
                        if (Inst* part = vt == Ty::I64 ? or_part(v, 8 * r, 8 * size) : nullptr) {
                            w = part;
                        } else {
                            w = r ? ob.make(Op::Shr, vt, {v, ob.constant(vt, 8 * r)}) : v;
                            if (vt == Ty::I64 && size < 8) w = ob.make(Op::Trunc, Ty::I32, {w});
                        }
                        if (size == 1) w = ob.make(s.sign[p] ? Op::SExt8 : Op::ZExt8, Ty::I32, {w});
                        if (size == 2) w = ob.make(s.sign[p] ? Op::SExt16 : Op::ZExt16, Ty::I32, {w});
                    }
                    sc.note(f, i, ob.store(pm, ob.offset(s.a, s.bounds[p]), w), s.a, s.bounds[p]);
                }
            } else {
                Ty t = i->mem == Ty::I64 ? Ty::I64 : Ty::I32;
                Inst* sum = nullptr;
                for (i32 p = 0; p < s.np; ++p) {
                    i32 r = s.bounds[p] - at, size = s.bounds[p + 1] - s.bounds[p];
                    Inst* w = ob.load(Ty::I32, int_of(size), ob.offset(s.a, s.bounds[p]), s.sign[p]);
                    sc.note(f, i, w, s.a, s.bounds[p]);
                    if (s.sign[p]) w = ob.make(size == 1 ? Op::ZExt8 : Op::ZExt16, Ty::I32, {w});
                    if (t == Ty::I64) w = ob.make(Op::ZExt, Ty::I64, {w});
                    if (r) w = ob.make(Op::Shl, t, {w, ob.constant(t, 8 * r)});
                    if (!sum) sum = w;
                    else if (p + 1 < s.np || i->ty != t) sum = ob.make(Op::Or, t, {sum, w});
                    else {
                        i->op = Op::Or;
                        set_operands(i, {sum, w});
                    }
                }
                if (i->ty != t) {
                    i->op = i->mem_signed ? Op::SExt : Op::ZExt;
                    set_operands(i, {sum});
                }
                i->mem = Ty::None;
                i->mem_signed = false;
                i->tbaa = 0;
                i->boolean = false;
                touch(i);
                out.push_back(i);
            }
        }
        b->set_insts(std::move(out));
    }
    if (widened) rp.apply(f);
    return true;
}

#if FTLC_CUDA
static bool cut_copy_chains(Function& f, LocalScan& sc, bool every) {
#else
static bool cut_copy_chains(Function& f, LocalScan& sc) {
#endif
    {
        UnorderedMap<i32, Vec<Pair<i32, i32>>> ranges;
        for (const LocalScan::Access& x : sc.acc)
            if (!sc.bad[x.a->id]) ranges[x.a->id].push_back({x.at, x.at + x.size});
        bool any = false;
        for (auto& [id, r] : ranges) {
            sort_unique(r);
            for (usize k = 0; k + 1 < r.size() && !any; ++k) any = r[k + 1].first < r[k].second;
        }
        if (!any) return false;
    }
    struct Copy {
        Inst *ld, *st, *a, *b;
        i32 at, bt, size;
        Vec<i32> bounds;
    };
    Vec<Copy> cp;
    auto keep = [&cp](usize& m, Copy& c) {
        if (&cp[m] != &c) cp[m] = std::move(c);
        ++m;
    };
    for (const LocalScan::Access& x : sc.acc)
        if (x.i->op == Op::Load && !sc.bad[x.a->id] && (x.i->mem == Ty::I16 || x.i->mem == Ty::I32 || x.i->mem == Ty::I64))
            cp.push_back({x.i, nullptr, x.a, nullptr, x.at, 0, x.size, {}});
    if (cp.empty()) return false;
    usize n = sc.n;
    {
        Vec<u32> uses;
        Vec<Inst*> user;
        count_operand_uses(f, uses, user);
        usize m = 0;
        for (Copy& c : cp) {
            Inst* st = uses[c.ld->id] == 1 ? user[c.ld->id] : nullptr;
            if (!st || st->op != Op::Store || st->ops[1] != c.ld || st->ops[0] == c.ld || st->mem != c.ld->mem) continue;
            Inst* sa = st->ops[0];
            if (usize(sa->id) >= n || !sc.slot[sa->id] || sc.bad[sc.slot[sa->id]->id] || sc.off[sa->id] < 0
                || st->lifetime)
                continue;
            c.st = st, c.b = sc.slot[sa->id], c.bt = i32(sc.off[sa->id]);
            if (c.a == c.b && c.at < c.bt + c.size && c.bt < c.at + c.size) continue;
            keep(m, c);
        }
        cp.resize(m);
    }
    if (cp.empty()) return false;
    UnorderedMap<i32, Vec<i32>> cuts;
    auto add_cut = [&](Inst* a, i32 c) {
        Vec<i32>& v = cuts[a->id];
        if (contains(v, c)) return false;
        v.push_back(c);
        return true;
    };
    for (const LocalScan::Access& x : sc.acc)
        if (!sc.bad[x.a->id]) add_cut(x.a, x.at), add_cut(x.a, x.at + x.size);
    for (int round = 0; round < 8; ++round) {
        bool more = false;
        for (Copy& c : cp) {
            for (int side = 0; side < 2; ++side) {
                Inst* from = side ? c.b : c.a;
                i32 fo = side ? c.bt : c.at, to = side ? c.at : c.bt;
                Vec<i32> in;
                for (i32 x : cuts[from->id])
                    if (x > fo && x < fo + c.size) in.push_back(x - fo);
                for (i32 x : in) more |= add_cut(side ? c.a : c.b, to + x);
            }
        }
        if (!more) break;
    }
    UnorderedSet<Inst*> moved;
    {
        usize m = 0;
        for (Copy& c : cp) {
            Vec<i32>& bd = c.bounds;
            bd = {0, c.size};
            for (i32 x : cuts[c.a->id])
                if (x > c.at && x < c.at + c.size) bd.push_back(x - c.at);
            sort_unique(bd);
#if FTLC_CUDA
            for (usize k = 0; every && k + 1 < bd.size(); ++k) {
                i32 lo = bd[k], w = bd[k + 1] - lo;
                if ((w & (w - 1)) == 0) continue;
                i32 step = lo & 1 ? 1 : lo & 2 ? 2 : 4;
                while (step >= w) step >>= 1;
                bd.insert(bd.begin() + static_cast<isize>(k) + 1, lo + step);
            }
#endif
            bool ok = bd.size() > 2, narrow = false;
            for (usize k = 0; k + 1 < bd.size(); ++k) {
                i32 w = bd[k + 1] - bd[k];
                ok &= w == 1 || w == 2 || w == 4;
                narrow |= w < 4;
            }
#if FTLC_CUDA
            if (!ok || !(narrow || every)) continue;
#else
            if (!ok || !narrow) continue;
#endif
            moved.insert(c.ld), moved.insert(c.st);
            keep(m, c);
        }
        cp.resize(m);
    }
    for (bool again = true; again && !cp.empty();) {
        again = false;
        UnorderedMap<i32, Vec<Pair<i32, i32>>> ranges;
        for (const LocalScan::Access& x : sc.acc)
            if (!sc.bad[x.a->id] && !moved.contains(x.i) && !(x.i->op == Op::Store && x.i->ops[1]->is_const()))
                ranges[x.a->id].push_back({x.at, x.at + x.size});
        for (const Copy& c : cp)
            for (usize k = 0; k + 1 < c.bounds.size(); ++k) {
                ranges[c.a->id].push_back({c.at + c.bounds[k], c.at + c.bounds[k + 1]});
                ranges[c.b->id].push_back({c.bt + c.bounds[k], c.bt + c.bounds[k + 1]});
            }
        UnorderedSet<i32> mixed;
        for (auto& [id, r] : ranges) {
            sort_unique(r);
            for (usize k = 0; k + 1 < r.size(); ++k)
                if (r[k + 1].first < r[k].second) mixed.insert(id);
        }
        usize m = 0;
        for (Copy& c : cp) {
            if (mixed.contains(c.a->id) || mixed.contains(c.b->id)) {
                moved.erase(c.ld), moved.erase(c.st), again = true;
                continue;
            }
            keep(m, c);
        }
        cp.resize(m);
    }
    if (cp.empty()) return false;
    UnorderedMap<Inst*, usize> by_inst;
    for (usize k = 0; k < cp.size(); ++k) by_inst[cp[k].ld] = k, by_inst[cp[k].st] = k;
    Vec<Vec<Inst*>> pieces(cp.size());
    for (int phase = 0; phase < 2; ++phase)
        for (Block* b : f.blocks) {
            if (none_of(b->insts, [&](Inst* i) { return (i->op == Op::Load) == (phase == 0) && moved.contains(i); }))
                continue;
            Vec<Inst*> out;
            out.reserve(b->insts.size() + 8);
            auto ob = IRBuilder(f).collect(b, out);
            for (Inst* i : b->insts) {
                if (!moved.contains(i) || (i->op == Op::Load) != (phase == 0)) {
                    out.push_back(i);
                    continue;
                }
                usize k = by_inst[i];
                const Copy& c = cp[k];
                for (usize p = 0; p + 1 < c.bounds.size(); ++p) {
                    i32 o = c.bounds[p], w = c.bounds[p + 1] - o;
                    Ty mem = w == 1 ? Ty::I8 : w == 2 ? Ty::I16 : Ty::I32;
                    Inst* x = phase == 0 ? ob.load(Ty::I32, mem, ob.offset(i->ops[0], o))
                                         : ob.store(mem, ob.offset(i->ops[0], o), pieces[k][p]);
                    if (phase == 0) pieces[k].push_back(x);
                    else x->tbaa = i->tbaa;
                    Inst* a = sc.slot[i->ops[0]->id];
                    sc.note(f, i, x, a, sc.off[i->ops[0]->id] + o);
                }
            }
            b->set_insts(std::move(out));
        }
    return true;
}

#if FTLC_CUDA
static bool split_mixed_then_scalar(Function& f, LocalScan& sc, bool small, bool every) {
#else
static bool split_mixed_then_scalar(Function& f, LocalScan& sc, bool small) {
#endif
    bool widened = false;
#if FTLC_CUDA
    if (!small) cut_copy_chains(f, sc, every);
#else
    if (!small) cut_copy_chains(f, sc);
#endif
    sc.update(f);
#if FTLC_CUDA
    split_mixed_width_accesses(f, sc, small, every, widened);
#else
    split_mixed_width_accesses(f, sc, small, widened);
#endif
    sc.update(f);
    if (!small)
        for (Inst* a : sc.allocas)
            if (a->imm < 5 && !sc.bad[a->id]) sc.bad[a->id] = LocalScan::bad_use;
    return split_scalar_allocas_scanned(f, sc) || widened;
}

bool sroa(Function& f, Sroa how) {
    if (!how.scalars) {
        bool vec_access = false;
        auto vec_local = [](const Inst* i) { return i->op == Op::Alloca && vector_sized(i->imm); };
        if (any_of(f.blocks[0]->insts, vec_local))
            for (const Inst* i : insts_of(f))
                if ((vec_access = (i->op == Op::Load || i->op == Op::Store) && is_ivec_ty(i->mem))) break;
        if (!vec_access) return how.promote && promote_allocas(f);
    }
    bool split = false;
    LocalScan sc;
#if FTLC_CUDA
    bool scanned = scan_all_local_accesses(f, 2, sc, how.vectors, how.largest);
#else
    bool scanned = scan_all_local_accesses(f, 2, sc, how.vectors);
#endif
    if (scanned)
        erase_if(sc.acc, [&](const LocalScan::Access& x) {
            return is_ivec_ty(x.i->mem) && sc.bad[x.a->id] != LocalScan::vector_local;
        });
    if (scanned && any_of(sc.allocas, [&](Inst* a) { return sc.bad[a->id] == LocalScan::vector_local; })) {
        Vec<u8> scalar_bad = sc.bad;
        for (Inst* a : sc.allocas) {
            u8& b = sc.bad[a->id];
            scalar_bad[a->id] = b == LocalScan::vector_local ? LocalScan::bad_use : b;
            b = b == LocalScan::vector_local ? b : 1;
        }
        split = split_scalar_allocas_scanned(f, sc);
        sc.bad = std::move(scalar_bad);
        erase_if(sc.acc, [&](const LocalScan::Access& x) { return sc.bad[x.a->id] == LocalScan::bad_use; });
    }
    if (scanned && how.scalars) {
        if (how.fields && !how.small)
            for (Inst* a : sc.allocas)
                if (a->imm < 5) sc.bad[a->id] = LocalScan::bad_use;
#if FTLC_CUDA
        split |= how.fields ? split_scalar_allocas_scanned(f, sc)
                            : split_mixed_then_scalar(f, sc, how.small, how.copies);
#else
        split |= how.fields ? split_scalar_allocas_scanned(f, sc) : split_mixed_then_scalar(f, sc, how.small);
#endif
    }
    return (split || how.promote) && promote_allocas(f);
}

bool widen_local_fields(Function& f) {
    auto word = [](const Inst* i) { return i->op == Op::Alloca && (i->imm == 4 || i->imm == 8); };
    if (none_of(f.blocks[0]->insts, word)) return false;
    auto narrow = [&](const Inst* i) {
        if (i->op != Op::Store || !is_int_ty(i->mem)) return false;
        const Inst* a = i->ops[0];
        while (a->op == Op::Add && a->ops[1]->is_const()) a = a->ops[0];
        return word(a) && i64(ty_size(i->mem)) < a->imm;
    };
    if (none_of(f.blocks, [&](const Block* b) { return any_of(b->insts, narrow); })) return false;
    LocalScan sc;
#if FTLC_CUDA
    if (!scan_all_local_accesses(f, 4, sc, false, split_local_max)) return false;
#else
    if (!scan_all_local_accesses(f, 4, sc, false)) return false;
#endif
    enum : u8 { full_load = 1, narrow_store = 2, refused = 4 };
    Vec<u8> seen(sc.n, 0);
    for (const LocalScan::Access& x : sc.acc) {
        u8& s = seen[x.a->id];
        if (sc.bad[x.a->id] || (x.a->imm != 4 && x.a->imm != 8) || !is_int_ty(x.i->mem)) s |= refused;
        else if (x.i->op == Op::Load && x.size == x.a->imm) s |= full_load;
        else if (x.i->op == Op::Store && x.size < x.a->imm) s |= narrow_store;
    }
    auto widens = [&](const Inst* a) { return a && seen[a->id] == (full_load | narrow_store); };
    if (none_of(sc.allocas, widens)) return false;
    struct Field {
        i32 at, size;
        Inst* v;
    };
    UnorderedMap<Inst*, Vec<Field>> fields;
    Vec<Inst*> written, out;
    Replacer rp(f);
    for (Block* b : f.blocks) {
        auto local = [&](const Inst* i) {
            if ((i->op != Op::Load && i->op != Op::Store) || usize(i->ops[0]->id) >= sc.n) return static_cast<Inst*>(nullptr);
            Inst* a = sc.slot[i->ops[0]->id];
            return widens(a) ? a : nullptr;
        };
        if (none_of(b->insts, local)) continue;
        out.clear();
        auto ob = IRBuilder(f).collect(b, out);
        auto extended = [&](Inst* v, i32 size, bool sign, Ty ty) {
            if (v->ty == Ty::I64 && size < 8) v = ob.make(Op::Trunc, Ty::I32, {v});
            if (size == 1) v = ob.make(sign ? Op::SExt8 : Op::ZExt8, Ty::I32, {v});
            if (size == 2) v = ob.make(sign ? Op::SExt16 : Op::ZExt16, Ty::I32, {v});
            return v->ty != ty ? ob.make(sign ? Op::SExt : Op::ZExt, ty, {v}) : v;
        };
        auto flush = [&](Inst* a) {
            Vec<Field>& fs = fields[a];
            if (fs.empty()) return;
            Ty w = a->imm == 8 ? Ty::I64 : Ty::I32;
            u64 kept = a->imm == 8 ? ~0ull : UINT32_MAX;
            Inst* sum = nullptr;
            auto join = [&](Inst* v) { sum = sum ? ob.make(Op::Or, w, {sum, v}) : v; };
            for (const Field& x : fs) {
                kept &= ~(((1ull << (8 * x.size)) - 1) << (8 * x.at));
                Inst* v = extended(x.v, x.size, false, w);
                join(x.at ? ob.make(Op::Shl, w, {v, ob.constant(w, 8 * x.at)}) : v);
            }
            if (kept) join(ob.make(Op::And, w, {ob.load(w, w, a), ob.constant(w, i64(kept))}));
            ob.store(w, a, sum);
            fs.clear();
        };
        for (Inst* i : b->insts) {
            Inst* a = local(i);
            if (is_terminator(i->op))
                for (Inst* x : written) flush(x);
            if (!a) {
                out.push_back(i);
                continue;
            }
            Vec<Field>& fs = fields[a];
            i32 at = i32(sc.off[i->ops[0]->id]), size = i32(ty_size(i->mem));
            auto same = [&](const Field& x) { return x.at == at && x.size == size; };
            auto overlaps = [&](const Field& x) { return x.at < at + size && at < x.at + x.size; };
            if (i->op == Op::Store) {
                if (size == a->imm) {
                    fs.clear();
                    if (size == 4) set_operand(i, 1, extended(i->ops[1], size, false, Ty::I32));
                    out.push_back(i);
                    continue;
                }
                erase_if(fs, [&](const Field& x) { return x.at >= at && x.at + x.size <= at + size; });
                if (any_of(fs, overlaps)) flush(a);
                if (!contains(written, a)) written.push_back(a);
                fs.push_back({at, size, i->ops[1]});
                continue;
            }
            auto hit = std::find_if(fs.begin(), fs.end(), same);
            Inst* v = hit != fs.end() ? hit->v : nullptr;
            if (!v) {
                if (any_of(fs, overlaps)) flush(a);
                Ty w = a->imm == 8 ? Ty::I64 : Ty::I32;
                v = ob.load(w, w, a);
                if (at) v = ob.make(Op::Shr, w, {v, ob.constant(w, 8 * at)});
            }
            rp.set(i, extended(v, size, i->mem_signed, i->ty));
        }
        b->set_insts(std::move(out));
        written.clear();
    }
    rp.apply(f);
    return promote_allocas(f);
}

static bool local_slot(const Inst* a, Ty mem) {
    if (a->op == Op::Alloca) return true;
    return a->op == Op::Add && a->ops[0]->op == Op::Alloca && a->ops[1]->is_const()
        && within(a->ops[1]->imm, ty_size(mem), 0, a->ops[0]->imm);
}
enum class Narrow : u8 { None, Signed, Unsigned };
static bool loadable_at(Inst* a, Ty mem, Ty ty, Narrow narrow, Block* b, usize pos, Inst** known = nullptr) {
    bool clobbered = false;
    if (known) *known = nullptr;
    for (int d = 0; d < 4 && b; ++d) {
        for (usize k = pos; k-- > 0;) {
            Inst* i = b->insts[k];
            if (i->op == Op::Call || i->op == Op::Syscall || (i->op == Op::VMem && !is_prefetch(i)))
                return local_slot(a, mem);
            if ((i->op == Op::Load || i->op == Op::Store) && i->ops[0] == a && i->mem == mem) {
                Inst* v = i->op == Op::Load ? i : i->ops[1];
                if (known && !clobbered && v->ty == ty
                    && (mem == ty || (mem == Ty::F32 && is_float_exact(v))
                        || (i->op == Op::Load && narrow == (i->mem_signed ? Narrow::Signed : Narrow::Unsigned))))
                    *known = v;
                return true;
            }
            if (i->op == Op::Store && (i->ops[0] == a || !(a->op == Op::Alloca && i->ops[0]->op == Op::Alloca)))
                clobbered = true;
            if (i->op == Op::MemCopy) clobbered = true;
        }
        b = b->preds.size() == 1 ? b->preds[0] : nullptr;
        if (b) pos = b->insts.size();
    }
    return local_slot(a, mem);
}
static bool loadable_choice(Inst* a, Ty mem, Ty ty, Narrow narrow, Block* b, usize pos, int depth = 0) {
    if (a->op == Op::Select && depth < 3 && (ty == Ty::I32 || ty == Ty::I64 || ty == Ty::F64))
        return loadable_choice(a->ops[1], mem, ty, narrow, b, pos, depth + 1)
            && loadable_choice(a->ops[2], mem, ty, narrow, b, pos, depth + 1);
    Inst* known;
    return local_slot(a, mem) || (loadable_at(a, mem, ty, narrow, b, pos, &known) && known);
}
static Inst* load_choice(Function& f, Ty ty, Ty mem, bool msigned, Narrow narrow, u8 tb, Inst* a, Block* b, usize& pos) {
    auto ib = IRBuilder(f).at(b, pos);
    if (a->op != Op::Select) {
        Inst* v;
        if (loadable_at(a, mem, ty, narrow, b, pos, &v) && v) return v;
        v = ib.load(ty, mem, a, msigned);
        v->tbaa = tb;
        return v;
    }
    Inst* c = a->ops[0];
    if (ty == Ty::F64) {
        Inst* x = load_choice(f, ty, mem, msigned, narrow, tb, a->ops[1], b, pos);
        Inst* y = load_choice(f, ty, mem, msigned, narrow, tb, a->ops[2], b, pos);
        if ((c->op == Op::FLt || c->op == Op::FGt)
            && ((c->ops[0] == x && c->ops[1] == y) || (c->ops[0] == y && c->ops[1] == x))) {
            bool lt = c->op == Op::FLt;
            return ib.make(lt == (c->ops[0] == x) ? Op::FMin : Op::FMax, Ty::F64, {x, y});
        }
        Inst* bits =
            ib.make(Op::Select, Ty::I64, {c, ib.make(Op::Bitcast, Ty::I64, {x}), ib.make(Op::Bitcast, Ty::I64, {y})});
        return ib.make(Op::Bitcast, Ty::F64, {bits});
    }
    Inst* x = load_choice(f, ty, mem, msigned, narrow, tb, a->ops[1], b, pos);
    Inst* y = load_choice(f, ty, mem, msigned, narrow, tb, a->ops[2], b, pos);
    return ib.make(Op::Select, ty, {c, x, y});
}

bool load_through_alloca_phis(Function& f) {
    bool changed = false;
    Replacer rp(f);
    for (Block* b : f.blocks) {
        for (usize k = 0; k < b->insts.size(); ++k) {
            Inst* i = b->insts[k];
            if (i->op != Op::Load || i->ops[0]->op != Op::Select) continue;
            Narrow narrow = i->mem_signed ? Narrow::Signed : Narrow::Unsigned;
            if (!loadable_choice(i->ops[0], i->mem, i->ty, narrow, b, k)) continue;
            usize at = k;
            Inst* v = load_choice(f, i->ty, i->mem, i->mem_signed, narrow, i->tbaa, i->ops[0], b, at);
            k = at;
            rp.set(i, v);
            kill(i);
        }
        if (b->insts.empty() || b->insts[0]->op != Op::Phi) continue;
        for (usize k = 0; k < b->insts.size(); ++k) {
            Inst* i = b->insts[k];
            if (has_side_effects(i->op)) break;
            if (i->op != Op::Load) continue;
            auto [p, off] = base_offset(i->ops[0], true, 1);
            if (p->op != Op::Phi || p->block != b) continue;
            bool ok = p->ops.size() == b->preds.size();
            bool all_allocas = true;
            for (Inst* a : p->ops)
                all_allocas = all_allocas && a->op == Op::Alloca && within(off, ty_size(i->mem), 0, a->imm);
            ok = ok && (off == 0 || all_allocas);
            for (usize e = 0; ok && !all_allocas && e < p->ops.size(); ++e) {
                Block* pred = b->preds[e];
                ok = !pred->insts.empty()
                  && loadable_choice(p->ops[e], i->mem, i->ty, Narrow::None, pred, pred->insts.size() - 1);
            }
            if (!ok) continue;
            Vec<Inst*> loads;
            for (usize e = 0; e < p->ops.size(); ++e) {
                Block* pred = b->preds[e];
                usize at = pred->insts.size() - 1;
                Inst* a = p->ops[e];
                if (off) a = IRBuilder(f).at(pred, at).offset(a, off);
                loads.push_back(load_choice(f, i->ty, i->mem, i->mem_signed, Narrow::None, i->tbaa, a, pred, at));
            }
            i->op = Op::Phi;
            set_operands(i, loads.begin(), loads.end());
            i->mem = Ty::None;
            i->mem_signed = false;
            b->erase_at(k);
            b->insert_at(0, i);
            changed = true;
        }
    }
    if (rp.apply(f, true)) changed = true;
    return changed;
}

namespace {
struct JoinTails {
    static constexpr usize window = 16;
    struct Span {
        u32 epoch = 0;
        i32 begin = 0, end = 0;
        bool through = false;
    };
    Vec<Inst*> pool;
    Vec<Span>& spans;
    u32 epoch;
    struct Made {
        Inst* phi;
        Inst* addr;
        Ty mem;
    };
    Vec<Made> made;
    Function* fn = nullptr;
    Vec<Inst*> consts;
    Inst* constant(Ty ty, i64 v) {
        v = const_imm(ty, v);
        for (Inst* c : consts)
            if (c->ty == ty && c->imm == v) return c;
        Inst* c = fn->new_inst(Op::Const, ty);
        c->imm = v;
        Block* e = fn->blocks[0];
        usize k = e->count_leading(Op::Arg);
        e->insert_at(k, c);
        consts.push_back(c);
        return c;
    }
    const Span& scan(Block* b) {
        Span& sp = spans[b->id];
        if (sp.epoch == epoch) return sp;
        sp.epoch = epoch;
        sp.begin = i32(pool.size());
        usize n = b->insts.size(), k = n;
        bool stopped = false;
        while (k-- > 0 && n - k <= window) {
            Inst* i = b->insts[k];
            if (i->op == Op::Store || i->op == Op::Load) {
                pool.push_back(i);
            } else if (writes_unknown_memory(i)) {
                stopped = true;
                break;
            }
        }
        sp.through = !stopped && n <= window;
        sp.end = i32(pool.size());
        return sp;
    }
    Inst* made_at(const Inst* q, const Inst* l, BaseOffset<Inst> at) const {
        if (q->ty != l->ty) return nullptr;
        for (auto [p, a, mem] : made)
            if (p == q) {
                BaseOffset<Inst> s = base_offset(a, false, 1);
                return mem == l->mem && s.base == at.base && s.off == at.off ? a : nullptr;
            }
        return nullptr;
    }
};
}

static Inst* join_fwd_value_at_end(JoinTails& t, Block* p, Block* join, const Inst* l, BaseOffset<Inst> at, int steps = 0,
                             int* splits = nullptr) {
    int no_splits = 2;
    if (!splits) splits = &no_splits;
    for (; steps < 8; ++steps) {
        if (p == join && steps > 0) return nullptr;
        const JoinTails::Span& sp = t.scan(p);
        for (i32 k = sp.begin; k < sp.end; ++k) {
            Inst* i = t.pool[k];
            if (i->op == Op::Phi) {
                if (t.made_at(i, l, at)) return i;
                continue;
            }
            BaseOffset<Inst> s = base_offset(i->ops[0], false, 1);
            if (i->op == Op::Store && !i->lifetime && i->ops[1]->op == Op::Const && s.base == at.base
                && s.off == at.off && l->mem != l->ty && is_int_ty(l->mem) && is_int_ty(l->ty) && is_int_ty(i->mem)
                && is_int_ty(i->ops[1]->ty)
                && ty_size(i->mem) >= ty_size(l->mem) && !tbaa_disjoint(i, l)) {
                u32 bits = 8 * ty_size(l->mem);
                u64 v = u64(i->ops[1]->imm) & ((u64{1} << bits) - 1);
                if (l->mem_signed && (v >> (bits - 1))) v |= ~u64{0} << bits;
                return t.constant(l->ty, i64(v));
            }
            bool same = s.base == at.base && s.off == at.off && i->mem == l->mem;
            if (same && i->op == Op::Store && !i->lifetime && i->ops[1]->ty == l->ty
                && (l->mem == l->ty || is_float_exact(i->ops[1])))
                return i->ops[1];
            if (same && i->op == Op::Load && i->ty == l->ty && i->mem_signed == l->mem_signed) return p == join ? nullptr : i;
            if (i->op == Op::Store && !tbaa_disjoint(i, l)
                && (s.base != at.base
                    || (s.off < at.off + i64(ty_size(l->mem))
                        && at.off < s.off + i64(ty_size(i->mem)))))
                return nullptr;
        }
        if (!sp.through) return nullptr;
        if (!t.made.empty())
            for (Inst* q : p->phis())
                if (t.made_at(q, l, at)) return q;
        if (p->preds.size() != 1) {
            if (p->preds.empty() || p->preds.size() > 4 || *splits == 0 || p == join) return nullptr;
            --*splits;
            Inst* vals[4];
            bool same = true;
            for (usize j = 0; j < p->preds.size(); ++j) {
                Block* q = p->preds[j];
                Inst* w = q->rpo < p->rpo ? join_fwd_value_at_end(t, q, join, l, at, steps + 1, splits) : nullptr;
                if (!w) return nullptr;
                vals[j] = w;
                same &= w == vals[0];
            }
            if (same) return vals[0];
            Inst* phi = t.fn->new_inst(Op::Phi, l->ty);
            for (usize j = 0; j < p->preds.size(); ++j) add_operand(phi, vals[j]);
            p->insert_at(0, phi);
            return phi;
        }
        p = p->preds[0];
    }
    return nullptr;
}

static bool join_fwd_apart(const Inst* s, const Inst* l) {
    if (tbaa_disjoint(s, l)) return true;
    BaseOffset<Inst> a = base_offset(s->ops[0], false, 1), b = base_offset(l->ops[0], false, 1);
    if (a.base == b.base)
        return a.off + i64(ty_size(s->mem)) <= b.off || b.off + i64(ty_size(l->mem)) <= a.off;
    return a.base->op == Op::Alloca && b.base->op == Op::Alloca;
}

static bool join_fwd_traps_before(const Block* b, usize k) {
    for (usize j = 0; j < k; ++j)
        if (div_may_trap(b->insts[j])) return true;
    return false;
}

static Inst* join_fwd_load_at_end(Function& f, Block* p, const Inst* l) {
    Inst* e = f.new_inst(Op::Load, l->ty);
    set_operands(e, {l->ops[0]});
    e->mem = l->mem;
    e->mem_signed = l->mem_signed;
    e->tbaa = l->tbaa;
    e->boolean = l->boolean;
    p->insert_before_terminator(e);
    return e;
}

static void join_fwd_make_phi(Block* b, usize k, const Vec<Inst*>& vals) {
    Inst* l = b->insts[k];
    l->op = Op::Phi;
    truncate_operands(l, 0);
    for (Inst* v : vals) add_operand(l, v);
    l->mem = Ty::None;
    l->mem_signed = false;
    l->tbaa = 0;
    l->boolean = false;
    b->erase_at(k);
    b->insert_at(0, l);
}

[[gnu::noinline]] static bool join_fwd_forward_load(Function& f, JoinTails& t, Vec<Inst*>& vals, Block* b, usize k,
                                               bool header) {
    Inst* l = b->insts[k];
    Inst* a = l->ops[0];
    BaseOffset<Inst> at = base_offset(a, false, 1);
    if (t.spans.size() < f.blocks.size()) t.spans.resize(f.blocks.size());
    vals.clear();
    bool back_edge_stores = false, missing = false;
    for (Block* p : b->preds) {
        Inst* v = join_fwd_value_at_end(t, p, b, l, at);
        if (!v && (p->rpo >= b->rpo || p->succs.size() != 1)) return false;
        if (!v && !header && (missing || arch_info.arch != Arch::A64)) return false;
        back_edge_stores |= v && p->rpo >= b->rpo && v->op != Op::Load
            && none_of(t.made, [v](auto& m) { return m.phi == v; });
        missing |= !v;
        vals.push_back(v);
    }
    if (missing && ((header && !back_edge_stores) || join_fwd_traps_before(b, k))) return false;
    if (!header)
        for (const Inst* v : vals) {
            if (!v || v->op != Op::Load || !v->block) continue;
            if (b->rpo - v->block->rpo > 64) return false;
            for (i32 r = v->block->rpo; r < b->rpo; ++r) {
                const Block* x = f.blocks[r];
                bool after = x != v->block;
                for (const Inst* i : x->insts) {
                    if (after && (i->op == Op::Call || i->op == Op::Syscall)) return false;
                    after |= i == v;
                }
            }
        }
    for (usize j = 0; j < vals.size(); ++j)
        if (!vals[j]) vals[j] = join_fwd_load_at_end(f, b->preds[j], l);
    if (l->mem == l->ty || l->mem == Ty::F32) t.made.push_back({l, a, l->mem});
    join_fwd_make_phi(b, k, vals);
    return true;
}

[[gnu::noinline]] static bool join_fwd_forward_packet(Function& f, JoinTails& t, Vec<Inst*>& vals, Block* b, usize k) {
    Inst* l = b->insts[k];
    BaseOffset<Inst> at = base_offset(l->ops[0], false, 1);
    if (t.spans.size() < f.blocks.size()) t.spans.resize(f.blocks.size());
    usize np = b->preds.size();
    for (Ty m : {Ty::F64, Ty::F32}) {
        usize n = m == Ty::F64 ? 2 : 4;
        i64 w = i64(ty_size(m));
        Inst probe{};
        probe.op = Op::Load;
        probe.ty = Ty::F64;
        probe.mem = m;
        probe.tbaa = l->tbaa;
        vals.clear();
        vals.resize(np * 4, nullptr);
        bool stored_back = false, load_made = false, ok = true;
        for (usize j = 0; j < np && ok; ++j) {
            Block* p = b->preds[j];
            bool all = true, stored = false;
            for (usize q = 0; q < n && all; ++q) {
                Inst* v = join_fwd_value_at_end(t, p, b, &probe, {at.base, at.off + i64(q) * w});
                all = v != nullptr;
                stored |= v && v->op != Op::Load && v->op != Op::Phi;
                vals[j * 4 + q] = v;
            }
            bool back = p->rpo >= b->rpo;
            if (all && stored) {
                stored_back |= back;
            } else {
                if (p->succs.size() != 1 || (!all && back)) ok = false;
                vals[j * 4] = nullptr;
                load_made = true;
            }
        }
        if (!ok || !stored_back || (load_made && join_fwd_traps_before(b, k))) continue;
        Vec<Inst*> phis;
        for (usize j = 0; j < np; ++j) {
            Block* p = b->preds[j];
            if (!vals[j * 4]) {
                phis.push_back(join_fwd_load_at_end(f, p, l));
                continue;
            }
            auto add = [&](Op op, Ty ty) {
                Inst* x = f.new_inst(op, ty);
                p->insert_before_terminator(x);
                return x;
            };
            auto lane = [&](Inst* x) {
                if (m == Ty::F32) {
                    Inst* tr = add(Op::FTrunc, Ty::F32);
                    set_operands(tr, {x});
                    x = tr;
                }
                Inst* sp = add(Op::Splat, Ty::V128);
                sp->mem = m;
                sp->imm = splat_low_any;
                set_operands(sp, {x});
                return sp;
            };
            auto unpack = [&](Inst* x, Inst* y, i64 enc) {
                Inst* u = add(Op::VOp, Ty::V128);
                u->imm = enc;
                set_operands(u, {x, y});
                return u;
            };
            Inst* const* v = &vals[j * 4];
            Inst* s[4] = {};
            for (usize q = 0; q < n; ++q) s[q] = lane(v[q]);
            if (n == 2) {
                phis.push_back(unpack(s[0], s[1], 0x14));
            } else {
                Inst* lo = unpack(s[0], s[1], x86_vop_unpcklps);
                Inst* hi = unpack(s[2], s[3], x86_vop_unpcklps);
                phis.push_back(unpack(lo, hi, 0x14));
            }
        }
        join_fwd_make_phi(b, k, phis);
        return true;
    }
    return false;
}

namespace {
bool reload_arith(Op op) { return is_int_alu(op) || op == Op::Mul; }
bool reload_same(const Inst* x, const Inst* y, const Block* b, usize j, int depth = 0) {
    if (x->block != b) return same_value(x, y);
    if (x->op == Op::Phi) return same_value(x->ops[j], y);
    if (depth > 2 || !reload_arith(x->op) || x->op != y->op || x->ty != y->ty || x->ops.size() != y->ops.size())
        return false;
    bool all = true;
    for (usize k = 0; k < x->ops.size() && all; ++k) all = reload_same(x->ops[k], y->ops[k], b, j, depth + 1);
    return all || (x->ops.size() == 2 && is_commutative(x->op) && reload_same(x->ops[0], y->ops[1], b, j, depth + 1)
                   && reload_same(x->ops[1], y->ops[0], b, j, depth + 1));
}
bool reload_invariant(const Inst* x, const Block* b, int depth = 0) {
    if (x->block != b) return true;
    if (depth > 2 || !reload_arith(x->op)) return false;
    for (const Inst* o : x->ops)
        if (!reload_invariant(o, b, depth + 1)) return false;
    return true;
}
bool reload_match(const Inst* l, const Inst* i, const Block* b, usize j) {
    return i->op == Op::Load && i != l && i->ty == l->ty && i->mem == l->mem && i->mem_signed == l->mem_signed
        && reload_same(l->ops[0], i->ops[0], b, j);
}
Inst* reload_loaded(const Inst* l, Block* p, const Block* b, usize j) {
    for (int steps = 0; steps < 4; ++steps) {
        for (usize k = p->insts.size(); k-- > 0;) {
            Inst* i = p->insts[k];
            if (reload_match(l, i, b, j)) return i;
            if (has_side_effects(i->op) && k + 1 != p->insts.size()) return nullptr;
        }
        if (p->preds.size() != 1 || p == b) return nullptr;
        p = p->preds[0];
    }
    return nullptr;
}
bool reload_address_chain(Inst* a, const Block* s, Vec<Inst*>& chain) {
    if (a->block != s || contains(chain, a)) return true;
    if (a->op == Op::Phi || !reload_arith(a->op) || chain.size() == 3) return false;
    for (Inst* o : a->ops)
        if (!reload_address_chain(o, s, chain)) return false;
    chain.push_back(a);
    return true;
}
Inst* reload_movable(const Inst* l, const Block* s, const Block* b, usize j, Vec<Inst*>& chain) {
    for (usize k = 0; k < s->insts.size() && k < 12; ++k) {
        Inst* i = s->insts[k];
        if (reload_match(l, i, b, j)) {
            chain.clear();
            return reload_address_chain(i->ops[0], s, chain) ? i : nullptr;
        }
        Op op = i->op;
        if (has_side_effects(op) || is_div(op)) return nullptr;
    }
    return nullptr;
}
bool reload_tested(const Block* b, const Inst* l) {
    const Inst* t = b->terminator();
    const Inst* c = t && t->op == Op::CondBr ? t->ops[0] : nullptr;
    return c && is_int_compare(c->op) && c->block == b && c->ops.size() == 2 && (c->ops[0] == l || c->ops[1] == l);
}
bool reload_retested(const Block* b, const Inst* l, const Vec<Inst*>& vals) {
    const Inst* c = b->terminator()->ops[0];
    const Inst* x = c->ops[0] == l ? c->ops[1] : c->ops[0];
    if (x->block == b && x->op != Op::Phi) return false;
    for (usize j = 0; j < b->preds.size(); ++j) {
        const Inst* t = b->preds[j]->terminator();
        if (t && t->op == Op::CondBr && compares_pair(t->ops[0], vals[j], x->block == b ? x->ops[j] : x)) return true;
    }
    return false;
}
bool reload_unwritten(const Block* p, const Block* b) {
    const Block* work[16];
    usize n = 0;
    for (const Block* q : b->preds) {
        if (q == p || std::find(work, work + n, q) != work + n) continue;
        if (n == 16) return false;
        work[n++] = q;
    }
    for (usize w = 0; w < n; ++w) {
        for (const Inst* i : work[w]->insts)
            if (has_side_effects(i->op) && i != work[w]->terminator()) return false;
        for (const Block* q : work[w]->preds) {
            if (q == p || std::find(work, work + n, q) != work + n) continue;
            if (n == 16 || q == b) return false;
            work[n++] = q;
        }
    }
    return true;
}
int reload_ext_width(Op op) {
    return op == Op::ZExt8 || op == Op::SExt8 ? 8 : op == Op::ZExt16 || op == Op::SExt16 ? 16 : 0;
}
const Inst* reload_peel(const Inst* i, int need) {
    for (int w; need && (w = reload_ext_width(i->op)) && w >= need;) i = i->ops[0];
    return i;
}
struct ReloadTree {
    const Block* b;
    usize j;
    const Inst* l;
    const Inst* v;
    int bits;
    bool alike(const Inst* x, const Inst* y, int need, int depth) const {
        if (x == l) return need && need <= bits && reload_peel(v, need) == reload_peel(y, need);
        if (x->block != b || x->op == Op::Phi) {
            const Inst* a = x->block == b ? x->ops[j] : x;
            return same_value(a, y) || (need && same_value(reload_peel(a, need), reload_peel(y, need)));
        }
        if (depth > 3 || !reload_arith(x->op)) return false;
        if (need) y = reload_peel(y, need);
        int wide = reload_ext_width(x->op);
        if (wide && need && wide >= need) return alike(x->ops[0], y, need, depth + 1);
        if (x->op != y->op || x->ty != y->ty || x->ops.size() != y->ops.size()) return false;
        if (wide) return alike(x->ops[0], y->ops[0], wide, depth + 1);
        Op op = x->op;
        bool low = op == Op::Add || op == Op::Sub || op == Op::Mul || op == Op::And || op == Op::Or || op == Op::Xor
            || op == Op::Shl;
        if (need && !low) return false;
        auto operands = [&](usize a, usize c) {
            int n1 = op == Op::Shl ? 0 : need;
            return x->ops.size() == 1 ? alike(x->ops[0], y->ops[0], need, depth + 1)
                                      : alike(x->ops[0], y->ops[a], need, depth + 1) && alike(x->ops[1], y->ops[c], n1, depth + 1);
        };
        if (x->ops.size() > 2) return false;
        return operands(0, 1) || (x->ops.size() == 2 && is_commutative(op) && operands(1, 0));
    }
};
Inst* reload_loaded_bytes(const Inst* l, Block* p, const Block* b, usize j, bool& ext) {
    for (int steps = 0; steps < 4 && p != b; ++steps) {
        for (usize k = p->insts.size(); k-- > 0;) {
            Inst* i = p->insts[k];
            if (i->op == Op::Load && i->ty == l->ty && i->mem == l->mem && reload_same(l->ops[0], i->ops[0], b, j)) {
                ext = i->mem_signed != l->mem_signed;
                return i;
            }
            if (has_side_effects(i->op) && k + 1 != p->insts.size()) return nullptr;
        }
        if (p->preds.size() != 1) return nullptr;
        p = p->preds[0];
    }
    return nullptr;
}
Inst* reload_computed(const Inst* x, Block* p, const ReloadTree& t) {
    for (int steps = 0; steps < 4 && p != t.b; ++steps) {
        for (usize k = p->insts.size(); k-- > 0;) {
            Inst* i = p->insts[k];
            if (i->op == x->op && t.alike(x, i, 0, 0)) return i;
        }
        if (p->preds.size() != 1) return nullptr;
        p = p->preds[0];
    }
    return nullptr;
}
bool reload_phi_address(const Inst* l, const Block* b) {
    const Inst* a = l->ops[0];
    return a->block == b && (a->op == Op::Phi || (a->op == Op::Add && a->ops[0]->op == Op::Phi && a->ops[0]->block == b));
}
bool reload_reads(const Inst* x, const Block* b, const Vec<Inst*>& from, int depth = 0) {
    for (const Inst* o : x->ops)
        if (contains(from, o) || (o->block == b && o->op != Op::Phi && depth < 2 && reload_reads(o, b, from, depth + 1)))
            return true;
    return false;
}
bool reload_joined(Block* b) {
    for (const Block* p : b->preds)
        if (p == b) return false;
    bool changed = false;
    Vec<Inst*> vals, loads, from, raw;
    for (usize k = 0; k < b->insts.size() && k < 12; ++k) {
        Inst* l = b->insts[k];
        if (l->op == Op::Phi) continue;
        if (has_side_effects(l->op) || is_div(l->op)) break;
        if (l->op != Op::Load || (l->ty != Ty::I32 && l->ty != Ty::I64) || (l->mem != Ty::I8 && l->mem != Ty::I16)
            || !reload_phi_address(l, b))
            continue;
        loads.assign(b->preds.size(), nullptr);
        bool all = true, ext = false;
        for (usize j = 0; j < b->preds.size() && all; ++j) {
            bool e = false;
            all = (loads[j] = reload_loaded_bytes(l, b->preds[j], b, j, e)) != nullptr;
            ext |= e;
        }
        if (!all) continue;
        int bits = l->mem == Ty::I8 ? 8 : l->mem == Ty::I16 ? 16 : 0;
        if (ext && !bits) continue;
        from.assign(1, l);
        raw.assign(ext ? 1 : 0, l);
        if (!ext) {
            join_fwd_make_phi(b, k, loads);
            changed = true;
        }
        for (int round = 0; round < 2; ++round) {
            usize had = from.size();
            for (usize q = 0; q < b->insts.size() && q < 24; ++q) {
                Inst* x = b->insts[q];
                if (x->op == Op::Phi || !reload_arith(x->op) || !reload_reads(x, b, from)) continue;
                if (ext && !reload_ext_width(x->op) && reload_reads(x, b, raw)) continue;
                vals.assign(b->preds.size(), nullptr);
                bool every = true;
                for (usize j = 0; j < b->preds.size() && every; ++j)
                    every = (vals[j] = reload_computed(x, b->preds[j], {b, j, ext ? l : nullptr, loads[j], bits}))
                        != nullptr;
                if (!every) continue;
                join_fwd_make_phi(b, q, vals);
                from.push_back(x);
                changed = true;
            }
            if (from.size() == had) break;
        }
        if (!ext) k = 0;
    }
    return changed;
}
void reload_move(Inst* i, Block* s, Block* p) {
    Vec<Inst*> chain;
    reload_address_chain(i->ops[0], s, chain);
    chain.push_back(i);
    for (Inst* x : chain) {
        s->erase_at(s->index_of(x));
        p->insert_before_terminator(x);
    }
}
}

bool phi_join_reloads(Function& f, bool loops) {
    auto candidate = [](const Block* b) {
        if (b->preds.size() < 2 || b->preds.size() > 8) return false;
        const Inst* t = b->terminator();
        const Inst* c = t && t->op == Op::CondBr ? t->ops[0] : nullptr;
        return c && c->block == b && is_int_compare(c->op) && c->ops.size() == 2
            && ((c->ops[0]->op == Op::Load && c->ops[0]->block == b) || (c->ops[1]->op == Op::Load && c->ops[1]->block == b));
    };
    auto joined = [](const Block* b) {
        if (b->preds.size() < 2 || b->preds.size() > 8 || b->insts[0]->op != Op::Phi || !loop_header(b))
            return false;
        for (usize k = 1; k < b->insts.size() && k < 16; ++k) {
            const Inst* l = b->insts[k];
            if (l->op == Op::Phi) continue;
            if (has_side_effects(l->op)) return false;
            if (l->op != Op::Load) continue;
            const Inst* a = l->ops[0];
            if (a->block == b && (a->op == Op::Phi || (a->op == Op::Add && a->ops[0]->op == Op::Phi && a->ops[0]->block == b)))
                return true;
        }
        return false;
    };
    if (loops) {
        compute_rpo(f);
        for (Block* b : f.blocks)
            if (joined(b)) reload_joined(b);
    }
    if (none_of(f.blocks, candidate)) return false;
    bool changed = false, doms = false;
    compute_rpo(f);
    Vec<Inst*> vals;
    Vec<Pair<Inst*, Block*>> moves;
    Vec<Inst*> chain;
    for (usize bi = 0; bi < f.blocks.size(); ++bi) {
        Block* b = f.blocks[bi];
        if (!candidate(b)) continue;
        bool header = loop_header(b);
        if (header) continue;
        for (int round = 0; round < 2; ++round) {
            bool made = false;
            for (usize k = 0; k < b->insts.size() && k < 8; ++k) {
                Inst* l = b->insts[k];
                if (l->op == Op::Phi) continue;
                if (has_side_effects(l->op) || is_div(l->op)) break;
                if (l->op != Op::Load || (l->ty != Ty::I32 && l->ty != Ty::I64) || !reload_tested(b, l)) continue;
                vals.assign(b->preds.size(), nullptr);
                moves.assign(b->preds.size(), {nullptr, nullptr});
                bool all = true;
                for (usize j = 0; j < b->preds.size(); ++j) {
                    Block* p = b->preds[j];
                    if ((vals[j] = reload_loaded(l, p, b, j))) continue;
                    Inst* t = p->terminator();
                    Block* s = t && t->op == Op::CondBr && p->succs.size() == 2 ? p->succs[p->succs[0] == b ? 1 : 0]
                                                                                 : nullptr;
                    Inst* m = s && s != b && s->preds.size() == 1 ? reload_movable(l, s, b, j, chain) : nullptr;
                    if (m) vals[j] = m, moves[j] = {m, s};
                    all &= m != nullptr;
                }
                if (all) {
                    if (!reload_retested(b, l, vals)) continue;
                    for (usize j = 0; j < moves.size(); ++j)
                        if (moves[j].first && moves[j].first->block == moves[j].second)
                            reload_move(moves[j].first, moves[j].second, b->preds[j]);
                    join_fwd_make_phi(b, k, vals);
                    made = true;
                    continue;
                }
                if (!reload_invariant(l->ops[0], b)) continue;
                for (usize j = 0; j < moves.size(); ++j) {
                    Block* p = b->preds[j];
                    if (!moves[j].first) continue;
                    if (!doms) compute_dominators(f), doms = true;
                    if (!dominates(p, b) || !reload_unwritten(p, b)) continue;
                    reload_move(moves[j].first, moves[j].second, p);
                    vals.assign(b->preds.size(), moves[j].first);
                    join_fwd_make_phi(b, k, vals);
                    made = true;
                    break;
                }
            }
            changed |= made;
            if (!made) break;
        }
    }
    return changed;
}

bool forward_stores_through_joins(Function& f) {
    bool changed = false;
    Vec<Inst*> vals;
    thread_local Vec<JoinTails::Span> spans;
    thread_local u32 epoch = 0;
    JoinTails tails{.pool = {}, .spans = spans, .epoch = ++epoch, .made = {}, .fn = &f};
    compute_rpo(f);
    for (Block* b : f.blocks) {
        if (b->preds.size() < 2) continue;
        bool header = loop_header(b);
        Inst* passed[4];
        usize npassed = 0;
        for (usize k = 0, n = min<usize>(b->insts.size(), 32); k < n; ++k) {
            Inst* l = b->insts[k];
            Op op = l->op;
            if (op == Op::Phi) continue;
            if (op == Op::Store && npassed < 4) {
                passed[npassed++] = l;
                continue;
            }
            if (op == Op::Load && npassed) {
                bool apart = true;
                for (usize j = 0; j < npassed && apart; ++j) apart = join_fwd_apart(passed[j], l);
                if (!apart) continue;
            }
            if (op == Op::Load && l->ty == Ty::V128) {
                if (header && target_has_vec128_int && l->mem == Ty::V128 && l->ops[0]->block != b)
                    changed |= join_fwd_forward_packet(f, tails, vals, b, k);
            } else if (op == Op::Load && k < 8) {
                if (((l->ty == l->mem && (l->ty == Ty::I32 || l->ty == Ty::I64 || l->ty == Ty::F64 || l->ty == Ty::F32))
                     || (l->ty == Ty::F64 && l->mem == Ty::F32)
                     || ((l->ty == Ty::I32 || l->ty == Ty::I64) && is_int_ty(l->mem) && l->mem != l->ty))
                    && l->ops[0]->block != b)
                    changed |= join_fwd_forward_load(f, tails, vals, b, k, header) && header;
            } else if (has_side_effects(op)) {
                break;
            }
        }
    }
    return changed;
}

static constexpr i64 lane_blend(bool ymm) {
    i64 vpblendd = 0x02 | 2 << vop_map_shift | vop_vex | vop_l256 | vop_d256 | vop_x256 | vop_y256;
    return (ymm ? vpblendd : 0x0E | 2 << vop_map_shift) | vop_has_imm;
}

bool vector_lane_accesses(const Module& m, Function& f) {
    if constexpr (!target_has_vec128_int) return false;
    if (!m.gnu_vectors || f.is_runtime) return false;
    u64 isa = f.low_isa ? f.low_isa : isa_of(m.isa, f);
    auto cand = [](const Inst* i) { return i->op == Op::Alloca && (i->imm == 16 || i->imm == 32 || i->imm == 64); };
    if (!(target_has_neon || (isa & Sse41)) || !any_of(f.blocks[0]->insts, cand)) return false;
    bool vec = false;
    for (const Inst* i : insts_of(f)) {
        if (i->op == Op::Syscall) return false;
        vec |= (i->op == Op::Load || i->op == Op::Store) && is_ivec_ty(i->mem);
    }
    if (!vec) return false;
    usize n = usize(f.next_id);
    Vec<Inst*> base(n, nullptr);
    Vec<i64> off(n, 0), width(n, 0);
    Vec<u8> scalar(n, 0);
    for (Inst* i : f.blocks[0]->insts)
        if (cand(i)) base[i->id] = i;
    for (Inst* i : insts_of(f))
        if (i->op == Op::Add && i->ops[0]->op == Op::Alloca && base[i->ops[0]->id] && i->ops[1]->is_const())
            base[i->id] = i->ops[0], off[i->id] = i->ops[1]->imm;
    struct Acc {
        Inst *i, *a;
        i64 at;
    };
    Vec<Acc> acc;
    for (Inst* i : insts_of(f))
        for (usize k = 0; k < i->ops.size(); ++k) {
            Inst* o = i->ops[k];
            if (usize(o->id) >= n || !base[o->id]) continue;
            Inst* a = base[o->id];
            if (i->op == Op::Add && k == 0 && o == a && base[i->id] == a) continue;
            if ((i->op == Op::Load || i->op == Op::Store) && k == 0) acc.push_back({i, a, off[o->id]});
            else width[a->id] = -1;
        }
    for (const Acc& x : acc) {
        i64& w = width[x.a->id];
        i64 s = ty_size(x.i->mem);
        if (w < 0) continue;
        if (is_ivec_ty(x.i->mem)) {
            if ((w && w != s) || x.at % s || x.at + s > x.a->imm) w = -1;
            else w = s;
        } else if (x.i->mem == Ty::None || is_vec_ty(x.i->mem) || x.at % s || x.at + s > x.a->imm) {
            w = -1;
        } else {
            scalar[x.a->id] = 1;
        }
    }
    for (const Acc& x : acc) {
        i64 w = width[x.a->id], s = ty_size(x.i->mem);
        if (w > 0 && x.i->op == Op::Store && !is_ivec_ty(x.i->mem)
            && (s < 2 || w == 64 || (w == 32 && (s < 4 || !(isa & Avx2)))))
            width[x.a->id] = -1;
    }
    Replacer rep(f);
    bool any = false;
    for (const Acc& x : acc) {
        Inst *i = x.i, *a = x.a;
        i64 w = width[a->id], s = ty_size(i->mem);
        if (w <= 0 || !scalar[a->id] || is_ivec_ty(i->mem)) continue;
        Ty vt = w == 64 ? Ty::V512 : w == 32 ? Ty::V256 : Ty::V128;
        IRBuilder b = IRBuilder(f).before(i);
        i64 pb = x.at / w * w, r = x.at - pb;
        Inst* p = b.offset(a, pb);
        Inst* v = b.load(vt, vt, p);
        bool fp = i->mem == Ty::F32 || i->mem == Ty::F64;
        Ty it = s == 8 ? Ty::I64 : Ty::I32;
        if (i->op == Op::Load) {
            Inst* c = v;
            if (w > 16) {
                i64 q = r / 16;
                c = b.make(Op::VOp, Ty::V128, {v});
                c->imm = w == 32 ? (q ? x86_vop_high128 : x86_vop_low128)
                                 : 0x39 | 2 << vop_map_shift | vop_evex | vop_l512 | vop_x512 | vop_rev | vop_has_imm
                        | q << vop_imm_shift;
            }
            i64 j = r % 16 / s;
            Inst* e = b.make(Op::VToInt, it, {c});
            e->imm = j == 0 && s >= 4 ? i64(s == 8 ? VToIntKind::Low64 : VToIntKind::Low32)
                                      : i64(VToIntKind::Extract) | j << 8 | s << 16;
            if (fp) {
                e = b.make(Op::Bitcast, i->mem, {e});
                if (i->ty != i->mem) e = b.make(Op::FExt, i->ty, {e});
            } else {
                if (s == 1) e = b.make(i->mem_signed ? Op::SExt8 : Op::ZExt8, Ty::I32, {e});
                if (s == 2) e = b.make(i->mem_signed ? Op::SExt16 : Op::ZExt16, Ty::I32, {e});
                if (i->ty == Ty::I64 && it == Ty::I32) e = b.make(i->mem_signed ? Op::SExt : Op::ZExt, Ty::I64, {e});
            }
            rep.set(i, e);
        } else {
            Inst* x0 = i->ops[1];
            if (i->mem == Ty::F32 && x0->ty == Ty::F64) x0 = b.make(Op::FTrunc, Ty::F32, {x0});
            if (!fp && s <= 4 && x0->ty == Ty::I64) x0 = b.make(Op::Trunc, Ty::I32, {x0});
            if (s == 2)
                x0 = b.make(Op::Mul, Ty::I32, {b.make(Op::ZExt16, Ty::I32, {x0}), b.constant(Ty::I32, 0x10001)});
            Inst* sp = b.make(Op::Splat, vt, {x0});
            sp->mem = fp ? i->mem : s == 8 ? Ty::I64 : Ty::I32;
            i64 unit = w == 16 ? 2 : 4, mask = ((i64{1} << (s / unit)) - 1) << (r / unit);
            Inst* bl = b.make(Op::VOp, vt, {v, sp});
            bl->imm = lane_blend(w == 32) | mask << vop_imm_shift;
            b.store(vt, p, bl);
        }
        i->dead = true;
        any = true;
    }
    if (any) rep.apply(f, true);
    return any;
}

bool vector_from_lane_loads(Function& f) {
    Replacer rep(f);
    bool any = false;
    for (Block* b : f.blocks)
        for (usize k = 0; k < b->insts.size(); ++k) {
            Inst* last = b->insts[k];
            if (last->op != Op::VOp || (last->ty != Ty::V128 && last->ty != Ty::V256)) continue;
            bool ymm = last->ty == Ty::V256;
            i64 unit = ymm ? 4 : 2, code = lane_blend(ymm), mask_bits = 0xFFLL << vop_imm_shift;
            if ((last->imm & ~mask_bits) != code) continue;
            u32 have = 0;
            Inst* base = nullptr;
            i64 start = 0;
            Inst* loads[16];
            usize nl = 0;
            Inst* c = last;
            for (; have != 0xFF && c->op == Op::VOp && (c->imm & ~mask_bits) == code && c->block == b; c = c->ops[0]) {
                u32 m = u32(c->imm >> vop_imm_shift) & 0xFF & ~have;
                if (!m) continue;
                Inst* s = c->ops[1];
                Inst* l = s->op == Op::Splat ? s->ops[0] : s;
                if (l->op == Op::Trunc || l->op == Op::FTrunc) l = l->ops[0];
                i64 w = ty_size(s->mem);
                if (s->op != Op::Splat || s->imm || l->op != Op::Load || l->block != b || ty_size(l->mem) != w || w % unit
                    || nl == 16)
                    break;
                auto [lb, lo] = base_offset(l->ops[0]);
                for (u32 p = 0; p < 8; ++p)
                    if (m >> p & 1) {
                        i64 at = lo - p * unit / w * w;
                        if (!base) base = lb, start = at;
                        if (lb != base || at != start) m = 0;
                    }
                if (!m) break;
                have |= m;
                loads[nl++] = l;
            }
            if (have != 0xFF) continue;
            usize seen = 0, j = k;
            while (seen < nl && j-- > 0 && k - j <= 64 && !has_side_effects(b->insts[j]->op))
                seen += usize(std::count(loads, loads + nl, b->insts[j]));
            if (seen < nl) continue;
            IRBuilder ib = IRBuilder(f).before(last);
            rep.set(last, ib.load(last->ty, last->ty, ib.offset(base, start)));
            k = b->index_of(last);
            any = true;
        }
    if (any) rep.apply(f);
    return any;
}

}
