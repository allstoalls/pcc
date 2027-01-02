// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "cuda/cuda.h"

namespace Ftl::Cuda {

struct BodyText {
    usize from = 0, to = 0;
    u64 tokens = 0;
    String name;
};

struct CodeWalk {
    StringView t;
    usize at = 0;
    int parens = 0, ifs = 0, changes = 0;
    int lowest = 0;
    bool sure = true, line_start = true;
    Vec<int> parens_at_if;

    void directive() {
        usize end = at;
        for (;; ++end) {
            end = min(t.find('\n', end), t.size());
            if (end == t.size() || (t[end - 1] != '\\' && !t.substr(at, end - at).ends_with("\\\r"))) break;
        }
        const StringView line = t.substr(at + 1, end - at - 1);
        const usize b = line.find_first_not_of(" \t"),
                    e = b == StringView::npos ? b : line.find_first_not_of("abcdefghijklmnopqrstuvwxyz", b);
        const StringView word = b == StringView::npos ? StringView()
                                                      : line.substr(b, e == StringView::npos ? e : e - b);
        if (word.starts_with("if")) ++ifs, parens_at_if.push_back(parens);
        else if (word.starts_with("el") || word == "endif") {
            lowest = min(lowest, ifs - 1);
            if (parens_at_if.empty() || parens_at_if.back() != parens) sure = false;
            else if (word == "endif") --ifs, parens_at_if.pop_back();
        } else if (word != "pragma"
                   || !line.substr(min(line.find_first_not_of(" \t", e), line.size())).starts_with("unroll"))
            ++changes;
        sure &= word != "line" && !line.contains("/*");
        at = end;
    }
    void quoted() {
        usize word = at;
        while (word > 0 && is_ident_char(t[word - 1])) --word;
        const char quote = t[at];
        if (quote == '\'' && word < at && t[word] >= '0' && t[word] <= '9') return void(++at);
        static constexpr StringView raw[] = {"R", "LR", "uR", "UR", "u8R"};
        if (quote == '"' && std::ranges::contains(raw, t.substr(word, at - word))) {
            const usize open = t.find('(', at);
            const usize close = open == StringView::npos
                ? open
                : t.find(")" + String(t.substr(at + 1, open - at - 1)) + "\"", open);
            sure &= close != StringView::npos;
            at = sure ? close + (open - at) + 1 : t.size();
            return;
        }
        for (++at; at < t.size() && t[at] != quote && t[at] != '\n'; ++at) at += t[at] == '\\';
        sure &= at < t.size() && t[at] == quote;
        ++at;
    }
    void go(usize to) {
        while (at < to && at < t.size() && sure) {
            const char c = t[at];
            const StringView rest = t.substr(at, 2);
            if (rest == "//" || rest == "/*") {
                const usize end = c == rest[1] ? t.find('\n', at) : t.find("*/", at + 2);
                if (end == StringView::npos) return void(at = t.size());
                sure &= rest == "/*" || t[end - 1] != '\\';
                at = end + (rest == "/*" ? 2 : 0);
            } else if (c == '#' && line_start) directive();
            else if (c == '"' || c == '\'') line_start = false, quoted();
            else {
                line_start = c == '\n' || (line_start && (c == ' ' || (c >= '\t' && c <= '\r')));
                parens += c == '(' ? 1 : c == ')' ? -1 : 0;
                sure &= c != '\\' && parens >= 0 && rest != "%:";
                ++at;
            }
        }
    }
};

Vec<BodyText> body_texts(StringView text, StringView file, const Vec<LineMapEntry>* map) {
    constexpr StringView begin = "\n#line 1\n";
    Vec<BodyText> found;
    const usize own = text.find(begin);
    if (kernel_bodies.empty() || own == StringView::npos) return found;
    Vec<usize> starts{0};
    for (usize k = 0; (k = text.find('\n', k)) != StringView::npos;) starts.push_back(++k);
    auto place = [&](u32 line, u32 col, char brace) {
        const LineMapEntry* e = line_map_find(map, line);
        if (!e || e->file != file) return StringView::npos;
        const usize k = e->orig_line + (line - e->first),
                    at = k && k <= starts.size() ? starts[k - 1] + col - 1 : text.size();
        return at < text.size() && text[at] == brace ? at : StringView::npos;
    };
    for (const KernelBody& b : kernel_bodies) {
        if (std::ranges::any_of(state_lines, [&](u32 l) { return l >= b.line && l <= b.end_line; })) continue;
        const usize open = place(b.line, b.col, '{'), close = place(b.end_line, b.end_col, '}');
        if (open < close && close != StringView::npos) found.push_back({open + 1, close, b.tokens, b.name});
    }
    std::ranges::sort(found, {}, &BodyText::from);
    CodeWalk walk{text, own + begin.size()};
    Vec<BodyText> sure;
    for (BodyText& b : found) {
        if (walk.at > b.from) return {};
        walk.go(b.from);
        walk.lowest = walk.ifs;
        const CodeWalk before = walk;
        walk.go(b.to);
        if (!walk.sure) break;
        if (before.at == b.from && walk.at == b.to && !before.parens && !walk.parens && before.ifs == walk.ifs
            && before.changes == walk.changes && walk.lowest == walk.ifs)
            sure.push_back(std::move(b));
    }
    walk.go(text.size());
    return walk.sure ? sure : Vec<BodyText>();
}

}
