// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

//@section-cr ucontext.h sys/ucontext.h signal.h csignal
typedef struct ucontext_t ucontext_t;
typedef struct stack_t {
  void* ss_sp;
  int ss_flags;
  size_t ss_size;
} stack_t;
#if defined(__aarch64__)
typedef unsigned long long greg_t;
typedef greg_t gregset_t[34];
typedef struct mcontext_t {
  unsigned long long fault_address;
  unsigned long long regs[31];
  unsigned long long sp;
  unsigned long long pc;
  unsigned long long pstate;
  _Alignas(16) unsigned char __reserved[4096];
} mcontext_t;
struct ucontext_t {
  unsigned long uc_flags;
  ucontext_t* uc_link;
  stack_t uc_stack;
  sigset_t uc_sigmask;
  mcontext_t uc_mcontext;
};
#else
enum { REG_R8, REG_R9, REG_R10, REG_R11, REG_R12, REG_R13, REG_R14, REG_R15, REG_RDI, REG_RSI, REG_RBP, REG_RBX,
       REG_RDX, REG_RAX, REG_RCX, REG_RSP, REG_RIP, REG_EFL, REG_CSGSFS, REG_ERR, REG_TRAPNO, REG_OLDMASK, REG_CR2,
       NGREG };
typedef long long greg_t;
typedef greg_t gregset_t[23];
typedef struct mcontext_t {
  gregset_t gregs;
  void* fpregs;
  unsigned long long __reserved1[8];
} mcontext_t;
struct ucontext_t {
  unsigned long uc_flags;
  ucontext_t* uc_link;
  stack_t uc_stack;
  mcontext_t uc_mcontext;
  sigset_t uc_sigmask;
};
#endif
//@section cxxabi.h
const type_info* __ftl_exc_type_info();
namespace abi {
inline char* __cxa_demangle(const char*, char*, size_t*, int* status) {
  if (status) *status = -2;
  return nullptr;
}
inline std::type_info* __cxa_current_exception_type() { return const_cast<std::type_info*>(std::__ftl_exc_type_info()); }
}
//@section elf.h link.h
typedef unsigned short Elf64_Half;
typedef unsigned int Elf64_Word;
typedef int Elf64_Sword;
typedef unsigned long Elf64_Xword;
typedef long Elf64_Sxword;
typedef unsigned long Elf64_Addr;
typedef unsigned long Elf64_Off;
typedef unsigned short Elf64_Section;
typedef Elf64_Half Elf64_Versym;
constexpr int EI_NIDENT = 16, EI_MAG0 = 0, EI_MAG1 = 1, EI_MAG2 = 2, EI_MAG3 = 3, EI_CLASS = 4, EI_DATA = 5,
              EI_VERSION = 6, EI_OSABI = 7, EI_ABIVERSION = 8, EI_PAD = 9;
constexpr char ELFMAG[] = "\177ELF";
constexpr int SELFMAG = 4, ELFMAG0 = 0x7f, ELFMAG1 = 'E', ELFMAG2 = 'L', ELFMAG3 = 'F', ELFCLASSNONE = 0,
              ELFCLASS32 = 1, ELFCLASS64 = 2, ELFDATA2LSB = 1, ELFDATA2MSB = 2, EV_CURRENT = 1, ELFOSABI_SYSV = 0,
              ELFOSABI_GNU = 3;
constexpr int ET_NONE = 0, ET_REL = 1, ET_EXEC = 2, ET_DYN = 3, ET_CORE = 4, EM_386 = 3, EM_X86_64 = 62, EM_AARCH64 = 183;
constexpr int PT_NULL = 0, PT_LOAD = 1, PT_DYNAMIC = 2, PT_INTERP = 3, PT_NOTE = 4, PT_PHDR = 6, PT_TLS = 7,
              PT_GNU_EH_FRAME = 0x6474e550, PT_GNU_STACK = 0x6474e551, PT_GNU_RELRO = 0x6474e552;
constexpr int PF_X = 1, PF_W = 2, PF_R = 4;
constexpr int SHT_NULL = 0, SHT_PROGBITS = 1, SHT_SYMTAB = 2, SHT_STRTAB = 3, SHT_RELA = 4, SHT_HASH = 5,
              SHT_DYNAMIC = 6, SHT_NOTE = 7, SHT_NOBITS = 8, SHT_REL = 9, SHT_DYNSYM = 11;
constexpr int SHF_WRITE = 1, SHF_ALLOC = 2, SHF_EXECINSTR = 4, SHN_UNDEF = 0, SHN_ABS = 0xfff1, SHN_COMMON = 0xfff2;
constexpr int STB_LOCAL = 0, STB_GLOBAL = 1, STB_WEAK = 2, STT_NOTYPE = 0, STT_OBJECT = 1, STT_FUNC = 2,
              STT_SECTION = 3, STT_FILE = 4, STT_TLS = 6, STV_DEFAULT = 0, STV_HIDDEN = 2;
constexpr unsigned char ELF64_ST_BIND(unsigned char i) { return i >> 4; }
constexpr unsigned char ELF64_ST_TYPE(unsigned char i) { return i & 0xf; }
constexpr unsigned char ELF64_ST_INFO(unsigned char b, unsigned char t) { return (b << 4) + (t & 0xf); }
constexpr unsigned ELF64_R_SYM(unsigned long i) { return i >> 32; }
constexpr unsigned ELF64_R_TYPE(unsigned long i) { return i & 0xffffffff; }
struct Elf64_Ehdr {
  unsigned char e_ident[16];
  Elf64_Half e_type, e_machine;
  Elf64_Word e_version;
  Elf64_Addr e_entry;
  Elf64_Off e_phoff, e_shoff;
  Elf64_Word e_flags;
  Elf64_Half e_ehsize, e_phentsize, e_phnum, e_shentsize, e_shnum, e_shstrndx;
};
struct Elf64_Phdr {
  Elf64_Word p_type, p_flags;
  Elf64_Off p_offset;
  Elf64_Addr p_vaddr, p_paddr;
  Elf64_Xword p_filesz, p_memsz, p_align;
};
struct Elf64_Shdr {
  Elf64_Word sh_name, sh_type;
  Elf64_Xword sh_flags;
  Elf64_Addr sh_addr;
  Elf64_Off sh_offset;
  Elf64_Xword sh_size;
  Elf64_Word sh_link, sh_info;
  Elf64_Xword sh_addralign, sh_entsize;
};
struct Elf64_Sym {
  Elf64_Word st_name;
  unsigned char st_info, st_other;
  Elf64_Section st_shndx;
  Elf64_Addr st_value;
  Elf64_Xword st_size;
};
struct Elf64_Rela {
  Elf64_Addr r_offset;
  Elf64_Xword r_info;
  Elf64_Sxword r_addend;
};
struct Elf64_Nhdr {
  Elf64_Word n_namesz, n_descsz, n_type;
};
struct Elf64_Dyn {
  Elf64_Sxword d_tag;
  union {
    Elf64_Xword d_val;
    Elf64_Addr d_ptr;
  } d_un;
};
struct Elf64_Verdef {
  Elf64_Half vd_version, vd_flags, vd_ndx, vd_cnt;
  Elf64_Word vd_hash, vd_aux, vd_next;
};
struct Elf64_Verdaux {
  Elf64_Word vda_name, vda_next;
};
struct Elf64_auxv_t {
  unsigned long a_type;
  union {
    unsigned long a_val;
  } a_un;
};
struct Elf64_Rel {
  Elf64_Addr r_offset;
  Elf64_Xword r_info;
};
constexpr long DT_NULL = 0, DT_NEEDED = 1, DT_PLTRELSZ = 2, DT_PLTGOT = 3, DT_HASH = 4, DT_STRTAB = 5, DT_SYMTAB = 6,
               DT_RELA = 7, DT_RELASZ = 8, DT_RELAENT = 9, DT_STRSZ = 10, DT_SYMENT = 11, DT_INIT = 12, DT_FINI = 13,
               DT_SONAME = 14, DT_RPATH = 15, DT_SYMBOLIC = 16, DT_REL = 17, DT_RELSZ = 18, DT_RELENT = 19,
               DT_PLTREL = 20, DT_DEBUG = 21, DT_TEXTREL = 22, DT_JMPREL = 23, DT_GNU_HASH = 0x6ffffef5,
               DT_VERSYM = 0x6ffffff0, DT_VERDEF = 0x6ffffffc, DT_VERDEFNUM = 0x6ffffffd, DT_VERNEED = 0x6ffffffe,
               DT_VERNEEDNUM = 0x6fffffff;
constexpr int SHN_LORESERVE = 0xff00, VER_FLG_BASE = 1, VER_FLG_WEAK = 2, VER_NDX_LOCAL = 0, VER_NDX_GLOBAL = 1;
#if defined(__linux__)
struct dl_phdr_info {
  Elf64_Addr dlpi_addr;
  const char* dlpi_name;
  const Elf64_Phdr* dlpi_phdr;
  Elf64_Half dlpi_phnum;
  unsigned long long dlpi_adds, dlpi_subs;
  size_t dlpi_tls_modid;
  void* dlpi_tls_data;
};
unsigned long __ftl_auxval(unsigned long type);
inline int dl_iterate_phdr(int (*callback)(dl_phdr_info*, size_t, void*), void* data) {
  const Elf64_Phdr* ph = (const Elf64_Phdr*)__ftl_auxval(3);
  Elf64_Half n = (Elf64_Half)__ftl_auxval(5);
  if (!ph) return 0;
  dl_phdr_info info = {0, "", ph, n, 1, 0, 0, nullptr};
  for (Elf64_Half i = 0; i < n; ++i) {
    if (ph[i].p_type == PT_PHDR) info.dlpi_addr = (Elf64_Addr)ph - ph[i].p_vaddr;
    if (ph[i].p_type == PT_TLS) info.dlpi_tls_modid = 1;
  }
  return callback(&info, sizeof info, data);
}
#endif
//@section utility
template <class T, class U> constexpr bool cmp_equal(T t, U u) {
  if constexpr (is_signed_v<T> == is_signed_v<U>) return t == u;
  else if constexpr (is_signed_v<T>) return t < 0 ? false : (make_unsigned_t<T>)t == u;
  else return u < 0 ? false : t == (make_unsigned_t<U>)u;
}
template <class T, class U> constexpr bool cmp_less(T t, U u) {
  if constexpr (is_signed_v<T> == is_signed_v<U>) return t < u;
  else if constexpr (is_signed_v<T>) return t < 0 ? true : (make_unsigned_t<T>)t < u;
  else return u < 0 ? false : t < (make_unsigned_t<U>)u;
}
template <class T, class U> constexpr bool cmp_not_equal(T t, U u) { return !cmp_equal(t, u); }
template <class T, class U> constexpr bool cmp_greater(T t, U u) { return cmp_less(u, t); }
template <class T, class U> constexpr bool cmp_less_equal(T t, U u) { return !cmp_less(u, t); }
template <class T, class U> constexpr bool cmp_greater_equal(T t, U u) { return !cmp_less(t, u); }
template <class R, class T> constexpr bool in_range(T t) {
  R lo = numeric_limits<R>::min(), hi = numeric_limits<R>::max();
  return cmp_greater_equal(t, lo) && cmp_less_equal(t, hi);
}
//@section numeric
template <class T> concept __ftl_sat_int = __builtin_ftl_cxx26() && is_integral_v<T> && !is_const_v<T> && !is_volatile_v<T>
    && !is_same_v<T, bool> && !is_same_v<T, char> && !is_same_v<T, wchar_t> && !is_same_v<T, char8_t>
    && !is_same_v<T, char16_t> && !is_same_v<T, char32_t>;
template <__ftl_sat_int T> constexpr T saturating_add(T x, T y) noexcept {
  T z;
  if (!__builtin_add_overflow(x, y, &z)) return z;
  return is_unsigned_v<T> || x >= 0 ? numeric_limits<T>::max() : numeric_limits<T>::min();
}
template <__ftl_sat_int T> constexpr T saturating_sub(T x, T y) noexcept {
  T z;
  if (!__builtin_sub_overflow(x, y, &z)) return z;
  return is_signed_v<T> && x >= 0 ? numeric_limits<T>::max() : numeric_limits<T>::min();
}
template <__ftl_sat_int T> constexpr T saturating_mul(T x, T y) noexcept {
  T z;
  if (!__builtin_mul_overflow(x, y, &z)) return z;
  return is_signed_v<T> && (x < 0) != (y < 0) ? numeric_limits<T>::min() : numeric_limits<T>::max();
}
template <__ftl_sat_int T> constexpr T saturating_div(T x, T y) noexcept {
  if constexpr (is_signed_v<T>)
    if (x == numeric_limits<T>::min() && y == T(-1)) return numeric_limits<T>::max();
  return x / y;
}
template <__ftl_sat_int R, __ftl_sat_int T> constexpr R saturating_cast(T x) noexcept {
  if constexpr (is_signed_v<T>)
    if (x < 0) return is_unsigned_v<R> ? R(0) : sizeof(T) > sizeof(R) && x < T(numeric_limits<R>::min()) ? numeric_limits<R>::min() : R(x);
  return make_unsigned_t<T>(x) > make_unsigned_t<R>(numeric_limits<R>::max()) ? numeric_limits<R>::max() : R(x);
}
