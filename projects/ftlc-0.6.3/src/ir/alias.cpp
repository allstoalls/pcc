// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "ir/alias.h"
#include "ir/passes.h"
#include "ir/util.h"

namespace Ftl::IR {

AliasInfo::AliasInfo(const Module& m, Function& f, bool lazy_args) : lazy_args_(lazy_args) {
    const Vec<u8>& address_taken_globals = m.address_taken_globals;
    borrow(cls_, escapes_, places_, class_stride_, roots_, arg_based_, local_, combos_);
    usize n = usize(f.next_id);
    i32* cls = nullptr;
    Place* at = nullptr;
    thread_local Vec<i32> global_class;
    thread_local Vec<u32> touched;
    auto clear_global_classes = [&] {
        for (u32 k : touched) global_class[k] = 0;
        touched.clear();
    };
    f_ = &f;
    auto new_class = [&](u8 esc) {
        escapes_.push_back(esc);
        class_stride_.push_back(0);
        local_.push_back(0);
        return i32(escapes_.size() - 1);
    };
    auto own_class = [&](Inst* i, i32 c) {
        cls[i->id] = c, at[i->id] = {encode_offset(0), 0};
        return c;
    };
    auto join_class = [&](Inst* i, i32 c) {
        cls[i->id] = c, at[i->id] = {encode_offset(unknown_offset), 0};
        return c;
    };
    Scratch<Vec<Inst*>> phis, class_phis;
    auto note_stride = [&](Inst* i) {
        Inst* a = i->ops[0];
        if (cls[a->id] == unknown_class) return;
        if (i64 st = at[a->id].stride; st > 0) {
            i64& cs = class_stride_[cls[a->id]];
            i64 lo = ((encode_offset(at[a->id].off) % st) + st) % st;
            if (lo + ty_size(i->mem) > st) cs = -1;
            else if (cs == 0) cs = st;
            else if (cs != st) cs = -1;
        }
    };
#ifdef FTL_CHECKED
    Vec<u8> reached(n, 0);
#endif
    Vec<u8> no_phi_class;
    i32 result_class = 0;
    Vec<u8> pdiff;
    for (;;) {
    cls_.assign(n, unknown_class);
    escapes_.assign(1, 1);
    if (places_.size() < n) places_.resize(n);
    cls = cls_.data(), at = places_.data();
    clear_global_classes();
    class_stride_.assign(1, 0);
    local_.assign(1, 0);
    result_class = 0;
    phis.clear();
    class_phis.clear();
    for (Block* b : f.blocks)
        for (Inst* i : b->insts) {
#ifdef FTL_CHECKED
            for (const Inst* o : i->ops)
                if (i->op != Op::Phi && !((o->op == Op::Const || o->op == Op::FConst) && o->dead) && !reached[o->id])
                    fatal("internal: alias: %s %%%d uses %%%d before its definition in block order (b%d)",
                          f.name.c_str(), i->id, o->id, b->id);
            reached[i->id] = 1;
#endif
            i32 c = unknown_class;
            if (!pdiff.empty() && i->op != Op::Load && i->op != Op::Store && i->op != Op::Call)
                for (const Inst* o : i->ops) pdiff[i->id] |= pdiff[o->id];
            if (i->fresh) {
                c = own_class(i, new_class(1));
                if (i->op == Op::Load || i->op == Op::Store) {
                    note_stride(i);
                } else if (i->op == Op::Phi) {
                    phis.push_back(i);
                    continue;
                }
            } else {
                switch (i->op) {
                    case Op::Call:
                        if (i->callee && i->callee->allocator > 0) c = own_class(i, new_class(1));
                        break;
                    case Op::Alloca:
                        own_class(i, new_class(0));
                        local_.back() = 1;
                        break;
                    case Op::Arg:
                        if (i->imm == 0 && f.sret_size && !f.calls_setjmp) {
                            if (!result_class) result_class = new_class(0), local_.back() = 2;
                            own_class(i, result_class);
                        } else if (usize(i->imm) < f.restrict_params.size() && f.restrict_params[i->imm]) {
                            own_class(i, new_class(1));
#if FTLC_CUDA
                        } else if (f.kernel && f.kernel->params[static_cast<usize>(i->imm)].by_ref) [[unlikely]] {
                            own_class(i, new_class(1));
#endif
                        }
                        break;
                    case Op::GlobalAddr:
                    case Op::StrAddr: {
                        if (i->imm < 0) {
                            own_class(i, new_class(0));
                            break;
                        }
                        usize key = 2 * usize(i->imm) + (i->op == Op::StrAddr);
                        if (key >= global_class.size()) global_class.resize(key + 64, 0);
                        i32& gc = global_class[key];
                        if (!gc) {
                            bool hidden = i->op == Op::GlobalAddr
                                && usize(i->imm) < address_taken_globals.size()
                                && !address_taken_globals[i->imm];
                            gc = new_class(hidden ? 2 : 1);
                            touched.push_back(u32(key));
                        }
                        own_class(i, gc);
                        break;
                    }
                    case Op::Sub:
                        if (!pdiff.empty() && pdiff[i->id]) break;
                        if (cls[i->ops[1]->id] == unknown_class) {
#if FTLC_CUDA
                            const bool count = i->ops[1]->is_const()
                                || (!i->int_addr && (!machine.never_traps || is_count(i->ops[1])));
                            if (count) c = join_class(i, cls[i->ops[0]->id]);
#else
                            if (!i->int_addr || i->ops[1]->is_const()) c = join_class(i, cls[i->ops[0]->id]);
#endif
                        } else {
                            if (pdiff.empty()) pdiff.assign(n, 0);
                            pdiff[i->id] = 1;
                        }
                        break;
                    case Op::And: {
                        Inst* p = i->ops[0];
                        Inst* m = i->ops[1];
                        u64 a = 0 - u64(m->imm);
                        if (m->op == Op::Const && m->imm < 0 && (a & (a - 1)) == 0 && p->op == Op::Add
                            && p->ops[0]->op == Op::Alloca && p->ops[1]->op == Op::Const
                            && u64(p->ops[1]->imm) == a - 1)
                            c = join_class(i, cls[p->id]);
                        break;
                    }
                    case Op::Add: {
                        Inst* o0 = i->ops[0];
                        Inst* o1 = i->ops[1];
                        i32 a = cls[o0->id], d = cls[o1->id];
                        if ((i->int_addr && !o1->is_const()) || (!pdiff.empty() && pdiff[i->id])) break;
                        c = a != unknown_class && d == unknown_class   ? a
                            : a == unknown_class && d != unknown_class ? d
                                                                       : unknown_class;
                        if (c == unknown_class) break;
                        join_class(i, c);
                        if (i64 s = 0; o1->op == Op::Const && at[o0->id].off != encode_offset(unknown_offset)) {
                            if (!__builtin_add_overflow(encode_offset(at[o0->id].off), o1->imm, &s))
                                at[i->id] = {encode_offset(s), at[o0->id].stride};
                            break;
                        }
                        for (int side = 0; side < 2; ++side) {
                            Inst* b = i->ops[side];
                            Inst* x = i->ops[1 - side];
                            if (cls[b->id] != c || at[b->id].off == encode_offset(unknown_offset) || at[b->id].stride != 0)
                                continue;
                            i64 st = 0;
                            if (x->op == Op::Mul && x->ops[1]->op == Op::Const && x->ops[1]->imm > 0)
                                st = x->ops[1]->imm;
                            if (x->op == Op::Shl && x->ops[1]->op == Op::Const && x->ops[1]->imm >= 0
                                && x->ops[1]->imm < 32)
                                st = i64{1} << x->ops[1]->imm;
                            if (st > 0) {
                                at[i->id] = {at[b->id].off, st};
                                break;
                            }
                        }
                        break;
                    }
                    case Op::Load:
                    case Op::Store: note_stride(i); break;
                    case Op::Phi: {
                        phis.push_back(i);
                        if (i->ty != Ty::I64 || (!no_phi_class.empty() && no_phi_class[i->id])) continue;
                        i32 pc = unknown_class;
                        bool ok = true;
                        for (const Inst* o : i->ops) {
                            if (o == i) continue;
                            if ((o->op == Op::Add && (o->ops[0] == i || o->ops[1] == i))
                                || (o->op == Op::Sub && o->ops[0] == i))
                                continue;
                            i32 oc = cls[o->id];
                            ok = oc != unknown_class && (pc == unknown_class || oc == pc);
                            pc = oc;
                            if (!ok) break;
                        }
                        if (ok && pc != unknown_class) {
                            join_class(i, pc);
                            class_phis.push_back(i);
                        }
                        continue;
                    }
                    default: break;
                }
            }
            Inst* const* ops = i->ops.data();
            for (usize k = 0, nk = i->ops.size(); k < nk; ++k) {
                i32 oc = cls[ops[k]->id];
                if (oc == unknown_class || escapes_[oc] == 1) continue;
                bool ok = is_int_compare(i->op);
                switch (i->op) {
                    case Op::Load: ok = k == 0; break;
                    case Op::Store: ok = k == 0; break;
                    case Op::MemCopy: ok = true; break;
                    case Op::Add:
                    case Op::Sub:
                    case Op::And: ok = c == oc; break;
                    case Op::Call:
                        ok = i->callee && ((k < i->callee->no_capture.size() && i->callee->no_capture[k])
                                           || (i->ty == Ty::None && i->callee->is_runtime && i->callee->name == "memset"));
                        break;
                    default: break;
                }
                if (!ok) escapes_[oc] = 1;
            }
        }
        bool held = true;
        if (!pdiff.empty())
            for (const Inst* p : phis)
                for (const Inst* o : p->ops)
                    if (pdiff[o->id] && !pdiff[p->id]) pdiff[p->id] = 1, held = false;
        for (const Inst* p : class_phis)
            for (const Inst* o : p->ops)
                if (cls[o->id] != cls[p->id]) {
                    if (no_phi_class.empty()) no_phi_class.assign(n, 0);
                    no_phi_class[p->id] = 1;
                    held = false;
                    break;
                }
        if (held) break;
    }
    for (Inst* i : phis)
        for (Inst* o : i->ops)
            if (i32 oc = cls[o->id]; oc != unknown_class && oc != cls[i->id]) escapes_[oc] = 1;
#if FTLC_CUDA
    if (Cuda::device()) [[unlikely]] find_unchanged(m);
#endif
}

[[gnu::noinline]] static bool rebases(const Inst* i) {
    return i->ops.size() == 2 && i->op != Op::Phi && i->op != Op::Copy && i->op != Op::GOp
        && (i->int_addr || (i->op != Op::Add && i->op != Op::Sub)) && !i->ops[1]->is_const();
}

void AliasInfo::compute_roots() const {
    Function& f = *f_;
    roots_done_ = true;
    roots_.assign(usize(f.next_id), 0);
    u64* roots = roots_.data();
    const i32* cls = cls_.data();
    usize ncls = cls_.size();
    auto mask_of = [&](Inst* i, bool& vary) -> u64 {
        vary = false;
        if (usize(i->id) >= ncls) return 1;
        if (cls[i->id] != unknown_class) return class_bit(cls[i->id]);
        if (i->ty != Ty::I64) return 0;
#define FTL_INDEX(b) (b(Op::Const) | b(Op::SExt) | b(Op::ZExt) | b(Op::Clz) | b(Op::Ctz) | b(Op::Popcnt))
#define FTL_MIXED(b) \
    (b(Op::Mul) | b(Op::Shl) | b(Op::Shr) | b(Op::Sar) | b(Op::MulHS) | b(Op::MulHU) | b(Op::SDiv) | b(Op::UDiv) \
     | b(Op::SRem) | b(Op::URem) | b(Op::Neg) | b(Op::Not) | b(Op::Rotl) | b(Op::Bswap) | b(Op::Add) | b(Op::Sub) \
     | b(Op::And) | b(Op::Or) | b(Op::Xor) | b(Op::Phi) | b(Op::Copy) | b(Op::GOp))
        if (op_in(i->op, FTL_INDEX(op_bit_lo), FTL_INDEX(op_bit_hi))) return 0;
        if (op_in(i->op, FTL_MIXED(op_bit_lo), FTL_MIXED(op_bit_hi))) {
            u64 m = 0;
            vary = true;
            for (Inst* o : i->ops) m |= roots[o->id];
            if (m && !(m & 1) && rebases(i)) m |= 1;
            return m;
        }
#undef FTL_INDEX
#undef FTL_MIXED
        switch (i->op) {
            case Op::Select: vary = true; return roots[i->ops[1]->id] | roots[i->ops[2]->id];
            case Op::Load: return i->tbaa == TbaaHdr && !f.stack_vectors ? vec_buffer_bit : 1;
            default: return 1;
        }
    };
    bool changed = false, vary = false;
    Vec<Inst*>& open = combos_;
    open.clear();
    usize first_phi = ~usize{0};
    for (Inst* i : insts_of(f)) {
        u64 m = mask_of(i, vary);
        if (vary || (m && usize(i->id) < ncls && cls[i->id] == unknown_class && i->ty == Ty::I64)) {
            if (vary && i->op == Op::Phi && first_phi > open.size()) first_phi = open.size();
            open.push_back(i);
        }
        if (m != roots[i->id]) {
            roots[i->id] = m;
            changed = true;
        }
    }
    for (int iter = 1; iter < 9 && changed; ++iter) {
        changed = false;
        for (usize k = first_phi; k < open.size(); ++k) {
            Inst* i = open[k];
            u64 m = mask_of(i, vary);
            if (m != roots[i->id]) {
                roots[i->id] = m;
                changed = true;
            }
        }
    }
    if (changed)
        for (usize k = first_phi; k < open.size(); ++k) roots[open[k]->id] |= 1;
    if (!lazy_args_ || verify_memos()) compute_arg_based();
    if (lazy_args_ && verify_memos()) [[unlikely]]
        eager_args_ = arg_based_, args_done_ = false;
}
void AliasInfo::compute_arg_based() const {
    if (!roots_done_) compute_roots();
    args_done_ = true;
    const u64* roots = roots_.data();
    erase_if(combos_, [&](Inst* i) { return roots[i->id] == 0; });
    arg_based_.assign(cls_.size(), 0);
    const i32* cls = cls_.data();
    usize ncls = cls_.size();
    u8* argb = arg_based_.data();
    usize nargb = arg_based_.size();
    auto not_local_address = [&](const Inst* o) -> u8 {
        if (usize(o->id) >= ncls) return 0;
        if (cls[o->id] != unknown_class) return 0;
        if (o->ty != Ty::I64) return 1;
        if (roots[o->id] == 0) return 1;
        return usize(o->id) < nargb ? argb[o->id] : 0;
    };
    auto eval = [&](const Inst* i) -> u8 {
        switch (i->op) {
            case Op::Arg: return 1;
            case Op::Add:
            case Op::Sub:
            case Op::And:
            case Op::Or:
            case Op::Xor:
            case Op::Phi:
            case Op::Copy:
                for (const Inst* o : i->ops)
                    if (!not_local_address(o)) return 0;
                return 1;
            case Op::Select: return not_local_address(i->ops[1]) && not_local_address(i->ops[2]);
            default: return 0;
        }
    };
    const Vec<Inst*>& combos = combos_;
    usize first_phi = usize(find(combos, Op::Phi, &Inst::op) - combos.begin());
    for (Inst* i : combos) argb[i->id] = 1;
    for (usize from = 0; from < combos.size();) {
        bool again = false;
        for (usize k = from; k < combos.size(); ++k) {
            Inst* i = combos[k];
            u8 v = eval(i);
            if (v != argb[i->id]) {
                argb[i->id] = v;
                again = true;
            }
        }
        from = again ? first_phi : combos.size();
    }
    if (!eager_args_.empty() && eager_args_ != arg_based_) [[unlikely]]
        fatal("internal: {}: arg_based computed late differs from the eager one", f_->name);
}

namespace {
bool is_atomic_access(AsmOp k) {
    switch (k) {
        case AsmOp::AtomicLoad: case AsmOp::AtomicStore: case AsmOp::AtomicXchg:
        case AsmOp::AtomicXadd: case AsmOp::AtomicCas:   case AsmOp::AtomicAnd:
        case AsmOp::AtomicOr:   case AsmOp::AtomicXor:   case AsmOp::AtomicNand: return true;
        default: return false;
    }
}
}

namespace {
struct WriteSummaries {
    static constexpr i32 own_local = -2, other_memory = -1;
    static i32 param_of(const Inst* a) {
        for (int d = 0; d < 8; ++d) {
            if (a->op == Op::Arg) return i32(a->imm);
            if (a->op == Op::Alloca) return own_local;
            if (a->op != Op::Add || a->ops.size() != 2) return other_memory;
            if (a->ops[1]->op == Op::Const) a = a->ops[0];
            else if (a->ops[0]->op == Op::Const) a = a->ops[1];
            else return other_memory;
        }
        return other_memory;
    }
    struct Arg {
        u32 k;
        i32 p;
    };
    struct Site {
        const Function* g;
        u32 first, count;
        i32 block;
    };
    struct Own {
        u32 first_site = 0, sites = 0;
        bool pure_calls = false;
    };
    Module& m;
    Vec<Function*>* hoist_candidates;
    usize chunk;
    Vec<Own> own = Vec<Own>(m.funcs.size());
    Vec<Vec<Site>> sites_of = Vec<Vec<Site>>(m.funcs.size() / chunk + 1);
    Vec<Vec<Arg>> args_of = Vec<Vec<Arg>>(sites_of.size());

    void scan(usize begin, usize end);
    void solve();
};
bool has_endless_loop(const Function& f) {
    i32 n = 0;
    for (const Block* b : f.blocks) n = max(n, b->id + 1);
    Vec<u8> leaves(usize(n), 0);
    Vec<const Block*> work;
    auto reach = [&](const Block* b) {
        if (!leaves[b->id]) leaves[b->id] = 1, work.push_back(b);
    };
    for (const Block* b : f.blocks)
        if (b->succs.empty()) reach(b);
    while (!work.empty()) {
        const Block* b = work.back();
        work.pop_back();
        for (const Block* p : b->preds) reach(p);
    }
    return any_of(f.blocks, [&](const Block* b) { return !leaves[b->id]; });
}

void WriteSummaries::scan(usize begin, usize end) {
    Vec<Site>& sites = sites_of[begin / chunk];
    Vec<Arg>& args = args_of[begin / chunk];
    Vec<Pair<i32, i32>> back;
    Vec<i32> pure_blocks;
    for (usize fi = begin; fi < end; ++fi) {
        Function* f = m.funcs[fi];
        f->written_params = 0;
        bool other = f->blocks.empty();
        own[fi].first_site = u32(sites.size());
        u64 w = 0;
        f->loops = false;
        back.clear();
        pure_blocks.clear();
        for (Block* b : f->blocks) {
            for (const Block* s : b->succs)
                if (s->id <= b->id) {
                    f->loops = true;
                    if (hoist_candidates) back.push_back({s->id, b->id});
                }
            for (Inst* i : b->insts) {
                constexpr u64 lo = op_bit_lo(Op::Store) | op_bit_lo(Op::MemCopy) | op_bit_lo(Op::Call)
                    | op_bit_lo(Op::Syscall) | op_bit_lo(Op::VMem);
                constexpr u64 hi = op_bit_hi(Op::Store) | op_bit_hi(Op::MemCopy) | op_bit_hi(Op::Call)
                    | op_bit_hi(Op::Syscall) | op_bit_hi(Op::VMem);
                if (!op_in(i->op, lo, hi)) continue;
                switch (i->op) {
                    case Op::Store:
                    case Op::MemCopy: {
                        if (other) break;
                        i32 p = param_of(i->ops[0]);
                        if (p >= 0 && p < 64) w |= u64{1} << p;
                        else if (p != own_local) other = true;
                        break;
                    }
                    case Op::Call: {
                        const Function* g = i->callee;
                        if (hoist_candidates && pure_call(i)) pure_blocks.push_back(b->id);
                        if (!g || g->blocks.empty()) {
                            other = true;
                            break;
                        }
                        Site st{g, u32(args.size()), 0, b->id};
                        for (usize k = 0; k < i->ops.size() && k < 64 && !other; ++k) {
                            i32 p = param_of(i->ops[k]);
                            if (p == own_local) continue;
                            args.push_back({static_cast<u32>(k), p >= 0 && p < 64 ? p : other_memory});
                        }
                        st.count = u32(args.size()) - st.first;
                        sites.push_back(st);
                        break;
                    }
                    case Op::Syscall: other = true; break;
                    case Op::VMem: other |= i->ops.size() > 1 && i->ty == Ty::None; break;
                    default: break;
                }
                if (other && !hoist_candidates) break;
            }
            if (other && !hoist_candidates) break;
        }
        f->writes_other = other;
        f->may_hang = f->loops && has_endless_loop(*f);
        if (!other) f->written_params = w;
        own[fi].sites = u32(sites.size()) - own[fi].first_site;
        if (hoist_candidates) {
            auto in_loop = [&](i32 id) {
                return any_of(back, [&](auto e) { return e.first <= id && id <= e.second; });
            };
            for (u32 si = own[fi].first_site; si < sites.size(); ++si) sites[si].block = in_loop(sites[si].block);
            own[fi].pure_calls = any_of(pure_blocks, in_loop);
        }
    }
}
void WriteSummaries::solve() {
    Vec<u32> open;
    for (usize fi = 0; fi < m.funcs.size(); ++fi)
        if (own[fi].sites && !m.funcs[fi]->writes_other) open.push_back(u32(fi));
    for (bool changed = true; changed; std::ranges::reverse(open)) {
        changed = false;
        for (u32 fi : open) {
            Function* f = m.funcs[fi];
            u64 w = f->written_params;
            bool other = false;
            bool hangs = f->may_hang;
            const Vec<Arg>& args = args_of[fi / chunk];
            for (u32 si = own[fi].first_site, se = si + own[fi].sites; si < se && !other; ++si) {
                const Site& st = sites_of[fi / chunk][si];
                if (st.g->writes_other) {
                    other = true;
                    break;
                }
                hangs |= st.g->may_hang;
                if (!st.g->written_params) continue;
                for (u32 a = st.first; a < st.first + st.count; ++a) {
                    if (!(st.g->written_params >> args[a].k & 1)) continue;
                    if (args[a].p < 0) {
                        other = true;
                        break;
                    }
                    w |= u64{1} << args[a].p;
                }
            }
            if (hangs != f->may_hang) f->may_hang = hangs, changed = true;
            if (other) {
                f->writes_other = true, changed = true;
            } else if (w != f->written_params) {
                f->written_params = w, changed = true;
            }
        }
        erase_if(open, [&](u32 fi) { return m.funcs[fi]->writes_other; });
    }
    if (!hoist_candidates) return;
    hoist_candidates->clear();
    for (usize fi = 0; fi < m.funcs.size(); ++fi) {
        bool any = own[fi].pure_calls;
        for (u32 si = own[fi].first_site, se = si + own[fi].sites; si < se && !any; ++si) {
            const Function* g = sites_of[fi / chunk][si].g;
            any = sites_of[fi / chunk][si].block && !g->writes_other && !g->written_params && g->loops && !g->reg_ret
                && g->ret_ty != Ty::None;
        }
        if (any) hoist_candidates->push_back(m.funcs[fi]);
    }
}
}

void compute_write_summaries(Module& m, Vec<Function*>* hoist_candidates) {
    WriteSummaries w{m, hoist_candidates, 32};
    u64 work = 0;
    for (const Function* f : m.funcs) work += f->blocks.size();
    parallel_runs(m.funcs.size(), w.chunk, 8 * work * work_ns,
                  [&](usize, usize begin, usize end) { w.scan(begin, end); });
    w.solve();
}

void compute_no_capture(Module& m) {
    for (Function* f : m.funcs) f->no_capture.assign(f->params.size(), f->naked_asm ? 0 : 1);
    struct Walk {
        Vec<u32> seen;
        u32 stamp = 0;
        Vec<Inst*> work;
    };
    Vec<UseLists> users_of(m.funcs.size());
    auto captures = [](Function* f, const UseLists& users, Inst* arg, Walk& w) {
        if (w.seen.size() < usize(f->next_id)) w.seen.resize(usize(f->next_id), 0);
        ++w.stamp;
        w.work.assign(1, arg);
        w.seen[arg->id] = w.stamp;
        while (!w.work.empty()) {
            Inst* v = take_back(w.work);
            for (u32 n = users.start[v->id]; n < users.start[v->id + 1]; ++n) {
                Inst* u = users.list[n];
                if (is_int_compare(u->op)) continue;
                switch (u->op) {
                    case Op::Load:
                    case Op::MemCopy: continue;
                    case Op::Store:
                        if (u->ops[1] == v) return true;
                        continue;
                    case Op::Syscall:
                        if (!is_atomic_access(asm_kind(u))) return true;
                        for (usize k = 0; k < u->ops.size(); ++k)
                            if (u->ops[k] == v && k != 1) return true;
                        continue;
                    case Op::Call:
                        for (usize k = 0; k < u->ops.size(); ++k)
                            if (u->ops[k] == v
                                && !(u->callee && k < u->callee->no_capture.size() && u->callee->no_capture[k]))
                                return true;
                        continue;
                    case Op::Add:
                    case Op::Sub:
                    case Op::Phi:
                    case Op::Select:
                    case Op::Copy:
                        if (w.seen[u->id] != w.stamp) {
                            w.seen[u->id] = w.stamp;
                            w.work.push_back(u);
                        }
                        continue;
                    default: return true;
                }
            }
        }
        return false;
    };
    Vec<Vec<u32>> captured(m.funcs.size());
    Vec<u8> queued(m.funcs.size(), 0);
    Vec<u32> next;
    UnorderedMap<const Function*, u32> pos;
    for (usize k = 0; k < m.funcs.size(); ++k) pos.emplace(m.funcs[k], u32(k));
    Vec<Vec<u32>> callees(m.funcs.size()), callers(m.funcs.size());
    u64 work = 0;
    Vec<u32> order = largest_first(
        m.funcs.size(), [&](usize k) { return function_size(*m.funcs[k]); }, work, true
    );
    WriteSummaries writes{m, nullptr, 1};
    for (bool first = true; !order.empty(); first = false) {
        parallel_for(order, work * work_ns, [&](u32 k) {
            Function& f = *m.funcs[k];
            captured[k].clear();
            if (first) {
                writes.scan(k, usize{k} + 1);
                check_calls(f);
                for (Inst* i : f.calls)
                    if (i->callee)
                        if (auto it = pos.find(i->callee); it != pos.end()) callees[k].push_back(it->second);
            }
            if (f.blocks.empty()) return;
            Walk w;
            for (Inst* i : f.blocks[0]->insts) {
                if (i->op != Op::Arg || i->ty != Ty::I64) continue;
                usize p = usize(i->imm);
                if (p >= f.no_capture.size() || !f.no_capture[p]) continue;
                if (users_of[k].empty()) users_of[k].build(f);
                if (captures(&f, users_of[k], i, w)) captured[k].push_back(u32(p));
            }
        });
        if (first)
            for (usize k = 0; k < m.funcs.size(); ++k)
                for (u32 g : callees[k]) callers[g].push_back(u32(k));
        next.clear();
        work = 0;
        for (u32 k : order) {
            if (captured[k].empty()) continue;
            for (u32 p : captured[k]) m.funcs[k]->no_capture[p] = 0;
            for (u32 c : callers[k])
                if (!queued[c]) {
                    queued[c] = 1;
                    next.push_back(c);
                    work += m.funcs[c]->next_id;
                }
        }
        for (u32 c : next) queued[c] = 0;
        order.swap(next);
    }
    writes.solve();
}

static bool precise_form(const AliasInfo& ai, const Inst* addr, i64 width, bool* strided, i64* lo, i64* hi) {
    i64 off = ai.offset_of(addr), c = 0;
    if (off != AliasInfo::unknown_offset) {
        *strided = false;
        *lo = off;
        *hi = off + width;
        return true;
    }
    i64 st = ai.stride_of(addr, &c);
    if (!st) return false;
    *strided = true;
    *lo = ((c % st) + st) % st;
    *hi = *lo + width;
    return true;
}

void MemoryWrites::add(const AliasInfo& ai, const Inst* i) {
    if (i->op == Op::Store && ai.class_of(i->ops[0]) == AliasInfo::unknown_class) {
        if (const Inst* o = ai.buffer_owner(i->ops[0])) {
            if (!rest) rest = std::make_shared<MemoryWrites>(*this);
            if (!contains(owners, o)) {
                if (owners.size() < 4) owners.push_back(o);
                else many_owners = true;
            }
            add_one(ai, i);
            return;
        }
    }
    if (rest) rest->add_one(ai, i);
    add_one(ai, i);
}

void MemoryWrites::add_one(const AliasInfo& ai, const Inst* i) {
    switch (i->op) {
        case Op::Call: {
            calls = true;
            if (pure_call(i)) return;
            const Function* g = i->callee;
            if (grows_call(i)) {
                typed_unknown |= tbaa_bit(TbaaHdr);
                named = true;
                ai.for_each_passed_class(i, [&](i32 c) { written[c] = 2; });
                return;
            }
            if (!g || g->writes_other) {
                unknown = true;
                ai.for_each_passed_class(i, [&](i32 c) { written[c] = 2; });
                return;
            }
            for (usize k = 0; k < i->ops.size() && k < 64; ++k) {
                if (!(g->written_params >> k & 1)) continue;
                i32 c = ai.class_of(i->ops[k]);
                if (c == AliasInfo::unknown_class) {
                    unknown = true;
                    continue;
                }
                class_bits |= AliasInfo::class_bit(c);
                if (ai.addressable(c)) {
                    escaping_types |= tbaa_bit(TbaaAny);
                    if (!ai.is_local_class(c)) escaping_global_types |= tbaa_bit(TbaaAny);
                }
                written[c] = 2;
            }
            return;
        }
        case Op::VMem:
            if (i->ops.size() == 1 || i->ty != Ty::None) return;
            unknown = calls = true;
            return;
        case Op::Syscall: unknown = calls = true; return;
        case Op::Store:
        case Op::MemCopy: {
            u32 tb = tbaa_bit(i->op == Op::Store ? i->tbaa : u8{TbaaAny});
            store_types |= tb;
            i32 c = ai.class_of(i->ops[0]);
            if (c == AliasInfo::unknown_class) {
                u64 m = ai.roots_of(i->ops[0]);
                if (!(m & 1)) {
                    root_writes |= m;
                    escaping_types |= tb;
                    escaping_global_types |= tb;
                } else if (tb != tbaa_bit(TbaaAny)) {
                    typed_unknown |= tb;
                } else {
                    unknown = true;
                }
                return;
            }
            class_bits |= AliasInfo::class_bit(c);
            if (ai.addressable(c)) {
                escaping_types |= tb;
                if (!ai.is_local_class(c)) escaping_global_types |= tb;
            }
            bool strided;
            i64 lo, hi;
            if (i->op == Op::Store && written[c] != 2
                && precise_form(ai, i->ops[0], ty_size(i->mem), &strided, &lo, &hi)) {
                written[c] = 1;
                precise.push_back({c, strided, lo, hi});
            } else {
                written[c] = 2;
            }
            return;
        }
        default: return;
    }
}

bool MemoryWrites::clobbers_load(const AliasInfo& ai, const Inst* load) const {
#if FTLC_CUDA
    if (ai.frozen(ai.class_of(load->ops[0]))) [[unlikely]] return false;
#endif
    if (rest && !many_owners) {
        const Inst* b = load->ops[0];
        while (b->op == Op::Add && b->ty == Ty::I64 && b->ops[1]->is_const()) b = b->ops[0];
        if (std::all_of(owners.begin(), owners.end(), [&](const Inst* o) { return o == b; }))
            return rest->clobbers_load(ai, load);
    }
    u32 seen = load->tbaa == TbaaAny ? ~0u : tbaa_bit(load->tbaa) | tbaa_bit(TbaaAny);
    if (!calls && !(store_types & seen)) return false;
    bool unk = unknown || (typed_unknown & seen);
    i32 c = ai.class_of(load->ops[0]);
    if (c == AliasInfo::unknown_class) {
        u64 m = ai.roots_of(load->ops[0]);
        if (!(m & 1)) return unk || (m & (root_writes | class_bits));
    }
    if (c == AliasInfo::unknown_class)
        return unk || ((ai.arg_based(load->ops[0]) ? escaping_global_types : escaping_types) & seen);
    if (written[c] == 2 || (root_writes & AliasInfo::class_bit(c))
        || (ai.addressable(c) ? unk : ai.escapes(c) && (unknown || named) && calls))
        return true;
    if (!written[c]) return false;
    bool strided;
    i64 lo, hi;
    if (!precise_form(ai, load->ops[0], ty_size(load->mem), &strided, &lo, &hi)) return true;
    auto by_cls = [](const Precise& a, const Precise& b) { return a.cls < b.cls; };
    if (precise_sorted != precise.size()) sort(precise, by_cls), precise_sorted = precise.size();
    auto [b, e] = std::equal_range(precise.begin(), precise.end(), Precise{c, false, 0, 0}, by_cls);
    return std::any_of(b, e, [&](const Precise& p) { return p.strided != strided || (p.lo < hi && lo < p.hi); });
}

bool shared_index_form(const AliasInfo& ai, Inst* addr, i32 c, IndexPart* v, i64* off) {
    i64 outer = 0;
    Inst* a = addr;
    while (a->op == Op::Add && a->ty == Ty::I64 && a->ops[1]->is_const())
        if (__builtin_add_overflow(outer, a->ops[1]->imm, &outer)) return false;
        else a = a->ops[0];
    if (a->op != Op::Add || a->ty != Ty::I64) return false;
    for (int side = 0; side < 2; ++side) {
        Inst* p = a->ops[side];
        Inst* q = a->ops[1 - side];
        if (ai.class_of(p) != c || q->is_const() || ai.class_of(q) != AliasInfo::unknown_class) continue;
        i64 o = ai.offset_of(p);
        if (o == AliasInfo::unknown_offset) continue;
        i64 scale = 1, k = 0;
        for (int depth = 0; depth < 6 && q->ty == Ty::I64 && q->ops.size() == 2 && q->ops[1]->is_const(); ++depth) {
            i64 m = q->ops[1]->imm;
            if (m > (i64{1} << 20) || m < -(i64{1} << 20)) return false;
            if (q->op == Op::Add) k += m * scale;
            else if (q->op == Op::Shl && m >= 0 && m < 16) scale <<= m;
            else if (q->op == Op::Mul && m > 0 && m < (1 << 16)) scale *= m;
            else break;
            q = q->ops[0];
            if (scale > (i64{1} << 20) || k > (i64{1} << 12) || k < -(i64{1} << 12)) return false;
        }
        o += outer + k;
        if (o < -(i64{1} << 12) || o > (i64{1} << 12)) return false;
        *v = {q, scale}, *off = o;
        return true;
    }
    return false;
}

}
