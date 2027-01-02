// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "cuda/ptx/device.h"
#include "support/parallel.h"

namespace Ftl::Ptx {

static bool any_changed(InitList<bool> passes) { return contains(passes, true); }

static void clean_and_share(const Module& m, Function& f) { clean(f), local_value_numbering(m, f), clean(f); }

static bool split_variables(Function& f) {
    return sroa(f, {.vectors = false, .small = true, .fields = true, .promote = true, .largest = device_split_max});
}

static bool split_copies(Function& f) {
    return sroa(f, {.vectors = false, .copies = true, .largest = device_split_max});
}

static void tidy_copies(const Module& m, Function& f, SpecialRegisters& regs) {
    canonicalize_constants(f);
    clean(f);
    if (any_changed({load_before_choice(f), fold_unwritten_loads(m, f)})) clean(f);
    if (has_slots(f) && merge_constant_stores(f, nullptr, true)) eliminate_dead_code(f);
    if (split_variables(f)) clean(f);
    if (has_slots(f)) {
        if (any_changed({settle_float_accesses(f), settle_word_views(f), promote_allocas(f)})) clean(f);
        if (has_slots(f) && split_copies(f)) clean(f);
    }
    regs.run(f);
    local_value_numbering(m, f);
    fold_known_compares(f);
    clean(f);
}

static void unroll_constant_loops(const Module& m, Function& f, SpecialRegisters& regs) {
    const usize room = LoopUnroller::room(f);
    SmallArrays(f).mark_loops();
    constexpr int most_rounds = 40, last_split = 30;
    for (int k = 0; k < most_rounds; ++k) {
        const bool more = LoopUnroller(f, room).full();
        if (more) tidy_copies(m, f, regs);
        number_blocks(f);
        if (has_cycle(f, true)) hoist_loop_invariants(m, f), clean(f);
        if (more) continue;
        if (k > last_split || !has_slots(f) || !LoopUnroller(f, room).split_choices()) break;
        tidy_copies(m, f, regs);
    }
}

static bool unroll_device_loops(const Module& m, Function& f, SpecialRegisters& regs) {
    const usize room = LoopUnroller::room(f);
    unroll_constant_loops(m, f, regs);
    if (!LoopUnroller(f, room).partial()) return false;
    tidy_copies(m, f, regs);
    bool many = false, untidy = false;
    for (int k = 0; k < 2; ++k) {
        const bool merged = merge_loop_entries(f), rest = LoopUnroller(f, room).partial_rest();
        if (!merged && !rest) break;
        canonicalize_constants(f), clean(f), untidy = true;
        many |= rest;
    }
    if (any_changed({merge_loop_entries(f), LoopUnroller(f, room).pairs()}))
        canonicalize_constants(f), clean(f), untidy = true;
    LoopUnroller last(f, room);
    if (any_changed({merge_loop_entries(f), many ? last.full() : last.full_and_single(), untidy}))
        tidy_copies(m, f, regs);
    if (fold_counter_tests(f)) canonicalize_constants(f), tidy_copies(m, f, regs);
    return many;
}

static void settle_views(const Module& m, Function& f) {
    if (!has_slots(f) || !settle_word_views(f)) return;
    split_variables(f);
    promote_allocas(f), clean_and_share(m, f);
}

static void decide_tests(const Module& m, Function& f) {
    bool any = any_changed({fold_constants(f), tests_for_zero(f), !m.null_checks && accessed_pointers(f)});
    const KnownBits known(f);
    any |= any_changed({use_known_bits(f, known), tests_after_tests(f), BranchFacts(f, known).run(),
        fold_dominated_branches(f, !m.null_checks)});
    if (any) drop_copies(f), canonicalize_constants(f), simplify_cfg(f), clean_and_share(m, f);
}

static void leave_memory(const Module& m, Function& f, SpecialRegisters& regs) {
    copy_changed_params(f);
    for (int round = 0; round < 2; ++round) {
        if (lower_builtin_calls(m, f)) canonicalize_constants(f);
        if (has_slots(f) && read_params_not_copies(f)) canonicalize_constants(f), clean(f);
        expand_value_copies(f, round);
        promote_allocas(f);
        if (fold_unwritten_loads(m, f)) canonicalize_constants(f);
        if (has_slots(f) && merge_constant_stores(f, nullptr, true)) eliminate_dead_code(f);
        if (!has_slots(f) && if_convert(f, false)) if_convert(f, false);
        clean(f);
        if (any_changed({load_before_choice(f), fold_unwritten_loads(m, f)})) clean(f);
        if (load_through_alloca_phis(f)) eliminate_dead_code(f);
        if (CounterFollower(f).run()) canonicalize_constants(f), clean(f);
        if (has_slots(f) && access_both_locals(f)) eliminate_dead_code(f);
        bool split = split_variables(f);
        if (round && has_slots(f)) eliminate_dead_stores(m, f);
        if (has_slots(f) && split_copies(f)) split = true;
        if (simplify_bytes(f)) drop_copies(f), split = true;
        regs.run(f);
        if (split) clean(f);
        if (read_parameters_first(f)) clean(f);
        if (know_spaces(m, f)) canonicalize_constants(f), clean(f);
        local_value_numbering(m, f);
        clean(f);
    }
}

static void simplify_values(const Module& m, Function& f) {
    if (mark_streamed(f)) drop_copies(f), clean(f);
    if (float_phi_webs(f)) clean(f);
    for (int k = 0; k < 3 && narrow_floats(f); ++k) clean(f);
    settle_views(m, f);
    if (settle_float_accesses(f)) {
        promote_allocas(f), clean(f);
        for (int k = 0; k < 2 && narrow_floats(f); ++k) clean(f);
    }
    if (any_changed({classify_floats(f), no_differences(f)})) canonicalize_constants(f), clean(f);
    if (load_before_choice(f)) promote_allocas(f), clean(f);
    if (constant_roots(f)) canonicalize_constants(f), clean(f);
    number_blocks(f);
    if (thread_decided_branches(f, false, false)) clean(f);
    while (join_repeated_tests(f)) clean_and_share(m, f);
    if (fold_constants(f)) drop_copies(f), canonicalize_constants(f), clean(f);
    if (drop_unread_memory(m, f)) clean(f), number_blocks(f);
    if (has_cycle(f, true) && any_changed({run_constant_loops(f), drop_idle_loops(f)}))
        canonicalize_constants(f), clean_and_share(m, f), number_blocks(f);
    if (join_work_of_arms(f, true)) drop_copies(f), clean(f);
    if (Flattener(f).run()) canonicalize_constants(f), clean(f);
}

static void use_known_numbers(const Module& m, Function& f) {
    propagate_on_device(f, false);
    propagate_on_device(f, true);
    canonicalize_constants(f), clean(f);
    spread_restrict(m, f);
    if (rejoined(f)) drop_copies(f), clean(f);
    mark_exact(f);
    if (unsigned_divisions(f)) canonicalize_constants(f), clean(f);
    divide_by_powers(f);
    if (any_changed({split_masks(f), constants_last(f)})) canonicalize_constants(f);
    local_value_numbering(m, f);
    fold_known_compares(f);
    clean(f);
    decide_tests(m, f);
    if (Horner(f).run()) drop_copies(f), canonicalize_constants(f), clean_and_share(m, f);
    if (load_before_branches(f)) drop_copies(f), clean_and_share(m, f);
}

static void leave_written_once(const Module& m, Function& f) {
    number_blocks(f);
    if (drop_idle_loops(f)) canonicalize_constants(f), clean_and_share(m, f);
    eliminate_dead_stores(m, f), clean(f);
}

static void prepare_loops(const Module& m, Function& f) {
    if (join_counters(f)) clean_and_share(m, f), decide_tests(m, f), number_blocks(f);
    hoist_loop_invariants(m, f);
    clean(f);
    if (unswitch_loops(f, 4)) clean_and_share(m, f), number_blocks(f);
    if (peel_first_rounds(f)) clean_and_share(m, f), number_blocks(f);
    if (narrow_sums(f)) canonicalize_constants(f), clean(f);
    if (any_changed({recognize_bit_loops(f, true), count_bits_at_once(f)})) clean(f), number_blocks(f);
    if (promote_loop_memory(m, f)) {
        simplify_cfg(f), clean_and_share(m, f);
        if (fold_counting_loops(f)) clean_and_share(m, f), number_blocks(f);
        leave_written_once(m, f);
        if (drop_overwritten(m, f)) clean(f);
        number_blocks(f);
    }
    if (promote_loop_loads(f)) clean_and_share(m, f);
    if (LoadCarrier(m, f).run()) clean_and_share(m, f);
    if (!f.switches.empty()) lower_switches(f, false), canonicalize_constants(f), number_blocks(f);
    if (unroll_local_loops(f, 16)) {
        clean(f);
        if (split_variables(f)) clean(f);
        for (int k = 0; k < 2 && narrow_floats(f); ++k) clean(f);
        local_value_numbering(m, f);
        clean(f);
        settle_views(m, f);
    }
    for (int k = 0; k < 8 && has_slots(f); ++k) {
        CounterFollower follower(f);
        if (!follower.run()) break;
        canonicalize_constants(f), clean(f);
        int unrolled = 0;
        while (unrolled < 64 && unroll_local_loops(f, 16)) unrolled += 8, clean(f);
        if (!unrolled && !follower.placed()) break;
        split_variables(f), split_copies(f);
        clean_and_share(m, f);
    }
    if (RoundCounter(f, false).run()) canonicalize_constants(f), eliminate_dead_code(f);
}

static void settle_unrolled(const Module& m, Function& f) {
    if (widen_sums(f)) clean_and_share(m, f);
    if (any_changed({copy_changed_params(f), CounterFollower(f).run()})) {
        canonicalize_constants(f), expand_value_copies(f, true);
        split_variables(f), split_copies(f);
        clean_and_share(m, f);
    }
    if (drop_unread_memory(m, f)) clean(f), number_blocks(f);
    if (has_slots(f) && PartialLoads(f).stores()) {
        clean(f);
        if (split_variables(f)) clean_and_share(m, f);
    }
    settle_views(m, f);
    decide_tests(m, f);
    if (unsigned_divisions(f)) canonicalize_constants(f), clean(f);
    if (constants_last(f)) canonicalize_constants(f), local_value_numbering(m, f), clean(f);
    if (UnsignedIndices(f).run()) clean_and_share(m, f);
    if (compare_few_values(f)) {
        canonicalize_constants(f), simplify_cfg(f), clean(f);
        local_value_numbering(m, f), fold_known_compares(f), clean(f);
    }
    if (promote_loop_memory(m, f, false, true)) simplify_cfg(f), clean_and_share(m, f), leave_written_once(m, f);
    mark_exact(f);
    if (SumSharer(f).run()) clean_and_share(m, f);
    number_blocks(f);
    hoist_loop_invariants(m, f);
}

static void share_addresses(const Module& m, Function& f, bool many_copies) {
    if (thread_decided_branches(f, false, false)) clean_and_share(m, f);
    if (has_slots(f) && ArraysInRegisters(f).run()) {
        clean(f);
        split_variables(f);
        canonicalize_constants(f), clean_and_share(m, f), number_blocks(f);
    }
    if (drop_unread_extensions(f)) drop_copies(f), clean(f), local_value_numbering(m, f);
    if (split_masks(f)) canonicalize_constants(f), clean(f), local_value_numbering(m, f);
    if (!has_cycle(f, true) && UnsignedIndices(f).run()) clean_and_share(m, f);
    mark_exact(f);
    if (SumSharer(f).run()) clean_and_share(m, f);
    if (SumSharer(f).split_invariants()) clean_and_share(m, f);
    if (any_changed({OffsetSplitter(f).run(), one_widening(f)})) local_value_numbering(m, f), clean(f);
    if (StrideFolder(f).loops()) clean_and_share(m, f);
    if (StrideFolder(f).run()) clean_and_share(m, f);
    for (int k = 0; k < (many_copies ? 2 : 1) && RowSplitter(f).run(); ++k) clean_and_share(m, f);
    if (StrideReducer(f).run()) clean_and_share(m, f);
    if (many_copies && LoopUnroller(f, LoopUnroller::room(f)).single()) clean_and_share(m, f);
    if (AddressChainer(f).run()) clean(f);
    if (walk_pointers(f)) drop_copies(f), canonicalize_constants(f), clean_and_share(m, f);
    if (scale_table_counters(m, f)) clean(f);
    if (carry_values(f)) clean(f);
    if (any_changed({join_products(f), one_widening(f)})) clean_and_share(m, f);
    if (one_constant(f)) drop_copies(f), clean(f);
}

static void shorten_divisions(const Module& m, Function& f) {
    if (nested_divisions(f)) clean(f);
    if (wrap_around(f)) canonicalize_constants(f), clean(f);
    if (double_differences(f)) canonicalize_constants(f), local_value_numbering(m, f), clean(f);
    if (half_signed_divisions(f)) canonicalize_constants(f), local_value_numbering(m, f), clean(f);
    if (short_divisions(f)) drop_copies(f), clean(f);
    if (any_changed({reuse_member_values(m, f), drop_masks(f), high_products(f), remainders_of_quotients(f)}))
        drop_copies(f), clean(f);
    if (small_quotients(f)) drop_copies(f), clean(f);
    if (drop_overwritten(m, f)) clean(f);
}

static bool join_branches(const Module& m, Function& f) {
    if (has_slots(f)) eliminate_dead_stores(m, f);
    if (has_slots(f)) {
        const bool variables = split_variables(f), copies = split_copies(f);
        if (variables || copies) clean_and_share(m, f);
    }
    if (hoist_from_branches(f)) clean(f);
    if (load_before_branches(f)) drop_copies(f), clean_and_share(m, f);
    if (PartialLoads(f).run()) {
        drop_copies(f), clean_and_share(m, f);
        if (drop_overwritten(m, f)) clean(f);
    }
    if (settle_choices(f)) clean(f);
    if (ArmJoiner(f).run()) clean(f);
    if (join_at_once(f)) clean(f);
    if (walk_through_copies(f)) drop_copies(f), clean_and_share(m, f);
    bool converted = false;
    for (int k = 0; k < 3 && if_convert(f, false); ++k) clean(f), converted = true;
    if (Flattener(f).run()) canonicalize_constants(f), clean(f), converted = true;
    while (join_repeated_tests(f)) clean_and_share(m, f);
    if (converted && drop_unread_memory(m, f)) clean(f);
    if (converted) local_value_numbering(m, f), clean(f);
    if (join_choices(f)) clean_and_share(m, f);
    if (merge_ranges(f)) canonicalize_constants(f), clean(f);
    if (fold_constants(f)) drop_copies(f), canonicalize_constants(f), clean(f);
    return converted;
}

static void expand_arithmetic(const Module& m, Function& f, bool converted) {
    if (expand_divisions(f)) drop_copies(f), canonicalize_constants(f), clean_and_share(m, f), converted = true;
    if (constant_roots(f)) canonicalize_constants(f), clean(f);
    const Vec<Inst*> roots = safe_roots(f);
    if (const bool shared = ReciprocalSharer(f).run(); spell_roots(f, roots) || shared)
        canonicalize_constants(f), local_value_numbering(m, f), eliminate_dead_code(f);
    if (truth_chains(f)) drop_copies(f), eliminate_dead_code(f);
    if (const bool extremes = integer_extremes(f); absolute_values(f) || extremes) eliminate_dead_code(f);
    number_blocks(f);
    if (converted && has_cycle(f, true)) {
        hoist_loop_invariants(m, f), local_value_numbering(m, f), clean(f);
        if (Flattener(f).run()) canonicalize_constants(f), hoist_loop_invariants(m, f), clean(f);
    }
    if (converted && RowSplitter(f).run()) clean_and_share(m, f);
    if (has_cycle(f, true) && settle_exits(f)) clean(f);
}

static void choose_forms(const Module& m, Function& f) {
    if (float_phis(f)) eliminate_dead_code(f), local_value_numbering(m, f);
    if (any_changed({simplify_bytes(f), ByteProducts(f).run(), constant_roots(f)}))
        drop_copies(f), canonicalize_constants(f), clean(f);
    if (split_into_halves(f)) drop_copies(f), eliminate_dead_code(f);
    if (WordCarrier(f).run()) drop_copies(f), eliminate_dead_code(f);
    if (HalfJoiner(f).run()) eliminate_dead_code(f);
    if (fuse_doubles(f)) eliminate_dead_code(f);
    contract_halves(f);
    if (any_changed({take_halves(f), choose_loaded(f)})) drop_copies(f), eliminate_dead_code(f);
    add_small_first(f);
    eliminate_dead_stores(m, f);
    select_numbers(f);
    negate_factors(f);
    first_bits(f);
    if (test_when_needed(f)) eliminate_dead_code(f);
    if (any_changed({fold_constants(f), turned_truths(f), one_test_of_two(f), sums_in_tests(f)}))
        drop_copies(f), eliminate_dead_code(f);
    count_conditions(f);
    if (short_forms(f)) eliminate_dead_code(f);
    if (doubles_as_integers(f)) {
        eliminate_dead_code(f), local_value_numbering(m, f);
        if (short_forms(f)) eliminate_dead_code(f);
    }
    if (join_tests(f)) drop_copies(f), canonicalize_constants(f), clean(f);
    store_low_bits(f);
    if (load_masked(f)) drop_copies(f), eliminate_dead_code(f);
    if (load_signed(f)) drop_copies(f);
    drop_unchanged_stores(f);
    if (ByteSelector(f).run()) drop_copies(f);
    eliminate_dead_code(f);
    if (short_addresses(m, f)) eliminate_dead_code(f), local_value_numbering(m, f);
    if (any_changed({offsets_before_masks(f), shift_once(f), join_fields(f)}))
        eliminate_dead_code(f), local_value_numbering(m, f), eliminate_dead_code(f);
    if (parts_of_words(f)) eliminate_dead_code(f);
    if (drop_idle_barriers(f)) clean(f);
    if (widen_with_zeros(f)) local_value_numbering(m, f);
    if (renew_tests(f)) eliminate_dead_code(f);
}

static void place_values(const Module& m, Function& f) {
    merge_duplicate_phis(f);
    remove_trivial_phis(f);
    one_shared_base(m, f);
    if (hoist_registers(f)) local_value_numbering(m, f);
    if (choose_sums(f)) eliminate_dead_code(f);
    if (hoist_from_branches(f)) canonicalize_constants(f), local_value_numbering(m, f);
    if (index_by_next(f)) canonicalize_constants(f);
    if (choose_behind_arm(f)) canonicalize_constants(f), eliminate_dead_code(f);
    if (RoundCounter(f, true).run()) canonicalize_constants(f), eliminate_dead_code(f);
    leave_wrapping_counters(f);
    if (add_beside_accesses(f)) eliminate_dead_code(f);
    if (many_descriptors_beside_uses(f)) eliminate_dead_code(f);
    if (thread_part_last(f)) eliminate_dead_code(f), local_value_numbering(m, f);
    sink_to_uses(m, f);
    copy_results_late(f);
    loads_before_quotients(m, f);
    products_beside_sums(f);
    if (test_again_behind_loops(f)) eliminate_dead_code(f);
    if (test_again_between_loops(f)) eliminate_dead_code(f);
    step_last(f);
}

static void place_meetings(Function& f, int level) {
    test_ahead(f);
    meet_behind_loops(f);
    wait_behind_nests(f);
    wait_behind_several_entries(f);
    if (level > 0) join_divided_ways(f);
    own_places_behind_loops(f);
    divide_at_far_exits(f);
    if (level > 0) keep_groups_apart(f);
    part_numbers_read_in_turn(f);
    count_for_each_thread(f);
    if (level > 0) hide_zeros_of_arms(f);
    part_shared_beginnings(f);
}

static void optimize_one(const Module& m, Function& f, SpecialRegisters& regs, int level) {
    compact_ids(f);
    regs.run(f);
    regs.copy_addressed(f);
    end_noreturn_blocks(f);
    one_return(f);
    if (level > 0) {
        leave_memory(m, f, regs);
        simplify_values(m, f);
        use_known_numbers(m, f);
        number_blocks(f);
        bool many_copies = false;
        if (has_cycle(f, true)) {
            prepare_loops(m, f);
            many_copies = unroll_device_loops(m, f, regs);
            settle_unrolled(m, f);
        }
        share_addresses(m, f, many_copies);
        shorten_divisions(m, f);
        const bool converted = join_branches(m, f);
        expand_arithmetic(m, f, converted);
        choose_forms(m, f);
        place_values(m, f);
    } else {
        lower_builtin_calls(m, f);
        for (int k = 0; k < 2 && narrow_floats(f); ++k) eliminate_dead_code(f);
    }
    if (!f.switches.empty()) lower_switches(f, false), canonicalize_constants(f);
    remove_unreachable(f);
    if (level > 0) propagate_on_device(f, true), canonicalize_constants(f);
    keep_out_of_sums(f);
    if (join_long_steps(f)) eliminate_dead_code(f);
    add_halves(f);
    place_meetings(f, level);
    compact_ids(f);
    compute_rpo(f);
}

static void shorten(const Module& m, Function& f, SpecialRegisters& regs) {
    compact_ids(f), regs.run(f);
    leave_memory(m, f, regs);
    for (int k = 0; k < 3 && narrow_floats(f); ++k) clean(f);
    number_blocks(f);
    if (function_size(f) <= inlined_size || !has_slots(f) || !has_cycle(f, true)) return;
    if (!f.switches.empty()) lower_switches(f, false), canonicalize_constants(f), number_blocks(f);
    unroll_constant_loops(m, f, regs);
    leave_memory(m, f, regs);
}

static void shorten_large_functions(Module& m, SpecialRegisters& regs) {
    bool any = false;
    for (Function* f : m.funcs) {
        if (f->kernel || f->blocks.empty() || !f->always_inline || (f->attrs & FnAttr::NoInline)
            || function_size(*f) <= inlined_size)
            continue;
        Cuda::function_rules = f->rules;
        shorten(m, *f, regs);
        any |= function_size(*f) <= inlined_size;
    }
    Cuda::function_rules = Cuda::rules;
    if (any) inline_device_calls(m), keep_called(m);
}

static String asked_class(StringView name) {
    StringView of;
    if (auto it = Cuda::class_of_asker.find(String(name)); it != Cuda::class_of_asker.end()) of = it->second;
    for (StringView member : {"::__dcoff_", "::__dsize", "::__mdel", "::__ddel"})
        if (const usize at = name.find(member); of.empty() && at != StringView::npos) of = name.substr(0, at);
    const bool known = !of.empty() && !of.contains("__lambda") && !of.contains("anonymous") && !of.contains("unnamed");
    return known ? Cuda::class_word(of) : "class";
}

static bool asks_for_class(const Function* f) {
    static constexpr StringView names[] = {".dispatch", "__ftl_dyn_typeid", "::__dcoff_", "::__dsize", "::__mdel",
        "::__ddel"};
    return any_of(names, [&](StringView n) { return f->name.contains(n); });
}
static bool asks_for_function(const Function* f) { return f->dispatch_arg >= 0; }

static void keep_needed_host_uses(Module& m) {
    Vec<Module::HostUse> needed;
    for (Function* f : m.funcs) {
        if (none_of(m.host_uses, [&](const Module::HostUse& u) { return u.function == f; })) continue;
        clean(*f);
        UnorderedSet<i64> read;
        for (const Inst* i : insts_of(*f))
            for (const Inst* o : i->ops)
                if (o->op == Op::GlobalAddr && !is_compare(i->op)) read.insert(o->imm);
        for (Module::HostUse& u : m.host_uses)
            if (u.function == f && read.erase(u.global)) needed.push_back(std::move(u));
    }
    m.host_uses = std::move(needed);
}

static void replace_body(Function& f, const char* text = nullptr) {
    f.blocks.clear();
    if (text) f.ptx = text;
    f.always_inline = false, f.undefined = true;
}

static void replace_runtime_function(Function& f) {
    static constexpr const char* compare_and_swap_16 =
        "ptx:{ .reg .b128 a, b, r; .reg .b64 x, y, u, v; .reg .pred q, s, o;"
        " ld.b64 x, [%2]; ld.b64 y, [%2+8]; ld.b64 u, [%3]; ld.b64 v, [%3+8];"
        " mov.b128 a, {x, y}; mov.b128 b, {u, v}; setp.eq.s32 s, %4, 5; @s fence.sc.sys;"
        " setp.ne.s32 o, %4, 0; @o atom.acq_rel.sys.cas.b128 r, [%1], a, b;"
        " @!o atom.sys.cas.b128 r, [%1], a, b;"
        " mov.b128 {u, v}, r; st.b64 [%2], u; st.b64 [%2+8], v;"
        " xor.b64 u, u, x; xor.b64 v, v, y; or.b64 u, u, v; setp.eq.b64 q, u, 0; selp.b32 %0, 1, 0, q; }";
    if (Cuda::replaced_function(f.name)) replace_body(f);
    if (contains(std::array{"feraiseexcept", "feclearexcept", "fetestexcept", "fesetround", "fegetround"}, f.name))
        replace_body(f, "ptx:mov.u32 %0, 0;"), f.attrs = FnAttr::Const;
    if (f.name == "__ftl_futex_wake") replace_body(f, "ptx:");
    if (f.name == "__ftl_futex_wait") replace_body(f, "ptx:mov.u64 %0, 0;");
    if (f.name == "__ftl_atomic_cas16")
        replace_body(f, Cuda::arch.sm < 90 ? "ptx-error:atomic operations on 128 bits need -arch=sm_90 or newer"
                                           : compare_and_swap_16);
    if (f.name == "__ftl_new_zero_or_throw" || f.name == "__ftl_new_array_length") return_instead_of_throw(f);
    if (Cuda::trapping_function(f.name)) replace_body(f, "ptx:trap;");
}

static void call_launches(Module& m) {
    UnorderedMap<const Function*, Function*> launches;
    for (Function* f : m.funcs)
        for (Inst* i : insts_of(*f)) {
            if (i->op != Op::Call || !i->callee || !i->callee->kernel) continue;
            Function*& l = launches[i->callee];
            if (!l) {
                l = arena().make<Function>();
                l->name = i->callee->name, l->params = i->callee->params, l->kernel = i->callee->kernel;
                l->ptx = "ptx-launch:", l->ret_ty = Ty::None, l->undefined = true;
            }
            i->callee = l;
        }
}

static void drop_attributes(Function& f, u16 attributes) { f.attrs &= u16(~attributes); }

static void fold_before_inlining(Module& m, SpecialRegisters& regs) {
    static constexpr const char* names[] = {"__ftl_dev_exp2f", "__ftl_dev_exp2", "__ftl_dev_powbf", "__ftl_dev_powb"};
    Function* of_constant[4] = {};
    for (Function* f : m.funcs)
        for (usize k = 0; k < 4; ++k)
            if (f->name == names[k]) of_constant[k] = f;
    for (Function* f : m.funcs) {
        if (f->blocks.empty()) continue;
        regs.run(*f), cleanup_function(m, *f), regs.run(*f);
        compare_low_halves(*f);
        for (int k = 0; k < 4 && any_changed({fold_constants(*f), fold_math_calls(*f, of_constant)}); ++k)
            drop_copies(*f), cleanup_function(m, *f);
        if (join_work_of_arms(*f, false)) drop_copies(*f), cleanup_function(m, *f);
    }
}

static bool shorter_than_call(const Function& f) {
    if (f.blocks.size() != 1) return false;
    usize n = 0;
    for (const Inst* i : f.blocks[0]->insts) {
        if (i->op == Op::Call || has_side_effects(i->op) != is_terminator(i->op)) return false;
        n += !i->is_const() && i->op != Op::FConst && i->op != Op::Arg && !is_terminator(i->op);
    }
    return n <= 5;
}

static void choose_inlined(Module& m, const UnorderedSet<const Function*>& recursive) {
    for (Function* f : m.funcs)
        if (!f->kernel && recursive.contains(f) && !f->blocks.empty() && f->dispatch_arg < 0
            && eliminate_tail_recursion(*f))
            cleanup_function(m, *f);
    for (Function* f : m.funcs) {
        if (f->kernel || recursive.contains(f)) continue;
        if ((f->attrs & FnAttr::NoInline) && shorter_than_call(*f)) drop_attributes(*f, FnAttr::NoInline);
        if (!(f->attrs & FnAttr::NoInline)) f->always_inline = true;
    }
}

static void inline_before_dispatchers(Module& m) {
    Vec<Function*> dispatchers;
    for (Function* f : m.funcs)
        if (asks_for_function(f)) dispatchers.push_back(f);
    erase_if(m.funcs, asks_for_function);
    Vec<u16> attrs;
    const usize exports = m.host_exports.size();
    for (Function* f : dispatchers) {
        attrs.push_back(f->attrs), f->attrs |= FnAttr::NoInline;
        for (const Inst* i : insts_of(*f))
            if (i->op == Op::Call && i->callee) m.host_exports.push_back({i->callee, {}});
    }
    bool left = false;
    call_known_pointers(m, left);
    do move_math_calls(m, left);
    while (left && call_known_pointers(m, left));
    for (usize k = 0; k < dispatchers.size(); ++k) dispatchers[k]->attrs = attrs[k];
    m.host_exports.resize(exports);
    m.funcs.insert(m.funcs.end(), dispatchers.begin(), dispatchers.end());
    keep_called(m);
}

static void inline_module(Module& m, SpecialRegisters& regs) {
    fold_unwritten_globals(m);
    fold_before_inlining(m, regs);
    if (!Cuda::file_rules.empty()) share_rules(m);
    UnorderedSet<const Function*> rec;
    recursive(m.funcs, rec);
    share_math_functions(m, rec);
    choose_inlined(m, rec);
    inline_before_dispatchers(m);
    if (any_of(m.funcs, asks_for_function)) Cuda::numbers_asked.insert("function");
    RestrictByCalls(m).run();
    inline_device_calls(m);
    for (int k = 0; k < 3 && settle_constant_calls(m); ++k) keep_called(m), inline_device_calls(m);
    keep_called(m);
    shorten_large_functions(m, regs);
    if (any_of(m.funcs, [](const Function* f) { return !f->kernel && !f->blocks.empty(); }))
        compute_no_capture(m), find_only_read_params(m);
}

static void optimize_functions(Module& m, SpecialRegisters& regs, int level) {
    u64 work = 0;
    const Vec<u32> order = largest_first(m.funcs.size(), [&](usize k) {
        u64 n = 0;
        for (const Block* b : m.funcs[k]->blocks) n += b->insts.size();
        return n * 40 * work_ns;
    }, work);
    parallel_for(order, work, [&](u32 k) {
        Cuda::function_rules = m.funcs[k]->rules;
        if (!m.funcs[k]->blocks.empty()) optimize_one(m, *m.funcs[k], regs, level);
    });
}

void optimize_device(Module& m, int level) {
    Cuda::function_rules = Cuda::rules;
    Cuda::function_rules.ftz = Cuda::rules.ftz || any_of(Cuda::file_rules, [](Cuda::FloatRules r) { return r.ftz; });
    for (Function* f : m.funcs) {
        if (f->is_runtime && !f->user_body) replace_runtime_function(*f);
        f->reg_ret = false;
        if (f->kernel || m.device_links.contains(f)) f->reachable = true;
    }
    erase_if(m.funcs, [](const Function* f) { return f->blocks.empty(); });
    call_launches(m);
    keep_called(m);
    for (const Function* f : m.funcs)
        if (asks_for_class(f)) Cuda::numbers_asked.insert(asked_class(f->name));
    if (!Cuda::own_names.empty())
        for (Function* f : m.funcs)
            if (asks_for_function(f)) drop_attributes(*f, FnAttr::Pure | FnAttr::Const);
    if (!m.host_uses.empty()) [[unlikely]] keep_needed_host_uses(m);
    SpecialRegisters regs(m);
    for (Function* f : m.funcs)
        for (Inst* i : insts_of(*f))
            if (i->op == Op::Call && i->callee && i->callee->ptx && !writes(i))
                i->callee->writes_other = false, i->callee->written_params = 0;
    m.global_uses_ready = false;
    if (level > 0) inline_module(m, regs);
    else if (!Cuda::file_rules.empty()) share_rules(m);
    optimize_functions(m, regs, level);
    keep_called(m);
    meet_behind_recursion(m);
    meet_behind_calls(m);
    resolve_local_constants(m);
}

}
