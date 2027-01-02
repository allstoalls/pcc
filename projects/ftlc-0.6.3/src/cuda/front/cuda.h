// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include <algorithm>
#include <span>

#include "front/ast.h"
#include "front/lexer.h"
#include "cuda/cuda.h"
#include "plugin/plugin.h"
#include "support/diag.h"

namespace Ftl::Cuda {

bool rewrite_tokens(LexResult& lx, usize from);

inline constexpr i64 open_stub_id = 0x7f7a55;

enum Side : u8 { HostSide = 1, DeviceSide = 2, KernelSide = 4 };
struct Declared {
    UnorderedMap<u64, u8> functions;
    UnorderedMap<u64, Space> variables;
    UnorderedMap<u64, Vec<Pair<u32, u8>>> macro_functions;
    UnorderedMap<u64, Vec<Pair<u32, Space>>> macro_variables;
};
extern Declared declared;
struct ClosureSide {
    u8 side = 0;
    bool written_return = false;
};
extern UnorderedMap<const StructDef*, ClosureSide> closure_sides;
extern UnorderedMap<const Func*, Vec<TArg>> instance_args;
extern UnorderedMap<const Func*, Vec<StructDef*>> closures;
extern UnorderedMap<const TemplateDef*, Type*> patterns;
extern UnorderedMap<const Func*, String> kernel_symbols;
extern UnorderedMap<const Func*, u32> kernel_units;
extern UnorderedMap<const Var*, String> variable_symbols;
extern UnorderedMap<const void*, u32> own_units;
extern UnorderedSet<const Var*> file_variables;
bool in_toolkit_header(SrcLoc loc, StringView name);
extern UnorderedSet<const Var*> host_statics;
inline u64 place(SrcLoc l) { return u64{l.line} << 32 | l.col; }
[[nodiscard]] const u8* function_at(SrcLoc l, StringView name);
[[nodiscard]] const Space* variable_at(SrcLoc l, StringView name);
[[nodiscard]] u8 side_of(const Func* f);
[[nodiscard]] bool runs_on_device(const Func* f);
[[nodiscard]] bool replaced_function(StringView name);
[[nodiscard]] bool trapping_function(StringView name);
[[nodiscard]] i32 reflected(StringView option);
[[nodiscard]] Space space_of(const Var* v);
[[nodiscard]] inline bool placed_later(const Var* v) { return on() && !device() && space_of(v) == Space::Managed; }
[[nodiscard]] inline bool is_kernel(const Func* f) { return !f->runtime && f->body && (side_of(f) & KernelSide); }
[[nodiscard]] inline bool launches_for_host(const Func* function) {
    return device() && !function->runtime && !function->implicit && function->constexpr_kind < 2
        && !(side_of(function) & (DeviceSide | KernelSide));
}
[[nodiscard]] inline bool absent_on_host(const Func* f) {
    return on() && !device() && !f->runtime && f->constexpr_kind < 2 && side_of(f) == DeviceSide;
}
[[nodiscard]] inline bool arguments_first(std::span<Expr* const> args) {
    const auto varies = [](const Expr* a) {
        while (a->kind == ExprKind::Cast) a = a->a;
        return a->kind != ExprKind::Int && a->kind != ExprKind::Float;
    };
    return device() && args.size() >= 2 && diag_cxx_std() >= 2017 && std::ranges::count_if(args, varies) >= 2;
}
[[nodiscard]] String variable_name(StringView n);
[[nodiscard]] String kernel_name(const Func* f, StringView params);

inline u32 file_key(StringView path) { return static_cast<u32>(fnv1a(path)); }
inline String kernel_of_file(StringView name, u32 key) { return std::format("{}$f{:08x}", name, key); }
struct HostSymbol {
    i64 id;
    const Var* var;
    String name;
    u32 kind;
    u64 size;
};
extern Vec<HostSymbol> host_symbols;
[[nodiscard]] String symbol_name(StringView n);
bool needed_elsewhere(const Func* f);
struct LinkWarnings {
    const bool lift = on() && Plugin::link_warnings && diag_no_warnings();
    LinkWarnings() {
        if (lift) diag_set_no_warnings(false);
        if (on()) diag_set_late(true);
    }
    ~LinkWarnings() {
        if (on()) diag_set_late(false);
        if (lift) diag_set_no_warnings(true);
    }
};
inline bool ignored_vector_type(SrcLoc loc) {
    if (on()) warning(Warn::IgnoredAttribute, loc, "attribute 'ext_vector_type' ignored: the type stays a scalar");
    return on();
}

}
