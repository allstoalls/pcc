// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Checker {
template <class T> INLINE RecursionId as_recursion_id(T value) { return RecursionId{.value = value}; }

static u64 relation_key(CacheHashKey key) { return (key.hash() ^ u64(key.c) * 0x9e3779b97f4a7c15ull) << 6; }

bool is_string_literal_outside_enum(Type* t) {
    return (t->flags_ & (TypeFlagsStringLiteral | TypeFlagsEnumLiteral)) == TypeFlagsStringLiteral;
}

Diagnostic* create_diagnostic_chain_from_error_chain(ErrorChain* chain, Node* error_node,
                                                     Slice<Diagnostic*> related_info) {
    while (chain && chain->message->elided_in_compatibility_pyramid()) chain = chain->next;
    if (!chain) return nullptr;
    auto next = create_diagnostic_chain_from_error_chain(chain->next, error_node, related_info);
    if (!next) return new_diagnostic_for_node(error_node, chain->message, chain->args)->set_related_info(related_info);
    return new_diagnostic_chain(next, chain->message, chain->args);
}

bool is_hyphenated_jsx_name(Str name) { return Strings::contains(name, "-"); }

bool is_excess_property_check_target(Type* t) {
    return (t->flags_ & TypeFlagsObject) && !(t->object_flags_ & ObjectFlagsObjectLiteralPatternWithComputedProperties)
        || (t->flags_ & TypeFlagsNonPrimitive)
        || (t->flags_ & TypeFlagsSubstitution) && is_excess_property_check_target(t->as_substitution_type()->base_type)
        || (t->flags_ & TypeFlagsUnion) && Core::some(t->types(), is_excess_property_check_target)
        || (t->flags_ & TypeFlagsIntersection) && every(t->types(), is_excess_property_check_target);
}

static bool has_own_recursion_identity(Type* t) {
    return !(t->flags_ & (TypeFlagsIndexedAccess | TypeFlagsIntersection))
        && (t->object_flags_ & ObjectFlagsInstantiatedMapped) != ObjectFlagsInstantiatedMapped;
}

bool has_matching_recursion_identity(Type* t, RecursionId identity) {
    auto target = get_recursion_identity_target(t);
    if (target->flags_ & TypeFlagsIntersection) {
        for (auto t : target->types())
            if (has_matching_recursion_identity(t, identity)) return true;
        return false;
    }
    return get_recursion_identity_from_target(target) == identity;
}

RecursionId get_recursion_identity(Type* t) {
    return get_recursion_identity_from_target(get_recursion_identity_target(t));
}

INLINE RecursionId get_recursion_identity_from_target(Type* t) {
    if ((t->flags_ & TypeFlagsObject) && !is_object_or_array_literal_type(t)) {
        if ((t->object_flags_ & ObjectFlagsReference) && t->as_type_reference()->node)
            return as_recursion_id<Node*>(t->as_type_reference()->node);
        if (t->symbol_ && !((t->object_flags_ & ObjectFlagsAnonymous) && (t->symbol_->flags() & SymbolFlagsClass))
            && !(t->object_flags_ & ObjectFlagsFromTypeNode)) {
            return as_recursion_id<Symbol*>(t->symbol_);
        }
        if (is_tuple_type(t) && !(t->object_flags_ & ObjectFlagsFromTypeNode))
            return as_recursion_id<Type*>(t->target());
    }
    if ((t->flags_ & TypeFlagsTypeParameter) && t->symbol_) return as_recursion_id<Symbol*>(t->symbol_);
    if (t->flags_ & TypeFlagsConditional)
        return as_recursion_id<Node*>(t->as_conditional_type()->root->node->as_node());
    return as_recursion_id<Type*>(t);
}

Slice<Symbol*> exclude_properties(Slice<Symbol*> properties, Collections::Set<Str> excluded_properties) {
    if (len(excluded_properties.m) == 0 || len(properties) == 0) return properties;
    Slice<Symbol*> reduced{};
    bool excluded{};
    for (auto [i, prop] : enumerate(properties)) {
        if (!excluded_properties.has(prop->name())) {
            if (excluded) reduced.push(prop);
        } else if (!excluded) {
            reduced = Slices::clip(properties.to(i));
            excluded = true;
        }
    }
    if (excluded) return reduced;
    return properties;
}

bool is_object_or_instantiable_non_primitive(Type* t) {
    return (t->flags_ & (TypeFlagsObject | TypeFlagsInstantiableNonPrimitive)) != TypeFlags(0);
}

bool is_non_primitive_type(Type* t) { return (t->flags_ & TypeFlagsPrimitive) == TypeFlags(0); }

INLINE bool starts_and_ends_like(Str s, TemplateLiteralType* target) {
    Str a = target->texts[0], b = target->texts[len(target->texts) - 1];
    return s.n >= a.n + b.n && (!a.n || s.p[0] == a.p[0] && !memcmp(s.p, a.p, usize(a.n)))
        && (!b.n || s.p[s.n - 1] == b.p[b.n - 1] && !memcmp(s.p + s.n - b.n, b.p, usize(b.n)));
}

Str visibility_to_string(ModifierFlags flags) {
    if (flags == ModifierFlagsPrivate) return "private";
    if (flags == ModifierFlagsProtected) return "protected";
    return "public";
}

bool should_check_as_excess_property(Symbol* prop, Symbol* container) {
    return prop->value_declaration() && container->value_declaration()
        && prop->value_declaration()->parent == container->value_declaration();
}

bool is_ignored_jsx_property(Type* source, Symbol* source_prop) {
    return (source->object_flags_ & ObjectFlagsJsxAttributes) && is_hyphenated_jsx_name(source_prop->name());
}

Str add_to_dotted_name(Str head, Str tail) {
    if (Strings::has_prefix(head, "new ")) head = Str("(") + head + ")";
    int pos = 0;
    while (true)
        if (Strings::has_prefix(tail.from(pos), "(")) pos++;
        else if (Strings::has_prefix(tail.from(pos), "new ")) pos += 4;
        else break;
    auto prefix = tail.to(pos);
    auto suffix = tail.from(pos);
    if (Strings::has_prefix(suffix, "[")) return prefix + head + suffix;
    return prefix + head + "." + suffix;
}

Str get_property_name_arg(Any arg) {
    auto s = as<Str>(arg);
    if (len(s) != 0 && (s[0] == '"' || s[0] == '\'' || s[0] == '`')) return Str("[") + s + "]";
    return s;
}

bool is_conversion_or_interface_implementation_message(Message* message) {
    return message == Class_0_incorrectly_implements_interface_1
        || message
        == Class_0_incorrectly_implements_class_1_Did_you_mean_to_extend_1_and_inherit_its_members_as_a_subclass
        || message
        == Conversion_of_type_0_to_type_1_may_be_a_mistake_because_neither_type_sufficiently_overlaps_with_the_other_If_this_was_intentional_convert_the_expression_to_unknown_first
        || message == Its_instance_type_0_is_not_a_valid_JSX_element
        || message == Its_return_type_0_is_not_a_valid_JSX_element
        || message == Its_element_type_0_is_not_a_valid_JSX_element;
}

int chain_depth(ErrorChain* chain) {
    int depth = 0;
    while (chain) {
        ++depth;
        chain = chain->next;
    }
    return depth;
}

}
