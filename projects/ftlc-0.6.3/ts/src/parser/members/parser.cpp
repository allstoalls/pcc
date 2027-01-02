// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

INLINE Node* finish_node(Node* node, int pos) { return finish_node_with_end(node, pos, node_pos()); }

INLINE Node* finish_node_with_end(Node* node, int pos, int end) {
    node->loc = new_text_range(pos, end);
    node->flags |= context_flags;
    if (has_parse_error) {
        node->flags |= NodeFlagsThisNodeHasError;
        has_parse_error = false;
    }
    return node;
}

Node* finish_node(Node* node, int pos, JsdocScannerInfo jsdoc) {
    with_jsdoc(finish_node(node, pos), jsdoc);
    return node;
}

Node* finish_lazy(Node* node, int pos, JsdocScannerInfo jsdoc) {
    finish_node(node, pos, jsdoc)->flags |= NodeFlagsLazy;
    return node;
}

bool is_javascript() { return script_kind == ScriptKindJS || script_kind == ScriptKindJSX; }

SourceFile* parse_json_text() {
    auto pos = node_pos();
    NodeList* statements{};
    Node* eof{};
    if (token == KindEndOfFile) {
        statements = new_node_list(new_text_range(pos, node_pos()), nullptr);
        eof = parse_token_node();
    } else {
        Slice<Node*> expressions{};
        while (token != KindEndOfFile) {
            Node* expression{};
            switch (token) {
                case KindOpenBracketToken: expression = parse_array_literal_expression(); break;
                case KindTrueKeyword: case KindFalseKeyword:
                case KindNullKeyword: expression = parse_token_node(); break;
                case KindMinusToken:
                    if (look_ahead([&](Parser* p) {
                            return p->next_token() == KindNumericLiteral && p->next_token() != KindColonToken;
                        })) {
                        expression = parse_prefix_unary_expression();
                    } else {
                        expression = parse_object_literal_expression();
                    }
                    break;
                case KindNumericLiteral: case KindStringLiteral:
                    if (look_ahead([&](Parser* p) { return p->next_token() != KindColonToken; })) {
                        expression = parse_literal_expression();
                        break;
                    }
                    [[fallthrough]];
                default: expression = parse_object_literal_expression(); break;
            }
            expressions.push(expression);
            if (len(expressions) == 1 && token != KindEndOfFile)
                parse_error_at_current_token(Unexpected_token, nullptr);
        }
        auto expression = expressions[0];
        if (len(expressions) > 1)
            expression = finish_node(factory.make<ArrayLiteralExpression>(
                                         new_node_list(new_text_range(pos, node_pos()), expressions), false),
                                     pos);
        auto statement = finish_node(factory.make<ExpressionStatement>(expression), pos);
        statements = new_node_list(new_text_range(pos, node_pos()), slice_of<Node*>(statement));
        eof = parse_expected_token(KindEndOfFile);
    }
    auto node = finish_node(factory.new_source_file(opts, source_text, statements, eof), pos);
    auto result = node->as_source_file();
    if (len(result->statements->nodes) > 0) validate_json_value(result, result->statements->nodes[0]->expression());
    finish_source_file(result, false);
    return result;
}

void json_error_at(SourceFile* source_file, Node* node, Message* message) {
    auto loc = node_is_missing(node) ? node->loc : skip_range_trivia(node->loc);
    diagnostics.push(new_diagnostic(source_file, loc, message, nullptr));
}

void validate_json_value(SourceFile* source_file, Node* value_expression) {
    if (!value_expression) return;
    switch (value_expression->kind) {
        case KindTrueKeyword: case KindFalseKeyword: case KindNullKeyword: case KindNumericLiteral: return;
        case KindStringLiteral:
            if (!is_double_quoted_string(value_expression))
                json_error_at(source_file, value_expression, String_literal_with_double_quotes_expected);
            return;
        case KindPrefixUnaryExpression:
            if (value_expression->as_prefix_unary_expression()->operator_ != KindMinusToken
                || value_expression->as_prefix_unary_expression()->operand->kind != KindNumericLiteral) {
                break;
            }
            return;
        case KindObjectLiteralExpression:
            validate_json_object_literal(source_file, value_expression->as_object_literal_expression());
            return;
        case KindArrayLiteralExpression:
            for (auto element : value_expression->elements()) validate_json_value(source_file, element);
            return;
    }
    json_error_at(
        source_file, value_expression,
        Property_value_can_only_be_string_literal_numeric_literal_true_false_null_object_literal_or_array_literal);
}

void validate_json_object_literal(SourceFile* source_file, ObjectLiteralExpression* node) {
    for (auto element : node->properties->nodes) {
        if (element->kind != KindPropertyAssignment) {
            json_error_at(source_file, element, Property_assignment_expected);
            continue;
        }
        if (element->name() && !is_double_quoted_string(element->name()))
            json_error_at(source_file, element->name(), String_literal_with_double_quotes_expected);
        validate_json_value(source_file, element->as_property_assignment()->initializer);
    }
}

void initialize_state(SourceFileParseOptions opts, Str source_text, ScriptKind script_kind) {
    factory.sets_parents = true;
    if (script_kind == ScriptKindUnknown)
        panic(Str("ScriptKind must be specified when parsing source file: ") + opts.file_name.as_string());
    if (!scanner) scanner = Scanner::new_scanner();
    else scanner->reset();
    this->opts = opts;
    this->source_text = source_text;
    this->script_kind = script_kind;
    language_variant = get_language_variant(this->script_kind);
    switch (this->script_kind) {
        case ScriptKindJS: case ScriptKindJSX: context_flags = NodeFlagsJavaScriptFile; break;
        case ScriptKindJSON: context_flags = NodeFlagsJavaScriptFile | NodeFlagsJsonFile; break;
        default: context_flags = NodeFlagsNone; break;
    }
    scanner->set_text(this->source_text);
    scanner->set_on_error(
        own([this](Message* a0, int a1, int a2, Slice<Any> a3) mutable -> void { return scan_error(a0, a1, a2, a3); }));
    scanner->set_language_variant(language_variant);
}

void scan_error(Message* message, int pos, int length, Slice<Any> args) {
    parse_error_at_range(new_text_range(pos, pos + length), message, args);
}

COLD Diagnostic* parse_error_at(int pos, int end, Message* message, Slice<Any> args) {
    return parse_error_at_range(new_text_range(pos, end), message, args);
}

COLD Diagnostic* parse_error_at_current_token(Message* message, Slice<Any> args) {
    return parse_error_at_range(scanner->token_range(), message, args);
}

COLD Diagnostic* parse_error_at_range(TextRange loc, Message* message, Slice<Any> args) {
    Diagnostic* result{};
    if (len(diagnostics) == 0 || diagnostics[len(diagnostics) - 1]->pos() != loc.pos()) {
        result = new_diagnostic(nullptr, loc, message, args);
        diagnostics.push(result);
    }
    has_parse_error = true;
    return result;
}

ParserState mark() {
    return ParserState{
        .scanner_state = scanner->mark(), .context_flags = context_flags, .diagnostics_len = len(diagnostics),
        .js_diagnostics_len = len(js_diagnostics), .jsdoc_infos_len = len(jsdoc_infos),
        .statement_has_await_identifier = statement_has_await_identifier, .has_parse_error = has_parse_error,
        .common_js_module_indicator = common_js_module_indicator,
        .jsdoc_has_commonjs_construct = jsdoc_has_commonjs_construct};
}

void rewind(const ParserState& state) {
    scanner->rewind(state.scanner_state);
    token = scanner->token();
    context_flags = state.context_flags;
    diagnostics = diagnostics.sub(0, state.diagnostics_len);
    js_diagnostics = js_diagnostics.sub(0, state.js_diagnostics_len);
    jsdoc_infos = jsdoc_infos.sub(0, state.jsdoc_infos_len);
    statement_has_await_identifier = state.statement_has_await_identifier;
    has_parse_error = state.has_parse_error;
    common_js_module_indicator = state.common_js_module_indicator;
    jsdoc_has_commonjs_construct = state.jsdoc_has_commonjs_construct;
}

bool look_ahead(Func<bool(Parser*)> callback) {
    auto state = mark();
    auto result = callback(this);
    rewind(state);
    return result;
}

INLINE Ast::Kind next_token() {
    if (is_keyword(token) && (scanner->has_unicode_escape() || scanner->has_extended_unicode_escape()))
        parse_error_at_current_token(Keywords_cannot_contain_escape_characters, nullptr);
    token = scanner->scan();
    return token;
}

Ast::Kind next_token_without_check() {
    token = scanner->scan();
    return token;
}

Ast::Kind next_token_jsdoc() {
    token = scanner->scan_jsdoc_token();
    return token;
}

Ast::Kind next_jsdoc_comment_text_token(bool in_backticks) {
    token = scanner->scan_jsdoc_comment_text_token(in_backticks);
    return token;
}

int node_pos() { return scanner->token_full_start(); }

bool has_preceding_line_break() { return scanner->has_preceding_line_break(); }

JsdocScannerInfo jsdoc_scanner_info() {
    if (!scanner->has_preceding_jsdoc_comment()) return JsdocScannerInfo(0);
    JsdocScannerInfo info = JsdocScannerInfoHasJSDoc;
    if (scanner->has_preceding_jsdoc_with_see_or_link()) info |= JsdocScannerInfoHasSeeOrLink;
    return info;
}

SourceFile* parse_source_file_worker() {
    auto is_declaration_file = opts.file_name.is_declaration_file();
    if (is_declaration_file) context_flags |= NodeFlagsAmbient;
    auto pos = node_pos();
    auto statements = parse_list_index(PCSourceElements,
                                       [](Parser* s_, int a0) -> Node* { return s_->parse_toplevel_statement(a0); });
    auto end = node_pos();
    auto end_jsdoc = jsdoc_scanner_info();
    auto eof = parse_token_node();
    with_jsdoc(eof, end_jsdoc);
    if (eof->kind != KindEndOfFile) panic(Str("Expected end of file token from scanner."));
    if (len(reparse_list) != 0) {
        statements.push_all(reparse_list);
        reparse_list = nullptr;
    }
    auto node = finish_node(
        factory.new_source_file(opts, source_text, new_node_list(new_text_range(pos, end), statements), eof), pos);
    auto result = node->as_source_file();
    finish_source_file(result, is_declaration_file);
    if (!result->is_declaration_file && result->external_module_indicator && len(possible_await_spans) > 0) {
        if (auto reparse = finish_node(reparse_top_level_await(result), pos); node != reparse) {
            if (context_flags & NodeFlagsJavaScriptFile)
                common_js_module_indicator = find_commonjs_module_indicator(reparse);
            result = reparse->as_source_file();
            finish_source_file(result, is_declaration_file);
        }
    }
    collect_external_module_references(result);
    if (is_in_js_file(node)) result->set_js_diagnostics(attach_file_to_diagnostics(js_diagnostics, result));
    return result;
}

void finish_source_file(SourceFile* result, bool is_declaration_file) {
    result->comment_directives = scanner->comment_directives();
    result->pragmas = get_comment_pragmas(&factory, source_text);
    process_pragmas_into_fields(result);
    result->set_diagnostics(attach_file_to_diagnostics(diagnostics, result));
    result->set_jsdoc_diagnostics(attach_file_to_diagnostics(jsdoc_diagnostics, result));
    result->is_declaration_file = is_declaration_file;
    result->unchecked = opts.lazy;
    result->language_variant = language_variant;
    result->script_kind = script_kind;
    result->flags |= source_flags;
    result->node_count = factory.node_count;
    result->set_jsdoc_cache(create_jsdoc_cache());
    if (!is_javascript()) result->set_has_lazy_jsdoc(true);
    set_external_module_indicator(result, opts.external_module_indicator_options);
    if (!result->external_module_indicator || result->external_module_indicator == result->as_node()) {
        if (!common_js_module_indicator && jsdoc_has_commonjs_construct)
            common_js_module_indicator = find_commonjs_module_indicator(result->as_node());
        result->commonjs_module_indicator = common_js_module_indicator;
    } else {
        result->commonjs_module_indicator = nullptr;
    }
}

Node* check_commonjs_module_indicator(Node* node) {
    if (!common_js_module_indicator && (node->flags & NodeFlagsJavaScriptFile) && is_commonjs_module_indicator(node)) {
        if (!(node->flags & NodeFlagsJSDoc)) common_js_module_indicator = node;
        else jsdoc_has_commonjs_construct = true;
    }
    return node;
}

HashMap<Node*, Slice<Node*>> create_jsdoc_cache() {
    if (len(jsdoc_infos) == 0) return nullptr;
    auto result = make_map<Node*, Slice<Node*>>(len(jsdoc_infos));
    for (auto info : jsdoc_infos) result.set(info.parent, info.js_docs);
    return result;
}

Node* parse_toplevel_statement(int i) {
    statement_has_await_identifier = false;
    auto statement = parse_statement();
    i += len(reparse_list);
    if (statement_has_await_identifier && !(statement->flags & NodeFlagsAwaitContext)) {
        if (len(possible_await_spans) == 0 || possible_await_spans[len(possible_await_spans) - 1] != i)
            possible_await_spans = append(possible_await_spans, i, i + 1);
        else possible_await_spans[len(possible_await_spans) - 1] = i + 1;
    }
    return statement;
}

Node* reparse_top_level_await(SourceFile* source_file) {
    if (len(possible_await_spans) % 2 == 1)
        panic(Str("possibleAwaitSpans malformed: odd number of indices, not paired into spans."));
    auto statements = slice_of<Node*>();
    auto saved_parse_diagnostics = diagnostics;
    diagnostics = slice_of<Diagnostic*>();
    int after_await_statement = 0;
    for (int i = 0; i < len(possible_await_spans); i += 2) {
        auto next_await_statement = possible_await_spans[i];
        auto prev_statement = source_file->statements->nodes[after_await_statement];
        auto next_statement = source_file->statements->nodes[next_await_statement];
        statements.push_all(source_file->statements->nodes.sub(after_await_statement, next_await_statement));
        auto diagnostic_start = find_index(saved_parse_diagnostics, [&](Diagnostic* diagnostic) {
            return diagnostic->pos() >= prev_statement->pos();
        });
        int diagnostic_end{};
        if (diagnostic_start >= 0) {
            diagnostic_end = find_index(saved_parse_diagnostics.from(diagnostic_start), [&](Diagnostic* diagnostic) {
                return diagnostic->pos() >= next_statement->pos();
            });
        } else {
            diagnostic_end = -1;
        }
        if (diagnostic_start >= 0) {
            Slice<Diagnostic*> slice = diagnostic_end >= 0
                ? saved_parse_diagnostics.sub(diagnostic_start, diagnostic_start + diagnostic_end)
                : saved_parse_diagnostics.from(diagnostic_start);
            diagnostics.push_all(slice);
        }
        auto state = mark();
        context_flags |= NodeFlagsAwaitContext;
        scanner->reset_pos(next_statement->pos());
        next_token();
        after_await_statement = possible_await_spans[i + 1];
        while (token != KindEndOfFile) {
            auto start_pos = scanner->token_full_start();
            auto statement = parse_statement();
            statements.push(statement);
            if (start_pos == scanner->token_full_start()) next_token();
            if (after_await_statement < len(source_file->statements->nodes)) {
                auto last_await_statement = source_file->statements->nodes[after_await_statement - 1];
                if (statement->end() == last_await_statement->end()) break;
                if (statement->end() > last_await_statement->end()) {
                    i += 2;
                    if (i < len(possible_await_spans)) after_await_statement = possible_await_spans[i + 1];
                    else after_await_statement = len(source_file->statements->nodes);
                }
            }
        }
        state.diagnostics_len = len(diagnostics);
        rewind(state);
    }
    if (after_await_statement < len(source_file->statements->nodes)) {
        auto prev_statement = source_file->statements->nodes[after_await_statement];
        statements.push_all(source_file->statements->nodes.from(after_await_statement));
        auto diagnostic_start = find_index(saved_parse_diagnostics, [&](Diagnostic* diagnostic) {
            return diagnostic->pos() >= prev_statement->pos();
        });
        if (diagnostic_start >= 0) diagnostics.push_all(saved_parse_diagnostics.from(diagnostic_start));
    }
    return factory.new_source_file(source_file->parse_options(), source_text,
                                   new_node_list(source_file->statements->loc, statements),
                                   source_file->end_of_file_token);
}

Slice<Node*> parse_list_index(ParsingContext kind, Func<Node*(Parser*, int)> parse_element) {
    auto save_parsing_contexts = parsing_contexts;
    parsing_contexts |= ParsingContexts(1) << kind;
    auto outer_reparse_list = reparse_list;
    reparse_list = nullptr;
    Temp<Node*, 16> room;
    auto list = room.list();
    for (int i = 0; !is_list_terminator(kind); ++i) {
        if (is_list_element(kind, false)) {
            auto elt = parse_element(this, len(list));
            if (len(reparse_list) != 0) {
                for (auto e : reparse_list)
                    if ((is_js_type_alias_declaration(e) || is_js_import_declaration(e)) && kind != PCSourceElements
                        && kind != PCBlockStatements)
                        outer_reparse_list.push(e);
                    else list.push(e);
                reparse_list = nullptr;
            }
            list.push(elt);
            continue;
        }
        if (abort_parsing_list_or_move_to_next_token(kind)) break;
    }
    reparse_list = outer_reparse_list;
    parsing_contexts = save_parsing_contexts;
    return node_slice_arena.clone(list);
}

INLINE NodeList* parse_list(ParsingContext kind, Func<Node*(Parser*)> parse_element) {
    auto pos = node_pos();
    auto nodes = parse_list_index(kind, [&](Parser* p, int) -> Node* { return parse_element(p); });
    return new_node_list(new_text_range(pos, node_pos()), nodes);
}

NodeList* parse_delimited_list(ParsingContext kind, Func<Node*(Parser*)> parse_element) {
    auto pos = node_pos();
    auto save_parsing_contexts = parsing_contexts;
    parsing_contexts |= ParsingContexts(1) << kind;
    Temp<Node*, 16> room;
    auto list = room.list();
    while (true) {
        if (is_list_element(kind, false)) {
            auto start_pos = node_pos();
            auto element = parse_element(this);
            if (!element) {
                parsing_contexts = save_parsing_contexts;
                return nullptr;
            }
            list.push(element);
            if (parse_optional(KindCommaToken)) continue;
            if (is_list_terminator(kind)) break;
            if (token != KindCommaToken && kind == PCEnumMembers)
                parse_error_at_current_token(An_enum_member_name_must_be_followed_by_a_or, nullptr);
            else parse_expected(KindCommaToken);
            if ((kind == PCObjectLiteralMembers || kind == PCImportAttributes) && token == KindSemicolonToken
                && !has_preceding_line_break())
                next_token();
            if (start_pos == node_pos()) next_token();
            continue;
        }
        if (is_list_terminator(kind)) break;
        if (abort_parsing_list_or_move_to_next_token(kind)) break;
    }
    parsing_contexts = save_parsing_contexts;
    return new_node_list(new_text_range(pos, node_pos()), node_slice_arena.clone(list));
}

NodeList* parse_bracketed_list(ParsingContext kind, Func<Node*(Parser*)> parse_element, Ast::Kind opening,
                               Ast::Kind closing) {
    if (parse_expected(opening)) {
        auto result = parse_delimited_list(kind, parse_element);
        parse_expected(closing);
        return result;
    }
    return create_missing_list();
}

NodeList* parse_empty_node_list() { return new_node_list(new_text_range(node_pos(), node_pos()), nullptr); }

NodeList* create_missing_list() {
    auto result = parse_empty_node_list();
    result->nodes = missing_list_nodes;
    return result;
}

bool abort_parsing_list_or_move_to_next_token(ParsingContext kind) {
    parsing_context_errors(kind);
    if (is_in_some_parsing_context()) return true;
    next_token();
    return false;
}

bool is_in_some_parsing_context() {
    Debug::assert(parsing_contexts != 0);
    for (ParsingContext kind = ParsingContext(0); kind < PCCount; kind = ParsingContext(kind + 1)) {
        if (parsing_contexts & (ParsingContexts(1) << kind)) {
            if (is_list_element(kind, true) || is_list_terminator(kind)) return true;
        }
    }
    return false;
}

void parsing_context_errors(ParsingContext context) {
    switch (context) {
        case PCSourceElements:
            if (token == KindDefaultKeyword) parse_error_at_current_token(X_0_expected, Args(Str("export")));
            else parse_error_at_current_token(Declaration_or_statement_expected, nullptr);
            break;
        case PCBlockStatements: parse_error_at_current_token(Declaration_or_statement_expected, nullptr); break;
        case PCSwitchClauses: parse_error_at_current_token(X_case_or_default_expected, nullptr); break;
        case PCSwitchClauseStatements: parse_error_at_current_token(Statement_expected, nullptr); break;
        case PCRestProperties:
        case PCTypeMembers: parse_error_at_current_token(Property_or_signature_expected, nullptr); break;
        case PCClassMembers:
            parse_error_at_current_token(Unexpected_token_A_constructor_method_accessor_or_property_was_expected,
                                         nullptr);
            break;
        case PCEnumMembers: parse_error_at_current_token(Enum_member_expected, nullptr); break;
        case PCHeritageClauseElement: parse_error_at_current_token(Expression_expected, nullptr); break;
        case PCVariableDeclarations:
            if (is_keyword(token))
                parse_error_at_current_token(X_0_is_not_allowed_as_a_variable_declaration_name,
                                             Args(Scanner::token_to_string(token)));
            else parse_error_at_current_token(Variable_declaration_expected, nullptr);
            break;
        case PCObjectBindingElements:
            parse_error_at_current_token(Property_destructuring_pattern_expected, nullptr);
            break;
        case PCArrayBindingElements:
            parse_error_at_current_token(Array_element_destructuring_pattern_expected, nullptr);
            break;
        case PCArgumentExpressions: parse_error_at_current_token(Argument_expression_expected, nullptr); break;
        case PCObjectLiteralMembers: parse_error_at_current_token(Property_assignment_expected, nullptr); break;
        case PCArrayLiteralMembers: parse_error_at_current_token(Expression_or_comma_expected, nullptr); break;
        case PCJSDocParameters: parse_error_at_current_token(Parameter_declaration_expected, nullptr); break;
        case PCParameters:
            if (is_keyword(token))
                parse_error_at_current_token(X_0_is_not_allowed_as_a_parameter_name,
                                             Args(Scanner::token_to_string(token)));
            else parse_error_at_current_token(Parameter_declaration_expected, nullptr);
            break;
        case PCTypeParameters: parse_error_at_current_token(Type_parameter_declaration_expected, nullptr); break;
        case PCTypeArguments: parse_error_at_current_token(Type_argument_expected, nullptr); break;
        case PCTupleElementTypes: parse_error_at_current_token(Type_expected, nullptr); break;
        case PCHeritageClauses: parse_error_at_current_token(Unexpected_token_expected, nullptr); break;
        case PCImportOrExportSpecifiers:
            if (token == KindFromKeyword) parse_error_at_current_token(X_0_expected, Args(Str("}")));
            else parse_error_at_current_token(Identifier_expected, nullptr);
            break;
        case PCJsxAttributes: case PCJsxChildren:
        case PCJSDocComment: parse_error_at_current_token(Identifier_expected, nullptr); break;
        case PCImportAttributes: parse_error_at_current_token(Identifier_or_string_literal_expected, nullptr); break;
        default: panic(Str("Unhandled case in parsingContextErrors"));
    }
}

bool is_list_element(ParsingContext parsing_context, bool in_error_recovery) {
    switch (parsing_context) {
        case PCSourceElements: case PCBlockStatements: case PCSwitchClauseStatements:
            return !(token == KindSemicolonToken && in_error_recovery) && is_start_of_statement();
        case PCSwitchClauses: return token == KindCaseKeyword || token == KindDefaultKeyword;
        case PCTypeMembers:
            if (is_literal_property_name() && !is_modifier_kind(token))
                if (Str next = scanner->text.from(min(scanner->pos, scanner->text.n)); next.n > 1
                    && (next[0] == ':' || next[0] == '(' || next[0] == ';' || next[0] == '?' && next[1] == ':'))
                    return true;
            return look_ahead(call<&Parser::scan_type_member_start>);
        case PCClassMembers:
            return look_ahead(call<&Parser::scan_class_member_start>)
                || token == KindSemicolonToken && !in_error_recovery;
        case PCEnumMembers: return token == KindOpenBracketToken || is_literal_property_name();
        case PCObjectLiteralMembers:
            switch (token) {
                case KindOpenBracketToken: case KindAsteriskToken: case KindDotDotDotToken:
                case KindDotToken: return true;
                default: return is_literal_property_name();
            }
            break;
        case PCRestProperties: return is_literal_property_name();
        case PCObjectBindingElements:
            return token == KindOpenBracketToken || token == KindDotDotDotToken || is_literal_property_name();
        case PCImportAttributes: return can_parse_module_export_name();
        case PCHeritageClauseElement:
            if (token == KindOpenBraceToken) return is_valid_heritage_clause_object_literal();
            if (!in_error_recovery)
                return is_start_of_left_hand_side_expression() && !is_heritage_clause_extends_or_implements_keyword();
            return is_identifier() && !is_heritage_clause_extends_or_implements_keyword();
        case PCVariableDeclarations: return is_binding_identifier_or_private_identifier_or_pattern();
        case PCArrayBindingElements:
            return token == KindCommaToken || token == KindDotDotDotToken
                || is_binding_identifier_or_private_identifier_or_pattern();
        case PCTypeParameters: return token == KindInKeyword || token == KindConstKeyword || is_identifier();
        case PCArrayLiteralMembers:
            if (token == KindCommaToken || token == KindDotToken) return true;
            [[fallthrough]];
        case PCArgumentExpressions: return token == KindDotDotDotToken || is_start_of_expression();
        case PCParameters: return is_start_of_parameter(false);
        case PCJSDocParameters: return is_start_of_parameter(true);
        case PCTypeArguments: case PCTupleElementTypes: return token == KindCommaToken || is_start_of_type(false);
        case PCHeritageClauses: return is_heritage_clause();
        case PCImportOrExportSpecifiers:
            if (token == KindFromKeyword && look_ahead(call<&Parser::next_token_is_token_string_literal>)) return false;
            if (token == KindStringLiteral) return true;
            return token_is_identifier_or_keyword(token);
        case PCJsxAttributes: return token_is_identifier_or_keyword(token) || token == KindOpenBraceToken;
        case PCJsxChildren: return true;
        case PCJSDocComment: return true;
    }
    panic(Str("Unhandled case in isListElement"));
}

bool is_list_terminator(ParsingContext kind) {
    if (token == KindEndOfFile) return true;
    switch (kind) {
        case PCBlockStatements: case PCSwitchClauses: case PCTypeMembers: case PCClassMembers: case PCEnumMembers:
        case PCObjectLiteralMembers: case PCObjectBindingElements: case PCImportOrExportSpecifiers:
        case PCImportAttributes: return token == KindCloseBraceToken;
        case PCSwitchClauseStatements:
            return token == KindCloseBraceToken || token == KindCaseKeyword || token == KindDefaultKeyword;
        case PCHeritageClauseElement:
            return token == KindOpenBraceToken || token == KindExtendsKeyword || token == KindImplementsKeyword;
        case PCVariableDeclarations:
            return can_parse_semicolon() || token == KindInKeyword || token == KindOfKeyword
                || token == KindEqualsGreaterThanToken;
        case PCTypeParameters:
            return token == KindGreaterThanToken || token == KindOpenParenToken || token == KindOpenBraceToken
                || token == KindExtendsKeyword || token == KindImplementsKeyword;
        case PCArgumentExpressions: return token == KindCloseParenToken || token == KindSemicolonToken;
        case PCArrayLiteralMembers: case PCTupleElementTypes:
        case PCArrayBindingElements: return token == KindCloseBracketToken;
        case PCJSDocParameters: case PCParameters:
        case PCRestProperties: return token == KindCloseParenToken || token == KindCloseBracketToken;
        case PCTypeArguments: return token != KindCommaToken;
        case PCHeritageClauses: return token == KindOpenBraceToken || token == KindCloseBraceToken;
        case PCJsxAttributes: return token == KindGreaterThanToken || token == KindSlashToken;
        case PCJsxChildren: return token == KindLessThanToken && look_ahead(call<&Parser::next_token_is_slash>);
    }
    return false;
}

bool parse_expected_jsdoc(Ast::Kind kind) {
    if (parse_optional_jsdoc(kind)) return true;
    parse_error_expected(kind);
    return false;
}

COLD void parse_error_expected(Ast::Kind kind) {
    parse_error_at_current_token(X_0_expected, Args(Scanner::token_to_string(kind)));
}

void parse_expected_matching_brackets(Ast::Kind open_kind, Ast::Kind close_kind, bool open_parsed, int open_position) {
    if (token == close_kind) {
        next_token();
        return;
    }
    auto last_error = parse_error_at_current_token(X_0_expected, Args(Scanner::token_to_string(close_kind)));
    if (!open_parsed) return;
    if (last_error) {
        auto related = new_diagnostic(nullptr, new_text_range(open_position, open_position),
                                      The_parser_expected_to_find_a_1_to_match_the_0_token_here,
                                      Args(Scanner::token_to_string(open_kind), Scanner::token_to_string(close_kind)));
        last_error->add_related_info(related);
    }
}

bool parse_optional(Ast::Kind token) {
    if (this->token == token) {
        next_token();
        return true;
    }
    return false;
}

bool parse_expected(Ast::Kind kind) { return parse_expected_with_diagnostic(kind, nullptr, true); }

bool parse_expected_without_advancing(Ast::Kind kind) { return parse_expected_with_diagnostic(kind, nullptr, false); }

bool parse_expected_with_diagnostic(Ast::Kind kind, Message* message, bool should_advance) {
    if (token == kind) {
        if (should_advance) next_token();
        return true;
    }
    if (message) parse_error_at_current_token(message, nullptr);
    else parse_error_expected(kind);
    return false;
}

INLINE Node* parse_token_node() {
    auto pos = node_pos();
    auto kind = token;
    next_token();
    return finish_node(factory.new_token(kind), pos);
}

Node* parse_expected_token(Ast::Kind kind) {
    auto token = parse_optional_token(kind);
    if (!token) {
        parse_error_expected(kind);
        token = finish_node(factory.new_token(kind), node_pos());
    }
    return token;
}

INLINE Node* parse_optional_token(Ast::Kind kind) {
    if (token == kind) return parse_token_node();
    return nullptr;
}

Node* parse_statement() {
    switch (token) {
        case KindSemicolonToken: return parse_empty_statement();
        case KindOpenBraceToken: return parse_block(false, nullptr);
        case KindVarKeyword: return parse_variable_statement(node_pos(), jsdoc_scanner_info(), nullptr);
        case KindLetKeyword:
            if (is_let_declaration()) return parse_variable_statement(node_pos(), jsdoc_scanner_info(), nullptr);
            break;
        case KindAwaitKeyword:
            if (is_await_using_declaration())
                return parse_variable_statement(node_pos(), jsdoc_scanner_info(), nullptr);
            break;
        case KindUsingKeyword:
            if (is_using_declaration()) return parse_variable_statement(node_pos(), jsdoc_scanner_info(), nullptr);
            break;
        case KindFunctionKeyword: return parse_function_declaration(node_pos(), jsdoc_scanner_info(), nullptr);
        case KindClassKeyword: return parse_class_declaration(node_pos(), jsdoc_scanner_info(), nullptr);
        case KindIfKeyword: return parse_if_statement(); case KindDoKeyword: return parse_do_statement();
        case KindWhileKeyword: return parse_while_statement();
        case KindForKeyword: return parse_for_or_for_in_or_for_of_statement();
        case KindContinueKeyword: return parse_break_or_continue_statement<ContinueStatement>();
        case KindBreakKeyword: return parse_break_or_continue_statement<BreakStatement>();
        case KindReturnKeyword: return parse_return_statement(); case KindWithKeyword: return parse_with_statement();
        case KindSwitchKeyword: return parse_switch_statement(); case KindThrowKeyword: return parse_throw_statement();
        case KindTryKeyword: case KindCatchKeyword: case KindFinallyKeyword: return parse_try_statement();
        case KindDebuggerKeyword: return parse_debugger_statement(); case KindAtToken: return parse_declaration();
        case KindAsyncKeyword: case KindInterfaceKeyword: case KindTypeKeyword: case KindModuleKeyword:
        case KindNamespaceKeyword: case KindDeclareKeyword: case KindConstKeyword: case KindEnumKeyword:
        case KindExportKeyword: case KindImportKeyword: case KindPrivateKeyword: case KindProtectedKeyword:
        case KindPublicKeyword: case KindAbstractKeyword: case KindAccessorKeyword: case KindStaticKeyword:
        case KindReadonlyKeyword: case KindGlobalKeyword:
            if (is_start_of_declaration()) return parse_declaration();
            break;
    }
    return parse_expression_or_labeled_statement();
}

Node* parse_declaration() {
    auto pos = node_pos();
    auto jsdoc = jsdoc_scanner_info();
    auto modifiers = parse_modifiers_ex(true, false, false);
    auto save_context_flags = context_flags;
    set_ambient_if_declared(modifiers);
    auto result = parse_declaration_worker(pos, jsdoc, modifiers);
    context_flags = save_context_flags;
    return result;
}

void set_ambient_if_declared(ModifierList* modifiers) {
    if (!modifiers || !(modifiers->modifier_flags & ModifierFlagsAmbient)) return;
    for (auto m : modifiers->nodes) m->flags |= NodeFlagsAmbient;
    context_flags |= NodeFlagsAmbient;
}

Node* parse_declaration_worker(int pos, JsdocScannerInfo jsdoc, ModifierList* modifiers) {
    switch (token) {
        case KindVarKeyword: case KindLetKeyword: case KindConstKeyword:
        case KindUsingKeyword: return parse_variable_statement(pos, jsdoc, modifiers);
        case KindAwaitKeyword:
            if (is_await_using_declaration()) return parse_variable_statement(pos, jsdoc, modifiers);
            break;
        case KindFunctionKeyword: return parse_function_declaration(pos, jsdoc, modifiers);
        case KindClassKeyword: return parse_class_declaration(pos, jsdoc, modifiers);
        case KindInterfaceKeyword: return parse_interface_declaration(pos, jsdoc, modifiers);
        case KindTypeKeyword: return parse_type_alias_declaration(pos, jsdoc, modifiers);
        case KindEnumKeyword: return parse_enum_declaration(pos, jsdoc, modifiers);
        case KindGlobalKeyword: case KindModuleKeyword:
        case KindNamespaceKeyword: return parse_module_declaration(pos, jsdoc, modifiers);
        case KindImportKeyword: return parse_import_declaration_or_import_equals_declaration(pos, jsdoc, modifiers);
        case KindExportKeyword:
            next_token();
            switch (token) {
                case KindDefaultKeyword: case KindEqualsToken: return parse_export_assignment(pos, jsdoc, modifiers);
                case KindAsKeyword: return parse_namespace_export_declaration(pos, jsdoc, modifiers);
                default: return parse_export_declaration(pos, jsdoc, modifiers);
            }
            break;
    }
    if (modifiers) {
        parse_error_at(node_pos(), node_pos(), Declaration_expected, nullptr);
        return finish_node(factory.make<MissingDeclaration>(modifiers), pos);
    }
    panic(Str("Unhandled case in parseDeclarationWorker"));
}

bool is_let_declaration() {
    return look_ahead(call<&Parser::next_token_is_binding_identifier_or_start_of_destructuring>);
}

bool next_token_is_binding_identifier_or_start_of_destructuring() {
    next_token();
    return is_binding_identifier() || token == KindOpenBraceToken || token == KindOpenBracketToken;
}

Node* parse_block(bool ignore_missing_open_brace, Message* diagnostic_message) {
    auto pos = node_pos();
    auto jsdoc = jsdoc_scanner_info();
    auto open_brace_position = scanner->token_start();
    auto open_brace_parsed = parse_expected_with_diagnostic(KindOpenBraceToken, diagnostic_message, true);
    bool multiline = false;
    if (open_brace_parsed || ignore_missing_open_brace) {
        multiline = has_preceding_line_break();
        auto statements = parse_list(PCBlockStatements, call<&Parser::parse_statement>);
        parse_expected_matching_brackets(KindOpenBraceToken, KindCloseBraceToken, open_brace_parsed,
                                         open_brace_position);
        auto result = finish_node(factory.make<Ast::Block>(statements, multiline), pos, jsdoc);
        if (token == KindEqualsToken) {
            parse_error_at_current_token(
                Declaration_or_statement_expected_This_follows_a_block_of_statements_so_if_you_intended_to_write_a_destructuring_assignment_you_might_need_to_wrap_the_whole_assignment_in_parentheses,
                nullptr);
            next_token();
        }
        return result;
    }
    return finish_node(factory.make<Ast::Block>(create_missing_list(), multiline), pos, jsdoc);
}

Node* parse_empty_statement() {
    auto pos = node_pos();
    auto jsdoc = jsdoc_scanner_info();
    parse_expected(KindSemicolonToken);
    return finish_node(factory.make<EmptyStatement>(), pos, jsdoc);
}

Node* parse_parenthesized_condition() {
    auto open_paren_position = scanner->token_start();
    auto open_paren_parsed = parse_expected(KindOpenParenToken);
    auto expression = parse_expression_allow_in();
    parse_expected_matching_brackets(KindOpenParenToken, KindCloseParenToken, open_paren_parsed, open_paren_position);
    return expression;
}

Node* parse_if_statement() {
    auto pos = node_pos();
    auto jsdoc = jsdoc_scanner_info();
    parse_expected(KindIfKeyword);
    auto expression = parse_parenthesized_condition();
    auto then_statement = parse_statement();
    Node* else_statement = parse_optional(KindElseKeyword) ? parse_statement() : nullptr;
    return finish_node(factory.make<IfStatement>(expression, then_statement, else_statement), pos, jsdoc);
}

Node* parse_do_statement() {
    auto pos = node_pos();
    auto jsdoc = jsdoc_scanner_info();
    parse_expected(KindDoKeyword);
    auto statement = parse_statement();
    parse_expected(KindWhileKeyword);
    auto expression = parse_parenthesized_condition();
    parse_optional(KindSemicolonToken);
    return finish_node(factory.make<DoStatement>(statement, expression), pos, jsdoc);
}

Node* parse_while_statement() {
    auto pos = node_pos();
    auto jsdoc = jsdoc_scanner_info();
    parse_expected(KindWhileKeyword);
    auto expression = parse_parenthesized_condition();
    return finish_node(factory.make<WhileStatement>(expression, parse_statement()), pos, jsdoc);
}

Node* parse_for_or_for_in_or_for_of_statement() {
    auto pos = node_pos();
    auto jsdoc = jsdoc_scanner_info();
    parse_expected(KindForKeyword);
    auto await_token = parse_optional_token(KindAwaitKeyword);
    parse_expected(KindOpenParenToken);
    Node* initializer{};
    if (token != KindSemicolonToken) {
        if (token == KindVarKeyword || token == KindLetKeyword || token == KindConstKeyword
            || token == KindUsingKeyword && look_ahead([](Parser* s_) {
                   return s_->next_token_is_binding_identifier_or_start_of_destructuring_on_same_line_disallow_of();
               })
            || token == KindAwaitKeyword && look_ahead([](Parser* s_) {
                   return s_
                       ->next_is_using_keyword_then_binding_identifier_or_start_of_object_destructuring_on_same_line();
               })) {
            initializer = parse_variable_declaration_list(true);
        } else {
            initializer = do_in_context(NodeFlagsDisallowInContext, true, call<&Parser::parse_expression>);
        }
    }
    Node* result{};
    if (await_token && parse_expected(KindOfKeyword) || !await_token && parse_optional(KindOfKeyword)) {
        auto expression =
            do_in_context(NodeFlagsDisallowInContext, false, call<&Parser::parse_assignment_expression_or_higher>);
        parse_expected(KindCloseParenToken);
        result = factory.make_as<ForInOrOfStatement>(KindForOfStatement, await_token, initializer, expression,
                                                     parse_statement());
    } else if (parse_optional(KindInKeyword)) {
        auto expression = parse_expression_allow_in();
        parse_expected(KindCloseParenToken);
        result = factory.make_as<ForInOrOfStatement>(KindForInStatement, nullptr, initializer, expression,
                                                     parse_statement());
    } else {
        parse_expected(KindSemicolonToken);
        Node* condition{};
        if (token != KindSemicolonToken && token != KindCloseParenToken) condition = parse_expression_allow_in();
        parse_expected(KindSemicolonToken);
        Node* incrementor = token != KindCloseParenToken ? parse_expression_allow_in() : nullptr;
        parse_expected(KindCloseParenToken);
        result = factory.make<ForStatement>(initializer, condition, incrementor, parse_statement());
    }
    return finish_node(result, pos, jsdoc);
}

template <class T> Node* parse_break_or_continue_statement() {
    auto pos = node_pos();
    auto jsdoc = jsdoc_scanner_info();
    next_token();
    Node* label = !can_parse_semicolon() ? parse_identifier() : nullptr;
    parse_semicolon();
    return finish_node(factory.make<T>(label), pos, jsdoc);
}

Node* parse_return_statement() {
    auto pos = node_pos();
    auto jsdoc = jsdoc_scanner_info();
    parse_expected(KindReturnKeyword);
    Node* expression = !can_parse_semicolon() ? parse_expression_allow_in() : nullptr;
    parse_semicolon();
    return finish_node(factory.make<ReturnStatement>(expression), pos, jsdoc);
}

Node* parse_with_statement() {
    auto pos = node_pos();
    auto jsdoc = jsdoc_scanner_info();
    parse_expected(KindWithKeyword);
    auto expression = parse_parenthesized_condition();
    auto statement = do_in_context(NodeFlagsInWithStatement, true, call<&Parser::parse_statement>);
    return finish_node(factory.make<WithStatement>(expression, statement), pos, jsdoc);
}

Node* parse_case_clause() {
    auto pos = node_pos();
    auto jsdoc = jsdoc_scanner_info();
    parse_expected(KindCaseKeyword);
    auto expression = parse_expression_allow_in();
    parse_expected(KindColonToken);
    auto statements = parse_list(PCSwitchClauseStatements, call<&Parser::parse_statement>);
    return finish_node(factory.make<CaseClause>(expression, statements), pos, jsdoc);
}

Node* parse_default_clause() {
    auto pos = node_pos();
    auto jsdoc = jsdoc_scanner_info();
    parse_expected(KindDefaultKeyword);
    parse_expected(KindColonToken);
    auto statements = parse_list(PCSwitchClauseStatements, call<&Parser::parse_statement>);
    return finish_node(factory.make<DefaultClause>(statements), pos, jsdoc);
}

Node* parse_case_or_default_clause() {
    if (token == KindCaseKeyword) return parse_case_clause();
    return parse_default_clause();
}

Node* parse_case_block() {
    auto pos = node_pos();
    auto jsdoc = jsdoc_scanner_info();
    parse_expected(KindOpenBraceToken);
    auto clauses = parse_list(PCSwitchClauses, call<&Parser::parse_case_or_default_clause>);
    parse_expected(KindCloseBraceToken);
    return finish_node(factory.make<CaseBlock>(clauses), pos, jsdoc);
}

Node* parse_switch_statement() {
    auto pos = node_pos();
    auto jsdoc = jsdoc_scanner_info();
    parse_expected(KindSwitchKeyword);
    parse_expected(KindOpenParenToken);
    auto expression = parse_expression_allow_in();
    parse_expected(KindCloseParenToken);
    return finish_node(factory.make<SwitchStatement>(expression, parse_case_block()), pos, jsdoc);
}

Node* parse_throw_statement() {
    auto pos = node_pos();
    auto jsdoc = jsdoc_scanner_info();
    parse_expected(KindThrowKeyword);
    Node* expression = !has_preceding_line_break() ? parse_expression_allow_in() : create_missing_identifier();
    if (!try_parse_semicolon()) parse_error_for_missing_semicolon_after(expression);
    return finish_node(factory.make<ThrowStatement>(expression), pos, jsdoc);
}

Node* parse_try_statement() {
    auto pos = node_pos();
    auto jsdoc = jsdoc_scanner_info();
    parse_expected(KindTryKeyword);
    auto try_block = parse_block(false, nullptr);
    Node* catch_clause = token == KindCatchKeyword ? parse_catch_clause() : nullptr;
    Node* finally_block{};
    if (!catch_clause || token == KindFinallyKeyword) {
        parse_expected_with_diagnostic(KindFinallyKeyword, X_catch_or_finally_expected, true);
        finally_block = parse_block(false, nullptr);
    }
    return finish_node(factory.make<TryStatement>(try_block, catch_clause, finally_block), pos, jsdoc);
}

Node* parse_catch_clause() {
    auto pos = node_pos();
    parse_expected(KindCatchKeyword);
    Node* variable_declaration{};
    if (parse_optional(KindOpenParenToken)) {
        variable_declaration = parse_variable_declaration();
        parse_expected(KindCloseParenToken);
    }
    return finish_node(factory.make<CatchClause>(variable_declaration, parse_block(false, nullptr)), pos);
}

Node* parse_debugger_statement() {
    auto pos = node_pos();
    auto jsdoc = jsdoc_scanner_info();
    parse_expected(KindDebuggerKeyword);
    parse_semicolon();
    return finish_node(factory.make<DebuggerStatement>(), pos, jsdoc);
}

Node* parse_expression_or_labeled_statement() {
    auto pos = node_pos();
    auto jsdoc = jsdoc_scanner_info();
    auto has_paren = token == KindOpenParenToken;
    auto expression = parse_expression();
    if (expression->kind == KindIdentifier && parse_optional(KindColonToken))
        return finish_node(factory.make<LabeledStatement>(expression, parse_statement()), pos, jsdoc);
    if (!try_parse_semicolon()) parse_error_for_missing_semicolon_after(expression);
    auto result = finish_node(factory.make<ExpressionStatement>(expression), pos);
    if (has_paren) jsdoc &= ~JsdocScannerInfoHasJSDoc;
    with_jsdoc(result, jsdoc);
    return result;
}

Node* parse_variable_statement(int pos, JsdocScannerInfo jsdoc, ModifierList* modifiers) {
    auto declaration_list = parse_variable_declaration_list(false);
    parse_semicolon();
    return check_js_syntax(finish_node(factory.make<VariableStatement>(modifiers, declaration_list), pos, jsdoc));
}

Node* parse_variable_declaration_list(bool in_for_statement_initializer) {
    auto pos = node_pos();
    NodeFlags flags{};
    switch (token) {
        case KindVarKeyword: flags = NodeFlagsNone; break;
        case KindLetKeyword: flags = NodeFlagsLet; break;
        case KindConstKeyword: flags = NodeFlagsConst; break;
        case KindUsingKeyword: flags = NodeFlagsUsing; break;
        case KindAwaitKeyword:
            if (!is_await_using_declaration()) break;
            flags = NodeFlagsAwaitUsing;
            next_token();
            break;
        default: panic(Str("Unhandled case in parseVariableDeclarationList"));
    }
    next_token();
    NodeList* declarations{};
    if (token == KindOfKeyword && look_ahead(call<&Parser::next_is_identifier_and_close_paren>)) {
        declarations = create_missing_list();
    } else {
        auto save_context_flags = context_flags;
        set_context_flags(NodeFlagsDisallowInContext, in_for_statement_initializer);
        declarations = parse_delimited_list(PCVariableDeclarations,
                                            in_for_statement_initializer
                                                ? Func<Node*(Parser*)>(call<&Parser::parse_variable_declaration>)
                                                : call<&Parser::parse_variable_declaration_allow_exclamation>);
        context_flags = save_context_flags;
    }
    auto list = factory.make<VariableDeclarationList>(declarations);
    list->flags = flags;
    return finish_node(list, pos);
}

bool next_is_identifier_and_close_paren() { return next_token_is_identifier() && next_token() == KindCloseParenToken; }

bool next_token_is_identifier() {
    next_token();
    return is_identifier();
}

Node* parse_variable_declaration() { return parse_variable_declaration_worker(false); }

Node* parse_variable_declaration_allow_exclamation() { return parse_variable_declaration_worker(true); }

template <class F> bool skim(F read) {
    if (!opts.lazy) return false;
    Skim s(source_text, scanner->token_start());
    read(s);
    if (s.result() < 0) return false;
    scanner->reset_pos(s.result());
    next_token();
    return true;
}

Node* parse_variable_declaration_worker(bool allow_exclamation) {
    auto pos = node_pos();
    auto jsdoc = jsdoc_scanner_info();
    auto name =
        parse_identifier_or_pattern_with_diagnostic(Private_identifiers_are_not_allowed_in_variable_declarations);
    if (token == KindColonToken && name->kind == KindIdentifier
        && skim([](Skim& s) { s.need(':') && s.type() && (s.is(',') || s.ends()); })) {
        return finish_lazy(factory.make<VariableDeclaration>(name, nullptr, nullptr, nullptr), pos, jsdoc);
    }
    Node* exclamation_token{};
    if (allow_exclamation && name->kind == KindIdentifier && token == KindExclamationToken
        && !has_preceding_line_break())
        exclamation_token = parse_token_node();
    auto type_node = parse_type_annotation();
    Node* initializer = token != KindInKeyword && token != KindOfKeyword ? parse_initializer() : nullptr;
    return check_js_syntax(
        finish_node(factory.make<VariableDeclaration>(name, exclamation_token, type_node, initializer), pos, jsdoc));
}

Node* parse_identifier_or_pattern() { return parse_identifier_or_pattern_with_diagnostic(nullptr); }

INLINE Node* parse_identifier_or_pattern_with_diagnostic(Message* private_identifier_diagnostic_message) {
    if (token == KindOpenBracketToken) return parse_array_binding_pattern();
    if (token == KindOpenBraceToken) return parse_object_binding_pattern();
    return parse_binding_identifier_with_diagnostic(private_identifier_diagnostic_message);
}

Node* parse_array_binding_pattern() {
    auto pos = node_pos();
    parse_expected(KindOpenBracketToken);
    auto save_context_flags = context_flags;
    set_context_flags(NodeFlagsDisallowInContext, false);
    auto elements = parse_delimited_list(PCArrayBindingElements, call<&Parser::parse_array_binding_element>);
    context_flags = save_context_flags;
    parse_expected(KindCloseBracketToken);
    return finish_node(factory.make_as<BindingPattern>(KindArrayBindingPattern, elements), pos);
}

Node* parse_array_binding_element() {
    auto pos = node_pos();
    Node* dot_dot_dot_token{};
    Node* name{};
    Node* initializer{};
    if (token != KindCommaToken) {
        dot_dot_dot_token = parse_optional_token(KindDotDotDotToken);
        name = parse_identifier_or_pattern();
        initializer = parse_initializer();
    }
    return finish_node(factory.make<BindingElement>(dot_dot_dot_token, nullptr, name, initializer), pos);
}

Node* parse_object_binding_pattern() {
    auto pos = node_pos();
    parse_expected(KindOpenBraceToken);
    auto save_context_flags = context_flags;
    set_context_flags(NodeFlagsDisallowInContext, false);
    auto elements = parse_delimited_list(PCObjectBindingElements, call<&Parser::parse_object_binding_element>);
    context_flags = save_context_flags;
    parse_expected(KindCloseBraceToken);
    return finish_node(factory.make_as<BindingPattern>(KindObjectBindingPattern, elements), pos);
}

Node* parse_object_binding_element() {
    auto pos = node_pos();
    auto dot_dot_dot_token = parse_optional_token(KindDotDotDotToken);
    auto token_is_identifier = is_binding_identifier();
    auto property_name = parse_property_name();
    Node* name{};
    if (token_is_identifier && token != KindColonToken) {
        name = property_name;
        property_name = nullptr;
    } else {
        parse_expected(KindColonToken);
        name = parse_identifier_or_pattern();
    }
    return finish_node(factory.make<BindingElement>(dot_dot_dot_token, property_name, name, parse_initializer()), pos);
}

Node* parse_initializer() {
    if (parse_optional(KindEqualsToken)) return parse_assignment_expression_or_higher();
    return nullptr;
}

Node* parse_type_annotation() {
    if (parse_optional(KindColonToken)) return parse_type();
    return nullptr;
}

Node* parse_function_declaration(int pos, JsdocScannerInfo jsdoc, ModifierList* modifiers) {
    parse_expected(KindFunctionKeyword);
    auto asterisk_token = parse_optional_token(KindAsteriskToken);
    Node* name{};
    if (!modifiers || !(modifiers->modifier_flags & ModifierFlagsDefault) || is_binding_identifier())
        name = parse_binding_identifier();
    auto signature_flags = (asterisk_token != nullptr ? ParseFlagsYield : ParseFlagsNone)
        | (modifier_list_has_async(modifiers) ? ParseFlagsAwait : ParseFlagsNone);
    if (name && !asterisk_token && skim([](Skim& s) { s.signature() && s.ends(); })) {
        parse_semicolon();
        return finish_lazy(
            factory.make<FunctionDeclaration>(modifiers, nullptr, name, nullptr, nullptr, nullptr, nullptr, nullptr),
            pos, jsdoc);
    }
    auto type_parameters = parse_type_parameters();
    auto save_context_flags = context_flags;
    if (modifiers && (modifiers->modifier_flags & ModifierFlagsExport)) set_context_flags(NodeFlagsAwaitContext, true);
    auto parameters = parse_parameters(signature_flags);
    auto return_type = parse_return_type(KindColonToken, false);
    auto body = parse_function_block_or_semicolon(signature_flags, X_or_expected);
    context_flags = save_context_flags;
    return check_js_syntax(
        finish_node(factory.make<FunctionDeclaration>(modifiers, asterisk_token, name, type_parameters, parameters,
                                                      return_type, nullptr, body),
                    pos, jsdoc));
}

Node* parse_class_declaration(int pos, JsdocScannerInfo jsdoc, ModifierList* modifiers) {
    return parse_class_declaration_or_expression(pos, jsdoc, modifiers, KindClassDeclaration);
}

Node* parse_class_expression() {
    return parse_class_declaration_or_expression(node_pos(), jsdoc_scanner_info(), nullptr, KindClassExpression);
}

Node* parse_class_declaration_or_expression(int pos, JsdocScannerInfo jsdoc, ModifierList* modifiers, Ast::Kind kind) {
    auto save_context_flags = context_flags;
    auto save_has_await_identifier = statement_has_await_identifier;
    parse_expected(KindClassKeyword);
    auto name = parse_name_of_class_declaration_or_expression();
    if (name && kind == KindClassDeclaration
        && skim([](Skim& s) { s.type_parameters() && s.heritage(true) && s.members(true); })) {
        return finish_lazy(factory.make<ClassDeclaration>(modifiers, name, nullptr, nullptr, nullptr), pos, jsdoc);
    }
    auto type_parameters = parse_type_parameters();
    if (modifiers && (parsing_contexts & (1)) && !(parsing_contexts & ((2) | (8)))
        && Core::some<Node*>(modifiers->nodes, is_export_modifier)) {
        set_context_flags(NodeFlagsAwaitContext, true);
    }
    auto heritage_clauses = parse_heritage_clauses(false);
    NodeList* members{};
    if (parse_expected(KindOpenBraceToken)) {
        members = parse_list(PCClassMembers, call<&Parser::parse_class_element>);
        parse_expected(KindCloseBraceToken);
    } else {
        members = create_missing_list();
    }
    context_flags = save_context_flags;
    Node* result{};
    if (modifiers && (modifiers->modifier_flags & ModifierFlagsAmbient))
        statement_has_await_identifier = save_has_await_identifier;
    if (kind == KindClassDeclaration)
        result = factory.make<ClassDeclaration>(modifiers, name, type_parameters, heritage_clauses, members);
    else result = factory.make<ClassExpression>(modifiers, name, type_parameters, heritage_clauses, members);
    finish_node(result, pos);
    with_jsdoc(result, jsdoc);
    if (result->flags & NodeFlagsJavaScriptFile) {
        check_js_syntax(result);
        if (heritage_clauses) {
            for (auto clause : heritage_clauses->nodes) {
                if (clause->as_heritage_clause()->token == KindExtendsKeyword)
                    for (auto expr : clause->as_heritage_clause()->types->nodes) check_js_syntax(expr);
            }
        }
    }
    return result;
}

Node* parse_name_of_class_declaration_or_expression() {
    if (is_binding_identifier() && !is_implements_clause()) {
        auto save_has_await_identifier = statement_has_await_identifier;
        auto id = create_identifier(is_binding_identifier());
        statement_has_await_identifier = save_has_await_identifier;
        return id;
    }
    return nullptr;
}

bool is_implements_clause() {
    return token == KindImplementsKeyword && look_ahead(call<&Parser::next_token_is_identifier_or_keyword>);
}

NodeList* parse_heritage_clauses(bool is_interface) {
    if (is_heritage_clause())
        return parse_list(PCHeritageClauses,
                          [&](Parser* p) -> Node* { return p->parse_heritage_clause(is_interface); });
    return nullptr;
}

Node* parse_heritage_clause(bool is_interface) {
    auto pos = node_pos();
    auto kind = token;
    next_token();
    auto types = parse_delimited_list(PCHeritageClauseElement, [&](Parser* p) -> Node* {
        return is_type_heritage_clause(is_interface, kind) ? p->parse_type_heritage_clause_element()
                                                           : p->parse_expression_with_type_arguments();
    });
    return check_js_syntax(finish_node(factory.make<HeritageClause>(kind, types), pos));
}

Node* parse_type_heritage_clause_element() {
    auto pos = node_pos();
    auto expression_with_type_arguments = parse_expression_with_type_arguments()->as_expression_with_type_arguments();
    if (!is_valid_heritage_type_reference_expression(expression_with_type_arguments->expression))
        return expression_with_type_arguments->as_node();
    auto type_name = convert_entity_name_expression_to_entity_name(expression_with_type_arguments->expression);
    return finish_node(factory.make<TypeReferenceNode>(type_name, expression_with_type_arguments->type_arguments), pos);
}

Node* convert_entity_name_expression_to_entity_name(Node* node) {
    if (Ast::is_identifier(node)) return node;
    auto property_access = node->as_property_access_expression();
    auto result = factory.make<QualifiedName>(
        convert_entity_name_expression_to_entity_name(property_access->expression), property_access->name());
    return finish_node_with_end(result, node->pos(), node->end());
}

Node* parse_expression_with_type_arguments() {
    auto pos = node_pos();
    auto expression = parse_left_hand_side_expression_or_higher();
    if (is_expression_with_type_arguments(expression)) return expression;
    return finish_node(factory.make<ExpressionWithTypeArguments>(expression, parse_type_arguments()), pos);
}

Node* parse_class_element() {
    auto pos = node_pos();
    auto jsdoc = jsdoc_scanner_info();
    if (token == KindSemicolonToken) {
        next_token();
        return finish_node(factory.make<SemicolonClassElement>(), pos, jsdoc);
    }
    auto modifiers = parse_modifiers_ex(true, true, true);
    if (token == KindStaticKeyword && look_ahead(call<&Parser::next_token_is_open_brace>))
        return parse_class_static_block_declaration(pos, jsdoc, modifiers);
    if (parse_contextual_modifier(KindGetKeyword))
        return parse_accessor_declaration(pos, jsdoc, modifiers, KindGetAccessor, ParseFlagsNone);
    if (parse_contextual_modifier(KindSetKeyword))
        return parse_accessor_declaration(pos, jsdoc, modifiers, KindSetAccessor, ParseFlagsNone);
    if (token == KindConstructorKeyword || token == KindStringLiteral) {
        if (auto constructor_declaration = try_parse_constructor_declaration(pos, jsdoc, modifiers))
            return constructor_declaration;
    }
    if (is_index_signature()) return check_js_syntax(parse_index_signature_declaration(pos, jsdoc, modifiers));
    if (token_is_identifier_or_keyword(token) || token == KindStringLiteral || token == KindNumericLiteral
        || token == KindBigIntLiteral || token == KindAsteriskToken || token == KindOpenBracketToken) {
        auto save_context_flags = context_flags;
        set_ambient_if_declared(modifiers);
        auto result = parse_property_or_method_declaration(pos, jsdoc, modifiers);
        context_flags = save_context_flags;
        return result;
    }
    if (modifiers) {
        parse_error_at(node_pos(), node_pos(), Declaration_expected, nullptr);
        return parse_property_declaration(pos, jsdoc, modifiers, create_missing_identifier(), nullptr);
    }
    panic(Str("Should not have attempted to parse class member declaration."));
}

Node* parse_class_static_block_declaration(int pos, JsdocScannerInfo jsdoc, ModifierList* modifiers) {
    parse_expected_token(KindStaticKeyword);
    return finish_node(factory.make<ClassStaticBlockDeclaration>(modifiers, parse_class_static_block_body()), pos,
                       jsdoc);
}

Node* parse_class_static_block_body() {
    auto save_context_flags = context_flags;
    set_context_flags(NodeFlagsYieldContext, false);
    set_context_flags(NodeFlagsAwaitContext, true);
    auto body = parse_block(false, nullptr);
    context_flags = save_context_flags;
    return body;
}

Node* try_parse_constructor_declaration(int pos, JsdocScannerInfo jsdoc, ModifierList* modifiers) {
    auto state = mark();
    if (token == KindConstructorKeyword
        || token == KindStringLiteral && scanner->token_value() == "constructor"
            && look_ahead(call<&Parser::next_token_is_open_paren>)) {
        next_token();
        auto type_parameters = parse_type_parameters();
        auto parameters = parse_parameters(ParseFlagsNone);
        auto return_type = parse_return_type(KindColonToken, false);
        auto body = parse_function_block_or_semicolon(ParseFlagsNone, X_or_expected);
        return check_js_syntax(finish_node(
            factory.make<ConstructorDeclaration>(modifiers, type_parameters, parameters, return_type, nullptr, body),
            pos, jsdoc));
    }
    rewind(state);
    return nullptr;
}

bool next_token_is_open_paren() { return next_token() == KindOpenParenToken; }

Node* parse_property_or_method_declaration(int pos, JsdocScannerInfo jsdoc, ModifierList* modifiers) {
    auto asterisk_token = parse_optional_token(KindAsteriskToken);
    auto name = parse_property_name();
    auto question_token = parse_optional_token(KindQuestionToken);
    if (asterisk_token || token == KindOpenParenToken || token == KindLessThanToken)
        return parse_method_declaration(pos, jsdoc, modifiers, asterisk_token, name, question_token, X_or_expected);
    return parse_property_declaration(pos, jsdoc, modifiers, name, question_token);
}

Node* parse_method_declaration(int pos, JsdocScannerInfo jsdoc, ModifierList* modifiers, Node* asterisk_token,
                               Node* name, Node* question_token, Message* diagnostic_message) {
    auto signature_flags = (asterisk_token != nullptr ? ParseFlagsYield : ParseFlagsNone)
        | (modifier_list_has_async(modifiers) ? ParseFlagsAwait : ParseFlagsNone);
    auto type_parameters = parse_type_parameters();
    auto parameters = parse_parameters(signature_flags);
    auto type_node = parse_return_type(KindColonToken, false);
    auto body = parse_function_block_or_semicolon(signature_flags, diagnostic_message);
    return check_js_syntax(
        finish_node(factory.make<MethodDeclaration>(modifiers, asterisk_token, name, question_token, type_parameters,
                                                    parameters, type_node, nullptr, body),
                    pos, jsdoc));
}

Node* parse_property_declaration(int pos, JsdocScannerInfo jsdoc, ModifierList* modifiers, Node* name,
                                 Node* question_token) {
    auto postfix_token = question_token;
    if (!postfix_token && !has_preceding_line_break()) postfix_token = parse_optional_token(KindExclamationToken);
    auto type_node = parse_type_annotation();
    auto initializer = do_in_context((NodeFlagsYieldContext | NodeFlagsAwaitContext) | NodeFlagsDisallowInContext,
                                     false, call<&Parser::parse_initializer>);
    parse_semicolon_after_property_name(name, type_node, initializer);
    return check_js_syntax(finish_node(
        factory.make<PropertyDeclaration>(modifiers, name, postfix_token, type_node, initializer), pos, jsdoc));
}

void parse_semicolon_after_property_name(Node* name, Node* type_node, Node* initializer) {
    if (token == KindAtToken && !has_preceding_line_break()) {
        parse_error_at_current_token(Decorators_must_precede_the_name_and_all_keywords_of_property_declarations,
                                     nullptr);
        return;
    }
    if (token == KindOpenParenToken) {
        parse_error_at_current_token(Cannot_start_a_function_call_in_a_type_annotation, nullptr);
        next_token();
        return;
    }
    if (type_node && !can_parse_semicolon()) {
        if (initializer) parse_error_expected(KindSemicolonToken);
        else parse_error_at_current_token(Expected_for_property_initializer, nullptr);
        return;
    }
    if (try_parse_semicolon()) return;
    if (initializer) {
        parse_error_expected(KindSemicolonToken);
        return;
    }
    parse_error_for_missing_semicolon_after(name);
}

void parse_error_for_missing_semicolon_after(Node* node) {
    if (node->kind == KindTaggedTemplateExpression) {
        parse_error_at_range(skip_range_trivia(node->as_tagged_template_expression()->template_->loc),
                             Module_declaration_names_may_only_use_or_quoted_strings, nullptr);
        return;
    }
    Str expression_text{};
    if (node->kind == KindIdentifier) expression_text = node->text();
    if (expression_text == "") {
        parse_error_expected(KindSemicolonToken);
        return;
    }
    auto pos = Scanner::skip_trivia(source_text, node->pos());
    if (expression_text == "const" || expression_text == "let" || expression_text == "var") {
        parse_error_at(pos, node->end(), Variable_declaration_not_allowed_at_this_location, nullptr);
        return;
    } else if (expression_text == "declare") {
        return;
    } else if (expression_text == "interface") {
        parse_error_for_invalid_name(Interface_name_cannot_be_0, Interface_must_be_given_a_name, KindOpenBraceToken);
        return;
    } else if (expression_text == "is") {
        parse_error_at(pos, scanner->token_start(),
                       A_type_predicate_is_only_allowed_in_return_type_position_for_functions_and_methods, nullptr);
        return;
    } else if (expression_text == "module" || expression_text == "namespace") {
        parse_error_for_invalid_name(Namespace_name_cannot_be_0, Namespace_must_be_given_a_name, KindOpenBraceToken);
        return;
    } else if (expression_text == "type") {
        parse_error_for_invalid_name(Type_alias_name_cannot_be_0, Type_alias_must_be_given_a_name, KindEqualsToken);
        return;
    }
    auto suggestion = get_spelling_suggestion_for_strings(expression_text, Slices::values(viable_keyword_suggestions));
    if (suggestion == "") suggestion = get_space_suggestion(expression_text);
    if (suggestion != "") {
        parse_error_at(pos, node->end(), Unknown_keyword_or_identifier_Did_you_mean_0, Args(suggestion));
        return;
    }
    if (token == KindUnknown) return;
    parse_error_at(pos, node->end(), Unexpected_keyword_or_identifier, nullptr);
}

void parse_error_for_invalid_name(Message* name_diagnostic, Message* blank_diagnostic, Ast::Kind token_if_blank_name) {
    if (token == token_if_blank_name) parse_error_at_current_token(blank_diagnostic, nullptr);
    else parse_error_at_current_token(name_diagnostic, Args(scanner->token_value()));
}

Node* parse_interface_declaration(int pos, JsdocScannerInfo jsdoc, ModifierList* modifiers) {
    parse_expected(KindInterfaceKeyword);
    auto name = parse_identifier();
    if (skim([](Skim& s) { s.type_parameters() && s.heritage(false) && s.members(false); }))
        return finish_lazy(factory.make<InterfaceDeclaration>(modifiers, name, nullptr, nullptr, nullptr), pos, jsdoc);
    auto type_parameters = parse_type_parameters();
    auto heritage_clauses = parse_heritage_clauses(true);
    auto members = parse_object_type_members();
    return check_js_syntax(finish_node(
        factory.make<InterfaceDeclaration>(modifiers, name, type_parameters, heritage_clauses, members), pos, jsdoc));
}

Node* parse_type_alias_declaration(int pos, JsdocScannerInfo jsdoc, ModifierList* modifiers) {
    parse_expected(KindTypeKeyword);
    if (has_preceding_line_break()) parse_error_at_current_token(Line_break_not_permitted_here, nullptr);
    auto name = parse_identifier();
    if (skim([](Skim& s) { s.type_parameters() && s.need('=') && s.type() && s.ends(); })) {
        parse_semicolon();
        return finish_lazy(
            factory.make_as<TypeAliasDeclaration>(KindTypeAliasDeclaration, modifiers, name, nullptr, nullptr), pos,
            jsdoc);
    }
    auto type_parameters = parse_type_parameters();
    parse_expected(KindEqualsToken);
    Node* type_node =
        token == KindIntrinsicKeyword && look_ahead(call<&Parser::next_is_not_dot>) ? parse_token_node() : parse_type();
    parse_semicolon();
    return check_js_syntax(finish_node(
        factory.make_as<TypeAliasDeclaration>(KindTypeAliasDeclaration, modifiers, name, type_parameters, type_node),
        pos, jsdoc));
}

bool next_is_not_dot() { return next_token() != KindDotToken; }

Node* parse_enum_member() {
    auto pos = node_pos();
    auto jsdoc = jsdoc_scanner_info();
    auto name = parse_property_name();
    auto initializer = do_in_context(NodeFlagsDisallowInContext, false, call<&Parser::parse_initializer>);
    return finish_node(factory.make<EnumMember>(name, initializer), pos, jsdoc);
}

Node* parse_enum_declaration(int pos, JsdocScannerInfo jsdoc, ModifierList* modifiers) {
    auto save_has_await_identifier = statement_has_await_identifier;
    parse_expected(KindEnumKeyword);
    auto name = parse_identifier();
    NodeList* members{};
    if (parse_expected(KindOpenBraceToken)) {
        auto save_context_flags = context_flags;
        set_context_flags(NodeFlagsYieldContext | NodeFlagsAwaitContext, false);
        members = parse_delimited_list(PCEnumMembers, call<&Parser::parse_enum_member>);
        context_flags = save_context_flags;
        parse_expected(KindCloseBraceToken);
    } else {
        members = create_missing_list();
    }
    auto result = finish_node(factory.make<EnumDeclaration>(modifiers, name, members), pos, jsdoc);
    check_js_syntax(result);
    statement_has_await_identifier = save_has_await_identifier;
    return result;
}

Node* parse_module_declaration(int pos, JsdocScannerInfo jsdoc, ModifierList* modifiers) {
    Ast::Kind keyword = KindModuleKeyword;
    if (token == KindGlobalKeyword) {
        return parse_ambient_external_module_declaration(pos, jsdoc, modifiers);
    } else if (parse_optional(KindNamespaceKeyword)) {
        keyword = KindNamespaceKeyword;
    } else {
        parse_expected(KindModuleKeyword);
        if (token == KindStringLiteral) return parse_ambient_external_module_declaration(pos, jsdoc, modifiers);
    }
    return parse_module_or_namespace_declaration(pos, jsdoc, modifiers, false, keyword);
}

Node* parse_ambient_external_module_declaration(int pos, JsdocScannerInfo jsdoc, ModifierList* modifiers) {
    Node* name{};
    Ast::Kind keyword = KindModuleKeyword;
    auto save_has_await_identifier = statement_has_await_identifier;
    if (token == KindGlobalKeyword) {
        name = parse_identifier();
        keyword = KindGlobalKeyword;
    } else {
        name = parse_literal_expression();
    }
    Node* attributes{};
    if (keyword == KindModuleKeyword && parse_optional(KindWithKeyword)) attributes = parse_type_literal();
    Node* body{};
    if (token == KindOpenBraceToken) body = parse_module_block();
    else parse_semicolon();
    auto result = finish_node(factory.make<ModuleDeclaration>(modifiers, keyword, name, attributes, body), pos, jsdoc);
    statement_has_await_identifier = save_has_await_identifier;
    return result;
}

Node* parse_module_block() {
    auto pos = node_pos();
    NodeList* statements{};
    if (parse_expected(KindOpenBraceToken)) {
        statements = parse_list(PCBlockStatements, call<&Parser::parse_statement>);
        parse_expected(KindCloseBraceToken);
    } else {
        statements = create_missing_list();
    }
    return finish_node(factory.make<ModuleBlock>(statements), pos);
}

Node* parse_module_or_namespace_declaration(int pos, JsdocScannerInfo jsdoc, ModifierList* modifiers, bool nested,
                                            Ast::Kind keyword) {
    auto save_has_await_identifier = statement_has_await_identifier;
    Node* name = nested ? parse_identifier_name() : parse_identifier();
    Node* body{};
    if (parse_optional(KindDotToken)) {
        auto implicit_export = factory.new_token(KindExportKeyword);
        implicit_export->loc = new_text_range(node_pos(), node_pos());
        implicit_export->flags = NodeFlagsReparsed;
        auto implicit_modifiers = new_modifier_list(implicit_export->loc, node_slice_arena.new_slice1(implicit_export));
        body =
            parse_module_or_namespace_declaration(node_pos(), JsdocScannerInfo(0), implicit_modifiers, true, keyword);
    } else {
        body = parse_module_block();
    }
    auto result = finish_node(factory.make<ModuleDeclaration>(modifiers, keyword, name, nullptr, body), pos, jsdoc);
    check_js_syntax(result);
    statement_has_await_identifier = save_has_await_identifier;
    return result;
}

Node* parse_import_declaration_or_import_equals_declaration(int pos, JsdocScannerInfo jsdoc, ModifierList* modifiers) {
    parse_expected(KindImportKeyword);
    auto after_import_pos = node_pos();
    auto save_has_await_identifier = statement_has_await_identifier;
    auto phase_modifier_candidate = current_import_phase_modifier();
    Node* identifier = is_identifier() ? parse_identifier() : nullptr;
    Ast::Kind phase_modifier = KindUnknown;
    if (identifier && identifier->text() == "type"
        && (token != KindFromKeyword
            || is_identifier() && look_ahead(call<&Parser::next_token_is_from_keyword_or_equals_token>))
        && (is_identifier() || token_after_import_definitely_produces_import_declaration())) {
        phase_modifier = KindTypeKeyword;
        identifier = nullptr;
        if (is_identifier()) identifier = parse_identifier();
    } else if (identifier && phase_modifier_candidate != KindUnknown && should_parse_import_phase_modifier()) {
        phase_modifier = phase_modifier_candidate;
        identifier = nullptr;
        if (is_identifier()) identifier = parse_identifier();
    }
    if (identifier && token_after_imported_identifier_allows_import_equals_declaration()
        && phase_modifier != KindDeferKeyword && phase_modifier != KindSourceKeyword) {
        auto import_equals = check_js_syntax(
            parse_import_equals_declaration(pos, jsdoc, modifiers, identifier, phase_modifier == KindTypeKeyword));
        statement_has_await_identifier = save_has_await_identifier;
        return import_equals;
    }
    auto import_clause = try_parse_import_clause(identifier, after_import_pos, phase_modifier, false);
    statement_has_await_identifier = save_has_await_identifier;
    auto module_specifier = parse_module_specifier();
    auto attributes = try_parse_import_attributes();
    parse_semicolon();
    return check_js_syntax(finish_node(factory.make_as<ImportDeclaration>(KindImportDeclaration, modifiers,
                                                                          import_clause, module_specifier, attributes),
                                       pos, jsdoc));
}

bool next_token_is_from_keyword_or_equals_token() {
    next_token();
    return token == KindFromKeyword || token == KindEqualsToken;
}

bool should_parse_import_phase_modifier() {
    switch (token) {
        case KindCommaToken: case KindEqualsToken: return false;
        case KindFromKeyword:
            if (look_ahead(call<&Parser::next_token_is_token_string_literal>)) return false;
            break;
    }
    return true;
}

Ast::Kind current_import_phase_modifier() {
    if (scanner->token_text() == "defer") return KindDeferKeyword;
    else if (scanner->token_text() == "source") return KindSourceKeyword;
    else return KindUnknown;
}

bool token_after_import_definitely_produces_import_declaration() {
    return token == KindAsteriskToken || token == KindOpenBraceToken;
}

bool token_after_imported_identifier_allows_import_equals_declaration() {
    return !is_any<KindCommaToken, KindFromKeyword>(token);
}

Node* parse_import_equals_declaration(int pos, JsdocScannerInfo jsdoc, ModifierList* modifiers, Node* identifier,
                                      bool is_type_only) {
    parse_expected(KindEqualsToken);
    auto module_reference = parse_module_reference();
    parse_semicolon();
    return finish_node(factory.make<ImportEqualsDeclaration>(modifiers, is_type_only, identifier, module_reference),
                       pos, jsdoc);
}

Node* parse_module_reference() {
    if (token == KindRequireKeyword && look_ahead(call<&Parser::next_token_is_open_paren>))
        return parse_external_module_reference();
    return parse_entity_name(false, false, nullptr);
}

Node* parse_external_module_reference() {
    auto save_has_await_identifier = statement_has_await_identifier;
    auto pos = node_pos();
    parse_expected(KindRequireKeyword);
    parse_expected(KindOpenParenToken);
    auto expression = parse_module_specifier();
    parse_expected(KindCloseParenToken);
    auto result = finish_node(factory.make<ExternalModuleReference>(expression), pos);
    statement_has_await_identifier = save_has_await_identifier;
    return result;
}

Node* parse_module_specifier() {
    if (token == KindStringLiteral) return parse_literal_expression();
    return parse_expression();
}

Node* try_parse_import_clause(Node* identifier, int pos, Ast::Kind phase_modifier, bool skip_jsdoc_leading_asterisks) {
    if (identifier || token == KindAsteriskToken || token == KindOpenBraceToken) {
        auto import_clause = parse_import_clause(identifier, pos, phase_modifier, skip_jsdoc_leading_asterisks);
        parse_expected(KindFromKeyword);
        return import_clause;
    }
    if (phase_modifier == KindDeferKeyword || phase_modifier == KindSourceKeyword)
        return finish_node(factory.make<ImportClause>(phase_modifier, nullptr, nullptr), pos);
    return nullptr;
}

Node* parse_import_clause(Node* identifier, int pos, Ast::Kind phase_modifier, bool skip_jsdoc_leading_asterisks) {
    Node* named_bindings{};
    auto save_has_await_identifier = statement_has_await_identifier;
    if (!identifier || parse_optional(KindCommaToken)) {
        if (skip_jsdoc_leading_asterisks) scanner->set_skip_jsdoc_leading_asterisks(true);
        named_bindings = token == KindAsteriskToken ? parse_namespace_import() : parse_named_imports();
        if (skip_jsdoc_leading_asterisks) scanner->set_skip_jsdoc_leading_asterisks(false);
    }
    auto result = finish_node(factory.make<ImportClause>(phase_modifier, identifier, named_bindings), pos);
    statement_has_await_identifier = save_has_await_identifier;
    return result;
}

Node* parse_namespace_import() {
    auto pos = node_pos();
    parse_expected(KindAsteriskToken);
    parse_expected(KindAsKeyword);
    return finish_node(factory.make<NamespaceImport>(parse_identifier()), pos);
}

Node* parse_named_imports() {
    auto pos = node_pos();
    auto imports = parse_bracketed_list(PCImportOrExportSpecifiers, call<&Parser::parse_import_specifier>,
                                        KindOpenBraceToken, KindCloseBraceToken);
    return finish_node(factory.make<NamedImports>(imports), pos);
}

Node* parse_import_specifier() {
    auto pos = node_pos();
    auto [is_type_only, property_name, name] = parse_import_or_export_specifier(KindImportSpecifier);
    Node* identifier_name{};
    if (name->kind == KindIdentifier) {
        identifier_name = name;
    } else {
        parse_error_at_range(skip_range_trivia(name->loc), Identifier_expected, nullptr);
        identifier_name = new_identifier("");
        finish_node(identifier_name, name->pos());
    }
    auto result =
        check_js_syntax(finish_node(factory.make<ImportSpecifier>(is_type_only, property_name, identifier_name), pos));
    return result;
}

Tup3<bool, Node*, Node*> parse_import_or_export_specifier(Ast::Kind kind) {
    bool is_type_only{};
    Node* property_name{};
    Node* name{};
    bool can_parse_as_keyword = true;
    auto disallow_keywords = kind == KindImportSpecifier;
    bool name_ok{};
    tie(name, name_ok) = parse_module_export_name(disallow_keywords);
    if (name->kind == KindIdentifier && name->text() == "type") {
        if (token == KindAsKeyword) {
            auto first_as = parse_identifier_name();
            if (token == KindAsKeyword) {
                auto second_as = parse_identifier_name();
                if (can_parse_module_export_name()) {
                    is_type_only = true;
                    property_name = first_as;
                    tie(name, name_ok) = parse_module_export_name(disallow_keywords);
                    can_parse_as_keyword = false;
                } else {
                    property_name = name;
                    name = second_as;
                    can_parse_as_keyword = false;
                }
            } else if (can_parse_module_export_name()) {
                property_name = name;
                can_parse_as_keyword = false;
                tie(name, name_ok) = parse_module_export_name(disallow_keywords);
            } else {
                is_type_only = true;
                name = first_as;
            }
        } else if (can_parse_module_export_name()) {
            is_type_only = true;
            tie(name, name_ok) = parse_module_export_name(disallow_keywords);
        }
    }
    if (can_parse_as_keyword && token == KindAsKeyword) {
        property_name = name;
        parse_expected(KindAsKeyword);
        tie(name, name_ok) = parse_module_export_name(disallow_keywords);
    }
    if (!name_ok) parse_error_at_range(skip_range_trivia(name->loc), Identifier_expected, nullptr);
    return {is_type_only, property_name, name};
}

bool can_parse_module_export_name() { return token_is_identifier_or_keyword(token) || token == KindStringLiteral; }

Tup2<Node*, bool> parse_module_export_name(bool disallow_keywords) {
    if (token == KindStringLiteral) return {parse_literal_expression(), true};
    bool name_ok = !(disallow_keywords && is_keyword(token) && !is_identifier());
    return {parse_identifier_name(), name_ok};
}

Node* try_parse_import_attributes() {
    if (token == KindWithKeyword || token == KindAssertKeyword && !has_preceding_line_break()) {
        if (token == KindAssertKeyword)
            parse_error_at_current_token(
                Import_assertions_have_been_replaced_by_import_attributes_Use_with_instead_of_assert, nullptr);
        return parse_import_attributes(token, false);
    }
    return nullptr;
}

Node* parse_export_assignment(int pos, JsdocScannerInfo jsdoc, ModifierList* modifiers) {
    auto save_context_flags = context_flags;
    auto save_has_await_identifier = statement_has_await_identifier;
    set_context_flags(NodeFlagsAwaitContext, true);
    bool is_export_equals = false;
    if (parse_optional(KindEqualsToken)) is_export_equals = true;
    else parse_expected(KindDefaultKeyword);
    auto expression = parse_assignment_expression_or_higher();
    parse_semicolon();
    context_flags = save_context_flags;
    statement_has_await_identifier = save_has_await_identifier;
    return check_js_syntax(
        finish_node(factory.make<ExportAssignment>(modifiers, is_export_equals, nullptr, expression), pos, jsdoc));
}

Node* parse_namespace_export_declaration(int pos, JsdocScannerInfo jsdoc, ModifierList* modifiers) {
    parse_expected(KindAsKeyword);
    parse_expected(KindNamespaceKeyword);
    auto save_has_await_identifier = statement_has_await_identifier;
    auto name = parse_identifier();
    statement_has_await_identifier = save_has_await_identifier;
    parse_semicolon();
    return finish_node(factory.make<NamespaceExportDeclaration>(modifiers, name), pos, jsdoc);
}

Node* parse_export_declaration(int pos, JsdocScannerInfo jsdoc, ModifierList* modifiers) {
    auto save_context_flags = context_flags;
    auto save_has_await_identifier = statement_has_await_identifier;
    set_context_flags(NodeFlagsAwaitContext, true);
    Node* export_clause{};
    Node* module_specifier{};
    Node* attributes{};
    auto is_type_only = parse_optional(KindTypeKeyword);
    auto namespace_export_pos = node_pos();
    if (parse_optional(KindAsteriskToken)) {
        if (parse_optional(KindAsKeyword)) export_clause = parse_namespace_export(namespace_export_pos);
        parse_expected(KindFromKeyword);
        module_specifier = parse_module_specifier();
    } else {
        export_clause = parse_named_exports();
        if (token == KindFromKeyword || token == KindStringLiteral && !has_preceding_line_break()) {
            parse_expected(KindFromKeyword);
            module_specifier = parse_module_specifier();
        }
    }
    if (module_specifier && !has_preceding_line_break()) attributes = try_parse_import_attributes();
    parse_semicolon();
    context_flags = save_context_flags;
    statement_has_await_identifier = save_has_await_identifier;
    return check_js_syntax(finish_node(
        factory.make<ExportDeclaration>(modifiers, is_type_only, export_clause, module_specifier, attributes), pos,
        jsdoc));
}

Node* parse_namespace_export(int pos) {
    auto [export_name, _1] = parse_module_export_name(false);
    return finish_node(factory.make<NamespaceExport>(export_name), pos);
}

Node* parse_named_exports() {
    auto pos = node_pos();
    auto exports = parse_bracketed_list(PCImportOrExportSpecifiers, call<&Parser::parse_export_specifier>,
                                        KindOpenBraceToken, KindCloseBraceToken);
    return finish_node(factory.make<NamedExports>(exports), pos);
}

Node* parse_export_specifier() {
    auto pos = node_pos();
    auto jsdoc = jsdoc_scanner_info();
    auto [is_type_only, property_name, name] = parse_import_or_export_specifier(KindExportSpecifier);
    return check_js_syntax(finish_node(factory.make<ExportSpecifier>(is_type_only, property_name, name), pos, jsdoc));
}

Node* parse_type() {
    auto save_context_flags = context_flags;
    set_context_flags(NodeFlagsTypeExcludesFlags, false);
    Node* type_node{};
    if (is_start_of_function_type_or_constructor_type()) {
        type_node = parse_function_or_constructor_type();
    } else {
        auto pos = node_pos();
        if (token_uses.of[token] & StartsPlainType) {
            auto inner_context_flags = context_flags;
            context_flags &= ~NodeFlagsDisallowConditionalTypesContext;
            type_node = parse_non_array_type();
            if (token_uses.of[token] & EndsExpression) {
                context_flags = save_context_flags;
                return type_node;
            }
            type_node = parse_postfix_type_rest(pos, type_node);
            context_flags = inner_context_flags;
            if (token == KindAmpersandToken)
                type_node = parse_union_or_intersection_type_rest(token, call<&Parser::parse_type_operator_or_higher>,
                                                                  type_node, pos);
            if (token == KindBarToken)
                type_node = parse_union_or_intersection_type_rest(
                    token, call<&Parser::parse_intersection_type_or_higher>, type_node, pos);
        } else {
            type_node = parse_union_type_or_higher();
        }
        if (!in_disallow_conditional_types_context() && !has_preceding_line_break()
            && parse_optional(KindExtendsKeyword)) {
            auto extends_type =
                do_in_context(NodeFlagsDisallowConditionalTypesContext, true, call<&Parser::parse_type>);
            parse_expected(KindQuestionToken);
            auto true_type = do_in_context(NodeFlagsDisallowConditionalTypesContext, false, [](Parser* s_) -> Node* {
                s_->context_flags |= NodeFlagsInConditionalOrMapped;
                return s_->parse_type();
            });
            parse_expected(KindColonToken);
            auto false_type = do_in_context(NodeFlagsDisallowConditionalTypesContext, false, call<&Parser::parse_type>);
            auto conditional_type = factory.make<ConditionalTypeNode>(type_node, extends_type, true_type, false_type);
            finish_node(conditional_type, pos);
            type_node = conditional_type;
        }
    }
    context_flags = save_context_flags;
    return type_node;
}

Node* parse_union_type_or_higher() {
    return parse_union_or_intersection_type<KindBarToken, &Parser::parse_intersection_type_or_higher>();
}

INLINE Node* parse_intersection_type_or_higher() {
    return parse_union_or_intersection_type<KindAmpersandToken, &Parser::parse_type_operator_or_higher>();
}

Node* parse_union_or_intersection_type_rest(Ast::Kind operator_, Func<Node*(Parser*)> parse_constituent_type,
                                            Node* type_node, int pos) {
    auto is_union_type = operator_ == KindBarToken;
    auto has_leading_operator = !type_node;
    if (has_leading_operator) {
        next_token();
        type_node = parse_function_or_constructor_type_to_error(is_union_type, parse_constituent_type);
    }
    if (token == operator_ || has_leading_operator) {
        Temp<Node*, 8> room;
        auto types = room.list();
        types.push(type_node);
        while (parse_optional(operator_))
            types.push(parse_function_or_constructor_type_to_error(is_union_type, parse_constituent_type));
        auto list = new_node_list(new_text_range(pos, node_pos()), node_slice_arena.clone(types));
        type_node = finish_node(
            is_union_type ? factory.make<UnionTypeNode>(list) : factory.make<IntersectionTypeNode>(list), pos);
    }
    return type_node;
}

Node* parse_type_operator_or_higher() {
    if (is_contextual_type_prefix_keyword(token) && look_ahead(call<&Parser::next_token_is_dot>))
        return do_in_context(NodeFlagsDisallowConditionalTypesContext, false,
                             call<&Parser::parse_postfix_type_or_higher>);
    auto operator_ = token;
    switch (operator_) {
        case KindKeyOfKeyword: case KindUniqueKeyword: case KindReadonlyKeyword: return parse_type_operator(operator_);
        case KindInferKeyword: return parse_infer_type();
    }
    return do_in_context(NodeFlagsDisallowConditionalTypesContext, false, call<&Parser::parse_postfix_type_or_higher>);
}

Node* parse_type_operator(Ast::Kind operator_) {
    auto pos = node_pos();
    parse_expected(operator_);
    return finish_node(factory.make<TypeOperatorNode>(operator_, parse_type_operator_or_higher()), pos);
}

Node* parse_infer_type() {
    auto pos = node_pos();
    parse_expected(KindInferKeyword);
    return finish_node(factory.make<InferTypeNode>(parse_type_parameter_of_infer_type()), pos);
}

Node* parse_type_parameter_of_infer_type() {
    auto pos = node_pos();
    auto name = parse_identifier();
    auto constraint = try_parse_constraint_of_infer_type();
    return finish_node(factory.make<TypeParameterDeclaration>(nullptr, name, constraint, nullptr, nullptr), pos);
}

Node* try_parse_constraint_of_infer_type() {
    auto state = mark();
    if (parse_optional(KindExtendsKeyword)) {
        auto constraint = do_in_context(NodeFlagsDisallowConditionalTypesContext, true, call<&Parser::parse_type>);
        if (in_disallow_conditional_types_context() || token != KindQuestionToken) return constraint;
    }
    rewind(state);
    return nullptr;
}

Node* parse_postfix_type_or_higher() {
    auto pos = node_pos();
    return parse_postfix_type_rest(pos, parse_non_array_type());
}

Node* parse_postfix_type_rest(int pos, Node* type_node) {
    while (!has_preceding_line_break()) {
        switch (token) {
            case KindExclamationToken:
                next_token();
                type_node = finish_node(factory.make<JSDocNonNullableType>(type_node), pos);
                break;
            case KindQuestionToken:
                if (look_ahead(call<&Parser::next_is_start_of_type>)) return type_node;
                next_token();
                type_node = finish_node(factory.make<JSDocNullableType>(type_node), pos);
                break;
            case KindOpenBracketToken: {
                parse_expected(KindOpenBracketToken);
                if (is_start_of_type(false)) {
                    auto index_type = parse_type();
                    parse_expected(KindCloseBracketToken);
                    type_node = finish_node(factory.make<IndexedAccessTypeNode>(type_node, index_type), pos);
                } else {
                    parse_expected(KindCloseBracketToken);
                    type_node = finish_node(factory.make<ArrayTypeNode>(type_node), pos);
                }
                break;
            }
            default: return type_node;
        }
    }
    return type_node;
}

bool next_is_start_of_type() {
    next_token();
    return is_start_of_type(false);
}

Node* parse_non_array_type() {
    switch (token) {
        case KindAnyKeyword: case KindUnknownKeyword: case KindStringKeyword: case KindNumberKeyword:
        case KindBigIntKeyword: case KindSymbolKeyword: case KindBooleanKeyword: case KindUndefinedKeyword:
        case KindNeverKeyword: case KindObjectKeyword: {
            if (scanner->pos < scanner->end && strchr(",;)]}>[|&", scanner->text[scanner->pos]))
                return parse_token_node();
            auto state = mark();
            auto keyword_type_node = parse_token_node();
            if (token != KindDotToken) return keyword_type_node;
            rewind(state);
            return parse_type_reference();
        }
        case KindAsteriskEqualsToken: scanner->re_scan_asterisk_equals_token(); [[fallthrough]];
        case KindAsteriskToken: return parse_jsdoc_all_type();
        case KindQuestionQuestionToken: scanner->re_scan_question_token(); [[fallthrough]];
        case KindQuestionToken: return parse_jsdoc_nullable_type();
        case KindExclamationToken: return parse_jsdoc_non_nullable_type();
        case KindNoSubstitutionTemplateLiteral: case KindStringLiteral: case KindNumericLiteral: case KindBigIntLiteral:
        case KindTrueKeyword: case KindFalseKeyword: case KindNullKeyword: return parse_literal_type_node(false);
        case KindMinusToken:
            if (look_ahead(call<&Parser::next_token_is_numeric_or_big_int_literal>))
                return parse_literal_type_node(true);
            return parse_type_reference();
        case KindVoidKeyword: return parse_token_node();
        case KindThisKeyword: {
            auto this_keyword = parse_this_type_node();
            if (token == KindIsKeyword && !has_preceding_line_break()) return parse_this_type_predicate(this_keyword);
            return this_keyword;
        }
        case KindTypeOfKeyword:
            if (look_ahead(call<&Parser::next_is_start_of_type_of_import_type>)) return parse_import_type();
            return parse_type_query();
        case KindOpenBraceToken:
            if (look_ahead(call<&Parser::next_is_start_of_mapped_type>)) return parse_mapped_type();
            return parse_type_literal();
        case KindOpenBracketToken: return parse_tuple_type();
        case KindOpenParenToken: return parse_parenthesized_type();
        case KindImportKeyword: return parse_import_type();
        case KindAssertsKeyword:
            if (look_ahead(call<&Parser::next_token_is_identifier_or_keyword_on_same_line>))
                return parse_asserts_type_predicate();
            return parse_type_reference();
        case KindTemplateHead: return parse_template_type();
        default: return parse_type_reference();
    }
}

Node* parse_this_type_node() {
    auto pos = node_pos();
    next_token();
    return finish_node(factory.make<ThisTypeNode>(), pos);
}

Node* parse_this_type_predicate(Node* lhs) {
    next_token();
    return finish_node(factory.make<TypePredicateNode>(nullptr, lhs, parse_type()), lhs->pos());
}

Node* parse_jsdoc_all_type() {
    auto pos = node_pos();
    next_token();
    return finish_node(factory.make<JSDocAllType>(), pos);
}

Node* parse_jsdoc_non_nullable_type() {
    auto pos = node_pos();
    next_token();
    return finish_node(factory.make<JSDocNonNullableType>(parse_type_operator_or_higher()), pos);
}

Node* parse_jsdoc_nullable_type() {
    auto pos = node_pos();
    next_token();
    return finish_node(factory.make<JSDocNullableType>(parse_type_operator_or_higher()), pos);
}

Node* parse_jsdoc_type() {
    scanner->set_skip_jsdoc_leading_asterisks(true);
    auto pos = node_pos();
    auto has_dot_dot_dot = parse_optional(KindDotDotDotToken);
    auto t = parse_type_or_type_predicate();
    scanner->set_skip_jsdoc_leading_asterisks(false);
    if (has_dot_dot_dot) t = finish_node(factory.make<JSDocVariadicType>(t), pos);
    if (token == KindEqualsToken) {
        next_token();
        return finish_node(factory.make<JSDocOptionalType>(t), pos);
    }
    return t;
}

Node* parse_literal_type_node(bool negative) {
    auto pos = node_pos();
    if (negative) next_token();
    Node* expression{};
    if (token == KindTrueKeyword || token == KindFalseKeyword || token == KindNullKeyword)
        expression = parse_token_node();
    else expression = parse_literal_expression();
    if (negative) expression = finish_node(factory.make<PrefixUnaryExpression>(KindMinusToken, expression), pos);
    return finish_node(factory.make<LiteralTypeNode>(expression), pos);
}

Node* parse_type_reference() {
    auto pos = node_pos();
    Node* type_name = parse_entity_name_of_type_reference();
    NodeList* type_arguments = parse_type_arguments_of_type_reference();
    return finish_node(factory.make<TypeReferenceNode>(type_name, type_arguments), pos);
}

INLINE Node* parse_entity_name_of_type_reference() { return parse_entity_name(true, false, Type_expected); }

Node* parse_entity_name(bool allow_reserved_words, bool allow_private_name, Message* diagnostic_message) {
    auto pos = node_pos();
    Node* entity = allow_reserved_words ? parse_identifier_name_with_diagnostic(diagnostic_message)
                                        : parse_identifier_with_diagnostic(diagnostic_message, nullptr);
    while (parse_optional(KindDotToken)) {
        if (token == KindLessThanToken) break;
        entity = finish_node(factory.make<QualifiedName>(
                                 entity, parse_right_side_of_dot(allow_reserved_words, allow_private_name, true)),
                             pos);
    }
    return entity;
}

Node* parse_right_side_of_dot(bool allow_identifier_names, bool allow_private_identifiers,
                              bool allow_unicode_escape_sequence_in_identifier_name) {
    if (has_preceding_line_break() && token_is_identifier_or_keyword(token)
        && look_ahead(call<&Parser::next_token_is_identifier_or_keyword_on_same_line>)) {
        parse_error_at(node_pos(), node_pos(), Identifier_expected, nullptr);
        return create_missing_identifier();
    }
    if (token == KindPrivateIdentifier) {
        auto node = parse_private_identifier();
        if (allow_private_identifiers) return node;
        parse_error_at(node_pos(), node_pos(), Identifier_expected, nullptr);
        return create_missing_identifier();
    }
    if (allow_identifier_names) {
        if (allow_unicode_escape_sequence_in_identifier_name) return parse_identifier_name();
        return parse_identifier_name_error_on_unicode_escape_sequence();
    }
    auto save_has_await_identifier = statement_has_await_identifier;
    auto id = parse_identifier();
    statement_has_await_identifier = save_has_await_identifier;
    return id;
}

Node* new_identifier(Str text) {
    auto id = factory.new_identifier(text);
    if (text == "await") statement_has_await_identifier = true;
    return id;
}

Node* create_missing_identifier() { return create_missing_identifier_at(node_pos()); }

Node* create_missing_identifier_at(int pos) { return finish_node_with_end(new_identifier(""), pos, pos); }

Node* parse_private_identifier() {
    auto pos = node_pos();
    auto text = scanner->token_value();
    next_token();
    return finish_node(factory.make<PrivateIdentifier>(text), pos);
}

Ast::Kind re_scan_less_than_token() {
    token = scanner->re_scan_less_than_token();
    return token;
}

Ast::Kind re_scan_greater_than_token() {
    token = scanner->re_scan_greater_than_token();
    return token;
}

Ast::Kind re_scan_slash_token() {
    token = scanner->re_scan_slash_token(nullptr);
    return token;
}

Ast::Kind re_scan_template_token(bool is_tagged_template) {
    token = scanner->re_scan_template_token(is_tagged_template);
    return token;
}

INLINE NodeList* parse_type_arguments_of_type_reference() {
    if (!has_preceding_line_break() && re_scan_less_than_token() == KindLessThanToken) return parse_type_arguments();
    return nullptr;
}

INLINE NodeList* parse_type_arguments() {
    if (token == KindLessThanToken) {
        return parse_bracketed_list(PCTypeArguments, call<&Parser::parse_type>, KindLessThanToken,
                                    KindGreaterThanToken);
    }
    return nullptr;
}

bool next_is_start_of_type_of_import_type() {
    next_token();
    return token == KindImportKeyword;
}

Node* parse_import_type() {
    source_flags |= NodeFlagsPossiblyContainsDynamicImport;
    auto pos = node_pos();
    auto is_type_of = parse_optional(KindTypeOfKeyword);
    parse_expected(KindImportKeyword);
    parse_expected(KindOpenParenToken);
    auto type_node = parse_type();
    Node* attributes{};
    if (parse_optional(KindCommaToken)) {
        auto open_brace_position = scanner->token_start();
        parse_expected(KindOpenBraceToken);
        auto current_token = token;
        if (current_token == KindWithKeyword || current_token == KindAssertKeyword) {
            if (current_token == KindAssertKeyword) {
                parse_error_at_current_token(
                    Import_assertions_have_been_replaced_by_import_attributes_Use_with_instead_of_assert, nullptr);
            }
            next_token();
        } else {
            parse_error_expected(KindWithKeyword);
        }
        parse_expected(KindColonToken);
        attributes = parse_import_attributes(current_token, true);
        parse_optional(KindCommaToken);
        parse_closing_brace(open_brace_position);
    }
    parse_expected(KindCloseParenToken);
    Node* qualifier = parse_optional(KindDotToken) ? parse_entity_name_of_type_reference() : nullptr;
    auto type_arguments = parse_type_arguments_of_type_reference();
    return finish_node(factory.make<ImportTypeNode>(is_type_of, type_node, attributes, qualifier, type_arguments), pos);
}

void parse_closing_brace(int open_brace_position) {
    if (parse_expected(KindCloseBraceToken) || len(diagnostics) == 0) return;
    auto last_diagnostic = diagnostics[len(diagnostics) - 1];
    if (last_diagnostic->code() == X_0_expected->code())
        last_diagnostic->add_related_info(
            new_diagnostic(nullptr, new_text_range(open_brace_position, open_brace_position),
                           The_parser_expected_to_find_a_1_to_match_the_0_token_here, Args(Str("{"), Str("}"))));
}

Node* parse_import_attribute() {
    auto pos = node_pos();
    Node* name{};
    if (token_is_identifier_or_keyword(token)) name = parse_identifier_name();
    else if (token == KindStringLiteral) name = parse_literal_expression();
    if (name) parse_expected(KindColonToken);
    else parse_error_at_current_token(Identifier_or_string_literal_expected, nullptr);
    return finish_node(factory.make<ImportAttribute>(name, parse_assignment_expression_or_higher()), pos);
}

Node* parse_import_attributes(Ast::Kind token, bool skip_keyword) {
    auto pos = node_pos();
    if (!skip_keyword) parse_expected(token);
    NodeList* elements{};
    bool multi_line{};
    auto open_brace_position = scanner->token_start();
    if (parse_expected(KindOpenBraceToken)) {
        multi_line = has_preceding_line_break();
        elements = parse_delimited_list(PCImportAttributes, call<&Parser::parse_import_attribute>);
        parse_closing_brace(open_brace_position);
    } else {
        elements = parse_empty_node_list();
    }
    return finish_node(factory.make<ImportAttributes>(token, elements, multi_line), pos);
}

Node* parse_type_query() {
    auto pos = node_pos();
    parse_expected(KindTypeOfKeyword);
    auto entity_name = parse_entity_name(true, true, nullptr);
    NodeList* type_arguments = !has_preceding_line_break() ? parse_type_arguments() : nullptr;
    return finish_node(factory.make<TypeQueryNode>(entity_name, type_arguments), pos);
}

bool next_is_start_of_mapped_type() {
    next_token();
    if (token == KindPlusToken || token == KindMinusToken) return next_token() == KindReadonlyKeyword;
    if (token == KindReadonlyKeyword) next_token();
    return token == KindOpenBracketToken && next_token_is_identifier() && next_token() == KindInKeyword;
}

Node* parse_mapped_type() {
    auto pos = node_pos();
    parse_expected(KindOpenBraceToken);
    Node* readonly_token{};
    if (token == KindReadonlyKeyword || token == KindPlusToken || token == KindMinusToken) {
        readonly_token = parse_token_node();
        if (readonly_token->kind != KindReadonlyKeyword) parse_expected(KindReadonlyKeyword);
    }
    parse_expected(KindOpenBracketToken);
    auto type_parameter = parse_mapped_type_parameter();
    Node* name_type = parse_optional(KindAsKeyword) ? parse_type() : nullptr;
    parse_expected(KindCloseBracketToken);
    Node* question_token{};
    if (token == KindQuestionToken || token == KindPlusToken || token == KindMinusToken) {
        question_token = parse_token_node();
        if (question_token->kind != KindQuestionToken) parse_expected(KindQuestionToken);
    }
    auto type_node = do_in_context(NodeFlagsInConditionalOrMapped, true, call<&Parser::parse_type_annotation>);
    parse_semicolon();
    auto members = parse_list(PCTypeMembers, call<&Parser::parse_type_member>);
    parse_expected(KindCloseBraceToken);
    return finish_node(
        factory.make<MappedTypeNode>(readonly_token, type_parameter, name_type, question_token, type_node, members),
        pos);
}

Node* parse_mapped_type_parameter() {
    auto pos = node_pos();
    auto name = parse_identifier_name();
    parse_expected(KindInKeyword);
    return finish_node(factory.make<TypeParameterDeclaration>(nullptr, name, parse_type(), nullptr, nullptr), pos);
}

Node* parse_type_member() {
    if (token == KindOpenParenToken || token == KindLessThanToken) return parse_signature_member(KindCallSignature);
    if (token == KindNewKeyword && look_ahead(call<&Parser::next_token_is_open_paren_or_less_than>))
        return parse_signature_member(KindConstructSignature);
    auto pos = node_pos();
    auto jsdoc = jsdoc_scanner_info();
    auto modifiers = parse_modifiers();
    if (parse_contextual_modifier(KindGetKeyword))
        return parse_accessor_declaration(pos, jsdoc, modifiers, KindGetAccessor, ParseFlagsType);
    if (parse_contextual_modifier(KindSetKeyword))
        return parse_accessor_declaration(pos, jsdoc, modifiers, KindSetAccessor, ParseFlagsType);
    if (is_index_signature()) return parse_index_signature_declaration(pos, jsdoc, modifiers);
    return parse_property_or_method_signature(pos, jsdoc, modifiers);
}

bool next_token_is_open_paren_or_less_than() {
    next_token();
    return token == KindOpenParenToken || token == KindLessThanToken;
}

Node* parse_signature_member(Ast::Kind kind) {
    auto pos = node_pos();
    auto jsdoc = jsdoc_scanner_info();
    if (kind == KindConstructSignature) parse_expected(KindNewKeyword);
    auto type_parameters = parse_type_parameters();
    auto parameters = parse_parameters(ParseFlagsType);
    auto type_node = parse_return_type(KindColonToken, true);
    parse_type_member_semicolon();
    Node* result{};
    if (kind == KindCallSignature)
        result = factory.make<CallSignatureDeclaration>(type_parameters, parameters, type_node);
    else result = factory.make<ConstructSignatureDeclaration>(type_parameters, parameters, type_node);
    return finish_node(result, pos, jsdoc);
}

NodeList* parse_type_parameters() {
    if (token == KindLessThanToken) {
        return parse_bracketed_list(PCTypeParameters, call<&Parser::parse_type_parameter>, KindLessThanToken,
                                    KindGreaterThanToken);
    }
    return nullptr;
}

Node* parse_type_parameter() {
    auto pos = node_pos();
    auto modifiers = parse_modifiers_ex(false, true, false);
    auto name = parse_identifier();
    Node* constraint{};
    Node* expression{};
    if (parse_optional(KindExtendsKeyword)) {
        if (is_start_of_type(false) || !is_start_of_expression()) constraint = parse_type();
        else expression = parse_unary_expression_or_higher();
    }
    Node* default_type = parse_optional(KindEqualsToken) ? parse_type() : nullptr;
    auto result = factory.make<TypeParameterDeclaration>(modifiers, name, constraint, expression, default_type);
    return finish_node(result, pos);
}

NodeList* parse_parameters(ParseFlags flags) {
    if (parse_expected(KindOpenParenToken)) {
        auto parameters = parse_parameters_worker(flags, true);
        parse_expected(KindCloseParenToken);
        return parameters;
    }
    return create_missing_list();
}

INLINE NodeList* parse_parameters_worker(ParseFlags flags, bool allow_ambiguity) {
    auto in_await_context = (context_flags & NodeFlagsAwaitContext) != NodeFlags(0);
    auto save_context_flags = context_flags;
    set_context_flags(NodeFlagsYieldContext, (flags & ParseFlagsYield) != ParseFlags(0));
    set_context_flags(NodeFlagsAwaitContext, (flags & ParseFlagsAwait) != ParseFlags(0));
    auto parameters = parse_delimited_list(PCParameters, [&](Parser* p) -> Node* {
        auto parameter = p->parse_parameter_ex(in_await_context, allow_ambiguity);
        if (parameter && !(flags & ParseFlagsType)) p->check_js_syntax(parameter);
        return parameter;
    });
    context_flags = save_context_flags;
    return parameters;
}

Node* parse_parameter() { return parse_parameter_ex(false, true); }

Node* parse_parameter_ex(bool in_outer_await_context, bool allow_ambiguity) {
    auto pos = node_pos();
    auto jsdoc = jsdoc_scanner_info();
    auto save_context_flags = context_flags;
    set_context_flags(NodeFlagsAwaitContext, in_outer_await_context);
    auto modifiers = parse_modifiers_ex(true, false, false);
    context_flags = save_context_flags;
    if (token == KindThisKeyword) {
        Node* identifier = create_identifier(true);
        Node* type = parse_type_annotation();
        auto result = factory.make<ParameterDeclaration>(modifiers, nullptr, identifier, nullptr, type, nullptr);
        if (modifiers)
            parse_error_at_range(modifiers->nodes[0]->loc,
                                 Neither_decorators_nor_modifiers_may_be_applied_to_this_parameters, nullptr);
        return finish_node(result, pos, jsdoc);
    }
    auto dot_dot_dot_token = parse_optional_token(KindDotDotDotToken);
    if (!allow_ambiguity && !is_parameter_name_start()) return nullptr;
    Node* name = parse_name_of_parameter(modifiers);
    Node* question_token = parse_optional_token(KindQuestionToken);
    Node* type_annotation = parse_type_annotation();
    Node* initializer = parse_initializer();
    auto result = factory.make<ParameterDeclaration>(modifiers, dot_dot_dot_token, name, question_token,
                                                     type_annotation, initializer);
    return finish_node(result, pos, jsdoc);
}

bool is_parameter_name_start() {
    return is_binding_identifier() || token == KindOpenBracketToken || token == KindOpenBraceToken;
}

Node* parse_name_of_parameter(ModifierList* modifiers) {
    auto name = parse_identifier_or_pattern_with_diagnostic(Private_identifiers_cannot_be_used_as_parameters);
    if (name->loc.len() == 0 && !modifiers && is_modifier_kind(token)) next_token();
    return name;
}

Node* parse_return_type(Ast::Kind return_token, bool is_type) {
    if (should_parse_return_type(return_token, is_type))
        return do_in_context(NodeFlagsDisallowConditionalTypesContext, false,
                             call<&Parser::parse_type_or_type_predicate>);
    return nullptr;
}

bool should_parse_return_type(Ast::Kind return_token, bool is_type) {
    if (return_token == KindEqualsGreaterThanToken) {
        parse_expected(return_token);
        return true;
    } else if (parse_optional(KindColonToken)) {
        return true;
    } else if (is_type && token == KindEqualsGreaterThanToken) {
        parse_error_expected(KindColonToken);
        next_token();
        return true;
    }
    return false;
}

Node* parse_type_or_type_predicate() {
    if (is_identifier()) {
        auto state = mark();
        auto pos = node_pos();
        auto id = parse_identifier();
        if (token == KindIsKeyword && !has_preceding_line_break()) {
            next_token();
            return finish_node(factory.make<TypePredicateNode>(nullptr, id, parse_type()), pos);
        }
        rewind(state);
    }
    return parse_type();
}

void parse_type_member_semicolon() {
    if (parse_optional(KindCommaToken)) return;
    parse_semicolon();
}

Node* parse_accessor_declaration(int pos, JsdocScannerInfo jsdoc, ModifierList* modifiers, Ast::Kind kind,
                                 ParseFlags flags) {
    auto name = parse_property_name();
    auto type_parameters = parse_type_parameters();
    auto parameters = parse_parameters(ParseFlagsNone);
    auto return_type = parse_return_type(KindColonToken, false);
    auto body = parse_function_block_or_semicolon(flags, nullptr);
    Node* result{};
    if (kind == KindGetAccessor)
        result = factory.make<GetAccessorDeclaration>(modifiers, name, type_parameters, parameters, return_type,
                                                      nullptr, body);
    else
        result = factory.make<SetAccessorDeclaration>(modifiers, name, type_parameters, parameters, return_type,
                                                      nullptr, body);
    finish_node(result, pos, jsdoc);
    if (!(flags & ParseFlagsType)) check_js_syntax(result);
    return result;
}

Node* parse_property_name() {
    auto save_has_await_identifier = statement_has_await_identifier;
    Node* name{};
    if (token == KindStringLiteral || token == KindNumericLiteral || token == KindBigIntLiteral)
        name = parse_literal_expression();
    else if (token == KindOpenBracketToken) name = parse_computed_property_name();
    else if (token == KindPrivateIdentifier) name = parse_private_identifier();
    else name = parse_identifier_name();
    statement_has_await_identifier = save_has_await_identifier;
    return name;
}

Node* parse_computed_property_name() {
    auto pos = node_pos();
    parse_expected(KindOpenBracketToken);
    auto expression = parse_expression_allow_in();
    parse_expected(KindCloseBracketToken);
    return finish_node(factory.make<ComputedPropertyName>(expression), pos);
}

Node* parse_function_block_or_semicolon(ParseFlags flags, Message* diagnostic_message) {
    if (token != KindOpenBraceToken) {
        if (flags & ParseFlagsType) {
            parse_type_member_semicolon();
            return nullptr;
        }
        if (can_parse_semicolon()) {
            parse_semicolon();
            return nullptr;
        }
    }
    return parse_function_block(flags, diagnostic_message);
}

Node* parse_function_block(ParseFlags flags, Message* diagnostic_message) {
    auto save_context_flags = context_flags;
    auto save_has_await_identifier = statement_has_await_identifier;
    set_context_flags(NodeFlagsYieldContext, (flags & ParseFlagsYield) != ParseFlags(0));
    set_context_flags(NodeFlagsAwaitContext, (flags & ParseFlagsAwait) != ParseFlags(0));
    set_context_flags(NodeFlagsDecoratorContext, false);
    auto block = parse_block((flags & ParseFlagsIgnoreMissingOpenBrace) != ParseFlags(0), diagnostic_message);
    context_flags = save_context_flags;
    statement_has_await_identifier = save_has_await_identifier;
    return block;
}

bool is_index_signature() {
    return token == KindOpenBracketToken && look_ahead(call<&Parser::next_is_unambiguously_index_signature>);
}

bool next_is_unambiguously_index_signature() {
    next_token();
    if (token == KindDotDotDotToken || token == KindCloseBracketToken) return true;
    if (is_modifier_kind(token)) {
        next_token();
        if (is_identifier()) return true;
    } else if (!is_identifier()) {
        return false;
    } else {
        next_token();
    }
    if (token == KindColonToken || token == KindCommaToken) return true;
    if (token != KindQuestionToken) return false;
    next_token();
    return token == KindColonToken || token == KindCommaToken || token == KindCloseBracketToken;
}

Node* parse_index_signature_declaration(int pos, JsdocScannerInfo jsdoc, ModifierList* modifiers) {
    auto parameters =
        parse_bracketed_list(PCParameters, call<&Parser::parse_parameter>, KindOpenBracketToken, KindCloseBracketToken);
    auto type_node = parse_type_annotation();
    parse_type_member_semicolon();
    return finish_node(factory.make<IndexSignatureDeclaration>(modifiers, parameters, type_node), pos, jsdoc);
}

Node* parse_property_or_method_signature(int pos, JsdocScannerInfo jsdoc, ModifierList* modifiers) {
    auto name = parse_property_name();
    auto question_token = parse_optional_token(KindQuestionToken);
    Node* result{};
    if (token == KindOpenParenToken || token == KindLessThanToken) {
        auto type_parameters = parse_type_parameters();
        auto parameters = parse_parameters(ParseFlagsType);
        auto return_type = parse_return_type(KindColonToken, true);
        result = factory.make<MethodSignatureDeclaration>(modifiers, name, question_token, type_parameters, parameters,
                                                          return_type);
    } else {
        auto type_node = parse_type_annotation();
        Node* initializer = token == KindEqualsToken ? parse_initializer() : nullptr;
        result = factory.make<PropertySignatureDeclaration>(modifiers, name, question_token, type_node, initializer);
    }
    parse_type_member_semicolon();
    return finish_node(result, pos, jsdoc);
}

Node* parse_type_literal() {
    auto pos = node_pos();
    return finish_node(factory.make<TypeLiteralNode>(parse_object_type_members()), pos);
}

NodeList* parse_object_type_members() {
    if (parse_expected(KindOpenBraceToken)) {
        auto members = parse_list(PCTypeMembers, call<&Parser::parse_type_member>);
        parse_expected(KindCloseBraceToken);
        return members;
    }
    return create_missing_list();
}

Node* parse_tuple_type() {
    auto pos = node_pos();
    return finish_node(factory.make<TupleTypeNode>(parse_bracketed_list(
                           PCTupleElementTypes, call<&Parser::parse_tuple_element_name_or_tuple_element_type>,
                           KindOpenBracketToken, KindCloseBracketToken)),
                       pos);
}

Node* parse_tuple_element_name_or_tuple_element_type() {
    if (look_ahead(call<&Parser::scan_start_of_named_tuple_element>)) {
        auto pos = node_pos();
        auto jsdoc = jsdoc_scanner_info();
        auto dot_dot_dot_token = parse_optional_token(KindDotDotDotToken);
        auto name = parse_identifier_name();
        auto question_token = parse_optional_token(KindQuestionToken);
        parse_expected(KindColonToken);
        auto type_node = parse_tuple_element_type();
        return finish_node(factory.make<NamedTupleMember>(dot_dot_dot_token, name, question_token, type_node), pos,
                           jsdoc);
    }
    return parse_tuple_element_type();
}

bool scan_start_of_named_tuple_element() {
    if (token == KindDotDotDotToken)
        return token_is_identifier_or_keyword(next_token()) && next_token_is_colon_or_question_colon();
    return token_is_identifier_or_keyword(token) && next_token_is_colon_or_question_colon();
}

bool next_token_is_colon_or_question_colon() {
    return next_token() == KindColonToken || token == KindQuestionToken && next_token() == KindColonToken;
}

Node* parse_tuple_element_type() {
    auto pos = node_pos();
    if (parse_optional(KindDotDotDotToken)) return finish_node(factory.make<RestTypeNode>(parse_type()), pos);
    auto type_node = parse_type();
    if (is_jsdoc_nullable_type(type_node) && type_node->pos() == type_node->type()->pos()) {
        auto node = factory.make<OptionalTypeNode>(type_node->type());
        node->flags = type_node->flags;
        node->loc = type_node->loc;
        type_node->type()->parent = node;
        return node;
    }
    return type_node;
}

Node* parse_parenthesized_type() {
    auto pos = node_pos();
    parse_expected(KindOpenParenToken);
    auto type_node = parse_type();
    parse_expected(KindCloseParenToken);
    return finish_node(factory.make<ParenthesizedTypeNode>(type_node), pos);
}

Node* parse_asserts_type_predicate() {
    auto pos = node_pos();
    auto asserts_modifier = parse_expected_token(KindAssertsKeyword);
    Node* parameter_name = token == KindThisKeyword ? parse_this_type_node() : parse_identifier();
    Node* type_node = parse_optional(KindIsKeyword) ? parse_type() : nullptr;
    return finish_node(factory.make<TypePredicateNode>(asserts_modifier, parameter_name, type_node), pos);
}

Node* parse_template_type() {
    auto pos = node_pos();
    Node* head = parse_template_head(false);
    auto spans = parse_template_spans<TemplateLiteralTypeSpan>([this] { return parse_template_type_span(); });
    return finish_node(factory.make<TemplateLiteralTypeNode>(head, spans), pos);
}

Node* parse_template_head(bool is_tagged_template) {
    if (!is_tagged_template && (scanner->token_flags() & TokenFlagsIsInvalid)) re_scan_template_token(false);
    auto pos = node_pos();
    auto result = factory.make<TemplateHead>(scanner->token_value(), get_template_literal_raw_text(2),
                                             scanner->token_flags() & TokenFlagsTemplateLiteralLikeFlags);
    next_token();
    return finish_node(result, pos);
}

Str get_template_literal_raw_text(int end_length) {
    auto token_text = scanner->token_text();
    if (scanner->token_flags() & TokenFlagsUnterminated) end_length = 0;
    return token_text.sub(1, len(token_text) - end_length);
}

template <class Span, class F> NodeList* parse_template_spans(const F& parse_span) {
    auto pos = node_pos();
    Slice<Node*> list{};
    while (true) {
        auto span = static_cast<Span*>(parse_span());
        list.push(span);
        if (span->literal->kind != KindTemplateMiddle) break;
    }
    return new_node_list(new_text_range(pos, node_pos()), list);
}

Node* parse_template_type_span() {
    auto pos = node_pos();
    Node* type = parse_type();
    Node* literal = parse_literal_of_template_span(false);
    return finish_node(factory.make<TemplateLiteralTypeSpan>(type, literal), pos);
}

Node* parse_literal_of_template_span(bool is_tagged_template) {
    if (token == KindCloseBraceToken) {
        re_scan_template_token(is_tagged_template);
        return parse_template_middle_or_tail();
    }
    parse_error_expected(KindCloseBraceToken);
    return finish_node(factory.make<TemplateTail>(Str(""), Str(""), TokenFlagsNone), node_pos());
}

Node* parse_template_middle_or_tail() {
    auto pos = node_pos();
    Node* result{};
    if (token == KindTemplateMiddle)
        result = factory.make<TemplateMiddle>(scanner->token_value(), get_template_literal_raw_text(2),
                                              scanner->token_flags() & TokenFlagsTemplateLiteralLikeFlags);
    else
        result = factory.make<TemplateTail>(scanner->token_value(), get_template_literal_raw_text(1),
                                            scanner->token_flags() & TokenFlagsTemplateLiteralLikeFlags);
    next_token();
    return finish_node(result, pos);
}

Node* parse_function_or_constructor_type_to_error(bool is_in_union_type, Func<Node*(Parser*)> parse_constituent_type) {
    if (is_start_of_function_type_or_constructor_type()) {
        auto type_node = parse_function_or_constructor_type();
        Message* diagnostic{};
        if (type_node->kind == KindFunctionType) {
            diagnostic = is_in_union_type
                ? Function_type_notation_must_be_parenthesized_when_used_in_a_union_type
                : Function_type_notation_must_be_parenthesized_when_used_in_an_intersection_type;
        } else {
            diagnostic = is_in_union_type
                ? Constructor_type_notation_must_be_parenthesized_when_used_in_a_union_type
                : Constructor_type_notation_must_be_parenthesized_when_used_in_an_intersection_type;
        }
        parse_error_at_range(type_node->loc, diagnostic, nullptr);
        return type_node;
    }
    return parse_constituent_type(this);
}

bool is_start_of_function_type_or_constructor_type() {
    return token == KindLessThanToken
        || token == KindOpenParenToken && look_ahead(call<&Parser::next_is_unambiguously_start_of_function_type>)
        || token == KindNewKeyword
        || token == KindAbstractKeyword && look_ahead(call<&Parser::next_token_is_new_keyword>);
}

Node* parse_function_or_constructor_type() {
    auto pos = node_pos();
    auto jsdoc = jsdoc_scanner_info();
    auto modifiers = parse_only_modifier(KindAbstractKeyword);
    auto is_constructor_type = parse_optional(KindNewKeyword);
    Debug::assert(!modifiers || is_constructor_type);
    auto type_parameters = parse_type_parameters();
    auto parameters = parse_parameters(ParseFlagsType);
    auto return_type = parse_return_type(KindEqualsGreaterThanToken, false);
    Node* result{};
    if (is_constructor_type)
        result = factory.make<ConstructorTypeNode>(modifiers, type_parameters, parameters, return_type);
    else result = factory.make<FunctionTypeNode>(type_parameters, parameters, return_type);
    return finish_node(result, pos, jsdoc);
}

ModifierList* parse_only_modifier(Ast::Kind kind) {
    if (token != kind) return nullptr;
    auto modifier = parse_token_node();
    return new_modifier_list(modifier->loc, node_slice_arena.new_slice1(modifier));
}

bool next_token_is_new_keyword() { return next_token() == KindNewKeyword; }

bool next_is_unambiguously_start_of_function_type() {
    next_token();
    if (token == KindCloseParenToken || token == KindDotDotDotToken) return true;
    if (skip_parameter_start()) {
        if (token == KindColonToken || token == KindCommaToken || token == KindQuestionToken
            || token == KindEqualsToken)
            return true;
        if (token == KindCloseParenToken && next_token() == KindEqualsGreaterThanToken) return true;
    }
    return false;
}

bool skip_parameter_start() {
    if (is_modifier_kind(token)) parse_modifiers();
    parse_optional(KindDotDotDotToken);
    if (is_identifier() || token == KindThisKeyword) {
        next_token();
        return true;
    }
    if (token == KindOpenBracketToken || token == KindOpenBraceToken) {
        auto previous_error_count = len(diagnostics);
        parse_identifier_or_pattern();
        return previous_error_count == len(diagnostics);
    }
    return false;
}

ModifierList* parse_modifiers() { return parse_modifiers_ex(false, false, false); }

INLINE ModifierList* parse_modifiers_ex(bool allow_decorators, bool permit_const_as_modifier,
                                        bool stop_on_start_of_class_static_block) {
    if (!is_modifier_kind(token) && token != KindAtToken) return nullptr;
    return parse_modifiers_worker(allow_decorators, permit_const_as_modifier, stop_on_start_of_class_static_block);
}

SLOW ModifierList* parse_modifiers_worker(bool allow_decorators, bool permit_const_as_modifier,
                                          bool stop_on_start_of_class_static_block) {
    bool has_leading_modifier{};
    bool has_trailing_decorator{};
    bool has_trailing_modifier{};
    bool has_static_modifier{};
    auto pos = node_pos();
    Temp<Node*, 16> room;
    auto list = room.list();
    while (true) {
        if (allow_decorators && token == KindAtToken && !has_trailing_modifier) {
            auto decorator = parse_decorator();
            list.push(decorator);
            if (has_leading_modifier) has_trailing_decorator = true;
        } else {
            auto modifier =
                try_parse_modifier(has_static_modifier, permit_const_as_modifier, stop_on_start_of_class_static_block);
            if (!modifier) break;
            if (modifier->kind == KindStaticKeyword) has_static_modifier = true;
            list.push(modifier);
            if (has_trailing_decorator) has_trailing_modifier = true;
            else has_leading_modifier = true;
        }
    }
    if (len(list) != 0) return new_modifier_list(new_text_range(pos, node_pos()), node_slice_arena.clone(list));
    return nullptr;
}

Node* parse_decorator() {
    auto pos = node_pos();
    parse_expected(KindAtToken);
    auto expression = do_in_context(NodeFlagsDecoratorContext, true, call<&Parser::parse_decorator_expression>);
    return finish_node(factory.make<Decorator>(expression), pos);
}

Node* parse_decorator_expression() {
    if (in_await_context() && token == KindAwaitKeyword) {
        auto pos = node_pos();
        auto await_expression = parse_identifier_with_diagnostic(Expression_expected, nullptr);
        next_token();
        return parse_call_expression_rest(pos, parse_member_expression_rest(pos, await_expression, true));
    }
    return parse_left_hand_side_expression_or_higher();
}

Node* try_parse_modifier(bool has_seen_static_modifier, bool permit_const_as_modifier,
                         bool stop_on_start_of_class_static_block) {
    auto pos = node_pos();
    auto kind = token;
    if (token == KindConstKeyword && permit_const_as_modifier) {
        if (!look_ahead(call<&Parser::next_token_is_on_same_line_and_can_follow_modifier>)) return nullptr;
        else next_token();
    } else if (stop_on_start_of_class_static_block && token == KindStaticKeyword
               && look_ahead(call<&Parser::next_token_is_open_brace>)) {
        return nullptr;
    } else if (has_seen_static_modifier && token == KindStaticKeyword) {
        return nullptr;
    } else {
        if (!parse_any_contextual_modifier()) return nullptr;
    }
    return finish_node(factory.new_token(kind), pos);
}

bool parse_contextual_modifier(Ast::Kind t) {
    if (token != t) return false;
    auto state = mark();
    if (next_token_can_follow_modifier()) return true;
    rewind(state);
    return false;
}

bool parse_any_contextual_modifier() {
    if (!is_modifier_kind(token)) return false;
    if (auto next = peek_char(); token == KindConstKeyword && StringUtil::is_ascii_letter(next) && next != 'e')
        return false;
    auto state = mark();
    if (next_token_can_follow_modifier()) return true;
    rewind(state);
    return false;
}

bool next_token_can_follow_modifier() {
    switch (token) {
        case KindConstKeyword: return next_token() == KindEnumKeyword;
        case KindExportKeyword:
            next_token();
            if (token == KindDefaultKeyword) return look_ahead(call<&Parser::next_token_can_follow_default_keyword>);
            if (token == KindTypeKeyword) return look_ahead(call<&Parser::next_token_can_follow_export_modifier>);
            return can_follow_export_modifier();
        case KindDefaultKeyword: return next_token_can_follow_default_keyword();
        case KindStaticKeyword: next_token(); return can_follow_modifier();
        case KindGetKeyword: case KindSetKeyword: next_token(); return can_follow_get_or_set_keyword();
        default: return next_token_is_on_same_line_and_can_follow_modifier();
    }
}

bool next_token_can_follow_default_keyword() {
    switch (next_token()) {
        case KindClassKeyword: case KindFunctionKeyword: case KindInterfaceKeyword: case KindAtToken: return true;
        case KindAbstractKeyword: return look_ahead(call<&Parser::next_token_is_class_keyword_on_same_line>);
        case KindAsyncKeyword: return look_ahead(call<&Parser::next_token_is_function_keyword_on_same_line>);
    }
    return false;
}

bool next_token_is_identifier_or_keyword() { return token_is_identifier_or_keyword(next_token()); }

bool next_token_is_identifier_or_keyword_or_greater_than() {
    return token_is_identifier_or_keyword_or_greater_than(next_token());
}

bool next_token_is_identifier_or_keyword_on_same_line() {
    return next_token_is_identifier_or_keyword() && !has_preceding_line_break();
}

bool next_token_is_identifier_or_keyword_or_literal_on_same_line() {
    return (next_token_is_identifier_or_keyword() || token == KindNumericLiteral || token == KindBigIntLiteral
            || token == KindStringLiteral)
        && !has_preceding_line_break();
}

bool next_token_is_class_keyword_on_same_line() {
    return next_token() == KindClassKeyword && !has_preceding_line_break();
}

bool next_token_is_function_keyword_on_same_line() {
    return next_token() == KindFunctionKeyword && !has_preceding_line_break();
}

bool next_token_can_follow_export_modifier() {
    next_token();
    return can_follow_export_modifier();
}

bool can_follow_export_modifier() {
    return token == KindAtToken
        || token != KindAsteriskToken && token != KindAsKeyword && token != KindOpenBraceToken && can_follow_modifier();
}

bool can_follow_modifier() {
    return token == KindOpenBracketToken || token == KindOpenBraceToken || token == KindAsteriskToken
        || token == KindDotDotDotToken || is_literal_property_name();
}

bool can_follow_get_or_set_keyword() { return token == KindOpenBracketToken || is_literal_property_name(); }

bool next_token_is_on_same_line_and_can_follow_modifier() {
    next_token();
    if (has_preceding_line_break()) return false;
    return can_follow_modifier();
}

bool next_token_is_open_brace() { return next_token() == KindOpenBraceToken; }

Node* parse_expression() {
    auto save_context_flags = context_flags;
    context_flags &= ~NodeFlagsDecoratorContext;
    auto pos = node_pos();
    auto expr = parse_assignment_expression_or_higher();
    while (true) {
        auto operator_token = parse_optional_token(KindCommaToken);
        if (!operator_token) break;
        expr = make_binary_expression(expr, operator_token, parse_assignment_expression_or_higher(), pos);
    }
    context_flags = save_context_flags;
    return expr;
}

Node* parse_expression_allow_in() {
    return do_in_context(NodeFlagsDisallowInContext, false, call<&Parser::parse_expression>);
}

INLINE Node* parse_assignment_expression_or_higher() { return parse_assignment_expression_or_higher_worker(true); }

Node* parse_assignment_expression_or_higher_worker(bool allow_return_type_in_arrow_function) {
    auto is_simple = token_uses.of[token] & StartsOperand;
    if (!is_simple) {
        if (is_yield_expression()) return parse_yield_expression();
        auto arrow_expression = try_parse_parenthesized_arrow_function_expression(allow_return_type_in_arrow_function);
        if (arrow_expression) return arrow_expression;
        arrow_expression = try_parse_async_simple_arrow_function_expression(allow_return_type_in_arrow_function);
        if (arrow_expression) return arrow_expression;
    }
    auto pos = node_pos();
    auto jsdoc = jsdoc_scanner_info();
    auto expr = parse_unary_expression_or_higher();
    if (is_simple && token_uses.of[token] & EndsExpression) return expr;
    expr = parse_binary_expression_rest(OperatorPrecedenceLowest, expr, pos);
    if (expr->kind == KindIdentifier && token == KindEqualsGreaterThanToken)
        return parse_simple_arrow_function_expression(pos, expr, allow_return_type_in_arrow_function, jsdoc, nullptr);
    if (is_left_hand_side_expression(expr) && is_assignment_operator(re_scan_greater_than_token())) {
        Node* operator_token = parse_token_node();
        Node* right = parse_assignment_expression_or_higher_worker(allow_return_type_in_arrow_function);
        return make_binary_expression(expr, operator_token, right, pos);
    }
    return parse_conditional_expression_rest(expr, pos, allow_return_type_in_arrow_function);
}

bool is_yield_expression() {
    if (token == KindYieldKeyword) {
        if (in_yield_context()) return true;
        return look_ahead(call<&Parser::next_token_is_identifier_or_keyword_or_literal_on_same_line>);
    }
    return false;
}

Node* parse_yield_expression() {
    auto pos = node_pos();
    next_token();
    Node* result{};
    if (!has_preceding_line_break() && (token == KindAsteriskToken || is_start_of_expression())) {
        Node* asterisk_token = parse_optional_token(KindAsteriskToken);
        Node* operand = parse_assignment_expression_or_higher();
        result = factory.make<YieldExpression>(asterisk_token, operand);
    } else {
        result = factory.make<YieldExpression>(nullptr, nullptr);
    }
    return finish_node(result, pos);
}

Tristate is_parenthesized_arrow_function_expression() {
    if (token == KindOpenParenToken || token == KindLessThanToken || token == KindAsyncKeyword) {
        auto state = mark();
        auto result = next_is_parenthesized_arrow_function_expression();
        rewind(state);
        return result;
    }
    if (token == KindEqualsGreaterThanToken) return TSTrue;
    return TSFalse;
}

Tristate next_is_parenthesized_arrow_function_expression() {
    if (token == KindAsyncKeyword) {
        next_token();
        if (has_preceding_line_break()) return TSFalse;
        if (token != KindOpenParenToken && token != KindLessThanToken) return TSFalse;
    }
    auto first = token;
    auto second = next_token();
    if (first == KindOpenParenToken) {
        if (second == KindCloseParenToken) {
            auto third = next_token();
            if (is_any<KindEqualsGreaterThanToken, KindColonToken, KindOpenBraceToken>(third)) return TSTrue;
            return TSFalse;
        }
        if (second == KindOpenBracketToken || second == KindOpenBraceToken) return TSUnknown;
        if (second == KindDotDotDotToken) return TSTrue;
        if (is_modifier_kind(second) && second != KindAsyncKeyword
            && look_ahead(call<&Parser::next_token_is_identifier>)) {
            if (next_token() == KindAsKeyword) return TSFalse;
            return TSTrue;
        }
        if (!is_identifier() && second != KindThisKeyword) return TSFalse;
        switch (next_token()) {
            case KindColonToken: return TSTrue;
            case KindQuestionToken:
                next_token();
                if (token == KindColonToken || token == KindCommaToken || token == KindEqualsToken
                    || token == KindCloseParenToken) {
                    return TSTrue;
                }
                return TSFalse;
            case KindCommaToken: case KindEqualsToken: case KindCloseParenToken: return TSUnknown;
        }
        return TSFalse;
    }
    Debug::assert(first == KindLessThanToken);
    if (!is_identifier() && token != KindConstKeyword) return TSFalse;
    if (language_variant == LanguageVariantJSX) {
        auto is_arrow_function_in_jsx = look_ahead([&](Parser* p) -> bool {
            p->parse_optional(KindConstKeyword);
            if (auto third = p->next_token(); third == KindExtendsKeyword) {
                auto fourth = p->next_token();
                return !is_any<KindEqualsToken, KindGreaterThanToken, KindSlashToken>(fourth);
            } else if (third == KindCommaToken || third == KindEqualsToken) {
                return true;
            }
            return false;
        });
        if (is_arrow_function_in_jsx) return TSTrue;
        return TSFalse;
    }
    return TSUnknown;
}

Node* try_parse_parenthesized_arrow_function_expression(bool allow_return_type_in_arrow_function) {
    auto tristate = is_parenthesized_arrow_function_expression();
    if (tristate == TSFalse) return nullptr;
    if (tristate == TSTrue) return parse_parenthesized_arrow_function_expression(true, true);
    auto state = mark();
    auto result = parse_possible_parenthesized_arrow_function_expression(allow_return_type_in_arrow_function);
    if (!result) rewind(state);
    return result;
}

Node* parse_parenthesized_arrow_function_expression(bool allow_ambiguity, bool allow_return_type_in_arrow_function) {
    auto pos = node_pos();
    auto jsdoc = jsdoc_scanner_info();
    auto modifiers = parse_only_modifier(KindAsyncKeyword);
    auto is_async = modifier_list_has_async(modifiers);
    auto signature_flags = is_async ? ParseFlagsAwait : ParseFlagsNone;
    auto type_parameters = parse_type_parameters();
    NodeList* parameters{};
    if (parse_expected(KindOpenParenToken)) {
        parameters = parse_parameters_worker(signature_flags, allow_ambiguity);
        if (!parameters || !parse_expected(KindCloseParenToken) && !allow_ambiguity) return nullptr;
    } else {
        if (!allow_ambiguity) return nullptr;
        parameters = create_missing_list();
    }
    auto has_return_colon = token == KindColonToken;
    auto return_type = parse_return_type(KindColonToken, false);
    if (return_type && !allow_ambiguity && type_has_arrow_function_blocking_parse_error(return_type)) return nullptr;
    if (!allow_ambiguity && token != KindEqualsGreaterThanToken && token != KindOpenBraceToken) return nullptr;
    auto last_token = token;
    auto equals_greater_than_token = parse_expected_token(KindEqualsGreaterThanToken);
    Node* body{};
    if (last_token == KindEqualsGreaterThanToken || last_token == KindOpenBraceToken)
        body = parse_arrow_function_expression_body(is_async, allow_return_type_in_arrow_function);
    else body = parse_identifier();
    if (!allow_return_type_in_arrow_function && has_return_colon) {
        if (token != KindColonToken) return nullptr;
    }
    return check_js_syntax(finish_node(factory.make<ArrowFunction>(modifiers, type_parameters, parameters, return_type,
                                                                   nullptr, equals_greater_than_token, body),
                                       pos, jsdoc));
}

Node* parse_arrow_function_expression_body(bool is_async, bool allow_return_type_in_arrow_function) {
    if (token == KindOpenBraceToken) return parse_function_block(is_async ? ParseFlagsAwait : ParseFlagsNone, nullptr);
    if (token != KindSemicolonToken && token != KindFunctionKeyword && token != KindClassKeyword
        && is_start_of_statement() && !is_start_of_expression_statement()) {
        return parse_function_block(ParseFlagsIgnoreMissingOpenBrace | (is_async ? ParseFlagsAwait : ParseFlagsNone),
                                    nullptr);
    }
    auto save_context_flags = context_flags;
    set_context_flags(NodeFlagsAwaitContext, is_async);
    set_context_flags(NodeFlagsYieldContext, false);
    auto node = parse_assignment_expression_or_higher_worker(allow_return_type_in_arrow_function);
    context_flags = save_context_flags;
    return node;
}

bool is_start_of_expression_statement() {
    return token != KindOpenBraceToken && token != KindFunctionKeyword && token != KindClassKeyword
        && token != KindAtToken && is_start_of_expression();
}

Node* parse_possible_parenthesized_arrow_function_expression(bool allow_return_type_in_arrow_function) {
    auto token_pos = scanner->token_start();
    if (not_parenthesized_arrow.has(token_pos)) return nullptr;
    auto result = parse_parenthesized_arrow_function_expression(false, allow_return_type_in_arrow_function);
    if (!result) not_parenthesized_arrow.add(token_pos);
    return result;
}

Node* try_parse_async_simple_arrow_function_expression(bool allow_return_type_in_arrow_function) {
    if (token == KindAsyncKeyword && look_ahead(call<&Parser::next_is_un_parenthesized_async_arrow_function>)) {
        auto pos = node_pos();
        auto jsdoc = jsdoc_scanner_info();
        auto async_modifier = parse_only_modifier(KindAsyncKeyword);
        auto expr = parse_binary_expression_or_higher(OperatorPrecedenceLowest);
        return parse_simple_arrow_function_expression(pos, expr, allow_return_type_in_arrow_function, jsdoc,
                                                      async_modifier);
    }
    return nullptr;
}

bool next_is_un_parenthesized_async_arrow_function() {
    next_token();
    if (has_preceding_line_break() || !is_identifier()) return false;
    next_token_without_check();
    return !has_preceding_line_break() && token == KindEqualsGreaterThanToken;
}

Node* parse_simple_arrow_function_expression(int pos, Node* identifier, bool allow_return_type_in_arrow_function,
                                             JsdocScannerInfo jsdoc, ModifierList* async_modifier) {
    Debug::assert(token == KindEqualsGreaterThanToken);
    auto parameter = finish_node(
        factory.make<ParameterDeclaration>(nullptr, nullptr, identifier, nullptr, nullptr, nullptr), identifier->pos());
    auto parameters = new_node_list(parameter->loc, slice_of<Node*>(parameter));
    auto equals_greater_than_token = parse_expected_token(KindEqualsGreaterThanToken);
    auto body = parse_arrow_function_expression_body(async_modifier != nullptr, allow_return_type_in_arrow_function);
    return finish_node(factory.make<ArrowFunction>(async_modifier, nullptr, parameters, nullptr, nullptr,
                                                   equals_greater_than_token, body),
                       pos, jsdoc);
}

Node* parse_conditional_expression_rest(Node* left_operand, int pos, bool allow_return_type_in_arrow_function) {
    auto question_token = parse_optional_token(KindQuestionToken);
    if (!question_token) return left_operand;
    auto save_context_flags = context_flags;
    set_context_flags(NodeFlagsDisallowInContext, false);
    auto true_expression = parse_assignment_expression_or_higher_worker(false);
    context_flags = save_context_flags;
    auto colon_token = parse_expected_token(KindColonToken);
    Node* false_expression{};
    if (node_is_present(colon_token))
        false_expression = parse_assignment_expression_or_higher_worker(allow_return_type_in_arrow_function);
    else false_expression = create_missing_identifier();
    return finish_node(factory.make<ConditionalExpression>(left_operand, question_token, true_expression, colon_token,
                                                           false_expression),
                       pos);
}

Node* parse_binary_expression_or_higher(OperatorPrecedence precedence) {
    auto pos = node_pos();
    return parse_binary_expression_rest(precedence, parse_unary_expression_or_higher(), pos);
}

Node* parse_binary_expression_rest(OperatorPrecedence precedence, Node* left_operand, int pos) {
    auto last_operand = left_operand;
    while (true) {
        auto operator_ = re_scan_greater_than_token();
        auto new_precedence = get_binary_operator_precedence(operator_);
        if (!should_consume_binary_operator(operator_, new_precedence, precedence)) break;
        if (has_preceding_line_break() && (scanner->has_unicode_escape() || scanner->has_extended_unicode_escape())
            && node_is_present(left_operand))
            break;
        if (operator_ == KindInKeyword && in_disallow_in_context()) break;
        if (operator_ == KindAsKeyword || operator_ == KindSatisfiesKeyword) {
            if (has_preceding_line_break()) break;
            next_token();
            OperatorPrecedence last_precedence = OperatorPrecedenceHighest;
            Ast::Kind unary_operator = KindUnknown;
            switch (last_operand->kind) {
                case KindBinaryExpression:
                    last_precedence =
                        get_binary_operator_precedence(last_operand->as_binary_expression()->operator_token->kind);
                    break;
                case KindPrefixUnaryExpression:
                    if (auto op = last_operand->as_prefix_unary_expression()->operator_;
                        op != KindPlusPlusToken && op != KindMinusMinusToken)
                        unary_operator = op;
                    break;
                case KindDeleteExpression: unary_operator = KindDeleteKeyword; break;
                case KindTypeOfExpression: unary_operator = KindTypeOfKeyword; break;
                case KindVoidExpression: unary_operator = KindVoidKeyword; break;
                case KindAwaitExpression: unary_operator = KindAwaitKeyword; break;
                case KindTypeAssertionExpression: unary_operator = KindLessThanToken; break;
            }
            if (operator_ == KindSatisfiesKeyword) left_operand = make_satisfies_expression(left_operand, parse_type());
            else left_operand = make_as_expression(left_operand, parse_type());
            auto next_operator = re_scan_greater_than_token();
            auto next_precedence = get_binary_operator_precedence(next_operator);
            if (next_operator == KindAsteriskAsteriskToken && unary_operator != KindUnknown)
                report_invalid_exponentiation_left_operand(last_operand, unary_operator);
            if (should_consume_binary_operator(next_operator, next_precedence, last_precedence)) break;
        } else {
            Node* operator_token = parse_token_node();
            Node* right = parse_binary_expression_or_higher(new_precedence);
            left_operand = make_binary_expression(left_operand, operator_token, right, pos);
            last_operand = left_operand;
        }
    }
    return left_operand;
}

Node* make_satisfies_expression(Node* expression, Node* type_node) {
    return check_js_syntax(finish_node(factory.make<SatisfiesExpression>(expression, type_node), expression->pos()));
}

Node* make_as_expression(Node* left, Node* right) {
    return check_js_syntax(finish_node(factory.make<AsExpression>(left, right), left->pos()));
}

Node* make_binary_expression(Node* left, Node* operator_token, Node* right, int pos) {
    return check_commonjs_module_indicator(
        finish_node(factory.make<BinaryExpression>(nullptr, left, nullptr, operator_token, right), pos));
}

Node* parse_unary_expression_or_higher() {
    if (auto is_simple = token_uses.of[token] & StartsOperand; is_simple || is_update_expression()) {
        auto pos = node_pos();
        Node* update_expression{};
        if (is_simple) {
            update_expression = token == KindIdentifier ? parse_present_identifier() : parse_primary_expression();
            if (token_uses.of[token] & EndsExpression) return update_expression;
            update_expression = parse_postfix_expression_rest(pos, parse_call_expression_rest(pos, update_expression));
        } else {
            update_expression = parse_update_expression();
        }
        if (token == KindAsteriskAsteriskToken)
            return parse_binary_expression_rest(get_binary_operator_precedence(token), update_expression, pos);
        return update_expression;
    }
    auto unary_operator = token;
    auto simple_unary_expression = parse_simple_unary_expression();
    if (token == KindAsteriskAsteriskToken)
        report_invalid_exponentiation_left_operand(simple_unary_expression, unary_operator);
    return simple_unary_expression;
}

void report_invalid_exponentiation_left_operand(Node* expression, Ast::Kind unary_operator) {
    auto pos = Scanner::skip_trivia(source_text, expression->pos());
    auto end = expression->end();
    if (expression->kind == KindTypeAssertionExpression) {
        parse_error_at(
            pos, end,
            A_type_assertion_expression_is_not_allowed_in_the_left_hand_side_of_an_exponentiation_expression_Consider_enclosing_the_expression_in_parentheses,
            nullptr);
    } else {
        parse_error_at(
            pos, end,
            An_unary_expression_with_the_0_operator_is_not_allowed_in_the_left_hand_side_of_an_exponentiation_expression_Consider_enclosing_the_expression_in_parentheses,
            Args(Scanner::token_to_string(unary_operator)));
    }
}

bool is_update_expression() {
    switch (token) {
        case KindPlusToken: case KindMinusToken: case KindTildeToken: case KindExclamationToken: case KindDeleteKeyword:
        case KindTypeOfKeyword: case KindVoidKeyword: case KindAwaitKeyword: return false;
        case KindLessThanToken: return language_variant == LanguageVariantJSX;
    }
    return true;
}

Node* parse_update_expression() {
    auto pos = node_pos();
    if (token == KindPlusPlusToken || token == KindMinusMinusToken) {
        auto operator_ = token;
        next_token();
        return finish_node(factory.make<PrefixUnaryExpression>(operator_, parse_left_hand_side_expression_or_higher()),
                           pos);
    } else if (language_variant == LanguageVariantJSX && token == KindLessThanToken
               && look_ahead(call<&Parser::next_token_is_identifier_or_keyword_or_greater_than>)) {
        return parse_jsx_element_or_self_closing_element_or_fragment(true, -1, nullptr, false);
    }
    return parse_postfix_expression_rest(pos, parse_left_hand_side_expression_or_higher());
}

INLINE Node* parse_postfix_expression_rest(int pos, Node* expression) {
    if ((token == KindPlusPlusToken || token == KindMinusMinusToken) && !has_preceding_line_break()) {
        auto operator_ = token;
        next_token();
        return finish_node(factory.make<PostfixUnaryExpression>(expression, operator_), pos);
    }
    return expression;
}

Node* parse_jsx_element_or_self_closing_element_or_fragment(bool in_expression_context, int top_invalid_node_position,
                                                            Node* opening_tag, bool must_be_unary) {
    auto pos = node_pos();
    auto opening = parse_jsx_opening_or_self_closing_element_or_opening_fragment(in_expression_context);
    Node* result{};
    switch (opening->kind) {
        case KindJsxOpeningElement: {
            auto children = parse_jsx_children(opening);
            Node* closing_element{};
            auto last_child = last_or_nil<Node*>(children->nodes);
            if (last_child && last_child->kind == KindJsxElement
                && !tag_names_are_equivalent(last_child->as_jsx_element()->opening_element->tag_name(),
                                             last_child->as_jsx_element()->closing_element->tag_name())
                && tag_names_are_equivalent(opening->tag_name(),
                                            last_child->as_jsx_element()->closing_element->tag_name())) {
                auto end = last_child->children()->end();
                auto missing_identifier = finish_node_with_end(new_identifier(""), end, end);
                auto new_closing_element =
                    finish_node_with_end(factory.make<JsxClosingElement>(missing_identifier), end, end);
                auto new_last =
                    finish_node_with_end(factory.make<JsxElement>(last_child->as_jsx_element()->opening_element,
                                                                  last_child->children(), new_closing_element),
                                         last_child->as_jsx_element()->opening_element->pos(), end);
                children = new_node_list(new_text_range(children->pos(), new_last->end()),
                                         append(children->nodes.sub(0, len(children->nodes) - 1), new_last));
                closing_element = last_child->as_jsx_element()->closing_element;
            } else {
                closing_element = parse_jsx_closing_element(opening, in_expression_context);
                if (!tag_names_are_equivalent(opening->tag_name(), closing_element->tag_name())) {
                    if (opening_tag && is_jsx_opening_element(opening_tag)
                        && tag_names_are_equivalent(closing_element->tag_name(), opening_tag->tag_name())) {
                        parse_error_at_range(
                            opening->tag_name()->loc, JSX_element_0_has_no_corresponding_closing_tag,
                            Args(Scanner::get_text_of_node_from_source_text(source_text, opening->tag_name(), false)));
                    } else {
                        parse_error_at_range(
                            closing_element->tag_name()->loc, Expected_corresponding_JSX_closing_tag_for_0,
                            Args(Scanner::get_text_of_node_from_source_text(source_text, opening->tag_name(), false)));
                    }
                }
            }
            result = finish_node(factory.make<JsxElement>(opening, children, closing_element), pos);
            break;
        }
        case KindJsxOpeningFragment: {
            NodeList* jsx_children = parse_jsx_children(opening);
            Node* closing_fragment = parse_jsx_closing_fragment(in_expression_context);
            result = finish_node(factory.make<JsxFragment>(opening, jsx_children, closing_fragment), pos);
            break;
        }
        case KindJsxSelfClosingElement: result = opening; break;
        default: panic(Str("Unhandled case in parseJsxElementOrSelfClosingElementOrFragment"));
    }
    if (!must_be_unary && in_expression_context && token == KindLessThanToken) {
        auto top_bad_pos = top_invalid_node_position;
        if (top_bad_pos < 0) top_bad_pos = result->pos();
        auto invalid_element = parse_jsx_element_or_self_closing_element_or_fragment(true, top_bad_pos, nullptr, false);
        auto operator_token = factory.new_token(KindCommaToken);
        operator_token->loc = new_text_range(invalid_element->pos(), invalid_element->pos());
        parse_error_at(Scanner::skip_trivia(source_text, top_bad_pos), invalid_element->end(),
                       JSX_expressions_must_have_one_parent_element, nullptr);
        result =
            finish_node(factory.make<BinaryExpression>(nullptr, result, nullptr, operator_token, invalid_element), pos);
    }
    return result;
}

NodeList* parse_jsx_children(Node* opening_tag) {
    auto pos = node_pos();
    auto save_parsing_contexts = parsing_contexts;
    parsing_contexts |= 16384;
    Slice<Node*> list{};
    while (true) {
        auto current_token = scanner->re_scan_jsx_token(true);
        auto child = parse_jsx_child(opening_tag, current_token);
        if (!child) break;
        list.push(child);
        if (is_jsx_opening_element(opening_tag) && child->kind == KindJsxElement
            && !tag_names_are_equivalent(child->as_jsx_element()->opening_element->tag_name(),
                                         child->as_jsx_element()->closing_element->tag_name())
            && tag_names_are_equivalent(opening_tag->tag_name(),
                                        child->as_jsx_element()->closing_element->tag_name())) {
            break;
        }
    }
    parsing_contexts = save_parsing_contexts;
    return new_node_list(new_text_range(pos, node_pos()), list);
}

Node* parse_jsx_child(Node* opening_tag, Ast::Kind token) {
    switch (token) {
        case KindEndOfFile: {
            if (is_jsx_opening_fragment(opening_tag)) {
                parse_error_at_range(opening_tag->loc, JSX_fragment_has_no_corresponding_closing_tag, nullptr);
            } else {
                auto tag = opening_tag->tag_name();
                auto start = min<int>(Scanner::skip_trivia(source_text, tag->pos()), tag->end());
                parse_error_at(
                    start, tag->end(), JSX_element_0_has_no_corresponding_closing_tag,
                    Args(Scanner::get_text_of_node_from_source_text(source_text, opening_tag->tag_name(), false)));
            }
            return nullptr;
        }
        case KindLessThanSlashToken: case KindConflictMarkerTrivia: return nullptr;
        case KindJsxText: case KindJsxTextAllWhiteSpaces: return parse_jsx_text();
        case KindOpenBraceToken: return parse_jsx_expression(false);
        case KindLessThanToken:
            return parse_jsx_element_or_self_closing_element_or_fragment(false, -1, opening_tag, false);
    }
    panic(Str("Unhandled case in parseJsxChild"));
}

Node* parse_jsx_text() {
    auto pos = node_pos();
    auto result = factory.make<JsxText>(scanner->token_value(), token == KindJsxTextAllWhiteSpaces);
    scan_jsx_text();
    return finish_node(result, pos);
}

Node* parse_jsx_expression(bool in_expression_context) {
    auto pos = node_pos();
    if (!parse_expected(KindOpenBraceToken)) return nullptr;
    Node* dot_dot_dot_token{};
    Node* expression{};
    if (token != KindCloseBraceToken) {
        if (!in_expression_context) dot_dot_dot_token = parse_optional_token(KindDotDotDotToken);
        expression = parse_expression();
    }
    if (in_expression_context) parse_expected(KindCloseBraceToken);
    else if (parse_expected_without_advancing(KindCloseBraceToken)) scan_jsx_text();
    return finish_node(factory.make<JsxExpression>(dot_dot_dot_token, expression), pos);
}

Ast::Kind scan_jsx_text() {
    token = scanner->scan_jsx_token();
    return token;
}

Ast::Kind scan_jsx_identifier() {
    token = scanner->scan_jsx_identifier();
    return token;
}

Ast::Kind scan_jsx_attribute_value() {
    token = scanner->scan_jsx_attribute_value();
    return token;
}

Node* parse_jsx_closing_element(Node* open, bool in_expression_context) {
    auto pos = node_pos();
    parse_expected(KindLessThanSlashToken);
    auto tag_name = parse_jsx_element_name();
    if (parse_expected_with_diagnostic(KindGreaterThanToken, nullptr, false)) {
        if (in_expression_context || !tag_names_are_equivalent(open->tag_name(), tag_name)) next_token();
        else scan_jsx_text();
    }
    return finish_node(factory.make<JsxClosingElement>(tag_name), pos);
}

Node* parse_jsx_opening_or_self_closing_element_or_opening_fragment(bool in_expression_context) {
    auto pos = node_pos();
    parse_expected(KindLessThanToken);
    if (token == KindGreaterThanToken) {
        scan_jsx_text();
        return finish_node(factory.make<JsxOpeningFragment>(), pos);
    }
    auto tag_name = parse_jsx_element_name();
    NodeList* type_arguments = !(context_flags & NodeFlagsJavaScriptFile) ? parse_type_arguments() : nullptr;
    auto attributes = parse_jsx_attributes();
    Node* result{};
    if (token == KindGreaterThanToken) {
        scan_jsx_text();
        result = factory.make<JsxOpeningElement>(tag_name, type_arguments, attributes);
    } else {
        parse_expected(KindSlashToken);
        if (parse_expected_without_advancing(KindGreaterThanToken)) {
            if (in_expression_context) next_token();
            else scan_jsx_text();
        }
        result = factory.make<JsxSelfClosingElement>(tag_name, type_arguments, attributes);
    }
    return finish_node(result, pos);
}

Node* parse_jsx_element_name() {
    auto pos = node_pos();
    auto initial_expression = parse_jsx_name(true);
    if (is_jsx_namespaced_name(initial_expression)) return initial_expression;
    auto expression = initial_expression;
    while (parse_optional(KindDotToken))
        expression = finish_node(
            factory.make<PropertyAccessExpression>(expression, nullptr, parse_right_side_of_dot(true, false, false)),
            pos);
    return expression;
}

Node* parse_jsx_name(bool is_tag) {
    auto pos = node_pos();
    scan_jsx_identifier();
    auto is_this = is_tag && token == KindThisKeyword;
    auto name = parse_jsx_identifier_name();
    if (parse_optional(KindColonToken)) {
        scan_jsx_identifier();
        return finish_node(factory.make<JsxNamespacedName>(name, parse_jsx_identifier_name()), pos);
    }
    return is_this ? finish_node(factory.new_token(KindThisKeyword), pos) : name;
}

Node* parse_jsx_identifier_name() {
    if (token == KindPrivateIdentifier) {
        parse_error_at_current_token(Identifier_expected, nullptr);
        next_token();
        return create_missing_identifier();
    }
    return parse_identifier_name_error_on_unicode_escape_sequence();
}

Node* parse_jsx_attributes() {
    auto pos = node_pos();
    return finish_node(factory.make<JsxAttributes>(parse_list(PCJsxAttributes, call<&Parser::parse_jsx_attribute>)),
                       pos);
}

Node* parse_jsx_attribute() {
    if (token == KindOpenBraceToken) return parse_jsx_spread_attribute();
    auto pos = node_pos();
    Node* name = parse_jsx_name(false);
    Node* value = parse_jsx_attribute_value();
    return finish_node(factory.make<JsxAttribute>(name, value), pos);
}

Node* parse_jsx_spread_attribute() {
    auto pos = node_pos();
    parse_expected(KindOpenBraceToken);
    parse_expected(KindDotDotDotToken);
    auto expression = parse_expression();
    parse_expected(KindCloseBraceToken);
    return finish_node(factory.make<JsxSpreadAttribute>(expression), pos);
}

Node* parse_jsx_attribute_value() {
    if (token == KindEqualsToken) {
        if (scan_jsx_attribute_value() == KindStringLiteral) return parse_literal_expression();
        if (token == KindOpenBraceToken) return parse_jsx_expression(true);
        if (token == KindLessThanToken)
            return parse_jsx_element_or_self_closing_element_or_fragment(true, -1, nullptr, true);
        parse_error_at_current_token(X_or_JSX_element_expected, nullptr);
    }
    return nullptr;
}

Node* parse_jsx_closing_fragment(bool in_expression_context) {
    auto pos = node_pos();
    parse_expected(KindLessThanSlashToken);
    if (parse_expected_with_diagnostic(KindGreaterThanToken, Expected_corresponding_closing_tag_for_JSX_fragment,
                                       false)) {
        if (in_expression_context) next_token();
        else scan_jsx_text();
    }
    return finish_node(factory.make<JsxClosingFragment>(), pos);
}

Node* parse_simple_unary_expression() {
    switch (token) {
        case KindPlusToken: case KindMinusToken: case KindTildeToken:
        case KindExclamationToken: return parse_prefix_unary_expression();
        case KindDeleteKeyword: return parse_unary_keyword_expression<DeleteExpression>();
        case KindTypeOfKeyword: return parse_unary_keyword_expression<TypeOfExpression>();
        case KindVoidKeyword: return parse_unary_keyword_expression<VoidExpression>();
        case KindLessThanToken:
            if (language_variant == LanguageVariantJSX)
                return parse_jsx_element_or_self_closing_element_or_fragment(true, -1, nullptr, true);
            return parse_type_assertion();
        case KindAwaitKeyword:
            if (is_await_expression()) return parse_unary_keyword_expression<AwaitExpression>();
            [[fallthrough]];
        default: return parse_update_expression();
    }
}

Node* parse_prefix_unary_expression() {
    auto pos = node_pos();
    auto operator_ = token;
    next_token();
    return finish_node(factory.make<PrefixUnaryExpression>(operator_, parse_simple_unary_expression()), pos);
}

template <class T> Node* parse_unary_keyword_expression() {
    auto pos = node_pos();
    next_token();
    return finish_node(factory.make<T>(parse_simple_unary_expression()), pos);
}

bool is_await_expression() {
    if (token == KindAwaitKeyword) {
        if (in_await_context()) return true;
        return look_ahead(call<&Parser::next_token_is_identifier_or_keyword_or_literal_on_same_line>);
    }
    return false;
}

Node* parse_type_assertion() {
    Debug::assert(language_variant != LanguageVariantJSX);
    auto pos = node_pos();
    parse_expected(KindLessThanToken);
    auto type_node = parse_type();
    parse_expected(KindGreaterThanToken);
    return finish_node(factory.make<TypeAssertion>(type_node, parse_simple_unary_expression()), pos);
}

Node* parse_left_hand_side_expression_or_higher() {
    auto pos = node_pos();
    Node* expression{};
    if (token == KindImportKeyword) {
        if (look_ahead(call<&Parser::next_token_is_open_paren_or_less_than>)) {
            source_flags |= NodeFlagsPossiblyContainsDynamicImport;
            expression = parse_token_node();
        } else if (look_ahead(call<&Parser::next_token_is_dot>)) {
            next_token();
            next_token();
            expression =
                finish_node(factory.make<MetaProperty>(KindImportKeyword, parse_import_meta_property_name()), pos);
            if (is_import_phase_meta_property(expression)) {
                if (token == KindOpenParenToken || token == KindLessThanToken)
                    source_flags |= NodeFlagsPossiblyContainsDynamicImport;
            } else {
                source_flags |= NodeFlagsPossiblyContainsImportMeta;
            }
        } else {
            expression = parse_member_expression_or_higher();
        }
    } else if (token == KindSuperKeyword) {
        expression = parse_super_expression();
    } else {
        expression = parse_member_expression_or_higher();
    }
    return parse_call_expression_rest(pos, expression);
}

bool next_token_is_dot() { return next_token() == KindDotToken; }

Node* parse_import_meta_property_name() {
    switch (token) {
        case KindDeferKeyword: case KindSourceKeyword:
            if (current_import_phase_modifier() == KindUnknown)
                parse_error_at_current_token(Keywords_cannot_contain_escape_characters, nullptr);
            break;
    }
    return parse_identifier_name();
}

Node* parse_super_expression() {
    auto pos = node_pos();
    auto expression = parse_token_node();
    if (token == KindLessThanToken) {
        auto start_pos = node_pos();
        if (auto type_arguments = try_parse_type_arguments_in_expression()) {
            if (is_template_start_of_tagged_template()) {
                parse_error_at_current_token(X_super_must_be_followed_by_an_argument_list_or_member_access, nullptr);
                auto name = create_missing_identifier_at(start_pos);
                auto access = finish_node_with_end(factory.make<PropertyAccessExpression>(expression, nullptr, name),
                                                   pos, start_pos);
                return parse_tagged_template_rest(pos, access, nullptr, type_arguments);
            }
            parse_error_at(start_pos, node_pos(), X_super_may_not_use_type_arguments, nullptr);
            expression = finish_node(factory.make<ExpressionWithTypeArguments>(expression, type_arguments), pos);
        }
    }
    if (token == KindOpenParenToken || token == KindDotToken || token == KindOpenBracketToken) return expression;
    parse_error_at_current_token(X_super_must_be_followed_by_an_argument_list_or_member_access, nullptr);
    return finish_node(
        factory.make<PropertyAccessExpression>(expression, nullptr, parse_right_side_of_dot(true, true, true)), pos);
}

bool is_template_start_of_tagged_template() {
    return token == KindNoSubstitutionTemplateLiteral || token == KindTemplateHead;
}

NodeList* try_parse_type_arguments_in_expression() {
    if ((context_flags & NodeFlagsJavaScriptFile) || token != KindLessThanToken && token != KindLessThanLessThanToken)
        return nullptr;
    auto state = mark();
    if (re_scan_less_than_token() == KindLessThanToken) {
        next_token();
        auto type_arguments = parse_delimited_list(PCTypeArguments, call<&Parser::parse_type>);
        if (re_scan_greater_than_token() == KindGreaterThanToken) {
            next_token();
            if (can_follow_type_arguments_in_expression()) return type_arguments;
        }
    }
    rewind(state);
    return nullptr;
}

bool can_follow_type_arguments_in_expression() {
    switch (token) {
        case KindOpenParenToken: case KindNoSubstitutionTemplateLiteral: case KindTemplateHead: return true;
        case KindLessThanToken: case KindGreaterThanToken: case KindPlusToken: case KindMinusToken: return false;
    }
    return has_preceding_line_break() || is_binary_operator() || !is_start_of_expression();
}

Node* parse_member_expression_or_higher() {
    auto pos = node_pos();
    return parse_member_expression_rest(pos, parse_primary_expression(), true);
}

INLINE Node* parse_member_expression_rest(int pos, Node* expression, bool allow_optional_chain) {
    constexpr auto goes_on = [] {
        u64 r = 0;
        for (auto k : {KindQuestionDotToken, KindDotToken, KindOpenBracketToken, KindNoSubstitutionTemplateLiteral,
                       KindTemplateHead, KindExclamationToken, KindLessThanToken, KindLessThanLessThanToken})
            r |= u64(1) << k;
        return r;
    }();
    return token < 64 && goes_on >> token & 1
        ? parse_member_expression_rest_worker(pos, expression, allow_optional_chain)
        : expression;
}

SLOW Node* parse_member_expression_rest_worker(int pos, Node* expression, bool allow_optional_chain) {
    while (true) {
        Node* question_dot_token{};
        bool is_property_access = false;
        if (allow_optional_chain && is_start_of_optional_property_or_element_access_chain()) {
            question_dot_token = parse_expected_token(KindQuestionDotToken);
            is_property_access = token_is_identifier_or_keyword(token);
        } else {
            is_property_access = parse_optional(KindDotToken);
        }
        if (is_property_access) {
            expression = parse_property_access_expression_rest(pos, expression, question_dot_token);
            continue;
        }
        if ((question_dot_token || !in_decorator_context()) && parse_optional(KindOpenBracketToken)) {
            expression = parse_element_access_expression_rest(pos, expression, question_dot_token);
            continue;
        }
        if (is_template_start_of_tagged_template()) {
            if (!question_dot_token && is_expression_with_type_arguments(expression)) {
                auto original = expression->as_expression_with_type_arguments();
                expression =
                    parse_tagged_template_rest(pos, original->expression, question_dot_token, original->type_arguments);
            } else {
                expression = parse_tagged_template_rest(pos, expression, question_dot_token, nullptr);
            }
            continue;
        }
        if (!question_dot_token) {
            if (token == KindExclamationToken && !has_preceding_line_break()) {
                next_token();
                expression = check_js_syntax(finish_node(factory.make<NonNullExpression>(expression), pos));
                continue;
            }
            if (auto type_arguments = try_parse_type_arguments_in_expression()) {
                expression = finish_node(factory.make<ExpressionWithTypeArguments>(expression, type_arguments), pos);
                continue;
            }
        }
        return expression;
    }
}

bool is_start_of_optional_property_or_element_access_chain() {
    return token == KindQuestionDotToken
        && look_ahead(call<&Parser::next_token_is_identifier_or_keyword_or_open_bracket_or_template>);
}

bool next_token_is_identifier_or_keyword_or_open_bracket_or_template() {
    next_token();
    return token_is_identifier_or_keyword(token) || token == KindOpenBracketToken
        || is_template_start_of_tagged_template();
}

Node* parse_property_access_expression_rest(int pos, Node* expression, Node* question_dot_token) {
    auto name = parse_right_side_of_dot(true, true, true);
    auto is_optional_chain = question_dot_token || try_reparse_optional_chain(expression);
    auto property_access = factory.make_chain<PropertyAccessExpression>(
        is_optional_chain ? NodeFlagsOptionalChain : NodeFlagsNone, expression, question_dot_token, name);
    if (is_optional_chain && is_private_identifier(name))
        parse_error_at_range(skip_range_trivia(name->loc), An_optional_chain_cannot_contain_private_identifiers,
                             nullptr);
    if (is_expression_with_type_arguments(expression)) {
        if (auto type_arguments = expression->type_argument_list()) {
            auto loc =
                new_text_range(type_arguments->pos() - 1, Scanner::skip_trivia(source_text, type_arguments->end()) + 1);
            parse_error_at_range(loc, An_instantiation_expression_cannot_be_followed_by_a_property_access, nullptr);
        }
    }
    return finish_node(property_access, pos);
}

bool try_reparse_optional_chain(Node* node) {
    if (node->flags & NodeFlagsOptionalChain) return true;
    if (is_non_null_expression(node)) {
        auto expr = node->expression();
        while (is_non_null_expression(expr) && !(expr->flags & NodeFlagsOptionalChain)) expr = expr->expression();
        if (expr->flags & NodeFlagsOptionalChain) {
            while (is_non_null_expression(node)) {
                node->flags |= NodeFlagsOptionalChain;
                node = node->expression();
            }
            return true;
        }
    }
    return false;
}

Node* parse_element_access_expression_rest(int pos, Node* expression, Node* question_dot_token) {
    auto argument_expression = create_missing_identifier();
    if (token == KindCloseBracketToken)
        parse_error_at(node_pos(), node_pos(), An_element_access_expression_should_take_an_argument, nullptr);
    else argument_expression = parse_expression_allow_in();
    parse_expected(KindCloseBracketToken);
    auto is_optional_chain = question_dot_token || try_reparse_optional_chain(expression);
    return finish_node(
        factory.make_chain<ElementAccessExpression>(is_optional_chain ? NodeFlagsOptionalChain : NodeFlagsNone,
                                                    expression, question_dot_token, argument_expression),
        pos);
}

INLINE Node* parse_call_expression_rest(int pos, Node* expression) {
    expression = parse_member_expression_rest(pos, expression, true);
    return token == KindOpenParenToken || token == KindQuestionDotToken
        ? parse_call_expression_rest_worker(pos, expression)
        : expression;
}

SLOW Node* parse_call_expression_rest_worker(int pos, Node* expression) {
    for (;; expression = parse_member_expression_rest(pos, expression, true)) {
        NodeList* type_arguments{};
        auto question_dot_token = parse_optional_token(KindQuestionDotToken);
        if (question_dot_token) {
            type_arguments = try_parse_type_arguments_in_expression();
            if (is_template_start_of_tagged_template()) {
                expression = parse_tagged_template_rest(pos, expression, question_dot_token, type_arguments);
                continue;
            }
        }
        if (type_arguments || token == KindOpenParenToken) {
            if (!question_dot_token && expression->kind == KindExpressionWithTypeArguments) {
                type_arguments = expression->type_argument_list();
                expression = expression->as_expression_with_type_arguments()->expression;
            }
            auto argument_list = parse_argument_list();
            auto is_optional_chain = question_dot_token || try_reparse_optional_chain(expression);
            expression = check_commonjs_module_indicator(check_js_syntax(finish_node(
                factory.make_chain<CallExpression>(is_optional_chain ? NodeFlagsOptionalChain : NodeFlagsNone,
                                                   expression, question_dot_token, type_arguments, argument_list),
                pos)));
            continue;
        }
        if (question_dot_token) {
            parse_error_at_current_token(Identifier_expected, nullptr);
            auto name = create_missing_identifier();
            expression = finish_node(factory.make_chain<PropertyAccessExpression>(NodeFlagsOptionalChain, expression,
                                                                                  question_dot_token, name),
                                     pos);
        }
        break;
    }
    return expression;
}

NodeList* parse_argument_list() {
    parse_expected(KindOpenParenToken);
    auto result = parse_delimited_list(PCArgumentExpressions, call<&Parser::parse_argument_expression>);
    parse_expected(KindCloseParenToken);
    return result;
}

Node* parse_argument_expression() {
    return do_in_context(NodeFlagsDisallowInContext | NodeFlagsDecoratorContext, false,
                         call<&Parser::parse_argument_or_array_literal_element>);
}

Node* parse_argument_or_array_literal_element() {
    switch (token) {
        case KindDotDotDotToken: return parse_spread_element();
        case KindCommaToken: return finish_node(factory.make<OmittedExpression>(), node_pos());
    }
    return parse_assignment_expression_or_higher();
}

Node* parse_spread_element() {
    auto pos = node_pos();
    parse_expected(KindDotDotDotToken);
    return finish_node(factory.make<SpreadElement>(parse_assignment_expression_or_higher()), pos);
}

Node* parse_tagged_template_rest(int pos, Node* tag, Node* question_dot_token, NodeList* type_arguments) {
    Node* template_{};
    if (token == KindNoSubstitutionTemplateLiteral) {
        re_scan_template_token(true);
        template_ = parse_literal_expression();
    } else {
        template_ = parse_template_expression(true);
    }
    auto is_optional_chain = question_dot_token || (tag->flags & NodeFlagsOptionalChain);
    return check_js_syntax(finish_node(
        factory.make_chain<TaggedTemplateExpression>(is_optional_chain ? NodeFlagsOptionalChain : NodeFlagsNone, tag,
                                                     question_dot_token, type_arguments, template_),
        pos));
}

Node* parse_template_expression(bool is_tagged_template) {
    auto pos = node_pos();
    Node* head = parse_template_head(is_tagged_template);
    auto spans = parse_template_spans<TemplateSpan>([&] { return parse_template_span(is_tagged_template); });
    return finish_node(factory.make<TemplateExpression>(head, spans), pos);
}

Node* parse_template_span(bool is_tagged_template) {
    auto pos = node_pos();
    auto expression = parse_expression_allow_in();
    return finish_node(factory.make<TemplateSpan>(expression, parse_literal_of_template_span(is_tagged_template)), pos);
}

Node* parse_primary_expression() {
    switch (token) {
        case KindNoSubstitutionTemplateLiteral:
            if (scanner->token_flags() & TokenFlagsIsInvalid) re_scan_template_token(false);
            [[fallthrough]];
        case KindNumericLiteral: case KindBigIntLiteral: case KindStringLiteral: return parse_literal_expression();
        case KindThisKeyword: case KindSuperKeyword: case KindNullKeyword: case KindTrueKeyword:
        case KindFalseKeyword: return parse_token_node();
        case KindOpenParenToken: return parse_parenthesized_expression();
        case KindOpenBracketToken: return parse_array_literal_expression();
        case KindOpenBraceToken: return parse_object_literal_expression();
        case KindAsyncKeyword:
            if (!look_ahead(call<&Parser::next_token_is_function_keyword_on_same_line>)) break;
            return parse_function_expression();
        case KindAtToken: return parse_decorated_expression(); case KindClassKeyword: return parse_class_expression();
        case KindFunctionKeyword: return parse_function_expression();
        case KindNewKeyword: return parse_new_expression_or_new_dot_target();
        case KindSlashToken: case KindSlashEqualsToken:
            if (re_scan_slash_token() == KindRegularExpressionLiteral) return parse_literal_expression();
            break;
        case KindTemplateHead: return parse_template_expression(false);
        case KindPrivateIdentifier: return parse_private_identifier();
    }
    return parse_identifier_with_diagnostic(Expression_expected, nullptr);
}

Node* parse_parenthesized_expression() {
    auto pos = node_pos();
    auto jsdoc = jsdoc_scanner_info();
    parse_expected(KindOpenParenToken);
    auto expression = parse_expression_allow_in();
    parse_expected(KindCloseParenToken);
    return finish_node(factory.make<ParenthesizedExpression>(expression), pos, jsdoc);
}

Node* parse_array_literal_expression() {
    auto pos = node_pos();
    auto open_bracket_position = scanner->token_start();
    auto open_bracket_parsed = parse_expected(KindOpenBracketToken);
    auto multi_line = has_preceding_line_break();
    auto elements = parse_delimited_list(PCArrayLiteralMembers, call<&Parser::parse_argument_or_array_literal_element>);
    parse_expected_matching_brackets(KindOpenBracketToken, KindCloseBracketToken, open_bracket_parsed,
                                     open_bracket_position);
    return finish_node(factory.make<ArrayLiteralExpression>(elements, multi_line), pos);
}

Node* parse_object_literal_expression() {
    auto pos = node_pos();
    auto open_brace_position = scanner->token_start();
    auto open_brace_parsed = parse_expected(KindOpenBraceToken);
    auto multi_line = has_preceding_line_break();
    auto properties = parse_delimited_list(PCObjectLiteralMembers, call<&Parser::parse_object_literal_element>);
    parse_expected_matching_brackets(KindOpenBraceToken, KindCloseBraceToken, open_brace_parsed, open_brace_position);
    return finish_node(factory.make<ObjectLiteralExpression>(properties, multi_line), pos);
}

Node* parse_object_literal_element() {
    auto pos = node_pos();
    auto jsdoc = jsdoc_scanner_info();
    if (parse_optional(KindDotDotDotToken))
        return finish_node(factory.make<SpreadAssignment>(parse_assignment_expression_or_higher()), pos, jsdoc);
    auto modifiers = parse_modifiers_ex(true, false, false);
    if (parse_contextual_modifier(KindGetKeyword))
        return parse_accessor_declaration(pos, jsdoc, modifiers, KindGetAccessor, ParseFlagsNone);
    if (parse_contextual_modifier(KindSetKeyword))
        return parse_accessor_declaration(pos, jsdoc, modifiers, KindSetAccessor, ParseFlagsNone);
    auto asterisk_token = parse_optional_token(KindAsteriskToken);
    auto token_is_identifier = is_identifier();
    auto name = parse_property_name();
    auto postfix_token = parse_optional_token(KindQuestionToken);
    if (!postfix_token) postfix_token = parse_optional_token(KindExclamationToken);
    if (asterisk_token || token == KindOpenParenToken || token == KindLessThanToken)
        return parse_method_declaration(pos, jsdoc, modifiers, asterisk_token, name, postfix_token, nullptr);
    Node* node{};
    if ((token_is_identifier && token != KindColonToken)) {
        auto equals_token = parse_optional_token(KindEqualsToken);
        Node* initializer{};
        if (equals_token) {
            initializer =
                do_in_context(NodeFlagsDisallowInContext, false, call<&Parser::parse_assignment_expression_or_higher>);
        }
        node = factory.make<ShorthandPropertyAssignment>(modifiers, name, postfix_token, nullptr, equals_token,
                                                         initializer);
    } else {
        parse_expected(KindColonToken);
        auto initializer =
            do_in_context(NodeFlagsDisallowInContext, false, call<&Parser::parse_assignment_expression_or_higher>);
        node = factory.make<PropertyAssignment>(modifiers, name, postfix_token, nullptr, initializer);
    }
    return finish_node(node, pos, jsdoc);
}

Node* parse_function_expression() {
    auto save_contex_flags = context_flags;
    set_context_flags(NodeFlagsDecoratorContext, false);
    auto pos = node_pos();
    auto jsdoc = jsdoc_scanner_info();
    auto modifiers = parse_modifiers();
    parse_expected(KindFunctionKeyword);
    auto asterisk_token = parse_optional_token(KindAsteriskToken);
    auto is_async = modifier_list_has_async(modifiers);
    auto signature_flags =
        (asterisk_token ? ParseFlagsYield : ParseFlagsNone) | (is_async ? ParseFlagsAwait : ParseFlagsNone);
    auto name_context =
        (asterisk_token ? NodeFlagsYieldContext : NodeFlagsNone) | (is_async ? NodeFlagsAwaitContext : NodeFlagsNone);
    auto name = do_in_context(name_context, true, call<&Parser::parse_optional_binding_identifier>);
    auto type_parameters = parse_type_parameters();
    auto parameters = parse_parameters(signature_flags);
    auto return_type = parse_return_type(KindColonToken, false);
    auto body = parse_function_block(signature_flags, nullptr);
    context_flags = save_contex_flags;
    auto result = factory.make<FunctionExpression>(modifiers, asterisk_token, name, type_parameters, parameters,
                                                   return_type, nullptr, body);
    return check_js_syntax(finish_node(result, pos, jsdoc));
}

Node* parse_optional_binding_identifier() {
    if (is_binding_identifier()) return parse_binding_identifier();
    return nullptr;
}

Node* parse_decorated_expression() {
    auto pos = node_pos();
    auto jsdoc = jsdoc_scanner_info();
    auto modifiers = parse_modifiers_ex(true, false, false);
    if (token == KindClassKeyword)
        return parse_class_declaration_or_expression(pos, jsdoc, modifiers, KindClassExpression);
    parse_error_at(node_pos(), node_pos(), Expression_expected, nullptr);
    return create_missing_identifier();
}

Node* parse_new_expression_or_new_dot_target() {
    auto pos = node_pos();
    parse_expected(KindNewKeyword);
    if (parse_optional(KindDotToken))
        return finish_node(factory.make<MetaProperty>(KindNewKeyword, parse_identifier_name()), pos);
    auto expression_pos = node_pos();
    auto expression = parse_member_expression_rest(expression_pos, parse_primary_expression(), false);
    NodeList* type_arguments{};
    if (expression->kind == KindExpressionWithTypeArguments) {
        type_arguments = expression->type_argument_list();
        expression = expression->as_expression_with_type_arguments()->expression;
    }
    if (token == KindQuestionDotToken) {
        parse_error_at_current_token(Invalid_optional_chain_from_new_expression_Did_you_mean_to_call_0,
                                     Args(Scanner::get_text_of_node_from_source_text(source_text, expression, false)));
    }
    NodeList* argument_list = token == KindOpenParenToken ? parse_argument_list() : nullptr;
    return check_js_syntax(finish_node(factory.make<NewExpression>(expression, type_arguments, argument_list), pos));
}

Node* parse_literal_expression() {
    auto pos = node_pos();
    auto text = scanner->token_value();
    auto token_flags = scanner->token_flags();
    Node* result{};
    switch (token) {
        case KindStringLiteral: result = factory.new_string_literal(text, token_flags); break;
        case KindNumericLiteral: result = factory.new_numeric_literal(text, token_flags); break;
        case KindBigIntLiteral:
            result = factory.make<BigIntLiteral>(text, token_flags & TokenFlagsNumericLiteralFlags);
            break;
        case KindRegularExpressionLiteral:
            result =
                factory.make<RegularExpressionLiteral>(text, token_flags & TokenFlagsRegularExpressionLiteralFlags);
            break;
        case KindNoSubstitutionTemplateLiteral:
            result =
                factory.make<NoSubstitutionTemplateLiteral>(text, token_flags & TokenFlagsTemplateLiteralLikeFlags);
            break;
        default: panic(Str("Unhandled case in parseLiteralExpression"));
    }
    next_token();
    return finish_node(result, pos);
}

Node* parse_identifier_name_error_on_unicode_escape_sequence() {
    if (scanner->has_unicode_escape() || scanner->has_extended_unicode_escape())
        parse_error_at_current_token(Unicode_escape_sequence_cannot_appear_here, nullptr);
    return create_identifier(token_is_identifier_or_keyword(token));
}

Node* parse_binding_identifier() { return parse_binding_identifier_with_diagnostic(nullptr); }

INLINE Node* parse_binding_identifier_with_diagnostic(Message* private_identifier_diagnostic_message) {
    auto save_has_await_identifier = statement_has_await_identifier;
    auto id =
        create_identifier_with_diagnostic(is_binding_identifier(), nullptr, private_identifier_diagnostic_message);
    statement_has_await_identifier = save_has_await_identifier;
    return id;
}

Node* parse_identifier_name() { return parse_identifier_name_with_diagnostic(nullptr); }

INLINE Node* parse_identifier_name_with_diagnostic(Message* diagnostic_message) {
    return create_identifier_with_diagnostic(token_is_identifier_or_keyword(token), diagnostic_message, nullptr);
}

Node* parse_identifier() { return parse_identifier_with_diagnostic(nullptr, nullptr); }

Node* parse_identifier_with_diagnostic(Message* diagnostic_message, Message* private_identifier_diagnostic_message) {
    return create_identifier_with_diagnostic(is_identifier(), diagnostic_message,
                                             private_identifier_diagnostic_message);
}

Node* create_identifier(bool is_identifier) {
    return create_identifier_with_diagnostic(is_identifier, nullptr, nullptr);
}

INLINE Node* create_identifier_with_diagnostic(bool is_identifier, Message* diagnostic_message,
                                               Message* private_identifier_diagnostic_message) {
    return is_identifier ? parse_present_identifier()
                         : report_missing_identifier(diagnostic_message, private_identifier_diagnostic_message);
}

Node* parse_present_identifier() {
    auto pos = scanner->has_preceding_jsdoc_leading_asterisks() ? scanner->token_start() : node_pos();
    auto text = scanner->token_value();
    auto plain = token == KindIdentifier ? NodeFlagsPlainName : NodeFlags(0);
    next_token_without_check();
    auto result = finish_node(plain ? factory.new_identifier(text) : new_identifier(text), pos);
    result->flags |= plain;
    return result;
}

COLD Node* report_missing_identifier(Message* diagnostic_message, Message* private_identifier_diagnostic_message) {
    if (token == KindPrivateIdentifier) {
        if (private_identifier_diagnostic_message)
            parse_error_at_current_token(private_identifier_diagnostic_message, nullptr);
        else parse_error_at_current_token(Private_identifiers_are_not_allowed_outside_class_bodies, nullptr);
        return create_identifier(true);
    }
    auto loc = token == KindEndOfFile ? new_text_range(node_pos(), node_pos()) : scanner->token_range();
    if (diagnostic_message) parse_error_at_range(loc, diagnostic_message, nullptr);
    else if (is_reserved_word(token))
        parse_error_at_range(loc, Identifier_expected_0_is_a_reserved_word_that_cannot_be_used_here,
                             Args(scanner->token_text()));
    else parse_error_at_range(loc, Identifier_expected, nullptr);
    return create_missing_identifier();
}

NodeList* new_node_list(TextRange loc, Slice<Node*> nodes) {
    auto list = factory.new_node_list(nodes);
    list->loc = loc;
    return list;
}

ModifierList* new_modifier_list(TextRange loc, Slice<Node*> nodes) {
    auto list = factory.new_modifier_list(nodes);
    list->loc = loc;
    return list;
}

void override_parent_in_immediate_children(Node* node) {
    each_child_of_node(node, [node](Node* child) {
        child->parent = node;
        return false;
    });
}

bool next_token_is_slash() { return next_token() == KindSlashToken; }

bool scan_type_member_start() {
    if (token == KindOpenParenToken || token == KindLessThanToken || token == KindGetKeyword || token == KindSetKeyword)
        return true;
    bool id_token = false;
    while (is_modifier_kind(token)) {
        id_token = true;
        next_token();
    }
    if (token == KindOpenBracketToken) return true;
    if (is_literal_property_name()) {
        id_token = true;
        next_token();
    }
    if (id_token) {
        return token == KindOpenParenToken || token == KindLessThanToken || token == KindQuestionToken
            || token == KindColonToken || token == KindCommaToken || can_parse_semicolon();
    }
    return false;
}

bool scan_class_member_start() {
    Ast::Kind id_token = KindUnknown;
    if (token == KindAtToken) return true;
    while (is_modifier_kind(token)) {
        id_token = token;
        if (is_class_member_modifier(id_token)) return true;
        next_token();
    }
    if (token == KindAsteriskToken) return true;
    if (is_literal_property_name()) {
        id_token = token;
        next_token();
    }
    if (token == KindOpenBracketToken) return true;
    if (id_token != KindUnknown) {
        if (!is_keyword(id_token) || id_token == KindSetKeyword || id_token == KindGetKeyword) return true;
        if (is_any<KindOpenParenToken, KindLessThanToken, KindExclamationToken, KindColonToken, KindEqualsToken,
                   KindQuestionToken>(token))
            return true;
        return can_parse_semicolon();
    }
    return false;
}

bool can_parse_semicolon() {
    return token == KindSemicolonToken || token == KindCloseBraceToken || token == KindEndOfFile
        || has_preceding_line_break();
}

bool try_parse_semicolon() {
    if (!can_parse_semicolon()) return false;
    if (token == KindSemicolonToken) next_token();
    return true;
}

bool parse_semicolon() { return try_parse_semicolon() || parse_expected(KindSemicolonToken); }

bool is_literal_property_name() {
    return token_is_identifier_or_keyword(token) || token == KindStringLiteral || token == KindNumericLiteral
        || token == KindBigIntLiteral;
}

bool is_start_of_statement() {
    switch (token) {
        case KindAtToken: case KindSemicolonToken: case KindOpenBraceToken: case KindVarKeyword: case KindLetKeyword:
        case KindUsingKeyword: case KindFunctionKeyword: case KindClassKeyword: case KindEnumKeyword:
        case KindIfKeyword: case KindDoKeyword: case KindWhileKeyword: case KindForKeyword: case KindContinueKeyword:
        case KindBreakKeyword: case KindReturnKeyword: case KindWithKeyword: case KindSwitchKeyword:
        case KindThrowKeyword: case KindTryKeyword: case KindDebuggerKeyword: case KindCatchKeyword:
        case KindFinallyKeyword: return true;
        case KindImportKeyword: return is_start_of_declaration() || is_next_token_open_paren_or_less_than_or_dot();
        case KindConstKeyword: case KindExportKeyword: return is_start_of_declaration();
        case KindAsyncKeyword: case KindDeclareKeyword: case KindInterfaceKeyword: case KindModuleKeyword:
        case KindNamespaceKeyword: case KindTypeKeyword: case KindGlobalKeyword: case KindDeferKeyword:
        case KindSourceKeyword: return true;
        case KindAccessorKeyword: case KindPublicKeyword: case KindPrivateKeyword: case KindProtectedKeyword:
        case KindStaticKeyword: case KindReadonlyKeyword:
            return is_start_of_declaration()
                || !look_ahead(call<&Parser::next_token_is_identifier_or_keyword_on_same_line>);
        default: return is_start_of_expression();
    }
}

bool is_start_of_declaration() {
    if (token == KindConstKeyword || token == KindFunctionKeyword || token == KindClassKeyword) return true;
    if (token == KindImportKeyword || token == KindExportKeyword) {
        auto next = peek_char();
        if (next == '{') return true;
        if (token == KindImportKeyword && (StringUtil::is_ascii_letter(next) || next == '"' || next == '\''))
            return true;
    }
    std::pair here{scanner->token_start(), context_flags};
    if (here == declaration_at) return true;
    if (!look_ahead(call<&Parser::scan_start_of_declaration>)) return false;
    declaration_at = here;
    return true;
}

u8 peek_char() {
    for (int i = scanner->token_end(); i < scanner->end; ++i)
        if (auto c = scanner->text[i]; c > ' ' || c != ' ' && c != '\n' && c != '\r' && c != '\t') return c;
    return 0;
}

bool scan_start_of_declaration() {
    while (true) {
        switch (token) {
            case KindVarKeyword: case KindLetKeyword: case KindConstKeyword: case KindFunctionKeyword:
            case KindClassKeyword: case KindEnumKeyword: return true;
            case KindUsingKeyword: return is_using_declaration();
            case KindAwaitKeyword: return is_await_using_declaration();
            case KindInterfaceKeyword: case KindTypeKeyword: case KindDeferKeyword:
            case KindSourceKeyword: return next_token_is_identifier_on_same_line();
            case KindModuleKeyword:
            case KindNamespaceKeyword: return next_token_is_identifier_or_string_literal_on_same_line();
            case KindAbstractKeyword: case KindAccessorKeyword: case KindAsyncKeyword: case KindDeclareKeyword:
            case KindPrivateKeyword: case KindProtectedKeyword: case KindPublicKeyword: case KindReadonlyKeyword: {
                auto previous_token = token;
                next_token();
                if (has_preceding_line_break()) return false;
                if (previous_token == KindDeclareKeyword && token == KindTypeKeyword) return true;
                continue;
            }
            case KindGlobalKeyword:
                next_token();
                return token == KindOpenBraceToken || token == KindIdentifier || token == KindExportKeyword;
            case KindImportKeyword:
                next_token();
                return token == KindDeferKeyword || token == KindSourceKeyword || token == KindStringLiteral
                    || token == KindAsteriskToken || token == KindOpenBraceToken
                    || token_is_identifier_or_keyword(token);
            case KindExportKeyword:
                next_token();
                if (token == KindEqualsToken || token == KindAsteriskToken || token == KindOpenBraceToken
                    || token == KindDefaultKeyword || token == KindAsKeyword || token == KindAtToken) {
                    return true;
                }
                if (token == KindTypeKeyword) {
                    next_token();
                    return token == KindAsteriskToken || token == KindOpenBraceToken
                        || is_identifier() && !has_preceding_line_break();
                }
                continue;
            case KindStaticKeyword: next_token(); continue;
        }
        return false;
    }
}

bool is_start_of_expression() {
    if (is_start_of_left_hand_side_expression()) return true;
    if (is_any<KindPlusToken, KindMinusToken, KindTildeToken, KindExclamationToken, KindDeleteKeyword,
               KindTypeOfKeyword, KindVoidKeyword, KindPlusPlusToken, KindMinusMinusToken, KindLessThanToken,
               KindAwaitKeyword, KindYieldKeyword, KindPrivateIdentifier, KindAtToken>(token))
        return true;
    if (is_binary_operator()) return true;
    return is_identifier();
}

bool is_start_of_left_hand_side_expression() {
    switch (token) {
        case KindThisKeyword: case KindSuperKeyword: case KindNullKeyword: case KindTrueKeyword: case KindFalseKeyword:
        case KindNumericLiteral: case KindBigIntLiteral: case KindStringLiteral: case KindNoSubstitutionTemplateLiteral:
        case KindTemplateHead: case KindOpenParenToken: case KindOpenBracketToken: case KindOpenBraceToken:
        case KindFunctionKeyword: case KindClassKeyword: case KindNewKeyword: case KindSlashToken:
        case KindSlashEqualsToken: case KindIdentifier: return true;
        case KindImportKeyword: return is_next_token_open_paren_or_less_than_or_dot();
    }
    return is_identifier();
}

bool is_start_of_type(bool in_start_of_parameter) {
    switch (token) {
        case KindAnyKeyword: case KindUnknownKeyword: case KindStringKeyword: case KindNumberKeyword:
        case KindBigIntKeyword: case KindBooleanKeyword: case KindReadonlyKeyword: case KindSymbolKeyword:
        case KindUniqueKeyword: case KindVoidKeyword: case KindUndefinedKeyword: case KindNullKeyword:
        case KindThisKeyword: case KindTypeOfKeyword: case KindNeverKeyword: case KindOpenBraceToken:
        case KindOpenBracketToken: case KindLessThanToken: case KindBarToken: case KindAmpersandToken:
        case KindNewKeyword: case KindStringLiteral: case KindNumericLiteral: case KindBigIntLiteral:
        case KindTrueKeyword: case KindFalseKeyword: case KindObjectKeyword: case KindAsteriskToken:
        case KindQuestionToken: case KindExclamationToken: case KindDotDotDotToken: case KindInferKeyword:
        case KindImportKeyword: case KindAssertsKeyword: case KindNoSubstitutionTemplateLiteral:
        case KindTemplateHead: return true;
        case KindFunctionKeyword: return !in_start_of_parameter;
        case KindMinusToken:
            return !in_start_of_parameter && look_ahead(call<&Parser::next_token_is_numeric_or_big_int_literal>);
        case KindOpenParenToken:
            return !in_start_of_parameter && look_ahead(call<&Parser::next_is_parenthesized_or_function_type>);
    }
    return is_identifier();
}

bool next_token_is_numeric_or_big_int_literal() {
    next_token();
    return token == KindNumericLiteral || token == KindBigIntLiteral;
}

bool next_is_parenthesized_or_function_type() {
    next_token();
    return token == KindCloseParenToken || is_start_of_parameter(false) || is_start_of_type(false);
}

INLINE bool is_start_of_parameter(bool is_jsdoc_parameter) {
    return token == KindDotDotDotToken || is_binding_identifier_or_private_identifier_or_pattern()
        || is_modifier_kind(token) || token == KindAtToken || is_start_of_type(!is_jsdoc_parameter);
}

bool is_binding_identifier_or_private_identifier_or_pattern() {
    return token == KindOpenBraceToken || token == KindOpenBracketToken || token == KindPrivateIdentifier
        || is_binding_identifier();
}

bool is_next_token_open_paren_or_less_than_or_dot() {
    return look_ahead(call<&Parser::next_token_is_open_paren_or_less_than_or_dot>);
}

bool next_token_is_open_paren_or_less_than_or_dot() {
    return is_any<KindOpenParenToken, KindLessThanToken, KindDotToken>(next_token());
}

bool next_token_is_identifier_on_same_line() {
    next_token();
    return is_identifier() && !has_preceding_line_break();
}

bool next_token_is_identifier_or_string_literal_on_same_line() {
    next_token();
    return (is_identifier() || token == KindStringLiteral) && !has_preceding_line_break();
}

bool is_identifier() {
    if (token == KindIdentifier) return true;
    if (token == KindYieldKeyword && in_yield_context() || token == KindAwaitKeyword && in_await_context())
        return false;
    return token > KindLastReservedWord;
}

bool is_binding_identifier() { return token == KindIdentifier || token > KindLastReservedWord; }

bool is_binary_operator() {
    if (in_disallow_in_context() && token == KindInKeyword) return false;
    return get_binary_operator_precedence(token) != OperatorPrecedenceInvalid;
}

bool is_valid_heritage_clause_object_literal() {
    return look_ahead(call<&Parser::next_is_valid_heritage_clause_object_literal>);
}

bool next_is_valid_heritage_clause_object_literal() {
    if (next_token() == KindCloseBraceToken) {
        auto next = next_token();
        return next == KindCommaToken || next == KindOpenBraceToken || next == KindExtendsKeyword
            || next == KindImplementsKeyword;
    }
    return true;
}

bool is_heritage_clause() { return token == KindExtendsKeyword || token == KindImplementsKeyword; }

bool is_heritage_clause_extends_or_implements_keyword() {
    return is_heritage_clause() && look_ahead(call<&Parser::next_is_start_of_expression>);
}

bool next_is_start_of_expression() {
    next_token();
    return is_start_of_expression();
}

bool is_using_declaration() {
    return look_ahead(
        [&](Parser* p) { return p->next_token_is_binding_identifier_or_start_of_destructuring_on_same_line(false); });
}

bool next_token_is_equals_or_semicolon_or_colon_token() {
    next_token();
    return token == KindEqualsToken || token == KindSemicolonToken || token == KindColonToken;
}

bool next_token_is_binding_identifier_or_start_of_destructuring_on_same_line(bool disallow_of) {
    next_token();
    if (disallow_of && token == KindOfKeyword)
        return look_ahead(call<&Parser::next_token_is_equals_or_semicolon_or_colon_token>);
    return (is_binding_identifier() || token == KindOpenBraceToken) && !has_preceding_line_break();
}

bool next_token_is_binding_identifier_or_start_of_destructuring_on_same_line_disallow_of() {
    return next_token_is_binding_identifier_or_start_of_destructuring_on_same_line(true);
}

bool is_await_using_declaration() {
    return look_ahead(
        call<&Parser::next_is_using_keyword_then_binding_identifier_or_start_of_object_destructuring_on_same_line>);
}

bool next_is_using_keyword_then_binding_identifier_or_start_of_object_destructuring_on_same_line() {
    return next_token() == KindUsingKeyword
        && next_token_is_binding_identifier_or_start_of_destructuring_on_same_line(false);
}

bool next_token_is_token_string_literal() { return next_token() == KindStringLiteral; }

void set_context_flags(NodeFlags flags, bool value) {
    if (value) context_flags |= flags;
    else context_flags &= ~flags;
}

bool in_yield_context() { return (context_flags & NodeFlagsYieldContext) != NodeFlags(0); }

bool in_disallow_in_context() { return (context_flags & NodeFlagsDisallowInContext) != NodeFlags(0); }

bool in_disallow_conditional_types_context() {
    return (context_flags & NodeFlagsDisallowConditionalTypesContext) != NodeFlags(0);
}

bool in_decorator_context() { return (context_flags & NodeFlagsDecoratorContext) != NodeFlags(0); }

bool in_await_context() { return (context_flags & NodeFlagsAwaitContext) != NodeFlags(0); }

TextRange skip_range_trivia(TextRange text_range) {
    return new_text_range(Scanner::skip_trivia(source_text, text_range.pos()), text_range.end());
}

void process_pragmas_into_fields(SourceFile* context) {
    context->check_js_directive = nullptr;
    context->referenced_files = nullptr;
    context->type_reference_directives = nullptr;
    context->lib_reference_directives = nullptr;
    for (auto pragma : context->pragmas) {
        if (pragma.name == "reference") {
            auto [types, types_ok] = pragma.args.find("types");
            auto [lib, lib_ok] = pragma.args.find("lib");
            auto [path, path_ok] = pragma.args.find("path");
            auto [resolution_mode, resolution_mode_ok] = pragma.args.find("resolution-mode");
            auto [no_default_lib, no_default_lib_ok] = pragma.args.find("no-default-lib");
            if (no_default_lib_ok && no_default_lib.value == "true") {
            } else if (types_ok) {
                ModuleKind parsed{};
                if (resolution_mode_ok)
                    parsed = parse_resolution_mode(resolution_mode.value, resolution_mode.pos(), resolution_mode.end());
                context->type_reference_directives.push(build<FileReference>([&](FileReference& o_) {
                    static_cast<TextRange&>(o_) = static_cast<TextRange&>(types);
                    o_.file_name = types.value;
                    o_.resolution_mode = parsed;
                }));
            } else if (lib_ok) {
                context->lib_reference_directives.push(build<FileReference>([&](FileReference& o_) {
                    static_cast<TextRange&>(o_) = static_cast<TextRange&>(lib);
                    o_.file_name = lib.value;
                }));
            } else if (path_ok) {
                context->referenced_files.push(build<FileReference>([&](FileReference& o_) {
                    static_cast<TextRange&>(o_) = static_cast<TextRange&>(path);
                    o_.file_name = path.value;
                }));
            } else {
                parse_error_at_range(static_cast<TextRange&>(pragma), Invalid_reference_directive_syntax, nullptr);
            }
        } else if (pragma.name == "ts-check" || pragma.name == "ts-nocheck") {
            if (!context->check_js_directive
                || static_cast<TextRange&>(pragma).pos() > context->check_js_directive->range.pos()) {
                context->check_js_directive = create(CheckJsDirective{.enabled = pragma.name == "ts-check",
                                                                      .range = static_cast<CommentRange&>(pragma)});
            }
        } else if (pragma.name == "jsx" || pragma.name == "jsxfrag" || pragma.name == "jsximportsource"
                   || pragma.name == "jsxruntime") {
        } else {
            panic(Str("Unhandled pragma kind: ") + pragma.name);
        }
    }
}

ModuleKind parse_resolution_mode(Str mode, int pos, int end) {
    if (mode == "import") return ModuleKindESNext;
    if (mode == "require") return ModuleKindCommonJS;
    parse_error_at(pos, end, X_resolution_mode_should_be_either_require_or_import, nullptr);
    return ModuleKindNone;
}

COLD Diagnostic* js_error_at_range(TextRange loc, Message* message, Slice<Any> args) {
    auto diagnostic = new_diagnostic(nullptr, skip_range_trivia(loc), message, args);
    js_diagnostics.push(diagnostic);
    return diagnostic;
}

void check_js_decorator_syntax(Node* node) {
    auto modifiers = node->modifier_nodes();
    if (len(modifiers) == 0) return;
    if (can_have_illegal_decorators(node)) {
        if (auto decorator = Core::find<Node*>(modifiers, is_decorator); decorator)
            js_error_at_range(decorator->loc, Decorators_are_not_valid_here, nullptr);
    } else if (can_have_decorators(node)) {
        if (auto decorator_index = find_index(modifiers, is_decorator); decorator_index >= 0) {
            if (is_class_declaration(node)) {
                if (auto export_index = find_index(modifiers, is_export_modifier); export_index >= 0) {
                    auto default_index = find_index(modifiers, [&](Node* m) { return m->kind == KindDefaultKeyword; });
                    if (decorator_index > export_index && default_index >= 0 && decorator_index < default_index) {
                        js_error_at_range(modifiers[decorator_index]->loc, Decorators_are_not_valid_here, nullptr);
                    } else if (decorator_index < export_index) {
                        if (auto trailing = Core::find<Node*>(modifiers.from(export_index), is_decorator); trailing) {
                            js_error_at_range(
                                trailing->loc,
                                Decorators_may_not_appear_after_export_or_export_default_if_they_also_appear_before_export,
                                nullptr)
                                ->add_related_info(new_diagnostic(nullptr,
                                                                  skip_range_trivia(modifiers[decorator_index]->loc),
                                                                  Decorator_used_before_export_here, nullptr));
                        }
                    }
                }
            }
        }
    }
}

Node* check_js_syntax(Node* node) {
    if (!(node->flags & NodeFlagsJavaScriptFile) || (node->flags & (NodeFlagsJSDoc | NodeFlagsReparsed))) return node;
    switch (node->kind) {
        case KindParameter: case KindPropertyDeclaration: case KindMethodDeclaration:
            if (auto token = node->question_token();
                token && !(token->flags & NodeFlagsReparsed) && is_question_token(token))
                js_error_at_range(token->loc, The_0_modifier_can_only_be_used_in_TypeScript_files, Args(Str("?")));
            [[fallthrough]];
        case KindMethodSignature: case KindConstructor: case KindGetAccessor: case KindSetAccessor:
        case KindFunctionExpression: case KindFunctionDeclaration: case KindArrowFunction: case KindVariableDeclaration:
        case KindIndexSignature:
            if (is_function_like(node) && !node->body())
                js_error_at_range(node->loc, Signature_declarations_can_only_be_used_in_TypeScript_files, nullptr);
            else if (auto t = node->type(); t && !(t->flags & NodeFlagsReparsed))
                js_error_at_range(t->loc, Type_annotations_can_only_be_used_in_TypeScript_files, nullptr);
            break;
        case KindImportDeclaration:
            if (auto clause = node->import_clause(); clause && clause->is_type_only())
                js_error_at_range(node->loc, X_0_declarations_can_only_be_used_in_TypeScript_files,
                                  Args(Str("import type")));
            break;
        case KindExportDeclaration: case KindImportSpecifier: case KindExportSpecifier:
            if (node->is_type_only())
                js_error_at_range(node->loc, X_0_declarations_can_only_be_used_in_TypeScript_files,
                                  Args(is_export_declaration(node)     ? Str("export type")
                                           : is_import_specifier(node) ? Str("import...type")
                                                                       : Str("export...type")));
            break;
        case KindImportEqualsDeclaration:
            js_error_at_range(node->loc, X_import_can_only_be_used_in_TypeScript_files, nullptr);
            break;
        case KindExportAssignment:
            if (node->as_export_assignment()->is_export_equals)
                js_error_at_range(node->loc, X_export_can_only_be_used_in_TypeScript_files, nullptr);
            break;
        case KindHeritageClause:
            if (node->as_heritage_clause()->token == KindImplementsKeyword)
                js_error_at_range(node->loc, X_implements_clauses_can_only_be_used_in_TypeScript_files, nullptr);
            break;
        case KindInterfaceDeclaration:
            js_error_at_range(node->name()->loc, X_0_declarations_can_only_be_used_in_TypeScript_files,
                              Args(Str("interface")));
            break;
        case KindModuleDeclaration:
            js_error_at_range(node->name()->loc, X_0_declarations_can_only_be_used_in_TypeScript_files,
                              Args(Scanner::token_to_string(node->as_module_declaration()->keyword)));
            break;
        case KindTypeAliasDeclaration:
            js_error_at_range(node->name()->loc, Type_aliases_can_only_be_used_in_TypeScript_files, nullptr);
            break;
        case KindEnumDeclaration:
            js_error_at_range(node->name()->loc, X_0_declarations_can_only_be_used_in_TypeScript_files,
                              Args(Str("enum")));
            break;
        case KindNonNullExpression:
            js_error_at_range(node->loc, Non_null_assertions_can_only_be_used_in_TypeScript_files, nullptr);
            break;
        case KindAsExpression:
            js_error_at_range(node->type()->loc, Type_assertion_expressions_can_only_be_used_in_TypeScript_files,
                              nullptr);
            break;
        case KindSatisfiesExpression:
            js_error_at_range(node->type()->loc, Type_satisfaction_expressions_can_only_be_used_in_TypeScript_files,
                              nullptr);
            break;
    }
    check_js_decorator_syntax(node);
    switch (node->kind) {
        case KindClassDeclaration: case KindClassExpression: case KindMethodDeclaration: case KindConstructor:
        case KindGetAccessor: case KindSetAccessor: case KindFunctionExpression: case KindFunctionDeclaration:
        case KindArrowFunction:
            if (auto list = node->type_parameter_list(); list && Core::some<Node*>(list->nodes, [&](Node* n) -> bool {
                                                             return (n->flags & NodeFlagsReparsed) == NodeFlags(0);
                                                         })) {
                js_error_at_range(list->loc, Type_parameter_declarations_can_only_be_used_in_TypeScript_files, nullptr);
            }
            [[fallthrough]];
        case KindVariableStatement: case KindPropertyDeclaration:
            for (auto modifier : node->modifier_nodes()) {
                if (!(modifier->flags & NodeFlagsReparsed) && modifier->kind != KindDecorator
                    && !(modifier_to_flag(modifier->kind) & ModifierFlagsJavaScript)) {
                    js_error_at_range(modifier->loc, The_0_modifier_can_only_be_used_in_TypeScript_files,
                                      Args(Scanner::token_to_string(modifier->kind)));
                }
            }
            break;
        case KindParameter:
            if (Core::some(node->modifier_nodes(), is_modifier))
                js_error_at_range(node->modifiers()->loc, Parameter_modifiers_can_only_be_used_in_TypeScript_files,
                                  nullptr);
            break;
        case KindCallExpression: case KindNewExpression: case KindExpressionWithTypeArguments:
        case KindJsxSelfClosingElement: case KindJsxOpeningElement: case KindTaggedTemplateExpression:
            if (auto list = node->type_argument_list(); list && Core::some<Node*>(list->nodes, [&](Node* n) -> bool {
                                                            return (n->flags & NodeFlagsReparsed) == NodeFlags(0);
                                                        })) {
                js_error_at_range(list->loc, Type_arguments_can_only_be_used_in_TypeScript_files, nullptr);
            }
            break;
    }
    return node;
}
