// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

enum { RX_CHAR, RX_ANY, RX_CLASS, RX_SPLIT, RX_JMP, RX_SAVE, RX_MATCH, RX_BOL, RX_EOL, RX_WORDB, RX_NWORDB,
       RX_BACKREF, RX_LOOK, RX_LOOKEND, RX_REP };
enum { RN_CHAR, RN_ANY, RN_CLASS, RN_CAT, RN_ALT, RN_REP, RN_GROUP, RN_BOL, RN_EOL, RN_WB, RN_NWB, RN_BREF, RN_LOOK, RN_EMPTY };
struct __ftl_rxnode {
  int kind, c, min, max, greedy, cap, neg, rep;
  struct __ftl_rxnode* a;
  struct __ftl_rxnode* b;
};
struct __ftl_rx {
  int n, cap;
  int* op;
  int* x;
  int* y;
  int ncls, clscap;
  unsigned char* cls;
  int ngroups;
  int icase, multiline, needbt, posix;
  int counted;
  int nrep;
  struct __ftl_rx* cnt;
  int firstc;
  int hasfirst;
  int anchored;
  int rev;
  struct __ftl_rx* rv;
  int dfa_ok;
  struct __ftl_rxdfa* fwd;
  struct __ftl_rxdfa* longest;
  struct __ftl_rxdfa* bwd;
  int dfa_lock;
  unsigned char firstset[256];
  void* mem;
  long refs;
};
static __thread char* __ftl_rx_scratch;
static __thread long __ftl_rx_scratch_n;
int pthread_key_create(unsigned int* k, void (*d)(void*));
int pthread_setspecific(unsigned int k, const void* v);
static unsigned int __ftl_rx_key;
static int __ftl_rx_key_mu;
static void __ftl_rx_scratch_drop(void* p) {
  free(p);
  __ftl_rx_scratch = 0;
  __ftl_rx_scratch_n = 0;
}
static void __ftl_rx_scratch_grow(long need) {
  if (need <= __ftl_rx_scratch_n) return;
  free(__ftl_rx_scratch);
  __ftl_rx_scratch = (char*)malloc((unsigned long)need);
  if (!__ftl_rx_scratch) __ftl_out_of_memory();
  __ftl_rx_scratch_n = need;
  if (!__FTL_LOAD4((int*)&__ftl_rx_key)) {
    __ftl_spin_lock(&__ftl_rx_key_mu);
    if (!__ftl_rx_key) pthread_key_create(&__ftl_rx_key, __ftl_rx_scratch_drop);
    __ftl_spin_unlock(&__ftl_rx_key_mu);
  }
  pthread_setspecific(__ftl_rx_key, __ftl_rx_scratch);
}
static __thread void** __ftl_rx_arena;
static void* __ftl_rx_mem_raw(long n) {
  char* b = (char*)malloc((unsigned long)n + 16);
  if (!b) __ftl_out_of_memory();
  *(void**)b = *__ftl_rx_arena;
  *__ftl_rx_arena = b;
  return b + 16;
}
static void* __ftl_rx_mem(long n) {
  char* b = __ftl_alloc(n + 16);
  *(void**)b = *__ftl_rx_arena;
  *__ftl_rx_arena = b;
  return b + 16;
}
void __ftl_rx_ref(void* prog) { __builtin_ftl_asm(14 | 8 << 8, 0, &((struct __ftl_rx*)prog)->refs, 1); }
void __ftl_rx_free(void* prog) {
  struct __ftl_rx* rx = (struct __ftl_rx*)prog;
  if (!rx || __builtin_ftl_asm(14 | 8 << 8, 0, &rx->refs, -1) != 1) return;
  for (void* b = rx->mem; b;) {
    void* next = *(void**)b;
    free(b);
    b = next;
  }
  free(rx);
}
#define __FTL_RX_DEPTH 4096
struct __ftl_rxp {
  const char* p;
  const char* e;
  int err;
  int ngroups;
  struct __ftl_rx* rx;
  int needbt, nullloop, nosubs;
  int depth;
  int nopen;
  int open[__FTL_RX_DEPTH];
};
static struct __ftl_rxnode* __ftl_rxn(int kind) {
  struct __ftl_rxnode* n = (struct __ftl_rxnode*)__ftl_rx_mem(sizeof(struct __ftl_rxnode));
  n->kind = kind;
  n->cap = -1;
  return n;
}
static int __ftl_rx_newcls(struct __ftl_rx* rx) {
  if (rx->ncls == rx->clscap) {
    int nc = rx->clscap ? rx->clscap * 2 : 8;
    unsigned char* c = (unsigned char*)__ftl_rx_mem(nc * 32);
    if (rx->ncls) memcpy(c, rx->cls, rx->ncls * 32);
    rx->cls = c;
    rx->clscap = nc;
  }
  memset(rx->cls + rx->ncls * 32, 0, 32);
  return rx->ncls++;
}
static void __ftl_rx_setbit(unsigned char* s, int c) { s[(c & 255) >> 3] |= (unsigned char)(1 << (c & 7)); }
static void __ftl_rx_addrange(struct __ftl_rx* rx, unsigned char* s, int lo, int hi) {
  for (int c = lo; c <= hi; c++) {
    __ftl_rx_setbit(s, c);
    if (rx->icase) {
      if (c >= 'a' && c <= 'z') __ftl_rx_setbit(s, c - 32);
      else if (c >= 'A' && c <= 'Z') __ftl_rx_setbit(s, c + 32);
    }
  }
}
static void __ftl_rx_addesc(unsigned char* s, int k) {
  for (int c = 0; c < 256; c++) {
    int in = k == 'd' ? (c >= '0' && c <= '9')
           : k == 'w' ? ((c >= '0' && c <= '9') || (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || c == '_')
                      : (c == ' ' || (c >= 9 && c <= 13));
    if (in) __ftl_rx_setbit(s, c);
  }
}
static int __ftl_rx_charesc(struct __ftl_rxp* P) {
  int c = (unsigned char)*P->p++;
  switch (c) {
    case 'n': return '\n';
    case 't': return '\t';
    case 'r': return '\r';
    case 'f': return '\f';
    case 'v': return '\v';
    case '0': return 0;
    case 'x':
    case 'u': {
      int v = 0;
      for (int i = 0; i < (c == 'x' ? 2 : 4); i++) {
        if (P->p >= P->e || __ftl_hexval(*P->p) < 0) { P->err = 3; return 0; }
        v = v * 16 + __ftl_hexval(*P->p++);
      }
      return v & 255;
    }
    case 'c':
      if (P->p < P->e && ((*P->p | 32) >= 'a' && (*P->p | 32) <= 'z')) return *P->p++ % 32;
      P->p--;
      return '\\';
    default: return c;
  }
}
static struct __ftl_rxnode* __ftl_rx_alt(struct __ftl_rxp* P);
static struct __ftl_rxnode* __ftl_rx_class(struct __ftl_rxp* P) {
  struct __ftl_rx* rx = P->rx;
  int idx = __ftl_rx_newcls(rx);
  unsigned char set[32];
  memset(set, 0, 32);
  int neg = 0;
  if (P->p < P->e && *P->p == '^') { neg = 1; P->p++; }
  for (;;) {
    if (P->p >= P->e) { P->err = 5; return 0; }
    int c = (unsigned char)*P->p;
    if (c == ']') { P->p++; break; }
    int lo;
    if (c == '[' && P->p + 1 < P->e && P->p[1] == ':') {
      const char* q = P->p + 2;
      const char* st = q;
      while (q + 1 < P->e && !(q[0] == ':' && q[1] == ']')) q++;
      if (q + 1 >= P->e) { P->err = 5; return 0; }
      long len = q - st;
      static const char names[] = "alphadigitalnumspaceupperlowerpunctblankcntrlprintgraph";
      char nm[6] = {0};
      for (int i = 0; i < len && i < 6; i++) nm[i] = (char)(st[i] | (rx->posix ? 0 : 32));
      int k = len == 6 && !memcmp(nm, "xdigit", 6) ? 12 : len == 1 && nm[0] == 'w' ? 13 : 0;
      if (len == 1 && !rx->posix) k = nm[0] == 'd' ? 2 : nm[0] == 's' ? 4 : k;
      for (int i = 0; len == 5 && !k && i < 11; i++)
        if (!memcmp(nm, names + 5 * i, 5)) k = i + 1;
      if (!k) { P->err = 1; return 0; }
      for (int ch = 0; ch < 256; ch++) {
        int in;
        switch (k) {
          case 1: in = isalpha(ch); break;
          case 2: in = ch >= '0' && ch <= '9'; break;
          case 3: in = isalnum(ch); break;
          case 4: in = ch == ' ' || (ch >= 9 && ch <= 13); break;
          case 5: in = ch >= 'A' && ch <= 'Z'; break;
          case 6: in = ch >= 'a' && ch <= 'z'; break;
          case 7: in = ch > 32 && ch < 127 && !isalnum(ch); break;
          case 8: in = ch == ' ' || ch == '\t'; break;
          case 9: in = ch < 32 || ch == 127; break;
          case 10: in = ch >= 32 && ch < 127; break;
          case 11: in = ch > 32 && ch < 127; break;
          case 12: in = __ftl_hexval(ch) >= 0; break;
          default: in = isalnum(ch) || ch == '_';
        }
        if (in) __ftl_rx_addrange(rx, set, ch, ch);
      }
      P->p = q + 2;
      continue;
    }
    if (c == '[' && P->p + 1 < P->e && (P->p[1] == '.' || P->p[1] == '=')) {
      if (!(P->p + 4 < P->e && P->p[3] == P->p[1] && P->p[4] == ']')) { P->err = 1; return 0; }
      c = (unsigned char)P->p[2];
      P->p += 4;
    }
    P->p++;
    if (c == '\\' && P->p[-1] == '\\') {
      if (P->p >= P->e) { P->err = 3; return 0; }
      int k = (unsigned char)*P->p;
      if (k == 'd' || k == 'w' || k == 's' || k == 'D' || k == 'W' || k == 'S') {
        P->p++;
        unsigned char t[32];
        memset(t, 0, 32);
        __ftl_rx_addesc(t, k | 32);
        for (int i = 0; i < 32; i++) set[i] |= k >= 'a' ? t[i] : (unsigned char)~t[i];
        if (P->p < P->e && *P->p == '-' && (P->p + 1 == P->e || P->p[1] != ']')) { P->err = 9; return 0; }
        continue;
      }
      if (k == 'b') { P->p++; lo = 8; }
      else lo = __ftl_rx_charesc(P);
    } else lo = c;
    int hi = lo;
    if (P->p + 1 < P->e && *P->p == '-' && P->p[1] != ']') {
      P->p++;
      int d = (unsigned char)*P->p++;
      if (d == '\\') {
        if (P->p >= P->e) { P->err = 3; return 0; }
        int k = *P->p | 32;
        if (k == 'd' || k == 'w' || k == 's') { P->err = 9; return 0; }
        hi = __ftl_rx_charesc(P);
      } else hi = d;
      if (hi < lo) { P->err = 9; return 0; }
    } else if (P->p + 1 == P->e && *P->p == '-') {
      P->err = 9;
      return 0;
    }
    __ftl_rx_addrange(rx, set, lo, hi);
  }
  if (neg)
    for (int i = 0; i < 32; i++) set[i] = (unsigned char)~set[i];
  memcpy(rx->cls + idx * 32, set, 32);
  struct __ftl_rxnode* n = __ftl_rxn(RN_CLASS);
  n->c = idx;
  return n;
}
static struct __ftl_rxnode* __ftl_rx_esccls(struct __ftl_rxp* P, int k) {
  struct __ftl_rx* rx = P->rx;
  int idx = __ftl_rx_newcls(rx);
  unsigned char* s = rx->cls + idx * 32;
  __ftl_rx_addesc(s, k | 32);
  if (k < 'a')
    for (int i = 0; i < 32; i++) s[i] = (unsigned char)~s[i];
  struct __ftl_rxnode* n = __ftl_rxn(RN_CLASS);
  n->c = idx;
  return n;
}
static struct __ftl_rxnode* __ftl_rx_lit(struct __ftl_rxp* P, int c) {
  if (P->rx->icase && ((c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z'))) {
    int idx = __ftl_rx_newcls(P->rx);
    unsigned char* s = P->rx->cls + idx * 32;
    __ftl_rx_addrange(P->rx, s, c, c);
    struct __ftl_rxnode* n = __ftl_rxn(RN_CLASS);
    n->c = idx;
    return n;
  }
  struct __ftl_rxnode* n = __ftl_rxn(RN_CHAR);
  n->c = c;
  return n;
}
static struct __ftl_rxnode* __ftl_rx_atom(struct __ftl_rxp* P) {
  int c = (unsigned char)*P->p++;
  switch (c) {
    case '.': return __ftl_rxn(RN_ANY);
    case '^': return __ftl_rxn(RN_BOL);
    case '$': return __ftl_rxn(RN_EOL);
    case '[': return __ftl_rx_class(P);
    case '(': {
      if (P->depth == __FTL_RX_DEPTH) { P->err = 10; return 0; }
      struct __ftl_rxnode* g = __ftl_rxn(RN_GROUP);
      if (P->p + 1 < P->e && P->p[0] == '?') {
        if (P->p[1] == ':') {
          P->p += 2;
        } else if (P->p[1] == '=' || P->p[1] == '!') {
          g->kind = RN_LOOK;
          g->neg = P->p[1] == '!';
          P->p += 2;
          P->needbt = 1;
        } else {
          P->err = 6;
          return 0;
        }
      } else {
        g->cap = P->ngroups++;
        P->open[P->nopen++] = g->cap;
      }
      P->depth++;
      g->a = __ftl_rx_alt(P);
      P->depth--;
      if (g->cap >= 0) P->nopen--;
      if (P->err) return 0;
      if (P->p >= P->e || *P->p != ')') { P->err = 6; return 0; }
      P->p++;
      return g;
    }
    case ')': P->err = 6; return 0;
    case '*': case '+': case '?': case '{': P->err = 6; return 0;
    case '\\': {
      if (P->p >= P->e) { P->err = 3; return 0; }
      int k = (unsigned char)*P->p;
      if (k == 'd' || k == 'w' || k == 's' || k == 'D' || k == 'W' || k == 'S') { P->p++; return __ftl_rx_esccls(P, k); }
      if (k == 'b' || (P->rx->posix && (k == '<' || k == '>'))) {
        struct __ftl_rxnode* n = __ftl_rxn(RN_WB);
        n->c = k == 'b' ? 0 : k;
        P->p++;
        return n;
      }
      if (k == 'B') { P->p++; return __ftl_rxn(RN_NWB); }
      if (P->rx->posix && (k == '`' || k == '\'')) {
        struct __ftl_rxnode* n = __ftl_rxn(k == '`' ? RN_BOL : RN_EOL);
        n->c = 1;
        P->p++;
        return n;
      }
      if (k >= '1' && k <= '9') {
        int v = 0;
        while (P->p < P->e && *P->p >= '0' && *P->p <= '9') {
          v = v * 10 + (*P->p++ - '0');
          if (v > 100000000) v = 100000000;
        }
        int bad = P->nosubs || v >= P->ngroups;
        for (int i = 0; i < P->nopen; i++) bad |= P->open[i] == v;
        if (bad) { P->err = 4; return 0; }
        struct __ftl_rxnode* n = __ftl_rxn(RN_BREF);
        n->c = v;
        P->needbt = 1;
        return n;
      }
      return __ftl_rx_lit(P, __ftl_rx_charesc(P));
    }
    default: return __ftl_rx_lit(P, c);
  }
}
static int __ftl_rx_nullable(struct __ftl_rxnode* n, int sure);
static int __ftl_rx_num(struct __ftl_rxp* P, int* v) {
  if (P->p >= P->e || *P->p < '0' || *P->p > '9') return 0;
  long n = 0, big = 0;
  while (P->p < P->e && *P->p >= '0' && *P->p <= '9') {
    n = n * 10 + (*P->p++ - '0');
    if (n > 2147483647) big = 1, n = 2147483647;
  }
  if (big) P->err = 4;
  else if (n > 100000) P->err = 10;
  *v = (int)n;
  return 1;
}
static struct __ftl_rxnode* __ftl_rx_cat(struct __ftl_rxp* P) {
  struct __ftl_rxnode* r = 0;
  while (P->p < P->e && *P->p != '|' && *P->p != ')') {
    struct __ftl_rxnode* a = __ftl_rx_atom(P);
    if (P->err) return 0;
    for (;;) {
      if (P->p >= P->e) break;
      int q = *P->p;
      int mn, mx;
      if (q == '*') { mn = 0; mx = -1; P->p++; }
      else if (q == '+') { mn = 1; mx = -1; P->p++; }
      else if (q == '?') { mn = 0; mx = 1; P->p++; }
      else if (q == '{') {
        const char* save = P->p;
        P->p++;
        if (!__ftl_rx_num(P, &mn)) { P->err = 8; P->p = save; return 0; }
        mx = mn;
        if (P->p < P->e && *P->p == ',') {
          P->p++;
          if (!__ftl_rx_num(P, &mx)) mx = -1;
        }
        if (P->err) return 0;
        if (P->p >= P->e || *P->p != '}') { P->err = 7; return 0; }
        P->p++;
        if (mx >= 0 && mx < mn) { P->err = 8; return 0; }
      } else break;
      if (a->kind == RN_BOL || a->kind == RN_EOL || a->kind == RN_WB || a->kind == RN_NWB || a->kind == RN_LOOK) {
        P->err = P->rx->posix ? 11 : 6;
        return 0;
      }
      if (mx < 0 && __ftl_rx_nullable(a, 0)) P->nullloop = 1;
      struct __ftl_rxnode* rp = __ftl_rxn(RN_REP);
      rp->a = a;
      rp->min = mn;
      rp->max = mx;
      rp->greedy = 1;
      if (P->p < P->e && *P->p == '?') { rp->greedy = 0; P->p++; }
      a = rp;
    }
    if (!r) r = a;
    else {
      struct __ftl_rxnode* c = __ftl_rxn(RN_CAT);
      c->a = r;
      c->b = a;
      r = c;
    }
  }
  return r ? r : __ftl_rxn(RN_EMPTY);
}
static struct __ftl_rxnode* __ftl_rx_alt(struct __ftl_rxp* P) {
  struct __ftl_rxnode* l = __ftl_rx_cat(P);
  while (!P->err && P->p < P->e && *P->p == '|') {
    P->p++;
    struct __ftl_rxnode* r = __ftl_rx_cat(P);
    struct __ftl_rxnode* a = __ftl_rxn(RN_ALT);
    a->a = l;
    a->b = r;
    l = a;
  }
  return l;
}
static int __ftl_rx_emit(struct __ftl_rx* rx, int op, int x, int y) {
  if (rx->n == rx->cap) {
    int nc = rx->cap ? rx->cap * 2 : 64;
    int* a = (int*)__ftl_rx_mem(nc * 4);
    int* b = (int*)__ftl_rx_mem(nc * 4);
    int* c = (int*)__ftl_rx_mem(nc * 4);
    if (rx->n) {
      memcpy(a, rx->op, rx->n * 4);
      memcpy(b, rx->x, rx->n * 4);
      memcpy(c, rx->y, rx->n * 4);
    }
    rx->op = a;
    rx->x = b;
    rx->y = c;
    rx->cap = nc;
  }
  rx->op[rx->n] = op;
  rx->x[rx->n] = x;
  rx->y[rx->n] = y;
  return rx->n++;
}
static int __ftl_rx_nullable(struct __ftl_rxnode* n, int sure) {
  for (; n->kind == RN_CAT || n->kind == RN_ALT; n = n->a) {
    int b = __ftl_rx_nullable(n->b, sure);
    if (b == (n->kind == RN_ALT)) return b;
  }
  switch (n->kind) {
    case RN_CHAR: case RN_ANY: case RN_CLASS: return 0;
    case RN_REP: return n->min == 0 || __ftl_rx_nullable(n->a, sure);
    case RN_GROUP: return __ftl_rx_nullable(n->a, sure);
    default: return !sure || n->kind == RN_EMPTY;
  }
}
static int __ftl_rx_gen(struct __ftl_rx* rx, struct __ftl_rxnode* n) {
  if (rx->n > 200000) return 10;
  switch (n->kind) {
    case RN_CHAR: case RN_ANY: case RN_CLASS: case RN_BOL: case RN_EOL: case RN_WB: case RN_NWB: case RN_BREF:
      __ftl_rx_emit(rx, n->kind, n->c, 0);
      break;
    case RN_EMPTY: break;
    case RN_CAT: case RN_ALT: {
      int k = 0, kind = n->kind, jmps = -1;
      struct __ftl_rxnode* m = n;
      for (; m->kind == kind; m = m->a) k++;
      struct __ftl_rxnode** v = (struct __ftl_rxnode**)__ftl_rx_mem((k + 1) * (long)sizeof *v);
      v[0] = m;
      for (int i = k; i > 0; i--, n = n->a) v[i] = n->b;
      for (int i = 0; i <= k; i++) {
        int s = kind == RN_ALT && i < k ? __ftl_rx_emit(rx, RX_SPLIT, 0, 0) : -1;
        if (s >= 0) rx->x[s] = rx->n;
        int e = __ftl_rx_gen(rx, v[kind == RN_CAT && rx->rev ? k - i : i]);
        if (e) return e;
        if (s >= 0) jmps = __ftl_rx_emit(rx, RX_JMP, jmps, 0), rx->y[s] = rx->n;
      }
      for (int p; jmps >= 0; jmps = p) p = rx->x[jmps], rx->x[jmps] = rx->n;
      break;
    }
    case RN_GROUP: {
      if (n->cap >= 0 && !rx->rev) __ftl_rx_emit(rx, RX_SAVE, 2 * n->cap, 0);
      int e = __ftl_rx_gen(rx, n->a);
      if (e) return e;
      if (n->cap >= 0 && !rx->rev) __ftl_rx_emit(rx, RX_SAVE, 2 * n->cap + 1, 0);
      break;
    }
    case RN_LOOK: {
      int l = __ftl_rx_emit(rx, RX_LOOK, n->neg, 0);
      int e = __ftl_rx_gen(rx, n->a);
      if (e) return e;
      __ftl_rx_emit(rx, RX_LOOKEND, 0, 0);
      rx->y[l] = rx->n;
      break;
    }
    case RN_REP: {
      int nullable = n->max < 0 && __ftl_rx_nullable(n->a, 0);
      int drop = nullable && rx->posix && !rx->counted && __ftl_rx_nullable(n->a, 1);
      for (int i = 0; i < n->min && !drop; i++) {
        int before = rx->n, e = __ftl_rx_gen(rx, n->a);
        if (e) return e;
        if (rx->n == before) break;
      }
      if (nullable && !rx->counted) {
        int s1 = __ftl_rx_emit(rx, RX_SPLIT, 0, 0);
        int b1 = rx->n;
        int e = __ftl_rx_gen(rx, n->a);
        if (e) return e;
        int s2 = __ftl_rx_emit(rx, RX_SPLIT, 0, 0);
        int b2 = rx->n;
        e = __ftl_rx_gen(rx, n->a);
        if (e) return e;
        __ftl_rx_emit(rx, RX_JMP, rx->posix ? s2 : s1, 0);
        int out = rx->n;
        if (n->greedy) { rx->x[s1] = b1; rx->y[s1] = out; rx->x[s2] = b2; rx->y[s2] = out; }
        else { rx->x[s1] = out; rx->y[s1] = b1; rx->x[s2] = out; rx->y[s2] = b2; }
      } else if (n->max < 0) {
        if (nullable && !n->rep) n->rep = ++rx->nrep;
        int l = nullable ? __ftl_rx_emit(rx, RX_REP, n->rep - 1, n->greedy) : -1;
        int s = __ftl_rx_emit(rx, RX_SPLIT, 0, 0);
        int body = rx->n;
        int e = __ftl_rx_gen(rx, n->a);
        if (e) return e;
        __ftl_rx_emit(rx, RX_JMP, l >= 0 ? l : s, 0);
        if (n->greedy) { rx->x[s] = body; rx->y[s] = rx->n; }
        else { rx->x[s] = rx->n; rx->y[s] = body; }
      } else {
        int k = n->max - n->min;
        int* fix = (int*)__ftl_rx_mem((k + 1) * 4);
        for (int i = 0; i < k; i++) {
          int s = __ftl_rx_emit(rx, RX_SPLIT, 0, 0);
          fix[i] = s;
          int body = rx->n;
          int e = __ftl_rx_gen(rx, n->a);
          if (e) return e;
          if (n->greedy) rx->x[s] = body;
          else rx->y[s] = body;
        }
        for (int i = 0; i < k; i++) {
          if (n->greedy) rx->y[fix[i]] = rx->n;
          else rx->x[fix[i]] = rx->n;
        }
      }
      break;
    }
  }
  return 0;
}
static int __ftl_rx_anchored(struct __ftl_rx* rx, int* stack, char* seen) {
  int pc = 0, sp = 0;
  for (;;) {
    if (!seen[pc]) {
      seen[pc] = 1;
      switch (rx->op[pc]) {
        case RX_JMP: pc = rx->x[pc]; continue;
        case RX_SPLIT: stack[sp++] = rx->y[pc]; pc = rx->x[pc]; continue;
        case RX_SAVE: case RX_EOL: case RX_WORDB: case RX_NWORDB: pc++; continue;
        case RX_BOL: if (rx->multiline && !rx->x[pc]) return 0; break;
        default: return 0;
      }
    }
    if (!sp) return 1;
    pc = stack[--sp];
  }
}
static int __ftl_rx_finish(struct __ftl_rx* rx, struct __ftl_rxnode* root) {
  __ftl_rx_emit(rx, RX_SAVE, 0, 0);
  int e = __ftl_rx_gen(rx, root);
  if (e) return e;
  __ftl_rx_emit(rx, RX_SAVE, 1, 0);
  __ftl_rx_emit(rx, RX_MATCH, 0, 0);
  rx->firstc = rx->op[1] == RX_CHAR ? rx->x[1] : -1;
  int* stack = (int*)__ftl_rx_mem(rx->n * 4 + 4);
  char* seen = (char*)__ftl_rx_mem(rx->n + 1);
  int sp = 0, ok = 1;
  stack[sp++] = 0;
  while (sp > 0 && ok) {
    int pc = stack[--sp];
    if (seen[pc]) continue;
    seen[pc] = 1;
    switch (rx->op[pc]) {
      case RX_JMP: stack[sp++] = rx->x[pc]; break;
      case RX_SPLIT: stack[sp++] = rx->x[pc]; stack[sp++] = rx->y[pc]; break;
      case RX_SAVE: case RX_BOL: case RX_EOL: case RX_WORDB: case RX_NWORDB: case RX_REP: stack[sp++] = pc + 1; break;
      case RX_LOOK: stack[sp++] = rx->y[pc]; break;
      case RX_CHAR: rx->firstset[rx->x[pc] & 255] = 1; break;
      case RX_ANY: for (int c = 0; c < 256; c++) if (c != '\n' && c != '\r') rx->firstset[c] = 1; break;
      case RX_CLASS: for (int c = 0; c < 256; c++) if ((rx->cls[rx->x[pc] * 32 + (c >> 3)] >> (c & 7)) & 1) rx->firstset[c] = 1; break;
      default: ok = 0; break;
    }
  }
  rx->hasfirst = ok;
  memset(seen, 0, (unsigned long)rx->n);
  rx->anchored = !rx->needbt && __ftl_rx_anchored(rx, stack, seen);
  return 0;
}
int __ftl_rx_compile(const char* pat, long len, int flags, void** out, int* ngroups) {
  struct __ftl_rx* rx = (struct __ftl_rx*)__ftl_alloc(sizeof(struct __ftl_rx));
  __ftl_rx_arena = &rx->mem;
  rx->refs = 1;
  rx->icase = flags & 1;
  rx->multiline = (flags & 2) != 0;
  rx->posix = (flags & 4) != 0;
  struct __ftl_rxp P;
  P.p = pat;
  P.e = pat + len;
  P.err = 0;
  P.ngroups = 1;
  P.rx = rx;
  P.nosubs = flags & 8;
  P.needbt = P.nullloop = 0;
  P.nopen = P.depth = 0;
  struct __ftl_rxnode* root = __ftl_rx_alt(&P);
  if (!P.err && P.p < P.e) P.err = 6;
  if (P.err) {
    __ftl_rx_free(rx);
    return P.err;
  }
  rx->ngroups = P.ngroups;
  rx->needbt = rx->counted = P.needbt;
  int e = __ftl_rx_finish(rx, root);
  if (!e && P.nullloop && !P.needbt) {
    struct __ftl_rx* c = (struct __ftl_rx*)__ftl_rx_mem(sizeof(struct __ftl_rx));
    *c = *rx;
    c->n = c->cap = 0;
    c->needbt = c->counted = 1;
    memset(c->firstset, 0, 256);
    e = __ftl_rx_finish(c, root);
    rx->cnt = c;
  }
  if (e) {
    __ftl_rx_free(rx);
    return e;
  }
  rx->dfa_ok = !rx->needbt;
  for (int i = 0; i < rx->n; i++)
    if (rx->op[i] == RX_BOL || rx->op[i] == RX_EOL || rx->op[i] == RX_WORDB || rx->op[i] == RX_NWORDB) rx->dfa_ok = 0;
  if (rx->dfa_ok) {
    struct __ftl_rx* rv = (struct __ftl_rx*)__ftl_rx_mem(sizeof(struct __ftl_rx));
    rv->cls = rx->cls;
    rv->ncls = rx->ncls;
    rv->clscap = rx->clscap;
    rv->icase = rx->icase;
    rv->rev = 1;
    rv->ngroups = 1;
    if (__ftl_rx_gen(rv, root)) rx->dfa_ok = 0;
    __ftl_rx_emit(rv, RX_MATCH, 0, 0);
    rx->rv = rv;
  }
  *out = rx;
  *ngroups = P.ngroups;
  return 0;
}

static int __ftl_rx_isword(int c) { return (c >= '0' && c <= '9') || (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || c == '_'; }
struct __ftl_rxbt {
  long* rep;
  int run_pc;
  const char* run_begin;
  const char* run_end;
};
struct __ftl_rxm {
  struct __ftl_rx* rx;
  const char* base;
  const char* start;
  const char* end;
  int mode, ncap;
  long steps, limit;
  struct __ftl_rxbt* bt;
  long* best;
  int (*keep)(struct __ftl_rxm* M, const char* sp, long* caps);
};
static int __ftl_rx_assert(struct __ftl_rxm* M, int pc, const char* sp) {
  struct __ftl_rx* rx = M->rx;
  switch (rx->op[pc]) {
    case RX_BOL:
      if (rx->x[pc]) return sp == M->base;
      if (sp == M->base && (M->mode & 8)) return 0;
      if (sp == M->base && !(M->mode & 128)) return 1;
      return rx->multiline && (sp[-1] == '\n' || (sp[-1] == '\r' && !(M->mode & 256)));
    case RX_EOL:
      if (rx->x[pc]) return sp == M->end;
      if (sp == M->end) return !(M->mode & 16);
      return rx->multiline && (*sp == '\n' || (*sp == '\r' && !(M->mode & 256)));
    default: {
      int a = (sp > M->base || (M->mode & 128)) && __ftl_rx_isword((unsigned char)sp[-1]);
      int b = sp < M->end && __ftl_rx_isword((unsigned char)*sp);
      if (sp == M->base && (M->mode & 32)) a = b;
      if (sp == M->end && (M->mode & 64)) b = a;
      if (rx->x[pc]) return a != b && b == (rx->x[pc] == '<');
      return rx->op[pc] == RX_WORDB ? a != b : a == b;
    }
  }
}
static int __ftl_rx_char(struct __ftl_rx* rx, int pc, int c) {
  switch (rx->op[pc]) {
    case RX_CHAR: return rx->x[pc] == c;
    case RX_ANY: return c != '\n' && c != '\r';
    default: return (rx->cls[rx->x[pc] * 32 + (c >> 3)] >> (c & 7)) & 1;
  }
}
struct __ftl_rxdfa {
  struct __ftl_rx* rx;
  int lf;
  int nst, cap;
  int** lists;
  int* lens;
  int* flags;
  int* matchIdx;
  int* trans;
  int hcap;
  int* hash;
  int* tmp;
  int* mark;
  int gen;
};
static void __ftl_dfa_close(struct __ftl_rx* rx, int pc, int* out, int* n, int* mark, int gen) {
  for (;;) {
    if (mark[pc] == gen) return;
    mark[pc] = gen;
    int op = rx->op[pc];
    if (op == RX_JMP) { pc = rx->x[pc]; continue; }
    if (op == RX_SPLIT) { __ftl_dfa_close(rx, rx->x[pc], out, n, mark, gen); pc = rx->y[pc]; continue; }
    if (op == RX_SAVE) { pc++; continue; }
    out[(*n)++] = pc;
    return;
  }
}
static unsigned long __ftl_dfa_hash(const int* l, int n, int fl) {
  unsigned long h = 1469598103934665603UL ^ (unsigned long)fl;
  for (int i = 0; i < n; i++) h = (h ^ (unsigned long)l[i]) * 1099511628211UL;
  return h;
}
static int __ftl_dfa_intern(struct __ftl_rxdfa* D, int* l, int n, int fl) {
  unsigned long h = __ftl_dfa_hash(l, n, fl);
  int slot = (int)(h & (unsigned long)(D->hcap - 1));
  for (;;) {
    int id = D->hash[slot];
    if (id < 0) break;
    if (D->lens[id] == n && D->flags[id] == fl && !memcmp(D->lists[id], l, n * 4)) return id;
    slot = (slot + 1) & (D->hcap - 1);
  }
  if (D->nst >= D->cap) return -3;
  int id = D->nst++;
  int* copy = (int*)__ftl_rx_mem(n * 4 + 4);
  memcpy(copy, l, n * 4);
  D->lists[id] = copy;
  D->lens[id] = n;
  D->flags[id] = fl;
  int mi = -1;
  for (int i = 0; i < n; i++)
    if (D->rx->op[l[i]] == RX_MATCH) { mi = i; break; }
  D->matchIdx[id] = mi;
  for (int c = 0; c < 256; c++) D->trans[id * 256 + c] = -1;
  D->hash[slot] = id;
  return id;
}
static struct __ftl_rxdfa* __ftl_dfa_new(struct __ftl_rx* rx, int lf) {
  struct __ftl_rxdfa* D = (struct __ftl_rxdfa*)__ftl_rx_mem(sizeof(struct __ftl_rxdfa));
  D->rx = rx;
  D->lf = lf;
  D->cap = 2048;
  D->lists = (int**)__ftl_rx_mem(D->cap * 8);
  D->lens = (int*)__ftl_rx_mem(D->cap * 4);
  D->flags = (int*)__ftl_rx_mem(D->cap * 4);
  D->matchIdx = (int*)__ftl_rx_mem(D->cap * 4);
  D->trans = (int*)__ftl_rx_mem_raw((long)D->cap * 256 * 4);
  D->hcap = 4096;
  D->hash = (int*)__ftl_rx_mem(D->hcap * 4);
  for (int i = 0; i < D->hcap; i++) D->hash[i] = -1;
  D->tmp = (int*)__ftl_rx_mem(rx->n * 4 + 4);
  D->mark = (int*)__ftl_rx_mem(rx->n * 4 + 4);
  return D;
}
static int __ftl_dfa_start(struct __ftl_rxdfa* D) {
  if (D->nst) return 0;
  int n = 0;
  D->gen++;
  __ftl_dfa_close(D->rx, 0, D->tmp, &n, D->mark, D->gen);
  return __ftl_dfa_intern(D, D->tmp, n, 0);
}
static int __ftl_dfa_step(struct __ftl_rxdfa* D, int s, int c) {
  int t = D->trans[s * 256 + c];
  if (t != -1) return t;
  struct __ftl_rx* rx = D->rx;
  int* l = D->lists[s];
  int len = D->lens[s];
  int mi = D->matchIdx[s];
  int matched = (D->flags[s] & 1) || (D->lf && mi >= 0);
  int lim = D->lf && mi >= 0 ? mi : len;
  int n = 0;
  D->gen++;
  for (int i = 0; i < lim; i++) {
    int pc = l[i];
    if (rx->op[pc] == RX_MATCH) continue;
    if (__ftl_rx_char(rx, pc, c)) __ftl_dfa_close(rx, pc + 1, D->tmp, &n, D->mark, D->gen);
  }
  if (D->lf && !matched) __ftl_dfa_close(rx, 0, D->tmp, &n, D->mark, D->gen);
  if (n == 0) t = -2;
  else t = __ftl_dfa_intern(D, D->tmp, n, D->lf ? matched : 0);
  if (t == -3) return -3;
  D->trans[s * 256 + c] = t;
  return t;
}
static long __ftl_dfa_fwd(struct __ftl_rx* rx, int lf, const char* start, const char* end) {
  struct __ftl_rxdfa** slot = lf ? &rx->fwd : &rx->longest;
  if (!*slot) *slot = __ftl_dfa_new(rx, lf);
  struct __ftl_rxdfa* D = *slot;
  int s = __ftl_dfa_start(D);
  if (s < 0) return -3;
  long found = -1;
  const unsigned char* p = (const unsigned char*)start;
  const unsigned char* e = (const unsigned char*)end;
  for (;;) {
    if (D->matchIdx[s] >= 0) found = (const char*)p - start;
    if (p >= e) break;
    if (lf && s == 0 && rx->hasfirst) {
      while (p < e && !rx->firstset[*p]) p++;
      if (p >= e) break;
    }
    int t = __ftl_dfa_step(D, s, *p);
    if (t == -3) return -3;
    if (t == -2) break;
    s = t;
    p++;
  }
  return found;
}
static long __ftl_dfa_bwd(struct __ftl_rx* rx, const char* lo, const char* end) {
  struct __ftl_rx* rv = rx->rv;
  if (!rx->bwd) rx->bwd = __ftl_dfa_new(rv, 0);
  struct __ftl_rxdfa* D = rx->bwd;
  int s = __ftl_dfa_start(D);
  if (s < 0) return -3;
  long best = -1;
  const char* p = end;
  for (;;) {
    if (D->matchIdx[s] >= 0) best = p - lo;
    if (p <= lo) break;
    int t = __ftl_dfa_step(D, s, (unsigned char)p[-1]);
    if (t == -3) return -3;
    if (t == -2) break;
    s = t;
    p--;
  }
  return best;
}
struct __ftl_rxlist { int n; int* pc; long* caps; };
static void __ftl_rx_add(struct __ftl_rxm* M, struct __ftl_rxlist* l, int* mark, int gen, int pc, long* caps, const char* sp) {
  struct __ftl_rx* rx = M->rx;
  for (;;) {
    if (mark[pc] == gen) return;
    mark[pc] = gen;
    switch (rx->op[pc]) {
      case RX_JMP: pc = rx->x[pc]; continue;
      case RX_SPLIT:
        __ftl_rx_add(M, l, mark, gen, rx->x[pc], caps, sp);
        pc = rx->y[pc];
        continue;
      case RX_SAVE: {
        int k = rx->x[pc];
        long old = caps[k];
        caps[k] = sp - M->base;
        __ftl_rx_add(M, l, mark, gen, pc + 1, caps, sp);
        caps[k] = old;
        return;
      }
      case RX_BOL: case RX_EOL: case RX_WORDB: case RX_NWORDB:
        if (!__ftl_rx_assert(M, pc, sp)) return;
        pc++;
        continue;
      default: {
        int i = l->n++;
        l->pc[i] = pc;
        memcpy(l->caps + (long)i * M->ncap, caps, M->ncap * 8);
        return;
      }
    }
  }
}
static int __ftl_rx_bits(struct __ftl_rxm* M, long* out, long len) {
  struct __ftl_rx* rx = M->rx;
  int n = rx->n, nc = M->ncap;
  long w = len + 1, nbits = (long)n * w, words = (nbits + 63) >> 6;
  long need = (words + nc) * 8 + (nbits + 1) * 16;
  __ftl_rx_scratch_grow(need);
  unsigned long* seen = (unsigned long*)__ftl_rx_scratch;
  long* caps = (long*)(seen + words);
  long* st = caps + nc;
  for (long i = 0; i < words; i++) seen[i] = 0;
  for (int i = 0; i < nc; i++) caps[i] = -1;
  const char* s0 = M->start;
  st[0] = 0, st[1] = 0;
  long top = 2;
  while (top) {
    top -= 2;
    long a = st[top], p = st[top + 1];
    if (a < 0) {
      caps[-1 - a] = p;
      continue;
    }
    int pc = (int)a;
    for (;;) {
      long b = (long)pc * w + p;
      if (seen[b >> 6] >> (b & 63) & 1) break;
      seen[b >> 6] |= 1UL << (b & 63);
      int op = rx->op[pc];
      if (op == RX_JMP) {
        pc = rx->x[pc];
      } else if (op == RX_SPLIT) {
        st[top] = rx->y[pc], st[top + 1] = p, top += 2;
        pc = rx->x[pc];
      } else if (op == RX_SAVE) {
        int k = rx->x[pc];
        st[top] = -1 - k, st[top + 1] = caps[k], top += 2;
        caps[k] = (s0 + p) - M->base;
        pc++;
      } else if (op == RX_MATCH) {
        if ((M->mode & 2) && p != len) break;
        if ((M->mode & 4) && (s0 + p) - M->base == caps[0]) break;
        memcpy(out, caps, nc * 8);
        return 1;
      } else if (op == RX_BOL || op == RX_EOL || op == RX_WORDB || op == RX_NWORDB) {
        if (!__ftl_rx_assert(M, pc, s0 + p)) break;
        pc++;
      } else {
        if (p >= len || !__ftl_rx_char(rx, pc, (unsigned char)s0[p])) break;
        pc++, p++;
      }
    }
  }
  return 0;
}
static int __ftl_rx_pike(struct __ftl_rxm* M, long* out) {
  struct __ftl_rx* rx = M->rx;
  int n = rx->n, nc = M->ncap;
  if ((M->mode & 257) == 1 && (long)n * (M->end - M->start + 1) <= 65536)
    return __ftl_rx_bits(M, out, M->end - M->start);
  struct __ftl_rxlist a, b;
  long need = ((long)n * nc * 2 + nc) * 8 + (long)n * 12;
  __ftl_rx_scratch_grow(need);
  a.caps = (long*)__ftl_rx_scratch;
  b.caps = a.caps + (long)n * nc;
  long* tmp = b.caps + (long)n * nc;
  a.pc = (int*)(tmp + nc);
  b.pc = a.pc + n;
  int* mark = b.pc + n;
  for (int i = 0; i < n; i++) mark[i] = 0;
  struct __ftl_rxlist* cl = &a;
  struct __ftl_rxlist* nl = &b;
  cl->n = 0;
  int gen = 0, matched = 0, once = (M->mode & 1) || rx->anchored;
  const char* sp = M->start;
  for (;; sp++) {
    if (!matched && (sp == M->start || !once)) {
      if (once) {
      } else if (cl->n == 0 && rx->firstc >= 0 && sp < M->end && (unsigned char)*sp != rx->firstc) {
        const char* q = (const char*)memchr(sp, rx->firstc, M->end - sp);
        sp = q ? q : M->end;
      } else if (cl->n == 0 && rx->hasfirst) {
        while (sp < M->end && !rx->firstset[(unsigned char)*sp]) sp++;
        if (sp == M->end) break;
      }
      if (rx->hasfirst && (sp == M->end || !rx->firstset[(unsigned char)*sp])) goto step;
      gen++;
      for (int i = 0; i < cl->n; i++) mark[cl->pc[i]] = gen;
      for (int i = 0; i < nc; i++) tmp[i] = -1;
      __ftl_rx_add(M, cl, mark, gen, 0, tmp, sp);
    }
  step:
    if (cl->n == 0) {
      if (matched || once || sp >= M->end) break;
      continue;
    }
    int c = sp < M->end ? (unsigned char)*sp : -1;
    gen++;
    nl->n = 0;
    for (int i = 0; i < cl->n; i++) {
      int pc = cl->pc[i];
      long* caps = cl->caps + (long)i * nc;
      if (matched && (M->mode & 256) && caps[0] > out[0]) continue;
      if (rx->op[pc] == RX_MATCH) {
        if ((M->mode & 2) && sp != M->end) continue;
        if ((M->mode & 4) && sp - M->base == caps[0]) continue;
        if (M->mode & 256) {
          if (once && (M->mode & 512)) return 1;
          if (!matched || caps[0] < out[0] || (caps[0] == out[0] && caps[1] > out[1])) memcpy(out, caps, nc * 8);
          matched = 1;
          continue;
        }
        matched = 1;
        memcpy(out, caps, nc * 8);
        break;
      }
      if (c >= 0 && __ftl_rx_char(rx, pc, c)) __ftl_rx_add(M, nl, mark, gen, pc + 1, caps, sp + 1);
    }
    struct __ftl_rxlist* t = cl;
    cl = nl;
    nl = t;
    if (sp >= M->end) break;
  }
  return matched;
}
static int __ftl_rx_keep(struct __ftl_rxm* M, const char* sp, long* caps) {
  if (caps[1] > M->best[1]) memcpy(M->best, caps, M->ncap * 8);
  return sp == M->end;
}
static int __ftl_rx_bt(struct __ftl_rxm* M, int pc, const char* sp, long* caps, const char** endp) {
  struct __ftl_rx* rx = M->rx;
  for (;;) {
    if (++M->steps > M->limit) return -1;
    switch (rx->op[pc]) {
      case RX_MATCH:
        if ((M->mode & 2) && sp != M->end) return 0;
        if ((M->mode & 4) && sp - M->base == caps[0]) return 0;
        return M->keep ? M->keep(M, sp, caps) : 1;
      case RX_LOOKEND: *endp = sp; return 1;
      case RX_REP: {
        long* r = M->bt->rep + 2 * rx->x[pc];
        int greedy = rx->y[pc], body = greedy ? rx->x[pc + 1] : rx->y[pc + 1], out = greedy ? rx->y[pc + 1] : rx->x[pc + 1];
        int res;
        if (!greedy && (res = __ftl_rx_bt(M, out, sp, caps, endp))) return res;
        long pos = sp - M->base, r0 = r[0], r1 = r[1];
        res = 0;
        if (r1 == 0 || r0 != pos) r[0] = pos, r[1] = 1, res = __ftl_rx_bt(M, body, sp, caps, endp);
        else if (r1 < 2) r[1] = 2, res = __ftl_rx_bt(M, body, sp, caps, endp);
        r[0] = r0;
        r[1] = r1;
        if (res || !greedy) return res;
        pc = out;
        continue;
      }
      case RX_JMP: pc = rx->x[pc]; continue;
      case RX_SPLIT: {
        int first = rx->x[pc], exit = rx->y[pc];
        if (rx->op[first] <= RX_CLASS && rx->op[first + 1] == RX_JMP && rx->x[first + 1] == pc) {
          int next = exit;
          while (rx->op[next] == RX_SAVE) next++;
          if (rx->op[next] == RX_CHAR && !__ftl_rx_char(rx, first, rx->x[next])) {
            struct __ftl_rxbt* bt = M->bt;
            if (bt->run_pc != pc || sp < bt->run_begin || sp > bt->run_end) {
              const char* p = sp;
              while (p < M->end && __ftl_rx_char(rx, first, (unsigned char)*p)) {
                if (++p - sp > M->limit) return -1;
              }
              bt->run_pc = pc;
              bt->run_begin = sp;
              bt->run_end = p;
            }
            long len = bt->run_end - sp;
            M->steps += len * 3 + 1;
            if (M->steps > M->limit) return -1;
            int r = __ftl_rx_bt(M, exit, bt->run_end, caps, endp);
            if (r) return r;
            M->steps += len * (next - exit + 1);
            return M->steps > M->limit ? -1 : 0;
          }
        }
        int r = __ftl_rx_bt(M, rx->x[pc], sp, caps, endp);
        if (r) return r;
        pc = rx->y[pc];
        continue;
      }
      case RX_SAVE: {
        int k = rx->x[pc];
        long old = caps[k];
        caps[k] = sp - M->base;
        int r = __ftl_rx_bt(M, pc + 1, sp, caps, endp);
        if (r) return r;
        caps[k] = old;
        return 0;
      }
      case RX_BOL: case RX_EOL: case RX_WORDB: case RX_NWORDB:
        if (!__ftl_rx_assert(M, pc, sp)) return 0;
        pc++;
        continue;
      case RX_BACKREF: {
        int g = rx->x[pc];
        if (g >= rx->ngroups) return 0;
        long s = caps[2 * g], e = caps[2 * g + 1];
        if (s < 0 || e < s) return 0;
        {
          long len = e - s;
          if (M->end - sp < len) return 0;
          for (long i = 0; i < len; i++) {
            int x = (unsigned char)M->base[s + i], y = (unsigned char)sp[i];
            if (rx->icase) { x = tolower(x); y = tolower(y); }
            if (x != y) return 0;
          }
          sp += len;
        }
        pc++;
        continue;
      }
      case RX_LOOK: {
        int neg = rx->x[pc];
        long sbuf[16];
        long* save = M->ncap <= 16 ? sbuf : (long*)__ftl_alloc(M->ncap * 8);
        memcpy(save, caps, M->ncap * 8);
        const char* le;
        int mode = M->mode;
        M->mode &= ~6;
        int r = __ftl_rx_bt(M, pc + 1, sp, caps, &le);
        M->mode = mode;
        int r2 = 0;
        if (r >= 0 && neg) {
          memcpy(caps, save, M->ncap * 8);
          if (!r) r2 = __ftl_rx_bt(M, rx->y[pc], sp, caps, endp);
        } else if (r > 0) {
          r2 = __ftl_rx_bt(M, rx->y[pc], sp, caps, endp);
        }
        if (r >= 0 && !(neg && r) && !r2 && !(!neg && !r)) memcpy(caps, save, M->ncap * 8);
        if (save != sbuf) free(save);
        if (r < 0) return r;
        if (neg ? r : !r) return 0;
        return r2;
      }
      default:
        if (sp >= M->end || !__ftl_rx_char(rx, pc, (unsigned char)*sp)) return 0;
        sp++;
        pc++;
        continue;
    }
  }
}
static int __ftl_rx_btrun(struct __ftl_rxm* M, long* caps, long limit, int per_start, long* best) {
  struct __ftl_rx* rx = M->rx;
  struct __ftl_rxbt state;
  M->bt = &state;
  long rbuf[16];
  state.rep = rx->nrep <= 8 ? rbuf : (long*)__ftl_alloc(rx->nrep * 16);
  for (int i = 0; i < rx->nrep * 2; i++) state.rep[i] = 0;
  M->steps = 0;
  M->limit = limit;
  state.run_pc = -1;
  int r = 0;
  for (const char* sp = M->start; sp <= M->end; sp++) {
    if (!(M->mode & 1) && rx->hasfirst) {
      if (rx->firstc >= 0) {
        sp = (const char*)memchr(sp, rx->firstc, M->end - sp);
        if (!sp) break;
      } else {
        while (sp < M->end && !rx->firstset[(unsigned char)*sp]) sp++;
        if (sp == M->end) break;
      }
    }
    for (int i = 0; i < M->ncap; i++) caps[i] = -1;
    const char* le;
    if (per_start) M->steps = 0;
    if (best) best[1] = -1;
    r = __ftl_rx_bt(M, 0, sp, caps, &le);
    if (best && best[1] >= 0) r = 1, memcpy(caps, best, M->ncap * 8);
    if (r || (M->mode & 1)) break;
  }
  if (state.rep != rbuf) free(state.rep);
  return r;
}
int __ftl_rx_exec(void* prog, const char* base, const char* start, const char* end, int mode, long* caps) {
  struct __ftl_rxm M;
  M.rx = (struct __ftl_rx*)prog;
  M.base = base;
  M.start = start;
  M.end = end;
  M.mode = mode;
  M.keep = 0;
  M.ncap = M.rx->ngroups * 2;
  M.steps = 0;
  struct __ftl_rx* bp = M.rx->needbt ? M.rx : M.rx->cnt && !(mode & 256) && end - start <= 2048 ? M.rx->cnt : 0;
  if (bp) {
    M.rx = bp;
    int r = __ftl_rx_btrun(&M, caps, bp == prog ? 20000000 : 2000000, bp == prog, 0);
    if (r >= 0 || bp == prog) return r;
    M.rx = (struct __ftl_rx*)prog;
  }
  if (M.rx->dfa_ok && !(mode & 7) && __ftl_spin_try_lock(&M.rx->dfa_lock)) {
    __ftl_rx_arena = &M.rx->mem;
    long e = __ftl_dfa_fwd(M.rx, 1, start, end);
    long s = e >= 0 && !(mode & 512) ? __ftl_dfa_bwd(M.rx, start, start + e) : -3;
    if (s >= 0 && M.rx->ngroups == 1 && (mode & 256)) {
      long k = __ftl_dfa_fwd(M.rx, 0, start + s, end);
      e = k < 0 ? -3 : s + k;
    }
    __ftl_spin_unlock(&M.rx->dfa_lock);
    if (e == -1) return 0;
    if (e >= 0) {
      if (mode & 512) return 1;
      if (s >= 0) {
        M.start = start + s;
        M.mode = mode | 1;
        if (M.rx->ngroups == 1) {
          caps[0] = (start + s) - base;
          caps[1] = (start + e) - base;
          return 1;
        }
        return __ftl_rx_pike(&M, caps);
      }
    }
  }
  return __ftl_rx_pike(&M, caps);
}

int __ftl_rx_exec_posix(void* prog, const char* base, const char* start, const char* end, int mode, long* caps) {
  struct __ftl_rx* rx = (struct __ftl_rx*)prog;
  if (!rx->needbt) return __ftl_rx_exec(prog, base, start, end, mode, caps);
  struct __ftl_rxm M = {rx, base, start, end, mode, rx->ngroups * 2};
  M.keep = __ftl_rx_keep;
  long bb[16];
  M.best = M.ncap <= 16 ? bb : (long*)__ftl_alloc(M.ncap * 8);
  int r = __ftl_rx_btrun(&M, caps, 20000000, 1, M.best);
  if (M.best != bb) free(M.best);
  return r;
}

unsigned int __ftl_getrandom32(void) {
  unsigned int v = 0;
  if (__builtin_syscall(__FTL_NR_getrandom, &v, 4, 0) != 4) { long ts[2] = {0, 0}; __builtin_syscall(__FTL_NR_clock_gettime, 0, (long)ts); v = (unsigned int)ts[0] * 2654435761u; }
  return v;
}
#ifdef __FTL_STRICT_STD
int __ftl_rstate[34];
int __ftl_ri = -1;
void srand(unsigned int seed) {
  int i;
  if (seed == 0) seed = 1;
  __ftl_rstate[0] = (int)seed;
  long word = (int)seed;
  for (i = 1; i < 31; i++) {
    long hi = word / 127773;
    long lo = word % 127773;
    word = 16807 * lo - 2836 * hi;
    if (word < 0) word += 2147483647;
    __ftl_rstate[i] = (int)word;
  }
  for (i = 31; i < 34; i++) __ftl_rstate[i] = __ftl_rstate[i - 31];
  __ftl_ri = 34;
  for (i = 0; i < 310; i++) {
    int k = __ftl_ri % 34;
    __ftl_rstate[k] = (int)((unsigned int)__ftl_rstate[(__ftl_ri - 31) % 34] + (unsigned int)__ftl_rstate[(__ftl_ri - 3) % 34]);
    __ftl_ri++;
  }
}
int rand(void) {
  if (__ftl_ri < 0) srand(1);
  int k = __ftl_ri % 34;
  unsigned int v = (unsigned int)__ftl_rstate[(__ftl_ri - 31) % 34] + (unsigned int)__ftl_rstate[(__ftl_ri - 3) % 34];
  __ftl_rstate[k] = (int)v;
  __ftl_ri++;
  if (__ftl_ri >= 340000000) __ftl_ri -= 339999966;
  return (int)(v >> 1);
}
#else
unsigned long __ftl_rng;
int __ftl_rng_seeded;
void srand(unsigned int seed) {
  __ftl_rng_seeded = 1;
  __ftl_rng = 1442695040888963407UL;
  __ftl_rng += (unsigned long)seed + 0x853c49e6748fea9bUL - 1;
  __ftl_rng = __ftl_rng * 6364136223846793005UL + 1442695040888963407UL;
}
int rand(void) {
  if (!__ftl_rng_seeded) srand(1);
  unsigned long old = __ftl_rng;
  __ftl_rng = old * 6364136223846793005UL + 1442695040888963407UL;
  unsigned int xs = (unsigned int)(((old >> 18) ^ old) >> 27);
  unsigned int rot = (unsigned int)(old >> 59);
  return (int)(((xs >> rot) | (xs << ((32 - rot) & 31))) >> 1);
}
#endif
long random(void) { return rand(); }
void srandom(unsigned int seed) { srand(seed); }
#ifdef __FTL_STRICT_STD
struct __ftl_rsnap { int st[34], i; };
static void __ftl_rsave(struct __ftl_rsnap* s) { memcpy(s->st, __ftl_rstate, sizeof s->st), s->i = __ftl_ri; }
static void __ftl_rload(const struct __ftl_rsnap* s) { memcpy(__ftl_rstate, s->st, sizeof s->st), __ftl_ri = s->i; }
#else
struct __ftl_rsnap { unsigned long rng; int seeded; };
static void __ftl_rsave(struct __ftl_rsnap* s) { s->rng = __ftl_rng, s->seeded = __ftl_rng_seeded; }
static void __ftl_rload(const struct __ftl_rsnap* s) { __ftl_rng = s->rng, __ftl_rng_seeded = s->seeded; }
#endif
static struct { char* buf; struct __ftl_rsnap s; } __ftl_rbufs[16];
static char __ftl_rdefault[8];
static char* __ftl_ractive = __ftl_rdefault;
static struct __ftl_rsnap* __ftl_rsnap_of(char* buf, int add) {
  for (int i = 0; i < 16; i++)
    if (__ftl_rbufs[i].buf == buf) return &__ftl_rbufs[i].s;
  for (int i = 0; add && i < 16; i++)
    if (!__ftl_rbufs[i].buf) return __ftl_rbufs[i].buf = buf, &__ftl_rbufs[i].s;
  return 0;
}
static char* __ftl_rswitch(char* to) {
  struct __ftl_rsnap* cur = __ftl_rsnap_of(__ftl_ractive, 1);
  if (cur) __ftl_rsave(cur);
  char* old = __ftl_ractive;
  __ftl_ractive = to;
  return old;
}
char* initstate(unsigned int seed, char* buf, unsigned long n) {
  if (n < 8 || !__ftl_rsnap_of(buf, 1)) return errno = 22, (char*)0;
  char* old = __ftl_rswitch(buf);
  srandom(seed);
  return old;
}
char* setstate(char* buf) {
  struct __ftl_rsnap* s = __ftl_rsnap_of(buf, 0);
  if (!s) return errno = 22, (char*)0;
  char* old = __ftl_rswitch(buf);
  __ftl_rload(s);
  return old;
}
unsigned long* __ftl_envp;
static long __ftl_vdso_gettime;
long __ftl_clock_gettime(long id, long* ts);
long time(long* t) {
  long ts[2];
  __ftl_clock_gettime(5, ts);
  if (t) *t = ts[0];
  return ts[0];
}
typedef unsigned long rlim_t;
struct rlimit { rlim_t rlim_cur; rlim_t rlim_max; };
void* mmap(void* a, unsigned long n, int prot, int flags, int fd, long off);
int munmap(void* a, unsigned long n);
int madvise(void* a, unsigned long n, int advice);
void* mremap(void* a, unsigned long n, unsigned long m, int flags, ...);
#if defined(__ftl_host_os__)
static unsigned long* __ftl_auxv_entry(unsigned long type) {
  static unsigned long v[][2] = __FTL_HOST_AUXV;
  for (unsigned i = 0; i < sizeof v / sizeof *v; i++)
    if (v[i][0] == type) return v[i];
  return 0;
}
#else
static unsigned long* __ftl_auxv_entry(unsigned long type) {
  static unsigned long* from;
  unsigned long* av = from ? from : __ftl_envp;
  for (int n = from ? 4 : 0; av && n < 4;) {
    while (*av) av++;
    av++;
    for (n = 0; av[2 * n] && av[2 * n] < 256 && n < 64; n++) {}
    if (av[2 * n]) n = 0;
  }
  from = av;
  for (; av && av[0]; av += 2)
    if (av[0] == type) return av;
  return 0;
}
#endif
unsigned long __ftl_auxval(unsigned long type) {
  unsigned long* e = __ftl_auxv_entry(type);
  return e ? e[1] : 0;
}
unsigned long getauxval(unsigned long type) {
  unsigned long* e = __ftl_auxv_entry(type);
  if (!e) errno = 2;
  return e ? e[1] : 0;
}
