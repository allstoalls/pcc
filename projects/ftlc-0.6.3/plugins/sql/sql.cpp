// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "plugin/load.h"
#include "plugin/plugin.h"

namespace Ftl::Plugins::Sql {
using Ftl::Plugin::FileIn;
using Ftl::Plugin::iequal;
using Ftl::Plugin::Out;

enum class Tok : u8 { End, Word, Quoted, Number, Str, Op };
struct Token {
    Tok kind;
    u32 at, len;
    StringView text;
};

bool word_start(char c) { return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || c == '_'; }
bool digit(char c) { return c >= '0' && c <= '9'; }
bool word_char(char c) { return word_start(c) || digit(c) || c == '$'; }

bool lex(const FileIn& in, Vec<Token>& t) {
    StringView s = in.bytes;
    u32 i = 0, e = static_cast<u32>(s.size());
    if (s.starts_with("\xEF\xBB\xBF")) i = 3;
    while (i < e) {
        char c = s[i];
        u32 b = i;
        if (c == ' ' || c == '\t' || c == '\n' || c == '\r' || c == '\f') {
            ++i;
        } else if (c == '-' && i + 1 < e && s[i + 1] == '-') {
            while (i < e && s[i] != '\n') ++i;
        } else if (c == '/' && i + 1 < e && s[i + 1] == '*') {
            usize end = s.find("*/", i + 2);
            if (end == StringView::npos) return in.error(b, "unterminated comment", 2), false;
            i = static_cast<u32>(end + 2);
        } else if (word_start(c) || static_cast<u8>(c) >= 0x80) {
            while (i < e && (word_char(s[i]) || static_cast<u8>(s[i]) >= 0x80)) ++i;
            t.push_back({Tok::Word, b, i - b, s.substr(b, i - b)});
        } else if (digit(c) || (c == '.' && i + 1 < e && digit(s[i + 1]))) {
            while (i < e && (word_char(s[i]) || s[i] == '.' ||
                             ((s[i] == '+' || s[i] == '-') && (s[i - 1] | 0x20) == 'e')))
                ++i;
            t.push_back({Tok::Number, b, i - b, s.substr(b, i - b)});
        } else if (c == '\'' || c == '"' || c == '`' || c == '[') {
            char close = c == '[' ? ']' : c;
            for (++i;; ++i) {
                if (i >= e) return in.error(b, c == '\'' ? "unterminated string" : "unterminated quoted name", 1), false;
                if (s[i] != close) continue;
                if (close != ']' && i + 1 < e && s[i + 1] == close) {
                    ++i;
                    continue;
                }
                break;
            }
            ++i;
            t.push_back({c == '\'' ? Tok::Str : Tok::Quoted, b, i - b, s.substr(b + 1, i - b - 2)});
        } else if (StringView("(),;.+-*/%<>=!|&~").find(c) != StringView::npos) {
            t.push_back({Tok::Op, b, 1, s.substr(b, 1)});
            ++i;
        } else {
            return in.error(b, "unexpected character in SQL", 1), false;
        }
    }
    t.push_back({Tok::End, e, 0, {}});
    return true;
}

struct Column {
    Token name;
    StringView type;
    u32 type_at = 0;
    bool not_null = false, key = false;
};
struct Table {
    Token name;
    Vec<Column> cols;
    u32 begin = 0, end = 0;
};

struct Parser {
    const FileIn& in;
    const Vec<Token>& t;
    usize i = 0;
    bool failed = false;

    const Token& cur() const { return t[i]; }
    bool is(StringView w) const { return cur().kind == Tok::Word && iequal(cur().text, w); }
    bool is_op(char c, usize back = 0) const { return t[i - back].kind == Tok::Op && t[i - back].text[0] == c; }
    bool accept(StringView w) { return is(w) ? (++i, true) : false; }
    bool fail(StringView msg) {
        if (!failed) in.error(cur().at, msg, cur().len);
        failed = true;
        return false;
    }
    bool expect(StringView w) { return accept(w) || fail("expected " + String(w) + found()); }
    bool expect_op(char c) {
        if (is_op(c)) return ++i, true;
        return fail("expected '" + String(1, c) + "'" + found());
    }
    String found() const {
        return cur().kind == Tok::End ? String(", found the end of the file") : ", found '" + String(cur().text) + "'";
    }
    bool name(Token& n, StringView what) {
        if (cur().kind != Tok::Word && cur().kind != Tok::Quoted) return fail("expected " + String(what) + found());
        n = t[i++];
        return true;
    }
    // To the statement's ';'. A trigger's body holds statements of its own: it ends at the ';' of "; END;".
    void skip_statement(bool trigger = false) {
        for (; cur().kind != Tok::End; ++i)
            if (is_op(';') && (!trigger || (iequal(t[i - 1].text, "END") && is_op(';', 2)))) return;
        if (trigger && !iequal(t[i - 1].text, "END")) fail("expected END" + found());
    }
    bool starts_other_statement() const {
        for (StringView w : {"PRAGMA", "BEGIN", "COMMIT", "ROLLBACK", "END", "INSERT", "DELETE", "ANALYZE"})
            if (is(w)) return true;
        return false;
    }
    bool starts_constraint() const {
        for (StringView w : {"CONSTRAINT", "PRIMARY", "NOT", "NULL", "UNIQUE", "CHECK", "DEFAULT", "COLLATE",
                             "REFERENCES", "GENERATED", "AS", "FOREIGN"})
            if (is(w)) return true;
        return false;
    }
    bool column(Table& tb) {
        Column c;
        if (!name(c.name, "a column name")) return false;
        for (const Column& o : tb.cols)
            if (iequal(o.name.text, c.name.text)) return i--, fail("column '" + String(c.name.text) + "' is defined twice");
        u32 b = cur().at, e = b;
        if (cur().kind == Tok::Quoted) e = cur().at + cur().len, ++i;  // [nvarchar](50)
        while (cur().kind == Tok::Word && !starts_constraint()) e = cur().at + cur().len, ++i;
        if (e > b && is_op('(')) {
            while (!is_op(')') && cur().kind != Tok::End) ++i;
            if (!expect_op(')')) return false;
            e = t[i - 1].at + 1;
        }
        c.type = in.bytes.substr(b, e - b);
        c.type_at = b;
        if (!constraints(c)) return false;
        tb.cols.push_back(c);
        return true;
    }
    // A parenthesized group, its nesting balanced.
    bool group() {
        if (!expect_op('(')) return false;
        for (int depth = 1; depth > 0; ++i) {
            if (cur().kind == Tok::End) return fail("expected ')'" + found());
            depth += is_op('(') - is_op(')');
        }
        return true;
    }
    bool conflict_clause() {
        if (!is("ON") || !iequal(t[i + 1].text, "CONFLICT")) return true;
        i += 2;
        Token n;
        return name(n, "ROLLBACK, ABORT, FAIL, IGNORE or REPLACE");
    }
    bool foreign_key_clause() {
        for (Token n;;) {
            if (accept("ON")) {
                if (!accept("DELETE") && !expect("UPDATE")) return false;
                if (accept("SET")) {
                    if (!accept("NULL") && !expect("DEFAULT")) return false;
                } else if (accept("NO")) {
                    if (!expect("ACTION")) return false;
                } else if (!accept("CASCADE") && !accept("RESTRICT")) {
                    return fail("expected SET NULL, SET DEFAULT, CASCADE, RESTRICT or NO ACTION" + found());
                }
            } else if (accept("MATCH")) {
                if (!name(n, "a match type")) return false;
            } else if (is("DEFERRABLE") || (is("NOT") && iequal(t[i + 1].text, "DEFERRABLE"))) {
                i += is("NOT") ? 2 : 1;
                if (accept("INITIALLY") && !accept("DEFERRED") && !expect("IMMEDIATE")) return false;
            } else {
                return true;
            }
        }
    }
    bool references() {
        Token n;
        return expect("REFERENCES") && name(n, "a table name") && (!is_op('(') || group()) && foreign_key_clause();
    }
    // A column's constraints, each read by its own words: a word that starts none is an error (a missing comma
    // before the next column would otherwise drop that column).
    bool constraints(Column& c) {
        while (!is_op(',') && !is_op(')') && !is_op(';') && cur().kind != Tok::End) {
            Token n;
            bool ok = true;
            if (accept("CONSTRAINT")) {
                ok = name(n, "a constraint name");
            } else if (accept("PRIMARY")) {
                if (!expect("KEY")) return false;
                c.key = true;
                accept("ASC") || accept("DESC");
                ok = conflict_clause();
                accept("AUTOINCREMENT");
            } else if (accept("NOT")) {
                ok = expect("NULL") && conflict_clause();
                c.not_null = true;
            } else if (accept("NULL") || accept("UNIQUE")) {
                ok = conflict_clause();
            } else if (accept("CHECK")) {
                ok = group();
            } else if (accept("DEFAULT")) {
                if (is_op('(')) {
                    ok = group();
                } else {
                    if (is_op('+') || is_op('-') || (is("X") && t[i + 1].kind == Tok::Str)) ++i;  // -1, x'00'
                    if (cur().kind == Tok::End || cur().kind == Tok::Op) return fail("expected a default value" + found());
                    ++i;
                }
            } else if (accept("COLLATE")) {
                ok = name(n, "a collation name");
            } else if (is("REFERENCES")) {
                ok = references();
            } else if (is("GENERATED") || is("AS")) {
                if (accept("GENERATED") && !expect("ALWAYS")) return false;
                ok = expect("AS") && group();
                accept("STORED") || accept("VIRTUAL");
            } else {
                return fail("expected ',' or a column constraint (PRIMARY KEY, NOT NULL, DEFAULT, ...)" + found());
            }
            if (!ok) return false;
        }
        return true;
    }
    bool starts_table_constraint() const {
        return is("CONSTRAINT") || is("PRIMARY") || is("UNIQUE") || is("CHECK") || is("FOREIGN");
    }
    bool table_constraint(Table& tb) {
        Token n;
        if (accept("CONSTRAINT") && !name(n, "a constraint name")) return false;
        if (accept("PRIMARY")) {
            if (!expect("KEY") || !expect_op('(')) return false;
            do {
                if (!name(n, "a column name")) return false;
                Column* c = nullptr;
                for (Column& o : tb.cols)
                    if (iequal(o.name.text, n.text)) c = &o;
                if (!c) return i--, fail("no column '" + String(n.text) + "' in this table");
                c->key = true;
                if (accept("COLLATE") && !name(n, "a collation name")) return false;
                accept("ASC") || accept("DESC");
                accept("AUTOINCREMENT");
            } while (is_op(',') && (++i, true));
            return expect_op(')') && conflict_clause();
        }
        if (accept("FOREIGN")) return expect("KEY") && group() && references();
        return (accept("CHECK") || expect("UNIQUE")) && group() && conflict_clause();
    }
    void statements(Vec<Table>& out) {
        while (!failed && cur().kind != Tok::End) {
            if (is_op(';')) {
                ++i;
                continue;
            }
            u32 begin = cur().at;
            if (starts_other_statement()) {
                skip_statement();
                continue;
            }
            if (!expect("CREATE")) return;
            accept("TEMP") || accept("TEMPORARY");
            if (accept("UNIQUE") || is("INDEX")) {
                if (!expect("INDEX")) return;
                skip_statement();
                continue;
            }
            if (accept("VIRTUAL")) {
                if (!expect("TABLE")) return;
                skip_statement();
                continue;
            }
            if (is("VIEW") || is("TRIGGER")) {
                skip_statement(is("TRIGGER"));
                continue;
            }
            if (!is("TABLE")) return void(fail("expected TABLE, VIRTUAL TABLE, INDEX, VIEW or TRIGGER" + found()));
            ++i;
            Table tb;
            tb.begin = begin;
            if (accept("IF") && !(expect("NOT") && expect("EXISTS"))) return;
            if (!name(tb.name, "a table name")) return;
            if (is_op('.') && (++i, !name(tb.name, "a table name"))) return;
            for (const Table& o : out)
                if (iequal(o.name.text, tb.name.text)) return void((i--, fail("table '" + String(tb.name.text) + "' is created twice")));
            if (is("AS")) return void(fail("CREATE TABLE ... AS SELECT is not supported"));
            if (!expect_op('(')) return;
            do {
                if (!(starts_table_constraint() ? table_constraint(tb) : column(tb))) return;
            } while ((is_op(',') && (++i, true)) || starts_table_constraint());  // SQLite needs no comma between those
            if (!expect_op(')')) return;
            do
                if (!accept("STRICT") && accept("WITHOUT") && !expect("ROWID")) return;
            while (is_op(',') && (++i, true));
            tb.end = t[i - 1].at + t[i - 1].len;
            if (cur().kind != Tok::End && !expect_op(';')) return;
            // SQLite's own tables (sqlite_sequence, ...), which `.schema` prints, declare no types.
            if (!tb.name.text.starts_with("sqlite_")) out.push_back(std::move(tb));
        }
    }
};

StringView cxx_type(StringView decl) {
    String u;
    for (char c : decl) u += c >= 'a' && c <= 'z' ? static_cast<char>(c - 32) : c;
    auto has = [&](StringView w) { return StringView(u).find(w) != StringView::npos; };
    if (has("BOOL")) return "bool";
    if (has("INT")) return "long long";
    if (has("CHAR") || has("CLOB") || has("TEXT") || has("DATE") || has("TIME") || u == "JSON" || u == "UUID")
        return "std::string";  // (JSON and UUID by name only: JSONB is binary)
    if (has("BLOB")) return "std::vector<unsigned char>";
    if (has("REAL") || has("FLOA") || has("DOUB") || has("NUMERIC") || has("DECIMAL")) return "double";
    return "";
}

String bad_name(StringView n, StringView table) {
    bool ident = !n.empty() && !digit(n[0]);
    for (char c : n) ident &= word_start(c) || digit(c);
    if (!ident) return "is not a C++ identifier (letters, digits and '_', not starting with a digit)";
    if (Ftl::is_c_cxx_keyword(n)) return "is a C++ keyword";
    if (n == "sql_table" || n == "sql_create") return "is the name of a member the plugin declares";
    if (n == table) return "is the name of its table (a C++ member cannot have its class's name)";
    return "";
}

void provide(const FileIn& in, Out& out) {
    Vec<Token> toks;
    if (!lex(in, toks)) return;
    Parser p{in, toks};
    Vec<Table> tables;
    p.statements(tables);
    if (p.failed) return;
    for (const Table& tb : tables) {
        if (String why = bad_name(tb.name.text, ""); !why.empty())
            return in.error(tb.name.at, "table name '" + String(tb.name.text) + "' " + why, tb.name.len);
        for (const Column& c : tb.cols)
            if (String why = bad_name(c.name.text, tb.name.text); !why.empty())
                return in.error(c.name.at, "column name '" + String(c.name.text) + "' " + why, c.name.len);
        for (const Column& c : tb.cols)
            if (cxx_type(c.type).empty())
                return c.type.empty() ? in.error(c.name.at, "column '" + String(c.name.text)
                                                     + "' has no type (INTEGER, REAL, TEXT, BLOB, BOOLEAN, ...)", c.name.len)
                                      : in.error(c.type_at, "unknown column type '" + String(c.type) + "'",
                                                 static_cast<u32>(c.type.size()));
        out.code("struct", tb.begin);
        out.code(String(tb.name.text), tb.name.at);
        out.code("{", tb.name.at);
        for (const Column& c : tb.cols) {
            String type(cxx_type(c.type));
            out.code(c.not_null || c.key ? type : "std::optional<" + type + ">", c.type_at);
            out.code(String(c.name.text) + ";", c.name.at);
        }
        out.code("static constexpr const char* sql_table =", tb.name.at);
        out.string(tb.name.text, tb.name.at);
        out.code("; static constexpr const char* sql_create =", tb.begin);
        out.string(in.bytes.substr(tb.begin, tb.end - tb.begin), tb.begin);
        out.code("; };", tb.end);
    }
}

}

FTLC_PLUGIN({.name = "sql", .providers = {".sql"}, .provide = Ftl::Plugins::Sql::provide,
             .support_headers = {"optional", "string", "vector"}});
