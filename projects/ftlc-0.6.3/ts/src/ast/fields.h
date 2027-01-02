// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

#pragma once
namespace Ast {
#define NODES(N) \
  N(QualifiedName, QualifiedName) N(ComputedPropertyName, ComputedPropertyName) N(Decorator, Decorator) \
  N(IfStatement, IfStatement) N(DoStatement, DoStatement) N(WhileStatement, WhileStatement) \
  N(ForStatement, ForStatement) N(ForInStatement, ForInOrOfStatement) N(ForOfStatement, ForInOrOfStatement) \
  N(BreakStatement, BreakStatement) N(ContinueStatement, ContinueStatement) N(ReturnStatement, ReturnStatement) \
  N(WithStatement, WithStatement) N(SwitchStatement, SwitchStatement) N(CaseBlock, CaseBlock) \
  N(CaseClause, CaseClause) N(DefaultClause, DefaultClause) N(ThrowStatement, ThrowStatement) \
  N(TryStatement, TryStatement) N(CatchClause, CatchClause) N(LabeledStatement, LabeledStatement) \
  N(ExpressionStatement, ExpressionStatement) N(Block, Block) N(VariableStatement, VariableStatement) \
  N(VariableDeclaration, VariableDeclaration) N(VariableDeclarationList, VariableDeclarationList) \
  N(ObjectBindingPattern, BindingPattern) N(ArrayBindingPattern, BindingPattern) N(Parameter, ParameterDeclaration) \
  N(BindingElement, BindingElement) N(MissingDeclaration, MissingDeclaration) \
  N(FunctionDeclaration, FunctionDeclaration) N(ClassDeclaration, ClassDeclaration) \
  N(ClassExpression, ClassExpression) N(HeritageClause, HeritageClause) N(InterfaceDeclaration, InterfaceDeclaration) \
  N(TypeAliasDeclaration, TypeAliasDeclaration) N(JSTypeAliasDeclaration, TypeAliasDeclaration) \
  N(EnumMember, EnumMember) N(EnumDeclaration, EnumDeclaration) N(ModuleBlock, ModuleBlock) \
  N(ImportDeclaration, ImportDeclaration) N(JSImportDeclaration, ImportDeclaration) \
  N(ExternalModuleReference, ExternalModuleReference) N(NamespaceImport, NamespaceImport) \
  N(NamedImports, NamedImports) N(ExportAssignment, ExportAssignment) \
  N(NamespaceExportDeclaration, NamespaceExportDeclaration) N(NamespaceExport, NamespaceExport) \
  N(NamedExports, NamedExports) N(ExportSpecifier, ExportSpecifier) N(CallSignature, CallSignatureDeclaration) \
  N(ConstructSignature, ConstructSignatureDeclaration) N(Constructor, ConstructorDeclaration) \
  N(GetAccessor, GetAccessorDeclaration) N(SetAccessor, SetAccessorDeclaration) \
  N(IndexSignature, IndexSignatureDeclaration) N(MethodSignature, MethodSignatureDeclaration) \
  N(MethodDeclaration, MethodDeclaration) N(PropertySignature, PropertySignatureDeclaration) \
  N(PropertyDeclaration, PropertyDeclaration) N(ClassStaticBlockDeclaration, ClassStaticBlockDeclaration) \
  N(BinaryExpression, BinaryExpression) N(PrefixUnaryExpression, PrefixUnaryExpression) \
  N(PostfixUnaryExpression, PostfixUnaryExpression) N(YieldExpression, YieldExpression) \
  N(ArrowFunction, ArrowFunction) N(FunctionExpression, FunctionExpression) N(AsExpression, AsExpression) \
  N(SatisfiesExpression, SatisfiesExpression) N(ConditionalExpression, ConditionalExpression) \
  N(PropertyAccessExpression, PropertyAccessExpression) N(ElementAccessExpression, ElementAccessExpression) \
  N(CallExpression, CallExpression) N(NewExpression, NewExpression) N(MetaProperty, MetaProperty) \
  N(NonNullExpression, NonNullExpression) N(SpreadElement, SpreadElement) N(TemplateExpression, TemplateExpression) \
  N(TemplateSpan, TemplateSpan) N(TaggedTemplateExpression, TaggedTemplateExpression) \
  N(ParenthesizedExpression, ParenthesizedExpression) N(ArrayLiteralExpression, ArrayLiteralExpression) \
  N(ObjectLiteralExpression, ObjectLiteralExpression) N(SpreadAssignment, SpreadAssignment) \
  N(PropertyAssignment, PropertyAssignment) N(ShorthandPropertyAssignment, ShorthandPropertyAssignment) \
  N(DeleteExpression, DeleteExpression) N(TypeOfExpression, TypeOfExpression) N(VoidExpression, VoidExpression) \
  N(AwaitExpression, AwaitExpression) N(TypeAssertionExpression, TypeAssertion) N(UnionType, UnionTypeNode) \
  N(IntersectionType, IntersectionTypeNode) N(ConditionalType, ConditionalTypeNode) N(TypeOperator, TypeOperatorNode) \
  N(InferType, InferTypeNode) N(ArrayType, ArrayTypeNode) N(IndexedAccessType, IndexedAccessTypeNode) \
  N(TypeReference, TypeReferenceNode) N(ExpressionWithTypeArguments, ExpressionWithTypeArguments) \
  N(LiteralType, LiteralTypeNode) N(TypePredicate, TypePredicateNode) N(ImportAttribute, ImportAttribute) \
  N(ImportAttributes, ImportAttributes) N(TypeQuery, TypeQueryNode) N(MappedType, MappedTypeNode) \
  N(TypeLiteral, TypeLiteralNode) N(TupleType, TupleTypeNode) N(NamedTupleMember, NamedTupleMember) \
  N(OptionalType, OptionalTypeNode) N(RestType, RestTypeNode) N(ParenthesizedType, ParenthesizedTypeNode) \
  N(FunctionType, FunctionTypeNode) N(ConstructorType, ConstructorTypeNode) \
  N(TemplateLiteralType, TemplateLiteralTypeNode) N(TemplateLiteralTypeSpan, TemplateLiteralTypeSpan) \
  N(SyntheticExpression, SyntheticExpression) N(PartiallyEmittedExpression, PartiallyEmittedExpression) \
  N(JsxElement, JsxElement) N(JsxAttributes, JsxAttributes) N(JsxNamespacedName, JsxNamespacedName) \
  N(JsxOpeningElement, JsxOpeningElement) N(JsxSelfClosingElement, JsxSelfClosingElement) N(JsxFragment, JsxFragment) \
  N(JsxAttribute, JsxAttribute) N(JsxSpreadAttribute, JsxSpreadAttribute) N(JsxClosingElement, JsxClosingElement) \
  N(JsxExpression, JsxExpression) N(JSDoc, JSDoc) N(JSDocTypeExpression, JSDocTypeExpression) \
  N(JSDocNonNullableType, JSDocNonNullableType) N(JSDocNullableType, JSDocNullableType) \
  N(JSDocVariadicType, JSDocVariadicType) N(JSDocOptionalType, JSDocOptionalType) N(JSDocTypeTag, JSDocTypeTag) \
  N(JSDocUnknownTag, JSDocUnknownTag) N(JSDocTemplateTag, JSDocTemplateTag) N(JSDocReturnTag, JSDocReturnTag) \
  N(JSDocPublicTag, JSDocPublicTag) N(JSDocPrivateTag, JSDocPrivateTag) N(JSDocProtectedTag, JSDocProtectedTag) \
  N(JSDocReadonlyTag, JSDocReadonlyTag) N(JSDocOverrideTag, JSDocOverrideTag) \
  N(JSDocDeprecatedTag, JSDocDeprecatedTag) N(JSDocSeeTag, JSDocSeeTag) N(JSDocImplementsTag, JSDocImplementsTag) \
  N(JSDocAugmentsTag, JSDocAugmentsTag) N(JSDocSatisfiesTag, JSDocSatisfiesTag) N(JSDocThrowsTag, JSDocThrowsTag) \
  N(JSDocThisTag, JSDocThisTag) N(JSDocImportTag, JSDocImportTag) N(JSDocCallbackTag, JSDocCallbackTag) \
  N(JSDocOverloadTag, JSDocOverloadTag) N(JSDocTypedefTag, JSDocTypedefTag) N(JSDocSignature, JSDocSignature) \
  N(JSDocNameReference, JSDocNameReference) N(SourceFile, SourceFile) N(ModuleDeclaration, ModuleDeclaration) \
  N(ImportEqualsDeclaration, ImportEqualsDeclaration) N(ExportDeclaration, ExportDeclaration) \
  N(ImportType, ImportTypeNode) N(ImportClause, ImportClause) N(ImportSpecifier, ImportSpecifier) \
  N(JSDocLink, JSDocLink) N(JSDocLinkPlain, JSDocLinkPlain) N(JSDocLinkCode, JSDocLinkCode) \
  N(TypeParameter, TypeParameterDeclaration) N(SyntheticReferenceExpression, SyntheticReferenceExpression) \
  N(JSDocTypeLiteral, JSDocTypeLiteral) N(JSDocParameterTag, JSDocParameterOrPropertyTag) \
  N(JSDocPropertyTag, JSDocParameterOrPropertyTag)
#define LEAVES(N) \
  N(NumericLiteral, NumericLiteral) N(BigIntLiteral, BigIntLiteral) N(StringLiteral, StringLiteral) \
  N(JsxText, JsxText) N(RegularExpressionLiteral, RegularExpressionLiteral) \
  N(NoSubstitutionTemplateLiteral, NoSubstitutionTemplateLiteral) N(TemplateHead, TemplateHead) \
  N(TemplateMiddle, TemplateMiddle) N(TemplateTail, TemplateTail) N(Identifier, Identifier) \
  N(PrivateIdentifier, PrivateIdentifier) N(FalseKeyword, KeywordExpression) N(ImportKeyword, KeywordExpression) \
  N(NullKeyword, KeywordExpression) N(SuperKeyword, KeywordExpression) N(ThisKeyword, KeywordExpression) \
  N(TrueKeyword, KeywordExpression) N(VoidKeyword, KeywordTypeNode) N(AnyKeyword, KeywordTypeNode) \
  N(BooleanKeyword, KeywordTypeNode) N(IntrinsicKeyword, KeywordTypeNode) N(NeverKeyword, KeywordTypeNode) \
  N(NumberKeyword, KeywordTypeNode) N(ObjectKeyword, KeywordTypeNode) N(StringKeyword, KeywordTypeNode) \
  N(SymbolKeyword, KeywordTypeNode) N(UndefinedKeyword, KeywordTypeNode) N(UnknownKeyword, KeywordTypeNode) \
  N(BigIntKeyword, KeywordTypeNode) N(EmptyStatement, EmptyStatement) N(DebuggerStatement, DebuggerStatement) \
  N(NotEmittedStatement, NotEmittedStatement) N(NotEmittedTypeElement, NotEmittedTypeElement) \
  N(SemicolonClassElement, SemicolonClassElement) N(OmittedExpression, OmittedExpression) N(ThisType, ThisTypeNode) \
  N(JsxOpeningFragment, JsxOpeningFragment) N(JsxClosingFragment, JsxClosingFragment) N(JSDocAllType, JSDocAllType) \
  N(JSDocText, JSDocText)
template <class V> INLINE bool each_child_of(const V& v, Node* n) { return n && v(n); }
template <class V> INLINE bool each_child_of(const V& v, const Slice<Node*>& l) {
    for (auto n : l)
        if (v(n)) return true;
    return false;
}

template <class V> INLINE bool each_child_of(const V& v, NodeList* l) { return l && each_child_of(v, l->nodes); }
enum class Child : u8 { Node, List, Slice };

struct ChildFields {
    struct Entry {
        u16 at;
        Child kind;
    };
    u8 count = 0;
    Entry fields[9];
    template <class X, class C, class T> void add(const Field<C, T>& f) {
        alignas(X) static char room[sizeof(X)];
        auto x = reinterpret_cast<X*>(room);
        constexpr bool is_list = std::is_same_v<T, P<NodeList>> || std::is_same_v<T, P<ModifierList>>;
        static_assert(is_list || std::is_same_v<T, P<Node>> || std::is_same_v<T, Slice<Node*>>);
        auto at = reinterpret_cast<char*>(&(x->*f.p)) - reinterpret_cast<char*>(static_cast<Node*>(x));
        fields[count++] = {u16(at), is_list ? Child::List : std::is_same_v<T, P<Node>> ? Child::Node : Child::Slice};
    }
    template <class X, class C, class T> void add(const Value<C, T>&) {}
};

inline ChildFields child_fields[KindCount];

static const bool child_fields_are_known = [] {
#define N(K, T) std::apply([](const auto&... f) { (child_fields[Kind##K].add<T>(f), ...); }, T::fields());
    NODES(N)
#undef N
    return true;
}();
template <class V> INLINE bool each_child_in(const ChildFields& fields, Node* n, const V& v) {
    for (auto f = fields.fields, end = f + fields.count; f != end; ++f) {
        auto at = reinterpret_cast<char*>(n) + f->at;
        if (LIKELY(f->kind == Child::Node)) {
            if (each_child_of(v, reinterpret_cast<P<Node>*>(at)->get())) return true;
        } else if (f->kind == Child::List) {
            if (each_child_of(v, reinterpret_cast<P<NodeList>*>(at)->get())) return true;
        } else if (each_child_of(v, *reinterpret_cast<Slice<Node*>*>(at))) return true;
    }
    return false;
}

template <class V> inline bool each_child_of_node(Node* n, const V& v) {
    if (UNLIKELY(n->kind == KindJSDocParameterTag || n->kind == KindJSDocPropertyTag)) {
        auto x = static_cast<JSDocParameterOrPropertyTag*>(n);
        auto first = x->is_name_first ? x->name_ : x->type_expression,
             second = x->is_name_first ? x->type_expression : x->name_;
        return each_child_of(v, x->JSDocTagBase::tag_name) || each_child_of(v, first) || each_child_of(v, second)
            || each_child_of(v, x->comment);
    }
    return each_child_in(child_fields[n->kind], n, v);
}

template <class X, class V, class C, class T> INLINE void set_parent_of(X* x, const V& v, const Field<C, T>& f) {
    each_child_of(v, x->*f.p);
}

template <class X, class V, class C, class T> INLINE void set_parent_of(X*, const V&, const Value<C, T>&) {}
template <class X, class... A> Node* NodeFactory::make_as(Kind kind, A... fields) {
    X* x = create<X>();
    std::apply([&](const auto&... f) { ((x->*f.p = fields), ...); }, X::fields());
    if (sets_parents) {
        auto set_parent = [x](Node* child) {
            child->parent = x;
            return false;
        };
        std::apply([&](const auto&... f) { (set_parent_of(x, set_parent, f), ...); }, X::fields());
    }
    return new_node(kind, x);
}

INLINE bool same(const Slice<Node*>& a, const Slice<Node*>& b) { return Core::same(a, b); }
INLINE bool same(const Slice<Str>& a, const Slice<Str>& b) { return Core::same(a, b); }
template <class A, class B> INLINE bool same(const A& a, const B& b) { return a == b; }
template <class X, class... A> Node* NodeFactory::update(X* x, A... fields) {
    bool unchanged = std::apply([&](const auto&... f) { return (same(x->*f.p, fields) && ...); }, X::fields());
    return unchanged ? x : update_node(make_as<X>(x->kind, fields...), x, hooks);
}

template <class X, class C, class T> T visited(X* x, NodeVisitor* v, const Field<C, T>& f) {
    T child = v->visit(x->*f.p);
    if (f.required && child == nullptr && x->*f.p != nullptr) panic("a visitor returned nothing for a required child");
    return child;
}

template <class X, class C, class T> T visited(X* x, NodeVisitor*, const Value<C, T>& f) { return x->*f.p; }
template <class X> Node* visit_children(X* x, NodeVisitor* v) {
    auto visit = [&](const auto&... f) { return std::tuple{visited(x, v, f)...}; };
    return std::apply([&](auto... fields) { return v->factory->update<X>(x, fields...); },
                      std::apply(visit, X::fields()));
}

template <class X> Node* clone_fields(X* x, NodeFactory* f) {
    return clone_node(std::apply([&](const auto&... m) { return f->make_as<X>(x->kind, x->*m.p...); }, X::fields()), x,
                      f->hooks);
}

}
