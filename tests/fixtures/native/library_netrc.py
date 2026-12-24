import netrc, tempfile, os
t = "machine a.b login me password \"p w\"\nmachine c login x account y password z # c\ndefault login anon password mail\nmacdef init\ncd /\nls\n\nmachine q login # password p#w\n"
with tempfile.TemporaryDirectory() as d:
    n = d + "/n"; open(n, "w").write(t); r = netrc.netrc(n)
    print(r.hosts, r.macros, r.authenticators("a.b"), r.authenticators("zz")); print(r)
    for bad in ("machine", "foo bar", "machine a login", "machine a passwrd b", "macdef x\nabc"):
        open(n, "w").write(bad)
        try: print(netrc.netrc(n).hosts)
        except netrc.NetrcParseError as e: print(str(e).replace(d, ""), e.msg, e.lineno)
    try: netrc.netrc(d + "/zz")
    except OSError as e: print(type(e).__name__)
