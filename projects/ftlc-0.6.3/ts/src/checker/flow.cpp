// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Checker {
struct ConditionNames {
    Checker* c;
    u64 roots = 0, all = 0;
    bool unknown = false;
    int followed = 0;
    Collections::Set<Node*> seen[5]{};
    bool first_time(Node* declaration, int level) { return ++followed <= 16 || seen[level].add_if_absent(declaration); }
    void any() { roots = all = ~u64(0); }
    void name(u64 bit, bool root) { roots |= root ? bit : 0, all |= bit; }
    void read(Node* n, int level) {
        switch (n->kind) {
            case KindThisKeyword: return name(name_bit(1), true);
            case KindIdentifier: {
                auto links = c->symbol_node_links.try_get(n);
                if (!links || !links->resolved_symbol) {
                    unknown = true;
                    return;
                }
                name(name_bit(n->as_identifier()->text.a->h), true);
                if (!c->is_constant_variable(links->resolved_symbol)) return;
                auto declaration =
                    links->resolved_symbol
                        ->value_declaration();
                while (is_binding_element(declaration)) declaration = declaration->parent->parent;
                if (level == 5) return any();
                if (is_variable_declaration(declaration) && declaration->initializer()
                    && first_time(declaration, level))
                    read(declaration->initializer(), level + 1);
                return;
            }
            case KindPropertyAccessExpression:
                if (!is_identifier(n->name())) return any();
                name(name_bit(n->name()->as_identifier()->text.a->h), false);
                return read(n->expression(), level);
            case KindParenthesizedExpression: case KindNonNullExpression: case KindSatisfiesExpression:
            case KindTypeOfExpression: return read(n->expression(), level);
            case KindPrefixUnaryExpression: return read(n->as_prefix_unary_expression()->operand, level);
            case KindCallExpression:
                all = ~u64(0);
                read(n->expression(), level);
                for (auto argument : n->arguments()) read(argument, level);
                return;
            case KindBinaryExpression:
                if (is_logical_or_coalescing_binary_expression(n)) return any();
                if (n->as_binary_expression()->operator_token->kind == KindInKeyword) all = ~u64(0);
                read(n->as_binary_expression()->left, level);
                return read(n->as_binary_expression()->right, level);
            case KindStringLiteral: case KindNoSubstitutionTemplateLiteral: case KindNumericLiteral:
            case KindTrueKeyword: case KindFalseKeyword: case KindNullKeyword: case KindArrowFunction:
            case KindFunctionExpression: case KindObjectLiteralExpression: case KindArrayLiteralExpression:
            case KindNewExpression: case KindAwaitExpression: case KindRegularExpressionLiteral: return;
            default: return any();
        }
    }
};

bool Checker::can_narrow(FlowState* f, FlowNode* condition) {
    auto all =
        __atomic_load_n(&condition->own, __ATOMIC_ACQUIRE);
    if (!all) {
        ConditionNames names{this};
        names.read(condition->node, 0);
        if (names.followed > 16)
            for (auto& seen : names.seen) seen.release();
        if (names.unknown) return true;
        condition->names = names.roots;
        all = names.all | name_bit(0);
        __atomic_store_n(&condition->own, all, __ATOMIC_RELEASE);
    }
    return (condition->names & f->root) && ((all & f->names) == f->names || f->names == ~u64(0))
        || f->declared_type == auto_type || f->declared_type == auto_array_type;
}

}
