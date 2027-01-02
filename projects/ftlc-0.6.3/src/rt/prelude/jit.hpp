// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

//@section ftl/jit.h
namespace ftl::jit {
struct options {
  string compiler = "ftlc";
  vector<string> flags = {"-O3"};
};
struct __image {
  struct entry {
    const char *name, *type;
    void* code;
  };
  char* base = nullptr;
  size_t size = 0;
  vector<entry> entries;
  __image() = default;
  __image(const __image&) = delete;
#if defined(__linux__)
  ~__image() {
    if (base) munmap(base, size);
  }
#endif
};
template <class T> constexpr bool __is_function_pointer = is_pointer_v<T> && is_function_v<remove_pointer_t<T>>;
template <class T> auto __crossing(T x) {
  static_assert(is_arithmetic_v<T> || is_enum_v<T> || is_pointer_v<T>, "jit: numbers and pointers cross, nothing else");
  static_assert(sizeof(T) <= 8, "jit: a number of more than 64 bits");
  if constexpr (__is_function_pointer<T>) return (void*)__builtin_ftl_callback(x);
  else return x;
}
template <class F> class function;
template <class R, class... A> class function<R(A...)> {
 public:
  function() = default;
  explicit operator bool() const { return __code != nullptr; }
  const string& error() const { return __error; }
  R operator()(A... a) const {
    if (!__code) throw logic_error("jit: a call to a function that is not there: " + __error);
    static_assert(is_void_v<R> || is_arithmetic_v<R> || is_enum_v<R> || is_pointer_v<R>,
                  "jit: numbers and pointers cross, nothing else");
    static_assert(((!is_floating_point_v<A>)+... + 0) <= 15 && ((is_floating_point_v<A>)+... + 0) <= 8,
                  "jit: more than 15 whole numbers and pointers, or more than 8 floating-point numbers");
    return __builtin_ftl_address((R(*)(decltype(__crossing(a))...))__code)(__crossing(a)...);
  }

 private:
  friend class module;
  void* __code = nullptr;
  shared_ptr<const __image> __keep;
  string __error;
};
class module {
 public:
  template <class F> function<F> get(string_view name) const {
    function<F> f;
    f.__error = "there is no extern \"C\" function " + string(name);
    string_view type = __builtin_ftl_signature((F*)nullptr);
    for (auto& e : __image_->entries)
      if (name == e.name) {
        if (type == e.type) f.__code = e.code, f.__keep = __image_, f.__error.clear();
        else f.__error = string(name) + " is " + e.type + ", not " + string(type);
      }
    return f;
  }
  vector<pair<string, string>> functions() const {
    vector<pair<string, string>> v;
    for (auto& e : __image_->entries) v.emplace_back(e.name, e.type);
    return v;
  }

 private:
  friend expected<module, string> compile(string_view, const options&);
  shared_ptr<const __image> __image_ = make_shared<__image>();
};
#if defined(__linux__) && (defined(__x86_64__) || defined(__aarch64__))
inline void* __allocate(size_t n) { return malloc(n); }
inline void* __allocate_aligned(size_t align, size_t n) {
  return aligned_alloc(align, (n + align - 1) / align * align);
}
inline void* __reallocate(void* p, size_t n) { return realloc(p, n); }
inline void __free(void* p) { free(p); }
inline string __before() {
  string s = "extern \"C\" {\n";
  auto say = [&](string_view head, string_view type, void* f, string_view arguments) {
    s += format("{} {{ return (({})0x{:x}ul)({}); }}\n", head, type, (unsigned long)f, arguments);
  };
  say("void* malloc(unsigned long n)", "void* (*)(unsigned long)", (void*)__builtin_ftl_callback(__allocate), "n");
  say("void* aligned_alloc(unsigned long a, unsigned long n)", "void* (*)(unsigned long, unsigned long)",
      (void*)__builtin_ftl_callback(__allocate_aligned), "a, n");
  say("void* realloc(void* p, unsigned long n)", "void* (*)(void*, unsigned long)",
      (void*)__builtin_ftl_callback(__reallocate), "p, n");
  say("void free(void* p)", "void (*)(void*)", (void*)__builtin_ftl_callback(__free), "p");
  s +=
      "void* calloc(unsigned long a, unsigned long b) {\n"
      "  unsigned long n;\n"
      "  if (__builtin_mul_overflow(a, b, &n)) return nullptr;\n"
      "  void* p = malloc(n);\n"
      "  return p ? __builtin_memset(p, 0, n) : p;\n"
      "}\n"
      "int posix_memalign(void** p, unsigned long a, unsigned long n) { return (*p = aligned_alloc(a, n)) ? 0 : 12; }\n"
      "void* memalign(unsigned long a, unsigned long n) { return aligned_alloc(a, n); }\n"
      "}\n#line 1 \"jit\"\n";
  return s;
}
inline int __run(vector<string> args, string& said) {
  vector<char*> argv;
  for (auto& a : args) argv.push_back(a.data());
  argv.push_back(nullptr);
  int p[2], status = 0;
  if (pipe2(p, O_CLOEXEC)) return -1;
  posix_spawn_file_actions_t files;
  posix_spawn_file_actions_init(&files);
  posix_spawn_file_actions_adddup2(&files, p[1], 1), posix_spawn_file_actions_adddup2(&files, p[1], 2);
  pid_t child;
  int failed = posix_spawnp(&child, argv[0], &files, nullptr, argv.data(), environ);
  posix_spawn_file_actions_destroy(&files), close(p[1]);
  char b[4096];
  for (ssize_t n; !failed && ((n = ::read(p[0], b, sizeof b)) > 0 || (n < 0 && errno == EINTR));)
    if (n > 0) said.append(b, (size_t)n);
  close(p[0]);
  if (failed) return -1;
  while (waitpid(child, &status, 0) < 0 && errno == EINTR) {}
  return WIFEXITED(status) ? WEXITSTATUS(status) : 128;
}
constexpr long __relr = 36, __relr_size = 35;
inline string __place(const string& file, __image& m) {
  auto at = [&]<class T>(size_t off, T) { return (const T*)(file.data() + off); };
  if (file.size() < sizeof(Elf64_Ehdr) || !file.starts_with("\177ELF")) return "the compiler wrote no program";
  auto* e = at(0, Elf64_Ehdr());
  span<const Elf64_Phdr> parts(at(e->e_phoff, Elf64_Phdr()), e->e_phnum);
  span<const Elf64_Shdr> sections(at(e->e_shoff, Elf64_Shdr()), e->e_shnum);
  size_t page = (size_t)sysconf(_SC_PAGESIZE);
  for (auto& p : parts) {
    if (p.p_type == PT_LOAD) m.size = max(m.size, (p.p_vaddr + p.p_memsz + page - 1) / page * page);
  }
  size_t start = 0;
  for (auto& s : sections) {
    if (s.sh_type != SHT_SYMTAB) continue;
    const char* names = file.data() + sections[s.sh_link].sh_offset;
    for (auto& y : span(at(s.sh_offset, Elf64_Sym()), s.sh_size / sizeof(Elf64_Sym))) {
      string_view name = names + y.st_name;
      if (name == "main") start = y.st_value;
      if (name == "__ftl_tls_info") return "loaded code cannot start threads";
    }
  }
  if (!start) return "the compiler wrote a program without main";
  void* base = mmap(nullptr, m.size, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
  if (base == MAP_FAILED) return string("no memory for the code: ") + strerror(errno);
  m.base = (char*)base;
  for (auto& p : parts)
    if (p.p_type == PT_LOAD) memcpy(m.base + p.p_vaddr, file.data() + p.p_offset, p.p_filesz);
  for (auto& p : parts) {
    if (p.p_type != PT_DYNAMIC) continue;
    size_t from = 0, words = 0;
    for (auto* d = (const Elf64_Dyn*)(m.base + p.p_vaddr); d->d_tag; ++d) {
      if (d->d_tag == __relr) from = d->d_un.d_ptr;
      if (d->d_tag == __relr_size) words = d->d_un.d_val / 8;
      if (d->d_tag == DT_RELA || d->d_tag == DT_NEEDED) return "the compiler wrote a program that cannot be loaded";
    }
    char* where = nullptr;
    auto move = [&](char* q) { *(char**)q += (size_t)m.base; };
    for (auto w : span((const unsigned long*)(m.base + from), words)) {
      if (!(w & 1)) {
        move(m.base + w), where = m.base + w + 8;
        continue;
      }
      for (unsigned long bits = w >> 1; bits; bits &= bits - 1) move(where + 8 * countr_zero(bits));
      where += 63 * 8;
    }
  }
  for (auto& p : parts)
    if (p.p_type == PT_LOAD && !(p.p_flags & PF_W)) {
      size_t from = p.p_vaddr / page * page, to = p.p_vaddr + p.p_memsz;
      if (mprotect(m.base + from, to - from, PROT_READ | (p.p_flags & PF_X ? PROT_EXEC : 0)))
        return string("no code allowed: ") + strerror(errno);
      __builtin___clear_cache(m.base + from, m.base + to);
    }
  vector<void*> list(3 * 1024);
  int n = __builtin_ftl_address((int (*)(int, void**))(m.base + start))(1024, list.data());
  for (int i = 0; i < n; ++i)
    m.entries.push_back({(const char*)list[3 * i], (const char*)list[3 * i + 1], list[3 * i + 2]});
  return {};
}
#endif
inline expected<module, string> compile(string_view source, const options& o = {}) {
#if defined(__linux__) && (defined(__x86_64__) || defined(__aarch64__))
  string dir = "/dev/shm/ftl-jit-XXXXXX", said, file;
  if (!mkdtemp(dir.data()) && !mkdtemp((dir = "/tmp/ftl-jit-XXXXXX").data()))
    return unexpected("no place for the source: " + string(strerror(errno)));
  string in = dir + "/jit.cpp", out = dir + "/jit";
  {
    ofstream f(in, ios::binary);
    f << __before() << source
      << "\n#line 1 \"jit, after the end\"\nint main(int, char** list) { return __builtin_ftl_exports(list); }\n";
  }
  vector<string> args{o.compiler, "-std=c++23", "-w"};
  args.insert(args.end(), o.flags.begin(), o.flags.end());
  args.insert(args.end(), {__builtin_ftl_fast_maps() ? "-fmap-nodes=1" : "-fmap-nodes=0", "-pie", "-g", in, "-o", out});
  int status = __run(args, said);
  if (!status) {
    ifstream f(out, ios::binary);
    file.assign(istreambuf_iterator<char>(f), {});
  }
  unlink(in.c_str()), unlink(out.c_str()), rmdir(dir.c_str());
  if (status == 127 && said.empty()) status = -1, errno = ENOENT;
  if (status == -1) return unexpected("cannot run " + o.compiler + ": " + strerror(errno));
  if (status) return unexpected(said.empty() ? "the compiler failed" : said);
  auto m = make_shared<__image>();
  if (string e = __place(file, *m); !e.empty()) return unexpected(e);
  module r;
  r.__image_ = move(m);
  return r;
#else
  (void)source, (void)o;
  return unexpected("jit works on Linux only");
#endif
}
}
