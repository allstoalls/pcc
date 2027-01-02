// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

namespace Emit {
struct Declarations : SourceEdits {
    Checker::Checker* c;
    ::Declarations::DeclarationChecker& checker;
    ::Declarations::Findings& found;
    Declarations(Checker::Checker* c, SourceFile* file, ::Declarations::DeclarationChecker& checker)
        : SourceEdits(file), c(c), checker(checker), found(*checker.findings) {}
    bool drops_exports = false;
    bool drops_comments = false;
    void type_parameters(Ast::Node* n, int at) {
        auto all = type_parameters(n);
        if (len(all) && !is_written(n->type_parameters()[0])) after(at, all);
    }
#include "emit/members/declarations.cpp"
};

}
