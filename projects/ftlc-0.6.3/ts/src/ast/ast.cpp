// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Ast {
NodeFactory* new_node_factory(NodeFactoryHooks hooks) { return create(NodeFactory{.hooks = hooks}); }

INLINE Node* new_node(Kind kind, Node* n, const NodeFactoryHooks& hooks) {
    n->loc = undefined_text_range();
    n->kind = kind;
    n->flags |= hooks.new_flags;
    return n;
}

INLINE Node* NodeFactory::new_node(Kind kind, Node* n) {
    ++node_count;
    return Ast::new_node(kind, n, hooks);
}

Node* update_node(Node* updated, Node* original, const NodeFactoryHooks& hooks) {
    if (updated != original) {
        updated->flags = original->flags;
        updated->loc = original->loc;
        if (hooks.on_update != nullptr) hooks.on_update(updated, original);
    }
    return updated;
}

Node* clone_node(Node* updated, Node* original, const NodeFactoryHooks& hooks) {
    update_node(updated, original, hooks);
    if (updated != original && hooks.on_clone != nullptr) hooks.on_clone(updated, original);
    return updated;
}

NodeList* NodeFactory::new_node_list(Slice<Node*> nodes) {
    auto list = create<NodeList>();
    list->loc = undefined_text_range();
    list->nodes = nodes;
    return list;
}

bool NodeList::has_trailing_comma() {
    if (len(nodes) == 0) return false;
    return nodes[len(nodes) - 1]->end() < end();
}

NodeList* NodeList::clone(NodeFactory* f) {
    auto result = f->new_node_list(nodes);
    result->loc = loc;
    return result;
}

ModifierList* NodeFactory::new_modifier_list(Slice<Node*> nodes) {
    auto list = create<ModifierList>();
    list->loc = undefined_text_range();
    list->nodes = nodes;
    list->modifier_flags = modifiers_to_flags(nodes);
    return list;
}

ModifierList* ModifierList::clone(NodeFactory* f) {
    auto res = create<ModifierList>();
    res->loc = loc;
    res->nodes = nodes;
    res->modifier_flags = modifier_flags;
    return res;
}

Slice<Node*> Node::decorators() {
    if (!modifiers()) return nullptr;
    return Core::filter<Node*>(modifiers()->nodes, is_decorator);
}

Symbol* Node::symbol() {
    if (auto data = declaration_data()) return data->symbol;
    return nullptr;
}

Symbol* Node::local_symbol() {
    if (auto data = exportable_data()) return data->local_symbol;
    return nullptr;
}

SymbolMap* Node::locals() {
    if (auto data = locals_container_data()) return data->locals;
    return nullptr;
}

Node* Node::body() {
    if (auto data = body_data()) return data->body;
    return nullptr;
}

Str Node::other_text() {
    switch (kind) {
        case KindPrivateIdentifier: return as_private_identifier()->text;
        case KindStringLiteral: return as_string_literal()->LiteralLikeNodeBase::text;
        case KindNumericLiteral: return as_numeric_literal()->LiteralLikeNodeBase::text;
        case KindBigIntLiteral: return as_big_int_literal()->LiteralLikeNodeBase::text;
        case KindMetaProperty: return as_meta_property()->name()->text();
        case KindNoSubstitutionTemplateLiteral: return as_no_substitution_template_literal()->LiteralLikeNodeBase::text;
        case KindTemplateHead: return as_template_head()->LiteralLikeNodeBase::text;
        case KindTemplateMiddle: return as_template_middle()->LiteralLikeNodeBase::text;
        case KindTemplateTail: return as_template_tail()->LiteralLikeNodeBase::text;
        case KindJsxNamespacedName:
            return as_jsx_namespaced_name()->namespace_->text() + ":" + as_jsx_namespaced_name()->name_->text();
        case KindRegularExpressionLiteral: return as_regular_expression_literal()->LiteralLikeNodeBase::text;
        case KindJSDocText: return Strings::join(as_jsdoc_text()->text_, "");
        case KindJSDocLink: return Strings::join(as_jsdoc_link()->text_, "");
        case KindJSDocLinkCode: return Strings::join(as_jsdoc_link_code()->text_, "");
        case KindJSDocLinkPlain: return Strings::join(as_jsdoc_link_plain()->text_, "");
    }
    panic(Fmt::sprintf("Unhandled case in Node.Text: %s", Args(kind)));
}

bool Node::can_have_statements() {
    return is_any<KindSourceFile, KindBlock, KindModuleBlock, KindCaseClause, KindDefaultClause>(kind);
}

ModifierFlags Node::modifier_flags() {
    if (auto modifiers = this->modifiers()) return modifiers->modifier_flags;
    return ModifierFlagsNone;
}

Slice<Node*> Node::modifier_nodes() {
    if (auto modifiers = this->modifiers()) return modifiers->nodes;
    return nullptr;
}

Node* Node::property_name_or_name() {
    auto name = property_name();
    if (!name) name = this->name();
    return name;
}

bool Node::is_type_only() {
    switch (kind) {
        case KindImportEqualsDeclaration: return as_import_equals_declaration()->is_type_only;
        case KindImportSpecifier: return as_import_specifier()->is_type_only;
        case KindImportClause: return as_import_clause()->phase_modifier == KindTypeKeyword;
        case KindExportDeclaration: return as_export_declaration()->is_type_only;
        case KindExportSpecifier: return as_export_specifier()->is_type_only;
    }
    return false;
}

bool is_write_only_access(Node* node) { return access_kind(node) == AccessKindWrite; }
bool is_write_access(Node* node) { return access_kind(node) != AccessKindRead; }

AccessKind access_kind(Node* node) {
    auto parent = node->parent;
    if (!parent) return AccessKindRead;
    switch (parent->kind) {
        case KindParenthesizedExpression: return access_kind(parent);
        case KindPrefixUnaryExpression: case KindPostfixUnaryExpression:
            return is_increment_or_decrement(parent) ? AccessKindReadWrite : AccessKindRead;
        case KindBinaryExpression: {
            if (parent->as_binary_expression()->left == node) {
                auto operator_ = parent->as_binary_expression()->operator_token;
                if (is_assignment_operator(operator_->kind)) {
                    if (operator_->kind == KindEqualsToken) return AccessKindWrite;
                    return AccessKindReadWrite;
                }
            }
            return AccessKindRead;
        }
        case KindPropertyAccessExpression:
            if (parent->as_property_access_expression()->name() != node) return AccessKindRead;
            return access_kind(parent);
        case KindPropertyAssignment: {
            auto parent_access = access_kind(parent->parent);
            if (node == parent->as_property_assignment()->name()) return reverse_access_kind(parent_access);
            return parent_access;
        }
        case KindShorthandPropertyAssignment:
            if (node == parent->as_shorthand_property_assignment()->object_assignment_initializer)
                return AccessKindRead;
            return access_kind(parent->parent);
        case KindArrayLiteralExpression: return access_kind(parent);
        case KindForInStatement: case KindForOfStatement:
            if (node == parent->as_for_in_or_of_statement()->initializer) return AccessKindWrite;
            return AccessKindRead;
        default: return AccessKindRead;
    }
}

AccessKind reverse_access_kind(AccessKind a) {
    switch (a) {
        case AccessKindRead: return AccessKindWrite;
        case AccessKindWrite: return AccessKindRead;
        case AccessKindReadWrite: return AccessKindReadWrite;
    }
    panic(Str("Unhandled case in reverseAccessKind"));
}

bool is_declaration_node(Node* node) { return node->declaration_data() != nullptr; }
bool is_locals_container(Node* node) { return node->locals_container_data() != nullptr; }

Slice<Node*> Node::jsdoc(SourceFile* file) {
    if (!(flags & NodeFlagsHasJSDoc)) return nullptr;
    if (!file) {
        file = get_source_file_of_node(this);
        if (!file) return nullptr;
    }
    if (file->has_lazy_jsdoc) return file->resolve_jsdoc(this);
    return file->jsdoc_cache[this];
}

Slice<Node*> Node::eager_jsdoc(SourceFile* file) {
    if (!(flags & NodeFlagsHasJSDoc)) return nullptr;
    if (!file) {
        file = get_source_file_of_node(this);
        if (!file) return nullptr;
    }
    if (file->has_lazy_jsdoc) {
        file->jsdoc_mu.r_lock();
        auto jsdocs = file->jsdoc_cache[this];
        file->jsdoc_mu.r_unlock();
        return jsdocs;
    }
    return file->jsdoc_cache[this];
}

bool is_type_or_js_type_alias_declaration(Node* node) {
    return node->kind == KindTypeAliasDeclaration || node->kind == KindJSTypeAliasDeclaration;
}

bool is_import_declaration_or_js_import_declaration(Node* node) {
    return node->kind == KindImportDeclaration || node->kind == KindJSImportDeclaration;
}

Tup2<ModuleKind, bool> Node::get_resolution_mode_override(
    Node* node, Func<bool(Node*, Message*, Slice<Any>)> grammar_error_on_node) {
    if (!node) return {ResolutionModeNone, false};
    auto attributes = node->as_import_attributes()->attributes;
    auto attribute2 = Core::find<Node*>(
        attributes->nodes, [&](Node* attribute) { return attribute->name()->text() == "resolution-mode"; });
    if (!attribute2) return {ResolutionModeNone, false};
    auto elem = attribute2->as_import_attribute();
    if (!is_string_literal_like(elem->value)) return {ResolutionModeNone, false};
    if (elem->value->text() != "import" && elem->value->text() != "require") {
        if (grammar_error_on_node != nullptr)
            grammar_error_on_node(elem->value, X_resolution_mode_should_be_either_require_or_import, nullptr);
        return {ResolutionModeNone, false};
    }
    if (elem->value->text() == "import") return {ResolutionModeESM, true};
    else return {ModuleKindCommonJS, true};
}

Node* NodeFactory::new_source_file(SourceFileParseOptions opts, Str text, NodeList* statements,
                                   Node* end_of_file_token) {
    auto data = make<SourceFile>(statements, end_of_file_token)->as_source_file();
    data->file_name_ = opts.file_name;
    data->parse_options_ = opts;
    data->text_ = text;
    return data;
}

Slice<Node*> SourceFile::resolve_jsdoc(Node* n) {
    jsdoc_mu.r_lock();
    if (auto [jsdocs, ok] = jsdoc_cache.find(n); ok) {
        jsdoc_mu.r_unlock();
        return jsdocs;
    }
    jsdoc_mu.r_unlock();
    jsdoc_mu.lock();
    Defer unlock([&] { jsdoc_mu.unlock(); });
    if (auto [jsdocs, ok] = jsdoc_cache.find(n); ok) return jsdocs;
    auto jsdocs = Parser::parse_jsdoc_for_node(this, n);
    if (jsdoc_cache == nullptr) jsdoc_cache = make_map<Node*, Slice<Node*>>();
    jsdoc_cache.set(n, jsdocs);
    return jsdocs;
}

Slice<TextPos> SourceFile::ecma_line_map() {
    Later unlock;
    ecma_line_map_mu.r_lock();
    auto line_map = ecma_line_map_;
    ecma_line_map_mu.r_unlock();
    if (line_map == nullptr) {
        ecma_line_map_mu.lock();
        unlock.set([=, this]() mutable { ecma_line_map_mu.unlock(); });
        line_map = ecma_line_map_;
        if (line_map == nullptr) {
            line_map = compute_ecma_line_starts(text());
            ecma_line_map_ = line_map;
        }
    }
    return line_map;
}

void SourceFile::bind_once(Func<void()> bind) {
    bind_once_.run([&]() {
        bind();
        is_bound_.store(true);
    });
}

CommentRange NodeFactory::new_comment_range(Kind kind, int pos, int end) {
    return init<CommentRange>([&](CommentRange& o_) {
        static_cast<TextRange&>(o_) = new_text_range(pos, end);
        o_.kind = kind;
    });
}

Node* NodeFactory::new_token(Kind kind) {
    if (!is_token_kind(kind)) panic(Str("Invalid token kind"));
#define N(K, T) \
    case Kind##K: return new_node(kind, create<T>());
    switch (kind) {
        LEAVES(N)
        default: return new_node(kind, create<Token>());
    }
#undef N
}

INLINE Node* NodeFactory::new_string_literal(Str text, TokenFlags token_flags) {
    return make<StringLiteral>(text, token_flags & TokenFlagsStringLiteralFlags);
}

Node* NodeFactory::new_numeric_literal(Str text, TokenFlags token_flags) {
    return make<NumericLiteral>(text, token_flags & TokenFlagsNumericLiteralFlags);
}

bool Node::for_each_child(Visitor v) {
    if (UNLIKELY((flags & NodeFlagsLazy) != NodeFlags(0))) {
        if (building) return false;
        build(symbol());
    }
    return each_child_of_node(this, v);
}

Node* Node::clone(NodeFactory* f) {
#define N(K, T) \
    case Kind##K: return clone_fields(static_cast<Ast::T*>(this), f);
    switch (kind) {
        NODES(N)
        LEAVES(N)
        default: return clone_fields(static_cast<Token*>(this), f);
    }
#undef N
}

bool is_literal_kind(Kind kind) { return kind >= KindFirstLiteralToken && kind <= KindLastLiteralToken; }

bool is_modifier_kind(Kind kind) {
    return is_any<KindAbstractKeyword, KindAccessorKeyword, KindAsyncKeyword, KindConstKeyword, KindDeclareKeyword,
                  KindDefaultKeyword, KindExportKeyword, KindInKeyword, KindPrivateKeyword, KindProtectedKeyword,
                  KindPublicKeyword, KindReadonlyKeyword, KindOutKeyword, KindOverrideKeyword, KindStaticKeyword>(kind);
}

bool is_token_kind(Kind kind) { return kind >= KindFirstToken && kind <= KindLastToken; }

bool is_assignment_operator(Kind kind) {
    return is_any<KindEqualsToken, KindPlusEqualsToken, KindMinusEqualsToken, KindAsteriskAsteriskEqualsToken,
                  KindAsteriskEqualsToken, KindSlashEqualsToken, KindPercentEqualsToken, KindAmpersandEqualsToken,
                  KindBarEqualsToken, KindCaretEqualsToken, KindLessThanLessThanEqualsToken,
                  KindGreaterThanGreaterThanGreaterThanEqualsToken, KindGreaterThanGreaterThanEqualsToken,
                  KindBarBarEqualsToken, KindAmpersandAmpersandEqualsToken, KindQuestionQuestionEqualsToken>(kind);
}

bool is_logical_or_coalescing_assignment_operator(Kind kind) {
    return is_any<KindAmpersandAmpersandEqualsToken, KindBarBarEqualsToken, KindQuestionQuestionEqualsToken>(kind);
}

Node* new_flow_switch_clause_data(Node* switch_statement, int clause_start, int clause_end) {
    auto node = create<FlowSwitchClauseData>();
    node->switch_statement = switch_statement;
    node->clause_start = i32(clause_start);
    node->clause_end = i32(clause_end);
    return new_node(KindFlowSwitchClauseData, node->as_node(), NodeFactoryHooks{});
}

Node* new_flow_reduce_label_data(FlowNode* target, FlowList* antecedents) {
    auto node = create<FlowReduceLabelData>();
    node->target = target;
    node->antecedents = antecedents;
    return new_node(KindFlowReduceLabelData, node->as_node(), NodeFactoryHooks{});
}
NodeVisitor* get_deep_clone_visitor(NodeFactory* f, bool synthetic_location);

struct NodeVisitor {
    Func<Node*(Node*)> on_node{};
    P<NodeFactory> factory{};
    NodeVisitorHooks hooks{};
    Node* visit_node(Node* node) { return node ? on_node(node) : nullptr; }

    template <class List> List* visit_nodes(List* nodes) {
        if (!nodes) return nullptr;
        Slice<Node*> result{};
        bool changed{};
        for (int i = 0; i < len(nodes->nodes); ++i) {
            Node *node = nodes->nodes[i], *visited = on_node(node);
            if (visited != node && !changed) {
                changed = true;
                result = Slices::clone(Slice<Node*>(nodes->nodes).to(i));
            }
            if (changed && visited) result.push(visited);
        }
        if (!changed) return nodes;
        List* list;
        if constexpr (std::is_same_v<List, ModifierList>) list = factory->new_modifier_list(result);
        else list = factory->new_node_list(result);
        list->loc = nodes->loc;
        return list;
    }

    Node* visit_each_child(Node* node) { return node ? node->visit_each_child(this) : nullptr; }

    Node* visit(Node* node) { return hooks.visit_node != nullptr ? hooks.visit_node(node, this) : visit_node(node); }

    NodeList* visit(NodeList* nodes) {
        return hooks.visit_nodes != nullptr ? hooks.visit_nodes(nodes, this) : visit_nodes(nodes);
    }

    ModifierList* visit(ModifierList* nodes) {
        return hooks.visit_modifiers != nullptr ? hooks.visit_modifiers(nodes, this) : visit_nodes(nodes);
    }

    Slice<Node*> visit(Slice<Node*> nodes) {
        return same_map(nodes, [&](Node* n) -> Node* { return visit(n); });
    }
};

NodeVisitor* new_node_visitor(Func<Node*(Node*)> visit, NodeFactory* factory, NodeVisitorHooks hooks) {
    if (!factory) factory = create<NodeFactory>();
    return create(NodeVisitor{.on_node = visit, .factory = factory, .hooks = hooks});
}

NodeVisitor* get_deep_clone_visitor(NodeFactory* f, bool synthetic_location) {
    NodeVisitor*& visitor = *create<NodeVisitor*>();
    visitor = new_node_visitor(
        own([=, &visitor](Node* node) mutable -> Node* {
            if (auto visited = visitor->visit_each_child(node); visited != node) {
                if (synthetic_location) visited->loc = new_text_range(-1, -1);
                return visited;
            }
            auto c = node->clone(f);
            if (synthetic_location) c->loc = new_text_range(-1, -1);
            return c;
        }),
        f,
        NodeVisitorHooks{.visit_nodes = own([=](NodeList* nodes, NodeVisitor* v) mutable -> NodeList* {
                             if (!nodes) return nullptr;
                             auto visited = v->visit_nodes(nodes);
                             NodeList* new_list = visited != nodes ? visited : nodes->clone(v->factory);
                             if (synthetic_location) {
                                 new_list->loc = new_text_range(-1, -1);
                                 if (nodes->has_trailing_comma())
                                     new_list->nodes[len(new_list->nodes) - 1]->loc = new_text_range(-2, -2);
                             }
                             return new_list;
                         }),
                         .visit_modifiers = own([=](ModifierList* nodes, NodeVisitor* v) mutable -> ModifierList* {
                             if (!nodes) return nullptr;
                             auto visited = v->visit_nodes(nodes);
                             ModifierList* new_list = visited != nodes ? visited : nodes->clone(v->factory);
                             if (synthetic_location) {
                                 new_list->loc = new_text_range(-1, -1);
                                 if (nodes->has_trailing_comma())
                                     new_list->nodes[len(new_list->nodes) - 1]->loc = new_text_range(-2, -2);
                             }
                             return new_list;
                         })});
    return visitor;
}

Node* NodeFactory::deep_clone_reparse(Node* node) {
    if (node) {
        node = get_deep_clone_visitor(this, false)->visit_node(node);
        set_parent_in_children(node);
        node->flags |= NodeFlagsReparsed;
    }
    return node;
}

ModifierList* NodeFactory::deep_clone_reparse_modifiers(ModifierList* modifiers) {
    return get_deep_clone_visitor(this, false)->visit_nodes(modifiers);
}

Node* Node::visit_each_child(NodeVisitor* v) {
#define N(K, T) \
    case Kind##K: return visit_children(static_cast<Ast::T*>(this), v);
    switch (kind) {
        NODES(N)
        default: return this;
    }
#undef N
}

}
