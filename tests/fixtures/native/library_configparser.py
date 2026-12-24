import configparser, io, sys
text = """[DEFAULT]
base = /srv
wait: 5
[paths]
home = %(base)s/home
data = %(home)s/data ; not a comment
multi = one
    two
      three

flag = yes
[empty]
novalue
[numbers]
i = 42
f = 2.5
b = off
"""
p = configparser.ConfigParser(allow_no_value=True)
p.read_string(text)
print(p.sections(), p.defaults(), "paths" in p, p.has_option("paths", "base"))
print(p["paths"]["home"], p.get("paths", "data"), repr(p["paths"]["multi"]), p["empty"]["novalue"])
print(p.getint("numbers", "i"), p["numbers"].getfloat("f"), p.getboolean("numbers", "b"), p["numbers"].getint("zz", 7), p.get("numbers", "zz", fallback="fb"))
print(p.items("paths"), p.items("paths", raw=True)[2], sorted(p["paths"]))
p.set("numbers", "new", "3"); p.add_section("more"); p["more"] = {"a": "1", "B": "2"}
out = io.StringIO(); p.write(out); print(out.getvalue())
print(p.remove_option("more", "a"), p.remove_section("nope"), len(p), repr(p).split(" at ")[0], repr(p["paths"]))
for bad in (lambda: p.get("x", "y"), lambda: p.get("paths", "y"), lambda: p.read_string("a=1"), lambda: p.read_string("[a]\nb=1\nb=2"), lambda: p.read_string("[a]\n[a]"), lambda: p.read_string("[a]\n= 3\nzz zz"), lambda: p.add_section("paths"), lambda: p.set("paths", "k", 3), lambda: p.getboolean("numbers", "i")):
    try:
        print(bad())
    except Exception as e:
        print(type(e).__name__, "|", e, "|", type(e).__mro__[1].__name__)
q = configparser.ConfigParser(interpolation=configparser.ExtendedInterpolation(), delimiters=("=",), inline_comment_prefixes=("#",), converters={"list": lambda s: s.split(",")})
q.read_string("[a]\nx = 1 # one\ny = ${x}2,${b:z}\n[b]\nz = zed\nbad = ${a:q}\n")
print(q["a"]["y"], q.getlist("a", "y"), q["a"].getlist("x"))
try:
    q["b"]["bad"]
except configparser.InterpolationError as e:
    print(type(e).__name__, e)
r = configparser.RawConfigParser(); r.optionxform = str; r.read_dict({"S": {"Key": "%(x)s"}}); print(r["S"]["Key"], list(r["S"]), r == r, len(r))
try:
    d = configparser.ConfigParser(); d.read_string("[s]\na = %(b)s\nb = %(a)s\nc = %(zz)s\nd = %zz"); 
    for k in "acd":
        try: d.get("s", k)
        except configparser.Error as e: print(type(e).__name__, "|", e)
finally:
    pass
print(d.read(["/nonexistent.ini"]))
u = configparser.ConfigParser(allow_unnamed_section=True); u.read_string("a = 1\n[b]\nc = 2"); print(u.get(configparser.UNNAMED_SECTION, "a"), u.sections())
