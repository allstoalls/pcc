// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once

#include "front/lexer.h"

namespace Ftl {

#define FTL_HOOKS(X)                                                                                   \
    \
    X(str_layout) X(str_data) X(str_size) X(str_cap) X(str_inline) X(str_inline_len)                   \
    \
    X(vec_layout) X(vec_data) X(vec_size) X(vec_cap)                                                   \
    \
    X(sv_data) X(sv_size)                                                                              \
    \
    X(fn_base) X(fn_id) X(fn_obj) X(fn_x) X(exc_obj) X(exc_type)                                       \
    X(array_elems)                                                                                     \
    \
    X(lib_vector) X(lib_basic_string) X(lib_char_traits) X(lib_astring) X(lib_vec_members) X(lib_vec_types) \
    X(lib_vec_reverse_types) X(lib_str_members) X(lib_map_btree)                                       \
    \
    X(rt_callable_manage) X(rt_uncaught) X(rt_fmt_user) X(rt_fmt_put) X(rt_fmt_put_n)
#define FTL_NAMES(X) X(lib_move) X(lib_forward) X(lib_max) X(lib_min) X(lib_invoke) X(lib_swap) X(lib_to_string) X(lib_visit) X(lib_holds_alternative) X(lib_get_if) X(lib_get) X(lib_pair) X(lib_sort) X(lib_reverse) X(lib_less) X(lib_greater) X(lib_array)
#define FTL_ENTRIES(X) \
    X(rt_alloc) X(rt_exc_alloc) X(rt_alloca) X(rt_alloca_mark) X(rt_alloca_release) X(rt_assert_fail) X(rt_ubsan)      \
    X(rt_atomic_cas16)                                                                                                  \
    X(rt_atomic_load16) X(rt_atomic_lock) X(rt_atomic_rmw16) X(rt_atomic_unlock) X(rt_bitg)                            \
    X(rt_cap_level) X(rt_cap_unwind) X(rt_cmp_bytes)                             \
    X(rt_exit) X(rt_fmt_capture_begin) X(rt_fmt_end) X(rt_fmt_str) X(rt_fpclassifyf) X(rt_guard_acquire)               \
    X(rt_isinf_sign) X(rt_isnormalf) X(rt_issubnormalf)                                                                 \
    X(rt_mb_cur_max) X(rt_ovf) X(rt_printf) X(rt_put_char) X(rt_put_fmt_cstr) X(rt_put_i64) X(rt_put_str)              \
    X(rt_put_u64) X(rt_reverse) X(rt_run_atexit_after) X(rt_scan_begin) X(rt_scan_end) X(rt_scan_lit) X(rt_scan_ws)    \
    X(rt_scanf) X(rt_sincos2) X(rt_sincosf2)                                                                            \
    X(rt_statics_register) X(rt_stdc) X(rt_str_append_raw) X(rt_str_capacity) X(rt_str_cmp) X(rt_str_lt) X(rt_str_cmp_cstr)         \
    X(rt_str_cmp_raw) X(rt_str_cmp_lit) X(rt_str_cstr) X(rt_str_eq) X(rt_str_eq_raw) X(rt_str_fill) X(rt_str_find_char)                  \
    X(rt_str_find_cstr) X(rt_str_find_raw) X(rt_str_free) X(rt_str_from_f64) X(rt_str_from_i64) X(rt_str_from_u64)     \
    X(rt_str_push) X(rt_str_set) X(rt_str_copy) X(rt_str_set_char) X(rt_str_set_cstr) X(rt_str_append)     \
    X(rt_str_append_cstr) X(rt_str_cat) X(rt_str_append_sub) X(rt_str_cmp_sub) X(rt_str_from_ld) X(rt_str_reserve) X(rt_str_setlen) X(rt_str_shrink) X(rt_str_splice) X(rt_str_substr)               \
    X(rt_tls_fini) X(rt_tls_init) X(rt_vec_copy) X(rt_vec_fill_copy)           \
    X(rt_vec_free) X(rt_vec_grow) X(rt_vec_regrow) X(rt_vec_reserve) X(rt_vec_resize)           \
    X(rt_vec_resize_uninit) X(rt_vecx_finish) X(rt_vecx_slot)                                                          \
    X(rt_x87_fabsl) X(rt_x87_isinf_sign) X(rt_x87_sqrtl) X(lib_sv_eq)                                \
    X(lib_make_rev) X(lib_range_assign) X(lib_vec_assign_il)          \
    X(lib_vec_copy_assign) X(lib_vec_reloc_copy) X(lib_str_resize) X(lib_str_rfind) X(lib_str_find_of)    \
    X(lib_str_find_of_n) X(lib_str_remove_prefix) X(lib_str_remove_suffix) X(lib_str_starts_with)               \
    X(lib_str_ends_with) X(lib_str_contains)                   \
    X(lib_new_probe) X(lib_alloc_guard) X(lib_new_zero_or_throw) X(lib_str_range) X(lib_throw_bad_cast) X(lib_throw_bad_function_call)    \
    X(lib_throw_bad_typeid) X(lib_bad_variant) X(lib_bad_visit) X(lib_visitn) X(lib_format_rt) X(lib_fmt_check) X(lib_destroy_fwd)                       \
    X(rt_contract_violation) X(rt_contract_stop) X(lib_exc_current) X(lib_exc_what) X(lib_term_report)                                                                     \
    X(lib_print_os) X(lib_print_to)

enum class HookId : u16 {
#define FTL_HOOK_ID(n) n,
    FTL_HOOKS(FTL_HOOK_ID)
    FTL_NAMES(FTL_HOOK_ID)
    FTL_ENTRIES(FTL_HOOK_ID)
#undef FTL_HOOK_ID
    Count,
};
inline constexpr usize hook_count = usize(HookId::Count);

#define FTL_HOOK_ID(n) n,
enum class NameHooks : u16 { FTL_NAMES(FTL_HOOK_ID) Count };
enum class EntryHooks : u16 { FTL_ENTRIES(FTL_HOOK_ID) Count };
#undef FTL_HOOK_ID
inline constexpr usize hook_entry_count = usize(EntryHooks::Count);
inline constexpr usize hook_names_count = usize(NameHooks::Count);
inline constexpr usize hook_entry_begin = hook_count - hook_entry_count;
inline constexpr usize hook_names_begin = hook_entry_begin - hook_names_count;

constexpr bool hook_on_demand(usize id) {
    return id == usize(HookId::lib_vec_members) || id == usize(HookId::lib_vec_types)
        || id == usize(HookId::lib_vec_reverse_types) || id == usize(HookId::lib_str_members)
        || id == usize(HookId::lib_map_btree);
}

inline StringView hook_name(usize i) {
#define FTL_HOOK_NAME(x) #x,
    static constexpr StringView names[] = {FTL_HOOKS(FTL_HOOK_NAME) FTL_NAMES(FTL_HOOK_NAME)
                                               FTL_ENTRIES(FTL_HOOK_NAME)};
#undef FTL_HOOK_NAME
    return names[i];
}
inline usize hook_index(StringView n, usize from = 0) {
    for (usize k = 0; k < hook_count; ++k) {
        usize i = (from + k) % hook_count;
        if (hook_name(i) == n) return i;
    }
    return hook_count;
}

}
