import xml.etree.ElementTree as ET, io, copy, pickle
from xml.etree import ElementInclude, ElementPath
DOC = "<?xml version='1.0'?><!DOCTYPE r [<!ENTITY who 'me &amp; you'>]><r a='1' xmlns:p='urn:u'><b>x<!-- c -->y</b>t<p:c z='&lt;' p:w='2'/>u<?go now?>&who;<b k='v'>\u4e2d</b></r>"
root = ET.fromstring(DOC)
print(root.tag, root.attrib, [(e.tag, e.text, e.tail, e.attrib) for e in root.iter()], root.get("a"), root.get("q", 3), list(root.keys()), list(root.items()))
print(ET.tostring(root), ET.tostring(root, "unicode"), ET.tostring(root, "utf-16")[:20], ET.tostring(root, "us-ascii", xml_declaration=True), ET.tostring(root, "iso-8859-1"), ET.tostring(root, method="text", encoding="unicode"), ET.tostringlist(root)[:3])
for path in ("b", "*", ".//{urn:u}c", ".//{*}c", "b[2]", "b[last()]", "b[@k]", "b[@k='v']", "b[@k!='v']", "b[.='xy']", "./b/..", ".//b[@k]/..", "nope"):
    print(path, [e.tag for e in root.findall(path)], root.find(path) is not None, root.findtext(path), [e.tag for e in ElementPath.iterfind(root, path)])
print(root.findall("p:c", {"p": "urn:u"})[0].attrib, "".join(root.itertext()))
for bad in ("//b", "b[", "b[0]", "b[last()-0]"):
    try: root.findall(bad)
    except (SyntaxError, TypeError) as e: print(type(e).__name__, e)
t = copy.deepcopy(root); ET.indent(t); print(ET.tostring(t, "unicode")); print(ET.tostring(pickle.loads(pickle.dumps(root))) == ET.tostring(root), copy.copy(root)[0] is root[0])
for bad in ("<a>", "<a></b>", "", "<a>&x;</a>", "<a/><b/>", "<a>\n<b x='1' x='2'/></a>"):
    try: ET.fromstring(bad)
    except ET.ParseError as e: print(type(e).__name__, e, e.code, e.position, isinstance(e, SyntaxError))
f = io.BytesIO(); ET.ElementTree(t).write(f, encoding="utf-8", xml_declaration=True, short_empty_elements=False); print(f.getvalue())
tree = ET.parse(io.BytesIO(DOC.encode())); print(tree.getroot().tag, [e.tag for e in tree.iter("b")], tree.findtext("b"), tree.find("b").text)
it = ET.iterparse(io.BytesIO(b"<a><b/><c>x</c></a>"), events=("start", "end")); print([(ev, el.tag) for ev, el in it], it.root.tag)
p = ET.XMLPullParser(["start", "end", "comment", "pi", "start-ns", "end-ns"]); p.feed("<a xmlns='u'><!--c--><?p i?>")
print([(k, v if isinstance(v, tuple) else v.text) for k, v in p.read_events()]); p.feed("</a>"); print([k for k, v in p.read_events()]); p.close()
print(ET.canonicalize("<a  b='2' a='1'><c/>&#13;<?p?><!--c--></a>"), ET.canonicalize("<a xmlns:x='u'><x:b/> t </a>", strip_text=True, rewrite_prefixes=True, with_comments=True))
ET.register_namespace("zz", "urn:u"); print(ET.tostring(root.find("{urn:u}c")), ET.tostring(ET.fromstring("<a xmlns='v'><b/></a>"), default_namespace="v"))
e = ET.SubElement(root, "new", {"k": "v"}, z="1"); e.text = "<&>"; e.tail = "T"; e.set("n", "\"\n\t"); print(ET.tostring(e), e in list(root)); root.remove(e); print(len(root)); root.insert(0, e); root.append(ET.Comment("x--")); root.extend([ET.Element("p"), ET.PI("t", "d")]); del root[1:3]; root[0:1] = [ET.Element("q")]
print(ET.tostring(root), root[-1].tag is ET.PI, ET.iselement(root), ET.iselement(1), ET.QName("u", "l"), ET.QName("{u}l") == "{u}l", root.makeelement("m", {}).tag)
b = ET.TreeBuilder(insert_comments=True, insert_pis=True); b.start("x", {}); b.data("d"); b.comment("c"); b.pi("t", "u"); b.end("x"); print(ET.tostring(b.close()))
class Target:
    def start(self, tag, attrib): print("s", tag, attrib)
    def end(self, tag): print("e", tag)
    def data(self, d): print("d", d)
    def comment(self, d): print("c", d)
    def pi(self, t, d): print("p", t, d)
    def doctype(self, n, p, s): print("t", n, p, s)
    def start_ns(self, p, u): print("n", p, u)
    def end_ns(self, p): print("m", p)
    def close(self): return "closed"
p = ET.XMLParser(target=Target()); p.feed("<!DOCTYPE a PUBLIC 'p' 's'><a x='1' xmlns:q='u'>t<!--c-->"); p.feed("<?p i?></a>"); print(p.close(), p.version)
p = ET.XMLParser(encoding="iso-8859-1"); p.feed(b"<a>\xe9</a>"); print(p.close().text)
for call in (lambda: ET.tostring(ET.Element(3)), lambda: ET.tostring(ET.Element("a", b=1)), lambda: root.remove(ET.Element("z")), lambda: ET.QName("u", None) and ET.tostring(ET.Element("{u"))):
    try: print(call())
    except Exception as e: print(type(e).__name__, str(e).split(" at 0x")[0])
# The messages are those of CPython's C classes and differ in Python's.
for call in (lambda: ET.Element("a").append(1), lambda: ET.Element("a", 1), lambda: ET.Element("a")[0]):
    try: print(call())
    except Exception as e: print(type(e).__name__)
t = ET.fromstring("<d xmlns:xi='http://www.w3.org/2001/XInclude'><xi:include href='f.xml'/>x<xi:include href='t.txt' parse='text'/></d>")
ElementInclude.include(t, loader=lambda h, p, e=None: ET.fromstring("<inc/>") if p == "xml" else "txt"); print(ET.tostring(t))

import xml.sax, xml.sax.handler
from xml.sax.saxutils import XMLGenerator, XMLFilterBase, escape, unescape, quoteattr
class H(xml.sax.handler.ContentHandler, xml.sax.handler.DTDHandler):
    def setDocumentLocator(self, l): self.loc = l
    def startDocument(self): print("doc")
    def endDocument(self): print("enddoc")
    def startElement(self, n, a): print("s", n, dict(a.items()), self.loc.getLineNumber(), self.loc.getColumnNumber(), self.loc.getSystemId())
    def endElement(self, n): print("e", n)
    def characters(self, c): print("c", repr(c))
    def processingInstruction(self, t, d): print("pi", t, d)
    def notationDecl(self, n, p, s): print("not", n, p, s)
    def unparsedEntityDecl(self, *a): print("une", a)
    def skippedEntity(self, n): print("skip", n)
h = H(); r = xml.sax.make_parser(); r.setContentHandler(h); r.setDTDHandler(h)
r.parse(io.BytesIO(b"<?p q?><!DOCTYPE a [<!NOTATION n SYSTEM 's'><!ENTITY u SYSTEM 'v' NDATA n><!ENTITY x SYSTEM 'y'>]><a x='1'><b/>text\n<c>&amp;&x;</c></a>"))
class N(xml.sax.handler.ContentHandler):
    def startElementNS(self, n, q, a): print(n, q, dict(a.items()), a.getQNames())
    def startPrefixMapping(self, p, u): print("map", p, u)
    def endPrefixMapping(self, p): print("unmap", p)
r = xml.sax.make_parser(); r.setFeature(xml.sax.handler.feature_namespaces, 1); r.setContentHandler(N()); r.parse(io.BytesIO(b"<a xmlns='u' xmlns:p='v' p:x='1'><p:b/></a>"))
o = io.StringIO(); f = XMLFilterBase(xml.sax.make_parser()); f.setContentHandler(XMLGenerator(o, short_empty_elements=True)); f.parse(io.BytesIO(b"<a x='1&lt;'>t&amp;<b/></a>")); print(o.getvalue(), escape("<&>", {"a": "b"}), unescape("&lt;"), quoteattr("a\"'"))
for bad in (b"<a>", b"", b"<a></b>"):
    try: xml.sax.parseString(bad, xml.sax.handler.ContentHandler())
    except xml.sax.SAXParseException as e: print(e, e.getLineNumber(), e.getColumnNumber(), e.getMessage())
r = xml.sax.make_parser(); r.setContentHandler(N()); r.feed("<a>"); r.feed("x</a>"); r.close(); print(r.getFeature(xml.sax.handler.feature_external_ges))
for call in (lambda: r.setFeature("nope", 1), lambda: r.getProperty("nope"), lambda: r.setFeature(xml.sax.handler.feature_validation, 1)):
    try: print(call())
    except xml.sax.SAXException as e: print(type(e).__name__, e)
