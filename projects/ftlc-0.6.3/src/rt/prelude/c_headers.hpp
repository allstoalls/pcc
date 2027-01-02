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
struct __ftl_demangler {
  struct Ty {
    string l, r;
    bool fn = false, pack = false;
    bool tmpl = false, noret = false;
    bool arr = false;
    bool tparam = false;
    char ref = 0;
    long count = 0;
    string s() const { return l + r; }
  };
  const char* p;
  vector<Ty> subs, targs, last_targs;
  bool bad = false;
  int depth = 0;
  bool special = false;
  long seen_pack = -1, listed = 0;
  Ty one;
  long discriminator() {
    if (eat('_')) return 1;
    long n = number();
    if (!eat('_')) bad = true;
    return n + 2;
  }
  const char* tparam_end = nullptr;
  static void join(string& s, long& gap, const string& e, bool first) {
    if (first) s += e;
    else if (e.empty()) ++gap;
    else {
      for (; gap; --gap) s += ", ";
      s += ", " + e;
    }
  }
  int in_local = 0;
  int in_targs = 0;
  int in_lambda = 0;
  bool no_keep_fn = false;
  bool eat(char c) { return *p == c ? ++p, true : false; }
  Ty fail() { return bad = true, Ty(); }
  Ty keep(Ty t) { return subs.push_back(t), t; }
  long number() {
    long n = 0;
    if (*p < '0' || *p > '9') return bad = true, 0;
    while (*p >= '0' && *p <= '9' && n < 1000000) n = n * 10 + (*p++ - '0');
    return n;
  }
  string source_name() {
    long n = number();
    string s;
    for (; n > 0 && *p; --n) s += *p++;
    if (n) bad = true;
    return s.starts_with("_GLOBAL__N") ? string("(anonymous namespace)") : s;
  }
  static const char* builtin(char c) {
    switch (c) {
      case 'v': return "void"; case 'w': return "wchar_t"; case 'b': return "bool"; case 'c': return "char";
      case 'a': return "signed char"; case 'h': return "unsigned char"; case 's': return "short"; case 't': return "unsigned short";
      case 'i': return "int"; case 'j': return "unsigned int"; case 'l': return "long"; case 'm': return "unsigned long";
      case 'x': return "long long"; case 'y': return "unsigned long long"; case 'n': return "__int128";
      case 'o': return "unsigned __int128"; case 'f': return "float"; case 'd': return "double"; case 'e': return "long double";
      case 'g': return "__float128"; case 'z': return "...";
    }
    return nullptr;
  }
  static string digits(long n) {
    string s;
    do s = string(1, char('0' + n % 10)) + s;
    while (n /= 10);
    return s;
  }
  long seq() {
    long n = 0;
    if (eat('_')) return 0;
    for (; *p && *p != '_'; ++p) {
      int d = *p >= '0' && *p <= '9' ? *p - '0' : *p >= 'A' && *p <= 'Z' ? *p - 'A' + 10 : 99;
      if (d == 99 || n > 100000) return bad = true, 0;
      n = n * 36 + d;
    }
    if (!eat('_')) bad = true;
    return n + 1;
  }
  Ty subst() {
    switch (*p) {
      case 't': return ++p, Ty{"std"};
      case 'a': return ++p, Ty{"std::allocator"};
      case 'b': return ++p, Ty{"std::basic_string"};
      case 's': return ++p, Ty{"std::string"};
      case 'i': return ++p, Ty{"std::istream"};
      case 'o': return ++p, Ty{"std::ostream"};
      case 'd': return ++p, Ty{"std::iostream"};
    }
    long n = seq();
    if (bad || n >= (long)subs.size() || (in_lambda && subs[(unsigned long)n].tparam)) return fail();
    if (subs[(unsigned long)n].pack) seen_pack = subs[(unsigned long)n].count;
    return subs[(unsigned long)n];
  }
  string list(char end) {
    string s;
    long n = 0, gap = 0;
    while (!bad && !eat(end)) {
      one = arg();
      join(s, gap, one.s(), !n++);
      if (!*p && end) bad = true;
    }
    listed = n;
    return s;
  }
  Ty arg() {
    if (eat('L')) {
      if (*p == '_') return fail();
      char k = *p;
      Ty t = type();
      if (k == 'D') return eat('E') || (eat('0') && eat('E')) ? Ty{"nullptr"} : fail();
      bool neg = eat('n');
      string v;
      while (*p && *p != 'E') v += *p++;
      if (!eat('E')) return fail();
      if (neg) v = "-" + v;
      if (k == 'b') return Ty{v == "0" ? "false" : "true"};
      if (k == 'i') return Ty{v};
      if (k == 'j') return Ty{v + "u"};
      if (k == 'l') return Ty{v + "l"};
      if (k == 'm') return Ty{v + "ul"};
      if (k == 'x') return Ty{v + "ll"};
      if (k == 'y') return Ty{v + "ull"};
      if (k == 'f' || k == 'd' || k == 'e') return Ty{"(" + t.s() + ")[" + v + "]"};
      return Ty{"(" + t.s() + ")" + v};
    }
    if (eat('J')) {
      Ty t{list('E')};
      if (listed == 1) t = one;
      t.pack = true, t.count = listed;
      return t;
    }
    return *p == 'X' ? fail() : type();
  }
  string template_args(string& last) {
    vector<Ty> mine;
    string s = "<";
    long gap = 0;
    ++in_targs;
    while (!bad && !eat('E')) {
      Ty t = arg();
      join(s, gap, t.s(), mine.empty());
      mine.push_back(t);
      if (!*p) bad = true;
    }
    --in_targs;
    last_targs = mine;
    last.clear();
    return s + (s.back() == '>' && !gap ? " >" : ">");
  }
  string unqualified(const string& cls) {
    string s;
    special = false;
    if (*p >= '0' && *p <= '9') s = source_name();
    else if ((*p == 'C' && p[1] >= '1' && p[1] <= '5') || (*p == 'D' && p[1] >= '0' && p[1] <= '5')) {
      if (cls.starts_with("{")) bad = true;
      s = (*p == 'D' ? "~" : "") + cls.substr(0, cls.find("[abi:"));
      p += 2, special = true;
    }
    else if (*p == 'U' && p[1] == 'l') {
      if (!in_local) bad = true;
      p += 2;
      vector<Ty> sv;
      swap(sv, targs);
      ++in_lambda;
      string a = list('E');
      --in_lambda;
      swap(sv, targs);
      s = "{lambda(" + (a == "void" ? string() : a) + ")#" + digits(discriminator()) + "}";
    } else if (*p == 'U' && p[1] == 't') p += 2, s = "{unnamed type#" + digits(discriminator()) + "}";
    else if (*p == 'L') return ++p, unqualified(cls);
    else {
      static const char* const ops[] = {"nw new", "na new[]", "dl delete", "da delete[]", "ps+", "ng-", "ad&", "de*", "co~", "pl+", "mi-", "ml*",
          "dv/", "rm%", "an&", "or|", "eo^", "aS=", "pL+=", "mI-=", "mL*=", "dV/=", "rM%=", "aN&=", "oR|=", "eO^=", "ls<<", "rs>>",
          "lS<<=", "rS>>=", "eq==", "ne!=", "lt<", "gt>", "le<=", "ge>=", "ss<=>", "nt!", "aa&&", "oo||", "pp++", "mm--", "cm,", "pm->*",
          "pt->", "cl()", "ix[]"};
      if (*p == 'c' && p[1] == 'v') {
        p += 2;
        const char* q = p + 1;
        while (*p == 'T' && *q && *q != '_') ++q;
        if (*p == 'T' && *q == '_' && q[1] == 'I') bad = true;
        string t = "operator " + type().s();
        return special = true, t;
      }
      for (const char* o : ops)
        if (*p == o[0] && p[1] == o[1]) {
          p += 2;
          s = string("operator") + (o + 2);
          break;
        }
      if (s.empty()) bad = true;
    }
    while (*p == 'B') ++p, s += "[abi:" + source_name() + "]";
    return s;
  }
  Ty nested() {
    string q, cur, last;
    bool tmpl = false, noret = false;
    for (;; ++p)
      if (*p == 'K') q = " const" + q;
      else if (*p == 'V') q = " volatile" + q;
      else if (*p == 'r') q = " restrict" + q;
      else break;
    if (eat('R')) q += " &";
    else if (eat('O')) q += " &&";
    while (!bad && !eat('E')) {
      bool was = noret;
      tmpl = noret = false;
      if (*p == 'S') {
        ++p;
        static const char* const full[] = {"sbasic_string<char, std::char_traits<char>, std::allocator<char> >",
            "ibasic_istream<char, std::char_traits<char> >", "obasic_ostream<char, std::char_traits<char> >",
            "dbasic_iostream<char, std::char_traits<char> >"};
        const char* f = nullptr;
        if (cur.empty() && (p[1] == 'C' || p[1] == 'D'))
          for (const char* x : full)
            if (*p == x[0]) f = x + 1;
        if (f) {
          ++p, cur = string("std::") + f;
          last = cur.substr(5, cur.find('<') - 5);
          continue;
        }
        cur = subst().s();
        unsigned long c = cur.rfind(':');
        last = cur.substr(c == string::npos ? 0 : c + 1);
        continue;
      }
      if (*p == 'T') {
        cur = type().s();
        continue;
      }
      if (eat('I')) {
        string keep_last = last;
        cur += (cur.ends_with("<") ? " " : "") + template_args(last);
        last = keep_last;
        tmpl = true, noret = was;
      } else {
        last = unqualified(last);
        cur += (cur.empty() ? "" : "::") + last;
        noret = special;
      }
      if (*p != 'E') subs.push_back(Ty{cur});
      if (!*p) bad = true;
    }
    Ty t{cur};
    t.r = q;
    t.tmpl = tmpl, t.noret = noret;
    return t;
  }
  Ty name(bool is_type) {
    if (eat('N')) {
      Ty t = nested();
      return is_type ? keep(t) : t;
    }
    if (eat('Z')) {
      if (in_targs) return fail();
      string f = encoding(false);
      if (!eat('E')) return fail();
      if (eat('s')) return Ty{f + "::string literal"};
      ++in_local;
      Ty t = name(false);
      --in_local;
      if (*p == '_') {
        ++p;
        if (eat('_')) number(), eat('_');
        else number();
      }
      t.l = f + "::" + t.l;
      return is_type ? keep(t) : t;
    }
    string cur, last;
    bool known = false;
    special = false;
    if (*p == 'S' && p[1] == 't') p += 2, last = unqualified(""), cur = "std::" + last;
    else if (*p == 'S') {
      ++p;
      Ty s = subst();
      if (*p != 'I') return s;
      cur = s.s(), known = true;
    }
    else last = cur = unqualified("");
    Ty t;
    t.noret = special;
    if (*p == 'I') {
      if (!known) subs.push_back(Ty{cur});
      ++p;
      cur += (cur.ends_with("<") ? " " : "") + template_args(last);
      known = false;
      t.tmpl = true;
    }
    t.l = cur;
    return !known && is_type ? keep(t) : t;
  }
  static Ty wrap(Ty t, const char* mark) {
    if (t.fn) return Ty{t.l + "(" + mark, (t.arr ? ") " : ")") + t.r};
    t.l += mark;
    return t;
  }
  Ty type() {
    if (bad || !*p || ++depth > 200) return fail();
    Ty t = type_at();
    --depth;
    return t;
  }
  Ty type_at() {
    if (const char* b = builtin(*p)) return ++p, Ty{b};
    switch (*p) {
      case 'P': return ++p, keep(wrap(type(), "*"));
      case 'R': case 'O': {
        char k = *p++ == 'R' ? 1 : 2;
        Ty t = type();
        if (t.ref) {
          if (k == 1 && t.ref == 2) t.l.pop_back(), t.ref = 1;
          return keep(t);
        }
        t = wrap(t, k == 1 ? "&" : "&&");
        t.ref = k;
        return keep(t);
      }
      case 'K': case 'V': case 'r': {
        const char* q = *p == 'K' ? " const" : *p == 'V' ? " volatile" : " restrict";
        ++p;
        no_keep_fn = *p == 'F';
        Ty t = type();
        if (!t.fn && t.l.ends_with(q)) return keep(t);
        t.ref = 0;
        if (t.arr) {
          if (t.l.ends_with(" ")) t.l.pop_back();
          t.l += string(q) + " ";
        } else if (t.fn) t.r += q;
        else t.l += q;
        return keep(t);
      }
      case 'F': {
        ++p;
        bool nk = no_keep_fn;
        no_keep_fn = false;
        eat('Y');
        Ty ret = type();
        string a = list('E');
        Ty t{ret.l + (ret.r.empty() ? " " : ""), "(" + (a == "void" ? string() : a) + ")" + ret.r};
        t.fn = true;
        return nk ? t : keep(t);
      }
      case 'A': {
        ++p;
        string n;
        while (*p && *p != '_') n += *p++;
        if (!eat('_')) return fail();
        Ty e = type();
        Ty t{e.l + (e.fn || e.l.ends_with(" ") ? "" : " "), "[" + n + "]" + e.r};
        t.fn = t.arr = true;
        return keep(t);
      }
      case 'M': {
        ++p;
        string c = type().s();
        Ty m = type();
        string mark = c + "::*";
        return keep(m.fn ? wrap(m, mark.c_str()) : Ty{m.l + " " + mark, m.r});
      }
      case 'T': {
        ++p;
        long n = seq();
        Ty t = !bad && n < (long)targs.size() ? targs[(unsigned long)n] : fail();
        tparam_end = p;
        t.tparam = true;
        if (t.pack) seen_pack = t.count;
        subs.push_back(t);
        if (*p == 'I') {
          string last;
          ++p;
          t.l += template_args(last);
          subs.push_back(t);
        }
        return t;
      }
      case 'D':
        switch (p[1]) {
          case 'n': return p += 2, Ty{"decltype(nullptr)"};
          case 'i': return p += 2, Ty{"char32_t"};
          case 's': return p += 2, Ty{"char16_t"};
          case 'u': return p += 2, Ty{"char8_t"};
          case 'a': return p += 2, Ty{"auto"};
          case 'c': return p += 2, Ty{"decltype(auto)"};
          case 'p': {
            p += 2;
            const char* at = p;
            long sv = seen_pack;
            seen_pack = -1;
            Ty t = type();
            if (!(*at == 'T' && tparam_end == p) && seen_pack >= 0) {
              if (seen_pack > 1) return fail();
              if (!seen_pack) t = Ty{};
              t.pack = true, t.count = seen_pack;
            }
            seen_pack = sv;
            return keep(t);
          }
          case 'o': {
            p += 2;
            no_keep_fn = *p == 'F';
            Ty t = type();
            t.r += " noexcept";
            return keep(t);
          }
        }
        return fail();
    }
    return name(true);
  }
  string encoding(bool with_ret = true) {
    vector<Ty> outer = targs;
    struct Restore {
      vector<Ty>& to;
      vector<Ty>& from;
      ~Restore() { swap(to, from); }
    } restore{targs, outer};
    Ty n = name(false);
    if (n.tmpl) targs = last_targs;
    if (!*p || *p == 'E' || *p == '.') return n.s();
    Ty ret;
    if (n.tmpl && !n.noret) ret = type();
    if (!with_ret) ret = Ty{};
    string a;
    long gap = 0;
    for (bool first = true; !bad && *p && *p != 'E' && *p != '.'; first = false) join(a, gap, type().s(), first);
    string l = ret.l.empty() || !ret.r.empty() ? ret.l : ret.l + " ";
    return l + n.l + "(" + (a == "void" ? string() : a) + ")" + n.r + ret.r;
  }
};
inline char* __ftl_demangle(const char* m, char* buf, size_t* n, int* status) {
  int none;
  if (!status) status = &none;
  if (!m || (buf && !n)) return *status = -3, nullptr;
  __ftl_demangler d{m};
  string s;
  if (m[0] == '_' && m[1] == 'Z') d.p += 2, s = d.encoding();
  else s = d.type().s();
  if (*d.p == '.' && m[0] == '_') s += " [clone " + string(d.p) + "]", d.p += strlen(d.p);
  if (d.bad || *d.p) return *status = -2, nullptr;
  if (!buf || *n < s.size() + 1) {
    char* b = (char*)realloc(buf, s.size() + 1);
    if (!b) return *status = -1, nullptr;
    buf = b;
    if (n) *n = s.size() + 1;
  }
  memcpy(buf, s.c_str(), s.size() + 1);
  *status = 0;
  return buf;
}
//@cuda
namespace __cxxabiv1 {
class __forced_unwind { virtual ~__forced_unwind() {} virtual void __pure_dummy() = 0; };
//@else
namespace abi {
//@end-cuda
inline char* __cxa_demangle(const char* m, char* buf, size_t* n, int* status) { return std::__ftl_demangle(m, buf, n, status); }
inline std::type_info* __cxa_current_exception_type() { return const_cast<std::type_info*>(std::__ftl_exc_type_info()); }
}
//@cuda
namespace abi = __cxxabiv1;
//@end-cuda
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
struct link_map {
  Elf64_Addr l_addr;
  char* l_name;
  Elf64_Dyn* l_ld;
  link_map *l_next, *l_prev;
};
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
template <class T> constexpr bool __ftl_std_int = is_integral_v<T> && !is_const_v<T> && !is_volatile_v<T>
    && !is_same_v<T, bool> && !is_same_v<T, char> && !is_same_v<T, wchar_t> && !is_same_v<T, char8_t>
    && !is_same_v<T, char16_t> && !is_same_v<T, char32_t>;
template <class T, class U> constexpr bool cmp_equal(T t, U u) {
  static_assert(__ftl_std_int<T> && __ftl_std_int<U>, "an integer type is needed: not bool, a character type or a floating-point type");
  if constexpr (is_signed_v<T> == is_signed_v<U>) return t == u;
  else if constexpr (is_signed_v<T>) return t < 0 ? false : (make_unsigned_t<T>)t == u;
  else return u < 0 ? false : t == (make_unsigned_t<U>)u;
}
template <class T, class U> constexpr bool cmp_less(T t, U u) {
  static_assert(__ftl_std_int<T> && __ftl_std_int<U>, "an integer type is needed: not bool, a character type or a floating-point type");
  if constexpr (is_signed_v<T> == is_signed_v<U>) return t < u;
  else if constexpr (is_signed_v<T>) return t < 0 ? true : (make_unsigned_t<T>)t < u;
  else return u < 0 ? false : t < (make_unsigned_t<U>)u;
}
template <class T, class U> constexpr bool cmp_not_equal(T t, U u) { return !cmp_equal(t, u); }
template <class T, class U> constexpr bool cmp_greater(T t, U u) { return cmp_less(u, t); }
template <class T, class U> constexpr bool cmp_less_equal(T t, U u) { return !cmp_less(u, t); }
template <class T, class U> constexpr bool cmp_greater_equal(T t, U u) { return !cmp_less(t, u); }
template <class R, class T> constexpr bool in_range(T t) {
  static_assert(__ftl_std_int<R> && __ftl_std_int<T>, "an integer type is needed: not bool, a character type or a floating-point type");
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
