// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

namespace {
constexpr const char* library_gate = "FTLC_CUDA_LIBRARY_GATE";

String library_file(const String& toolkit, StringView name, StringView version = {}) {
    Vec<const char*> folders{"/lib64/lib", "/lib/x86_64-linux-gnu/lib", "/lib/lib"};
    if (name == "nvidia-ml") folders.push_back("/lib64/stubs/lib");
    for (const char* d : folders) {
        const String path = toolkit + d + String(name) + ".so";
        if (!version.empty()) {
            if (const String exact = path + "." + String(version); file_exists(exact)) return exact;
            continue;
        }
        if (file_exists(path)) return path;
        glob_t g{};
        const String found = glob((path + "*").c_str(), 0, nullptr, &g) == 0 ? g.gl_pathv[0] : "";
        globfree(&g);
        if (!found.empty()) return found;
    }
    return {};
}
bool library_chosen(StringView name) { return Ftl::Cuda::from_nvidia(name == "nvidia-ml" ? "nvml" : name); }
u32 header_number(const String& path, const char* macro) {
    Ftl::Track::probe(path);
    const int fd = open(path.c_str(), O_RDONLY | O_CLOEXEC);
    if (fd < 0) return 0;
    String text(32768, '\0');
    const ssize_t n = read(fd, text.data(), text.size());
    close(fd);
    text.resize(static_cast<usize>(std::max<ssize_t>(n, 0)));
    const String line = String("#define ") + macro + " ";
    const usize at = text.find(line);
    return at == String::npos ? 0 : static_cast<u32>(std::strtoul(text.c_str() + at + line.size(), nullptr, 10));
}
struct ToolkitPart {
    u32 group;
    const char *start, *header, *major, *library;
};
constexpr ToolkitPart toolkit_parts[] = {
    {0, "cublas", "cublas_api.h", "CUBLAS_VER_MAJOR", "cublas"},
    {0, "cublasLt", "cublasLt.h", nullptr, "cublasLt"},
    {0, "cusolver", "cusolver_common.h", "CUSOLVER_VER_MAJOR", "cusolver"},
    {0, "cusparse", "cusparse.h", "CUSPARSE_VER_MAJOR", "cusparse"},
    {1, "cufft", "cufft.h", "CUFFT_VER_MAJOR", "cufft"},
    {2, "curand", "curand.h", "CURAND_VER_MAJOR", "curand"},
    {3, "npp", "npp.h", nullptr, "nppc"},
    {4, "nvjpeg", "nvjpeg.h", nullptr, "nvjpeg"},
    {5, "nvml", "nvml.h", nullptr, "nvidia-ml"},
    {6, "cudnn", "cudnn.h", nullptr, "cudnn"},
};
String part_lacks(const String& toolkit, const ToolkitPart& p) {
    const String header = toolkit + "/include/" + p.header;
    if (!file_exists(header)) return String("has no include/") + p.header;
    const u32 major = p.major ? header_number(header, p.major) : 0;
    const String version = major ? std::to_string(major) : String();
    if (!library_file(toolkit, p.library, version).empty()) return {};
    return String("has no lib") + p.library + ".so" + (major ? "." + version : "");
}
Vec<String> toolkit_folders() {
    Vec<String> folders;
    for (const char* variable : {"CUDA_HOME", "CUDA_PATH"})
        if (const char* d = std::getenv(variable); d && *d) folders.push_back(d);
    if (const char* path = std::getenv("PATH"))
        for (StringView d : Ftl::split(StringView(path), ':'))
            if (const String nvcc = String(d) + "/nvcc"; !d.empty() && access(nvcc.c_str(), X_OK) == 0) {
                const String real = Ftl::real_path(nvcc.c_str());
                if (const usize bin = real.rfind("/bin/"); bin != String::npos) folders.push_back(real.substr(0, bin));
                break;
            }
    folders.insert(folders.end(), {"/usr/local/cuda", "/usr"});
    return folders;
}
constexpr const char* no_toolkit = "no toolkit of CUDA 12.0 or later was found in CUDA_HOME, CUDA_PATH, the folder of "
                                   "nvcc, /usr/local/cuda or /usr";
String version_text(u32 version) { return std::format("{}.{}", version / 10, version % 10); }
String version_unfit(u32 version) {
    using namespace Ftl;
    if (version < 120) return "FTLC needs 12.0 or later";
    if (const u32 needed = Cuda::arch.ptx_version(); needed > Cuda::newest_ptx(version)) {
        u32 first = version;
        while (Cuda::newest_ptx(first) < needed) ++first;
        return std::format("{}{} needs {} or later", Cuda::target_name(),
                           Cuda::arch_given ? "" : " (the default; -arch=<gpu> names another GPU)", version_text(first));
    }
    if (Cuda::cuda_version_given && Cuda::cuda_version / 10 != version / 10)
        return "--cuda-version asks for " + version_text(Cuda::cuda_version);
    return {};
}
struct InstalledToolkit {
    u32 groups = 0;
    bool any = false;
    String because[std::size(Ftl::Cuda::library_groups)];
};
InstalledToolkit look_into(const String& folder, u32 version) {
    using namespace Ftl;
    InstalledToolkit t{.groups = (1u << std::size(Cuda::library_groups)) - 1};
    const String unfit = version_unfit(version);
    for (u32 k = 0; k < std::size(Cuda::library_groups); ++k)
        if (!unfit.empty() && Cuda::library_groups[k].by_version) {
            t.groups &= ~(1u << k);
            t.because[k] = std::format("the toolkit in {} is of CUDA {}, but {}", folder, version_text(version), unfit);
        }
    for (const ToolkitPart& p : toolkit_parts)
        if (const String lacks = part_lacks(folder, p); lacks.empty()) t.any = true;
        else if (t.groups >> p.group & 1)
            t.groups &= ~(1u << p.group), t.because[p.group] = "the toolkit in " + folder + " " + lacks;
    return t;
}
void choose_installed_libraries() {
    using namespace Ftl;
    constexpr u32 linear_algebra = 1;
    std::ranges::fill(Cuda::not_taken_because, no_toolkit);
    bool found = false;
    for (const String& folder : toolkit_folders()) {
        const u32 number = header_number(folder + "/include/cuda.h", "CUDA_VERSION");
        const u32 version = number / 1000 * 10 + number % 1000 / 10;
        if (!version) continue;
        InstalledToolkit t = look_into(folder, version);
        if (!t.any) continue;
        if (!found || std::popcount(t.groups) > std::popcount(Cuda::from_toolkit) || (t.groups & linear_algebra)) {
            found = true;
            Cuda::toolkit = t.groups ? folder : String(), Cuda::from_toolkit = t.groups;
            std::ranges::move(t.because, Cuda::not_taken_because);
        }
        if (t.groups & linear_algebra) break;
    }
}
String libraries_option(const String& asked) {
    return asked.empty() ? String() : "--nvidia-libs=" + asked;
}
void choose_libraries(const Vec<Unit>& units = {}) {
    using namespace Ftl;
    String asked = Cuda::asked_libraries;
    const Unit* first = nullptr;
    for (const Unit& u : units) {
        if (!asked.empty() && !first) break;
        if (u.libraries.empty() || !u.needed) continue;
        if (!first) first = &u, asked = u.libraries;
        else if (u.libraries != asked)
            fatal("'%s' was compiled with %s and '%s' with %s: give the link the one that the program is to have",
                  first->path.c_str(), libraries_option(first->libraries).c_str(), u.path.c_str(),
                  libraries_option(u.libraries).c_str());
    }
    Cuda::asked_libraries = asked;
    Cuda::toolkit.clear(), Cuda::from_toolkit = 0, Cuda::asked_folder_lacks.clear(), Cuda::search_toolkit = nullptr;
    if (asked.empty()) {
        if (Cuda::without_toolkit || std::getenv("FTLC_RTMEMO_RECORD"))
            std::ranges::fill(Cuda::not_taken_because, no_toolkit);
        else Cuda::search_toolkit = choose_installed_libraries;
        return;
    }
    Cuda::toolkit = asked, Cuda::from_toolkit = ~0u;
    for (const ToolkitPart& p : toolkit_parts) Cuda::asked_folder_lacks.push_back({p.start, part_lacks(asked, p)});
    if (std::ranges::none_of(Cuda::asked_folder_lacks, [](const auto& l) { return l.second.empty(); }))
        fatal("--nvidia-libs=%s: no library with its header is there: the folder %s", asked.c_str(),
              Cuda::asked_folder_lacks[0].second.c_str());
}
String chosen_libraries() {
    using namespace Ftl;
    Cuda::settle_toolkit();
    String out = std::format("{} {:x}", Cuda::toolkit, Cuda::from_toolkit);
    for (StringView l : Cuda::toolkit_libraries)
        if (struct stat st; library_chosen(l) && stat(library_file(Cuda::toolkit, l).c_str(), &st) == 0)
            out += std::format(" {}:{}.{}", st.st_size, st.st_mtim.tv_sec, st.st_mtim.tv_nsec);
    return out;
}
bool names_library(const Vec<Unit>& units) {
    return std::ranges::any_of(units, [](const Unit& u) {
        return std::ranges::any_of(Ftl::Cuda::library_groups, [&](const Ftl::Cuda::LibraryGroup& g) {
            return std::ranges::any_of(g.starts,
                                       [&](StringView start) { return !start.empty() && u.src.contains(start); });
        });
    });
}
String nvrtc_libraries_option() {
    using namespace Ftl;
    String asked = Cuda::asked_libraries;
    if (asked.empty() && Cuda::has_curand && Cuda::from_nvidia("curand")) asked = Cuda::toolkit;
    return asked.empty() ? asked : libraries_option(real_path(asked.c_str()));
}
int print_libraries() {
    using namespace Ftl;
    choose_libraries();
    Cuda::settle_toolkit();
    for (u32 k = 0; k < std::size(Cuda::library_groups); ++k) {
        const Cuda::LibraryGroup& g = Cuda::library_groups[k];
        bool there = Cuda::from_toolkit >> k & 1;
        String missing;
        if (!Cuda::asked_folder_lacks.empty()) {
            there = false;
            for (const ToolkitPart& p : toolkit_parts)
                if (p.group != k) continue;
                else if (const String lacks = Cuda::lacks(p.start); lacks.empty()) there = true;
                else missing += (missing.empty() ? " " : ", ") + lacks;
        }
        if (there)
            std::printf("%s: NVIDIA's, %s%s\n", g.shown, Cuda::toolkit.c_str(),
                        missing.empty() ? "" : (", which" + missing).c_str());
        else if (!missing.empty())
            std::printf("%s: none (the toolkit in %s%s)\n", g.shown, Cuda::toolkit.c_str(), missing.c_str());
        else std::printf("%s: none (%s)\n", g.shown, Cuda::not_taken_because[k].c_str());
    }
    return 0;
}

void read_shared_library(StringView library, const String& path) {
    using namespace Ftl;
    const int fd = open(path.c_str(), O_RDONLY | O_CLOEXEC);
    if (fd < 0) return;
    Track::probe(path);
    auto read_at = [&]<class T>(T* to, usize n, u64 from) {
        if (pread(fd, to, n * sizeof(T), i64(from)) != i64(n * sizeof(T)))
            fatal("'%s': not a complete shared library", path.c_str());
    };
    Elf64_Ehdr head;
    read_at(&head, 1, 0);
    if (std::memcmp(head.e_ident, ELFMAG, SELFMAG) != 0 || head.e_shentsize != sizeof(Elf64_Shdr))
        fatal("'%s': not a shared library", path.c_str());
    Vec<Elf64_Shdr> sections(head.e_shnum);
    read_at(sections.data(), sections.size(), head.e_shoff);
    auto read_section = [&]<class T>(u32 type, Vec<T>& entries) {
        for (const Elf64_Shdr& s : sections)
            if (s.sh_type == type && s.sh_link < sections.size()) {
                entries.resize(s.sh_size / sizeof(T));
                read_at(entries.data(), entries.size(), s.sh_offset);
                String names(sections[s.sh_link].sh_size, '\0');
                read_at(names.data(), names.size(), sections[s.sh_link].sh_offset);
                return names;
            }
        return String();
    };
    Vec<Elf64_Dyn> dynamic;
    Vec<Elf64_Sym> symbols;
    const String values = read_section(SHT_DYNAMIC, dynamic), names = read_section(SHT_DYNSYM, symbols);
    close(fd);
    String own_name = "lib" + String(library) + ".so";
    for (const Elf64_Dyn& d : dynamic)
        if (d.d_tag == DT_SONAME && d.d_un.d_val < values.size()) own_name = values.c_str() + d.d_un.d_val;
    for (const Elf64_Sym& s : symbols)
        if (s.st_shndx != SHN_UNDEF && ELF64_ST_TYPE(s.st_info) == STT_FUNC && s.st_name < names.size())
            Cuda::library_functions.emplace(names.c_str() + s.st_name, own_name);
}
void read_toolkit() {
    for (StringView library : Ftl::Cuda::toolkit_libraries)
        if (library_chosen(library))
            if (const String path = library_file(Ftl::Cuda::toolkit, library); !path.empty())
                read_shared_library(library, path);
}
}
