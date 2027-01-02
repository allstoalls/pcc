// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Checker {
template <class T> T* cast_type_mapper(TypeMapper* m, TypeMapperKind kind) {
    EXPECT(m->kind_ == kind);
    return static_cast<T*>(m);
}

INLINE Type* get_mapped_type(Type* t, TypeMapper* mapper) { return mapper->map(get_non_distributed_type_parameter(t)); }

TypeMapper* new_type_mapper(Slice<Type*> sources, Slice<Type*> targets) {
    if (len(sources) == 1) return new_simple_type_mapper(sources[0], targets[0]);
    return new_array_type_mapper(sources, targets);
}

TypeMapper* merge_type_mappers(TypeMapper* m1, TypeMapper* m2) {
    if (m1) return new_merged_type_mapper(m1, m2);
    return m2;
}

TypeMapper* prepend_type_mapping(Type* source, Type* target, TypeMapper* mapper) {
    if (!mapper) return new_simple_type_mapper(get_non_distributed_type_parameter(source), target);
    return new_merged_type_mapper(new_simple_type_mapper(get_non_distributed_type_parameter(source), target), mapper);
}

TypeMapper* append_type_mapping(TypeMapper* mapper, Type* source, Type* target) {
    if (!mapper) return new_simple_type_mapper(get_non_distributed_type_parameter(source), target);
    return new_merged_type_mapper(mapper, new_simple_type_mapper(get_non_distributed_type_parameter(source), target));
}

TypeMapper* new_simple_type_mapper(Type* source, Type* target) {
    auto m = create<SimpleTypeMapper>();
    m->kind_ = TypeMapperKindSimple;
    m->source = source;
    m->target = target;
    return &static_cast<TypeMapper&>((*m));
}

TypeMapper* new_array_type_mapper(Slice<Type*> sources, Slice<Type*> targets) {
    auto m = create<ArrayTypeMapper>();
    m->kind_ = TypeMapperKindArray;
    m->sources = sources;
    m->targets = targets;
    return &static_cast<TypeMapper&>((*m));
}

TypeMapper* new_array_to_single_type_mapper(Slice<Type*> sources, Type* target) {
    auto m = create<ArrayToSingleTypeMapper>();
    m->kind_ = TypeMapperKindArrayToSingle;
    m->sources = sources;
    m->target = target;
    return &static_cast<TypeMapper&>((*m));
}

TypeMapper* new_deferred_type_mapper(Slice<Type*> sources, Slice<Func<Type*()>> targets) {
    auto m = create<DeferredTypeMapper>();
    m->kind_ = TypeMapperKindDeferred;
    m->sources = sources;
    m->targets = targets;
    return &static_cast<TypeMapper&>((*m));
}

TypeMapper* new_function_type_mapper(Func<Type*(Type*)> fn) {
    auto m = create<FunctionTypeMapper>();
    m->kind_ = TypeMapperKindFunction;
    m->fn = fn;
    return &static_cast<TypeMapper&>((*m));
}

TypeMapper* new_merged_type_mapper(TypeMapper* m1, TypeMapper* m2) {
    auto m = create<MergedTypeMapper>();
    m->kind_ = TypeMapperKindMerged;
    m->m1 = m1;
    m->m2 = m2;
    return &static_cast<TypeMapper&>((*m));
}

}
