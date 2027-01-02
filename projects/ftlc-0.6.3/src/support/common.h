// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include <setjmp.h>

#include <atomic>

#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <mutex>
#include <optional>
#include <span>

#include "support/containers.h"
#include "support/format.h"
#include "targets.h"

using std::erase_if;         using std::exchange;         using std::max;
using std::min;              using std::swap;             using std::ranges::any_of;
using std::ranges::contains; using std::ranges::count_if; using std::ranges::equal;
using std::ranges::find;     using std::ranges::find_if;  using std::ranges::none_of;
using std::ranges::reverse;  using std::ranges::sort;     using std::ranges::stable_sort;

template <typename T> using Atomic   = std::atomic<T>;
using Guard                          = std::lock_guard<std::mutex>;
using Mutex                          = std::mutex;
template <typename T> using Optional = std::optional<T>;
template <typename T> using Span     = std::span<T>;
using StringSet                      = UnorderedSet<String>;

namespace Ftl {

inline String real_path(const char* p) {
    char* r = realpath(p, nullptr);
    if (!r) return {};
    String s(r);
    std::free(r);
    return s;
}

enum class X87Op : u8 { Add, Sub, Mul, Div, Neg, Cmp, FromI64, FromF64, ToF64, ToI64, FromF32, ToF32, Sqrt, Ln, Log2,
    Log10, Exp, Exp2, Pow, Sin, Cos, Tan, Atan2, Fmod, Log1p, Exp2m1, CmpSig };
enum class AsmOp : u8 {
    Syscall,       CpuidAB,       CpuidCD,       Xgetbv,        Rdtsc,         Pause,
    Mfence,        Lfence,        Sfence,        FrameAddr,     Barrier,       AtomicLoad,
    AtomicStore,   AtomicXchg,    AtomicXadd,    AtomicCas,     AtomicAnd,     AtomicOr,
    AtomicXor,     ThreadPtr,     ReturnAddr,    X87,           Fenv,          AtomicNand,
    NakedBlob,     Blob,          AtomicCas16,   ConstantP,     AsmImpossible, AsmStmt,
    Trap,          Isb,           Nop,           A64Word,       ClearCache,
};
[[nodiscard]] constexpr bool asm_op_is_x86_only(AsmOp k) {
    switch (k) {
        case AsmOp::CpuidAB:
        case AsmOp::CpuidCD:
        case AsmOp::Xgetbv:
        case AsmOp::Rdtsc:
        case AsmOp::Lfence:
        case AsmOp::Sfence:
        case AsmOp::X87: return true;
        default: return false;
    }
}
[[nodiscard]] constexpr i64 asm_imm(AsmOp k, i64 arg = 0) { return i64(k) | arg << 8; }
[[nodiscard]] constexpr AsmOp asm_imm_kind(i64 imm) { return static_cast<AsmOp>(imm & 0xFF); }
[[nodiscard]] constexpr i64 asm_imm_arg(i64 imm) { return imm >> 8; }
constexpr i64 asm_blob_dual = i64{1} << 30;
static_assert(
    int(AsmOp::Rdtsc) == 4 && int(AsmOp::Pause) == 5 && int(AsmOp::Mfence) == 6
    && int(AsmOp::Barrier) == 10 && int(AsmOp::AtomicLoad) == 11
    && int(AsmOp::AtomicXor) == 18 && int(AsmOp::ThreadPtr) == 19
    && int(AsmOp::X87) == 21 && int(AsmOp::Fenv) == 22
    && int(AsmOp::AtomicCas16) == 26 && int(AsmOp::Trap) == 30 && int(AsmOp::ClearCache) == 34 && int(X87Op::Exp2m1) == 25
    && int(X87Op::CmpSig) == 26
);

struct FnAttr {
    enum : u16 {
        NoInline = 1, Cold = 2, Hot = 4, Pure = 8, Const = 16, NoDiscard = 32, Weak = 64, AlwaysInline = 128,
        NoReturn = 256, Deprecated = 512, GnuInline = 1024,
        Internal = 2048,
        Naked = 4096,
        Avx512 = 8192,
        NoPopcnt = 16384,
        RaisesIsa = 32768
    };
};

#if defined(FTL_CHECKED) || defined(__SANITIZE_ADDRESS__) || defined(FTLC_POISON_FREE)
inline constexpr bool skip_teardown = false;
#else
inline constexpr bool skip_teardown = true;
#endif

inline constexpr usize arena_chunk_size = usize{2} << 20;
void* new_arena_chunk(usize size = arena_chunk_size);
void release_arena_chunk(void* m, usize size);
void enable_arena_chunk_prefault();

class Arena {
   public:
    void* alloc(usize size, usize align = 16) {
#ifdef FTLC_ASAN_ARENA
        void* own = nullptr;
        if (posix_memalign(&own, align < sizeof(void*) ? sizeof(void*) : align, size ? size : 1) != 0) std::abort();
        return own;
#endif
        usize p = (cur_ + align - 1) & ~(align - 1);
        if (p + size > end_) {
            usize chunk = size + align > chunk_size ? size + align : chunk_size;
            cur_ = reinterpret_cast<usize>(new_arena_chunk(chunk));
            end_ = cur_ + chunk;
            p = (cur_ + align - 1) & ~(align - 1);
        }
        cur_ = p + size;
        return reinterpret_cast<void*>(p);
    }
    template <class T, class... A>
    T* make(A&&... args) {
        return new (alloc(sizeof(T), alignof(T))) T(std::forward<A>(args)...);
    }

   private:
    static constexpr usize chunk_size = arena_chunk_size;
    usize cur_ = 0, end_ = 0;
};

Arena& arena();

template <class C>
Vec<C>& spare_containers() {
    thread_local Vec<C> pool;
    return pool;
}
inline void borrow() {}
template <class C, class... R>
void borrow(C& c, R&... r) {
    borrow(r...);
    Vec<C>& pool = spare_containers<C>();
    if (pool.empty()) return;
    c = std::move(pool.back());
    pool.pop_back();
}
template <class... C>
void give_back(C&... c) {
    auto one = [](auto& x) {
        auto& pool = spare_containers<std::remove_reference_t<decltype(x)>>();
        if (pool.size() >= 64) return;
        x.clear();
        pool.push_back(std::move(x));
    };
    (one(c), ...);
}

template <class C>
struct Scratch : C {
    Scratch() { borrow(static_cast<C&>(*this)); }
    ~Scratch() { give_back(static_cast<C&>(*this)); }
    Scratch(const Scratch&) = delete;
    Scratch& operator=(const Scratch&) = delete;
};
template <class Tag> struct Marks {
    u8* m;
    u8 g;
    explicit Marks(usize n) {
        thread_local Vec<u8> t;
        thread_local u8 gen = 0;
        if (++gen == 0) t.assign(t.size(), 0), gen = 1;
        if (t.size() < n) t.resize(n);
        m = t.data(), g = gen;
    }
};

struct SrcLoc { u32 line = 0, col = 0; };

[[noreturn]] void fatal(SrcLoc loc, const char* fmt);
[[noreturn]] void fatal(const char* fmt);
[[noreturn]] void fatal_printf(SrcLoc loc, const char* fmt, ...);
[[noreturn]] void fatal_printf(const char* fmt, ...);
[[noreturn]] void fatal_fmt(const SrcLoc* loc, const char* fmt, InitList<FmtArg> args);
template <class T, class... Ts>
[[noreturn]] void fatal(SrcLoc loc, FmtFor<T, Ts...> fmt, const T& a, const Ts&... as) {
    if constexpr (fmt_c_passable<T, Ts...>)
        if (fmt.is_printf) fatal_printf(loc, fmt.text, a, as...);
    fatal_fmt(&loc, fmt.text, {FmtArg(a), FmtArg(as)...});
}
template <class T, class... Ts>
[[noreturn]] void fatal(FmtFor<T, Ts...> fmt, const T& a, const Ts&... as) {
    if constexpr (fmt_c_passable<T, Ts...>)
        if (fmt.is_printf) fatal_printf(fmt.text, a, as...);
    fatal_fmt(nullptr, fmt.text, {FmtArg(a), FmtArg(as)...});
}
void write_output_file(const char* path, std::initializer_list<StringView> parts, bool executable);
#if !FTLC_CUDA
String current_dir();
#endif
#if FTLC_CUDA
void write_output_file(const char* path, Span<const StringView> parts, bool executable);
String current_dir();
#endif
extern String* output_copy;
bool read_regular_file(const String& path, String& out, int open_flags = 0, bool any_kind = false);
bool read_fd(int fd, String& out, bool any_kind = false);
int write_file_atomically(const String& path, StringView bytes, bool make_dirs = false);
int write_all(int fd, StringView bytes);
String temp_root();
void append_shown_name(String& out, StringView name);
extern thread_local uptr stack_floor;
[[noreturn]] void stack_overflow(SrcLoc loc);
[[gnu::always_inline]] inline bool stack_low() {
    char probe = 0;
    return reinterpret_cast<uptr>(&probe) < stack_floor;
}
void set_stack_floor(usize stack_size_left);
int run_with_large_stack(usize bytes, int (*fn)(void*), void* arg);
void alternate_signal_stack();
struct UndoLog {
    struct Entry {
        void* slot;
        u64 old;
        usize size;
    };
    Entry* at = nullptr;
    u32 n = 0, cap = 0;
    void grow();
    void replay(u32 mark) {
        for (; n > mark; --n) std::memcpy(at[n - 1].slot, &at[n - 1].old, at[n - 1].size);
    }
};
extern thread_local UndoLog undo_log;
extern thread_local jmp_buf* soft_jmp;
extern thread_local int soft_depth;
extern thread_local jmp_buf* trial_jmp;
inline void end_trial() {
    if (trial_jmp) [[unlikely]] longjmp(*trial_jmp, 1);
}
void set_diag_file(const char* path);
const char* diag_file();
struct LineMapEntry {
    String file;
    u32 first;
    u32 orig_line;
};
void set_line_map(const Vec<LineMapEntry>* map);
const LineMapEntry* line_map_find(const Vec<LineMapEntry>* map, u32 line);
#if FTLC_CUDA
const LineMapEntry* line_map_entry(u32 line, u32* end);
#endif
struct LineMark {
    u32 from;
    i64 delta;
    String file;
};
void diag_set_line_marks(const Vec<LineMark>* marks);

enum SanCheck : u32 {
    SanSignedOverflow = 1, SanShiftBase = 2, SanShiftExponent = 4, SanDivZero = 8, SanNull = 16, SanBounds = 32,
    SanVlaBound = 64, SanReturn = 128, SanUnreachable = 256, SanBool = 512, SanBuiltin = 1024, SanFloatCast = 2048,
    SanPointerOverflow = 4096, SanNonnull = 8192, SanReturnsNonnull = 16384, SanEnum = 32768, SanAlignment = 65536,
};
struct Sanitize {
    u32 checks = 0;
    u32 abort = 0;
    bool trap = false;
    bool cxx20_shift = false;
};
extern Sanitize sanitize;
inline bool signed_wrap = false;
inline bool int_conversion_off = false;
inline bool implicit_decl_off = false;
inline bool profiling = false;
inline int stack_protector = 0;
inline bool glibc_bridge = false;
inline bool rounding_math = false;
inline bool popcnt_insn = false;

struct DebugEnv {
    const char* image_records = std::getenv("FTLC_IMAGE_RECORDS");
    const char* libimage = std::getenv("FTLC_LIBIMAGE");
    const char* demand_all = std::getenv("FTLC_DEMAND_ALL");
    const char* syms = std::getenv("FTLC_SYMS");
    bool verify_memo = [] {
        const char* v = std::getenv("FTLC_VERIFY_MEMO");
        return v && *v && *v != '0';
    }();
};
inline const DebugEnv& debug_env() {
    static const DebugEnv e;
    return e;
}
inline const bool verify_memo_on = debug_env().verify_memo;

template <class T>
void put_le(String& out, T v) {
    out.append(reinterpret_cast<const char*>(&v), sizeof(T));
}
template <class T>
T get_le(StringView s, usize at) {
    u64 v = 0;
    for (usize k = 0; k < sizeof(T) && at + k < s.size(); ++k)
        v |= u64(u8(s[at + k])) << (8 * k);
    return static_cast<T>(v);
}

using ::split;

template <class Out> void put_uleb(Out& out, u64 v) {
    do {
        u8 b = v & 0x7F;
        v >>= 7;
        out.push_back(static_cast<typename Out::value_type>(b | (v ? 0x80 : 0)));
    } while (v);
}
template <class Out> void put_sleb(Out& out, i64 v) {
    for (;;) {
        u8 b = v & 0x7F;
        v >>= 7;
        bool done = (v == 0 && !(b & 0x40)) || (v == -1 && (b & 0x40));
        out.push_back(static_cast<typename Out::value_type>(b | (done ? 0 : 0x80)));
        if (done) return;
    }
}
[[nodiscard]] inline bool fits_i32(i64 v) { return v >= INT32_MIN && v <= INT32_MAX; }

constexpr u64 fnv_seed = 1469598103934665603ULL;
constexpr u64 fnv1a(StringView s, u64 h = fnv_seed) {
    for (char c : s) h = (h ^ u8(c)) * 1099511628211ULL;
    return h;
}

struct TrialNames {
    u32 base = 0, room = 0;
    Vec<Pair<StringView, u64>> names;
};
extern thread_local TrialNames* trial_names;

class Interner {
   public:
    Interner() : slots_(512, 0) {}
    [[gnu::always_inline]] static u64 hash(StringView s) {
        auto mum = [](u64 a, u64 b) {
            u128 r = u128(a) * b;
            return u64(r) ^ u64(r >> 64);
        };
        const char* p = s.data();
        usize n = s.size(), i = 0;
        u64 h = n * 0x9e3779b97f4a7c15ULL, a, b;
        if (n > 16) {
            for (; i + 16 < n; i += 16)
                h = mum(load_u64(p + i) ^ h ^ 0xa0761d6478bd642fULL, load_u64(p + i + 8) ^ 0xe7037ed1a0b428dbULL);
            a = load_u64(p + n - 16), b = load_u64(p + n - 8);
        } else if (n >= 8) {
            a = load_u64(p), b = load_u64(p + n - 8);
        } else if (n >= 4) {
            a = load_u32(p), b = load_u32(p + n - 4);
        } else {
            a = n ? u8(p[0]) | u8(p[n / 2]) << 8 | u8(p[n - 1]) << 16 : 0, b = 0;
        }
        return mum(a ^ h ^ 0x8ebc6af09c88c6e3ULL, b ^ 0x589965cc75374cc3ULL);
    }
    [[gnu::noinline]] static u64 hash_call(StringView s) { return hash(s); }
    u32 intern(StringView s) { return intern_hashed(s, hash_call(s)); }
    u32 intern_hashed(StringView s, u64 h) {
        if (i64 id = find_in_layers(s, h); id >= 0) return u32(id);
        return add(s, h);
    }
    static bool same_name(StringView a, StringView b) {
        usize n = a.size();
        if (n != b.size()) return false;
        const char* x = a.data();
        const char* y = b.data();
        if (n >= 8 && n <= 16) return load_u64(x) == load_u64(y) && load_u64(x + n - 8) == load_u64(y + n - 8);
        if (n >= 4 && n < 8) return load_u32(x) == load_u32(y) && load_u32(x + n - 4) == load_u32(y + n - 4);
        if (n < 4) return n == 0 || (x[0] == y[0] && x[n / 2] == y[n / 2] && x[n - 1] == y[n - 1]);
        for (usize i = 0; i + 8 < n; i += 8)
            if (load_u64(x + i) != load_u64(y + i)) return false;
        return load_u64(x + n - 8) == load_u64(y + n - 8);
    }
    static u64 load_u64(const char* p) {
        u64 v;
        std::memcpy(&v, p, 8);
        return v;
    }
    static u32 load_u32(const char* p) {
        u32 v;
        std::memcpy(&v, p, 4);
        return v;
    }
    [[gnu::noinline]] u32 add(StringView s, u64 h) {
        if (trial_names) [[unlikely]] return add_trial(s, h);
        char* copy = static_cast<char*>(arena().alloc(s.size() + 1, 1));
        std::memcpy(copy, s.data(), s.size());
        copy[s.size()] = 0;
        u32 id = u32(names_.size());
        names_.push_back(StringView(copy, s.size()));
        hashes_.push_back(h);
        if (names_.size() * 2 > slots_.size()) grow();
        else insert_slot(h, id);
        return nbase_ + id;
    }
    [[gnu::always_inline]] StringView name(u32 id) const {
        if (id < nbase_) {
            u32 b = load_u32(base_starts_ + 4 * usize(id));
            return StringView(base_blob_ + b, load_u32(base_starts_ + 4 * usize(id) + 4) - b);
        }
#if defined(FTL_CHECKED) || defined(_GLIBCXX_ASSERTIONS)
        check_id(id);
#endif
        return names_.data()[id - nbase_];
    }
    [[gnu::noinline]] void check_id(u32 id) const {
        u32 at = id - nbase_;
        const TrialNames* t = trial_names;
        if (at < names_.size() || (t && id >= t->base && id - t->base < t->names.size())) return;
        std::fprintf(stderr, "internal: name id %u past the interner's %u names\n", id, size());
        std::abort();
    }
    i64 find(StringView s) const { return find_in_layers(s, hash_call(s)); }
    StringView base_name(u32 id) const {
        u32 b = load_u32(base_starts_ + 4 * usize(id));
        return StringView(base_blob_ + b, load_u32(base_starts_ + 4 * usize(id) + 4) - b);
    }
    i64 find_in_base(StringView s, u64 h) const {
        for (usize i = h & base_mask_;; i = (i + 1) & base_mask_) {
            u64 v = load_u64(base_slots_ + 8 * i);
            if (!v) return -1;
            if ((v ^ h) >> 32 == 0 && same_name(base_name(u32(v) - 1), s)) return u32(v) - 1;
        }
    }
    u32 intern_above_base(StringView s, u64 h) {
        usize mask = slots_.size() - 1;
        for (usize i = h & mask;; i = (i + 1) & mask) {
            u64 v = slots_[i];
            if (!v) return add(s, h);
            if ((v ^ h) >> 32 == 0 && same_name(names_[u32(v) - 1], s)) return nbase_ + u32(v) - 1;
        }
    }
    void prefetch_slot(u64 h) const { __builtin_prefetch(slots_.data() + (h & (slots_.size() - 1))); }
    i64 find_hashed(StringView s, u64 h) const { return find_in_layers(s, h); }
    const Vec<u64>& slots() const { return slots_; }
    void spread(usize k) { while (slots_.size() < k * names_.size()) grow(); }
    void set_base(StringView blob, const char* starts, const char* slots, u32 nsym, u32 nslots) {
#ifdef FTL_CHECKED
        if (size() != 0) fatal("internal: the interner's base layer set after %u names", size());
#endif
        base_blob_ = blob.data(), base_starts_ = starts, base_slots_ = slots;
        nbase_ = nsym, base_mask_ = nslots - 1;
    }
    u32 size() const { return nbase_ + u32(names_.size()); }
    u32 trial_room(usize n) {
        names_.reserve(names_.size() + n);
        return size();
    }
    u32 add_trial(StringView s, u64 h);
    bool in_base(u32 id) const { return id < nbase_ || !nbase_; }

   private:
    static constexpr u64 tag_bits = ~u64{0} << 32;
    i64 find_in_layers(StringView s, u64 h) const {
        for (usize i = h & base_mask_;; i = (i + 1) & base_mask_) {
            u64 v = load_u64(base_slots_ + 8 * i);
            if (!v) break;
            if ((v ^ h) >> 32 == 0 && same_name(name(u32(v) - 1), s))
                return u32(v) - 1;
        }
        usize mask = slots_.size() - 1;
        for (usize i = h & mask;; i = (i + 1) & mask) {
            u64 v = slots_[i];
            if (!v) return -1;
            if ((v ^ h) >> 32 == 0 && same_name(names_[u32(v) - 1], s))
                return nbase_ + u32(v) - 1;
        }
    }
    void insert_slot(u64 h, u32 id) {
        usize mask = slots_.size() - 1;
        usize i = h & mask;
        while (slots_[i]) i = (i + 1) & mask;
        slots_[i] = (h & tag_bits) | (id + 1);
    }
    void grow() {
        slots_.assign(slots_.size() * 2, 0);
        for (u32 id = 0; id < names_.size(); ++id) insert_slot(hashes_[id], id);
    }
    static constexpr char no_slots[8] = {};
    const char *base_blob_ = nullptr, *base_starts_ = nullptr, *base_slots_ = no_slots;
    u32 nbase_ = 0;
    usize base_mask_ = 0;
    Vec<u64> slots_;
    Vec<StringView> names_;
    Vec<u64> hashes_;
};

extern Interner global_interner;
inline Interner& interner() { return global_interner; }
inline u32 static_name(StringView s) {
    if (trial_names && interner().find(s) < 0) [[unlikely]] {
        std::fprintf(stderr, "internal: units_apart does not list \"%.*s\"\n", int(s.size()), s.data());
        std::abort();
    }
    return interner().intern(s);
}

}

#include "support/diag.h"
