// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "plugin/plugin.h"

namespace Ftl::Plugins::Layout {
using Ftl::Plugin::Decl;
using Ftl::Plugin::Diags;
using Ftl::Plugin::Field;
using Ftl::Plugin::Files;
using Ftl::Plugin::Program;

constexpr u64 line = 64;  // a cache line

String bytes(u64 n) { return std::to_string(n) + (n == 1 ? " byte" : " bytes"); }

const Ftl::Plugin::Attr* field_attr(const Field& f, StringView name) {
    for (const Ftl::Plugin::Attr& a : f.attrs)
        if (a.ns == "layout" && a.name == name) return &a;
    return nullptr;
}
bool marked(const Decl& d) {
    for (const Ftl::Plugin::Attr& a : d.attrs)
        if (a.ns == "layout") return true;
    for (const Field& f : d.fields)
        for (const Ftl::Plugin::Attr& a : f.attrs)
            if (a.ns == "layout") return true;
    return false;
}
u64 end_of(const Field& f) {
    return f.offset + (f.bit_width ? (f.bit_offset + f.bit_width + 7u) / 8 : f.type->size);
}
u64 last_line(const Field& f) { return (std::max(end_of(f), f.offset + 1) - 1) / line; }

struct Gap {
    u64 at, size;
    const Field* after;  // null: before every field
};
// The holes between fields and at the end. The bytes before the first field are a base class or a virtual table
// pointer, not padding.
Vec<Gap> gaps(const Decl& d) {
    Vec<const Field*> fs;
    for (const Field& f : d.fields)
        if (f.type->size) fs.push_back(&f);
    std::ranges::stable_sort(fs, {}, [](const Field* f) { return f->offset; });
    Vec<Gap> g;
    if (fs.empty()) return g;
    u64 at = fs[0]->offset;
    const Field* last = nullptr;
    for (const Field* f : fs) {
        if (f->offset > at) g.push_back({at, f->offset - at, last});
        if (end_of(*f) >= at) at = end_of(*f), last = f;
    }
    if (d.type->size > at) g.push_back({at, d.type->size - at, last});
    return g;
}
u64 padding(const Decl& d) {
    u64 n = 0;
    for (const Gap& g : gaps(d)) n += g.size;
    return n;
}

// The size with the fields ordered by alignment, largest first: the least that any order takes. 0: the order is
// not the fields' to choose (bit-fields, unions, or an alignas larger than every field's).
u64 best_size(const Decl& d, String& order) {
    Vec<const Field*> fs;
    for (const Field& f : d.fields) {
        if (f.bit_width || f.in_union) return 0;
        fs.push_back(&f);
    }
    u64 align = d.type->align;
    if (fs.empty() || std::ranges::none_of(fs, [&](const Field* f) { return f->type->align == align; })) return 0;
    std::ranges::stable_sort(fs, [](const Field* a, const Field* b) { return a->type->align > b->type->align; });
    u64 at = d.fields[0].offset;
    for (const Field* f : fs) {
        u64 a = std::max<u64>(1, f->type->align);
        at = (at + a - 1) / a * a + f->type->size;
        order += (order.empty() ? "" : ", ") + String(f->name);
    }
    return (at + align - 1) / align * align;
}

void check_struct(const Decl& d, Diags& out) {
    u64 size = d.type->size;
    if (d.attr("layout", "tight")) {
        if (u64 lost = padding(d)) {
            out.error(d.pos, "'" + d.qualified + "' has " + bytes(lost) + " of padding in " + std::to_string(size));
            for (const Gap& g : gaps(d))
                if (g.after)
                    out.note(g.after->pos, bytes(g.size) + " of padding after '" + String(g.after->name) + "'");
            String order;
            u64 best = best_size(d, order);
            String in_order = "in the order " + order + " it ";
            if (best == size - lost) out.note(d.pos, in_order + "has none");
            else if (best && best < size)
                out.note(d.pos, in_order + "takes " + std::to_string(best) + " bytes, less padding");
            else if (best)
                out.note(d.pos, "every order of its fields has this padding (its size is a multiple of its "
                                "alignment, " + std::to_string(d.type->align) + "): add a field to fill it");
        }
    }
    if (const Ftl::Plugin::Attr* a = d.attr("layout", "fits")) {
        if (a->args.size() != 1 || a->args[0].kind != Ftl::Plugin::Value::Kind::Int || a->args[0].i <= 0) {
            out.error(a->pos, "[[layout::fits]] takes the most bytes the struct may take: [[layout::fits(64)]]");
        } else if (u64 most = static_cast<u64>(a->args[0].i); size > most) {
            out.error(d.pos, "'" + d.qualified + "' takes " + std::to_string(size) + " bytes, " +
                                 std::to_string(size - most) + " more than the " + std::to_string(most) + " it may");
            const Field* big = nullptr;
            for (const Field& f : d.fields)
                if (!big || f.type->size > big->type->size) big = &f;
            if (big) out.note(big->pos, "'" + String(big->name) + "' is its largest field, " + bytes(big->type->size));
            String order;
            if (u64 best = best_size(d, order); best && best <= most)
                out.note(d.pos, "in the order " + order + " it takes " + std::to_string(best) + " bytes");
        }
    }
    for (const Field& f : d.fields) {
        if (!field_attr(f, "alone")) continue;
        if (d.type->align < line) {
            out.error(f.pos, "'" + String(f.name) + "' may share a cache line with what lies next to the struct in "
                             "memory: write alignas(64) on '" + String(d.name) + "'");
            continue;
        }
        u64 first = f.offset / line, last = last_line(f);
        for (const Field& o : d.fields) {
            u64 b = o.offset / line, e = last_line(o);
            if (&o == &f || e < first || b > last) continue;
            out.error(f.pos, "'" + String(f.name) + "' shares cache line " + std::to_string(std::max(first, b)) +
                                 " with '" + String(o.name) + "': threads that write them slow each other down");
            const Field& later = o.offset > f.offset ? o : f;
            out.note(later.pos, "write alignas(64) on '" + String(later.name) + "' to start it on a line of its own");
            break;
        }
    }
}

// Each attribute where it means something: tight, fits and show on a struct, alone on one of its fields.
void check(const Program& p, Diags& out) {
    for (const Decl* d : p.decls) {
        if (!d->type || !marked(*d)) continue;
        if (!d->is(Decl::Kind::Class) || d->is_union) {
            for (const Ftl::Plugin::Attr& a : d->attrs)
                if (a.ns == "layout") out.error(a.pos, "[[layout::" + String(a.name) + "]] goes on a struct or class");
            continue;
        }
        bool misplaced = false;
        for (const Ftl::Plugin::Attr& a : d->attrs)
            if (a.ns == "layout" && a.name == "alone") {
                out.error(a.pos, "[[layout::alone]] goes on a field: the one to keep on a cache line of its own");
                misplaced = true;
            }
        for (const Field& f : d->fields)
            for (const Ftl::Plugin::Attr& a : f.attrs)
                if (a.ns == "layout" && a.name != "alone") {
                    out.error(a.pos, "[[layout::" + String(a.name) + "]] goes on a struct, not a field");
                    misplaced = true;
                }
        if (!misplaced) check_struct(*d, out);
    }
}

String xml(StringView s) {
    String o;
    for (char c : s)
        o += c == '<' ? "&lt;" : c == '>' ? "&gt;" : c == '&' ? "&amp;" : c == '\'' ? "&#39;" : String(1, c);
    return o;
}
String num(u64 v) { return std::to_string(v); }
String text(u64 x, u64 y, StringView cls, StringView anchor, StringView content) {
    return "<text x='" + num(x) + "' y='" + num(y) + "' text-anchor='" + String(anchor) + "' class='" + String(cls) +
           "'>" + xml(content) + "</text>";
}

// layout.svg: each marked struct as rows of 64 bytes (a cache line each), a box per field, its padding hatched.
void emit(const Program& p, Files& files) {
    static constexpr const char* colors[] = {"#7aa2f7", "#9ece6a", "#bb9af7", "#e0af68",
                                             "#7dcfff", "#f7768e", "#73daca", "#ff9e64"};
    constexpr u64 cell = 11, left = 46, row = 30, width = left + line * cell;
    String body;
    u64 y = 20;
    for (const Decl* d : p.decls) {
        if (!d->is(Decl::Kind::Class) || d->is_union || !d->type || !d->type->size || !marked(*d)) continue;
        u64 size = d->type->size, rows = (size + line - 1) / line;
        body += text(left, y, "t", "start", d->qualified) +
                text(width, y, "d", "end", bytes(size) + ", " + bytes(padding(*d)) + " of padding, aligned to " +
                                               num(d->type->align)) + "\n";
        y += 12;
        auto box = [&](u64 at, u64 n, StringView label, StringView fill, StringView title) {
            for (u64 b = at, e = at + n; b < e;) {  // a piece on each cache line
                u64 stop = std::min(e, (b / line + 1) * line);
                u64 w = (stop - b) * cell, x = left + b % line * cell, top = y + b / line * row;
                body += "<g><title>" + xml(title) + "</title><rect x='" + num(x) + "' y='" + num(top) + "' width='" +
                        num(w - 1) + "' height='24' rx='3' fill='" + String(fill) + "'/>";
                if (b == at && label.size() * 7 + 6 <= w) body += text(x + w / 2, top + 16, "l", "middle", label);
                body += "</g>\n";
                b = stop;
            }
        };
        for (u64 r = 0; r < rows; ++r) body += text(left - 6, y + r * row + 16, "d", "end", num(r * line)) + "\n";
        if (!d->fields.empty() && d->fields[0].offset)
            box(0, d->fields[0].offset, "base", "#565f89", "a base class or the virtual table pointer");
        for (const Gap& g : gaps(*d)) box(g.at, g.size, "", "url(#pad)", bytes(g.size) + " of padding");
        usize c = 0;
        for (const Field& f : d->fields)
            box(f.offset, std::max<u64>(1, end_of(f) - f.offset), f.name, colors[c++ % std::size(colors)],
                f.type->name + " " + String(f.name) + ": offset " + num(f.offset) + ", " + bytes(f.type->size));
        y += rows * row + 34;
    }
    if (body.empty()) return;
    files.write("layout.svg",
                "<svg xmlns='http://www.w3.org/2000/svg' width='" + num(width + 16) + "' height='" + num(y) + "'>\n"
                "<style>text{font:12px ui-monospace,monospace;fill:#c0caf5}.t{font-weight:700;font-size:14px}"
                ".d{fill:#7982a9}.l{fill:#10121a;font-weight:600}</style>\n"
                "<defs><pattern id='pad' width='6' height='6' patternUnits='userSpaceOnUse'"
                " patternTransform='rotate(45)'><rect width='6' height='6' fill='#1f2335'/>"
                "<rect width='2' height='6' fill='#565f89'/></pattern></defs>\n"
                "<rect width='100%' height='100%' fill='#10121a'/>\n" + body + "</svg>\n");
}

}

FTLC_PLUGIN({.name = "layout", .check = Ftl::Plugins::Layout::check, .emit = Ftl::Plugins::Layout::emit,
             .attributes = {"tight", "fits", "show", "alone"}});
