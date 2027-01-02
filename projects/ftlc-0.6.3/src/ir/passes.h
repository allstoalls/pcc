// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "ir/ir.h"
#include "support/parallel.h"

namespace Ftl::IR {

struct FunctionSink {
    virtual ~FunctionSink() = default;
    virtual void begin(Module& m) = 0;
    virtual void take(Function& f) = 0;
    bool memo_on = false, memo_all = false;
    virtual bool memo(Function&, int ) { return false; }
    bool copies = false, bottom_up = false;
    virtual bool take_copy(Function& , const Function& ) { return false; }
    virtual bool same_code(const Function& , const Function& ) { return true; }
};

void optimize(Module& m, int level, FunctionSink* sink = nullptr);
bool module_key(Module& m, Hash128& key);

void instrument_profile(Module& m, const String& path);
struct ProfileUse {
    enum State : u8 { Used, Absent, Unreadable, Old, Foreign } state = Absent;
    u32 exact = 0, close = 0, lost = 0, fresh = 0;
};
ProfileUse attach_profile(Module& m, const String& path);

bool promote_allocas(Function& f, const Vec<Inst*>* only = nullptr);
struct OfferedUses {
    Vec<u32> counts;
    bool asked = false;
};
bool simplify(Function& f, bool lower_div = true, OfferedUses* offered = nullptr);
bool range_pair_one_bit_apart(const Inst* p, const Inst* q, Inst** x, i64* lo, i64* bit, i64* c);
bool fold_known_compares(Function& f);
[[nodiscard]] u64 known_umax(const Inst* v, int depth = 0);
[[nodiscard]] int compare_in_range(Op op, u64 m, i64 imm, bool wide);
[[nodiscard]] bool is_float_exact(const Inst* v, int depth = 0);
[[nodiscard]] bool is_boolean(const Inst* v, int depth = 0);
bool eliminate_dead_code(Function& f);
bool eliminate_dead_code(Function& f, Vec<u32>& uses);
bool simplify_cfg(Function& f);
void local_value_numbering(const Module& m, Function& f);
void propagate_equalities(Function& f);
bool hoist_loop_invariants(const Module& m, Function& f, bool calls_only = false, bool* renumber = nullptr);
bool reassociate_loop_chains(Function& f, bool self_loops = false);
bool reassociate_by_height(Function& f);
#if FTLC_CUDA
#else
bool unswitch_loops(Function& f);
#endif
#if FTLC_CUDA
bool unswitch_loops(Function& f, usize scale = 1);
#endif
bool promote_loop_loads(Function& f, bool reuse_only = false);
#if !FTLC_CUDA
bool promote_vector_buffers(Function& f);
#endif
#if FTLC_CUDA
bool promote_vector_buffers(Function& f);
bool promote_loop_memory(const Module& m, Function& f, bool early = false, bool unrolled = false);
#else
bool promote_loop_memory(const Module& m, Function& f, bool early = false);
#endif
bool merge_duplicate_phis(Function& f);
bool eliminate_dead_stores(const Module& m, Function& f);
bool drop_stores_of_loaded_values(Function& f);
bool fold_fresh_local_loads(Function& f);
bool eliminate_tail_recursion(Function& f);
bool form_switches(Function& f);
bool peel_hot_cases(Function& f);
bool tighten_switches(const Module& m, Function& f);
void lower_switches(Function& f, bool keep_dense = false);
void realign_locals(Function& f);
[[nodiscard]] bool dense_switch(
    const Function& f, const Inst* t
);
u32 switch_tree_size(const Function& f, const Inst* t);
u32 switch_succ(const Function& f, const Inst* t, i64 x);
i64 switch_value(const Function& f, const Inst* t, u32 succ);
bool switches_to_branches(Function& f);
bool same_successor(const Block* b, const Block* x, const Block* d);
bool merge_equality_chains(Function& f);
bool drop_implied_tests(Function& f);
[[nodiscard]] bool never_returns(const Function* callee);
bool end_noreturn_blocks(Function& f);
#if FTLC_CUDA
#endif
bool infer_noreturn(Module& m);
#if FTLC_CUDA
void infer_exc_always(Module& m);
#endif
bool fold_exception_flag(const Module& m, Function& f);
#if FTLC_CUDA
bool thread_decided_branches(Function& f, bool copy_joins = false, bool in_loops = true);
#else
bool thread_decided_branches(Function& f, bool copy_joins = false);
#endif
bool decision_op(Op op);
bool if_convert(Function& f, bool wide, bool floats = false, bool extremes = false);
bool clamp_conversions(Function& f);
bool blend_condition(const Inst* c, Ty ty);
bool extreme_update(const Block* s);
[[nodiscard]] int select_minmax(const Inst* i);
[[nodiscard]] Inst* abs_source(Inst* i, bool f32);
bool fold_branch_selects(Function& f);
bool recognize_bit_loops(Function& f, bool popcnt);
bool unroll_and_jam(const Module& m, Function& f);
bool fold_branch_conditions(Function& f, bool one_bit_ranges_only = false);
bool merge_narrow_stores(Function& f);
bool split_combined_stores(Function& f);
bool split_reloaded_copies(Function& f);
bool combine_byte_loads(Function& f);
bool combine_byte_stores(Function& f);
bool widen_sign_extensions(Function& f);
bool retire_narrow_counters(Function& f);
bool widen_counted_extensions(Function& f);
[[nodiscard]] constexpr bool target_vector_op(Op op, Ty vt, Ty lane) {
    if constexpr (target_has_x86_vector_ops) return true;
    if constexpr (target_vector_bits < 128) return false;
    if (op == Op::VConst) return vt == Ty::V2F64 || vt == Ty::V128;
    return (vt == Ty::V2F64 || (vt == Ty::V128 && lane == Ty::F32))
        && (op == Op::Load || op == Op::Store || op == Op::Splat || op == Op::FAdd || op == Op::FSub || op == Op::FMul || op == Op::FDiv
            || op == Op::FSqrt
            || (target_has_neon
                && (op == Op::FNeg || op == Op::FAbs || op == Op::FMin || op == Op::FMax || op == Op::FMinNum || op == Op::FMaxNum || op == Op::FRound
                    || op == Op::FFma)));
}
bool vectorize_loops(Function& f, bool avx2, bool zmm = false, bool fma = false, bool size = false, const Module* m = nullptr);
bool vectorize_permutations(Function& f);
bool vectorize_byte_row(Function& f, Block* b);
bool vectorize_records(Function& f);
int lane_candidates(const Function& f);
bool vectorize_lanes(Function& f, const Module* m, bool narrow);
#if FTLC_CUDA
#endif
bool vectorize_lanes(Function& f, const Module* m, Block* b);
bool neon_shift_immediates(const Module& m, Function& f);
bool align_fill_loops(Function& f);
bool slp_vectorize(const Module& m, Function& f);
bool slp_vectorize_int(const Module& m, Function& f);
bool slp_vectorize_f32x4(const Module& m, Function& f);
#if FTLC_CUDA
bool merge_constant_stores(Function& f, bool* fresh_loads = nullptr, bool narrow_locals = false);
#else
bool merge_constant_stores(Function& f, bool* fresh_loads = nullptr);
#endif
bool narrow_floats(Function& f);
bool narrow_float_candidate(const Inst* i);
bool float_phi_webs(Function& f);
bool fold_extensions(Function& f);
#if !FTLC_CUDA
#endif
bool entered_below(Block* from, const Inst* start, const Inst* bound, bool is_unsigned);
Inst* guard_trip_wrap(Function& f, Block* g, Inst* ok, Inst* bound, Inst* start);
Inst* guard_walk_trip(Function& f, Block* g, Inst* d, i64 step, i64 count, Inst** elems = nullptr);
int unroll_loops(Function& f, void (*fold_copies)(Function&));
bool reduce_counter_products(Function& f);
bool rebase_latch_counters(Function& f);
bool fill_loops_as_memset(Function& f, Function* memset_fn, Function* memmove_fn);
bool merge_loop_entries(Function& f, usize max_insts = 0);
int unroll_local_loops(Function& f, i64 max_trip);
bool collapse_nests(Function& f);
int unroll_nested_constant_loops(Function& f);
struct CallScan {
    Vec<Vec<Function*>> callees;
    Vec<u8> vector_insts;
};
inline constexpr u8 scan_mem_calls = 1, scan_bit_calls = 2, scan_mem_size_load = 4;
inline constexpr u8 scan_vector_insts = 8, scan_taken = 16;
inline constexpr u8 wide_vector = 1, wide_zmm = 2;
void list_calls(Function& f);
void list_calls_and_global_uses(Function& f, usize n);
void check_calls(const Function& f);
u8 scan_calls(const Function& f, Vec<Function*>& callees, u8& vector_insts);
bool inline_calls(Module& m, bool vector_only = false, CallScan* scan = nullptr);
void inline_call_sites(Function& f, const Vec<Inst*>& calls);
bool splice_into_coroutine(const Function& g);
bool split_coroutines(Module& m, int level);
using FuncPositions = UnorderedMap<const Function*, u32>;
void drop_uncalled_functions(Module& m, const Vec<Vec<Function*>>& callees, const FuncPositions* known_pos = nullptr);
struct InlineNote {
    String caller, callee;
    u32 size, limit;
    const char* why = nullptr;
    String via;
};
void collect_inline_notes(bool on);
Vec<InlineNote> take_inline_notes();
void cleanup_function(const Module& m, Function& f);
bool scalarize_small_locals(Function& f);
bool value_on_edge(const Block* b, const Block* q, const Inst* v, int depth, i64& out, bool decide);
bool duplicate_small_joins(Function& f);
bool fold_edge_decided_compares(Function& f, Vec<Block*>* joins = nullptr);
bool fold_dominated_branches(Function& f, bool null_facts, bool* signs = nullptr);
bool fold_loop_bound_compares(Function& f);
bool fold_ranged_checks(Function& f);
void expand_ovf(Function& f);
bool fold_packed_bytes(Function& f);
bool carry_loop_values(Function& f);
bool drop_shift_masks(Function& f);
bool compare_tested_bits(Function& f);
bool merge_equal_addresses(Function& f);
bool lower_target_ops(Function& f, bool optimized = true);
#if FTLC_CUDA
inline constexpr i64 fp_to_u64 = 1, fp_to_u64_saturated = 2, fp_to_i64_saturated = 3, fp_to_u32_saturated = 4;
#else
inline constexpr i64 fp_to_u64 = 1, fp_to_u64_saturated = 2, fp_to_i64_saturated = 3;
#endif
bool fold_load_extensions(Function& f, bool& exts, bool& low_half_roots);
bool fold_load_extensions(Function& f, const Vec<Inst*>& cands, const Vec<u32>& uses, bool cross = false);
bool load_extension_candidate(const Inst* i);
bool narrow_low_half_arith(Function& f);
bool zero_extend_unread_signs(Function& f);
bool drop_undemanded_extensions(Function& f);
bool split_chain_sign_loads(Function& f);
bool merge_select_diamonds(Function& f);
bool fold_nested_minimums(Function& f);
bool branch_loaded_steps(Function& f);
bool branch_recurrent_selects(Function& f);
bool recurrent_select(const Inst* s);
bool prefetch_tree_descents(Function& f);
bool prefetch_search_probes(Function& f);
void sink_increments(Function& f);
bool sink_into_arms(Function& f);
void sink_single_uses(Function& f);
void split_branch_compares(Function& f, Vec<u32>& uses);
void split_branch_conjunctions(Function& f, const Vec<u32>& uses);
void test_remainders_by_mask(Function& f);
bool remainder_mask_candidate(const Inst* i);
bool thread_constant_branches(Function& f);
bool thread_phi_branches(Function& f);
bool fold_three_way_compares(Function& f);
void fold_unwritten_globals(Module& m);
GlobalUses scan_global_uses(const Function& f, usize n);
bool fold_candidate(const Inst* i);
void finish_global_uses(const Function& f, usize n, GlobalUses& u);
bool fold_unwritten_loads(const Module& m, Function& f);
bool search_sorted_tables(const Module& m, Function& f);
bool scan_sorted_tables(const Module& m, Function& f);
bool thread_state_machines(Function& f);
bool form_value_tables(const Module& m, Function& f);
bool switch_table_candidates(const Function& f);
bool form_switch_tables(const Module& m, Function& f);
bool drop_single_phis(Function& f);
bool constant_local_tables(const Module& m, Function& f);
bool reload_constant_loads(const Module& m, Function& f);
bool fold_vector_constants(const Module& m, Function& f);
bool vector_shift_immediates(const Module& m, Function& f);
bool propagate_loop_constants(Function& f);
bool remove_empty_counted_loops(Function& f);
bool evaluate_constant_loops(Function& f);
bool fold_counting_loops(Function& f);
bool count_up_loops(Function& f);
void propagate_constant_arguments(Module& m);
bool reciprocal_invariant_divisions(Function& f);
void canonicalize_constants(Function& f);
bool lower_builtin_calls(const Module& m, Function& f);
bool lower_bit_builtins(const Module& m, Function& f);
bool lower_mem_builtins(Function& f);
bool lowers_with_literal(const Module& m, const Inst* call);
constexpr i64 split_local_max = 256;
bool expand_small_mem_copies(Function& f, bool fields_only = false, bool vectors_only = false);
bool split_copy_words(Function& f);
bool forward_stores_through_joins(Function& f);
bool phi_join_reloads(Function& f, bool loops);
bool load_through_alloca_phis(Function& f);
bool merge_zero_stores(Function& f, bool avx2 = false);
struct Sroa {
    bool vectors = true, scalars = true, small = false, fields = false, promote = false;
#if FTLC_CUDA
    bool copies = false;
    i64 largest = split_local_max;
#endif
};
bool sroa(Function& f, Sroa how = {});
bool widen_local_fields(Function& f);
bool vector_lane_accesses(const Module& m, Function& f);
bool vector_from_lane_loads(Function& f);
bool fold_constant_branches(Function& f);
void pass_in_registers(Module& m);
void return_in_registers(Module& m, bool calls_listed = true);
void remove_trivial_phis(Function& f);
void rebase_on_increment(Function& f);
void count_from_start(Function& f);
void disjoint_ors_as_adds(Function& f);
void xors_of_ands_as_andn(Function& f);
void widen_scaled_int_indexes(Function& f);
void scale_fields_in_place(Function& f);
void pair_divisions(Function& f);
void form_carries(Function& f);

u64 function_size(const Function& f);
Vec<u32> function_order(Module& m, const Vec<Function*>& funcs, FunctionSizes*& last, u64& work);
template <class F>
void for_each_function(Module& m, const Vec<Function*>& funcs, F&& fn, bool record = true) {
    FunctionSizes* last = nullptr;
    u64 work = 0;
    Vec<u32> order = function_order(m, funcs, last, work);
    if (!record && last) *last = {}, last = nullptr;
    Vec<u64> sizes(last ? funcs.size() : 0);
    parallel_for(order, work * work_ns, [&](u32 k) {
        if constexpr (std::is_invocable_v<F, Function&, usize>)
            fn(*funcs[k], usize{k});
        else fn(*funcs[k]);
        if (last) sizes[k] = function_size(*funcs[k]);
    });
    if (last) *last = {funcs.data(), funcs.size(), std::move(sizes)};
}

void signed_magic(i64 d, int bits, i64* M, int* shift);
void unsigned_magic64(u64 d, int bits, u64* m, int* s, bool* add, int* pre = nullptr);
bool unsigned_magic32(u32 d, u64* m, int* p);

}
