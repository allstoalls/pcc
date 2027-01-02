// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <elf.h>
#include <fcntl.h>
#include <map>
#include <string>
#include <sys/stat.h>
#include <sys/wait.h>
#include <unistd.h>
#include <unordered_map>
#include <unordered_set>
#include <vector>
using i8 = int8_t;
using i32 = int32_t;
using u8 = uint8_t;
using u16 = uint16_t;
using u32 = uint32_t;
using u64 = uint64_t;
using i64 = int64_t;
using usize = size_t;
using uptr = uintptr_t;
using std::vector;

[[noreturn]] static void fail(const char* what, const char* more = "") {
    fprintf(stderr, "layout: %s%s\n", what, more);
    exit(1);
}

static vector<u8> read(const char* name) {
    FILE* f = fopen(name, "rb");
    if (!f) fail("cannot read ", name);
    vector<u8> r;
    for (u8 part[1 << 16]; usize n = fread(part, 1, sizeof part, f);) r.insert(r.end(), part, part + n);
    fclose(f);
    return r;
}

static void write(const char* name, const void* p, usize n) {
    FILE* f = fopen(name, "wb");
    if (!f || fwrite(p, 1, n, f) != n || fclose(f)) fail("cannot write ", name);
}

static vector<u8> file;
static vector<Elf64_Phdr> segments;
static u64 text_at, text_end, base, image_end;
static bool in_text(u64 a) { return a >= text_at && a < text_end; }
static u8* at(u64 a) { return file.data() + (a - base); }
template <class T> static T get(const void* p) {
    T v;
    memcpy(&v, p, sizeof v);
    return v;
}

static void set32(u64 a, i64 v) {
    auto x = i32(v);
    memcpy(at(a), &x, 4);
}

constexpr u64 new_code = 0x2000000, counters = 0x10000000;

enum Kind : u8 { Plain, Jcc, Jmp, Call, End, Table, CallTable };

struct Ins {
    u8 size = 0, rip = 0, address = 0,
       immediate = 0;
    Kind kind = Plain;
    u64 target = 0;
};

static bool among(u8 op, std::initializer_list<u8> ops) { return std::find(ops.begin(), ops.end(), op) != ops.end(); }

static bool decode(u64 addr, Ins& r) {
    const u8 *s = at(addr), *p = s;
    bool half = false, wide = false, vex = false;
    for (; among(*p, {0x66, 0xf0, 0xf2, 0xf3, 0x64, 0x65, 0x2e, 0x3e}); ++p) half |= *p == 0x66;
    if ((*p & 0xf0) == 0x40) wide = *p++ & 8;
    int map = 0;
    if (*p == 0x62) return false;
    if (*p == 0xc5 || *p == 0xc4) {
        vex = true;
        map = *p == 0xc5 ? 1 : p[1] & 31;
        p += *p == 0xc5 ? 2 : 3;
    } else if (*p == 0x0f) {
        map = p[1] == 0x38 ? 2 : p[1] == 0x3a ? 3 : 1;
        p += map == 1 ? 1 : 2;
    }
    u8 op = *p++, low = op & 7;
    bool modrm = true;
    int imm = map == 3, z = half ? 2 : 4;
    if (map == 0) {
        bool sum = op < 0x40;
        if ((sum && low > 5) || (op >= 0xa0 && op <= 0xa3) || (op >= 0xe0 && op <= 0xe7) || (op >= 0xec && op <= 0xef)
            || among(op, {0x60, 0x61, 0x82, 0x9a, 0xc8, 0xca, 0xea, 0xd6}))
            return false;
        modrm = (sum && low < 4) || (op & 0xf0) == 0x80 || (op >= 0xd0 && op <= 0xd3) || (op >= 0xd8 && op <= 0xdf)
            || among(op, {0x63, 0x69, 0x6b, 0xc0, 0xc1, 0xc6, 0xc7, 0xf6, 0xf7, 0xfe, 0xff});
        if ((sum && low == 4) || (op >= 0xb0 && op <= 0xb7)
            || among(op, {0x6a, 0x6b, 0x80, 0x83, 0xa8, 0xc0, 0xc1, 0xc6, 0xcd}))
            imm = 1;
        if ((sum && low == 5) || among(op, {0x68, 0x69, 0x81, 0xa9, 0xc7})) imm = z;
        if (op >= 0xb8 && op <= 0xbf) imm = wide ? 8 : z;
        if ((op == 0xf6 || op == 0xf7) && ((*p >> 3) & 7) < 2) imm = op == 0xf6 ? 1 : z;
        if (op == 0xc2) imm = 2;
        if (op >= 0x70 && op <= 0x7f) r.kind = Jcc, imm = 1;
        if (op == 0xeb || op == 0xe9) r.kind = Jmp, imm = op == 0xeb ? 1 : 4;
        if (op == 0xe8) r.kind = Call, imm = 4;
        if (among(op, {0xc2, 0xc3, 0xcc, 0xf4})) r.kind = End;
        if (int way = (*p >> 3) & 7; op == 0xff && (way == 2 || way == 4)) {
            bool table = (*p & 0xc7) == 4 && (p[1] & 0xc7) == 0xc5;
            r.kind = way == 2 ? table ? CallTable : Plain : table ? Table : End;
        }
    } else if (map == 1) {
        bool jump = !vex && (op & 0xf0) == 0x80;
        modrm = !jump && !(op >= 0xc8 && op <= 0xcf) && !among(op, {0x05, 0x0b, 0x31, 0x77, 0xa2});
        if ((op >= 0x70 && op <= 0x73) || among(op, {0xa4, 0xac, 0xba, 0xc2, 0xc4, 0xc5, 0xc6})) imm = 1;
        if (jump) r.kind = Jcc, imm = 4;
        if (op == 0x0b) r.kind = End;
    }
    if (modrm) {
        u8 m = *p++, mod = m >> 6;
        bool sib = mod != 3 && (m & 7) == 4, plain = sib && mod == 0 && (*p & 7) == 5;
        p += sib;
        if (mod == 0 && !sib && (m & 7) == 5) r.rip = u8(p - s), p += 4;
        else if (mod == 2 || plain) r.address = u8(p - s), p += 4;
        else if (mod == 1) p++;
    }
    const u8* number = p;
    p += imm;
    r.size = u8(p - s);
    if (r.kind == Jcc || r.kind == Jmp || r.kind == Call)
        r.target = addr + r.size + u64(imm == 1 ? i64(i8(*number)) : i64(get<i32>(number)));
    else {
        if (r.rip) r.target = addr + r.size + u64(i64(get<i32>(s + r.rip)));
        if (r.kind == Table || r.kind == CallTable) r.target = get<u32>(s + r.address);
        if (imm == 4) r.immediate = u8(number - s);
    }
    return r.size <= 15 && addr + r.size <= text_end;
}

struct Block {
    u64 from, end = 0, last = 0;
    Ins ins;
    int function = -1, fall = -1, jump = -1;
    bool moves = false;
    u64 to = 0, count = 0, fell = 0;
};

struct Function {
    u64 from, hash = 0;
    int first = 0, blocks = 0;
};

static vector<Ins> code;
static vector<Block> blocks;
static vector<Function> functions;
static std::unordered_map<u64, vector<u64>> tables;
static std::unordered_map<u64, int> block_at;
static Ins& ins_at(u64 a) { return code[a - text_at]; }

static int find(u64 a) {
    auto i = block_at.find(a);
    return i == block_at.end() ? -1 : i->second;
}

static u64 hash_of(const Function& f) {
    u64 h = 0xcbf29ce484222325;
    auto add = [&](u64 v) { h = (h ^ v) * 0x100000001b3, h ^= h >> 29; };
    for (int b = f.first; b < f.first + f.blocks; ++b) {
        add(blocks[b].from - f.from);
        for (u64 a = blocks[b].from; a < blocks[b].end;) {
            auto& i = ins_at(a);
            u8 text[16] = {};
            memcpy(text, at(a), i.size);
            auto hide = [&](int where) {
                auto v = get<u32>(text + where);
                if (v >= base && v < image_end) memset(text + where, 0, 4);
            };
            if (i.rip) memset(text + i.rip, 0, 4);
            if (i.address) hide(i.address);
            if (i.immediate) hide(i.immediate);
            if (i.kind == Call
                || (i.size > 4 && (i.kind == Jmp || i.kind == Jcc)
                    && (i.target < f.from || i.target > f.from + (1 << 20))))
                memset(text + i.size - 4, 0, 4);
            add(get<u64>(text));
            add(get<u64>(text + 8));
            a += i.size;
        }
    }
    return h;
}

static void load_file(const char* name) {
    file = read(name);
    auto head = get<Elf64_Ehdr>(file.data());
    if (memcmp(head.e_ident, ELFMAG, 4) || head.e_machine != EM_X86_64 || head.e_type != ET_EXEC)
        fail("not a program that this can work with: ", name);
    for (int i = 0; i < head.e_phnum; ++i)
        segments.push_back(get<Elf64_Phdr>(file.data() + head.e_phoff + usize(i) * sizeof(Elf64_Phdr)));
}

static void load(const char* name) {
    load_file(name);
    auto entry = get<Elf64_Ehdr>(file.data()).e_entry;
    for (auto& p : segments) {
        if (p.p_type != PT_LOAD) continue;
        image_end = std::max(image_end, p.p_vaddr + p.p_memsz);
        if (p.p_vaddr == new_code) fail("this has been through here already: ", name);
        if (p.p_flags & PF_X)
            text_at = entry & ~u64(63), text_end = p.p_vaddr + p.p_filesz, base = p.p_vaddr - p.p_offset;
    }
    code.resize(text_end - text_at);
    std::unordered_set<u64> starts, leads;
    vector<u64> todo;
    auto start = [&](u64 a) {
        if (in_text(a) && a % 16 == 0 && starts.insert(a).second) todo.push_back(a);
    };
    start(entry);
    while (!todo.empty()) {
        u64 a = todo.back();
        todo.pop_back();
        Ins i;
        if (!in_text(a) || ins_at(a).size || !decode(a, i)) continue;
        ins_at(a) = i;
        auto lead = [&](u64 to) { leads.insert(to), todo.push_back(to); };
        if (i.kind == Call) start(i.target);
        if (i.kind == Jcc || i.kind == Jmp) lead(i.target);
        if ((i.kind == Table || i.kind == CallTable) && in_text(i.target)) {
            bool of_switch = i.kind == Table && i.target - a < 16;
            u64 stop = text_end;
            auto& table = tables[i.target];
            table.clear();
            for (u64 e = i.target; e < stop; e += 8) {
                auto to = get<u64>(at(e));
                if (!in_text(to)) break;
                if (to > i.target) stop = std::min(stop, to);
                table.push_back(to);
                of_switch ? lead(to) : start(to);
            }
        }
        if (i.kind == Plain || i.kind == Call || i.kind == CallTable) todo.push_back(a + i.size);
        if (i.kind == Jcc) lead(a + i.size);
        if (i.kind == Call || i.kind == CallTable) leads.insert(a + i.size);
    }
    for (u64 a = text_at; a < text_end; ++a) {
        auto& i = ins_at(a);
        if (!i.size || (!blocks.empty() && a < blocks.back().end))
            continue;
        bool first = starts.contains(a);
        if (blocks.empty() || a != blocks.back().end || leads.contains(a) || first) {
            if (first || functions.empty()) functions.push_back({a, 0, int(blocks.size())});
            block_at[a] = int(blocks.size());
            blocks.push_back({.from = a, .function = int(functions.size()) - 1});
            functions.back().blocks++;
        }
        auto& b = blocks.back();
        b.last = a, b.ins = i, b.end = a + i.size;
    }
    for (auto& b : blocks) {
        if (b.ins.kind != Jmp && b.ins.kind != End && b.ins.kind != Table) b.fall = find(b.end);
        if (b.ins.kind == Jmp || b.ins.kind == Jcc) b.jump = find(b.ins.target);
    }
    for (auto& f : functions) f.hash = hash_of(f);
}

struct Emitter {
    const vector<int>& order;
    bool counting;
    vector<u8> out;
    vector<char> is_short, fits;
    u64 here() const { return new_code + out.size(); }
    void put(const void* p, usize n) {
        out.insert(out.end(), static_cast<const u8*>(p), static_cast<const u8*>(p) + n);
    }
    void put32(u64 v) { put(&v, 4); }
    static u64 moved(u64 a) {
        int b = find(a);
        return b >= 0 && blocks[b].moves ? blocks[b].to : a;
    }
    void jump(int condition, u64 old, usize which) {
        u64 to = moved(old);
        auto far = i64(to - (here() + 2));
        fits[which] = far >= -128 && far <= 127;
        if (is_short[which]) {
            u8 b[] = {u8(condition < 0 ? 0xeb : 0x70 | condition), u8(far)};
            return put(b, 2);
        }
        u8 b[] = {0x0f, u8(0x80 | condition)}, always = 0xe9;
        condition < 0 ? put(&always, 1) : put(b, 2);
        put32(to - (here() + 4));
    }
    void count(u64 which) {
        u64 counter = counters + 8 + 8 * which, save = counters;
        auto absolute = [&](u8 op, u64 a) {
            u8 b[] = {0x48, op, 0x04, 0x25};
            put(b, 4), put32(a);
        };
        absolute(0x89, save), absolute(0x8b, counter);
        put("\x48\x8d\x40\x01", 4);
        absolute(0x89, counter), absolute(0x8b, save);
    }
    void block(int index, int next) {
        auto& b = blocks[index];
        if (counting) count(u64(index) * 2);
        for (u64 a = b.from; a < b.end;) {
            auto& i = ins_at(a);
            const u8* text = at(a);
            usize which = usize(index) * 2;
            if (i.kind == Jcc) {
                int condition = text[i.size == 2 ? 0 : i.size - 5] & 15;
                if (!counting && b.jump >= 0 && b.jump == next) jump(condition ^ 1, b.end, which);
                else {
                    jump(condition, i.target, which);
                    if (counting) count(u64(index) * 2 + 1);
                    if (b.fall < 0 || b.fall != next) jump(-1, b.end, which + 1);
                }
            } else if (i.kind == Jmp) {
                if (b.jump < 0 || b.jump != next) jump(-1, i.target, which);
            } else if (i.kind == Call) {
                put(text, 1);
                put32(moved(i.target) - (here() + 4));
            } else if (i.rip) {
                put(text, i.rip);
                put32(i.target - (here() - i.rip + i.size));
                put(text + i.rip + 4, usize(i.size - i.rip - 4));
            } else put(text, i.size);
            a += i.size;
            if (a == b.end && (i.kind == Plain || i.kind == Call || i.kind == CallTable)
                && (b.fall < 0 || b.fall != next))
                jump(-1, b.end, which + 1);
        }
    }
    void all() {
        is_short.resize(blocks.size() * 2), fits = is_short;
        for (int b : order) blocks[b].moves = true, blocks[b].to = new_code;
        for (bool settled = false; !settled;) {
            settled = true;
            out.clear();
            for (usize k = 0; k < order.size(); ++k) {
                auto& b = blocks[order[k]];
                if (b.to != here()) settled = false, b.to = here();
                block(order[k], k + 1 < order.size() ? order[k + 1] : -1);
            }
            if (settled && fits != is_short) settled = false, is_short = fits;
        }
    }
};

static void emit(const vector<int>& order, bool counting, const char* name) {
    Emitter e{order, counting};
    e.all();
    for (auto& b : blocks)
        if (!b.moves)
            for (u64 a = b.from; a < b.end;) {
                auto& i = ins_at(a);
                if ((i.kind == Jcc || i.kind == Jmp || i.kind == Call) && i.size >= 5)
                    set32(a + i.size - 4, i64(e.moved(i.target) - (a + i.size)));
                a += i.size;
            }
    for (auto& [a, targets] : tables)
        for (usize k = 0; k < targets.size(); ++k) {
            u64 to = e.moved(targets[k]);
            memcpy(at(a + 8 * k), &to, 8);
        }
    for (auto& b : blocks)
        if (b.moves && !counting && b.end - b.from >= 5)
            *at(b.from) = 0xe9, set32(b.from + 1, i64(b.to - (b.from + 5)));
    file.resize((file.size() + 4095) & ~usize(4095));
    auto after = std::find_if(segments.begin(), segments.end(), [](auto& p) { return p.p_type != PT_LOAD; });
    if (counting)
        after = segments.insert(after, {PT_LOAD, PF_R | PF_W, 0, counters, counters, 0, 16 * blocks.size() + 8, 4096});
    segments.insert(after, {PT_LOAD, PF_R | PF_X, file.size(), new_code, new_code, e.out.size(), e.out.size(), 4096});
    file.insert(file.end(), e.out.begin(), e.out.end());
    file.resize((file.size() + 7) & ~usize(7));
    auto head = get<Elf64_Ehdr>(file.data());
    head.e_entry = e.moved(head.e_entry);
    head.e_phoff = file.size();
    head.e_phnum = u16(segments.size());
    auto p = reinterpret_cast<u8*>(segments.data());
    file.insert(file.end(), p, p + segments.size() * sizeof(Elf64_Phdr));
    memcpy(file.data(), &head, sizeof head);
    write(name, file.data(), file.size());
    chmod(name, 0755);
    printf("layout: %zu of %zu blocks, %zu KB\n", order.size(), blocks.size(), e.out.size() >> 10);
}

static void ptrace(int request, int process, long data) { syscall(101, request, process, 0, data); }
constexpr int trace_me = 0, continue_ = 7, set_options = 0x4200, stop_at_exit = 0x40, at_exit = 6;
static int run(char** argv) {
    int child = fork();
    if (!child) {
        ptrace(trace_me, 0, 0);
        execv(argv[1], argv + 1);
        _exit(127);
    }
    for (int status; waitpid(child, &status, 0) == child && !WIFEXITED(status) && !WIFSIGNALED(status);) {
        int signal = WSTOPSIG(status);
        if (status >> 8 == (SIGTRAP | (at_exit << 8))) {
            load_file(argv[1]);
            usize n = 0;
            for (auto& p : segments)
                if (p.p_vaddr == counters) n = p.p_memsz / 8 - 1;
            if (!n) fail("not a counting program: ", argv[1]);
            vector<u64> now(n), old(n);
            int memory = open(("/proc/" + std::to_string(child) + "/mem").c_str(), O_RDONLY);
            if (pread(memory, now.data(), n * 8, off_t(counters + 8)) != ssize_t(n * 8))
                fail("cannot read the counters");
            close(memory);
            if (!access(argv[0], R_OK))
                if (auto before = read(argv[0]); before.size() == n * 8) memcpy(old.data(), before.data(), n * 8);
            u64 total = 1;
            for (u64 v : now) total += v;
            for (usize i = 0; i < n; ++i)
                old[i] += now[i] ? u64(double(now[i]) * 1e10 / double(total)) + 1 : 0;
            write(argv[0], old.data(), n * 8);
        }
        if (signal == SIGTRAP) ptrace(set_options, child, stop_at_exit), signal = 0;
        ptrace(continue_, child, signal);
    }
    return 0;
}

struct Edge {
    int from, to;
    u64 n;
};

static void forget_rare_blocks() {
    std::map<u64, u64> work;
    u64 all = 0, rest = 0;
    for (auto& b : blocks) work[b.count] += b.count * (b.end - b.from), all += b.count * (b.end - b.from);
    u64 least = 0;
    for (auto& [count, bytes] : work) {
        if ((rest += bytes) > u64(double(all) * 1e-3)) break;
        least = count;
    }
    for (auto& b : blocks)
        if (b.count <= least) b.count = b.fell = 0;
}

static vector<int> best() {
    int n = int(blocks.size());
    vector<Edge> edges;
    auto hot = [](int b) { return b >= 0 && blocks[b].count; };
    auto edge = [&](int from, int to, u64 times) {
        if (hot(from) && hot(to) && times) edges.push_back({from, to, times});
    };
    for (int i = 0; i < n; ++i) {
        auto& b = blocks[i];
        if (!b.count) continue;
        if (b.ins.kind == Jcc) edge(i, b.jump, b.count - std::min(b.count, b.fell)), edge(i, b.fall, b.fell);
        else if (b.ins.kind == Jmp) edge(i, b.jump, b.count);
        else if (b.fall >= 0) edge(i, b.fall, std::min(b.count, blocks[b.fall].count));
        if (auto t = tables.find(b.ins.target); b.ins.kind == Table && t != tables.end()) {
            auto to = t->second;
            std::sort(to.begin(), to.end());
            to.erase(std::unique(to.begin(), to.end()), to.end());
            double all =
                1;
            for (u64 a : to)
                if (find(a) >= 0) all += double(blocks[find(a)].count);
            for (u64 a : to)
                if (find(a) >= 0) edge(i, find(a), u64(double(b.count) * double(blocks[find(a)].count) / all));
        }
    }
    std::stable_sort(edges.begin(), edges.end(), [](auto& a, auto& b) { return a.n > b.n; });
    vector<int> chain_of(n);
    vector<vector<int>> chains(n);
    for (int i = 0; i < n; ++i) chain_of[i] = i, chains[i] = {i};
    for (auto& e : edges) {
        int a = chain_of[e.from], b = chain_of[e.to];
        if (a == b || chains[a].back() != e.from || chains[b].front() != e.to) continue;
        if (e.n * 10 < std::max(blocks[e.from].count, blocks[e.to].count) * 3) continue;
        for (int x : chains[b]) chain_of[x] = a;
        chains[a].insert(chains[a].end(), chains[b].begin(), chains[b].end());
        chains[b].clear();
    }
    struct Cluster {
        vector<int> chains;
        u64 bytes = 0, work = 0;
        double density() const { return double(work) / double(bytes + 1); }
    };
    vector<Cluster> clusters(n);
    vector<int> cluster_of(n), order;
    vector<std::map<int, u64>> callers(n);
    auto calls = [&](int from, int to, u64 times) {
        if (hot(to) && chain_of[from] != chain_of[to]) callers[chain_of[to]][chain_of[from]] += times;
    };
    for (auto& e : edges) calls(e.from, e.to, e.n);
    for (int i = 0; i < n; ++i) {
        auto& b = blocks[i];
        if (!b.count) continue;
        if (b.ins.kind == Call) calls(i, find(b.ins.target), b.count);
        int c = cluster_of[i] = chain_of[i];
        if (clusters[c].chains.empty()) clusters[c].chains = {c}, order.push_back(c);
        clusters[c].bytes += b.end - b.from;
        clusters[c].work += b.count * (b.end - b.from);
    }
    auto denser = [&](int a, int b) {
        double x = clusters[a].density(), y = clusters[b].density();
        return x != y ? x > y : a < b;
    };
    std::sort(order.begin(), order.end(), denser);
    for (int c : order) {
        std::pair<u64, int> most{0, -1};
        for (auto& [from, times] : callers[c])
            if (times > most.first) most = {times, from};
        if (most.second < 0) continue;
        auto &a = clusters[cluster_of[most.second]], &b = clusters[cluster_of[c]];
        if (&a == &b || b.chains[0] != c || a.bytes + b.bytes > 4096) continue;
        for (int x : b.chains) cluster_of[x] = cluster_of[most.second];
        a.chains.insert(a.chains.end(), b.chains.begin(), b.chains.end());
        a.bytes += b.bytes, a.work += b.work;
        b = {};
    }
    std::erase_if(order, [&](int c) { return clusters[c].chains.empty(); });
    std::sort(order.begin(), order.end(), denser);
    vector<int> r;
    for (int c : order)
        for (int k : clusters[c].chains) r.insert(r.end(), chains[k].begin(), chains[k].end());
    return r;
}

static void put(vector<u8>& out, i64 v) {
    for (auto u = u64(v) << 1 ^ u64(v >> 63);; u >>= 7) {
        out.push_back(u8((u & 127) | (u > 127 ? 128 : 0)));
        if (u < 128) return;
    }
}

static i64 take(const vector<u8>& in, usize& p) {
    u64 u = 0;
    for (int shift = 0;; shift += 7) {
        if (p >= in.size()) fail("the file with the order is cut off");
        u |= u64(in[p] & 127) << shift;
        if (in[p++] < 128) return i64(u >> 1) ^ -i64(u & 1);
    }
}

int main(int argc, char** argv) {
    std::string what = argc > 3 ? argv[1] : "";
    if (what == "run") return run(argv + 2);
    if (what == "count" && argc == 4) {
        load(argv[2]);
        vector<int> all(blocks.size());
        for (usize i = 0; i < all.size(); ++i) all[i] = int(i);
        emit(all, true, argv[3]);
    } else if (what == "order" && argc == 5) {
        load(argv[2]);
        auto counts = read(argv[3]);
        if (counts.size() != blocks.size() * 16) fail("these counts are of another program: ", argv[3]);
        for (usize i = 0; i < blocks.size(); ++i)
            blocks[i].count = get<u64>(&counts[16 * i]), blocks[i].fell = get<u64>(&counts[16 * i + 8]);
        vector<u8> out, places;
        std::map<int, int> number;
        int function = 0, block = 0;
        forget_rare_blocks();
        for (int b : best()) {
            auto [f, is_new] = number.try_emplace(blocks[b].function, int(number.size()));
            if (is_new)
                out.insert(out.end(), reinterpret_cast<u8*>(&functions[f->first].hash),
                           reinterpret_cast<u8*>(&functions[f->first].hash + 1));
            put(places, f->second - function), put(places, b - functions[f->first].first - block);
            function = f->second, block = b - functions[f->first].first;
        }
        auto size = u64(number.size());
        out.insert(out.begin(), reinterpret_cast<u8*>(&size), reinterpret_cast<u8*>(&size + 1));
        out.insert(out.end(), places.begin(), places.end());
        write(argv[4], out.data(), out.size());
    } else if (what == "apply" && argc == 5) {
        load(argv[2]);
        auto in = read(argv[3]);
        if (in.size() < 8) fail("not an order: ", argv[3]);
        std::unordered_map<u64, vector<int>> by_hash;
        for (int i = int(functions.size()); i--;) by_hash[functions[i].hash].push_back(i);
        vector<int> known(get<u64>(in.data())), order;
        usize p = 8, found = 0;
        for (int& k : known) {
            auto& same = by_hash[get<u64>(&in[p])];
            k = same.empty() ? -1 : same.back();
            if (k >= 0) same.pop_back(), found++;
            p += 8;
        }
        for (i64 function = 0, block = 0; p < in.size();) {
            function += take(in, p), block += take(in, p);
            if (int k = known[usize(function)]; k >= 0) order.push_back(functions[k].first + int(block));
        }
        printf("layout: %zu of %zu functions are as they were when the order was made\n", found, known.size());
        emit(order, false, argv[4]);
    } else fail("count PROGRAM OUT | run COUNTS PROGRAM ARGS... | order PROGRAM COUNTS OUT | apply PROGRAM ORDER OUT");
}
