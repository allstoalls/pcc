// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Ast {
INLINE int Symbol::count() {
    return std::atomic_ref(data->declaration_count).load(std::memory_order_acquire);
}

INLINE Slice<Node*> Symbol::declarations() {
    int n = count();
    if (LIKELY(n == 1)) return {&data->single, 1, 1};
    return n >= 0 ? Slice<Node*>(static_cast<P<Node>*>(reinterpret_cast<P<P<Node>, 2>&>(data->single)), n, n)
                  : other_declarations();
}

INLINE Node* Symbol::first_declaration() { return LIKELY(count() == 1) ? data->single.get() : first_of_others(); }

Node* Symbol::first_of_others() {
    int n = count();
    if (n < 0 && n > INT_MIN / 2) return declarations()[0];
    n &= INT_MAX;
    return n == 0 ? nullptr : n == 1 ? data->single.get() : reinterpret_cast<P<P<Node>, 2>&>(data->single)[0].get();
}

void Symbol::set_lazy() {
    if (!is_lazy()) data->declaration_count += INT_MIN;
}

void Symbol::set_declarations(Slice<Node*> value) {
    if (value.n == 1) data->single = value.p[0];
    else reinterpret_cast<P<P<Node>, 2>&>(data->single) = value.n ? value.p : nullptr;
    data->declaration_count = value.n;
}

void Symbol::set_declarations_of(Slice<Symbol*> symbols) {
    auto copy = Slices::clone<Slice<Symbol*>>(symbols);
    reinterpret_cast<P<P<Symbol>, 2>&>(data->single) = copy.p;
    data->declaration_count = -copy.n;
}

Slice<Node*> Symbol::other_declarations() {
    int count = this->count();
    if (count >= 0) return declarations();
    if (count < INT_MIN / 2) {
        if (!building) {
            build(this);
            return declarations();
        }
        int n = count - INT_MIN;
        return n == 1 ? Slice<Node*>(&data->single, 1, 1)
                      : Slice<Node*>(static_cast<P<Node>*>(reinterpret_cast<P<P<Node>, 2>&>(data->single)), n, n);
    }
    int n = -count;
    auto symbols = Slice<Symbol*>(static_cast<P<Symbol>*>(reinterpret_cast<P<P<Symbol>, 2>&>(data->single)), n, n);
    UniqueList<Node*, 16> all;
    for (auto s : symbols)
        for (auto d : s->declarations()) all.add(d);
    set_declarations(all.n == 1 ? Slice<Node*>(all) : Slices::clone<Slice<Node*>>(all));
    return declarations();
}

Slice<Node*> Symbol::known_declarations() {
    auto was = building;
    building = true;
    auto all = declarations();
    building = was;
    return all;
}

Node* Symbol::value_declaration() {
    if (UNLIKELY(is_lazy()) && !building) build(this);
    return data->value_declaration;
}

Symbol* Symbol::export_symbol() {
    if (!data->extra) return nullptr;
    return data->extra->export_symbol;
}

SymbolExtra* Symbol::ensure_extra(SymbolExtraArena* arena) {
    if (!data->extra) {
        auto extra = arena->arena.create();
        __atomic_thread_fence(__ATOMIC_RELEASE);
        data->extra = extra;
    }
    return data->extra;
}

void Symbol::set_export_symbol(Symbol* value, SymbolExtraArena* arena) {
    if (value || data->extra) ensure_extra(arena)->export_symbol = value;
}

Symbol* SymbolWithData::initialize() {
    s.data = &d;
    return &s;
}

Symbol* new_symbol() { return create<SymbolWithData>()->initialize(); }

bool Symbol::is_external_module() { return (flags() & SymbolFlagsModule) && is_ambient_module_symbol_name(name()); }

COLD static Symbol* proxy_for(Str key, Symbol* symbol) {
    auto proxy = new_symbol();
    proxy->flags_ = SymbolFlagsNameProxy;
    proxy->set_name(key);
    proxy->data->parent = symbol;
    return proxy;
}

INLINE static Symbol* under_name(Str key, Symbol* symbol) {
    return key == symbol->name() ? symbol : proxy_for(key, symbol);
}

Str symbol_name(Symbol* symbol) {
    if (symbol->value_declaration() && is_private_identifier_class_element_declaration(symbol->value_declaration()))
        return symbol->value_declaration()->name()->text();
    return symbol->name();
}

Str escape_internal_symbol_name(Str name) {
    if (auto [rest, ok] = Strings::cut_prefix(name, internal_symbol_name_prefix); ok) return Str("__") + rest;
    return name;
}

struct SymbolMap {
    u64 filter = 0;
    P<P<Symbol>> symbols;
    P<u16> index;
    int n = 0;
    u8 room = 0, index_room = 0;
    bool wide = false;
    static constexpr int linear_max = 16, index_max = 65534, per_symbol = sizeof(P<Symbol>) + 1;
    static u8 tag(u32 h) { return u8(h >> 24); }
    u8* tags_end() { return reinterpret_cast<u8*>(symbols.get()) + (usize(1) << room); }
    Symbol* raw(int i) { return symbols[i]; }
    u32 slots() { return u32(1) << (index_room - (wide ? 2 : 1)); }
    int indexed(u32 slot) { return wide ? int(reinterpret_cast<u32*>(index.get())[slot]) : index[slot]; }
    static u32 place(u32 h) { return h >> 7 & 63; }
    static u64 bit(u32 h) { return u64(1) << place(h); }
    bool may_have(Str hashed) { return (filter & bit(hashed.h)) != 0; }
    INLINE static int find(SymbolMap* m, Str key) {
        if (!m) return -1;
        key = key.hashed();
        return m->filter & bit(key.h) ? m->search(key) : -1;
    }
    static int len(SymbolMap* m) { return m ? m->n : 0; }
    void set(Str key, Symbol* symbol) { set_or_add(key, symbol, true); }
    bool add_if_absent(Str key, Symbol* symbol) { return set_or_add(key, symbol, false); }
    template <bool with_names> struct Range {
        SymbolMap* m;
        int i, n;
        Range begin() const { return *this; }
        Range end() const { return {m, n, n}; }
        bool operator!=(const Range& o) const { return i != o.i; }
        void operator++() { i++; }
        auto operator*() const {
            if constexpr (with_names) return Tup2<Str, Symbol*>{m->key_at(i), m->symbol_at(i)};
            else return m->symbol_at(i);
        }
    };
    static Range<true> all(SymbolMap* m) { return {m, 0, m ? m->n : 0}; }
    static Range<false> values(SymbolMap* m) { return {m, 0, m ? m->n : 0}; }
    static Iter::Seq<Symbol*> seq(SymbolMap* m) {
        return own([=](Func<bool(Symbol*)> yield) {
            for (auto symbol : values(m))
                if (!yield(symbol)) return;
        });
    }
    static Slice<Symbol*> list(SymbolMap* m) {
        Slice<Symbol*> r;
        if (m)
            for (int i = 0; i < m->n; ++i) r.push(m->symbol_at(i));
        return r;
    }
#include "ast/members/symbol.cpp"
};

}
