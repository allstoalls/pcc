// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Ast {
SymbolMap* Symbol::members() {
    if (UNLIKELY(is_lazy()) && !building && (flags_ & (SymbolFlagsInterface | SymbolFlagsClass))) build(this);
    if (!data->extra) return nullptr;
    return data->extra->members;
}

SymbolMap* Symbol::exports() {
    if (UNLIKELY(is_lazy()) && !building && (flags_ & SymbolFlagsClass)) build(this);
    if (!data->extra) return nullptr;
    return data->extra->exports;
}

void Symbol::set_members(SymbolMap* value, SymbolExtraArena* arena) {
    if (value || data->extra) ensure_extra(arena)->members = value;
}

void Symbol::set_exports(SymbolMap* value, SymbolExtraArena* arena) {
    if (value || data->extra) ensure_extra(arena)->exports = value;
}

SymbolMap* new_symbol_table() { return new_symbol_table_with_capacity(0); }

SymbolMap* new_symbol_table_with_capacity(int capacity) {
    auto m = create<SymbolMap>();
    if (capacity > 0) m->reserve(capacity);
    if (capacity > SymbolMap::linear_max) m->build_index(capacity);
    return m;
}

SymbolMap* symbol_table_of(Str name, Symbol* symbol) {
    auto m = new_symbol_table_with_capacity(1);
    m->set(name, symbol);
    return m;
}

}
