// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Parser {
Slice<Str> remove_leading_newlines(Slice<Str> comments) {
    int i = 0;
    while (i < len(comments) && Strings::trim_left(comments[i], "\r\n") == "") i++;
    return comments.from(i);
}

Str trim_end(Str s) { return Strings::trim_right_func(s, StringUtil::is_white_space_like); }

Slice<Str> remove_trailing_whitespace(Slice<Str> comments) {
    auto end = len(comments);
    for (auto i = len(comments) - 1; i >= 0; --i) {
        if (auto trimmed = trim_end(comments[i]); trimmed == "") {
            end = i;
        } else {
            comments[i] = trimmed;
            break;
        }
    }
    return comments.to(end);
}

bool is_jsdoc_link_tag(Str kind) { return kind == "link" || kind == "linkcode" || kind == "linkplain"; }

bool is_object_or_object_array_type_reference(Node* node) {
    switch (node->kind) {
        case KindObjectKeyword: return true;
        case KindArrayType: return is_object_or_object_array_type_reference(node->as_array_type_node()->element_type);
        default: {
            if (is_type_reference_node(node)) {
                auto ref = node->as_type_reference_node();
                return Ast::is_identifier(ref->type_name) && ref->type_name->text() == "Object"
                    && !ref->NodeWithTypeArgumentsBase::type_arguments;
            }
            return false;
        }
    }
}

bool texts_equal(Node* a, Node* b) {
    while (!Ast::is_identifier(a) || !Ast::is_identifier(b)) {
        if (!Ast::is_identifier(a) && !Ast::is_identifier(b)
            && a->as_qualified_name()->right->text() == b->as_qualified_name()->right->text()) {
            a = a->as_qualified_name()->left;
            b = b->as_qualified_name()->left;
        } else {
            return false;
        }
    }
    return a->text() == b->text();
}

enum { StartsOperand = 1, StartsPlainType = 2, EndsExpression = 4 };

static constexpr auto token_uses = [] {
    struct {
        u8 of[KindCount] = {};
    } t;
    for (auto k : {KindIdentifier, KindStringLiteral, KindNumericLiteral, KindThisKeyword, KindNullKeyword,
                   KindTrueKeyword, KindFalseKeyword})
        t.of[k] |= StartsOperand;
    for (auto k : {KindIdentifier, KindStringLiteral, KindNullKeyword, KindTrueKeyword, KindFalseKeyword,
                   KindAnyKeyword, KindUnknownKeyword, KindStringKeyword, KindNumberKeyword, KindBooleanKeyword,
                   KindUndefinedKeyword, KindNeverKeyword, KindVoidKeyword, KindObjectKeyword})
        t.of[k] |= StartsPlainType;
    for (auto k : {KindCommaToken, KindSemicolonToken, KindColonToken, KindCloseParenToken, KindCloseBracketToken,
                   KindCloseBraceToken, KindEndOfFile})
        t.of[k] |= EndsExpression;
    return t;
}();

bool is_missing_node_list(NodeList* list) { return list && list->nodes.begin() == missing_list_nodes.begin(); }

bool is_double_quoted_string(Node* node) {
    return is_string_literal(node) && !(node->as_string_literal()->token_flags & TokenFlagsSingleQuote);
}

Node* find_commonjs_module_indicator(Node* node) {
    Node* found{};
    auto visit = [&](this auto& visit, Node* n) -> bool {
        if (is_commonjs_module_indicator(n)) {
            found = n;
            return true;
        }
        return n->for_each_child(visit);
    };
    visit(node);
    return found;
}

bool is_commonjs_module_indicator(Node* node) {
    if (is_any<JSDeclarationKindModuleExports, JSDeclarationKindExportsProperty,
               JSDeclarationKindObjectDefinePropertyExports>(get_assignment_declaration_kind(node)))
        return true;
    return is_require_call(node, false);
}

bool is_export_modifier(Node* modifier) { return modifier->kind == KindExportKeyword; }

bool is_type_heritage_clause(bool is_interface, Ast::Kind token) {
    return is_interface && token == KindExtendsKeyword || !is_interface && token == KindImplementsKeyword;
}

bool is_valid_heritage_type_reference_expression(Node* node) {
    if (Ast::is_identifier(node)) return node_is_present(node);
    return is_property_access_expression(node) && !Ast::is_optional_chain(node) && node_is_present(node->name())
        && is_valid_heritage_type_reference_expression(node->expression());
}

bool modifier_list_has_async(ModifierList* modifiers) {
    return modifiers && (modifiers->modifier_flags & ModifierFlagsAsync);
}

Str get_space_suggestion(Str expression_text) {
    for (auto keyword : viable_keyword_suggestions)
        if (len(expression_text) > len(keyword) + 2 && Strings::has_prefix(expression_text, keyword))
            return keyword + " " + expression_text.from(len(keyword));
    return "";
}

bool is_contextual_type_prefix_keyword(Ast::Kind token) {
    return is_any<KindKeyOfKeyword, KindUniqueKeyword, KindReadonlyKeyword, KindInferKeyword>(token);
}

bool type_has_arrow_function_blocking_parse_error(Node* node) {
    switch (node->kind) {
        case KindTypeReference: return node_is_missing(node->as_type_reference_node()->type_name);
        case KindFunctionType: case KindConstructorType:
            return is_missing_node_list(node->function_like_data()->parameters)
                || type_has_arrow_function_blocking_parse_error(node->type());
        case KindParenthesizedType: return type_has_arrow_function_blocking_parse_error(node->type());
    }
    return false;
}

bool should_consume_binary_operator(Ast::Kind operator_, OperatorPrecedence operator_precedence,
                                    OperatorPrecedence current_precedence) {
    if (operator_precedence > current_precedence) return true;
    return operator_precedence == current_precedence && operator_ == KindAsteriskAsteriskToken;
}

bool is_reserved_word(Ast::Kind token) { return KindFirstReservedWord <= token && token <= KindLastReservedWord; }

Slice<Diagnostic*> attach_file_to_diagnostics(Slice<Diagnostic*> diagnostics, SourceFile* file) {
    for (auto d : diagnostics) {
        d->set_file(file);
        for (auto r : d->related_information()) r->set_file(file);
    }
    return diagnostics;
}

Slice<Pragma> get_comment_pragmas(NodeFactory* f, Str source_text) {
    Slice<Pragma> pragmas{};
    Scanner::get_leading_comment_ranges(f, source_text, 0)([&](CommentRange comment_range) -> bool {
        auto comment = source_text.sub(comment_range.pos(), comment_range.end());
        pragmas.push_all(extract_pragmas(comment_range, comment));
        return true;
    });
    return pragmas;
}

Slice<Pragma> extract_pragmas(CommentRange comment_range, Str text) {
    if (comment_range.kind == KindSingleLineCommentTrivia) {
        int pos = 2;
        auto triple_slash = match(text, pos, "/");
        if (triple_slash) pos++;
        pos = skip_blanks(text, pos);
        if (triple_slash && match(text, pos, "<")) {
            if (extract_name(text, pos + 1) != "reference") return nullptr;
            pos += 10;
            auto args = make_map<Str, PragmaArgument>();
            while (true) {
                pos = skip_blanks(text, pos);
                if (match(text, pos, "/>")) break;
                auto arg_name = extract_name(text, pos);
                if (arg_name == "") break;
                pos = skip_blanks(text, pos + len(arg_name));
                if (!match(text, pos, "=")) break;
                pos = skip_blanks(text, pos + 1);
                auto [value, ok] = extract_quoted_string(text, pos);
                if (!ok) break;
                args.set(arg_name, init<PragmaArgument>([&](PragmaArgument& o_) {
                             o_.name = arg_name;
                             o_.value = value;
                             static_cast<TextRange&>(o_) = new_text_range(comment_range.pos() + pos + 1,
                                                                          comment_range.pos() + pos + 1 + len(value));
                         }));
                pos += len(value) + 2;
            }
            return slice_of<Pragma>(init<Pragma>([&](Pragma& o_) {
                static_cast<CommentRange&>(o_) = comment_range;
                o_.name = "reference";
                o_.args = args;
            }));
        }
        if (match(text, pos, "@")) {
            ++pos;
            auto pragma_name = extract_name(text, pos);
            if (!(pragma_name == "ts-check" || pragma_name == "ts-nocheck")) return nullptr;
            return slice_of<Pragma>(init<Pragma>([&](Pragma& o_) {
                static_cast<CommentRange&>(o_) = comment_range;
                o_.name = pragma_name;
            }));
        }
    }
    if (comment_range.kind == KindMultiLineCommentTrivia) {
        text = Strings::trim_suffix(text, "*/");
        int pos = 2;
        Slice<Pragma> pragmas{};
        while (true) {
            if (pos = skip_to(text, pos, "@"); pos < 0) break;
            auto name_pos = pos + 1;
            auto name_end = skip_non_blanks(text, name_pos);
            if (name_end == name_pos) {
                ++pos;
                continue;
            }
            auto line_end = line_end_pos(text, pos);
            auto pragma_name = Strings::to_lower(text.sub(name_pos, name_end));
            if (pragma_name == "jsx" || pragma_name == "jsxfrag" || pragma_name == "jsximportsource"
                || pragma_name == "jsxruntime") {
                auto start = skip_blanks(text, name_end);
                if (auto arg_end = skip_non_blanks(text, start); arg_end != start) {
                    auto args = make_map<Str, PragmaArgument>(1);
                    args.set("factory", init<PragmaArgument>([&](PragmaArgument& o_) {
                                 o_.name = "factory";
                                 o_.value = text.sub(start, arg_end);
                                 static_cast<TextRange&>(o_) =
                                     new_text_range(comment_range.pos() + start, comment_range.pos() + arg_end);
                             }));
                    pragmas.push(init<Pragma>([&](Pragma& o_) {
                        static_cast<CommentRange&>(o_) = comment_range;
                        o_.name = pragma_name;
                        o_.args = args;
                    }));
                }
            }
            pos = line_end;
        }
        return pragmas;
    }
    return nullptr;
}

bool match(Str text, int pos, Str s) { return Strings::has_prefix(text.from(pos), s); }

int skip_blanks(Str text, int pos) {
    while (pos < len(text) && (text[pos] == ' ' || text[pos] == '\t')) pos++;
    return pos;
}

int skip_non_blanks(Str text, int pos) {
    while (pos < len(text) && (text[pos] != ' ' && text[pos] != '\t' && text[pos] != '\r' && text[pos] != '\n')) pos++;
    return pos;
}

int skip_to(Str text, int pos, Str s) {
    if (pos >= len(text)) return -1;
    auto i = Strings::index(text.from(pos), s);
    if (i < 0) return -1;
    return pos + i;
}

int line_end_pos(Str text, int pos) {
    while (pos < len(text)) {
        auto [ch, size] = Utf8::decode_rune_in_string(text.from(pos));
        if (StringUtil::is_line_break(ch)) return pos;
        pos += size;
    }
    return len(text);
}

Str extract_name(Str text, int pos) {
    auto start = pos;
    while (pos < len(text)
           && (text[pos] >= 'A' && text[pos] <= 'Z' || text[pos] >= 'a' && text[pos] <= 'z' || text[pos] == '-'))
        ++pos;
    return Strings::to_lower(text.sub(start, pos));
}

Tup2<Str, bool> extract_quoted_string(Str text, int pos) {
    if (pos == len(text)) return {"", false};
    auto quote = text[pos];
    if (quote != '\'' && quote != '"') return {"", false};
    ++pos;
    auto start = pos;
    while (pos < len(text) && text[pos] != quote) pos++;
    if (pos == len(text)) return {"", false};
    return {text.sub(start, pos), true};
}

bool is_same_entity_name(Node* expression, Node* name) {
    if (Ast::is_identifier(expression) && Ast::is_identifier(name)) {
        return expression->text() == name->text();
    } else if (is_property_access_expression(expression) && is_qualified_name(name)) {
        return expression->name()->text() == name->as_qualified_name()->right->text()
            && is_same_entity_name(expression->expression(), name->as_qualified_name()->left);
    }
    return false;
}

Tup2<ParameterDeclaration*, bool> find_matching_parameter(Node* fun, JSDocParameterOrPropertyTag* parameter_tag,
                                                          Node* js_doc) {
    int tag_index = -1;
    int param_count = -1;
    for (auto tag : js_doc->as_jsdoc()->tags->nodes) {
        if (tag->kind == KindJSDocParameterTag) {
            ++param_count;
            if (tag->as_jsdoc_parameter_or_property_tag() == parameter_tag) {
                tag_index = param_count;
                break;
            }
        }
    }
    for (auto [parameter_index, parameter] : enumerate(fun->parameters())) {
        if (parameter->name()->kind == KindIdentifier) {
            if (parameter_tag->name()->kind == KindIdentifier
                && (parameter->name()->text() == parameter_tag->name()->text()
                    || parameter_index == tag_index && len(parameter_tag->name()->text()) == 0)) {
                return {parameter->as_parameter_declaration(), true};
            }
        } else if (parameter_index == tag_index) {
            return {parameter->as_parameter_declaration(), true};
        }
    }
    return {nullptr, false};
}

Node* skip_satisfies_expressions(Node* node) {
    while (node && node->kind == KindSatisfiesExpression) node = node->expression();
    return node;
}

Node* get_function_like_host(Node* host) {
    auto fun = host;
    switch (host->kind) {
        case KindVariableStatement:
            if (auto nodes = host->as_variable_statement()
                                 ->declaration_list->as_variable_declaration_list()
                                 ->declarations->nodes;
                len(nodes) != 0)
                fun = nodes[0]->initializer();
            break;
        case KindPropertyAssignment: case KindPropertyDeclaration: fun = host->initializer(); break;
        case KindExportAssignment: case KindReturnStatement: fun = host->expression(); break;
        case KindExpressionStatement: fun = get_right_most_assigned_expression(host->expression()); break;
    }
    fun = skip_satisfies_expressions(fun);
    if (is_function_like(fun)) return fun;
    return nullptr;
}

ClassLikeBase* get_class_like_data(Node* parent) {
    switch (parent->kind) {
        case KindClassDeclaration: return parent->as_class_declaration();
        case KindClassExpression: return parent->as_class_expression();
    }
    return nullptr;
}

}
