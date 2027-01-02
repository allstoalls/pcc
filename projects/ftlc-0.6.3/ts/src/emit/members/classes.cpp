// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

void visit_class(Node* n) {
    Class k{n};
    auto data = n->class_like_data();
    bool is_expression = is_class_expression(n), is_legacy = options->experimental_decorators == TSTrue;
    bool exports_it = is_exported(n), is_default = has_modifier(n, ModifierFlagsDefault);
    k.step = step(n), k.line = "\n" + indent(n) + k.step;
    k.is_decorated =
        is_legacy && node_is_decorated(true, n, n->parent, nullptr) || is_legacy && is_class_declaration(n) && [&] {
            auto constructor = find_constructor_declaration(n);
            return constructor
                && Core::some(constructor->parameters(), [](Node* p) { return len(p->decorators()) > 0; });
        }();
    if (!is_legacy && target < Core::ScriptTargetESNext
        && (len(n->decorators())
            || Core::some<Node*>(data->members->nodes, [](Node* m) { return len(m->decorators()) > 0; })))
        refuse(n, "decorators without --experimentalDecorators for a target before ESNext");
    bool moves_statics = Core::some<Node*>(data->members->nodes, [&](Node* m) {
        return target < Core::ScriptTargetES2022
            && (is_class_static_block_declaration(m)
                || is_property_declaration(m) && Ast::is_static(m) && m->initializer()
                    && !has_modifier(m, is_not_there));
    });
    bool has_decorators = is_legacy && Core::some<Node*>(data->members->nodes, [](Node* m) {
                              return len(m->decorators()) > 0
                                  || Core::some(is_function_like(m) ? m->parameters() : Slice<Node*>(),
                                                [](Node* p) { return len(p->decorators()) > 0; });
                          });
    k.name = is_expression && !n->name() ? Str() : name_of(n);
    bool has_privates = target < Core::ScriptTargetES2022 && Core::some<Node*>(data->members->nodes, [](Node* m) {
                            return m->name() && is_private_identifier(m->name());
                        });
    int wrap = is_expression ? before(at(n)) : -1, wrap_end = is_expression ? after(n->end()) : -1;
    bool is_wrapped = is_expression && target < Core::ScriptTargetES2022
        && (has_privates || moves_statics || !keeps_fields && Core::some<Node*>(data->members->nodes, [&](Node* m) {
                          return is_property_declaration(m) && is_computed_property_name(m->name())
                              && (m->initializer() || defines_fields);
                      }));
    Str own_name = k.name;
    if (is_wrapped) k.name = variable();
    bool exports_later =
        is_default && moves_statics && !exports_it && !k.is_decorated && n->name();
    int from = at(n),
        keyword = len(n->modifier_nodes()) ? next(n->modifier_nodes()[len(n->modifier_nodes()) - 1]->end()) : from,
        head = -1;
    if (k.is_decorated && !is_expression) head = change(from, keyword);
    else if (len(n->modifier_nodes())) {
        if (is_legacy || !len(n->decorators())) {
            bool keeps_export = has_modifier(n, ModifierFlagsExport) && !exports_it && !exports_later;
            change(from, keyword, !keeps_export ? Str("") : is_default ? Str("export default ") : Str("export "));
        } else visit_modifiers(n);
    }
    if (!n->name() && !is_expression && !k.is_decorated
        && (exports_it || moves_statics || has_decorators || has_privates))
        after(keyword + 5, " default_1");
    if (is_wrapped && !n->name() && is_variable_declaration(n->parent))
        after(keyword + 5, " " + n->parent->name()->text());
    erase_types(data->type_parameters);
    if (data->heritage_clauses)
        for (auto clause : data->heritage_clauses->nodes)
            if (clause->as_heritage_clause()->token == KindImplementsKeyword) remove(clause->pos(), clause->end());
            else visit_all(clause->as_heritage_clause()->types);
    auto base = get_class_extends_heritage_element(n);
    k.is_derived = base && skip_outer_expressions(base->expression(), OEKAll)->kind != KindNullKeyword;
    auto outer_decorated = decorated;
    auto outer_decorated_name = decorated_name, outer_decorated_class = decorated_class;
    if (k.is_decorated || is_wrapped) {
        decorated = c->get_symbol_of_declaration(n), decorated_class = own_name;
        decorated_name = is_wrapped ? k.name : Str();
    }
    int top = after(data->members->pos());
    if (has_privates) declare_privates(k, own_name);
    for (auto m : data->members->nodes)
        if (is_constructor_declaration(m) && m->body()) k.constructor = m;
    if (k.constructor)
        for (auto p : k.constructor->parameters())
            if (is_parameter_property_declaration(p, k.constructor) && is_identifier(p->name())) {
                Str name = p->name()->text();
                if (keeps_fields) add(k.fields, k.line + name + ";");
                add(k.assignments, len(k.assignments) ? k.line + k.step : Str());
                if (keeps_fields || !defines_fields) add(k.assignments, "this." + name + " = " + name + ";");
                else add(k.assignments, defined("this", quoted(name), name) + ";");
            }
    k.moves_fields = !keeps_fields && Core::some<Node*>(data->members->nodes, [](Node* m) {
        return is_property_declaration(m) && !Ast::is_static(m) && m->initializer() && !is_private_identifier(m->name())
            && !has_modifier(m, is_not_there | ModifierFlagsAccessor);
    });
    Slice<Node*> late;
    for (auto m : data->members->nodes) {
        if (is_legacy) {
            if (Ast::is_static(m)) late.push(m);
            else add(k.decorators, member_decorators(m, k));
        }
        if (m == k.constructor) continue;
        if (has_privates && m->name() && is_private_identifier(m->name()) && !is_property_declaration(m))
            visit_private_function(k, m);
        else if (is_property_declaration(m)) visit_property(k, m);
        else if (is_class_static_block_declaration(m)) {
            Node* body = m->as_class_static_block_declaration()->body;
            if (target >= Core::ScriptTargetES2022) visit_body(body);
            else {
                remove_node(m);
                add(k.statics,
                    joined(is_expression ? Str(", ") : "\n" + indent(n), "(() => ", range(at(body), body->end()),
                           is_expression ? Str(")()") : Str(")();")));
                Str outer = std::exchange(this_name, k.name);
                visit_body(body);
                this_name = outer;
            }
        } else if (is_erased(m)) m->kind == KindSemicolonClassElement ? void() : remove_node(m);
        else evaluate_keys(k, m->name()), visit(m);
    }
    for (auto m : late) add(k.decorators, member_decorators(m, k));
    if (k.constructor) visit_constructor(k, k.constructor);
    else if (len(k.assignments)) {
        Str inner = k.line + k.step;
        add(k.fields, k.line + "constructor() {" + (k.is_derived ? inner + "super(...arguments);" : Str()));
        add(k.fields, inner);
        add(k.fields, k.assignments);
        add(k.fields, k.line + "}");
    }
    if (len(k.keys) && target >= Core::ScriptTargetES2022) {
        auto block = joined(k.line + "static { ", std::exchange(k.keys, Pieces()), "; }");
        k.fields = k.constructor ? joined(block, k.fields) : joined(k.fields, block);
    }
    if (has_privates) privates.pop();
    Str alias = k.is_decorated ? decorated_name : Str();
    decorated = outer_decorated, decorated_class = outer_decorated_class;
    if (k.is_decorated || is_wrapped) decorated_name = outer_decorated_name;
    bool assigns_later = false;
    if (alias != "") {
        scope->names.push(alias);
        assigns_later =
            target >= Core::ScriptTargetES2022 && Core::some<Node*>(data->members->nodes, [](Node* m) {
                return is_class_static_block_declaration(m) || is_property_declaration(m) && Ast::is_static(m);
            });
        Str assigns = k.line + "static { " + alias + " = this; }";
        if (assigns_later) k.fields = keeps_fields ? joined(assigns, k.fields) : joined(k.fields, assigns);
    }
    edits[top].pieces = k.fields;
    if (is_expression) {
        if (!is_wrapped) return;
        edits[wrap].pieces = joined("(" + k.name + " = ");
        edits[wrap_end].pieces = joined(len(k.keys) ? Str(", ") : Str(), k.keys, k.statics, ", " + k.name + ")");
        return;
    }
    Str line = "\n" + indent(n);
    Pieces rest;
    if (len(containers)) exports_it ? add(rest, line + in_container(k.name) + " = " + k.name + ";") : void();
    else if (is_commonjs && n->parent == file && exports.has(k.name) && !(exports_it && is_default))
        for (auto as : exports[k.name]) add(rest, line + property_of("exports", as) + " = " + k.name + ";");
    if (len(k.keys)) add(rest, joined(line, k.keys, ";"));
    add(rest, k.statics);
    add(rest, k.decorators);
    if (exports_later) add(rest, line + "export default " + k.name + ";");
    if (k.is_decorated) {
        Str second = alias != "" ? alias + " = " : Str(), assigned = k.name + " = ";
        edits[head].pieces = joined("let " + k.name + " = " + (assigns_later ? Str() : second));
        if (len(containers) && exports_it) assigned = in_container(k.name) + " = " + assigned;
        else if (n->parent == file && !is_default) assigned = exports_of(k.name, assigned);
        k.metadata_of = nullptr;
        add(rest, joined(line, decorate_call(n->decorators(), k.constructor, assigned + second, k.name, k)));
        if (has_modifier(n, ModifierFlagsExport) && !exports_it)
            add(rest, line + (is_default ? "export default " + k.name + ";" : "export { " + k.name + " };")),
                is_still_module = true;
    }
    if (exports_it && is_default && !len(containers))
        add(rest, line + "exports.default = " + k.name + ";");
    if (len(rest)) after(n->end(), rest);
}

void evaluate_keys(Class& k, Node* name) {
    if (!len(k.keys) || !name || !is_computed_property_name(name)) return;
    before(at(name->expression()), "(", std::exchange(k.keys, Pieces()), ", ");
    after(name->expression()->end(), ")");
}

void visit_property(Class& k, Node* m) {
    auto name = m->name();
    auto init = m->initializer();
    auto p = m->as_property_declaration();
    bool is_static = Ast::is_static(m), is_private = is_private_identifier(name);
    auto lost = is_private && target < Core::ScriptTargetES2022 ? private_of(name) : nullptr;
    if (has_modifier(m, is_not_there)) {
        if (!has_modifier(m, ModifierFlagsAmbient)) keep_imports(m);
        return remove_node(m);
    }
    int from = at(m), name_at = at(name);
    int type_end = is_written(p->type) ? p->type->end() : m->postfix_token() ? m->postfix_token()->end() : name->end();
    bool is_accessor = has_modifier(m, ModifierFlagsAccessor);
    if (is_accessor && target < Core::ScriptTargetESNext) {
        if (target < Core::ScriptTargetES2022 || !is_identifier(name))
            return refuse(m, "accessor fields for this target");
        Str key = name->text(), storage = "#" + own(key + "_accessor_storage"),
            first = is_static ? Str("static ") : Str("");
        Str object = is_static && k.name != "" ? k.name : Str("this");
        bool is_moved = k.moves_fields && init && !is_static;
        int end = is_moved ? m->end() : m->end() - (src[m->end() - 1] == ';');
        after(end,
              ";" + k.line + first + "get " + key + "() { return " + object + "." + storage + "; }" + k.line + first
                  + "set " + key + "(value) { " + object + "." + storage + " = value; }");
        if (is_moved) {
            add(k.assignments,
                joined(len(k.assignments) ? k.line + k.step : Str(), "this." + storage + " = ", part(init), ";"));
            change(from, m->end(), storage);
        } else change(from, type_end, first + storage);
        return visit(init);
    }
    if (keeps_fields || is_accessor || is_private && !lost && (!init || is_static || !k.moves_fields)) {
        if (src[m->end() - 1] != ';') after(m->end(), ";");
        for (auto modifier : m->modifier_nodes())
            if (!(modifier_to_flag(modifier->kind) & (ModifierFlagsStatic | ModifierFlagsAccessor))
                && !(is_decorator(modifier) && options->experimental_decorators != TSTrue))
                remove(at(modifier), next(modifier->end()));
            else if (is_decorator(modifier)) visit(modifier->expression());
        evaluate_keys(k, name);
        if (is_computed_property_name(name)) visit(name->expression());
        if (type_end > name->end()) remove(name->end(), type_end);
        return visit(init);
    }
    if (!init && !lost && (!defines_fields || is_static)) return remove_node(m);
    bool is_moved = !is_static || target < Core::ScriptTargetES2022;
    Str object = is_moved && is_static ? k.name : Str("this"), key, place;
    if (is_computed_property_name(name)) {
        auto e = name->expression();
        if (is_string_literal_like(e) || is_numeric_literal(e)) key = text(e);
        else {
            key = variable();
            add(k.keys, joined((len(k.keys) ? Str(", ") : Str()) + key + " = ", part(e)));
            visit(e);
        }
    } else key = is_identifier(name) ? quoted(name->text()) : text(name);
    place = is_private || is_identifier(name) ? object + "." + name->text() : object + "[" + key + "]";
    Pieces value = init ? joined(part(init)) : joined("void 0");
    Pieces all = joined(place + " = ", value);
    if (lost)
        all = joined(is_static ? lost->value + " = { value: " : lost->state + ".set(this, ", value,
                     is_static ? Str(" }") : Str(")"));
    else if (defines_fields) {
        Str whole = defined(object, key, "");
        all = joined(whole.to(whole.n - 3), value, " })");
    }
    if (!is_moved) change(from, m->end(), "static { ", all, "; }");
    else if (is_private && !lost) change(name_at, m->end(), text(name) + ";"), change(from, name_at);
    else remove_node(m);
    if (is_moved && !is_static) {
        if (len(k.assignments)) add(k.assignments, k.line + k.step);
        add(k.assignments, joined(all, ";"));
    } else if (is_moved && is_class_expression(k.node)) add(k.statics, joined(", ", all));
    else if (is_moved) add(k.statics, joined("\n" + indent(k.node), all, ";"));
    Str outer = this_name;
    this_name = is_moved && is_static ? k.name : Str();
    Scope inner;
    auto* outer_scope = is_moved ? scope : std::exchange(scope, &inner);
    visit(init);
    scope = outer_scope;
    outer_scope->names.push_all(inner.names);
    this_name = outer;
}

const JavaScript::Private* private_of(Node* name) {
    for (int i = len(privates) - 1; i >= 0; --i)
        if (privates[i].has(name->text())) return &privates[i].ref(name->text());
    refuse(name, "a private name that no class declares");
    return nullptr;
}

void declare_privates(Class& k, Str name) {
    auto all = make_map<Str, Private>();
    Str prefix = name == "" ? Str("_") : "_" + name + "_", instances;
    auto variable = [&](Str name) {
        return scope->names.push(unique(prefix + name, 0)), scope->names[len(scope->names) - 1];
    };
    auto assign = [&](Str text) { add(k.keys, (len(k.keys) ? Str(", ") : Str()) + text); };
    for (auto m : k.node->members()) {
        if (!m->name() || !is_private_identifier(m->name()) || is_method_declaration(m) && !m->body()) continue;
        Str name = m->name()->text().from(1);
        bool is_static = Ast::is_static(m), is_field = is_property_declaration(m);
        auto& p = all.ref(m->name()->text());
        p.kind = is_field ? 'f' : is_method_declaration(m) ? 'm' : 'a';
        p.is_static = is_static;
        if (!is_static && !is_field && instances == "") {
            assign((instances = variable("instances")) + " = new WeakSet()");
            add(k.assignments, (len(k.assignments) ? k.line + k.step : Str()) + instances + ".add(this);");
        }
        if (is_static || !is_field) p.state = is_static ? k.name : instances;
        else assign((p.state = variable(name)) + " = new WeakMap()");
        if (p.kind == 'a')
            (is_get_accessor_declaration(m) ? p.value : p.setter) =
                variable(name + (is_get_accessor_declaration(m) ? Str("_get") : Str("_set")));
        else if (is_static || !is_field) p.value = variable(name);
    }
    privates.push(all);
}

void visit_private_function(Class& k, Node* m) {
    remove_node(m);
    if (!m->body()) return;
    auto p = private_of(m->name());
    auto flags = get_function_flags(m);
    Str name = is_set_accessor_declaration(m) ? p->setter : p->value;
    Str keyword = flags & FunctionFlagsAsync && target >= ScriptTargetES2017 ? Str("async function") : Str("function");
    if (flags & FunctionFlagsGenerator) keyword = keyword + "*";
    add(k.keys,
        joined((len(k.keys) ? Str(", ") : Str()) + name + " = " + keyword + " " + name,
               range(m->name()->end(), m->end())));
    bool outer = std::exchange(loses_super, true);
    visit_function(m);
    loses_super = outer;
}

Pieces private_get(Node* name, Pieces object) {
    auto p = private_of(name);
    if (!p) return object;
    Str rest = ", " + p->state + ", \"" + Str(&p->kind, 1) + "\"" + (p->value == "" ? Str() : ", " + p->value) + ")";
    return joined(helper("__classPrivateFieldGet") + "(", object, rest);
}

Pieces private_set(Node* name, Pieces object, Pieces value) {
    auto p = private_of(name);
    if (!p) return object;
    Str to = p->kind == 'a' ? p->setter : p->value;
    return joined(helper("__classPrivateFieldSet") + "(", object, ", " + p->state + ", ", value,
                  ", \"" + Str(&p->kind, 1) + "\"" + (to == "" ? Str() : ", " + to) + ")");
}

bool change_private(Node* n, Node* to, Ast::Kind op, Node* right) {
    to = skip_outer_expressions(to, OEKAll);
    if (!is_lost_private(to)) return false;
    auto name = to->name(), object = to->expression();
    int slot = change(at(n), n->end());
    auto first = joined(part(object));
    if (op == KindEqualsToken) edits[slot].pieces = private_set(name, first, joined(part(right)));
    else {
        Str again = held(object), sign = Scanner::token_to_string(op);
        auto value = private_get(name, joined(again));
        if (!right) {
            bool is_prefix = is_prefix_unary_expression(n), is_unused = is_prefix || is_expression_statement(n->parent);
            Str now = variable(), before = is_unused ? Str() : variable();
            Str step = is_prefix ? sign + now : (is_unused ? Str() : before + " = ") + now + sign + ", " + now;
            auto set = private_set(name, first, joined("(" + now + " = ", value, ", " + step + ")"));
            edits[slot].pieces = is_unused ? set : joined("(", set, ", " + before + ")");
        } else {
            sign = " " + sign.to(sign.n - 1) + " ";
            if (is_logical_or_coalescing_assignment_operator(op)) {
                auto known = private_get(name, first), set = private_set(name, joined(again), joined(part(right)));
                if (op != KindQuestionQuestionEqualsToken || target >= Core::ScriptTargetES2020)
                    edits[slot].pieces = joined("(", known, sign, set, ")");
                else {
                    Str now = variable();
                    edits[slot].pieces = joined("((" + now + " = ", known,
                                                ") !== null && " + now + " !== void 0 ? " + now + " : ", set, ")");
                }
            } else edits[slot].pieces = private_set(name, first, joined(value, sign, part(right)));
        }
    }
    visit(object);
    visit(right);
    return true;
}

void visit_constructor(Class& k, Node* m) {
    auto body = m->body();
    int from = at(body) + 1;
    bool is_after = false;
    for (auto s : body->statements()) {
        bool is_super = is_expression_statement(s) && is_call_expression(s->expression())
            && s->expression()->expression()->kind == KindSuperKeyword;
        if (!is_prologue_directive(s) && !is_after && !k.is_derived) break;
        if (is_prologue_directive(s) || is_super) from = s->end();
        if (is_super) break;
    }
    bool is_empty = next(from) == body->end() - 1 && !Strings::contains(src.sub(from, body->end()), "\n");
    if (len(k.assignments)) after(from, k.line + k.step, k.assignments, is_empty ? k.line : Str());
    visit_function(m);
}

Pieces decorate_call(Slice<Node*> decorators, Node* parameters, Str head, Str tail, Class& k) {
    Str line = "\n" + indent(k.node), inner = line + "    ";
    Pieces all = joined(head + helper("__decorate") + "([");
    bool is_first = true;
    auto entry = [&](Pieces p) {
        add(all, is_first ? inner : "," + inner);
        is_first = false;
        add(all, p);
    };
    for (auto d : decorators) {
        entry(joined(part(d->expression())));
        visit(d->expression());
    }
    auto list = parameters ? parameters->parameters() : Slice<Node*>();
    int skipped = len(list) && is_identifier(list[0]->name()) && list[0]->name()->text() == "this";
    for (int i = skipped; i < len(list); ++i)
        for (auto d : list[i]->decorators()) {
            entry(joined(helper("__param") + "(" + Strconv::itoa(i - skipped) + ", ", part(d->expression()), ")"));
            visit(d->expression());
        }
    if (options->emit_decorator_metadata == TSTrue)
        for (auto text : metadata(k.metadata_of, parameters, k.node)) entry(joined(text));
    add(all, line + "], " + tail + ");");
    return all;
}

Pieces member_decorators(Node* m, Class& k) {
    if (!m->name() || is_private_identifier(m->name()) || !is_property_declaration(m) && !m->body()) return nullptr;
    auto decorators = m->decorators();
    Node* parameters = is_property_declaration(m) ? nullptr : m;
    if (Ast::is_accessor(m)) {
        auto pair = get_all_accessor_declarations(k.node->members(), m);
        if (m != pair.first_accessor) return nullptr;
        if (!len(decorators) && pair.second_accessor) decorators = pair.second_accessor->decorators();
        if (pair.set_accessor) parameters = pair.set_accessor;
    }
    if (!len(decorators) && !Core::some(parameters ? parameters->parameters() : Slice<Node*>(), [](Node* p) {
            return len(p->decorators()) > 0;
        }))
        return nullptr;
    Str key;
    auto name = m->name();
    if (!is_computed_property_name(name)) key = is_identifier(name) ? quoted(name->text()) : text(name);
    else if (is_string_literal_like(name->expression())) key = text(name->expression());
    else {
        key = variable();
        before(at(name->expression()), key + " = ");
    }
    k.metadata_of = m;
    Str owner = k.name + (Ast::is_static(m) ? Str(", ") : Str(".prototype, "));
    return joined(
        "\n" + indent(k.node),
        decorate_call(decorators, parameters, "",
                      owner + key
                          + (is_property_declaration(m) && !has_modifier(m, ModifierFlagsAccessor) ? Str(", void 0")
                                                                                                   : Str(", null")),
                      k));
}

Str metadata_type(Node* type, Node* place) {
    metadata_place = place, metadata_import = nullptr;
    Str name = decorated_name, written = runtime_type(type);
    if (written == "Object") decorated_name = name;
    else if (metadata_import) used.add(metadata_import);
    metadata_place = nullptr;
    return written;
}

Slice<Str> metadata(Node* m, Node* parameters, Node* place) {
    Slice<Str> all;
    auto write = [&](Str key, Str value) {
        all.push(helper("__metadata") + "(\"design:" + key + "\", " + value + ")");
    };
    if (m) write("type", is_method_declaration(m) ? Str("Function") : metadata_type(type_of(m), place));
    if (parameters) {
        Slice<Str> types;
        for (auto p : parameters->parameters()) {
            auto type = p->as_parameter_declaration()->dot_dot_dot_token ? get_rest_parameter_element_type(p->type())
                                                                         : p->type();
            if (!is_this_parameter(p)) types.push(metadata_type(type, place));
        }
        write("paramtypes", "[" + Strings::join(types, ", ") + "]");
    }
    if (m && is_method_declaration(m))
        write("returntype",
              m->type()                  ? metadata_type(m->type(), place)
                  : is_async_function(m) ? Str("Promise")
                                         : Str("void 0"));
    return all;
}

Str runtime_type(Node* type) {
    if (!type) return "Object";
    type = skip_type_parentheses(type);
    switch (type->kind) {
        case KindVoidKeyword: case KindUndefinedKeyword: case KindNeverKeyword: return "void 0";
        case KindFunctionType: case KindConstructorType: return "Function";
        case KindArrayType: case KindTupleType: return "Array";
        case KindTypePredicate:
            return type->as_type_predicate_node()->asserts_modifier ? Str("void 0") : Str("Boolean");
        case KindBooleanKeyword: return "Boolean";
        case KindTemplateLiteralType: case KindStringKeyword: return "String"; case KindNumberKeyword: return "Number";
        case KindBigIntKeyword: return big_int(); case KindSymbolKeyword: return "Symbol";
        case KindLiteralType:
            switch (type->as_literal_type_node()->literal->kind) {
                case KindStringLiteral: case KindNoSubstitutionTemplateLiteral: return "String";
                case KindPrefixUnaryExpression: case KindNumericLiteral: return "Number";
                case KindBigIntLiteral: return big_int(); case KindTrueKeyword: case KindFalseKeyword: return "Boolean";
                default: return "void 0";
            }
        case KindTypeReference: return runtime_reference(type->as_type_reference_node()->type_name);
        case KindIntersectionType: return runtime_types(type->as_intersection_type_node()->types->nodes, true);
        case KindUnionType: return runtime_types(type->as_union_type_node()->types->nodes, false);
        case KindConditionalType: {
            auto both = type->as_conditional_type_node();
            return runtime_types(slice_of<Node*>(both->true_type.get(), both->false_type.get()), false);
        }
        case KindTypeOperator:
            if (type->as_type_operator_node()->operator_ == KindReadonlyKeyword) return runtime_type(type->type());
            return "Object";
        default: return "Object";
    }
}

Str runtime_types(Slice<Node*> types, bool is_intersection) {
    Str common;
    for (auto type : types) {
        type = skip_type_parentheses(type);
        if (type->kind == KindNeverKeyword && is_intersection) return "void 0";
        if (type->kind == KindNeverKeyword || type->kind == KindUnknownKeyword && is_intersection) continue;
        bool is_null = is_literal_type_node(type) && type->as_literal_type_node()->literal->kind == KindNullKeyword;
        if (!c->strict_null_checks && (is_null || type->kind == KindUndefinedKeyword)) continue;
        Str one = runtime_type(type);
        if (one == "Object" || common != "" && one != common) return "Object";
        common = one;
    }
    return common == "" ? Str("void 0") : common;
}

Tup2<Str, Str> guarded(Node* name) {
    if (is_identifier(name))
        return {"typeof " + entity(name, metadata_place) + " !== \"undefined\"", entity(name, metadata_place)};
    auto [known, left] = guarded(name->as_qualified_name()->left);
    Str right = "." + name->as_qualified_name()->right->text();
    if (is_identifier(name->as_qualified_name()->left)) return {known, left + right};
    Str temporary = variable();
    return {known + " && (" + temporary + " = " + left + ") !== void 0", temporary + right};
}

Str runtime_reference(Node* name) {
    auto resolve = [&](SymbolFlags meaning) {
        auto symbol = c->resolve_entity_name(name, meaning, true, true, metadata_place);
        return symbol && symbol->flags() & SymbolFlagsAlias ? c->resolve_alias(symbol) : symbol;
    };
    auto root =
        c->resolve_entity_name(get_first_identifier(name), SymbolFlagsValue | SymbolFlagsType | SymbolFlagsNamespace,
                               true, true, metadata_place);
    bool is_type_only = root && root->flags() & SymbolFlagsAlias && c->get_type_only_alias_declaration(root);
    auto value = resolve(SymbolFlagsValue), type = resolve(SymbolFlagsType);
    if (value && value == type) {
        if (value == c->get_global_promise_constructor_symbol()) return "Promise";
        if (c->is_constructor_type(c->get_type_of_symbol(value)))
            return is_type_only ? Str("Function") : entity(name, metadata_place);
    }
    auto declared = type ? c->get_declared_type_of_symbol(type) : nullptr;
    if (is_type_only && (!declared || c->is_error_type(declared))) return "Object";
    if (!declared || c->is_error_type(declared)) {
        Str temporary = variable();
        auto [known, value] = guarded(name);
        return "typeof (" + temporary + " = " + known + " && " + value + ") === \"function\" ? " + temporary
            + " : Object";
    }
    auto is = [&](Checker::TypeFlags kind) { return c->is_type_assignable_to_kind(declared, kind); };
    if (declared->flags() & Checker::TypeFlagsAnyOrUnknown) return "Object";
    if (is(Checker::TypeFlagsVoid | Checker::TypeFlagsNullable | Checker::TypeFlagsNever)) return "void 0";
    if (is(Checker::TypeFlagsBooleanLike)) return "Boolean";
    if (is(Checker::TypeFlagsNumberLike)) return "Number";
    if (is(Checker::TypeFlagsBigIntLike)) return big_int();
    if (is(Checker::TypeFlagsStringLike)) return "String";
    if (Checker::is_tuple_type(declared)) return "Array";
    if (is(Checker::TypeFlagsESSymbolLike)) return "Symbol";
    if (c->is_function_type(declared)) return "Function";
    return c->is_array_type(declared) ? Str("Array") : Str("Object");
}
