// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "support/hash.h"

namespace Ftl {

namespace {

struct ResolvedEdit {
    String file;
    String text;
    String expect;
    u32 line = 0, col = 0, len = 0;
    bool whole_line = false;
    bool operator==(const ResolvedEdit&) const = default;
};
struct Fix {
    Vec<ResolvedEdit> edits;
    String what;
};
struct FixState {
    Vec<String> inputs;
    Vec<Fix> fixes;
    StringSet fix_keys;
    Vec<Pair<String, String>> files;
    Vec<String> boms;
    Fix pending;
    FixMode mode = FixMode::Off;
    bool done = false;
    bool pending_ok = false;
    String cwd;
};
FixState& fix_state() {
    static FixState f;
    return f;
}

const String* file_text(const String& path) {
    FixState& f = fix_state();
    for (auto& [p, t] : f.files)
        if (p == path) return &t;
    String t;
    if (!read_regular_file(path, t)) return nullptr;
    if (t.starts_with("\xEF\xBB\xBF")) t.erase(0, 3), f.boms.push_back(path);
    f.files.push_back({path, std::move(t)});
    return &f.files.back().second;
}

Vec<StringView> split_lines(StringView t, bool keep_cr = false) {
    Vec<StringView> r;
    usize b = 0;
    while (b < t.size()) {
        usize e = t.find('\n', b);
        if (e == StringView::npos) e = t.size();
        StringView ln = t.substr(b, e - b);
        if (!keep_cr && !ln.empty() && ln.back() == '\r') ln.remove_suffix(1);
        r.push_back(ln);
        b = e + 1;
    }
    return r;
}

u32 include_line(StringView text) {
    Vec<StringView> lines = split_lines(text);
    int depth = 0;
    u32 last_angle = 0, first_quoted = 0;
    bool any_directive = false;
    u32 first_code = 0;
    bool in_comment = false, continued = false;
    u32 comment_from = 0;
    auto opens_comment = [](StringView s) {
        for (usize a = 0; (a = s.find('/', a)) != StringView::npos && a + 1 < s.size(); ++a) {
            if (s[a + 1] == '/') return false;
            if (s[a + 1] != '*') continue;
            if ((a = s.find("*/", a + 2)) == StringView::npos) return true;
            ++a;
        }
        return false;
    };
    for (u32 i = 0; i < lines.size(); ++i) {
        StringView ln = lines[i];
        usize k = ln.find_first_not_of(" \t");
        StringView t = k == StringView::npos ? StringView() : ln.substr(k);
        if (in_comment) {
            if (t.find("*/") == StringView::npos) continue;
            in_comment = false;
            if (last_angle == comment_from) last_angle = i + 1;
            continue;
        }
        bool continues = exchange(continued, ln.ends_with('\\'));
        if (continues || t.empty() || t.starts_with("//") || (i == 0 && ln.starts_with("#!"))) continue;
        if ((in_comment = opens_comment(t))) comment_from = i + 1;
        if (t.starts_with("/*")) continue;
        if (!first_code) first_code = i + 1;
        if (t[0] != '#') break;
        StringView d = t.substr(1);
        d.remove_prefix(min(d.size(), d.find_first_not_of(" \t")));
        any_directive = true;
        if (d.starts_with("if")) ++depth;
        else if (d.starts_with("endif")) --depth;
        else if (depth == 0 && d.starts_with("include")) {
            usize q = d.find_first_of("<\"");
            if (q == StringView::npos) continue;
            if (d[q] == '<') last_angle = i + 1;
            else if (!first_quoted) first_quoted = i + 1;
        }
    }
    if (last_angle) return last_angle + 1;
    if (first_quoted) return first_quoted;
    if (!any_directive && first_code) return first_code;
    return 0;
}

String quote_short(StringView s) {
    String r = "'";
    r += s.size() > 40 ? String(s.substr(0, 37)) + "..." : String(s);
    return r + "'";
}

String describe(const Vec<ResolvedEdit>& edits, const Vec<StringView>& olds) {
    String w;
    for (usize i = 0; i < edits.size(); ++i) {
        const ResolvedEdit& e = edits[i];
        if (!w.empty()) w += "; ";
        String t = e.text;
        if (!t.empty() && t.back() == '\n') t.pop_back();
        if (e.whole_line) w += "add " + quote_short(t);
        else if (e.len == 0) w += "insert " + quote_short(t);
        else if (t.empty()) w += "remove " + quote_short(olds[i]);
        else w += "replace " + quote_short(olds[i]) + " with " + quote_short(t);
    }
    return w;
}

void preview(String& out, const Fix& fx, u32 width) {
    const Style& s = palette();
    for (usize i = 0; i < fx.edits.size(); ++i) {
        const ResolvedEdit& e = fx.edits[i];
        if (e.whole_line) {
            const String* t = file_text(e.file);
            Vec<StringView> lines = t ? split_lines(*t) : Vec<StringView>();
            String add = e.text;
            if (!add.empty() && add.back() == '\n') add.pop_back();
            if (e.line >= 2 && e.line - 2 < lines.size())
                code_row(out, width, std::to_string(e.line - 1), lines[e.line - 2]);
            gutter(out, width, std::to_string(e.line), "+", s.green);
            out += s.green;
            out += add;
            out += s.reset;
            out += '\n';
            if (e.line == 1 && !lines.empty()) code_row(out, width, "", lines[0]);
            continue;
        }
        if (i > 0 && !fx.edits[i - 1].whole_line && fx.edits[i - 1].file == e.file && fx.edits[i - 1].line == e.line)
            continue;
        String ln(e.expect);
        Vec<Pair<u32, u32>> marks;
        Vec<char> kinds;
        usize j_end = i;
        while (j_end < fx.edits.size() && !fx.edits[j_end].whole_line && fx.edits[j_end].file == e.file
               && fx.edits[j_end].line == e.line)
            ++j_end;
        i32 shift = 0;
        for (usize j = i; j < j_end; ++j) {
            const ResolvedEdit& x = fx.edits[j];
            usize at = usize(i32(x.col - 1) + shift);
            ln.replace(at, x.len, x.text);
            marks.push_back({static_cast<u32>(at), u32(x.text.size())});
            kinds.push_back(x.len ? '~' : '+');
            shift += i32(x.text.size()) - i32(x.len);
        }
        StringView v = trim_right(ln);
        code_row(out, width, std::to_string(e.line), v);
        String under;
        u32 colpos = 0;
        for (usize m = 0; m < marks.size(); ++m) {
            u32 dc = display_col(ln, marks[m].first), dl = display_col(ln, marks[m].first + marks[m].second) - dc;
            if (dc < colpos) continue;
            under.append(dc - colpos, ' ');
            under.append(dl ? dl : 1, kinds[m]);
            colpos = dc + (dl ? dl : 1);
        }
        if (!under.empty()) {
            gutter(out, width, "");
            out += s.green;
            out += under;
            out += s.reset;
            out += '\n';
        }
    }
}

const Vec<SrcLoc>* macro_starts = nullptr;

Pair<const SrcLoc*, const SrcLoc*> macro_starts_on(u32 line) {
    static thread_local struct { const Vec<SrcLoc>* of = nullptr; usize n = 0; SrcLoc first, last; Vec<SrcLoc> v; } c;
    const Vec<SrcLoc>* m = macro_starts;
    if (!m || m->empty()) return {nullptr, nullptr};
    auto less = [](const SrcLoc& a, const SrcLoc& b) { return a.line < b.line || (a.line == b.line && a.col < b.col); };
    auto same = [](SrcLoc a, SrcLoc b) { return a.line == b.line && a.col == b.col; };
    if (c.of != m || c.n != m->size() || !same(c.first, m->front()) || !same(c.last, m->back())) {
        c.of = m, c.n = m->size(), c.first = m->front(), c.last = m->back(), c.v = *m;
        sort(c.v, less);
    }
    const SrcLoc *first = c.v.data(), *end = first + c.v.size();
    const SrcLoc *b = std::lower_bound(first, end, SrcLoc{line, 0}, less), *e = b;
    while (e != end && e->line == line) ++e;
    return {b, e};
}
bool macro_start_at(SrcLoc loc) {
    auto [b, e] = macro_starts_on(loc.line);
    return std::any_of(b, e, [&](const SrcLoc& m) { return m.col == loc.col; });
}

bool in_macro_invocation(u32 line, StringView ln, usize c, u32 len) {
    auto [first, end] = macro_starts_on(line);
    for (const SrcLoc* m = first; m != end; ++m) {
        if (m->col == 0 || m->col > ln.size()) continue;
        usize b = m->col - 1, e = b;
        while (e < ln.size() && is_ident_char(ln[e])) ++e;
        usize p = e;
        while (p < ln.size() && (ln[p] == ' ' || ln[p] == '\t')) ++p;
        if (p < ln.size() && ln[p] == '(') {
            e = ln.size();
            for (int d = 0; p < ln.size(); ++p)
                if (ln[p] == '(') ++d;
                else if (ln[p] == ')' && --d == 0) {
                    e = p + 1;
                    break;
                }
        }
        if (c >= b ? c < e : c + len > b) return true;
    }
    return false;
}

bool resolve(Diagnostic& p, SrcLoc loc, Fix* fx, Vec<StringView>* olds) {
    for (const FixEdit& fe : p.fix) {
        ResolvedEdit r;
        if (fe.kind == FixEdit::Include) {
            if (!loc.line) return false;
            const char* file;
            u32 line;
            map_line(loc.line, &file, &line, false);
            if (!*file || *file == '<') return false;
            const String* t = file_text(file);
            if (!t) return false;
            u32 at = include_line(*t);
            if (!at) return false;
            r.file = file, r.line = at, r.col = 1, r.whole_line = true;
            r.text = "#include <" + fe.text + (t->contains("\r\n") ? ">\r\n" : ">\n");
            olds->push_back({});
            fx->edits.push_back(std::move(r));
            continue;
        }
        SrcLoc at = fe.at;
        u32 len = fe.len;
        if (fe.kind == FixEdit::Span) {
            if (!p.has_span || p.insert_after) return false;
            at = p.span_at, len = p.span_len;
        }
        StringView ln;
        if (!at.line || !at.col || !source_line(at.line, &ln)) return false;
        usize c = at.col - 1;
        if (c > ln.size()) return false;
        if (fe.kind == FixEdit::Span && !fe.text.empty() && std::ranges::all_of(fe.text, is_ident_char)
            && (c == ln.size() || !is_ident_char(ln[c])))
            return false;
        if (fe.kind == FixEdit::Token || (fe.kind == FixEdit::Span && len == 0)) len = token_len(ln, c);
        if (fe.kind == FixEdit::AfterToken) c += token_len(ln, c), len = 0;
        if (c + len > ln.size()) return false;
        if (in_macro_invocation(at.line, ln, c, len)) return false;
        const char* file;
        u32 line;
        map_line(at.line, &file, &line, false);
        if (!*file || *file == '<') return false;
        r.file = file, r.line = line, r.col = u32(c + 1), r.len = len, r.text = fe.text;
        r.expect = String(ln);
        olds->push_back(ln.substr(c, len));
        fx->edits.push_back(std::move(r));
    }
    for (usize i = 1; i < fx->edits.size(); ++i)
        for (usize j = i; j > 0; --j) {
            ResolvedEdit &a = fx->edits[j - 1], &b = fx->edits[j];
            if (a.file == b.file && (a.line > b.line || (a.line == b.line && a.col > b.col))) {
                swap(a, b);
                swap((*olds)[j - 1], (*olds)[j]);
            }
        }
    return !fx->edits.empty();
}

bool fixable_file(const String& path) {
    String c = real_path(path.c_str());
    if (c.empty()) return false;
    for (const String& in : fix_state().inputs)
        if (in == c) return true;
    String& cwd = fix_state().cwd;
    if (cwd.empty()) cwd = real_path(".");
    return !cwd.empty() && c.size() > cwd.size() && c.starts_with(cwd) && c[cwd.size()] == '/';
}

struct FileEdits {
    String path;
    Vec<Pair<const ResolvedEdit*, usize>> edits;
};

String apply_edits(StringView text, const Vec<Pair<const ResolvedEdit*, usize>>& edits) {
    Vec<usize> starts{0};
    for (usize i = 0; i < text.size(); ++i)
        if (text[i] == '\n') starts.push_back(i + 1);
    Vec<Pair<usize, const ResolvedEdit*>> at;
    for (auto& [e, k] : edits)
        at.push_back({e->line - 1 < starts.size() ? starts[e->line - 1] + e->col - 1 : text.size(), e});
    stable_sort(at, [](auto& a, auto& b) {
        return a.first != b.first ? a.first < b.first : a.second->whole_line && !b.second->whole_line;
    });
    String out;
    usize pos = 0;
    for (auto& [off, e] : at) {
        out.append(text.substr(pos, off - pos));
        if (e->whole_line && off == text.size() && !text.empty() && text.back() != '\n') out += '\n';
        out += e->text;
        pos = off + e->len;
    }
    out.append(text.substr(pos));
    return out;
}

void unified_diff(String& out, const String& path, StringView a, StringView b) {
    Vec<StringView> x = split_lines(a, true), y = split_lines(b, true);
    struct Op {
        char k;
        StringView t;
        u32 oi, ni;
    };
    Vec<Op> ops;
    usize i = 0, j = 0;
    while (i < x.size() || j < y.size()) {
        if (i < x.size() && j < y.size() && x[i] == y[j]) {
            ops.push_back({' ', x[i], u32(i + 1), u32(j + 1)}), ++i, ++j;
        } else if (j < y.size()
                   && (i >= x.size() || (j + 1 < y.size() && x[i] == y[j + 1] && y.size() - j > x.size() - i))) {
            ops.push_back({'+', y[j], u32(i + 1), u32(j + 1)}), ++j;
        } else {
            if (i < x.size()) ops.push_back({'-', x[i], u32(i + 1), u32(j + 1)}), ++i;
            if (j < y.size()) ops.push_back({'+', y[j], u32(i), u32(j + 1)}), ++j;
        }
    }
    for (usize k = 0; k < ops.size();) {
        if (ops[k].k == ' ') {
            ++k;
            continue;
        }
        usize e = k;
        while (e < ops.size() && ops[e].k != ' ') ++e;
        std::stable_partition(
            ops.begin() + k, ops.begin() + e,
            [](const Op& o) { return o.k == '-'; }
        );
        k = e;
    }
    out += "--- a/" + path + "\n+++ b/" + path + "\n";
    for (usize k = 0; k < ops.size();) {
        if (ops[k].k == ' ') {
            ++k;
            continue;
        }
        usize from = k >= 3 ? k - 3 : 0, to = k;
        for (usize q = k; q < ops.size(); ++q) {
            if (ops[q].k != ' ') to = q;
            else if (q - to > 6) break;
        }
        usize end = min(ops.size(), to + 4);
        u32 os = 0, ns = 0, oc = 0, nc = 0;
        for (usize q = from; q < end; ++q) {
            if (ops[q].k != '+') {
                if (!oc++) os = ops[q].oi;
            }
            if (ops[q].k != '-') {
                if (!nc++) ns = ops[q].ni;
            }
        }
        if (!oc) os = ops[from].oi > 0 ? ops[from].oi - 1 : 0;
        if (!nc) ns = ops[from].ni > 0 ? ops[from].ni - 1 : 0;
        out += "@@ -" + std::to_string(os) + "," + std::to_string(oc) + " +" + std::to_string(ns) + ","
            + std::to_string(nc) + " @@\n";
        for (usize q = from; q < end; ++q) {
            out += ops[q].k;
            out += ops[q].t;
            out += '\n';
            if ((ops[q].k != '+' && ops[q].oi == x.size() && !a.ends_with('\n'))
                || (ops[q].k != '-' && ops[q].ni == y.size() && !b.ends_with('\n')))
                out += "\\ No newline at end of file\n";
        }
        k = end;
    }
}

bool write_atomically(const String& given, const String& data) {
    String path = real_path(given.c_str());
    struct stat st;
    if (path.empty() || stat(path.c_str(), &st) != 0 || !S_ISREG(st.st_mode) || !(st.st_mode & 0222)) return false;
    String tmp = path + ".ftlc-fix." + std::to_string(getpid()) + ".tmp";
    int fd = open(tmp.c_str(), O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW, 0600);
    if (fd < 0) return false;
    bool ok = write_all(fd, data) == 0 && fchmod(fd, st.st_mode & 07777) == 0 && fsync(fd) == 0;
    ok = close(fd) == 0 && ok;
    if (ok && rename(tmp.c_str(), path.c_str()) == 0) return true;
    unlink(tmp.c_str());
    return false;
}

bool fix_prepare(Diagnostic& p, SrcLoc loc, bool usable) {
    FixState& f = fix_state();
    f.pending_ok = false;
    if (!usable) return false;
    f.pending = Fix();
    Vec<StringView> olds;
    if (!resolve(p, loc, &f.pending, &olds)) return false;
    f.pending.what = describe(f.pending.edits, olds);
    f.pending_ok = true;
    return !p.fix_suggest_only && f.mode == FixMode::Off;
}

void fix_commit(String& out, Diagnostic& p, u32 width) {
    FixState& f = fix_state();
    if (!f.pending_ok) return;
    f.pending_ok = false;
    if (!p.help.empty() && !p.fix_no_preview) preview(out, f.pending, width);
    if (p.fix_suggest_only) return;
    Hasher h;
    for (const ResolvedEdit& e : f.pending.edits)
        h.field(e.file).field(e.text).field(e.expect).add_u64(u64{e.line} << 32 | e.col)
            .add_u64(u64{e.len} << 1 | e.whole_line);
    if (!f.fix_keys.insert(h.finish().hex()).second) return;
    f.fixes.push_back(f.mode == FixMode::Off ? Fix() : std::move(f.pending));
}

bool fix_pending_ok() { return fix_state().pending_ok; }

void fix_hint(String& out) {
    FixState& f = fix_state();
    if (f.mode != FixMode::Off || f.fixes.empty()) return;
    const Style& s = palette();
    out += String(s.dim) + "; " + s.reset + s.bold + "ftlc --fix" + s.reset + s.dim + " fixes "
        + std::to_string(f.fixes.size()) + s.reset;
}

}

void diag_fix_set_macro_starts(const Vec<SrcLoc>* starts) { macro_starts = starts; }
void diag_fix_replace(SrcLoc at, u32 len, const char* text) {
    diag_state().pend.d.fix.push_back({FixEdit::At, at, len, text});
}
void diag_fix_replace_span(const char* text) { diag_state().pend.d.fix.push_back({FixEdit::Span, SrcLoc{}, 0, text}); }
void diag_fix_insert_after(SrcLoc token_loc, const char* text) {
    diag_state().pend.d.fix.push_back({FixEdit::AfterToken, token_loc, 0, text});
}
void diag_fix_remove(SrcLoc at, u32 len) { diag_state().pend.d.fix.push_back({FixEdit::At, at, len, ""}); }
void diag_fix_include(const char* header) {
    diag_state().pend.d.fix.push_back({FixEdit::Include, SrcLoc{}, 0, header});
}
void diag_fix_suggest_only() { diag_state().pend.d.fix_suggest_only = true; }
void diag_fix_no_preview() { diag_state().pend.d.fix_no_preview = true; }
bool diag_source_at(SrcLoc at, StringView text) {
    StringView ln;
    return at.line && at.col && source_line(at.line, &ln)
        && ln.substr(min<usize>(at.col - 1, ln.size()), text.size()) == text;
}

void diag_fix_set_mode(FixMode mode, const Vec<const char*>& inputs) {
    FixState& f = fix_state();
    f.mode = mode;
    for (const char* in : inputs) {
        String c = real_path(in);
        if (!c.empty()) f.inputs.push_back(c);
    }
}
FixMode diag_fix_mode() { return fix_state().mode; }

void diag_fix_finish() {
    FixState& f = fix_state();
    if (f.mode == FixMode::Off || f.done) return;
    f.done = true;
    const Style& s = palette();
    Vec<FileEdits> files;
    Vec<u8> ok(f.fixes.size(), 0);
    String msgs;
    const char* const same_line = "the same line is added by an earlier fix";
    Vec<Pair<String, Vec<StringView>>> split;
    const Vec<StringView> none;
    auto lines_of = [&](const String& path, const String* t) -> const Vec<StringView>& {
        for (auto& [p, l] : split)
            if (p == path) return l.empty() || l[0].data() == t->data() ? l : (l = split_lines(*t));
        return split.emplace_back(path, split_lines(*t)).second;
    };
    auto refuse = [&](const Fix& fx, const char* why) {
        const ResolvedEdit& e = fx.edits[0];
        msgs += String(s.yellow) + "not fixed:" + s.reset + " " + e.file + ":" + std::to_string(e.line) + ": "
            + fx.what + " (" + why + ")\n";
    };
    for (usize k = 0; k < f.fixes.size(); ++k) {
        const Fix& fx = f.fixes[k];
        const char* why = nullptr;
        for (const ResolvedEdit& e : fx.edits) {
            if (!fixable_file(e.file)) {
                why = "not one of the sources being compiled";
                break;
            }
            const String* t = file_text(e.file);
            const Vec<StringView>& lines = t ? lines_of(e.file, t) : none;
            if (!t || e.line == 0 || e.line > lines.size() + (e.whole_line ? 1 : 0)) {
                why = "the file changed";
                break;
            }
            if (!e.expect.empty() && lines[e.line - 1] != StringView(e.expect)) {
                why = "the line differs from the preprocessed text";
                break;
            }
            for (const FileEdits& fe : files) {
                if (fe.path != e.file) continue;
                for (auto& [o, ok_k] : fe.edits) {
                    if (o->line != e.line) continue;
                    if (o->whole_line != e.whole_line) continue;
                    if (e.whole_line ? o->text == e.text
                                     : (e.col < o->col + max(o->len, 1u) && o->col < e.col + max(e.len, 1u)))
                        why = e.whole_line ? same_line : "overlaps an earlier fix";
                }
            }
            if (why) break;
        }
        if (why) {
            if (why != same_line) refuse(fx, why);
            continue;
        }
        ok[k] = 1;
        for (const ResolvedEdit& e : fx.edits) {
            FileEdits* fe = nullptr;
            for (FileEdits& x : files)
                if (x.path == e.file) fe = &x;
            if (!fe) files.push_back({e.file, {}}), fe = &files.back();
            fe->edits.push_back({&e, k});
        }
    }
    String diff;
    usize applied = 0, nfiles = 0;
    for (FileEdits& fe : files) {
        const String* t = file_text(fe.path);
        String now = apply_edits(*t, fe.edits);
        bool written = true;
        if (f.mode == FixMode::DryRun) unified_diff(diff, fe.path, *t, now);
        else written = write_atomically(fe.path, contains(f.boms, fe.path) ? "\xEF\xBB\xBF" + now : now);
        if (!written) {
            msgs += String(s.red) + "error:" + s.reset + " cannot write '" + fe.path
                + "' (read-only?): its fixes were not applied\n";
            for (auto& [e, k] : fe.edits) ok[k] = 0;
            continue;
        }
        ++nfiles;
    }
    Vec<usize> order(f.fixes.size());
    std::iota(order.begin(), order.end(), usize{0});
    UnorderedMap<StringView, usize> file_rank;
    for (usize k : order) file_rank.try_emplace(f.fixes[k].edits[0].file, k);
    stable_sort(order, [&](usize a, usize b) {
        const ResolvedEdit &x = f.fixes[a].edits[0], &y = f.fixes[b].edits[0];
        usize rx = file_rank.at(x.file), ry = file_rank.at(y.file);
        return rx != ry ? rx < ry : x.line < y.line;
    });
    for (usize k : order) {
        if (!ok[k]) continue;
        ++applied;
        if (f.mode == FixMode::DryRun) continue;
        const ResolvedEdit& e = f.fixes[k].edits[0];
        msgs += String(s.green) + "fixed:" + s.reset + " " + e.file + ":" + std::to_string(e.line) + ": "
            + f.fixes[k].what + "\n";
    }
    String sum = applied ? std::to_string(applied) + (applied == 1 ? " fix" : " fixes")
            + (f.mode == FixMode::DryRun ? " to apply in " : " applied in ") + std::to_string(nfiles)
            + (nfiles == 1 ? " file" : " files")
                         : String("no fixes to apply");
    msgs +=
        String(s.bold) + "ftlc --fix" + (f.mode == FixMode::DryRun ? "-dry-run" : "") + ": " + s.reset + sum + "\n";
    std::fflush(stderr);
    if (!diff.empty()) {
        std::fwrite(diff.data(), 1, diff.size(), stdout);
        std::fflush(stdout);
    }
    if (diag_state().format == DiagFormat::Json) {
        String o = "{\"kind\":\"fix_summary\",\"text\":";
        json_str(o, msgs);
        put_stderr(o + "}\n");
        return;
    }
    put_stderr("\n");
    put_stderr(msgs);
}

}
