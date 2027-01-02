// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

namespace Checker {
static bool claim(Node* node) {
    auto old = __atomic_fetch_or(reinterpret_cast<u32*>(&node->flags), u32(NodeFlagsClaimed), __ATOMIC_RELAXED);
    return !(old & NodeFlagsClaimed);
}

static bool is_claimed(Node* node) {
    return __atomic_load_n(reinterpret_cast<u32*>(&node->flags), __ATOMIC_RELAXED) & u32(NodeFlagsClaimed);
}

static bool is_listed(Node* node) {
    switch (node->parent->kind) {
        case KindSourceFile: case KindModuleBlock: case KindBlock: case KindCaseClause:
        case KindDefaultClause: return true;
        case KindClassDeclaration: case KindClassExpression: return is_class_element(node);
        default: return false;
    }
}

}
