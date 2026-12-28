"""XML providers live separately so the smaller library cases need no parser."""
import plistlib
from xml.dom import minidom
from xml.etree import ElementTree
from xml.parsers import expat
from xml.sax import parseString
from xml.sax.handler import ContentHandler
from xml.sax.saxutils import escape, quoteattr, unescape


def sax_text(count: int) -> int:
    entities = {"π": "zz", "z": "Z"}
    total = 0
    for i in range(count):
        text = "π<&>" + "x" * (i % 8 + 1)
        escaped = escape(text, entities)
        decoded = unescape(escaped, {"ZZ": "π"})
        attribute = quoteattr(text + "\t\n\r\"'", entities)
        total += len(decoded) + (decoded == text) + escaped.startswith("ZZ&lt;&amp;&gt;")
        total += ("&#9;&#10;&#13;&quot;" in attribute) + (entities == {"π": "zz", "z": "Z"})
    return total


class _Values(ContentHandler):
    def __init__(self):
        super().__init__()
        self.values = []

    def startElement(self, name, attrs):
        if name == "m:value":
            self.values.append(int(attrs["id"]))


def xml_documents(count: int) -> int:
    total = 0
    for i in range(count):
        n = i % 8 + 1
        data = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<!DOCTYPE row [<!ENTITY unit "kg">]>'
            '<row xmlns:m="urn:measure"><m:value id="%d">%d</m:value>&unit;</row>'
            % (n, n)
        ).encode("utf-8")
        names = []
        chunks = []
        parser = expat.ParserCreate(namespace_separator=" ")
        parser.StartElementHandler = lambda name, attrs: names.append(name)
        parser.CharacterDataHandler = chunks.append
        parser.Parse(data, True)
        total += (names == ["row", "urn:measure value"]) + (parser.CurrentByteIndex == len(data))
        total += "".join(chunks) == str(n) + "kg"
        root = ElementTree.fromstring(data)
        child = root.find("{urn:measure}value")
        total += int(child.text) + (child.tail == "kg")
        document = minidom.parseString(data)
        node = document.getElementsByTagNameNS("urn:measure", "value")[0]
        total += int(node.firstChild.data)
        document.unlink()
        handler = _Values()
        parseString(data, handler)
        total += handler.values[0]
        payload = plistlib.dumps({"samples": handler.values}, fmt=plistlib.FMT_XML)
        total += plistlib.loads(payload)["samples"][0]
    return total


CASES = {
    "python.stdlib.xml-sax-text": (sax_text, 800),
    "python.stdlib.xml": (xml_documents, 1408),
}
