"""pyexpat: events, positions, errors, encodings, entities and settings."""
import pyexpat, sys, io
from xml.parsers import expat
print(pyexpat.EXPAT_VERSION, pyexpat.version_info, pyexpat.native_encoding, pyexpat.features)
print(pyexpat.errors, pyexpat.model, pyexpat.errors.XML_ERROR_SYNTAX, pyexpat.errors.codes["syntax error"], pyexpat.errors.messages[2])
print(sys.modules["pyexpat.errors"] is pyexpat.errors, sys.modules["xml.parsers.expat.model"] is expat.model, expat.ExpatError is pyexpat.error, expat.model.XML_CTYPE_SEQ)
print([pyexpat.ErrorString(i) for i in (0, 1, 2, 44, 45)], sorted(x for x in dir(pyexpat) if not x.startswith("_") and x not in ("sys", "expat_CAPI")))
NAMES = [n for n in dir(pyexpat.XMLParserType) if n.endswith("Handler")]
def make(sep=None, names=NAMES, **settings):
    p = pyexpat.ParserCreate(None, sep)
    for k, v in settings.items(): setattr(p, k, v)
    for n in names:
        if n == "DefaultHandler": continue
        def h(*a, n=n):
            print(" ", n[:-7], a, p.CurrentByteIndex, p.CurrentLineNumber, p.CurrentColumnNumber)
            return 1
        setattr(p, n, h)
    return p
DOC = b"""<?xml version='1.0' encoding='utf-8' standalone='yes'?>
<!DOCTYPE a [<!ELEMENT a (b,(c|d)*)+><!ATTLIST a x CDATA 'dd' y (p|q) #REQUIRED><!ENTITY e 'val<b/>ue'>
<!NOTATION n SYSTEM 'nn'><!ENTITY u SYSTEM 's' NDATA n><!ENTITY % pe ' '>]>
<a xmlns='u' xmlns:p='v'><!-- hi --><?pi data?>&e;<![CDATA[x<y]]><p:q p:r='1'/>\xe4\xb8\xad</a>
"""
print(make().Parse(DOC, True)); make(" ", namespace_prefixes=True, ordered_attributes=True).Parse(DOC, True)
p = make(buffer_text=True, specified_attributes=True)
for i in range(len(DOC)): p.Parse(DOC[i:i + 1])
print(p.Parse(b"", True), p.intern == {k: k for k in p.intern}, p.buffer_used, p.buffer_size)
for doc in (b"<a", b"<a></b>", b"", b"<a>\xff</a>", b"<a>&x;</a>", b"<a x='1' x='2'/>", b"<a/><b/>", b"<a>\n  </a", b"<a>\0</a>", b"<?xml version='1.0'?><!DOCTYPE a [<!ENTITY e '&e;'>]><a>&e;</a>"):
    p = pyexpat.ParserCreate()
    try: p.Parse(doc, True)
    except expat.ExpatError as e: print(type(e), e, e.code, e.lineno, e.offset, p.ErrorCode, p.ErrorByteIndex, expat.ErrorString(e.code))
for data in ("<a>\u4e2d\U0001f600</a>".encode("utf-16"), b"<?xml version='1.0' encoding='iso-8859-1'?><a>\xe9</a>", b"<?xml version='1.0' encoding='cp1252'?><a>\x80\xe9</a>", b"<?xml version='1.0' encoding='koi8-r'?><a>\xd0</a>", b"<?xml version='1.0' encoding='nope'?><a/>", b"<?xml version='1.0' encoding='gbk'?><a/>", b"\xef\xbb\xbf<a/>", b"\xfe\xff\0<\0a\0/\0>", b"<?xml version='1.0' encoding='utf-16'?><a/>"):
    p = pyexpat.ParserCreate(); p.CharacterDataHandler = p.XmlDeclHandler = p.StartElementHandler = lambda *a: print("  ", a)
    try: print(p.Parse(data, True))
    except Exception as e: print(type(e).__name__, e)
FILES = {"dtd": b"<?xml encoding='utf-8'?><!ENTITY % x 'INCLUDE'><![%x;[<!ENTITY in 'inner'>]]><![IGNORE[ junk ]]><!ATTLIST a z CDATA 'zz'>", "part": b"<c>&in;</c>tail"}
p = make(names=["StartElementHandler", "CharacterDataHandler", "EndDoctypeDeclHandler"])
def external(context, base, system, public):
    print("external", context, base, system, public)
    child = p.ExternalEntityParserCreate(context); child.SetBase("deeper")
    return child.Parse(FILES[system], True)
p.ExternalEntityRefHandler = external; p.SetBase("here")
print(p.SetParamEntityParsing(expat.XML_PARAM_ENTITY_PARSING_ALWAYS), p.GetBase(), p.Parse(b"<!DOCTYPE a PUBLIC ' p  q ' 'dtd' [<!ENTITY part SYSTEM 'part'>]><a>&part;&in;</a>", True))
class Boom(Exception): pass
def boom(*a): raise Boom("x")
p = pyexpat.ParserCreate(); p.StartElementHandler = boom
try: p.Parse(b"<a/>", True)
except Boom as e:
    t = e.__traceback__; names = []
    while t: names.append(t.tb_frame.f_code.co_name); t = t.tb_next
    print(e, e.__context__, names[0], names[-1], len(names), p.StartElementHandler, p.ErrorCode)
p = pyexpat.ParserCreate(); p.NotStandaloneHandler = lambda: "bad"
try: p.Parse(b"<!DOCTYPE a SYSTEM 's'><a/>", True)
except TypeError as e: print(e, e.__notes__)
p = pyexpat.ParserCreate(); p.StartElementHandler = lambda *a: p.Parse(b"x")
try: p.Parse(b"<a/>", True)
except RuntimeError as e: print(e)
p = pyexpat.ParserCreate(); p.CommentHandler = lambda t: print(t, p.GetInputContext()); print(p.ParseFile(io.BytesIO(b"<a><!--c--> rest</a>")), p.GetInputContext())
bomb = b"<!DOCTYPE a [<!ENTITY e0 'xxxxxxxxxx'>" + b"".join(b"<!ENTITY e%d '%s'>" % (i, b"&e%d;" % (i - 1) * 10) for i in range(1, 9)) + b"]><a>&e8;</a>"
p = pyexpat.ParserCreate(); p.SetBillionLaughsAttackProtectionActivationThreshold(10000)
try: p.Parse(bomb, True)
except expat.ExpatError as e: print(e)
p = pyexpat.ParserCreate(); p.SetAllocTrackerActivationThreshold(0); p.SetAllocTrackerMaximumAmplification(1.0)
try: p.Parse(bomb, True)
except expat.ExpatError as e: print(str(e).split(":")[0])
p = pyexpat.ParserCreate()
def d1(): del p.StartElementHandler
def d2(): p.CurrentByteIndex = 1
def d3(): p.buffer_size = 0
def d4(): p.buffer_size = "x"
def d5(): p.intern = 1
def d6(): p.buffer_size = 1 << 40
for call in (d1, d2, d3, d4, d5, d6, lambda: pyexpat.XMLParserType(), lambda: p.Parse(None), lambda: p.SetBase(1), lambda: pyexpat.ParserCreate(1), lambda: pyexpat.ParserCreate(None, "ab"), lambda: pyexpat.ParserCreate(None, None, []), lambda: p.ParseFile(1), lambda: pyexpat.ErrorString("x"), lambda: p.SetParamEntityParsing(1 << 40), lambda: p.SetAllocTrackerActivationThreshold(-1), lambda: p.SetAllocTrackerMaximumAmplification("x"), lambda: p.SetBillionLaughsAttackProtectionMaximumAmplification(0.5), lambda: pyexpat.ParserCreate("a\0b"), lambda: p.ExternalEntityParserCreate(1)):
    try: print(call())
    except Exception as e: print(type(e).__name__, e)
