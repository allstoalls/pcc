# Documents in files: SAX readers, pulldom streams and XInclude with its own loader.
import io, os, tempfile, xml.sax, xml.sax.handler as handler, xml.sax.xmlreader as xmlreader
import xml.etree.ElementTree as ET
from xml.dom import pulldom
from xml.etree import ElementInclude
from xml.sax.saxutils import prepare_input_source

FILES = {
    "main.xml": "<?xml version='1.0' encoding='iso-8859-1'?>\n<!DOCTYPE a SYSTEM 'a.dtd' [<!ENTITY part SYSTEM 'part.xml'>]>\n<a x='1'>\xe9<!--c-->&part;<![CDATA[<raw>]]>&own;</a>".encode("latin-1"),
    "a.dtd": b"<!ELEMENT a ANY><!ATTLIST a z CDATA 'from dtd'><!ENTITY own 'text of the dtd'>",
    "part.xml": b"<part n='2'>in a file</part>",
    "bad.xml": b"<a>\n  <b></a>",
    "inc.xml": b"<d xmlns:xi='http://www.w3.org/2001/XInclude'><xi:include href='part.xml'/>-<p>t<xi:include href='t.txt' parse='text'/>u</p></d>",
    "t.txt": "text \u4e2d".encode(),
    "loop.xml": b"<d xmlns:xi='http://www.w3.org/2001/XInclude'><xi:include href='loop.xml'/></d>",
    "deep.xml": b"<d xmlns:xi='http://www.w3.org/2001/XInclude'><xi:include href='inc.xml'/></d>",
    "none.xml": b"<d xmlns:xi='http://www.w3.org/2001/XInclude'><xi:include href='none.txt' parse='text'/></d>",
    "wrong.xml": b"<d xmlns:xi='http://www.w3.org/2001/XInclude'><xi:include href='t.txt' parse='odd'/></d>",
}

class Reader(handler.ContentHandler, handler.LexicalHandler, handler.EntityResolver, handler.ErrorHandler):
    at = None  # feed() without parse() sets no locator
    def setDocumentLocator(self, locator): self.at = locator
    def where(self): return self.at and (self.at.getLineNumber(), self.at.getColumnNumber(), os.path.basename(self.at.getSystemId() or ""))
    def startElement(self, name, attrs): print("start", name, sorted(attrs.items()), attrs.getLength(), attrs.getType("x") if "x" in attrs else None, self.where())
    def endElement(self, name): print("end", name, self.where())
    def characters(self, text): print("text", repr(text))
    def ignorableWhitespace(self, text): print("space", repr(text))
    def skippedEntity(self, name): print("skipped", name)
    def comment(self, text): print("comment", text)
    def startCDATA(self): print("cdata")
    def endCDATA(self): print("end cdata")
    def startDTD(self, name, public, system): print("dtd", name, public, system)
    def endDTD(self): print("end dtd")
    def resolveEntity(self, public, system): print("resolve", public, os.path.basename(system)); return system
    def error(self, problem): print("error", problem.getMessage())
    def fatalError(self, problem): print("fatal", problem.getMessage(), problem.getLineNumber(), problem.getColumnNumber(), os.path.basename(problem.getSystemId())); raise problem
    def warning(self, problem): print("warning", problem)

def reader(external):
    made, all_ = xml.sax.make_parser(), Reader()
    made.setFeature(handler.feature_external_ges, external)
    made.setContentHandler(all_); made.setErrorHandler(all_); made.setEntityResolver(all_)
    made.setProperty(handler.property_lexical_handler, all_)
    return made

with tempfile.TemporaryDirectory() as folder:
    for name, data in FILES.items():
        with open(os.path.join(folder, name), "wb") as file: file.write(data)
    here = os.getcwd(); os.chdir(folder)
    try:
        for external in (False, True):
            print("== external", external); reader(external).parse("main.xml")
        source = xmlreader.InputSource("main.xml"); source.setCharacterStream(io.StringIO("<a>\u4e2d</a>")); reader(False).parse(source)
        source = xmlreader.InputSource(); source.setByteStream(io.BytesIO(b"<a>\xe9</a>")); source.setEncoding("iso-8859-1"); reader(False).parse(source)
        source = prepare_input_source("part.xml"); print(source.getSystemId(), source.getPublicId(), source.getByteStream().read()); source.getByteStream().close()
        try: reader(False).parse("bad.xml")
        except xml.sax.SAXParseException as problem: print(type(problem).__name__, problem.getException())
        step = reader(False)
        for piece in ("<a", "><b/>", "t</a>"): step.feed(piece); print("fed")
        step.close()
        try: reader(False).parse("absent.xml")
        except ValueError as problem: print(type(problem).__name__, problem)

        print("== pulldom")
        events = pulldom.parse("main.xml")
        for event, node in events:
            print(event, node.nodeName, node.nodeValue)
            if event == pulldom.START_ELEMENT: events.expandNode(node); print(node.toxml())
        with open("part.xml", "rb") as file:
            events = pulldom.parse(file, bufsize=5); first = events.getEvent(); second = next(events); print(first[0], second[0], second[1].tagName, [event for event, _ in events]); events.clear()
        tree = pulldom.SAX2DOM(); parser = xml.sax.make_parser(); parser.setContentHandler(tree); parser.parse("part.xml"); print(tree.document.toxml())
        try: list(pulldom.parse("bad.xml"))
        except xml.sax.SAXParseException as problem: print(problem.getMessage(), problem.getLineNumber())

        print("== include")
        for name in ("inc.xml", "deep.xml"):
            tree = ET.parse(name); ElementInclude.include(tree, base_url=name); print(ET.tostring(tree.getroot(), "unicode"))
        for name, options in (("loop.xml", {}), ("deep.xml", {"max_depth": 0}), ("deep.xml", {"max_depth": -1}), ("none.xml", {}), ("wrong.xml", {})):
            tree = ET.parse(name)
            try: ElementInclude.include(tree, base_url=name, **options); print(ET.tostring(tree.getroot()))
            except (ElementInclude.FatalIncludeError, ValueError, OSError) as problem: print(type(problem).__name__, problem)
        print(ElementInclude.default_loader("t.txt", "text"), ElementInclude.default_loader("t.txt", "text", "latin-1"), ElementInclude.default_loader("part.xml", "xml").tag, ElementInclude.DEFAULT_MAX_INCLUSION_DEPTH)
    finally:
        os.chdir(here)
