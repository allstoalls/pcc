// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "cuda/front/cuda.h"

namespace Ftl::Cuda {

Declared declared;
UnorderedMap<const StructDef*, ClosureSide> closure_sides;
UnorderedMap<const Func*, Vec<TArg>> instance_args;
UnorderedMap<const Func*, Vec<StructDef*>> closures;
UnorderedMap<const TemplateDef*, Type*> patterns;
UnorderedMap<const Func*, String> kernel_symbols;
UnorderedMap<const Func*, u32> kernel_units;
UnorderedMap<const Var*, String> variable_symbols;
UnorderedMap<const void*, u32> own_units;
UnorderedSet<const Var*> file_variables;
UnorderedSet<const Var*> host_statics;
Vec<HostSymbol> host_symbols;

bool rewrite_tokens(LexResult&, usize) { return true; }
const u8* function_at(SrcLoc, StringView) { return nullptr; }
const Space* variable_at(SrcLoc, StringView) { return nullptr; }
u8 side_of(const Func*) { return 0; }
bool runs_on_device(const Func*) { return false; }
Space space_of(const Var*) { return Space::None; }
bool in_toolkit_header(SrcLoc, StringView) { return false; }

}

const Ftl::Own::File* Ftl::Own::cuda_file(StringView) { return nullptr; }
const Ftl::Cuda::EmbeddedFile* Ftl::Cuda::embedded_files(usize* n) { return *n = 0, nullptr; }
const Ftl::Cuda::HeaderPieces& Ftl::Cuda::header_pieces() {
    static constexpr HeaderPieces none{};
    return none;
}

namespace Ftl {

bool Parser::host_file(u32) const { return false; }
bool Parser::in_cuda_library(u32) const { return false; }
bool Parser::device_code_differs(usize, usize, u32) const { return false; }
bool Parser::of_cuda_header(usize) const { return false; }
bool Parser::in_cuda_header() { return false; }
Expr* Parser::device_callable(SrcLoc loc) { return int_lit(0, bool_type, loc); }
Func* Parser::member_function(const TArg&) { return nullptr; }
void Parser::member_key_to(const Func*, String&) {}
void Parser::template_key_to(const TemplateDef* t, String& k) {
    k += "tt:", k += interner().name(t->name), append_key_id(k, t);
}
StringView Parser::cuda_name(const Var* v) { return interner().name(v->name); }

}
