// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

struct __ftl_dns {
  char names[3][64], search[512];
  int servers, timeout, attempts, dots;
};
static long __ftl_dns_clock(void) {
  long t[2] = {0, 0};
  __ftl_clock_gettime(1, t);
  return t[0] * 1000 + t[1] / 1000000;
}
static void __ftl_dns_read(struct __ftl_dns* c) {
  long len;
  char* buf = __ftl_etc_file("/etc/resolv.conf", &len);
  memset(c, 0, sizeof *c);
  c->attempts = 2, c->dots = 1;
  for (char* line = buf; buf && line < buf + len;) {
    char* eol = strchr(line, '\n');
    if (!eol) eol = buf + len;
    *eol = 0;
    char *at = line, *key = __ftl_etc_word(&at), *w;
    if (key && !strcmp(key, "nameserver")) {
      if (c->servers < 3 && (w = __ftl_etc_word(&at)) && strlen(w) < 64) strcpy(c->names[c->servers++], w);
    } else if (key && (!strcmp(key, "search") || !strcmp(key, "domain"))) {
      unsigned long n = 0;
      memset(c->search, 0, sizeof c->search);
      while ((w = __ftl_etc_word(&at)) && n + strlen(w) + 2 < sizeof c->search)
        strcpy(c->search + n, w), n += strlen(w) + 1;
    } else if (key && !strcmp(key, "options")) {
      while ((w = __ftl_etc_word(&at))) {
        char* colon = strchr(w, ':');
        int v = colon ? atoi(colon + 1) : -1;
        if (v < 0) continue;
        if (!strncmp(w, "timeout:", 8)) c->timeout = v < 1 ? 1 : v > 30 ? 30 : v;
        if (!strncmp(w, "attempts:", 9)) c->attempts = v < 1 ? 1 : v > 5 ? 5 : v;
        if (!strncmp(w, "ndots:", 6)) c->dots = v > 15 ? 15 : v;
      }
    }
    line = eol + 1;
  }
  free(buf);
  if (!c->servers) strcpy(c->names[c->servers++], "127.0.0.1");
}
static int __ftl_dns_name(const unsigned char* b, int n, int p, char* to) {
  char out[256];
  for (int k = 0, jumps = 0; p < n;) {
    int c = b[p];
    if (c >= 192) {
      if (p + 1 >= n || ++jumps > 64) return 0;
      p = (c & 63) << 8 | b[p + 1];
      continue;
    }
    if (!c) return k ? (out[k - 1] = 0, strcpy(to, out), 1) : 0;
    if (c > 63 || p + c >= n || k + c + 1 > 254) return 0;
    for (int i = 0; i < c; i++) {
      unsigned char x = b[++p];
      if (x <= 32 || x >= 127 || x == '.') return 0;
      out[k++] = (char)x;
    }
    out[k++] = '.', p++;
  }
  return 0;
}
int __ftl_dns_answers(const unsigned char* b, int n, int p, int type, unsigned char (*out)[16], int max, char* canon) {
  int found = 0, size = type == 1 ? 4 : 16;
  for (int left = b[6] << 8 | b[7]; left && p < n; left--) {
    int owner = p;
    while (p < n && b[p] && b[p] < 192) p += b[p] + 1;
    p += p < n && b[p] ? 2 : 1;
    if (p + 10 > n) break;
    int kind = b[p] << 8 | b[p + 1], cls = b[p + 2] << 8 | b[p + 3], len = b[p + 8] << 8 | b[p + 9];
    p += 10;
    if (p + len > n) break;
    if (kind == type && cls == 1 && len == size && found < max) {
      if (!found) __ftl_dns_name(b, n, owner, canon);
      memset(out[found], 0, 16);
      memcpy(out[found++], b + p, (unsigned long)size);
    }
    p += len;
  }
  return found;
}
static int __ftl_dns_same(const unsigned char* b, long n, const unsigned char* q, int qn) {
  if (n < qn || b[0] != q[0] || b[1] != q[1] || !(b[2] & 0x80) || b[4] || b[5] != 1) return 0;
  for (int i = 12; i < qn; i++)
    if (b[i] != q[i] && (i >= qn - 4 || (b[i] | 32) != (q[i] | 32) || (q[i] | 32) < 'a' || (q[i] | 32) > 'z')) return 0;
  return 1;
}
static int __ftl_dns_wait(int fd, int events, long end) {
  for (;;) {
    long left = end - __ftl_dns_clock();
    if (left <= 0) return 0;
    struct pollfd p = {fd, (short)events, 0};
    int r = poll(&p, 1, (int)left);
    if (r > 0) return 1;
    if (!r || errno != 4) return 0;
  }
}
static int __ftl_dns_open(const struct sockaddr_in6* a, int type) {
  int fd = socket(a->sin6_family, type | 02004000, 0);
  if (fd >= 0 && connect(fd, (const struct sockaddr*)a, a->sin6_family == 2 ? 16 : 28) && errno != 115) close(fd), fd = -1;
  return fd;
}
static long __ftl_dns_tcp(const struct sockaddr_in6* a, const unsigned char* q, int qn, unsigned char* b, long end) {
  unsigned char m[300];
  m[0] = (unsigned char)(qn >> 8), m[1] = (unsigned char)qn;
  memcpy(m + 2, q, (unsigned long)qn);
  long at = 0, have = 0, size = 2, r;
  int fd = __ftl_dns_open(a, 1);
  while (fd >= 0 && at < qn + 2 && __ftl_dns_wait(fd, 4, end)) {
    r = send(fd, m + at, (unsigned long)(qn + 2 - at), 0x4000);
    if (r < 0 && errno != 11 && errno != 4) break;
    if (r > 0) at += r;
  }
  while (at == qn + 2 && have < size && __ftl_dns_wait(fd, 1, end)) {
    r = recv(fd, b + have, (unsigned long)(size - have), 0);
    if (!r || (r < 0 && errno != 11 && errno != 4)) break;
    if (r > 0 && (have += r) == 2 && size == 2) size = 2 + (b[0] << 8 | b[1]);
  }
  if (fd >= 0) close(fd);
  if (have < 3 || have < size) return -1;
  memmove(b, b + 2, (unsigned long)(have - 2));
  return have - 2;
}
struct __ftl_dns_found { int n; unsigned char (*out)[16]; int* fams; int max; char* canon; };
static int __ftl_dns_ask(const struct __ftl_dns* c, const char* name, int family, struct __ftl_dns_found* f,
                         long until) {
  unsigned char q[2][280], *b;
  int qn = 12, done = family == 10 ? 1 : family == 2 ? 2 : 0, err = -3;
  memset(q, 0, sizeof q);
  for (const char* s = name; *s;) {
    int k = (int)strcspn(s, ".");
    if (!k || k > 63 || qn + k > 265) return -2;
    q[0][qn++] = (unsigned char)k;
    memcpy(q[0] + qn, s, (unsigned long)k);
    qn += k, s += k + (s[k] == '.');
  }
  qn += 5;
  q[0][2] = q[0][5] = q[0][qn - 1] = 1;
  memcpy(q[1], q[0], (unsigned long)qn);
  q[0][qn - 3] = 1, q[1][qn - 3] = 28;
  getrandom(q[0], 2, 0), getrandom(q[1], 2, 0);
  if (q[0][0] == q[1][0]) q[1][0] ^= 1;
  if (!(b = (unsigned char*)malloc(65540))) return -10;
  for (int turn = 0; turn < c->attempts * c->servers && done != 3 && !f->n && err != -2; turn++) {
    struct sockaddr_in6 a;
    long now = __ftl_dns_clock(), end = now + (c->timeout ? c->timeout : turn < c->servers ? 2 : 5) * 1000L;
    if (until && end > until) end = until;
    if (end <= now) break;
    memset(&a, 0, sizeof a);
    unsigned char num[16];
    int fam = __ftl_numeric(c->names[turn % c->servers], num, &a.sin6_scope_id), skip = done;
    if (!fam) continue;
    a.sin6_family = (sa_family_t)fam, a.sin6_port = htons(53);
    memcpy(fam == 2 ? (void*)&((struct sockaddr_in*)&a)->sin_addr : (void*)&a.sin6_addr, num, fam == 2 ? 4 : 16);
    int fd = __ftl_dns_open(&a, 2);
    if (fd < 0) continue;
    for (int i = 0; i < 2; i++)
      if (!(done >> i & 1) && send(fd, q[i], (unsigned long)qn, 0x4000) < 0) skip = 3;
    while (skip != 3 && __ftl_dns_wait(fd, 1, end)) {
      long r = recv(fd, b, 65535, 0);
      if (r < 0 && errno != 11 && errno != 4) break;
      int i = r >= qn && __ftl_dns_same(b, r, q[1], qn), code;
      if (r < qn || skip >> i & 1 || (!i && !__ftl_dns_same(b, r, q[0], qn))) continue;
      skip |= 1 << i;
      if (b[2] & 2 && ((r = __ftl_dns_tcp(&a, q[i], qn, b, end)) < 0 || !__ftl_dns_same(b, r, q[i], qn))) continue;
      if ((code = b[3] & 15) == 3) {
        done |= 1 << i, err = -2;
      } else if (!code) {
        int room = family || f->n ? f->max - f->n : f->max / 2;
        int k = __ftl_dns_answers(b, (int)r, qn, i ? 28 : 1, f->out + f->n, room, f->canon);
        for (int j = 0; j < k; j++) f->fams[f->n++] = i ? 10 : 2;
        done |= 1 << i;
        if (done == 3 && err != -2) err = -5;
      } else if (err == -3) {
        err = -4;
      }
    }
    close(fd);
  }
  free(b);
  return err;
}
static int __ftl_dns_rank(int family, const unsigned char* to) {
  struct sockaddr_in6 a, me;
  socklen_t n = sizeof me;
  memset(&a, 0, sizeof a), memset(&me, 0, sizeof me);
  a.sin6_family = (sa_family_t)family, a.sin6_port = htons(53);
  memcpy(family == 2 ? (void*)&((struct sockaddr_in*)&a)->sin_addr : (void*)&a.sin6_addr, to, family == 2 ? 4 : 16);
  int fd = __ftl_dns_open(&a, 2), ok = fd >= 0 && !getsockname(fd, (struct sockaddr*)&me, &n), native = 1;
  if (fd >= 0) close(fd);
  for (int i = 0; i < 2; i++) {
    const unsigned char* p = i ? to : (const unsigned char*)&me.sin6_addr;
    native &= p[0] >> 5 == 1 && !(p[0] == 0x20 && (p[1] == 2 || (p[1] == 1 && !p[2] && !p[3])));
  }
  return (!ok ? 0 : family == 2 ? 2 : native ? 3 : 1) * 2 + (family == 2);
}
static int __ftl_dns_order(struct __ftl_dns_found* f, int config) {
  int rank[48], best = 0, n = 0;
  for (int i = 0; i < f->n; i++) {
    unsigned char a[16];
    int r = __ftl_dns_rank(f->fams[i], f->out[i]), fam = f->fams[i], j = i;
    memcpy(a, f->out[i], 16);
    for (; j && rank[j - 1] < r; j--)
      rank[j] = rank[j - 1], f->fams[j] = f->fams[j - 1], memcpy(f->out[j], f->out[j - 1], 16);
    rank[j] = r, f->fams[j] = fam, memcpy(f->out[j], a, 16);
    if (r > best) best = r;
  }
  while (n < f->n && (rank[n] > 1 || best < 2 || !config)) n++;
  return n;
}
int __ftl_dns(const char* name, int family, int config, unsigned char (*out)[16], int* fams, int max, char* canon,
              long until) {
  struct __ftl_dns c;
  struct __ftl_dns_found f = {0, out, fams, max, canon};
  char full[256];
  unsigned long len = strlen(name);
  int dots = 0, soft = 0, whole = len && name[len - 1] == '.';
  if (!(len -= (unsigned long)whole) || len > 253) return -2;
  for (const char* p = name; *p; p++) dots += *p == '.';
  __ftl_dns_read(&c);
  const char* s = c.search;
  for (int asked = 0, first = whole || dots >= c.dots; !asked || (*s && !whole);) {
    int plain = !asked && (first || !*s);
    if (plain) {
      memcpy(full, name, len), full[len] = 0, asked = 1;
    } else {
      unsigned long k = strlen(s);
      int fits = len + 1 + k <= 253;
      if (fits) snprintf(full, sizeof full, "%.*s.%s", (int)len, name, s);
      s += k + 1;
      if (!fits) continue;
    }
    int e = __ftl_dns_ask(&c, full, family, &f, until);
    if (f.n) return family ? f.n : __ftl_dns_order(&f, config);
    if (e == -3 || e == -10) return e;
    if (e == -4) soft = -3;
    else if (e == -5 && !soft) soft = -5;
  }
  return soft ? soft : -2;
}
