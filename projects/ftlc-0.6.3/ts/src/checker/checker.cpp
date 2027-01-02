// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Checker {
FAR_CALL(Type*, get_reduced_type_worker_far, (Checker * c, Type* t), c->get_reduced_type_worker(t))

FAR_CALL(Type*, get_apparent_type_worker_far, (Checker * c, Type* t), c->get_apparent_type_worker(t))

FAR_CALL(void, resolve_members_far, (Checker * c, Type* t), c->resolve_members(t))

FAR_CALL(Type*, instantiate_type_slow_far, (Checker * c, Type* t, TypeMapper* m, TypeAlias* a),
         c->instantiate_type_slow(t, m, a))
FAR_CALL(Type*, get_type_of_symbol_slow_far, (Checker * c, Symbol* s), c->get_type_of_symbol_slow(s))

FAR_CALL(bool, mapped_type_is_generic_far, (Checker * c, Type* t), c->mapped_type_is_generic(t))

FAR_CALL(Type*, resolve_return_type_of_signature_far, (Checker * c, Signature* s),
         c->resolve_return_type_of_signature(s))
FAR_CALL(bool, some_maybe_of_kind_far, (Checker * c, Type* t, TypeFlags kind), c->some_maybe_of_kind(t, kind))

FAR_CALL(Type*, get_regular_union_type_far, (Checker * c, Type* t), c->get_regular_union_type(t))

FAR_CALL(Type*, instantiate_single_generic_call_signature_far, (Checker * c, Node* node, Type* t, CheckMode mode),
         c->instantiate_single_generic_call_signature(node, t, mode))
FAR_CALL(Type*, remove_type_far, (Checker * c, Type* t, Type* target), c->remove_type(t, target))

FAR_CALL(Type*, get_optional_type_far, (Checker * c, Type* t, bool is_property), c->get_optional_type(t, is_property))

FAR_CALL(void, resolve_type_arguments_far, (Checker * c, Type* t, Slice<Type*>* r),
         (void)(*r = c->resolve_type_arguments(t)))
Checker* new_checker(Compiler::Program* program) {
    program->bind_source_files();
    auto c = create<Checker>();
    c->id = next_checker_id.add(1);
    c->self.i = u8(c->id);
    CheckerRef::all[c->self.i] = c;
    c->program = program;
    c->compiler_options = program->options();
    c->files = program->source_files();
    c->compare_symbols = own([=](Symbol* a0, Symbol* a1) mutable -> int { return c->compare_symbols_worker(a0, a1); });
    c->compare_symbol_chains = own(
        [=](Slice<Symbol*> a0, Slice<Symbol*> a1) mutable -> int { return c->compare_symbol_chains_worker(a0, a1); });
    c->language_version = c->compiler_options->get_emit_script_target();
    c->module_kind = c->compiler_options->get_emit_module_kind();
    c->module_resolution_kind = c->compiler_options->get_module_resolution_kind();
    c->legacy_decorators = c->compiler_options->experimental_decorators == TSTrue;
    c->emit_standard_class_fields = c->compiler_options->get_emit_standard_class_fields();
    c->strict_null_checks = c->compiler_options->get_strict_option_value(c->compiler_options->strict_null_checks);
    c->strict_function_types = c->compiler_options->get_strict_option_value(c->compiler_options->strict_function_types);
    c->strict_bind_call_apply =
        c->compiler_options->get_strict_option_value(c->compiler_options->strict_bind_call_apply);
    c->strict_property_initialization =
        c->compiler_options->get_strict_option_value(c->compiler_options->strict_property_initialization);
    c->strict_builtin_iterator_return =
        c->compiler_options->get_strict_option_value(c->compiler_options->strict_builtin_iterator_return);
    c->no_implicit_any = c->compiler_options->get_strict_option_value(c->compiler_options->no_implicit_any);
    c->no_implicit_this = c->compiler_options->get_strict_option_value(c->compiler_options->no_implicit_this);
    c->use_unknown_in_catch_variables =
        c->compiler_options->get_strict_option_value(c->compiler_options->use_unknown_in_catch_variables);
    c->exact_optional_property_types = c->compiler_options->exact_optional_property_types == TSTrue;
    c->can_collect_symbol_alias_accessibility_data = c->compiler_options->verbatim_module_syntax != TSTrue;
    c->array_variances = slice_of<VarianceFlags>(VarianceFlagsCovariant);
    c->globals = new_symbol_table_with_capacity(count_global_symbols(c->files));
    c->evaluate = Evaluator::new_evaluator(
        own([=](Node* a0, Node* a1) mutable -> Evaluator::Result { return c->evaluate_entity(a0, a1); }),
        OEKParentheses);
    c->undefined_symbol = c->new_symbol(SymbolFlagsProperty, "undefined");
    c->arguments_symbol = c->new_symbol(SymbolFlagsProperty, "arguments");
    c->require_symbol = c->new_symbol(SymbolFlagsProperty, "require");
    c->unknown_symbol = c->new_symbol(SymbolFlagsProperty, "unknown");
    c->global_this_symbol = c->new_symbol_ex(SymbolFlagsModule, "globalThis", CheckFlagsReadonly);
    c->global_this_symbol->set_exports(c->globals, &c->symbol_extra_arena);
    c->globals->set(c->global_this_symbol->name(), c->global_this_symbol);
    c->resolve_name = own(
        [r_ = c->create_name_resolver()](Node* a0, Str a1, SymbolFlags a2, Message* a3, bool a4,
                                         bool a5) mutable -> Symbol* { return r_->resolve(a0, a1, a2, a3, a4, a5); });
    c->resolve_name_for_symbol_suggestion =
        own([r_ = c->create_name_resolver_for_suggestion()](Node* a0, Str a1, SymbolFlags a2, Message* a3, bool a4,
                                                            bool a5) mutable -> Symbol* {
            return r_->resolve(a0, a1, a2, a3, a4, a5);
        });
    c->any_type = c->new_intrinsic_type(TypeFlagsAny, "any");
    c->auto_type = c->new_intrinsic_type_ex(TypeFlagsAny, "any", ObjectFlagsNonInferrableType);
    c->wildcard_type = c->new_intrinsic_type(TypeFlagsAny, "any");
    c->blocked_string_type = c->new_intrinsic_type(TypeFlagsAny, "any");
    c->error_type = c->new_intrinsic_type(TypeFlagsAny, "error");
    c->unresolved_type = c->new_intrinsic_type(TypeFlagsAny, "unresolved");
    c->non_inferrable_any_type = c->new_intrinsic_type_ex(TypeFlagsAny, "any", ObjectFlagsContainsWideningType);
    c->intrinsic_marker_type = c->new_intrinsic_type(TypeFlagsAny, "intrinsic");
    c->unknown_type = c->new_intrinsic_type(TypeFlagsUnknown, "unknown");
    c->undefined_type = c->new_intrinsic_type(TypeFlagsUndefined, "undefined");
    c->undefined_widening_type = c->create_widening_type(c->undefined_type);
    c->missing_type = c->new_intrinsic_type(TypeFlagsUndefined, "undefined");
    c->undefined_or_missing_type = c->exact_optional_property_types ? c->missing_type : c->undefined_type;
    c->optional_type = c->new_intrinsic_type(TypeFlagsUndefined, "undefined");
    c->null_type = c->new_intrinsic_type(TypeFlagsNull, "null");
    c->null_widening_type = c->create_widening_type(c->null_type);
    c->string_type = c->new_intrinsic_type(TypeFlagsString, "string");
    c->number_type = c->new_intrinsic_type(TypeFlagsNumber, "number");
    c->bigint_type = c->new_intrinsic_type(TypeFlagsBigInt, "bigint");
    c->regular_false_type = c->new_literal_type(TypeFlagsBooleanLiteral, Any(false), nullptr);
    c->false_type = c->new_literal_type(TypeFlagsBooleanLiteral, Any(false), c->regular_false_type);
    c->regular_false_type->as_literal_type()->fresh_type = c->false_type;
    c->false_type->as_literal_type()->fresh_type = c->false_type;
    c->regular_true_type = c->new_literal_type(TypeFlagsBooleanLiteral, Any(true), nullptr);
    c->true_type = c->new_literal_type(TypeFlagsBooleanLiteral, Any(true), c->regular_true_type);
    c->regular_true_type->as_literal_type()->fresh_type = c->true_type;
    c->true_type->as_literal_type()->fresh_type = c->true_type;
    c->boolean_type = c->get_union_type(few<Type*>(c->regular_false_type, c->regular_true_type));
    c->es_symbol_type = c->new_intrinsic_type(TypeFlagsESSymbol, "symbol");
    c->void_type = c->new_intrinsic_type(TypeFlagsVoid, "void");
    c->never_type = c->new_intrinsic_type(TypeFlagsNever, "never");
    c->silent_never_type = c->new_intrinsic_type_ex(TypeFlagsNever, "never", ObjectFlagsNonInferrableType);
    c->implicit_never_type = c->new_intrinsic_type(TypeFlagsNever, "never");
    c->unreachable_never_type = c->new_intrinsic_type(TypeFlagsNever, "never");
    c->non_primitive_type = c->new_intrinsic_type(TypeFlagsNonPrimitive, "object");
    c->string_or_number_type = c->get_union_type(few<Type*>(c->string_type, c->number_type));
    c->string_number_symbol_type = c->get_union_type(few<Type*>(c->string_type, c->number_type, c->es_symbol_type));
    c->number_or_big_int_type = c->get_union_type(few<Type*>(c->number_type, c->bigint_type));
    c->numeric_string_type = c->get_template_literal_type(slice_of<Str>("", ""), slice_of<Type*>(c->number_type));
    c->template_constraint_type = c->get_union_type(
        few<Type*>(c->string_type, c->number_type, c->boolean_type, c->bigint_type, c->null_type, c->undefined_type));
    c->unique_literal_type = c->new_intrinsic_type(TypeFlagsNever, "never");
    c->unique_literal_mapper = new_function_type_mapper(
        own([=](Type* a0) mutable -> Type* { return c->get_unique_literal_type_for_type_parameter(a0); }));
    c->report_unreliable_mapper =
        new_function_type_mapper(own([=](Type* a0) mutable -> Type* { return c->report_unreliable_worker(a0); }));
    c->report_unmeasurable_mapper =
        new_function_type_mapper(own([=](Type* a0) mutable -> Type* { return c->report_unmeasurable_worker(a0); }));
    c->restrictive_mapper =
        new_function_type_mapper(own([=](Type* a0) mutable -> Type* { return c->restrictive_mapper_worker(a0); }));
    c->permissive_mapper =
        new_function_type_mapper(own([=](Type* a0) mutable -> Type* { return c->permissive_mapper_worker(a0); }));
    c->empty_object_type = c->new_anonymous_type(nullptr, nullptr, nullptr, nullptr, nullptr);
    c->empty_jsx_object_type = c->new_anonymous_type(nullptr, nullptr, nullptr, nullptr, nullptr);
    c->empty_fresh_jsx_object_type = c->new_anonymous_type(nullptr, nullptr, nullptr, nullptr, nullptr);
    c->empty_type_literal_type = c->new_anonymous_type(c->new_symbol(SymbolFlagsTypeLiteral, internal_symbol_name_type),
                                                       nullptr, nullptr, nullptr, nullptr);
    c->unknown_empty_object_type = c->new_anonymous_type(nullptr, nullptr, nullptr, nullptr, nullptr);
    c->unknown_union_type = c->create_unknown_union_type();
    c->empty_generic_type = c->new_anonymous_type(nullptr, nullptr, nullptr, nullptr, nullptr);
    c->empty_generic_type->as_object_type()->instantiations = make_map<CacheHashKey, Type*>();
    c->any_function_type = c->new_anonymous_type(nullptr, nullptr, nullptr, nullptr, nullptr);
    c->any_function_type->object_flags_ |= ObjectFlagsNonInferrableType;
    c->no_constraint_type = c->new_anonymous_type(nullptr, nullptr, nullptr, nullptr, nullptr);
    c->circular_constraint_type = c->new_anonymous_type(nullptr, nullptr, nullptr, nullptr, nullptr);
    c->resolving_default_type = c->new_anonymous_type(nullptr, nullptr, nullptr, nullptr, nullptr);
    c->marker_super_type = c->new_type_parameter(nullptr);
    c->marker_sub_type = c->new_type_parameter(nullptr);
    c->marker_sub_type->as_type_parameter()->constraint = c->marker_super_type;
    c->marker_other_type = c->new_type_parameter(nullptr);
    c->marker_super_type_for_check = c->new_type_parameter(nullptr);
    c->marker_sub_type_for_check = c->new_type_parameter(nullptr);
    c->marker_sub_type_for_check->as_type_parameter()->constraint = c->marker_super_type_for_check;
    c->no_type_predicate = create(TypePredicate{.kind = TypePredicateKindIdentifier,
                                                .parameter_index = 0,
                                                .parameter_name = "<<unresolved>>",
                                                .t = c->any_type});
    c->any_signature =
        c->new_signature(SignatureFlagsNone, nullptr, nullptr, nullptr, nullptr, c->any_type, nullptr, 0);
    c->unknown_signature =
        c->new_signature(SignatureFlagsNone, nullptr, nullptr, nullptr, nullptr, c->error_type, nullptr, 0);
    c->resolving_signature =
        c->new_signature(SignatureFlagsNone, nullptr, nullptr, nullptr, nullptr, c->any_type, nullptr, 0);
    c->silent_never_signature =
        c->new_signature(SignatureFlagsNone, nullptr, nullptr, nullptr, nullptr, c->silent_never_type, nullptr, 0);
    c->enum_number_index_info =
        create(IndexInfo{.key_type = c->number_type, .value_type = c->string_type, .is_readonly = true});
    c->any_base_type_index_info =
        create(IndexInfo{.key_type = c->string_type, .value_type = c->any_type, .is_readonly = false});
    c->empty_string_type = c->get_string_literal_type("");
    c->zero_type = c->get_number_literal_type(0);
    c->zero_big_int_type = c->get_big_int_literal_type(JsNum::PseudoBigInt{});
    c->typeof_type = c->get_union_type(Core::map<Str, Type*>(
        Slices::sorted(Maps::keys(typeof_ne_facts)), [=](Str a0) -> Type* { return c->get_string_literal_type(a0); }));
    c->initialize_closures();
    c->initialize_iteration_resolvers();
    c->initialize_checker();
    return c;
}

Func<Type*()> Checker::get_global_type_resolver(Str name, int arity, bool report_errors) {
    return memoize<Type*>(own([=, this]() mutable -> Type* { return get_global_type(name, arity, report_errors); }));
}

Func<Symbol*()> Checker::get_global_type_alias_resolver(Str name, int arity, bool report_errors) {
    return memoize<Symbol*>(
        own([=, this]() mutable -> Symbol* { return get_global_type_alias_symbol(name, arity, report_errors); }));
}

Func<Symbol*()> Checker::get_global_value_symbol_resolver(Str name, bool report_errors) {
    return memoize<Symbol*>(own([=, this]() mutable -> Symbol* {
        return get_global_symbol(name, SymbolFlagsValue, report_errors ? Cannot_find_global_value_0 : nullptr);
    }));
}

Func<Symbol*()> Checker::get_global_type_symbol_resolver(Str name, bool report_errors) {
    return memoize<Symbol*>(own([=, this]() mutable -> Symbol* {
        return get_global_symbol(name, SymbolFlagsType, report_errors ? Cannot_find_global_type_0 : nullptr);
    }));
}

Func<Slice<Type*>()> Checker::get_global_types_resolver(Slice<Str> names, int arity, bool report_errors) {
    return memoize<Slice<Type*>>(own([=, this]() mutable -> Slice<Type*> {
        return Core::map<Str, Type*>(names,
                                     [&](Str name) -> Type* { return get_global_type(name, arity, report_errors); });
    }));
}

IterationTypes IterationTypesResolver::get_resolved_iteration_types(Type* yield_type, Type* return_type,
                                                                    Type* next_type) {
    return IterationTypes{.yield_type = or_else(resolve_iteration_type(yield_type, nullptr), yield_type),
                          .return_type = or_else(resolve_iteration_type(return_type, nullptr), return_type),
                          .next_type = next_type};
}

Type* IterationTypes::get_type(IterationTypeKind type_kind) {
    switch (type_kind) {
        case IterationTypeKindYield: return yield_type;
        case IterationTypeKindReturn: return return_type;
        case IterationTypeKindNext: return next_type;
    }
    panic(Str("Unhandled case in getType(IterationTypeKind)"));
}

Unfinished::Unfinished(Checker* c) : c(c) { c->unfinished++, c->lazy_work++; }

Unfinished::~Unfinished() { c->unfinished--; }

bool CacheHashKey::is_zero() { return *this == CacheHashKey(); }

static void write_type_reference(KeyBuilder& b, Type* ref, Slice<Type*>& type_parameters) {
    b.write_type(ref->target());
    for (auto t : ref->as_type_reference()->resolved_type_arguments) {
        if (t->flags_ & TypeFlagsTypeParameter) {
            auto index = Slices::index(type_parameters, t);
            if (index < 0) {
                index = len(type_parameters);
                type_parameters.push(t);
            }
            b.write_byte('=');
            b.write_int(index);
        } else if (!t->checker->could_contain_type_variables(t)) {
            b.write_byte('-');
            b.write_type(t);
        } else {
            b.write_byte('<');
            write_type_reference(b, t, type_parameters);
            b.write_byte('>');
        }
    }
}

void KeyBuilder::write_generic_type_references(Type* source, Type* target) {
    Temp<Type*, 8> room;
    auto type_parameters = room.list();
    write_type_reference(*this, source, type_parameters);
    write_byte(',');
    write_type_reference(*this, target, type_parameters);
}

bool is_type_reference_with_generic_arguments(Type* t, int max_depth, bool ignore_constraints, bool* constrained) {
    if (!is_non_deferred_type_reference(t)) return false;
    for (auto t3 : t->checker->get_type_arguments(t)) {
        if (t3->flags_ & TypeFlagsTypeParameter) {
            if (!ignore_constraints && t3->checker->get_constraint_of_type_parameter(t3)) *constrained = true;
            continue;
        }
        if (!t3->checker->could_contain_type_variables(t3)
            || max_depth > 0
                && is_type_reference_with_generic_arguments(t3, max_depth - 1, ignore_constraints, constrained)) {
            continue;
        }
        return false;
    }
    return true;
}

WideningContext* WideningContext::get_child_context(Str property_name) {
    if (auto cached = child_contexts[property_name]; cached) return cached;
    auto result = create(WideningContext{.parent = this, .property_name = property_name});
    if (child_contexts == nullptr) child_contexts = make_map<Str, WideningContext*>();
    child_contexts.set(property_name, result);
    return result;
}

struct TupleNormalizer {
    P<Checker> c{};
    List<Type*, 16> types;
    List<TupleElementInfo, 16> infos;
    int last_required_index{};
    int first_rest_index{};
    int last_optional_or_rest_index{};
    bool normalize(Checker* c, Slice<Type*> element_types, Slice<TupleElementInfo> element_infos) {
        this->c = c;
        last_required_index = -1;
        first_rest_index = -1;
        last_optional_or_rest_index = -1;
        for (auto [i, t] : enumerate(element_types)) {
            if (auto info = element_infos[i]; info.flags & ElementFlagsVariadic) {
                if (t->flags_ & TypeFlagsAny) {
                    add(t,
                        TupleElementInfo{.flags = ElementFlagsRest, .labeled_declaration = info.labeled_declaration});
                } else if (some_contained_type(t, [&](Type* t) {
                               return (t->flags_ & TypeFlagsInstantiableNonPrimitive) || c->is_generic_mapped_type(t);
                           })) {
                    add(t, info);
                } else if (is_tuple_type(t)) {
                    auto spread_types = c->get_element_types(t);
                    if (len(spread_types) + len(this->types) >= 10000) {
                        if (c->current_node) {
                            auto message = is_part_of_type_node(c->current_node)
                                ? Type_produces_a_tuple_type_that_is_too_large_to_represent
                                : Expression_produces_a_tuple_type_that_is_too_large_to_represent;
                            c->error(c->current_node, message, nullptr);
                        }
                        return false;
                    }
                    auto spread_infos = t->target_tuple_type()->element_infos;
                    for (auto [j, s] : enumerate(spread_types)) add(s, spread_infos[j]);
                } else {
                    Type* s = c->is_array_like_type(t) ? c->get_index_type_of_type(t, c->number_type) : nullptr;
                    if (!s) s = c->error_type;
                    add(s,
                        TupleElementInfo{.flags = ElementFlagsRest, .labeled_declaration = info.labeled_declaration});
                }
            } else {
                add(t, info);
            }
        }
        for (int i = 0; i < last_required_index; ++i)
            if (infos[i].flags & ElementFlagsOptional) infos[i].flags = ElementFlagsRequired;
        if (first_rest_index >= 0 && first_rest_index < last_optional_or_rest_index) {
            List<Type*, 16> types;
            for (auto i = first_rest_index; i <= last_optional_or_rest_index; ++i) {
                auto t = this->types[i];
                if (infos[i].flags & ElementFlagsVariadic) t = c->get_indexed_access_type(t, c->number_type);
                types.push(t);
            }
            this->types[first_rest_index] = c->get_union_type(types);
            this->types.cut(first_rest_index + 1, last_optional_or_rest_index + 1);
            infos.cut(first_rest_index + 1, last_optional_or_rest_index + 1);
        }
        return true;
    }

    void add(Type* t, TupleElementInfo info) {
        if (info.flags & ElementFlagsRequired) last_required_index = len(types);
        if ((info.flags & ElementFlagsRest) && first_rest_index < 0) first_rest_index = len(types);
        if (info.flags & (ElementFlagsOptional | ElementFlagsRest)) last_optional_or_rest_index = len(types);
        types.push(c->add_optionality_ex(t, true, (info.flags & ElementFlagsOptional) != ElementFlags(0)));
        infos.push(info);
    }
};

struct ObjectLiteralDiscriminator : Discriminator {
    P<Checker> c{};
    Slice<Node*> props{};
    Slice<Symbol*> members{};
    int len_() { return len(props) + len(members); }

    Str name(int index) {
        if (index < len(props)) return props[index]->symbol()->name();
        return members[index - len(props)]->name();
    }

    bool matches(int index, Type* t) {
        Type* prop_type{};
        if (index < len(props)) {
            auto prop = props[index];
            if (is_property_assignment(prop) || is_jsx_attribute(prop))
                if (auto initializer = prop->initializer())
                    prop_type = c->get_context_free_type_of_expression(prop->initializer());
                else prop_type = c->true_type;
            else prop_type = c->get_context_free_type_of_expression(prop->name());
        } else {
            prop_type = c->undefined_type;
        }
        for (auto s : prop_type->distributed())
            if (c->is_type_assignable_to(s, t)) return true;
        return false;
    }
};

}
