// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

JavaScript(Compiler::Program* program, Checker::Checker* c, SourceFile* file)
    : SourceEdits(file),
      program(program),
      c(c),
      options(program->options()),
      target(options->get_emit_script_target()) {
    is_js = file->is_js();
    bool is_commonjs_format = program->get_emit_module_format_of_file(file) == ModuleKindCommonJS;
    is_module = file->external_module_indicator && !(is_js && file->commonjs_module_indicator);
    is_commonjs = is_module && is_commonjs_format;
    has_require = is_commonjs_format && options->get_emit_module_kind() < ModuleKindNode16;
    defines_fields = options->get_use_define_for_class_fields();
    keeps_fields = defines_fields && target >= Core::ScriptTargetES2022;
}

Str variable() {
    Str name = new_variable();
    scope->names.push(name);
    return name;
}

Pieces declarations(const Scope& s) {
    Pieces all;
    if (len(s.names)) add(all, " var " + Strings::join(s.names, ", ") + ";");
    for (auto& binding : s.bindings) add(all, joined(" var ", binding, ";"));
    return all;
}

Str prefix_of(Node* container) {
    if (auto [known, ok] = prefixes.find(container); ok) return known;
    return prefixes.ref(container) = container->name()->text();
}

Str rename(Str name, Symbol* symbol, Node* place) {
    if (!symbol) return "";
    if (decorated
        && c->get_merged_symbol(symbol->flags() & SymbolFlagsExportValue ? symbol->export_symbol() : symbol)
            == decorated.get()) {
        if (decorated_name == "") decorated_name = unique(name);
        return decorated_name;
    }
    if (auto [import, ok] = imports.find(name);
        ok && c->get_merged_symbol(symbol) == c->get_symbol_of_declaration(import) && imports_value(import)) {
        if (metadata_place) metadata_import = import;
        else used.add(import);
        is_indirect = !is_import_equals_declaration(import) || Strings::has_prefix(places[import], "exports.");
        return places[import];
    }
    if (symbol->flags() & SymbolFlagsExportValue) {
        auto exported = c->get_merged_symbol(symbol->export_symbol());
        constexpr auto has_local = SymbolFlagsFunction | SymbolFlagsClass | SymbolFlagsEnum | SymbolFlagsValueModule;
        if (exported->flags() & has_local && !(exported->flags() & SymbolFlagsVariable)) return "";
        symbol = exported;
    }
    auto parent = c->get_parent_of_symbol(symbol);
    if (!parent) return "";
    is_indirect = parent->value_declaration() == file;
    if (is_indirect) return is_commonjs ? "exports." + name : Str();
    for (int i = len(containers) - 1; i >= 0; --i)
        if (c->get_symbol_of_declaration(containers[i]) == parent) return prefix_of(containers[i]) + "." + name;
    return "";
}

void reference(Node* id, bool is_called = false) {
    auto to = rename(id);
    if (to == "") return;
    replace(id, is_called && is_indirect && is_commonjs ? "(0, " + to + ")" : to);
}

Str entity(Node* name, Node* place) {
    if (!is_identifier(name)) {
        bool is_qualified = name->kind == KindQualifiedName;
        Node *left = is_qualified ? name->as_qualified_name()->left.get() : name->expression(),
             *right = is_qualified ? name->as_qualified_name()->right.get() : name->name();
        return entity(left, place) + "." + right->text();
    }
    return current(name->text(), place);
}

Str current(Str name, Node* place) {
    auto to = may_be_renamed(name) ? rename(name, find(name, place), place) : Str();
    return to == "" ? name : to;
}

bool imports_value(Node* declaration) {
    auto symbol = c->get_symbol_of_declaration(declaration);
    if (options->get_isolated_modules() || is_js || !(symbol->flags() & SymbolFlagsAlias)) return true;
    auto to = c->get_export_symbol_of_value_symbol_if_exported(c->resolve_alias(symbol));
    return to == c->unknown_symbol || c->get_symbol_flags(to) & SymbolFlagsValue;
}

bool is_value(Node* alias) {
    auto symbol = c->get_symbol_of_declaration(alias);
    if (!symbol || !(symbol->flags() & SymbolFlagsAlias)) return true;
    auto to = c->get_export_symbol_of_value_symbol_if_exported(c->resolve_alias(symbol));
    if (to == c->unknown_symbol) return true;
    if (!(c->get_symbol_flags(symbol) & SymbolFlagsValue) || c->get_type_only_alias_declaration(symbol)) return false;
    return options->should_preserve_const_enums() || !Checker::is_const_enum_or_const_enum_only_module(to);
}

bool is_erased(Node* n) {
    switch (n->kind) {
        case KindInterfaceDeclaration: case KindTypeAliasDeclaration: case KindJSTypeAliasDeclaration:
        case KindJSImportDeclaration: case KindNamespaceExportDeclaration: case KindIndexSignature:
        case KindSemicolonClassElement: return true;
        case KindFunctionDeclaration: case KindMethodDeclaration: case KindConstructor:
            if (!n->body()) return true;
            break;
        case KindEnumDeclaration:
            if (has_modifier(n, ModifierFlagsConst) && !options->should_preserve_const_enums()) return true;
            break;
        case KindModuleDeclaration:
            if (!n->body() || !is_identifier(n->name())
                || !is_instantiated_module(n, options->should_preserve_const_enums()))
                return true;
            break;
        case KindImportDeclaration:
            if (n->import_clause() && n->import_clause()->is_type_only()) return true;
            break;
        default: break;
    }
    bool is_abstract = has_modifier(n, ModifierFlagsAbstract) && is_class_like(n->parent) && !n->body();
    return is_abstract || has_modifier(n, ModifierFlagsAmbient);
}

void erase_types(NodeList* list) {
    if (list && !is_js) remove(list->pos() - 1, closing(list));
}

void keep_imports(Node* erased) {
    if (is_computed_property_name(erased)) {
        Node* name = erased->expression();
        while (is_property_access_expression(name)) name = name->expression();
        auto symbol = is_identifier(name) ? c->get_resolved_symbol(name) : nullptr;
        bool is_inlined = !options->get_isolated_modules() && symbol && symbol->flags() & SymbolFlagsAlias
            && Checker::is_const_enum_or_const_enum_only_module(c->resolve_alias(symbol));
        if (symbol && !is_inlined) rename(name);
    }
    erased->for_each_child([&](Node* child) { return keep_imports(child), false; });
}

void visit_modifiers(Node* n, u32 keep = ~0u) {
    constexpr u32 of_javascript = ModifierFlagsJavaScript;
    for (auto m : n->modifier_nodes())
        if (is_decorator(m))
            if (options->experimental_decorators == TSTrue) remove(at(m), next(m->end()));
            else visit(m->expression());
        else if (!(modifier_to_flag(m->kind) & of_javascript & keep)) remove(at(m), next(m->end()));
}

Slice<Pieces> visit_parameters(NodeList* list) {
    Slice<Pieces> bindings;
    for (int i = 0; i < len(list->nodes); ++i) {
        Node* n = list->nodes[i];
        if (!is_written(n)) continue;
        auto p = n->as_parameter_declaration();
        if (n->name()->kind == KindIdentifier && n->name()->text() == "this") {
            remove(at(n), i + 1 < len(list->nodes) ? at(list->nodes[i + 1]) : closing(list) - 1);
            continue;
        }
        if (len(n->modifier_nodes())) remove(at(n), p->dot_dot_dot_token ? at(p->dot_dot_dot_token) : at(n->name()));
        if (len(bindings) && p->initializer) {
            Str whole = new_variable();
            int slot = change(at(n->name()), p->initializer->end());
            edits[slot].pieces = joined(whole);
            auto value = joined(whole + " === void 0 ? ", part(p->initializer), " : " + whole);
            if (has_rest(n->name()))
                bindings.push(joined(whole + " = ", value)), bindings.push(without_rest(n->name(), whole));
            else visit_name(n->name()), bindings.push(joined(part(n->name()), " = ", value));
            visit(p->initializer);
            continue;
        }
        if (has_rest(n->name())) {
            Str whole = new_variable();
            replace(n->name(), whole);
            bindings.push(without_rest(n->name(), whole));
        } else visit_name(n->name());
        if (Node* last = is_written(p->type) ? p->type : p->question_token; is_written(last))
            remove(n->name()->end(), last->end());
        visit(p->initializer);
    }
    return bindings;
}

void visit_body(Node* body, Slice<Pieces> bindings = nullptr) {
    int from = at(body) + 1;
    for (auto s : body->statements())
        if (!is_prologue_directive(s)) break;
        else from = s->end();
    in_scope(from, [&] { visit_statements(body->statement_list()); }, bindings);
}

void visit_function(Node* n) {
    auto f = n->function_like_data();
    bool is_arrow = is_arrow_function(n);
    auto flags = get_function_flags(n);
    bool is_awaiter = flags & FunctionFlagsAsync && target < ScriptTargetES2017;
    if (flags == FunctionFlagsAsyncGenerator && target < Core::ScriptTargetES2018)
        refuse(n, "async generators for a target before ES2018");
    visit_modifiers(n,
                    (is_exported(n) ? ~(ModifierFlagsExport | ModifierFlagsDefault) : ~0u)
                        & (is_awaiter ? ~ModifierFlagsAsync : ~0u));
    if (n->name() && !is_arrow) visit_name(n->name());
    if (auto token = n->postfix_token()) remove(at(token), token->end());
    erase_types(f->type_parameters);
    Awaiter own;
    auto* outer_awaiter = awaiter;
    bool was_awaited = is_awaited;
    if (!is_arrow) awaiter = is_awaiter ? &own : nullptr;
    is_awaited = is_awaiter || is_arrow && is_awaited;
    Pieces head = is_awaiter && n->body() ? open_awaiter(n) : Pieces();
    auto bindings = visit_parameters(f->parameters);
    if (is_written(f->type)) remove(closing(f->parameters), f->type->end());
    auto body = n->body();
    if (!body) return after(n->end() - (src[n->end() - 1] == ';'), " {}"), void();
    Str outer_this = this_name;
    if (!is_arrow) this_name = "";
    if (Ast::is_block(body)) {
        int open = before(at(body)), close = after(body->end());
        visit_body(body, bindings);
        Str lost;
        if (own.super != "")
            lost = "const " + own.super + " = Object.create(null, { "
                + Strings::join(Core::map<Str, Str>(
                                    own.used, [](Str name) { return name + ": { get: () => super." + name + " }"; }),
                                ", ")
                + " }); ";
        if (own.arguments != "") lost = lost + "var " + own.arguments + " = arguments; ";
        if (is_awaiter) edits[open].pieces = is_arrow ? head : joined("{ " + lost + "return ", head);
        if (is_awaiter) edits[close].pieces = joined(is_arrow ? Str(")") : Str("); }"));
    } else {
        Scope inner{0, nullptr, bindings};
        auto* outer = std::exchange(scope, &inner);
        int open = before(at(body)), close = after(body->end());
        visit(body);
        scope = outer;
        if ((is_awaiter || len(inner.names) || len(bindings))) {
            edits[open].pieces = joined(head, "{", declarations(inner), " return ");
            edits[close].pieces = joined(is_awaiter ? Str("; })") : Str("; }"));
        }
    }
    this_name = outer_this, awaiter = outer_awaiter, is_awaited = was_awaited;
}

void visit_name(Node* name) {
    if (is_computed_property_name(name)) visit(name->expression());
    else if (is_binding_pattern(name))
        for (auto e : name->elements()) {
            if (!is_binding_element(e) || !e->name()) continue;
            auto element = e->as_binding_element();
            if (element->dot_dot_dot_token && is_object_binding_pattern(name) && target < Core::ScriptTargetES2018)
                refuse(e, "such an object rest for a target before ES2018");
            if (element->property_name) visit_name(element->property_name);
            visit_name(e->name());
            visit(element->initializer);
        }
}

void visit_statements(NodeList* list) {
    bool adds = is_commonjs || target < Core::ScriptTargetES2021, needs_end = false;
    Slice<bool> ends_early = make_slice<bool>(len(list->nodes));
    for (int i = len(list->nodes) - 1; i >= 0; --i) {
        Node* n = list->nodes[i];
        ends_early[i] = needs_end && src[n->end() - 1] != ';' && ends_like_expression(n);
        if (is_written(n) && !is_erased(n)) needs_end = adds || strchr("([`+-/*", src[at(n)]);
    }
    Str outer = environment;
    open_using(list);
    for (auto [i, n] : enumerate(list->nodes)) {
        if (!is_written(n)) continue;
        is_still_module |= n->parent == file && has_modifier(n, ModifierFlagsExport) && !is_erased(n)
            && !is_import_equals_declaration(n);
        if (ends_early[i]) after(n->end(), ";");
        visit(n);
    }
    environment = outer;
}

bool is_exported(Node* n) {
    return has_modifier(n, ModifierFlagsExport)
        && (len(containers) && n->parent == containers[len(containers) - 1]->body()
            || is_commonjs && n->parent == file);
}

Str open_container(Node* n) {
    Str name = n->name()->text();
    bool is_dotted = n->parent->kind == KindModuleDeclaration;
    Node* outer = n->parent;
    while (is_module_declaration(outer)) outer = outer->parent;
    bool is_top = n->parent == file;
    if (n->body() && declares(n->body(), name)) prefixes.set(n, unique(name));
    Str declaration;
    if (is_dotted || is_first(*this, n)) {
        declaration = (outer == file ? Str("var ") : Str("let ")) + name + ";\n" + indent(n);
        if (is_top && !is_commonjs && has_modifier(n, ModifierFlagsExport)) declaration = "export " + declaration;
    }
    return declaration + "(function (" + prefix_of(n) + ") {";
}

Str close_container(Node* n) {
    Str name = n->name()->text(), assigned = name + " = {}";
    bool is_inside = len(containers) > 0;
    if (n->parent->kind == KindModuleDeclaration || is_inside && is_exported(n)) {
        Str place = in_container(name);
        return "})(" + name + " = " + place + " || (" + place + " = {}));";
    }
    return "})(" + name + " || (" + exports_of(name, assigned) + "));";
}

void visit_enum(Node* n) {
    Pieces all = joined(open_container(n));
    Str name = prefix_of(n), line = "\n" + indent(n) + step(n);
    int from = at(n), slot = change(from, n->end());
    containers.push(n);
    for (auto m : n->members()) {
        auto id = m->name();
        if (is_computed_property_name(id)) id = id->expression();
        Str key =
            is_identifier(id) || is_string_literal_like(id) || is_numeric_literal(id) ? quoted(id->text()) : text(id);
        auto value = c->get_enum_member_value(m);
        auto init = m->initializer();
        Pieces written;
        if (value.value != nullptr) {
            Str s = Evaluator::any_to_string(value.value);
            value.is_syntactically_string |= is<Str>(value.value);
            written = joined(is<Str>(value.value) ? quoted(s) : s);
        } else written = init ? joined(part(init)) : joined("void 0");
        auto from = init && is_property_access_expression(init) ? resolved(init) : nullptr;
        if (options->get_isolated_modules() || !from || !(from->flags() & SymbolFlagsEnumMember)) visit(init);
        if (value.is_syntactically_string) add(all, joined(line + name + "[" + key + "] = ", written, ";"));
        else add(all, joined(line + name + "[" + name + "[" + key + "] = ", written, "] = " + key + ";"));
    }
    containers.pop();
    add(all, "\n" + indent(n) + close_container(n));
    edits[slot].pieces = all;
}

void visit_namespace(Node* n) {
    Str open, close;
    int outer = len(containers);
    Node* inner = n;
    for (;; inner = inner->body()) {
        open = open + open_container(inner);
        close = close_container(inner) + close;
        containers.push(inner);
        if (inner->body()->kind != KindModuleDeclaration) break;
    }
    auto body = inner->body();
    change(at(n), at(body) + 1, open);
    change(body->end() - 1, body->end(), close);
    Str outer_this = std::exchange(this_name, Str());
    auto outer_imports = Maps::clone(imports);
    for (auto s : body->statements())
        if (is_import_equals_declaration(s)) {
            imports.set(s->name()->text(), s);
            if (is_exported(s)) places.set(s, prefix_of(inner) + "." + s->name()->text());
        }
    visit_body(body);
    finish_imports(body->statements());
    imports = outer_imports;
    this_name = outer_this;
    containers = containers.to(outer);
}

void visit_variables(Node* n) {
    auto list = n->as_variable_statement()->declaration_list;
    auto declarations = list->as_variable_declaration_list()->declarations;
    if (!is_exported(n)) {
        visit_modifiers(n);
        visit(list);
        Slice<Str> declared;
        bool is_var = !(list->flags & NodeFlagsBlockScoped);
        if (is_commonjs && (n->parent == file || is_var && get_this_container(n, false, false) == file))
            for (auto d : declarations->nodes) each_name(d->name(), [&](Str name) { declared.push(name); });
        return export_after(n, declared);
    }
    Str prefix = len(containers) ? prefix_of(containers[len(containers) - 1]) + "." : Str("exports.");
    Pieces all;
    int slot = change(at(n), n->end());
    bool is_open = false;
    auto end = [&] {
        if (std::exchange(is_open, false)) add(all, ";\n" + indent(n));
    };
    for (auto d : declarations->nodes) {
        auto name = d->name();
        auto init = d->initializer();
        if (!init) continue;
        bool is_pattern = is_binding_pattern(name);
        auto inner = skip_outer_expressions(init, OEKAll);
        bool is_named = !is_pattern && !len(containers) && !(inner->name() && !is_arrow_function(inner))
            && (is_arrow_function(inner) || is_function_expression(inner) || is_class_expression(inner));
        if (is_named) {
            end();
            add(all, joined(keyword_of(list) + name->text() + " = ", part(init), ";\n" + indent(n)));
            add(all, exports_of(name->text(), name->text()) + ";\n" + indent(n));
        } else {
            if (is_open) add(all, ", ");
            is_open = true;
            if (is_pattern)
                add(all, joined("(", part(name), " = ", part(init), ")")), assign_pattern(*this, name, prefix);
            else if (len(containers)) add(all, joined(prefix + name->text() + " = ", part(init)));
            else {
                auto others = Core::filter(exports[name->text()], [&](Str as) { return as != name->text(); });
                add(all, joined(assign_to(others, "") + prefix + name->text() + " = ", part(init)));
            }
        }
        visit_name(name);
        visit(init);
    }
    end();
    if (len(all)) all[len(all) - 1].text = Strings::trim_right(all[len(all) - 1].text, " \t\n");
    edits[slot].pieces = all;
}

void visit(Node* n) {
    if (!n) return;
    switch (n->kind) {
        case KindIdentifier:
            if (!is_awaited || n->text() != "arguments") return reference(n);
            if (!awaiter) return refuse(n, "arguments in an async arrow function for a target before ES2017");
            if (awaiter->arguments == "") awaiter->arguments = unique("arguments");
            return replace(n, awaiter->arguments);
        case KindAwaitExpression:
            if (is_awaited) change(at(n), at(n->expression()), "(yield "), after(n->end(), ")");
            return visit(n->expression());
        case KindThisKeyword:
            if (this_name != "") replace(n, this_name);
            return;
        case KindSuperKeyword:
            if (loses_super) refuse(n, "super in a private method for a target before ES2022");
            if (this_name != "") refuse(n, "super in a static field for a target before ES2022");
            if (!is_awaited || is_call_expression(n->parent)) return;
            if (!awaiter || !is_property_access_expression(n->parent) || get_assignment_target(n->parent))
                return refuse(n, "such a super in an async function for a target before ES2017");
            if (awaiter->super == "") awaiter->super = unique("_super", 0);
            if (Str name = n->parent->name()->text(); !Slices::contains(awaiter->used, name)) awaiter->used.push(name);
            return replace(n, awaiter->super);
        case KindVariableStatement:
            if (is_erased(n)) return remove_node(n);
            return visit_variables(n);
        case KindVariableDeclarationList:
            if (n->flags & NodeFlagsUsing && target < Core::ScriptTargetESNext) return visit_using(n);
            return visit_all(n->as_variable_declaration_list()->declarations);
        case KindVariableDeclaration: {
            auto d = n->as_variable_declaration();
            if (has_rest(n->name()) && d->initializer) {
                bool is_name = is_identifier(d->initializer);
                Str value = is_name ? reserve(d->initializer) : new_variable();
                bool is_export = has_modifier(n->parent->parent, ModifierFlagsExport);
                int first = is_export ? before(at(n->parent->parent)) : 0, slot = change(at(n), n->end());
                auto init =
                    is_name ? Pieces() : joined(value + " = ", part(d->initializer), is_export ? Str("; ") : Str(", "));
                if (is_export && !is_name) edits[first].pieces = joined("const ", std::exchange(init, Pieces()));
                edits[slot].pieces = joined(init, without_rest(n->name(), value));
                return is_name ? reference(d->initializer) : visit(d->initializer);
            }
            visit_name(n->name());
            if (Node* last = d->type ? d->type : d->exclamation_token; is_written(last))
                remove(n->name()->end(), last->end());
            return visit(d->initializer);
        }
        case KindFunctionDeclaration: case KindClassDeclaration: case KindEnumDeclaration: case KindModuleDeclaration:
            if (is_erased(n)) return remove_node(n);
            if (is_function_declaration(n)) {
                bool is_default = is_exported(n) && !n->name();
                if (is_default) after(n->function_like_data()->parameters->pos() - 1, " default_1");
                if (len(containers) && is_exported(n)) export_after(n, slice_of<Str>(name_of(n)));
                return visit_function(n);
            }
            return is_class_declaration(n) ? visit_class(n)
                : is_enum_declaration(n)   ? visit_enum(n)
                                           : visit_namespace(n);
        case KindInterfaceDeclaration: case KindTypeAliasDeclaration: return keep_imports(n), remove_node(n);
        case KindJSTypeAliasDeclaration: case KindNamespaceExportDeclaration: return remove_node(n);
        case KindJSImportDeclaration: return;
        case KindImportDeclaration:
        case KindImportEqualsDeclaration: return;
        case KindExportDeclaration: return visit_export(n);
        case KindExportAssignment: return visit_export_assignment(n);
        case KindClassExpression: return visit_class(n);
        case KindFunctionExpression: case KindArrowFunction: case KindConstructor: case KindMethodDeclaration:
        case KindGetAccessor: case KindSetAccessor: return visit_function(n);
        case KindBlock: return visit_statements(n->statement_list());
        case KindLabeledStatement: return visit(n->statement());
        case KindBreakStatement: case KindContinueStatement: case KindMetaProperty: return;
        case KindCaseClause: case KindDefaultClause:
            if (is_case_clause(n)) visit(n->expression());
            return visit_statements(n->statement_list());
        case KindCatchClause:
            if (!n->as_catch_clause()->variable_declaration && target < ScriptTargetES2019)
                after(at(n) + 5, " (" + unique("_error") + ")");
            break;
        case KindForOfStatement:
            if (n->as_for_in_or_of_statement()->await_modifier && target < Core::ScriptTargetES2018)
                refuse(n, "for await for a target before ES2018");
            if (auto list = n->initializer(); is_variable_declaration_list(list) && len(declarations_of(list))) {
                auto name = declarations_of(list)[0]->name(), body = n->statement();
                bool is_using = list->flags & NodeFlagsUsing && target < Core::ScriptTargetESNext;
                if (!is_using && !has_rest(name)) break;
                Str each = is_using ? unique(name->text()) : new_variable(), keyword = keyword_of(list),
                    outer = environment;
                change(at(list), list->end(), (is_using ? Str("const ") : Str("let ")) + each);
                bool is_block = Ast::is_block(body);
                int begin = is_block ? after(at(body) + 1) : before(at(body)),
                    end = is_block ? before(body->end() - 1) : after(body->end());
                Str open = is_block ? Str(" ") : Str("{ "), close = is_block ? Str() : Str(" }");
                auto [enter, leave] = is_using ? using_around(list->flags & NodeFlagsConst) : Tup2<Str, Str>();
                if (is_using) open = open + enter + " const " + name->text() + " = " + resource(list, each) + "; ";
                edits[begin].pieces = is_using ? joined(open) : joined(open + keyword, without_rest(name, each), "; ");
                edits[end].pieces = joined(leave + close);
                visit(n->expression());
                visit(body);
                environment = outer;
                return;
            }
            break;
        case KindPropertyAccessExpression: case KindElementAccessExpression: case KindCallExpression:
        case KindNewExpression: case KindTaggedTemplateExpression: return visit_call(n);
        case KindPropertyAssignment: visit_name(n->name()); return visit(n->initializer());
        case KindShorthandPropertyAssignment: {
            auto name = n->name();
            if (auto to = may_be_renamed(name->text()) ? rename(name->text(), find(name->text(), name), name) : Str();
                to != "")
                after(name->end(), ": " + to);
            return visit(n->as_shorthand_property_assignment()->object_assignment_initializer);
        }
        case KindObjectLiteralExpression: return visit_object(n);
        case KindBinaryExpression: return visit_assignment(n);
        case KindPrefixUnaryExpression: case KindPostfixUnaryExpression: return visit_update(n);
        case KindAsExpression: case KindSatisfiesExpression: case KindNonNullExpression: {
            auto e = n->expression();
            if (is_written(n)) remove(e->end(), n->end());
            return visit(e);
        }
        case KindTypeAssertionExpression: {
            auto e = n->expression();
            if (is_written(n) && src[at(e)] == '{') change(at(n), at(e), "("), after(n->end(), ")");
            else if (is_written(n)) remove(at(n), at(e));
            return visit(e);
        }
        case KindExpressionWithTypeArguments: erase_types(n->type_argument_list()); return visit(n->expression());
        case KindParenthesizedExpression: {
            auto e = n->expression(), inner = skip_outer_expressions(e, OEKAll);
            bool had_type = is_as_expression(e) || is_satisfies_expression(e) || is_non_null_expression(e)
                || e->kind == KindTypeAssertionExpression;
            if (!is_js && had_type && stands_alone(inner)) remove(at(n), at(e)), remove(e->end(), n->end());
            return visit(e);
        }
        case KindJsxElement: case KindJsxSelfClosingElement: case KindJsxFragment: return visit_jsx(n);
        case KindJsxAttribute: return visit(n->initializer());
        case KindJsxClosingElement: case KindJsxNamespacedName: return;
        case KindBigIntLiteral: case KindNumericLiteral:
            if (target < Core::ScriptTargetES2021 && Strings::contains(text(n), "_"))
                replace(n, Strings::replace_all(text(n), "_", ""));
            return;
        default: break;
    }
    visit_children(n);
}

void visit_children(Node* n) {
    n->for_each_child([&](Node* child) { return visit(child), false; });
}
