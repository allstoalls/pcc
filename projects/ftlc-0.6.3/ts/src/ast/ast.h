// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Ast {
struct NodeVisitorHooks {
    Func<Node*(Node*, NodeVisitor*)> visit_node{};
    Func<NodeList*(NodeList*, NodeVisitor*)> visit_nodes{};
    Func<ModifierList*(ModifierList*, NodeVisitor*)> visit_modifiers{};
};

struct ExternalModuleIndicatorOptions {
    bool jsx{};
    bool force{};
};

template <class C, class T> struct Field {
    T C::*p;
    bool required;
};

template <class C, class T> struct Value {
    T C::*p;
};

template <class C, class T> constexpr Field<C, T> opt(T C::*p) { return {p, false}; }
template <class C, class T> constexpr Field<C, T> need(T C::*p) { return {p, true}; }
template <class C, class T> constexpr Value<C, T> val(T C::*p) { return {p}; }
#define FIELDS(...) \
    static constexpr auto fields() { return std::make_tuple(__VA_ARGS__); }
#define NODE(X, K, ...) \
    static constexpr enum Ast::Kind kind = K; \
    FIELDS(__VA_ARGS__)
struct SourceFileParseOptions {
    RootedFilePath file_name{};
    PathKey path_key{};
    ExternalModuleIndicatorOptions external_module_indicator_options{};
    bool lazy{};
};

struct Symbol {
    SymbolFlags flags_{};
    CheckFlags check_flags_{};
    Atomic::Uint32 id{};
    P<SymbolData> data{};
    SymbolFlags flags() { return flags_; }
    CheckFlags check_flags() { return check_flags_; }
    Str name() { return data->name; }
    Slice<Node*> declarations();
    Node* value_declaration();
    Symbol* parent() { return data->parent; }
    SymbolMap* members();
    SymbolMap* exports();
    Symbol* export_symbol();
    void set_flags(SymbolFlags value) { flags_ = value | (flags_ & SymbolFlagsOwn); }
    void set_check_flags(CheckFlags value) { check_flags_ = value; }
    void add_check_flags(CheckFlags more) {
        if (~check_flags_ & more) __atomic_fetch_or(reinterpret_cast<u32*>(&check_flags_), more, __ATOMIC_RELAXED);
    }
    INLINE u32 name_hash() { return data->name.a->h; }
    void set_name(Str value) { data->name = value.hashed(); }
    void set_declarations(Slice<Node*> value);
    void set_declarations_of(Slice<Symbol*> symbols);
    COLD Slice<Node*> other_declarations();
    COLD Node* first_of_others();
    Node* first_declaration();
    Slice<Node*> known_declarations();
    INLINE Node* known_value_declaration() { return data->value_declaration; }
    int count();
    INLINE bool is_lazy() { return count() < INT_MIN / 2; }
    void set_lazy();
    void set_value_declaration(Node* value) { data->value_declaration = value; }
    void set_parent(Symbol* value) { data->parent = value; }
    SymbolExtra* ensure_extra(SymbolExtraArena* arena);
    void set_members(SymbolMap* value, SymbolExtraArena* arena);
    void set_exports(SymbolMap* value, SymbolExtraArena* arena);
    void set_export_symbol(Symbol* value, SymbolExtraArena* arena);
    void set_symbol_data(Symbol* other) { data = other->data; }
    bool is_external_module();
};

struct SymbolData {
    ::Name name{};
    P<Node> single{};
    int declaration_count{};
    P<Node> value_declaration{};
    P<Symbol> parent{};
    P<SymbolExtra> extra{};
};

struct LateMembers {
    Checker::Checker* checker;
    List<Symbol*, 4> of;
};

struct SymbolExtra {
    P<SymbolMap> members{};
    P<SymbolMap> exports{};
    P<Symbol> export_symbol{};
    P<LateMembers> late{};
};

struct SymbolExtraArena {
    Arena<SymbolExtra> arena{};
};

inline thread_local bool building =
    false;
COLD void build(Symbol* symbol);

struct SymbolWithData {
    Symbol s{};
    SymbolData d{};
    Symbol* initialize();
};

struct IdBlocks {
    u64 next_id{};
    u64 last_id{};
    template <class Counter> u64 next(Counter& next_block);
};

struct NodeIdGenerator : IdBlocks {
    NodeId get_node_id(Node* node);
};

struct SymbolIdGenerator : IdBlocks {
    SymbolId get_symbol_id(Symbol* symbol);
};

struct HasFileNameImpl : HasFileName {
    RootedFilePath file_name_{};
    PathKey path{};
    RootedFilePath file_name() { return file_name_; }
    PathKey path_key() { return path; }
};

struct AllAccessorDeclarations {
    P<Node> first_accessor{};
    P<Node> second_accessor{};
    P<SetAccessorDeclaration> set_accessor{};
    P<GetAccessorDeclaration> get_accessor{};
};

struct NodeFactoryHooks {
    NodeFlags new_flags{};
    Func<void(Node*, Node*)> on_update{};
    Func<void(Node*, Node*)> on_clone{};
};

struct NodeList {
    TextRange loc{};
    Arr<Node*> nodes{};
    int pos() { return loc.pos(); }
    int end() { return loc.end(); }
    bool has_trailing_comma();
    NodeList* clone(NodeFactory* f);
};

struct ModifierList : NodeList {
    ModifierFlags modifier_flags{};
    ModifierList* clone(NodeFactory* f);
};
#define NODE_CASTS(AS) \
  AS(mutable, MutableNode) AS(flow_switch_clause_data, FlowSwitchClauseData) AS(flow_reduce_label_data, FlowReduceLabelData) \
  AS(identifier, Identifier) AS(private_identifier, PrivateIdentifier) AS(qualified_name, QualifiedName) \
  AS(computed_property_name, ComputedPropertyName) AS(decorator, Decorator) AS(if_statement, IfStatement) \
  AS(do_statement, DoStatement) AS(while_statement, WhileStatement) AS(for_statement, ForStatement) \
  AS(for_in_or_of_statement, ForInOrOfStatement) AS(break_statement, BreakStatement) \
  AS(continue_statement, ContinueStatement) AS(return_statement, ReturnStatement) AS(with_statement, WithStatement) \
  AS(switch_statement, SwitchStatement) AS(case_block, CaseBlock) AS(case_clause, CaseClause) \
  AS(default_clause, DefaultClause) AS(throw_statement, ThrowStatement) AS(try_statement, TryStatement) \
  AS(catch_clause, CatchClause) AS(labeled_statement, LabeledStatement) AS(expression_statement, ExpressionStatement) \
  AS(block, Block) AS(variable_statement, VariableStatement) AS(variable_declaration, VariableDeclaration) \
  AS(variable_declaration_list, VariableDeclarationList) AS(binding_pattern, BindingPattern) \
  AS(parameter_declaration, ParameterDeclaration) AS(binding_element, BindingElement) \
  AS(function_declaration, FunctionDeclaration) AS(class_declaration, ClassDeclaration) \
  AS(class_expression, ClassExpression) AS(heritage_clause, HeritageClause) \
  AS(interface_declaration, InterfaceDeclaration) AS(type_alias_declaration, TypeAliasDeclaration) \
  AS(enum_member, EnumMember) AS(enum_declaration, EnumDeclaration) AS(module_block, ModuleBlock) \
  AS(not_emitted_type_element, NotEmittedTypeElement) AS(import_declaration, ImportDeclaration) \
  AS(external_module_reference, ExternalModuleReference) AS(namespace_import, NamespaceImport) \
  AS(named_imports, NamedImports) AS(export_assignment, ExportAssignment) AS(namespace_export, NamespaceExport) \
  AS(named_exports, NamedExports) AS(export_specifier, ExportSpecifier) \
  AS(call_signature_declaration, CallSignatureDeclaration) \
  AS(construct_signature_declaration, ConstructSignatureDeclaration) AS(constructor_declaration, ConstructorDeclaration) \
  AS(get_accessor_declaration, GetAccessorDeclaration) AS(set_accessor_declaration, SetAccessorDeclaration) \
  AS(index_signature_declaration, IndexSignatureDeclaration) AS(method_signature_declaration, MethodSignatureDeclaration) \
  AS(method_declaration, MethodDeclaration) AS(property_signature_declaration, PropertySignatureDeclaration) \
  AS(property_declaration, PropertyDeclaration) AS(semicolon_class_element, SemicolonClassElement) \
  AS(class_static_block_declaration, ClassStaticBlockDeclaration) AS(keyword_expression, KeywordExpression) \
  AS(string_literal, StringLiteral) AS(numeric_literal, NumericLiteral) AS(big_int_literal, BigIntLiteral) \
  AS(regular_expression_literal, RegularExpressionLiteral) \
  AS(no_substitution_template_literal, NoSubstitutionTemplateLiteral) AS(binary_expression, BinaryExpression) \
  AS(prefix_unary_expression, PrefixUnaryExpression) AS(postfix_unary_expression, PostfixUnaryExpression) \
  AS(yield_expression, YieldExpression) AS(arrow_function, ArrowFunction) AS(function_expression, FunctionExpression) \
  AS(as_expression, AsExpression) AS(satisfies_expression, SatisfiesExpression) \
  AS(conditional_expression, ConditionalExpression) AS(property_access_expression, PropertyAccessExpression) \
  AS(element_access_expression, ElementAccessExpression) AS(call_expression, CallExpression) \
  AS(new_expression, NewExpression) AS(meta_property, MetaProperty) AS(non_null_expression, NonNullExpression) \
  AS(spread_element, SpreadElement) AS(template_expression, TemplateExpression) AS(template_span, TemplateSpan) \
  AS(tagged_template_expression, TaggedTemplateExpression) AS(parenthesized_expression, ParenthesizedExpression) \
  AS(array_literal_expression, ArrayLiteralExpression) AS(object_literal_expression, ObjectLiteralExpression) \
  AS(spread_assignment, SpreadAssignment) AS(property_assignment, PropertyAssignment) \
  AS(shorthand_property_assignment, ShorthandPropertyAssignment) AS(delete_expression, DeleteExpression) \
  AS(type_of_expression, TypeOfExpression) AS(void_expression, VoidExpression) AS(await_expression, AwaitExpression) \
  AS(type_assertion, TypeAssertion) AS(keyword_type_node, KeywordTypeNode) AS(union_type_node, UnionTypeNode) \
  AS(intersection_type_node, IntersectionTypeNode) AS(conditional_type_node, ConditionalTypeNode) \
  AS(type_operator_node, TypeOperatorNode) AS(infer_type_node, InferTypeNode) AS(array_type_node, ArrayTypeNode) \
  AS(indexed_access_type_node, IndexedAccessTypeNode) AS(type_reference_node, TypeReferenceNode) \
  AS(expression_with_type_arguments, ExpressionWithTypeArguments) AS(literal_type_node, LiteralTypeNode) \
  AS(this_type_node, ThisTypeNode) AS(type_predicate_node, TypePredicateNode) AS(import_attribute, ImportAttribute) \
  AS(import_attributes, ImportAttributes) AS(type_query_node, TypeQueryNode) AS(mapped_type_node, MappedTypeNode) \
  AS(type_literal_node, TypeLiteralNode) AS(tuple_type_node, TupleTypeNode) AS(named_tuple_member, NamedTupleMember) \
  AS(optional_type_node, OptionalTypeNode) AS(rest_type_node, RestTypeNode) \
  AS(parenthesized_type_node, ParenthesizedTypeNode) AS(function_type_node, FunctionTypeNode) \
  AS(constructor_type_node, ConstructorTypeNode) AS(template_head, TemplateHead) AS(template_middle, TemplateMiddle) \
  AS(template_tail, TemplateTail) AS(template_literal_type_node, TemplateLiteralTypeNode) \
  AS(template_literal_type_span, TemplateLiteralTypeSpan) AS(synthetic_expression, SyntheticExpression) \
  AS(partially_emitted_expression, PartiallyEmittedExpression) AS(jsx_element, JsxElement) \
  AS(jsx_attributes, JsxAttributes) AS(jsx_namespaced_name, JsxNamespacedName) AS(jsx_opening_element, JsxOpeningElement) \
  AS(jsx_self_closing_element, JsxSelfClosingElement) AS(jsx_fragment, JsxFragment) \
  AS(jsx_opening_fragment, JsxOpeningFragment) AS(jsx_closing_fragment, JsxClosingFragment) AS(jsx_attribute, JsxAttribute) \
  AS(jsx_spread_attribute, JsxSpreadAttribute) AS(jsx_closing_element, JsxClosingElement) AS(jsx_expression, JsxExpression) \
  AS(jsx_text, JsxText) AS(jsdoc, JSDoc) AS(jsdoc_type_expression, JSDocTypeExpression) \
  AS(jsdoc_non_nullable_type, JSDocNonNullableType) AS(jsdoc_nullable_type, JSDocNullableType) \
  AS(jsdoc_all_type, JSDocAllType) AS(jsdoc_variadic_type, JSDocVariadicType) AS(jsdoc_optional_type, JSDocOptionalType) \
  AS(jsdoc_type_tag, JSDocTypeTag) AS(jsdoc_unknown_tag, JSDocUnknownTag) AS(jsdoc_template_tag, JSDocTemplateTag) \
  AS(jsdoc_return_tag, JSDocReturnTag) AS(jsdoc_public_tag, JSDocPublicTag) AS(jsdoc_private_tag, JSDocPrivateTag) \
  AS(jsdoc_protected_tag, JSDocProtectedTag) AS(jsdoc_readonly_tag, JSDocReadonlyTag) \
  AS(jsdoc_override_tag, JSDocOverrideTag) AS(jsdoc_deprecated_tag, JSDocDeprecatedTag) AS(jsdoc_see_tag, JSDocSeeTag) \
  AS(jsdoc_implements_tag, JSDocImplementsTag) AS(jsdoc_augments_tag, JSDocAugmentsTag) \
  AS(jsdoc_satisfies_tag, JSDocSatisfiesTag) AS(jsdoc_throws_tag, JSDocThrowsTag) AS(jsdoc_this_tag, JSDocThisTag) \
  AS(jsdoc_import_tag, JSDocImportTag) AS(jsdoc_callback_tag, JSDocCallbackTag) AS(jsdoc_overload_tag, JSDocOverloadTag) \
  AS(jsdoc_typedef_tag, JSDocTypedefTag) AS(jsdoc_signature, JSDocSignature) AS(source_file, SourceFile) \
  AS(module_declaration, ModuleDeclaration) AS(import_equals_declaration, ImportEqualsDeclaration) \
  AS(export_declaration, ExportDeclaration) AS(import_type_node, ImportTypeNode) AS(import_clause, ImportClause) \
  AS(import_specifier, ImportSpecifier) AS(jsdoc_text, JSDocText) AS(jsdoc_link, JSDocLink) \
  AS(jsdoc_link_plain, JSDocLinkPlain) AS(jsdoc_link_code, JSDocLinkCode) \
  AS(type_parameter_declaration, TypeParameterDeclaration) AS(jsdoc_type_literal, JSDocTypeLiteral) \
  AS(jsdoc_parameter_or_property_tag, JSDocParameterOrPropertyTag)
struct Node {
#define AS(N, X) X* as_##N();
    NODE_CASTS(AS)
#undef AS
    Kind kind{};
    NodeFlags flags{};
    TextRange loc{};
    Atomic::Uint32 id{};
    P<Node> parent{};
    Node* as_node() { return this; }
    int pos() { return loc.pos(); }
    int end() { return loc.end(); }
    NodeList* parameter_list() { return function_like_data()->parameters; }
    Slice<Node*> parameters() { return parameter_list()->nodes; }
    Slice<Node*> decorators();
    Symbol* symbol();
    Symbol* local_symbol();
    SymbolMap* locals();
    Node* body();
    INLINE Str text() { return kind == KindIdentifier ? Str(as_identifier()->text) : other_text(); }
    SLOW Str other_text();
    Node* expression();
    NodeList* argument_list();
    Slice<Node*> arguments();
    NodeList* type_argument_list();
    Slice<Node*> type_arguments();
    NodeList* type_parameter_list();
    Slice<Node*> type_parameters();
    NodeList* member_list();
    Slice<Node*> members();
    NodeList* statement_list();
    Slice<Node*> statements();
    bool can_have_statements();
    ModifierFlags modifier_flags();
    Slice<Node*> modifier_nodes();
    Node* type();
    Node* initializer();
    Node* tag_name();
    Node* property_name();
    Node* property_name_or_name();
    bool is_type_only();
    NodeList* comment_list();
    Slice<Node*> comments();
    Node* label();
    Node* attributes();
    NodeList* children();
    Node* module_specifier();
    Node* import_clause();
    Node* statement();
    NodeList* property_list();
    Slice<Node*> properties();
    NodeList* element_list();
    Slice<Node*> elements();
    Node* postfix_token();
    Node* question_token();
    Node* question_dot_token();
    Node* type_expression();
    Node* class_name();
    Slice<Node*> jsdoc(SourceFile* file);
    Slice<Node*> eager_jsdoc(SourceFile* file);
    static Tup2<ModuleKind, bool> get_resolution_mode_override(
        Node*, Func<bool(Node*, Message*, Slice<Any>)> grammar_error_on_node);
    bool for_each_child(Visitor v);
    Node* visit_each_child(NodeVisitor* v);
    Node* clone(NodeFactory* f);
    CaseOrDefaultClauseBase* case_or_default_clause_data();
    FlowNodeBase* flow_node_data();
    DeclarationBase* declaration_data();
    ExportableBase* exportable_data();
    LocalsContainerBase* locals_container_data();
    FunctionLikeBase* function_like_data();
    ClassLikeBase* class_like_data();
    BodyBase* body_data();
    LiteralLikeNodeBase* literal_like_data();
    TemplateLiteralLikeNodeBase* template_literal_like_data();
    Node* name();
    ModifierList* modifiers();
};

struct NodeDefault : Node {};
struct NodeBase : NodeDefault {};

struct PatternAmbientModule {
    Pattern pattern{};
    P<Symbol> symbol{};
};

struct CommentDirective {
    TextRange loc{};
    CommentDirectiveKind kind{};
};

struct SourceFileMetaData {
    Str package_json_type{};
    RootedDirectoryPath package_json_directory{};
    ModuleKind implied_node_format{};
};

struct CommentRange : TextRange {
    Kind kind{};
};

struct CheckJsDirective {
    bool enabled{};
    CommentRange range{};
};

struct DeclarationBase {
    P<Symbol> symbol{};
};

struct LocalsContainerBase {
    P<SymbolMap> locals{};
};

struct CompositeBase {};

struct SourceFile : HasFileName, NodeBase, DeclarationBase, LocalsContainerBase, CompositeBase {
    RootedFilePath file_name_{};
    SourceFileParseOptions parse_options_{};
    Str text_{};
    P<NodeList> statements{};
    P<Node> end_of_file_token{};
    HashMap<SourceFileDataKey, Any> data{};
    Slice<Diagnostic*> diagnostics_{};
    Slice<Diagnostic*> js_diagnostics_{};
    Slice<Diagnostic*> jsdoc_diagnostics_{};
    LanguageVariant language_variant{};
    ScriptKind script_kind{};
    bool is_declaration_file{};
    bool unchecked{};
    bool is_known{};
    Slice<Diagnostic*> errors{};
    bool is_checked{};
    bool known_declarations{};
    Tristate uses_uri_style_node_core_modules{};
    Slice<Node*> imports_{};
    Slice<Node*> module_augmentations{};
    Slice<Str> ambient_module_names{};
    Slice<CommentDirective> comment_directives{};
    HashMap<Node*, Slice<Node*>> jsdoc_cache{};
    Sync_::RWMutex jsdoc_mu{};
    bool has_lazy_jsdoc{};
    bool has_expandos{};
    Slice<Pragma> pragmas{};
    Slice<FileReference*> referenced_files{};
    Slice<FileReference*> type_reference_directives{};
    Slice<FileReference*> lib_reference_directives{};
    P<CheckJsDirective> check_js_directive{};
    int node_count{};
    int index_in_program{};
    P<Node> commonjs_module_indicator{};
    Slice<Node*> assignments{};
    Slice<Node*> exports{};
    P<Node> external_module_indicator{};
    Atomic::Bool is_bound_{};
    Sync_::Once bind_once_{};
    Slice<Diagnostic*> bind_diagnostics_{};
    int symbol_count{};
    Slice<PatternAmbientModule*> pattern_ambient_modules{};
    P<SymbolMap> global_exports{};
    Sync_::RWMutex ecma_line_map_mu{};
    Slice<TextPos> ecma_line_map_{};
    HashMap<Str, int> name_table{};
    SourceFileParseOptions parse_options() { return parse_options_; }
    Str text() { return text_; }
    RootedFilePath file_name() { return parse_options_.file_name; }
    PathKey path_key() { return parse_options_.path_key; }
    Slice<Node*> imports() { return imports_; }
    Slice<Diagnostic*> diagnostics() { return diagnostics_; }
    void set_diagnostics(Slice<Diagnostic*> diags) { diagnostics_ = diags; }
    Slice<Diagnostic*> js_diagnostics() { return js_diagnostics_; }
    void set_js_diagnostics(Slice<Diagnostic*> diags) { js_diagnostics_ = diags; }
    Slice<Diagnostic*> jsdoc_diagnostics() { return jsdoc_diagnostics_; }
    void set_jsdoc_diagnostics(Slice<Diagnostic*> diags) { jsdoc_diagnostics_ = diags; }
    void set_jsdoc_cache(HashMap<Node*, Slice<Node*>> cache) { jsdoc_cache = cache; }
    void set_has_lazy_jsdoc(bool lazy) { has_lazy_jsdoc = lazy; }
    Slice<Node*> resolve_jsdoc(Node* n);
    Slice<Diagnostic*> bind_diagnostics() { return bind_diagnostics_; }
    void set_bind_diagnostics(Slice<Diagnostic*> diags) { bind_diagnostics_ = diags; }
    NODE(SourceFile, KindSourceFile, need(&SourceFile::statements), need(&SourceFile::end_of_file_token))
    bool is_js() { return is_source_file_js(this); }
    Slice<TextPos> ecma_line_map();
    bool is_bound() { return is_bound_.load(); }
    void bind_once(Func<void()> bind);
};

struct FileReference : TextRange {
    Str file_name{};
    ModuleKind resolution_mode{};
};

struct PragmaArgument : TextRange {
    Str name{};
    Str value{};
};

struct Pragma : CommentRange {
    Str name{};
    HashMap<Str, PragmaArgument> args{};
};

struct DiagnosticLocationKey {
    PathKey path{};
    TextRange loc{};
    i32 code{};
    bool operator==(const DiagnosticLocationKey&) const = default;
    u64 hash() const { return hash_all(path, loc, code); }
};

struct TypeSyntaxBase {};
struct TypeNodeBase : TypeSyntaxBase, NodeBase {};

struct ArrayTypeNode : TypeNodeBase {
    P<Node> element_type{};
    NODE(ArrayTypeNode, KindArrayType, need(&ArrayTypeNode::element_type))
};

struct ExpressionBase : NodeBase {};

struct ModifiersBase {
    P<ModifierList> modifiers_{};
    ModifierList* modifiers() { return modifiers_; }
};

struct BinaryExpression : ExpressionBase, DeclarationBase, ModifiersBase, CompositeBase {
    P<Node> left{};
    P<Node> type{};
    P<Node> operator_token{};
    P<Node> right{};
    NODE(BinaryExpression, KindBinaryExpression, opt(&BinaryExpression::modifiers_), need(&BinaryExpression::left),
         opt(&BinaryExpression::type), need(&BinaryExpression::operator_token), need(&BinaryExpression::right))
};

struct FlowNodeBase {
    P<FlowNode> flow_node{};
};

struct StatementBase : NodeBase, FlowNodeBase {};

struct Block : StatementBase, LocalsContainerBase, CompositeBase {
    P<NodeList> statements{};
    bool multi_line{};
    NODE(Block, KindBlock, need(&Block::statements), val(&Block::multi_line))
};

struct UnaryExpressionBase : ExpressionBase {};
struct UpdateExpressionBase : UnaryExpressionBase {};
struct LeftHandSideExpressionBase : UpdateExpressionBase {};

struct CallExpression : LeftHandSideExpressionBase, DeclarationBase, CompositeBase {
    P<Node> expression{};
    P<Node> question_dot_token{};
    P<NodeList> type_arguments{};
    P<NodeList> arguments{};
    NODE(CallExpression, KindCallExpression, need(&CallExpression::expression),
         opt(&CallExpression::question_dot_token), opt(&CallExpression::type_arguments),
         need(&CallExpression::arguments))
};

struct ConditionalExpression : ExpressionBase, CompositeBase {
    P<Node> condition{};
    P<Node> question_token{};
    P<Node> when_true{};
    P<Node> colon_token{};
    P<Node> when_false{};
    NODE(ConditionalExpression, KindConditionalExpression, need(&ConditionalExpression::condition),
         need(&ConditionalExpression::question_token), need(&ConditionalExpression::when_true),
         need(&ConditionalExpression::colon_token), need(&ConditionalExpression::when_false))
};

struct TypeElementBase {};

struct FunctionLikeBase : LocalsContainerBase {
    P<NodeList> type_parameters{};
    P<NodeList> parameters{};
    P<Node> type{};
    P<Node> full_signature{};
};

struct ConstructSignatureDeclaration : TypeElementBase, TypeSyntaxBase, NodeBase, DeclarationBase, FunctionLikeBase {
    NODE(ConstructSignatureDeclaration, KindConstructSignature, opt(&FunctionLikeBase::type_parameters),
         need(&FunctionLikeBase::parameters), opt(&FunctionLikeBase::type))
};

struct MemberExpressionBase : LeftHandSideExpressionBase {};

struct ElementAccessExpression : MemberExpressionBase, FlowNodeBase, CompositeBase {
    P<Node> expression{};
    P<Node> question_dot_token{};
    P<Node> argument_expression{};
    NODE(ElementAccessExpression, KindElementAccessExpression, need(&ElementAccessExpression::expression),
         opt(&ElementAccessExpression::question_dot_token), need(&ElementAccessExpression::argument_expression))
};

struct ExpressionStatement : StatementBase {
    P<Node> expression{};
    NODE(ExpressionStatement, KindExpressionStatement, need(&ExpressionStatement::expression))
};

struct ExpressionWithTypeArguments : MemberExpressionBase, CompositeBase {
    P<Node> expression{};
    P<NodeList> type_arguments{};
    NODE(ExpressionWithTypeArguments, KindExpressionWithTypeArguments, need(&ExpressionWithTypeArguments::expression),
         opt(&ExpressionWithTypeArguments::type_arguments))
};

struct ExportableBase {
    P<Symbol> local_symbol{};
};

struct BodyBase {
    P<Node> asterisk_token{};
    P<Node> body{};
    P<FlowNode> end_flow_node{};
};

struct FunctionLikeWithBodyBase : FunctionLikeBase, BodyBase {};

struct FunctionDeclaration : StatementBase,
                             DeclarationBase,
                             ExportableBase,
                             ModifiersBase,
                             FunctionLikeWithBodyBase,
                             CompositeBase {
    P<Node> name_{};
    P<FlowNode> return_flow_node{};
    Node* name() { return name_; }
    NODE(FunctionDeclaration, KindFunctionDeclaration, opt(&FunctionDeclaration::modifiers_),
         opt(&FunctionDeclaration::asterisk_token), opt(&FunctionDeclaration::name_),
         opt(&FunctionLikeBase::type_parameters), need(&FunctionLikeBase::parameters), opt(&FunctionLikeBase::type),
         opt(&FunctionDeclaration::full_signature), opt(&BodyBase::body))
};

struct FunctionOrConstructorTypeNodeBase : TypeNodeBase, DeclarationBase, ModifiersBase, FunctionLikeBase {};

struct FunctionTypeNode : FunctionOrConstructorTypeNodeBase {
    NODE(FunctionTypeNode, KindFunctionType, opt(&FunctionLikeBase::type_parameters),
         need(&FunctionLikeBase::parameters), need(&FunctionLikeBase::type))
};

struct HeritageClause : NodeBase, CompositeBase {
    Kind token{};
    P<NodeList> types{};
    NODE(HeritageClause, KindHeritageClause, val(&HeritageClause::token), need(&HeritageClause::types))
};

struct PrimaryExpressionBase : MemberExpressionBase {};

struct Identifier : PrimaryExpressionBase, FlowNodeBase {
    ::Name text{};
    NODE(Identifier, KindIdentifier, val(&Identifier::text))
};

struct IfStatement : StatementBase, CompositeBase {
    P<Node> expression{};
    P<Node> then_statement{};
    P<Node> else_statement{};
    NODE(IfStatement, KindIfStatement, need(&IfStatement::expression), need(&IfStatement::then_statement),
         opt(&IfStatement::else_statement))
};

struct ImportSpecifier : NodeBase, DeclarationBase, ExportableBase, CompositeBase {
    bool is_type_only{};
    P<Node> property_name{};
    P<Node> name_{};
    Node* name() { return name_; }
    NODE(ImportSpecifier, KindImportSpecifier, val(&ImportSpecifier::is_type_only),
         opt(&ImportSpecifier::property_name), need(&ImportSpecifier::name_))
};

struct IndexedAccessTypeNode : TypeNodeBase {
    P<Node> object_type{};
    P<Node> index_type{};
    NODE(IndexedAccessTypeNode, KindIndexedAccessType, need(&IndexedAccessTypeNode::object_type),
         need(&IndexedAccessTypeNode::index_type))
};

struct InterfaceDeclaration : TypeSyntaxBase, StatementBase, DeclarationBase, ExportableBase, ModifiersBase {
    P<Node> name_{};
    P<NodeList> type_parameters{};
    P<NodeList> heritage_clauses{};
    P<NodeList> members{};
    Node* name() { return name_; }
    NODE(InterfaceDeclaration, KindInterfaceDeclaration, opt(&InterfaceDeclaration::modifiers_),
         need(&InterfaceDeclaration::name_), opt(&InterfaceDeclaration::type_parameters),
         opt(&InterfaceDeclaration::heritage_clauses), need(&InterfaceDeclaration::members))
};

struct UnionOrIntersectionTypeNodeBase : TypeNodeBase {
    P<NodeList> types{};
};

struct IntersectionTypeNode : UnionOrIntersectionTypeNodeBase {
    NODE(IntersectionTypeNode, KindIntersectionType, need(&IntersectionTypeNode::types))
};

struct JSDoc : NodeBase {
    P<NodeList> comment{};
    P<NodeList> tags{};
    NODE(JSDoc, KindJSDoc, need(&JSDoc::comment), opt(&JSDoc::tags))
};

struct JSDocTagBase : NodeBase {
    P<Node> tag_name{};
    P<NodeList> comment{};
};

struct JSDocDeprecatedTag : JSDocTagBase {
    NODE(JSDocDeprecatedTag, KindJSDocDeprecatedTag, need(&JSDocTagBase::tag_name), opt(&JSDocDeprecatedTag::comment))
};

struct JSDocCommentBase : NodeBase {
    Slice<Str> text_{};
};

struct JSDocText : JSDocCommentBase {
    NODE(JSDocText, KindJSDocText, val(&JSDocText::text_))
};

struct JSDocUnknownTag : JSDocTagBase {
    NODE(JSDocUnknownTag, KindJSDocUnknownTag, need(&JSDocTagBase::tag_name), opt(&JSDocUnknownTag::comment))
};

struct KeywordExpression : ExpressionBase, FlowNodeBase {
    FIELDS()
};

struct KeywordTypeNode : TypeNodeBase {
    FIELDS()
};

struct LiteralTypeNode : TypeNodeBase {
    P<Node> literal{};
    NODE(LiteralTypeNode, KindLiteralType, need(&LiteralTypeNode::literal))
};

struct NamedMemberBase : ModifiersBase {
    P<Node> name_{};
    P<Node> postfix_token{};
    ModifierList* modifiers() { return modifiers_; }
    Node* name() { return name_; }
};

struct MethodSignatureDeclaration : TypeElementBase,
                                    TypeSyntaxBase,
                                    NodeBase,
                                    DeclarationBase,
                                    NamedMemberBase,
                                    FunctionLikeBase {
    Node* name() { return name_; }
    NODE(MethodSignatureDeclaration, KindMethodSignature, opt(&MethodSignatureDeclaration::modifiers_),
         need(&MethodSignatureDeclaration::name_), opt(&NamedMemberBase::postfix_token),
         opt(&FunctionLikeBase::type_parameters), need(&FunctionLikeBase::parameters), opt(&FunctionLikeBase::type))
};

struct LiteralLikeNodeBase {
    ::Name text{};
    TokenFlags token_flags{};
};

struct LiteralExpressionBase : PrimaryExpressionBase, LiteralLikeNodeBase {};

struct NumericLiteral : LiteralExpressionBase {
    NODE(NumericLiteral, KindNumericLiteral, val(&LiteralLikeNodeBase::text), val(&NumericLiteral::token_flags))
};

struct ParameterDeclaration : NodeBase, DeclarationBase, ModifiersBase, CompositeBase {
    P<Node> dot_dot_dot_token{};
    P<Node> name_{};
    P<Node> question_token{};
    P<Node> type{};
    P<Node> initializer{};
    Node* name() { return name_; }
    NODE(ParameterDeclaration, KindParameter, opt(&ParameterDeclaration::modifiers_),
         opt(&ParameterDeclaration::dot_dot_dot_token), need(&ParameterDeclaration::name_),
         opt(&ParameterDeclaration::question_token), opt(&ParameterDeclaration::type),
         opt(&ParameterDeclaration::initializer))
};

struct ParenthesizedExpression : PrimaryExpressionBase {
    P<Node> expression{};
    NODE(ParenthesizedExpression, KindParenthesizedExpression, need(&ParenthesizedExpression::expression))
};

struct ParenthesizedTypeNode : TypeNodeBase {
    P<Node> type{};
    NODE(ParenthesizedTypeNode, KindParenthesizedType, need(&ParenthesizedTypeNode::type))
};

struct PrefixUnaryExpression : UpdateExpressionBase {
    Kind operator_{};
    P<Node> operand{};
    NODE(PrefixUnaryExpression, KindPrefixUnaryExpression, val(&PrefixUnaryExpression::operator_),
         need(&PrefixUnaryExpression::operand))
};

struct PropertyAccessExpression : MemberExpressionBase, FlowNodeBase, CompositeBase {
    P<Node> expression{};
    P<Node> question_dot_token{};
    P<Node> name_{};
    Node* name() { return name_; }
    NODE(PropertyAccessExpression, KindPropertyAccessExpression, need(&PropertyAccessExpression::expression),
         opt(&PropertyAccessExpression::question_dot_token), need(&PropertyAccessExpression::name_))
};

struct ObjectLiteralElementBase {};

struct PropertyAssignment : ObjectLiteralElementBase, NodeBase, DeclarationBase, NamedMemberBase, CompositeBase {
    P<Node> type{};
    P<Node> initializer{};
    Node* name() { return name_; }
    NODE(PropertyAssignment, KindPropertyAssignment, opt(&PropertyAssignment::modifiers_),
         need(&PropertyAssignment::name_), opt(&NamedMemberBase::postfix_token), opt(&PropertyAssignment::type),
         need(&PropertyAssignment::initializer))
};

struct PropertySignatureDeclaration : TypeElementBase, TypeSyntaxBase, NodeBase, DeclarationBase, NamedMemberBase {
    P<Node> type{};
    P<Node> initializer{};
    Node* name() { return name_; }
    NODE(PropertySignatureDeclaration, KindPropertySignature, opt(&PropertySignatureDeclaration::modifiers_),
         need(&PropertySignatureDeclaration::name_), opt(&NamedMemberBase::postfix_token),
         opt(&PropertySignatureDeclaration::type), opt(&PropertySignatureDeclaration::initializer))
};

struct ReturnStatement : StatementBase, CompositeBase {
    P<Node> expression{};
    NODE(ReturnStatement, KindReturnStatement, opt(&ReturnStatement::expression))
};

struct StringLiteral : LiteralExpressionBase {
    NODE(StringLiteral, KindStringLiteral, val(&LiteralLikeNodeBase::text), val(&StringLiteral::token_flags))
};

struct Token : NodeBase {
    FIELDS()
};

struct TypeAliasDeclaration : TypeSyntaxBase,
                              StatementBase,
                              DeclarationBase,
                              ExportableBase,
                              ModifiersBase,
                              LocalsContainerBase {
    P<Node> name_{};
    P<NodeList> type_parameters{};
    P<Node> type{};
    Node* name() { return name_; }
    FIELDS(opt(&TypeAliasDeclaration::modifiers_), need(&TypeAliasDeclaration::name_),
           opt(&TypeAliasDeclaration::type_parameters), need(&TypeAliasDeclaration::type))
};

struct TypeLiteralNode : TypeNodeBase, DeclarationBase {
    P<NodeList> members{};
    NODE(TypeLiteralNode, KindTypeLiteral, need(&TypeLiteralNode::members))
};

struct TypeOperatorNode : TypeNodeBase {
    Kind operator_{};
    P<Node> type{};
    NODE(TypeOperatorNode, KindTypeOperator, val(&TypeOperatorNode::operator_), need(&TypeOperatorNode::type))
};

struct TypeParameterDeclaration : TypeSyntaxBase, NodeBase, DeclarationBase, ModifiersBase {
    P<Node> name_{};
    P<Node> constraint{};
    P<Node> expression{};
    P<Node> default_type{};
    Node* name() { return name_; }
    NODE(TypeParameterDeclaration, KindTypeParameter, opt(&TypeParameterDeclaration::modifiers_),
         need(&TypeParameterDeclaration::name_), opt(&TypeParameterDeclaration::constraint),
         opt(&TypeParameterDeclaration::expression), opt(&TypeParameterDeclaration::default_type))
};

struct NodeWithTypeArgumentsBase : TypeNodeBase {
    P<NodeList> type_arguments{};
};

struct TypeReferenceNode : NodeWithTypeArgumentsBase {
    P<Node> type_name{};
    NODE(TypeReferenceNode, KindTypeReference, need(&TypeReferenceNode::type_name),
         opt(&NodeWithTypeArgumentsBase::type_arguments))
};

struct UnionTypeNode : UnionOrIntersectionTypeNodeBase {
    NODE(UnionTypeNode, KindUnionType, need(&UnionTypeNode::types))
};

struct VariableDeclaration : NodeBase, DeclarationBase, ExportableBase, CompositeBase {
    P<Node> name_{};
    P<Node> exclamation_token{};
    P<Node> type{};
    P<Node> initializer{};
    Node* name() { return name_; }
    NODE(VariableDeclaration, KindVariableDeclaration, need(&VariableDeclaration::name_),
         opt(&VariableDeclaration::exclamation_token), opt(&VariableDeclaration::type),
         opt(&VariableDeclaration::initializer))
};

struct VariableDeclarationList : NodeBase, CompositeBase {
    P<NodeList> declarations{};
    NODE(VariableDeclarationList, KindVariableDeclarationList, need(&VariableDeclarationList::declarations))
};

struct VariableStatement : StatementBase, ModifiersBase, CompositeBase {
    P<Node> declaration_list{};
    NODE(VariableStatement, KindVariableStatement, opt(&VariableStatement::modifiers_),
         need(&VariableStatement::declaration_list))
};

struct NodeFactory {
    template <class X, class... A> Node* make(A... fields) { return make_as<X>(X::kind, fields...); }
    template <class X, class... A> Node* make_as(Kind kind, A... fields);
    template <class X, class... A> Node* update(X* node, A... fields);
    template <class X, class... A> Node* make_chain(NodeFlags flags, A... fields) {
        auto node = make<X>(fields...);
        node->flags |= flags & NodeFlagsOptionalChain;
        return node;
    }
    NodeFactoryHooks hooks{};
    bool sets_parents{};
    int node_count{};
    Node* new_node(Kind kind, Node* n);
    NodeList* new_node_list(Slice<Node*> nodes);
    ModifierList* new_modifier_list(Slice<Node*> nodes);
    Node* new_source_file(SourceFileParseOptions opts, Str text, NodeList* statements, Node* end_of_file_token);
    CommentRange new_comment_range(Kind kind, int pos, int end);
    void release_arenas() { (*this) = NodeFactory{.hooks = hooks, .node_count = node_count}; }
    Node* deep_clone_node(Node* node) { return get_deep_clone_visitor(this, true)->visit_node(node); }
    Node* deep_clone_reparse(Node* node);
    ModifierList* deep_clone_reparse_modifiers(ModifierList* modifiers);
    Node* new_token(Kind kind);
    INLINE Node* new_identifier(Str text) { return make<Identifier>(text); }
    Node* new_string_literal(Str text, TokenFlags token_flags);
    Node* new_numeric_literal(Str text, TokenFlags token_flags);
};

struct IterationStatementBase : StatementBase {
    P<Node> statement{};
};

struct JSDocTypeBase : TypeNodeBase {};

struct ClassLikeBase : ExportableBase, ModifiersBase, LocalsContainerBase, CompositeBase {
    P<Node> name_{};
    P<NodeList> type_parameters{};
    P<NodeList> heritage_clauses{};
    P<NodeList> members{};
};

struct TemplateLiteralLikeNodeBase : LiteralLikeNodeBase {
    Str raw_text{};
    TokenFlags template_flags{};
};

struct ClassElementBase {};
struct AccessorDeclarationBase : TypeElementBase,
                                 ClassElementBase,
                                 ObjectLiteralElementBase,
                                 NodeBase,
                                 DeclarationBase,
                                 NamedMemberBase,
                                 FunctionLikeWithBodyBase,
                                 FlowNodeBase,
                                 CompositeBase {};
struct CaseOrDefaultClauseBase {
    P<NodeList> statements{};
    P<FlowNode> fallthrough_flow_node{};
};

struct PrivateIdentifier : PrimaryExpressionBase {
    ::Name text{};
    NODE(PrivateIdentifier, KindPrivateIdentifier, val(&PrivateIdentifier::text))
};

struct QualifiedName : NodeBase, FlowNodeBase, CompositeBase {
    P<Node> left{};
    P<Node> right{};
    NODE(QualifiedName, KindQualifiedName, need(&QualifiedName::left), need(&QualifiedName::right))
};

struct ComputedPropertyName : NodeBase, CompositeBase {
    P<Node> expression{};
    NODE(ComputedPropertyName, KindComputedPropertyName, need(&ComputedPropertyName::expression))
};

struct Decorator : NodeBase, CompositeBase {
    P<Node> expression{};
    NODE(Decorator, KindDecorator, need(&Decorator::expression))
};

struct EmptyStatement : StatementBase {
    NODE(EmptyStatement, KindEmptyStatement)
};

struct DoStatement : IterationStatementBase, CompositeBase {
    P<Node> expression{};
    NODE(DoStatement, KindDoStatement, need(&IterationStatementBase::statement), need(&DoStatement::expression))
};

struct WhileStatement : IterationStatementBase, CompositeBase {
    P<Node> expression{};
    NODE(WhileStatement, KindWhileStatement, need(&WhileStatement::expression),
         need(&IterationStatementBase::statement))
};

struct ForStatement : IterationStatementBase, LocalsContainerBase, CompositeBase {
    P<Node> initializer{};
    P<Node> condition{};
    P<Node> incrementor{};
    NODE(ForStatement, KindForStatement, opt(&ForStatement::initializer), opt(&ForStatement::condition),
         opt(&ForStatement::incrementor), need(&IterationStatementBase::statement))
};

struct ForInOrOfStatement : StatementBase, LocalsContainerBase, CompositeBase {
    P<Node> await_modifier{};
    P<Node> initializer{};
    P<Node> expression{};
    P<Node> statement{};
    FIELDS(opt(&ForInOrOfStatement::await_modifier), need(&ForInOrOfStatement::initializer),
           need(&ForInOrOfStatement::expression), need(&ForInOrOfStatement::statement))
};

struct BreakStatement : StatementBase {
    P<Node> label{};
    NODE(BreakStatement, KindBreakStatement, opt(&BreakStatement::label))
};

struct ContinueStatement : StatementBase {
    P<Node> label{};
    NODE(ContinueStatement, KindContinueStatement, opt(&ContinueStatement::label))
};

struct WithStatement : StatementBase, CompositeBase {
    P<Node> expression{};
    P<Node> statement{};
    NODE(WithStatement, KindWithStatement, need(&WithStatement::expression), need(&WithStatement::statement))
};

struct SwitchStatement : StatementBase, CompositeBase {
    P<Node> expression{};
    P<Node> case_block{};
    NODE(SwitchStatement, KindSwitchStatement, need(&SwitchStatement::expression), need(&SwitchStatement::case_block))
};

struct CaseBlock : NodeBase, LocalsContainerBase, CompositeBase {
    P<NodeList> clauses{};
    NODE(CaseBlock, KindCaseBlock, need(&CaseBlock::clauses))
};

struct CaseClause : NodeBase, CaseOrDefaultClauseBase, CompositeBase {
    P<Node> expression{};
    NODE(CaseClause, KindCaseClause, need(&CaseClause::expression), need(&CaseOrDefaultClauseBase::statements))
};

struct DefaultClause : NodeBase, CaseOrDefaultClauseBase, CompositeBase {
    NODE(DefaultClause, KindDefaultClause, need(&CaseOrDefaultClauseBase::statements))
};

struct ThrowStatement : StatementBase, CompositeBase {
    P<Node> expression{};
    NODE(ThrowStatement, KindThrowStatement, need(&ThrowStatement::expression))
};

struct TryStatement : StatementBase, CompositeBase {
    P<Node> try_block{};
    P<Node> catch_clause{};
    P<Node> finally_block{};
    NODE(TryStatement, KindTryStatement, need(&TryStatement::try_block), opt(&TryStatement::catch_clause),
         opt(&TryStatement::finally_block))
};

struct CatchClause : NodeBase, LocalsContainerBase, CompositeBase {
    P<Node> variable_declaration{};
    P<Node> block{};
    NODE(CatchClause, KindCatchClause, opt(&CatchClause::variable_declaration), need(&CatchClause::block))
};

struct DebuggerStatement : StatementBase {
    NODE(DebuggerStatement, KindDebuggerStatement)
};

struct LabeledStatement : StatementBase {
    P<Node> label{};
    P<Node> statement{};
    NODE(LabeledStatement, KindLabeledStatement, need(&LabeledStatement::label), need(&LabeledStatement::statement))
};

struct BindingPattern : NodeBase, CompositeBase {
    P<NodeList> elements{};
    FIELDS(need(&BindingPattern::elements))
};

struct BindingElement : NodeBase, DeclarationBase, ExportableBase, FlowNodeBase, CompositeBase {
    P<Node> dot_dot_dot_token{};
    P<Node> property_name{};
    P<Node> name_{};
    P<Node> initializer{};
    Node* name() { return name_; }
    NODE(BindingElement, KindBindingElement, opt(&BindingElement::dot_dot_dot_token),
         opt(&BindingElement::property_name), opt(&BindingElement::name_), opt(&BindingElement::initializer))
};

struct MissingDeclaration : StatementBase, DeclarationBase, ModifiersBase {
    NODE(MissingDeclaration, KindMissingDeclaration, opt(&MissingDeclaration::modifiers_))
};

struct ClassDeclaration : StatementBase, DeclarationBase, ClassLikeBase {
    Node* name() { return name_; }
    NODE(ClassDeclaration, KindClassDeclaration, opt(&ClassDeclaration::modifiers_), opt(&ClassDeclaration::name_),
         opt(&ClassLikeBase::type_parameters), opt(&ClassDeclaration::heritage_clauses), need(&ClassLikeBase::members))
};

struct ClassExpression : PrimaryExpressionBase, DeclarationBase, ClassLikeBase {
    Node* name() { return name_; }
    NODE(ClassExpression, KindClassExpression, opt(&ClassExpression::modifiers_), opt(&ClassExpression::name_),
         opt(&ClassLikeBase::type_parameters), opt(&ClassExpression::heritage_clauses), need(&ClassLikeBase::members))
};

struct EnumMember : NodeBase, DeclarationBase, NamedMemberBase, CompositeBase {
    P<Node> initializer{};
    Node* name() { return name_; }
    NODE(EnumMember, KindEnumMember, need(&EnumMember::name_), opt(&EnumMember::initializer))
};

struct EnumDeclaration : StatementBase, DeclarationBase, ExportableBase, ModifiersBase, CompositeBase {
    P<Node> name_{};
    P<NodeList> members{};
    Node* name() { return name_; }
    NODE(EnumDeclaration, KindEnumDeclaration, opt(&EnumDeclaration::modifiers_), need(&EnumDeclaration::name_),
         need(&EnumDeclaration::members))
};

struct ModuleBlock : StatementBase, CompositeBase {
    P<NodeList> statements{};
    NODE(ModuleBlock, KindModuleBlock, need(&ModuleBlock::statements))
};

struct NotEmittedStatement : StatementBase {
    NODE(NotEmittedStatement, KindNotEmittedStatement)
};

struct NotEmittedTypeElement : TypeElementBase, NodeBase, DeclarationBase {
    NODE(NotEmittedTypeElement, KindNotEmittedTypeElement)
};

struct ImportDeclaration : StatementBase, ModifiersBase, CompositeBase, DeclarationBase {
    P<Node> import_clause{};
    P<Node> module_specifier{};
    P<Node> attributes{};
    FIELDS(opt(&ImportDeclaration::modifiers_), opt(&ImportDeclaration::import_clause),
           need(&ImportDeclaration::module_specifier), opt(&ImportDeclaration::attributes))
};

struct ExternalModuleReference : NodeBase {
    P<Node> expression{};
    NODE(ExternalModuleReference, KindExternalModuleReference, need(&ExternalModuleReference::expression))
};

struct NamespaceImport : NodeBase, DeclarationBase, ExportableBase {
    P<Node> name_{};
    Node* name() { return name_; }
    NODE(NamespaceImport, KindNamespaceImport, need(&NamespaceImport::name_))
};

struct NamedImports : NodeBase, CompositeBase {
    P<NodeList> elements{};
    NODE(NamedImports, KindNamedImports, need(&NamedImports::elements))
};

struct ExportAssignment : StatementBase, DeclarationBase, ModifiersBase, CompositeBase {
    bool is_export_equals{};
    P<Node> type{};
    P<Node> expression{};
    NODE(ExportAssignment, KindExportAssignment, opt(&ExportAssignment::modifiers_),
         val(&ExportAssignment::is_export_equals), opt(&ExportAssignment::type), need(&ExportAssignment::expression))
};

struct NamespaceExportDeclaration : TypeSyntaxBase, StatementBase, DeclarationBase, ModifiersBase {
    P<Node> name_{};
    Node* name() { return name_; }
    NODE(NamespaceExportDeclaration, KindNamespaceExportDeclaration, opt(&NamespaceExportDeclaration::modifiers_),
         need(&NamespaceExportDeclaration::name_))
};

struct NamespaceExport : NodeBase, DeclarationBase {
    P<Node> name_{};
    Node* name() { return name_; }
    NODE(NamespaceExport, KindNamespaceExport, need(&NamespaceExport::name_))
};

struct NamedExports : NodeBase, CompositeBase {
    P<NodeList> elements{};
    NODE(NamedExports, KindNamedExports, need(&NamedExports::elements))
};

struct ExportSpecifier : NodeBase, DeclarationBase, ExportableBase, CompositeBase {
    bool is_type_only{};
    P<Node> property_name{};
    P<Node> name_{};
    Node* name() { return name_; }
    NODE(ExportSpecifier, KindExportSpecifier, val(&ExportSpecifier::is_type_only),
         opt(&ExportSpecifier::property_name), need(&ExportSpecifier::name_))
};

struct CallSignatureDeclaration : TypeElementBase, TypeSyntaxBase, NodeBase, DeclarationBase, FunctionLikeBase {
    NODE(CallSignatureDeclaration, KindCallSignature, opt(&FunctionLikeBase::type_parameters),
         need(&FunctionLikeBase::parameters), opt(&FunctionLikeBase::type))
};

struct ConstructorDeclaration : ClassElementBase,
                                NodeBase,
                                DeclarationBase,
                                ModifiersBase,
                                FunctionLikeWithBodyBase,
                                CompositeBase {
    P<FlowNode> return_flow_node{};
    NODE(ConstructorDeclaration, KindConstructor, opt(&ConstructorDeclaration::modifiers_),
         opt(&FunctionLikeBase::type_parameters), need(&FunctionLikeBase::parameters), opt(&FunctionLikeBase::type),
         opt(&ConstructorDeclaration::full_signature), opt(&BodyBase::body))
};

struct GetAccessorDeclaration : AccessorDeclarationBase {
    Node* name() { return name_; }
    NODE(GetAccessorDeclaration, KindGetAccessor, opt(&GetAccessorDeclaration::modifiers_),
         need(&GetAccessorDeclaration::name_), opt(&FunctionLikeBase::type_parameters),
         need(&FunctionLikeBase::parameters), opt(&FunctionLikeBase::type),
         opt(&GetAccessorDeclaration::full_signature), opt(&BodyBase::body))
};

struct SetAccessorDeclaration : AccessorDeclarationBase {
    Node* name() { return name_; }
    NODE(SetAccessorDeclaration, KindSetAccessor, opt(&SetAccessorDeclaration::modifiers_),
         need(&SetAccessorDeclaration::name_), opt(&FunctionLikeBase::type_parameters),
         need(&FunctionLikeBase::parameters), opt(&FunctionLikeBase::type),
         opt(&SetAccessorDeclaration::full_signature), opt(&BodyBase::body))
};

struct IndexSignatureDeclaration : TypeElementBase,
                                   ClassElementBase,
                                   TypeSyntaxBase,
                                   NodeBase,
                                   DeclarationBase,
                                   ModifiersBase,
                                   FunctionLikeBase {
    NODE(IndexSignatureDeclaration, KindIndexSignature, opt(&IndexSignatureDeclaration::modifiers_),
         need(&FunctionLikeBase::parameters), opt(&FunctionLikeBase::type))
};

struct MethodDeclaration : ClassElementBase,
                           ObjectLiteralElementBase,
                           NodeBase,
                           DeclarationBase,
                           NamedMemberBase,
                           FunctionLikeWithBodyBase,
                           FlowNodeBase,
                           CompositeBase {
    Node* name() { return name_; }
    NODE(MethodDeclaration, KindMethodDeclaration, opt(&MethodDeclaration::modifiers_),
         opt(&MethodDeclaration::asterisk_token), need(&MethodDeclaration::name_), opt(&NamedMemberBase::postfix_token),
         opt(&FunctionLikeBase::type_parameters), need(&FunctionLikeBase::parameters), opt(&FunctionLikeBase::type),
         opt(&MethodDeclaration::full_signature), opt(&BodyBase::body))
};

struct PropertyDeclaration : ClassElementBase, NodeBase, DeclarationBase, NamedMemberBase, CompositeBase {
    P<Node> type{};
    P<Node> initializer{};
    Node* name() { return name_; }
    NODE(PropertyDeclaration, KindPropertyDeclaration, opt(&PropertyDeclaration::modifiers_),
         need(&PropertyDeclaration::name_), opt(&NamedMemberBase::postfix_token), opt(&PropertyDeclaration::type),
         opt(&PropertyDeclaration::initializer))
};

struct SemicolonClassElement : ClassElementBase, NodeBase, DeclarationBase {
    NODE(SemicolonClassElement, KindSemicolonClassElement)
};

struct ClassStaticBlockDeclaration : ClassElementBase,
                                     NodeBase,
                                     DeclarationBase,
                                     ModifiersBase,
                                     LocalsContainerBase,
                                     CompositeBase {
    P<Node> body{};
    P<FlowNode> return_flow_node{};
    NODE(ClassStaticBlockDeclaration, KindClassStaticBlockDeclaration, opt(&ClassStaticBlockDeclaration::modifiers_),
         need(&ClassStaticBlockDeclaration::body))
};

struct OmittedExpression : ExpressionBase {
    NODE(OmittedExpression, KindOmittedExpression)
};

struct BigIntLiteral : LiteralExpressionBase {
    NODE(BigIntLiteral, KindBigIntLiteral, val(&LiteralLikeNodeBase::text), val(&BigIntLiteral::token_flags))
};

struct RegularExpressionLiteral : LiteralExpressionBase {
    NODE(RegularExpressionLiteral, KindRegularExpressionLiteral, val(&LiteralLikeNodeBase::text),
         val(&RegularExpressionLiteral::token_flags))
};

struct NoSubstitutionTemplateLiteral : ExpressionBase, TemplateLiteralLikeNodeBase, DeclarationBase {
    NODE(NoSubstitutionTemplateLiteral, KindNoSubstitutionTemplateLiteral, val(&LiteralLikeNodeBase::text),
         val(&NoSubstitutionTemplateLiteral::template_flags))
};

struct PostfixUnaryExpression : UpdateExpressionBase {
    P<Node> operand{};
    Kind operator_{};
    NODE(PostfixUnaryExpression, KindPostfixUnaryExpression, need(&PostfixUnaryExpression::operand),
         val(&PostfixUnaryExpression::operator_))
};

struct YieldExpression : ExpressionBase {
    P<Node> asterisk_token{};
    P<Node> expression{};
    NODE(YieldExpression, KindYieldExpression, opt(&YieldExpression::asterisk_token), opt(&YieldExpression::expression))
};

struct ArrowFunction : ExpressionBase,
                       DeclarationBase,
                       ModifiersBase,
                       FunctionLikeWithBodyBase,
                       FlowNodeBase,
                       CompositeBase {
    P<Node> equals_greater_than_token{};
    NODE(ArrowFunction, KindArrowFunction, opt(&ArrowFunction::modifiers_), opt(&FunctionLikeBase::type_parameters),
         need(&FunctionLikeBase::parameters), opt(&FunctionLikeBase::type), opt(&ArrowFunction::full_signature),
         need(&ArrowFunction::equals_greater_than_token), need(&BodyBase::body))
};

struct FunctionExpression : PrimaryExpressionBase,
                            DeclarationBase,
                            ModifiersBase,
                            FunctionLikeWithBodyBase,
                            FlowNodeBase,
                            CompositeBase {
    P<Node> name_{};
    P<FlowNode> return_flow_node{};
    Node* name() { return name_; }
    NODE(FunctionExpression, KindFunctionExpression, opt(&FunctionExpression::modifiers_),
         opt(&FunctionExpression::asterisk_token), opt(&FunctionExpression::name_),
         opt(&FunctionLikeBase::type_parameters), need(&FunctionLikeBase::parameters), opt(&FunctionLikeBase::type),
         opt(&FunctionExpression::full_signature), need(&BodyBase::body))
};

struct AsExpression : ExpressionBase {
    P<Node> expression{};
    P<Node> type{};
    NODE(AsExpression, KindAsExpression, need(&AsExpression::expression), need(&AsExpression::type))
};

struct SatisfiesExpression : ExpressionBase {
    P<Node> expression{};
    P<Node> type{};
    NODE(SatisfiesExpression, KindSatisfiesExpression, need(&SatisfiesExpression::expression),
         need(&SatisfiesExpression::type))
};

struct NewExpression : PrimaryExpressionBase, CompositeBase {
    P<Node> expression{};
    P<NodeList> type_arguments{};
    P<NodeList> arguments{};
    NODE(NewExpression, KindNewExpression, need(&NewExpression::expression), opt(&NewExpression::type_arguments),
         opt(&NewExpression::arguments))
};

struct MetaProperty : PrimaryExpressionBase, FlowNodeBase, CompositeBase {
    Kind keyword_token{};
    P<Node> name_{};
    Node* name() { return name_; }
    NODE(MetaProperty, KindMetaProperty, val(&MetaProperty::keyword_token), need(&MetaProperty::name_))
};

struct NonNullExpression : LeftHandSideExpressionBase {
    P<Node> expression{};
    NODE(NonNullExpression, KindNonNullExpression, need(&NonNullExpression::expression))
};

struct SpreadElement : ExpressionBase {
    P<Node> expression{};
    NODE(SpreadElement, KindSpreadElement, need(&SpreadElement::expression))
};

struct TemplateExpression : PrimaryExpressionBase, CompositeBase {
    P<Node> head{};
    P<NodeList> template_spans{};
    NODE(TemplateExpression, KindTemplateExpression, need(&TemplateExpression::head),
         need(&TemplateExpression::template_spans))
};

struct TemplateSpan : NodeBase {
    P<Node> expression{};
    P<Node> literal{};
    NODE(TemplateSpan, KindTemplateSpan, need(&TemplateSpan::expression), need(&TemplateSpan::literal))
};

struct TaggedTemplateExpression : MemberExpressionBase, CompositeBase {
    P<Node> tag{};
    P<Node> question_dot_token{};
    P<NodeList> type_arguments{};
    P<Node> template_{};
    NODE(TaggedTemplateExpression, KindTaggedTemplateExpression, need(&TaggedTemplateExpression::tag),
         opt(&TaggedTemplateExpression::question_dot_token), opt(&TaggedTemplateExpression::type_arguments),
         need(&TaggedTemplateExpression::template_))
};

struct ArrayLiteralExpression : PrimaryExpressionBase, CompositeBase {
    P<NodeList> elements{};
    bool multi_line{};
    NODE(ArrayLiteralExpression, KindArrayLiteralExpression, need(&ArrayLiteralExpression::elements),
         val(&ArrayLiteralExpression::multi_line))
};

struct ObjectLiteralExpression : PrimaryExpressionBase, DeclarationBase, CompositeBase {
    P<NodeList> properties{};
    bool multi_line{};
    NODE(ObjectLiteralExpression, KindObjectLiteralExpression, need(&ObjectLiteralExpression::properties),
         val(&ObjectLiteralExpression::multi_line))
};

struct SpreadAssignment : ObjectLiteralElementBase, NodeBase, DeclarationBase {
    P<Node> expression{};
    NODE(SpreadAssignment, KindSpreadAssignment, need(&SpreadAssignment::expression))
};

struct ShorthandPropertyAssignment : ObjectLiteralElementBase,
                                     NodeBase,
                                     DeclarationBase,
                                     NamedMemberBase,
                                     CompositeBase {
    P<Node> type{};
    P<Node> equals_token{};
    P<Node> object_assignment_initializer{};
    Node* name() { return name_; }
    NODE(ShorthandPropertyAssignment, KindShorthandPropertyAssignment, opt(&ShorthandPropertyAssignment::modifiers_),
         need(&ShorthandPropertyAssignment::name_), opt(&NamedMemberBase::postfix_token),
         opt(&ShorthandPropertyAssignment::type), opt(&ShorthandPropertyAssignment::equals_token),
         opt(&ShorthandPropertyAssignment::object_assignment_initializer))
};

struct DeleteExpression : UnaryExpressionBase {
    P<Node> expression{};
    NODE(DeleteExpression, KindDeleteExpression, need(&DeleteExpression::expression))
};

struct TypeOfExpression : UnaryExpressionBase {
    P<Node> expression{};
    NODE(TypeOfExpression, KindTypeOfExpression, need(&TypeOfExpression::expression))
};

struct VoidExpression : UnaryExpressionBase {
    P<Node> expression{};
    NODE(VoidExpression, KindVoidExpression, need(&VoidExpression::expression))
};

struct AwaitExpression : UnaryExpressionBase {
    P<Node> expression{};
    NODE(AwaitExpression, KindAwaitExpression, need(&AwaitExpression::expression))
};

struct TypeAssertion : UnaryExpressionBase {
    P<Node> type{};
    P<Node> expression{};
    NODE(TypeAssertion, KindTypeAssertionExpression, need(&TypeAssertion::type), need(&TypeAssertion::expression))
};

struct ConditionalTypeNode : TypeNodeBase, LocalsContainerBase {
    P<Node> check_type{};
    P<Node> extends_type{};
    P<Node> true_type{};
    P<Node> false_type{};
    NODE(ConditionalTypeNode, KindConditionalType, need(&ConditionalTypeNode::check_type),
         need(&ConditionalTypeNode::extends_type), need(&ConditionalTypeNode::true_type),
         need(&ConditionalTypeNode::false_type))
};

struct InferTypeNode : TypeNodeBase {
    P<Node> type_parameter{};
    NODE(InferTypeNode, KindInferType, need(&InferTypeNode::type_parameter))
};

struct ThisTypeNode : TypeNodeBase {
    NODE(ThisTypeNode, KindThisType)
};

struct TypePredicateNode : TypeNodeBase {
    P<Node> asserts_modifier{};
    P<Node> parameter_name{};
    P<Node> type{};
    NODE(TypePredicateNode, KindTypePredicate, opt(&TypePredicateNode::asserts_modifier),
         need(&TypePredicateNode::parameter_name), opt(&TypePredicateNode::type))
};

struct ImportAttribute : NodeBase, CompositeBase {
    P<Node> name_{};
    P<Node> value{};
    Node* name() { return name_; }
    NODE(ImportAttribute, KindImportAttribute, need(&ImportAttribute::name_), need(&ImportAttribute::value))
};

struct ImportAttributes : NodeBase, CompositeBase {
    Kind token{};
    P<NodeList> attributes{};
    bool multi_line{};
    NODE(ImportAttributes, KindImportAttributes, val(&ImportAttributes::token), need(&ImportAttributes::attributes),
         val(&ImportAttributes::multi_line))
};

struct TypeQueryNode : NodeWithTypeArgumentsBase {
    P<Node> expr_name{};
    NODE(TypeQueryNode, KindTypeQuery, need(&TypeQueryNode::expr_name), opt(&NodeWithTypeArgumentsBase::type_arguments))
};

struct MappedTypeNode : TypeNodeBase, DeclarationBase, LocalsContainerBase {
    P<Node> readonly_token{};
    P<Node> type_parameter{};
    P<Node> name_type{};
    P<Node> question_token{};
    P<Node> type{};
    P<NodeList> members{};
    NODE(MappedTypeNode, KindMappedType, opt(&MappedTypeNode::readonly_token), need(&MappedTypeNode::type_parameter),
         opt(&MappedTypeNode::name_type), opt(&MappedTypeNode::question_token), opt(&MappedTypeNode::type),
         opt(&MappedTypeNode::members))
};

struct TupleTypeNode : TypeNodeBase {
    P<NodeList> elements{};
    NODE(TupleTypeNode, KindTupleType, need(&TupleTypeNode::elements))
};

struct NamedTupleMember : TypeNodeBase, DeclarationBase {
    P<Node> dot_dot_dot_token{};
    P<Node> name_{};
    P<Node> question_token{};
    P<Node> type{};
    Node* name() { return name_; }
    NODE(NamedTupleMember, KindNamedTupleMember, opt(&NamedTupleMember::dot_dot_dot_token),
         need(&NamedTupleMember::name_), opt(&NamedTupleMember::question_token), need(&NamedTupleMember::type))
};

struct OptionalTypeNode : TypeNodeBase {
    P<Node> type{};
    NODE(OptionalTypeNode, KindOptionalType, need(&OptionalTypeNode::type))
};

struct RestTypeNode : TypeNodeBase {
    P<Node> type{};
    NODE(RestTypeNode, KindRestType, need(&RestTypeNode::type))
};

struct ConstructorTypeNode : FunctionOrConstructorTypeNodeBase {
    NODE(ConstructorTypeNode, KindConstructorType, opt(&ConstructorTypeNode::modifiers_),
         opt(&FunctionLikeBase::type_parameters), need(&FunctionLikeBase::parameters), need(&FunctionLikeBase::type))
};

struct TemplateHead : NodeBase, TemplateLiteralLikeNodeBase {
    NODE(TemplateHead, KindTemplateHead, val(&LiteralLikeNodeBase::text), val(&TemplateHead::raw_text),
         val(&TemplateHead::template_flags))
};

struct TemplateMiddle : NodeBase, TemplateLiteralLikeNodeBase {
    NODE(TemplateMiddle, KindTemplateMiddle, val(&LiteralLikeNodeBase::text), val(&TemplateMiddle::raw_text),
         val(&TemplateMiddle::template_flags))
};

struct TemplateTail : NodeBase, TemplateLiteralLikeNodeBase {
    NODE(TemplateTail, KindTemplateTail, val(&LiteralLikeNodeBase::text), val(&TemplateTail::raw_text),
         val(&TemplateTail::template_flags))
};

struct TemplateLiteralTypeNode : TypeNodeBase {
    P<Node> head{};
    P<NodeList> template_spans{};
    NODE(TemplateLiteralTypeNode, KindTemplateLiteralType, need(&TemplateLiteralTypeNode::head),
         need(&TemplateLiteralTypeNode::template_spans))
};

struct TemplateLiteralTypeSpan : TypeNodeBase {
    P<Node> type{};
    P<Node> literal{};
    NODE(TemplateLiteralTypeSpan, KindTemplateLiteralTypeSpan, need(&TemplateLiteralTypeSpan::type),
         need(&TemplateLiteralTypeSpan::literal))
};

struct SyntheticExpression : ExpressionBase {
    Any type{};
    bool is_spread{};
    P<Node> tuple_name_source{};
    NODE(SyntheticExpression, KindSyntheticExpression, val(&SyntheticExpression::type),
         val(&SyntheticExpression::is_spread), opt(&SyntheticExpression::tuple_name_source))
};

struct PartiallyEmittedExpression : LeftHandSideExpressionBase {
    P<Node> expression{};
    NODE(PartiallyEmittedExpression, KindPartiallyEmittedExpression, need(&PartiallyEmittedExpression::expression))
};

struct JsxElement : PrimaryExpressionBase, CompositeBase {
    P<Node> opening_element{};
    P<NodeList> children{};
    P<Node> closing_element{};
    NODE(JsxElement, KindJsxElement, need(&JsxElement::opening_element), need(&JsxElement::children),
         need(&JsxElement::closing_element))
};

struct JsxAttributes : PrimaryExpressionBase, DeclarationBase, CompositeBase {
    P<NodeList> properties{};
    NODE(JsxAttributes, KindJsxAttributes, need(&JsxAttributes::properties))
};

struct JsxNamespacedName : ExpressionBase, CompositeBase {
    P<Node> namespace_{};
    P<Node> name_{};
    Node* name() { return name_; }
    NODE(JsxNamespacedName, KindJsxNamespacedName, need(&JsxNamespacedName::namespace_),
         need(&JsxNamespacedName::name_))
};

struct JsxOpeningElement : ExpressionBase, CompositeBase {
    P<Node> tag_name{};
    P<NodeList> type_arguments{};
    P<Node> attributes{};
    NODE(JsxOpeningElement, KindJsxOpeningElement, need(&JsxOpeningElement::tag_name),
         opt(&JsxOpeningElement::type_arguments), need(&JsxOpeningElement::attributes))
};

struct JsxSelfClosingElement : PrimaryExpressionBase, CompositeBase {
    P<Node> tag_name{};
    P<NodeList> type_arguments{};
    P<Node> attributes{};
    NODE(JsxSelfClosingElement, KindJsxSelfClosingElement, need(&JsxSelfClosingElement::tag_name),
         opt(&JsxSelfClosingElement::type_arguments), need(&JsxSelfClosingElement::attributes))
};

struct JsxFragment : PrimaryExpressionBase, CompositeBase {
    P<Node> opening_fragment{};
    P<NodeList> children{};
    P<Node> closing_fragment{};
    NODE(JsxFragment, KindJsxFragment, need(&JsxFragment::opening_fragment), need(&JsxFragment::children),
         need(&JsxFragment::closing_fragment))
};

struct JsxOpeningFragment : ExpressionBase {
    NODE(JsxOpeningFragment, KindJsxOpeningFragment)
};

struct JsxClosingFragment : ExpressionBase {
    NODE(JsxClosingFragment, KindJsxClosingFragment)
};

struct JsxAttribute : NodeBase, DeclarationBase, CompositeBase {
    P<Node> name_{};
    P<Node> initializer{};
    Node* name() { return name_; }
    NODE(JsxAttribute, KindJsxAttribute, need(&JsxAttribute::name_), opt(&JsxAttribute::initializer))
};

struct JsxSpreadAttribute : ObjectLiteralElementBase, NodeBase, DeclarationBase {
    P<Node> expression{};
    NODE(JsxSpreadAttribute, KindJsxSpreadAttribute, need(&JsxSpreadAttribute::expression))
};

struct JsxClosingElement : NodeBase {
    P<Node> tag_name{};
    NODE(JsxClosingElement, KindJsxClosingElement, need(&JsxClosingElement::tag_name))
};

struct JsxExpression : ExpressionBase {
    P<Node> dot_dot_dot_token{};
    P<Node> expression{};
    NODE(JsxExpression, KindJsxExpression, opt(&JsxExpression::dot_dot_dot_token), opt(&JsxExpression::expression))
};

struct JsxText : ExpressionBase, LiteralLikeNodeBase {
    bool contains_only_trivia_white_spaces{};
    NODE(JsxText, KindJsxText, val(&LiteralLikeNodeBase::text), val(&JsxText::contains_only_trivia_white_spaces))
};

struct JSDocTypeExpression : TypeNodeBase {
    P<Node> type{};
    NODE(JSDocTypeExpression, KindJSDocTypeExpression, need(&JSDocTypeExpression::type))
};

struct JSDocNonNullableType : JSDocTypeBase {
    P<Node> type{};
    NODE(JSDocNonNullableType, KindJSDocNonNullableType, need(&JSDocNonNullableType::type))
};

struct JSDocNullableType : JSDocTypeBase {
    P<Node> type{};
    NODE(JSDocNullableType, KindJSDocNullableType, need(&JSDocNullableType::type))
};

struct JSDocAllType : JSDocTypeBase {
    NODE(JSDocAllType, KindJSDocAllType)
};

struct JSDocVariadicType : JSDocTypeBase {
    P<Node> type{};
    NODE(JSDocVariadicType, KindJSDocVariadicType, need(&JSDocVariadicType::type))
};

struct JSDocOptionalType : JSDocTypeBase {
    P<Node> type{};
    NODE(JSDocOptionalType, KindJSDocOptionalType, need(&JSDocOptionalType::type))
};

struct JSDocTypeTag : JSDocTagBase {
    P<Node> type_expression{};
    NODE(JSDocTypeTag, KindJSDocTypeTag, need(&JSDocTagBase::tag_name), need(&JSDocTypeTag::type_expression),
         opt(&JSDocTypeTag::comment))
};

struct JSDocTemplateTag : JSDocTagBase {
    P<Node> constraint{};
    P<NodeList> type_parameters{};
    NODE(JSDocTemplateTag, KindJSDocTemplateTag, need(&JSDocTagBase::tag_name), opt(&JSDocTemplateTag::constraint),
         need(&JSDocTemplateTag::type_parameters), opt(&JSDocTemplateTag::comment))
};

struct JSDocReturnTag : JSDocTagBase {
    P<Node> type_expression{};
    NODE(JSDocReturnTag, KindJSDocReturnTag, need(&JSDocTagBase::tag_name), opt(&JSDocReturnTag::type_expression),
         opt(&JSDocReturnTag::comment))
};

struct JSDocPublicTag : JSDocTagBase {
    NODE(JSDocPublicTag, KindJSDocPublicTag, need(&JSDocTagBase::tag_name), opt(&JSDocPublicTag::comment))
};

struct JSDocPrivateTag : JSDocTagBase {
    NODE(JSDocPrivateTag, KindJSDocPrivateTag, need(&JSDocTagBase::tag_name), opt(&JSDocPrivateTag::comment))
};

struct JSDocProtectedTag : JSDocTagBase {
    NODE(JSDocProtectedTag, KindJSDocProtectedTag, need(&JSDocTagBase::tag_name), opt(&JSDocProtectedTag::comment))
};

struct JSDocReadonlyTag : JSDocTagBase {
    NODE(JSDocReadonlyTag, KindJSDocReadonlyTag, need(&JSDocTagBase::tag_name), opt(&JSDocReadonlyTag::comment))
};

struct JSDocOverrideTag : JSDocTagBase {
    NODE(JSDocOverrideTag, KindJSDocOverrideTag, need(&JSDocTagBase::tag_name), opt(&JSDocOverrideTag::comment))
};

struct JSDocSeeTag : JSDocTagBase {
    P<Node> name_expression{};
    NODE(JSDocSeeTag, KindJSDocSeeTag, need(&JSDocTagBase::tag_name), opt(&JSDocSeeTag::name_expression),
         opt(&JSDocSeeTag::comment))
};

struct JSDocImplementsTag : JSDocTagBase {
    P<Node> class_name{};
    NODE(JSDocImplementsTag, KindJSDocImplementsTag, need(&JSDocTagBase::tag_name),
         need(&JSDocImplementsTag::class_name), opt(&JSDocImplementsTag::comment))
};

struct JSDocAugmentsTag : JSDocTagBase {
    P<Node> class_name{};
    NODE(JSDocAugmentsTag, KindJSDocAugmentsTag, need(&JSDocTagBase::tag_name), need(&JSDocAugmentsTag::class_name),
         opt(&JSDocAugmentsTag::comment))
};

struct JSDocSatisfiesTag : JSDocTagBase {
    P<Node> type_expression{};
    NODE(JSDocSatisfiesTag, KindJSDocSatisfiesTag, need(&JSDocTagBase::tag_name),
         need(&JSDocSatisfiesTag::type_expression), opt(&JSDocSatisfiesTag::comment))
};

struct JSDocThrowsTag : JSDocTagBase {
    P<Node> type_expression{};
    NODE(JSDocThrowsTag, KindJSDocThrowsTag, need(&JSDocTagBase::tag_name), opt(&JSDocThrowsTag::type_expression),
         opt(&JSDocThrowsTag::comment))
};

struct JSDocThisTag : JSDocTagBase {
    P<Node> type_expression{};
    NODE(JSDocThisTag, KindJSDocThisTag, need(&JSDocTagBase::tag_name), need(&JSDocThisTag::type_expression),
         opt(&JSDocThisTag::comment))
};

struct JSDocImportTag : JSDocTagBase {
    P<Node> import_clause{};
    P<Node> module_specifier{};
    P<Node> attributes{};
    NODE(JSDocImportTag, KindJSDocImportTag, need(&JSDocTagBase::tag_name), opt(&JSDocImportTag::import_clause),
         need(&JSDocImportTag::module_specifier), opt(&JSDocImportTag::attributes), opt(&JSDocImportTag::comment))
};

struct JSDocCallbackTag : JSDocTagBase {
    P<Node> type_expression{};
    P<Node> name_{};
    Node* name() { return name_; }
    NODE(JSDocCallbackTag, KindJSDocCallbackTag, need(&JSDocTagBase::tag_name),
         need(&JSDocCallbackTag::type_expression), opt(&JSDocCallbackTag::name_), opt(&JSDocCallbackTag::comment))
};

struct JSDocOverloadTag : JSDocTagBase {
    P<Node> type_expression{};
    NODE(JSDocOverloadTag, KindJSDocOverloadTag, need(&JSDocTagBase::tag_name),
         need(&JSDocOverloadTag::type_expression), opt(&JSDocOverloadTag::comment))
};

struct JSDocTypedefTag : JSDocTagBase {
    P<Node> type_expression{};
    P<Node> name_{};
    Node* name() { return name_; }
    NODE(JSDocTypedefTag, KindJSDocTypedefTag, need(&JSDocTagBase::tag_name), opt(&JSDocTypedefTag::type_expression),
         opt(&JSDocTypedefTag::name_), opt(&JSDocTypedefTag::comment))
};

struct JSDocSignature : JSDocTypeBase, DeclarationBase {
    P<NodeList> type_parameters{};
    P<NodeList> parameters{};
    P<Node> type{};
    NODE(JSDocSignature, KindJSDocSignature, opt(&JSDocSignature::type_parameters), need(&JSDocSignature::parameters),
         opt(&JSDocSignature::type))
};

struct JSDocNameReference : TypeNodeBase {
    P<Node> name_{};
    Node* name() { return name_; }
    NODE(JSDocNameReference, KindJSDocNameReference, need(&JSDocNameReference::name_))
};

struct ModuleDeclaration : StatementBase,
                           DeclarationBase,
                           ExportableBase,
                           ModifiersBase,
                           LocalsContainerBase,
                           BodyBase,
                           CompositeBase {
    Kind keyword{};
    P<Node> name_{};
    P<Node> attributes{};
    Node* name() { return name_; }
    NODE(ModuleDeclaration, KindModuleDeclaration, opt(&ModuleDeclaration::modifiers_),
         val(&ModuleDeclaration::keyword), need(&ModuleDeclaration::name_), opt(&ModuleDeclaration::attributes),
         opt(&BodyBase::body))
};

struct ImportEqualsDeclaration : StatementBase, DeclarationBase, ExportableBase, ModifiersBase, CompositeBase {
    bool is_type_only{};
    P<Node> name_{};
    P<Node> module_reference{};
    Node* name() { return name_; }
    NODE(ImportEqualsDeclaration, KindImportEqualsDeclaration, opt(&ImportEqualsDeclaration::modifiers_),
         val(&ImportEqualsDeclaration::is_type_only), need(&ImportEqualsDeclaration::name_),
         need(&ImportEqualsDeclaration::module_reference))
};

struct ExportDeclaration : StatementBase, DeclarationBase, ModifiersBase, CompositeBase {
    bool is_type_only{};
    P<Node> export_clause{};
    P<Node> module_specifier{};
    P<Node> attributes{};
    NODE(ExportDeclaration, KindExportDeclaration, opt(&ExportDeclaration::modifiers_),
         val(&ExportDeclaration::is_type_only), opt(&ExportDeclaration::export_clause),
         opt(&ExportDeclaration::module_specifier), opt(&ExportDeclaration::attributes))
};

struct ImportTypeNode : NodeWithTypeArgumentsBase {
    bool is_type_of{};
    P<Node> argument{};
    P<Node> attributes{};
    P<Node> qualifier{};
    NODE(ImportTypeNode, KindImportType, val(&ImportTypeNode::is_type_of), need(&ImportTypeNode::argument),
         opt(&ImportTypeNode::attributes), opt(&ImportTypeNode::qualifier),
         opt(&NodeWithTypeArgumentsBase::type_arguments))
};

struct ImportClause : NodeBase, DeclarationBase, ExportableBase, CompositeBase {
    Kind phase_modifier{};
    P<Node> name_{};
    P<Node> named_bindings{};
    Node* name() { return name_; }
    NODE(ImportClause, KindImportClause, val(&ImportClause::phase_modifier), opt(&ImportClause::name_),
         opt(&ImportClause::named_bindings))
};

struct JSDocLink : JSDocCommentBase {
    P<Node> name_{};
    Node* name() { return name_; }
    NODE(JSDocLink, KindJSDocLink, opt(&JSDocLink::name_), val(&JSDocLink::text_))
};

struct JSDocLinkPlain : JSDocCommentBase {
    P<Node> name_{};
    Node* name() { return name_; }
    NODE(JSDocLinkPlain, KindJSDocLinkPlain, opt(&JSDocLinkPlain::name_), val(&JSDocLinkPlain::text_))
};

struct JSDocLinkCode : JSDocCommentBase {
    P<Node> name_{};
    Node* name() { return name_; }
    NODE(JSDocLinkCode, KindJSDocLinkCode, opt(&JSDocLinkCode::name_), val(&JSDocLinkCode::text_))
};

struct SyntheticReferenceExpression : ExpressionBase {
    P<Node> expression{};
    P<Node> this_arg{};
    NODE(SyntheticReferenceExpression, KindSyntheticReferenceExpression,
         need(&SyntheticReferenceExpression::expression), need(&SyntheticReferenceExpression::this_arg))
};

struct JSDocTypeLiteral : JSDocTypeBase, DeclarationBase {
    Slice<Node*> jsdoc_property_tags{};
    bool is_array_type{};
    NODE(JSDocTypeLiteral, KindJSDocTypeLiteral, need(&JSDocTypeLiteral::jsdoc_property_tags),
         val(&JSDocTypeLiteral::is_array_type))
};

struct JSDocParameterOrPropertyTag : JSDocTagBase {
    P<Node> name_{};
    bool is_bracketed{};
    P<Node> type_expression{};
    bool is_name_first{};
    Node* name() { return name_; }
    FIELDS(need(&JSDocTagBase::tag_name), need(&JSDocParameterOrPropertyTag::name_),
           val(&JSDocParameterOrPropertyTag::is_bracketed), opt(&JSDocParameterOrPropertyTag::type_expression),
           val(&JSDocParameterOrPropertyTag::is_name_first), opt(&JSDocTagBase::comment))
};

struct FlowNode {
    FlowFlags flags{};
    P<Node> node{};
    P<FlowNode> antecedent{};
    P<FlowList> antecedents{};
    P<FlowNode> skip{};
    u32 run{};
    u64 names{};
    u64 own{};
};

struct FlowList {
    P<FlowNode> flow{};
    P<FlowList> next{};
};

struct FlowSwitchClauseData : NodeBase {
    P<Node> switch_statement{};
    i32 clause_start{};
    i32 clause_end{};
    bool is_empty() { return clause_start == clause_end; }
};

struct FlowReduceLabelData : NodeBase {
    P<FlowNode> target{};
    P<FlowList> antecedents{};
};

struct Anon1 {
    P<Node> parent{};
    Func<bool(Node*)> visit{};
};

constexpr Str _kind_name =
    "KindUnknownKindEndOfFileKindSingleLineCommentTriviaKindMultiLineCommentTriviaKindNewLineTriviaKindWhitespaceTrivia"
    "KindConflictMarkerTr"
    "iviaKindNonTextFileMarkerTriviaKindNumericLiteralKindBigIntLiteralKindStringLiteralKindJsxTextKindJsxTextAllWhiteS"
    "pacesKindRegularExpr"
    "essionLiteralKindNoSubstitutionTemplateLiteralKindTemplateHeadKindTemplateMiddleKindTemplateTailKindOpenBraceToken"
    "KindCloseBraceTokenK"
    "indOpenParenTokenKindCloseParenTokenKindOpenBracketTokenKindCloseBracketTokenKindDotTokenKindDotDotDotTokenKindSem"
    "icolonTokenKindComma"
    "TokenKindQuestionDotTokenKindLessThanTokenKindLessThanSlashTokenKindGreaterThanTokenKindLessThanEqualsTokenKindGre"
    "aterThanEqualsTokenK"
    "indEqualsEqualsTokenKindExclamationEqualsTokenKindEqualsEqualsEqualsTokenKindExclamationEqualsEqualsTokenKindEqual"
    "sGreaterThanTokenKin"
    "dPlusTokenKindMinusTokenKindAsteriskTokenKindAsteriskAsteriskTokenKindSlashTokenKindPercentTokenKindPlusPlusTokenK"
    "indMinusMinusTokenKi"
    "ndLessThanLessThanTokenKindGreaterThanGreaterThanTokenKindGreaterThanGreaterThanGreaterThanTokenKindAmpersandToken"
    "KindBarTokenKindCare"
    "tTokenKindExclamationTokenKindTildeTokenKindAmpersandAmpersandTokenKindBarBarTokenKindQuestionTokenKindColonTokenK"
    "indAtTokenKindQuesti"
    "onQuestionTokenKindBacktickTokenKindHashTokenKindEqualsTokenKindPlusEqualsTokenKindMinusEqualsTokenKindAsteriskEqu"
    "alsTokenKindAsterisk"
    "AsteriskEqualsTokenKindSlashEqualsTokenKindPercentEqualsTokenKindLessThanLessThanEqualsTokenKindGreaterThanGreater"
    "ThanEqualsTokenKindG"
    "reaterThanGreaterThanGreaterThanEqualsTokenKindAmpersandEqualsTokenKindBarEqualsTokenKindBarBarEqualsTokenKindAmpe"
    "rsandAmpersandEquals"
    "TokenKindQuestionQuestionEqualsTokenKindCaretEqualsTokenKindIdentifierKindPrivateIdentifierKindJSDocCommentTextTok"
    "enKindBreakKeywordKi"
    "ndCaseKeywordKindCatchKeywordKindClassKeywordKindConstKeywordKindContinueKeywordKindDebuggerKeywordKindDefaultKeyw"
    "ordKindDeleteKeyword"
    "KindDoKeywordKindElseKeywordKindEnumKeywordKindExportKeywordKindExtendsKeywordKindFalseKeywordKindFinallyKeywordKi"
    "ndForKeywordKindFunc"
    "tionKeywordKindIfKeywordKindImportKeywordKindInKeywordKindInstanceOfKeywordKindNewKeywordKindNullKeywordKindReturn"
    "KeywordKindSuperKeyw"
    "ordKindSwitchKeywordKindThisKeywordKindThrowKeywordKindTrueKeywordKindTryKeywordKindTypeOfKeywordKindVarKeywordKin"
    "dVoidKeywordKindWhil"
    "eKeywordKindWithKeywordKindImplementsKeywordKindInterfaceKeywordKindLetKeywordKindPackageKeywordKindPrivateKeyword"
    "KindProtectedKeyword"
    "KindPublicKeywordKindStaticKeywordKindYieldKeywordKindAbstractKeywordKindAccessorKeywordKindAsKeywordKindAssertsKe"
    "ywordKindAssertKeywo"
    "rdKindAnyKeywordKindAsyncKeywordKindAwaitKeywordKindBooleanKeywordKindConstructorKeywordKindDeclareKeywordKindGetK"
    "eywordKindInferKeywo"
    "rdKindIntrinsicKeywordKindIsKeywordKindKeyOfKeywordKindModuleKeywordKindNamespaceKeywordKindNeverKeywordKindOutKey"
    "wordKindReadonlyKeyw"
    "ordKindRequireKeywordKindNumberKeywordKindObjectKeywordKindSatisfiesKeywordKindSetKeywordKindStringKeywordKindSymb"
    "olKeywordKindTypeKey"
    "wordKindUndefinedKeywordKindUniqueKeywordKindUnknownKeywordKindUsingKeywordKindFromKeywordKindGlobalKeywordKindBig"
    "IntKeywordKindOverri"
    "deKeywordKindOfKeywordKindDeferKeywordKindSourceKeywordKindQualifiedNameKindComputedPropertyNameKindTypeParameterK"
    "indParameterKindDeco"
    "ratorKindPropertySignatureKindPropertyDeclarationKindMethodSignatureKindMethodDeclarationKindClassStaticBlockDecla"
    "rationKindConstructo"
    "rKindGetAccessorKindSetAccessorKindCallSignatureKindConstructSignatureKindIndexSignatureKindTypePredicateKindTypeR"
    "eferenceKindFunction"
    "TypeKindConstructorTypeKindTypeQueryKindTypeLiteralKindArrayTypeKindTupleTypeKindOptionalTypeKindRestTypeKindUnion"
    "TypeKindIntersection"
    "TypeKindConditionalTypeKindInferTypeKindParenthesizedTypeKindThisTypeKindTypeOperatorKindIndexedAccessTypeKindMapp"
    "edTypeKindLiteralTyp"
    "eKindNamedTupleMemberKindTemplateLiteralTypeKindTemplateLiteralTypeSpanKindImportTypeKindObjectBindingPatternKindA"
    "rrayBindingPatternKi"
    "ndBindingElementKindArrayLiteralExpressionKindObjectLiteralExpressionKindPropertyAccessExpressionKindElementAccess"
    "ExpressionKindCallEx"
    "pressionKindNewExpressionKindTaggedTemplateExpressionKindTypeAssertionExpressionKindParenthesizedExpressionKindFun"
    "ctionExpressionKindA"
    "rrowFunctionKindDeleteExpressionKindTypeOfExpressionKindVoidExpressionKindAwaitExpressionKindPrefixUnaryExpression"
    "KindPostfixUnaryExpr"
    "essionKindBinaryExpressionKindConditionalExpressionKindTemplateExpressionKindYieldExpressionKindSpreadElementKindC"
    "lassExpressionKindOm"
    "ittedExpressionKindExpressionWithTypeArgumentsKindAsExpressionKindNonNullExpressionKindMetaPropertyKindSyntheticEx"
    "pressionKindSatisfie"
    "sExpressionKindTemplateSpanKindSemicolonClassElementKindBlockKindEmptyStatementKindVariableStatementKindExpression"
    "StatementKindIfState"
    "mentKindDoStatementKindWhileStatementKindForStatementKindForInStatementKindForOfStatementKindContinueStatementKind"
    "BreakStatementKindRe"
    "turnStatementKindWithStatementKindSwitchStatementKindLabeledStatementKindThrowStatementKindTryStatementKindDebugge"
    "rStatementKindVariab"
    "leDeclarationKindVariableDeclarationListKindFunctionDeclarationKindClassDeclarationKindInterfaceDeclarationKindTyp"
    "eAliasDeclarationKin"
    "dEnumDeclarationKindModuleDeclarationKindModuleBlockKindCaseBlockKindNamespaceExportDeclarationKindImportEqualsDec"
    "larationKindImportDe"
    "clarationKindImportClauseKindNamespaceImportKindNamedImportsKindImportSpecifierKindExportAssignmentKindExportDecla"
    "rationKindNamedExpor"
    "tsKindNamespaceExportKindExportSpecifierKindMissingDeclarationKindExternalModuleReferenceKindJsxElementKindJsxSelf"
    "ClosingElementKindJs"
    "xOpeningElementKindJsxClosingElementKindJsxFragmentKindJsxOpeningFragmentKindJsxClosingFragmentKindJsxAttributeKin"
    "dJsxAttributesKindJs"
    "xSpreadAttributeKindJsxExpressionKindJsxNamespacedNameKindCaseClauseKindDefaultClauseKindHeritageClauseKindCatchCl"
    "auseKindImportAttrib"
    "utesKindImportAttributeKindPropertyAssignmentKindShorthandPropertyAssignmentKindSpreadAssignmentKindEnumMemberKind"
    "SourceFileKindJSDocT"
    "ypeExpressionKindJSDocNameReferenceKindJSDocAllTypeKindJSDocNullableTypeKindJSDocNonNullableTypeKindJSDocOptionalT"
    "ypeKindJSDocVariadic"
    "TypeKindJSDocKindJSDocTextKindJSDocTypeLiteralKindJSDocSignatureKindJSDocLinkKindJSDocLinkCodeKindJSDocLinkPlainKi"
    "ndJSDocUnknownTagKin"
    "dJSDocAugmentsTagKindJSDocImplementsTagKindJSDocDeprecatedTagKindJSDocPublicTagKindJSDocPrivateTagKindJSDocProtect"
    "edTagKindJSDocReadon"
    "lyTagKindJSDocOverrideTagKindJSDocCallbackTagKindJSDocOverloadTagKindJSDocParameterTagKindJSDocReturnTagKindJSDocT"
    "hisTagKindJSDocTypeT"
    "agKindJSDocTemplateTagKindJSDocTypedefTagKindJSDocSeeTagKindJSDocPropertyTagKindJSDocThrowsTagKindJSDocSatisfiesTa"
    "gKindJSDocImportTagK"
    "indSyntaxListKindJSTypeAliasDeclarationKindJSImportDeclarationKindNotEmittedStatementKindPartiallyEmittedExpressio"
    "nKindSyntheticRefere"
    "nceExpressionKindNotEmittedTypeElementKindCountkindFlowSwitchClauseDatakindFlowReduceLabelData";
constexpr Str internal_symbol_name_prefix = "\376";
constexpr Str internal_symbol_name_call = "\376call";
constexpr Str internal_symbol_name_constructor = "\376constructor";
constexpr Str internal_symbol_name_new = "\376new";
constexpr Str internal_symbol_name_index = "\376index";
constexpr Str internal_symbol_name_export_star = "\376export";
constexpr Str internal_symbol_name_global = "\376global";
constexpr Str internal_symbol_name_missing = "\376missing";
constexpr Str internal_symbol_name_type = "\376type";
constexpr Str internal_symbol_name_object = "\376object";
constexpr Str internal_symbol_name_jsx_attributes = "\376jsxAttributes";
constexpr Str internal_symbol_name_class = "\376class";
constexpr Str internal_symbol_name_function = "\376function";
constexpr Str internal_symbol_name_computed = "\376computed";
constexpr Str internal_symbol_name_assignment_declaration = "\376assignment";
constexpr Str internal_symbol_name_instantiation_expression = "\376instantiationExpression";
constexpr Str internal_symbol_name_import_attributes = "\376importAttributes";
constexpr Str internal_symbol_name_export_equals = "export=";
constexpr Str internal_symbol_name_default = "default";
constexpr Str internal_symbol_name_this = "this";
constexpr Str internal_symbol_name_module_exports = "module.exports";
constexpr u32 block_id_offset = u32(1) << 31;
constexpr int block_id_size = 256;
bool is_file_forced_to_be_module_by_format(RootedFilePath file_name, CompilerOptions* options,
                                           SourceFileMetaData metadata);
Node* get_external_module_indicator(SourceFile* file, ExternalModuleIndicatorOptions opts);
Node* is_file_probably_external_module(SourceFile* source_file);
bool is_an_external_module_indicator_node(Node* node);
Node* get_import_meta_if_necessary(SourceFile* source_file);
Node* find_child_node(Node* root, Func<bool(Node*)> check);
Node* is_file_module_from_using_jsx_tag(SourceFile* file);
Node* walk_tree_for_jsx_tags(Node* node);
Symbol* new_symbol();
SymbolMap* new_symbol_table_with_capacity(int capacity);
bool position_is_synthesized(int pos);
Node* get_assignment_target(Node* node);
bool is_left_hand_side_expression(Node* node);
bool is_private_identifier_class_element_declaration(Node* node);
bool is_block_statement(Node* node);
bool is_function_block(Node* node);
bool is_catch_clause_variable_declaration_or_binding_element(Node* declaration);
Node* skip_partially_emitted_expressions(Node* node);
Func<bool(Node*)> new_parent_in_children_setter();
template <class F> INLINE Node* find_ancestor(Node* node, const F& callback) {
    for (; node; node = node->parent)
        if (callback(node)) return node;
    return nullptr;
}

template <class F> INLINE Node* find_ancestor_or_quit(Node* node, const F& callback) {
    for (; node; node = node->parent)
        if (auto r = callback(node); r != FindAncestorFalse) return r == FindAncestorTrue ? node : nullptr;
    return nullptr;
}

bool has_syntactic_modifier(Node* node, ModifierFlags flags);
bool has_accessor_modifier(Node* node);
Node* get_root_declaration(Node* node);
SLOW ModifierFlags combined_modifier_flags(Node* node);
NodeFlags get_combined_node_flags(Node* node);
bool is_import_meta(Node* node);
bool is_in_js_file(Node* node);
bool is_bindable_static_element_access_expression(Node* node, bool exclude_this_keyword);
bool is_literal_like_element_access(Node* node);
bool is_bindable_static_name_expression(Node* node, bool exclude_this_keyword);
Node* get_element_or_property_access_name(Node* node);
Node* try_get_class_extending_expression_with_type_arguments(Node* node);
Tup2<Node*, bool> try_get_class_implementing_or_extending_heritage_clause_element(Node* node);
Node* get_non_assigned_name_of_declaration(Node* declaration);
Node* get_assigned_name(Node* node);
JSDeclarationKind get_assignment_declaration_kind(Node* node);
bool is_bindable_object_define_property_call(Node* node);
bool is_dynamic_name(Node* name);
bool is_entity_name_expression(Node* node);
bool is_entity_name_expression_ex(Node* node, bool allow_js);
bool is_property_access_entity_name_expression(Node* node, bool allow_js);
bool is_element_access_entity_name_expression(Node* node, bool allow_js);
bool is_ambient_module_symbol_name(Str s);
Tup2<Str, bool> try_get_ambient_module_name_from_symbol_name(Str s);
bool is_commonjs_containing_module_kind(ModuleKind kind);
bool is_global_scope_augmentation(Node* node);
Slice<Node*> get_heritage_elements(Node* node, Kind kind);
Node* get_heritage_clause(Node* node, Kind kind);
NodeList* get_heritage_clauses(Node* node);
Node* get_this_container(Node* node, bool include_arrow_functions, bool include_class_computed_property_name);
bool is_import_node(Node* node);
bool is_any_import_syntax(Node* node);
Node* get_import_type_node_literal(Node* node);
bool is_in_expression_context(Node* node);
bool is_part_of_type_node(Node* node);
bool is_part_of_type_node_in_parent(Node* node);
bool is_part_of_type_expression_with_type_arguments(Node* node);
bool is_jsdoc_link_like(Node* node);
bool is_import_call(Node* node);
bool is_import_phase_meta_property(Node* node);
bool is_import_defer_meta_property(Node* node);
bool is_import_source_meta_property(Node* node);
bool is_import_meta_property(Node* node, Str name);
bool is_source_phase_import_call(Node* node);
Tup2<Str, bool> try_get_text_of_property_name(Node* name);
bool is_block_scope(Node* node, Node* parent_node);
ModuleInstanceState get_module_instance_state(Node* node, Slice<Node*> ancestors,
                                              HashMap<NodeId, ModuleInstanceState> visited);
ModuleInstanceState get_module_instance_state_cached(Node* node, Slice<Node*> ancestors,
                                                     HashMap<NodeId, ModuleInstanceState> visited);
ModuleInstanceState get_module_instance_state_worker(Node* node, Slice<Node*> ancestors,
                                                     HashMap<NodeId, ModuleInstanceState> visited);
ModuleInstanceState get_module_instance_state_for_alias_target(Node* node, Slice<Node*> ancestors,
                                                               HashMap<NodeId, ModuleInstanceState> visited);
bool node_has_name(Node* statement, Node* id);
bool is_const_type_reference(Node* node);
ModuleKind get_implied_node_format_for_emit_worker(RootedFilePath file_name, ModuleKind emit_module_kind,
                                                   SourceFileMetaData source_file_meta_data);
bool node_contains_position(Node* node, int position);
bool is_require_call(Node* node, bool require_string_literal_like_argument);
Pragma* get_pragma_from_source_file(SourceFile* file, Str name);
Str get_pragma_argument(Pragma* pragma, Str name);
bool is_variable_declaration_initialized_to_require(Node* node);
bool is_variable_declaration_initialized_with_require_helper(Node* node, bool allow_accessed_require);
bool is_module_exports_access_expression(Node* node);
Node* get_leftmost_access_expression(Node* expr);
bool is_this_in_name(Node* node);
bool is_parameter_property_modifier(Kind kind);
bool is_identifier_in_non_emitting_heritage_clause(Node* node);
bool is_part_of_possibly_valid_type_or_abstract_computed_property_name(Node* node);
bool is_shorthand_property_name_use_site(Node* use_site);
Node* get_non_augmentation_declaration(Symbol* symbol);
bool is_jsx_opening_like_element(Node* node);
int compare_node_positions(Node* n1, Node* n2);
bool node_is_decorated(bool use_legacy_decorators, Node* node, Node* parent, Node* grandparent);
bool child_is_decorated(bool use_legacy_decorators, Node* node, Node* parent);
AllAccessorDeclarations get_all_accessor_declarations(Slice<Node*> parent_declarations, Node* accessor);
bool is_proto_setter(Node* node);
AccessKind access_kind(Node* node);
AccessKind reverse_access_kind(AccessKind a);
bool is_declaration_node(Node* node);
bool equal_diagnostics_no_related_info(Diagnostic* d1, Diagnostic* d2);
bool equal_message_chain(Diagnostic* c1, Diagnostic* c2);
int compare_diagnostics(Diagnostic* d1, Diagnostic* d2);
bool is_literal_kind(Kind kind);
bool is_modifier_kind(Kind kind);
bool is_token_kind(Kind kind);
bool is_assignment_operator(Kind kind);
bool is_logical_or_coalescing_assignment_operator(Kind kind);
#define IS(NAME, KIND) \
    inline bool is_##NAME(Node* n) { return n->kind == Kind##KIND; }
IS(any_export_assignment, ExportAssignment) IS(identifier, Identifier) IS(private_identifier, PrivateIdentifier) IS(qualified_name, QualifiedName)
IS(computed_property_name, ComputedPropertyName) IS(decorator, Decorator) IS(empty_statement, EmptyStatement) IS(if_statement, IfStatement) IS(for_statement, ForStatement) IS(for_in_statement, ForInStatement)
IS(for_of_statement, ForOfStatement) IS(return_statement, ReturnStatement) IS(case_clause, CaseClause) IS(default_clause, DefaultClause) IS(catch_clause, CatchClause) IS(labeled_statement, LabeledStatement)
IS(expression_statement, ExpressionStatement) IS(block, Block) IS(variable_statement, VariableStatement) IS(variable_declaration, VariableDeclaration) IS(variable_declaration_list, VariableDeclarationList)
IS(object_binding_pattern, ObjectBindingPattern) IS(array_binding_pattern, ArrayBindingPattern) IS(parameter_declaration, Parameter) IS(binding_element, BindingElement)
IS(function_declaration, FunctionDeclaration) IS(class_declaration, ClassDeclaration) IS(class_expression, ClassExpression) IS(heritage_clause, HeritageClause) IS(interface_declaration, InterfaceDeclaration)
IS(type_alias_declaration, TypeAliasDeclaration) IS(js_type_alias_declaration, JSTypeAliasDeclaration) IS(enum_member, EnumMember) IS(enum_declaration, EnumDeclaration) IS(module_block, ModuleBlock)
IS(not_emitted_statement, NotEmittedStatement) IS(import_declaration, ImportDeclaration) IS(js_import_declaration, JSImportDeclaration) IS(external_module_reference, ExternalModuleReference) IS(namespace_import, NamespaceImport)
IS(export_assignment, ExportAssignment) IS(namespace_export_declaration, NamespaceExportDeclaration) IS(namespace_export, NamespaceExport) IS(export_specifier, ExportSpecifier)
IS(call_signature_declaration, CallSignature) IS(construct_signature_declaration, ConstructSignature)
IS(constructor_declaration, Constructor) IS(get_accessor_declaration, GetAccessor)
IS(set_accessor_declaration, SetAccessor) IS(index_signature_declaration, IndexSignature)
IS(method_signature_declaration, MethodSignature) IS(method_declaration, MethodDeclaration)
IS(property_signature_declaration, PropertySignature) IS(property_declaration, PropertyDeclaration) IS(class_static_block_declaration, ClassStaticBlockDeclaration)
IS(omitted_expression, OmittedExpression) IS(string_literal, StringLiteral) IS(numeric_literal, NumericLiteral) IS(big_int_literal, BigIntLiteral) IS(no_substitution_template_literal, NoSubstitutionTemplateLiteral)
IS(binary_expression, BinaryExpression) IS(prefix_unary_expression, PrefixUnaryExpression) IS(arrow_function, ArrowFunction) IS(function_expression, FunctionExpression) IS(as_expression, AsExpression)
IS(satisfies_expression, SatisfiesExpression) IS(conditional_expression, ConditionalExpression) IS(property_access_expression, PropertyAccessExpression) IS(element_access_expression, ElementAccessExpression)
IS(call_expression, CallExpression) IS(new_expression, NewExpression) IS(meta_property, MetaProperty) IS(non_null_expression, NonNullExpression) IS(spread_element, SpreadElement) IS(template_expression, TemplateExpression)
IS(template_span, TemplateSpan) IS(tagged_template_expression, TaggedTemplateExpression) IS(parenthesized_expression, ParenthesizedExpression) IS(array_literal_expression, ArrayLiteralExpression)
IS(object_literal_expression, ObjectLiteralExpression) IS(spread_assignment, SpreadAssignment) IS(property_assignment, PropertyAssignment) IS(shorthand_property_assignment, ShorthandPropertyAssignment)
IS(type_of_expression, TypeOfExpression) IS(void_expression, VoidExpression) IS(await_expression, AwaitExpression) IS(union_type_node, UnionType)
IS(conditional_type_node, ConditionalType) IS(type_operator_node, TypeOperator) IS(infer_type_node, InferType)
IS(indexed_access_type_node, IndexedAccessType) IS(type_reference_node, TypeReference) IS(expression_with_type_arguments, ExpressionWithTypeArguments)
IS(literal_type_node, LiteralType) IS(this_type_node, ThisType) IS(type_predicate_node, TypePredicate) IS(import_attributes, ImportAttributes)
IS(type_query_node, TypeQuery) IS(mapped_type_node, MappedType) IS(type_literal_node, TypeLiteral)
IS(tuple_type_node, TupleType) IS(named_tuple_member, NamedTupleMember) IS(optional_type_node, OptionalType) IS(rest_type_node, RestType)
IS(parenthesized_type_node, ParenthesizedType) IS(function_type_node, FunctionType)
IS(constructor_type_node, ConstructorType) IS(template_literal_type_span, TemplateLiteralTypeSpan) IS(synthetic_expression, SyntheticExpression)
IS(partially_emitted_expression, PartiallyEmittedExpression) IS(jsx_element, JsxElement) IS(jsx_attributes, JsxAttributes) IS(jsx_namespaced_name, JsxNamespacedName) IS(jsx_opening_element, JsxOpeningElement)
IS(jsx_self_closing_element, JsxSelfClosingElement) IS(jsx_fragment, JsxFragment) IS(jsx_opening_fragment, JsxOpeningFragment) IS(jsx_attribute, JsxAttribute) IS(jsx_spread_attribute, JsxSpreadAttribute)
IS(jsx_expression, JsxExpression) IS(jsx_text, JsxText) IS(jsdoc_type_expression, JSDocTypeExpression) IS(jsdoc_non_nullable_type, JSDocNonNullableType) IS(jsdoc_nullable_type, JSDocNullableType) IS(jsdoc_type_tag, JSDocTypeTag)
IS(jsdoc_template_tag, JSDocTemplateTag) IS(jsdoc_return_tag, JSDocReturnTag) IS(jsdoc_deprecated_tag, JSDocDeprecatedTag) IS(jsdoc_implements_tag, JSDocImplementsTag) IS(jsdoc_augments_tag, JSDocAugmentsTag)
IS(jsdoc_satisfies_tag, JSDocSatisfiesTag) IS(jsdoc_import_tag, JSDocImportTag) IS(jsdoc_callback_tag, JSDocCallbackTag) IS(jsdoc_typedef_tag, JSDocTypedefTag) IS(jsdoc_name_reference, JSDocNameReference) IS(source_file, SourceFile)
IS(module_declaration, ModuleDeclaration) IS(import_equals_declaration, ImportEqualsDeclaration) IS(export_declaration, ExportDeclaration) IS(import_type_node, ImportType) IS(import_clause, ImportClause)
IS(import_specifier, ImportSpecifier) IS(type_parameter_declaration, TypeParameter) IS(jsdoc_parameter_tag, JSDocParameterTag)
#undef IS
#define AS(N, X) \
    inline Ast::X* Node::as_##N() { return static_cast<Ast::X*>(this); }
                                                                                                                            NODE_CASTS(
                                                                                                                                AS)
#undef AS

}
#include "ast/fields.h"
