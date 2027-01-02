// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Declarations {
enum ErrorContextKind : u8 {
    ErrorContextDeclaration,
    ErrorContextName,
    ErrorContextDefaultExport,
    ErrorContextExtendsClause
};

struct ErrorContext {
    Node* node{};
    ErrorContextKind kind{};
};

struct AccessError {
    Node* node{};
    Diagnostics::Message* message{};
    Node* name{};
};

struct ThisPropertyKey {
    Str name{};
    Node* node{};
    bool is_static{};
    bool is_private{};
    bool operator==(const ThisPropertyKey&) const = default;
    u64 hash() const { return mix_in(mix_in(mix_in(mix_in(u64(0), name), node), is_static), is_private); }
};

struct Expando {
    Str name, type;
    bool is_alias;
    bool is_reserved;
};

struct Findings {
    HashMap<Node*, Str> types = make_map<Node*, Str>();
    HashMap<Node*, Str> properties = make_map<Node*, Str>();
    HashMap<Node*, Str> values = make_map<Node*, Str>();
    HashMap<Node*, Slice<Str>> signatures = make_map<Node*, Slice<Str>>();
    HashMap<Node*, Slice<Expando>> expandos = make_map<Node*, Slice<Expando>>();
    Collections::Set<Node*> dropped;
};

}
