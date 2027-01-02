// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Checker {
Type* TypeMapper::map(
    Type* t) {
    if (kind_ == TypeMapperKindArray) return static_cast<ArrayTypeMapper*>(this)->map(t);
    if (kind_ == TypeMapperKindSimple) return static_cast<SimpleTypeMapper*>(this)->map(t);
    return map_with_parts(t);
}

Type* TypeMapper::map_with_parts(Type* t) {
    if (kind_ == TypeMapperKindComposite) return static_cast<CompositeTypeMapper*>(this)->map(t);
    if (kind_ != TypeMapperKindMerged) return map_other(t);
    auto merged = static_cast<MergedTypeMapper*>(this);
    return merged->m2->map(merged->m1->map(t));
}

Type* TypeMapper::map_other(Type* t) {
    switch (kind_) {
        case TypeMapperKindArrayToSingle:
            return cast_type_mapper<ArrayToSingleTypeMapper>(this, TypeMapperKindArrayToSingle)->map(t);
        case TypeMapperKindDeferred: return cast_type_mapper<DeferredTypeMapper>(this, TypeMapperKindDeferred)->map(t);
        case TypeMapperKindFunction: return cast_type_mapper<FunctionTypeMapper>(this, TypeMapperKindFunction)->map(t);
        case TypeMapperKindInference:
            return cast_type_mapper<InferenceTypeMapper>(this, TypeMapperKindInference)->map(t);
        default: panic(Str("Invalid type mapper kind"));
    }
}

bool TypeMapper::maps_this_only() {
    switch (kind_) {
        case TypeMapperKindSimple:
            return cast_type_mapper<SimpleTypeMapper>(this, TypeMapperKindSimple)->maps_this_only();
        case TypeMapperKindArray: return cast_type_mapper<ArrayTypeMapper>(this, TypeMapperKindArray)->maps_this_only();
        case TypeMapperKindArrayToSingle:
            return cast_type_mapper<ArrayToSingleTypeMapper>(this, TypeMapperKindArrayToSingle)->maps_this_only();
        case TypeMapperKindDeferred:
            return cast_type_mapper<DeferredTypeMapper>(this, TypeMapperKindDeferred)->maps_this_only();
        default: return false;
    }
}

Type* SimpleTypeMapper::map(Type* t) {
    if (t == source) return target;
    return t;
}

Type* ArrayTypeMapper::map(Type* t) {
    if (UNLIKELY(sources.n >= 16)) {
        int i = find_long(reinterpret_cast<const Packed*>(sources.p.get()), sources.n, P<Type>(t).v);
        return i < 0 ? t : targets[i].get();
    }
    for (int i = 0; i < sources.n; ++i)
        if (sources[i] == t) return targets[i];
    return t;
}

Type* ArrayToSingleTypeMapper::map(Type* t) {
    if (Slices::contains(sources, t)) return target;
    return t;
}

Type* DeferredTypeMapper::map(Type* t) {
    for (auto [i, s] : enumerate(sources))
        if (t == s) return targets[i]();
    return t;
}

TypeMapper* new_composite_type_mapper(Checker* c, TypeMapper* m1, TypeMapper* m2) {
    auto m = create<CompositeTypeMapper>();
    m->kind_ = TypeMapperKindComposite;
    m->c = c;
    m->m1 = m1;
    m->m2 = m2;
    return &static_cast<TypeMapper&>((*m));
}

Type* CompositeTypeMapper::map(Type* t) {
    if (auto t1 = m1->map(t); t1 != t) return c->instantiate_type(t1, m2);
    return m2->map(t);
}

Type* InferenceTypeMapper::map(Type* t) {
    for (auto [i, inference] : enumerate(n->inferences)) {
        if (t == inference->type_parameter) {
            if (fixing && !inference->is_fixed) {
                c->infer_from_intra_expression_sites(n);
                clear_cached_inferences(n->inferences);
                inference->is_fixed = true;
            }
            return c->get_inferred_type(n, i);
        }
    }
    return t;
}

}
