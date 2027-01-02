// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

Str jsx_tag(Node* tag) {
    if (is_jsx_namespaced_name(tag))
        return quoted(tag->as_jsx_namespaced_name()->namespace_->text() + ":" + tag->name()->text());
    if (is_identifier(tag) && !is_property_access_expression(tag->parent)
        && Scanner::is_intrinsic_jsx_name(tag->text()))
        return quoted(tag->text());
    if (tag->kind == KindThisKeyword) return this_name == "" ? Str("this") : this_name;
    return is_property_access_expression(tag) ? jsx_tag(tag->expression()) + "." + tag->name()->text()
                                              : entity(tag, tag);
}

Str jsx_function(Str name) {
    Str module = program->get_jsx_runtime_import_specifier(file->path_key()).a;
    if (name == "createElement") module = module.to(Strings::last_index_byte(module, '/'));
    jsx_functions.set(name, module);
    if (!is_commonjs) {
        if (!jsx_names.has(name)) jsx_names.set(name, own("_" + name));
        return jsx_names[name];
    }
    if (!jsx_modules.has(module))
        jsx_modules.set(module,
                        unique(Strings::replace_all(module.from(Strings::last_index_byte(module, '/') + 1), "-", "_")));
    Str place = jsx_modules[module] + "." + name;
    return name == "Fragment" ? place : "(0, " + place + ")";
}

Pieces jsx_attributes(Slice<Node*> attributes, Pieces children, bool is_classic) {
    Pieces objects, current;
    bool is_open = false, has_spread = false;
    int count = 0;
    auto entry = [&](Pieces p) {
        if (!std::exchange(is_open, true)) current = joined("{ ");
        else add(current, ", ");
        add(current, p);
    };
    auto close = [&] {
        if (!std::exchange(is_open, false)) return;
        add(current, " }");
        if (count++) add(objects, ", ");
        add(objects, current);
    };
    bool is_native = target >= Core::ScriptTargetES2018;
    for (auto a : attributes) {
        if (is_jsx_spread_attribute(a)) {
            auto e = a->expression();
            has_spread = true;
            auto properties = is_object_literal_expression(e) ? e->properties() : Slice<Node*>();
            if (Core::some(properties, [](Node* p) {
                    return p->name() && is_identifier(p->name()) && p->name()->text() == "__proto__";
                }))
                properties = nullptr;
            if (is_native && len(properties))
                entry(joined(range(at(properties[0]), properties[len(properties) - 1]->end())));
            else if (is_native) entry(joined("...", part(e)));
            else {
                close();
                if (!count++) add(objects, "{}, ");
                else add(objects, ", ");
                add(objects, part(e));
            }
            visit(e);
            continue;
        }
        auto name = a->name();
        auto value = a->initializer();
        Str key = is_jsx_namespaced_name(name)
            ? quoted(name->as_jsx_namespaced_name()->namespace_->text() + ":" + name->name()->text())
            : Scanner::is_identifier_text(name->text(), LanguageVariantStandard) ? name->text()
                                                                                 : quoted(name->text());
        entry(joined(key + ": ", value ? jsx_value(value) : joined("true")));
    }
    if (len(children)) entry(joined("children: ", children));
    close();
    if (!count) return joined(is_classic ? Str("null") : Str("{}"));
    return has_spread && !is_native ? joined("Object.assign(", objects, ")") : objects;
}

Pieces jsx_value(Node* n) {
    if (is_jsx_text(n)) {
        Str s = child_text(src.sub(n->pos(), n->end()));
        return s == "" ? Pieces() : joined(quoted(s));
    }
    if (is_string_literal(n)) return joined(quoted(decoded(src.sub(at(n) + 1, n->end() - 1))));
    auto e = is_jsx_expression(n) ? n->expression() : n;
    if (!e) return nullptr;
    auto value = joined(part(e));
    if (is_jsx_expression(n) && n->as_jsx_expression()->dot_dot_dot_token) value = joined("...", value);
    visit(e);
    return value;
}

void visit_jsx(Node* n) {
    bool is_fragment = is_jsx_fragment(n);
    auto opening = is_fragment ? nullptr : is_jsx_element(n) ? n->as_jsx_element()->opening_element.get() : n;
    auto list = is_fragment ? n->as_jsx_fragment()->children.get()
        : is_jsx_element(n) ? n->as_jsx_element()->children.get()
                            : nullptr;
    if ((is_any<JsxEmitNone, JsxEmitPreserve, JsxEmitReactNative>(options->jsx))) {
        if (auto factory = c->get_jsx_factory_entity(n)) entity(factory, n);
        if (auto fragment = is_fragment ? c->get_jsx_fragment_factory_entity(n) : nullptr) entity(fragment, n);
        if (opening) {
            auto root = opening->tag_name();
            while (is_property_access_expression(root)) root = root->expression();
            bool is_tag =
                root == opening->tag_name() && is_identifier(root) && Scanner::is_intrinsic_jsx_name(root->text());
            if (auto to = is_identifier(root) && !is_tag ? rename(root) : Str(); to != "") {
                replace(root, to);
                if (is_jsx_element(n))
                    change(at(n->as_jsx_element()->closing_element->tag_name()),
                           n->as_jsx_element()->closing_element->tag_name()->end(), jsx_tag(opening->tag_name()));
            }
            erase_types(opening->type_argument_list());
            for (Node* a : opening->attributes()->properties())
                visit(a->kind == KindJsxSpreadAttribute ? a->expression() : a);
        }
        return visit_all(list);
    }
    bool is_classic = program->get_jsx_runtime_import_specifier(file->path_key()).a == "";
    if (!is_classic && !c->get_jsx_namespace_container_for_implicit_import(n))
        current(c->get_jsx_namespace(n), n);
    int slot = change(at(n), n->end());
    auto attributes = opening ? opening->attributes()->properties() : Slice<Node*>();
    Node* key = nullptr;
    bool has_spread = false, has_late_key = false;
    for (auto a : attributes)
        if (is_jsx_spread_attribute(a)) has_spread = true;
        else if (!is_jsx_namespaced_name(a->name()) && a->name()->text() == "key") key = a, has_late_key = has_spread;
    bool creates = is_classic || has_late_key;
    Pieces children;
    int count = 0;
    bool is_spread = false;
    if (list)
        for (auto child : list->nodes) {
            auto value = jsx_value(child);
            if (!len(value)) continue;
            is_spread |= is_jsx_expression(child) && child->as_jsx_expression()->dot_dot_dot_token;
            if (count++) add(children, ", ");
            add(children, value);
        }
    Str tag;
    if (opening) tag = jsx_tag(opening->tag_name());
    else if (!is_classic) tag = jsx_function("Fragment");
    else {
        auto fragment = c->get_jsx_fragment_factory_entity(n);
        tag = fragment ? entity(fragment, n) : react(n) + ".Fragment";
    }
    Pieces all;
    if (creates) {
        auto factory = c->get_jsx_factory_entity(n);
        Str create = !is_classic ? jsx_function("createElement")
            : factory            ? entity(factory, n)
                                 : react(n) + ".createElement";
        if (factory && is_identifier(factory) && is_commonjs && Strings::contains(create, "."))
            create = "(0, " + create + ")";
        all = joined(create + "(" + tag + ", ", jsx_attributes(attributes, nullptr, true));
        if (count) add(all, joined(", ", children));
    } else {
        if (count > 1 || is_spread) children = joined("[", children, "]");
        bool is_dev = options->jsx == JsxEmitReactJSXDev, is_static = count > 1 || is_spread;
        auto others = Core::filter(attributes, [&](Node* a) { return a != key; });
        all = joined(jsx_function(is_dev          ? Str("jsxDEV")
                                      : is_static ? Str("jsxs")
                                                  : Str("jsx"))
                         + "(" + tag + ", ",
                     jsx_attributes(others, children, false));
        if (key) add(all, joined(", ", key->initializer() ? jsx_value(key->initializer()) : joined("true")));
        else if (is_dev) add(all, ", void 0");
        if (is_dev) {
            if (jsx_file == "") jsx_file = own("_jsxFileName");
            auto [line, column] = Scanner::get_ecma_line_and_utf16_character_of_position(file, at(n));
            add(all,
                ", " + Str(is_static ? Str("true") : Str("false")) + ", { fileName: " + jsx_file + ", lineNumber: "
                    + Strconv::itoa(line + 1) + ", columnNumber: " + Strconv::itoa(int(column) + 1) + " }, this");
        }
    }
    add(all, ")");
    edits[slot].pieces = all;
}

Str react(Node* place) {
    Str name = options->react_namespace == "" ? Str("React") : options->react_namespace;
    return current(name, place);
}
