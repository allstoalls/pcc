// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "support/diag_state.h"

namespace Ftl {

namespace {

constexpr StringView warn_names[] = {
#define FTL_WARN_NAME(id, name, groups) name,
    FTL_WARNINGS(FTL_WARN_NAME)
#undef FTL_WARN_NAME
};
constexpr u16 warn_groups[] = {
#define FTL_WARN_GROUPS(id, name, groups) groups,
    FTL_WARNINGS(FTL_WARN_GROUPS)
#undef FTL_WARN_GROUPS
};
const char* warn_name(int k) { return warn_names[k].data(); }

constexpr const char gcc_warning_names[] = " "
    "NSObject-attribute abbreviated-auto-in-template-arg abi abi-tag absolute-value address address-of-packed-member "
    "aggregate-return aggressive-loop-optimizations aligned-new all alloc-size alloc-size-larger-than alloc-zero "
    "alloca alloca-larger-than analyzer-allocation-size analyzer-deref-before-check analyzer-double-fclose "
    "analyzer-double-free analyzer-exposure-through-output-file analyzer-exposure-through-uninit-copy "
    "analyzer-fd-access-mode-mismatch analyzer-fd-double-close analyzer-fd-leak analyzer-fd-phase-mismatch "
    "analyzer-fd-type-mismatch analyzer-fd-use-after-close analyzer-fd-use-without-check analyzer-file-leak "
    "analyzer-free-of-non-heap analyzer-imprecise-fp-arithmetic analyzer-infinite-loop analyzer-infinite-recursion "
    "analyzer-jump-through-null analyzer-malloc-leak analyzer-mismatching-deallocation analyzer-null-argument "
    "analyzer-null-dereference analyzer-out-of-bounds analyzer-overlapping-buffers analyzer-possible-null-argument "
    "analyzer-possible-null-dereference analyzer-putenv-of-auto-var analyzer-shift-count-negative "
    "analyzer-shift-count-overflow analyzer-stale-setjmp-buffer analyzer-symbol-too-complex "
    "analyzer-tainted-allocation-size analyzer-tainted-array-index analyzer-tainted-assertion "
    "analyzer-tainted-divisor analyzer-tainted-offset analyzer-tainted-size analyzer-throw-of-unexpected-type "
    "analyzer-too-complex analyzer-undefined-behavior-ptrdiff analyzer-undefined-behavior-strtok "
    "analyzer-unsafe-call-within-signal-handler analyzer-use-after-free analyzer-use-of-pointer-in-stale-stack-frame "
    "analyzer-use-of-uninitialized-value analyzer-va-arg-type-mismatch analyzer-va-list-exhausted "
    "analyzer-va-list-leak analyzer-va-list-use-after-va-end analyzer-write-to-const analyzer-write-to-string-literal "
    "arith-conversion array-bounds array-compare array-parameter attribute-alias attribute-warning attributes "
    "auto-profile bad-function-cast bidi-chars bool-compare bool-operation builtin-declaration-mismatch "
    "builtin-macro-redefined c++-compat c++0x-compat c++11-compat c++11-extensions c++14-compat c++14-extensions "
    "c++17-compat c++17-extensions c++1z-compat c++20-compat c++20-extensions c++23-extensions c++26-compat "
    "c++26-extensions c++2a-compat c11-c23-compat c23-c2y-compat c90-c99-compat c99-c11-compat calloc-transposed-args "
    "cannot-profile cast-align cast-function-type cast-qual cast-user-defined catch-value changes-meaning "
    "char-subscripts chkp class-conversion class-memaccess clobbered comma-subscript comment comments "
    "compare-distinct-pointer-types complain-wrong-lang conditionally-supported conversion conversion-null "
    "coverage-invalid-line-number coverage-mismatch coverage-too-many-conditions coverage-too-many-paths cpp "
    "ctad-maybe-unsupported ctor-dtor-privacy dangling-else dangling-pointer dangling-reference date-time "
    "declaration-after-statement declaration-missing-parameter-type defaulted-function-deleted delete-incomplete "
    "delete-non-virtual-dtor deprecated deprecated-copy deprecated-copy-dtor deprecated-declarations "
    "deprecated-enum-enum-conversion deprecated-enum-float-conversion deprecated-literal-operator "
    "deprecated-non-prototype deprecated-openmp deprecated-variadic-comma-omission designated-init "
    "disabled-optimization discarded-array-qualifiers discarded-qualifiers div-by-zero double-promotion "
    "duplicate-decl-specifier duplicated-branches duplicated-cond effc++ elaborated-enum-base empty-body endif-labels "
    "enum-compare enum-conversion enum-int-mismatch error-implicit-function-declaration exceptions "
    "expansion-to-defined expose-global-module-tu-local external-tu-local extra extra-semi "
    "flex-array-member-not-at-end float-conversion float-equal format format-contains-nul format-diag "
    "format-extra-args format-nonliteral format-overflow format-security format-signedness "
    "format-truncation format-y2k format-zero-length frame-address frame-larger-than free-labels free-nonheap-object "
    "global-module hardened header-guard hsa if-not-aligned ignored-attributes ignored-qualifiers implicit "
    "implicit-fallthrough implicit-function-declaration implicit-int inaccessible-base incompatible-pointer-types "
    "infinite-recursion inherited-variadic-ctor init-list-lifetime init-self inline int-conversion "
    "int-in-bool-context int-to-pointer-cast interference-size invalid-constexpr invalid-imported-macros "
    "invalid-memory-model invalid-offsetof invalid-pch invalid-utf8 jump-misses-init keyword-macro larger-than "
    "leading-whitespace literal-suffix logical-not-parentheses logical-op long-long lto-type-mismatch "
    "main maybe-musttail-local-addr maybe-uninitialized memset-elt-size memset-transposed-args misleading-indentation "
    "mismatched-dealloc mismatched-new-delete mismatched-tags missing-attributes missing-braces missing-declarations "
    "missing-field-initializers missing-format-attribute missing-include-dirs missing-noreturn missing-parameter-name "
    "missing-parameter-type missing-profile missing-prototypes missing-requires missing-template-keyword "
    "missing-variable-declarations multichar multiple-inheritance multiple-parameter-fwd-decl-lists "
    "multistatement-macros musttail-local-addr namespaces narrowing nested-externs no-alloc-size-larger-than "
    "no-alloca-larger-than no-frame-larger-than no-larger-than no-stack-usage no-vla-larger-than noexcept "
    "noexcept-type non-c-typedef-for-linkage non-template-friend non-virtual-dtor nonnull nonnull-compare normalized "
    "nrvo null-dereference odr old-style-cast old-style-declaration old-style-definition openacc-parallelism openmp "
    "openmp-simd overflow overlength-strings overloaded-virtual override-init override-init-side-effects packed "
    "packed-bitfield-compat packed-not-aligned padded parentheses pedantic pessimizing-move placement-new "
    "pmf-conversions pointer-arith pointer-compare pointer-sign pointer-to-int-cast pragma-once-outside-header "
    "pragmas prio-ctor-dtor psabi range-loop-construct redundant-decls redundant-move redundant-tags register reorder "
    "restrict return-local-addr return-mismatch return-type scalar-storage-order self-move sequence-point "
    "sfinae-incomplete shadow shadow-compatible-local shadow-local shift-count-negative shift-count-overflow "
    "shift-negative-value shift-overflow sign-compare sign-conversion sign-promo sized-deallocation "
    "sizeof-array-argument sizeof-array-div sizeof-pointer-div sizeof-pointer-memaccess stack-protector stack-usage "
    "strict-aliasing strict-flex-arrays strict-null-sentinel strict-overflow strict-prototypes string-compare "
    "stringop-overflow stringop-overread stringop-truncation subobject-linkage suggest-attribute "
    "suggest-final-methods suggest-final-types suggest-override switch switch-bool switch-default switch-enum "
    "switch-outside-range switch-unreachable sync-nand synth system-headers tautological-compare template-body "
    "template-id-cdtor template-names-tu-local templates terminate traditional traditional-conversion "
    "trailing-whitespace trampolines trigraphs trivial-auto-var-init tsan type-limits undef unicode uninitialized "
    "unknown-pragmas unreachable-code unsafe-loop-optimizations unsuffixed-float-constants "
    "unterminated-string-initialization unused unused-but-set-parameter unused-but-set-variable unused-const-variable "
    "unused-function unused-label unused-local-typedefs unused-macros unused-result unused-value unused-variable "
    "use-after-free useless-cast varargs variadic-macros vector-operation-performance vexing-parse "
    "virtual-inheritance virtual-move-assign vla vla-larger-than vla-parameter volatile volatile-register-var "
    "write-strings xor-used-as-pow zero-as-null-pointer-constant zero-length-bounds ";

bool is_group(StringView name) {
    return name == "all" || name == "extra" || name == "unused" || name == "perf" || name == "everything";
}
bool in_group(StringView group, int w) {
    u16 g = warn_groups[w];
    bool cxx = diag_state().cxx;
    if (group == "all") return (g & WAll) || (cxx && (g & WAllCxx));
    if (group == "extra") return (g & WExtra) || (!cxx && (g & WExtraC));
    if (group == "unused") return g & WUnused;
    if (group == "perf") return g & WPerf;
    return !(g & (WPerf | WNotEverything));
}
constexpr Pair<StringView, StringView> warn_aliases[] = {
    {"return-stack-address", "return-local-addr"}, {"sizeof-array-argument", "sizeof-pointer"},
    {"sizeof-pointer-div", "sizeof-pointer"}, {"range-loop-construct", "range-loop-copy"},
    {"suggest-override", "missing-override"}, {"inconsistent-missing-override", "missing-override"},
    {"fnptr-cast", "function-pointer-cast"}};
constexpr usize former_names = 1;
constexpr Pair<StringView, StringView> pragma_aliases[] = {
    {"unused-but-set-variable", "unused-variable"}, {"unused-but-set-parameter", "unused-parameter"},
    {"deprecated", "deprecated-declarations"}, {"dangling-reference", "dangling"}, {"dangling-pointer", "dangling"},
    {"unused-member-function", "unused-function"}, {"tautological-compare", "redundant-expr"},
    {"logical-op", "redundant-expr"}, {"reorder-ctor", "reorder"},
    {"delete-non-abstract-non-virtual-dtor", "delete-non-virtual-dtor"}};
StringView warn_alias(StringView name, bool pragma = false) {
    for (auto [a, ftlc] : warn_aliases)
        if (name == a) return ftlc;
    if (pragma)
        for (auto [a, ftlc] : pragma_aliases)
            if (name == a) return ftlc;
    return name;
}
}

static void pragma_warns(StringView name, Vec<u8>& out) {
    name = warn_alias(name, true);
    bool group = is_group(name);
    for (int i = 0; i < warn_count; ++i)
        if (group ? in_group(name, i) : name == warn_names[i]) out.push_back(u8(i));
    if (name == "format=" || name == "format=1" || name == "format=2") out.push_back(u8(Warn::Format));
}

namespace {
void pragma_ops(SrcLoc at, StringView text) {
    DiagState& d = diag_state();
    auto word = [&](StringView w) {
        while (!text.empty() && text[0] == ' ') text.remove_prefix(1);
        if (!text.starts_with(w) || (text.size() > w.size() && text[w.size()] != ' ' && text[w.size()] != '"'))
            return false;
        text.remove_prefix(w.size());
        return true;
    };
    if (!word("GCC") && !word("clang")) return;
    if (!word("diagnostic")) return;
    if (word("push")) return d.pragmas.push_back({at, PragmaPush, PragmaNone, 0});
    if (word("pop")) return d.pragmas.push_back({at, PragmaPop, PragmaNone, 0});
    u8 level = word("ignored") ? PragmaIgnored
        : word("warning")      ? PragmaWarning
        : word("error")        ? PragmaError
                               : PragmaNone;
    usize q = text.find('"');
    if (!level || q == StringView::npos) return;
    StringView name = text.substr(q + 1);
    name = name.substr(0, name.find('"'));
    if (name.starts_with("-Werror=")) name.remove_prefix(8), level = PragmaError;
    else if (name.starts_with("-W")) name.remove_prefix(2);
    else return;
    Vec<u8> ws;
    pragma_warns(name, ws);
    for (u8 w : ws) {
        d.pragmas.push_back({at, PragmaSet, level, w});
        if (level > PragmaIgnored) d.pragma_enables[w] = true;
    }
    if (ws.empty()) {
        usize k = 0;
        while (k < d.pragma_names.size() && d.pragma_names[k] != name) ++k;
        if (k == d.pragma_names.size()) d.pragma_names.push_back(String(name));
        d.pragmas.push_back({at, PragmaSet, level, u16(warn_count + k)});
    }
}
}
void diag_pragma(SrcLoc at, StringView text, u32 rank) {
    DiagState& d = diag_state();
    usize n = d.pragmas.size();
    pragma_ops(at, text);
    for (usize k = n; k < d.pragmas.size(); ++k) d.pragmas[k].rank = rank;
}

void diag_set_unit_lines(const Vec<u32>* firsts) { diag_state().unit_lines = firsts; }
u64 diag_read_order(u32 line, u32 rank) {
    const Vec<Pair<u32, u32>>* o = diag_state().line_order;
    if (!o || o->empty()) return line;
    auto it = std::upper_bound(o->begin(), o->end(), line, [](u32 l, const Pair<u32, u32>& p) { return l < p.first; });
    if (rank == ~u32{0}) rank = it == o->begin() ? 0 : it[-1].second;
    return u64{rank} << 32 | line;
}
namespace {
u8 pragma_level(usize key, SrcLoc loc) {
    DiagState& d = diag_state();
    if (d.pragmas.empty() || loc.line == 0) return PragmaNone;
    u64 at = diag_read_order(loc.line);
    Vec<u8> stack;
    u8 cur = PragmaNone;
    int inner = -1;
    u32 unit = 0;
    if (d.unit_lines)
        for (u32 first : *d.unit_lines)
            if (first <= loc.line) unit = first;
    for (const DiagState::PragmaOp& p : d.pragmas) {
        if (p.at.line < unit) continue;
        if (u64 o = diag_read_order(p.at.line, p.rank); o > at || (o == at && p.at.col > loc.col)) continue;
        bool here = p.at.line == loc.line && p.at.col == loc.col;
        if (p.op == PragmaPush) stack.push_back(cur);
        else if (p.op == PragmaPop) {
            if (here && inner < 0) inner = cur;
            if (!stack.empty()) cur = stack.back(), stack.pop_back();
            else cur = PragmaNone;
        } else if (p.w == key) {
            cur = p.level;
        }
    }
    return u8(inner >= 0 ? inner : cur);
}
u8 pragma_level(Warn w, SrcLoc loc) { return pragma_level(usize(w), loc); }
u8 pragma_level(const char* flag, SrcLoc loc) {
    DiagState& d = diag_state();
    if (d.pragmas.empty() || !flag) return PragmaNone;
    for (int i = 0; i < warn_count; ++i)
        if (std::strcmp(flag, warn_name(i)) == 0) return pragma_level(usize(i), loc);
    for (usize k = 0; k < d.pragma_names.size(); ++k)
        if (d.pragma_names[k] == flag) return pragma_level(warn_count + k, loc);
    return PragmaNone;
}
}
bool diag_pragma_ignores(Warn w, SrcLoc loc) { return pragma_level(w, loc) == PragmaIgnored; }
bool diag_pragma_errors(Warn w, SrcLoc loc) { return pragma_level(w, loc) == PragmaError; }
static void set_on(int i, bool on) { diag_state().enabled[i] = diag_state().asked[i] = on; }
static usize leveled(StringView n) {
    static constexpr StringView names = " abi= aligned-new= alloca-larger-than= alloc-size-larger-than= array-bounds= "
        "array-parameter= attribute-alias= bidi-chars= cast-align= catch-value= dangling-pointer= format= "
        "format-overflow= format-truncation= frame-larger-than= hidden-declarations= implicit-fallthrough= "
        "larger-than= leading-whitespace= normalized= overloaded-virtual= placement-new= sfinae-incomplete= shadow= "
        "shift-overflow= stack-usage= strict-aliasing= strict-overflow= stringop-overflow= suggest-attribute= "
        "trailing-whitespace= uninit-variable-checking= unused-but-set-parameter= unused-but-set-variable= "
        "unused-const-variable= use-after-free= vla-larger-than= ";
    usize eq = n.find('=');
    if (eq == StringView::npos || names.find(" " + String(n.substr(0, eq + 1)) + " ") == StringView::npos) return 0;
    return eq;
}
bool diag_set_warning(const char* name, bool on) {
    DiagState& d = diag_state();
    name = warn_alias(name).data();
    if (is_group(name)) {
        d.groups.push_back({String(name), on});
        if (std::strcmp(name, "perf") != 0) return true;
    }
    bool found = false;
    for (int i = 0; i < warn_count; ++i)
        if (std::strcmp(name, warn_name(i)) == 0) d.explicit_set[i] = true, set_on(i, on), found = true;
    if (std::strcmp(name, "format=2") == 0) {
        for (Warn w : {Warn::Format, Warn::FormatSecurity})
            d.explicit_set[int(w)] = true, set_on(int(w), on);
        return true;
    }
    if (usize eq = leveled(name); !found && eq)
        return diag_set_warning(String(name, eq).c_str(), on && std::strcmp(name + eq, "=0") != 0);
    return found;
}
void diag_resolve_warning_groups(bool cxx) {
    DiagState& d = diag_state();
    d.cxx = cxx;
    for (const auto& [group, on] : d.groups)
        for (int i = 0; i < warn_count; ++i)
            if (!d.explicit_set[i] && in_group(group, i)) {
                set_on(i, on);
                if (warn_groups[i] & WAllKeepsDefaultForm && group == "all") d.asked[i] = false;
            }
}

void diag_set_werror(bool on) { diag_state().werror = on; }
#if FTLC_CUDA
static int cxx_std_year = 0;
#else
static int cxx_std_year = 2023;
#endif
void diag_set_cxx_std(int year) { cxx_std_year = year; }
#if FTLC_CUDA
int diag_cxx_std() { return cxx_std_year ? cxx_std_year : 2023; }
bool diag_cxx_std_given() { return cxx_std_year != 0; }
#else
int diag_cxx_std() { return cxx_std_year; }
#endif
static bool known_warning(StringView n) {
    bool known = is_group(n);
    for (int i = 0; i < warn_count; ++i) known |= n == warn_names[i];
    if (!known && n.starts_with("plugin-")) known = true;
    if (!known && !n.empty() && n.find(' ') == StringView::npos)
        known = StringView(gcc_warning_names).find(" " + String(n) + " ") != StringView::npos;
    return known;
}
bool diag_warning_known(const char* name) {
    StringView n(name);
    if (usize eq = leveled(n)) n = n.substr(0, eq);
    return n == "format=2" || known_warning(warn_alias(n));
}
String diag_warning_suggestion(const char* name) {
    StringView n(name);
    Suggester s(n.data(), n.size());
    for (int i = 0; i < warn_count; ++i) s.consider(warn_names[i].data(), warn_names[i].size());
    for (usize i = 0; i + former_names < std::size(warn_aliases); ++i)
        s.consider(warn_aliases[i].first.data(), warn_aliases[i].first.size());
    return s.unique() ? String(s.best()) : String();
}
bool diag_set_werror(const char* name, bool on) {
    DiagState& d = diag_state();
    StringView n(name);
    bool format2 = n == "format=2";
    if (usize eq = leveled(n)) n = n.substr(0, eq);
    n = warn_alias(n);
    if (!known_warning(n)) return false;
    if (on || !is_group(n)) d.werror_names.push_back({String(n), on});
    if (format2) d.werror_names.push_back({String("format-security"), on});
    if (on) diag_set_warning(name, true);
    return true;
}
int warn_permerror(Warn w) {
    const DiagState& d = diag_state();
    if (!d.enabled[int(w)]) return 0;
    for (usize k = d.werror_names.size(); k-- > 0;)
        if (d.werror_names[k].first == warn_name(int(w))) return d.werror_names[k].second ? 2 : 1;
    return 2;
}
static bool warning_is_error(const char* flag) {
    DiagState& d = diag_state();
    auto covers = [&](StringView entry) {
        if (entry == flag) return true;
        if (!is_group(entry)) return false;
        for (int i = 0; i < warn_count; ++i)
            if (std::strcmp(flag, warn_name(i)) == 0 && in_group(entry, i)) return true;
        return false;
    };
    if (flag)
        for (usize k = d.werror_names.size(); k-- > 0;)
            if (covers(d.werror_names[k].first)) return d.werror_names[k].second;
    return d.werror;
}
void diag_set_no_warnings(bool on) { diag_state().warn_none = on; }
bool diag_no_warnings() { return diag_state().warn_none; }

}
