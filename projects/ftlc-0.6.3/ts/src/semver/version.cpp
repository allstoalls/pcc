// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Semver {
struct Partial : Version {
    int known = 0;
    Version up(int i) const {
        Version next;
        for (int k = 0; k <= i; ++k) next.part[k] = part[k] + (k == i);
        return next;
    }
    Version up() const { return up(min(known, 3) - 1); }
};

static int digits(Str s) {
    int n = 0;
    while (n < s.n && s[n] >= '0' && s[n] <= '9' && !(n == 1 && s[0] == '0')) ++n;
    return n;
}

static Str take_identifiers(Str& s, char mark) {
    int n = 0;
    if (s.n && s[0] == mark)
        for (n = 1; n < s.n
             && (StringUtil::is_ascii_letter(s[n]) || StringUtil::is_digit(s[n]) || s[n] == '-' || s[n] == '.');)
            ++n;
    Str taken = s.to(n);
    if (n > 1) s = s.from(n);
    return taken.from(min(n, 1));
}

static bool parse(Str s, Partial& v) {
    bool wild = false;
    for (int i = 0; i < 3 && (!i || s.n && s[0] == '.'); ++i) {
        if (i) s = s.from(1);
        int n = digits(s);
        if (!n && (!s.n || !Strings::contains("xX*", s.to(1)))) return false;
        wild |= !n;
        if (!wild) {
            auto [number, err] = Strconv::parse_uint(s.to(n), 10, 32);
            if (err) return false;
            v.part[v.known++] = u32(number);
        }
        s = s.from(max(n, 1));
        if (i < 2) continue;
        if (auto names = take_identifiers(s, '-'); names.n) v.prerelease = Strings::split(names, ".");
        take_identifiers(s, '+');
    }
    return !s.n;
}

static int compare(const Version& a, const Version& b) {
    for (int i = 0; i < 3; ++i)
        if (a.part[i] != b.part[i]) return a.part[i] < b.part[i] ? -1 : 1;
    if (!a.prerelease.n || !b.prerelease.n) return b.prerelease.n ? 1 : a.prerelease.n ? -1 : 0;
    return Slices::compare_func(a.prerelease, b.prerelease, [](Str x, Str y) {
        bool x_is_text = digits(x) < x.n || !x.n, y_is_text = digits(y) < y.n || !y.n;
        if (x_is_text != y_is_text) return x_is_text ? 1 : -1;
        return !x_is_text && x.n != y.n ? x.n - y.n : Strings::compare(x, y);
    });
}

bool VersionRange::has(const Version& version) const {
    auto fits = [&](const Bound& bound) {
        int side = compare(version, bound.at);
        return side ? side * bound.side > 0 : bound.or_equal;
    };
    return !alternatives.n || Core::some(alternatives, [&](Slice<Bound> all) { return every(all, fits); });
}

static bool add_bounds(Slice<Bound>& to, Str text) {
    int n = text.n && Strings::contains("~^<>=", text.to(1)) ? 1 : 0;
    if (n && (text[0] == '<' || text[0] == '>') && text.n > 1 && text[1] == '=') n = 2;
    char op = n ? char(text[0]) : '=';
    bool or_equal = n == 2;
    Partial v;
    if (!parse(text.from(n), v)) return false;
    auto below = [&](Version at) { to.push({-1, false, at}); };
    auto with_all_before = [](Version at) {
        at.prerelease = slice_of<Str>("0");
        return at;
    };
    bool whole = v.known == 3;
    if (!v.known) {
        if ((op == '<' || op == '>') && !or_equal) below(with_all_before({}));
    } else if (op == '~' || op == '^') {
        to.push({1, true, v});
        int first = 0;
        if (op == '~') first = min(v.known, 2) - 1;
        else
            while (first < v.known - 1 && !v.part[first]) ++first;
        below(v.up(first));
    } else if (op == '=') {
        if (whole) to.push({0, true, v});
        else {
            to.push({1, true, with_all_before(v)});
            below(with_all_before(v.up()));
        }
    } else if ((op == '<') != or_equal) {
        to.push({op == '<' ? -1 : 1, or_equal, whole ? v : with_all_before(v)});
    } else if (whole) to.push({op == '<' ? -1 : 1, or_equal, v});
    else to.push({op == '<' ? -1 : 1, op == '>', with_all_before(v.up())});
    return true;
}

Tup2<VersionRange, bool> try_parse_version_range(Str text) {
    VersionRange range;
    for (Str part : Strings::split(text, "||")) {
        Slice<Str> words;
        part = Strings::trim_space(part);
        for (int i = 0, from = 0; i <= part.n; ++i)
            if (i == part.n || Strings::contains(" \t\n\v\f\r", part.sub(i, i + 1))) {
                if (i > from) words.push(part.sub(from, i));
                from = i + 1;
            }
        if (!words.n) continue;
        Slice<Bound> all;
        if (words.n == 3 && words[1] == "-") {
            Partial from, to;
            if (!parse(words[0], from) || !parse(words[2], to)) return {{}, false};
            if (from.known) all.push({1, true, from});
            if (to.known) all.push({-1, to.known == 3, to.known == 3 ? to : to.up()});
        } else
            for (Str word : words)
                if (!add_bounds(all, Strings::trim_space(word))) return {{}, false};
        range.alternatives.push(all);
    }
    return {range, true};
}

Version type_script_version = [] {
    Partial v;
    if (!parse(Core::version(), v)) panic(Core::version());
    return v;
}();

}
