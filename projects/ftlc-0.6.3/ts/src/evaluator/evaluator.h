// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Evaluator {
struct Result {
    Any value{};
    bool is_syntactically_string{};
    bool resolved_other_files{};
    bool has_external_references{};
};

Result evaluate_template_expression(Node* expr, Node* location, Evaluator evaluate);
Str any_to_string(Any v);

}
