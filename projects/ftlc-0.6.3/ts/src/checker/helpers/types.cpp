// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Checker {
template <class V> INLINE auto NodeLinkStore<V>::get(Node* node) -> R {
    if (u32 at = node->id.load() - block_id_offset; LIKELY(at < u32(max_page_link_count))) return this->pages.get(at);
    return this->first(node);
}

template <class V> auto NodeLinkStore<V>::first(Node* node) -> R {
    auto id = u64(this->gen.get_node_id(node));
    if (id >= block_id_offset && id < block_id_offset + max_page_link_count)
        return this->pages.get(id - block_id_offset);
    return this->links.get(id);
}

template <class V> bool NodeLinkStore<V>::has(Node* node) { return this->try_get(node) != nullptr; }

template <class V> auto NodeLinkStore<V>::try_get(Node* node) -> R {
    auto id = u64(node->id.load());
    if (!id) return nullptr;
    if (id >= block_id_offset && id < block_id_offset + max_page_link_count)
        return this->pages.try_get(id - block_id_offset);
    return this->links.try_get(id);
}

template <class V> INLINE auto SymbolLinkStore<V>::get(Symbol* symbol) -> R {
    if constexpr (std::is_same_v<V, ValueSymbolLinks>)
        if (symbol->flags_ & SymbolFlagsOwn) return &static_cast<OwnSymbol*>(symbol)->links;
    if (u32 at = symbol->id.load() - block_id_offset; LIKELY(at < u32(max_page_link_count))) return this->pages.get(at);
    return this->first(symbol);
}

template <class V> INLINE auto SymbolLinkStore<V>::known(Symbol* symbol) -> R {
    if (symbol->flags_ & SymbolFlagsOwn) return &static_cast<OwnSymbol*>(symbol)->links;
    u32 at = symbol->id.load() - block_id_offset;
    int page = int(at >> pages.shift);
    return at < u32(max_page_link_count) && page < len(pages.pages) && pages.pages[page]
        ? &pages.pages[page]->v[at & 63]
        : nullptr;
}

template <class V> auto SymbolLinkStore<V>::first(Symbol* symbol) -> R {
    auto id = u64(this->gen.get_symbol_id(symbol));
    if (id >= block_id_offset && id < block_id_offset + max_page_link_count)
        return this->pages.get(id - block_id_offset);
    return this->links.get(id);
}

template <class V> bool SymbolLinkStore<V>::has(Symbol* symbol) { return this->try_get(symbol) != nullptr; }

template <class V> auto SymbolLinkStore<V>::try_get(Symbol* symbol) -> R {
    if constexpr (std::is_same_v<V, ValueSymbolLinks>)
        if (symbol->flags_ & SymbolFlagsOwn) return &static_cast<OwnSymbol*>(symbol)->links;
    auto id = u64(symbol->id.load());
    if (!id) return nullptr;
    if (id >= block_id_offset && id < block_id_offset + max_page_link_count)
        return this->pages.try_get(id - block_id_offset);
    return this->links.try_get(id);
}

template <class V> int ClearableMap<V>::slot(CacheHashKey key) {
    return int(((key.hash() ^ key.c) * 0x9e3779b97f4a7c15ULL) >> this->shift);
}

template <class V> Tup2<V, bool> ClearableMap<V>::get(CacheHashKey key) {
    V zero{};
    if (this->count == 0) return {zero, false};
    auto mask = len(this->entries) - 1;
    for (auto i = this->slot(key);; i = (i + 1) & mask) {
        auto e = &this->entries[i];
        if (e->generation != this->generation) return {zero, false};
        if (e->key == key) return {e->value, true};
    }
}

template <class V> void ClearableMap<V>::set(CacheHashKey key, V value) {
    if ((this->count + 1) * 4 > len(this->entries) * 3) this->grow();
    auto mask = len(this->entries) - 1;
    for (auto i = this->slot(key);; i = (i + 1) & mask) {
        auto e = &this->entries[i];
        if (e->generation != this->generation) {
            *e = ClearableMapEntry<V>{.key = key, .value = value, .generation = this->generation};
            ++this->count;
            return;
        }
        if (e->key == key) {
            e->value = value;
            return;
        }
    }
}

template <class V> void ClearableMap<V>::grow() {
    auto old = this->entries;
    auto old_generation = this->generation;
    auto size = max<int>(len(old) * 2, 8);
    this->entries = make_slice<ClearableMapEntry<V>>(size);
    this->shift = u8(64 - Bits::trailing_zeros(u32(size)));
    this->generation = 1;
    this->count = 0;
    for (int i = 0; i < len(old); ++i)
        if (auto e = &old[i]; e->generation == old_generation) this->set(e->key, e->value);
}

template <class V> void ClearableMap<V>::clear_() {
    if (this->count == 0) return;
    this->count = 0;
    ++this->generation;
    if (this->generation == 0) {
        clear(this->entries);
        this->generation = 1;
    }
}

template <class T> T* cast_type(Type* t, TypeKind kind) {
    EXPECT(t->kind == kind);
    return static_cast<T*>(t);
}

Slice<Signature*> StructuredType::call_signatures() {
    if (!extra) return nullptr;
    return Slices::clip(extra->signatures.to(extra->call_signature_count));
}

Slice<Signature*> StructuredType::construct_signatures() {
    if (!extra) return nullptr;
    return Slices::clip(extra->signatures.from(extra->call_signature_count));
}

INLINE SymbolMap* StructuredType::member_names() {
    if (members) return members;
    auto lazy = get_lazy_state();
    return lazy ? lazy->layout->members.get() : nullptr;
}

INLINE Symbol* StructuredType::get_member(Str name) {
    auto index = SymbolMap::find(member_names(), name);
    return index < 0 ? nullptr : get_member_at(index);
}

INLINE Symbol* StructuredType::get_member_at(int index) {
    return members ? members->symbol_at(index) : get_property_at(index);
}

bool StructuredType::has_member(Str name) {
    if (members) return members->get(name) != nullptr;
    auto lazy = get_lazy_state();
    return lazy && SymbolMap::find(lazy->layout->members, name) >= 0;
}

SymbolMap* StructuredType::get_members() {
    if (!members) {
        if (auto properties = get_properties(); len(properties) != 0) {
            members = new_symbol_table_with_capacity(len(properties));
            for (auto member : properties) members->set(member->name(), member);
        }
    }
    return members;
}

INLINE Slice<Symbol*> StructuredType::get_properties() {
    if (auto lazy = get_lazy_state(); lazy && !lazy->properties_resolved) {
        for (int i = 0; i < SymbolMap::len(lazy->layout->members); ++i) get_property_at(i);
        lazy->properties_resolved = true;
    }
    return as_structured_type()->properties;
}

bool StructuredType::has_properties() {
    if (len(properties) != 0) return true;
    auto lazy = get_lazy_state();
    return lazy && SymbolMap::len(lazy->layout->members) != 0;
}

LazyState* StructuredType::get_lazy_state() {
    if (object_flags_ & (ObjectFlagsClassOrInterface | ObjectFlagsReference))
        return as_type()->as_type_reference()->lazy;
    return nullptr;
}

}
