// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

//@section ftl/tls.h
namespace ftl::tls {
struct config {
  vector<string> protocols;
  string host;
  shared_ptr<const root_store> roots;
  vector<identity> identities;
  long now = 0;
  bool __trust_anyone = false;
};
struct __secret {
  unsigned char v[48] = {};
  size_t n = 0;
  __secret() = default;
  template <size_t N> __secret(const array<unsigned char, N>& a) : n(N) { __builtin_memcpy(v, a.data(), N); }
  __secret(const __secret&) = default;
  __secret& operator=(const __secret&) = default;
  ~__secret() { crypto::wipe(v, sizeof v); }
  bytes view() const { return {v, n}; }
};
template <class F> __secret __by_hash(size_t n, F f) {
  if (n == 32) return f(crypto::sha256_state());
  return f(crypto::sha384_state());
}
inline __secret __extract(size_t n, bytes salt, bytes secret) {
  return __by_hash(n, [&]<class H>(H) { return __secret(crypto::hkdf_extract<H>(salt, secret)); });
}
inline void __expand(const __secret& s, string_view label, bytes context, span<unsigned char> out) {
  buffer info{(unsigned char)(out.size() >> 8), (unsigned char)out.size(), (unsigned char)(label.size() + 6)};
  __append(info, "tls13 "), __append(info, label);
  info.push_back((unsigned char)context.size()), __append(info, context);
  if (s.n == 32) (void)crypto::hkdf_expand<crypto::sha256_state>(out, s.view(), info);
  else (void)crypto::hkdf_expand<crypto::sha384_state>(out, s.view(), info);
}
inline __secret __derive(const __secret& s, string_view label, bytes context) {
  __secret r;
  r.n = s.n;
  __expand(s, label, context, {r.v, r.n});
  return r;
}
class __transcript {
 public:
  size_t n = 0;
  void add(bytes b) {
    if (!n) __append(__early, b);
    else if (n == 32) __a.update(b);
    else __b.update(b);
  }
  void start(int suite) {
    n = suite == 0x1302 ? 48 : 32;
    add(__early);
    buffer().swap(__early);
  }
  __secret now() const {
    if (n == 32) return crypto::sha256_state(__a).finish();
    return crypto::sha384_state(__b).finish();
  }
  void retry() {
    __secret h = now();
    __a = {}, __b = {};
    unsigned char head[4] = {254, 0, 0, (unsigned char)n};
    add({head, 4}), add(h.view());
  }

 private:
  buffer __early;
  crypto::sha256_state __a;
  crypto::sha384_state __b;
};
struct __traffic {
  variant<monostate, crypto::aes128_gcm, crypto::aes256_gcm, crypto::chacha20_poly1305> cipher;
  __secret secret;
  unsigned char iv[12];
  unsigned long sequence = 0;
  explicit operator bool() const { return cipher.index() != 0; }
  void set(int suite, const __secret& s) {
    unsigned char k[32];
    size_t n = suite == 0x1301 ? 16 : 32;
    secret = s, sequence = 0;
    __expand(s, "key", {}, {k, n}), __expand(s, "iv", {}, iv);
    if (suite == 0x1301) cipher.emplace<1>(bytes(k, 16));
    else if (suite == 0x1302) cipher.emplace<2>(bytes(k, 32));
    else cipher.emplace<3>(bytes(k, 32));
    crypto::wipe(k, sizeof k);
  }
  array<unsigned char, 12> nonce() {
    array<unsigned char, 12> r;
    __builtin_memcpy(r.data(), iv, 12);
    for (int i = 0; i < 8; ++i) r[11 - i] ^= (unsigned char)(sequence >> (8 * i));
    ++sequence;
    return r;
  }
  template <class F> auto with(F f) {
    if (auto* c = get_if<1>(&cipher)) return f(*c);
    if (auto* c = get_if<2>(&cipher)) return f(*c);
    return f(*get_if<3>(&cipher));
  }
};
struct __reader {
  const unsigned char *p, *end;
  bool ok = true;
  __reader(bytes b) : p(b.data()), end(p + b.size()) {}
  size_t left() const { return (size_t)(end - p); }
  bytes take(size_t n) {
    if (left() < n) {
      ok = false, p = end;
      return {};
    }
    p += n;
    return {p - n, n};
  }
  unsigned number(int size) {
    bytes b = take((size_t)size);
    unsigned v = 0;
    for (size_t i = 0; i < b.size(); ++i) v = v << 8 | b.data()[i];
    return v;
  }
  bytes list(int size) { return take(number(size)); }
  bool done() const { return ok && p == end; }
};
struct __writer {
  buffer b;
  __writer& number(unsigned v, int size) {
    while (size--) b.push_back((unsigned char)(v >> (8 * size)));
    return *this;
  }
  __writer& add(bytes x) {
    __append(b, x);
    return *this;
  }
  template <class F> __writer& list(int size, F f) {
    size_t at = b.size();
    b.resize(at + (size_t)size);
    f();
    size_t n = b.size() - at - (size_t)size;
    for (int i = 0; i < size; ++i) b[at + (size_t)i] = (unsigned char)(n >> (8 * (size - 1 - i)));
    return *this;
  }
};
class connection {
 public:
  static connection client(shared_ptr<const config> c) {
    connection r(move(c), false);
    r.__take = &connection::__from_server, r.__keys = make_unique<__key_shares>();
    r.__session = buffer(32);
    crypto::random_bytes(r.__session), crypto::random_bytes(r.__random);
    r.__client_hello();
    return r;
  }
  static connection server(shared_ptr<const config> c) {
    connection r(move(c), true);
    r.__take = &connection::__from_client;
    return r;
  }
  bool receive(bytes in) {
    if (!__error.empty() || __ended) return __error.empty();
    __append(__raw, in);
    size_t at = 0;
    while (__error.empty() && !__ended) {
      size_t n = __record(at);
      if (!n) break;
      at += n;
    }
    __raw.erase(__raw.begin(), __raw.begin() + (ptrdiff_t)at);
    return __error.empty();
  }
  bytes output() const { return {__out.data() + __out_at, __out.size() - __out_at}; }
  void sent(size_t n) {
    __out_at += n;
    if (__out_at == __out.size()) __out.clear(), __out_at = 0;
  }
  bytes input() const { return {__in.data() + __in_at, __in.size() - __in_at}; }
  void used(size_t n) {
    __in_at += n;
    if (__in_at == __in.size()) __in.clear(), __in_at = 0;
  }
  bool send(bytes data) {
    if (!__ready || __closed || !__error.empty()) return false;
    if (size_t n = __out.size() + data.size() + data.size() / 512 + 64; n > __out.capacity())
      __out.reserve(max(n, 2 * __out.capacity()));
    for (size_t i = 0; i < data.size(); i += 16384) {
      if (exchange(__owes, false) || __write.sequence >= 1ul << 23) __key_update(0);
      __seal(23, {data.data() + i, min<size_t>(16384, data.size() - i)});
    }
    return true;
  }
  void close() {
    if (!__closed && __error.empty()) __alert(1, 0);
    __closed = true;
  }
  bool ready() const { return __ready; }
  bool ended() const { return __ended; }
  const string& error() const { return __error; }
  size_t __trim() { return __shed(__raw) + __shed(__in) + __shed(__out) + __shed(__hand); }
  int alert() const { return __code; }
  const string& protocol() const { return __protocol; }
  const string& host() const { return __host; }
  int cipher() const { return __suite; }
  int group() const { return __group; }

 private:
  struct __key_shares {
    crypto::mlkem768_key kem;
    crypto::x25519_key x;
    optional<crypto::p256_key> p;
  };
  enum __state { __start, __encrypted, __certificate_or_request, __certificate, __verify, __finished, __done };
  static constexpr int __suites[3] = {0x1301, 0x1302, 0x1303}, __groups[3] = {0x11ec, 29, 23};
  shared_ptr<const config> __config;
  bool (connection::*__take)(int, bytes, bytes) = nullptr;
  bool __is_server, __ready = false, __closed = false, __ended = false, __retried = false, __sent_ccs = false;
  bool __asked = false, __owes = false;
  __state __at = __start;
  buffer __raw, __in, __out, __hand, __session, __cookie;
  size_t __in_at = 0, __out_at = 0, __early = 0;
  int __suite = 0, __group = 0, __code = 0, __quiet = 0;
  string __error, __protocol, __host;
  array<unsigned char, 32> __random;
  unique_ptr<__key_shares> __keys;
  __transcript __hash;
  __traffic __read, __write;
  __secret __handshake, __client, __server;
  certificate __leaf;
  connection(shared_ptr<const config> c, bool server) : __config(move(c)), __is_server(server) {}
  bool __fail(int alert, string why) {
    if (__error.empty()) __error = move(why), __code = alert, __alert(2, alert);
    return false;
  }
  void __alert(int level, int code) {
    unsigned char b[2] = {(unsigned char)level, (unsigned char)code};
    if (__write) __seal(21, {b, 2});
    else __plain(21, {b, 2});
  }
  void __plain(int type, bytes b) {
    for (size_t i = 0; i < b.size(); i += 16384) {
      size_t n = min<size_t>(16384, b.size() - i);
      const unsigned char head[5] = {(unsigned char)type, 3, 3, (unsigned char)(n >> 8), (unsigned char)n};
      __append(__out, {head, 5}), __append(__out, {b.data() + i, n});
    }
  }
  void __seal(int type, bytes b) {
    size_t at = __out.size(), n = b.size() + 17;
    __out.resize(at + 5 + n);
    unsigned char* p = __out.data() + at;
    p[0] = 23, p[1] = 3, p[2] = 3, p[3] = (unsigned char)(n >> 8), p[4] = (unsigned char)n;
    if (b.size()) __builtin_memcpy(p + 5, b.data(), b.size());
    p[5 + b.size()] = (unsigned char)type;
    auto nonce = __write.nonce();
    __write.with([&](auto& c) { c.seal({p + 5, n}, nonce, {p, 5}, {p + 5, n - 16}); });
  }
  void __ccs() {
    if (!exchange(__sent_ccs, true)) __plain(20, "\x01");
  }
  size_t __record(size_t at) {
    size_t have = __raw.size() - at;
    unsigned char* p = __raw.data() + at;
    if (have < 5) return 0;
    int type = p[0];
    size_t n = (size_t)p[3] << 8 | p[4];
    if (p[1] != 3 || type < 20 || type > 23) return __fail(type == 22 || type == 21 ? 70 : 10, "not a TLS record"), 0;
    if (n > 16384 + (type == 23 ? 256 : 0)) return __fail(22, "a record is too long"), 0;
    if (have < 5 + n) return 0;
    bytes body(p + 5, n);
    if (type == 20) {
      if (__ready || n != 1 || p[5] != 1 || (__at == __start && !__retried && __is_server) || ++__quiet > 32
          || !__hand.empty())
        return __fail(10, "an unexpected change of cipher"), 0;
      return 5 + n;
    }
    if (type == 23 && !__read && __early) {
      if (__early < n) return __fail(10, "too much early data"), 0;
      __early -= n;
      return 5 + n;
    }
    if (__read) {
      if (type == 21 && n == 2 && __is_server && !__ready && !__read.sequence) {
        __code = p[6], __error = format("the other side ended the connection with alert {}", __code);
        return 5 + n;
      }
      if (type != 23) return __fail(10, "a record is not encrypted"), 0;
      if (n < 17 && !__early) return __fail(n < 16 ? 20 : 10, "a record is too short"), 0;
      auto nonce = __read.nonce();
      if (n < 17 || !__read.with([&](auto& c) { return c.open({p + 5, n - 16}, nonce, {p, 5}, body); })) {
        if (__early >= n) {
          __early -= n, --__read.sequence;
          return 5 + n;
        }
        return __fail(__early ? 10 : 20, __early ? "too much early data" : "a record is damaged or forged"), 0;
      }
      __early = 0;
      n -= 16;
      if (n > 16385) return __fail(22, "a record is too long"), 0;
      while (n && !p[4 + n]) --n;
      if (!n) return __fail(10, "a record without a type"), 0;
      type = p[4 + n--];
      body = {p + 5, n};
    } else if (type == 23) {
      return __fail(10, "data before the keys"), 0;
    }
    size_t whole = 5 + ((size_t)p[3] << 8 | p[4]);
    if (type != 22 && !__hand.empty()) return __fail(10, "a message was interrupted"), 0;
    if (type == 23) {
      if (!__ready) return __fail(10, "data before the handshake was over"), 0;
      if (!n && ++__quiet > 32) return __fail(10, "too many empty records"), 0;
      if (n) __quiet = 0;
      __append(__in, body);
    } else if (type == 21) {
      if (n != 2) return __fail(50, "a malformed alert"), 0;
      int level = body.data()[0], code = body.data()[1];
      if (level != 1 && level != 2) return __fail(47, "a malformed alert"), 0;
      if (code == 0) __ended = true;
      else if (code == 90 && level == 1 && ++__quiet <= 4) return whole;
      else if (level == 1) return __fail(50, format("an unexpected warning, alert {}", code)), 0;
      else __error = format("the other side ended the connection with alert {}", code), __code = code;
    } else if (type == 22) {
      if (!n) return __fail(10, "an empty record"), 0;
      __append(__hand, body);
      while (__hand.size() >= 4 && __error.empty()) {
        size_t m = (size_t)__hand[1] << 16 | (size_t)__hand[2] << 8 | __hand[3];
        if (m > 1 << 17) return __fail(47, "a message is too long"), 0;
        if (__hand.size() < 4 + m) break;
        buffer message(__hand.begin(), __hand.begin() + (ptrdiff_t)(4 + m));
        __hand.erase(__hand.begin(), __hand.begin() + (ptrdiff_t)(4 + m));
        if (!__message(message[0], {message.data() + 4, m}, message)) return 0;
      }
    } else {
      return __fail(10, "an unexpected record"), 0;
    }
    return whole;
  }
  bool __edge() { return __hand.empty() || __fail(10, "data across a change of keys"); }
  void __write_message(int type, const buffer& body) {
    __writer w;
    w.number((unsigned)type, 1).number((unsigned)body.size(), 3).add(body);
    __hash.add(w.b);
    if (!__write) return __plain(22, w.b);
    for (size_t i = 0; i < w.b.size(); i += 16384) __seal(22, {w.b.data() + i, min<size_t>(16384, w.b.size() - i)});
  }
  bool __message(int type, bytes body, bytes whole) {
    return __ready ? __later(type, body) : (this->*__take)(type, body, whole);
  }
  bool __from_client(int type, bytes body, bytes whole) {
    if (__at == __start && type == 1) return __read_client_hello(body, whole);
    if (__at != __finished || type != 20) return __fail(10, format("unexpected message {}", type));
    return __check_finished(__client, body) && __edge() && __finish(whole);
  }
  bool __from_server(int type, bytes body, bytes whole) {
    if (__at == __start && type == 2) return __read_server_hello(body, whole);
    bool ok = __at == __encrypted && type == 8                                            ? __read_encrypted(body)
              : __at == __certificate_or_request && type == 13                            ? __read_request(body)
              : (__at == __certificate_or_request || __at == __certificate) && type == 11 ? __read_certificate(body)
              : __at == __verify && type == 15                                            ? __read_verify(body)
              : __at == __finished && type == 20 ? __check_finished(__server, body) && __edge()
                                                 : __fail(10, format("unexpected message {}", type));
    if (!ok) return false;
    if (type == 20) return __finish(whole);
    __hash.add(whole);
    return true;
  }
  bool __later(int type, bytes body) {
    if (type == 24) {
      if (body.size() != 1 || body.data()[0] > 1) return __fail(body.size() == 1 ? 47 : 50, "a malformed key update");
      if (!__edge()) return false;
      if (++__quiet > 32) return __fail(10, "too many key updates");
      __read.set(__suite, __derive(__read.secret, "traffic upd", {}));
      __owes |= body.data()[0];
      return true;
    }
    if (type == 4 && !__is_server) {
      __reader r(body);
      r.number(4), r.number(4), r.list(1);
      bytes ticket = r.list(2);
      vector<pair<unsigned, bytes>> ext;
      if (!__extensions(r, ext, "a malformed ticket", 47)) return false;
      if (!ticket.size()) return __fail(50, "a malformed ticket");
      return ++__quiet <= 32 || __fail(10, "too many tickets");
    }
    return __fail(10, format("unexpected message {}", type));
  }
  void __key_update(int ask) {
    unsigned char m[5] = {24, 0, 0, 1, (unsigned char)ask};
    __seal(22, {m, 5});
    __write.set(__suite, __derive(__write.secret, "traffic upd", {}));
  }
  bool __extensions(__reader& r, vector<pair<unsigned, bytes>>& out, const char* why, int twice = 50) {
    __reader e(r.list(2));
    while (r.ok && e.ok && e.left()) {
      unsigned id = e.number(2);
      bytes b = e.list(2);
      for (auto& [seen, x] : out)
        if (seen == id && e.ok) return __fail(twice, why);
      if (out.size() == 100) return __fail(50, why);
      out.emplace_back(id, b);
    }
    return (e.ok && r.done()) || __fail(50, why);
  }
  void __set_handshake(bytes shared) {
    size_t n = __hash.n;
    unsigned char zero[48] = {};
    __secret none = __by_hash(n, []<class H>(H h) { return __secret(h.finish()); });
    __secret early = __extract(n, {}, {zero, n}), hello = __hash.now();
    __handshake = __extract(n, __derive(early, "derived", none.view()).view(), shared);
    __client = __derive(__handshake, "c hs traffic", hello.view());
    __server = __derive(__handshake, "s hs traffic", hello.view());
    __handshake = __extract(n, __derive(__handshake, "derived", none.view()).view(), {zero, n});
  }
  buffer __finished_for(const __secret& base) {
    __secret key = __derive(base, "finished", {}), now = __hash.now();
    __secret tag =
        __by_hash(now.n, [&]<class H>(H) { return __secret(crypto::hmac<H>(key.view()).update(now.view()).finish()); });
    return buffer(tag.v, tag.v + tag.n);
  }
  bool __check_finished(const __secret& base, bytes body) {
    return crypto::equal(__finished_for(base), body) || __fail(51, "the handshake was tampered with");
  }
  bool __finish(bytes whole) {
    if (!__is_server) {
      __hash.add(whole);
      __secret at = __hash.now();
      if (__asked) __write_message(11, __writer().number(0, 1).number(0, 3).b);
      __write_message(20, __finished_for(__client));
      __client = __derive(__handshake, "c ap traffic", at.view()),
      __server = __derive(__handshake, "s ap traffic", at.view());
      __write.set(__suite, __client), __read.set(__suite, __server);
    } else {
      __read.set(__suite, __client = __derive(__handshake, "c ap traffic", __server.view()));
    }
    __handshake = __client = __server = {};
    __keys.reset();
    __ready = true, __at = __done, __quiet = 0;
    return true;
  }
  static bytes __signed_text(buffer& b, const __secret& now) {
    b.assign(64, ' ');
    __append(b, "TLS 1.3, server CertificateVerify"), b.push_back(0), __append(b, now.view());
    return b;
  }
  void __client_hello() {
    __writer w;
    auto ext = [&](unsigned id, auto f) { w.number(id, 2).list(2, f); };
    const config& c = *__config;
    unsigned char ip[16];
    w.number(0x0303, 2).add(__random).list(1, [&] { w.add(__session); });
    bool aes = __ftl_aes_is_fast();
    w.list(2, [&] { w.number(aes ? 0x13011302u : 0x13031301u, 4).number(aes ? 0x1303u : 0x1302u, 2); });
    w.number(0x0100, 2);
    w.list(2, [&] {
      if (!c.host.empty() && inet_pton(AF_INET, c.host.c_str(), ip) != 1
          && inet_pton(AF_INET6, c.host.c_str(), ip) != 1)
        ext(0, [&] {
          string_view h = c.host;
          if (h.ends_with('.')) h.remove_suffix(1);
          w.list(2, [&] { w.number(0, 1).list(2, [&] { w.add(h); }); });
        });
      ext(10, [&] { w.list(2, [&] { for (int g : __groups) w.number((unsigned)g, 2); }); });
      ext(13, [&] {
        w.list(2, [&] {
          for (int s : {0x0403, 0x0503, 0x0804, 0x0805, 0x0806, 0x0401, 0x0501, 0x0601}) w.number((unsigned)s, 2);
        });
      });
      if (!c.protocols.empty())
        ext(16, [&] { w.list(2, [&] { for (auto& p : c.protocols) w.list(1, [&] { w.add(p); }); }); });
      ext(43, [&] { w.number(2, 1).number(0x0304, 2); });
      if (!__cookie.empty()) ext(44, [&] { w.list(2, [&] { w.add(__cookie); }); });
      ext(51, [&] {
        w.list(2, [&] {
          if (!__group || __group == 0x11ec)
            w.number(0x11ec, 2).list(2, [&] { w.add(__keys->kem.public_key()).add(__keys->x.public_key()); });
          if (!__group || __group == 29) w.number(29, 2).list(2, [&] { w.add(__keys->x.public_key()); });
          if (__group == 23) w.number(23, 2).list(2, [&] { w.add(__keys->p->public_key()); });
        });
      });
    });
    __write_message(1, w.b);
  }
  bool __read_server_hello(bytes body, bytes whole) {
    __reader r(body);
    unsigned version = r.number(2);
    bytes random = r.take(32), session = r.list(1);
    int suite = (int)r.number(2);
    unsigned compression = r.number(1);
    vector<pair<unsigned, bytes>> ext;
    if (!r.done() && !__extensions(r, ext, "a malformed hello", 47)) return false;
    bool retry = __same(random, crypto::sha256("HelloRetryRequest"));
    bytes share, cookie;
    bool has_share = false;
    int selected = -1;
    for (auto& [id, b] : ext)
      if (id == 43 && b.size() == 2) selected = b.data()[0] << 8 | b.data()[1];
    if (version != 0x0303 || selected < 0) return __fail(70, "the server does not speak TLS 1.3");
    if (selected != 0x0304) return __fail(47, "the server chose a version that was not offered");
    for (auto& [id, b] : ext) {
      if (id == 43) continue;
      if (id == 51) share = b, has_share = true;
      else if (id == 44 && retry) {
        __reader c(b);
        cookie = c.list(2);
        if (!c.done() || !cookie.size()) return __fail(50, "a malformed cookie");
      } else return __fail(110, "the server sent an extension that was not asked for");
    }
    if (!__same(session, __session) || compression || find(begin(__suites), end(__suites), suite) == end(__suites)
        || (__retried && suite != __suite))
      return __fail(47, "the server's hello does not fit the client's");
    if (!__edge()) return false;
    __suite = suite;
    __reader s(share);
    int group = (int)s.number(2);
    if (retry) {
      if (__retried) return __fail(10, "the server asked twice to start again");
      __hash.start(suite);
      __hash.retry(), __hash.add(whole);
      if (has_share) {
        if (!s.done()) return __fail(50, "a malformed hello");
        if (group != 23) return __fail(47, "the server asked for a key that it has, or that was not offered");
        __group = group, __keys->p.emplace();
      } else if (!cookie.size()) {
        return __fail(47, "the server asked to start again for no reason");
      }
      __retried = true;
      __cookie.assign(cookie.data(), cookie.data() + cookie.size());
      __ccs(), __client_hello();
      return true;
    }
    if (!has_share) return __fail(109, "the server sent no key");
    bytes key = s.list(2);
    if (!s.done()) return __fail(50, "a malformed hello");
    if (__group ? group != __group : group != 0x11ec && group != 29)
      return __fail(47, "the server chose a key that was not sent");
    __group = group;
    buffer shared;
    if (group == 0x11ec && key.size() == 1088 + 32) {
      auto a = __keys->kem.decapsulate({key.data(), 1088});
      auto b = __keys->x.agree({key.data() + 1088, 32});
      if (a && b) __append(shared, *a), __append(shared, *b);
    } else if (group == 29) {
      if (auto b = __keys->x.agree(key)) __append(shared, *b);
    } else if (group == 23) {
      if (auto b = __keys->p->agree(key)) __append(shared, *b);
    }
    if (shared.empty()) return __fail(47, "the server's key is not valid");
    if (!__retried) __hash.start(suite);
    __hash.add(whole);
    __set_handshake(shared);
    crypto::wipe(shared);
    __read.set(suite, __server);
    __ccs(), __write.set(suite, __client);
    __at = __encrypted;
    return true;
  }
  bool __read_encrypted(bytes body) {
    __reader r(body);
    vector<pair<unsigned, bytes>> ext;
    if (!__extensions(r, ext, "malformed extensions")) return false;
    for (auto& [id, b] : ext) {
      if (id == 16 && !__config->protocols.empty()) {
        __reader l(b), n(l.list(2));
        bytes name = n.list(1);
        if (!l.done() || !n.done() || !name.size()) return __fail(50, "a malformed protocol");
        __protocol.assign((const char*)name.data(), name.size());
        if (find(__config->protocols.begin(), __config->protocols.end(), __protocol) == __config->protocols.end())
          return __fail(47, "the server chose a protocol that was not offered");
      } else if (id == 0) {
        if (__config->host.empty()) return __fail(110, "the server sent an extension that was not asked for");
        if (b.size()) return __fail(50, "malformed extensions");
      } else if (id != 10) {
        return __fail(id == 43 || id == 51 || id == 13 || id == 44 ? 47 : 110,
                      "the server sent an extension that was not asked for");
      }
    }
    __at = __certificate_or_request;
    return true;
  }
  bool __read_request(bytes body) {
    __reader r(body);
    vector<pair<unsigned, bytes>> ext;
    if (r.list(1).size()) return __fail(50, "a malformed certificate request");
    if (!__extensions(r, ext, "a malformed certificate request")) return false;
    bool algorithms = false;
    for (auto& [id, b] : ext) {
      if (id != 13 && id != 47) continue;
      __reader l(b);
      bytes a = l.list(2);
      if (!l.done() || !a.size() || (id == 13 && a.size() % 2)) return __fail(50, "a malformed certificate request");
      algorithms |= id == 13;
    }
    if (!algorithms) return __fail(109, "a certificate request without algorithms");
    __asked = true, __at = __certificate;
    return true;
  }
  bool __read_certificate(bytes body) {
    __reader r(body);
    if (r.list(1).size()) return __fail(47, "a malformed certificate");
    __reader l(r.list(3));
    if (!r.done()) return __fail(50, "a malformed certificate");
    if (!l.left()) return __fail(50, "the server sent no certificate");
    vector<certificate> chain;
    while (l.ok && l.left()) {
      bytes der = l.list(3);
      bytes ext = l.list(2);
      if (!l.ok || !der.size()) return __fail(50, "a malformed certificate");
      if (ext.size()) return __fail(110, "a certificate has an extension that was not asked for");
      auto c = certificate::parse(der);
      if (!c && chain.empty()) return __fail(42, "the certificate cannot be read");
      if (c && chain.size() < 16) chain.push_back(move(*c));
    }
    if (!l.ok) return __fail(50, "a malformed certificate");
    auto roots = __config->roots ? __config->roots : root_store::system();
    string why = verify_chain(chain, *roots, __config->host, __config->now ? __config->now : time(nullptr));
    if (!why.empty() && !__config->__trust_anyone)
      return __fail(why.contains("expired") ? 45 : why.contains("trusted") ? 48 : 42, why);
    __leaf = move(chain[0]);
    __at = __verify;
    return true;
  }
  bool __read_verify(bytes body) {
    __reader r(body);
    unsigned alg = r.number(2);
    bytes sig = r.list(2);
    if (!r.done()) return __fail(50, "a malformed signature");
    buffer b;
    bytes text = __signed_text(b, __hash.now());
    const certificate& c = __leaf;
    unsigned long e = 0;
    for (size_t i = 0; i < c.exponent.size() && i < 9; ++i) e = e << 8 | c.exponent.data()[i];
    if (c.usage >= 0 && !(c.usage & 1)) return __fail(47, "the certificate's key may not sign");
    bool ok = false, known = false;
    auto pss = [&]<class H>(H h) {
      known = c.type == certificate::rsa;
      ok = known && c.exponent.size() <= 8 && crypto::rsa_verify_pss<H>(c.key, e, h.update(text).finish(), sig);
    };
    if (alg == 0x0403 && c.type == certificate::p256) {
      auto s = crypto::ecdsa_from_der<32>(sig);
      known = true, ok = s && crypto::p256_verify(c.key, crypto::sha256(text), *s);
    } else if (alg == 0x0503 && c.type == certificate::p384) {
      auto s = crypto::ecdsa_from_der<48>(sig);
      known = true, ok = s && crypto::p384_verify(c.key, crypto::sha384(text), *s);
    } else if (alg == 0x0804) pss(crypto::sha256_state());
    else if (alg == 0x0805) pss(crypto::sha384_state());
    else if (alg == 0x0806) pss(crypto::sha512_state());
    if (!known) return __fail(47, "the server signed in a way that was not offered");
    if (!ok) return __fail(51, "the server's signature is wrong");
    __at = __finished;
    return true;
  }
  bool __read_client_hello(bytes body, bytes whole) {
    __reader r(body);
    unsigned version = r.number(2);
    r.take(32);
    bytes session = r.list(1);
    bytes suites = r.list(2), compression = r.list(1);
    vector<pair<unsigned, bytes>> ext;
    if (!r.ok || session.size() > 32 || suites.size() % 2 || !suites.size() || !compression.size())
      return __fail(50, "a malformed hello");
    if (r.left() && !__extensions(r, ext, "a malformed hello")) return false;
    bytes groups, shares, algorithms, protocols;
    bool modern = false, has_groups = false, has_shares = false, has_algorithms = false, early = false;
    for (size_t i = 0; i < ext.size(); ++i) {
      auto [id, b] = ext[i];
      __reader e(b);
      if (id == 43) {
        __reader v(e.list(1));
        if (!e.done() || !v.left()) return __fail(50, "a malformed hello");
        while (v.left()) modern |= v.number(2) == 0x0304;
        if (!v.ok) return __fail(50, "a malformed hello");
        continue;
      }
      if (id == 41 && i + 1 != ext.size()) return __fail(47, "the keys for resuming are not last");
      if (id == 42) early = true;
      if (id != 10 && id != 13 && id != 16 && id != 51 && id != 0 && id != 47) continue;
      bytes l = e.list(2);
      if (!e.done() || (id != 51 && !l.size()) || ((id == 10 || id == 13) && l.size() % 2))
        return __fail(50, "a malformed hello");
      if (id == 10) groups = l, has_groups = true;
      if (id == 51) shares = l, has_shares = true;
      if (id == 13) algorithms = l, has_algorithms = true;
      if (id == 16) protocols = l;
      if (id == 0) {
        __reader n(l);
        unsigned kind = n.number(1);
        bytes name = n.list(2);
        if (!n.done() || kind || !name.size() || name.size() > 255) return __fail(50, "a malformed host name");
        for (size_t j = 0; j < name.size(); ++j)
          if (!name.data()[j]) return __fail(50, "a malformed host name");
        __host.assign((const char*)name.data(), name.size());
      }
    }
    if (!modern || version < 0x0303) return __fail(70, "the client does not speak TLS 1.3");
    if (compression.size() != 1 || compression.data()[0]) return __fail(47, "the client asked for compression");
    if (!has_groups || !has_shares || !has_algorithms) return __fail(109, "the client's hello lacks an extension");
    auto has = [](bytes list, int v) {
      for (size_t i = 0; i + 1 < list.size(); i += 2)
        if ((list.data()[i] << 8 | list.data()[i + 1]) == v) return true;
      return false;
    };
    int suite = 0;
    for (size_t i = 0; i < suites.size() && !suite; i += 2)
      for (int s : __suites)
        if ((suites.data()[i] << 8 | suites.data()[i + 1]) == s) suite = s;
    if (!suite) return __fail(40, "no cipher in common");
    if (__retried && suite != __suite) return __fail(47, "the client changed its hello");
    __suite = suite;
    int group = 0, best = 0;
    bytes key;
    for (int g : __groups)
      if (!best && has(groups, g)) best = g;
    vector<int> seen;
    int rank = 3;
    for (__reader s(shares); s.left();) {
      int g = (int)s.number(2);
      bytes k = s.list(2);
      if (!s.ok || !k.size()) return __fail(50, "a malformed hello");
      if (!has(groups, g) || find(seen.begin(), seen.end(), g) != seen.end() || seen.size() == 50)
        return __fail(47, "the client's keys do not fit its groups");
      seen.push_back(g);
      for (int i = 0; i < rank; ++i)
        if (__groups[i] == g) group = g, key = k, rank = i;
    }
    if (!best) return __fail(40, "no key exchange in common");
    if (!has(algorithms, 0x0403)) return __fail(40, "the client does not take P-256 signatures");
    if (!__edge()) return false;
    __session.assign(session.data(), session.data() + session.size());
    auto hello = [&](bytes random, auto share) {
      __writer w;
      w.number(0x0303, 2).add(random).list(1, [&] { w.add(__session); }).number((unsigned)suite, 2).number(0, 1);
      w.list(2, [&] { w.number(43, 2).number(2, 2).number(0x0304, 2).number(51, 2).list(2, [&] { share(w); }); });
      __write_message(2, w.b);
    };
    __hash.add(whole);
    __early = early && !__retried ? 1 << 14 : 0;
    if (!group || (__retried && group != __group)) {
      if (__retried) return __fail(47, "the client did not send the key it was asked for");
      __hash.start(suite), __hash.retry();
      __retried = true, __group = best;
      hello(crypto::sha256("HelloRetryRequest"), [&](__writer& w) { w.number((unsigned)best, 2); });
      __ccs();
      return true;
    }
    __group = group;
    if (!__config->protocols.empty() && protocols.size()) {
      vector<string_view> offered;
      for (__reader p(protocols); p.left();) {
        bytes n = p.list(1);
        if (!p.ok || !n.size()) return __fail(50, "a malformed protocol");
        offered.emplace_back((const char*)n.data(), n.size());
      }
      for (const string& p : __config->protocols)
        if (__protocol.empty() && find(offered.begin(), offered.end(), p) != offered.end()) __protocol = p;
      if (__protocol.empty()) return __fail(120, "no protocol in common");
    }
    if (__config->identities.empty()) return __fail(80, "the server has no certificate");
    buffer shared, answer;
    if (group == 0x11ec && key.size() == 1184 + 32) {
      crypto::x25519_key x;
      auto a = crypto::mlkem768_encapsulate({key.data(), 1184});
      auto b = x.agree({key.data() + 1184, 32});
      if (a && b)
        __append(shared, a->secret), __append(shared, *b), __append(answer, a->ciphertext),
            __append(answer, x.public_key());
    } else if (group == 29) {
      crypto::x25519_key x;
      if (auto b = x.agree(key)) __append(shared, *b), __append(answer, x.public_key());
    } else if (group == 23) {
      crypto::p256_key x;
      if (auto b = x.agree(key)) __append(shared, *b), __append(answer, x.public_key());
    }
    if (shared.empty()) return __fail(47, "the client's key is not valid");
    if (!__retried) __hash.start(suite);
    hello(crypto::random_bytes<32>(),
          [&](__writer& w) { w.number((unsigned)group, 2).list(2, [&] { w.add(answer); }); });
    __ccs();
    __set_handshake(shared);
    crypto::wipe(shared);
    __write.set(suite, __server), __read.set(suite, __client);
    __writer e;
    e.list(2, [&] {
      if (!__protocol.empty())
        e.number(16, 2).list(2, [&] { e.list(2, [&] { e.list(1, [&] { e.add(__protocol); }); }); });
    });
    __write_message(8, e.b);
    const identity* me = &__config->identities[0];
    for (const identity& i : __config->identities)
      if (i.leaf.is_for(__host)) {
        me = &i;
        break;
      }
    __writer c;
    c.number(0, 1).list(3, [&] {
      for (const buffer& der : me->chain) c.list(3, [&] { c.add(der); }).number(0, 2);
    });
    __write_message(11, c.b);
    buffer text;
    auto digest = crypto::sha256(__signed_text(text, __hash.now()));
    __writer v;
    v.number(0x0403, 2).list(2, [&] { v.add(crypto::ecdsa_to_der(me->key->sign(digest))); });
    __write_message(15, v.b);
    __write_message(20, __finished_for(__server));
    __secret now = __hash.now();
    __write.set(suite, __derive(__handshake, "s ap traffic", now.view()));
    __server = now;
    __at = __finished;
    return true;
  }
};
}
