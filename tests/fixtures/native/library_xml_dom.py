from xml.dom import minidom, pulldom, expatbuilder, xmlbuilder, NodeFilter, domreg
from xml.parsers.expat import ExpatError
import xml.dom, io, copy
d = minidom.parseString("<!DOCTYPE a [<!ENTITY e 'v'><!ELEMENT a ANY><!NOTATION n SYSTEM 's'><!ATTLIST a z CDATA 'dz' i ID #IMPLIED>]><a x='1' i='id' xmlns:p='u'><b>t&e;</b><!--c--><?p q?><p:d p:w='2'/><![CDATA[<x>]]></a>")
a = d.documentElement
print(d.toxml(), a.tagName, [(n.nodeName, n.nodeType, n.nodeValue) for n in a.childNodes], d.doctype.name, d.doctype.internalSubset, d.doctype.entities.item(0).nodeName, d.doctype.notations.length)
print(a.getAttribute("x"), a.getAttribute("z"), a.hasAttribute("q"), a.getElementsByTagNameNS("u", "d")[0].getAttributeNS("u", "w"), [t.nodeName for t in d.getElementsByTagName("*")])
print(d.toprettyxml(indent=" ")); print(d.toxml("utf-8"), d.toxml("iso-8859-1", standalone=True), d.encoding, d.version)
n = d.createElement("new"); n.setAttribute("k", "<&\">\n"); n.appendChild(d.createTextNode("a<b")); a.appendChild(n); print(n.toxml(), n.parentNode is a, n.previousSibling.nodeName, a.lastChild is n, n.nextSibling)
c = d.cloneNode(True); print(c.toxml() == d.toxml()); a.removeChild(n); a.insertBefore(d.createComment("first"), a.firstChild); a.replaceChild(d.createTextNode("T"), a.childNodes[1]); a.normalize(); print(a.toxml(), len(a.childNodes))
at = a.attributes; print(sorted(at.keys()), at["x"].value, at.item(0).name, at.length, a.getAttributeNode("x").ownerElement is a); a.removeAttribute("x"); a.setAttributeNS("w", "k:y", "5"); print(a.toxml(), a.getAttributeNS("w", "y"))
text = d.createTextNode("hello world"); part = text.splitText(5) if text.parentNode else None; print(part, text.substringData(1, 3), text.length); text.insertData(5, ","); text.deleteData(0, 1); text.replaceData(0, 1, "E"); print(text.data)
i = minidom.getDOMImplementation(); print(i.hasFeature("core", "2.0"), domreg.getDOMImplementation("minidom") is not None); q = i.createDocument("ns", "r:root", i.createDocumentType("r:root", "pub", "sys")); print(q.toxml())
for call in (lambda: a.appendChild(d), lambda: a.removeChild(q.documentElement), lambda: d.appendChild(d.createElement("two")), lambda: d.createElement("x").splitText(1), lambda: text.substringData(-1, 1), lambda: d.renameNode(a, None, "x:y").nodeName, lambda: minidom.parseString("<a>"), lambda: minidom.parseString(""), lambda: d.importNode(q, True)):
    try: print(call())
    except (xml.dom.DOMException, ExpatError, AttributeError) as e: print(type(e).__name__, str(e).split(" object at")[0])
print(d.importNode(q.documentElement, True).ownerDocument is d, d.renameNode(d.createElement("o"), "ns", "x:n").toxml(), xml.dom.XMLNS_NAMESPACE)
with minidom.parse(io.BytesIO(b"<a><b/></a>")) as z: print(z.firstChild.firstChild.tagName)
for ev, node in pulldom.parseString("<?p q?><a><b x='1'>t</b><!--c--></a>"): print(ev, node.nodeName)
s = pulldom.parseString("<a><b><c/>x</b></a>")
for ev, node in s:
    if ev == pulldom.START_ELEMENT and node.tagName == "b": s.expandNode(node); print(node.toxml())
class F(xmlbuilder.DOMBuilderFilter):
    def acceptNode(self, n): return self.FILTER_REJECT if n.nodeName == "b" else self.FILTER_ACCEPT
o = xmlbuilder.Options(); o.filter = F(); print(expatbuilder.makeBuilder(o).parseString("<a>x<b>y</b>z</a>").toxml())
print(expatbuilder.parseString("<a xmlns='u'><b xmlns:p='v' p:c='1'/></a>", namespaces=False).toxml(), [n.toxml() for n in expatbuilder.parseFragmentString("x<b/>y", a).childNodes])
b = xmlbuilder.DOMBuilder(); b.setFeature("comments", False); src = xmlbuilder.DOMInputSource(); src.byteStream = io.BytesIO(b"<a><!--c-->x</a>"); print(b.parse(src).toxml(), b.canSetFeature("validation", 1), NodeFilter.NodeFilter.SHOW_ELEMENT)
