// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

//@section ftl/web.h
namespace ftl::json {
class value;
template <class T> string __include_ftl_json_h(const T& x);
}
namespace ftl::web {
using crypto::bytes;
using tls::__iequal;
inline string_view __trim(string_view s) {
  while (s.size() && (s.front() == ' ' || s.front() == '\t')) s.remove_prefix(1);
  while (s.size() && (s.back() == ' ' || s.back() == '\t')) s.remove_suffix(1);
  return s;
}
inline bool __token(string_view s) {
  for (unsigned char c : s)
    if (c <= ' ' || c >= 127 || string_view("\"(),/:;<=>?@[\\]{}").contains((char)c)) return false;
  return !s.empty();
}
inline bool __clean(string_view s) {
  for (unsigned char c : s)
    if ((c < ' ' && c != '\t') || c == 127) return false;
  return true;
}
inline bool __field(string_view line) {
  size_t colon = line.find(':');
  return colon != string_view::npos && __token(line.substr(0, colon)) && __clean(line);
}
class headers {
 public:
  headers() = default;
  headers(initializer_list<pair<string, string>> l) : __v(l) {}
  void add(string name, string value) { __v.emplace_back(move(name), move(value)); }
  void set(string_view name, string value) {
    remove(name);
    add(string(name), move(value));
  }
  void remove(string_view name) {
    erase_if(__v, [&](auto& f) { return __iequal(f.first, name); });
  }
  bool has(string_view name) const { return count(name) > 0; }
  size_t count(string_view name) const {
    size_t n = 0;
    for (auto& [k, v] : __v) n += __iequal(k, name);
    return n;
  }
  string_view get(string_view name) const {
    for (auto& [k, v] : __v)
      if (__iequal(k, name)) return v;
    return {};
  }
  bool lists(string_view name, string_view word) const {
    for (auto& [k, v] : __v) {
      if (!__iequal(k, name)) continue;
      for (string_view rest = v; !rest.empty();) {
        size_t comma = min(rest.find(','), rest.size());
        if (__iequal(__trim(rest.substr(0, comma)), word)) return true;
        rest.remove_prefix(min(comma + 1, rest.size()));
      }
    }
    return false;
  }
  auto begin() const { return __v.begin(); }
  auto end() const { return __v.end(); }
  size_t size() const { return __v.size(); }

 private:
  vector<pair<string, string>> __v;
};
inline optional<string> url_decode(string_view s, bool plus_is_space = false) {
  string r;
  for (size_t i = 0; i < s.size(); ++i) {
    if (s[i] == '+' && plus_is_space) {
      r += ' ';
    } else if (s[i] == '%') {
      unsigned v = 0;
      if (i + 2 >= s.size() || from_chars(s.data() + i + 1, s.data() + i + 3, v, 16).ptr != s.data() + i + 3 || !v)
        return nullopt;
      r += (char)v, i += 2;
    } else {
      r += s[i];
    }
  }
  return r;
}
inline string url_encode(string_view s) {
  string r;
  for (unsigned char c : s)
    if ((c >= '0' && c <= '9') || ((c | 32) >= 'a' && (c | 32) <= 'z') || string_view("-._~").contains((char)c))
      r += (char)c;
    else r += format("%{:02X}", c);
  return r;
}
inline string html_encode(string_view s) {
  string r;
  for (char c : s)
    if (size_t i = string_view("&<>\"'").find(c); i == string_view::npos) r += c;
    else r += (const char*[]){"&amp;", "&lt;", "&gt;", "&quot;", "&#39;"}[i];
  return r;
}
struct url {
  bool tls = false;
  string host, target = "/", login;
  int port = 0;
  static optional<url> parse(string_view s) {
    url u;
    for (unsigned char c : s)
      if (c <= ' ' || c == 127) return nullopt;
    if (s.size() >= 8 && __iequal(s.substr(0, 8), "https://")) u.tls = true, s.remove_prefix(8);
    else if (s.size() >= 7 && __iequal(s.substr(0, 7), "http://")) s.remove_prefix(7);
    else return nullopt;
    u.port = u.tls ? 443 : 80;
    s = s.substr(0, s.find('#'));
    size_t end = min(s.find_first_of("/?"), s.size());
    string_view host = s.substr(0, end), rest = s.substr(end);
    if (size_t at = host.rfind('@'); at != string_view::npos) {
      auto login = url_decode(host.substr(0, at));
      if (!login) return nullopt;
      u.login = *login, host.remove_prefix(at + 1);
    }
    size_t colon = host.rfind(':'), bracket = host.rfind(']');
    if (colon != string_view::npos && (bracket == string_view::npos || colon > bracket)) {
      string_view p = host.substr(colon + 1);
      if (p.size()) {
        auto [q, e] = from_chars(p.data(), p.data() + p.size(), u.port);
        if (e != errc() || q != p.data() + p.size() || u.port < 1 || u.port > 65535) return nullopt;
      }
      host = host.substr(0, colon);
    }
    if (host.starts_with('[') && host.ends_with(']')) host = host.substr(1, host.size() - 2);
    else if (host.contains(':')) return nullopt;
    if (host.empty() || host.find_first_of("%[]\\<>\"^`{|}") != string_view::npos) return nullopt;
    u.host = host;
    if (!rest.empty()) u.target = rest.starts_with('?') ? "/" + string(rest) : string(rest);
    return u;
  }
  string authority() const {
    string h = host.contains(':') ? "[" + host + "]" : host;
    return port == (tls ? 443 : 80) ? h : h + ":" + to_string(port);
  }
  optional<url> join(string_view to) const {
    to = to.substr(0, to.find('#'));
    if (to.find(':') < to.find_first_of("/?")) return parse(to);
    string from = tls ? "https:" : "http:", path = target.substr(0, target.find('?')), clean;
    if (to.starts_with("//")) return parse(from + string(to));
    string_view query = to.substr(min(to.find('?'), to.size()));
    if (to.empty()) query = string_view(target).substr(path.size());
    to.remove_suffix(min(to.size(), query.size()));
    if (to.starts_with('/')) path = to;
    else if (!to.empty()) path.resize(path.rfind('/') + 1), path += to;
    for (string_view rest = path; !rest.empty();) {
      string_view part = rest.substr(0, rest.find('/', 1));
      rest.remove_prefix(part.size());
      if (part == "/..") clean.resize(min(clean.rfind('/'), clean.size()));
      if (part != "/.." && part != "/.") clean += part;
      else if (rest.empty()) clean += '/';
    }
    return parse(from + "//" + authority() + clean + string(query));
  }
};
struct request {
  string method = "GET", target = "/", path = "/", body, peer;
  headers fields;
  map<string, string, less<>> parameters;
  string query(string_view name) const {
    size_t q = target.find('?');
    return q == string::npos ? string() : __find(string_view(target).substr(q + 1), name);
  }
  string form(string_view name) const {
    bool is_form = __iequal(fields.get("Content-Type").substr(0, 33), "application/x-www-form-urlencoded");
    return is_form ? __find(body, name) : string();
  }
  string cookie(string_view name) const {
    for (string_view rest = fields.get("Cookie"); !rest.empty();) {
      string_view part = __trim(rest.substr(0, rest.find(';')));
      rest.remove_prefix(min(rest.find(';'), rest.size() - 1) + 1);
      if (part.starts_with(name) && part.substr(name.size()).starts_with('='))
        return string(part.substr(name.size() + 1));
    }
    return {};
  }
  static string __find(string_view rest, string_view name) {
    while (!rest.empty()) {
      string_view part = rest.substr(0, rest.find('&'));
      rest.remove_prefix(min(part.size() + 1, rest.size()));
      size_t eq = min(part.find('='), part.size());
      if (url_decode(part.substr(0, eq), true) == name)
        return url_decode(part.substr(min(eq + 1, part.size())), true).value_or("");
    }
    return {};
  }
};
struct response {
  int status = 200;
  string body;
  headers fields;
  function<bool(string&)> stream;
  shared_ptr<const string> shared;
  bool ok() const { return status >= 200 && status < 300; }
  static response text(string s, int status = 200) {
    return {status, move(s), {{"Content-Type", "text/plain; charset=utf-8"}}, {}};
  }
  static response html(string s, int status = 200) {
    return {status, move(s), {{"Content-Type", "text/html; charset=utf-8"}}, {}};
  }
  template <class T = ftl::json::value> static response json(T&& x, int status = 200) {
    response r{status, "", {{"Content-Type", "application/json"}}, {}};
    if constexpr (is_convertible_v<T, string>) r.body = forward<T>(x);
    else r.body = ftl::json::__include_ftl_json_h(x);
    return r;
  }
  static response redirect(string to, int status = 302) { return {status, "", {{"Location", move(to)}}, {}}; }
  response compressed(const request& r, compress::effort e = compress::effort::fast) &&;
  response compressed(const request& r, compress::effort e = compress::effort::fast) const& {
    return response(*this).compressed(r, e);
  }
};
inline bool __reads(const request& r, string_view coding) {
  for (string_view rest = r.fields.get("Accept-Encoding"); !rest.empty();) {
    string_view one = rest.substr(0, rest.find(',')), name = __trim(one.substr(0, one.find(';')));
    rest.remove_prefix(min(one.size() + 1, rest.size()));
    if (!__iequal(name, coding)) continue;
    size_t q = one.find_last_of("qQ");
    return q == string_view::npos || one.substr(q + 1).find_first_of("123456789") != string_view::npos;
  }
  return false;
}
inline bool __packs(string_view type) {
  type = type.substr(0, type.find(';'));
  for (string_view s : {"text/", "json", "javascript", "xml", "wasm"})
    if (type.contains(s)) return true;
  return false;
}
inline void __coded(headers& f, string_view coding) {
  if (!f.lists("Vary", "Accept-Encoding")) f.add("Vary", "Accept-Encoding");
  if (coding.empty()) return;
  f.add("Content-Encoding", string(coding));
  if (string tag(f.get("ETag")); tag.starts_with('"')) f.remove("ETag"), f.add("ETag", "W/" + tag);
}
inline response response::compressed(const request& r, compress::effort e) && {
  string_view all = shared ? *shared : body;
  if (stream || all.size() < 1000 || status == 206 || fields.has("Content-Encoding")
      || !__packs(fields.get("Content-Type")))
    return move(*this);
  bool zstd = __reads(r, "zstd"), gzip = !zstd && __reads(r, "gzip");
  if (zstd || gzip) body = zstd ? compress::zstd(all, e) : compress::gzip(all, e), shared = nullptr;
  __coded(fields, zstd ? "zstd" : gzip ? "gzip" : "");
  return move(*this);
}
inline string_view __reason(int s) {
  static constexpr pair<int, string_view> all[] = {
      {100, "Continue"}, {101, "Switching Protocols"}, {200, "OK"}, {201, "Created"}, {202, "Accepted"},
      {204, "No Content"}, {206, "Partial Content"}, {301, "Moved Permanently"}, {302, "Found"}, {303, "See Other"},
      {304, "Not Modified"}, {307, "Temporary Redirect"}, {308, "Permanent Redirect"}, {400, "Bad Request"},
      {401, "Unauthorized"}, {403, "Forbidden"}, {404, "Not Found"}, {405, "Method Not Allowed"},
      {408, "Request Timeout"}, {409, "Conflict"}, {410, "Gone"}, {413, "Content Too Large"},
      {415, "Unsupported Media Type"}, {417, "Expectation Failed"}, {422, "Unprocessable Content"},
      {429, "Too Many Requests"}, {431, "Request Header Fields Too Large"}, {500, "Internal Server Error"},
      {501, "Not Implemented"}, {502, "Bad Gateway"}, {503, "Service Unavailable"},
      {505, "HTTP Version Not Supported"}};
  for (auto& [k, v] : all)
    if (k == s) return v;
  return "Status";
}
struct __message {
  enum { __head, __length, __chunk_size, __chunk, __chunk_end, __trailer, __until_close, __complete } at = __head;
  bool is_request, no_body = false;
  size_t max_body;
  string first, body;
  headers fields;
  bool old = false, keep = true, started = false;
  int status = 0, error = 0;
  size_t left = 0, total = 0, extra = 0, scanned = 0, weight = 0;
  string method, target;
  function<bool(string_view)> sink;
  __message(bool request, size_t most) : is_request(request), max_body(most) {}
  bool complete() const { return at == __complete; }
  bool fail(int s) {
    error = s;
    return false;
  }
  bool give(string_view s) {
    if (s.size() > max_body - total) return fail(413);
    total += s.size();
    if (sink) return sink(s) || fail(499);
    body += s;
    return true;
  }
  bool head(string_view h) {
    size_t eol = h.find("\r\n");
    string_view line = h.substr(0, eol);
    if (!__clean(line)) return fail(400);
    string_view version;
    if (is_request) {
      size_t a = line.find(' '), b = line.rfind(' ');
      if (a == string_view::npos || a == b) return fail(400);
      method = line.substr(0, a), target = line.substr(a + 1, b - a - 1), version = line.substr(b + 1);
      if (!__token(method) || target.empty() || target.find_first_of(" \t") != string::npos) return fail(400);
      if (target[0] != '/' && target != "*") {
        auto u = url::parse(target);
        if (!u) return fail(400);
        target = u->target;
      }
    } else {
      version = line.substr(0, min<size_t>(8, line.size()));
      if (line.size() < 12 || line[8] != ' ' || (line.size() > 12 && line[12] != ' ')) return fail(400);
      if (from_chars(line.data() + 9, line.data() + 12, status).ptr != line.data() + 12 || status < 100)
        return fail(400);
    }
    if (version != "HTTP/1.1" && version != "HTTP/1.0") return fail(version.starts_with("HTTP/") ? 505 : 400);
    old = version == "HTTP/1.0", weight = h.size();
    for (h.remove_prefix(eol + 2); !h.empty();) {
      eol = h.find("\r\n");
      line = h.substr(0, eol), h.remove_prefix(eol + 2);
      if (!__field(line)) return fail(400);
      size_t colon = line.find(':');
      fields.add(string(line.substr(0, colon)), string(__trim(line.substr(colon + 1))));
      weight += 2 * sizeof(pair<string, string>);
    }
    keep = old ? fields.lists("Connection", "keep-alive") : !fields.lists("Connection", "close");
    if (is_request && (fields.count("Host") > 1 || (!old && !fields.has("Host")))) return fail(400);
    size_t lengths = fields.count("Content-Length"), codings = fields.count("Transfer-Encoding");
    if (lengths > 1 || codings > 1 || (lengths && codings) || (codings && old)) return fail(400);
    at = __complete;
    if (!is_request && (no_body || status < 200 || status == 204 || status == 304)) return true;
    if (codings) {
      if (!__iequal(fields.get("Transfer-Encoding"), "chunked")) return fail(501);
      at = __chunk_size;
    } else if (lengths) {
      string_view v = fields.get("Content-Length");
      auto [p, e] = from_chars(v.data(), v.data() + v.size(), left);
      if (p != v.data() + v.size() || e == errc::invalid_argument) return fail(400);
      if (e != errc() || left > max_body) return fail(413);
      if (left) at = __length;
    } else if (!is_request) {
      at = __until_close, keep = false;
    }
    return true;
  }
  bool take(string& in) {
    size_t p = 0;
    bool good = step(in, p);
    in.erase(0, p);
    scanned = scanned > p ? scanned - p : 0;
    return good;
  }
  bool step(string& in, size_t& p) {
    if (!in.empty()) started = true;
    while (at != __complete) {
      string_view rest = string_view(in).substr(p);
      if (at == __head) {
        if (is_request && rest.starts_with("\r\n")) {
          p += 2;
          continue;
        }
        size_t end = rest.find("\r\n\r\n", scanned > 3 ? scanned - 3 : 0);
        if (end == string_view::npos) {
          scanned = rest.size();
          return rest.size() <= 65536 || fail(431);
        }
        if (end > 65536) return fail(431);
        scanned = 0, p += end + 4;
        if (!head(rest.substr(0, end + 2))) return false;
      } else if (at == __length || at == __chunk) {
        size_t n = min(left, rest.size());
        if (!n) return true;
        if (!give(rest.substr(0, n))) return false;
        p += n, left -= n;
        if (!left) at = at == __length ? __complete : __chunk_end;
      } else if (at == __until_close) {
        if (!give(rest)) return false;
        p = in.size();
        return true;
      } else {
        size_t eol = rest.find("\r\n");
        if (eol == string_view::npos) return rest.size() <= 4096 || fail(400);
        string_view line = rest.substr(0, eol);
        p += eol + 2;
        if (at == __chunk_end) {
          if (eol) return fail(400);
          at = __chunk_size;
        } else if (at == __trailer) {
          if (!eol) at = __complete;
          else if (!__field(line)) return fail(400);
          if ((extra += eol) > 16384) return fail(431);
        } else {
          auto [q, e] = from_chars(line.data(), line.data() + line.size(), left, 16);
          string_view tail = __trim({q, line.data() + line.size()});
          if (q == line.data() || (!tail.empty() && tail[0] != ';') || !__clean(tail)) return fail(400);
          if (e != errc() || left > max_body - total) return fail(413);
          at = left ? __chunk : __trailer;
        }
      }
    }
    return true;
  }
  bool closed() {
    if (at == __until_close) at = __complete;
    return complete();
  }
};
inline bool __write_fields(string& out, const headers& f) {
  for (auto& [k, v] : f) {
    if (!__token(k) || !__clean(v)) return false;
    out += k, out += ": ", out += v, out += "\r\n";
  }
  return true;
}
inline const string& __http_date() {
  thread_local long made = -1;
  thread_local string s;
  if (time_t now = time(nullptr); now != made) {
    tm t;
    gmtime_r(&now, &t), made = now;
    s = format("{:.3}, {:02} {:.3} {} {:02}:{:02}:{:02} GMT", &"SunMonTueWedThuFriSat"[3 * t.tm_wday], t.tm_mday,
               &"JanFebMarAprMayJunJulAugSepOctNovDec"[3 * t.tm_mon], t.tm_year + 1900, t.tm_hour, t.tm_min, t.tm_sec);
  }
  return s;
}
inline void __chunked(string& out, string_view piece) {
  if (!piece.empty()) out += format("{:x}\r\n", piece.size()), out += piece, out += "\r\n";
}
struct __socket {
  int fd = -1;
  __socket() = default;
  explicit __socket(int f) : fd(f) {}
  __socket(__socket&& o) : fd(exchange(o.fd, -1)) {}
  __socket& operator=(__socket&& o) {
    swap(fd, o.fd);
    return *this;
  }
  ~__socket() {
    if (fd >= 0) close(fd);
  }
};
using __addresses = vector<pair<sockaddr_storage, socklen_t>>;
inline void __add_address(__addresses& to, int family, const void* host, int port) {
  sockaddr_storage a{};
  a.ss_family = (sa_family_t)family, ((sockaddr_in*)&a)->sin_port = htons((unsigned short)port);
  if (family == AF_INET) memcpy(&((sockaddr_in*)&a)->sin_addr, host, 4);
  else memcpy(&((sockaddr_in6*)&a)->sin6_addr, host, 16);
  to.emplace_back(a, family == AF_INET ? sizeof(sockaddr_in) : sizeof(sockaddr_in6));
}
inline __addresses __numeric(const string& name, int port) {
  __addresses r;
  unsigned char host[16];
  for (int family : {AF_INET, AF_INET6})
    if (r.empty() && inet_pton(family, name.c_str(), host) == 1) __add_address(r, family, host, port);
  return r;
}
inline void __prepare(int fd) {
  int one = 1;
  fcntl(fd, F_SETFL, fcntl(fd, F_GETFL, 0) | O_NONBLOCK);
  fcntl(fd, F_SETFD, FD_CLOEXEC);
  setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &one, sizeof one);
#if defined(SO_NOSIGPIPE)
  setsockopt(fd, SOL_SOCKET, SO_NOSIGPIPE, &one, sizeof one);
#endif
}
inline ssize_t __send(int fd, const void* p, size_t n, bool more = false) {
  int flags = 0;
#if defined(MSG_NOSIGNAL)
  flags |= MSG_NOSIGNAL;
#endif
#if defined(MSG_MORE)
  if (more) flags |= MSG_MORE;
#endif
  return ::send(fd, p, n, flags);
}
inline long __clock() {
  return chrono::duration_cast<chrono::milliseconds>(chrono::steady_clock::now().time_since_epoch()).count();
}
inline bool __later() { return errno == EAGAIN || errno == EWOULDBLOCK || errno == EINTR; }
using handler = function<response(const request&)>;
class server {
 public:
  optional<tls::identity> identity;
  size_t max_body = 16 << 20, max_connections = 10000;
  size_t max_memory = 1 << 30;
  chrono::seconds idle_timeout{60}, request_timeout{30};
  void on(string method, string path, handler h) { __routes.push_back({move(method), move(path), move(h)}); }
  void get(string path, handler h) { on("GET", move(path), move(h)); }
  void post(string path, handler h) { on("POST", move(path), move(h)); }
  string listen(const string& address, int port) {
    auto at = __numeric(address == "localhost" ? "127.0.0.1" : address, port);
    if (at.empty()) return "not an address: " + address;
    auto& [a, n] = at[0];
    int one = 1;
    __listener = __socket(socket(a.ss_family, SOCK_STREAM, 0));
    if (__listener.fd < 0) return string("socket: ") + strerror(errno);
    setsockopt(__listener.fd, SOL_SOCKET, SO_REUSEADDR, &one, sizeof one);
    if (::bind(__listener.fd, (sockaddr*)&a, n) != 0 || ::listen(__listener.fd, 1024) != 0)
      return format("cannot listen on {} port {}: {}", address, port, strerror(errno));
    __prepare(__listener.fd);
    getsockname(__listener.fd, (sockaddr*)&a, &n);
    __port = ntohs(((sockaddr_in*)&a)->sin_port);
    if (identity) {
      auto c = make_shared<tls::config>();
      c->identities = {*identity}, c->protocols = {"http/1.1"};
      __tls = c;
    }
    return {};
  }
  int port() const { return __port; }
  void run(int threads = 0) {
    if (threads <= 0) threads = (int)max(1u, thread::hardware_concurrency());
    __most = max<size_t>(1, max_connections / (size_t)threads);
    vector<jthread> all;
    for (int i = 1; i < threads; ++i) all.emplace_back([this] { __loop(); });
    __loop();
  }
  void stop() { __stop = true; }

 private:
  struct __route {
    string method, path;
    handler call;
  };
  struct __client {
    __socket s;
    optional<tls::connection> tls;
    __message in;
    string raw, out, peer;
    shared_ptr<const string> next;
    size_t sent = 0;
    function<bool(string&)> stream;
    bool chunked = false, ending = false, shut = false, continued = false, closed = false;
    unsigned wanted = 0;
    long deadline = 0;
    size_t held = 0;
    atomic<size_t>& all;
    __client(int fd, size_t most, atomic<size_t>& total) : s(fd), in(true, most), all(total) {}
    ~__client() { all -= held; }
  };
  vector<__route> __routes;
  __socket __listener;
  shared_ptr<const tls::config> __tls;
  int __port = 0;
  size_t __most = 0;
  atomic<size_t> __held = 0;
  atomic<bool> __stop = false;
  static bool __fits(string_view route, string_view path, map<string, string, less<>>& found) {
    found.clear();
    for (;;) {
      if (route.starts_with("{") && route.ends_with("...}") && !route.contains('/')) {
        auto v = url_decode(path);
        if (v) found.emplace(route.substr(1, route.size() - 5), *v);
        return v.has_value();
      }
      size_t a = min(route.find('/'), route.size()), b = min(path.find('/'), path.size());
      string_view r = route.substr(0, a), p = path.substr(0, b);
      auto v = url_decode(p);
      if (!v) return false;
      if (r.starts_with('{') && r.ends_with('}')) {
        if (v->empty()) return false;
        found.emplace(r.substr(1, r.size() - 2), *v);
      } else if (*v != r) {
        return false;
      }
      if (a == route.size() || b == path.size()) return a == route.size() && b == path.size();
      route.remove_prefix(a + 1), path.remove_prefix(b + 1);
    }
  }
  response __answer(request& r) {
    bool path_known = false;
    for (const __route& t : __routes) {
      if (!__fits(t.path, r.path, r.parameters)) continue;
      path_known = true;
      if (t.method != "*" && t.method != r.method && !(r.method == "HEAD" && t.method == "GET")) continue;
      try {
        return t.call(r);
      } catch (const exception& e) {
        fprintf(stderr, "ftl::web: %s %s: %s\n", r.method.c_str(), r.path.c_str(), e.what());
      } catch (...) {
      }
      return response::text("Internal Server Error\n", 500);
    }
    return path_known ? response::text("Method Not Allowed\n", 405) : response::text("Not Found\n", 404);
  }
  static void __put(__client& c, string_view s) {
    if (c.tls) c.tls->send(s);
    else c.out += s;
  }
  static size_t __waiting(const __client& c) {
    return (c.tls ? c.tls->output().size() : c.out.size()) + (c.next ? c.next->size() : 0) - c.sent;
  }
  static size_t __trim(__client& c) {
    return tls::__shed(c.raw) + tls::__shed(c.out) + c.in.body.capacity() + c.in.weight + (c.tls ? c.tls->__trim() : 0)
           + (c.next && c.next.use_count() == 1 ? c.next->capacity() : 0);
  }
  static void __extend(__client& c, size_t n, chrono::seconds most) {
    c.deadline = min(__clock() + most.count() * 1000, c.deadline + (long)n * 4);
  }
  static bool __hears(const __client& c) { return !c.closed && c.raw.size() <= 1 << 17; }
  static void __end(__client& c) {
    if (c.tls && !c.ending) c.tls->close();
    c.ending = true;
  }
  static void __sent(__client& c) {
    bool last = c.next && !c.in.keep;
    c.next = nullptr, c.sent = 0;
    if (last) __end(c);
  }
  static void __respond(__client& c, response r, string_view method, bool keep, bool old) {
    string h = format("HTTP/1.1 {} {}\r\n", r.status, __reason(r.status));
    bool bodyless = r.status < 200 || r.status == 204 || r.status == 304;
    c.chunked = r.stream && !old;
    keep &= !(r.stream && old);
    r.fields.remove("Content-Length"), r.fields.remove("Transfer-Encoding"), r.fields.remove("Connection");
    if (!r.fields.has("Date")) r.fields.add("Date", __http_date());
    if (!__write_fields(h, r.fields))
      return __respond(c, response::text("Internal Server Error\n", 500), method, keep, old);
    string_view body = r.shared ? *r.shared : r.body;
    if (r.stream && c.chunked && !bodyless) h += "Transfer-Encoding: chunked\r\n";
    else if (!r.stream && !bodyless) h += format("Content-Length: {}\r\n", body.size());
    if (!keep) h += "Connection: close\r\n";
    else if (old) h += "Connection: keep-alive\r\n";
    h += "\r\n";
    if (method == "HEAD" || bodyless) r.stream = nullptr, body = {};
    if (r.stream) body = {};
    if (body.size() < 1 << 14) h += body, body = {};
    __put(c, h);
    if (!body.empty()) c.next = r.shared ? move(r.shared) : make_shared<const string>(move(r.body));
    c.stream = move(r.stream);
    if (!keep) c.in.keep = false;
    if (!keep && !c.stream && !c.next) __end(c);
  }
  void __serve(__client& c) {
    while (!c.ending && !c.stream && !c.next && __waiting(c) < 1 << 20) {
      if (!c.in.take(c.raw)) {
        __respond(c, response::text(string(__reason(c.in.error)) + "\n", c.in.error), "", false, false);
        return;
      }
      if (!c.in.complete()) {
        if (c.in.at != __message::__head && !c.continued && !c.in.old && c.in.fields.lists("Expect", "100-continue"))
          c.continued = true, __put(c, "HTTP/1.1 100 Continue\r\n\r\n");
        return;
      }
      request r;
      r.method = move(c.in.method), r.target = move(c.in.target), r.body = move(c.in.body),
      r.fields = move(c.in.fields);
      r.path = r.target.substr(0, r.target.find('?')), r.peer = c.peer;
      bool keep = c.in.keep && !__stop, old = c.in.old;
      c.in = __message(true, max_body), c.continued = false, c.in.keep = keep;
      __respond(c, __answer(r), r.method, keep, old);
      c.deadline = max(c.deadline, __clock());
    }
  }
  bool __advance(__client& c, bool readable) {
    char b[65536];
    bool& closed = c.closed;
    for (int i = 0; readable && __hears(c) && i < 4; ++i) {
      ssize_t n = recv(c.s.fd, b, sizeof b, 0);
      if (n < 0 && __later()) break;
      if (n < 0) return false;
      if (n == 0) {
        closed = true;
        break;
      }
      if (c.ending) continue;
      bool fresh = !c.in.started && c.raw.empty();
      if (c.tls) {
        c.tls->receive({b, (size_t)n});
        bytes in = c.tls->input();
        c.raw.append((const char*)in.data(), in.size()), c.tls->used(in.size());
        if (!c.tls->error().empty()) c.ending = true, c.stream = nullptr, c.next = nullptr, c.sent = 0;
        if (c.tls->ended()) closed = true;
      } else {
        c.raw.append(b, (size_t)n);
      }
      if (fresh && !c.raw.empty()) c.deadline = __clock() + request_timeout.count() * 1000;
      else if (c.in.at != __message::__head) __extend(c, (size_t)n, request_timeout);
      if ((size_t)n < sizeof b) break;
    }
    if (c.ending && closed && !__waiting(c)) return false;
    for (int turns = 0;;) {
      if (!c.tls || c.tls->ready()) __serve(c);
      while (c.stream && __waiting(c) < 1 << 16) {
        string piece, wrapped;
        bool more = false;
        try {
          more = c.stream(piece);
        } catch (...) {
          return false;
        }
        if (c.chunked) __chunked(wrapped, piece);
        else wrapped = move(piece);
        if (!more) {
          c.stream = nullptr;
          if (c.chunked) wrapped += "0\r\n\r\n";
        }
        __put(c, wrapped), c.deadline = max(c.deadline, __clock());
        if (!more && !c.in.keep) __end(c);
      }
      bool blocked = false;
      size_t wrote = 0;
      for (int pieces = 0; __waiting(c);) {
        if (c.tls && !c.tls->output().size()) {
          if (++pieces > 16) {
            blocked = true;
            break;
          }
          string_view piece = string_view(*c.next).substr(c.sent, 1 << 16);
          c.tls->send(piece);
          if ((c.sent += piece.size()) == c.next->size()) __sent(c);
        }
        const string& part = c.sent < c.out.size() || !c.next ? c.out : *c.next;
        size_t at = &part == &c.out ? c.sent : c.sent - c.out.size();
        bytes o = c.tls ? c.tls->output() : bytes(part.data() + at, part.size() - at);
        ssize_t n = __send(c.s.fd, o.data(), o.size(), c.next && (c.tls || &part == &c.out));
        if (n < 0 && !__later()) return false;
        if (n <= 0) {
          blocked = true;
          break;
        }
        wrote += (size_t)n;
        if (c.tls) c.tls->sent((size_t)n);
        else if (c.sent += (size_t)n; !__waiting(c)) c.out.clear(), __sent(c);
      }
      if (wrote) __extend(c, blocked ? wrote : 1ul << 40, c.in.started ? request_timeout : idle_timeout);
      size_t now = __trim(c);
      if ((__held += now - exchange(c.held, now)) > max_memory && now > 1 << 15) return false;
      if (blocked || (c.stream && ++turns == 16)) return true;
      if (!wrote && !c.stream) break;
    }
    if (closed) return false;
    if (c.ending && !c.shut) {
      c.shut = true, c.raw.clear(), c.deadline = __clock() + 2000;
      shutdown(c.s.fd, SHUT_WR);
    }
    return true;
  }
  bool __over(vector<unique_ptr<__client>>& all, long& last) {
    if (!__stop) return false;
    if (!last) last = __clock() + 5000;
    erase_if(all, [](auto& c) { return !__waiting(*c) && !c->stream && !c->in.started && c->raw.empty(); });
    return all.empty() || __clock() > last;
  }
  bool __accept(vector<unique_ptr<__client>>& all, auto add) {
    for (int i = 0; i < 64; ++i) {
      if (__stop || all.size() >= __most) return false;
      sockaddr_storage a{};
      socklen_t n = sizeof a;
      int fd = ::accept(__listener.fd, (sockaddr*)&a, &n);
      if (fd < 0) return errno != EMFILE && errno != ENFILE && errno != ENOBUFS && errno != ENOMEM;
      __prepare(fd);
      auto c = make_unique<__client>(fd, max_body, __held);
      char name[INET6_ADDRSTRLEN] = "";
      if (a.ss_family == AF_INET) inet_ntop(AF_INET, &((sockaddr_in*)&a)->sin_addr, name, sizeof name);
      else inet_ntop(AF_INET6, &((sockaddr_in6*)&a)->sin6_addr, name, sizeof name);
      c->peer = name;
      c->deadline = __clock() + request_timeout.count() * 1000;
      if (__tls) c->tls.emplace(tls::connection::server(__tls));
      add(*c);
      all.push_back(move(c));
    }
    return true;
  }
#if defined(__linux__)
  void __loop() {
    __socket ep(epoll_create1(EPOLL_CLOEXEC));
    vector<unique_ptr<__client>> all;
    epoll_event ev{}, got[256];
    ev.events = EPOLLIN | EPOLLEXCLUSIVE;
    bool listening = epoll_ctl(ep.fd, EPOLL_CTL_ADD, __listener.fd, &ev) == 0;
    auto ask = [&](__client& c, int how) {
      epoll_event e{};
      if (__waiting(c) || c.stream) e.events = EPOLLOUT;
      if (__hears(c)) e.events |= EPOLLIN | EPOLLRDHUP;
      e.data.ptr = &c;
      if (e.events != c.wanted) c.wanted = e.events, epoll_ctl(ep.fd, how, c.s.fd, &e);
    };
    for (long next = __clock() + 500, last = 0; !__over(all, last);) {
      int n = epoll_wait(ep.fd, got, 256, 250);
      for (int i = 0; i < n; ++i) {
        auto* c = (__client*)got[i].data.ptr;
        if (!c) {
          if (!__accept(all, [&](__client& x) { ask(x, EPOLL_CTL_ADD); }))
            epoll_ctl(ep.fd, EPOLL_CTL_DEL, __listener.fd, &ev), listening = false;
        } else if (__advance(*c, got[i].events & ~(unsigned)EPOLLOUT)) {
          ask(*c, EPOLL_CTL_MOD);
        } else {
          size_t at = 0;
          while (all[at].get() != c) ++at;
          swap(all[at], all.back()), all.pop_back();
        }
      }
      if (long now = __clock(); now >= next) {
        next = now + 500;
        erase_if(all, [&](auto& c) { return c->deadline < now; });
        if (!listening && all.size() < __most)
          listening = epoll_ctl(ep.fd, EPOLL_CTL_ADD, __listener.fd, &ev) == 0;
      }
    }
  }
#else
  void __loop() {
    vector<unique_ptr<__client>> all;
    vector<pollfd> fds;
    for (long full = 0, last = 0; !__over(all, last);) {
      long now = __clock();
      fds.assign(1, {__listener.fd, (short)(now < full ? 0 : POLLIN), 0});
      for (auto& c : all)
        fds.push_back({c->s.fd, (short)((__waiting(*c) || c->stream ? POLLOUT : 0) | (__hears(*c) ? POLLIN : 0)), 0});
      poll(fds.data(), (nfds_t)fds.size(), 250);
      now = __clock();
      size_t i = 1;
      erase_if(all, [&](auto& c) {
        short e = fds[i++].revents;
        return e ? !__advance(*c, e & ~POLLOUT) : c->deadline < now;
      });
      if (fds[0].revents && !__accept(all, [](__client&) {})) full = now + 500;
    }
  }
#endif
};
inline handler files(string directory) {
  return [directory](const request& r) {
    string_view name = r.parameters.empty() ? string_view() : string_view(r.parameters.rbegin()->second);
    string path = directory;
    for (string_view rest = name; !rest.empty();) {
      string_view part = rest.substr(0, rest.find('/'));
      rest.remove_prefix(min(part.size() + 1, rest.size()));
      if (part.empty() || part[0] == '.' || part.find_first_of("\\:") != string_view::npos)
        return response::text("Not Found\n", 404);
      path += '/', path += part;
    }
    struct stat s;
    if (stat(path.c_str(), &s) == 0 && S_ISDIR(s.st_mode)) {
      if (!r.path.ends_with('/'))
        return response::redirect(r.path.substr(r.path.find_first_not_of('/') - 1) + "/", 308);
      path += "/index.html";
    }
    if (stat(path.c_str(), &s) != 0 || !S_ISREG(s.st_mode)) return response::text("Not Found\n", 404);
    static constexpr pair<string_view, string_view> kinds[] = {
        {".html", "text/html; charset=utf-8"}, {".css", "text/css; charset=utf-8"},
        {".js", "text/javascript; charset=utf-8"}, {".mjs", "text/javascript; charset=utf-8"},
        {".json", "application/json"}, {".txt", "text/plain; charset=utf-8"}, {".md", "text/plain; charset=utf-8"},
        {".svg", "image/svg+xml"}, {".png", "image/png"}, {".jpg", "image/jpeg"}, {".jpeg", "image/jpeg"},
        {".gif", "image/gif"}, {".webp", "image/webp"}, {".ico", "image/x-icon"}, {".woff2", "font/woff2"},
        {".wasm", "application/wasm"}, {".pdf", "application/pdf"}, {".mp4", "video/mp4"}};
    response a;
    string type = "application/octet-stream", tag = format("\"{:x}-{:x}\"", (long)s.st_size, (long)s.st_mtime);
    for (auto& [end, kind] : kinds)
      if (path.ends_with(end)) type = kind;
    a.fields = {{"Content-Type", type}, {"ETag", tag}, {"X-Content-Type-Options", "nosniff"}};
    struct stat small;
    string_view coding;
    bool packs = __packs(type);
    for (auto& [end, name] : {pair<string_view, string_view>{".br", "br"}, {".zst", "zstd"}, {".gz", "gzip"}})
      if (string other = path + string(end); packs && coding.empty() && __reads(r, name)
                                             && stat(other.c_str(), &small) == 0 && S_ISREG(small.st_mode)
                                             && small.st_mtime >= s.st_mtime)
        path = other, coding = name, s.st_size = small.st_size;
    if (packs) __coded(a.fields, coding);
    auto f = make_shared<ifstream>(path, ios::binary);
    if (!*f) return response::text("Not Found\n", 404);
    if (r.fields.lists("If-None-Match", tag) || r.fields.lists("If-None-Match", "W/" + tag)) {
      a.status = 304;
    } else if (s.st_size <= 1 << 20) {
      a.body.resize_and_overwrite((size_t)s.st_size, [&](char* p, size_t n) {
        return f->read(p, (streamsize)n), (size_t)f->gcount();
      });
    } else {
      a.stream = [f](string& piece) {
        piece.resize(1 << 16);
        f->read(piece.data(), (streamsize)piece.size());
        piece.resize((size_t)f->gcount());
        return !piece.empty();
      };
    }
    return move(a).compressed(r);
  };
}
struct options {
  string method = "GET", body;
  headers fields;
  optional<chrono::milliseconds> timeout;
  optional<size_t> max_body;
  optional<int> redirects;
  shared_ptr<const tls::root_store> roots;
  optional<string> proxy;
  function<bool(string_view)> sink;
};
inline expected<__addresses, string> __resolve(const string& host, int port, long until) {
  __addresses out;
  addrinfo hint{}, *list = nullptr;
  hint.ai_socktype = SOCK_STREAM;
  int e = __ftl_addrinfo(host.c_str(), nullptr, &hint, &list, until);
  if (!e) {
    for (addrinfo* i = list; i; i = i->ai_next) {
      sockaddr_storage a{};
      memcpy(&a, i->ai_addr, i->ai_addrlen);
      out.emplace_back(a, i->ai_addrlen);
    }
    freeaddrinfo(list);
  }
  if (e == EAI_AGAIN) return unexpected("no name server answered for " + host);
  if (out.empty()) return unexpected("no such host: " + host);
  for (auto& [a, n] : out) ((sockaddr_in*)&a)->sin_port = htons((unsigned short)port);
  return out;
}
class client {
 public:
  options defaults;
  expected<response, string> fetch(string_view address) { return fetch(address, defaults); }
  expected<response, string> fetch(string_view address, options o) {
    auto u = url::parse(address);
    if (!u) return unexpected("not an http or https address: " + string(address));
    headers fields = defaults.fields;
    for (auto& [k, v] : o.fields) fields.remove(k);
    for (auto& [k, v] : o.fields) fields.add(k, v);
    o.fields = move(fields);
    auto fill = [](auto& x, const auto& given, auto otherwise) {
      if (!x) x = given ? *given : otherwise;
    };
    fill(o.timeout, defaults.timeout, chrono::milliseconds(30000)), fill(o.max_body, defaults.max_body, 256ul << 20);
    fill(o.redirects, defaults.redirects, 5), fill(o.proxy, defaults.proxy, string("auto"));
    if (!o.roots) o.roots = defaults.roots;
    if (!o.sink) o.sink = defaults.sink;
    struct restore {
      chrono::steady_clock::time_point until = __until;
      ~restore() { __until = until; }
    } outer;
    __until = chrono::steady_clock::now() + *o.timeout;
    for (int hops = 0;; ++hops) {
      auto r = __once(*u, o);
      if (!r) return r;
      string_view to = r->fields.get("Location");
      int s = r->status;
      if (to.empty() || (s != 301 && s != 302 && s != 303 && s != 307 && s != 308) || !*o.redirects) return r;
      if (hops >= *o.redirects) return unexpected("too many redirects");
      auto v = u->join(to);
      if (!v) return unexpected("a redirect to something that is no address");
      if (u->tls && !v->tls) return unexpected("a redirect from https to http");
      if (v->host != u->host || v->port != u->port || v->tls != u->tls)
        for (string_view name : {"Authorization", "Cookie", "Host"}) o.fields.remove(name);
      if (s == 303 || (s <= 302 && o.method == "POST")) {
        if (o.method != "HEAD") o.method = "GET";
        o.body.clear(), o.fields.remove("Content-Type");
      }
      u = v;
    }
  }

 private:
  struct __link {
    __socket s;
    optional<tls::connection> tls;
    string raw;
    shared_ptr<const tls::root_store> roots;
  };
  struct __pool {
    mutex lock;
    multimap<string, __link> links;
  };
  shared_ptr<__pool> __idle = make_shared<__pool>();
  optional<__link> __take(const string& key) {
    lock_guard g(__idle->lock);
    auto i = __idle->links.find(key);
    if (i == __idle->links.end()) return nullopt;
    __link l = move(i->second);
    __idle->links.erase(i);
    return l;
  }
  void __keep(const string& key, __link l) {
    lock_guard g(__idle->lock);
    if (__idle->links.size() >= 64) __idle->links.erase(__idle->links.begin());
    __idle->links.emplace(key, move(l));
  }
  static inline thread_local chrono::steady_clock::time_point __until;
  static int __left() {
    auto ms = chrono::duration_cast<chrono::milliseconds>(__until - chrono::steady_clock::now()).count();
    return (int)clamp<long>(ms, 0, 1 << 30);
  }
  static bool __wait(int fd, short what) {
    pollfd p{fd, what, 0};
    for (;;) {
      int n = poll(&p, 1, __left());
      if (n > 0) return true;
      if (n == 0 || errno != EINTR) return false;
    }
  }
  string __flush(__link& l, string_view plain) {
    for (size_t at = 0;;) {
      bytes o = l.tls ? l.tls->output() : bytes(plain.data() + at, plain.size() - at);
      if (!o.size()) return {};
      if (!__left()) return "timed out";
      ssize_t n = __send(l.s.fd, o.data(), o.size());
      if (n < 0 && !__later()) return string("sending failed: ") + strerror(errno);
      if (n < 0 && !__wait(l.s.fd, POLLOUT)) return "timed out";
      if (n > 0 && l.tls) l.tls->sent((size_t)n);
      else if (n > 0) at += (size_t)n;
    }
  }
  string __receive(__link& l, bool& end) {
    char b[65536];
    for (;;) {
      if (!__left()) return "timed out";
      ssize_t n = recv(l.s.fd, b, sizeof b, 0);
      if (n < 0 && __later()) {
        if (!__wait(l.s.fd, POLLIN)) return "timed out";
        continue;
      }
      if (n < 0) return string("receiving failed: ") + strerror(errno);
      if (!l.tls) {
        l.raw.append(b, (size_t)n), end = n == 0;
        return {};
      }
      if (n == 0) return "the connection was cut";
      l.tls->receive({b, (size_t)n});
      if (!l.tls->error().empty()) {
        string why = l.tls->error();
        __flush(l, {});
        return why;
      }
      bytes in = l.tls->input();
      l.raw.append((const char*)in.data(), in.size()), l.tls->used(in.size());
      end = l.tls->ended();
      if (string e = __flush(l, {}); !e.empty()) return e;
      return {};
    }
  }
  static string __proxy_for(const url& u, const options& o) {
    if (*o.proxy != "auto") return *o.proxy;
    auto env = [](const char* a, const char* b) {
      const char* v = getenv(a);
      if ((!v || !*v) && b) v = getenv(b);
      return string(v ? v : "");
    };
    string p = u.tls ? env("https_proxy", "HTTPS_PROXY") : env("http_proxy", nullptr),
           none = env("no_proxy", "NO_PROXY");
    for (string_view rest = none; !rest.empty();) {
      string_view n = __trim(rest.substr(0, rest.find(',')));
      rest.remove_prefix(min(rest.find(','), rest.size() - 1) + 1);
      if (n.starts_with("*.")) n.remove_prefix(2);
      if (n.starts_with('.')) n.remove_prefix(1);
      if (n == "*"
          || (!n.empty()
              && (u.host == n
                  || (u.host.size() > n.size() && u.host.ends_with(n) && u.host[u.host.size() - n.size() - 1] == '.'))))
        return {};
    }
    return p;
  }
  static optional<url> __proxy_url(const string& p) {
    auto r = url::parse(p.contains("://") ? p : "http://" + p);
    return r && !r->tls ? r : nullopt;
  }
  static string __basic(string_view login) {
    static constexpr char d[] = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    string s = "Basic ";
    for (size_t i = 0; i < login.size(); i += 3) {
      unsigned v = 0;
      for (size_t j = 0; j < 3; ++j) v = v << 8 | (i + j < login.size() ? (unsigned char)login[i + j] : 0u);
      for (size_t j = 0; j < 4; ++j) s += i + j > login.size() ? '=' : d[v >> (18 - 6 * j) & 63];
    }
    return s;
  }
  expected<__socket, string> __connect(const string& host, int port) {
    auto list = __resolve(host, port, __clock() + __left());
    if (!list) return unexpected(list.error());
    vector<__socket> tries;
    string why = "timed out";
    size_t next = 0;
    while (__left()) {
      if (next < list->size()) {
        auto& [a, n] = (*list)[next++];
        __socket s(socket(a.ss_family, SOCK_STREAM, 0));
        if (s.fd >= 0) {
          __prepare(s.fd);
          if (::connect(s.fd, (sockaddr*)&a, n) == 0) return s;
          if (errno == EINPROGRESS || errno == EWOULDBLOCK || errno == EAGAIN) tries.push_back(move(s));
          else why = strerror(errno);
        }
      }
      if (tries.empty()) {
        if (next >= list->size()) break;
        continue;
      }
      vector<pollfd> p;
      for (auto& t : tries) p.push_back({t.fd, POLLOUT, 0});
      poll(p.data(), p.size(), next < list->size() ? min(250, __left()) : __left());
      for (size_t i = p.size(); i-- > 0;) {
        if (!p[i].revents) continue;
        int e = 0;
        socklen_t n = sizeof e;
        getsockopt(p[i].fd, SOL_SOCKET, SO_ERROR, &e, &n);
        if (!e) return move(tries[i]);
        why = strerror(e);
        tries.erase(tries.begin() + (ptrdiff_t)i);
      }
    }
    return unexpected(format("cannot connect to {} port {}: {}", host, port, why));
  }
  expected<__link, string> __open(const url& u, const options& o) {
    string proxy = __proxy_for(u, o);
    __link l;
    auto peer = proxy.empty() ? optional(u) : __proxy_url(proxy);
    if (!peer) return unexpected("not a proxy's address: " + proxy);
    auto s = __connect(peer->host, peer->port);
    if (!s) return unexpected(s.error());
    l.s = move(*s), l.roots = o.roots;
    if (!proxy.empty() && u.tls) {
      string to = (u.host.contains(':') ? "[" + u.host + "]" : u.host) + ":" + to_string(u.port);
      string ask = "CONNECT " + to + " HTTP/1.1\r\nHost: " + to + "\r\n";
      if (!peer->login.empty()) ask += "Proxy-Authorization: " + __basic(peer->login) + "\r\n";
      if (string e = __flush(l, ask + "\r\n"); !e.empty()) return unexpected(e);
      __message m(false, 1 << 16);
      m.no_body = true;
      while (!m.complete()) {
        bool end = false;
        if (string e = __receive(l, end); !e.empty()) return unexpected(e);
        if (!m.take(l.raw) || (end && !m.complete())) return unexpected("the proxy did not answer");
      }
      if (m.status / 100 != 2) return unexpected(format("the proxy refused, with status {}", m.status));
      if (!l.raw.empty()) return unexpected("the proxy sent more than its answer");
    }
    if (u.tls) {
      auto c = make_shared<tls::config>();
      c->host = u.host, c->roots = o.roots, c->protocols = {"http/1.1"};
      l.tls.emplace(tls::connection::client(c));
      if (string e = __flush(l, {}); !e.empty()) return unexpected(e);
      while (!l.tls->ready()) {
        bool end = false;
        if (string e = __receive(l, end); !e.empty()) return unexpected(u.host + ": " + e);
        if (end && !l.tls->ready()) return unexpected(u.host + ": the server ended the handshake");
      }
    }
    return l;
  }
  expected<response, string> __once(const url& u, options& o) {
    string proxy = __proxy_for(u, o);
    bool direct = u.tls || proxy.empty();
    string h = o.method + " " + (direct ? u.target : "http://" + u.authority() + u.target) + " HTTP/1.1\r\n";
    if (!__token(o.method)) return unexpected("not a method: " + o.method);
    if (!o.fields.has("Host")) h += "Host: " + u.authority() + "\r\n";
    if (!o.fields.has("Accept")) h += "Accept: */*\r\n";
    bool unpacks = !o.fields.has("Accept-Encoding") && !o.fields.has("Range");
    if (unpacks) h += "Accept-Encoding: zstd, gzip\r\n";
    if (!o.fields.has("User-Agent")) h += "User-Agent: ftl-web\r\n";
    if (!u.login.empty() && !o.fields.has("Authorization")) h += "Authorization: " + __basic(u.login) + "\r\n";
    if (auto p = direct ? nullopt : __proxy_url(proxy); p && !p->login.empty())
      h += "Proxy-Authorization: " + __basic(p->login) + "\r\n";
    if (o.fields.has("Content-Length") || o.fields.has("Transfer-Encoding"))
      return unexpected("the body's length is not for you to say");
    if (!__write_fields(h, o.fields)) return unexpected("a header field has characters that it may not have");
    if (!o.body.empty() || o.method == "POST" || o.method == "PUT" || o.method == "PATCH")
      h += format("Content-Length: {}\r\n", o.body.size());
    h += "\r\n", h += o.body;
    string key = format("{} {}:{} {} {}", u.tls, u.host, u.port, proxy, (const void*)o.roots.get());
    for (bool again = true;; again = false) {
      auto idle = again ? __take(key) : nullopt;
      bool reused = idle.has_value();
      if (!reused) {
        auto n = __open(u, o);
        if (!n) return unexpected(n.error());
        idle = move(*n);
      }
      __link& l = *idle;
      if (l.tls) l.tls->send(h);
      string error = __flush(l, h);
      __message m(false, *o.max_body);
      m.no_body = o.method == "HEAD";
      bool heard = !l.raw.empty(), end = false, sinks = false;
      int interim = 0;
      optional<variant<compress::gunzip_state, compress::unzstd_state>> packed;
      string why, plain;
      auto give = [&](string_view part) {
        if (!packed) return o.sink(part);
        auto x = visit([&](auto& state) { return state.update(part); }, *packed);
        if (!x) return why = x.error(), false;
        if (sinks) return x->empty() || o.sink(*x);
        plain += *x;
        return true;
      };
      while (error.empty() && !m.complete()) {
        if (!m.take(l.raw)) {
          if (m.error == 499) return unexpected(why.empty() ? "stopped by the sink" : why);
          return unexpected(m.error == 413 ? "the answer is too long" : "the answer is not HTTP");
        }
        if (string_view coding = m.fields.get("Content-Encoding");
            m.at != __message::__head && !m.sink && m.status >= 200) {
          compress::limits most{*o.max_body, 8 << 20};
          sinks = o.sink && m.status / 100 == 2;
          if (unpacks && !m.no_body && __iequal(coding, "gzip")) packed.emplace(compress::gunzip_state(most));
          else if (unpacks && !m.no_body && __iequal(coding, "zstd")) packed.emplace(compress::unzstd_state(most));
          if (sinks || packed) {
            m.sink = give;
            if (!m.body.empty() && !give(m.body)) return unexpected(why.empty() ? "stopped by the sink" : why);
            m.body.clear();
          }
        }
        if (m.complete() && m.status < 200 && m.status != 101) {
          if (++interim > 100) return unexpected("too many interim answers");
          m = __message(false, *o.max_body), m.no_body = o.method == "HEAD";
          continue;
        }
        if (m.complete()) break;
        if (end) {
          if (!m.closed()) error = "the connection ended before the answer did";
          break;
        }
        error = __receive(l, end);
        heard |= !l.raw.empty();
      }
      if (!error.empty() && reused && !heard && __left()
          && (o.method == "GET" || o.method == "HEAD" || o.method == "PUT" || o.method == "DELETE"))
        continue;
      if (!error.empty()) return unexpected(u.host + ": " + error);
      if (m.keep && !end && l.raw.empty()) __keep(key, move(l));
      else if (l.tls) l.tls->close(), __flush(l, {});
      response r;
      r.status = m.status, r.body = move(packed ? plain : m.body), r.fields = move(m.fields);
      if (packed && m.total) {
        if (!visit([](auto& state) { return state.complete(); }, *packed))
          return unexpected("the packed answer ends too early");
        r.fields.remove("Content-Encoding"), r.fields.remove("Content-Length");
      }
      return r;
    }
  }
};
inline expected<response, string> fetch(string_view address, options o = {}) {
  return client().fetch(address, move(o));
}
}
