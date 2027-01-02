// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include <sys/wait.h>
#include <unistd.h>

#include <map>

#include "driver/cache.cpp"
#include "support/common.h"

namespace Ftl {

struct AsmListing {
    struct Insn {
        u64 addr;
        String text;
    };
    struct Listed {
        String name;
        Vec<Insn> insns;
    };
    struct Object {
        u64 addr, size;
        String name;
    };
    Vec<Object> objects;
    std::map<u64, Vec<u64>> tables;
    String image;
    Vec<Object> fns;
    std::map<u64, u32> labels;

    static bool hex(StringView s, u64& v) {
        if (s.starts_with("0x")) s.remove_prefix(2);
        if (s.empty() || s.size() > 16) return false;
        v = 0;
        for (char c : s) {
            int d = c >= '0' && c <= '9' ? c - '0' : c >= 'a' && c <= 'f' ? c - 'a' + 10 : -1;
            if (d < 0) return false;
            v = v << 4 | u64(d);
        }
        return true;
    }
    static bool sym_ref(StringView s, String& name, u64& off) {
        if (s.size() < 3 || s.front() != '<' || s.back() != '>') return false;
        s = s.substr(1, s.size() - 2);
        off = 0;
        usize plus = s.rfind("+0x");
        if (plus != StringView::npos && hex(s.substr(plus + 3), off)) s = s.substr(0, plus);
        name = String(s);
        return true;
    }
    static String quoted(const String& name) {
        for (char c : name)
            if (!std::isalnum(u8(c)) && c != '_' && c != '.' && c != '$') {
                String q = "\"";
                for (char d : name) q += d == '"' || d == '\\' ? String("\\") + d : String(1, d);
                return q + "\"";
            }
        return name;
    }
    static String sym_text(const String& name, u64 off) {
        if (!off) return quoted(name);
        char b[32];
        std::snprintf(b, sizeof b, "+%#llx", static_cast<unsigned long long>(off));
        return quoted(name) + b;
    }

    static constexpr const char* objdump_program = Ftl::target_is_x64 ? "objdump" : "aarch64-linux-gnu-objdump";
    static String objdump(const String& exe, String& out, u64 start = 0, u64 stop = 0) {
        int fd = Run::temp_fd(temp_root());
        if (fd < 0) return "no temporary file";
        Vec<String> av{objdump_program, "-t", "-d", "-w", "--no-show-raw-insn"};
        if constexpr (Ftl::target_is_x64) av.push_back("-M"), av.push_back("att,suffix");
        av.push_back(exe);
        if (stop) av[1] = "--start-address=" + std::to_string(start), av.push_back("--stop-address=" + std::to_string(stop));
        int ws = Run::spawn(av, -1, fd, -1, 0);
        String why = ws < 0 || !WIFEXITED(ws) ? "it did not finish"
            : WEXITSTATUS(ws) == 127          ? "not found"
            : WEXITSTATUS(ws)                 ? "exit status " + std::to_string(WEXITSTATUS(ws))
                                              : "";
        if (why.empty()) out = Run::read_whole_fd(fd);
        close(fd);
        return why;
    }

    static void parse_insn(StringView ln, Vec<Insn>& insns) {
        usize colon = ln.find(":\t");
        if (colon == StringView::npos) return;
        StringView a = ln.substr(0, colon);
        while (!a.empty() && a.front() == ' ') a.remove_prefix(1);
        if (u64 addr = 0; hex(a, addr)) insns.push_back({addr, String(ln.substr(colon + 2))});
    }
    bool bytes_at(u64 a, void* to, usize n) const {
        if (image.size() < 64) return false;
        u64 phoff = get_le<u64>(image, 32);
        u16 phnum = get_le<u16>(image, 56);
        for (u16 k = 0; k < phnum && phoff + 56 * (k + 1u) <= image.size(); ++k) {
            usize ph = phoff + 56 * k;
            u32 type = get_le<u32>(image, ph);
            u64 off = get_le<u64>(image, ph + 8), vaddr = get_le<u64>(image, ph + 16), filesz = get_le<u64>(image, ph + 32);
            if (type != 1 || a < vaddr || a - vaddr + n > filesz || off + (a - vaddr) + n > image.size()) continue;
            std::memcpy(to, image.data() + off + (a - vaddr), n);
            return true;
        }
        return false;
    }
    String string_at(u64 a) const {
        String r = "\"";
        for (usize n = 0; n < 200; ++n) {
            unsigned char c = 0;
            if (!bytes_at(a + n, &c, 1)) return {};
            if (c == 0) return n ? r + "\"" : String();
            if (n == 60) return r + "\"...";
            if (c == '\n') r += "\\n";
            else if (c == '\t') r += "\\t";
            else if (c == '"' || c == '\\') r += '\\', r += char(c);
            else if (c >= 0x20 && c < 0x7f) r += char(c);
            else if (c < 0x80) return {};
            else r += char(c);
        }
        return {};
    }
    UnorderedSet<u64> relative_tables;
    static bool relative_table(const Listed& f, usize k, u64& at) {
        if (!f.insns[k].text.contains("*%r")) return false;
        for (usize j = k; j-- > 0 && k - j <= 4;) {
            StringView t = f.insns[j].text;
            usize h = t.find("(%rip)"), c = t.find("# ");
            if (!t.starts_with("lea") || h == StringView::npos || c == StringView::npos) continue;
            StringView a = t.substr(c + 2);
            a = a.substr(0, a.find(' '));
            StringView add = f.insns[j + 1].text;
            return add.starts_with("add") && add.contains(",8),%r") && hex(a, at);
        }
        return false;
    }
    void scan_jump_tables(const String& exe, Listed& f) {
        for (usize k = 0; k < f.insns.size(); ++k) {
            StringView t = f.insns[k].text;
            if (!t.starts_with("jmp")) continue;
            u64 at = 0;
            bool relative = relative_table(f, k, at);
            if (!relative) {
                usize star = t.find("*0x");
                if (star == StringView::npos || !t.ends_with(",8)")) continue;
                usize e = t.find('(', star);
                if (e == StringView::npos || !hex(t.substr(star + 1, e - star - 1), at)) continue;
            }
            u64 first = f.insns.front().addr, last = f.insns.back().addr;
            if (at <= f.insns[k].addr || at > last) continue;
            Vec<u64> targets;
            u64 code = last;
            for (u64 v = 0; at + 8 * targets.size() < code && bytes_at(at + 8 * targets.size(), &v, 8);) {
                if (relative) v += at;
                if (v < first || v > last) break;
                if (relative && v > at) code = min(code, v);
                targets.push_back(v);
            }
            if (targets.empty()) continue;
            u64 end = at + 8 * targets.size();
            if (relative) relative_tables.insert(at);
            usize from = k + 1, to = from;
            while (to < f.insns.size() && f.insns[to].addr < end) ++to;
            usize pad = from;
            while (pad < to && f.insns[pad].addr < at && f.insns[pad].text == "int3") ++pad;
            if (pad < to && f.insns[pad].addr < at) continue;
            Vec<Insn> rest;
            if (to == f.insns.size() || f.insns[to].addr != end) {
                String dump;
                if (!objdump(exe, dump, end, last + 16).empty()) continue;
                for (StringView ln : Ftl::split(dump, '\n')) parse_insn(ln, rest);
                while (!rest.empty() && rest.back().addr > last) rest.pop_back();
            } else {
                rest.assign(f.insns.begin() + to, f.insns.end());
            }
            f.insns.resize(from);
            f.insns.push_back({at, ""});
            f.insns.insert(f.insns.end(), rest.begin(), rest.end());
            tables[at] = std::move(targets);
        }
    }

    String make(const String& exe, const StringSet& names, StringView header, String& error) {
        String dump;
        if (String why = objdump(exe, dump); !why.empty()) {
            error = String("-S: '") + objdump_program + "' (GNU binutils) could not be run (" + why
                + "): it decodes the machine code";
            return {};
        }
        Vec<Listed> funcs;
        bool fns_named = false;
        bool keep = false;
        for (StringView ln : Ftl::split(dump, '\n')) {
            u64 addr = 0, size = 0;
            if (usize tab = ln.find('\t'); (ln.contains(" O ") || ln.contains(" F ")) && tab != StringView::npos) {
                StringView rest = ln.substr(tab + 1);
                usize sp = rest.find(' ');
                if (sp != StringView::npos && hex(ln.substr(0, ln.find(' ')), addr) && hex(rest.substr(0, sp), size))
                    (ln.contains(" F ") ? fns : objects).push_back({addr, size, String(rest.substr(sp + 1))});
                continue;
            }
            if (usize sp = ln.find(' ');
                ln.size() > 3 && ln.back() == ':' && sp != StringView::npos && hex(ln.substr(0, sp), addr)) {
                if (!fns_named) name_functions(), fns_named = true;
                String name;
                u64 off = 0;
                keep = sym_ref(ln.substr(sp + 1, ln.size() - sp - 2), name, off) && off == 0 && names.contains(name);
                if (keep) funcs.push_back({String(fn_at(addr)), {}});
                continue;
            }
            if (keep) parse_insn(ln, funcs.back().insns);
        }
        sort(objects, [](const Object& x, const Object& y) { return x.addr < y.addr; });
        Ftl::read_regular_file(exe, image);
        for (usize k = 0; k < funcs.size(); ++k) scan_jump_tables(exe, funcs[k]);
        UnorderedSet<StringView> listed;
        for (Listed& f : funcs) {
            listed.insert(f.name);
            while (!f.insns.empty() && f.insns.back().text.starts_with("nop")) f.insns.pop_back();
        }
        for (const Listed& f : funcs)
            for (const Insn& in : f.insns) {
                u64 off = 0, target = 0;
                if (branch_target(in.text, target) && listed.contains(fn_at(target, &off)) && off != 0)
                    labels[target] = 0;
            }
        for (auto& [at, targets] : tables) {
            labels[at] = 0;
            for (u64 t : targets) labels[t] = 0;
        }
        u32 n = 0;
        for (auto& [addr, num] : labels) num = ++n;
        String out(header);
        out += "\t.text\n";
        for (const Listed& f : funcs) {
            String q = quoted(f.name);
            out += "\n\t.globl\t" + q + "\n\t.type\t" + q + ", @function\n" + q + ":\n";
            for (usize k = 0; k < f.insns.size(); ++k) {
                const Insn& in = f.insns[k];
                if (auto t = tables.find(in.addr); t != tables.end() && in.text.empty()) {
                    out += "\t.p2align 3\n.L" + std::to_string(labels[in.addr]) + ":\t# a jump table\n";
                    String base = ".L" + std::to_string(labels[in.addr]);
                    for (u64 target : t->second)
                        out += relative_tables.contains(in.addr) ? "\t.quad\t.L" + std::to_string(labels[target]) + "-" + base + "\n"
                                                                 : "\t.quad\t.L" + std::to_string(labels[target]) + "\n";
                    continue;
                }
                if (auto it = labels.find(in.addr); it != labels.end()) out += ".L" + std::to_string(it->second) + ":\n";
                StringView mn, ops;
                split(in.text, mn, ops);
                if (mn.ends_with("nop") || mn.ends_with("nopw") || mn.ends_with("nopl"))
                    out += "\t.nops\t" + std::to_string(k + 1 < f.insns.size() ? f.insns[k + 1].addr - in.addr : 1) + "\n";
                else
                    out += "\t" + rewrite(in.text) + "\n";
            }
            out += "\t.size\t" + q + ", .-" + q + "\n";
        }
        return out;
    }

    void name_functions() {
        sort(fns, [](const Object& x, const Object& y) { return x.addr < y.addr; });
        UnorderedMap<String, u32> seen;
        for (Object& f : fns)
            if (u32 k = ++seen[f.name]; k > 1) f.name += "." + std::to_string(k);
    }
    StringView fn_at(u64 a, u64* off = nullptr) const {
        auto it = std::upper_bound(fns.begin(), fns.end(), a, [](u64 v, const Object& o) { return v < o.addr; });
        if (it == fns.begin()) return {};
        --it;
        if (off) *off = a - it->addr;
        return it->name;
    }
    static void split(StringView text, StringView& mnem, StringView& ops) {
        static constexpr StringView prefixes[] = {"lock", "rep", "repz", "repnz", "repe", "repne", "notrack",
                                                  "data16", "addr32", "bnd", "cs", "ds", "es", "fs", "gs", "ss",
                                                  "xacquire", "xrelease"};
        usize end = 0;
        for (;;) {
            usize sp = text.find(' ', end);
            if (sp == StringView::npos) {
                end = text.size();
                break;
            }
            StringView word = text.substr(end, sp - end);
            bool prefix = word.starts_with("rex")
                || contains(prefixes, word);
            end = sp;
            if (!prefix) break;
            end = sp + 1;
        }
        mnem = text.substr(0, end);
        ops = text.substr(end);
        while (!ops.empty() && ops.front() == ' ') ops.remove_prefix(1);
    }
    static bool branch_target(StringView text, u64& target) {
        if (text.contains("  # ")) return false;
        StringView mnem, ops;
        split(text, mnem, ops);
        usize lt = ops.find(" <");
        return (mnem.starts_with("j") || mnem.starts_with("call") || mnem.starts_with("loop")
                || mnem.starts_with("xbegin"))
            && lt != StringView::npos && ops.back() == '>' && hex(ops.substr(0, lt), target);
    }

    String object_at(u64 a) const {
        auto it = std::upper_bound(objects.begin(), objects.end(), a, [](u64 v, const Object& o) { return v < o.addr; });
        if (it == objects.begin()) return {};
        --it;
        if (a >= it->addr + max<u64>(it->size, 1)) return {};
        return sym_text(it->name, a - it->addr);
    }

    String name_addresses(StringView ops, String* strings = nullptr) const {
        if (image.size() >= 64 && get_le<u16>(image, 16) == 3) return String(ops);
        String r;
        for (usize k = 0; k < ops.size();) {
            bool num_start = ops.substr(k).starts_with("0x") && (k == 0 || ops[k - 1] == '$' || ops[k - 1] == ',');
            if (!num_start) {
                r += ops[k++];
                continue;
            }
            usize e = k + 2;
            while (e < ops.size() && std::isxdigit(u8(ops[e]))) ++e;
            u64 v = 0;
            String sym = hex(ops.substr(k, e - k), v) && v >= 0x10000 ? object_at(v) : String();
            r += sym.empty() ? String(ops.substr(k, e - k)) : sym;
            if (String str = sym.empty() && strings && v >= 0x10000 ? string_at(v) : String(); !str.empty())
                *strings += (strings->empty() ? "" : " ") + str;
            k = e;
        }
        return r;
    }

    String rewrite(StringView text) const {
        String comment;
        if (usize h = text.find("  # "); h != StringView::npos) {
            comment = String(text.substr(h + 4));
            text = text.substr(0, h);
        }
        while (!text.empty() && text.back() == ' ') text.remove_suffix(1);
        StringView mn, ops;
        split(text, mn, ops);
        String r(mn);
        u64 target = 0;
        if (branch_target(text, target)) {
            auto it = labels.find(target);
            if (r == "jmpq" || r == "callq") r.pop_back();
            if (it != labels.end()) return r + "\t.L" + std::to_string(it->second);
            u64 off = 0;
            String fn(fn_at(target, &off));
            return r + "\t" + (fn.empty() ? String(ops.substr(0, ops.find(' '))) : sym_text(fn, off));
        }
        String strs;
        String o = name_addresses(ops, &strs);
        if (usize star = o.find("*0x"); star != String::npos && r.starts_with("jmp")) {
            usize e = o.find('(', star);
            u64 at = 0;
            if (e != String::npos && hex(StringView(o).substr(star + 1, e - star - 1), at) && tables.contains(at))
                o = o.substr(0, star + 1) + ".L" + std::to_string(labels.at(at)) + o.substr(e);
        }
        if (!comment.empty()) {
            usize sp = comment.find(' ');
            String cname;
            u64 coff = 0;
            usize rip = o.find("(%rip)");
            if (u64 at = 0; rip != String::npos && hex(StringView(comment).substr(0, sp), at) && tables.contains(at))
                comment = "x <.L" + std::to_string(labels.at(at)) + ">", sp = 1;
            u64 to = 0;
            bool text = get_le<u16>(image, 16) == 3 && mn.starts_with("lea") && hex(StringView(comment).substr(0, sp), to)
                && object_at(to).empty() && !string_at(to).empty();
            if (!text && sp != String::npos && rip != String::npos && sym_ref(StringView(comment).substr(sp + 1), cname, coff)) {
                usize b = rip;
                while (b > 0 && o[b - 1] != ',' && o[b - 1] != ' ' && o[b - 1] != '$') --b;
                o = o.substr(0, b) + sym_text(cname, coff) + o.substr(rip);
                comment.clear();
            } else {
                u64 at = 0;
                String str = hex(StringView(comment).substr(0, sp), at) ? string_at(at) : String();
                comment = str.empty() ? "0x" + comment : str;
            }
        }
        if (!strs.empty()) comment += (comment.empty() ? "" : " ") + strs;
        if (!o.empty()) r += "\t" + o;
        if (!comment.empty()) r += "\t# " + comment;
        return r;
    }
};

}
