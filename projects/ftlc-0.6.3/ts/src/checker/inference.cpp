// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.
// The cache of inferences follows tsc-rs, Copyright (c) 2026 T3 Tools Inc., licensed under MIT.

namespace Checker {
int get_type_depth(Type* t, int max_depth) {
    if (max_depth != 0) {
        if (t->alias && len(t->alias->type_arguments_) != 0)
            return get_type_list_depth(t->alias->type_arguments_, max_depth - 1) + 1;
        if (t->object_flags_ & ObjectFlagsReference) {
            if (auto type_arguments = t->checker->get_type_arguments(t); len(type_arguments) != 0)
                return get_type_list_depth(type_arguments, max_depth - 1) + 1;
        }
        if (t->flags_ & TypeFlagsUnionOrIntersection) return get_type_list_depth(t->types(), max_depth);
    }
    return 0;
}

InferenceInfo* get_inference_info_for_type(InferenceState* n, Type* t) {
    if (t->flags_ & TypeFlagsTypeVariable) {
        ++t->checker->inference_questions;
        t = get_non_distributed_type_parameter(t);
        for (auto inference : n->inferences)
            if (t == inference->type_parameter) return inference;
    }
    return nullptr;
}

}
