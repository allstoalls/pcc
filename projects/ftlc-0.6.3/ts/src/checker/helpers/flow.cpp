// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Checker {
FlowNode* get_flow_node_of_node(Node* node) {
    if (auto flow_node_data = node->flow_node_data()) return flow_node_data->flow_node;
    return nullptr;
}

FlowList* get_branch_label_antecedents(FlowNode* flow, Slice<FlowReduceLabelData*> reduce_labels) {
    auto i = len(reduce_labels);
    while (i != 0) {
        --i;
        if (auto data = reduce_labels[i]; data->target == flow) return data->antecedents;
    }
    return flow->antecedents;
}

Node* get_candidate_variable_declaration_initializer(Node* node) {
    if (is_variable_declaration(node) && !node->type()) {
        if (auto initializer = node->initializer(); initializer) return skip_parentheses(initializer);
    }
    return nullptr;
}

bool is_evolving_array_type_list(Slice<Type*> types) {
    bool has_evolving_array_type = false;
    for (auto t : types) {
        if (!(t->flags_ & TypeFlagsNever)) {
            if (!(t->object_flags_ & ObjectFlagsEvolvingArray)) return false;
            has_evolving_array_type = true;
        }
    }
    return has_evolving_array_type;
}

Tup2<Str, bool> try_get_name_from_type(Type* t) {
    if (t->flags_ & TypeFlagsUniqueESSymbol) return {t->as_unique_es_symbol_type()->name, true};
    else if (t->flags_ & TypeFlagsStringOrNumberLiteral)
        return {Evaluator::any_to_string(t->as_literal_type()->value), true};
    return {"", false};
}

bool is_coercible_under_double_equals(Type* source, Type* target) {
    return (source->flags_ & ((TypeFlagsNumber | TypeFlagsString) | TypeFlagsBooleanLiteral))
        && (target->flags_ & ((TypeFlagsNumber | TypeFlagsString) | TypeFlagsBoolean));
}

static bool cannot_assign(Node* node) {
    return is_interface_declaration(node) || is_type_or_js_type_alias_declaration(node) || is_enum_declaration(node)
        || is_type_node(node);
}

}
