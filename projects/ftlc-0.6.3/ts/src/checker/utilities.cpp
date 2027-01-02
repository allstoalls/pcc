// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Checker {
int compare_types_with_equal_flags(Type* t1, Type* t2) {
    if (auto c = compare_type_names(t1, t2); c != 0) return c;
    if (t1->flags_ & TypeFlagsObject) {
        if ((t1->object_flags_ & ObjectFlagsInstantiationExpressionType)
            && (t2->object_flags_ & ObjectFlagsInstantiationExpressionType)) {
            auto declaration1 = t1->symbol_ ? first_or_nil(t1->symbol_->declarations()) : nullptr;
            auto declaration2 = t2->symbol_ ? first_or_nil(t2->symbol_->declarations()) : nullptr;
            if (auto c = t1->checker->compare_nodes(declaration1, declaration2); c != 0) return c;
            if (auto c = t1->checker->compare_nodes(t1->as_instantiation_expression_type()->node,
                                                    t2->as_instantiation_expression_type()->node);
                c != 0)
                return c;
        } else if (auto c = t1->checker->compare_symbols(t1->symbol_, t2->symbol_); c != 0) {
            return c;
        }
        if ((t1->object_flags_ & ObjectFlagsReference) && (t2->object_flags_ & ObjectFlagsReference)) {
            auto r1 = t1->as_type_reference();
            auto r2 = t2->as_type_reference();
            if ((r1->target_->object_flags_ & ObjectFlagsTuple) && (r2->target_->object_flags_ & ObjectFlagsTuple)) {
                if (auto c = compare_tuple_types(r1->target_->as_tuple_type(), r2->target_->as_tuple_type()); c != 0)
                    return c;
            }
            if (!r1->node && !r2->node) {
                if (auto c = compare_type_lists(t1->as_type_reference()->resolved_type_arguments,
                                                t2->as_type_reference()->resolved_type_arguments);
                    c != 0)
                    return c;
            } else {
                if (auto c = t1->checker->compare_nodes(r1->node, r2->node); c != 0) return c;
                if (auto c = compare_type_mappers(t1->as_object_type()->mapper_, t2->as_object_type()->mapper_); c != 0)
                    return c;
            }
        } else if (t1->object_flags_ & ObjectFlagsReference) {
            return -1;
        } else if (t2->object_flags_ & ObjectFlagsReference) {
            return 1;
        } else {
            if (auto c = int(t1->object_flags_ & ObjectFlagsObjectTypeKindMask)
                    - int(t2->object_flags_ & ObjectFlagsObjectTypeKindMask);
                c != 0)
                return c;
            if (t1->object_flags_ & ObjectFlagsReverseMapped) {
                auto r1 = t1->as_reverse_mapped_type();
                auto r2 = t2->as_reverse_mapped_type();
                if (auto c = compare_types(r1->source, r2->source); c != 0) return c;
                if (auto c = compare_types(r1->mapped_type, r2->mapped_type); c != 0) return c;
                if (auto c = compare_types(r1->constraint_type, r2->constraint_type); c != 0) return c;
            }
            auto m1 = t1->as_object_type()->mapper_;
            auto m2 = t2->as_object_type()->mapper_;
            if (t1->object_flags_ & ObjectFlagsMapped) {
                if (m1) m1 = cast_type_mapper<CompositeTypeMapper>(m1, TypeMapperKindComposite)->m2;
                if (m2) m2 = cast_type_mapper<CompositeTypeMapper>(m2, TypeMapperKindComposite)->m2;
            }
            if (auto c = compare_type_mappers(m1, m2); c != 0) return c;
        }
    } else if (t1->flags_ & TypeFlagsUnion) {
        auto o1 = t1->as_union_type()->origin;
        if (auto o2 = t2->as_union_type()->origin; !o1 && !o2) {
            if (auto c = compare_type_lists(t1->types(), t2->types()); c != 0) return c;
        } else if (!o1) {
            return 1;
        } else if (!o2) {
            return -1;
        } else {
            if (auto c = compare_types(o1, o2); c != 0) return c;
        }
    } else if (t1->flags_ & TypeFlagsIntersection) {
        if (auto c = compare_type_lists(t1->types(), t2->types()); c != 0) return c;
    } else if (t1->flags_ & (TypeFlagsEnum | TypeFlagsEnumLiteral | TypeFlagsUniqueESSymbol | TypeFlagsTypeParameter)) {
        if (auto c = t1->checker->compare_symbols(t1->symbol_, t2->symbol_); c != 0) return c;
    } else if (t1->flags_ & TypeFlagsStringLiteral) {
        if (auto c = Strings::compare(as<Str>(t1->as_literal_type()->value), as<Str>(t2->as_literal_type()->value));
            c != 0)
            return c;
    } else if (t1->flags_ & TypeFlagsNumberLiteral) {
        if (auto c = Cmp::compare(as<JsNum::Number>(t1->as_literal_type()->value),
                                  as<JsNum::Number>(t2->as_literal_type()->value));
            c != 0)
            return c;
    } else if (t1->flags_ & TypeFlagsBigIntLiteral) {
        if (auto c = get_big_int_literal_value(t1).compare(get_big_int_literal_value(t2)); c != 0) return c;
    } else if (t1->flags_ & TypeFlagsBooleanLiteral) {
        auto b1 = as<bool>(t1->as_literal_type()->value);
        auto b2 = as<bool>(t2->as_literal_type()->value);
        if (b1 != b2) return b1 ? 1 : -1;
    } else if (t1->flags_ & TypeFlagsIndex) {
        if (auto c = compare_types(t1->as_index_type()->target_, t2->as_index_type()->target_); c != 0) return c;
        if (auto c = int(t1->as_index_type()->index_flags) - int(t2->as_index_type()->index_flags); c != 0) return c;
    } else if (t1->flags_ & TypeFlagsIndexedAccess) {
        if (auto c =
                compare_types(t1->as_indexed_access_type()->object_type, t2->as_indexed_access_type()->object_type);
            c != 0)
            return c;
        if (auto c = compare_types(t1->as_indexed_access_type()->index_type, t2->as_indexed_access_type()->index_type);
            c != 0)
            return c;
    } else if (t1->flags_ & TypeFlagsConditional) {
        if (auto c = t1->checker->compare_nodes(t1->as_conditional_type()->root->node->as_node(),
                                                t2->as_conditional_type()->root->node->as_node());
            c != 0) {
            return c;
        }
        if (auto c = compare_type_mappers(t1->as_conditional_type()->mapper_, t2->as_conditional_type()->mapper_);
            c != 0)
            return c;
    } else if (t1->flags_ & TypeFlagsSubstitution) {
        if (auto c = compare_types(t1->as_substitution_type()->base_type, t2->as_substitution_type()->base_type);
            c != 0)
            return c;
        if (auto c = compare_types(t1->as_substitution_type()->constraint, t2->as_substitution_type()->constraint);
            c != 0)
            return c;
    } else if (t1->flags_ & TypeFlagsTemplateLiteral) {
        if (auto c = Slices::compare(t1->as_template_literal_type()->texts, t2->as_template_literal_type()->texts);
            c != 0)
            return c;
        if (auto c = compare_type_lists(t1->as_template_literal_type()->types_, t2->as_template_literal_type()->types_);
            c != 0)
            return c;
    } else if (t1->flags_ & TypeFlagsStringMapping) {
        if (auto c = compare_types(t1->as_string_mapping_type()->target_, t2->as_string_mapping_type()->target_);
            c != 0)
            return c;
    }
    return int(t1->id) - int(t2->id);
}

int compare_type_names(Type* t1, Type* t2) {
    auto s1 = get_type_name_symbol(t1);
    auto s2 = get_type_name_symbol(t2);
    if (s1 == s2) return compare_type_lists(TypeAlias::type_arguments(t1->alias), TypeAlias::type_arguments(t2->alias));
    if (!s1) return 1;
    if (!s2) return -1;
    if (auto c = Strings::compare(s1->name(), s2->name()); c != 0) return c;
    return t1->checker->compare_symbols(s1, s2);
}

struct TemporaryPropertyCounts {
    Slice<PropertyCount> entries{};
    HashMap<Str, i32> indices{};
    P<TemporaryPropertyCounts> next{};
    void add(Str name, Symbol* property) {
        if (auto [i, ok] = indices.find(name); ok) {
            ++entries[i].count;
            if (entries[i].property != property) entries[i].property = nullptr;
            return;
        }
        add_new(name, property);
    }

    void add_new(Str name, Symbol* property) {
        if (indices == nullptr) indices = make_map<Str, i32>();
        indices.set(name, i32(len(entries)));
        entries.push(PropertyCount{.name = name, .count = 1, .property = property});
    }

    int size() { return len(entries); }

    void clear() {
        ::clear(entries);
        entries = entries.to(0);
        ::clear(indices);
    }
};

bool contains_non_missing_undefined_type(Checker* c, Type* t) {
    Type* candidate = t->flags_ & TypeFlagsUnion ? t->as_union_type()->types_[0].get() : t;
    return (candidate->flags_ & TypeFlagsUndefined) && candidate != c->missing_type;
}

}
