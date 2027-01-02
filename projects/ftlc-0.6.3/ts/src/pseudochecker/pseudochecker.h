// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace PseudoChecker {
struct PseudoType {
    PseudoTypeKind kind{};
    template <class T> T* as() { return static_cast<T*>(this); }
};

struct PseudoTypeDirect : PseudoType {
    Node* type_node{};
};

struct PseudoTypeInferred : PseudoType {
    Node* expression{};
    bool is_signature_return{};
    Slice<Node*> error_nodes{};
};

struct PseudoTypeNoResult : PseudoType {
    Node* declaration{};
};

struct PseudoTypeMaybeConstLocation : PseudoType {
    Node* node{};
    PseudoType* const_type{};
    PseudoType* regular_type{};
};

struct PseudoTypeUnion : PseudoType {
    Slice<PseudoType*> types{};
};

struct PseudoParameter {
    bool rest{};
    Node* name{};
    bool optional{};
    PseudoType* type{};
};

struct PseudoTypeSingleCallSignature : PseudoType {
    Node* signature{};
    Slice<PseudoParameter*> parameters{};
    Slice<TypeParameterDeclaration*> type_parameters{};
    PseudoType* return_type{};
};

struct PseudoTypeTuple : PseudoType {
    Slice<PseudoType*> elements{};
};

struct PseudoTypeLiteral : PseudoType {
    Node* node{};
};

struct PseudoObjectElement {
    PseudoObjectElementKind kind{};
    Node* name{};
    bool optional{};
    Node* signature{};
    template <class T> T* as() { return static_cast<T*>(this); }
};

struct PseudoObjectMethod : PseudoObjectElement {
    Slice<TypeParameterDeclaration*> type_parameters{};
    Slice<PseudoParameter*> parameters{};
    PseudoType* return_type{};
};

struct PseudoPropertyAssignment : PseudoObjectElement {
    bool readonly{};
    PseudoType* type{};
};

struct PseudoSetAccessor : PseudoObjectElement {
    PseudoParameter* parameter{};
};

struct PseudoGetAccessor : PseudoObjectElement {
    PseudoType* type{};
};

struct PseudoTypeObjectLiteral : PseudoType {
    Slice<PseudoObjectElement*> elements{};
};

inline PseudoType* new_pseudo_type(PseudoTypeKind kind) { return create(PseudoType{kind}); }
inline PseudoType* pseudo_type_undefined = new_pseudo_type(PseudoTypeKindUndefined);
inline PseudoType* pseudo_type_null = new_pseudo_type(PseudoTypeKindNull);
inline PseudoType* pseudo_type_string = new_pseudo_type(PseudoTypeKindString);
inline PseudoType* pseudo_type_number = new_pseudo_type(PseudoTypeKindNumber);
inline PseudoType* pseudo_type_big_int = new_pseudo_type(PseudoTypeKindBigInt);
inline PseudoType* pseudo_type_boolean = new_pseudo_type(PseudoTypeKindBoolean);
inline PseudoType* pseudo_type_false = new_pseudo_type(PseudoTypeKindFalse);
inline PseudoType* pseudo_type_true = new_pseudo_type(PseudoTypeKindTrue);

inline PseudoType* new_pseudo_type_direct(Node* type_node) {
    return create(PseudoTypeDirect{{PseudoTypeKindDirect}, type_node});
}

inline PseudoType* new_pseudo_type_inferred(Node* expr, bool is_signature_return, Slice<Node*> error_nodes = nullptr) {
    return create(PseudoTypeInferred{{PseudoTypeKindInferred}, expr, is_signature_return, error_nodes});
}

inline PseudoType* new_pseudo_type_no_result(Node* decl) {
    return create(PseudoTypeNoResult{{PseudoTypeKindNoResult}, decl});
}

inline PseudoType* new_pseudo_type_maybe_const_location(Node* loc, PseudoType* ct, PseudoType* reg) {
    return create(PseudoTypeMaybeConstLocation{{PseudoTypeKindMaybeConstLocation}, loc, ct, reg});
}

inline PseudoType* new_pseudo_type_union(Slice<PseudoType*> types) {
    return create(PseudoTypeUnion{{PseudoTypeKindUnion}, types});
}

inline PseudoType* new_pseudo_type_literal(PseudoTypeKind kind, Node* node) {
    return create(PseudoTypeLiteral{{kind}, node});
}

}
