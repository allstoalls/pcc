// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

namespace Checker {
static Str lib_name(SourceFile* file) {
    Str name = file->file_name(), start = "bundled:///libs/lib.";
    return Strings::has_prefix(name, start) ? name.sub(start.n, name.n - 5) : Str("?");
}

template <class F> static void each_lib_statement(SourceFile* file, const F& f) {
    for (auto statement : file->statements->nodes)
        if (is_global_scope_augmentation(statement))
            for (auto inner : statement->body()->statements()) f(inner);
        else f(statement);
}

static bool changes_type_parameters(Node* added, Node* lib) {
    auto ours = added->type_parameters(), theirs = lib->type_parameters();
    if (len(ours) != len(theirs)) return true;
    for (auto [i, p] : enumerate(ours))
        if (p->name()->text() != theirs[i]->name()->text()
            || p->as_type_parameter_declaration()->constraint
                && !theirs[i]->as_type_parameter_declaration()->constraint)
            return true;
    return false;
}

}
