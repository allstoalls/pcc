// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Printer {
EmitContext* new_emit_context() {
    auto c = create<EmitContext>();
    auto remember = own([=](Node* node, Node* original) { c->set_original(node, original); });
    c->factory = new_node_factory(
        NodeFactoryHooks{.new_flags = NodeFlagsSynthesized, .on_update = remember, .on_clone = remember});
    return c;
}

void EmitContext::set_original(Node* node, Node* original, bool allow_overwrite) {
    if (original == nullptr) panic(Str("the original of a node is missing"));
    if (this->original_ == nullptr) this->original_ = make_map<Node*, Node*>();
    auto& known = this->original_.ref(node);
    if (known) {
        if (!allow_overwrite && known != original) panic(Str("a node cannot have two originals"));
        known = original;
        return;
    }
    known = original;
    if (verbatim.has(original)) verbatim.add(node);
    if (auto [type_arguments, ok] = display.find(original); ok) display.set(node, type_arguments);
}

Node* EmitContext::most_original(Node* node) {
    while (node) {
        auto original = this->original(node);
        if (!original) break;
        node = original;
    }
    return node;
}

void write_utf16_escape(Strings::Builder* b, rune c) {
    auto digits = Strings::to_upper(Strconv::format_uint(u64(c), 16));
    b->write_string("\\u");
    for (auto i = len(digits); i < 4; ++i) b->write_byte('0');
    b->write_string(digits);
}

char short_escape(rune c) {
    switch (c) {
        case '\t': return 't'; case '\v': return 'v'; case '\f': return 'f'; case '\b': return 'b';
        case '\r': return 'r'; case '\n': return 'n';
        case '\\': case '"': case '\'': case '`': case '$': return char(c); default: return 0;
    }
}

void escape_string(Str s, char quote, bool non_ascii, Strings::Builder* b) {
    int written = 0;
    int size = 0;
    for (int i = 0; i < len(s); i += size) {
        rune c{};
        tie(c, size) = StringUtil::decode_js_string_rune(s.from(i));
        auto next = i + size < len(s) ? s[i + size] : '\0';
        auto is_surrogate = c >= 0xD800 && c <= 0xDFFF;
        auto is_line_end = c == 0x2028 || c == 0x2029 || c == 0x85;
        auto is_control = c <= 0x1f && !(c == '\n' && quote == '`');
        if (!is_surrogate && !is_line_end && !is_control && !(c == Utf8::rune_error && size == 1) && c != '\\'
            && c != rune(quote) && !(c == '$' && quote == '`' && next == '{') && !(non_ascii && c > 0x7f)) {
            continue;
        }
        b->write_string(s.sub(written, i));
        if (c == 0) {
            b->write_string(StringUtil::is_digit(rune(next)) ? Str("\\x00") : Str("\\0"));
        } else if (auto letter = short_escape(c); letter) {
            b->write_byte('\\');
            b->write_byte(letter);
            if (c == '\r' && next == '\n' && quote == '`') {
                b->write_string("\\n");
                ++size;
            }
        } else if (c > 0xffff) {
            write_utf16_escape(b, ((c - 0x10000) >> 10) + 0xD800);
            write_utf16_escape(b, ((c - 0x10000) & 0x3ff) + 0xDC00);
        } else {
            write_utf16_escape(b, c);
        }
        written = i + size;
    }
    b->write_string(s.from(written));
}

Str escape_string(Str s, char quote) {
    Strings::Builder b{};
    escape_string(s, quote, false, &b);
    return b.string();
}

struct TypePrinter {
    EmitContext* context{};
    SourceFile* file{};
    bool verbatim{};
    bool in_extends{};
    Str line{};
    Strings::Builder out{};
    void write(Str text) { out.write_string(text); }
    void write(const char* text) { out.write_string(Str(text, int(strlen(text)))); }
    void token(Node* node) {
        if (node) write(Scanner::token_to_string(node->kind));
    }
    template <class F> void list(NodeList* nodes, Str separator, F print) {
        for (int i = 0; nodes && i < len(nodes->nodes); ++i) {
            if (i) write(separator);
            print(nodes->nodes[i]);
        }
    }
    void modifiers(ModifierList* modifiers) {
        if (!modifiers) return;
        for (Node* m : modifiers->nodes) {
            if (!is_modifier(m)) continue;
            token(m);
            write(" ");
        }
    }
    void literal(Node* node);
    void name(Node* node);
    void expression(Node* node);
    void binding_element(Node* node);
    void type_parameter(Node* node);
    void type_arguments(NodeList* nodes);
    void parameter(Node* node);
    void signature(Node* node, bool arrow);
    void member(Node* node);
    void import_attributes(ImportAttributes* node);
    void mapped_type(MappedTypeNode* node);
    void type(Node* node, TypePrecedence precedence);
    void type(Node* node) { type_in(node, false); }
    void type_in(Node* node, bool extends) {
        auto saved = in_extends;
        in_extends = extends;
        type(node, TypePrecedenceLowest);
        in_extends = saved;
    }
    void type_annotation(Node* node) {
        if (!node) return;
        write(": ");
        type(node);
    }
    void print(Node* node);
};

void TypePrinter::literal(Node* node) {
    auto escape = !verbatim && !context->verbatim.has(node);
    if (file && node->parent && !node_is_synthesized(node) && node->kind != KindBigIntLiteral
        && !(is_numeric_literal(node)
             && (node->as_numeric_literal()->token_flags & (TokenFlagsIsInvalid | TokenFlagsContainsSeparator))))
        return write(Scanner::get_source_text_of_node_from_source_file(file, node, false));
    auto text = node->text();
    switch (node->kind) {
        case KindStringLiteral: {
            auto quote = (node->as_string_literal()->token_flags & TokenFlagsSingleQuote) ? '\'' : '"';
            out.write_byte(quote);
            escape_string(text, quote, escape, &out);
            return out.write_byte(quote);
        }
        case KindNoSubstitutionTemplateLiteral: case KindTemplateHead: case KindTemplateMiddle: case KindTemplateTail: {
            auto raw = node->template_literal_like_data()->raw_text;
            write(node->kind == KindTemplateMiddle || node->kind == KindTemplateTail ? "}" : "`");
            if (raw != "") write(raw);
            else escape_string(text, '`', escape, &out);
            return write(node->kind == KindTemplateHead || node->kind == KindTemplateMiddle ? "${" : "`");
        }
        default: write(text);
    }
}

void TypePrinter::name(Node* node) {
    switch (node->kind) {
        case KindIdentifier: case KindPrivateIdentifier:
            if (file && node->parent && !node_is_synthesized(node) && get_source_file_of_node(node) == file)
                write(Scanner::get_source_text_of_node_from_source_file(file, node, false));
            else write(node->text());
            return type_arguments(context->display[node]);
        case KindQualifiedName:
            name(node->as_qualified_name()->left);
            write(".");
            return name(node->as_qualified_name()->right);
        case KindComputedPropertyName:
            write("[");
            expression(node->expression());
            return write("]");
        case KindObjectBindingPattern: case KindArrayBindingPattern: {
            auto is_object = node->kind == KindObjectBindingPattern;
            auto elements = node->as_binding_pattern()->elements;
            auto is_empty = len(elements->nodes) == 0;
            write(!is_object ? "[" : is_empty ? "{" : "{ ");
            list(elements, ", ", [&](Node* n) { binding_element(n); });
            if (!is_empty
                && (context->most_original(node)->element_list()->has_trailing_comma()
                    || !elements->nodes[len(elements->nodes) - 1]->name()))
                write(",");
            return write(!is_object ? "]" : is_empty ? "}" : " }");
        }
        default: literal(node);
    }
}

void TypePrinter::binding_element(Node* node) {
    auto element = node->as_binding_element();
    token(element->dot_dot_dot_token);
    if (element->property_name) {
        name(element->property_name);
        write(": ");
    }
    if (element->name()) name(element->name());
}

void TypePrinter::expression(Node* node) {
    switch (node->kind) {
        case KindTrueKeyword: case KindFalseKeyword: case KindNullKeyword: case KindThisKeyword: return token(node);
        case KindIdentifier: case KindPrivateIdentifier: return name(node);
        case KindStringLiteral: case KindNumericLiteral: case KindBigIntLiteral:
        case KindNoSubstitutionTemplateLiteral: return literal(node);
        case KindPropertyAccessExpression:
            expression(node->expression());
            write(node->question_dot_token() ? "?." : ".");
            return name(node->name());
        case KindElementAccessExpression:
            expression(node->expression());
            token(node->question_dot_token());
            write("[");
            expression(node->as_element_access_expression()->argument_expression);
            return write("]");
        case KindPrefixUnaryExpression:
            write(Scanner::token_to_string(node->as_prefix_unary_expression()->operator_));
            return expression(node->as_prefix_unary_expression()->operand);
        default:
            write(
                Scanner::get_text_of_node(context->most_original(node)));
    }
}

void TypePrinter::type_parameter(Node* node) {
    auto p = node->as_type_parameter_declaration();
    modifiers(p->ModifiersBase::modifiers());
    name(p->name());
    if (p->constraint) {
        write(" extends ");
        type(p->constraint);
    }
    if (p->default_type) {
        write(" = ");
        type(p->default_type);
    }
}

void TypePrinter::type_arguments(NodeList* nodes) {
    if (!nodes || len(nodes->nodes) == 0) return;
    write("<");
    list(nodes, ", ", [&](Node* n) { is_type_parameter_declaration(n) ? type_parameter(n) : type(n); });
    write(">");
}

void TypePrinter::parameter(Node* node) {
    auto p = node->as_parameter_declaration();
    modifiers(p->ModifiersBase::modifiers());
    token(p->dot_dot_dot_token);
    name(p->name());
    token(p->question_token);
    type_annotation(p->type);
}

void TypePrinter::signature(Node* node, bool arrow) {
    auto n = node->function_like_data();
    auto arguments = context->display[node];
    type_arguments(arguments ? arguments : +n->type_parameters);
    auto is_index = is_index_signature_declaration(node);
    write(is_index ? "[" : "(");
    list(n->parameters, ", ", [&](Node* p) { parameter(p); });
    write(is_index ? "]" : ")");
    if (!arrow) return type_annotation(n->type);
    write(" ");
    if (!n->type) return;
    write("=> ");
    auto is_constrained_infer = in_extends && is_infer_type_node(n->type)
        && n->type->as_infer_type_node()->type_parameter->as_type_parameter_declaration()->constraint;
    type(n->type, is_constrained_infer ? TypePrecedenceHighest : TypePrecedenceLowest);
}

void TypePrinter::member(Node* node) {
    modifiers(node->modifiers());
    switch (node->kind) {
        case KindPropertySignature:
            name(node->name());
            token(node->postfix_token());
            return type_annotation(node->type());
        case KindMethodSignature:
            name(node->name());
            token(node->postfix_token());
            break;
        case KindConstructSignature: write("new "); break;
        case KindGetAccessor: case KindSetAccessor:
            write(node->kind == KindGetAccessor ? "get " : "set ");
            name(node->name());
            break;
    }
    signature(node, false);
}

void TypePrinter::import_attributes(ImportAttributes* node) {
    write(node->token == KindAssertKeyword ? ", { assert: {" : ", { with: {");
    if (len(node->attributes->nodes) > 0) write(" ");
    list(node->attributes, ", ", [&](Node* n) {
        name(n->name());
        write(": ");
        expression(n->as_import_attribute()->value);
    });
    if (len(node->attributes->nodes) > 0) write(" ");
    write("} }");
}

void TypePrinter::mapped_type(MappedTypeNode* node) {
    write("{ ");
    if (node->readonly_token) {
        token(node->readonly_token);
        write(node->readonly_token->kind == KindReadonlyKeyword ? " " : "readonly ");
    }
    auto p = node->type_parameter->as_type_parameter_declaration();
    write("[");
    name(p->name());
    write(" in ");
    type(p->constraint);
    if (node->name_type) {
        write(" as ");
        type(node->name_type);
    }
    write("]");
    if (node->question_token) {
        token(node->question_token);
        if (node->question_token->kind != KindQuestionToken) write("?");
    }
    type_annotation(node->type);
    write("; }");
}

void TypePrinter::type(Node* node, TypePrecedence precedence) {
    if (in_extends && precedence <= TypePrecedenceConditional) precedence = TypePrecedenceFunction;
    auto saved_in_extends = in_extends;
    auto parens = get_type_node_precedence(node) < precedence;
    if (parens) {
        in_extends = false;
        write("(");
    }
    auto postfix_operand = [&](Node* operand) {
        auto is_source_query = is_parse_tree_node(node) && operand->kind == KindTypeQuery;
        type(operand, is_source_query ? TypePrecedenceTypeOperator : TypePrecedencePostfix);
    };
    switch (node->kind) {
        case KindTypePredicate: {
            auto n = node->as_type_predicate_node();
            if (n->asserts_modifier) write("asserts ");
            if (n->parameter_name->kind == KindIdentifier) name(n->parameter_name);
            else write("this");
            if (n->type) {
                write(" is ");
                type(n->type);
            }
            break;
        }
        case KindTypeReference:
            name(node->as_type_reference_node()->type_name);
            type_arguments(node->type_argument_list());
            break;
        case KindConstructorType:
            modifiers(node->modifiers());
            write("new ");
            signature(node, true);
            break;
        case KindFunctionType: signature(node, true); break;
        case KindTypeQuery:
            write("typeof ");
            name(node->as_type_query_node()->expr_name);
            type_arguments(node->type_argument_list());
            break;
        case KindTypeLiteral: {
            auto members = node->as_type_literal_node()->members;
            if (len(members->nodes) == 0) {
                write("{}");
                break;
            }
            auto outer = line;
            if (line.n) line = line + "    ";
            write(line.n ? "{" + line : Str("{ "));
            list(members, line.n ? line : Str(" "), [&](Node* n) {
                member(n);
                write(";");
            });
            line = outer;
            write(line.n ? line + "}" : Str(" }"));
            break;
        }
        case KindArrayType:
            postfix_operand(node->as_array_type_node()->element_type);
            write("[]");
            break;
        case KindTupleType:
            write("[");
            list(node->as_tuple_type_node()->elements, ", ", [&](Node* n) { type(n); });
            write("]");
            break;
        case KindOptionalType:
            postfix_operand(node->as_optional_type_node()->type);
            write("?");
            break;
        case KindRestType:
            write("...");
            type(node->as_rest_type_node()->type);
            break;
        case KindNamedTupleMember: {
            auto n = node->as_named_tuple_member();
            token(n->dot_dot_dot_token);
            name(n->name());
            token(n->question_token);
            type_annotation(n->type);
            break;
        }
        case KindUnionType:
            list(node->as_union_type_node()->types, " | ", [&](Node* n) { type(n, TypePrecedenceTypeOperator); });
            break;
        case KindIntersectionType:
            list(node->as_intersection_type_node()->types, " & ",
                 [&](Node* n) { type(n, TypePrecedenceTypeOperator); });
            break;
        case KindConditionalType: {
            auto n = node->as_conditional_type_node();
            type(n->check_type, TypePrecedenceUnion);
            write(" extends ");
            type_in(n->extends_type, true);
            write(" ? ");
            type(n->true_type);
            write(" : ");
            type(n->false_type);
            break;
        }
        case KindInferType: {
            auto p = node->as_infer_type_node()->type_parameter->as_type_parameter_declaration();
            write("infer ");
            name(p->name());
            if (p->constraint) {
                write(" extends ");
                type_in(p->constraint, true);
            }
            break;
        }
        case KindParenthesizedType:
            write("(");
            type(node->type());
            write(")");
            break;
        case KindThisType: write("this"); break;
        case KindTypeOperator: {
            auto n = node->as_type_operator_node();
            write(Scanner::token_to_string(n->operator_));
            write(" ");
            type(n->type, n->operator_ == KindReadonlyKeyword ? TypePrecedencePostfix : TypePrecedenceTypeOperator);
            break;
        }
        case KindIndexedAccessType:
            postfix_operand(node->as_indexed_access_type_node()->object_type);
            write("[");
            type(node->as_indexed_access_type_node()->index_type);
            write("]");
            break;
        case KindMappedType: mapped_type(node->as_mapped_type_node()); break;
        case KindLiteralType: expression(node->as_literal_type_node()->literal); break;
        case KindTemplateLiteralType:
            literal(node->as_template_literal_type_node()->head);
            list(node->as_template_literal_type_node()->template_spans, "", [&](Node* n) {
                type(n->type());
                literal(n->as_template_literal_type_span()->literal);
            });
            break;
        case KindImportType: {
            auto n = node->as_import_type_node();
            write(n->is_type_of ? "typeof import(" : "import(");
            type(n->argument);
            if (n->attributes) import_attributes(n->attributes->as_import_attributes());
            write(")");
            if (n->qualifier) {
                write(".");
                name(n->qualifier);
            }
            type_arguments(node->type_argument_list());
            break;
        }
        default: token(node);
    }
    if (parens) write(")");
    in_extends = saved_in_extends;
}

void TypePrinter::print(Node* node) {
    switch (node->kind) {
        case KindIdentifier: case KindPrivateIdentifier: case KindQualifiedName:
        case KindComputedPropertyName: return name(node); case KindTypeParameter: return type_parameter(node);
        case KindParameter: return parameter(node);
        case KindIndexSignature: case KindCallSignature: case KindConstructSignature: return member(node);
        default: is_type_node(node) ? type(node) : expression(node);
    }
}

}
