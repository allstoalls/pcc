// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

namespace Emit {
struct Piece {
    Str text;
    int from = 0, to = -1;
    int order = 0;
    Piece(Str text) : text(text) {}
    Piece(const char* text) : text(Str(text, int(strlen(text)))) {}
    Piece(int from, int to, int order) : from(from), to(to), order(order) {}
};

using Pieces = Slice<Piece>;
struct Output {
    Str source;
    Slice<TextPos> lines;
    Strings::Builder text, mappings;
    int column = 0, mapped_column = 0, mapped_line = 0, mapped_source_column = 0;
    int copied_to = 0, copied_column = 0;
    bool is_mapped = false;
    void put(Str s);
    void copy(int from, int to);
    void map(int line, int source_column);
    void number(int n);
};

struct Edits {
    struct Edit {
        int from, to, order;
        bool closes;
        Pieces pieces;
    };
    Slice<Edit> edits;
    template <class... A> int change(int from, int to, A&&... pieces) {
        edits.push({from, to, len(edits), false, joined(pieces...)});
        return len(edits) - 1;
    }
    void remove(int from, int to) { change(from, to); }
    template <class... A> int before(int at, A&&... pieces) { return change(at, at, pieces...); }
    template <class... A> int after(int at, A&&... pieces) {
        int edit = change(at, at, pieces...);
        edits[edit].closes = true;
        return edit;
    }
    Piece range(int from, int to) { return Piece(from, to, len(edits)); }
    Piece take(int from, int to) {
        remove(from, to);
        return range(from, to);
    }
    template <class... A> static Pieces joined(const A&... parts) {
        Pieces all;
        (add(all, parts), ...);
        return all;
    }
    static void add(Pieces& to, const Pieces& more) { to.push_all(more); }
    static void add(Pieces& to, const Piece& more) { to.push(more); }
    void sort();
    void write(Output& out, const Piece& piece);
};

static bool has_modifier(Ast::Node* n, ModifierFlags flags) { return has_syntactic_modifier(n, flags); }
inline Str keyword_of(Ast::Node* list) {
    if (list->flags & (NodeFlagsConst | NodeFlagsUsing)) return "const ";
    return list->flags & NodeFlagsLet ? Str("let ") : Str("var ");
}

}
