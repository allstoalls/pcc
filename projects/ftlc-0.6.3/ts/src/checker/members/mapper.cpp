// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

TypeMapper* combine_type_mappers(TypeMapper* m1, TypeMapper* m2) {
    if (m1) return new_composite_type_mapper(this, m1, m2);
    return m2;
}

TypeMapper* new_backreference_mapper(InferenceContext* context, int index) {
    auto forward_inferences = context->inferences.from(index);
    auto type_parameters = Core::map<InferenceInfo*, Type*>(
        forward_inferences, [&](InferenceInfo* i) -> Type* { return i->type_parameter; });
    return new_array_to_single_type_mapper(type_parameters, unknown_type);
}

TypeMapper* init_inference_type_mapper(InferenceTypeMapper* m, InferenceContext* n, bool fixing) {
    m->kind_ = TypeMapperKindInference;
    m->c = self;
    m->n = n;
    m->fixing = fixing;
    return &static_cast<TypeMapper&>((*m));
}
