// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Checker {
bool mark_as_synthetic(Node* node) {
    node->loc = new_text_range(-1, -1);
    node->for_each_child(mark_as_synthetic);
    return false;
}

}
