// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "support/common.h"

namespace Ftl::Ptx {

class HalfRegisters {
   public:
    HalfRegisters(String& text, u32 count)
        : text_(text), parent_(count + 1), bad_(count + 1, 0), wanted_(count + 1, 0) {
        for (u32 k = 0; k <= count; ++k) parent_[k] = k;
    }
    bool run() {
        if (!text_.contains(", _}, %r")) return false;
        each([&](StringView s, usize) { look(s); });
        for (u32 k = 0; k < parent_.size(); ++k) bad_[find(k)] |= bad_[k], wanted_[find(k)] |= wanted_[k];
        bool any = false;
        for (u32 k = 0; k < parent_.size(); ++k) any |= half(k);
        if (!any) return false;
        String out;
        out.reserve(text_.size() + 64);
        usize done = 0;
        each([&](StringView s, usize at) {
            if (!has_half(s)) return;
            out.append(text_, done, at - done), done = at + s.size();
            out += with_halves(String(s));
        });
        out.append(text_, done, text_.size() - done);
        text_ = std::move(out);
        return true;
    }

   private:
    String& text_;
    Vec<u32> parent_;
    Vec<u8> bad_, wanted_;

    u32 find(u32 k) {
        while (parent_[k] != k) k = parent_[k] = parent_[parent_[k]];
        return k;
    }
    bool half(u32 k) { return k < parent_.size() && !bad_[find(k)] && wanted_[find(k)]; }
    bool has_half(StringView s) {
        u32 r = 0;
        for (usize p = s.find("%r"); p != StringView::npos; p = s.find("%r", p + 2))
            if (number(s, p, r) != p && half(r)) return true;
        return false;
    }
    String with_halves(String t) {
        constexpr StringView move = "mov.b32 ", choice = "selp.b32 ";
        const usize op = t.find_first_not_of(" \t"), mov = t.find(move, op);
        const bool low = lower_half(StringView(t).substr(op)), high = upper_half(StringView(t).substr(op));
        if (mov != String::npos) {
            const usize to = mov + move.size();
            if (t[to] == '{') {
                const usize comma = t.find(", _}", to);
                t = t.substr(0, mov) + "mov.b16 " + t.substr(to + 1, comma - to - 1) + t.substr(comma + 4);
            } else if (const usize list = t.find(", {", to); list != String::npos) {
                const usize x = list + 3;
                t = t.substr(0, list + 2) + t.substr(x, t.find(',', x) - x), t.replace(mov, 7, "mov.b16");
            } else {
                t.replace(mov, 7, "mov.b16");
                const usize from = t.find(", ", to) + 2;
                if (t[from] != '%')
                    t = t.substr(0, from) + std::to_string(i16(strtoll(t.c_str() + from, nullptr, 0)));
            }
        } else if (low || high) {
            const usize to = t.find("%r", op), comma = t.find(',', to), next = t.find(',', comma + 1);
            const String name = t.substr(to, comma - to);
            t = t.substr(0, op) + "mov.b32 " + (low ? "{" + name + ", _}" : "{_, " + name + "}")
                + t.substr(comma, next - comma);
        } else if (const usize at = t.find(choice, op); at != String::npos) t.replace(at, 8, "selp.b16");
        for (usize p = t.find("%r"); p != String::npos; p = t.find("%r", p + 2)) {
            u32 r = 0;
            if (number(t, p, r) != p && half(r)) t[p + 1] = 'h';
        }
        return t;
    }
    static bool lower_half(StringView s) {
        return (s.starts_with("and.b32 %r") && s.ends_with(", 65535"))
            || (s.starts_with("bfe.u32 %r") && s.ends_with(", 0, 16"));
    }
    static bool upper_half(StringView s) { return s.starts_with("shr.u32 %r") && s.ends_with(", 16"); }
    template <class F>
    void each(F f) {
        for (usize k = 0; k < text_.size();) {
            usize e = text_.find_first_of(";{\n:", k);
            if (e == String::npos) return;
            if (text_[e] == '{' && text_.find_first_not_of(" \t", k) != e) {
                e = text_.find(';', e);
                if (e == String::npos) return;
            }
            const StringView s = StringView(text_).substr(k, e - k);
            if (text_[e] == ';') f(s, k);
            else if (text_[e] == '\n') keep_whole(s);
            k = e + 1;
        }
    }
    usize number(StringView s, usize p, u32& r) const {
        usize k = p + 2;
        r = 0;
        while (k < s.size() && s[k] >= '0' && s[k] <= '9' && k < p + 11) r = r * 10 + u32(s[k++] - '0');
        return k == p + 2 || r >= parent_.size() || (k < s.size() && (is_ident_char(s[k]) || s[k] == '$')) ? p : k;
    }
    void keep_whole(StringView s) {
        u32 r = 0;
        for (usize p = s.find("%r"); p != StringView::npos; p = s.find("%r", p + 2))
            if (number(s, p, r) != p) bad_[r] = 1;
    }
    struct Narrow {
        usize from = 0, to = 0;
        bool wanted = false;
    };
    static Narrow narrow_part(StringView t, StringView op) {
        if (op == "selp.b32") return {0, t.size()};
        if (lower_half(t) || upper_half(t)) return {0, t.find(',')};
        if (op == "mov.b32") return narrow_part_of_move(t);
        const bool loads = op.starts_with("ld.") || op.starts_with("ldu.");
        const bool of_half = op.ends_with(".u16") || op.ends_with(".b16");
        if ((!loads && !op.starts_with("st.")) || !of_half || op.contains(".param")) return {};
        const usize open = t.find('['), close = t.find(']');
        if (open == StringView::npos || close == StringView::npos) return {};
        return loads ? Narrow{0, open} : Narrow{close, t.size()};
    }
    static Narrow narrow_part_of_move(StringView t) {
        const StringView operands = t.substr(StringView("mov.b32 ").size());
        const Narrow all = {0, t.size()};
        if (operands.starts_with('{')) {
            const usize comma = operands.find(", _}, %r");
            const bool one = comma != StringView::npos && !operands.substr(1, comma - 1).contains(',');
            return one ? Narrow{0, t.size(), true} : Narrow{};
        }
        if (!operands.starts_with("%r")) return {};
        if (const usize list = operands.find(", {"); list != StringView::npos) {
            const bool zero_above = operands.ends_with(", 0}") && std::ranges::count(operands, ',') == 2;
            return zero_above && operands[list + 3] != '%' ? all : Narrow{};
        }
        const usize comma = operands.find(", ");
        if (comma == StringView::npos) return {};
        const StringView from = operands.substr(comma + 2);
        const bool integer = from[0] == '-' || (from[0] >= '0' && from[0] <= '9');
        const bool plain = from.find_first_of("fFdDxX_ ") == StringView::npos;
        return plain && (integer || from.starts_with("%r")) ? all : Narrow{};
    }
    void look(StringView s) {
        if (!s.contains("%r")) return;
        usize b = s.find_first_not_of(" \t{}");
        if (b == StringView::npos) return;
        if (s[b] == '@') b = s.find_first_not_of(' ', s.find(' ', b));
        const StringView t = s.substr(b);
        const Narrow narrow = narrow_part(t, t.substr(0, t.find(' ')));
        constexpr u32 none = ~0u;
        u32 r = 0, first = none;
        for (usize p = t.find("%r"); p != StringView::npos; p = t.find("%r", p + 2)) {
            if (number(t, p, r) == p) continue;
            if (p < narrow.from || p >= narrow.to) {
                bad_[r] = 1;
                continue;
            }
            wanted_[r] |= narrow.wanted;
            if (first == none) first = r;
            else parent_[find(r)] = find(first);
        }
    }
};

}
