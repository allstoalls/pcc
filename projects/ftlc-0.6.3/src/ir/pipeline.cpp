// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "ir/passes.h"

#include <atomic>
#include <cstdlib>
#include <cstring>

#include "arch/wasm/structure.h"
#include "ir/alias.h"
#include "ir/cfg.h"
#include "ir/facts.h"
#include "ir/util.h"

namespace Ftl::IR {

u64 function_size(const Function& f) {
    u64 n = 0;
    for (const Block* b : f.blocks) n += b->insts.size();
    return n;
}
Vec<u32> function_order(Module& m, const Vec<Function*>& funcs, FunctionSizes*& last, u64& work) {
    last = in_parallel_job() ? nullptr : &m.function_sizes;
    if (last && &funcs != &m.funcs) *last = {}, last = nullptr;
    bool known = last && last->list == funcs.data() && last->n == funcs.size() && !funcs.empty();
    return largest_first(
        funcs.size(), [&](usize k) { return known ? last->sizes[k] : function_size(*funcs[k]); }, work,
        !known
    );
}

template <class F>
static void callees_first(Module& m, InitList<Function*> helpers, F&& fn) {
    usize n = m.funcs.size();
    UnorderedMap<const Function*, u32> index;
    index.reserve(n);
    for (usize k = 0; k < n; ++k) index[m.funcs[k]] = u32(k);
    Vec<Vec<u32>> callees(n), before(n);
    Vec<u64> size(n), done(n, 0), rank(n, 0);
    for_each_function(m, m.funcs, [&](Function& f, usize k) {
        size[k] = function_size(f) + 8;
        for (const Function* h : helpers)
            if (h && h != &f)
                if (auto it = index.find(h); it != index.end()) callees[k].push_back(it->second);
        for (const Inst* i : insts_of(f))
            if (i->op == Op::Call && i->callee && i->callee != &f)
                if (auto it = index.find(i->callee); it != index.end()) callees[k].push_back(it->second);
        sort_unique(callees[k]);
    }, false);
    u64 work = 0;
    for (u64 s : size) work += s;
    u64 early = max<u64>(work / 48, 4096), latest = max<u64>(work / 12, 4096);
    Vec<u8> state(n, 0);
    Vec<u32> order;
    order.reserve(n);
    Vec<Pair<u32, u32>> stack;
    for (u32 root = 0; root < n; ++root) {
        if (state[root]) continue;
        stack.push_back({root, 0}), state[root] = 1;
        while (!stack.empty()) {
            auto& [k, at] = stack.back();
            if (at < callees[k].size()) {
                u32 g = callees[k][at];
                if (!state[g]) {
                    stack.push_back({g, 0}), state[g] = 1;
                    continue;
                }
                ++at;
                if (state[g] == 2 && (done[g] <= early || done[g] + size[k] <= latest)) before[k].push_back(g);
                continue;
            }
            u32 v = k;
            stack.pop_back();
            for (u32 g : before[v]) done[v] = max(done[v], done[g]), m.funcs[v]->codegen_after.push_back(m.funcs[g]);
            sort(m.funcs[v]->codegen_after, std::less<const Function*>{});
            done[v] += size[v], state[v] = 2;
            order.push_back(v);
        }
    }
    for (usize q = n; q-- > 0;) {
        u32 v = order[q];
        rank[v] += size[v];
        for (u32 g : before[v]) rank[g] = max(rank[g], rank[v]);
    }
    parallel_graph(order, before, rank, work * work_ns, [&](u32 k) { fn(*m.funcs[k]); });
}

static bool has_small_allocas(const Function& f) {
    for (const Inst* i : f.blocks[0]->insts) {
        if (i->op == Op::Alloca ? i->imm > 4 && i->imm <= split_local_max : !i->is_const() && i->op != Op::Arg)
            return i->op == Op::Alloca;
    }
    return false;
}
static bool has_entry_allocas(const Function& f) {
    for (const Inst* i : f.blocks[0]->insts)
        if (i->op == Op::Alloca && i->imm > 1 && i->imm <= split_local_max) return true;
    return false;
}
static bool has_vector_accesses(const Function& f) {
    return any_inst(f, [](const Inst* i) { return is_ivec_ty(i->mem) && (i->op == Op::Load || i->op == Op::Store); });
}
static bool has_floats(const Function& f) {
    return any_inst(f, [](const Inst* i) {
        return i->ty == Ty::F32 || i->ty == Ty::F64 || i->ty == Ty::V2F64 || i->mem == Ty::F32 || i->mem == Ty::F64;
    });
}
static bool has_sign_extended(const Function& f) {
    return any_inst(f, [](const Inst* i) {
        if (i->op == Op::SExt) return i->ty == Ty::I64 && i->ops[0]->ty == Ty::I32;
        return i->op == Op::Load && i->mem_signed && (i->mem == Ty::I8 || i->mem == Ty::I16 || i->mem == Ty::I32);
    });
}
static bool is_three_way(const Inst* i) {
    auto gt = [](const Inst* c) {
        return c->op == Op::Sgt || c->op == Op::Ugt || c->op == Op::Slt || c->op == Op::Ult;
    };
    return i->op == Op::Sub && i->ty == Ty::I32 && ((gt(i->ops[0]) && gt(i->ops[1])) || i->ops[1]->op == Op::Mul);
}
static bool has_equality_chain(const Function& f) {
    int n = 0;
    for (const Block* b : f.blocks)
        if (b->insts.size() == 2 && b->insts[1]->op == Op::CondBr && b->insts[0]->op == Op::Eq && ++n == 2)
            return true;
    return false;
}
static bool has_choice_loads(const Function& f) {
    return any_inst(f, [](const Inst* i) {
        if (i->op != Op::Load) return false;
        const Inst* a = i->ops[0]->op == Op::Add ? i->ops[0]->ops[0] : i->ops[0];
        return a->op == Op::Select || a->op == Op::Phi;
    });
}
static u64 fingerprint(const Function& f) {
    u64 h = 0;
    auto mix = [&h](u64 v) { h = (h ^ v) * 0x100000001b3ull + (h >> 29); };
    for (const Block* b : f.blocks) {
        mix(reinterpret_cast<uintptr_t>(b));
        for (const Block* s : b->succs) mix(reinterpret_cast<uintptr_t>(s));
        for (const Inst* i : b->insts) {
            mix(reinterpret_cast<uintptr_t>(i)), mix(u64(i->imm));
            mix(u64(i->op) | u64(i->ty) << 8 | u64(i->mem) << 16
                | u64{i->dead} << 24 | u64{i->mem_signed} << 25 | u64{i->boolean} << 26);
            for (const Inst* o : i->ops) mix(reinterpret_cast<uintptr_t>(o));
        }
    }
    return h;
}
template <class Run>
static bool skipped(Function& f, Run run, const char* what) {
    if (!verify_memos()) [[likely]] return false;
    u64 before = fingerprint(f);
    if (run() || fingerprint(f) != before)
        fatal("internal: {}: {} changed what its gate skipped", f.name, what);
    return false;
}
#ifdef FTL_CHECKED
static u64 checked_print(const Function& f) {
    auto through = [](const Block* s) {
        for (int n = 0; n < 8 && s->insts.size() == 1 && s->insts[0]->op == Op::Br; ++n) s = s->succs[0];
        return s;
    };
    u64 h = 0;
    for (const Block* b : f.blocks) {
        if (b != f.blocks[0] && through(b) != b) continue;
        u64 bh = reinterpret_cast<uintptr_t>(b);
        for (const Block* s : b->succs) bh = (bh ^ reinterpret_cast<uintptr_t>(through(s))) * 0x100000001b3ull;
        for (const Inst* i : b->insts) bh = (bh ^ reinterpret_cast<uintptr_t>(i)) * 0x100000001b3ull + content_hash(i);
        h += bh;
    }
    return h;
}
struct PrintKey {
    const Function* f;
    u32 ir, cfg;
    i32 ids;
    bool operator==(const PrintKey&) const = default;
};
static thread_local Pair<PrintKey, u64> last_print;
template <class Run>
static bool attempt(Function& f, Run run, const char* what) {
    static const bool claims = getenv("FTLC_PASS_CLAIMS");
    if (!strncmp(what, "(collapse_nests(", 16)) return run();
    using Key = PrintKey;
    auto& last = last_print;
    auto key = [&f] { return Key{&f, f.ir_epoch, f.cfg_epoch, f.next_id}; };
    Key k = key();
    u64 before = last.first == k ? last.second : checked_print(f);
    bool changed = run();
    if (changed && !claims) return true;
    u64 after = key() == k ? before : checked_print(f);
    last = {key(), after};
    if (!changed && after != before) fatal("internal: {} returned no change but altered {}", what, f.name);
    if (changed && after == before) fprintf(stderr, "pass claim: %s\n", what);
    return changed;
}
#define GATED(want, call) \
    ((want) ? attempt(f, [&] { return bool(call); }, #call) : skipped(f, [&] { return bool(call); }, #call))
#else
#define GATED(want, call) ((want) ? bool(call) : skipped(f, [&] { return bool(call); }, #call))
#endif

static void simplify_rounds(Function& f, int max, bool early) {
    thread_local OfferedUses uses;
    uses.counts.clear();
    for (int iter = 0; iter < max; ++iter) {
        bool c = iter == 0 && fold_known_compares(f);
        c |= simplify(f, !early, &uses);
        if (early) c |= simplify_cfg(f);
        if (!c && iter > 0) break;
        if (uses.asked && iter + 1 < max) c |= eliminate_dead_code(f, uses.counts);
        else c |= eliminate_dead_code(f), uses.counts.clear();
        if (!c) break;
    }
}

static bool resolve_constant_p(Function& f) {
    if (!f.constant_p) return false;
    f.constant_p = false;
    auto is_cp = [](const Inst* i) { return is_asm(i, AsmOp::ConstantP); };
    if (!any_of(f.blocks, [&](const Block* b) { return any_of(b->insts, is_cp); }))
        return false;
    simplify(f);
    for (Inst* i : insts_of(f))
        if (is_cp(i)) become_const(i, i->ops[0]->op == Op::Const || i->ops[0]->op == Op::FConst ? 1 : 0);
    return true;
}

void cleanup_function(const Module& m, Function& f) {
    if (f.dispatch_arg >= 0) resolve_constant_p(f);
    lower_builtin_calls(m, f);
    simplify_cfg(f);
    promote_allocas(f);
    bool small = f.blocks.size() <= 128;
    if (small) fold_ranged_checks(f);
    auto rounds = [](Function& g) { simplify_rounds(g, 8, true); };
    rounds(f);
    if (small && has_entry_allocas(f) && unroll_local_loops(f, 4)) {
        rounds(f);
        if (sroa(f, {.vectors = false, .small = true, .fields = true})) rounds(f);
    }
}

static bool all_small_locals_escape(const Function& f) {
    const Block* entry = f.blocks[0];
    Inst* cand[16];
    usize n = 0, escaped = 0;
    for (Inst* i : entry->insts)
        if (i->op == Op::Alloca && i->imm >= 5 && i->imm <= split_local_max) {
            if (n == 16) return false;
            cand[n++] = i;
        }
    for (const Block* b : f.blocks)
        for (const Inst* i : b->insts) {
            if (i->op == Op::MemCopy || ((i->op == Op::Load || i->op == Op::Store) && is_ivec_ty(i->mem))) return false;
            for (usize k = 0; escaped < n && k < i->ops.size(); ++k) {
                Inst* o = i->ops[k];
                if (o->op != Op::Alloca || o->block != entry
                    || (k == 0 && (i->op == Op::Load || i->op == Op::Store || i->op == Op::Add)))
                    continue;
                for (usize c = escaped; c < n; ++c)
                    if (cand[c] == o) swap(cand[c], cand[escaped++]);
            }
        }
    return escaped == n;
}

bool scalarize_small_locals(Function& f) {
    if (!has_small_allocas(f)) return false;
    bool skip = all_small_locals_escape(f);
    if (skip && !verify_memos()) return false;
    bool copies = expand_small_mem_copies(f, true);
    if (copies) canonicalize_constants(f);
    if (!sroa(f, {.vectors = false, .fields = true, .promote = copies}) && !copies) return false;
    if (skip) fatal("internal: scalarize_small_locals changed {}, its pre-check said nothing", f.name);
    simplify_rounds(f, 8, true);
    return true;
}

static bool form_fp_abs(Function& f);
static void checked_dominance(Function& f, [[maybe_unused]] const char* after) {
#ifdef FTL_CHECKED
    verify(f);
    check_edits(f, after);
    struct Saved {
        i32 id, rpo, depth;
        Block* idom;
        u32 last_kid;
    };
    Vec<Block*> order = f.blocks;
    Vec<Saved> saved;
    for (Block* b : order) saved.push_back({b->id, b->rpo, b->loop_depth, b->idom, b->last_kid});
    Vec<DomKid> kids = f.dom_kids;
    u32 epochs[5] = {f.cfg_epoch, f.rpo_epoch, f.dom_epoch, f.loop_epoch, f.reach_epoch};
    number_blocks(f);
    Vec<u8> seen(order.size(), 0);
    Vec<Block*> stack = {order[0]};
    seen[0] = 1;
    usize reached = 1;
    while (!stack.empty()) {
        Block* b = take_back(stack);
        for (Block* s : b->succs)
            if (!seen[s->id]) seen[s->id] = 1, ++reached, stack.push_back(s);
    }
    if (reached == order.size()) {
        compute_rpo(f);
        compute_dominators(f);
        verify_dominance(f, after);
    }
    f.blocks = order;
    for (usize k = 0; k < order.size(); ++k) {
        Block* b = order[k];
        b->id = saved[k].id, b->rpo = saved[k].rpo, b->loop_depth = saved[k].depth, b->idom = saved[k].idom;
        b->last_kid = saved[k].last_kid;
    }
    f.dom_kids = std::move(kids);
    f.cfg_epoch = epochs[0], f.rpo_epoch = epochs[1], f.dom_epoch = epochs[2], f.loop_epoch = epochs[3];
    f.reach_epoch = epochs[4];
#else
    (void)f;
#endif
}
#ifdef FTL_CHECKED
constexpr bool lowers_target_ops = true, checks_target_ir = true;
#else
constexpr bool lowers_target_ops = !TargetOps{}.all() || target_fp_to_int_saturates, checks_target_ir = !target_is_x64;
#endif
static void optimize_function(const Module& m, Function& f, int level, Function* const* sincos, Function* memset_fn,
                              Function* memmove_fn, bool new_noreturn) {
    compact_ids(f);
    auto clean = [&f] { simplify(f); simplify_cfg(f); eliminate_dead_code(f); };
    if (resolve_constant_p(f)) clean();
    auto if_convert_rounds = [&f, &m](int max) {
        for (int iter = 0; iter < max && if_convert(f, vectors_free(m, f)); ++iter) {
            simplify_cfg(f);
            fold_branch_selects(f);
            simplify(f);
            eliminate_dead_code(f);
        }
    };
    GATED(new_noreturn, end_noreturn_blocks(f));
    bool tables = false;
    if (level >= 2) {
        bool mc = lower_builtin_calls(m, f);
        bool copies = expand_small_mem_copies(f);
        if (copies || mc) {
            canonicalize_constants(f);
            if (copies) fold_unwritten_loads(m, f);
            eliminate_dead_code(f);
            promote_allocas(f);
        }
        merge_narrow_stores(f);
        if (GATED(has_choice_loads(f), load_through_alloca_phis(f))) {
            eliminate_dead_code(f);
            sroa(f, {.vectors = false, .fields = true, .promote = true});
        }
        if (!f.switches.empty()) {
            switches_to_branches(f);
            if (switch_table_candidates(f) && form_switch_tables(m, f)) clean(), drop_single_phis(f);
        }
        thread_constant_branches(f);
        bool lanes = vector_lane_accesses(m, f);
        if (lanes) eliminate_dead_code(f);
        if (sroa(f)) {
            eliminate_dead_code(f);
            thread_constant_branches(f);
        }
        if (widen_local_fields(f)) eliminate_dead_code(f);
        if (lanes && vector_from_lane_loads(f)) eliminate_dead_code(f);
        if (float_phi_webs(f)) simplify(f), eliminate_dead_code(f);
        if ((tables = constant_local_tables(m, f))) fold_unwritten_loads(m, f), eliminate_dead_code(f);
        if (sanitize.checks && fold_ranged_checks(f)) [[unlikely]] clean();
        if (widen_sign_extensions(f)) eliminate_dead_code(f);
        if (widen_counted_extensions(f)) eliminate_dead_code(f);
        if (GATED(any_inst(f, [](const Inst* i) { return is_ivec_ty(i->ty); }), fold_vector_constants(m, f)))
            eliminate_dead_code(f);
        number_blocks(f);
        bool loops = has_cycle(f, true);
        if (GATED(loops, propagate_loop_constants(f))) {
            clean();
            if (remove_empty_counted_loops(f)) clean();
        }
        for (int r = 0; r < 8 && GATED(loops, fold_counting_loops(f)); ++r) {
            clean();
            for (int j = 0; j < 3 && if_convert(f, vectors_free(m, f)); ++j) clean();
        }
        propagate_equalities(f);
        local_value_numbering(m, f);
        bool renumber = false;
        if (combine_byte_loads(f)) eliminate_dead_code(f), renumber = true;
        if (combine_byte_stores(f)) eliminate_dead_code(f), renumber = true;
        if (combine_sincos(f, sincos)) eliminate_dead_code(f), renumber = true;
        renumber |= merge_loop_entries(f, 40);
        GATED(loops, hoist_loop_invariants(m, f, false, &renumber));
        checked_dominance(f, "licm");
        if (GATED(loops, retire_narrow_counters(f))) eliminate_dead_code(f);
        if (renumber) local_value_numbering(m, f);
        GATED(loops, promote_loop_loads(f));
        if (phi_join_reloads(f, loops)) local_value_numbering(m, f);
        if (forward_stores_through_joins(f) && widen_sign_extensions(f)) eliminate_dead_code(f);
        simplify_rounds(f, 4, false);
        if (GATED(loops, fold_loop_bound_compares(f))) clean();
#if FTLC_CUDA
        bool exc_folded = false;
        for (int r = 0; r < 3 && fold_exception_flag(m, f); ++r) {
            exc_folded = true;
            simplify_cfg(f), eliminate_dead_code(f);
        }
        if (exc_folded) local_value_numbering(m, f), eliminate_dead_code(f);
#endif
        if (GATED(loops, unswitch_loops(f))) {
            checked_dominance(f, "unswitch");
            simplify(f);
            eliminate_dead_code(f);
        }
        if (sroa(f, {.scalars = promote_vector_buffers(f)})) {
            eliminate_dead_code(f);
            local_value_numbering(m, f);
        }
        if (GATED(loops, recognize_bit_loops(f, (isa_of(m.isa, f) & Popcnt) && !f.no_popcnt && !f.is_runtime)))
            checked_dominance(f, "bitloop"), clean();
        if (GATED(has_equality_chain(f), merge_equality_chains(f))) {
            simplify_cfg(f);
            eliminate_dead_code(f);
        }
        if (fold_branch_conditions(f)) {
            clean();
            if (fold_branch_conditions(f, true)) clean();
            if (f.blocks.size() <= 48) local_value_numbering(m, f), eliminate_dead_code(f);
        }
#if !FTLC_CUDA
        bool exc_folded = fold_exception_flag(m, f);
        if (exc_folded) simplify_cfg(f), eliminate_dead_code(f);
#endif
        if (thread_decided_branches(f)) {
            simplify_cfg(f);
            compute_rpo(f);
            bool back_edge = false;
            for (Block* b : f.blocks)
                for (Block* s : b->succs) back_edge |= s->rpo <= b->rpo;
            if (!back_edge) local_value_numbering(m, f), eliminate_dead_code(f);
        }
        if (exc_folded) forward_stores_through_joins(f);
        if (level >= 3 && GATED(loops, thread_state_machines(f))) {
            checked_dominance(f, "state threads");
            simplify(f);
            simplify_cfg(f);
            eliminate_dead_code(f);
        }
        for (int round = 0; target_has_neon && round < 2 && clamp_conversions(f); ++round) clean();
        if_convert_rounds(3);
        if (GATED(has_choice_loads(f), load_through_alloca_phis(f))) {
            eliminate_dead_code(f);
            sroa(f, {.vectors = false, .promote = true});
            simplify(f);
            eliminate_dead_code(f);
            if_convert_rounds(2);
        }
        if (loops && any_inst(f, is_three_way) && fold_three_way_compares(f)) eliminate_dead_code(f);
        if (GATED(loops, evaluate_constant_loops(f))) clean();
        if (fold_ranged_checks(f)) clean();
        if (bool signs = false; fold_dominated_branches(f, !m.null_checks, &signs)) {
            if (signs) simplify(f);
            simplify_cfg(f);
            eliminate_dead_code(f);
        }
        if (search_sorted_tables(m, f)) clean();
        if (scan_sorted_tables(m, f)) clean();
        if (GATED(loops, unroll_and_jam(m, f))) {
            checked_dominance(f, "jam");
            local_value_numbering(m, f);
            simplify(f);
            eliminate_dead_code(f);
        }
        if (!loops) compute_rpo(f);
        if (GATED(loops, promote_loop_memory(m, f, true))) simplify_cfg(f), eliminate_dead_code(f);
        if (target_unrolls_nests
            && GATED(loops, (collapse_nests(f), unroll_nested_constant_loops(f)))) {
            simplify(f);
            fold_constant_branches(f);
            simplify_cfg(f);
            local_value_numbering(m, f);
            hoist_loop_invariants(m, f);
            eliminate_dead_code(f);
            if (if_convert(f, vectors_free(m, f), false, true)) simplify_cfg(f), simplify(f);
        }
        if (target_has_vec128_int) GATED(loops, reassociate_loop_chains(f, true));
        if (GATED(loops, count_up_loops(f))) {
            simplify(f);
            eliminate_dead_code(f);
        }
        if (GATED(loops, fill_loops_as_memset(f, memset_fn, memmove_fn)))
            simplify_cfg(f), simplify(f), eliminate_dead_code(f);
#if FTLC_CUDA
#else
        if (GATED(loops, remove_empty_counted_loops(f))) clean();
#endif
#if FTLC_CUDA
        while (GATED(loops, remove_empty_counted_loops(f))) clean();
#endif
        if (target_has_vec128_int) canonicalize_constants(f);
        if (target_has_vec128_int && Facts::on) [[unlikely]] Facts::loops_seen(f);
        const bool small = m.optimize_size || (f.attrs & FnAttr::Cold);
        u64 isa = isa_of(m.isa, f);
        if (target_vector_bits
            && GATED(loops, vectorize_loops(f, isa & Avx2, m.zmm, fma_of(m.isa, f), small, &m))) {
            simplify(f);
            fold_constant_branches(f);
            eliminate_dead_code(f);
            if (align_fill_loops(f)) simplify(f);
            checked_dominance(f, "vectorize");
        }
        if (GATED(loops, promote_loop_loads(f, true))) eliminate_dead_code(f);
        bool recips = target_ops().mulh && reciprocal_invariant_divisions(f);
        if (recips) simplify(f), checked_dominance(f, "fastdiv");
        auto fold_copies = [](Function& g) {
            simplify(g);
            fold_constant_branches(g);
        };
        bool full = false;
        if (int unrolled = level < 3 || (loops && (f.attrs & FnAttr::Cold)) ? 0
                : loops ? unroll_loops(f, fold_copies) : GATED(false, unroll_loops(f, fold_copies))) {
            checked_dominance(f, "unroll");
            full = unrolled == 2;
            simplify(f);
            if (full && fold_unwritten_loads(m, f)) simplify(f);
            fold_constant_branches(f);
            bool locals = (f.blocks.size() <= 128 ? has_entry_allocas(f) : has_small_allocas(f)) && simplify_cfg(f);
            if (full) locals |= split_copy_words(f);
            if (full) locals |= expand_small_mem_copies(f, false, true);
            bool promoted = (full || locals) && sroa(f, {.vectors = full, .scalars = locals, .small = true});
            if (promoted) simplify(f);
            if (full && if_convert(f, vectors_free(m, f), false, !promoted)) {
                simplify_cfg(f);
                simplify(f);
            }
            local_value_numbering(m, f);
            if (full && simplify_cfg(f) && combine_byte_loads(f)) simplify(f);
            if (full && combine_byte_stores(f)) simplify(f);
            if (full && lower_builtin_calls(m, f)) simplify(f);
            if (full && target_has_vec128_int) vector_shift_immediates(m, f);
            eliminate_dead_code(f);
            if (full && target_has_x86_vector_ops && (isa & Avx2) && !m.optimize_size
                && GATED(loops, vectorize_permutations(f) | ((lane_candidates(f) & 1) && vectorize_lanes(f, &m, true)))) {
                simplify(f);
                eliminate_dead_code(f);
                checked_dominance(f, "groups");
            }
            if (full && GATED(has_equality_chain(f), merge_equality_chains(f)))
                simplify_cfg(f), eliminate_dead_code(f);
        }
        if (GATED(loops, promote_loop_memory(m, f))) {
            simplify_cfg(f);
            local_value_numbering(m, f);
            eliminate_dead_code(f);
        }
        if (recips) simplify(f), simplify_rounds(f, 2, false);
        if (eliminate_dead_stores(m, f)) {
            eliminate_dead_code(f);
            if (combine_byte_loads(f)) simplify(f), eliminate_dead_code(f);
        }
        if (loops && drop_stores_of_loaded_values(f)) {
            drop_dead(f);
            eliminate_dead_code(f);
            simplify_cfg(f);
            if (drop_implied_tests(f)) simplify_cfg(f), eliminate_dead_code(f);
        }
        GATED(loops, reassociate_loop_chains(f));
        reassociate_by_height(f);
        if (target_has_vec128_int && slp_vectorize(m, f)) {
            local_value_numbering(m, f);
            eliminate_dead_code(f), checked_dominance(f, "slp");
        }
        bool floats = has_floats(f);
        if (target_has_vec128_int && GATED(floats, slp_vectorize_f32x4(m, f)))
            local_value_numbering(m, f), eliminate_dead_code(f), checked_dominance(f, "slp f32x4");
        if (target_has_vec128_int && slp_vectorize_int(m, f))
            local_value_numbering(m, f), eliminate_dead_code(f), checked_dominance(f, "slp int");
        if constexpr (target_has_neon)
            if (full && !small && vectorize_records(f)) simplify(f), eliminate_dead_code(f), checked_dominance(f, "records");
        if constexpr (target_has_neon)
            if (neon_shift_immediates(m, f)) eliminate_dead_code(f);
        if (split_combined_stores(f)) eliminate_dead_code(f);
        if (split_reloaded_copies(f)) eliminate_dead_code(f);
        if (GATED(loops, reduce_counter_products(f))) eliminate_dead_code(f);
        GATED(loops, rebase_latch_counters(f));
        bool exts = false, low_halves = false;
        fold_load_extensions(f, exts, low_halves);
        if (exts) fold_extensions(f);
        if (low_halves) narrow_low_half_arith(f);
        bool sx = has_sign_extended(f);
        GATED(sx, zero_extend_unread_signs(f));
        bool zx = any_inst(f, [](const Inst* i) { return i->op == Op::ZExt8 || i->op == Op::ZExt16; });
        bool narrow = zx || (target_has_neon && any_inst(f, [](const Inst* i) { return i->op == Op::SExt8 || i->op == Op::SExt16; }));
        if (GATED(narrow, drop_undemanded_extensions(f)) && target_has_neon) simplify(f);
        if (zx && !sx) sx = has_sign_extended(f);
        GATED(sx, split_chain_sign_loads(f));
        if (GATED(any_inst(f, is_three_way), fold_three_way_compares(f))) eliminate_dead_code(f);
        if (thread_phi_branches(f)) simplify_cfg(f);
        {
            Vec<u32> uses;
            split_branch_compares(f, uses);
            split_branch_conjunctions(f, uses);
        }
        if (thread_decided_branches(f, true)) simplify_cfg(f);
        sink_increments(f);
        if (floats) floats = has_floats(f);
        if (GATED(floats, narrow_floats(f))) eliminate_dead_code(f);
        if (GATED(floats, form_fp_abs(f))) eliminate_dead_code(f);
        if (target_has_x86_vector_ops && (isa_of(m.isa, f) & Avx2)
            && GATED(floats, if_convert(f, vectors_free(m, f), true)))
            simplify_cfg(f), simplify(f), eliminate_dead_code(f);
        if (form_value_tables(m, f)) simplify(f), eliminate_dead_code(f);
        if (duplicate_small_joins(f)) fold_constant_branches(f);
        merge_select_diamonds(f);
        if (fold_nested_minimums(f)) eliminate_dead_code(f);
#if FTLC_CUDA
        GATED(loops, branch_loaded_steps(f));
        GATED(loops, branch_recurrent_selects(f));
#else
        branch_loaded_steps(f);
        branch_recurrent_selects(f);
#endif
        if (target_has_x86_vector_ops) {
#if FTLC_CUDA
            GATED(loops, prefetch_tree_descents(f));
            if (GATED(loops, prefetch_search_probes(f))) eliminate_dead_code(f);
#else
            prefetch_tree_descents(f);
            if (prefetch_search_probes(f)) eliminate_dead_code(f);
#endif
        }
        bool fresh = false;
        bool merged = merge_constant_stores(f, &fresh);
        if (fresh && fold_fresh_local_loads(f)) {
            merge_constant_stores(f);
            merged = true;
        }
        if (merged) eliminate_dead_code(f);
        if constexpr (target_has_x86_vector_ops) merge_zero_stores(f, isa_of(m.isa, f) & Avx2);
        merge_duplicate_phis(f);
        bool decided = false;
        for (Block* b : f.blocks)
            if (!b->insts.empty() && b->insts.back()->op == Op::CondBr) {
                const Inst* c = b->insts.back()->ops[0];
                decided |= c->is_const()
                    || (c->ops.size() == 2 && is_int_compare(c->op)
                        && ((c->ops[0]->is_const() && c->ops[1]->is_const()) || c->ops[0] == c->ops[1]));
            }
        if (decided) {
            fold_known_compares(f);
            simplify(f);
            fold_constant_branches(f);
            simplify_cfg(f);
            eliminate_dead_code(f);
        }
        if (tables && fold_unwritten_loads(m, f)) simplify(f), eliminate_dead_code(f);
        if constexpr (target_carries_loop_values)
            if (carry_loop_values(f)) simplify(f), eliminate_dead_code(f);
        if constexpr (arch_info.arch == Arch::A64)
            if (drop_shift_masks(f)) simplify(f), eliminate_dead_code(f);
        if constexpr (lowers_target_ops)
            if (lower_target_ops(f)) simplify(f), eliminate_dead_code(f);
        canonicalize_constants(f);
        if (reload_constant_loads(m, f)) eliminate_dead_code(f);
        if constexpr (arch_info.arch == Arch::A64)
            if (merge_equal_addresses(f)) eliminate_dead_code(f);
        sink_into_arms(f);
        if (drop_stores_of_loaded_values(f)) drop_dead(f), eliminate_dead_code(f);
        if constexpr (arch_info.arch == Arch::A64)
            if (fold_packed_bytes(f)) eliminate_dead_code(f);
        sink_single_uses(f);
        if constexpr (arch_info.arch == Arch::A64)
            if (compare_tested_bits(f)) eliminate_dead_code(f);
    }
    realign_locals(f);
    if (!f.switches.empty()) lower_switches(f, target_has_jump_tables), canonicalize_constants(f);
    compute_rpo(f);
#ifdef FTL_CHECKED
    checked_dominance(f, "the passes after the last checkpoint");
#else
    if (verify_enabled()) verify(f);
#endif
}
#undef GATED

static Inst* masked_float(Inst* v, i64 mask, Ty fty) {
    if (v->op != Op::And) return nullptr;
    Inst* x = v->ops[0];
    Inst* m = v->ops[1];
    if (x->op == Op::Const) swap(x, m);
    if (m->op != Op::Const || m->imm != mask || x->op != Op::Bitcast || x->ops[0]->ty != fty) return nullptr;
    return x->ops[0];
}
static bool form_fp_abs(Function& f) {
    bool any = false;
    for (Block* b : f.blocks)
        for (usize k = 0; k < b->insts.size(); ++k) {
            Inst* i = b->insts[k];
            if (i->op != Op::Bitcast || (i->ty != Ty::F64 && i->ty != Ty::F32)) continue;
            bool single = i->ty == Ty::F32;
            i64 sign = single ? INT32_MIN : INT64_MIN, abs = single ? INT32_MAX : INT64_MAX;
            if (i->ops[0]->op == Op::Or && i->ops[0]->ty == (single ? Ty::I32 : Ty::I64)) {
                Inst* p = i->ops[0]->ops[0];
                Inst* q = i->ops[0]->ops[1];
                Inst* sb = masked_float(q, sign, i->ty);
                if (!sb) swap(p, q), sb = masked_float(q, sign, i->ty);
                Inst* mag = sb ? masked_float(p, abs, i->ty) : nullptr;
                if (sb && !mag && p->op == Op::Const && p->imm >= 0) {
                    mag = IRBuilder(f).at(b, k).make(Op::FConst, i->ty);
                    mag->fimm = single ? f32_as_f64(std::bit_cast<f32>(u32(p->imm)))
                                       : std::bit_cast<f64>(p->imm);
                    touch(mag);
                }
                if (mag) {
                    set_form(i, Op::FCopySign, {mag, sb});
                    any = true;
                }
                continue;
            }
            if (Inst* sb = masked_float(i->ops[0], sign, i->ty)) {
                Inst* zero = IRBuilder(f).at(b, k).make(Op::FConst, i->ty);
                zero->fimm = 0.0;
                touch(zero);
                set_form(i, Op::FCopySign, {zero, sb});
                any = true;
                continue;
            }
            if (Inst* x = masked_float(i->ops[0], abs, i->ty))
                set_form(i, Op::FAbs, {x}), any = true;
        }
    if (any)
        for (Inst* i : insts_of(f)) {
            if (i->op != Op::FAdd) continue;
            Inst* a = i->ops[0];
            Inst* z = i->ops[1];
            if (a->op == Op::FConst) swap(a, z);
            if (a->op == Op::FAbs && z->op == Op::FConst && z->fimm == 0.0 && !std::signbit(z->fimm))
                set_opcode(i, Op::FAbs), set_operands(i, {a->ops[0]});
        }
    return any;
}

static bool fold_unreachable(Function& f) {
    Vec<u8> never;
    auto is_never = [&](const Block* b) { return !never.empty() && never[b->id]; };
    for (int round = 0; round < 4; ++round) {
        bool grew = false;
        for (Block* b : f.blocks) {
            if (b == f.blocks[0] || is_never(b)) continue;
            for (Inst* i : b->insts) {
                if (!has_side_effects(i->op) && i->op != Op::Load) continue;
                if (i->op == Op::Unreachable || (i->op == Op::Br && is_never(b->succs[0]))) {
                    if (never.empty()) {
                        i32 max_id = 0;
                        for (const Block* x : f.blocks) max_id = std::max(max_id, x->id);
                        never.assign(usize(max_id) + 1, 0);
                    }
                    never[b->id] = 1, grew = true;
                }
                break;
            }
        }
        if (!grew) break;
    }
    if (never.empty()) return false;
    bool changed = false;
    for (Block* b : f.blocks) {
        Inst* t = b->terminator();
        if (!t || t->op != Op::CondBr || never[b->id] || b->succs[0] == b->succs[1]) continue;
        bool d0 = never[b->succs[0]->id], d1 = never[b->succs[1]->id];
        if (d0 == d1) continue;
        Block* keep = d0 ? b->succs[1] : b->succs[0];
        remove_pred(d0 ? b->succs[0] : b->succs[1], b);
        set_form(t, Op::Br, {});
        b->succs = {keep};
        changed = true;
    }
    return changed;
}

static bool crosses_into(const Inst* v, const Block* b) {
    return v->block != b ? v->op != Op::Const && v->op != Op::FConst && v->op != Op::Alloca && v->op != Op::StrAddr
                         : v->crossing;
}

static bool zero_fill_candidate(const Inst* z) {
    return z->op == Op::Store && !z->lifetime && z->ops[1]->is_const(0) && (z->mem == Ty::I64 || z->mem == Ty::I32);
}
static void merge_zero_fills(Function& f, const Vec<Pair<Block*, u32>>& zs) {
    auto base = [](Inst* a) { return a->op == Op::Add && a->ops[1]->is_const() ? a->ops[0] : a; };
    Vec<Inst*> widened, dropped;
    for (usize q = 0; q < zs.size();) {
        Block* b = zs[q].first;
        widened.clear();
        dropped.clear();
        const Vec<Inst*>& in = b->insts;
        for (; q < zs.size() && zs[q].first == b; ++q) {
            usize k = zs[q].second;
            Inst* z = in[k];
            Inst* a = z->ops[0];
            for (usize j = k + 1; j < in.size() && j < k + 8; ++j) {
                Inst* x = in[j];
                if (x->op == Op::Store && x->ops[0] == a) {
                    if (x->mem == z->mem
                        || (x->mem == Ty::I32 && z->mem == Ty::I64 && x->ops[1]->ty == Ty::I32 && !x->ops[1]->is_const())) {
                        dropped.push_back(z);
                        if (x->mem != z->mem) widened.push_back(x);
                    }
                    break;
                }
                bool other_local = x->op == Op::Load && base(x->ops[0])->op == Op::Alloca && base(a)->op == Op::Alloca
                    && base(x->ops[0]) != base(a);
                if (!other_local && (x->op == Op::Load || has_side_effects(x->op) || x->op == Op::Phi)) break;
            }
        }
        if (dropped.empty()) continue;
        Vec<Inst*> out;
        out.reserve(in.size() + widened.size());
        usize w = 0, d = 0;
        for (Inst* i : in) {
            if (d < dropped.size() && dropped[d] == i) {
                ++d;
                i->block = nullptr;
                continue;
            }
            if (w < widened.size() && widened[w] == i) {
                Inst* e = f.new_inst(Op::ZExt, Ty::I64);
                e->ops = {i->ops[1]};
                e->block = b;
                if (crosses_into(e->ops[0], b)) e->crossing = true, f.cross_users.push_back(e);
                out.push_back(e);
                i->mem = Ty::I64;
                set_operand(i, 1, e);
                ++w;
            }
            out.push_back(i);
        }
        b->set_insts(std::move(out));
    }
}

static bool double_negation(const Inst* i) {
    if (!(i->op == Op::Eq || i->op == Op::Ne) || !i->ops[1]->is_const(0)) return false;
    const Inst* x = i->ops[0];
    return i->op == Op::Eq ? x->op == Op::Eq && x->ops[1]->is_const(0) && is_int_compare(x->ops[0]->op)
                           : x->op == Op::ZExt && is_int_compare(x->ops[0]->op);
}
static void fold_double_negations(Function& f, const Vec<Inst*>& nots) {
    Vec<Inst*> inner;
    for (Inst* i : nots) {
        if (!double_negation(i)) continue;
        inner.push_back(i->ops[0]);
        Inst* c = i->ops[0]->ops[0];
        set_opcode(i, c->op);
        set_operands(i, c->ops);
    }
    if (inner.empty()) return;
    Vec<u32> uses;
    count_operand_uses(f, uses);
    Vec<u8> gone(uses.size(), 0);
    while (!inner.empty()) {
        Inst* x = take_back(inner);
        usize id = usize(x->id);
        if (gone[id] || uses[id] || !(x->op == Op::ZExt || is_int_compare(x->op))) continue;
        gone[id] = 1;
        for (Inst* o : x->ops)
            if (--uses[o->id] == 0) inner.push_back(o);
    }
    for (Block* b : f.blocks) b->erase_if([&](const Inst* i) { return gone[i->id]; });
}

static bool fold_constant_conditions(Function& f, bool& changed) {
    bool any = false;
    for (Block* b : f.blocks) {
        Inst* t = b->terminator();
        if (!t || t->op != Op::CondBr) continue;
        Inst* c = t->ops[0];
        if (!is_int_compare(c->op) || !c->ops[0]->is_const() || !c->ops[1]->is_const()) continue;
        bool r = eval_compare(c->op, c->ops[0]->imm, c->ops[1]->imm, c->ops[0]->ty == Ty::I64);
        become_const(c, r);
        any = true;
    }
    if (!any) return false;
    Vec<Block*> before = f.blocks;
    if (!fold_constant_branches(f)) return false;
    changed = true;
    for (Block* b : before)
        if (usize(b->id) >= f.blocks.size() || f.blocks[b->id] != b)
            for (Inst* i : b->insts)
                if (i->op == Op::Call) return true;
    return false;
}

static void find_cross_users(Function& f) {
    f.cross_users.clear();
    for (Block* b : f.blocks)
        for (Inst* i : b->insts) {
            bool crossing = i->op == Op::Phi;
            for (const Inst* o : i->ops) crossing |= crosses_into(o, b);
            i->crossing = crossing;
            if (crossing) f.cross_users.push_back(i);
        }
}

static void note_undefined_calls(Function& f) {
    for (const Inst* i : insts_of(f))
        if (i->op == Op::Call && i->callee && i->callee->undefined)
            std::atomic_ref<bool>(i->callee->undefined_called).store(true, std::memory_order_relaxed);
        else if (is_asm(i, AsmOp::AsmImpossible) && !f.asm_impossible_at)
            f.asm_impossible_at = u64(i->imm) >> 8;
    if (f.asm_impossible_at)
        for (Block* b : f.blocks)
            b->erase_if([](const Inst* i) { return is_asm(i, AsmOp::AsmImpossible); });
}

static bool shareable(const Module& m, const Function& f) {
    return &f != m.main && !f.blocks.empty() && !(f.is_runtime && !f.in_class && !f.tmpl_inst) && !f.c_runtime
        && !f.profiled && !f.naked_asm && !f.memo && !f.code && f.local_consts.empty() && f.fnptr_table.empty()
        && !has_musttail(f);
}

static u64 facts_key(const Function& f) {
    Hasher h;
    auto bytes = [&h](const auto& v) { h.field({reinterpret_cast<const char*>(v.data()), v.size() * sizeof(v[0])}); };
    bytes(f.params), bytes(f.no_capture), bytes(f.restrict_params), bytes(f.deref_params), bytes(f.switch_weights);
    h.add_u64(f.written_params).add_u64(f.asm_impossible_at).add_u64(u64(f.next_id) | u64(f.may_hang) << 63);
    h.add_u64(u64(f.ret_ty) | u64(f.attrs) << 8 | u64(f.sret_size) << 24 | u64(f.ret_align) << 56);
    h.add_u64(u64(f.writes_other) | u64(f.reachable) << 1 | u64(f.avx512_target) << 2 | u64(f.is_runtime) << 3
              | u64(f.fnptr_thunk) << 4 | u64(f.fnptr_unchecked) << 5 | u64(f.undefined) << 6 | u64(f.may_rem) << 7
              | u64(f.may_div) << 8 | u64(f.grows) << 9 | u64(f.vec_alloc) << 10 | u64(f.calls_vec_alloc) << 11
              | u64(f.user_body) << 12 | u64(f.stack_vectors) << 13 | u64(f.declared_inline) << 14
              | u64(f.in_class) << 15 | u64(f.tmpl_inst) << 16 | u64(f.always_inline) << 17 | u64(f.o0_vector) << 18
              | u64(f.calls_setjmp) << 19 | u64(f.never_entered) << 20 | u64(f.weak_inline) << 21
              | u64(f.exc_entry_clear) << 22 | u64(f.keeps_exc_flag) << 23 | u64(f.exc_always) << 24
              | u64(f.loops) << 25 | u64(f.constant_p) << 26 | u64(f.reg_ret) << 27 | u64(f.has_call_hi) << 28
              | u64(f.ret_bool) << 29 | u64(u8(f.allocator)) << 30 | u64(f.align) << 40);
    h.add_u64(u64(f.dispatch_arg) << 32 | f.dispatch_targets).add_u64(u64(f.byval_plan));
    h.add_u64(u64(f.no_popcnt));
    if (f.raises_isa) h.add_u64(f.target_isa | 1ull << 63);
    h.add_u64(f.ret_pieces.size() << 32 | f.arg_pieces.size());
    for (const auto& r : f.ret_pieces) h.add_u64(u64(r.offset) | u64(u8(r.mem)) << 8 | u64(r.sign) << 16);
    for (const auto& a : f.arg_pieces)
        h.add_u64(u64(a.param) | u64(a.align) << 8 | u64(a.p.offset) << 16 | u64(u8(a.p.mem)) << 24
                  | u64(a.p.sign) << 32);
    h.add_u64(f.switches.size());
    for (const SwitchTable& t : f.switches)
        h.add_u64(u64(t.begin) << 32 | t.end).add_u64(u64(t.weights) << 1 | t.in_range);
    for (const SwitchCase& c : f.switch_cases) h.add_u64(c.lo).add_u64(c.hi).add_u64(c.succ);
    return h.finish().lo;
}

static_assert(offsetof(Inst, id) + sizeof(Inst::id) == 16, "an instruction's small fields and id: two words");
static u64 inst_word(const Inst* i, int k) {
    u64 w;
    std::memcpy(&w, reinterpret_cast<const char*>(i) + 8 * k, 8);
    return w;
}

static u64 body_prefix_key(const Function& f, u32 limit) {
    Hasher h;
    for (const Block* b : f.blocks) {
        h.add_u64(u64(b->cold) | u64(b->dispatch) << 1 | u64(b->hint_cold) << 2 | u64(b->in_handler) << 3
                  | u64(b->insts.size()) << 8);
        h.add_u64(b->count).add_u64(u64(b->id) << 32 | u32(b->loop_depth));
        for (const Block* x : b->succs) h.add_u64(u64(x->id));
        h.add_u64(~0ull);
        for (const Block* x : b->preds) h.add_u64(u64(x->id));
        for (const Inst* i : b->insts) {
            if (!limit--) return h.finish().lo;
            h.add_u64(inst_word(i, 0)).add_u64(inst_word(i, 1)).add_u64(u64(i->imm));
            h.add_u64(i->ops.size());
            for (const Inst* o : i->ops) h.add_u64(u64(o->id));
        }
    }
    return h.finish().lo;
}

static bool same_body(const Function& a, const Function& b) {
    if (a.blocks.size() != b.blocks.size()) return false;
    for (usize k = 0; k < a.blocks.size(); ++k) {
        const Block *x = a.blocks[k], *y = b.blocks[k];
        if (x->id != y->id || x->cold != y->cold || x->dispatch != y->dispatch || x->hint_cold != y->hint_cold
            || x->in_handler != y->in_handler
            || x->count != y->count || x->loop_depth != y->loop_depth || x->insts.size() != y->insts.size()
            || x->succs.size() != y->succs.size() || x->preds.size() != y->preds.size())
            return false;
        for (usize j = 0; j < x->succs.size(); ++j)
            if (x->succs[j]->id != y->succs[j]->id) return false;
        for (usize j = 0; j < x->preds.size(); ++j)
            if (x->preds[j]->id != y->preds[j]->id) return false;
        for (usize j = 0; j < x->insts.size(); ++j) {
            const Inst *i = x->insts[j], *o = y->insts[j];
            if (std::memcmp(static_cast<const void*>(i), static_cast<const void*>(o), 16) != 0 || i->imm != o->imm
                || i->ops.size() != o->ops.size())
                return false;
            for (usize n = 0; n < i->ops.size(); ++n)
                if (i->ops[n]->id != o->ops[n]->id) return false;
        }
    }
    return true;
}

static Vec<i32> identical_functions(const Module& m) {
    usize n = m.funcs.size();
    Vec<i32> rep_of(n, -1);
    Vec<u64> keys(n), facts(n);
    UnorderedMap<u64, u32> shapes;
    Vec<u32> at;
    auto keep_shared = [&](auto key_of, u64 cost) {
        parallel_runs(at.size(), 64, at.size() * cost * work_ns, [&](usize, usize begin, usize end) {
            for (usize j = begin; j < end; ++j) keys[at[j]] = key_of(at[j]);
        });
        shapes.clear();
        for (u32 k : at) ++shapes[keys[k]];
        erase_if(at, [&](u32 k) { return shapes[keys[k]] < 2; });
    };
    for (usize k = 0; k < n; ++k)
        if (shareable(m, *m.funcs[k])) at.push_back(u32(k));
    keep_shared([&](u32 k) {
        const Function& f = *m.funcs[k];
        return Hasher().add_u64(function_size(f)).add_u64(f.blocks.size()).add_u64(u64(f.next_id)).finish().lo;
    }, 4);
    keep_shared([&](u32 k) { return body_prefix_key(*m.funcs[k], 32); }, 32);
    keep_shared([&](u32 k) {
        facts[k] = facts_key(*m.funcs[k]);
        return (shapes.find(keys[k])->second > 8 ? body_prefix_key(*m.funcs[k], ~0u) : keys[k]) ^ facts[k];
    }, 16);
    UnorderedMap<u64, Vec<i32>> reps;
    for (u32 k : at) {
        Vec<i32>& rs = reps[keys[k]];
        for (i32 r : rs)
            if (facts[k] == facts[r] && same_body(*m.funcs[k], *m.funcs[r])) {
                rep_of[k] = r;
                break;
            }
        if (rep_of[k] < 0) rs.push_back(i32(k));
    }
    return rep_of;
}

bool module_key(Module& m, Hash128& key) {
    if ((m.asm_fixes && !m.asm_fixes->empty()) || musttail_marked || m.profiled) return false;
    UnorderedMap<const Function*, u32> at;
    for (const Function* f : m.funcs) at.emplace(f, u32(at.size()));
    Atomic<bool> closed{true};
    auto index = [&](const Function* f) {
        if (!f) return ~u64{0};
        auto it = at.find(f);
        if (it != at.end()) return u64(it->second);
        closed = false;
        return ~u64{1};
    };
    Vec<Hash128> parts(m.funcs.size());
    auto bytes = [](Hasher& h, const auto& v) {
        h.field({reinterpret_cast<const char*>(v.data()), v.size() * sizeof(v[0])});
    };
    for_each_function(m, m.funcs, [&](Function& f, usize k) {
        if (f.profiled || f.code || f.memo) closed = false;
        Hasher h;
        h.field(f.name).add_u64(facts_key(f)).add_u64(f.target_isa).add_u64(f.low_isa);
        h.add_u64(u64(f.c_runtime) | u64(f.naked_asm) << 1 | u64(f.raises_isa) << 2 | u64(f.byte_loop) << 3
                  | u64(f.float_selects) << 4 | u64(f.undefined_called) << 5 | u64(f.lowered_scan) << 8
                  | u64(f.late_size) << 16);
        h.add_u64(f.fnptr_table.size());
        for (const Function* t : f.fnptr_table) h.add_u64(index(t));
        h.add_u64(f.local_consts.size());
        for (const Vec<u8>& c : f.local_consts) bytes(h, c);
        h.add_u64(f.blocks.size());
        for (const Block* b : f.blocks) {
            h.add_u64(u64(b->cold) | u64(b->dispatch) << 1 | u64(b->hint_cold) << 2 | u64(b->in_handler) << 3
                      | u64(b->vector_loop) << 4 | u64(b->lane_rest) << 5 | u64(b->likely_case) << 6
                      | u64(b->insts.size()) << 8);
            h.add_u64(b->count).add_u64(u64(b->id) << 32 | u32(b->loop_depth));
            h.add_u64(b->succs.size() << 32 | b->preds.size());
            for (const Block* x : b->succs) h.add_u64(u64(x->id));
            for (const Block* x : b->preds) h.add_u64(u64(x->id));
            for (const Inst* i : b->insts) {
                h.add_u64(inst_word(i, 0)).add_u64(inst_word(i, 1));
                h.add_u64(i->op == Op::Call ? index(i->callee) : u64(i->imm)).add_u64(i->ops.size());
                for (const Inst* o : i->ops) h.add_u64(u64(o->id));
            }
        }
        parts[k] = h.finish();
    });
    Hasher h;
    h.add_u64(parts.size());
    for (const Hash128& p : parts) h.add_u64(p.lo).add_u64(p.hi);
    h.add_u64(m.globals.size());
    for (const Global& g : m.globals) {
        h.field(g.name), bytes(h, g.data);
        h.add_u64(u64(g.size) << 32 | g.align);
        h.add_u64(u64(g.zero) | u64(g.tls) << 1 | u64(g.lazy_guard) << 2 | u64(g.readonly) << 3 | g.relocs.size() << 8);
        for (const Global::Reloc& r : g.relocs)
            h.add_u64(r.offset).add_u64(u64(u32(r.string_index)) << 32 | u32(r.global_index)).add_u64(u64(r.addend));
    }
    h.add_u64(m.strings.size());
    for (const String& s : m.strings) h.field(s);
    h.add_u64(m.string_used.size());
    for (usize k = 0; k < m.string_used.size(); ++k) h.add_u64(m.string_used[k]);
    bytes(h, m.written_globals), bytes(h, m.address_taken_globals), bytes(h, m.const_pool);
    h.add_u64(index(m.main)).add_u64(u64(m.exc_flag)).add_u64(m.isa).add_u64(m.max_memory).add_u64(u64(m.fn_ids));
    h.add_u64(u64(m.lazy_guards) | u64(m.global_uses_ready) << 1 | u64(m.avx2) << 2 | u64(m.zmm) << 3
              | u64(m.popcnt) << 4 | u64(m.fma) << 5 | u64(m.avx512) << 6 | u64(m.null_checks) << 7
              | u64(m.optimize_size) << 8 | u64(m.coroutines) << 9 | u64(m.gnu_vectors) << 10 | u64(m.reactor) << 11
              | u64(m.switch_hints) << 12 | u64(m.strip) << 13);
    h.add_u64(m.callbacks.size());
    for (const auto& [address, f] : m.callbacks) h.add_u64(index(address)).add_u64(index(f));
    h.add_u64(m.host_imports.size() + m.host_exports.size());
    key = h.finish();
    return closed && m.host_imports.empty() && m.host_exports.empty();
}

static void memo_lookup(Module& m, FunctionSink* sink, int level) {
    if (!sink || !sink->memo_on || Facts::on) return;
    if (sink->memo_all) {
        for_each_function(m, m.funcs, [&](Function& f) {
            if (!f.blocks.empty()) sink->memo(f, level);
        });
        return;
    }
    for (Function* f : m.funcs)
        if (f->c_runtime) sink->memo(*f, level);
}

void optimize(Module& m, int level, FunctionSink* sink) {
    auto mark_allocators = [&] {
        bool own_malloc = any_of(m.funcs, [](const Function* f) {
            return (!f->is_runtime || f->user_body) && !f->blocks.empty() && f->name == "malloc";
        });
        for (Function* f : m.funcs)
            f->allocator = f->is_runtime && !f->user_body
                && (f->name == "__ftl_alloc" || (f->name == "__ftl_alloc_raw" && !own_malloc) || f->name == "malloc"
                    || f->name == "calloc"
                    || f->name == "__ftl_malloc_slow");
    };
    m.optimize_size = level == 2;
    bool coroutines = split_coroutines(m, level);
    mark_allocators();
    for (const Function* f : m.funcs)
        if ((!f->is_runtime || f->user_body) && !f->blocks.empty()
            && (f->name == "malloc" || f->name == "calloc" || f->name == "realloc" || f->name == "free"
                || f->name == "aligned_alloc" || f->name == "memcpy" || f->name == "memmove" || f->name == "memset")) {
            for (Function* g : m.funcs) g->grows = false;
            break;
        }
    fold_unwritten_globals(m);
    if (level == 0) {
        Vec<u8> folded(m.funcs.size(), 0);
        CallScan scan{Vec<Vec<Function*>>(m.funcs.size()), Vec<u8>(m.funcs.size(), 0)};
        for_each_function(m, m.funcs, [&](Function& f, usize k) {
            u8 lower = f.lowered_scan;
            bool changed = !f.switches.empty();
            if (changed) lower_switches(f);
            folded[k] = fold_constant_conditions(f, changed);
            if (changed || !(lower & scan_taken)) {
                lower = scan_calls(f, scan.callees[k], scan.vector_insts[k]);
            } else {
                scan.callees[k] = std::move(f.lowered_callees);
                scan.vector_insts[k] = (lower & scan_vector_insts) != 0;
#ifdef FTL_CHECKED
                Vec<Function*> now;
                u8 vec = 0, s = scan_calls(f, now, vec);
                if ((s | (vec ? scan_vector_insts : 0) | scan_taken) != lower || now != scan.callees[k])
                    fatal("internal: optimize: {} changed after lowering's scan_calls", f.name);
#endif
            }
            f.lowered_callees = {};
            if (lower & scan_mem_calls) lower_mem_builtins(f);
            if (lower & scan_bit_calls) lower_bit_builtins(m, f);
        });
        if (coroutines || contains(folded, u8{1})) {
            Vec<Function*> before = m.funcs;
            drop_uncalled_functions(m, scan.callees);
            usize kept = 0;
            for (usize k = 0; k < before.size(); ++k)
                if (kept < m.funcs.size() && before[k] == m.funcs[kept]) {
                    if (kept != k) scan.callees[kept] = std::move(scan.callees[k]);
                    scan.vector_insts[kept++] = scan.vector_insts[k];
                }
            scan.callees.resize(kept);
            scan.vector_insts.resize(kept);
        }
        bool inlined = inline_calls(m, true, &scan);
        if (any_of(m.funcs, [](Function* f) { return f->reg_ret && f->naked_asm; })) {
            for (Function* f : m.funcs) f->reg_ret &= f->naked_asm;
            return_in_registers(m, false);
        }
        if (sink) sink->begin(m);
        memo_lookup(m, sink, inlined ? -1 : 0);
        for_each_function(m, m.funcs, [&](Function& f) {
            if (f.code) return;
            if (inlined && f.o0_vector && has_vector_accesses(f)) {
                expand_small_mem_copies(f);
                sroa(f, {.scalars = false, .promote = true});
                eliminate_dead_code(f);
                compute_rpo(f);
            }
            realign_locals(f);
            if constexpr (lowers_target_ops) lower_target_ops(f, false);
            bool rems = false, floats = false, undefined = false, fsel = false;
            Vec<Pair<Block*, u32>> zeros;
            Vec<Inst*> nots, exts;
            InstMap<u32> load_uses(f);
            for (Block* b : f.blocks)
                for (usize k = 0; k < b->insts.size(); ++k) {
                    Inst* i = b->insts[k];
                    bool crossing = i->op == Op::Phi;
                    for (const Inst* o : i->ops) {
                        if (o->op == Op::Load) ++load_uses[o];
                        crossing |= crosses_into(o, b);
                    }
                    i->crossing = crossing;
                    if (crossing) f.cross_users.push_back(i);
                    if (i->ty == Ty::F64) floats |= narrow_float_candidate(i);
                    switch (i->op) {
                        case Op::SExt:
                        case Op::ZExt:
                        case Op::SExt8:
                        case Op::ZExt8:
                        case Op::SExt16:
                        case Op::ZExt16:
                            if (load_extension_candidate(i)) exts.push_back(i);
                            break;
                        case Op::SRem: rems |= remainder_mask_candidate(i); break;
                        case Op::Select: fsel |= i->ty == Ty::F64 || i->ty == Ty::F32; break;
                        case Op::Store:
                            if (zero_fill_candidate(i)) zeros.push_back({b, u32(k)});
                            break;
                        case Op::Eq:
                        case Op::Ne:
                            if (double_negation(i)) nots.push_back(i);
                            break;
                        case Op::Call: undefined |= i->callee && i->callee->undefined; break;
                        case Op::Syscall: undefined |= asm_kind(i) == AsmOp::AsmImpossible; break;
                        default: break;
                    }
                }
            bool edited = !nots.empty() || rems;
            if (!zeros.empty()) merge_zero_fills(f, zeros);
            if (!nots.empty()) fold_double_negations(f, nots);
            fold_load_extensions(f, exts, load_uses, true);
            if (rems) test_remainders_by_mask(f);
            if (floats && narrow_floats(f)) eliminate_dead_code(f), edited = true;
            compute_rpo(f);
            if (undefined) note_undefined_calls(f);
            if (edited || f.asm_impossible_at) find_cross_users(f);
            f.cross_valid = true;
            f.float_selects = fsel;
            if (Facts::on) [[unlikely]] Facts::optimized(m, f);
            if (sink) sink->take(f);
        }, false);
        resolve_local_constants(m);
        return;
    }
    if (!sanitize.checks)
        for (Function* f : m.funcs)
            if (f->profiled && f->blocks[0]->count)
                for (Block* b : f->blocks) b->cold |= b->count == 0 && b != f->blocks[0];
    Function* sincos[2] = {};
    if (level >= 2)
        for (Function* f : m.funcs)
            if (f->is_runtime && f->name == "__ftl_sincosf2") sincos[0] = f;
            else if (f->is_runtime && f->name == "__ftl_sincos2") sincos[1] = f;
    for_each_function(m, m.funcs, [&](Function& f) {
        end_noreturn_blocks(f);
        fold_unreachable(f);
        cleanup_function(m, f);
        if (level >= 2 && eliminate_tail_recursion(f)) cleanup_function(m, f);
        if (combine_sincos(f, sincos)) eliminate_dead_code(f);
        list_calls(f);
    });
    if (level >= 2) {
        Vec<Function*> candidates;
        compute_write_summaries(m, &candidates);
        if (!candidates.empty()) {
            FunctionSizes sizes = std::move(m.function_sizes);
            for_each_function(m, candidates, [&](Function& f) {
                if (hoist_loop_invariants(m, f, true)) simplify_cfg(f);
                list_calls(f);
            });
            m.function_sizes = std::move(sizes);
        }
    }
    bool new_noreturn = infer_noreturn(m);
#if FTLC_CUDA
    if (level >= 2) infer_exc_always(m);
#endif
    if (level >= 2 && inline_calls(m)) {
        mark_allocators();
        fold_unwritten_globals(m);
    }
    if (level >= 2) propagate_constant_arguments(m);
    pass_in_registers(m);
    if constexpr (target_has_two_word_return) return_in_registers(m);
    else
        for (Function* f : m.funcs) f->reg_ret = false;
    if (level >= 2) compute_no_capture(m);
    for (Function* f : m.funcs) f->calls.clear();
    for (Function*& s : sincos)
        if (!contains(m.funcs, s)) s = nullptr;
    Function *memset_fn = nullptr, *memmove_fn = nullptr;
    if (level >= 2)
        for (Function* f : m.funcs)
            if (f->is_runtime && !f->user_body && f->params.size() == 3) {
                if (f->name == "memset") memset_fn = f;
                if (f->name == "memmove") memmove_fn = f;
            }
    if (sink) sink->begin(m);
    memo_lookup(m, sink, level);
    Vec<i32> rep_of = sink && sink->copies && !Facts::on ? identical_functions(m) : Vec<i32>(m.funcs.size(), -1);
    bool verify = verify_memos();
    auto phase = [&](Function& f) {
        optimize_function(m, f, level, sincos, memset_fn, memmove_fn, new_noreturn);
        note_undefined_calls(f);
        if (Facts::on) [[unlikely]] Facts::optimized(m, f);
        if (sink) sink->take(f), release_body(f);
    };
    if (sink && sink->bottom_up) {
        callees_first(m, {memset_fn, memmove_fn, sincos[0], sincos[1]}, phase);
        resolve_local_constants(m);
        return;
    }
    for_each_function(m, m.funcs, [&](Function& f, usize k) {
        if (f.code || (rep_of[k] >= 0 && !verify)) return;
        phase(f);
    }, false);
    for (usize k = 0; k < m.funcs.size(); ++k)
        if (rep_of[k] >= 0) {
            Function& f = *m.funcs[k];
            const Function& r = *m.funcs[rep_of[k]];
            if (verify) {
                if (!sink->same_code(f, r) || f.local_consts != r.local_consts
                    || f.asm_impossible_at != r.asm_impossible_at)
                    fatal("internal: {}'s code differs from its identical {}'s", f.name, r.name);
            } else if (sink->take_copy(f, r)) {
                f.local_consts = r.local_consts, f.asm_impossible_at = r.asm_impossible_at;
                release_body(f);
            } else phase(f);
        }
    resolve_local_constants(m);
}

}
