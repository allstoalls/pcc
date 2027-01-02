// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

bool is_arguments_symbol(Symbol* symbol) { return symbol == arguments_symbol; }

template <class F>
Str print(Node* enclosing_declaration, Nodebuilder::Flags flags, Nodebuilder::InternalFlags internal_flags,
          bool verbatim, const F& build) {
    if (!type_to_string_nodebuilder) type_to_string_nodebuilder = new_node_builder(this);
    auto context = type_to_string_nodebuilder->impl->e;
    Defer release([&] {
        context->factory->release_arenas();
        if (!type_to_string_nodebuilder->impl->ctx) clear(context->display);
    });
    auto node = type_to_string_nodebuilder->build(enclosing_declaration, flags | Nodebuilder::FlagsIgnoreErrors,
                                                  internal_flags, nullptr, build);
    if (!node) panic(Str("the node builder ignores errors, but wrote no type"));
    auto file = enclosing_declaration ? get_file_of(enclosing_declaration) : nullptr;
    Printer::TypePrinter printer{.context = context, .file = file, .verbatim = verbatim};
    printer.print(node);
    return printer.out.string();
}

COLD Str type_to_string(Type* t) { return type_to_string(t, nullptr); }

COLD Str type_to_string(Type* t, Node* enclosing_declaration) {
    return type_to_string_ex(
        t, enclosing_declaration,
        Nodebuilder::FlagsAllowUniqueESSymbolType | Nodebuilder::FlagsUseAliasDefinedOutsideCurrentScope);
}

COLD Str type_to_string_ex(Type* t, Node* enclosing_declaration, Nodebuilder::Flags flags) {
    if (serialization_level >= max_serialization_level) return "?";
    if (compiler_options->no_error_truncation == TSTrue) flags |= Nodebuilder::FlagsNoTruncation;
    auto result = print(enclosing_declaration, flags, Nodebuilder::InternalFlagsNone, false, [&](NodeBuilderImpl* b) {
        ++serialization_level;
        Defer leave([&] { serialization_level--; });
        return b->type_to_type_node(t);
    });
    constexpr int max_length = 320;
    return flags & Nodebuilder::FlagsNoTruncation || len(result) < max_length ? result
                                                                              : result.to(max_length - 3) + "...";
}

COLD Str symbol_to_string(Symbol* symbol) { return symbol_to_string_ex(symbol, nullptr, SymbolFlagsAll); }

COLD Str symbol_to_string_ex(Symbol* symbol, Node* enclosing_declaration, SymbolFlags meaning,
                             Nodebuilder::InternalFlags internal_flags = Nodebuilder::InternalFlagsNone) {
    auto verbatim = enclosing_declaration && is_source_file(enclosing_declaration);
    return print(enclosing_declaration, Nodebuilder::FlagsNone, internal_flags, verbatim,
                 [&](NodeBuilderImpl* b) { return b->symbol_to_expression(symbol, meaning); });
}

Str signature_to_string(Signature* signature) {
    auto kind = (signature->flags & SignatureFlagsConstruct) ? KindConstructSignature : KindCallSignature;
    return print(
        nullptr, Nodebuilder::FlagsWriteTypeParametersInQualifiedName, Nodebuilder::InternalFlagsNone, true,
        [&](NodeBuilderImpl* b) { return b->signature_to_signature_declaration_helper(signature, kind, nullptr); });
}

Str type_predicate_to_string(TypePredicate* type_predicate) {
    auto flags =
        Nodebuilder::FlagsUseAliasDefinedOutsideCurrentScope | Nodebuilder::FlagsWriteTypeParametersInQualifiedName;
    return print(nullptr, flags, Nodebuilder::InternalFlagsNone, false,
                 [&](NodeBuilderImpl* b) { return b->type_predicate_to_type_predicate_node(type_predicate); });
}

Str value_to_string(Any value) { return ::Checker::value_to_string(value); }

Slice<Type*> format_union_types(Slice<Type*> types) {
    Slice<Type*> result{};
    TypeFlags flags{};
    for (int i = 0; i < len(types); ++i) {
        auto t = types[i];
        flags |= t->flags_;
        if (t->flags_ & TypeFlagsNullable) continue;
        if (t->flags_ & (TypeFlagsBooleanLiteral | TypeFlagsEnumLike)) {
            auto base_type =
                t->flags_ & TypeFlagsBooleanLiteral ? boolean_type.get() : get_base_type_of_enum_like_type(t);
            if (base_type->flags_ & TypeFlagsUnion) {
                auto count = len(base_type->types());
                if (i + count <= len(types)
                    && get_regular_type_of_literal_type(types[i + count - 1])
                        == get_regular_type_of_literal_type(base_type->types()[count - 1])) {
                    t = base_type;
                    i += count - 1;
                }
            }
        }
        result.push(t);
    }
    if (flags & TypeFlagsNull) result.push(null_type);
    if (flags & TypeFlagsUndefined) result.push(undefined_type);
    return result;
}
