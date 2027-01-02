// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "ir/alias.h"
#include "ir/builder.h"
#include "ir/cfg.h"
#include "ir/passes.h"

namespace Ftl::IR {

namespace {

constexpr u64 all_bytes = ~u64{0};
constexpr i64 search_steps = 24;

struct LocalAccess {
    enum Kind : u8 { Read, Write, ReadEscaped };
    Kind kind;
    i32 local;
    u64 bytes;
    Inst* st;
};

constexpr Array<bool, 128> memory_ops() {
    Array<bool, 128> t{};
    for (Op op : {Op::Load, Op::Store, Op::MemCopy, Op::Call, Op::Syscall, Op::VMem, Op::VOp})
        t[u8(op)] = true;
    return t;
}
constexpr Array<bool, 128> memory_op = memory_ops();

u64 byte_mask(i64 off, i64 w, i64 size) {
    if (w <= 0 || !within(off, w, 0, size)) return 0;
    return (w >= 64 ? all_bytes : (u64{1} << w) - 1) << off;
}

}

static bool eliminate_dead_local_stores(Function& f, const AliasInfo& ai) {
    usize nb = f.blocks.size();
    if (nb < 2) return false;
    Scratch<Vec<i32>> local;
    Vec<i64> size;
    Vec<u8> escaped;
    for (const Inst* i : f.blocks[0]->insts)
        if (i->op == Op::Alloca && i->imm > 0 && i->imm <= 64) {
            i32 c = ai.class_of(i);
            if (c == AliasInfo::unknown_class) continue;
            if (local.empty()) local.assign(usize(ai.num_classes()), -1);
            local[c] = i32(size.size());
            size.push_back(i->imm);
            escaped.push_back(ai.escapes(c));
        }
    if (size.empty()) return false;
    auto local_of = [&](const Inst* addr) {
        i32 c = ai.class_of(addr);
        return c == AliasInfo::unknown_class ? -2 : local[c];
    };
    Scratch<Vec<LocalAccess>> acc;
    Scratch<Vec<u32>> acc_start;
    acc_start.assign(nb + 1, 0);
    struct Written { u64 once, twice; };
    Vec<Written> written(size.size(), {0, 0});
    bool some_escape = contains(escaped, 1);
    auto unknown = [&](Inst* i) {
        if (some_escape) acc.push_back({LocalAccess::ReadEscaped, 0, 0, i});
    };
    for (usize bi = 0; bi < nb; ++bi) {
        acc_start[bi] = u32(acc.size());
        for (Inst* i : f.blocks[bi]->insts) {
            if (!memory_op[u8(i->op)] || i->dead) continue;
            switch (i->op) {
                case Op::Load:
                case Op::MemCopy: {
                    const Inst* a = i->ops[i->op == Op::Load ? 0 : 1];
                    i32 l = local_of(a);
                    if (l == -2) {
                        unknown(i);
                    } else if (l >= 0) {
                        u64 m = i->op == Op::Load
                            ? byte_mask(ai.offset_of(a), ty_size(i->mem), size[l])
                            : 0;
                        acc.push_back({LocalAccess::Read, l, m ? m : all_bytes, i});
                    }
                    break;
                }
                case Op::Store: {
                    i32 l = local_of(i->ops[0]);
                    if (l < 0 || i->lifetime) break;
                    u64 m = byte_mask(ai.offset_of(i->ops[0]), ty_size(i->mem), size[l]);
                    acc.push_back({LocalAccess::Write, l, m, i});
                    written[l].twice |= written[l].once & m;
                    written[l].once |= m;
                    break;
                }
                case Op::Call:
                    ai.for_each_passed_class(i, [&](i32 c) {
                        if (i32 l = local[c]; l >= 0)
                            acc.push_back({LocalAccess::Read, l, all_bytes, i});
                    });
                    unknown(i);
                    break;
                default:
                    if (!is_prefetch(i)) unknown(i);
                    break;
            }
        }
    }
    acc_start[nb] = u32(acc.size());
    bool any_escaped = false, any = false;
    for (usize l = 0; l < size.size(); ++l)
        if (written[l].twice) any = true, any_escaped |= escaped[l] != 0;
    if (!any) return false;
    {
        u32 m = 0;
        for (usize b = 0; b < nb; ++b) {
            u32 from = acc_start[b];
            acc_start[b] = m;
            for (u32 k = from; k < acc_start[b + 1]; ++k) {
                const LocalAccess& x = acc[k];
                if (x.kind == LocalAccess::ReadEscaped ? any_escaped : written[x.local].twice != 0)
                    acc[m++] = x;
            }
        }
        acc_start[nb] = m;
        acc.resize(m);
    }
    usize nl = size.size();
    Vec<u64> seen(nl), live(nl);
    Vec<u32> stamp(nl, ~0u), esc_at(nl, 0);
    u32 epoch = 0, block_epoch = 0;
    bool removed = false;
    struct Candidate {
        u32 at;
        u32 block;
        u64 rest;
    };
    Vec<Candidate> cands;
    Scratch<Vec<u64>> touches;
    touches.assign(nb, 0);
    u64 escaped_bits = 0;
    for (usize l = 0; l < nl; ++l)
        if (escaped[l]) escaped_bits |= u64{1} << (l & 63);
    auto state = [&](i32 l, u32 b) {
        usize x = usize(l);
        if (stamp[x] != b) stamp[x] = b, seen[x] = 0, live[x] = 0, esc_at[x] = block_epoch;
        if (escaped[x] && esc_at[x] != epoch) seen[x] = all_bytes, live[x] = all_bytes, esc_at[x] = epoch;
        return x;
    };
    for (usize bi = 0; bi < nb; ++bi) {
        block_epoch = ++epoch;
        for (u32 k = acc_start[bi + 1]; k-- > acc_start[bi];) {
            LocalAccess& a = acc[k];
            if (a.kind == LocalAccess::ReadEscaped) {
                ++epoch;
                touches[bi] |= escaped_bits;
                continue;
            }
            usize x = state(a.local, u32(bi));
            touches[bi] |= u64{1} << (x & 63);
            if (a.kind == LocalAccess::Read) {
                seen[x] |= a.bytes;
                live[x] |= a.bytes;
                continue;
            }
            if (a.bytes && !(a.bytes & live[x])) {
                if (!(a.bytes & ~seen[x])) {
                    kill(a.st);
                    removed = true;
                    continue;
                }
                if (!(a.bytes & ~seen[x] & ~written[x].twice))
                    cands.push_back({k, u32(bi), a.bytes & ~seen[x]});
            }
            seen[x] |= a.bytes;
            live[x] &= ~a.bytes;
        }
    }
    if (!cands.empty()) {
        Vec<u32> vstamp(nb, ~0u);
        Vec<u64> vmask(nb, 0);
        Vec<Pair<u32, u64>> work;
        i64 budget = 2 * i64(acc.size() + nb);
        for (u32 c = 0; c < cands.size() && budget > 0; ++c) {
            i64 steps = search_steps;
            const Candidate& cd = cands[c];
            const LocalAccess& st = acc[cd.at];
            i32 l = st.local;
            bool esc = escaped[l];
            bool read = false;
            work.clear();
            for (Block* s : f.blocks[cd.block]->succs) work.push_back({u32(s->rpo), cd.rest});
            while (!work.empty() && !read) {
                auto [bi, rest] = take_back(work);
                if (vstamp[bi] != c) vstamp[bi] = c, vmask[bi] = 0;
                if (!(rest & ~vmask[bi])) continue;
                rest |= vmask[bi];
                vmask[bi] = rest;
                bool scan = touches[bi] >> (l & 63) & 1;
                i64 cost = 1 + (scan ? i64(acc_start[bi + 1] - acc_start[bi]) : 0);
                budget -= cost;
                steps -= cost;
                if (budget <= 0 || steps <= 0) {
                    read = true;
                    break;
                }
                for (u32 k = scan ? acc_start[bi] : acc_start[bi + 1]; k < acc_start[bi + 1] && rest; ++k) {
                    const LocalAccess& a = acc[k];
                    if (a.kind == LocalAccess::ReadEscaped ? esc : a.local == l && (a.bytes & rest)) {
                        if (a.kind == LocalAccess::Write) {
                            rest &= ~a.bytes;
                            continue;
                        }
                        read = true;
                        break;
                    }
                }
                if (rest && !read)
                    for (Block* s : f.blocks[bi]->succs) work.push_back({u32(s->rpo), rest});
            }
            if (!read) {
                kill(st.st);
                removed = true;
            }
        }
    }
    return removed;
}

bool fold_fresh_local_loads(Function& f) {
    usize n = usize(f.next_id);
    Vec<i32> local(n, -1);
    Vec<i64> size;
    for (const Block* b : f.blocks) {
        const Inst* base = nullptr;
        u64 stored = 0;
        for (const Inst* i : b->insts) {
            if (i->op == Op::Call) base = nullptr;
            if (i->op != Op::Store && i->op != Op::Load) continue;
            auto [a, off] = base_offset(i->ops[0], false, 1);
            if (a->op != Op::Alloca || a->imm <= 0 || a->imm > 64) continue;
            u64 m = byte_mask(off, ty_size(i->mem), a->imm);
            if (i->op == Op::Store) {
                if (i->lifetime || i->ops[1]->op != Op::Const) continue;
                if (a != base) base = a, stored = 0;
                stored |= m;
            } else if (a == base && (m & stored) && (m & ~stored) && local[a->id] < 0) {
                local[a->id] = i32(size.size());
                size.push_back(a->imm);
            }
        }
    }
    usize nl = size.size();
    if (!nl) return false;
    compute_rpo(f);
    usize nb = f.blocks.size();
    if (nl * nb > (usize{1} << 16)) return false;
    auto addr_of = [&](const Inst* p, i64& o) {
        auto [a, off] = base_offset(p, false, 1);
        o = off;
        return usize(a->id) < n && a->op == Op::Alloca ? local[a->id] : -1;
    };
    auto escape_use = [&](const Inst* i, usize k) {
        i64 o;
        if (k == 0 && (i->op == Op::Load || i->op == Op::Store)) return -1;
        const Inst* a = i->ops[k];
        if (k == 0 && i->op == Op::Add && a->op == Op::Alloca && i->ops[1]->op == Op::Const) return -1;
        return addr_of(a, o);
    };
    Vec<u64> gen(nb * nl, 0), in(nb * nl, 0);
    Vec<u8> escapes(nl, 0);
    for (usize bi = 0; bi < nb; ++bi) {
        u64* g = &gen[bi * nl];
        for (Inst* i : f.blocks[bi]->insts) {
            i64 o;
            if (i->op == Op::Store && !i->lifetime)
                if (i32 l = addr_of(i->ops[0], o); l >= 0) {
                    u64 m = byte_mask(o, ty_size(i->mem), size[l]);
                    g[l] |= m ? m : all_bytes;
                }
            for (usize k = 0; k < i->ops.size(); ++k)
                if (i32 l = escape_use(i, k); l >= 0) {
                    g[l] = all_bytes;
                    escapes[l] = 1;
                }
        }
    }
    for (bool changed = true; changed;) {
        changed = false;
        for (usize bi = 1; bi < nb; ++bi) {
            u64* w = &in[bi * nl];
            for (Block* p : f.blocks[bi]->preds) {
                usize pi = usize(p->rpo);
                for (usize l = 0; l < nl; ++l) {
                    u64 v = w[l] | in[pi * nl + l] | gen[pi * nl + l];
                    if (v != w[l]) w[l] = v, changed = true;
                }
            }
        }
    }
    Replacer rep(f);
    Vec<Inst*> consts;
    Vec<u64> known(nl), fresh(nl);
    Vec<u8> val(nl * 64);
    bool changed = false;
    auto cb = IRBuilder(f).collect(f.blocks[0], consts);
    auto clobber_escaped = [&] {
        for (usize x = 0; x < nl; ++x)
            if (escapes[x]) known[x] = 0;
    };
    auto fold_to = [&](Inst* i, i64 v) {
        rep.set(i, cb.constant(i->ty, v));
        kill(i);
        changed = true;
    };
    for (usize bi = 0; bi < nb; ++bi) {
        for (usize l = 0; l < nl; ++l) known[l] = 0, fresh[l] = ~in[bi * nl + l];
        for (Inst* i : f.blocks[bi]->insts) {
            rep.resolve_ops(i);
            i64 o;
            for (usize k = 0; k < i->ops.size(); ++k)
                if (i32 l = escape_use(i, k); l >= 0) known[l] = fresh[l] = 0;
            switch (i->op) {
                case Op::Store: {
                    i32 l = addr_of(i->ops[0], o);
                    if (l < 0) {
                        clobber_escaped();
                        break;
                    }
                    if (i->lifetime) break;
                    usize x = usize(l);
                    u64 m = byte_mask(o, ty_size(i->mem), size[x]);
                    if (!m) {
                        known[x] = fresh[x] = 0;
                        break;
                    }
                    fresh[x] &= ~m;
                    const Inst* v = i->ops[1];
                    if (v->op == Op::Const && i->mem >= Ty::I8 && i->mem <= Ty::I64) {
                        for (i64 k = 0; k < i64(ty_size(i->mem)); ++k)
                            val[x * 64 + usize(o + k)] = u8(u64(v->imm) >> (8 * k));
                        known[x] |= m;
                    } else {
                        known[x] &= ~m;
                    }
                    break;
                }
                case Op::Load: {
                    i32 l = addr_of(i->ops[0], o);
                    if (l < 0 || i->mem < Ty::I8 || i->mem > Ty::I64 || (i->ty != Ty::I32 && i->ty != Ty::I64)) break;
                    usize x = usize(l);
                    u64 m = byte_mask(o, ty_size(i->mem), size[x]);
                    if (!m || (m & ~(known[x] | fresh[x])) || !(m & ~fresh[x])) break;
                    u64 bits = 0;
                    i64 w = i64(ty_size(i->mem));
                    for (i64 k = w; k-- > 0;) {
                        u8 byte = known[x] >> (o + k) & 1 ? val[x * 64 + usize(o + k)] : 0;
                        bits = bits << 8 | byte;
                    }
                    i64 v = i64(bits);
                    if (w < 8 && i->mem_signed) v = i64(bits << (64 - 8 * w)) >> (64 - 8 * w);
                    fold_to(i, v);
                    break;
                }
                case Op::And: case Op::Or: case Op::Xor: case Op::Shl: case Op::Shr: case Op::Sar: {
                    if (i->ops[0]->op != Op::Const || i->ops[1]->op != Op::Const) break;
                    if (i->ty != Ty::I32 && i->ty != Ty::I64) break;
                    i64 v;
                    if (fold_int_binary(i->op, i->ops[0]->imm, i->ops[1]->imm, i->ty == Ty::I64, v)) fold_to(i, v);
                    break;
                }
                case Op::Call: case Op::Syscall: case Op::VMem:
                case Op::VOp: case Op::MemCopy: clobber_escaped(); break;
                default: break;
            }
        }
    }
    if (!changed) return false;
    f.blocks[0]->edit_insts([&](Vec<Inst*>& v) { v.insert(v.begin(), consts.begin(), consts.end()); });
    rep.apply(f, true);
    return true;
}

bool drop_stores_of_loaded_values(Function& f) {
    bool changed = false;
    Replacer rep(f);
    for (Block* b : f.blocks) {
        const Inst* last = nullptr;
        for (usize k = 0; k < b->insts.size(); ++k) {
            Inst* s = b->insts[k];
            if (s->op == Op::Load && last && s->ops[0] == last->ops[0] && s->mem == last->mem && s->ty == s->mem)
                rep.set(s, last->ops[1]);
            else if (has_side_effects(s->op))
                last = s->op == Op::Store && s->mem == s->ops[1]->ty && !s->lifetime ? s : nullptr;
            if (s->op != Op::Store || s->ops[1]->op != Op::Load || s->ops[1]->ops[0] != s->ops[0] || s->ops[1]->mem != s->mem)
                continue;
            const Inst* x = s->ops[1];
            const Block* c = b;
            usize at = k;
            for (int steps = 0; steps < 32; ++steps) {
                if (at == 0) {
                    if (c->preds.size() != 1 || c->preds[0] == b) break;
                    c = c->preds[0];
                    at = c->insts.size() - 1;
                    continue;
                }
                const Inst* i = c->insts[--at];
                if (i == x) {
                    kill(s), last = nullptr, changed = true;
                    break;
                }
                if (has_side_effects(i->op) && !i->dead) break;
            }
        }
    }
    return rep.apply(f) | changed;
}

static bool zero_memset(const Inst* m) {
    return m->callee && m->callee->is_runtime && !m->callee->user_body && m->ops.size() == 3 && m->ops[1]->is_const()
        && (m->ops[1]->imm & 255) == 0 && m->ops[2]->is_const() && m->callee->name == "memset";
}
static bool lowered_fill(const Inst* i) {
    return i->op == Op::Call && i->ty == Ty::None && zero_memset(i);
}
static bool trim_zero_fills(Function& f) {
    bool changed = false, folded = false;
    Vec<u32> uses;
    Vec<u64> cov;
    Replacer rep(f);
    Vec<Inst*> consts;
    auto zb = IRBuilder(f).collect(f.blocks[0], consts);
    for (Block* b : f.blocks)
        for (usize k = 0; k < b->insts.size(); ++k) {
            Inst* m = b->insts[k];
            if (m->op != Op::Call || m->dead || !zero_memset(m)) continue;
            i64 n = m->ops[2]->imm;
            if (n <= 0 || n > (i64{1} << 24)) continue;
            if (uses.empty()) count_operand_uses(f, uses);
            if (uses[m->id]) continue;
            auto [mb, mo] = base_offset(m->ops[0]);
            cov.assign(usize((n + 63) >> 6), 0);
            auto covered_at = [&cov](i64 x) { return cov[x >> 6] >> (x & 63) & 1; };
            i64 covered = 0;
            bool foreign = false;
            for (usize j = k + 1; j < b->insts.size() && covered < n; ++j) {
                Inst* i = b->insts[j];
                bool fill = i->op == Op::Call && zero_memset(i);
                if (i->dead || (i->op != Op::Store && i->op != Op::Load && !fill)) {
                    if (!i->dead && (memory_op[u8(i->op)] || is_terminator(i->op) || i->op == Op::Alloca))
                        break;
                    continue;
                }
                auto [base, off] = base_offset(i->ops[0]);
                i64 w = fill ? i->ops[2]->imm : ty_size(i->mem), lo = 0;
                bool same = base == mb && !__builtin_sub_overflow(off, mo, &lo);
                if (fill && !same) break;
                if (i->op == Op::Load) {
                    bool all = same && within(lo, w, 0, n), none = all && !foreign;
                    for (i64 x = lo; (all || none) && x < lo + w; ++x) covered_at(x) ? none = false : all = false;
                    if (none && (i->ty == Ty::I32 || i->ty == Ty::I64) && i->mem >= Ty::I8 && i->mem <= Ty::I64) {
                        rep.set(i, zb.constant(i->ty, 0)), kill(i), folded = true;
                        continue;
                    }
                    if (!all) break;
                } else if (!same) {
                    foreign = true;
                } else if (lo < n && lo > -w) {
                    for (i64 x = max<i64>(lo, 0); x < min(lo + w, n); ++x)
                        if (!covered_at(x)) cov[x >> 6] |= u64{1} << (x & 63), ++covered;
                }
            }
            if (covered == 0) continue;
            if (covered == n) {
                kill(m), changed = true;
                continue;
            }
            i64 lo = 0, hi = n;
            while (covered_at(lo)) ++lo;
            while (covered_at(hi - 1)) --hi;
            lo &= ~i64{7}, hi = min(n, (hi + 7) & ~i64{7});
            if (lo == 0 && hi == n) continue;
            changed = true;
            IRBuilder ib = IRBuilder(f).at(b, k);
#if FTLC_CUDA
            if (hi - lo <= 64 && (hi - lo) % 8 == 0 && !machine.any_alignment) {
#else
            if (hi - lo <= 64 && (hi - lo) % 8 == 0) {
#endif
                Inst* zero = ib.constant(Ty::I64, 0);
                for (i64 o = lo; o < hi; o += 8)
                    if ((cov[o >> 6] >> (o & 63) & 255) != 255) ib.store(Ty::I64, ib.offset(m->ops[0], o), zero);
                kill(m);
            } else {
                set_operand(m, 0, ib.offset(m->ops[0], lo));
                set_operand(m, 2, ib.constant(m->ops[2]->ty, hi - lo));
            }
        }
    if (folded) {
        f.blocks[0]->edit_insts([&](Vec<Inst*>& v) { v.insert(v.begin(), consts.begin(), consts.end()); });
        rep.apply(f, true);
    }
    return changed || folded;
}

bool eliminate_dead_stores(const Module& m, Function& f) {
    bool trimmed = trim_zero_fills(f);
    if (trimmed) drop_dead(f);
    compute_rpo(f);
    bool stores = false;
    for (const Inst* i : insts_of(f))
        if ((stores = i->op == Op::Store || i->op == Op::MemCopy || lowered_fill(i))) break;
    if (!stores && !verify_memos()) return false;
    AliasInfo ai(m, f, true);
    Vec<u8> read(usize(ai.num_classes()), 0), stored(usize(f.next_id), 0);
    for (Inst* i : insts_of(f)) {
        if (i->op == Op::Store) stored[i->ops[0]->id] = stored[i->ops[0]->id] ? 2 : 1;
        if (i->op == Op::Load) read[ai.class_of(i->ops[0])] = 1;
        if (i->op == Op::MemCopy) read[ai.class_of(i->ops[1])] = 1;
        if (i->op == Op::Call && !lowered_fill(i)) ai.for_each_passed_class(i, [&](i32 c) { read[c] = 1; });
    }
    bool changed = false;
    Vec<i32> head(usize(f.next_id), -1), next_same, survivors;
    Vec<i32> touched;
    Vec<Inst*> pending;
    usize n_pending = 0;
    bool vops = false;
    auto clear_pending = [&] {
        for (i32 a : touched) head[a] = -1;
        touched.clear();
        pending.clear();
        next_same.clear();
        n_pending = 0;
        vops = false;
    };
    for (Block* b : f.blocks) {
        clear_pending();
        for (Inst* i : b->insts) {
            if (i->op == Op::Store || i->op == Op::MemCopy || lowered_fill(i)) {
                i32 c = ai.class_of(i->ops[0]);
                if (c != AliasInfo::unknown_class && !ai.escapes(c) && !read[c] && !ai.is_result_class(c)) {
                    kill(i);
                    changed = true;
                    continue;
                }
                if (i->op == Op::Store) {
#if FTLC_CUDA
                    if (pending.size() >= 1024) clear_pending();
#endif
                    usize a = usize(i->ops[0]->id);
                    if (stored[a] < 2 && !ai.is_local_class(c)) continue;
                    if (head[a] < 0) touched.push_back(i32(a));
                    survivors.clear();
                    for (i32 k = head[a]; k >= 0; k = next_same[k]) {
                        Inst*& p = pending[k];
                        if (!p) continue;
                        if (ty_size(p->mem) <= ty_size(i->mem)) {
                            kill(p);
                            p = nullptr;
                            --n_pending;
                            changed = true;
                        } else {
                            survivors.push_back(k);
                        }
                    }
                    i32 link = -1;
                    for (usize s = survivors.size(); s-- > 0;) {
                        next_same[survivors[s]] = link;
                        link = survivors[s];
                    }
                    head[a] = i32(pending.size());
                    pending.push_back(i);
                    next_same.push_back(link);
                    ++n_pending;
                } else {
                    clear_pending();
                }
                continue;
            }
            if (i->op == Op::Load) {
                if (!n_pending) continue;
                i32 lc = ai.class_of(i->ops[0]);
                for (Inst*& p : pending) {
                    if (!p) continue;
                    i32 pc = ai.class_of(p->ops[0]);
                    bool known = lc != AliasInfo::unknown_class && pc != AliasInfo::unknown_class;
                    bool distinct = (known && lc != pc) || tbaa_disjoint(p, i)
                        || (!known && ai.disjoint_roots(p->ops[0], i->ops[0]))
                        || (ai.is_local_class(pc) && ai.arg_based(i->ops[0]));
                    if (!distinct) {
                        auto [lb, lo] = base_offset(i->ops[0]);
                        auto [pb, po] = base_offset(p->ops[0]);
                        distinct = lb == pb
                            && (ends_by(lo, ty_size(i->mem), po) || ends_by(po, ty_size(p->mem), lo));
                    }
                    if (!distinct && lc == pc && lc != AliasInfo::unknown_class) {
                        i64 lo = ai.offset_of(i->ops[0]), po = ai.offset_of(p->ops[0]);
                        IndexPart lv, pv;
                        i64 lvo, pvo;
                        if ((lo == AliasInfo::unknown_offset || po == AliasInfo::unknown_offset)
                            && shared_index_form(ai, i->ops[0], lc, &lv, &lvo)
                            && shared_index_form(ai, p->ops[0], lc, &pv, &pvo) && lv.root == pv.root
                            && lv.scale == pv.scale)
                            lo = lvo, po = pvo;
                        distinct = lo != AliasInfo::unknown_offset && po != AliasInfo::unknown_offset
                            && (ends_by(lo, ty_size(i->mem), po) || ends_by(po, ty_size(p->mem), lo));
                    }
                    if (!distinct) {
                        p = nullptr;
                        --n_pending;
                    }
                }
                if (!n_pending) clear_pending();
                continue;
            }
            if (i->op == Op::VOp) vops = true;
            else if (memory_op[u8(i->op)]) clear_pending();
            else if (i->op == Op::Ret && n_pending && !vops)
                for (Inst*& p : pending)
                    if (p && ai.is_local_class(ai.class_of(p->ops[0]))) kill(p), p = nullptr, changed = true;
        }
    }
    changed |= eliminate_dead_local_stores(f, ai);
    if (changed && !stores) [[unlikely]]
        fatal("internal: {}: dead stores eliminated in a function without stores", f.name);
    if (changed) drop_dead(f);
    return changed || trimmed;
}

}
