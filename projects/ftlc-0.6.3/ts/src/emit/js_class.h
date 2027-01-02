// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

namespace Emit {
static bool declares(Node* n, Str name) {
    switch (n->kind) {
        case KindVariableDeclaration: case KindParameter: case KindBindingElement: case KindFunctionDeclaration:
        case KindFunctionExpression: case KindClassDeclaration: case KindClassExpression: case KindEnumDeclaration:
            if (auto id = n->name(); id && is_identifier(id) && id->text() == name) return true;
            break;
        case KindImportEqualsDeclaration:
            if (n->name()->text() == name && !has_modifier(n, ModifierFlagsExport)) return true;
            break;
        case KindModuleDeclaration:
            if (n->name()->text() == name && is_instantiated_module(n, true)) return true;
            break;
        default: break;
    }
    return n->for_each_child([&](Node* child) { return declares(child, name); });
}

static bool ends_like_expression(Node* n) {
    while (true)
        if (is_if_statement(n))
            n = n->as_if_statement()->else_statement ? n->as_if_statement()->else_statement
                                                     : n->as_if_statement()->then_statement;
        else if (is_any<KindForStatement, KindForInStatement, KindForOfStatement, KindWhileStatement,
                        KindLabeledStatement, KindWithStatement>(n->kind))
            n = n->statement();
        else break;
    return is_any<KindVariableStatement, KindExpressionStatement, KindReturnStatement, KindThrowStatement,
                  KindBreakStatement, KindContinueStatement, KindDoStatement, KindExportAssignment,
                  KindExportDeclaration, KindImportDeclaration, KindImportEqualsDeclaration>(n->kind);
}

static void each_name(Node* name, const auto& f) {
    if (is_identifier(name)) f(name->text());
    else if (is_binding_pattern(name))
        for (auto e : name->elements())
            if (e->name()) each_name(e->name(), f);
}

using enum Core::ScriptTarget;

static void each_target(Node* pattern, const auto& f) {
    if (is_identifier(pattern)) return f(pattern);
    pattern->for_each_child([&](Node* child) {
        if (is_property_assignment(pattern) && child == pattern->name()) return false;
        if (is_property_access_expression(child) || is_element_access_expression(child)) return false;
        return each_target(child, f), false;
    });
}

static const char helper_texts[] = {
#embed "../lib/helpers.js"
};

static bool is_default(Node* specifier) { return specifier->property_name_or_name()->text() == "default"; }

static Str property_of(Str object, Str name) {
    return Scanner::is_identifier_text(name, LanguageVariantStandard) ? object + "." + name
                                                                      : object + "[" + quoted(name) + "]";
}

static constexpr auto is_not_there = ModifierFlagsAmbient | ModifierFlagsAbstract;

static Str defined(Str object, Str key, Str value) {
    return "Object.defineProperty(" + object + ", " + key
        + ", { enumerable: true, configurable: true, writable: true, value: " + value + " })";
}

static Node* type_of(Node* m) {
    if (!Ast::is_accessor(m)) return m->type();
    auto pair = get_all_accessor_declarations(m->parent->members(), m);
    auto parameters = pair.set_accessor ? pair.set_accessor->as_node()->parameters() : Slice<Node*>();
    if (len(parameters) && parameters[0]->type()) return parameters[0]->type();
    return pair.get_accessor ? pair.get_accessor->as_node()->type() : nullptr;
}

static const char entity_table[] = {
#embed "../lib/entities.txt"
};

static Str decoded(Str s) {
    Strings::Builder b;
    for (int i = 0; i < s.n; ++i) {
        int end = s[i] == '&' ? Strings::index_byte(s.from(i), ';') : -1;
        Str name = end > 1 && end < 12 ? s.sub(i + 1, i + end) : Str();
        rune r = 0;
        if (name.n && name[0] == '#') {
            bool is_hex = name.n > 1 && name[1] == 'x';
            char* last;
            r = rune(strtol(name.p + 1 + is_hex, &last, is_hex ? 16 : 10));
            if (last != name.p + name.n) r = 0;
        } else if (name.n) {
            static const Str table(entity_table, sizeof entity_table);
            Str entry = "\n" + name + " ";
            if (Strings::has_prefix(table, name + " ")) r = '"';
            if (int at = Strings::index(table, entry); at >= 0) r = strtol(table.p + at + entry.n, nullptr, 10);
        }
        if (r) b.write_rune(r), i += end;
        else b.write_byte(s[i]);
    }
    return b.string();
}

static Str child_text(Str s) {
    Strings::Builder b;
    auto lines = Strings::split(s, "\n");
    bool is_first = true;
    for (int i = 0; i < len(lines); ++i) {
        Str line = Strings::trim_right(lines[i], "\r");
        if (i) line = Strings::trim_left(line, " \t\v\f");
        if (i + 1 < len(lines)) line = Strings::trim_right(line, " \t\v\f");
        if (!line.n) continue;
        if (!std::exchange(is_first, false)) b.write_byte(' ');
        b.write_string(decoded(line));
    }
    return b.string();
}

struct JavaScript : SourceEdits {
    Compiler::Program* program;
    Checker::Checker* c;
    CompilerOptions* options;
    ScriptTarget target;
    bool is_module, is_commonjs, is_js;
    bool has_require;
    bool defines_fields;
    bool keeps_fields;
    Node* unsupported = nullptr;
    const char* reason = nullptr;
    void refuse(Node* n, const char* why) {
        if (!unsupported) unsupported = n, reason = why;
    }
    static Slice<Node*> declarations_of(Node* list) {
        return list->as_variable_declaration_list()->declarations->nodes;
    }
    static Str name_of(Node* declaration) {
        return declaration->name() ? declaration->name()->text() : Str("default_1");
    }
    struct Scope {
        int at = 0;
        Slice<Str> names;
        Slice<Pieces> bindings;
    };
    Scope file_scope, *scope = &file_scope;
    Collections::Set<Node*> used;
    HashMap<Str, Node*> imports = make_map<Str, Node*>();
    HashMap<Node*, Str> places = make_map<Node*, Str>();
    HashMap<Str, Slice<Str>> exports =
        make_map<Str, Slice<Str>>();
    HashMap<Node*, Str> prefixes =
        make_map<Node*, Str>();
    Slice<Node*> containers;
    P<Symbol> decorated{};
    Str decorated_class, decorated_name;
    Str this_name;
    Str own(Str name) { return is_named(name) ? unique(name) : name; }
    template <class F> void in_scope(int at, const F& body, Slice<Pieces> bindings = nullptr) {
        Scope inner{at, nullptr, bindings};
        auto* outer = std::exchange(scope, &inner);
        body();
        scope = outer;
        if (auto all = declarations(inner); len(all)) after(at, all);
    }
    Symbol* find(Str name, Node* place) {
        constexpr auto value = SymbolFlagsValue | SymbolFlagsExportValue | SymbolFlagsAlias;
        return c->resolve_name(place, name, value, nullptr, false, false);
    }
    bool is_indirect = false;
    Str rename(Node* id) {
        return may_be_renamed(id->text()) ? rename(id->text(), c->get_resolved_symbol(id), id) : Str();
    }
    bool may_be_renamed(Str name) {
        return imports.has(name) || len(containers) || exports.has(name) || decorated && name == decorated_class;
    }
    Str in_container(Str name) { return prefix_of(containers[len(containers) - 1]) + "." + name; }
    void visit_all(NodeList* list) {
        if (list)
            for (auto n : list->nodes) visit(n);
    }
    bool has_rest(Node* name) {
        if (!is_object_binding_pattern(name) || target >= Core::ScriptTargetES2018 || !len(name->elements()))
            return false;
        auto last = name->elements()[len(name->elements()) - 1];
        return last->as_binding_element()->dot_dot_dot_token && is_identifier(last->name());
    }
    struct Awaiter {
        Str arguments, super;
        Slice<Str> used;
    };
    Awaiter* awaiter = nullptr;
    bool is_awaited = false;
    HashMap<Node*, Str> reserved = make_map<Node*, Str>();
    Str environment;
    Str resource(Node* list, Str value) {
        return helper("__addDisposableResource") + "(" + environment + ", " + value
            + (list->flags & NodeFlagsConst ? Str(", true)") : Str(", false)"));
    }
    Slice<Str> exported_values, exported_functions;
    bool has_strict = false, needs_require = false;
    Str require_variable;
    Str require_name() { return require_variable == "" ? require_variable = own("__require") : require_variable; }
    Pieces exported;
    bool is_still_module = false;
    struct Class;
    struct Private {
        char kind;
        bool is_static;
        Str state, value, setter;
    };
    Slice<HashMap<Str, Private>> privates;
    bool loses_super = false;
    bool is_lost_private(Node* n) {
        return target < Core::ScriptTargetES2022 && is_property_access_expression(n)
            && is_private_identifier(n->name());
    }
    Node *metadata_place = nullptr,
         *metadata_import = nullptr;
    Str big_int() {
        return target < Core::ScriptTargetES2020 ? Str("typeof BigInt === \"function\" ? BigInt : Object")
                                                 : Str("BigInt");
    }
    Str jsx_file;
    HashMap<Str, Str> jsx_names =
        make_map<Str, Str>();
    HashMap<Str, Str> jsx_functions = make_map<Str, Str>(),
                      jsx_modules =
                          make_map<Str, Str>();
    Collections::Set<Str> helpers;
#include "emit/members/js.cpp"
#include "emit/members/lower.cpp"
#include "emit/members/modules.cpp"
#include "emit/members/classes.cpp"
#include "emit/members/jsx.cpp"
};

}
