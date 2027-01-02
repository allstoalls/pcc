// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Checker {
Str NodeBuilder::text(Node* node, Node* enclosing_declaration) {
    auto file = get_source_file_of_node(enclosing_declaration);
    Printer::TypePrinter printer{.context = impl->e, .file = file, .verbatim = true, .line = "\n"};
    printer.print(node);
    return printer.out.string();
}

}
