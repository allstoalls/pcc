// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <cstdarg>
#include <signal.h>
#include <unistd.h>

#if FTLC_CUDA
#include "cuda/cuda.h"
#endif
#include "support/common.h"
#include "support/parallel.h"
#include "support/diag_state.h"

#define DIAG_FORMAT_ARGS(msg) va_list ap; va_start(ap, fmt); String msg = vformat(fmt, ap); va_end(ap)
#define DIAG_ENTRIES(name, P, A)                                                                             \
    void name##_printf(FTL_DIAG_UNPAREN P const char* fmt, ...) {                                            \
        va_list ap;                                                                                          \
        va_start(ap, fmt);                                                                                   \
        Message m{fmt, &ap, {}};                                                                             \
        name##_text(FTL_DIAG_UNPAREN A m);                                                                   \
        va_end(ap);                                                                                          \
    }                                                                                                        \
    void name##_fmt(FTL_DIAG_UNPAREN P const char* fmt, InitList<FmtArg> args) {                             \
        name##_text(FTL_DIAG_UNPAREN A Message{fmt, nullptr, args});                                         \
    }                                                                                                        \
    void name(FTL_DIAG_UNPAREN P const char* fmt) { name##_printf(FTL_DIAG_UNPAREN A fmt); }

namespace Ftl {

namespace {

DiagState global_diag_state = [] {
    DiagState s;
    for (int i = 0; i < warn_count; ++i) s.enabled[i] = warn_groups[i] & WDefault;
    return s;
}();
DiagState& diag_state() { return global_diag_state; }

void enqueue_rendered(String text, int tag, SrcLoc loc);

struct Expansion {
    SrcLoc begin, end;
    const char* hook;
    const char* plugin;
    SrcLoc trigger{};
};
Vec<Expansion> expansions;

Diagnostic build(bool is_error, const char* flag, SrcLoc loc, String msg, int tag) {
    DiagState& d = diag_state();
    for (const Expansion& x : expansions)
        if (loc_le(x.begin, loc) && loc_le(loc, x.end) && !(loc.line == x.begin.line && loc.col == x.begin.col))
            diag_note_plugin_expansion(x.trigger.line ? x.trigger : x.begin, x.hook, x.plugin);
    Pending p = std::move(d.pend);
    d.pend = Pending{};
    Diagnostic& g = p.d;
    g.severity = is_error ? DiagSeverity::Error : DiagSeverity::Warning;
    g.flag = flag;
    g.warn = tag;
    g.message = std::move(msg);
    bool in_library = loc.line && d.src && !user_context();
    auto label_to_note = [&] {
        if (!g.label.empty()) {
            if (p.note.empty()) p.note.push_back(g.label);
            else p.note[0] = g.label + "; " + p.note[0];
        }
        g.label.clear();
    };
    auto strip_positions = [&] {
        g.has_span = false;
        label_to_note();
        for (DiagNote& n : g.notes) n.at = SrcLoc{};
        for (DiagSpan& sc : g.secondaries) sc.at = SrcLoc{};
    };
    if (in_library) {
        SrcLoc u{};
        loc = diag_ctx.user_loc && diag_ctx.user_loc(diag_ctx.self, &u) ? u : SrcLoc{};
        strip_positions();
    }
    if (!loc.line && d.src && diag_ctx.fallback_loc) {
        SrcLoc u{};
        if (diag_ctx.fallback_loc(diag_ctx.self, &u)) {
            loc = u;
            strip_positions();
        }
    }
    g.in_library = in_library;
    g.loc = loc;
    bool backtrace =
        diag_ctx.backtrace && loc.line && d.src && diag_ctx.backtrace(diag_ctx.self, in_library, g.message.c_str());
    if (backtrace) {
        Diagnostic& b = d.pend.d;
        if (b.has_span) g.has_span = true, g.insert_after = false, g.span_at = b.span_at, g.span_len = b.span_len;
        if (!b.label.empty()) g.label = b.label;
        if (!b.help.empty()) g.help = b.help, p.help_last = d.pend.help_last;
        for (String& n : d.pend.note) g.notes.push_back({DiagNote::Plain, SrcLoc{}, std::move(n), {}});
        for (DiagNote& n : b.notes) g.notes.push_back(std::move(n));
        for (auto [i, at] : b.entity_at) g.entity_at.push_back({u32(g.entities.size() + i), at});
        for (const DiagEntity& e : b.entities) g.entities.push_back(e);
        d.pend = Pending{};
    }
    if (loc.line && !in_library && is_error && d.src) macro_origin(g, loc);
    g.snippet = loc.line && (in_library || user_context());
    if (g.snippet) {
        SrcLoc at = g.has_span ? g.span_at : loc;
        Vec<DiagSpan> near;
        for (DiagSpan& sc : g.secondaries) {
            u32 dl = sc.at.line > at.line ? sc.at.line - at.line : at.line - sc.at.line;
            const char *f1, *f2;
            u32 l1, l2;
            map_line(sc.at.line, &f1, &l1, false);
            map_line(at.line, &f2, &l2, false);
            if (sc.at.line && dl <= 4 && f1 == f2) near.push_back(std::move(sc));
            else g.notes.push_back({DiagNote::Plain, sc.at, std::move(sc.label), {}, sc.len});
        }
        g.secondaries = std::move(near);
    } else {
        label_to_note();
        for (DiagSpan& sc : g.secondaries) g.notes.push_back({DiagNote::Plain, SrcLoc{}, std::move(sc.label), {}});
        g.secondaries.clear();
    }
    usize lead = p.note.size() + !p.diff_from.empty();
    if (lead) {
        g.notes.insert(g.notes.begin(), lead, DiagNote{});
        usize k = 0;
        for (String& n : p.note) g.notes[k++] = {DiagNote::Plain, SrcLoc{}, std::move(n), {}};
        if (!p.diff_from.empty())
            g.notes[k] = {DiagNote::TypeDiff, SrcLoc{}, std::move(p.diff_from), std::move(p.diff_to)};
    }
    g.help_at = p.help_last && g.notes.size() > lead ? g.notes.size() : 0;
    StringView inst = !backtrace && diag_ctx.instantiation && (g.snippet || in_library)
        ? diag_ctx.instantiation(diag_ctx.self)
        : StringView();
    if (!inst.empty())
        g.notes.push_back({DiagNote::Instantiation, SrcLoc{}, "in instantiation of '" + String(inst) + "'", {}});
    if (in_library && !backtrace)
        g.notes.push_back({DiagNote::InsideLibrary, SrcLoc{}, "in the standard library", {}});
    return std::move(g);
}

SrcLoc head_loc(const Diagnostic& g) {
    if (g.snippet && g.has_span && g.insert_after) {
        StringView ln;
        SrcLoc head = g.loc;
        if (source_line(g.span_at.line, &ln)) {
            head = g.span_at;
            head.col = g.span_at.col + token_len(ln, g.span_at.col ? g.span_at.col - 1 : 0);
        }
        return head;
    }
    return g.has_span ? g.span_at : g.loc;
}

void report(bool is_error, const char* flag, SrcLoc loc, String msg, int tag = -1) {
    DiagState& d = diag_state();
    Diagnostic g = build(is_error, flag, loc, std::move(msg), tag);
    if (is_error)
        for (DiagExplainer fn : d.explainers) fn(g);
    SrcLoc head = head_loc(g);
    String out = d.format == DiagFormat::Json ? render_json(g, head) : render_text(g, head);
    enqueue_rendered(std::move(out), is_error ? -1 : tag < 0 ? report_tag : tag, head);
}

String* stderr_copy = nullptr;

void put_stderr(StringView t) {
    std::fwrite(t.data(), 1, t.size(), stderr);
    if (stderr_copy) stderr_copy->append(t);
}

String plural(int n, const char* what) { return std::to_string(n) + " " + what + (n == 1 ? "" : "s"); }

void write_out(DiagState::Out& o) {
    if (o.suppressed && diag_state().format == DiagFormat::Text) {
        const Style& s = palette();
        o.text += "    " + String(s.blue) + "note:" + s.reset + " " + plural(o.suppressed, "follow-on error")
            + " suppressed\n";
    }
    put_stderr(o.text);
}

void drain(bool final) {
    DiagState& d = diag_state();
#if FTLC_CUDA
    if (d.out.empty() || ((d.holding || Cuda::left_out) && !final)) return;
#else
    if (d.out.empty() || (d.holding && !final)) return;
#endif
    usize n = d.out.size();
    int total = 0;
    for (int k = 0; k < warn_count; ++k) total += d.kind_count[k];
    bool fold = final && d.holding && !d.all_warnings && total > summary_threshold;
    for (usize i = 0; i < n; ++i)
        if (!fold || d.out[i].tag < 0 || d.out[i].nth < shown_per_kind) write_out(d.out[i]);
    d.out.erase(d.out.begin(), d.out.begin() + n);
    if (!fold) return;
    d.holding = false;
    const Style& s = palette();
    int hidden = 0;
    for (int k = 0; k < warn_count; ++k) hidden += d.kind_count[k] > shown_per_kind ? d.kind_count[k] - shown_per_kind : 0;
    String t = "\n" + String(s.bold) + "warning summary:" + s.reset + " " + std::to_string(total) + " warnings, "
        + std::to_string(hidden) + " not shown (only " + std::to_string(shown_per_kind)
        + " of each kind; " + s.cyan + "--all-warnings" + s.reset + " shows all)\n";
    usize w = 0;
    for (int k = 0; k < warn_count; ++k)
        if (d.kind_count[k]) w = max(w, std::strlen(warn_name(k)));
    for (int k = 0; k < warn_count; ++k) {
        if (!d.kind_count[k]) continue;
        String c = std::to_string(d.kind_count[k]);
        t += "  " + String(s.yellow) + "-W" + warn_name(k) + s.reset;
        t.append(w - std::strlen(warn_name(k)) + 1 + (c.size() < 4 ? 4 - c.size() : 0), ' ');
        t += c;
        if (!d.kind_hidden[k].empty()) {
            t += d.kind_hidden[k].size() > 1 ? "  also lines " : "  also line ";
            for (usize i = 0; i < d.kind_hidden[k].size(); ++i) {
                const char* f;
                u32 l;
                map_line(d.kind_hidden[k][i].line, &f, &l);
                t += i ? ", " : "";
                if (std::strcmp(f, input_path) != 0) {
                    const char* base = std::strrchr(f, '/');
                    t += String(base ? base + 1 : f) + ":";
                }
                t += std::to_string(l);
            }
            if (d.kind_count[k] - shown_per_kind > int(d.kind_hidden[k].size())) t += ", ...";
        }
        t += "\n";
    }
    for (int k = 0; k < warn_count; ++k)
        if (d.kind_count[k]) {
            t += String("  ") + s.dim + "(-Wno-<name> turns one off, e.g. -Wno-" + warn_name(k) + ")" + s.reset + "\n";
            break;
        }
    put_stderr(t);
}

void drain_at_exit() { drain(true); }

const int drain_signals[] = {SIGSEGV, SIGBUS, SIGABRT, SIGFPE, SIGILL, SIGINT, SIGTERM, SIGHUP};
void drain_on_signal(int sig) {
    for (int s : drain_signals) signal(s, SIG_DFL);
#if !defined(__wasi__)
    alarm(2);
#endif
    drain(true);
    raise(sig);
}
void drain_at_signal() {
    for (int s : drain_signals) {
        struct sigaction old {};
        if (sigaction(s, nullptr, &old) == 0 && old.sa_handler == SIG_DFL && !(old.sa_flags & SA_SIGINFO))
            signal(s, drain_on_signal);
    }
}

void enqueue_rendered(String text, int tag, SrcLoc loc) {
    DiagState& d = diag_state();
    if (!d.atexit_set) d.atexit_set = true, std::atexit(drain_at_exit), drain_at_signal();
    DiagState::Out o;
    o.tag = tag;
    if (tag == -1) {
        o.ordinal = d.errors;
        d.holding = true;
    } else if (tag >= 0) {
        o.nth = d.kind_count[tag]++;
        if (o.nth >= shown_per_kind && d.kind_hidden[tag].size() < 4) d.kind_hidden[tag].push_back(loc);
        if (o.nth >= shown_per_kind && !d.all_warnings) d.holding = true;
    }
    if (o.nth < summary_threshold || d.all_warnings) o.text = std::move(text);
    d.out.push_back(std::move(o));
    drain(false);
}

void suppress_follow_on(int cause) {
    DiagState& d = diag_state();
    ++d.suppressed;
    d.pend = Pending{};
    DiagState::Out* last = nullptr;
    for (DiagState::Out& o : d.out)
        if (o.tag == -1) {
            if (o.ordinal == cause) return void(++o.suppressed);
            last = &o;
        }
    if (last) ++last->suppressed;
}

u64 error_key(SrcLoc loc) {
    u64 k = u64{loc.line} << 32 | loc.col;
    if (diag_ctx.instantiation)
        if (StringView inst = diag_ctx.instantiation(diag_ctx.self); !inst.empty())
            k ^= fnv1a(inst) * 0x9E3779B97F4A7C15ull;
    return k;
}
int error_at(SrcLoc loc) {
    DiagState& d = diag_state();
    if (!loc.line) return 0;
    auto it = d.error_locs.find(error_key(loc));
    return it == d.error_locs.end() ? 0 : it->second;
}
void note_error_at(SrcLoc loc) {
    if (loc.line) diag_state().error_locs.try_emplace(error_key(loc), diag_state().errors);
}
void count_error(SrcLoc loc) {
#if FTLC_CUDA
    if (Cuda::left_out) Cuda::start_over();
#endif
    ++diag_state().errors;
    ++diag_state().hard_errors;
    note_error_at(loc);
}
void finish_at_limit() {
    if (!diag_error_limit_reached()) return;
    diag_state().limit_hit = true;
    diag_finish();
}

}

void diag_drain_held() { drain(true); }

thread_local jmp_buf* recover_jmp = nullptr;
thread_local Vec<Diagnostic>* trial_reports = nullptr;
Sanitize sanitize;
DiagContext diag_ctx;
bool diag_all_candidates = false, diag_lib_frames = false;

void set_diag_file(const char* path) { input_path = path; }
String diag_where(SrcLoc loc) {
    const char* file;
    u32 line;
    map_line(loc.line, &file, &line);
    return String(file) + ":" + std::to_string(line);
}
const char* diag_file() { return input_path; }
void set_line_map(const Vec<LineMapEntry>* map) { line_map = map; }
void diag_set_line_marks(const Vec<LineMark>* marks) { line_marks = marks; }
#if FTLC_CUDA
const LineMapEntry* line_map_entry(u32 line, u32* end) {
    const LineMapEntry* e = line_map ? line_map_find(line_map, line) : nullptr;
    if (e) *end = e + 1 < line_map->data() + line_map->size() ? (e + 1)->first : UINT32_MAX;
    return e;
}
#endif
const LineMapEntry* line_map_find(const Vec<LineMapEntry>* map, u32 line) {
    if (!map) return nullptr;
    auto after = [](u32 l, const LineMapEntry& e) { return l < e.first; };
    auto it = std::upper_bound(map->begin(), map->end(), line, after);
    return it == map->begin() ? nullptr : &*(it - 1);
}

void diag_set_source(const char* text, usize len) {
    DiagState& d = diag_state();
    d.src = text;
    d.src_len = len;
    d.line_starts.clear();
    d.pragmas.clear();
    d.pragma_names.clear();
    std::ranges::fill(d.pragma_enables, false);
}
StringView diag_source_all() { return diag_state().src ? StringView(diag_state().src, diag_state().src_len) : StringView(); }
bool diag_source_has(const char* text) {
    static const char* cached_src = nullptr;
    static Vec<Pair<String, bool>> cache;
    if (!diag_state().src) return false;
    if (cached_src != diag_state().src) cached_src = diag_state().src, cache.clear();
    for (auto& [k, v] : cache)
        if (k == text) return v;
    bool v = StringView(diag_state().src, diag_state().src_len).find(text) != StringView::npos;
    cache.emplace_back(text, v);
    return v;
}
bool diag_source_line(u32 line, StringView* out) {
    end_trial();
    return source_line(line, out);
}
String diag_source_between(SrcLoc from, SrcLoc to) {
    StringView ln;
    if (from.line != to.line || !from.col || to.col <= from.col || !source_line(from.line, &ln)) return "";
    usize a = from.col - 1, b = min<usize>(to.col - 1, ln.size());
    if (a >= b) return "";
    return String(trim_right(ln.substr(a, b - a)));
}
void diag_count_proven_safe() { ++diag_state().proven_safe; }
bool diag_line_file(u32 line, const char** file, u32* file_line, bool presumed) {
    map_line(line, file, file_line, presumed);
    return line != 0;
}
u32 diag_source_find_word(u32 line, StringView w) {
    StringView ln;
    if (w.empty() || !source_line(line, &ln)) return 0;
    for (usize p = ln.find(w); p != StringView::npos; p = ln.find(w, p + 1)) {
        bool l = p == 0 || !is_ident_char(ln[p - 1]),
             r = p + w.size() >= ln.size() || !is_ident_char(ln[p + w.size()]);
        if (l && r) return u32(p + 1);
    }
    return 0;
}
static Vec<String> system_dirs;
void diag_set_system_dirs(Vec<String> dirs) {
    for (usize k = 0, n = dirs.size(); k < n; ++k)
        if (String r = real_path(dirs[k].c_str()); !r.empty() && r != dirs[k]) dirs.push_back(std::move(r));
    system_dirs = std::move(dirs);
}
static Vec<String> quiet_files;
void diag_set_quiet_files(Vec<String> files) { quiet_files = std::move(files); }
static bool late_warnings = false;
void diag_set_late(bool on) { late_warnings = on; }
static bool line_in_quiet_file(u32 line) {
    if (quiet_files.empty()) return false;
    const char* f;
    u32 l;
    map_line(line, &f, &l, false);
    return any_of(quiet_files, [&](const String& q) { return q == f; });
}
bool diag_line_in_system_header(u32 line) {
    if (system_dirs.empty()) return false;
    const char* f;
    u32 l;
    map_line(line, &f, &l, false);
    auto under = [](StringView n) {
        return any_of(system_dirs, [&](const String& d) {
            return n.starts_with(d) && n.size() > d.size() && (d.ends_with('/') || n[d.size()] == '/');
        });
    };
    if (under(f)) return true;
    static thread_local const char* last = nullptr;
    static thread_local String last_real;
    if (f != last) last = f, last_real = real_path(f);
    return !last_real.empty() && under(last_real);
}
bool diag_line_in_header(u32 line) {
    const char* f;
    u32 l;
    map_line(line, &f, &l, false);
    StringView n(f);
    usize dot = n.rfind('.');
    if (dot == StringView::npos) return false;
    StringView e = n.substr(dot);
    return e == ".h" || e == ".hpp" || e == ".hh" || e == ".hxx" || e == ".inl" || e == ".ipp" || e == ".tcc";
}
bool diag_source_line_has(u32 line, const char* text) {
    StringView ln;
    return source_line(line, &ln) && ln.find(text) != StringView::npos;
}
bool diag_source_between_has(u32 line1, u32 col1, u32 line2, u32 col2, const char* text) {
    for (u32 l = line1; l <= line2; ++l) {
        StringView ln;
        if (!source_line(l, &ln)) continue;
        usize from = l == line1 ? min<usize>(col1 ? col1 - 1 : 0, ln.size()) : 0;
        usize to = l == line2 ? min<usize>(col2 ? col2 - 1 : 0, ln.size()) : ln.size();
        if (from < to && ln.substr(from, to - from).find(text) != StringView::npos) return true;
    }
    return false;
}
bool diag_source_ends_with_at(u32 line, u32 col, const char* text) {
    StringView ln;
    usize n = std::strlen(text);
    return source_line(line, &ln) && col > n && col - 1 <= ln.size() && ln.substr(col - 1 - n, n) == text;
}
bool diag_source_attr_before(u32 line, u32 col, const char* text) {
    StringView ln;
    if (!source_line(line, &ln) || col == 0) return false;
    usize end = min<usize>(col - 1, ln.size()), k = end;
    for (int d = 0; k > 0; --k) {
        char c = ln[k - 1];
        if (c == ']' || c == ')') ++d;
        if ((c == '[' || c == '(') && --d < 0) break;
        if (d == 0 && (c == ',' || c == ';' || c == '{')) break;
    }
    return ln.substr(k, end - k).find(text) != StringView::npos;
}
void diag_set_error_limit(int n) { diag_state().error_limit = n < 1 ? 1 << 30 : n; }
bool warn_on(Warn w) {
    DiagState& d = diag_state();
    return !d.warn_none && d.src && (d.enabled[int(w)] || d.pragma_enables[int(w)]);
}

#if FTLC_CUDA
bool warn_refused(Warn w) {
    DiagState& d = diag_state();
    return d.explicit_set[int(w)] && !d.enabled[int(w)] && !d.pragma_enables[int(w)];
}

#endif
bool warn_explicit(Warn w) {
    DiagState& d = diag_state();
    return warn_on(w) && (d.asked[int(w)] || d.pragma_enables[int(w)]);
}

bool warn_requested(Warn w) {
    DiagState& d = diag_state();
    return !d.warn_none && d.enabled[int(w)];
}

bool diag_quiet() { return soft_depth > 0; }
static void diag_label_text(const Message& m) {
    diag_state().pend.d.label = m.text();
}
DIAG_ENTRIES(diag_label, (), ())
static void diag_help_text(const Message& m) {
    diag_state().pend.d.help = m.text();
}
DIAG_ENTRIES(diag_help, (), ())
void diag_help_after_notes() { diag_state().pend.help_last = true; }
static void diag_note_text(const Message& m) {
    diag_state().pend.note.push_back(m.text());
}
DIAG_ENTRIES(diag_note, (), ())
void diag_add_expansion(SrcLoc begin, SrcLoc end, const char* what, const char* plugin, SrcLoc trigger) {
    expansions.push_back({begin, end, what, plugin, trigger});
}
bool diag_in_expansion(SrcLoc loc) {
    for (const Expansion& x : expansions)
        if (loc_le(x.begin, loc) && loc_le(loc, x.end)) return true;
    return false;
}
static void diag_note_at_text(SrcLoc loc, const Message& m) {
    diag_state().pend.d.notes.push_back({DiagNote::Plain, loc, m.text(), {}});
}
DIAG_ENTRIES(diag_note_at, (SrcLoc loc,), (loc,))
void diag_span(SrcLoc at, u32 len) {
    Diagnostic& p = diag_state().pend.d;
    p.has_span = true;
    p.insert_after = false;
    p.span_at = at;
    p.span_len = len;
}
static void diag_secondary_text(SrcLoc at, u32 len, const Message& m) {
    diag_state().pend.d.secondaries.push_back({at, len, m.text()});
}
DIAG_ENTRIES(diag_secondary, (SrcLoc at, u32 len,), (at, len,))
void diag_type_diff(const char* a, const char* b) {
    usize la = std::strlen(a), lb = std::strlen(b), p = 0, sfx = 0;
    while (p < la && p < lb && a[p] == b[p]) ++p;
    while (sfx < la - p && sfx < lb - p && a[la - 1 - sfx] == b[lb - 1 - sfx]) ++sfx;
    if (p == la && p == lb) return;
    usize common = p + sfx;
    bool ident_only = true;
    for (const char* q = a; *q && ident_only; ++q) ident_only = is_ident_char(*q);
    for (const char* q = b; *q && ident_only; ++q) ident_only = is_ident_char(*q);
    usize q = 0;
    for (usize k = 0; k < p; ++k)
        if (k + 1 < p && a[k] == ':' && a[k + 1] == ':') q = k + 2;
        else if (!is_ident_char(a[k]) && a[k] != ':') break;
    if (q == p && sfx == 0) return;
    if (ident_only || common < 4) return;
    diag_state().pend.diff_from = a;
    diag_state().pend.diff_to = b;
}
u32 diag_span_len(SrcLoc from, SrcLoc last) {
    StringView ln;
    if (last.line == from.line && last.col >= from.col && from.col && source_line(from.line, &ln))
        return last.col - from.col + token_len(ln, last.col - 1);
    return 0;
}
void diag_span_to(SrcLoc from, SrcLoc last) { diag_span(from, diag_span_len(from, last)); }
String diag_source_text(SrcLoc from, SrcLoc last) {
    StringView ln;
    if (last.line != from.line || last.col < from.col || !from.col || !source_line(from.line, &ln)) return {};
    usize b = from.col - 1, e = last.col - 1 + token_len(ln, last.col - 1);
    return e <= ln.size() ? String(ln.substr(b, e - b)) : String();
}
void diag_insert_after(SrcLoc token_loc) {
    Diagnostic& p = diag_state().pend.d;
    p.has_span = true;
    p.insert_after = true;
    p.span_at = token_loc;
}

void diag_kind(DiagKind k, InitList<DiagEntity> entities) {
    if (soft_depth > 0) return;
    Diagnostic& d = diag_state().pend.d;
    d.kind = k;
    for (const DiagEntity& e : entities)
        if (e.handle) d.entities.push_back(e);
}
void diag_entity(DiagEntity::Kind k, const void* handle, SrcLoc at) {
    if (soft_depth > 0 || !handle) return;
    Diagnostic& d = diag_state().pend.d;
    if (at.line) d.entity_at.push_back({u32(d.entities.size()), at});
    d.entities.push_back({k, handle});
}
void diag_entity_name(StringView name, SrcLoc at) {
    if (soft_depth > 0) return;
    char* c = static_cast<char*>(std::malloc(name.size() + 1));
    std::memcpy(c, name.data(), name.size());
    c[name.size()] = 0;
    diag_entity(DiagEntity::Name, c, at);
}
static void diag_note_kind_text(DiagNote::Kind k, SrcLoc at, const Message& m) {
    diag_state().pend.d.notes.push_back({k, at, m.text(), {}});
}
DIAG_ENTRIES(diag_note_kind, (DiagNote::Kind k, SrcLoc at,), (k, at,))
void diag_note_line(DiagNote::Kind k, SrcLoc at, String shown, String full) {
    diag_state().pend.d.notes.push_back({k, at, std::move(shown), std::move(full)});
}
void diag_note_plugin_expansion(SrcLoc trigger, const char* hook, const char* plugin) {
    if (!plugin) diag_note_kind(DiagNote::PluginExpansion, trigger, "in expansion of {}", hook);
    else diag_note_kind(DiagNote::PluginExpansion, trigger, "in expansion of {} from plugin {}", hook, plugin);
}
void diag_add_explainer(DiagExplainer fn) { diag_state().explainers.push_back(fn); }
void diag_set_format(DiagFormat f) {
    diag_state().format = f;
    if (f == DiagFormat::Json) diag_state().all_warnings = true;
}

int diag_errors() { return diag_state().errors; }
int diag_hard_errors() { return diag_state().hard_errors; }
int diag_error_events() { return diag_state().hard_errors + diag_state().suppressed; }
int diag_warnings() { return diag_state().warnings; }
bool diag_error_limit_reached() { return diag_state().errors >= diag_state().error_limit; }

void diag_set_all_warnings(bool on) { diag_state().all_warnings = on; }
void diag_set_line_text(u32 line, const String& text) { diag_state().line_text.try_emplace(line, text); }
void diag_set_end_lines(const Vec<u32>* lines) { diag_state().end_lines = lines; }
void diag_set_line_alias(const Vec<Pair<u32, u32>>* alias) { diag_state().line_alias = alias; }
u32 diag_text_line(u32 line) {
    const Vec<Pair<u32, u32>>* a = diag_state().line_alias;
    if (!a || a->empty() || line < a->front().first) return line;
    auto it = std::upper_bound(a->begin(), a->end(), line, [](u32 l, const Pair<u32, u32>& p) { return l < p.first; });
    return it[-1].second + (line - it[-1].first);
}
void diag_set_line_order(const Vec<Pair<u32, u32>>* order) { diag_state().line_order = order; }
u32 diag_foreign_line(const String& file, u32 file_line, const String& text) {
    for (usize i = 0; i < foreign_lines.size(); ++i)
        if (foreign_lines[i].line == file_line && foreign_lines[i].file == file) return foreign_base + u32(i);
    u32 line = foreign_base + u32(foreign_lines.size());
    foreign_lines.push_back({file, file_line});
    diag_set_line_text(line, text);
    return line;
}
u32 diag_foreign_file(const String& file, const Vec<String>& texts) {
    u32 first = foreign_base + u32(foreign_lines.size());
    for (usize i = 0; i < texts.size(); ++i) {
        foreign_lines.push_back({file, u32(i + 1)});
        diag_set_line_text(first + u32(i), texts[i]);
    }
    return first;
}
void diag_report_line(const char* text) {
    end_trial();
    DiagState& d = diag_state();
    if (d.warn_none || d.format == DiagFormat::Json) return;
    const Style& s = palette();
    DiagState::Out o;
    o.text = d.printed++ ? "\n" : "";
    o.text += String(s.bold) + text + s.reset + "\n";
    o.tag = report_tag;
    d.out.push_back(std::move(o));
    drain(false);
}

void diag_capture(String* copy) { stderr_copy = copy; }
void diag_captured(StringView text) {
    if (stderr_copy) stderr_copy->append(text);
}

void diag_summary() {
    DiagState& d = diag_state();
    drain(true);
    if (!d.printed || d.format == DiagFormat::Json) return;
    const Style& s = palette();
    String out = "\n";
    if (d.errors) out += String(s.red) + plural(d.errors, "error") + s.reset;
    if (d.errors && d.warnings) out += ", ";
    if (d.warnings) out += String(s.yellow) + plural(d.warnings, "warning") + s.reset;
    if (d.limit_hit) out += String(s.dim) + " (error limit reached)" + s.reset;
    if (d.proven_safe && d.sign_reported)
        out += String(s.dim) + " (" + plural(d.proven_safe, "more signed/unsigned comparison")
            + (d.proven_safe == 1 ? " was" : " were") + " proven safe and not reported)" + s.reset;
    if (d.perf_hidden)
        out += String(s.dim) + " (" + plural(d.perf_hidden, "more -Wperf warning") + " not shown)" + s.reset;
    fix_hint(out);
    out += '\n';
    if (d.warning_errors)
        out += String(s.bold) + "ftlc: " + s.reset + (d.werror ? "all" : "some")
            + " warnings being treated as errors\n";
    put_stderr(out);
    d.printed = 0;
}

void diag_finish() {
    diag_summary();
    diag_fix_finish();
    std::exit(diag_state().errors ? 1 : 0);
}

static void error_text(SrcLoc loc, const Message& m) {
    end_trial();
    String msg = m.text();
    if (int c = error_at(loc)) return suppress_follow_on(c);
    count_error(loc);
    report(true, nullptr, loc, std::move(msg));
    finish_at_limit();
}
DIAG_ENTRIES(error, (SrcLoc loc,), (loc,))

static void warning_text(Warn w, SrcLoc loc, const Message& m) {
    DiagState& d = diag_state();
    if (warn_on(w)) end_trial();
    u8 level = warn_on(w) && soft_depth == 0 ? pragma_level(w, loc) : PragmaIgnored;
    if (level == PragmaIgnored || (level == PragmaNone && !d.enabled[int(w)]) || diag_line_in_system_header(loc.line)
        || (line_in_quiet_file(loc.line) && !late_warnings)) {
        d.pend = Pending{};
        return;
    }
    bool as_error = level == PragmaError || (level == PragmaNone && warning_is_error(warn_name(int(w))));
    String msg = m.text();
    const char* file;
    u32 line;
    map_line(loc.line, &file, &line);
    u64 k1 = (u64(line) << 32) | loc.col, k2 = fnv1a(msg) ^ fnv1a(file) * 31 ^ u64(w);
    if (!d.seen_warnings.insert({k1, k2}).second) {
        d.pend = Pending{};
        return;
    }
    if (w == Warn::SignCompare) ++d.sign_reported;
    if (w == Warn::Perf && ++d.perf_shown > 10) {
        ++d.perf_hidden;
        d.pend = Pending{};
        return;
    }
    if (as_error) ++d.errors, ++d.warning_errors;
    else ++d.warnings;
    report(as_error, warn_name(int(w)), loc, std::move(msg), int(w));
}
DIAG_ENTRIES(warning, (Warn w, SrcLoc loc,), (w, loc,))

namespace {
struct WorkerFatal {
    Mutex mu;
    Atomic<bool> any{false};
    bool has_loc = false, has_msg = false;
    SrcLoc loc;
    String msg;
};
WorkerFatal& worker_fatal_state() {
    static WorkerFatal w;
    return w;
}
}
void worker_fatal(const SrcLoc* loc, const char* msg) {
    WorkerFatal& w = worker_fatal_state();
    {
        Guard lock(w.mu);
        SrcLoc l = loc ? *loc : SrcLoc{};
        String m = msg ? msg : "";
        auto pos = [](bool has, SrcLoc p) { return has ? u64{p.line} << 32 | p.col : ~u64{0}; };
        u64 key = pos(loc, l), old = pos(w.has_loc, w.loc);
        int text = !msg != !w.has_msg ? (msg ? -1 : 1) : std::strcmp(m.c_str(), w.msg.c_str());
        if (!w.any.load(std::memory_order_relaxed) || key < old || (key == old && text < 0))
            w.has_loc = loc, w.has_msg = msg, w.loc = l, w.msg = std::move(m);
        w.any.store(true, std::memory_order_relaxed);
    }
    longjmp(*worker_fatal_jmp, 1);
}
void report_worker_fatal() {
    WorkerFatal& w = worker_fatal_state();
    if (in_parallel_job() || !w.any.load(std::memory_order_relaxed)) return;
    if (!w.has_msg) bail();
    if (w.has_loc) fatal(w.loc, "{}", w.msg);
    fatal("{}", w.msg);
}

[[noreturn]] static void internal_error(StringView what) {
    diag_drain_held();
    std::fprintf(stderr,
                 "ftlc: internal compiler error: %.*s\nThis is a bug in FTLC. Report it: https://rysana.com/ftlc/issues\n",
                 int(what.size()), what.data());
    if constexpr (host_is_experimental)
        std::fprintf(stderr, "experimental: FTLC on %s is not yet tested like x86-64 Linux; "
                             "see https://rysana.com/ftlc\n",
                     experimental_host_name);
    std::fflush(nullptr);
    _exit(4);
}

[[noreturn]] static void fatal_text(SrcLoc loc, String msg) {
    end_trial();
    if (worker_fatal_jmp) worker_fatal(&loc, msg.c_str());
    if (msg.starts_with("internal: ")) internal_error(StringView(msg).substr(10));
    DiagState& d = diag_state();
    if (int cause = !d.errors ? 0 : diag_ctx.cascade ? diag_ctx.cascade(diag_ctx.self, msg.c_str()) : 0;
        cause || (cause = error_at(loc))) {
        suppress_follow_on(cause);
        if (recover_jmp && user_context() && ++d.follow_ons < 200) longjmp(*recover_jmp, 1);
        diag_finish();
    }
    count_error(loc);
    report(true, nullptr, loc, std::move(msg));
    bail();
}

void bail() {
    if (worker_fatal_jmp && soft_depth == 0) worker_fatal(nullptr, nullptr);
    DiagState& d = diag_state();
    if (soft_depth > 0) {
        d.pend = Pending{};
        longjmp(*soft_jmp, 1);
    }
    if (recover_jmp && user_context()) {
        finish_at_limit();
        longjmp(*recover_jmp, 1);
    }
    diag_finish();
}

void diag_report(Diagnostic g) {
    DiagState& d = diag_state();
    bool is_error = g.severity == DiagSeverity::Error;
    if (soft_depth > 0 || (!is_error && (d.warn_none || !d.src))) return;
    if (trial_reports && !is_error) return trial_reports->push_back(std::move(g));
    end_trial();
    u8 pragma = is_error ? PragmaNone : pragma_level(g.flag, g.loc);
    if (pragma == PragmaIgnored) return;
    if (is_error) {
        if (int c = error_at(g.loc)) return suppress_follow_on(c);
        count_error(g.loc);
    }
    const char* flag = g.flag;
    bool as_error = !is_error && (pragma ? pragma == PragmaError : warning_is_error(flag));
    if (as_error) ++d.errors, ++d.warning_errors;
    else if (!is_error) ++d.warnings;
    SrcLoc loc = g.loc;
    int warn = g.warn;
    String msg = std::move(g.message);
    d.pend = Pending{};
    d.pend.d = std::move(g);
    report(is_error || as_error, flag, loc, std::move(msg), warn);
    if (is_error) finish_at_limit();
}

[[noreturn]] static void fatal_text(String msg) {
    end_trial();
    if (worker_fatal_jmp) worker_fatal(nullptr, msg.c_str());
    if (msg.starts_with("internal: ")) internal_error(StringView(msg).substr(10));
#if FTLC_CUDA
    if (Cuda::left_out) Cuda::start_over();
#endif
    ++diag_state().errors;
    report(true, nullptr, SrcLoc{}, std::move(msg));
    diag_finish();
}
void fatal_printf(SrcLoc loc, const char* fmt, ...) {
    if (soft_depth > 0) bail();
    DIAG_FORMAT_ARGS(msg);
    fatal_text(loc, std::move(msg));
}
void fatal_printf(const char* fmt, ...) {
    DIAG_FORMAT_ARGS(msg);
    fatal_text(std::move(msg));
}
void fatal_fmt(const SrcLoc* loc, const char* fmt, InitList<FmtArg> args) {
    if (!loc) fatal_text(fmt_args(fmt, args));
    if (soft_depth > 0) bail();
    fatal_text(*loc, fmt_args(fmt, args));
}
void fatal(SrcLoc loc, const char* fmt) { fatal_printf(loc, fmt); }
void fatal(const char* fmt) { fatal_printf(fmt); }

bool Suggester::typo_only() const {
    auto letter = [](char c) { return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || c == '_'; };
    const char* b = best_.c_str();
    usize i = 0;
    while (i < len_ && name_[i] == b[i]) ++i;
    if (len_ < 4) return false;
    if (best_.size() == len_ + 1)
        return letter(b[i]) && std::memcmp(name_ + i, b + i + 1, len_ - i) == 0;
    if (best_.size() != len_ || i + 1 >= len_ || name_[i] != b[i + 1] || name_[i + 1] != b[i]) return false;
    return letter(name_[i]) && letter(name_[i + 1]) && std::memcmp(name_ + i + 2, b + i + 2, len_ - i - 2) == 0;
}

void diag_fix_typo(const Suggester& sg) {
    if (!sg.unique()) return;
    diag_fix_replace_span(sg.best());
    if (!sg.typo_only()) diag_fix_suggest_only();
}

Suggester::Suggester(const char* name, usize len) : name_(name), len_(len) {
    best_score_ = len <= 2 ? 0 : len <= 5 ? 1 : 2;
    best_score_ = best_score_ * 2 + 1;
}

void Suggester::consider(const char* cand, usize n, int bias) {
    if (n == 0 || (n == len_ && std::memcmp(cand, name_, n) == 0)) return;
    if (2 * int(n > len_ ? n - len_ : len_ - n) + bias > best_score_) return;
    if (n >= 2 && cand[0] == '_' && cand[1] == '_') return;
    u32 rows[3][64];
    if (n >= 63 || len_ >= 63) return;
    u32 *pp = rows[0], *p = rows[1], *c = rows[2];
    for (u32 j = 0; j <= n; ++j) p[j] = j * 2;
    for (u32 i = 1; i <= len_; ++i) {
        c[0] = i * 2;
        for (u32 j = 1; j <= n; ++j) {
            char a = name_[i - 1], b = cand[j - 1];
            u32 sub = a == b ? 0 : ((a | 0x20) == (b | 0x20) && is_ident_char(a)) ? 1 : 2;
            u32 v = p[j - 1] + sub;
            if (p[j] + 2 < v) v = p[j] + 2;
            if (c[j - 1] + 2 < v) v = c[j - 1] + 2;
            if (i > 1 && j > 1 && a == cand[j - 2] && name_[i - 2] == b && pp[j - 2] + 2 < v) v = pp[j - 2] + 2;
            c[j] = v;
        }
        u32* t = pp;
        pp = p;
        p = c;
        c = t;
    }
    int score = int(p[n]) + bias;
    if (score < best_score_) {
        best_score_ = score;
        best_.assign(cand, n);
        tie_ = false;
    } else if (score == best_score_ && !best_.empty() && StringView(cand, n) != StringView(best_)) {
        tie_ = true;
    }
}

}
