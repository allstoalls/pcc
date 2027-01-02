// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.
// The cache of inferences follows tsc-rs, Copyright (c) 2026 T3 Tools Inc., licensed under MIT.

namespace Checker {
static CacheHashKey visit_key(InferenceState* n, InferencePriority priority, Type* source, Type* target) {
    return CacheHashKey(
        Xxh3::Uint128{.hi = (u64(u32(priority)) << 2) | u64(n->contravariant ? 2 : 0) | u64(n->bivariant ? 1 : 0),
                      .lo = (u64(source->id) << 32) | u64(target->id)});
}

int compare_types_and_depth(Type* t1, Type* t2) {
    auto d1 = get_type_depth(t1, 3);
    if (auto d2 = get_type_depth(t2, 3); d1 != d2) return d2 - d1;
    return compare_types(t1, t2);
}

int get_type_list_depth(Slice<Type*> types, int max_depth) {
    int depth = 0;
    for (auto t : types) depth = max<int>(depth, get_type_depth(t, max_depth));
    return depth;
}

Type* get_single_type_variable_from_intersection_types(InferenceState* n, Slice<Type*> types) {
    Type* type_variable{};
    for (auto t : types) {
        if (!(t->flags_ & TypeFlagsIntersection)) return nullptr;
        auto v = Core::find(t->types(), [&](Type* t) { return get_inference_info_for_type(n, t) != nullptr; });
        if (!v || type_variable && v != type_variable) return nullptr;
        type_variable = v;
    }
    return type_variable;
}

bool tuple_types_definitely_unrelated(Type* source, Type* target) {
    auto s = source->target_tuple_type();
    auto t = target->target_tuple_type();
    return !(t->combined_flags & ElementFlagsVariadic) && t->min_length > s->min_length
        || !(t->combined_flags & ElementFlagsVariable)
        && ((s->combined_flags & ElementFlagsVariable) || t->fixed_length < s->fixed_length);
}

InferenceInfo* new_inference_info(Type* type_parameter) {
    return create(InferenceInfo{.type_parameter = type_parameter,
                                .priority = InferencePriorityMaxValue,
                                .top_level = true,
                                .implied_arity = -1});
}

InferenceInfo* clone_inference_info(InferenceInfo* info) {
    return create(InferenceInfo{
        .type_parameter = info->type_parameter, .candidates = Slices::clone(info->candidates),
        .contra_candidates = Slices::clone(info->contra_candidates), .inferred_type = info->inferred_type,
        .priority = info->priority, .top_level = info->top_level, .is_fixed = info->is_fixed,
        .implied_arity = info->implied_arity});
}

void clear_cached_inferences(Slice<InferenceInfo*> inferences) {
    for (auto inference : inferences)
        if (!inference->is_fixed) inference->inferred_type = nullptr;
}

bool has_inference_candidates(InferenceInfo* info) {
    return len(info->candidates) != 0 || len(info->contra_candidates) != 0;
}

bool has_inference_candidates_or_default(InferenceInfo* info) {
    return has_inference_candidates(info) || has_type_parameter_default(info->type_parameter);
}

bool has_type_parameter_default(Type* tp) {
    if (tp->symbol_) {
        for (auto d : tp->symbol_->declarations())
            if (is_type_parameter_declaration(d) && d->as_type_parameter_declaration()->default_type) return true;
    }
    return false;
}

bool has_overlapping_inferences(Slice<InferenceInfo*> a, Slice<InferenceInfo*> b) {
    for (int i = 0; i < len(a); ++i)
        if (has_inference_candidates(a[i]) && has_inference_candidates(b[i])) return true;
    return false;
}

}
