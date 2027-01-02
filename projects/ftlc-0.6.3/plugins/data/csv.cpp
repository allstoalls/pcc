// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "plugin/load.h"
#include "plugin/plugin.h"

namespace Ftl::Plugins::Csv {
using Ftl::Plugin::DK;
using Ftl::Plugin::DNode;
using Ftl::Plugin::Doc;
using Ftl::Plugin::at_call;
using Ftl::Plugin::bind_field;
using Ftl::Plugin::field_name;
using Ftl::Plugin::FileIn;
using Ftl::Plugin::InferOut;
using Ftl::Plugin::parse_number;
using Ftl::Plugin::Target;
using Ftl::Plugin::TargetType;
using Ftl::Plugin::trim;
using Ftl::Plugin::utf8_invalid;

void parse(const FileIn& in, Doc& d) {
    Vec<DNode>& nodes = d.nodes;
    Vec<u32>& kids = d.kids;
    StringView b = in.bytes;
    usize i = b.starts_with("\xEF\xBB\xBF") ? 3 : 0;
    bool failed = false;
    const u8* ub = reinterpret_cast<const u8*>(b.data());
    Vec<u32> rows;
    d.label_word = "column";
    d.raw_noun = "a CSV cell";
    auto error = [&](u32 off, const char* msg) {
        failed = true;
        in.error(off, msg);
        d.err_row = static_cast<u32>(rows.size() - 1);
        d.err_cell = static_cast<u32>(kids.size() - rows.back());
    };
    nodes.reserve(b.size() / 6 + 16);
    kids.reserve(b.size() / 6 + 16);
    while (i < b.size()) {
        if (b[i] == '\n') {
            ++i;
            continue;
        }
        if (b[i] == '\r' && i + 1 < b.size() && b[i + 1] == '\n') {
            i += 2;
            continue;
        }
        rows.push_back(static_cast<u32>(kids.size()));
        for (;;) {
            DNode c;
            c.k = DK::Raw;
            c.pos = static_cast<u32>(i);
            if (i < b.size() && b[i] == '"') {
                ++i;
                c.a = static_cast<u32>(d.text.size());
                for (;;) {
                    usize q = b.find('"', i);
                    if (q == StringView::npos) {
                        error(c.pos, "unterminated quoted cell");
                        goto done;
                    }
                    if (usize bad = utf8_invalid(ub + i, ub + q); bad < q - i) {
                        error(static_cast<u32>(i + bad), "invalid UTF-8");
                        goto done;
                    }
                    d.text.append(b.substr(i, q - i));
                    i = q + 1;
                    if (i < b.size() && b[i] == '"') {
                        d.text += '"';
                        ++i;
                        continue;
                    }
                    break;
                }
                if (i < b.size() && b[i] != ',' && b[i] != '\n'
                    && !(b[i] == '\r' && i + 1 < b.size() && b[i + 1] == '\n')) {
                    error(static_cast<u32>(i), "text after a closing quote");
                    goto done;
                }
                c.n = static_cast<u32>(d.text.size() - c.a);
            } else {
                usize s = i;
                while (i < b.size() && b[i] != ',' && b[i] != '\n' && b[i] != '"' && b[i] != '\r') ++i;
                if (i < b.size() && b[i] == '\r' && b.substr(i, 2) != "\r\n") {
                    error(static_cast<u32>(i), "a carriage return without a line feed (end lines with LF or CRLF)");
                    goto done;
                }
                if (i < b.size() && b[i] == '"') {
                    error(static_cast<u32>(i), "a quote inside an unquoted cell");
                    goto done;
                }
                if (usize bad = utf8_invalid(ub + s, ub + i); bad < i - s) {
                    error(static_cast<u32>(s + bad), "invalid UTF-8");
                    goto done;
                }
                c.a = static_cast<u32>(s);
                c.n = static_cast<u32>(i - s);
                c.in_file = DNode::text_in_file;
            }
            c.len = static_cast<u32>(i) - c.pos;
            kids.push_back(static_cast<u32>(nodes.size()));
            nodes.push_back(c);
            if (i < b.size() && b[i] == ',') {
                ++i;
                continue;
            }
            if (i < b.size() && b[i] == '\r') ++i;
            if (i < b.size() && b[i] == '\n') ++i;
            break;
        }
    }
done:
    if (failed && kids.size() == rows.back()) rows.pop_back();
    rows.push_back(static_cast<u32>(kids.size()));
    u32 first_row = static_cast<u32>(nodes.size());
    for (usize r = 0; r + 1 < rows.size(); ++r) {
        DNode rn;
        rn.k = DK::Arr;
        rn.a = rows[r];
        rn.n = rows[r + 1] - rows[r];
        rn.pos = nodes[kids[rows[r]]].pos;
        nodes.push_back(rn);
    }
    DNode root;
    root.k = DK::Arr;
    root.a = static_cast<u32>(kids.size());
    root.n = static_cast<u32>(rows.size() - 1);
    for (u32 r = 0; r < root.n; ++r) kids.push_back(first_row + r);
    d.root = static_cast<u32>(nodes.size());
    nodes.push_back(root);
    d.err_deferred = failed && d.err_row > 0;
}

usize row_count(const Doc& d) { return d.nodes[d.root].n; }
const DNode& row(const Doc& d, usize r) { return d.kid(d.nodes[d.root], static_cast<u32>(r)); }
u32 cell_id(const Doc& d, usize r, usize k) { return d.kids[row(d, r).a + k]; }
const DNode& cell(const Doc& d, usize r, usize k) { return d.nodes[cell_id(d, r, k)]; }

void defer_path(Doc& d, usize first, bool header, const Vec<StringView>* fields, const Vec<u32>* col_field) {
    if (!d.err_deferred || d.err_row < first || row_count(d) == 0) return;
    d.err_index = static_cast<i64>(d.err_row - first);
    if (!header || d.err_cell >= row(d, 0).n) return;
    String name;
    if (fields && col_field && d.err_cell < col_field->size() && (*col_field)[d.err_cell] != ~0u)
        name = String((*fields)[(*col_field)[d.err_cell]]);
    else if (!fields) name = field_name(d.str(cell(d, 0, d.err_cell)));
    if (name.empty()) return;
    d.err_has_field = true;
    d.err_field = name;
    d.err_label = cell_id(d, 0, d.err_cell);
}

String row_length(usize n, usize want) {
    return "row has " + std::to_string(n) + " cells, expected " + std::to_string(want);
}

void shape(const FileIn& in, const Target& tg, Doc& d) {
    using K = TargetType::Kind;
    if (!tg.type.array_like())
        return in.error(
            at_call,
            "a CSV file loads into an array of rows (Row[], std::array<Row, N> or std::span<const Row>), not '"
                + tg.type.shown + "'"
        );
    const TargetType& rt = tg.elem;
    bool rec = rt.kind == K::Record;
    if (!rec && rt.kind != K::Array && rt.kind != K::StdArray)
        return in.error(at_call, "a CSV row loads into a struct or an array, not '" + rt.shown + "'");
    usize nrows = row_count(d), cols = 0, first = 0;
    bool header = false;
    Vec<u32> cf;
    if (nrows > 0) {
        usize c0 = row(d, 0).n;
        cols = c0;
        if (!rec) {
            for (usize k = 0; k < c0; ++k) cf.push_back(static_cast<u32>(k));
        } else {
            const Vec<StringView>& fs = rt.fields;
            Vec<u32> hf;
            usize named = 0;
            for (usize k = 0; k < c0; ++k) {
                usize fi = bind_field(fs, d.str(cell(d, 0, k)));
                bool ok = fi < fs.size();
                named += ok;
                hf.push_back(ok ? static_cast<u32>(fi) : ~0u);
            }
            if (!in.lax && named > 0 && named < c0) {
                usize k = 0;
                while (hf[k] != ~0u) ++k;
                String list;
                for (StringView f : fs)
                    if (!f.empty()) list += (list.empty() ? "" : ", ") + String(f);
                const DNode& cl = cell(d, 0, k);
                return in.error(cl.pos, "header cell '" + String(d.str(cl)) + "' names no field of '" + rt.shown
                                            + "' (its fields: " + list + ")", std::max<u32>(1, cl.len));
            }
            if (in.lax ? named > 0 : named == c0) {
                for (usize a = 0; a < hf.size(); ++a)
                    for (usize b = 0; b < a; ++b)
                        if (hf[a] != ~0u && hf[a] == hf[b]) {
                            const DNode& cl = cell(d, 0, a);
                            return in.error(
                                cl.pos,
                                "duplicate column '" + String(d.str(cl)) + "' (field '" + String(fs[hf[a]])
                                    + "' is already bound)",
                                std::max<u32>(1, cl.len)
                            );
                        }
                header = true;
                cf = hf;
                first = 1;
            } else {
                u32 fi = 0;
                for (usize k = 0; k < c0; ++k) {
                    while (fi < fs.size() && fs[fi].empty()) ++fi;
                    cf.push_back(fi < fs.size() ? fi++ : ~0u);
                }
            }
        }
    }
    defer_path(d, first, header, rec ? &rt.fields : nullptr, &cf);
    if (d.err_deferred) return;
    if (rec) {
        for (usize k = 0; k < cols; ++k) d.columns.push_back({cf[k], header ? cell_id(d, 0, k) : ~0u});
        d.missing = header ? "no column for field '{field}'" : "row has {n} cells, expected "
                + std::to_string(rt.fields.size());
    }
    u32 root = d.root;
    d.nodes[root].a += static_cast<u32>(first);
    d.nodes[root].n -= static_cast<u32>(first);
    u32 nd = d.nodes[root].n;
    auto check = [&](u32 node, u32 pos, String text, bool after) {
        d.nodes[node].mark |= DNode::checked;
        d.checks.push_back({node, pos, std::move(text), after});
    };
    if (tg.type.kind != K::Span && tg.type.count >= 0 && tg.type.count != static_cast<i64>(nd))
        check(
            root, 0, "expected " + std::to_string(tg.type.count) + " rows, got " + std::to_string(nd), false
        );
    usize ignored = 0;
    while (ignored < cf.size() && cf[ignored] != ~0u) ++ignored;
    u32 ra = d.nodes[root].a;
    for (u32 r = 0; r < nd; ++r) {
        u32 rid = d.kids[ra + r];
        DNode& rw = d.nodes[rid];
        usize n = rw.n;
        if (n != cols && !in.lax) {
            check(rid, n < cols ? rw.pos : d.nodes[d.kids[rw.a + cols]].pos, row_length(n, cols), false);
            continue;
        }
        if (rec) {
            rw.mark |= DNode::positional;
            if (!in.lax && ignored < n)
                check(rid, d.nodes[d.kids[rw.a + ignored]].pos, row_length(n, rt.fields.size()), true);
            continue;
        }
        auto cnt = static_cast<usize>(rt.count);
        if (cols != cnt && !in.lax) {
            check(rid, rw.pos, row_length(n, cnt), false);
        } else if (n > cnt) {
            rw.n = static_cast<u32>(cnt);
        } else if (n < cnt) {
            u32 a = static_cast<u32>(d.kids.size());
            for (usize k = 0; k < n; ++k) d.kids.push_back(d.kids[rw.a + k]);
            rw.a = a;
            rw.n = static_cast<u32>(cnt);
            DNode empty;
            empty.k = DK::Raw;
            empty.pos = rw.pos;
            empty.in_file = DNode::text_in_file;
            for (usize k = n; k < cnt; ++k) {
                d.kids.push_back(static_cast<u32>(d.nodes.size()));
                d.nodes.push_back(empty);
            }
        }
    }
}

void infer(const FileIn& in, Doc& d, InferOut& io) {
    using Base = InferOut::Base;
    if (!in.cxx) return in.error(at_call, "auto: a C __load of a CSV file (an array) needs a declared type");
    defer_path(d, 1, true, nullptr, nullptr);
    if (d.err_deferred) return;
    usize nrows = row_count(d);
    if (nrows == 0) return in.error(0, "cannot infer a type from an empty file; declare one");
    usize c0 = row(d, 0).n;
    for (usize k = 0; k < c0; ++k) {
        const DNode& h = cell(d, 0, k);
        StringView hn = d.str(h);
        String fn = field_name(hn);
        if (fn.empty()) return in.error(h.pos, "an auto CSV load needs a header naming every column");
        for (const InferOut::Field& f : io.fields)
            if (f.name == fn) return in.error(h.pos, "duplicate column '" + String(hn) + "'");
        bool all_int = true, all_num = true, all_bool = true, any = false, empty = false;
        bool uns = false, neg_any = false;
        for (usize r = 1; r < nrows; ++r) {
            const DNode& rw = row(d, r);
            usize n = rw.n;
            if (n != c0 && !in.lax) {
                const DNode& c = d.nodes[d.kids[rw.a + std::min(n, c0) - (n < c0 ? 1 : 0)]];
                return in.error(c.pos, row_length(n, c0));
            }
            if (k >= n || d.nodes[d.kids[rw.a + k]].n == 0) {
                empty = true;
                continue;
            }
            any = true;
            StringView v = trim(d.str(d.nodes[d.kids[rw.a + k]]));
            bool neg, is_f;
            u64 mag;
            int pr = parse_number(v, &neg, &mag, &is_f);
            StringView digits = v.substr(!v.empty() && (v[0] == '-' || v[0] == '+'));
            if (digits.size() > 1 && digits[0] == '0' && digits[1] >= '0' && digits[1] <= '9') pr = 0;
            if (pr != 1) all_int = all_num = false;
            else if (is_f) all_int = false;
            else if (!neg && mag > 0x7fffffffffffffffULL) uns = true;
            else neg_any |= neg && mag;
            bool b = v.size() == 4 || v.size() == 5;
            if (b) {
                String low(v);
                for (char& ch : low) ch = static_cast<char>(ch | 0x20);
                b = low == "true" || low == "false";
            }
            all_bool &= b;
        }
        if (any && all_int && uns && neg_any)
            return in.error(h.pos, "cannot infer a type; declare one (integers beyond both the i64 and the u64 range)");
        Base t = Base::String;
        if (any && all_int) t = uns ? Base::ULong : Base::Long;
        else if (any && all_num) t = Base::Double;
        else if (any && all_bool) t = Base::Bool;
        io.fields.push_back({fn, t, empty && t != Base::String});
    }
    io.kind = InferOut::Kind::Records;
    io.count = static_cast<i64>(nrows - 1);
}

}

FTLC_PLUGIN(
    {.name = "csv",
     .loaders = {".csv"},
     .load = Ftl::Plugins::Csv::parse,
     .infer = Ftl::Plugins::Csv::infer,
     .shape = Ftl::Plugins::Csv::shape}
);
