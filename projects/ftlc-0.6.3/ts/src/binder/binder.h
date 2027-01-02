// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Binder {
struct ExpandoAssignmentInfo {
    Node* node{};
    Node* container{};
    Node* block_scope_container{};
};

struct LongFlowList {
    P<FlowList> first{}, last{};
    Collections::Set<FlowNode*> flows{};
};

struct ActiveLabel {
    ActiveLabel* next{};
    FlowNode* break_target{};
    FlowNode* continue_target{};
    Str name{};
    bool referenced{};
};

void bind_now(SourceFile* file);
bool contains_narrowable_reference(Node* expr);
bool is_narrowable_reference(Node* node);
bool has_narrowable_argument(Node* expr);
bool is_narrowing_binary_expression(BinaryExpression* expr);
bool is_narrowable_operand(Node* expr);
bool is_narrowing_type_of_operands(Node* expr1, Node* expr2);
bool is_assignment_declaration(Node* decl);
bool is_effective_module_declaration(Node* node);
Symbol* get_local_symbol_for_export_default(Symbol* symbol);
bool is_export_default_symbol(Symbol* symbol);
bool get_is_deferred_context(Node* location, Node* last_location);
bool is_type_parameter_symbol_declared_in_container(Symbol* symbol, Node* container);
bool is_self_reference_location(Node* node, Node* last_location);

}
