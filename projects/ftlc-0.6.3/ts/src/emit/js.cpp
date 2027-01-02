// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

namespace Emit {
static bool is_first(JavaScript& js, Node* n) {
    for (auto d : js.c->get_symbol_of_declaration(n)->declarations())
        if (d->parent == n->parent && d->pos() < n->pos() && !js.is_erased(d)) return false;
    return true;
}

static void assign_pattern(JavaScript& js, Node* name, Str prefix, Str key = "") {
    if (is_identifier(name)) return js.before(js.at(name), key + prefix), void();
    for (auto e : name->elements()) {
        if (!e->name()) continue;
        bool is_short = is_object_binding_pattern(name) && !e->as_binding_element()->property_name
            && !e->as_binding_element()->dot_dot_dot_token;
        assign_pattern(js, e->name(), prefix, is_short ? e->name()->text() + ": " : Str());
    }
}

}
