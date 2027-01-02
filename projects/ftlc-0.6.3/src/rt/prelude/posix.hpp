// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

//@cuda
//@section-cr sys/utsname.h sys/sysinfo.h err.h error.h execinfo.h pwd.h grp.h glob.h ftw.h termios.h
//@else
//@section-cr sys/utsname.h sys/sysinfo.h err.h error.h pwd.h grp.h glob.h ftw.h termios.h
//@end-cuda
struct utsname { char sysname[65], nodename[65], release[65], version[65], machine[65], domainname[65]; };
#if defined(__aarch64__)
#define __FTL_SYS_UNAME 160
#else
#define __FTL_SYS_UNAME 63
#endif
#if defined(__ftl_host_os__)
int uname(struct utsname* u) { return (int)__ftl_sysret(__FTL_NR_uname((long)u, 0, 0, 0, 0, 0)); }
#else
int uname(struct utsname* u) { return (int)syscall(__FTL_SYS_UNAME, (long)u); }
struct sysinfo {
  long uptime;
  unsigned long loads[3];
  unsigned long totalram, freeram, sharedram, bufferram, totalswap, freeswap;
  unsigned short procs, pad;
  unsigned long totalhigh, freehigh;
  unsigned int mem_unit;
};
#if defined(__aarch64__)
#define __FTL_SYS_SYSINFO 179
#else
#define __FTL_SYS_SYSINFO 99
#endif
int sysinfo(struct sysinfo* info) { return (int)syscall(__FTL_SYS_SYSINFO, (long)info); }
#endif
long __ftl_phys_pages(int avail);
int get_nprocs(void) { return (int)sysconf(84); }
int get_nprocs_conf(void) { return (int)sysconf(83); }
long get_phys_pages(void) { return __ftl_phys_pages(0); }
long get_avphys_pages(void) { return __ftl_phys_pages(1); }
void __ftl_warn(int with_errno, const char* f, va_list ap) {
  int e = errno;
  __ftl_progname_init();
  fprintf(stderr, "%s: ", program_invocation_short_name);
  if (f) vfprintf(stderr, f, ap);
  if (with_errno) fprintf(stderr, f ? ": %s\n" : "%s\n", strerror(e));
  else fputc('\n', stderr);
}
unsigned error_message_count;
int error_one_per_line;
void (*error_print_progname)(void);
void __ftl_verror(int status, int errnum, const char* file, unsigned line, const char* f, va_list ap, int at) {
  static const char* of;
  static unsigned ol;
  if (at && error_one_per_line) {
    if (ol == line && (file == of || (of && file && !strcmp(of, file)))) return;
    of = file, ol = line;
  }
  fflush(stdout);
  __ftl_progname_init();
  if (error_print_progname) error_print_progname();
  else fprintf(stderr, "%s:", program_invocation_name);
  if (file) fprintf(stderr, "%s:%u: ", file, line);
  else if (at || !error_print_progname) fputc(' ', stderr);
  vfprintf(stderr, f, ap);
  if (errnum) fprintf(stderr, ": %s", strerror(errnum));
  fputc('\n', stderr);
  ++error_message_count;
  if (status) exit(status);
}
void error(int status, int errnum, const char* f, ...) {
  va_list ap;
  va_start(ap, f);
  __ftl_verror(status, errnum, 0, 0, f, ap, 0);
  va_end(ap);
}
void error_at_line(int status, int errnum, const char* file, unsigned line, const char* f, ...) {
  va_list ap;
  va_start(ap, f);
  __ftl_verror(status, errnum, file, line, f, ap, 1);
  va_end(ap);
}
//@cuda
int backtrace(void** frames, int n) { return 0; }
char** backtrace_symbols(void* const* frames, int n) { return (char**)malloc((size_t)(n < 1 ? 1 : n) * sizeof(char*)); }
void backtrace_symbols_fd(void* const* frames, int n, int fd) {}
//@end-cuda
void vwarn(const char* f, va_list ap) { __ftl_warn(1, f, ap); }
void vwarnx(const char* f, va_list ap) { __ftl_warn(0, f, ap); }
void verr(int status, const char* f, va_list ap) { __ftl_warn(1, f, ap); exit(status); }
void verrx(int status, const char* f, va_list ap) { __ftl_warn(0, f, ap); exit(status); }
void warn(const char* f, ...) {
  va_list ap;
  va_start(ap, f);
  __ftl_warn(1, f, ap);
  va_end(ap);
}
void warnx(const char* f, ...) {
  va_list ap;
  va_start(ap, f);
  __ftl_warn(0, f, ap);
  va_end(ap);
}
void err(int status, const char* f, ...) {
  va_list ap;
  va_start(ap, f);
  __ftl_warn(1, f, ap);
  exit(status);
}
void errx(int status, const char* f, ...) {
  va_list ap;
  va_start(ap, f);
  __ftl_warn(0, f, ap);
  exit(status);
}
struct passwd { char* pw_name; char* pw_passwd; uid_t pw_uid; gid_t pw_gid; char* pw_gecos; char* pw_dir; char* pw_shell; };
struct group { char* gr_name; char* gr_passwd; gid_t gr_gid; char** gr_mem; };
int __ftl_db_split(char* s, char** f, int fields) {
  unsigned long n = strlen(s);
  if (n && s[n - 1] == '\n') s[--n] = 0;
  for (int i = 0; i < fields; i++) {
    f[i] = s;
    char* c = strchr(s, ':');
    if (!c) return i == fields - 1;
    if (i < fields - 1) *c = 0;
    s = c + 1;
  }
  return 1;
}
unsigned __ftl_db_id(const char* s) {
  unsigned v = 0;
  while (*s >= '0' && *s <= '9') v = v * 10 + (unsigned)(*s++ - '0');
  return v;
}
int __ftl_pw_fill(const char* line, struct passwd* pw, char* buf, unsigned long len) {
  unsigned long n = strlen(line);
  if (n + 1 > len) return 34;
  memcpy(buf, line, n + 1);
  char* f[7];
  if (!__ftl_db_split(buf, f, 7)) return 2;
  pw->pw_name = f[0], pw->pw_passwd = f[1], pw->pw_uid = __ftl_db_id(f[2]), pw->pw_gid = __ftl_db_id(f[3]);
  pw->pw_gecos = f[4], pw->pw_dir = f[5], pw->pw_shell = f[6];
  return 0;
}
int __ftl_gr_fill(const char* line, struct group* gr, char* buf, unsigned long len) {
  unsigned long n = strlen(line), members = 1;
  for (const char* c = line; *c; c++) members += *c == ',';
  unsigned long at = (((unsigned long)buf + n + 1 + 7) & ~7UL) - (unsigned long)buf;
  if (at + (members + 1) * sizeof(char*) > len) return 34;
  memcpy(buf, line, n + 1);
  char* f[4];
  if (!__ftl_db_split(buf, f, 4)) return 2;
  char** mem = (char**)(buf + at);
  gr->gr_name = f[0], gr->gr_passwd = f[1], gr->gr_gid = __ftl_db_id(f[2]), gr->gr_mem = mem;
  unsigned long k = 0;
  for (char* s = f[3]; *s;) {
    char* c = strchr(s, ',');
    if (c) *c = 0;
    if (*s) mem[k++] = s;
    if (!c) break;
    s = c + 1;
  }
  mem[k] = 0;
  return 0;
}
#if defined(__ftl_host_os__)
char* __ftl_host_db_find(int groups, const char* name, unsigned id);
char* __ftl_db_find(const char* path, const char* name, unsigned id) { return __ftl_host_db_find(path[5] == 'g', name, id); }
#else
char* __ftl_db_find(const char* path, const char* name, unsigned id) {
  FILE* fp = fopen(path, "re");
  if (!fp) return 0;
  char* line = 0;
  unsigned long cap = 0;
  while (getdelim(&line, &cap, '\n', fp) > 0) {
    char* c = strchr(line, ':');
    if (!c || line[0] == '+' || line[0] == '-' || line[0] == '#') continue;
    int hit;
    if (name) hit = (unsigned long)(c - line) == strlen(name) && !strncmp(line, name, c - line);
    else {
      char* d = strchr(c + 1, ':');
      hit = d && d[1] >= '0' && d[1] <= '9' && __ftl_db_id(d + 1) == id;
    }
    if (hit) {
      fclose(fp);
      return line;
    }
  }
  free(line);
  fclose(fp);
  return 0;
}
#endif
int __ftl_getpw_r(const char* name, unsigned id, struct passwd* pw, char* buf, unsigned long len, struct passwd** out) {
  *out = 0;
  char* line = __ftl_db_find("/etc/passwd", name, id);
  if (!line) return 0;
  int r = __ftl_pw_fill(line, pw, buf, len);
  free(line);
  if (r == 34) return 34;
  if (!r) *out = pw;
  return 0;
}
int __ftl_getgr_r(const char* name, unsigned id, struct group* gr, char* buf, unsigned long len, struct group** out) {
  *out = 0;
  char* line = __ftl_db_find("/etc/group", name, id);
  if (!line) return 0;
  int r = __ftl_gr_fill(line, gr, buf, len);
  free(line);
  if (r == 34) return 34;
  if (!r) *out = gr;
  return 0;
}
int getpwnam_r(const char* name, struct passwd* pw, char* buf, unsigned long len, struct passwd** out) {
  return __ftl_getpw_r(name, 0, pw, buf, len, out);
}
int getpwuid_r(uid_t uid, struct passwd* pw, char* buf, unsigned long len, struct passwd** out) {
  return __ftl_getpw_r(0, uid, pw, buf, len, out);
}
int getgrnam_r(const char* name, struct group* gr, char* buf, unsigned long len, struct group** out) {
  return __ftl_getgr_r(name, 0, gr, buf, len, out);
}
int getgrgid_r(gid_t gid, struct group* gr, char* buf, unsigned long len, struct group** out) {
  return __ftl_getgr_r(0, gid, gr, buf, len, out);
}
struct passwd __ftl_pw[3];
struct group __ftl_gr[3];
char* __ftl_pw_buf[3];
char* __ftl_gr_buf[3];
struct passwd* __ftl_getpw(const char* name, unsigned id, int slot) {
  char* line = __ftl_db_find("/etc/passwd", name, id);
  if (!line) return 0;
  unsigned long len = strlen(line) + 1;
  char* buf = (char*)malloc(len);
  int r = __ftl_pw_fill(line, &__ftl_pw[slot], buf, len);
  free(line);
  free(__ftl_pw_buf[slot]);
  __ftl_pw_buf[slot] = buf;
  return r ? 0 : &__ftl_pw[slot];
}
struct group* __ftl_getgr(const char* name, unsigned id, int slot) {
  char* line = __ftl_db_find("/etc/group", name, id);
  if (!line) return 0;
  unsigned long len = strlen(line) * (1 + sizeof(char*)) + 64;
  char* buf = (char*)malloc(len);
  int r = __ftl_gr_fill(line, &__ftl_gr[slot], buf, len);
  free(line);
  free(__ftl_gr_buf[slot]);
  __ftl_gr_buf[slot] = buf;
  return r ? 0 : &__ftl_gr[slot];
}
struct passwd* getpwnam(const char* name) { return __ftl_getpw(name, 0, 0); }
struct passwd* getpwuid(uid_t uid) { return __ftl_getpw(0, uid, 1); }
struct group* getgrnam(const char* name) { return __ftl_getgr(name, 0, 0); }
struct group* getgrgid(gid_t gid) { return __ftl_getgr(0, gid, 1); }
FILE* __ftl_pw_ent;
FILE* __ftl_gr_ent;
void setpwent(void) { if (__ftl_pw_ent) rewind(__ftl_pw_ent); }
void endpwent(void) { if (__ftl_pw_ent) fclose(__ftl_pw_ent); __ftl_pw_ent = 0; }
void setgrent(void) { if (__ftl_gr_ent) rewind(__ftl_gr_ent); }
void endgrent(void) { if (__ftl_gr_ent) fclose(__ftl_gr_ent); __ftl_gr_ent = 0; }
struct passwd* getpwent(void) {
  if (!__ftl_pw_ent && !(__ftl_pw_ent = fopen("/etc/passwd", "re"))) return 0;
  char* line = 0;
  unsigned long cap = 0;
  while (getdelim(&line, &cap, '\n', __ftl_pw_ent) > 0) {
    unsigned long len = strlen(line) + 1;
    char* buf = (char*)malloc(len);
    if (line[0] != '+' && line[0] != '-' && line[0] != '#' && !__ftl_pw_fill(line, &__ftl_pw[2], buf, len)) {
      free(__ftl_pw_buf[2]);
      __ftl_pw_buf[2] = buf;
      free(line);
      return &__ftl_pw[2];
    }
    free(buf);
  }
  free(line);
  return 0;
}
struct group* getgrent(void) {
  if (!__ftl_gr_ent && !(__ftl_gr_ent = fopen("/etc/group", "re"))) return 0;
  char* line = 0;
  unsigned long cap = 0;
  while (getdelim(&line, &cap, '\n', __ftl_gr_ent) > 0) {
    unsigned long len = strlen(line) * (1 + sizeof(char*)) + 64;
    char* buf = (char*)malloc(len);
    if (line[0] != '+' && line[0] != '-' && line[0] != '#' && !__ftl_gr_fill(line, &__ftl_gr[2], buf, len)) {
      free(__ftl_gr_buf[2]);
      __ftl_gr_buf[2] = buf;
      free(line);
      return &__ftl_gr[2];
    }
    free(buf);
  }
  free(line);
  return 0;
}
typedef struct {
  unsigned long gl_pathc;
  char** gl_pathv;
  unsigned long gl_offs;
  int gl_flags;
  void (*gl_closedir)(void*);
  void* (*gl_readdir)(void*);
  void* (*gl_opendir)(const char*);
  int (*gl_lstat)(const char*, void*);
  int (*gl_stat)(const char*, void*);
} glob_t;
DIR* opendir(const char* path);
struct dirent* readdir(DIR* d);
int lstat(const char* path, struct stat* st);
int getuid(void);
struct __ftl_paths { char** v; unsigned long n, cap; };
void __ftl_paths_add(struct __ftl_paths* p, char* s) {
  if (p->n == p->cap) {
    p->cap = p->cap ? p->cap * 2 : 16;
    p->v = (char**)realloc(p->v, p->cap * sizeof(char*));
  }
  p->v[p->n++] = s;
}
int __ftl_glob_magic(const char* p, unsigned long n, int noescape) {
  for (unsigned long i = 0; i < n; i++) {
    if (p[i] == '?' || p[i] == '*') return 1;
    if (p[i] == '\\' && !noescape && i + 1 < n) i++;
    else if (p[i] == '[')
      for (unsigned long j = i + 1; j < n; j++)
        if (p[j] == ']') return 1;
  }
  return 0;
}
char* __ftl_glob_unescape(const char* p, unsigned long n, int noescape) {
  char* r = (char*)malloc(n + 1);
  unsigned long k = 0;
  for (unsigned long i = 0; i < n; i++) {
    if (p[i] == '\\' && !noescape && i + 1 < n) i++;
    r[k++] = p[i];
  }
  r[k] = 0;
  return r;
}
int __ftl_glob_isdir(const char* path) {
  struct stat st;
  return stat(path, &st) == 0 && S_ISDIR(st.st_mode);
}
char* __ftl_glob_join(const char* dir, const char* name, int mark) {
  unsigned long a = dir ? strlen(dir) : 0, b = strlen(name);
  int slash = a && !(a == 1 && dir[0] == '/');
  char* r = (char*)malloc(a + slash + b + 2);
  if (a) memcpy(r, dir, a);
  if (slash) r[a] = '/';
  memcpy(r + a + slash, name, b + 1);
  if (mark && __ftl_glob_isdir(r)) r[a + slash + b] = '/', r[a + slash + b + 1] = 0;
  return r;
}
int __ftl_glob_in(const char* pat, unsigned long n, int flags, int (*errfunc)(const char*, int),
                  struct __ftl_paths* out, int onlydir) {
  int noescape = flags & 64, mark = flags & 2;
  unsigned long slash = n;
  while (slash > 0 && pat[slash - 1] != '/') slash--;
  if (slash == n && n > 0) {
    unsigned long m = n;
    while (m > 0 && pat[m - 1] == '/') m--;
    if (m == 0) {
      __ftl_paths_add(out, __ftl_glob_unescape(pat, n, noescape));
      return 0;
    }
    struct __ftl_paths sub = {0, 0, 0};
    int r = __ftl_glob_in(pat, m, flags & ~2, errfunc, &sub, 1);
    for (unsigned long i = 0; i < sub.n; i++) {
      unsigned long k = strlen(sub.v[i]);
      sub.v[i] = (char*)realloc(sub.v[i], k + 2);
      sub.v[i][k] = '/', sub.v[i][k + 1] = 0;
      __ftl_paths_add(out, sub.v[i]);
    }
    free(sub.v);
    return r;
  }
  const char* base = pat + slash;
  unsigned long bn = n - slash, dn = slash > 1 ? slash - 1 : 1;
  struct __ftl_paths dirs = {0, 0, 0};
  int r = 0;
  if (!slash) __ftl_paths_add(&dirs, 0);
  else if (__ftl_glob_magic(pat, dn, noescape)) r = __ftl_glob_in(pat, dn, flags & ~2, errfunc, &dirs, 1);
  else __ftl_paths_add(&dirs, __ftl_glob_unescape(pat, dn, noescape));
  int magic = __ftl_glob_magic(base, bn, noescape);
  char* bpat = magic ? strndup(base, bn) : __ftl_glob_unescape(base, bn, noescape);
  for (unsigned long d = 0; d < dirs.n && !r; d++) {
    const char* dir = dirs.v[d];
    if (!magic) {
      char* path = __ftl_glob_join(dir, bpat, 0);
      struct stat st;
      if (lstat(path, &st) == 0 && (!onlydir || __ftl_glob_isdir(path))) {
        if (mark && __ftl_glob_isdir(path)) {
          free(path);
          path = __ftl_glob_join(dir, bpat, 1);
        }
        __ftl_paths_add(out, path);
      } else free(path);
      continue;
    }
    DIR* dp = opendir(dir ? dir : ".");
    if (!dp) {
      if (errno != 20 && ((errfunc && errfunc(dir ? dir : ".", errno)) || (flags & 1))) r = 2;
      continue;
    }
    struct dirent* e;
    int fl = (noescape ? 2 : 0) | ((flags & 128) ? 0 : 4);
    while ((e = readdir(dp))) {
      if (fnmatch(bpat, e->d_name, fl)) continue;
      char* path = __ftl_glob_join(dir, e->d_name, mark);
      if (onlydir && e->d_type != 4 && (e->d_type != 0 && e->d_type != 10 ? 1 : !__ftl_glob_isdir(path))) {
        free(path);
        continue;
      }
      __ftl_paths_add(out, path);
    }
    closedir(dp);
  }
  for (unsigned long d = 0; d < dirs.n; d++) free(dirs.v[d]);
  free(dirs.v);
  free(bpat);
  return r;
}
int __ftl_glob_cmp(const void* a, const void* b) { return strcoll(*(char* const*)a, *(char* const*)b); }
int __ftl_glob_run(const char* pattern, int flags, int (*errfunc)(const char*, int), glob_t* g) {
  if (!pattern || (flags & ~0x7eff)) {
    errno = 22;
    return -1;
  }
  if (!(flags & 32)) {
    g->gl_pathc = 0;
    if (!(flags & 8)) g->gl_offs = 0;
    g->gl_pathv = 0;
  }
  unsigned long offs = (flags & 8) ? g->gl_offs : 0, old = g->gl_pathc;
  int noescape = flags & 64;
  if (flags & 1024) {
    const char *open = 0, *close = 0;
    int depth = 0;
    for (const char* c = pattern; *c && !close; c++) {
      if (*c == '\\' && !noescape && c[1]) c++;
      else if (*c == '{' && !depth++) open = c;
      else if (*c == '}' && depth && !--depth) close = c;
    }
    if (close) {
      unsigned long pre = (unsigned long)(open - pattern), rest = strlen(close + 1);
      const char* alt = open + 1;
      for (const char* c = open + 1;; c++) {
        if (*c == '\\' && !noescape && c[1] && c != close) { c++; continue; }
        if (*c == '{') depth++;
        else if (*c == '}' && depth && c != close) depth--;
        else if ((*c == ',' && !depth) || c == close) {
          unsigned long an = (unsigned long)(c - alt);
          char* one = (char*)malloc(pre + an + rest + 1);
          memcpy(one, pattern, pre);
          memcpy(one + pre, alt, an);
          memcpy(one + pre + an, close + 1, rest + 1);
          int r = glob(one, (flags & ~(16 | 2048)) | 32, errfunc, g);
          free(one);
          if (r && r != 3) return r;
          alt = c + 1;
          if (c == close) break;
        }
      }
      if (g->gl_pathc != old) return 0;
      if (!(flags & (16 | 2048))) return 3;
    }
  }
  char* expanded = 0;
  const char* pat = pattern;
  if ((flags & (4096 | 16384)) && pattern[0] == '~') {
    const char* end = strchr(pattern, '/');
    unsigned long un = end ? (unsigned long)(end - pattern - 1) : strlen(pattern + 1);
    const char* home = 0;
    if (!un) {
      home = getenv("HOME");
      if (!home) {
        struct passwd* pw = getpwuid((uid_t)getuid());
        home = pw ? pw->pw_dir : 0;
      }
    } else {
      char* user = strndup(pattern + 1, un);
      struct passwd* pw = getpwnam(user);
      free(user);
      home = pw ? pw->pw_dir : 0;
    }
    if (home) {
      unsigned long hn = strlen(home), tn = strlen(pattern + 1 + un);
      expanded = (char*)malloc(hn + tn + 1);
      memcpy(expanded, home, hn);
      memcpy(expanded + hn, pattern + 1 + un, tn + 1);
      pat = expanded;
    } else if (flags & 16384) return 3;
  }
  unsigned long n = strlen(pat), last = n;
  while (last > 0 && pat[last - 1] != '/') last--;
  int magic = __ftl_glob_magic(pat, n, noescape);
  int magchar = __ftl_glob_magic(pat + last, n - last, noescape) || (!noescape && strchr(pat + last, '\\'));
  struct __ftl_paths found = {0, 0, 0};
  int r = 0;
  if (n) r = __ftl_glob_in(pat, n, flags, errfunc, &found, (flags & 8192) != 0);
  free(expanded);
  if (!r && !found.n) {
    if ((flags & 16) || ((flags & 2048) && !magic)) __ftl_paths_add(&found, strdup(pattern));
    else r = 3;
  }
  if (r) {
    for (unsigned long i = 0; i < found.n; i++) free(found.v[i]);
    free(found.v);
    return r;
  }
  if (!(flags & 4) && found.n > 1) qsort(found.v, found.n, sizeof(char*), __ftl_glob_cmp);
  char** v = (char**)realloc(g->gl_pathv, (offs + old + found.n + 1) * sizeof(char*));
  if (!v) return 1;
  if (!old)
    for (unsigned long i = 0; i < offs; i++) v[i] = 0;
  for (unsigned long i = 0; i < found.n; i++) v[offs + old + i] = found.v[i];
  v[offs + old + found.n] = 0;
  free(found.v);
  g->gl_pathv = v;
  g->gl_pathc = old + found.n;
  g->gl_flags = flags | (magchar ? 256 : 0);
  return 0;
}
int glob(const char* pattern, int flags, int (*errfunc)(const char*, int), glob_t* g) {
  if (!pattern || (flags & 64) || !strstr(pattern, "\\/")) return __ftl_glob_run(pattern, flags, errfunc, g);
  char *clean = strdup(pattern), *d = clean;
  for (const char* p = pattern; *p; p++) {
    if (*p == '\\' && p[1] == '/') continue;
    if (*p == '\\' && p[1]) *d++ = *p++;
    *d++ = *p;
  }
  *d = 0;
  int r = __ftl_glob_run(clean, flags, errfunc, g);
  free(clean);
  return r;
}
void globfree(glob_t* g) {
  if (g->gl_pathv) {
    for (unsigned long i = 0; i < g->gl_pathc; i++) free(g->gl_pathv[g->gl_offs + i]);
    free(g->gl_pathv);
  }
  g->gl_pathv = 0;
}
struct FTW { int base; int level; };
struct __ftl_ftw_up { unsigned long dev, ino; struct __ftl_ftw_up* up; };
struct __ftl_ftw {
  int (*nfn)(const char*, const struct stat*, int, struct FTW*);
  int (*fn)(const char*, const struct stat*, int);
  int flags;
  unsigned long dev;
  char* path;
  unsigned long cap;
  struct __ftl_ftw_up* up;
};
int __ftl_ftw_call(struct __ftl_ftw* w, const struct stat* st, int type, int base, int level) {
  if (w->fn) return w->fn(w->path, st, type);
  struct FTW f;
  f.base = base;
  f.level = level;
  return w->nfn(w->path, st, type, &f);
}
int __ftl_ftw_walk(struct __ftl_ftw* w, unsigned long len, int base, int level) {
  struct stat st;
  int phys = w->flags & 1, type = 0, r;
  if ((phys ? lstat(w->path, &st) : stat(w->path, &st)) < 0) {
    if (errno == 40) return -1;
    if (!phys && lstat(w->path, &st) == 0 && S_ISLNK(st.st_mode)) type = w->nfn ? 6 : 3;
    else if (level == 0) return -1;
    else type = 3;
  } else if (S_ISDIR(st.st_mode)) type = 1;
  else if (S_ISLNK(st.st_mode)) type = 4;
  if (level == 0) w->dev = st.st_dev;
  else if ((w->flags & 2) && type != 3 && st.st_dev != w->dev) return 0;
  if (type != 1) return __ftl_ftw_call(w, &st, type, base, level);
  struct __ftl_ftw_up me = {st.st_dev, st.st_ino, w->up};
  for (struct __ftl_ftw_up* p = w->up; p && !phys; p = p->up)
    if (p->dev == me.dev && p->ino == me.ino) return 0;
  DIR* d = opendir(w->path);
  if (!d) return __ftl_ftw_call(w, &st, 2, base, level);
  int depth = (w->flags & 8) != 0, act = (w->flags & 16) != 0;
  if (!depth && (r = __ftl_ftw_call(w, &st, 1, base, level))) {
    closedir(d);
    if (act && r == 2) return 0;
    return r;
  }
  struct dirent* e;
  w->up = &me;
  r = 0;
  while ((e = readdir(d))) {
    const char* n = e->d_name;
    if (n[0] == '.' && (!n[1] || (n[1] == '.' && !n[2]))) continue;
    unsigned long k = strlen(n), sep = w->path[len - 1] != '/';
    if (len + sep + k + 1 > w->cap) {
      w->cap = (len + sep + k + 1) * 2;
      w->path = (char*)realloc(w->path, w->cap);
    }
    if (sep) w->path[len] = '/';
    memcpy(w->path + len + sep, n, k + 1);
    r = __ftl_ftw_walk(w, len + sep + k, (int)(len + sep), level + 1);
    w->path[len] = 0;
    if (act && r == 2) r = 0;
    if (r) break;
  }
  closedir(d);
  w->up = me.up;
  if (act && r == 3) r = 0;
  if (r) return r;
  return depth ? __ftl_ftw_call(w, &st, 5, base, level) : 0;
}
int __ftl_ftw(const char* path, int (*nfn)(const char*, const struct stat*, int, struct FTW*),
              int (*fn)(const char*, const struct stat*, int), int flags) {
  struct __ftl_ftw w;
  unsigned long len = strlen(path);
  w.nfn = nfn, w.fn = fn, w.flags = flags, w.dev = 0, w.cap = len + 256, w.up = 0;
  w.path = (char*)malloc(w.cap);
  memcpy(w.path, path, len + 1);
  while (len > 1 && w.path[len - 1] == '/') w.path[--len] = 0;
  int base = (int)len;
  while (base > 0 && w.path[base - 1] != '/') base--;
  int r = len ? __ftl_ftw_walk(&w, len, base, 0) : (errno = 2, -1);
  free(w.path);
  if ((flags & 16) && (r == 2 || r == 3)) r = 0;
  return r;
}
int nftw(const char* path, int (*fn)(const char*, const struct stat*, int, struct FTW*), int nopenfd, int flags) {
  return __ftl_ftw(path, fn, 0, flags);
}
int ftw(const char* path, int (*fn)(const char*, const struct stat*, int), int nopenfd) {
  return __ftl_ftw(path, 0, fn, 0);
}
typedef unsigned char cc_t;
typedef unsigned speed_t;
typedef unsigned tcflag_t;
struct termios {
  tcflag_t c_iflag, c_oflag, c_cflag, c_lflag;
  cc_t c_line;
  cc_t c_cc[32];
  speed_t c_ispeed, c_ospeed;
};
struct __ftl_ktermios { tcflag_t c_iflag, c_oflag, c_cflag, c_lflag; cc_t c_line; cc_t c_cc[19]; };
int tcgetattr(int fd, struct termios* t) {
  struct __ftl_ktermios k;
  if (ioctl(fd, 0x5401, (long)&k) < 0) return -1;
  t->c_iflag = k.c_iflag, t->c_oflag = k.c_oflag, t->c_cflag = k.c_cflag, t->c_lflag = k.c_lflag;
  t->c_line = k.c_line;
  memset(t->c_cc, 0, sizeof t->c_cc);
  memcpy(t->c_cc, k.c_cc, sizeof k.c_cc);
  t->c_ispeed = t->c_ospeed = k.c_cflag & 010017;
  return 0;
}
int tcsetattr(int fd, int how, const struct termios* t) {
  if (how < 0 || how > 2) {
    errno = 22;
    return -1;
  }
  struct __ftl_ktermios k;
  k.c_iflag = t->c_iflag & ~020000000000u, k.c_oflag = t->c_oflag, k.c_cflag = t->c_cflag, k.c_lflag = t->c_lflag;
  k.c_line = t->c_line;
  memcpy(k.c_cc, t->c_cc, sizeof k.c_cc);
  return ioctl(fd, 0x5402 + how, (long)&k);
}
void cfmakeraw(struct termios* t) {
  t->c_iflag &= ~(0001 | 0002 | 0010 | 0040 | 0100 | 0200 | 0400 | 02000);
  t->c_oflag &= ~1u;
  t->c_lflag &= ~(0010 | 0100 | 0002 | 0001 | 0100000);
  t->c_cflag &= ~(0060 | 0400);
  t->c_cflag |= 0060;
  t->c_cc[6] = 1;
  t->c_cc[5] = 0;
}
speed_t cfgetospeed(const struct termios* t) { return t->c_cflag & 010017; }
speed_t cfgetispeed(const struct termios* t) { return (t->c_iflag & 020000000000u) ? 0 : t->c_cflag & 010017; }
int __ftl_speed_ok(speed_t s) { return !(s & ~010017u); }
int cfsetospeed(struct termios* t, speed_t s) {
  if (!__ftl_speed_ok(s)) {
    errno = 22;
    return -1;
  }
  t->c_ospeed = s;
  t->c_cflag = (t->c_cflag & ~010017u) | s;
  return 0;
}
int cfsetispeed(struct termios* t, speed_t s) {
  if (!__ftl_speed_ok(s)) {
    errno = 22;
    return -1;
  }
  t->c_ispeed = s;
  if (!s) t->c_iflag |= 020000000000u;
  else {
    t->c_iflag &= ~020000000000u;
    t->c_cflag = (t->c_cflag & ~010017u) | s;
  }
  return 0;
}
int cfsetspeed(struct termios* t, speed_t s) {
  static const unsigned rates[] = {0, 50, 75, 110, 134, 150, 200, 300, 600, 1200, 1800, 2400, 4800, 9600, 19200, 38400,
    57600, 115200, 230400, 460800, 500000, 576000, 921600, 1000000, 1152000, 1500000, 2000000, 2500000, 3000000,
    3500000, 4000000};
  for (unsigned i = 0; i < sizeof rates / sizeof rates[0]; i++) {
    speed_t b = i < 16 ? i : 010001 + (i - 16);
    if (s == b || s == rates[i]) {
      cfsetispeed(t, b);
      cfsetospeed(t, b);
      return 0;
    }
  }
  errno = 22;
  return -1;
}
int tcflush(int fd, int queue) { return ioctl(fd, 0x540B, (long)queue); }
int tcflow(int fd, int action) { return ioctl(fd, 0x540A, (long)action); }
int tcdrain(int fd) { return ioctl(fd, 0x5409, 1L); }
int tcsendbreak(int fd, int duration) { return ioctl(fd, 0x5409, 0L); }
int tcgetpgrp(int fd) {
  int pg;
  return ioctl(fd, 0x540F, (long)&pg) < 0 ? -1 : pg;
}
int tcsetpgrp(int fd, int pg) { return ioctl(fd, 0x5410, (long)&pg); }
int tcgetsid(int fd) {
  int sid;
  return ioctl(fd, 0x5429, (long)&sid) < 0 ? -1 : sid;
}
//@section-cr termios.h stdlib.h cstdlib
int posix_openpt(int flags) { return open("/dev/ptmx", flags); }
int grantpt(int fd) {
  int n;
  return ioctl(fd, 0x80045430, (long)&n) < 0 ? -1 : 0;
}
int unlockpt(int fd) {
  int zero = 0;
  return ioctl(fd, 0x40045431, (long)&zero);
}
int ptsname_r(int fd, char* buf, unsigned long len) {
#if defined(__APPLE__)
  char name[128];
  if (ioctl(fd, 0x40807453, (long)name) < 0) return errno;
  if (strlen(name) + 1 > len) return errno = 34;
  memcpy(buf, name, strlen(name) + 1);
  return 0;
#else
  int n;
  if (ioctl(fd, 0x80045430, (long)&n) < 0) return errno;
  char tmp[32];
  int k = snprintf(tmp, sizeof tmp, "/dev/pts/%d", n);
  if ((unsigned long)k + 1 > len) return errno = 34;
  memcpy(buf, tmp, (unsigned long)k + 1);
  return 0;
#endif
}
char* ptsname(int fd) {
  static char buf[32];
  return ptsname_r(fd, buf, sizeof buf) ? 0 : buf;
}
//@section-cr netinet/in.h arpa/inet.h net/route.h netdb.h netinet/icmp6.h netinet/igmp.h netinet/ip.h netinet/ip6.h netinet/ip_icmp.h resolv.h
struct ip_mreqn { struct in_addr imr_multiaddr, imr_address; int imr_ifindex; };
#if defined(__APPLE__)
struct ip_mreq_source { struct in_addr imr_multiaddr, imr_sourceaddr, imr_interface; };
#else
struct ip_mreq_source { struct in_addr imr_multiaddr, imr_interface, imr_sourceaddr; };
#endif
struct group_req { unsigned int gr_interface; struct sockaddr_storage gr_group; };
struct group_source_req { unsigned int gsr_interface; struct sockaddr_storage gsr_group, gsr_source; };
//@section-cr netdb.h libintl.h
struct protoent { char* p_name; char** p_aliases; int p_proto; };
struct servent { char* s_name; char** s_aliases; int s_port; char* s_proto; };
struct protoent* getprotobyname(const char* name) {
  static const char* names[] = {"ip", "icmp", "tcp", "udp"};
  static const int nums[] = {0, 1, 6, 17};
  static char* none[1];
  static struct protoent p;
  for (int i = 0; i < 4; i++)
    if (!strcmp(name, names[i])) return p.p_name = (char*)names[i], p.p_aliases = none, p.p_proto = nums[i], &p;
  return 0;
}
int __ftl_find_service(const char* name, int port, const char* proto, char* name_out, char* proto_out);
static struct servent* __ftl_getserv(const char* name, int port, const char* proto) {
  static char official[64], with[16];
  static char* none[1];
  static struct servent s;
  int p = __ftl_find_service(name, port, proto, official, with);
  if (p < 0) return 0;
  s.s_name = official, s.s_aliases = none, s.s_port = htons((unsigned short)p), s.s_proto = with;
  return &s;
}
struct servent* getservbyname(const char* name, const char* proto) { return __ftl_getserv(name, 0, proto); }
struct servent* getservbyport(int port, const char* proto) {
  static const char* names[] = {"ftp", "ssh", "telnet", "smtp", "domain", "http", "pop3", "https"};
  for (int i = 0; i < 8; i++) {
    struct servent* s = getservbyname(names[i], proto);
    if (s && s->s_port == port) return s;
  }
  return 0;
}
static int __ftl_servent_r(const struct servent* s, struct servent* out, char* buf, unsigned long n, struct servent** res) {
  *res = 0;
  if (!s) return 0;
  unsigned long a = strlen(s->s_name) + 1, b = strlen(s->s_proto) + 1, pad = -(unsigned long)buf & 7;
  if (n < pad + sizeof(char*) + a + b) return 34;
  char** none = (char**)(buf + pad);
  *none = 0;
  char* text = (char*)(none + 1);
  out->s_name = (char*)memcpy(text, s->s_name, a), out->s_proto = (char*)memcpy(text + a, s->s_proto, b);
  out->s_aliases = none, out->s_port = s->s_port, *res = out;
  return 0;
}
int getservbyname_r(const char* name, const char* proto, struct servent* out, char* buf, unsigned long n, struct servent** res) {
  return __ftl_servent_r(getservbyname(name, proto), out, buf, n, res);
}
int getservbyport_r(int port, const char* proto, struct servent* out, char* buf, unsigned long n, struct servent** res) {
  return __ftl_servent_r(getservbyport(port, proto), out, buf, n, res);
}
void endprotoent(void) {}
void endservent(void) {}
char* gettext(const char* s) { return (char*)s; }
//@section-cr unistd.h
char* getpass(const char* prompt) {
  static char buf[128];
  int fd = open("/dev/tty", 02 | 02000000), in = fd < 0 ? 0 : fd;
  unsigned old[9], t[9];
  int tty = ioctl(in, 0x5401, old) == 0;
  if (tty) memcpy(t, old, sizeof t), t[3] &= ~011u, ioctl(in, 0x5404, t);
  write(fd < 0 ? 2 : fd, prompt, strlen(prompt));
  long n = 0;
  char c;
  int k;
  while ((k = fd < 0 ? getc(stdin) : read(in, &c, 1) == 1 ? (unsigned char)c : -1) != -1 && k != '\n')
    if (n < 127) buf[n++] = (char)k;
  buf[n] = 0;
  if (tty) ioctl(in, 0x5404, old), write(fd < 0 ? 2 : fd, "\n", 1);
  if (fd >= 0) close(fd);
  return buf;
}
//@section * ?vector_size ?__vector_size__
void __builtin_ftl_vop(long enc, void* d, const void* a, const void* b);
void __builtin_ftl_vsplat(long lanes, void* d, long x);
long __builtin_ftl_vtoint(long kind, const void* a);
#if defined(__x86_64__)
inline constexpr bool __ftl_gv_simd = true;
#else
inline constexpr bool __ftl_gv_simd = false;
#endif
template <int S> struct __ftl_vmask { using type = long; };
template <> struct __ftl_vmask<1> { using type = signed char; };
template <> struct __ftl_vmask<2> { using type = short; };
template <> struct __ftl_vmask<4> { using type = int; };
template <> struct __ftl_vmask<16> { using type = __int128; };
#define __FTL_VLOOP(R, expr)                                                                               \
  R r;                                                                                                     \
  for (int i = 0; i < __n; ++i) r.__ftl_vg[i] = expr;                                                       \
  return r;
#define __FTL_VBIN(op, n)                                                                                  \
  friend __ftl_gvec operator op(const __ftl_gvec& a, const __ftl_gvec& b) { return __builtin_ftl_gvop(n, a, b); } \
  friend __ftl_gvec operator op(const __ftl_gvec& a, T b) { return __builtin_ftl_gvop(n, a, b); }          \
  friend __ftl_gvec operator op(T a, const __ftl_gvec& b) { return __builtin_ftl_gvop(n, a, b); }          \
  __ftl_gvec& operator op##=(const __ftl_gvec& b) { return *this = *this op b; }                           \
  __ftl_gvec& operator op##=(T b) { return *this = *this op b; }
#define __FTL_VCMP(op, n)                                                                                  \
  friend __m operator op(const __ftl_gvec& a, const __ftl_gvec& b) { return __builtin_ftl_gvop(n, a, b); } \
  friend __m operator op(const __ftl_gvec& a, T b) { return __builtin_ftl_gvop(n, a, b); }                 \
  friend __m operator op(T a, const __ftl_gvec& b) { return __builtin_ftl_gvop(n, a, b); }
//@cuda
//@else
template <class T> constexpr bool __ftl_vfp = (T)0.5 != 0;
template <> constexpr bool __ftl_vfp<__int128> = false;
template <> constexpr bool __ftl_vfp<unsigned __int128> = false;
template <> constexpr bool __ftl_vfp<long double> = true;
//@end-cuda
template <class T, int B> struct __ftl_gvec {
  static constexpr int __n = B / (int)sizeof(T);
  using __m = __ftl_gvec<typename __ftl_vmask<sizeof(T)>::type, B>;
  alignas(B < 16 ? B : 16) T __ftl_vg[B / sizeof(T)];
  T& operator[](long i) { return __ftl_vg[i]; }
  const T& operator[](long i) const { return __ftl_vg[i]; }
  template <class U> operator __ftl_gvec<U, B>() const { return __builtin_bit_cast(__ftl_gvec<U, B>, *this); }
//@cuda
  static constexpr bool __fp = __is_floating_point(T);
//@else
  static constexpr bool __fp = __ftl_vfp<T>;
//@end-cuda
  static __ftl_gvec __splat(T x) {
    __ftl_gvec r;
    for (int i = 0; i < __n; ++i) r.__ftl_vg[i] = x;
    return r;
  }
  __FTL_VBIN(+, 0) __FTL_VBIN(-, 1) __FTL_VBIN(*, 2) __FTL_VBIN(/, 3)
  __FTL_VCMP(==, 10) __FTL_VCMP(!=, 11) __FTL_VCMP(<, 12) __FTL_VCMP(>, 13) __FTL_VCMP(<=, 14) __FTL_VCMP(>=, 15)
  __m operator!() const { __FTL_VLOOP(__m, __ftl_vg[i] == 0 ? -1 : 0) }
  friend __m operator&&(const __ftl_gvec& a, const __ftl_gvec& b) { __FTL_VLOOP(__m, a.__ftl_vg[i] != 0 && b.__ftl_vg[i] != 0 ? -1 : 0) }
  friend __m operator&&(const __ftl_gvec& a, T b) { __FTL_VLOOP(__m, a.__ftl_vg[i] != 0 && b != 0 ? -1 : 0) }
  friend __m operator&&(T a, const __ftl_gvec& b) { __FTL_VLOOP(__m, a != 0 && b.__ftl_vg[i] != 0 ? -1 : 0) }
  friend __m operator||(const __ftl_gvec& a, const __ftl_gvec& b) { __FTL_VLOOP(__m, a.__ftl_vg[i] != 0 || b.__ftl_vg[i] != 0 ? -1 : 0) }
  friend __m operator||(const __ftl_gvec& a, T b) { __FTL_VLOOP(__m, a.__ftl_vg[i] != 0 || b != 0 ? -1 : 0) }
  friend __m operator||(T a, const __ftl_gvec& b) { __FTL_VLOOP(__m, a != 0 || b.__ftl_vg[i] != 0 ? -1 : 0) }
#undef __FTL_VCMP
#undef __FTL_VBIN
  __ftl_gvec operator-() const {
    if constexpr (!__fp) return __builtin_ftl_gvop(1, (T)0, *this);
    __ftl_gvec r;
    for (int i = 0; i < __n; ++i) r.__ftl_vg[i] = (T)-__ftl_vg[i];
    return r;
  }
  __ftl_gvec operator+() const { return *this; }
#define __FTL_VIBIN(op, n)                                                                                 \
  __ftl_gvec operator op(const __ftl_gvec& b) const { return __builtin_ftl_gvop(n, *this, b); }            \
  __ftl_gvec operator op(T b) const { return __builtin_ftl_gvop(n, *this, b); }                            \
  friend __ftl_gvec operator op(T a, const __ftl_gvec& b) { return __builtin_ftl_gvop(n, a, b); }          \
  __ftl_gvec& operator op##=(const __ftl_gvec& b) { return *this = *this op b; }                           \
  __ftl_gvec& operator op##=(T b) { return *this = *this op b; }
  __FTL_VIBIN(&, 4) __FTL_VIBIN(|, 5) __FTL_VIBIN(^, 6) __FTL_VIBIN(%, 7) __FTL_VIBIN(<<, 8) __FTL_VIBIN(>>, 9)
#undef __FTL_VIBIN
#undef __FTL_VLOOP
  __ftl_gvec operator~() const { return __builtin_ftl_gvop(6, *this, (T)-1); }
};
template <class M, class V> inline V __ftl_gvsel(const M& m, const V& a, const V& b) {
  if constexpr (sizeof(M) == sizeof(V) && M::__n == V::__n) {
    auto n = m != 0;
    using N = decltype(n);
    return (V)(((N)a & n) | ((N)b & ~n));
  }
  V r;
  for (int i = 0; i < V::__n; ++i) r.__ftl_vg[i] = m.__ftl_vg[i] ? a.__ftl_vg[i] : b.__ftl_vg[i];
  return r;
}
template <class M, class V, class S> inline V __ftl_gvsel_vs(const M& m, const V& a, const S& b) {
  return __ftl_gvsel(m, a, V::__splat(b));
}
template <class M, class V, class S> inline V __ftl_gvsel_sv(const M& m, const S& a, const V& b) {
  return __ftl_gvsel(m, V::__splat(a), b);
}
template <class U, int N, class A, class B> inline auto __ftl_gvsel_ss(const __ftl_gvec<U, N>& m, const A& a, const B& b) {
  using T = decltype(true ? A() : B());
  static_assert(sizeof(T) == sizeof(U), "the arms' type is not of the size of the vector condition's elements");
  return __ftl_gvsel(m, __ftl_gvec<T, N>::__splat(a), __ftl_gvec<T, N>::__splat(b));
}
template <class S, class U> constexpr bool __ftl_gvmix = sizeof(S) == sizeof(U) && (S)0.5 == 0 && (S)-1 < 0 && (U)-1 > 0;
#define __FTL_VMIX(op)                                                                                     \
  template <class S, class U, int B> requires __ftl_gvmix<S, U>                                            \
  inline auto operator op(const __ftl_gvec<S, B>& a, const __ftl_gvec<U, B>& b) { return (__ftl_gvec<U, B>)a op b; } \
  template <class S, class U, int B> requires __ftl_gvmix<S, U>                                            \
  inline auto operator op(const __ftl_gvec<U, B>& a, const __ftl_gvec<S, B>& b) { return a op (__ftl_gvec<U, B>)b; }
__FTL_VMIX(+) __FTL_VMIX(-) __FTL_VMIX(*) __FTL_VMIX(/) __FTL_VMIX(%) __FTL_VMIX(&) __FTL_VMIX(|) __FTL_VMIX(^)
__FTL_VMIX(==) __FTL_VMIX(!=) __FTL_VMIX(<) __FTL_VMIX(>) __FTL_VMIX(<=) __FTL_VMIX(>=)
#undef __FTL_VMIX
#define __FTL_VSHIFT(op)                                                                                   \
  template <class T, class U, int B, int C>                                                                \
    requires((T)0.5 == 0 && (U)0.5 == 0 && B / (int)sizeof(T) == C / (int)sizeof(U))                       \
  inline __ftl_gvec<T, B> operator op(const __ftl_gvec<T, B>& a, const __ftl_gvec<U, C>& b) {              \
    __ftl_gvec<T, B> r;                                                                                    \
    for (int i = 0; i < B / (int)sizeof(T); ++i) r.__ftl_vg[i] = (T)(a.__ftl_vg[i] op b.__ftl_vg[i]);       \
    return r;                                                                                              \
  }
__FTL_VSHIFT(<<) __FTL_VSHIFT(>>)
#undef __FTL_VSHIFT
template <class T, int B> int __ftl_vmovmsk(const __ftl_gvec<T, B>& a) {
  if constexpr (__ftl_gv_simd && sizeof(T) == 1 && B % 16 == 0 && B <= 32) {
    int r = 0;
    if constexpr (B == 32 && __builtin_ftl_vector_bytes() >= 32) return (int)__builtin_ftl_vtoint(16, (const char*)&a);
    for (int k = 0; k < B / 16; ++k) r |= (int)__builtin_ftl_vtoint(0, (const char*)&a + 16 * k) << 16 * k;
    return r;
  }
  int r = 0;
  for (int i = 0; i < __ftl_gvec<T, B>::__n; ++i) r |= (a.__ftl_vg[i] < 0) << i;
  return r;
}
template <class T> int __builtin_ia32_pmovmskb256(const __ftl_gvec<T, 32>& a) {
  return __ftl_vmovmsk((__ftl_gvec<signed char, 32>)a);
}
template <class T> int __builtin_ia32_pmovmskb128(const __ftl_gvec<T, 16>& a) {
  return __ftl_vmovmsk((__ftl_gvec<signed char, 16>)a);
}
//@cuda

//@section * ?__builtin_ia32_pdep_si ?__builtin_ia32_pext_si ?__builtin_ia32_pdep_di ?__builtin_ia32_pext_di
long __builtin_ftl_vgop(long enc, long x, long y);
inline unsigned __builtin_ia32_pdep_si(unsigned x, unsigned m) {
  return (unsigned)__builtin_ftl_vgop(1 | 4 << 4, x, m);
}
inline unsigned __builtin_ia32_pext_si(unsigned x, unsigned m) {
  return (unsigned)__builtin_ftl_vgop(2 | 4 << 4, x, m);
}
inline unsigned long long __builtin_ia32_pdep_di(unsigned long long x, unsigned long long m) {
  return (unsigned long long)__builtin_ftl_vgop(1 | 8 << 4, (long)x, (long)m);
}
inline unsigned long long __builtin_ia32_pext_di(unsigned long long x, unsigned long long m) {
  return (unsigned long long)__builtin_ftl_vgop(2 | 8 << 4, (long)x, (long)m);
}

//@section-cr assert.h cassert
void __assert_fail(const char* what, const char* file, unsigned line, const char* function) {
  fprintf(stderr, "%s:%u: %s: Assertion `%s' failed.\n", file, line, function ? function : "?", what);
  abort();
}
//@end-cuda
