// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

Str indent(Ast::Node* n) {
    int from = at(n);
    while (from > 0 && src[from - 1] != '\n') from--;
    int to = from;
    while (to < src.n && (src[to] == ' ' || src[to] == '\t')) to++;
    return src.sub(from, to);
}

Str step(Ast::Node* n) {
    auto members = n->members();
    Str outer = indent(n), inner = len(members) ? indent(members[0]) : outer;
    return inner.n > outer.n && Strings::has_prefix(inner, outer) ? inner.from(outer.n) : Str("    ");
}

int leading(Ast::Node* n) {
    int from = n->pos(), to = at(n);
    if (!from) return to;
    auto between = src.sub(from, to);
    int line = Strings::index_byte(between, '\n'), comment = Strings::index(between, "/*");
    return line >= 0 && (comment < 0 || comment > line) ? from + line : from;
}

void remove_comments(Ast::Node* n, bool keeps_documentation) {
    auto remove_in = [&](int from, int to) {
        for (int i = from; i + 1 < to; ++i) {
            bool is_line = src[i + 1] == '/';
            if (src[i] != '/' || !is_line && src[i + 1] != '*') continue;
            int size = Strings::index(src.sub(i + 2, to), is_line ? Str("\n") : Str("*/"));
            int start = i, end = size < 0 ? to : i + 2 + size + (is_line ? 0 : 2);
            i = end - 1;
            char kind = start + 2 < to ? src[start + 2] : ' ';
            if (kind == '!' || is_line && kind == '/' || keeps_documentation && kind == '*') continue;
            while (start > from && (src[start - 1] == ' ' || src[start - 1] == '\t')) start--;
            bool has_line = start > from && src[start - 1] == '\n' && end < to && src[end] == '\n';
            bool is_break = !is_line && Strings::contains(src.sub(start, end), "\n");
            change(start - has_line, end, has_line || is_line ? Str() : is_break ? Str("\n") : Str(" "));
        }
    };
    if (keeps_documentation && Ast::is_block(n)) return;
    int at = n->pos();
    n->for_each_child([&](Ast::Node* child) {
        if (child->pos() < at || !is_written(child)) return false;
        remove_in(at, child->pos());
        remove_comments(child, keeps_documentation);
        at = child->end();
        return false;
    });
    if (n->kind != KindJsxText) remove_in(at, at == n->pos() ? this->at(n) : n->end());
}

bool is_named(Str name) {
    auto is_part = [&](int i) { return i >= 0 && i < src.n && Scanner::is_identifier_part(u8(src[i])); };
    for (int from = 0, found; (found = Strings::index(src.from(from), name)) >= 0; from += found + 1)
        if (!is_part(from + found - 1) && !is_part(from + found + name.n)) return true;
    return false;
}

Str unique(Str base, int from = 1) {
    auto& i = numbers.ref(base);
    for (i = max(i, from);; ++i)
        if (Str name = i ? base + "_" + Strconv::itoa(i) : base; !is_named(name) && names.add_if_absent(name))
            return name;
}

Str new_variable() {
    for (int i = letters++;; i = letters++) {
        char letter[] = {'_', char('a' + i % 26)};
        Str name = copy_str({letter, 2}) + (i < 26 ? Str() : Strconv::itoa(i / 26));
        if (!is_named(name) && names.add_if_absent(name)) return name;
    }
}

void remove_node(Ast::Node* n) {
    if (is_any<KindIfStatement, KindForStatement, KindForInStatement, KindForOfStatement, KindWhileStatement,
               KindDoStatement, KindLabeledStatement, KindWithStatement>(n->parent->kind))
        return replace(n, ";");
    return remove(leading(n), n->end());
}
