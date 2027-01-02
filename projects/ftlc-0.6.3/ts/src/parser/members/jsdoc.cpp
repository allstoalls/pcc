// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

Slice<Node*> parse_jsdoc_comments(Node* node, Slice<CommentRange> ranges) {
    auto jsdoc = node_slice_arena.new_slice(len(ranges)).to(0);
    auto pos = node->pos();
    for (auto comment : ranges) {
        if (auto parsed = parse_jsdoc_comment(node, comment.pos(), comment.end(), pos); parsed) {
            parsed->parent = node;
            jsdoc.push(parsed);
            pos = parsed->end();
        }
    }
    return jsdoc;
}

INLINE void with_jsdoc(Node* node, JsdocScannerInfo info) {
    if (info & JsdocScannerInfoHasJSDoc) attach_jsdoc(node, info);
}

SLOW void attach_jsdoc(Node* node, JsdocScannerInfo info) {
    if (!is_javascript()) {
        node->flags |= NodeFlagsHasJSDoc;
        if (!(info & JsdocScannerInfoHasSeeOrLink) || opts.file_name.is_declaration_file())
            return;
    }
    auto ranges = get_jsdoc_comment_ranges(&factory, jsdoc_comment_ranges_space, node, source_text);
    jsdoc_comment_ranges_space = ranges.to(0);
    auto jsdoc = parse_jsdoc_comments(node, ranges);
    if (len(jsdoc) == 0) return;
    node->flags |= NodeFlagsHasJSDoc;
    if (is_javascript()) reparse_tags(node, jsdoc);
    jsdoc_infos.push(JSDocInfo{.parent = node, .js_docs = jsdoc});
}

Node* parse_jsdoc_type_expression(bool may_omit_braces) {
    auto pos = node_pos();
    bool has_brace = may_omit_braces ? parse_optional(KindOpenBraceToken) : parse_expected(KindOpenBraceToken);
    auto t = do_in_context(NodeFlagsJSDoc, true, call<&Parser::parse_jsdoc_type>);
    if (has_brace) parse_expected_jsdoc(KindCloseBraceToken);
    return finish_node(factory.make<JSDocTypeExpression>(t), pos);
}

Node* parse_jsdoc_name_reference() {
    auto pos = node_pos();
    auto has_brace = parse_optional(KindOpenBraceToken);
    auto entity_name = parse_jsdoc_link_name();
    if (has_brace) parse_expected_jsdoc(KindCloseBraceToken);
    scanner->reset_pos(scanner->token_full_start());
    next_token_jsdoc();
    return finish_node(factory.make<JSDocNameReference>(entity_name), pos);
}

Node* parse_jsdoc_comment(Node* parent, int start, int end, int full_start) {
    if (end == -1) end = len(source_text);
    if (!is_jsdoc_like_text(source_text.from(start))) return nullptr;
    auto save_source_text = source_text;
    auto save_token = token;
    auto save_context_flags = context_flags;
    auto save_parsing_contexts = parsing_contexts;
    auto save_scanner_state = scanner->mark();
    auto save_diagnostics_length = len(diagnostics);
    auto save_has_parse_error = has_parse_error;
    auto save_has_await_identifier = statement_has_await_identifier;
    auto initial_indent = start + 4 - (Strings::last_index(source_text.to(start), "\n") + 1);
    source_text = source_text.to(end - 2);
    scanner->set_text(source_text);
    scanner->reset_pos(start + 3);
    set_context_flags(NodeFlagsJSDoc, true);
    parsing_contexts |= 33554432;
    auto comment = parse_jsdoc_comment_worker(start, end, full_start, initial_indent);
    if (context_flags & NodeFlagsJavaScriptFile) jsdoc_diagnostics.push_all(diagnostics.from(save_diagnostics_length));
    diagnostics = diagnostics.sub(0, save_diagnostics_length);
    source_text = save_source_text;
    scanner->set_text(source_text);
    parsing_contexts = save_parsing_contexts;
    context_flags = save_context_flags;
    scanner->rewind(save_scanner_state);
    token = save_token;
    has_parse_error = save_has_parse_error;
    statement_has_await_identifier = save_has_await_identifier;
    return comment;
}

Node* parse_jsdoc_comment_worker(int start, int end, int full_start, int indent) {
    auto tags = node_slice_arena.new_slice(1).to(0);
    int tags_pos = -1;
    int tags_end = -1;
    JsdocState state = JsdocStateSawAsterisk;
    int backtick_count = 0;
    bool in_fenced_code_block = false;
    auto comment_parts = node_slice_arena.new_slice(1).to(0);
    auto comments = jsdoc_comments_space;
    int comments_pos = -1;
    auto link_end = start;
    int margin = -1;
    auto push_comment = [&](Str text) {
        if (margin == -1) margin = indent;
        comments.push(text);
        indent += len(text);
    };
    next_token_jsdoc();
    while (parse_optional_jsdoc(KindWhitespaceTrivia)) {}
    if (parse_optional_jsdoc(KindNewLineTrivia)) {
        state = JsdocStateBeginningOfLine;
        indent = 0;
    }
    while (true) {
        if (token != KindBacktickToken && backtick_count > 0) {
            if (backtick_count >= 3) in_fenced_code_block = !in_fenced_code_block;
            backtick_count = 0;
        }
        switch (token) {
            case KindAtToken: {
                if (in_fenced_code_block || !scanner->can_follow_jsdoc_at()) {
                    state = in_fenced_code_block ? JsdocStateSavingBackticks : JsdocStateSavingComments;
                    push_comment(scanner->token_text());
                    break;
                }
                comments = remove_trailing_whitespace(comments);
                if (comments_pos == -1) comments_pos = node_pos();
                auto tag = parse_tag(tags, indent);
                if (tags_pos == -1) tags_pos = tag->pos();
                tags.push(tag);
                tags_end = tag->end();
                state = JsdocStateBeginningOfLine;
                margin = -1;
                break;
            }
            case KindNewLineTrivia:
                comments.push(scanner->token_text());
                state = JsdocStateBeginningOfLine;
                indent = 0;
                break;
            case KindAsteriskToken: {
                auto asterisk = scanner->token_text();
                if (state == JsdocStateSawAsterisk) {
                    state = JsdocStateSavingComments;
                    push_comment(asterisk);
                } else {
                    if (state != JsdocStateBeginningOfLine) panic(Str("state must be BeginningOfLine"));
                    state = JsdocStateSawAsterisk;
                    indent += len(asterisk);
                }
                break;
            }
            case KindWhitespaceTrivia: {
                if (state == JsdocStateSavingComments || state == JsdocStateSavingBackticks)
                    panic(Str("whitespace shouldn't come from the scanner while saving top-level comment text"));
                auto whitespace = scanner->token_text();
                if (margin > -1 && indent + len(whitespace) > margin) {
                    auto existing_indent = margin - indent;
                    if (existing_indent < 0) existing_indent += len(whitespace);
                    if (existing_indent < 0) existing_indent = 0;
                    comments.push(whitespace.from(existing_indent));
                }
                indent += len(whitespace);
                break;
            }
            case KindEndOfFile: goto loop_break;
            case KindJSDocCommentTextToken:
                if (state != JsdocStateSavingBackticks)
                    state = in_fenced_code_block ? JsdocStateSavingBackticks : JsdocStateSavingComments;
                push_comment(scanner->token_value());
                break;
            case KindBacktickToken:
                ++backtick_count;
                state = state == JsdocStateSavingBackticks ? JsdocStateSavingComments : JsdocStateSavingBackticks;
                push_comment(scanner->token_text());
                break;
            case KindOpenBraceToken: {
                if (in_fenced_code_block) {
                    state = JsdocStateSavingBackticks;
                    push_comment(scanner->token_text());
                    break;
                }
                state = JsdocStateSavingComments;
                auto comment_end = scanner->token_full_start();
                auto link_start = scanner->token_end() - 1;
                if (auto link = parse_jsdoc_link(link_start)) {
                    if (link_end == start) comments = remove_leading_newlines(comments);
                    auto jsdoc_text = finish_node_with_end(factory.make<JSDocText>(string_slice_arena.clone(comments)),
                                                           link_end, comment_end);
                    comment_parts = append(comment_parts, jsdoc_text, link);
                    comments = comments.to(0);
                    link_end = scanner->token_end();
                    break;
                }
                [[fallthrough]];
            }
            default:
                if (state != JsdocStateSavingBackticks)
                    state = in_fenced_code_block ? JsdocStateSavingBackticks : JsdocStateSavingComments;
                push_comment(scanner->token_text());
                break;
        }
        if (state == JsdocStateSavingComments || state == JsdocStateSavingBackticks)
            next_jsdoc_comment_text_token(state == JsdocStateSavingBackticks);
        else next_token_jsdoc();
    }
loop_break:;
    jsdoc_comments_space = comments.to(0);
    if (comments_pos == -1) comments_pos = scanner->token_full_start();
    if (len(comments) > 0) {
        comments[len(comments) - 1] = Strings::trim_right_func(comments[len(comments) - 1], Unicode::is_space);
        auto jsdoc_text =
            finish_node_with_end(factory.make<JSDocText>(string_slice_arena.clone(comments)), link_end, comments_pos);
        comment_parts.push(jsdoc_text);
    }
    if (len(comment_parts) > 0 && len(tags) > 0 && comments_pos == -1)
        panic(Str("having parsed tags implies that the end of the comment span should be set"));
    NodeList* tags_node_list = tags_pos != -1 ? new_node_list(new_text_range(tags_pos, tags_end), tags) : nullptr;
    auto jsdoc_comment =
        factory.make<JSDoc>(new_node_list(new_text_range(start, comments_pos), comment_parts), tags_node_list);
    return finish_node_with_end(jsdoc_comment, full_start, end);
}

bool is_next_nonwhitespace_token_end_of_file() {
    while (true) {
        next_token_jsdoc();
        if (token == KindEndOfFile) return true;
        if (!(token == KindWhitespaceTrivia || token == KindNewLineTrivia)) return false;
    }
}

void skip_whitespace() {
    if (token == KindWhitespaceTrivia || token == KindNewLineTrivia) {
        if (look_ahead(call<&Parser::is_next_nonwhitespace_token_end_of_file>)) return;
    }
    while (token == KindWhitespaceTrivia || token == KindNewLineTrivia) next_token_jsdoc();
}

Str skip_whitespace_or_asterisk() {
    if (token == KindWhitespaceTrivia || token == KindNewLineTrivia) {
        if (look_ahead(call<&Parser::is_next_nonwhitespace_token_end_of_file>)) return "";
    }
    auto preceding_line_break = scanner->has_preceding_line_break();
    bool seen_line_break = false;
    List<Str, 8> indents;
    while (preceding_line_break && token == KindAsteriskToken || token == KindWhitespaceTrivia
           || token == KindNewLineTrivia) {
        indents.push(scanner->token_text());
        if (token == KindNewLineTrivia) {
            preceding_line_break = true;
            seen_line_break = true;
            indents.n = 0;
        } else if (token == KindAsteriskToken) {
            preceding_line_break = false;
        }
        next_token_jsdoc();
    }
    if (seen_line_break) return Strings::join(indents, "");
    else return "";
}

Node* parse_tag(Slice<Node*> tags, int margin) {
    if (token != KindAtToken) panic(Str("should be called only at the start of a tag"));
    auto start = scanner->token_start();
    next_token_jsdoc();
    auto tag_name = parse_jsdoc_identifier_name(Identifier_expected);
    auto indent_text = skip_whitespace_or_asterisk();
    Node* tag{};
    auto text = tag_name->text();
    if (text == "implements") tag = parse_heritage_tag<JSDocImplementsTag>(start, tag_name, margin, indent_text);
    else if (text == "augments" || text == "extends")
        tag = parse_heritage_tag<JSDocAugmentsTag>(start, tag_name, margin, indent_text);
    else if (text == "public") tag = parse_simple_tag<JSDocPublicTag>(start, tag_name, margin, indent_text);
    else if (text == "private") tag = parse_simple_tag<JSDocPrivateTag>(start, tag_name, margin, indent_text);
    else if (text == "protected") tag = parse_simple_tag<JSDocProtectedTag>(start, tag_name, margin, indent_text);
    else if (text == "readonly") tag = parse_simple_tag<JSDocReadonlyTag>(start, tag_name, margin, indent_text);
    else if (text == "override") tag = parse_simple_tag<JSDocOverrideTag>(start, tag_name, margin, indent_text);
    else if (text == "deprecated") tag = parse_simple_tag<JSDocDeprecatedTag>(start, tag_name, margin, indent_text);
    else if (text == "this") tag = parse_this_tag(start, tag_name, margin, indent_text);
    else if (text == "arg" || text == "argument" || text == "param")
        tag = parse_parameter_or_property_tag(start, tag_name, PropertyLikeParseParameter, margin);
    else if (text == "return" || text == "returns") tag = parse_return_tag(tags, start, tag_name, margin, indent_text);
    else if (text == "template") tag = parse_template_tag(start, tag_name, margin, indent_text);
    else if (text == "type") tag = parse_type_tag(tags, start, tag_name, margin, indent_text);
    else if (text == "typedef") tag = parse_typedef_tag(start, tag_name, margin, indent_text);
    else if (text == "callback") tag = parse_callback_tag(start, tag_name, margin, indent_text);
    else if (text == "overload") tag = parse_overload_tag(start, tag_name, margin, indent_text);
    else if (text == "satisfies") tag = parse_satisfies_tag(start, tag_name, margin, indent_text);
    else if (text == "see") tag = parse_see_tag(start, tag_name, margin, indent_text);
    else if (text == "exception" || text == "throws") tag = parse_throws_tag(start, tag_name, margin, indent_text);
    else if (text == "import") tag = parse_import_tag(start, tag_name, margin, indent_text);
    else tag = parse_simple_tag<JSDocUnknownTag>(start, tag_name, margin, indent_text);
    return tag;
}

NodeList* parse_trailing_tag_comments(int pos, int end, int margin, Str indent_text) {
    if (len(indent_text) == 0) margin += end - pos;
    Str initial_margin{};
    if (margin < len(indent_text)) initial_margin = indent_text.from(margin);
    return parse_tag_comments(margin, &initial_margin);
}

NodeList* parse_tag_comments(int indent, Str* initial_margin) {
    auto comments_pos = node_pos();
    auto comments = jsdoc_tag_comments_space;
    jsdoc_tag_comments_space = nullptr;
    auto parts = jsdoc_tag_comments_parts_space;
    jsdoc_tag_comments_parts_space = nullptr;
    int link_end = -1;
    JsdocState state = JsdocStateBeginningOfLine;
    int backtick_count = 0;
    bool in_fenced_code_block = false;
    if (indent < 0) panic(Str("indent must be a natural number"));
    int margin = -1;
    auto push_comment = [&](Str text) {
        if (margin == -1) margin = indent;
        comments.push(text);
        indent += len(text);
    };
    if (initial_margin) {
        if (*initial_margin != "") push_comment(*initial_margin);
        state = JsdocStateSawAsterisk;
    }
    auto tok = token;
    while (true) {
        if (tok != KindBacktickToken && backtick_count > 0) {
            if (backtick_count >= 3) in_fenced_code_block = !in_fenced_code_block;
            backtick_count = 0;
        }
        switch (tok) {
            case KindNewLineTrivia:
                state = JsdocStateBeginningOfLine;
                comments.push(scanner->token_text());
                indent = 0;
                break;
            case KindAtToken:
                if (!in_fenced_code_block && scanner->can_follow_jsdoc_at()) {
                    scanner->reset_pos(scanner->token_end() - 1);
                    goto loop_break;
                }
                state = in_fenced_code_block ? JsdocStateSavingBackticks : JsdocStateSavingComments;
                push_comment(scanner->token_text());
                break;
            case KindEndOfFile: goto loop_break;
            case KindWhitespaceTrivia: {
                if (state == JsdocStateSavingComments || state == JsdocStateSavingBackticks)
                    panic(Str("whitespace shouldn't come from the scanner while saving comment text"));
                auto whitespace = scanner->token_text();
                if (margin > -1 && indent + len(whitespace) > margin) {
                    comments.push(whitespace.from(max<int>(margin - indent, 0)));
                    state = in_fenced_code_block ? JsdocStateSavingBackticks : JsdocStateSavingComments;
                }
                indent += len(whitespace);
                break;
            }
            case KindOpenBraceToken: {
                if (in_fenced_code_block) {
                    state = JsdocStateSavingBackticks;
                    push_comment(scanner->token_text());
                    break;
                }
                state = JsdocStateSavingComments;
                auto comment_end = scanner->token_full_start();
                auto link_start = scanner->token_end() - 1;
                if (auto link = parse_jsdoc_link(link_start)) {
                    int comment_start = link_end > -1 ? link_end : comments_pos;
                    auto text = finish_node_with_end(factory.make<JSDocText>(string_slice_arena.clone(comments)),
                                                     comment_start, comment_end);
                    parts.push(text);
                    parts.push(link);
                    comments = comments.to(0);
                    link_end = scanner->token_end();
                } else {
                    push_comment(scanner->token_text());
                }
                break;
            }
            case KindBacktickToken:
                ++backtick_count;
                state = state == JsdocStateSavingBackticks ? JsdocStateSavingComments : JsdocStateSavingBackticks;
                push_comment(scanner->token_text());
                break;
            case KindJSDocCommentTextToken:
                if (state != JsdocStateSavingBackticks)
                    state = in_fenced_code_block ? JsdocStateSavingBackticks : JsdocStateSavingComments;
                push_comment(scanner->token_value());
                break;
            case KindAsteriskToken:
                if (state == JsdocStateBeginningOfLine) {
                    state = JsdocStateSawAsterisk;
                    indent += 1;
                    break;
                }
                [[fallthrough]];
            default:
                if (state != JsdocStateSavingBackticks)
                    state = in_fenced_code_block ? JsdocStateSavingBackticks : JsdocStateSavingComments;
                push_comment(scanner->token_text());
                break;
        }
        if (state == JsdocStateSavingComments || state == JsdocStateSavingBackticks)
            tok = next_jsdoc_comment_text_token(state == JsdocStateSavingBackticks);
        else tok = next_token_jsdoc();
    }
loop_break:;
    jsdoc_tag_comments_space = comments.to(0);
    comments = remove_leading_newlines(comments);
    comments = remove_trailing_whitespace(comments);
    if (len(comments) > 0) {
        int comment_start = link_end > -1 ? link_end : comments_pos;
        auto text = finish_node(factory.make<JSDocText>(string_slice_arena.clone(comments)), comment_start);
        parts.push(text);
    }
    jsdoc_tag_comments_parts_space = parts.to(0);
    if (len(parts) > 0)
        return new_node_list(new_text_range(comments_pos, scanner->token_end()), node_slice_arena.clone(parts));
    return nullptr;
}

Node* parse_jsdoc_link(int start) {
    auto state = mark();
    auto link_type = parse_jsdoc_link_prefix();
    if (link_type == "") {
        rewind(state);
        return nullptr;
    }
    next_token_jsdoc();
    skip_whitespace();
    auto name = parse_jsdoc_link_name();
    Slice<Str> text{};
    while (token != KindCloseBraceToken && token != KindNewLineTrivia && token != KindEndOfFile) {
        text.push(scanner->token_text());
        next_token_jsdoc();
    }
    Node* create{};
    if (link_type == "link") create = factory.make<JSDocLink>(name, text);
    else if (link_type == "linkcode") create = factory.make<JSDocLinkCode>(name, text);
    else create = factory.make<JSDocLinkPlain>(name, text);
    return finish_node_with_end(create, start, scanner->token_end());
}

Node* parse_jsdoc_link_name() {
    if (token_is_identifier_or_keyword(token)) {
        auto pos = node_pos();
        auto name = parse_identifier_name();
        while (parse_optional(KindDotToken)) {
            Node* right = token == KindPrivateIdentifier ? create_missing_identifier() : parse_identifier_name();
            name = finish_node(factory.make<QualifiedName>(name, right), pos);
        }
        while (token == KindPrivateIdentifier) {
            scanner->re_scan_hash_token();
            next_token_jsdoc();
            name = finish_node(factory.make<QualifiedName>(name, parse_identifier()), pos);
        }
        return name;
    }
    return nullptr;
}

Str parse_jsdoc_link_prefix() {
    skip_whitespace_or_asterisk();
    if (token == KindOpenBraceToken && next_token_jsdoc() == KindAtToken
        && token_is_identifier_or_keyword(next_token_jsdoc()) && is_jsdoc_link_tag(scanner->token_value()))
        return scanner->token_value();
    return "";
}

Node* try_parse_type_expression() {
    skip_whitespace_or_asterisk();
    if (token == KindOpenBraceToken && look_ahead([](Parser* p) { return p->parse_jsdoc_link_prefix() == ""; }))
        return parse_jsdoc_type_expression(false);
    return nullptr;
}

Tup2<Node*, bool> parse_bracket_name_in_property_and_param_tag(PropertyLikeParse target) {
    bool is_bracketed = parse_optional_jsdoc(KindOpenBracketToken);
    if (is_bracketed) skip_whitespace();
    auto is_backquoted = parse_optional_jsdoc(KindBacktickToken);
    auto name = parse_jsdoc_entity_name(target == PropertyLikeParseParameter ? nullptr : Identifier_expected);
    if (is_backquoted) parse_expected_token(KindBacktickToken);
    if (is_bracketed) {
        skip_whitespace();
        if (parse_optional_token(KindEqualsToken)) parse_expression();
        parse_expected(KindCloseBracketToken);
    }
    return {name, is_bracketed};
}

Node* parse_parameter_or_property_tag(int start, Node* tag_name, PropertyLikeParse target, int indent) {
    auto type_expression = try_parse_type_expression();
    auto is_name_first = type_expression == nullptr;
    skip_whitespace_or_asterisk();
    auto [name, is_bracketed] = parse_bracket_name_in_property_and_param_tag(target);
    auto indent_text = skip_whitespace_or_asterisk();
    if (is_name_first) type_expression = try_parse_type_expression();
    auto comment = parse_trailing_tag_comments(start, node_pos(), indent, indent_text);
    if (auto nested_type_literal = parse_nested_type_literal(type_expression, name, target, indent)) {
        type_expression = nested_type_literal;
        is_name_first = true;
    }
    auto kind = target == PropertyLikeParseProperty ? KindJSDocPropertyTag : KindJSDocParameterTag;
    auto result = factory.make_as<JSDocParameterOrPropertyTag>(kind, tag_name, name, is_bracketed, type_expression,
                                                               is_name_first, comment);
    return finish_node(result, start);
}

Node* parse_nested_type_literal(Node* type_expression, Node* name, PropertyLikeParse target, int indent) {
    if (type_expression && is_object_or_object_array_type_reference(type_expression->type())) {
        auto pos = node_pos();
        Slice<Node*> children{};
        while (true) {
            auto state = mark();
            auto child = parse_child_parameter_or_property_tag(target, indent, name);
            if (!child) {
                rewind(state);
                break;
            }
            switch (child->kind) {
                case KindJSDocParameterTag: case KindJSDocPropertyTag: children.push(child); break;
                case KindJSDocTemplateTag:
                    parse_error_at_range(child->tag_name()->loc,
                                         A_JSDoc_template_tag_may_not_follow_a_typedef_callback_or_overload_tag,
                                         nullptr);
                    break;
            }
        }
        if (children != nullptr) {
            auto literal = finish_node(
                factory.make<JSDocTypeLiteral>(children, type_expression->type()->kind == KindArrayType), pos);
            return finish_node(factory.make<JSDocTypeExpression>(literal), pos);
        }
    }
    return nullptr;
}

Node* parse_return_tag(Slice<Node*> previous_tags, int start, Node* tag_name, int indent, Str indent_text) {
    if (Core::some(previous_tags, is_jsdoc_return_tag))
        parse_error_at(tag_name->pos(), scanner->token_start(), X_0_tag_already_specified, Args(tag_name->text()));
    auto type_expression = try_parse_type_expression();
    return finish_node(
        factory.make<JSDocReturnTag>(tag_name, type_expression,
                                     parse_trailing_tag_comments(start, node_pos(), indent, indent_text)),
        start);
}

Node* parse_type_tag(Slice<Node*> previous_tags, int start, Node* tag_name, int indent, Str indent_text) {
    if (Core::some(previous_tags, is_jsdoc_type_tag))
        parse_error_at(tag_name->pos(), scanner->token_start(), X_0_tag_already_specified, Args(tag_name->text()));
    auto type_expression = parse_jsdoc_type_expression(true);
    NodeList* comments = indent != -1 ? parse_trailing_tag_comments(start, node_pos(), indent, indent_text) : nullptr;
    return finish_node(factory.make<JSDocTypeTag>(tag_name, type_expression, comments), start);
}

Node* parse_see_tag(int start, Node* tag_name, int indent, Str indent_text) {
    auto has_name_reference = is_identifier() && !Strings::has_prefix(source_text.from(scanner->token_end()), "://")
        || token == KindOpenBraceToken && look_ahead(call<&Parser::next_token_is_identifier_or_keyword>);
    Node* name_expression = has_name_reference ? parse_jsdoc_name_reference() : nullptr;
    auto comments = parse_trailing_tag_comments(start, node_pos(), indent, indent_text);
    return finish_node(factory.make<JSDocSeeTag>(tag_name, name_expression, comments), start);
}

template <class T> Node* parse_heritage_tag(int start, Node* tag_name, int margin, Str indent_text) {
    auto class_name = parse_jsdoc_heritage_type_reference();
    auto comments = parse_trailing_tag_comments(start, node_pos(), margin, indent_text);
    return finish_node(factory.make<T>(tag_name, class_name, comments), start);
}

Node* parse_satisfies_tag(int start, Node* tag_name, int margin, Str indent_text) {
    auto type_expression = parse_jsdoc_type_expression(false);
    auto comments = parse_trailing_tag_comments(start, node_pos(), margin, indent_text);
    return finish_node(factory.make<JSDocSatisfiesTag>(tag_name, type_expression, comments), start);
}

Node* parse_throws_tag(int start, Node* tag_name, int margin, Str indent_text) {
    auto type_expression = try_parse_type_expression();
    auto comment = parse_trailing_tag_comments(start, node_pos(), margin, indent_text);
    return finish_node(factory.make<JSDocThrowsTag>(tag_name, type_expression, comment), start);
}

Node* parse_import_tag(int start, Node* tag_name, int margin, Str indent_text) {
    auto after_import_tag_pos = scanner->token_full_start();
    Node* identifier = is_identifier() ? parse_identifier() : nullptr;
    auto import_clause = try_parse_import_clause(identifier, after_import_tag_pos, KindTypeKeyword, true);
    auto module_specifier = parse_module_specifier();
    auto attributes = try_parse_import_attributes();
    auto comments = parse_trailing_tag_comments(start, node_pos(), margin, indent_text);
    return finish_node(factory.make<JSDocImportTag>(tag_name, import_clause, module_specifier, attributes, comments),
                       start);
}

Node* parse_jsdoc_heritage_type_reference() {
    auto used_brace = parse_optional(KindOpenBraceToken);
    auto pos = node_pos();
    Node* type_name = parse_jsdoc_identifier_name(Identifier_expected);
    while (parse_optional(KindDotToken)) {
        auto name = parse_jsdoc_identifier_name(Identifier_expected);
        type_name = finish_node(factory.make<QualifiedName>(type_name, name), pos);
    }
    scanner->set_skip_jsdoc_leading_asterisks(true);
    auto type_arguments = parse_type_arguments();
    scanner->set_skip_jsdoc_leading_asterisks(false);
    auto node = finish_node(factory.make<TypeReferenceNode>(type_name, type_arguments), pos);
    if (used_brace) {
        skip_whitespace();
        parse_expected(KindCloseBraceToken);
    }
    return node;
}

template <class T> Node* parse_simple_tag(int start, Node* tag_name, int margin, Str indent_text) {
    return finish_node(factory.make<T>(tag_name, parse_trailing_tag_comments(start, node_pos(), margin, indent_text)),
                       start);
}

Node* parse_this_tag(int start, Node* tag_name, int margin, Str indent_text) {
    auto type_expression = parse_jsdoc_type_expression(true);
    skip_whitespace();
    auto result = factory.make<JSDocThisTag>(tag_name, type_expression,
                                             parse_trailing_tag_comments(start, node_pos(), margin, indent_text));
    return finish_node(result, start);
}

Node* parse_jsdoc_type_name_with_namespace(bool nested) {
    auto start = scanner->token_start();
    if (!token_is_identifier_or_keyword(token)) return nullptr;
    auto type_name_or_namespace_name = parse_jsdoc_identifier_name(nullptr);
    if (parse_optional_jsdoc(KindDotToken)) {
        auto body = parse_jsdoc_type_name_with_namespace(true);
        auto js_doc_namespace_node =
            factory.make<ModuleDeclaration>(nullptr, KindNamespaceKeyword, type_name_or_namespace_name, nullptr, body);
        if (nested) js_doc_namespace_node->flags |= NodeFlagsNestedNamespace;
        return finish_node(js_doc_namespace_node, start);
    }
    if (nested) type_name_or_namespace_name->flags |= NodeFlagsIdentifierIsInJSDocNamespace;
    return type_name_or_namespace_name;
}

Node* parse_typedef_tag(int start, Node* tag_name, int indent, Str indent_text) {
    auto type_expression = try_parse_type_expression();
    skip_whitespace_or_asterisk();
    auto full_name = parse_jsdoc_type_name_with_namespace(false);
    if (!full_name) full_name = parse_jsdoc_identifier_name(Identifier_expected);
    skip_whitespace();
    auto comment = parse_tag_comments(indent, nullptr);
    int end = -1;
    bool has_children = false;
    if (!type_expression || is_object_or_object_array_type_reference(type_expression->type())) {
        Node* child{};
        JSDocTypeTag* child_type_tag{};
        Slice<Node*> jsdoc_property_tags{};
        while (true) {
            auto state = mark();
            child = parse_child_property_tag(indent);
            if (!child) {
                rewind(state);
                break;
            }
            has_children = true;
            switch (child->kind) {
                case KindJSDocTemplateTag:
                    parse_error_at_range(child->tag_name()->loc,
                                         A_JSDoc_template_tag_may_not_follow_a_typedef_callback_or_overload_tag,
                                         nullptr);
                    break;
                case KindJSDocTypeTag: {
                    if (!child_type_tag) {
                        child_type_tag = child->as_jsdoc_type_tag();
                    } else {
                        auto last_error = parse_error_at_current_token(
                            A_JSDoc_typedef_comment_may_not_contain_multiple_type_tags, nullptr);
                        if (last_error) {
                            auto related = new_diagnostic(nullptr, new_text_range(0, 0),
                                                          The_tag_was_first_specified_here, nullptr);
                            last_error->add_related_info(related);
                        }
                    }
                    break;
                }
                default: jsdoc_property_tags.push(child); break;
            }
        }
        if (has_children) {
            auto is_array_type = type_expression && type_expression->type()->kind == KindArrayType;
            auto jsdoc_type_literal = factory.make<JSDocTypeLiteral>(jsdoc_property_tags, is_array_type);
            if (child_type_tag && child_type_tag->type_expression
                && !is_object_or_object_array_type_reference(child_type_tag->type_expression->type())) {
                type_expression = child_type_tag->type_expression;
            } else {
                auto pos = start;
                if (len(jsdoc_property_tags) > 0) pos = jsdoc_property_tags[0]->pos();
                type_expression = finish_node(jsdoc_type_literal, pos);
            }
            end = type_expression->end();
        }
    }
    if (end == -1) {
        if (has_children && type_expression) end = type_expression->end();
        else if (comment) end = node_pos();
        else if (full_name) end = full_name->end();
        else if (type_expression) end = type_expression->end();
        else end = tag_name->end();
    }
    if (!comment) comment = parse_trailing_tag_comments(start, end, indent, indent_text);
    return finish_node_with_end(factory.make<JSDocTypedefTag>(tag_name, type_expression, full_name, comment), start,
                                end);
}

NodeList* parse_callback_tag_parameters(int indent) {
    Node* child{};
    Slice<Node*> parameters{};
    auto pos = node_pos();
    while (true) {
        auto state = mark();
        child = parse_child_parameter_or_property_tag(PropertyLikeParseCallbackParameter, indent, nullptr);
        if (!child) {
            rewind(state);
            break;
        }
        if (child->kind == KindJSDocTemplateTag) {
            parse_error_at_range(child->tag_name()->loc,
                                 A_JSDoc_template_tag_may_not_follow_a_typedef_callback_or_overload_tag, nullptr);
        } else {
            parameters.push(child);
        }
    }
    return new_node_list(new_text_range(pos, node_pos()), parameters);
}

Node* parse_jsdoc_signature(int start, int indent) {
    auto parameters = parse_callback_tag_parameters(indent);
    Node* return_tag{};
    auto state = mark();
    if (parse_optional_jsdoc(KindAtToken)) {
        if (auto tag = parse_tag(nullptr, indent); tag->kind == KindJSDocReturnTag) return_tag = tag;
    }
    if (!return_tag) rewind(state);
    return finish_node(factory.make<JSDocSignature>(nullptr, parameters, return_tag), start);
}

Node* parse_callback_tag(int start, Node* tag_name, int indent, Str indent_text) {
    auto full_name = parse_jsdoc_type_name_with_namespace(false);
    if (!full_name) full_name = parse_jsdoc_identifier_name(Identifier_expected);
    skip_whitespace();
    auto comment = parse_tag_comments(indent, nullptr);
    auto type_expression = parse_jsdoc_signature(node_pos(), indent);
    if (!comment) comment = parse_trailing_tag_comments(start, node_pos(), indent, indent_text);
    int end = comment ? node_pos() : type_expression->end();
    return finish_node_with_end(factory.make<JSDocCallbackTag>(tag_name, type_expression, full_name, comment), start,
                                end);
}

Node* parse_overload_tag(int start, Node* tag_name, int indent, Str indent_text) {
    skip_whitespace();
    auto comment = parse_tag_comments(indent, nullptr);
    auto type_expression = parse_jsdoc_signature(start, indent);
    if (!comment) comment = parse_trailing_tag_comments(start, node_pos(), indent, indent_text);
    int end = comment ? node_pos() : type_expression->end();
    return finish_node_with_end(factory.make<JSDocOverloadTag>(tag_name, type_expression, comment), start, end);
}

Node* parse_child_property_tag(int indent) {
    return parse_child_parameter_or_property_tag(PropertyLikeParseProperty, indent, nullptr);
}

Node* parse_child_parameter_or_property_tag(PropertyLikeParse target, int indent, Node* name) {
    bool can_parse_tag = true;
    bool seen_asterisk = false;
    while (true) {
        switch (next_token_jsdoc()) {
            case KindAtToken: {
                if (can_parse_tag && scanner->can_follow_jsdoc_at()) {
                    auto child = try_parse_child_tag(target, indent);
                    if (child && name && (child->kind == KindJSDocParameterTag || child->kind == KindJSDocPropertyTag)
                        && !node_is_missing(child->name())
                        && (Ast::is_identifier(child->name())
                            || !texts_equal(name, child->name()->as_qualified_name()->left))) {
                        return nullptr;
                    }
                    return child;
                }
                seen_asterisk = false;
                break;
            }
            case KindNewLineTrivia:
                can_parse_tag = true;
                seen_asterisk = false;
                break;
            case KindAsteriskToken:
                if (seen_asterisk) can_parse_tag = false;
                seen_asterisk = true;
                break;
            case KindIdentifier: can_parse_tag = false; break;
            case KindEndOfFile: return nullptr;
        }
    }
}

Node* try_parse_child_tag(PropertyLikeParse target, int indent) {
    if (token != KindAtToken) panic(Str("should only be called when at @"));
    auto start = scanner->token_full_start();
    next_token_jsdoc();
    auto tag_name = parse_jsdoc_identifier_name(Identifier_expected);
    auto indent_text = skip_whitespace_or_asterisk();
    PropertyLikeParse t{};
    auto text = tag_name->text();
    if (text == "type") {
        if (target == PropertyLikeParseProperty) return parse_type_tag(nullptr, start, tag_name, -1, "");
    } else if (text == "prop" || text == "property") {
        t = PropertyLikeParseProperty;
    } else if (text == "arg" || text == "argument" || text == "param") {
        t = PropertyLikeParseParameter | PropertyLikeParseCallbackParameter;
    } else if (text == "template") {
        return parse_template_tag(start, tag_name, indent, indent_text);
    } else if (text == "this") {
        return parse_this_tag(start, tag_name, indent, indent_text);
    } else {
        return nullptr;
    }
    if (!(target & t)) return nullptr;
    return parse_parameter_or_property_tag(start, tag_name, target, indent);
}

Node* parse_template_tag_type_parameter() {
    auto type_parameter_pos = node_pos();
    auto is_bracketed = parse_optional_jsdoc(KindOpenBracketToken);
    if (is_bracketed) skip_whitespace();
    auto modifiers = parse_modifiers_ex(false, true, false);
    auto name = parse_jsdoc_identifier_name(Unexpected_token_A_type_parameter_name_was_expected_without_curly_braces);
    Node* default_type{};
    if (is_bracketed) {
        skip_whitespace();
        parse_expected(KindEqualsToken);
        default_type = do_in_context(NodeFlagsJSDoc, true, call<&Parser::parse_jsdoc_type>);
        parse_expected(KindCloseBracketToken);
    }
    if (node_is_missing(name)) return nullptr;
    return finish_node(factory.make<TypeParameterDeclaration>(modifiers, name, nullptr, nullptr, default_type),
                       type_parameter_pos);
}

NodeList* parse_template_tag_type_parameters() {
    auto type_parameters = create<NodeList>();
    for (bool ok = true; ok; ok = parse_optional_jsdoc(KindCommaToken)) {
        skip_whitespace();
        if (auto node = parse_template_tag_type_parameter()) type_parameters->nodes.push(node);
        skip_whitespace_or_asterisk();
    }
    return type_parameters;
}

Node* parse_template_tag(int start, Node* tag_name, int indent, Str indent_text) {
    Node* constraint = token == KindOpenBraceToken ? parse_jsdoc_type_expression(false) : nullptr;
    auto type_parameters = parse_template_tag_type_parameters();
    auto result = factory.make<JSDocTemplateTag>(tag_name, constraint, type_parameters,
                                                 parse_trailing_tag_comments(start, node_pos(), indent, indent_text));
    return finish_node(result, start);
}

bool parse_optional_jsdoc(Ast::Kind t) {
    if (token == t) {
        next_token_jsdoc();
        return true;
    }
    return false;
}

Node* parse_jsdoc_entity_name(Message* diagnostic_message) {
    Node* entity = parse_jsdoc_identifier_name(diagnostic_message);
    if (parse_optional(KindOpenBracketToken)) parse_expected(KindCloseBracketToken);
    while (parse_optional(KindDotToken)) {
        auto name = parse_jsdoc_identifier_name(Identifier_expected);
        if (parse_optional(KindOpenBracketToken)) parse_expected(KindCloseBracketToken);
        auto pos = entity->pos();
        entity = finish_node(factory.make<QualifiedName>(entity, name), pos);
    }
    return entity;
}

Node* parse_jsdoc_identifier_name(Message* diagnostic_message) {
    if (!token_is_identifier_or_keyword(token)) {
        if (diagnostic_message) parse_error_at_current_token(diagnostic_message, nullptr);
        else if (is_reserved_word(token))
            parse_error_at_current_token(Identifier_expected_0_is_a_reserved_word_that_cannot_be_used_here,
                                         Args(scanner->token_text()));
        return finish_node(new_identifier(""), node_pos());
    }
    auto pos = scanner->token_start();
    auto end = scanner->token_end();
    auto text = scanner->token_value();
    next_token_jsdoc();
    return finish_node_with_end(new_identifier(text), pos, end);
}
