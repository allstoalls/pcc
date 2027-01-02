// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include <setjmp.h>

#include "support/containers.h"
#include "support/format.h"

namespace Ftl {

struct SrcLoc;

enum class ColorMode : u8 { Auto, Always, Never };
void diag_set_color(ColorMode m);
[[nodiscard]] bool diag_color();
void diag_set_source(const char* text, usize len);
void diag_set_error_limit(int n);
[[nodiscard]] bool diag_source_has(const char* text);
bool diag_source_line(u32 line, StringView* out);
[[nodiscard]] String diag_source_between(SrcLoc from, SrcLoc to);
void diag_count_proven_safe();
[[nodiscard]] bool diag_line_in_header(u32 line);
[[nodiscard]] bool diag_line_in_system_header(u32 line);
void diag_set_system_dirs(Vec<String> dirs);
void diag_set_quiet_files(Vec<String> files);
void diag_set_late(bool on);
[[nodiscard]] u32 diag_source_find_word(u32 line, StringView word);
bool diag_line_file(u32 line, const char** file, u32* file_line, bool presumed = false);
[[nodiscard]] bool diag_source_line_has(u32 line, const char* text);
[[nodiscard]] bool diag_source_ends_with_at(u32 line, u32 col, const char* text);
[[nodiscard]] bool diag_source_between_has(u32 line1, u32 col1, u32 line2, u32 col2, const char* text);
[[nodiscard]] bool diag_source_attr_before(u32 line, u32 col, const char* text);

enum WarnGroups : u16 {
    WDefault = 1, WAll = 2, WAllCxx = 4, WExtra = 8, WExtraC = 16, WUnused = 32, WPerf = 64, WNotEverything = 128,
    WAllKeepsDefaultForm = 256
};
#if FTLC_CUDA
#define FTL_WARNINGS_CUDA_VARIABLE(X) X(HostVariable, "host-variable", WDefault)
#define FTL_WARNINGS_CUDA_ATTRIBUTE(X) X(IgnoredAttribute, "attributes", WDefault | WAll)
#else
#define FTL_WARNINGS_CUDA_VARIABLE(X)
#define FTL_WARNINGS_CUDA_ATTRIBUTE(X)
#endif
#define FTL_WARNINGS(X) \
    X(UnusedVariable, "unused-variable", WDefault | WAll | WUnused) \
    X(UnusedParameter, "unused-parameter", WExtra | WUnused) \
    X(ReturnType, "return-type", WDefault | WAll) \
    X(Parentheses, "parentheses", WDefault | WAll) \
    X(UnusedResult, "unused-result", WDefault | WAll) \
    X(Deprecated, "deprecated-declarations", WDefault) \
    X(AsmFnPtr, "asm-function-pointer", WDefault) \
    X(Odr, "odr", WDefault) \
    FTL_WARNINGS_CUDA_VARIABLE(X) \
    X(ReturnLocalAddr, "return-local-addr", WDefault | WAll) \
    X(Dangling, "dangling", WDefault | WAll) \
    X(IteratorInvalidation, "iterator-invalidation", WDefault | WAll) \
    X(UseAfterMove, "use-after-move", WDefault | WAll) \
    X(UncheckedResult, "unused-result", WAll) \
    X(ResourceCopy, "resource-copy", WDefault | WAll) \
    X(DeleteNonVirtualDtor, "delete-non-virtual-dtor", WDefault | WAll) \
    X(SignCompare, "sign-compare", WAllCxx | WExtraC) \
    X(UnreachableCode, "unreachable-code", WAll) \
    X(UnusedFunction, "unused-function", WAll | WUnused) \
    X(UnusedPrivateField, "unused-private-field", WAll | WUnused) \
    X(Perf, "perf", WPerf) \
    X(Include, "include", WNotEverything) \
    X(Padding, "padding", WAll) \
    X(Attributes, "attributes", WAll) \
    FTL_WARNINGS_CUDA_ATTRIBUTE(X) \
    X(EnumCompare, "enum-compare", WDefault | WAll) \
    X(Format, "format", WDefault | WAll) \
    X(Switch, "switch", WDefault | WAll) \
    X(SwitchEnum, "switch-enum", 0) \
    X(UnusedRaii, "unused-raii", WDefault | WAll) \
    X(TypeLimits, "type-limits", WDefault | WAll) \
    X(IntDivision, "int-division", WDefault | WAll) \
    X(SizeofPointer, "sizeof-pointer", WDefault | WAll) \
    X(Reorder, "reorder", WDefault | WAll) \
    X(InfiniteRecursion, "infinite-recursion", WDefault | WAll) \
    X(Uninitialized, "uninitialized", WDefault | WAll) \
    X(JoinableThread, "joinable-thread", WDefault | WAll) \
    X(SelfAssign, "self-assign", WDefault | WAll) \
    X(DuplicatedCond, "duplicated-cond", WDefault | WAll) \
    X(StaticAssertUnchecked, "static-assert-unchecked", WDefault | WAll) \
    X(DuplicatedBranches, "duplicated-branches", WAll) \
    X(RedundantExpr, "redundant-expr", WAll) \
    X(CatchValue, "catch-value", WDefault | WAll | WAllKeepsDefaultForm) \
    X(MissingOverride, "missing-override", WAllCxx) \
    X(VirtualInCtor, "virtual-in-ctor", WDefault | WAll) \
    X(BadComparator, "bad-comparator", WDefault | WAll) \
    X(NoexceptMove, "noexcept-move", WAllCxx) \
    X(RangeLoopCopy, "range-loop-copy", WAllCxx) \
    X(DoubleLookup, "double-lookup", WPerf) \
    X(StringConcatLoop, "string-concat-loop", WPerf) \
    X(PointlessMove, "pointless-move", WPerf) \
    X(TrivialDtor, "trivial-dtor", WPerf) \
    X(ImplicitFallthrough, "implicit-fallthrough", WAll) \
    X(ArrayBounds, "array-bounds", WDefault | WAll) \
    X(ContainerSizeEmpty, "container-size-empty", WAllCxx) \
    X(UseContains, "use-contains", WAllCxx) \
    X(UnusedField, "unused-field", WAll) \
    X(Cpp, "cpp", WDefault | WAll) \
    X(TemplateString, "template-string", WDefault | WAll) \
    X(DeprecatedEnumEnum, "deprecated-enum-enum-conversion", WDefault | WAll) \
    X(DeprecatedEnumFloat, "deprecated-enum-float-conversion", WDefault | WAll) \
    X(ArrayCompare, "array-compare", WDefault | WAll) \
    X(ShiftCountOverflow, "shift-count-overflow", WDefault | WAll) \
    X(ShiftCountNegative, "shift-count-negative", WDefault | WAll) \
    X(FormatSecurity, "format-security", 0) \
    X(WriteStrings, "write-strings", WDefault | WAll) \
    X(FunctionPointerCast, "function-pointer-cast", WDefault | WAll) \
    X(Narrowing, "narrowing", WDefault | WAll) \
    X(DiscardedQualifiers, "discarded-qualifiers", WDefault | WAll) \
    X(PackedBitfieldLayout, "packed-bitfield-layout", WDefault) \
    X(InvalidNumberLiteral, "invalid-number-literal", WDefault) \
    X(InvalidPaste, "invalid-paste", WDefault) \
    X(ReadOnlyAssignment, "read-only-assignment", WDefault) \
    X(RvalueRefToLvalue, "rvalue-reference-to-lvalue", WDefault) \
    X(ReorderInitList, "reorder-init-list", WDefault) \
    X(ConstexprOffEnd, "constexpr-off-end", WDefault) \
    X(IncompleteParameter, "incomplete-parameter", WDefault) \
    X(RangeForListDecay, "range-for-list-decay", WDefault) \
    X(IntegerComplex, "integer-complex", WDefault) \
    X(Musttail, "musttail", WDefault) \
    X(IncompatiblePointerTypes, "incompatible-pointer-types", WDefault | WAll)
enum class Warn : u8 {
#define FTL_WARN_ID(id, name, groups) id,
    FTL_WARNINGS(FTL_WARN_ID)
#undef FTL_WARN_ID
    Count
};
[[nodiscard]] bool warn_on(Warn w);
[[nodiscard]] bool warn_requested(Warn w);
[[nodiscard]] bool warn_explicit(Warn w);
#if FTLC_CUDA
[[nodiscard]] bool warn_refused(Warn w);
#endif
[[nodiscard]] int warn_permerror(Warn w);
bool diag_set_warning(const char* name, bool on);
[[nodiscard]] bool diag_warning_known(const char* name);
[[nodiscard]] String diag_warning_suggestion(const char* name);
void diag_resolve_warning_groups(bool cxx);
void diag_set_werror(bool on);
void diag_set_cxx_std(int year);
[[nodiscard]] int diag_cxx_std();
#if FTLC_CUDA
[[nodiscard]] bool diag_cxx_std_given();
#endif
[[nodiscard]] StringView diag_source_all();
void diag_pragma(SrcLoc at, StringView text, u32 rank = ~u32{0});
bool diag_pragma_ignores(Warn w, SrcLoc loc);
bool diag_pragma_errors(Warn w, SrcLoc loc);
void diag_set_unit_lines(const Vec<u32>* firsts);
#if !FTLC_CUDA
#endif
bool diag_set_werror(const char* name, bool on);
void diag_set_no_warnings(bool on);
void diag_set_all_warnings(bool on);
void diag_drain_held();
[[nodiscard]] bool diag_no_warnings();
extern bool diag_all_candidates, diag_lib_frames;

#define FTL_DIAG_FORMATTED(name, P, A)                                                                       \
    void name(FTL_DIAG_UNPAREN P const char* fmt);                                                           \
    void name##_printf(FTL_DIAG_UNPAREN P const char* fmt, ...);                                             \
    void name##_fmt(FTL_DIAG_UNPAREN P const char* fmt, InitList<FmtArg> args);                              \
    template <class T, class... Ts>                                                                          \
    void name(FTL_DIAG_UNPAREN P FmtFor<T, Ts...> fmt, const T& a, const Ts&... as) {                        \
        if constexpr (fmt_c_passable<T, Ts...>)                                                              \
            if (fmt.is_printf) return name##_printf(FTL_DIAG_UNPAREN A fmt.text, a, as...);                  \
        name##_fmt(FTL_DIAG_UNPAREN A fmt.text, {FmtArg(a), FmtArg(as)...});                                 \
    }
#define FTL_DIAG_UNPAREN(...) __VA_ARGS__
[[nodiscard]] bool diag_quiet();
FTL_DIAG_FORMATTED(diag_label, (), ())
FTL_DIAG_FORMATTED(diag_help, (), ())
FTL_DIAG_FORMATTED(diag_note, (), ())
void diag_help_after_notes();
void diag_add_expansion(SrcLoc begin, SrcLoc end, const char* what, const char* plugin, SrcLoc trigger = {});
bool diag_in_expansion(SrcLoc loc);
FTL_DIAG_FORMATTED(diag_note_at, (SrcLoc loc,), (loc,))
void diag_span(SrcLoc at, u32 len);
void diag_insert_after(SrcLoc token_loc);
FTL_DIAG_FORMATTED(diag_secondary, (SrcLoc at, u32 len,), (at, len,))
void diag_type_diff(const char* a, const char* b);

void diag_fix_replace(SrcLoc at, u32 len, const char* text);
void diag_fix_replace_span(const char* text);
void diag_fix_insert_after(SrcLoc token_loc, const char* text);
void diag_fix_remove(SrcLoc at, u32 len);
void diag_fix_include(const char* header);
void diag_fix_suggest_only();
void diag_fix_no_preview();
void diag_fix_set_macro_starts(const Vec<SrcLoc>* starts);
[[nodiscard]] bool diag_source_at(SrcLoc at, StringView text);
enum class FixMode : u8 { Off, Apply, DryRun };
void diag_fix_set_mode(FixMode mode, const Vec<const char*>& inputs);
FixMode diag_fix_mode();
void diag_fix_finish();
[[nodiscard]] String diag_where(SrcLoc loc);
void diag_span_to(SrcLoc from, SrcLoc last);
[[nodiscard]] u32 diag_span_len(SrcLoc from, SrcLoc last);
[[nodiscard]] String diag_source_text(SrcLoc from, SrcLoc last);

enum class DiagKind : u8 {
    Generic,
    NoMatchingCall,
    NoSuchMember,
    InvalidOperands,
    FailedConversion,
    UnsatisfiedConstraint,
    DeletedFunction,
    StaticAssertFailure,
    IncompleteType,
};
enum class DiagSeverity : u8 { Error, Warning, Note };
struct DiagEntity {
    enum Kind : u8 { Type, Func, Var, Candidate, Name, Entry, Source } kind;
    const void* handle;
};
struct DiagEntityInfo {
    String shown;
    String name;
    SrcLoc decl{};
    bool library = false;
};
struct DiagNote {
    enum Kind : u8 {
        Plain,
        TypeDiff,
        Instantiation,
        LoadedHere,
        PluginExpansion,
        InsideLibrary,
        Listing,
        Labeled,
    } kind = Plain;
    u32 len = 0;
    SrcLoc at{};
    String text, text2;
    DiagNote() = default;
    DiagNote(Kind k, SrcLoc a, String t, String t2, u32 n = 0)
        : kind(k), len(n), at(a), text(std::move(t)), text2(std::move(t2)) {}
};
struct DiagSpan {
    SrcLoc at;
    u32 len;
    String label;
};
struct DiagFixEdit {
    enum Kind : u8 { At, Token, AfterToken, Span, Include } kind = At;
    SrcLoc at{};
    u32 len = 0;
    String text;
};
struct Diagnostic {
    SrcLoc loc{};
    const char* flag = nullptr;
    String message;
    Vec<DiagEntity> entities;
    Vec<Pair<u32, SrcLoc>> entity_at;
    String label;
    String help;
    usize help_at = 0;
    Vec<DiagNote> notes;
    Vec<DiagSpan> secondaries;
    Vec<DiagFixEdit> fix;
    SrcLoc span_at{};
    u32 span_len = 0;
    int warn = -1;
    bool has_span = false, insert_after = false, fix_suggest_only = false, fix_no_preview = false;
    bool snippet = false, in_library = false;
    DiagKind kind = DiagKind::Generic;
    DiagSeverity severity = DiagSeverity::Error;
    const char* explained_by = nullptr;
};
void diag_kind(DiagKind k, InitList<DiagEntity> entities = {});
void diag_entity(DiagEntity::Kind k, const void* handle, SrcLoc at = {});
void diag_entity_name(StringView name, SrcLoc at = {});
template <class T>
void diag_candidates(const Vec<T*>& cands) {
    if (!diag_quiet())
        for (T* c : cands) diag_entity(DiagEntity::Candidate, c);
}
FTL_DIAG_FORMATTED(diag_note_kind, (DiagNote::Kind k, SrcLoc at,), (k, at,))
void diag_note_line(DiagNote::Kind k, SrcLoc at, String shown, String full);
void diag_note_plugin_expansion(SrcLoc trigger, const char* hook, const char* plugin);
using DiagExplainer = void (*)(Diagnostic& d);
void diag_add_explainer(DiagExplainer fn);
enum class DiagFormat : u8 { Text, Json };
void diag_set_format(DiagFormat f);
void diag_driver_message(bool error, StringView text);
bool diag_json();

[[noreturn]] void bail();
void diag_report(Diagnostic g);
extern thread_local Vec<Diagnostic>* trial_reports;
FTL_DIAG_FORMATTED(error, (SrcLoc loc,), (loc,))
FTL_DIAG_FORMATTED(warning, (Warn w, SrcLoc loc,), (w, loc,))
[[nodiscard]] int diag_errors();
[[nodiscard]] int diag_hard_errors();
[[nodiscard]] int diag_error_events();
[[nodiscard]] int diag_warnings();
[[nodiscard]] bool diag_error_limit_reached();
[[noreturn]] void diag_finish();
void diag_set_line_text(u32 line, const String& text);
void diag_set_line_alias(const Vec<Pair<u32, u32>>* alias);
u32 diag_text_line(u32 line);
void diag_set_end_lines(const Vec<u32>* lines);
void diag_set_line_order(const Vec<Pair<u32, u32>>* order);
u64 diag_read_order(u32 line, u32 rank = ~u32{0});
u32 diag_foreign_line(const String& file, u32 file_line, const String& text);
u32 diag_foreign_file(const String& file, const Vec<String>& texts);
inline constexpr u32 diag_foreign_base = 0xF0000000u;
void diag_report_line(const char* text);
void diag_capture(String* copy);
void diag_captured(StringView text);
void diag_summary();

extern thread_local jmp_buf* recover_jmp;
struct DiagContext {
    void* self = nullptr;
    bool (*user_code)(void*) = nullptr;
    int (*cascade)(void*, const char* msg) = nullptr;
    StringView (*instantiation)(void*) = nullptr;
    bool (*user_loc)(void*, SrcLoc* out) = nullptr;
    bool (*fallback_loc)(void*, SrcLoc* out) = nullptr;
    bool (*backtrace)(void*, bool in_library, const char* msg) = nullptr;
    bool (*describe)(void*, const DiagEntity& e, SrcLoc at, DiagEntityInfo* out) = nullptr;
};
extern DiagContext diag_ctx;

struct Suggester {
    explicit Suggester(const char* name, usize len);
    void consider(const char* cand, usize len, int bias = 0);
    bool found() const { return !best_.empty(); }
    const char* best() const { return best_.c_str(); }
    int best_len() const { return int(best_.size()); }
    [[nodiscard]] bool unique() const { return found() && !tie_; }
    [[nodiscard]] bool typo_only() const;

   private:
    const char* name_;
    usize len_;
    String best_;
    int best_score_;
    bool tie_ = false;
};
void diag_fix_typo(const Suggester& sg);

}
