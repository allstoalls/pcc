// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace PackageJson {
struct Json {
    Str s;
    int i = 0;
    bool bad = false;
    void ws() {
        while (i < s.n && (s[i] == ' ' || s[i] == '\t' || s[i] == '\n' || s[i] == '\r')) i++;
    }
    int peek() {
        ws();
        return i < s.n ? s[i] : 0;
    }
    bool eat(char c) {
        if (peek() == c) {
            ++i;
            return true;
        }
        return false;
    }
    Str str() {
        if (!eat('"')) {
            bad = true;
            return "";
        }
        int a = i;
        if (int n = Strings::index_byte(s.from(a), '"'); n >= 0 && Strings::index_byte(s.sub(a, a + n), '\\') < 0) {
            i += n + 1;
            return s.sub(a, a + n);
        }
        while (i < s.n && s[i] != '\\') i++;
        Strings::Builder b;
        b.write_string(s.sub(a, i));
        auto hex = [&] {
            int v = 0;
            for (int k = 0; k < 4 && i < s.n; ++k) {
                int c = s[i++];
                v = v * 16 + (c <= '9' ? c - '0' : (c | 32) - 'a' + 10);
            }
            return v;
        };
        while (i < s.n && s[i] != '"') {
            if (s[i] != '\\') {
                b.write_byte(s[i++]);
                continue;
            }
            if (++i >= s.n) break;
            switch (s[i++]) {
                case 'n': b.write_byte('\n'); break;
                case 't': b.write_byte('\t'); break;
                case 'r': b.write_byte('\r'); break;
                case 'b': b.write_byte('\b'); break;
                case 'f': b.write_byte('\f'); break;
                case 'u': {
                    rune r = hex();
                    if (r >= 0xD800 && r < 0xDC00 && i + 1 < s.n && s[i] == '\\' && s[i + 1] == 'u') {
                        i += 2;
                        r = Utf16::decode_rune(r, hex());
                    }
                    b.write_rune(r);
                    break;
                }
                default: b.write_byte(s[i - 1]);
            }
        }
        if (i < s.n) i++;
        else bad = true;
        return b.string();
    }
    double num() {
        double d = 0;
        int a = i;
        while (i < s.n && (s[i] >= '0' && s[i] <= '9' || strchr("+-.eE", s[i]))) i++;
        auto [end, error] = std::from_chars(s.p + a, s.p + i, d);
        bad |= error != std::errc() || end != s.p + i;
        return d;
    }
    void word(Str w) {
        bad |= !Strings::has_prefix(s.from(i), w);
        i += w.n;
    }
    template <class F> void list(char end, const F& f) {
        ++i;
        if (eat(end)) return;
        do f();
        while (!bad && eat(','));
        bad |= !eat(end);
    }
    template <class F> void object(const F& f) {
        if (peek() != '{') bad = true;
        else
            list('}', [&] {
                Str k = (ws(), str());
                bad |= !eat(':');
                if (!bad) f(k);
            });
    }
    JSONValue value(bool keep = true) {
        JSONValue v;
        switch (peek()) {
            case 'n':
                v.type = JSONValueTypeNull;
                word("null");
                break;
            case '"':
                v.type = JSONValueTypeString;
                v.text = str();
                break;
            case 't': case 'f':
                v.type = JSONValueTypeBoolean;
                v.is_true = s[i] == 't';
                word(v.is_true ? Str("true") : "false");
                break;
            case '[':
                v.type = JSONValueTypeArray;
                list(']', [&] {
                    auto item = value(keep);
                    if (keep) v.items.push(item);
                });
                break;
            case '{':
                v.type = JSONValueTypeObject;
                if (keep) v.members = create<Collections::OrderedMap<Str, JSONValue>>();
                object([&](Str k) {
                    auto member = value(keep);
                    if (keep) v.members->set(k, member);
                });
                break;
            default: v.type = JSONValueTypeNumber; v.number = num();
        }
        return v;
    }
};

Fields parse(Str text) {
    static constexpr struct {
        Str name;
        JSONValue Fields::*field;
    } known[] = {{"name", &Fields::name},
                 {"version", &Fields::version}, {"type", &Fields::type}, {"tsconfig", &Fields::ts_config},
                 {"main", &Fields::main}, {"types", &Fields::types}, {"typings", &Fields::typings},
                 {"typesVersions", &Fields::types_versions}, {"imports", &Fields::imports},
                 {"exports", &Fields::exports}, {"dependencies", &Fields::dependencies},
                 {"peerDependencies", &Fields::peer_dependencies},
                 {"optionalDependencies", &Fields::optional_dependencies}};
    Json j{text};
    Fields f;
    j.object([&](Str k) {
        for (auto& [name, field] : known)
            if (k == name) return void(f.*field = j.value());
        j.value(false);
    });
    return j.bad || j.peek() ? Fields() : f;
}

Str json_value_type_string(JSONValueType t) {
    static constexpr Str names[] = {"undefined", "null", "string", "number", "boolean", "array", "object"};
    return names[t];
}

bool JSONValue::is_falsy() {
    return type == JSONValueTypeNotPresent || type == JSONValueTypeNull || type == JSONValueTypeString && text == ""
        || type == JSONValueTypeNumber && number == 0 || type == JSONValueTypeBoolean && !is_true;
}

static bool any_name(Collections::OrderedMap<Str, JSONValue>* members, bool (*f)(u8 first)) {
    for (auto [name, _] : each(members))
        if (name.n && f(name[0])) return true;
    return false;
}

bool JSONValue::is_subpaths() {
    return any_name(members, [](u8 c) { return c == '.'; })
        && !any_name(members, [](u8 c) { return c != '.' && c != '#'; });
}

bool JSONValue::is_conditions() {
    return type == JSONValueTypeObject && !any_name(members, [](u8 c) { return c == '.' || c == '#'; });
}

bool JSONValue::has_only_text() {
    for (auto [_, v] : each(members))
        if (v.type != JSONValueTypeString) return false;
    return type == JSONValueTypeObject;
}

Collections::Set<Str>* Fields::get_runtime_dependency_names() {
    auto names = create<Collections::Set<Str>>();
    for (auto field : {&dependencies, &peer_dependencies, &optional_dependencies})
        for (auto [name, version] : each(field->members))
            if (version.type == JSONValueTypeString) names->add(name);
    return names;
}

}
