// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

//@section ftl/tls.h
namespace ftl::tls {
using crypto::bytes;
using buffer = vector<unsigned char>;
inline bool __same(bytes a, bytes b) {
  return a.size() == b.size() && (!a.size() || !__builtin_memcmp(a.data(), b.data(), a.size()));
}
inline void __append(buffer& to, bytes b) { to.insert(to.end(), b.data(), b.data() + b.size()); }
template <class T>
size_t __shed(T& b) {
  if (b.empty() && b.capacity() > 1 << 14) T().swap(b);
  return b.capacity();
}
inline bool __iequal(string_view a, string_view b) {
  if (a.size() != b.size()) return false;
  auto low = [](char c) { return c >= 'A' && c <= 'Z' ? (char)(c + 32) : c; };
  for (size_t i = 0; i < a.size(); ++i)
    if (low(a[i]) != low(b[i])) return false;
  return true;
}
struct __der {
  const unsigned char *p, *end;
  __der(bytes b) : p(b.data()), end(p + b.size()) {}
  bool empty() const { return p == end; }
  int tag() const { return p == end ? -1 : *p; }
  bool take(int tag, bytes& body, bytes* all = nullptr) {
    const unsigned char* start = p;
    if (end - p < 2 || p[0] != tag || (tag & 31) == 31) return false;
    size_t n = p[1];
    const unsigned char* q = p + 2;
    if (n >= 128) {
      size_t k = n - 128;
      if (!k || k > 4 || (size_t)(end - q) < k || !q[0]) return false;
      n = 0;
      while (k--) n = n << 8 | *q++;
      if (n < 128) return false;
    }
    if ((size_t)(end - q) < n) return false;
    body = {q, n}, p = q + n;
    if (all) *all = {start, (size_t)(p - start)};
    return true;
  }
  bool skip(int tag) {
    bytes b;
    return take(tag, b);
  }
};
inline buffer __tlv(int tag, bytes body) {
  buffer r{(unsigned char)tag};
  size_t n = body.size();
  if (n < 128) r.push_back((unsigned char)n);
  else if (n < 256) r.push_back(0x81), r.push_back((unsigned char)n);
  else r.push_back(0x82), r.push_back((unsigned char)(n >> 8)), r.push_back((unsigned char)n);
  __append(r, body);
  return r;
}
inline constexpr string_view __oid_ec = "\x2a\x86\x48\xce\x3d\x02\x01", __oid_p256 = "\x2a\x86\x48\xce\x3d\x03\x01\x07",
                             __oid_p384 = "\x2b\x81\x04\x00\x22"sv, __oid_rsa = "\x2a\x86\x48\x86\xf7\x0d\x01\x01\x01",
                             __oid_ecdsa = "\x2a\x86\x48\xce\x3d\x04\x03",
                             __oid_server = "\x2b\x06\x01\x05\x05\x07\x03\x01";
struct certificate {
  enum key_type { other, p256, p384, rsa };
  shared_ptr<const buffer> der;
  bytes tbs, issuer, subject, key, exponent, signature;
  key_type type = other;
  bool rsa_signed = false;
  int hash = 0;
  long not_before = 0, not_after = 0;
  bool ca = false, server = true, unknown_rule = false;
  int path = -1, usage = -1;
  vector<string> names;
  vector<bytes> addresses;
  vector<pair<int, bytes>> permitted, excluded;
  static optional<certificate> parse(bytes b) {
    certificate c;
    c.der = make_shared<const buffer>(b.data(), b.data() + b.size());
    if (!c.__read()) return nullopt;
    return c;
  }
  bool __read() {
    bytes all, t, alg, inner, x, spki, bits;
    __der top(*der);
    if (!top.take(0x30, all) || !top.empty()) return false;
    __der cert(all);
    if (!cert.take(0x30, t, &tbs) || !cert.take(0x30, alg) || !cert.take(3, bits) || !cert.empty()) return false;
    if (bits.size() < 1 || bits.data()[0]) return false;
    signature = {bits.data() + 1, bits.size() - 1};
    __der d(t);
    int version = 1;
    if (d.tag() == 0xa0) {
      if (!d.take(0xa0, x)) return false;
      __der v(x);
      if (!v.take(2, x) || x.size() != 1 || !v.empty()) return false;
      version = x.data()[0] + 1;
    }
    if (!d.skip(2) || !d.take(0x30, inner) || !__same(inner, alg)) return false;
    __algorithm(alg);
    if (!d.take(0x30, x, &issuer) || !d.take(0x30, x)) return false;
    __der when(x);
    if (!__time(when, not_before) || !__time(when, not_after) || !when.empty()) return false;
    if (!d.take(0x30, x, &subject) || !d.take(0x30, spki) || !__public_key(spki)) return false;
    if (d.tag() == 0x81 && !d.skip(0x81)) return false;
    if (d.tag() == 0x82 && !d.skip(0x82)) return false;
    if (d.tag() == 0xa3) {
      if (version != 3 || !d.take(0xa3, x)) return false;
      __der outer(x);
      if (!outer.take(0x30, x) || !outer.empty() || !__extensions(x)) return false;
    }
    return d.empty();
  }
  void __algorithm(bytes alg) {
    __der d(alg);
    bytes oid;
    if (!d.take(6, oid) || !oid.size()) return;
    int last = oid.data()[oid.size() - 1];
    if (__same({oid.data(), oid.size() - 1}, __oid_ecdsa) && last >= 2 && last <= 4 && d.empty())
      hash = last == 2 ? 256 : last == 3 ? 384 : 512;
    else if (__same({oid.data(), oid.size() - 1}, __oid_rsa.substr(0, 8)) && last >= 11 && last <= 13 && d.skip(5)
             && d.empty())
      hash = last == 11 ? 256 : last == 12 ? 384 : 512, rsa_signed = true;
  }
  bool __public_key(bytes spki) {
    bytes alg, oid, curve, bits, n;
    __der d(spki);
    if (!d.take(0x30, alg) || !d.take(3, bits) || !d.empty() || !bits.size() || bits.data()[0]) return false;
    __der a(alg);
    if (!a.take(6, oid)) return false;
    key = {bits.data() + 1, bits.size() - 1};
    if (__same(oid, __oid_ec)) {
      if (!a.take(6, curve)) return false;
      type = __same(curve, __oid_p256) ? p256 : __same(curve, __oid_p384) ? p384 : other;
    } else if (__same(oid, __oid_rsa)) {
      __der k(key);
      if (!k.take(0x30, n) || !k.empty()) return false;
      __der parts(n);
      if (!parts.take(2, key) || !parts.take(2, exponent) || !parts.empty()) return false;
      type = rsa;
    }
    return true;
  }
  static bool __time(__der& d, long& out) {
    bytes b;
    bool full = d.tag() == 0x18;
    if (!d.take(full ? 0x18 : 0x17, b) || b.size() != (full ? 15 : 13) || b.data()[b.size() - 1] != 'Z') return false;
    int v[7], n = 0;
    for (size_t i = 0; i + 1 < b.size(); i += 2) {
      int hi = b.data()[i] - '0', lo = b.data()[i + 1] - '0';
      if (hi < 0 || hi > 9 || lo < 0 || lo > 9) return false;
      v[n++] = 10 * hi + lo;
    }
    int year = full ? v[0] * 100 + v[1] : v[0] + (v[0] < 50 ? 2000 : 1900), *r = v + (full ? 2 : 1);
    auto date = chrono::year(year) / r[0] / r[1];
    if (!date.ok() || r[2] > 23 || r[3] > 59 || r[4] > 59) return false;
    out = chrono::sys_days(date).time_since_epoch().count() * 86400L + r[2] * 3600 + r[3] * 60 + r[4];
    return true;
  }
  bool __extensions(bytes list) {
    vector<bytes> seen;
    for (__der d(list); !d.empty();) {
      bytes ext, oid, x, value;
      if (!d.take(0x30, ext)) return false;
      __der e(ext);
      bool critical = false;
      if (!e.take(6, oid)) return false;
      if (e.tag() == 1) {
        if (!e.take(1, x) || x.size() != 1 || x.data()[0] != 0xff) return false;
        critical = true;
      }
      if (!e.take(4, value) || !e.empty()) return false;
      for (bytes s : seen)
        if (__same(s, oid)) return false;
      seen.push_back(oid);
      int id = oid.size() == 3 && oid.data()[0] == 0x55 && oid.data()[1] == 0x1d ? oid.data()[2] : -1;
      __der v(value);
      if (id == 19) {
        if (!v.take(0x30, x) || !v.empty()) return false;
        __der b(x);
        if (b.tag() == 1) {
          if (!b.take(1, x) || x.size() != 1 || x.data()[0] != 0xff) return false;
          ca = true;
        }
        if (b.tag() == 2) {
          if (!b.take(2, x) || !ca || x.size() != 1 || x.data()[0] > 127) return false;
          path = x.data()[0];
        }
        if (!b.empty()) return false;
      } else if (id == 15) {
        if (!v.take(3, x) || !v.empty() || x.size() < 2 || x.data()[0] > 7) return false;
        usage = 0;
        for (int i = 0; i < 8; ++i) usage |= (x.data()[1] >> (7 - i) & 1) << i;
      } else if (id == 37) {
        if (!v.take(0x30, x) || !v.empty()) return false;
        server = false;
        for (__der b(x); !b.empty();) {
          if (!b.take(6, x)) return false;
          if (__same(x, __oid_server) || __same(x, "\x55\x1d\x25\x00"sv)) server = true;
        }
      } else if (id == 17) {
        if (!v.take(0x30, x) || !v.empty()) return false;
        for (__der b(x); !b.empty();) {
          int tag = b.tag();
          if (!b.take(tag, x)) return false;
          if (tag == 0x82) {
            string name((const char*)x.data(), x.size());
            for (char& c : name) c = c >= 'A' && c <= 'Z' ? (char)(c + 32) : c;
            names.push_back(name);
          } else if (tag == 0x87) {
            addresses.push_back(x);
          }
        }
      } else if (id == 30) {
        if (!v.take(0x30, x) || !v.empty() || !x.size()) return false;
        for (__der b(x); !b.empty();) {
          int kind = b.tag();
          if ((kind != 0xa0 && kind != 0xa1) || !b.take(kind, x)) return false;
          for (__der l(x); !l.empty();) {
            if (!l.take(0x30, x)) return false;
            __der n(x);
            int tag = n.tag();
            if (!n.take(tag, x) || !n.empty()) return false;
            bool known =
                tag == 0x82 ? !x.size() || x.data()[0] != '.' : tag == 0x87 && (x.size() == 8 || x.size() == 32);
            if (known) (kind == 0xa0 ? permitted : excluded).emplace_back(tag, x);
            else unknown_rule = true;
          }
        }
      } else if (critical && id != 32) {
        unknown_rule = true;
      }
    }
    return true;
  }
  bool allows(const certificate& c) const {
    auto name_under = [](string_view name, bytes limit, bool excluding) {
      string_view l((const char*)limit.data(), limit.size());
      auto under = [](string_view a, string_view b) {
        if (b.empty() || a.size() < b.size()) return b.empty();
        size_t at = a.size() - b.size();
        return (!at || a[at - 1] == '.') && __iequal(a.substr(at), b);
      };
      if (!name.starts_with("*.")) return under(name, l);
      return under(name.substr(2), l) || (excluding && under(l, name.substr(2)));
    };
    auto address_under = [](bytes a, bytes limit) {
      if (limit.size() != 2 * a.size()) return false;
      for (size_t i = 0; i < a.size(); ++i)
        if ((a.data()[i] ^ limit.data()[i]) & limit.data()[a.size() + i]) return false;
      return true;
    };
    auto fine = [&](int tag, auto under) {
      bool limited = false, inside = false;
      for (auto& [t, l] : excluded)
        if (t == tag && under(l, true)) return false;
      for (auto& [t, l] : permitted)
        if (t == tag) limited = true, inside |= under(l, false);
      return !limited || inside;
    };
    for (string_view n : c.names)
      if (!fine(0x82, [&](bytes l, bool ex) { return name_under(n, l, ex); })) return false;
    for (bytes a : c.addresses)
      if (!fine(0x87, [&](bytes l, bool) { return address_under(a, l); })) return false;
    return true;
  }
  bool signed_by(const certificate& by) const {
    auto check = [&]<class H>(H h) {
      auto d = h.update(tbs).finish();
      if (rsa_signed) {
        if (by.type != rsa || by.exponent.size() > 8) return false;
        unsigned long e = 0;
        for (size_t i = 0; i < by.exponent.size(); ++i) e = e << 8 | by.exponent.data()[i];
        return crypto::rsa_verify_pkcs1<H>(by.key, e, d, signature);
      }
      if (by.type == p256) {
        auto s = crypto::ecdsa_from_der<32>(signature);
        return s && crypto::p256_verify(by.key, d, *s);
      }
      auto s = crypto::ecdsa_from_der<48>(signature);
      return by.type == p384 && s && crypto::p384_verify(by.key, d, *s);
    };
    return hash == 256 ? check(crypto::sha256_state()) : hash == 384 ? check(crypto::sha384_state())
         : hash == 512 && check(crypto::sha512_state());
  }
  bool is_for(string_view host) const {
    unsigned char ip[16];
    string h(host);
    if (h.ends_with('.')) h.pop_back();
    size_t n = inet_pton(AF_INET, h.c_str(), ip) == 1 ? 4 : inet_pton(AF_INET6, h.c_str(), ip) == 1 ? 16 : 0;
    if (n) {
      for (bytes a : addresses)
        if (__same(a, {ip, n})) return true;
      return false;
    }
    for (char& c : h) c = c >= 'A' && c <= 'Z' ? (char)(c + 32) : c;
    if (h.empty()) return false;
    for (string_view name : names) {
      if (name == h) return true;
      size_t dot = h.find('.');
      if (name.starts_with("*.") && dot != string::npos && dot && string_view(h).substr(dot) == name.substr(1)
          && name.find('.', 2) != string_view::npos)
        return true;
    }
    return false;
  }
};
inline vector<pair<string, buffer>> read_pem(string_view text) {
  vector<pair<string, buffer>> out;
  for (size_t at = 0; (at = text.find("-----BEGIN ", at)) != string_view::npos;) {
    at += 11;
    size_t stop = text.find("-----", at);
    if (stop == string_view::npos) break;
    string label(text.substr(at, stop - at));
    size_t end = text.find("-----END " + label + "-----", stop);
    if (end == string_view::npos) break;
    buffer b;
    unsigned v = 0, bits = 0;
    bool good = true;
    for (char c : text.substr(stop + 5, end - stop - 5)) {
      int d = c >= 'A' && c <= 'Z' ? c - 'A' : c >= 'a' && c <= 'z' ? c - 'a' + 26 : c >= '0' && c <= '9' ? c - '0' + 52
            : c == '+' ? 62 : c == '/' ? 63 : c == '=' || c == '\n' || c == '\r' || c == ' ' || c == '\t' ? -1 : -2;
      if (d == -2) good = false;
      if (d < 0) continue;
      v = v << 6 | (unsigned)d, bits += 6;
      if (bits >= 8) bits -= 8, b.push_back((unsigned char)(v >> bits));
    }
    if (good) out.emplace_back(move(label), move(b));
    at = end;
  }
  return out;
}
struct root_store {
  vector<certificate> certificates;
  int add_pem(string_view text) {
    int n = 0;
    for (auto& [label, der] : read_pem(text))
      if (label == "CERTIFICATE")
        if (auto c = certificate::parse(der)) certificates.push_back(move(*c)), ++n;
    return n;
  }
  int add_file(const string& name) {
    ifstream f(name, ios::binary);
    string text((istreambuf_iterator<char>(f)), {});
    return add_pem(text);
  }
  static shared_ptr<const root_store> system() {
    static const shared_ptr<const root_store> all = [] {
      auto r = make_shared<root_store>();
      const char* given = getenv("SSL_CERT_FILE");
      if (given) {
        r->add_file(given);
        return r;
      }
      for (const char* name :
           {"/etc/ssl/certs/ca-certificates.crt", "/etc/pki/tls/certs/ca-bundle.crt", "/etc/ssl/cert.pem",
            "/etc/ssl/ca-bundle.pem", "/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem"})
        if (r->add_file(name)) break;
      return r;
    }();
    return all;
  }
};
inline string verify_chain(span<const certificate> chain, const root_store& roots, string_view host, long now) {
  if (chain.empty()) return "no certificate";
  const certificate& leaf = chain[0];
  if (!leaf.is_for(host)) return "the certificate is not for " + string(host);
  if (!leaf.server) return "the certificate is not for servers";
  if (leaf.unknown_rule) return "the certificate has a rule that is not understood";
  if (now < leaf.not_before) return "the certificate is not valid yet";
  if (now > leaf.not_after) return "the certificate has expired";
  string why = roots.certificates.empty()
                   ? "no list of trusted authorities was found: set SSL_CERT_FILE, or give the roots"
                   : "the certificate's issuer is not trusted";
  int budget = 64;
  size_t work = 16 << 20;
  vector<const certificate*> path{&leaf};
  auto usable = [&](const certificate& ca) {
    size_t below = 0, rules = 0;
    for (auto* list : {&ca.permitted, &ca.excluded})
      for (auto& [tag, rule] : *list) rules += 64 + rule.size();
    for (const certificate* c : path) {
      if (c != &leaf && __same(c->subject, c->issuer)) continue;
      below += c != &leaf;
      size_t cost = rules * (c->names.size() + c->addresses.size());
      if (cost > work || !ca.allows(*c)) return false;
      work -= cost;
    }
    return ca.ca && !(ca.usage >= 0 && !(ca.usage >> 5 & 1)) && ca.server && !ca.unknown_rule
           && (ca.path < 0 || (size_t)ca.path >= below) && now >= ca.not_before && now <= ca.not_after;
  };
  auto search = [&](auto& self) -> bool {
    const certificate& at = *path.back();
    for (const certificate& root : roots.certificates) {
      if (path.size() == 1 && __same(*root.der, *at.der)) return true;
      if (!__same(root.subject, at.issuer)) continue;
      if (!usable(root)) {
        why = "the certificate's authority may not sign it, or not any more";
        continue;
      }
      if (budget-- > 0 && at.signed_by(root)) return true;
    }
    if (path.size() >= 8) return false;
    for (const certificate& next : chain.subspan(1)) {
      if (!__same(next.subject, at.issuer) || find(path.begin(), path.end(), &next) != path.end()) continue;
      if (!usable(next)) {
        why = "an intermediate certificate may not sign it, or not any more";
        continue;
      }
      if (budget-- <= 0 || !at.signed_by(next)) continue;
      path.push_back(&next);
      if (self(self)) return true;
      path.pop_back();
    }
    return false;
  };
  return search(search) ? "" : why;
}
struct identity {
  vector<buffer> chain;
  optional<crypto::p256_key> key;
  certificate leaf;
  static optional<identity> from_pem(string_view certificates, string_view private_key) {
    identity r;
    for (auto& [label, der] : read_pem(certificates))
      if (label == "CERTIFICATE") r.chain.push_back(move(der));
    for (auto& [label, der] : read_pem(private_key)) {
      bytes seq, x, k, ec = der;
      __der d(der);
      if (label == "PRIVATE KEY") {
        if (!d.take(0x30, seq)) continue;
        __der p(seq);
        if (!p.skip(2) || !p.take(0x30, x) || !p.take(4, ec)) continue;
        __der a(x);
        bytes kind, curve;
        if (!a.take(6, kind) || !a.take(6, curve) || !__same(kind, __oid_ec) || !__same(curve, __oid_p256)) continue;
      } else if (label != "EC PRIVATE KEY") {
        continue;
      }
      __der e(ec);
      if (!e.take(0x30, seq)) continue;
      __der q(seq);
      unsigned char p[65];
      if (q.skip(2) && q.take(4, k) && k.size() == 32 && __ftl_p256_public(p, k.data())) r.key.emplace(k);
      crypto::wipe(der);
    }
    if (r.chain.empty() || !r.key) return nullopt;
    auto leaf = certificate::parse(r.chain[0]);
    if (!leaf || leaf->type != certificate::p256 || !__same(leaf->key, r.key->public_key())) return nullopt;
    r.leaf = move(*leaf);
    return r;
  }
  static identity self_signed(const vector<string>& hosts, int days = 90) {
    identity r;
    r.key.emplace();
    auto join = [](initializer_list<buffer> parts) {
      buffer b;
      for (const buffer& p : parts) __append(b, p);
      return b;
    };
    buffer alg = __tlv(0x30, __tlv(6, string(__oid_ecdsa) + '\x02'));
    buffer name = __tlv(0x30, __tlv(0x31, __tlv(0x30, join({__tlv(6, "\x55\x04\x03"), __tlv(0x0c, hosts.at(0))}))));
    auto when = [](long t) {
      auto day = chrono::floor<chrono::days>(chrono::sys_seconds(chrono::seconds(t)));
      return __tlv(0x18, format("{:%Y%m%d}{:%H%M%S}Z", day, chrono::sys_seconds(chrono::seconds(t))));
    };
    long now = time(nullptr);
    buffer names;
    for (const string& h : hosts) {
      unsigned char ip[16];
      size_t n = inet_pton(AF_INET, h.c_str(), ip) == 1 ? 4 : inet_pton(AF_INET6, h.c_str(), ip) == 1 ? 16 : 0;
      __append(names, n ? __tlv(0x87, {ip, n}) : __tlv(0x82, h));
    }
    auto serial = crypto::random_bytes<16>();
    serial[0] = (unsigned char)((serial[0] & 0x7f) | 0x40);
    buffer bits{0};
    __append(bits, r.key->public_key());
    buffer spki = __tlv(0x30, join({__tlv(0x30, join({__tlv(6, __oid_ec), __tlv(6, __oid_p256)})), __tlv(3, bits)}));
    buffer exts = __tlv(0xa3, __tlv(0x30, __tlv(0x30, join({__tlv(6, "\x55\x1d\x11"), __tlv(4, __tlv(0x30, names))}))));
    buffer tbs =
        __tlv(0x30, join({__tlv(0xa0, __tlv(2, "\x02")), __tlv(2, serial), alg, name,
                          __tlv(0x30, join({when(now - 3600), when(now + days * 86400L)})), name, spki, exts}));
    buffer sig{0};
    __append(sig, crypto::ecdsa_to_der(r.key->sign(crypto::sha256(tbs))));
    r.chain.push_back(__tlv(0x30, join({tbs, alg, __tlv(3, sig)})));
    r.leaf = *certificate::parse(r.chain[0]);
    return r;
  }
  string certificate_pem() const {
    string s;
    for (const buffer& der : chain) {
      s += "-----BEGIN CERTIFICATE-----\n";
      for (size_t i = 0; i < der.size(); i += 3) {
        unsigned v = 0;
        for (size_t j = 0; j < 3; ++j) v = v << 8 | (i + j < der.size() ? der[i + j] : 0);
        for (size_t j = 0; j < 4; ++j)
          s += i + j > der.size()
                   ? '='
                   : "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"[v >> (18 - 6 * j) & 63];
        if (i % 48 == 45 || i + 3 >= der.size()) s += '\n';
      }
      s += "-----END CERTIFICATE-----\n";
    }
    return s;
  }
};
}
