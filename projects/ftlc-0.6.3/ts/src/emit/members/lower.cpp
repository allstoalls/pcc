// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

bool stands_alone(Node* n) {
    Node* place = n;
    bool is_accessed = false, is_callee = false;
    for (Node* child = n; place = child->parent, !is_callee; child = place) {
        bool is_access = is_tagged_template_expression(place)
            || (is_property_access_expression(place) || is_element_access_expression(place))
                && place->expression() == child;
        is_accessed |= is_access;
        is_callee = is_new_expression(place) && place->expression() == child;
        if (!is_access && !is_as_expression(place) && !is_satisfies_expression(place) && !is_non_null_expression(place)
            && place->kind != KindTypeAssertionExpression && !is_expression_with_type_arguments(place)
            && !is_parenthesized_expression(place))
            break;
    }
    for (;; n = n->expression()) {
        if (n->flags & NodeFlagsOptionalChain) return false;
        switch (n->kind) {
            case KindNumericLiteral: return !is_accessed;
            case KindCallExpression:
                if (is_callee) return false;
                continue;
            case KindPropertyAccessExpression: case KindElementAccessExpression: continue;
            case KindIdentifier: case KindThisKeyword: case KindSuperKeyword: case KindStringLiteral:
            case KindNoSubstitutionTemplateLiteral: case KindTemplateExpression: case KindArrayLiteralExpression:
            case KindTrueKeyword: case KindFalseKeyword: case KindNullKeyword: return true;
            default: return false;
        }
    }
}

Str held(Node* n) {
    Str name = reserve(n);
    if (!reserved.has(n)) return name;
    before(at(n), "(" + name + " = ");
    after(n->end(), ")");
    return name;
}

Str reserve(Node* n) {
    if (reserved.has(n)) return reserved[n];
    auto inner = skip_outer_expressions(n, OEKAll);
    if (inner->kind == KindSuperKeyword) return "super";
    if (inner->kind == KindThisKeyword) return this_name == "" ? Str("this") : this_name;
    if (is_identifier(inner)) {
        auto to = rename(inner);
        return to == "" ? inner->text() : to;
    }
    return reserved.ref(n) = variable();
}

Symbol* resolved(Node* n) {
    if (auto symbol = c->get_resolved_symbol_or_nil(n)) return symbol;
    auto is_shared = [](Node* n) { return (n->flags & NodeFlagsClaimed) != 0; };
    if (options->no_check == TSTrue || !program->types_checked || find_ancestor(n, is_shared))
        c->check_expression_cached(n);
    return c->get_resolved_symbol_or_nil(n);
}

Str constant(Node* n) {
    if (options->get_isolated_modules() || !is_property_access_expression(n) && !is_element_access_expression(n))
        return "";
    if (is_element_access_expression(n)
        && !is_string_literal_like(n->as_element_access_expression()->argument_expression))
        return "";
    auto member = resolved(n);
    if (!member || !(member->flags() & SymbolFlagsEnumMember) || !member->value_declaration()
        || !has_modifier(member->value_declaration()->parent, ModifierFlagsConst))
        return "";
    auto value = c->get_enum_member_value(member->value_declaration()).value;
    if (value == nullptr) return "";
    bool is_string = is<Str>(value);
    Str written = Evaluator::any_to_string(value);
    if (is_string) written = quoted(written);
    if (options->remove_comments != TSTrue)
        written = written + " /* " + Strings::replace_all(text(n), "*/", "*_/") + " */";
    bool is_accessed = is_property_access_expression(n->parent) && !is_string || Strings::has_prefix(written, "-");
    return is_accessed ? "(" + written + ")" : written;
}

void visit_callee(Node* n) {
    auto e = n->kind == KindTaggedTemplateExpression ? n->as_tagged_template_expression()->tag.get() : n->expression();
    if (auto inner = skip_outer_expressions(e, OEKAll); inner != e && inner->flags & NodeFlagsOptionalChain
        && target < ScriptTargetES2020 && !is_call_expression(inner))
        refuse(e, "(a?.b)() for a target before ES2020");
    if (is_identifier(e)) reference(e, !is_new_expression(n));
    else visit(e);
}

void visit_call(Node* n) {
    if (auto value = constant(n); value != "") return replace(n, value);
    if (n->flags & NodeFlagsOptionalChain && target < ScriptTargetES2020) return visit_optional(n);
    if (is_lost_private(n)) {
        if (n->flags & NodeFlagsOptionalChain || get_assignment_target(n))
            return refuse(n, "such a use of a private name for a target before ES2022");
        Node* whole = n;
        while (is_access_expression(whole->parent) && whole->parent->expression() == whole) whole = whole->parent;
        bool is_callee = is_new_expression(whole->parent) && whole->parent->expression() == whole;
        int slot = change(at(n), n->end());
        auto all = private_get(n->name(), joined(part(n->expression())));
        if (is_tagged_template_expression(n->parent)) add(all, ".bind(" + held(n->expression()) + ")");
        edits[slot].pieces = is_callee ? joined("(", all, ")") : all;
    }
    if (is_property_access_expression(n)) return visit(n->expression());
    if (is_element_access_expression(n)) {
        visit(n->expression());
        return visit(n->as_element_access_expression()->argument_expression);
    }
    erase_types(n->type_argument_list());
    if (auto e = is_call_expression(n) ? n->expression() : nullptr; e
        && (is_lost_private(e)
            || is_awaited && is_property_access_expression(e) && e->expression()->kind == KindSuperKeyword)) {
        after(e->end(), ".call");
        Str object = is_lost_private(e) ? reserve(e->expression()) : Str("this");
        after(n->argument_list()->pos(), len(n->arguments()) ? object + ", " : object);
        visit_callee(n);
        if (is_lost_private(e)) held(e->expression());
        return visit_all(n->argument_list());
    }
    if (is_tagged_template_expression(n)) {
        visit_callee(n);
        return visit(n->as_tagged_template_expression()->template_);
    }
    if (!is_import_call(n)) {
        visit_callee(n);
        return visit_all(n->argument_list());
    }
    auto from = len(n->arguments()) ? n->arguments()[0] : nullptr;
    if (!from) return;
    bool is_literal = is_string_literal_like(from);
    if (!has_require) {
        if (is_literal) return change(at(from), from->end(), specifier(from)), void();
        if (options->rewrite_relative_import_extensions == TSTrue
            && options->disable_dynamic_import_extension_rewriting != TSTrue) {
            before(at(from), helper("__rewriteRelativeImportExtension") + "(");
            after(from->end(), options->jsx == JsxEmitPreserve ? Str(", true)") : Str(")"));
        }
        return visit_all(n->argument_list());
    }
    Str star = helper("__importStar");
    if (is_literal)
        change(at(n), n->end(), "Promise.resolve().then(() => " + star + "(require(", specifier(from), ")))");
    else {
        change(at(n), n->end(), "Promise.resolve(`${", part(from), "}`).then(s => " + star + "(require(s)))");
        visit(from);
    }
}

void visit_optional(Node* n) {
    if (n->parent->kind == KindDeleteExpression) refuse(n, "delete with ?. for a target before ES2020");
    Node* link = n;
    auto inside = [](Node* n) -> Node* {
        return is_tagged_template_expression(n) ? n->as_tagged_template_expression()->tag.get() : n->expression();
    };
    while (is_non_null_expression(link) || !link->question_dot_token()) link = inside(link);
    auto left = inside(link);
    int slot = change(at(n), n->end()), tail = link->question_dot_token()->end();
    auto written = part(left);
    bool is_call = is_call_expression(link);
    auto method = skip_outer_expressions(left, OEKAll);
    bool is_method = is_call && (is_property_access_expression(method) || is_element_access_expression(method));
    Str object = is_method ? reserve(method->expression()) : Str(), value = held(left);
    if (is_method && !(method->flags & NodeFlagsOptionalChain)) held(method->expression());
    if (object == "super") object = "this";
    bool is_property = is_call && object == "" && is_identifier(left) && Strings::contains(value, ".");
    Str use = is_property ? "(0, " + value + ")"
        : object == ""    ? value
                          : value + ".call(" + object + (len(link->arguments()) ? Str(", ") : Str(""));
    if (is_property_access_expression(link)) use = use + ".";
    if (is_call) erase_types(link->type_argument_list());
    int open = is_call && link->type_argument_list() ? closing(link->type_argument_list()) : next(tail);
    if (object != "") tail = next(open) + 1;
    for (auto part = link == n ? link : inside(n);; part = inside(part)) {
        if (part != n && reserved.has(part)) use = "(" + reserved[part] + " = " + use, after(part->end(), ")");
        if (part == link) break;
    }
    edits[slot].pieces =
        joined("(", written, " === null || " + value + " === void 0 ? void 0 : " + use, range(tail, n->end()), ")");
    visit(left);
    if (is_call) visit_all(link->argument_list());
    if (is_element_access_expression(link)) visit(link->as_element_access_expression()->argument_expression);
    for (auto rest = n; rest != link; rest = inside(rest))
        if (is_call_expression(rest)) erase_types(rest->type_argument_list()), visit_all(rest->argument_list());
        else if (is_element_access_expression(rest)) visit(rest->as_element_access_expression()->argument_expression);
        else if (is_non_null_expression(rest)) remove(rest->expression()->end(), rest->end());
        else if (is_tagged_template_expression(rest)) refuse(rest, "tagged templates in ?. for a target before ES2020");
}

Tup2<Str, Str> using_around(bool is_async) {
    environment = unique("env");
    Str error = unique("e"), dispose = helper("__disposeResources") + "(" + environment + ");",
        result = is_async ? unique("result") : Str();
    if (is_async)
        dispose = "const " + result + " = " + dispose + " if (" + result
            + (is_awaited ? Str(") yield ") : Str(") await ")) + result + ";";
    return {"const " + environment + " = { stack: [], error: void 0, hasError: false }; try {",
            "} catch (" + error + ") { " + environment + ".error = " + error + "; " + environment
                + ".hasError = true; } finally { " + dispose + " }"};
}

void open_using(NodeList* list) {
    bool is_using = false, is_async = false;
    Node *first = nullptr, *last = nullptr;
    for (auto n : list->nodes) {
        if (!first && !is_prologue_directive(n) && !is_erased(n)) first = n;
        last = n;
        auto flags = is_variable_statement(n) ? n->as_variable_statement()->declaration_list->flags : NodeFlagsNone;
        is_using |= bool(flags & NodeFlagsUsing);
        is_async |= flags & NodeFlagsUsing && flags & NodeFlagsConst;
    }
    if (!is_using || target >= ScriptTargetESNext) return;
    if (first->parent == file) return refuse(first, "using at the top of a file for this target");
    auto [open, close] = using_around(is_async);
    before(at(first), open + "\n" + indent(first));
    after(last->end(), "\n" + indent(first) + close);
}

void visit_using(Node* list) {
    auto declarations = declarations_of(list);
    if (!len(declarations)) return;
    change(at(list), at(declarations[0]), "const ");
    for (auto d : declarations) {
        if (auto type = d->type()) remove(d->name()->end(), type->end());
        if (!d->initializer()) continue;
        int slot = change(at(d->initializer()), d->initializer()->end());
        Str whole = resource(list, "");
        edits[slot].pieces = joined(whole.to(Strings::last_index_byte(whole, ',')), part(d->initializer()),
                                    whole.from(Strings::last_index_byte(whole, ',')));
        visit(d->initializer());
    }
}

Pieces without_rest(Node* pattern, Str value) {
    auto elements = pattern->elements();
    Node* rest = elements[len(elements) - 1];
    Pieces all;
    Slice<Str> keys;
    if (len(elements) > 1)
        all = joined("{ ", range(at(elements[0]), elements[len(elements) - 2]->end()), " } = " + value + ", ");
    for (auto e : elements.to(len(elements) - 1)) {
        auto name = e->name(),
             key = e->as_binding_element()->property_name ? e->as_binding_element()->property_name.get() : name;
        if (is_computed_property_name(key)) refuse(key, "such an object rest for a target before ES2018");
        else keys.push(quoted(key->text()));
        visit_name(name);
        visit(e->initializer());
    }
    add(all, rest->name()->text() + " = " + helper("__rest") + "(" + value + ", [" + Strings::join(keys, ", ") + "])");
    return all;
}

Pieces open_awaiter(Node* n) {
    auto list = n->function_like_data()->parameters;
    bool is_arrow = is_arrow_function(n);
    auto is_simple = [&](Node* p) { return (is_identifier(p->name()) || has_rest(p->name())) && !p->initializer(); };
    Str object = !is_arrow                            ? Str("this")
        : this_name != ""                             ? this_name
        : get_this_container(n, false, false) == file ? Str("void 0")
                                                      : Str("this"),
        given = "void 0";
    Pieces moved;
    if (!every<Node*>(list->nodes, is_simple)) {
        Slice<Str> outer;
        for (auto p : list->nodes) {
            if (p->initializer() || p->as_parameter_declaration()->dot_dot_dot_token) break;
            outer.push(unique(is_identifier(p->name()) ? p->name()->text() : Str("_")));
        }
        if (is_arrow && len(outer) < len(list->nodes)) outer.push("..." + unique("args"));
        Str names = Strings::join(outer, ", ");
        given = is_arrow ? "[" + names + "]" : Str("arguments");
        moved = joined(take(list->pos(), list->end()));
        edits[len(edits) - 1].pieces = joined(names);
    }
    return joined(helper("__awaiter") + "(" + object + ", " + given + ", void 0, function* (", moved, ") ");
}

void visit_object(Node* n) {
    auto properties = n->properties();
    bool has_spread = Core::some(properties, is_spread_assignment);
    if (has_spread && target < ScriptTargetES2018 && get_assignment_target(n))
        refuse(n, "object rest for a target before ES2018");
    else if (has_spread && target < ScriptTargetES2018) {
        int slot = change(at(n), n->end());
        Pieces all;
        for (int i = 0; i < len(properties);) {
            int from = i;
            while (i < len(properties) && !is_spread_assignment(properties[i])) i++;
            if (i > from) {
                auto some = joined("{ ", range(at(properties[from]), properties[i - 1]->end()), " }");
                all = len(all) ? joined("Object.assign(", all, ", ", some, ")") : some;
            }
            if (i == len(properties)) break;
            if (!len(all)) add(all, "{}");
            all = joined("Object.assign(", all, ", ", part(properties[i++]->expression()), ")");
        }
        edits[slot].pieces = all;
    }
    for (auto p : properties) visit(p);
}

Slice<Str> exported_as(Node* id) {
    if (!is_commonjs || !is_identifier(id) || !exports.has(id->text())) return nullptr;
    auto is_of_file = [&](Node* d) { return get_enclosing_block_scope_container(d) == file; };
    if (!Core::some(c->get_resolved_symbol(id)->declarations(), is_of_file)) return nullptr;
    Str place = rename(id);
    return Core::filter(exports[id->text()], [&](Str as) { return "exports." + as != place; });
}

void visit_assignment(Node* n) {
    auto b = n->as_binary_expression();
    Node *left = b->left, *right = b->right;
    auto op = b->operator_token->kind;
    if (is_private_identifier(left) && target < ScriptTargetES2022) {
        auto p = private_of(left);
        change(at(n), at(right), helper("__classPrivateFieldIn") + "(" + (p ? p->state : Str()) + ", ");
        return after(n->end(), ")"), visit(right);
    }
    if (is_assignment_operator(op) && change_private(n, left, op, right)) return;
    if (is_assignment_operator(op) && is_commonjs && len(exports)) {
        if (auto as = exported_as(left); len(as)) before(at(n), assign_to(as, ""));
        else if (left->kind == KindArrayLiteralExpression || left->kind == KindObjectLiteralExpression) {
            Str more;
            each_target(left, [&](Node* id) {
                if (auto as = exported_as(id); len(as)) more = more + ", " + assign_to(as, current(id->text(), id));
            });
            Node* outer = n->parent;
            while (is_parenthesized_expression(outer)) outer = outer->parent;
            if (more != "" && is_expression_statement(outer)) before(at(n), "("), after(n->end(), more + ")");
            else if (more != "") {
                Str value = variable();
                before(at(n), "(" + value + " = "), after(n->end(), more + ", " + value + ")");
            }
        }
    }
    if (is_logical_or_coalescing_assignment_operator(op) && target < ScriptTargetES2021) {
        Str sign = op == KindQuestionQuestionEqualsToken ? Str("??")
            : op == KindBarBarEqualsToken                ? Str("||")
                                                         : Str("&&");
        int slot = change(at(n), n->end());
        auto first = part(left);
        Str again;
        left = skip_outer_expressions(left, OEKAll);
        bool is_access = is_property_access_expression(left) || is_element_access_expression(left);
        if (Node* object = is_access ? left->expression() : nullptr;
            object && object != skip_outer_expressions(object, OEKAll))
            reserved.set(object, variable());
        if (is_property_access_expression(left)) again = held(left->expression()) + "." + left->name()->text();
        else if (is_element_access_expression(left)) {
            Str object = held(left->expression());
            Node* key = left->as_element_access_expression()->argument_expression;
            again =
                object + "[" + (is_string_literal_like(key) || is_numeric_literal(key) ? text(key) : held(key)) + "]";
        } else again = held(left);
        if (sign == "??" && target < ScriptTargetES2020) {
            bool is_name = is_identifier(left);
            Str value = is_name ? again : variable();
            edits[slot].pieces =
                joined(is_name ? Str("(") : "((" + value + " = ", first, is_name ? Str(" !== null") : Str(") !== null"),
                       " && " + value + " !== void 0 ? " + value + " : (" + again + " = ", part(right), "))");
        } else edits[slot].pieces = joined("(", first, " " + sign + " (" + again + " = ", part(right), "))");
    } else if (op == KindQuestionQuestionToken && target < ScriptTargetES2020) {
        int slot = change(at(n), n->end());
        auto first = part(left);
        Str value = held(left);
        edits[slot].pieces =
            joined("(", first, " !== null && " + value + " !== void 0 ? " + value + " : ", part(right), ")");
        if (is_identifier(left)) return visit(left), visit(right);
    } else if (op == KindAsteriskAsteriskToken && target < ScriptTargetES2016)
        change(at(n), n->end(), "Math.pow(", part(left), ", ", part(right), ")");
    else if (op == KindAsteriskAsteriskEqualsToken && target < ScriptTargetES2016)
        refuse(n, "**= for a target before ES2016");
    visit(b->left);
    visit(right);
}

void visit_update(Node* n) {
    bool is_prefix = is_prefix_unary_expression(n);
    auto op = is_prefix ? n->as_prefix_unary_expression()->operator_ : n->as_postfix_unary_expression()->operator_;
    Node* operand = is_prefix ? n->as_prefix_unary_expression()->operand : n->as_postfix_unary_expression()->operand;
    if (op == KindPlusPlusToken || op == KindMinusMinusToken)
        if (change_private(n, operand, op, nullptr)) return;
        else if (auto as = exported_as(operand); len(as)) {
            Str name = current(operand->text(), operand), to = assign_to(as, "");
            if (is_prefix) before(at(n), "(" + to), after(n->end(), ")");
            else if (is_expression_statement(n->parent)) before(at(n), to + "("), after(n->end(), ", " + name + ")");
            else {
                Str value = variable();
                before(at(n), "(" + to + "(" + value + " = ");
                after(n->end(), ", " + name + "), " + value + ")");
            }
        }
    visit(operand);
}
