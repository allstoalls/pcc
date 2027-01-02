// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "front/lexer.h"
#include "support/track.h"
#include "front/libimage.h"
#include "front/unsupported.h"
#include "plugin/plugin.cpp"

#include <ctime>

#include "support/parallel.h"
#include "support/scan.h"

namespace Ftl {

static const char* token_names[] = {
    "end of file", "identifier", "integer literal", "float literal", "char literal", "string literal", "(", ")", "{",
    "}", "[", "]", ";", ",", ".", "->", "?", ":", "::", "+", "-", "*", "/", "%", "&", "|", "^", "~", "!", "=", "<",
    ">", "<=", ">=", "==", "!=", "&&", "||", "<<", ">>", "++", "--", "+=", "-=", "*=", "/=", "%=", "&=", "|=", "^=",
    "<<=", ">>=", "...", "#", "{...}", "preprocessing number",
#define X(name, text) text,
    FTL_KEYWORDS(X)
#undef X
    "#embed data", "literal",
};

static_assert(sizeof token_names / sizeof *token_names == usize(Tok::Count));
const char* token_name(Tok kind) { return token_names[int(kind)]; }

static u32 first_ident_id = 0;
static const Pair<const char*, long> cxx_feature_macros[] = {
    {"__cpp_range_based_for", 202211}, {"__cpp_nsdmi", 200809}, {"__cpp_ref_qualifiers", 200710},
    {"__cpp_attributes", 200809}, {"__cpp_rtti", 199711}, {"__cpp_namespace_attributes", 201411},
    {"__cpp_enumerator_attributes", 201411}, {"__cpp_concepts", 202002}, {"__cpp_impl_three_way_comparison", 201907},
    {"__cpp_designated_initializers", 201707}, {"__cpp_consteval", 201811}, {"__cpp_constinit", 201907},
    {"__cpp_impl_coroutine", 201902}, {"__cpp_using_enum", 201907}, {"__cpp_conditional_explicit", 201806},
    {"__cpp_constexpr_dynamic_alloc", 201907}, {"__cpp_explicit_this_parameter", 202110},
    {"__cpp_if_consteval", 202106}, {"__cpp_multidimensional_subscript", 202211},
    {"__cpp_static_call_operator", 202207},
    {"__cpp_threadsafe_static_init", 200806}, {"__cpp_variadic_using", 201611},
    {"__cpp_template_template_args", 201611},
    {"__cpp_lib_optional", 202110}, {"__cpp_lib_any", 201606}, {"__cpp_lib_string_view", 201803},
    {"__cpp_lib_filesystem", 201703}, {"__cpp_lib_apply", 201603}, {"__cpp_lib_format", 202304},
    {"__cpp_lib_latch", 201907}, {"__cpp_lib_semaphore", 201907}, {"__cpp_lib_expected", 202211},
    {"__cpp_lib_print", 202207}, {"__cpp_lib_to_underlying", 202102}, {"__cpp_lib_unreachable", 202202},
    {"__cpp_lib_allocate_at_least", 202302},
    {"__cpp_lib_string_contains", 202011}, {"__cpp_lib_starts_ends_with", 201711}, {"__cpp_lib_make_unique", 201304},
    {"__cpp_lib_bind_front", 201907}, {"__cpp_lib_move_only_function", 202110}, {"__cpp_lib_invoke", 201411}, {"__cpp_lib_result_of_sfinae", 201210},
    {"__cpp_lib_bitops", 201907}, {"__cpp_lib_three_way_comparison", 201907}, {"__cpp_lib_byteswap", 202110},
    {"__cpp_lib_concepts", 202207}, {"__cpp_lib_is_scoped_enum", 202011}, {"__cpp_lib_remove_cvref", 201711},
    {"__cpp_lib_type_identity", 201806}, {"__cpp_lib_bool_constant", 201505}, {"__cpp_lib_void_t", 201411},
    {"__cpp_lib_logical_traits", 201510}, {"__cpp_lib_integer_sequence", 201304},
    {"__cpp_lib_exchange_function", 201304}, {"__cpp_lib_clamp", 201603}, {"__cpp_lib_gcd_lcm", 201606},
    {"__cpp_lib_as_const", 201510}, {"__cpp_lib_bit_cast", 201806}, {"__cpp_lib_int_pow2", 202002},
    {"__cpp_lib_endian", 201907}, {"__cpp_lib_ssize", 201902}, {"__cpp_lib_math_constants", 201907},
    {"__cpp_lib_forward_like", 202207}, {"__cpp_lib_variant", 202106}, {"__cpp_lib_to_chars", 201611},
    {"__cpp_lib_erase_if", 202002}, {"__cpp_lib_span", 202002}, {"__cpp_lib_node_extract", 201606},
    {"__cpp_lib_constexpr_vector", 201907}, {"__cpp_lib_jthread", 201911}, {"__cpp_lib_chrono", 201907},
    {"__cpp_lib_hardware_interference_size", 201703},
    {"__cpp_lib_out_ptr", 202106}, {"__cpp_lib_assume_aligned", 201811}, {"__cpp_lib_spanstream", 202106},
    {"__cpp_lib_syncbuf", 201803}, {"__cpp_lib_is_constant_evaluated", 201811},
    {"__cpp_lib_constexpr_algorithms", 201806},
    {"__cpp_lib_byte", 201603},
    {"__cpp_lib_is_aggregate", 201703},
    {"__cpp_constexpr_in_decltype", 201711}, {"__cpp_lib_adaptor_iterator_pair_constructor", 202106},
    {"__cpp_lib_addressof_constexpr", 201603}, {"__cpp_lib_algorithm_iterator_requirements", 202207},
    {"__cpp_lib_array_constexpr", 201811}, {"__cpp_lib_associative_heterogeneous_erasure", 202110},
    {"__cpp_lib_boyer_moore_searcher", 201603}, {"__cpp_lib_chrono_udls", 201304},
    {"__cpp_lib_common_reference", 202302}, {"__cpp_lib_common_reference_wrapper", 202302},
    {"__cpp_lib_constexpr_bitset", 202202}, {"__cpp_lib_constexpr_char_traits", 201811},
    {"__cpp_lib_constexpr_dynamic_alloc", 201907}, {"__cpp_lib_constexpr_functional", 201907},
    {"__cpp_lib_constexpr_iterator", 201811}, {"__cpp_lib_constexpr_memory", 202202},
    {"__cpp_lib_constexpr_string_view", 201811},
    {"__cpp_lib_containers_ranges", 202202}, {"__cpp_lib_enable_shared_from_this", 201603},
    {"__cpp_lib_format_uchar", 202311},
    {"__cpp_lib_generator", 202207}, {"__cpp_lib_incomplete_container_elements", 201505},
    {"__cpp_lib_is_implicit_lifetime", 202302}, {"__cpp_lib_list_remove_return_type", 201806},
    {"__cpp_lib_make_reverse_iterator", 201402}, {"__cpp_lib_mdspan", 202207},
    {"__cpp_lib_move_iterator_concept", 202207}, {"__cpp_lib_null_iterators", 201304},
    {"__cpp_lib_ranges_starts_ends_with", 202106}, {"__cpp_lib_raw_memory_algorithms", 201606},
    {"__cpp_lib_robust_nonmodifying_seq_ops", 201304}, {"__cpp_lib_shared_mutex", 201505},
    {"__cpp_lib_shared_timed_mutex", 201402}, {"__cpp_lib_shared_ptr_arrays", 201707},
    {"__cpp_lib_shared_ptr_weak_type", 201606}, {"__cpp_lib_smart_ptr_for_overwrite", 202002},
    {"__cpp_lib_start_lifetime_as", 202207}, {"__cpp_lib_unwrap_ref", 201811},
    {"__cpp_char8_t", 202207}, {"__cpp_lib_char8_t", 201907}, {"__GCC_ATOMIC_CHAR8_T_LOCK_FREE", 2},
    {"__cpp_nontype_template_args", 201911}, {"__cpp_nontype_template_parameter_auto", 201606},
    {"__cpp_aggregate_paren_init", 201902}, {"__cpp_impl_destroying_delete", 201806}, {"__cpp_auto_cast", 202110},
    {"__cpp_implicit_move", 202207}, {"__cpp_aligned_new", 201606},
    {"__cpp_sized_deallocation", 201309},
    {"__cpp_noexcept_function_type", 201510},
    {"__cpp_lib_ranges_zip", 202110}, {"__cpp_lib_ranges_to_container", 202202}, {"__cpp_lib_ranges_fold", 202207},
    {"__cpp_lib_ranges_chunk", 202202}, {"__cpp_lib_ranges_slide", 202202}, {"__cpp_lib_ranges_chunk_by", 202202},
    {"__cpp_lib_ranges_join_with", 202202}, {"__cpp_lib_ranges_repeat", 202207}, {"__cpp_lib_ranges_stride", 202207},
    {"__cpp_lib_ranges_cartesian_product", 202207}, {"__cpp_lib_ranges_enumerate", 202302},
    {"__cpp_lib_ranges_contains", 202207}, {"__cpp_lib_ranges_iota", 202202}, {"__cpp_lib_ranges_find_last", 202207},
    {"__cpp_lib_ranges_as_rvalue", 202207}, {"__cpp_lib_ranges_as_const", 202311},
    {"__cpp_lib_allocator_traits_is_always_equal", 201411}, {"__cpp_lib_atomic_flag_test", 201907},
    {"__cpp_lib_atomic_float", 201711}, {"__cpp_lib_atomic_is_always_lock_free", 201603},
    {"__cpp_lib_atomic_lock_free_type_aliases", 201907}, {"__cpp_lib_atomic_ref", 201806},
    {"__cpp_lib_atomic_shared_ptr", 201711}, {"__cpp_lib_atomic_value_initialization", 201911},
    {"__cpp_lib_atomic_wait", 201907}, {"__cpp_lib_barrier", 201907}, {"__cpp_lib_bounded_array_traits", 201902},
    {"__cpp_lib_complex_udls", 201309}, {"__cpp_lib_constexpr_charconv", 202207}, {"__cpp_lib_constexpr_complex", 201711},
    {"__cpp_lib_constexpr_numeric", 201911}, {"__cpp_lib_constexpr_tuple", 201811},
    {"__cpp_lib_constexpr_typeinfo", 202106}, {"__cpp_lib_constexpr_utility", 201811}, {"__cpp_lib_coroutine", 201902},
    {"__cpp_lib_destroying_delete", 201806}, {"__cpp_lib_execution", 201902}, {"__cpp_lib_parallel_algorithm", 201603},
    {"__cpp_lib_has_unique_object_representations", 201606}, {"__cpp_lib_integer_comparison_functions", 202002},
    {"__cpp_lib_integral_constant_callable", 201304}, {"__cpp_lib_interpolate", 201902}, {"__cpp_lib_is_final", 201402},
    {"__cpp_lib_is_invocable", 201703}, {"__cpp_lib_is_layout_compatible", 201907},
    {"__cpp_lib_is_nothrow_convertible", 201806}, {"__cpp_lib_is_null_pointer", 201309},
    {"__cpp_lib_is_pointer_interconvertible", 201907}, {"__cpp_lib_is_swappable", 201603}, {"__cpp_lib_launder", 201606},
    {"__cpp_lib_make_from_tuple", 201606}, {"__cpp_lib_memory_resource", 201603},
    {"__cpp_lib_polymorphic_allocator", 201902}, {"__cpp_lib_nonmember_container_access", 201411},
    {"__cpp_lib_quoted_string_io", 201304}, {"__cpp_lib_reference_from_temporary", 202202},
    {"__cpp_lib_scoped_lock", 201703}, {"__cpp_lib_source_location", 201907},
    {"__cpp_lib_transformation_trait_aliases", 201304}, {"__cpp_lib_tuple_element_t", 201402},
    {"__cpp_lib_tuples_by_type", 201304}, {"__cpp_lib_type_trait_variable_templates", 201510},
    {"__cpp_lib_string_resize_and_overwrite", 202110}, {"__cpp_lib_map_try_emplace", 201411},
    {"__cpp_lib_unordered_map_try_emplace", 201411}, {"__cpp_lib_generic_associative_lookup", 201304},
    {"__cpp_lib_generic_unordered_lookup", 201811}, {"__cpp_lib_transparent_operators", 201510},
    {"__cpp_lib_to_address", 201711}, {"__cpp_lib_not_fn", 201603}, {"__cpp_lib_to_array", 201907},
    {"__cpp_lib_shift", 202202}, {"__cpp_lib_sample", 201603}, {"__cpp_lib_invoke_r", 202106},
    {"__cpp_lib_bind_back", 202202}, {"__cpp_lib_hypot", 201603},
    {"__cpp_lib_uncaught_exceptions", 201411}, {"__cpp_lib_formatters", 202302}, {"__cpp_lib_stdatomic_h", 202011}, {"__cpp_lib_ios_noreplace", 202207}};
LexOptions lex_options;
bool x87_long_double = false;
bool c_before_c23 = false;
i64 c_stdc_version = 202311;
bool gnu89_inline = false;
bool fcommon = false;
const Vec<u8>* unit_contracts = nullptr;
const Vec<u8>* unit_common = nullptr;
Vec<Pair<String, String>> macro_prefix_map;
Vec<Pair<u32, String>> unit_base_files;
u32 first_non_keyword_sym() { return first_ident_id; }
void set_first_non_keyword_sym(u32 n) { first_ident_id = n; }

void init_keywords() {
    if (first_ident_id) return;
#define X(name, text) interner().intern(text);
    FTL_KEYWORDS(X)
#undef X
    first_ident_id = interner().size();
#define X(name, cls) interner().intern(#name);
#define K(id, text) interner().intern(text);
    FTL_KNOWN_SYMS(X, K)
#undef K
#undef X
    if (interner().size() != S_known_end) fatal("internal: a known name is a keyword or listed twice");
}

void put_utf8(String& out, u32 cp) {
    if (cp < 0x80) return void(out += char(cp));
    int more = cp < 0x800 ? 1 : cp < 0x10000 ? 2 : cp < 0x200000 ? 3 : 6;
    static constexpr u8 lead[] = {0, 0xC0, 0xE0, 0xF0};
    out += char(more == 6 ? 0xF8 : lead[more] | cp >> 6 * more);
    for (int sh = 6 * (more - 1); sh >= 0; sh -= 6) out += char(0x80 | ((cp >> sh) & 0x3F));
}

u32 decode_utf8(const char*& p, const char* end) {
    const char* s = p;
    u8 b = u8(*p++);
    int more = b >= 0xf8 ? 6 : b >= 0xf0 ? 3 : b >= 0xe0 ? 2 : b >= 0xc0 ? 1 : 0;
    u32 v = more == 6 ? 0 : more ? b & (0x3f >> more) : b;
    int k = 0;
    for (; k < more && p < end && (u8(*p) & 0xc0) == 0x80; ++k)
        v = (v << 6) | (u8(*p++) & 0x3f);
    if (k < more) return p = s + 1, b;
    return v;
}

namespace {

static const char gnu_type_macros[] = R"(__CHAR16_TYPE__ short unsigned int
__CHAR32_TYPE__ unsigned int
__INT16_MAX__ 0x7fff
__INT16_TYPE__ short int
__INT32_MAX__ 0x7fffffff
__INT32_TYPE__ int
__INT64_MAX__ 0x7fffffffffffffffL
__INT64_TYPE__ long int
__INT8_MAX__ 0x7f
__INT8_TYPE__ signed char
__INTMAX_MAX__ 0x7fffffffffffffffL
__INTMAX_TYPE__ long int
__INTMAX_WIDTH__ 64
__INTPTR_MAX__ 0x7fffffffffffffffL
__INTPTR_TYPE__ long int
__INTPTR_WIDTH__ 64
__INT_FAST16_MAX__ 0x7fffffffffffffffL
__INT_FAST16_TYPE__ long int
__INT_FAST16_WIDTH__ 64
__INT_FAST32_MAX__ 0x7fffffffffffffffL
__INT_FAST32_TYPE__ long int
__INT_FAST32_WIDTH__ 64
__INT_FAST64_MAX__ 0x7fffffffffffffffL
__INT_FAST64_TYPE__ long int
__INT_FAST64_WIDTH__ 64
__INT_FAST8_MAX__ 0x7f
__INT_FAST8_TYPE__ signed char
__INT_FAST8_WIDTH__ 8
__INT_LEAST16_MAX__ 0x7fff
__INT_LEAST16_TYPE__ short int
__INT_LEAST16_WIDTH__ 16
__INT_LEAST32_MAX__ 0x7fffffff
__INT_LEAST32_TYPE__ int
__INT_LEAST32_WIDTH__ 32
__INT_LEAST64_MAX__ 0x7fffffffffffffffL
__INT_LEAST64_TYPE__ long int
__INT_LEAST64_WIDTH__ 64
__INT_LEAST8_MAX__ 0x7f
__INT_LEAST8_TYPE__ signed char
__INT_LEAST8_WIDTH__ 8
__INT_MAX__ 0x7fffffff
__INT_WIDTH__ 32
__LONG_LONG_MAX__ 0x7fffffffffffffffLL
__LONG_LONG_WIDTH__ 64
__LONG_MAX__ 0x7fffffffffffffffL
__LONG_WIDTH__ 64
__PTRDIFF_MAX__ 0x7fffffffffffffffL
__PTRDIFF_TYPE__ long int
__PTRDIFF_WIDTH__ 64
__SCHAR_MAX__ 0x7f
__SCHAR_WIDTH__ 8
__SHRT_MAX__ 0x7fff
__SHRT_WIDTH__ 16
__SIZEOF_LONG_DOUBLE__ 16
__SIZEOF_PTRDIFF_T__ 8
__SIZEOF_WCHAR_T__ 4
__SIZEOF_WINT_T__ 4
__SIZE_MAX__ 0xffffffffffffffffUL
__SIZE_TYPE__ long unsigned int
__SIZE_WIDTH__ 64
__UINT16_MAX__ 0xffff
__UINT16_TYPE__ short unsigned int
__UINT32_MAX__ 0xffffffffU
__UINT32_TYPE__ unsigned int
__UINT64_MAX__ 0xffffffffffffffffUL
__UINT64_TYPE__ long unsigned int
__UINT8_MAX__ 0xff
__UINT8_TYPE__ unsigned char
__UINTMAX_MAX__ 0xffffffffffffffffUL
__UINTMAX_TYPE__ long unsigned int
__UINTPTR_MAX__ 0xffffffffffffffffUL
__UINTPTR_TYPE__ long unsigned int
__UINT_FAST16_MAX__ 0xffffffffffffffffUL
__UINT_FAST16_TYPE__ long unsigned int
__UINT_FAST32_MAX__ 0xffffffffffffffffUL
__UINT_FAST32_TYPE__ long unsigned int
__UINT_FAST64_MAX__ 0xffffffffffffffffUL
__UINT_FAST64_TYPE__ long unsigned int
__UINT_FAST8_MAX__ 0xff
__UINT_FAST8_TYPE__ unsigned char
__UINT_LEAST16_MAX__ 0xffff
__UINT_LEAST16_TYPE__ short unsigned int
__UINT_LEAST32_MAX__ 0xffffffffU
__UINT_LEAST32_TYPE__ unsigned int
__UINT_LEAST64_MAX__ 0xffffffffffffffffUL
__UINT_LEAST64_TYPE__ long unsigned int
__UINT_LEAST8_MAX__ 0xff
__UINT_LEAST8_TYPE__ unsigned char
__WCHAR_WIDTH__ 32
__WINT_MAX__ 0xffffffffU
__WINT_MIN__ 0U
__WINT_TYPE__ unsigned int
__WINT_WIDTH__ 32)";
static const char gnu_float_macros[] = R"(__FLT_RADIX__ 2
__FLT_EVAL_METHOD__ 0
__FLT_EVAL_METHOD_TS_18661_3__ 0
__FLOAT_WORD_ORDER__ __ORDER_LITTLE_ENDIAN__
__FINITE_MATH_ONLY__ 0
__GCC_IEC_559 2
__GCC_IEC_559_COMPLEX 2
__SIG_ATOMIC_MAX__ 0x7fffffff
__SIG_ATOMIC_MIN__ (-__SIG_ATOMIC_MAX__ - 1)
__SIG_ATOMIC_TYPE__ int
__SIG_ATOMIC_WIDTH__ 32
__GCC_CONSTRUCTIVE_SIZE 64
__GCC_DESTRUCTIVE_SIZE 64
__STDC_IEC_60559_BFP__ 201404L
__STDC_IEC_60559_COMPLEX__ 201404L
__GXX_ABI_VERSION 1021
)";
static const char* const float_limits[] = {
    "DECIMAL_DIG__ 9", "DENORM_MIN__ 1.40129846432481707092372958328991613e-45", "DIG__ 6",
    "EPSILON__ 1.19209289550781250000000000000000000e-7", "HAS_DENORM__ 1", "HAS_INFINITY__ 1", "HAS_QUIET_NAN__ 1",
    "IS_IEC_60559__ 1", "MANT_DIG__ 24", "MAX_10_EXP__ 38", "MAX__ 3.40282346638528859811704183484516925e+38",
    "MAX_EXP__ 128", "MIN_10_EXP__ (-37)", "MIN__ 1.17549435082228750796873653722224568e-38", "MIN_EXP__ (-125)",
    "NORM_MAX__ 3.40282346638528859811704183484516925e+38"};
static const char* const double_limits[] = {
    "DECIMAL_DIG__ 17", "DENORM_MIN__ 4.94065645841246544176568792868221372e-324", "DIG__ 15",
    "EPSILON__ 2.22044604925031308084726333618164062e-16", "HAS_DENORM__ 1", "HAS_INFINITY__ 1", "HAS_QUIET_NAN__ 1",
    "IS_IEC_60559__ 1", "MANT_DIG__ 53", "MAX_10_EXP__ 308", "MAX__ 1.79769313486231570814527423731704357e+308",
    "MAX_EXP__ 1024", "MIN_10_EXP__ (-307)", "MIN__ 2.22507385850720138309023271733240406e-308", "MIN_EXP__ (-1021)",
    "NORM_MAX__ 1.79769313486231570814527423731704357e+308"};
static const char* const f16_limits[] = {
    "DECIMAL_DIG__ 5", "DENORM_MIN__ 5.96046447753906250000000000000000000e-8", "DIG__ 3",
    "EPSILON__ 9.76562500000000000000000000000000000e-4", "HAS_DENORM__ 1", "HAS_INFINITY__ 1", "HAS_QUIET_NAN__ 1",
    "IS_IEC_60559__ 1", "MANT_DIG__ 11", "MAX_10_EXP__ 4", "MAX__ 6.55040000000000000000000000000000000e+4",
    "MAX_EXP__ 16", "MIN_10_EXP__ (-4)", "MIN__ 6.10351562500000000000000000000000000e-5", "MIN_EXP__ (-13)",
    "NORM_MAX__ 6.55040000000000000000000000000000000e+4"};
static const char* const bf16_limits[] = {
    "DECIMAL_DIG__ 4", "DENORM_MIN__ 9.18354961579912115600575419704879436e-41", "DIG__ 2",
    "EPSILON__ 7.81250000000000000000000000000000000e-3", "HAS_DENORM__ 1", "HAS_INFINITY__ 1", "HAS_QUIET_NAN__ 1",
    "IS_IEC_60559__ 0", "MANT_DIG__ 8", "MAX_10_EXP__ 38", "MAX__ 3.38953138925153547590470800371487867e+38",
    "MAX_EXP__ 128", "MIN_10_EXP__ (-37)", "MIN__ 1.17549435082228750796873653722224568e-38", "MIN_EXP__ (-125)",
    "NORM_MAX__ 3.38953138925153547590470800371487867e+38"};
static const char* const f128_limits[] = {
    "DECIMAL_DIG__ 36", "DENORM_MIN__ 6.47517511943802511092443895822764655e-4966", "DIG__ 33",
    "EPSILON__ 1.92592994438723585305597794258492732e-34", "HAS_DENORM__ 1", "HAS_INFINITY__ 1", "HAS_QUIET_NAN__ 1",
    "IS_IEC_60559__ 1", "MANT_DIG__ 113", "MAX_10_EXP__ 4932", "MAX__ 1.18973149535723176508575932662800702e+4932",
    "MAX_EXP__ 16384", "MIN_10_EXP__ (-4931)", "MIN__ 3.36210314311209350626267781732175260e-4932",
    "MIN_EXP__ (-16381)", "NORM_MAX__ 1.18973149535723176508575932662800702e+4932"};
static String limit_macros(const char* const (&limits)[16], const char* prefix, const char* suffix,
                           const char* cast = "") {
    String s;
    for (StringView l : limits) {
        usize sp = l.find(' ');
        if (l.find('.') == StringView::npos) {
            s += prefix + String(l) + "\n";
            continue;
        }
        s += prefix + String(l.substr(0, sp + 1)) + cast + String(l.substr(sp + 1)) + suffix + (*cast ? ")\n" : "\n");
    }
    return s;
}
static const char* gnu_float_c() {
    static const String s = limit_macros(float_limits, "__FLT_", "F") + limit_macros(float_limits, "__FLT32_", "F32")
        + limit_macros(double_limits, "__FLT32X_", "F32x")
        + limit_macros(double_limits, "__FLT64_", "F64") + limit_macros(f16_limits, "__FLT16_", "F16")
        + limit_macros(bf16_limits, "__BFLT16_", "BF16") + limit_macros(f128_limits, "__FLT128_", "F128");
    return s.c_str();
}
static const char* gnu_double_c(bool cxx) {
    static const String c = limit_macros(double_limits, "__DBL_", "L", "((double)"),
                        cpp = limit_macros(double_limits, "__DBL_", "L", "double(");
    return cxx ? cpp.c_str() : c.c_str();
}
static const char gnu_ldbl_x87[] = R"(__LDBL_DECIMAL_DIG__ 21
__LDBL_DENORM_MIN__ 3.64519953188247460252840593361941982e-4951L
__LDBL_DIG__ 18
__LDBL_EPSILON__ 1.08420217248550443400745280086994171e-19L
__LDBL_HAS_DENORM__ 1
__LDBL_HAS_INFINITY__ 1
__LDBL_HAS_QUIET_NAN__ 1
__LDBL_IS_IEC_60559__ 1
__LDBL_MANT_DIG__ 64
__LDBL_MAX_10_EXP__ 4932
__LDBL_MAX__ 1.18973149535723176502126385303097021e+4932L
__LDBL_MAX_EXP__ 16384
__LDBL_MIN_10_EXP__ (-4931)
__LDBL_MIN__ 3.36210314311209350626267781732175260e-4932L
__LDBL_MIN_EXP__ (-16381)
__LDBL_NORM_MAX__ 1.18973149535723176502126385303097021e+4932L
__DECIMAL_DIG__ 21
)";
static const char* gnu_ldbl_double() {
    static const String s = limit_macros(double_limits, "__LDBL_", "L") + "__DECIMAL_DIG__ 17\n";
    return s.c_str();
}
static const char gnu_compiler_macros[] = R"(__GNUC__ 16
__GNUC_MINOR__ 2
__GNUC_PATCHLEVEL__ 0
__GCC_ATOMIC_BOOL_LOCK_FREE 2
__GCC_ATOMIC_CHAR_LOCK_FREE 2
__GCC_ATOMIC_CHAR16_T_LOCK_FREE 2
__GCC_ATOMIC_CHAR32_T_LOCK_FREE 2
__GCC_ATOMIC_WCHAR_T_LOCK_FREE 2
__GCC_ATOMIC_SHORT_LOCK_FREE 2
__GCC_ATOMIC_INT_LOCK_FREE 2
__GCC_ATOMIC_LONG_LOCK_FREE 2
__GCC_ATOMIC_LLONG_LOCK_FREE 2
__GCC_ATOMIC_POINTER_LOCK_FREE 2
__GCC_ATOMIC_TEST_AND_SET_TRUEVAL 1
__GCC_HAVE_SYNC_COMPARE_AND_SWAP_1 1
__GCC_HAVE_SYNC_COMPARE_AND_SWAP_2 1
__GCC_HAVE_SYNC_COMPARE_AND_SWAP_4 1
__GCC_HAVE_SYNC_COMPARE_AND_SWAP_8 1
__GCC_HAVE_SYNC_COMPARE_AND_SWAP_16 1
__USER_LABEL_PREFIX__
__REGISTER_PREFIX__
)";
#if defined(FTL_ARCH_X64)
static const char arch_macros[] = R"(__WCHAR_MAX__ 0x7fffffff
__SIZEOF_FLOAT128__ 16
__WCHAR_MIN__ (-__WCHAR_MAX__ - 1)
__WCHAR_TYPE__ int
__BIGGEST_ALIGNMENT__ 16
__amd64__ 1
__amd64 1
__x86_64 1
__SEG_FS 1
__SEG_GS 1
__GCC_ASM_FLAG_OUTPUTS__ 1
)";
static const char arch_int_macro[] = "__x86_64__";
#elif defined(FTL_ARCH_A64)
static const char arch_macros[] =
#if defined(FTL_OS_MACOS)
    "__WCHAR_MAX__ 0x7fffffff\n__WCHAR_MIN__ (-__WCHAR_MAX__ - 1)\n__WCHAR_TYPE__ int\n__arm64__ 1\n__arm64 1\n"
#else
    "__WCHAR_MAX__ 0xffffffffU\n__WCHAR_MIN__ 0U\n__WCHAR_TYPE__ unsigned int\n__CHAR_UNSIGNED__ 1\n"
#endif
    R"(__BIGGEST_ALIGNMENT__ 16
__AARCH64EL__ 1
__AARCH64_CMODEL_SMALL__ 1
__ARM_64BIT_STATE 1
__ARM_ARCH 8
__ARM_ARCH_8A 1
__ARM_ARCH_ISA_A64 1
__ARM_ARCH_PROFILE 65
__ARM_FEATURE_CLZ 1
__ARM_FEATURE_FMA 1
__ARM_FEATURE_IDIV 1
__ARM_FEATURE_NUMERIC_MAXMIN 1
__ARM_FEATURE_UNALIGNED 1
__ARM_FP 14
__ARM_PCS_AAPCS64 1
__ARM_SIZEOF_MINIMAL_ENUM 4
__ARM_SIZEOF_WCHAR_T 4
)";
static const char arch_int_macro[] = "__aarch64__";
#elif defined(FTL_ARCH_WASM)
static const char arch_macros[] = R"(__WCHAR_MAX__ 0x7fffffff
__WCHAR_MIN__ (-__WCHAR_MAX__ - 1)
__WCHAR_TYPE__ int
__BIGGEST_ALIGNMENT__ 16
__wasm 1
__wasm__ 1
__wasm_bulk_memory__ 1
__wasm_multivalue__ 1
__wasm_mutable_globals__ 1
__wasm_nontrapping_fptoint__ 1
__wasm_sign_ext__ 1
)"
#if defined(FTL_ARCH_WASM64)
    "__wasm64 1\n";
static const char arch_int_macro[] = "__wasm64__";
#else
    "__wasm32 1\n";
static const char arch_int_macro[] = "__wasm32__";
#endif
#endif
static_assert(arch_info.char_signed == (arch_info.arch != Arch::A64 || target_os_macos)
                  && arch_info.wchar_signed == arch_info.char_signed,
              "arch_macros: __CHAR_UNSIGNED__ / __WCHAR_TYPE__ follow ArchInfo");
#if defined(FTL_OS_LINUX)
static const char os_macros[] = R"(__linux 1
__gnu_linux__ 1
__unix__ 1
__unix 1
__ELF__ 1
)"
#if FTLC_CUDA
                              "__GNU_LIBRARY__ 6\n"
#endif
    ;
static const char os_int_macro[] = "__linux__";
#elif defined(FTL_OS_WINDOWS)
static const char os_macros[] = R"(__unix__ 1
__unix 1
__ftl_host_os__ 1
)";
static const char os_int_macro[] = "__ftl_windows__";
#elif defined(FTL_OS_WASI)
static const char os_macros[] = R"(__wasi 1
)";
static const char os_int_macro[] = "__wasi__";
#elif defined(FTL_OS_MACOS)
static const char os_macros[] = R"(__ftl_host_os__ 1
__MACH__ 1
__APPLE_CC__ 6000
__ENVIRONMENT_MAC_OS_X_VERSION_MIN_REQUIRED__ 110000
__ENVIRONMENT_OS_VERSION_MIN_REQUIRED__ 110000
__SIZEOF_LONG_DOUBLE__ 8
__BIGGEST_ALIGNMENT__ 8
)";
static const char os_int_macro[] = "__APPLE__";
#endif
static const char* const gnu_lang_macro_names[] = {"__GNUC_STDC_INLINE__", "__GNUG__", "__EXCEPTIONS", "__NO_INLINE__"};
}

}
