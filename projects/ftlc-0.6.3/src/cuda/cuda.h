// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include <atomic>
#include <cstring>

#include "support/containers.h"
#include "support/hash.h"
#include "support/own_files.h"
#include "targets.h"

namespace Ftl::Cuda {

enum class Pass : u8 { Off, Host, Device };
inline Pass pass = Pass::Off;
inline bool on() { return FTLC_CUDA && pass != Pass::Off; }
inline bool device() { return FTLC_CUDA && pass == Pass::Device; }

enum class Space : u8 { None, Global, Shared, Const, Managed, SharedDynamic };

struct Arch {
    u32 sm = 100;
    char only = 0;
    [[nodiscard]] u32 ptx_version() const {
        if (only == 'f') return 88;
        return sm == 103 || sm == 121 ? 90
            : sm >= 120               ? 87
            : sm >= 100               ? 86
            : sm >= 90                ? 80
            : sm >= 89                ? 78
            : sm >= 80                ? 74
                                      : 72;
    }
};
inline Arch arch;
inline String target_name() { return "sm_" + std::to_string(arch.sm) + (arch.only ? String(1, arch.only) : String()); }
inline bool arch_given = false;
inline bool one_of_several = false;
inline u32 cuda_version = 130;
inline bool cuda_version_given = false;
inline u32 newest_ptx(u32 version = cuda_version) {
    constexpr u32 newest[] = {80, 81, 82, 83, 84, 85, 85, 86, 87, 88};
    return version < 130 ? newest[version - 120] : 90;
}
inline bool one_file = false;
inline bool separate = false;
inline bool relocatable = false;
struct FloatRules {
    bool fast_math : 1 = false, ftz : 1 = false, contract : 1 = true;
    bool operator==(const FloatRules&) const = default;
    u32 number() const { return u32(fast_math) | u32(ftz) << 1 | u32(contract) << 2; }
};
inline FloatRules rules;
inline thread_local constinit FloatRules function_rules;
inline Vec<FloatRules> file_rules;
struct BodyRules {
    FloatRules own;
    u8 files = 255;
};
inline UnorderedMap<const void*, BodyRules> body_rules;
struct FileOf {
    u32 file = 0;
    u64 variable = 0;
};
inline UnorderedMap<const void*, FileOf> files_of;
struct KernelBody {
    u32 line, col, end_line, end_col;
    u64 tokens;
    String name;
};
inline Vec<KernelBody> kernel_bodies;
inline Vec<u32> state_lines;
inline Vec<u32> file_keys;
inline bool restrict_kernels = false;
inline u32 max_registers = 0;
inline Vec<u32> file_registers;
inline constexpr u8 unroll_fully = 255;
inline bool default_device = false;
inline bool beside_host = false;
struct DeviceOptions {
    u32 sm = 0;
    u32 max_registers = 0;
    char only = 0;
    FloatRules rules;
    bool restrict_kernels = false;
    bool one_of_several = false;
};
inline DeviceOptions device_options() {
    return {.sm = arch_given ? arch.sm : 0, .max_registers = max_registers, .only = arch_given ? arch.only : '\0',
            .rules = rules, .restrict_kernels = restrict_kernels, .one_of_several = arch_given && one_of_several};
}
inline constexpr const char* per_thread_macro = "CUDA_API_PER_THREAD_DEFAULT_STREAM";
inline String own_names;
inline UnorderedSet<String> own_symbols;
inline UnorderedMap<String, Vec<u32>> named_by_file;
inline UnorderedSet<String> shared_constants;
inline Vec<Pair<i64, u64>> function_numbers;
inline bool needs_others = false;
inline std::set<String> numbers_asked, numbers_given;
inline UnorderedMap<String, String> class_of_asker;
inline String class_word(StringView name) { return hash128(name).hex().substr(0, 16); }
inline String lowered_names;

inline String toolkit;
inline u32 from_toolkit = 0;
inline void (*search_toolkit)() = nullptr;
inline String asked_libraries;
inline bool without_toolkit = false;
inline constexpr StringView toolkit_libraries[] = {
    "cublas", "cublasLt", "cudnn", "cufft", "cufftw", "curand", "cusolver", "cusolverMg", "cusparse",
    "nppc", "nppial", "nppicc", "nppidei", "nppif", "nppig", "nppim", "nppist", "nppisu", "nppitc", "npps",
    "nvidia-ml", "nvjpeg",
};
inline UnorderedMap<String, String> library_functions;
inline u32 groups_read = 0;
inline bool has_curand = false;
inline void (*read_libraries)() = nullptr;
struct LibraryGroup {
    const char* shown;
    StringView starts[6];
    bool by_version = true;
};
inline constexpr LibraryGroup library_groups[] = {
    {"cuBLAS, cuBLASLt, cuSOLVER, cuSPARSE",
     {"cublas", "cusolver", "cusparse", "CUBLAS", "CUSOLVER_", "CUSPARSE_"}},
    {"cuFFT", {"cufft", "CUFFT_", "cudaLibXt", "cudalibxt"}},
    {"cuRAND", {"curand", "CURAND_"}},
    {"NPP", {"npp", "Npp", "NPP_"}},
    {"nvJPEG", {"nvjpeg", "NVJPEG_"}},
    {"NVML", {"nvml", "NVML_"}, false},
    {"cuDNN", {"cudnn", "CUDNN_"}},
};
inline u32 library_group(StringView name) {
    for (u32 k = 0; k < std::size(library_groups); ++k)
        for (StringView start : library_groups[k].starts)
            if (!start.empty() && name.starts_with(start)) return 1u << k;
    return 0;
}
inline bool library_name(StringView name) { return library_group(name) != 0; }
inline void settle_toolkit() {
    if (auto* search = std::exchange(search_toolkit, nullptr)) search();
}
inline bool from_nvidia(StringView name) {
    const u32 group = library_group(name);
    if (group) settle_toolkit();
    return (from_toolkit & group) != 0;
}
inline String headers_of_groups(u32 groups) {
    if (groups) settle_toolkit();
    const u32 theirs = groups & from_toolkit;
    return std::to_string(groups) + " " + std::to_string(theirs) + " " + (theirs ? toolkit : String());
}
inline String not_taken_because[std::size(library_groups)];
inline Vec<Pair<String, String>> asked_folder_lacks;
inline String lacks(StringView name) {
    const Pair<String, String>* closest = nullptr;
    for (const auto& library : asked_folder_lacks)
        if (name.starts_with(library.first) && (!closest || library.first.size() > closest->first.size()))
            closest = &library;
    return closest ? closest->second : String();
}

using EmbeddedFile = Own::File;
const EmbeddedFile* embedded_files(usize* n);
inline constexpr StringView embedded_root = "/__ftlc__/cuda/";
struct NamedPart {
    const char* macro;
    const char* stems[4];
};
inline constexpr NamedPart named_parts[] = {
    {"__FTL_LOOKS_UP__", {"dlsym", "GetProcAddress", "DriverEntryPoint"}},
    {"__FTL_NAMES_GLIBCXX__", {"GLIBCXX", "__gnu_cxx", "__iterator_traits", "std::__"}},
    {"__FTL_NAMES_CUIPC__", {"cuIpcOpen"}},
    {"__FTL_NAMES_CALLBACKS__", {"LaunchHostFunc", "StreamAddCallback", "Graph", "##"}},
    {"__FTL_RESETS__", {"DeviceReset", "ThreadExit", "PrimaryCtxReset"}}};
consteval u32 part_bit(StringView macro) {
    for (u32 k = 0; k < std::size(named_parts); ++k)
        if (macro == named_parts[k].macro) return 1u << k;
    std::abort();
}
inline std::atomic<u32> parts_named = 0;
[[nodiscard]] inline bool part_named(StringView macro) {
    for (u32 k = 0; k < std::size(named_parts); ++k)
        if (macro == named_parts[k].macro) return parts_named >> k & 1;
    return false;
}
inline void note_names(StringView text) {
    u32 have = parts_named.load(std::memory_order_relaxed), add = 0;
    for (u32 k = 0; k < std::size(named_parts); ++k) {
        if (have >> k & 1) continue;
        for (const char* w : named_parts[k].stems)
            if (w && text.find(w) != StringView::npos) {
                add |= 1u << k;
                break;
            }
    }
    if (add) parts_named |= add;
}

struct HeaderPiece {
    u32 file, from, to, uses_end, always, lines;
};
struct HeaderPieces {
    const HeaderPiece* places;
    const unsigned short *uses, *by_name, *name_at, *roots, *table;
    const unsigned short* file_uses;
    const unsigned* file_uses_at;
    const char* const* text;
    u32 count, names, root_count, slots;
};
const HeaderPieces& header_pieces();
inline std::span<const HeaderPiece> pieces_of(const EmbeddedFile& f) {
    usize n = 0;
    const HeaderPieces& h = header_pieces();
    return std::ranges::equal_range(h.places, h.places + h.count, static_cast<u32>(&f - embedded_files(&n)), {},
                                    &HeaderPiece::file);
}
inline Vec<u8> pieces_cut;
inline bool left_out = false;
inline void (*start_over)() = nullptr;
inline const char* const whole_headers = "FTLC_CUDA_WHOLE_HEADERS";
inline constexpr u64 name_hash_start = 1469598103934665603ull;
inline u64 add_to_hash(u64 hash, char c) { return (hash ^ static_cast<u8>(c)) * 1099511628211ull; }
inline u32 piece_name(StringView word, u64 hash) {
    const HeaderPieces& h = header_pieces();
    for (usize s = (hash ^ hash >> 32) & (h.slots - 1); h.table[s]; s = (s + 1) & (h.slots - 1))
        if (word == h.text[h.table[s] - 1]) return h.table[s];
    return 0;
}
inline u32 piece_name(StringView word) {
    u64 hash = name_hash_start;
    for (char c : word) hash = add_to_hash(hash, c);
    return piece_name(word, hash);
}
inline bool verbose = false;
inline void explain_link(StringView why) {
    if (verbose || std::getenv("FTLC_CUDA_EXPLAIN_LINK"))
        std::fprintf(stderr, "ftlc: link: %.*s\n", static_cast<int>(why.size()), why.data());
}
inline void want(StringView word) {
    if (!left_out) return;
    const HeaderPieces& h = header_pieces();
    if (u32 id = piece_name(word))
        for (u32 k = h.name_at[id - 1]; k < h.name_at[id]; ++k)
            if (pieces_cut[h.by_name[k]]) {
                explain_link("it named '" + String(word) + "' of CUDA's headers late");
                start_over();
                return;
            }
}
inline constexpr auto word_chars = [] {
    std::array<u8, 256> kinds{};
    for (u32 c = 'a'; c <= 'z'; ++c) kinds[c] = kinds[c - 32] = 1;
    for (u32 c = '0'; c <= '9'; ++c) kinds[c] = 2;
    kinds['_'] = 1;
    return kinds;
}();
void for_each_name(StringView text, bool skip_strings, auto&& name) {
    auto kind = [&](usize at) { return word_chars[static_cast<u8>(text[at])]; };
    for (usize i = 0; i < text.size();) {
        if (text[i] == '"' && skip_strings) {
            for (++i; i < text.size() && text[i] != '"'; ++i) i += text[i] == '\\';
            ++i;
            continue;
        }
        if (kind(i) != 1) {
            ++i;
            continue;
        }
        const usize start = i;
        u64 hash = name_hash_start;
        for (; i < text.size() && kind(i); ++i) hash = add_to_hash(hash, text[i]);
        if (u32 id = piece_name(text.substr(start, i - start), hash)) name(id - 1);
    }
}
struct HeaderText {
    usize from, to;
    i32 embedded;
};
struct Unnamed {
    usize from, to;
    u32 lines;
};
inline Vec<Unnamed> unnamed_pieces(const char* all, const Vec<HeaderText>& files) {
    const HeaderPieces& h = header_pieces();
    usize n = 0;
    const EmbeddedFile* fs = embedded_files(&n);
    constexpr u32 none = ~0u;
    Vec<u32> first(n, none);
    Vec<u8> live(h.count, 0), named(h.names, 0);
    Vec<u8> included(n, 0);
    pieces_cut.assign(h.count, 0);
    for (u32 k = h.count; k--;) first[h.places[k].file] = k;
    Vec<Unnamed> out;
    auto drivers = [&](const HeaderText& f) {
        StringView n = f.embedded < 0 ? "" : fs[f.embedded].name;
        return n == "include/cuda.h" || n == "include/__ftl_cu_more.h" || n == "include/crt/driver_functions.h";
    };
    constexpr u32 looks_up = part_bit("__FTL_LOOKS_UP__"), names_glibcxx = part_bit("__FTL_NAMES_GLIBCXX__"),
                  names_cuipc = part_bit("__FTL_NAMES_CUIPC__");
    auto names_driver_header = [&](const HeaderText& f) {
        const bool runtime_source = f.embedded >= 0 && !StringView(fs[f.embedded].name).starts_with("include/");
        return !drivers(f) && f.embedded != -2 && !runtime_source
            && StringView(all + f.from, f.to - f.from).contains("cuda.h");
    };
    auto runtime = [&](const HeaderText& f) {
        return f.embedded >= 0 && StringView(fs[f.embedded].name) == "runtime.cpp";
    };
    const bool driver = parts_named & (looks_up | names_cuipc) || std::ranges::any_of(files, names_driver_header)
        || std::ranges::any_of(files, runtime);
    for (const HeaderText& f : files)
        if (f.embedded >= 0 && (driver || !drivers(f))) included[static_cast<usize>(f.embedded)] = 1;
    Vec<u32> work;
    auto name = [&](u32 id) {
        if (!named[id]) named[id] = 1, work.push_back(id);
    };
    for (u32 k = 0; k < h.root_count; ++k) name(h.roots[k]);
    auto unasked = [&](const HeaderText& f) {
        if (f.embedded < 0) return false;
        StringView n = fs[f.embedded].name;
        return (n == "include/__ftl_host_std.h" && !(parts_named & names_glibcxx))
            || (n == "entry_points.cpp" && !(parts_named & looks_up));
    };
    for (const HeaderText& f : files) {
        if (f.embedded >= 0 && first[static_cast<usize>(f.embedded)] != none) continue;
        if ((!driver && drivers(f)) || unasked(f)) {
            out.push_back(
                {f.from, f.to, static_cast<u32>(std::ranges::count(StringView(all + f.from, f.to - f.from), '\n'))});
            continue;
        }
        if (f.embedded >= 0) {
            for (u32 u = h.file_uses_at[f.embedded]; u < h.file_uses_at[f.embedded + 1]; ++u) name(h.file_uses[u]);
            continue;
        }
        for_each_name(StringView(all + f.from, f.to - f.from), f.embedded != -1, name);
    }
    auto read = [&](u32 k) {
        if (live[k] || !included[h.places[k].file]) return;
        live[k] = 1;
        for (u32 u = k ? h.places[k - 1].uses_end : 0; u < h.places[k].uses_end; ++u) name(h.uses[u]);
    };
    for (u32 k = 0; k < h.count; ++k)
        if (h.places[k].always) read(k);
    while (!work.empty()) {
        u32 id = work.back();
        work.pop_back();
        for (u32 k = h.name_at[id]; k < h.name_at[id + 1]; ++k) read(h.by_name[k]);
    }
    for (const HeaderText& f : files) {
        if (f.embedded < 0 || first[static_cast<usize>(f.embedded)] == none) continue;
        for (u32 k = first[static_cast<usize>(f.embedded)];
             k < h.count && h.places[k].file == static_cast<u32>(f.embedded); ++k) {
            if (live[k]) continue;
            pieces_cut[k] = 1;
            const usize from = f.from + h.places[k].from, to = f.from + h.places[k].to;
            if (!out.empty() && out.back().to == from) out.back().to = to, out.back().lines += h.places[k].lines;
            else out.push_back({from, to, h.places[k].lines});
        }
    }
    std::ranges::sort(out, {}, &Unnamed::from);
    left_out |= !out.empty();
    return out;
}
inline void (*needed)() = nullptr;
inline const char* header_with(StringView path) {
    if (!path.starts_with("include/")) return nullptr;
    path.remove_prefix(path.starts_with("include/crt/") ? 12 : 8);
    if (path.ends_with(".hpp")) path.remove_suffix(2);
    if (!path.ends_with(".h")) return nullptr;
    path.remove_suffix(2);
    if (path.starts_with("sm_"))
        path.remove_prefix(std::min(path.find_first_not_of("0123456789", 3), path.size()));
    static constexpr struct {
        const char *whole, *parts;
    } headers[] = {
        {"include/cuda_runtime.h",
         " common_functions cuda_occupancy cuda_surface_types cuda_texture_types cudart_platform"
         " device_atomic_functions device_double_functions device_functions device_types driver_functions func_macro"
         " host_config host_runtime math_functions storage_class vector_functions _atomic_functions"
         " _double_functions _intrinsics _rt "},
        {"include/cuda_profiler_api.h", " cudaProfiler "},
        {"include/mma.h", " mma "},
        {"include/nvtx3/nvToolsExtCudaRt.h", " nvToolsExtCudaRt "},
        {"include/cuda_fp4.h", " cuda_fp4 "},
    };
    for (const auto& h : headers)
        if (StringView(h.parts).contains(" " + String(path) + " ")) return h.whole;
    return nullptr;
}
inline const EmbeddedFile* embedded_file(StringView path) {
    if (!path.starts_with(embedded_root)) return nullptr;
    path.remove_prefix(embedded_root.size());
    String plain;
    if (path.contains("..") || path.contains("//")) {
        for (usize at = 0; at <= path.size();) {
            usize e = std::min(path.find('/', at), path.size());
            StringView part = path.substr(at, e - at);
            if (part == "..") plain.resize(plain.rfind('/') == String::npos ? 0 : plain.rfind('/'));
            else if (!part.empty() && part != ".") plain += (plain.empty() ? "" : "/") + String(part);
            at = e + 1;
        }
        path = plain;
    }
    constexpr StringView cccl = "include/cccl/";
    String moved;
    if (path.starts_with(cccl)) path = moved = "include/" + String(path.substr(cccl.size()));
    usize n = 0;
    const EmbeddedFile* fs = embedded_files(&n);
    static const UnorderedMap<StringView, const EmbeddedFile*> by_name = [&] {
        UnorderedMap<StringView, const EmbeddedFile*> m;
        m.reserve(n);
        for (usize k = 0; k < n; ++k) m.emplace(fs[k].name, &fs[k]);
        return m;
    }();
    auto it = by_name.find(path);
    if (it == by_name.end())
        if (const char* whole = header_with(path)) it = by_name.find(whole);
    return it == by_name.end() ? nullptr : it->second;
}
inline bool runtime_function(StringView name) {
    static const EmbeddedFile* names = embedded_file(String(embedded_root) + "stubs.names");
    static const UnorderedSet<StringView> all = [] {
        UnorderedSet<StringView> v;
        for (StringView n : split(StringView(names->text, names->size), '\n'))
            v.insert(n.starts_with("__ftl_ref_") ? n.substr(10) : n);
        return v;
    }();
    return all.contains(name);
}

}

namespace Ftl {
inline bool args_right_to_left() { return target_args_right_to_left && !Cuda::device(); }
}

namespace Ftl::Backend {
void set_image_base(u64 base);
bool exchange_last(const char* path, const Hash128& key, Span<const StringView> bytes);
}
