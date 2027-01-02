// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "support/common.h"

namespace Ftl::Ptx {

class Coalescer {
   public:
    Coalescer(String& text, const u32 (&counts)[5]) : text_(text) {
        for (usize c = 0; c < 5; ++c) first_[c] = total_, total_ += counts[c] + 1;
    }
    void run() {
        if (!read() || copies_.empty()) return;
        const usize n = names_.size();
        if (n > 16000) return;
        words_ = (n + 63) / 64;
        if (!link()) return;
        find_live();
        find_neighbours();
        if (merge()) write();
    }
    bool set_sums_early() {
        if (!text_.contains("wgmma.mma_async") || !read() || !link()) return false;
        UnorderedSet<u32> sums;
        for (const Statement& x : statements_)
            if (text_of(x).contains("wgmma.mma_async"))
                for (u32 r = x.refs; r < x.last; ++r) sums.insert(refs_[r].reg);
        Vec<u32> ways(blocks_.size() + 1, 0);
        for (Vec<u32> work = {0}; !work.empty();) {
            const u32 b = take_back(work);
            for (u32 s : blocks_[b].succs)
                if (!ways[s]++) work.push_back(s);
        }
        struct Edit {
            usize begin, end;
            String text;
        };
        Vec<Edit> edits;
        for (const Block& b : blocks_) {
            if (b.succs.size() != 2 || ways[b.succs[0]] != 1 || ways[b.succs[1]] != 1) continue;
            const auto one = first_moves(blocks_[b.succs[0]], sums), two = first_moves(blocks_[b.succs[1]], sums);
            String moved;
            for (const auto& [sum, k] : one) {
                const auto other = two.find(sum);
                if (other == two.end()) continue;
                const Statement &x = statements_[k], &y = statements_[other->second];
                if (text_of(x) != text_of(y)) continue;
                moved += String(text_of(x)) + "\n\t";
                for (const Statement* s : {&x, &y})
                    edits.push_back({s->begin, text_.find_first_not_of(" \t\n", s->end), ""});
            }
            const usize branch = statements_[b.end - 1].begin;
            if (!moved.empty()) edits.push_back({branch, branch, std::move(moved)});
        }
        sort(edits, {}, &Edit::begin);
        for (const Edit& e : std::views::reverse(edits)) text_.replace(e.begin, e.end - e.begin, e.text);
        return !edits.empty();
    }

   private:
    struct Ref {
        u32 at, reg;
        u8 cls, length;
    };
    struct Statement {
        u32 begin, end;
        u32 refs, defs, last;
        bool keeps;
    };
    struct Block {
        u32 begin, end;
        Vec<u32> succs;
        bool falls = true;
    };
    struct Copy {
        u32 statement, dst, src, depth;
    };
    struct Scope {
        u32 outer;
        UnorderedMap<StringView, u32> labels;
    };
    struct Jump {
        u32 block, scope;
        StringView label;
    };
    String& text_;
    u32 first_[5] = {}, total_ = 0;
    Vec<Ref> refs_;
    Vec<Statement> statements_;
    Vec<Block> blocks_;
    Vec<Copy> copies_;
    Vec<Scope> scopes_;
    u32 scope_ = 0;
    Vec<Jump> jumps_;
    Vec<StringView> targets_;
    Vec<u32> indirect_;
    Vec<i32> dense_;
    Vec<u32> names_;
    usize words_ = 0;
    Vec<u64> in_, near_;
    Vec<Vec<u32>> members_;
    Vec<u32> leader_;

    static bool has(const u64* set, usize k) { return set[k / 64] >> (k % 64) & 1; }
    static void add(u64* set, usize k) { set[k / 64] |= u64{1} << (k % 64); }
    static void remove(u64* set, usize k) { set[k / 64] &= ~(u64{1} << (k % 64)); }
    template <class Each>
    void each_number(u32 from, u32 to, Each each) const {
        for (u32 r = from; r < to; ++r)
            if (const i32 d = dense_[refs_[r].reg]; d >= 0) each(usize(d));
    }

    StringView text_of(const Statement& x) const { return StringView(text_).substr(x.begin, x.end - x.begin); }
    UnorderedMap<u32, u32> first_moves(const Block& b, const UnorderedSet<u32>& sums) const {
        UnorderedMap<u32, u32> moves;
        UnorderedSet<u32> met;
        for (u32 k = b.begin; k < b.end; ++k) {
            const Statement& x = statements_[k];
            const bool number = !x.keeps && x.refs == x.defs && x.last == x.defs + 1
                && text_of(x).starts_with("mov.f32 %");
            if (number && sums.contains(refs_[x.defs].reg) && !met.contains(refs_[x.defs].reg))
                moves[refs_[x.defs].reg] = k;
            for (u32 r = x.refs; r < x.last; ++r) met.insert(refs_[r].reg);
        }
        return moves;
    }

    static bool space(char c) { return c == ' ' || c == '\t' || c == '\n'; }
    static bool letter(char c) { return is_ident_char(c) || c == '$'; }
    bool reg(usize at, usize end, Ref& r) const {
        usize k = at + 1;
        u8 cls = 0;
        if (k >= end) return false;
        if (text_[k] == 'r') cls = 0, ++k;
        else if (text_[k] == 'f') cls = 2, ++k;
        else if (text_[k] == 'p') cls = 4, ++k;
        else return false;
        if (cls < 4 && k < end && text_[k] == 'd') ++cls, ++k;
        u32 v = 0;
        const usize digits = k;
        while (k < end && text_[k] >= '0' && text_[k] <= '9' && k - digits < 9) v = v * 10 + u32(text_[k++] - '0');
        if (k == digits || (k < end && letter(text_[k]))) return false;
        const u32 last = cls == 4 ? total_ : first_[cls + 1];
        if (first_[cls] + v >= last) return false;
        r = {u32(at), first_[cls] + v, cls, u8(k - at)};
        return true;
    }
    static bool writes_first(StringView op) {
        static const UnorderedSet<StringView> ops = {"mov", "add", "sub", "mul", "mad", "fma", "abs", "neg", "min",
            "max", "and", "or", "xor", "not", "cnot", "shl", "shr", "cvt", "cvta", "setp", "set", "selp", "slct", "ld",
            "ldu", "rcp", "sqrt", "rsqrt", "sin", "cos", "lg2", "ex2", "div", "rem", "popc", "clz", "bfe", "bfi",
            "bfind", "brev", "fns", "prmt", "sad", "vote", "shfl", "atom", "activemask", "testp", "copysign", "mul24",
            "mad24", "addc", "subc", "madc", "tanh", "dp4a", "dp2a", "szext", "bmsk", "redux", "isspacep", "match",
            "lop3", "shf", "tex", "suld", "tld4", "txq", "suq"};
        return ops.contains(op);
    }
    static bool only_reads(StringView op) {
        return op == "st" || op == "red" || op == "bra" || op == "brx" || op == "barrier" || op == "ret" || op == "exit"
            || op == "trap" || op == "membar" || op == "fence" || op == "sust";
    }
    bool read() {
        const usize n = text_.size();
        const char* t = text_.data();
        blocks_.push_back({0, 0, {}, true});
        scopes_.push_back({0, {}});
        dense_.assign(total_, -1);
        for (usize k = 0; k < n;) {
            const char c = t[k];
            if (c == '{') scopes_.push_back({scope_, {}}), scope_ = u32(scopes_.size() - 1);
            else if (c == '}') scope_ = scopes_[scope_].outer;
            if (space(c) || c == '\r' || c == '{' || c == '}' || c == ';') {
                ++k;
                continue;
            }
            const StringView rest = StringView(text_).substr(k);
            if (rest.starts_with("//")) {
                k = min(text_.find('\n', k), n);
                continue;
            }
            if (rest.starts_with("/*")) {
                const usize end = rest.find("*/", 2);
                if (end == StringView::npos) return false;
                k += end + 2;
                continue;
            }
            if (const usize length = label_at(k)) {
                usize name = 0;
                while (letter(rest[name])) ++name;
                const u32 at = u32(statements_.size());
                blocks_.back().end = at;
                if (!scopes_[scope_].labels.try_emplace(rest.substr(0, name), u32(blocks_.size())).second) return false;
                blocks_.push_back({at, 0, {}, true});
                k += length;
                continue;
            }
            const usize end = rest.find(';');
            if (end == StringView::npos) return false;
            const StringView all = rest.substr(0, end);
            if (all.contains("//") || all.contains("/*") || !read_statement(k, k + end)) return false;
            k += end + 1;
        }
        blocks_.back().end = u32(statements_.size());
        return true;
    }
    usize label_at(usize k) const {
        const usize n = text_.size();
        usize e = k;
        while (e < n && letter(text_[e])) ++e;
        if (e == k) return 0;
        while (e < n && (text_[e] == ' ' || text_[e] == '\t')) ++e;
        return e < n && text_[e] == ':' ? e + 1 - k : 0;
    }
    bool read_directive(usize b, usize e) {
        constexpr StringView branch_targets = ".branchtargets";
        const StringView all = StringView(text_).substr(b, e - b);
        if (!all.starts_with(branch_targets)) {
            Ref r;
            for (usize k = b; k < e; ++k)
                if (text_[k] == '%' && reg(k, e, r)) return false;
            return true;
        }
        for (usize k = branch_targets.size(); k < all.size();) {
            while (k < all.size() && !letter(all[k])) ++k;
            const usize from = k;
            while (k < all.size() && letter(all[k])) ++k;
            if (k > from) targets_.push_back(all.substr(from, k - from));
        }
        return true;
    }
    void read_registers(usize from, usize to, usize end) {
        Ref r;
        for (usize k = from; k < to; ++k)
            if (text_[k] == '%' && reg(k, end, r)) refs_.push_back(r), k += r.length - 1;
    }
    bool read_statement(usize b, usize e) {
        const char* t = text_.data();
        if (t[b] == '.') return read_directive(b, e);
        Statement s{u32(b), u32(e + 1), u32(refs_.size()), 0, 0, false};
        usize k = b;
        if (t[k] == '@') {
            s.keeps = true;
            for (++k; k < e && (space(t[k]) || t[k] == '!');) ++k;
            read_registers(k, min(k + 1, e), e);
            while (k < e && !space(t[k])) ++k;
            while (k < e && space(t[k])) ++k;
        }
        const usize from = k;
        while (k < e && letter(t[k])) ++k;
        const StringView op(t + from, k - from), instruction(t + from, e - from);
        while (k < e && !space(t[k])) ++k;
        while (k < e && space(t[k])) ++k;
        const bool first = writes_first(op);
        const bool known = first || only_reads(op) || (op == "bar" && !instruction.contains(".red."));
        usize written = k;
        if (first && k < e && t[k] != '[') {
            if (t[k] == '{')
                while (written < e && t[written] != '}') ++written;
            while (written < e && t[written] != ',') ++written;
        }
        read_registers(known ? written : k, e, e);
        if (!known) s.keeps = true;
        s.defs = u32(refs_.size());
        read_registers(k, known ? written : e, e);
        s.last = u32(refs_.size());
        if (op == "mov") note_copy(s, k);
        statements_.push_back(s);
        if (op == "bra") {
            usize end = k;
            while (end < e && letter(t[end])) ++end;
            jumps_.push_back({u32(blocks_.size() - 1), scope_, StringView(t + k, end - k)});
        } else if (op == "brx") indirect_.push_back(u32(blocks_.size() - 1));
        const bool jumps = op == "bra" || op == "brx", always = !s.keeps && (jumps || op == "ret" || op == "exit");
        if (jumps || always) {
            const u32 next = u32(statements_.size());
            blocks_.back().end = next, blocks_.back().falls = !always;
            blocks_.push_back({next, 0, {}, true});
        }
        return true;
    }
    void note_copy(const Statement& s, usize operands) {
        if (s.keeps || s.defs - s.refs != 1 || s.last - s.defs != 1) return;
        const Ref &from = refs_[s.refs], &to = refs_[s.defs];
        const usize behind = to.at + to.length;
        if (from.cls != to.cls || to.at != operands || from.at + from.length + 1 != s.end || from.at < behind
            || StringView(text_).substr(behind, from.at - behind) != ", ")
            return;
        copies_.push_back({u32(statements_.size()), to.reg, from.reg, 0});
        for (u32 q : {to.reg, from.reg})
            if (dense_[q] < 0) dense_[q] = i32(names_.size()), names_.push_back(q);
    }
    const u32* place(u32 scope, StringView label) const {
        for (;; scope = scopes_[scope].outer) {
            if (auto to = scopes_[scope].labels.find(label); to != scopes_[scope].labels.end()) return &to->second;
            if (!scope) return nullptr;
        }
    }
    bool link() {
        for (usize b = 0; b + 1 < blocks_.size(); ++b)
            if (blocks_[b].falls) blocks_[b].succs.push_back(u32(b + 1));
        Vec<u32> depth(blocks_.size() + 1, 0);
        for (const auto& [b, scope, l] : jumps_) {
            const u32* to = place(scope, l);
            if (!to) return false;
            blocks_[b].succs.push_back(*to);
            if (*to <= b)
                for (usize x = *to; x <= b; ++x) ++depth[x];
        }
        for (u32 b : indirect_)
            for (StringView l : targets_) {
                const u32* to = place(0, l);
                if (!to) return false;
                blocks_[b].succs.push_back(*to);
            }
        usize b = 0;
        for (Copy& c : copies_) {
            while (blocks_[b].end <= c.statement) ++b;
            c.depth = depth[b];
        }
        return true;
    }
    void find_live() {
        const usize n = blocks_.size();
        Vec<u64> gen(n * words_, 0), kill(n * words_, 0);
        for (usize b = 0; b < n; ++b) {
            u64 *read = &gen[b * words_], *written = &kill[b * words_];
            const auto note_read = [&](usize d) {
                if (!has(written, d)) add(read, d);
            };
            for (u32 s = blocks_[b].begin; s < blocks_[b].end; ++s) {
                const Statement& x = statements_[s];
                each_number(x.refs, x.defs, note_read);
                if (x.keeps) each_number(x.defs, x.last, note_read);
                else each_number(x.defs, x.last, [&](usize d) { add(written, d); });
            }
        }
        in_ = gen;
        for (bool more = true; more;) {
            more = false;
            for (usize b = n; b-- > 0;)
                for (u32 s : blocks_[b].succs)
                    for (usize w = 0; w < words_; ++w) {
                        const u64 v = in_[b * words_ + w] | (in_[s * words_ + w] & ~kill[b * words_ + w]);
                        more |= v != in_[b * words_ + w], in_[b * words_ + w] = v;
                    }
        }
    }
    void find_neighbours() {
        const usize n = names_.size();
        near_.assign(n * words_, 0), members_.resize(n);
        leader_.resize(n);
        for (usize k = 0; k < n; ++k) leader_[k] = u32(k), members_[k] = {u32(k)};
        Vec<u64> now(words_);
        usize c = copies_.size();
        for (usize b = blocks_.size(); b-- > 0;) {
            std::fill(now.begin(), now.end(), 0);
            for (u32 s : blocks_[b].succs)
                for (usize w = 0; w < words_; ++w) now[w] |= in_[s * words_ + w];
            for (u32 s = blocks_[b].end; s-- > blocks_[b].begin;) {
                const Statement& x = statements_[s];
                while (c && copies_[c - 1].statement > s) --c;
                const i32 same = c && copies_[c - 1].statement == s ? dense_[copies_[c - 1].src] : -1;
                each_number(x.defs, x.last, [&](usize d) {
                    u64* row = &near_[d * words_];
                    const bool parted = same >= 0 && has(row, usize(same));
                    for (usize w = 0; w < words_; ++w) row[w] |= now[w];
                    if (same >= 0 && !parted) remove(row, usize(same));
                    each_number(x.defs, x.last, [&](usize other) { add(row, other); });
                    remove(row, d);
                });
                if (!x.keeps) each_number(x.defs, x.last, [&](usize d) { remove(now.data(), d); });
                each_number(x.refs, x.keeps ? x.last : x.defs, [&](usize d) { add(now.data(), d); });
            }
        }
    }
    u32 find(u32 k) {
        while (leader_[k] != k) k = leader_[k] = leader_[leader_[k]];
        return k;
    }
    bool merge() {
        Vec<const Copy*> order;
        for (const Copy& c : copies_) order.push_back(&c);
        stable_sort(order, [](const Copy* a, const Copy* b) { return a->depth > b->depth; });
        bool any = false;
        for (const Copy* c : order) {
            const usize a = find(u32(dense_[c->dst])), b = find(u32(dense_[c->src]));
            if (a == b) {
                any = true;
                continue;
            }
            const auto meets = [&](usize x, usize y) {
                return any_of(members_[y], [&](u32 m) { return has(&near_[x * words_], m); });
            };
            if (meets(a, b) || meets(b, a)) continue;
            for (usize w = 0; w < words_; ++w) near_[a * words_ + w] |= near_[b * words_ + w];
            members_[a].insert(members_[a].end(), members_[b].begin(), members_[b].end());
            leader_[b] = u32(a), any = true;
        }
        return any;
    }
    void write() {
        String out;
        Vec<Ref> order;
        out.reserve(text_.size());
        usize from = 0, c = 0;
        static constexpr const char* prefix[] = {"%r", "%rd", "%f", "%fd", "%p"};
        for (u32 s = 0; s < statements_.size(); ++s) {
            const Statement& x = statements_[s];
            while (c < copies_.size() && copies_[c].statement < s) ++c;
            const bool copy = c < copies_.size() && copies_[c].statement == s;
            if (copy && find(u32(dense_[copies_[c].dst])) == find(u32(dense_[copies_[c].src]))) {
                usize b = x.begin, e = x.end;
                while (b > from && (text_[b - 1] == '\t' || text_[b - 1] == ' ')) --b;
                if (e < text_.size() && text_[e] == '\n' && (b == 0 || text_[b - 1] == '\n')) ++e;
                out.append(text_, from, b - from), from = e;
                continue;
            }
            order.clear();
            for (u32 r = x.refs; r < x.last; ++r)
                if (dense_[refs_[r].reg] >= 0) order.push_back(refs_[r]);
            if (order.empty()) continue;
            sort(order, {}, &Ref::at);
            u32 before = ~0u;
            for (const Ref& r : order) {
                if (r.at == before) continue;
                before = r.at;
                out.append(text_, from, r.at - from);
                out += prefix[r.cls], out += std::to_string(names_[find(u32(dense_[r.reg]))] - first_[r.cls]);
                from = r.at + r.length;
            }
        }
        out.append(text_, from, text_.size() - from);
        text_ = std::move(out);
    }
};

}
