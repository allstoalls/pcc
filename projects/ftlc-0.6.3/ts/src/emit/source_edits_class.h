// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

namespace Emit {
static constexpr char digits[] = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";

void Output::number(int n) {
    u32 v = n < 0 ? u32(-n) << 1 | 1 : u32(n) << 1;
    do {
        mappings.write_byte(u8(digits[(v & 31) | (v > 31 ? 32 : 0)]));
        v >>= 5;
    } while (v);
}

void Output::map(int line, int source_column) {
    if (is_mapped) mappings.write_byte(',');
    is_mapped = true;
    number(column - mapped_column);
    number(0);
    number(line - mapped_line);
    number(source_column - mapped_source_column);
    mapped_column = column, mapped_line = line, mapped_source_column = source_column;
}

static int width(u8 c) { return c < 0x80 || c >= 0xC0 && c < 0xF0 ? 1 : c >= 0xF0 ? 2 : 0; }

void Output::put(Str s) {
    text.write_string(s);
    if (!len(lines)) return;
    for (int i = 0; i < s.n; ++i) {
        if (s[i] != '\n') {
            column += width(u8(s[i]));
            continue;
        }
        mappings.write_byte(';');
        column = mapped_column = 0;
        is_mapped = false;
    }
}

void Output::copy(int from, int to) {
    while (!text.len() && from < to && source[from] == '\n') from++;
    if (from >= to) return;
    if (!len(lines)) return text.write_string(source.sub(from, to));
    int line = int(std::upper_bound(lines.begin(), lines.end(), TextPos(from)) - lines.begin()) - 1;
    bool goes_on = from >= copied_to && lines[line] <= copied_to;
    int source_column = goes_on ? copied_column : 0;
    for (int i = goes_on ? copied_to : int(lines[line]); i < from; ++i) source_column += width(u8(source[i]));
    auto is_word = [](u8 c) { return isalnum(c) || c == '_' || c == '$' || c == '#' || c >= 0x80; };
    int copied = from;
    bool in_word = false;
    for (int i = from; i < to; ++i) {
        auto c = u8(source[i]);
        if (is_word(c) && !in_word || strchr("\"'`({[", c)) {
            put(source.sub(copied, i));
            copied = i;
            map(line, source_column);
        }
        in_word = is_word(c);
        source_column += width(c);
        if (c == '\n') line++, source_column = 0;
    }
    put(source.sub(copied, to));
    copied_to = to, copied_column = source_column;
}

void Edits::sort() {
    std::sort(edits.begin(), edits.end(), [](const Edit& a, const Edit& b) {
        if (a.from != b.from) return a.from < b.from;
        if (a.closes != b.closes) return a.closes;
        return a.closes ? a.order > b.order : a.order < b.order;
    });
}

void Edits::write(Output& out, const Piece& piece) {
    if (piece.to < 0) return out.put(piece.text);
    auto [_, from, to, order] = piece;
    if (from == to) return;
    int at = from, closed = -1, closed_order = 0;
    auto first =
        std::lower_bound(edits.begin(), edits.end(), from, [](const Edit& e, int from) { return e.from < from; });
    for (int i = int(first - edits.begin()); i < len(edits) && edits[i].from <= to; ++i) {
        auto& e = edits[i];
        if (e.from < at
            || (e.closes ? e.from == from && from < to || e.from == closed && e.order > closed_order
                         : e.from == to && from < to || e.to > to))
            continue;
        if (e.order < order && (e.closes ? e.from == to : e.from == from && (e.to == from || e.to == to))) continue;
        out.copy(at, e.from);
        at = max(at, e.to);
        if (e.to > e.from) closed = e.to, closed_order = e.order;
        auto pieces = e.pieces;
        for (auto p : pieces) {
            if (e.from <= p.from && p.to <= e.to && e.from < e.to)
                p.order = max(p.order, e.order + 1);
            write(out, p);
        }
    }
    out.copy(at, to);
}

Str quoted(Str s) { return "\"" + Printer::escape_string(s, '"') + "\""; }

static Str base64(Str s) {
    Strings::Builder b;
    for (int i = 0; i < s.n; i += 3) {
        u32 bits = 0;
        for (int j = 0; j < 3; ++j) bits = bits << 8 | (i + j < s.n ? u8(s[i + j]) : 0);
        for (int j = 0; j < 4; ++j) b.write_byte(i + j > s.n ? '=' : digits[bits >> (18 - 6 * j) & 63]);
    }
    return b.string();
}

Str source_map(Output& out, CompilerOptions* options, RootedFilePath file, Str source) {
    Str root = normalize_slashes(options->source_root);
    if (root != "") root = ",\"sourceRoot\":" + quoted(ensure_trailing_directory_separator(root));
    Strings::Builder b;
    b.write_string("{\"version\":3,\"file\":" + quoted(file.base_name()) + root + ",\"sources\":[" + quoted(source)
                   + "],");
    if (options->inline_sources == TSTrue) b.write_string("\"sourcesContent\":[" + quoted(out.source) + "],");
    b.write_string("\"names\":[],\"mappings\":" + quoted(out.mappings.string()) + "}");
    return b.string();
}

struct SourceEdits : Edits {
    SourceFile* file;
    Str src;
    SourceEdits(SourceFile* file) : file(file), src(file->text()) {}
    static bool is_written(Ast::Node* n) { return n && !(n->flags & NodeFlagsReparsed); }
    int next(int at) { return Scanner::skip_trivia(src, at); }
    int at(Ast::Node* n) { return n->kind == KindJsxText ? n->pos() : next(n->pos()); }
    int closing(Ast::NodeList* list) { return next(list->end()) + 1; }
    Str text(Ast::Node* n) { return src.sub(at(n), n->end()); }
    Piece part(Ast::Node* n) { return range(at(n), n->end()); }
    Collections::Set<Str> names;
    HashMap<Str, int> numbers = make_map<Str, int>();
    int letters = 0;
    void replace(Ast::Node* n, Piece with) { change(at(n), n->end(), with); }
#include "emit/members/edits.cpp"
};

}
