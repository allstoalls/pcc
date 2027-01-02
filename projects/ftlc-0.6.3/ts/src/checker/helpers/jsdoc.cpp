// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Checker {
Slice<Node*> get_all_jsdoc_tags(Node* node) {
    if (!(node->flags & NodeFlagsJSDoc)) {
        for (auto current = node; current; current = get_next_jsdoc_comment_location(current)) {
            auto jsdocs = current->jsdoc(nullptr);
            if (len(jsdocs) == 0) continue;
            if (auto last_jsdoc = jsdocs[len(jsdocs) - 1]->as_jsdoc(); last_jsdoc->tags) return last_jsdoc->tags->nodes;
        }
    }
    return nullptr;
}

}
