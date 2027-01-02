// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Printer {
struct EmitContext {
    P<NodeFactory> factory{};
    HashMap<Node*, Node*> original_{};
    HashMap<Node*, NodeList*> display{};
    Collections::Set<Node*> verbatim{};
    void set_original(Node* node, Node* original, bool allow_overwrite = false);
    Node* original(Node* node) { return original_[node]; }
    Node* most_original(Node* node);
};

struct SymbolAccessibilityResult {
    SymbolAccessibility accessibility{};
    Slice<Node*> aliases_to_make_visible{};
    Str error_symbol_name{};
    Node* error_node{};
    Str error_module_name{};
};

}
