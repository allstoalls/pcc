// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

Str helper(Str name) {
    helpers.add(name);
    if (options->import_helpers == TSTrue && is_module) return is_commonjs ? "tslib_1." + name : name;
    if (name == "__importStar" || name == "__exportStar") helpers.add("__createBinding");
    if (name == "__importStar") helpers.add("__setModuleDefault");
    return name;
}

Pieces specifier(Node* n) {
    if (!is_string_literal_like(n)) return joined(part(n));
    Str name = n->text(), extension = try_get_extension_from_path(name);
    if (options->rewrite_relative_import_extensions != TSTrue || !path_is_relative(name)
        || is_declaration_file_name(name) || !Strings::has_suffix(extension, "ts") && extension != ".tsx")
        return joined(part(n));
    Str to = OutputPaths::get_output_extension_for_file_name(RootedFilePath(name), options->jsx);
    return joined(quoted(name.to(name.n - extension.n) + to));
}

Str module_name(Node* specifier) {
    if (!specifier || !is_string_literal_like(specifier)) return unique("_");
    Str name = specifier->text();
    name = name.from(Strings::last_index_byte(Strings::trim_suffix(name, "/"), '/') + 1);
    Strings::Builder b;
    if (name.n && isdigit(name[0])) b.write_byte('_');
    for (int i = 0; i < name.n; ++i) b.write_byte(isalnum(u8(name[i])) || u8(name[i]) >= 0x80 ? name[i] : '_');
    return unique(b.string());
}

Pieces required(Node* n, bool has_star, bool has_default) {
    auto require = joined("require(", specifier(n), ")");
    if (!has_star && !has_default) return require;
    return joined(helper(has_star ? Str("__importStar") : Str("__importDefault")) + "(", require, ")");
}

void find_names() {
    Collections::Set<Str> functions, seen;
    for (auto n : file->statements->nodes)
        if (is_function_declaration(n) && !is_erased(n)) functions.add(name_of(n));
    auto begin = [&](Str local, Str as) {
        if (!seen.add_if_absent(as)) return;
        if (functions.has(local)) exported_functions.push(property_of("exports", as) + " = " + local + ";");
        else exported_values.push(property_of("exports", as) + " = ");
    };
    auto export_as = [&](Str name, Str as) {
        if (is_commonjs) exports.ref(name).push(as), begin(name, as);
    };
    for (auto n : file->statements->nodes) {
        if (n->flags & NodeFlagsReparsed) continue;
        bool is_export = has_modifier(n, ModifierFlagsExport);
        if (is_import_equals_declaration(n)) {
            Str name = n->name()->text();
            imports.set(name, n);
            if (!is_commonjs || !is_export) continue;
            places.set(n, "exports." + name);
            if (!is_external_module_reference(n->as_import_equals_declaration()->module_reference) && !is_erased(n)
                && is_value(n))
                begin("", name);
        } else if (is_import_declaration(n) && n->import_clause() && !is_erased(n)) {
            auto clause = n->import_clause();
            Str module = is_commonjs ? module_name(n->module_specifier()) : Str();
            auto add = [&](Node* declaration, Str property) {
                imports.set(declaration->name()->text(), declaration);
                if (is_commonjs && property != "") places.set(declaration, property_of(module, property));
            };
            if (clause->name()) add(clause, "default");
            if (auto bindings = clause->as_import_clause()->named_bindings; !bindings) continue;
            else if (is_namespace_import(bindings)) add(bindings, "");
            else
                for (auto e : bindings->elements())
                    if (!e->is_type_only()) add(e, e->property_name_or_name()->text());
        } else if (is_export_declaration(n) && !n->is_type_only()) {
            auto clause = n->as_export_declaration()->export_clause;
            if (!clause || !is_commonjs) continue;
            if (is_namespace_export(clause)) begin("", clause->name()->text());
            else
                for (auto e : clause->elements())
                    if (e->is_type_only() || !is_js && !is_value(e)) continue;
                    else if (n->module_specifier()) begin("", e->name()->text());
                    else export_as(e->property_name_or_name()->text(), e->name()->text());
        } else if (is_variable_statement(n) && is_export && is_commonjs) {
            for (auto d : declarations_of(n->as_variable_statement()->declaration_list))
                each_name(d->name(), [&](Str name) {
                    if (is_erased(n)) exports.ref(name);
                    else export_as(name, name);
                });
        } else if (is_export && !is_erased(n) && is_commonjs) {
            Str name = name_of(n);
            if (Slices::contains(exports.ref(name), name)) continue;
            if (!has_modifier(n, ModifierFlagsDefault)) export_as(name, name);
            else if (functions.has(name)) export_as(name, "default");
            else exports.ref(name).push("default");
        }
    }
}

Str exports_of(Str local, Str value) {
    auto names = is_commonjs && !len(containers) && exports.has(local) ? exports[local] : Slice<Str>();
    return assign_to(names, value);
}

static Str assign_to(Slice<Str> names, Str value) {
    for (auto name : names) value = property_of("exports", name) + " = " + value;
    return value;
}

void export_after(Node* n, Slice<Str> names) {
    Str text;
    for (auto name : names) {
        if (len(containers)) text = text + "\n" + indent(n) + in_container(name) + " = " + name + ";";
        else if (exports.has(name))
            for (auto as : exports[name]) text = text + "\n" + property_of("exports", as) + " = " + name + ";";
    }
    if (text.n) after(n->end(), text);
}

void visit_export_assignment(Node* n) {
    auto e = n->expression();
    bool is_equals = n->as_export_assignment()->is_export_equals;
    if (!is_js && options->verbatim_module_syntax != TSTrue && is_identifier(e) && !is_value(n)) return remove_node(n);
    bool is_left = !is_commonjs && !is_equals;
    if (is_equals && !is_commonjs && options->get_emit_module_kind() != ModuleKindPreserve) return remove_node(n);
    is_still_module |= is_left;
    if (is_equals) {
        remove(leading(n), n->end());
        exported = joined("module.exports = ", part(e), ";\n");
    } else if (!is_left) change(at(n), at(e), "exports.default = ");
    visit(e);
}

void visit_export(Node* n) {
    auto d = n->as_export_declaration();
    Node *clause = d->export_clause, *from = d->module_specifier;
    if (n->is_type_only()) return remove_node(n);
    bool is_list = clause && !is_namespace_export(clause);
    Slice<Node*> kept;
    if (is_list)
        for (auto e : clause->elements()) {
            if (e->is_type_only() || !is_js && options->verbatim_module_syntax != TSTrue && !is_value(e)) continue;
            kept.push(e);
            auto name = e->property_name_or_name();
            if (!from && is_identifier(name)) rename(name->text(), find(name->text(), n), n);
        }
    if (is_list && !len(kept) && options->verbatim_module_syntax != TSTrue) return remove_node(n);
    if (!is_commonjs) {
        is_still_module = true;
        if (is_list && len(kept) < len(clause->elements()))
            change(at(clause), clause->end(),
                   "{ " + Strings::join(Core::map<Node*, Str>(kept, [&](Node* e) { return text(e); }), ", ") + " }");
        if (from) change(at(from), from->end(), specifier(from));
        if (clause && !is_list && options->module <= ModuleKindES2015) {
            Str module = module_name(from);
            change(at(n), at(from), "import * as " + module + " from ");
            after(n->end(), "\nexport { " + module + " as " + clause->name()->text() + " };");
        }
        return;
    }
    if (!from) return remove_node(n);
    if (!clause)
        return change(at(n), n->end(), helper("__exportStar") + "(", required(from, false, false), ", exports);"),
               void();
    if (!is_list) {
        change(at(n), n->end(), property_of("exports", clause->name()->text()) + " = ", required(from, true, false),
               ";");
        return;
    }
    Str module = module_name(from), getters;
    for (auto e : kept)
        getters = getters + "\n"
            + getter(e->name()->text(),
                     property_of(is_default(e) ? helper("__importDefault") + "(" + module + ")" : module,
                                 e->property_name_or_name()->text()));
    change(at(n), n->end(), "var " + module + " = ", required(from, false, false), ";" + getters);
}

Str getter(Str name, Str value) {
    return "Object.defineProperty(exports, " + quoted(name) + ", { enumerable: true, get: function () { return " + value
        + "; } });";
}

void finish_imports(Slice<Node*> statements) {
    for (int i = len(statements) - 1; i >= 0; --i)
        if (auto n = statements[i]; is_import_equals_declaration(n)) finish_import_equals(n);
        else if (is_import_declaration(n) && !(n->flags & NodeFlagsReparsed)) finish_import(n);
}

void finish_import(Node* n) {
    if (is_erased(n)) return remove_node(n);
    auto from = n->module_specifier();
    auto clause = n->import_clause();
    if (!clause) {
        is_still_module = true;
        if (is_commonjs) change(at(n), n->end(), required(from, false, false), ";");
        else change(at(from), from->end(), specifier(from));
        return;
    }
    bool keeps_all = is_js || options->verbatim_module_syntax == TSTrue;
    auto is_kept = [&](Node* declaration) { return keeps_all || used.has(declaration); };
    Node *name = clause->name() && is_kept(clause) ? clause : nullptr,
         *bindings = clause->as_import_clause()->named_bindings.get(), *space = nullptr;
    Slice<Node*> kept;
    if (bindings && is_namespace_import(bindings)) space = is_kept(bindings) ? bindings : nullptr;
    else if (bindings)
        for (auto e : bindings->elements())
            if (!e->is_type_only() && is_kept(e)) kept.push(e);
    if (!name && !space && !len(kept) && options->verbatim_module_syntax != TSTrue) return remove_node(n);
    if (!is_commonjs) {
        is_still_module = true;
        change(at(from), from->end(), specifier(from));
        bool is_shorter =
            bindings && !space && (is_namespace_import(bindings) || len(kept) < len(bindings->elements()));
        if (clause->name() && !name || is_shorter) {
            Str list = Strings::join(Core::map<Node*, Str>(kept, [&](Node* e) { return text(e); }), ", ");
            Slice<Str> parts;
            if (name) parts.push(name->name()->text());
            if (space) parts.push(text(space));
            if (len(kept) || !name && !space) parts.push(list == "" ? Str("{}") : "{ " + list + " }");
            change(at(clause), clause->end(), Strings::join(parts, ", "));
        }
        return;
    }
    int defaults = len(Core::filter(kept, is_default));
    bool has_star = space || defaults && defaults < len(kept) || name && defaults < len(kept);
    Str getters;
    auto add_getters = [&](Node* declaration) {
        Str local = declaration->name()->text(), place = places[declaration];
        if (exports.has(local))
            for (auto as : exports[local]) getters = getters + "\n" + getter(as, place == "" ? local : place);
    };
    auto assign = [&](Node* declaration, Str value) {
        if (exports.has(declaration->name()->text()))
            for (auto as : exports[declaration->name()->text()])
                getters = getters + "\n" + property_of("exports", as) + " = " + value + ";";
    };
    if (name) assign(name, places[name]);
    if (space) assign(space, space->name()->text());
    for (auto e : kept) add_getters(e);
    Str local = space ? space->name()->text() : Str(), module = local;
    if (name || !space) {
        Str place = places[name ? name : len(kept) ? kept[0].get() : clause];
        module = place == "" ? module_name(from) : place.to(Strings::index_any(place, ".["));
        local = space ? ", " + local + " = " + module : Str();
    } else local = "";
    change(at(n), n->end(), "const " + module + " = ", required(from, has_star, name || defaults),
           local + ";" + getters);
}

void finish_import_equals(Node* n) {
    auto reference = n->as_import_equals_declaration()->module_reference;
    Str name = n->name()->text();
    bool is_module_reference = is_external_module_reference(reference);
    bool is_export = has_modifier(n, ModifierFlagsExport);
    bool is_kept = !is_module && n->parent == file || is_module_reference && options->verbatim_module_syntax == TSTrue
        || used.has(n) || is_export;
    if (n->is_type_only() || has_modifier(n, ModifierFlagsAmbient) || !is_kept || !is_js && !is_value(n))
        return remove_node(n);
    Str keyword = is_module_reference ? Str("const ") : Str("var "), place = keyword + name;
    if (is_export && len(containers)) place = in_container(name);
    else if (is_export && is_commonjs) place = "exports." + name;
    else if (is_export) is_still_module = true, place = "export " + place;
    if (!is_export && !len(containers)) export_after(n, slice_of<Str>(name));
    if (!is_module_reference) return change(at(n), n->end(), place + " = " + entity(reference, n) + ";"), void();
    if (!is_commonjs && options->get_emit_module_kind() < ModuleKindNode16) return remove_node(n);
    is_still_module = true;
    if (!is_commonjs && options->get_emit_module_kind() >= ModuleKindNode16
        && options->get_emit_module_kind() != ModuleKindPreserve)
        needs_require = true;
    change(at(n), n->end(), place + " = " + (needs_require ? require_name() + "(" : Str("require(")),
           specifier(reference->expression()), ");");
}

int top() {
    int at = Strings::has_prefix(src, "#!") ? max(Strings::index_byte(src, '\n'), 0) : 0, found = at;
    auto statements = file->statements->nodes;
    for (auto s : statements)
        if (!is_prologue_directive(s)) break;
        else has_strict |= text(s->expression()).sub(1, 11) == "use strict", found = s->end();
    if (found != at) return found;
    while (true) {
        while (at < src.n && isspace(u8(src[at]))) at++;
        bool is_line = Strings::has_prefix(src.from(at), "//");
        if (!is_line && !Strings::has_prefix(src.from(at), "/*")) return found;
        int size = Strings::index(src.from(at), is_line ? Str("\n") : Str("*/"));
        if (size < 0) return found;
        at += size + (is_line ? 1 : 2);
        int lines = is_line;
        for (int i = at; i < src.n && isspace(u8(src[i])); ++i) lines += src[i] == '\n';
        if (lines > 1) found = at;
    }
}

Str start() {
    Slice<Str> lines;
    auto kind = options->get_emit_module_kind();
    bool is_strict =
        has_strict || is_module && kind >= ModuleKindES2015 && (kind == ModuleKindPreserve || !is_commonjs);
    if (auto s = file->statements->nodes; !is_strict && len(s) && is_prologue_directive(s[0]))
        before(at(s[0]), "\"use strict\";\n");
    else if (!is_strict) lines.push("\"use strict\";");
    auto import_from = [&](Str names, Str module) {
        lines.push("import { " + names + " } from " + quoted(module) + ";");
    };
    if (needs_require) {
        Str create = own("_createRequire");
        import_from("createRequire as " + create, "module");
        lines.push("const " + require_name() + " = " + create + "(import.meta.url);");
    }
    if (Collections::Set<Str>::len(&helpers) && options->import_helpers == TSTrue && is_module) {
        auto names = Slices::collect(Maps::keys(helpers.m));
        Slices::sort(names);
        if (!is_commonjs) import_from(Strings::join(names, ", "), "tslib");
    } else if (options->no_emit_helpers != TSTrue) {
        Str all(helper_texts, sizeof helper_texts);
        for (int from = 0; from < all.n;) {
            int size = Strings::index(all.from(from), "\nvar __"), to = size < 0 ? all.n - 1 : from + size;
            if (helpers.has(all.sub(from + 4, from + Strings::index_byte(all.from(from), '=') - 1)))
                lines.push(all.sub(from, to));
            from = to + 1;
        }
    }
    if (len(file_scope.names)) lines.push("var " + Strings::join(file_scope.names, ", ") + ";");
    if (is_commonjs) {
        bool is_object = Core::some<Node*>(file->statements->nodes, [&](Node* n) {
            return is_export_assignment(n) && n->as_export_assignment()->is_export_equals
                && (!is_identifier(n->expression()) || is_value(n));
        });
        if (!is_object) lines.push("Object.defineProperty(exports, \"__esModule\", { value: true });");
        for (int i = 0; i < len(exported_values); i += 50) {
            auto some = exported_values.sub(i, min(i + 50, len(exported_values)));
            Slices::reverse(some);
            lines.push(Strings::join(some, "") + "void 0;");
        }
        lines.push_all(exported_functions);
        if (len(helpers.m) && options->import_helpers == TSTrue) lines.push("const tslib_1 = require(\"tslib\");");
    }
    HashMap<Str, Slice<Str>> jsx;
    Slice<Str> modules;
    for (auto [name, module] : jsx_functions) {
        if (!jsx.has(module)) modules.push(module);
        jsx.ref(module).push(name);
    }
    Slices::sort(modules);
    for (auto module : modules) {
        auto names = jsx[module];
        Slices::sort(names);
        if (is_commonjs) lines.push("const " + jsx_modules[module] + " = require(" + quoted(module) + ");");
        else
            import_from(
                Strings::join(Core::map<Str, Str>(names, [&](Str n) { return n + " as " + jsx_names[n]; }), ", "),
                module);
        is_still_module = true;
    }
    if (jsx_file != "") lines.push("const " + jsx_file + " = " + quoted(file->file_name()) + ";");
    return Strings::join(lines, "\n");
}

bool write(Output& out) {
    scope = &file_scope;
    int begin = top(), slot = change(begin, begin), bottom = after(src.n);
    find_names();
    auto statements = file->statements;
    visit_statements(statements);
    finish_imports(statements->nodes);
    Str above = start();
    int from = edits[slot].from;
    if (above != "") {
        bool is_in_line = from && src[from - 1] != '\n';
        edits[slot].pieces = joined(is_in_line ? "\n" + above : above + "\n");
    }
    if (is_module && !is_commonjs && !is_still_module && options->get_emit_module_kind() != ModuleKindPreserve)
        add(exported, "export {};\n");
    if (len(exported)) edits[bottom].pieces = joined(src.n && src[src.n - 1] == '\n' ? Str() : Str("\n"), exported);
    if (options->remove_comments == TSTrue) remove_comments(file, false);
    if (unsupported) return false;
    sort();
    Edits::write(out, Piece(0, src.n, 0));
    return true;
}
