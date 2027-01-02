// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include <algorithm>
#include <array>
#include <atomic>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <mutex>
#include <string>
#include <string_view>
#include <system_error>
#include <thread>
#include <unordered_map>
#include <utility>
#include <vector>

class PtxParts {
   public:
    template <class Work> static void on_threads(size_t count, Work& work) {
        std::vector<std::thread> helpers;
        try {
            while (helpers.size() + 1 < count) helpers.emplace_back(work);
        } catch (const std::system_error&) {}
        work();
        for (std::thread& t : helpers) t.join();
    }
    static std::string complete(std::string_view ptx) {
        std::string s;
        for (size_t at; (at = ptx.find(only_sm100)) != ptx.npos; ptx.remove_prefix(at + only_sm100.size()))
            s += ptx.substr(0, at);
        return s += ptx;
    }
    static bool split(std::string_view ptx) {
        if (ptx.size() < group_size) {
            const size_t first = ptx.find(lazy_kernel);
            const bool alone = first == ptx.npos || ptx.find(lazy_kernel, ptx.find(".entry ", first)) == ptx.npos;
            if (alone && !ptx.contains(only_sm100)) return false;
        }
        return true;
    }
    explicit PtxParts(std::string_view ptx) : large_(ptx.size() >= large_program) {
        read(ptx);
        size_t size = 0;
        for (int k = 0, group = -1; k < int(items_.size()); ++k) {
            if (!items_[size_t(k)].kernel || items_[size_t(k)].lazy) continue;
            size_t own = 0;
            for (int r : reached(k)) own += items_[size_t(r)].size;
            if (group >= 0 && size + own <= group_size) join(group, k), size += own;
            else group = k, size = own;
        }
        for (size_t k = 0; k < items_.size(); ++k) {
            if (!items_[k].kernel && !items_[k].single) continue;
            for (int r : reached(int(k)))
                if (items_[size_t(r)].single) join(int(k), r);
        }
    }
    bool launches_kernels() const { return launches_kernels_; }
    int part_of(std::string_view name) {
        auto it = index_.find(name);
        return it == index_.end() ? -1 : root(it->second);
    }
    template <class Loaded> std::vector<int> loaded_with(int part, size_t most, Loaded loaded) {
        std::vector<int> all;
        std::vector<char> seen(items_.size());
        for (size_t k = 0; k < items_.size(); ++k)
            if (items_[k].kernel && !items_[k].lazy && !std::exchange(seen[size_t(root(int(k)))], 1))
                all.push_back(root(int(k)));
        const auto first = std::ranges::find(all, part);
        if (first == all.end()) return {part};
        std::ranges::rotate(all, first);
        std::erase_if(all, loaded);
        if (large_) {
            ahead_ = part == next_in_order_ ? std::min(ahead_ * 2, most) : 1;
            next_in_order_ = ahead_ < all.size() ? all[ahead_] : -1;
            if (ahead_ < all.size()) all.resize(ahead_);
        }
        return all;
    }
    std::string signatures() const {
        std::string s(head_);
        for (const Piece& p : pieces_)
            if (items_[size_t(p.item)].kernel)
                s += p.text.substr(0, p.open), s += p.text[p.open] == '{' ? "{}\n" : ";\n";
        return s;
    }
    std::string alone(std::string_view kernel) const {
        auto it = index_.find(kernel);
        if (it == index_.end()) return {};
        std::vector<char> in(items_.size());
        for (int r : reached(it->second)) in[size_t(r)] = 1;
        return written(in);
    }
    bool has_variables(std::string_view kernel) const {
        auto it = index_.find(kernel);
        return it == index_.end() || std::ranges::any_of(reached(it->second), [&](int r) {
            return items_[size_t(r)].single;
        });
    }
    std::string text(int part) const {
        std::vector<char> in(items_.size());
        for (size_t k = 0; k < items_.size(); ++k)
            if ((items_[k].kernel || items_[k].single || int(k) == part) && root(int(k)) == part)
                for (int r : reached(int(k))) in[size_t(r)] = 1;
        std::string s = written(in);
        if (const size_t at = s.find(".target sm_100\n");
            items_[size_t(part)].lazy && at != s.npos && s.contains("tcgen05."))
            s.insert(at + 14, 1, 'a');
        return s;
    }

   private:
    static constexpr size_t large_program = 1 << 20, group_size = 32 << 10;
    static constexpr std::string_view lazy_kernel = "__ftl_lazy_", only_sm100 = "//sm_100a ",
        addresses = "\t// addresses:";
    struct Item {
        int joined = -1;
        bool kernel = false, lazy = false, function = false;
        bool single = false;
        size_t size = 0;
        std::vector<int> uses;
    };
    struct Piece {
        int item;
        std::string_view text;
        size_t open;
    };
    struct Declaration {
        std::string_view text;
        size_t open;
    };
    struct Uses {
        std::vector<int> all, single;
    };
    std::string written(const std::vector<char>& in) const {
        std::string s(head_);
        for (const Piece& p : pieces_)
            if (in[size_t(p.item)]) s += p.text, s += '\n';
        return s;
    }
    static bool word(char c) {
        using namespace std::literals;
        static constexpr auto words = [] {
            std::array<bool, 256> is{};
            constexpr auto all = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ_$"sv;
            for (const char w : all) is[size_t(w)] = true;
            return is;
        }();
        return words[static_cast<unsigned char>(c)];
    }
    int root(int k) const {
        while (items_[size_t(k)].joined >= 0) k = items_[size_t(k)].joined;
        return k;
    }
    void join(int a, int b) {
        a = root(a), b = root(b);
        if (a != b) items_[size_t(a > b ? a : b)].joined = a > b ? b : a;
    }
    std::vector<int> reached(int from) const {
        std::vector<int> all{from};
        std::vector<char> seen(items_.size());
        seen[size_t(from)] = 1;
        for (size_t k = 0; k < all.size(); ++k)
            for (int u : items_[size_t(all[k])].uses)
                if (!std::exchange(seen[size_t(u)], 1)) all.push_back(u);
        return all;
    }
    static size_t closed(std::string_view s, size_t at) {
        for (int depth = 0; (at = s.find_first_of("{}/", at)) != s.npos; ++at) {
            if (s[at] == '{') ++depth;
            else if (s[at] == '}') {
                if (!--depth) return at;
            } else if (s.substr(at, 2) == "//") at = s.find('\n', at);
            else if (s.substr(at, 2) == "/*") at = s.find("*/", at);
            if (at == s.npos) break;
        }
        return s.npos;
    }
    void read(std::string_view s) {
        size_t at = s.find(".address_size");
        at = at == s.npos ? s.size() : s.find('\n', at);
        head_ = s.substr(0, at == s.npos ? s.size() : at + 1);
        const size_t threads = large_ ? std::min(std::thread::hardware_concurrency(), 16u) : 1;
        for (const Declaration& d : declarations(s, std::min(at, s.size()), threads)) add(d.text, d.open);
        std::vector<Uses> found(pieces_.size());
        std::atomic<size_t> next = 0;
        auto work = [&] {
            for (size_t k; (k = next++) < pieces_.size();) found[k] = scan(pieces_[k]);
        };
        on_threads(threads, work);
        for (size_t k = 0; k < pieces_.size(); ++k) {
            std::vector<int>& uses = items_[size_t(pieces_[k].item)].uses;
            uses.insert(uses.end(), found[k].all.begin(), found[k].all.end());
            for (int one : found[k].single) items_[size_t(one)].single = true;
        }
    }
    std::vector<Declaration> declarations(std::string_view s, size_t at, size_t threads) {
        const size_t count = threads > 1 ? s.size() / large_program + 1 : 1;
        std::vector<size_t> starts(count + 1, s.size());
        starts[0] = at;
        std::vector<std::vector<Declaration>> found(count);
        std::vector<char> joins(count);
        std::atomic<size_t> next = 1;
        auto find_starts = [&] {
            for (size_t k; (k = next++) < count;) {
                const size_t line = s.find("\n.", std::max(at, k * large_program));
                if (line != s.npos) starts[k] = line + 1;
            }
        };
        on_threads(std::min(threads, count), find_starts);
        next = 0;
        auto read_section = [&] {
            for (size_t k; (k = next++) < count;)
                joins[k] = read_from(s, starts[k], starts[k + 1], found[k]) == starts[k + 1];
        };
        on_threads(std::min(threads, count), read_section);
        std::vector<Declaration> all;
        if (std::ranges::contains(joins, 0)) read_from(s, at, s.size(), all);
        else
            for (const auto& section : found) all.insert(all.end(), section.begin(), section.end());
        return all;
    }
    size_t read_from(std::string_view s, size_t at, size_t stop, std::vector<Declaration>& found) {
        while ((at = std::min(s.find_first_not_of(" \n", at), s.size())) < stop) {
            if (s.substr(at, only_sm100.size()) == only_sm100) {
                std::string text;
                for (; s.substr(at, only_sm100.size()) == only_sm100; at = std::min(s.find('\n', at), s.size() - 1) + 1) {
                    const size_t from = at + only_sm100.size();
                    text += s.substr(from, s.find('\n', from) - from), text += '\n';
                }
                const std::string_view plain = [&] -> std::string_view {
                    const std::lock_guard guard(uncommented_lock_);
                    return uncommented_.emplace_back(std::move(text));
                }();
                read_from(plain, 0, plain.size(), found);
                continue;
            }
            if (s.substr(at, 2) == "//") {
                if (s.substr(at).starts_with("// device runtime:")) launches_kernels_ = true;
                at = s.find('\n', at);
                continue;
            }
            size_t open = s.find_first_of("{;", at);
            const bool body = open < s.size() && s[open] == '{' && !s.substr(at, open - at).contains('=');
            size_t end = body ? closed(s, open) : s.find(';', at);
            end = end == s.npos ? s.size() : s.find('\n', end + 1);
            if (end == s.npos) end = s.size();
            found.push_back({s.substr(at, end - at), open - at});
            at = end;
        }
        return at;
    }
    void add(std::string_view text, size_t open) {
        const std::string_view head = text.substr(0, open);
        const bool kernel = head.contains(".entry "), function = !kernel && head.contains(".func ");
        size_t b = 0;
        if (kernel) b = head.find(".entry ") + 7;
        else if (function) {
            b = head.find(".func ") + 6;
            if (head[b] == '(') b = head.find(')', b) + 2;
        } else {
            b = head.find_first_of("[=");
            b = b == head.npos ? head.size() : b;
            while (b && head[b - 1] == ' ') --b;
            while (b && word(head[b - 1])) --b;
        }
        size_t e = b;
        while (e < head.size() && word(head[e])) ++e;
        auto [it, fresh] = index_.try_emplace(head.substr(b, e - b), int(items_.size()));
        if (fresh) {
            items_.emplace_back();
            lengths_[(e - b) % lengths_.size()] = true;
            shortest_ = std::clamp(e - b, size_t(1), shortest_);
        }
        Item& item = items_[size_t(it->second)];
        item.kernel |= kernel;
        item.lazy |= kernel && it->first.contains(lazy_kernel);
        item.size += text.size();
        item.function |= function;
        item.single |= !kernel && !function && (head.contains(".global ") || head.contains(".const "))
            && !text.ends_with("// const");
        pieces_.push_back({it->second, text, open});
    }
    Uses scan(const Piece& p) const {
        const Item& item = items_[size_t(p.item)];
        Uses found;
        const std::string_view t = p.text;
        const size_t passed_on = t.find(addresses), end = t.find('\n', passed_on);
        for (size_t k = 0; k + shortest_ <= t.size();) {
            size_t e = k + shortest_, b = e;
            while (b > k && word(t[b - 1])) --b;
            if (b > k) {
                k = b;
                continue;
            }
            while (e < t.size() && word(t[e])) ++e;
            const bool name = (t[k] < '0' || t[k] > '9') && (!k || (t[k - 1] != '%' && t[k - 1] != '.'));
            if (name && lengths_[(e - k) % lengths_.size()])
                if (auto it = index_.find(t.substr(k, e - k)); it != index_.end() && it->second != p.item) {
                    if (std::ranges::find(found.all, it->second) == found.all.end()) found.all.push_back(it->second);
                    if ((k > passed_on && k < end) || (!item.kernel && !item.function))
                        found.single.push_back(it->second);
                }
            k = e;
        }
        return found;
    }
    bool large_;
    std::atomic<bool> launches_kernels_ = false;
    size_t ahead_ = 1;
    int next_in_order_ = -1;
    std::string_view head_;
    std::vector<Item> items_;
    std::vector<Piece> pieces_;
    std::unordered_map<std::string_view, int> index_;
    std::array<bool, 1024> lengths_{};
    size_t shortest_ = 1024;
    std::deque<std::string> uncommented_;
    std::mutex uncommented_lock_;
};

struct PtxParameter {
    size_t offset, size;
};
struct PtxIndex {
    std::unordered_map<std::string, const char*> entries;
    static bool word(char c) {
        return (c >= '0' && c <= '9') || (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || c == '_' || c == '$';
    }
    explicit PtxIndex(const char* ptx) {
        for (const char* p = strchr(ptx, '.'); p; p = strchr(p + 1, '.')) {
            if (p[1] != 'e' || strncmp(p, ".entry ", 7)) continue;
            const char *id = p + 7, *e = id;
            while (word(*e)) ++e;
            const char* end = strchr(e, ')');
            if (end && end[1] != ';') entries.try_emplace(std::string(id, size_t(e - id)), e);
        }
    }
    static std::vector<PtxParameter> parameters(const char* entry) {
        std::vector<PtxParameter> all;
        const std::string_view text(entry, strcspn(entry, ")"));
        size_t end = 0;
        for (size_t at = 0; (at = text.find(".param ", at)) != text.npos;) {
            const std::string_view one = text.substr(at, text.find(',', at) - at);
            at += one.size();
            const size_t type = one.find_first_of("0123456789", one.find_last_of('.')), align = one.find(".align "),
                count = one.find('[');
            const size_t element = strtoul(&one[type], nullptr, 10) / 8;
            const size_t unit = align == one.npos ? element : strtoul(&one[align + 7], nullptr, 10);
            const size_t size = count == one.npos ? element : element * strtoul(&one[count + 1], nullptr, 10);
            all.push_back({(end + unit - 1) / unit * unit, size});
            end = all.back().offset + size;
        }
        return all;
    }
};
