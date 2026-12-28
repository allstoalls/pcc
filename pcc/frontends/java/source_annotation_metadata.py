"""Source-only Java annotation metadata, not annotation objects or reflection.

This closed stage checks supplied annotation declarations, marker/String/enum
values, arrays and defaults, canonical identities, target and retention. The
ordinary compiler still rejects unavailable runtime annotation semantics.
No dependency is synthesized and no JUnit test is discovered or executed.
"""
from dataclasses import dataclass

from .diagnostics import JavaError, UnsupportedJava
from .source_object_syntax import ObjectParser
from .source_syntax import SourceParser, tokenize

TARGET = "java.lang.annotation.Target"
RETENTION = "java.lang.annotation.Retention"
ELEMENT_TYPE = "java.lang.annotation.ElementType"
RETENTION_POLICY = "java.lang.annotation.RetentionPolicy"
OVERRIDE = "java.lang.Override"
STRING = "java.lang.String"
STANDARD = frozenset((TARGET, RETENTION, ELEMENT_TYPE, RETENTION_POLICY,
                      "java.lang.annotation.Documented", "java.lang.annotation.Inherited",
                      OVERRIDE, "java.lang.Deprecated"))
DEFAULT_TARGETS = frozenset(("TYPE", "ANNOTATION_TYPE", "FIELD", "METHOD", "PARAMETER",
                             "CONSTRUCTOR", "LOCAL_VARIABLE", "PACKAGE"))
PRIMITIVES = frozenset(("boolean", "byte", "short", "char", "int", "long", "float", "double"))

# Official source identities, OpenJDK jdk8u512-ga b661ee6ff840d6922aa7424a4d8f24760b21cf26.
# No standard implementation text is synthesized or embedded.
PRODUCTION_STANDARD_SHA256 = frozenset((
    "3e29fec083ea24189231b04349856695ebccf7381d82421b8047935c76522fb3",
    "504f47a6a4538a0ef4822258bdc1e4e06ec3b20e47cef8e8bd0f2ff3fc0c0e28",
    "2653863ca379960c66d6d43e3a9a1cc61b7b385950d32771db28b9d4f8727964",
    "c666fdbecfb91e86e6467eca429900397ee45d71d512db9ce53c4202c6627c92",
    "2c154a7b4337e5a0f7b38e8dc10ec49d4849f82586d4739d1f3807c9a8c5ef1f",
    "b6be6931feace625f77a5bde894badbd9d790e169fe4e49266576c4b28878e01",
    "fc7b0fade22d32f1c9526b7a4c083cb2a2edece88211c6daa6cd1fa0793dd9c8",
    "a76d3f0d52ee32f9b33e8844178a52fdd8750bbe5f702e79f7a96b3b43cec610",
))


def gap(token, message):
    token.error(message, code="java.unsupported.annotations")


def joined(owner, member):
    return owner + "." + member if owner else member


@dataclass(frozen=True)
class Scope:
    package: str
    imports: tuple
    static_imports: tuple
    owner: str = ""


@dataclass(frozen=True)
class Value:
    kind: str
    payload: object


@dataclass(frozen=True)
class RawUse:
    token: object
    name: str
    arguments: tuple

    def annotation_error(self, message):
        self.token.annotation_error(message)


@dataclass(frozen=True)
class ElementSyntax:
    token: object
    type_name: str
    array: bool
    default: Value | None


@dataclass(frozen=True)
class DeclarationSyntax:
    token: object
    name: str
    scope: Scope
    public: bool
    meta: tuple = ()
    elements: tuple = ()
    constants: tuple | None = None


@dataclass(frozen=True)
class Element:
    name: str
    type_name: str
    array: bool
    default: Value | None


@dataclass(frozen=True)
class Use:
    token: object
    name: str
    arguments: tuple

    def annotation_error(self, message):
        self.token.annotation_error(message)


@dataclass(frozen=True)
class Declaration:
    name: str
    elements: tuple
    targets: frozenset
    retention: str
    meta: tuple


@dataclass(frozen=True)
class MemberMetadata:
    owner: str
    name: str
    descriptor: str
    target: str
    annotations: tuple


class Cursor(SourceParser):
    """Share Java's real Unicode-aware tokenizer and identifier checks."""
    def __init__(self, source, filename):
        self.tokens = tokenize(source, filename, annotation_declarations=True)
        self.position = 0

    def qualified(self, allow_star=False):
        first = self.identifier()
        parts = [first.text]
        while self.accept("."):
            if allow_star and self.accept("*"):
                parts.append("*")
                break
            parts.append(self.identifier().text)
        return ".".join(parts)

    def header(self):
        package = ""
        if self.accept("package"):
            package = self.qualified()
            self.expect(";")
        imports, static = [], []
        while self.accept("import"):
            target = static if self.accept("static") else imports
            target.append(self.qualified(allow_star=True))
            self.expect(";")
        return Scope(package, tuple(imports), tuple(static))

    def raw_value(self):
        token = self.peek()
        if token.string_units is not None:
            self.take()
            return Value("string", tuple(token.string_units))
        if self.accept("{"):
            values = []
            while self.peek().text != "}":
                if self.peek().text == "{":
                    gap(self.peek(), "nested annotation arrays are not admitted")
                values.append(self.raw_value())
                if not self.accept(","):
                    break
            self.expect("}")
            return Value("array", tuple(values))
        if token.text[0:1].isidentifier() and token.text not in ("true", "false", "null"):
            return Value("name", self.qualified())
        gap(token, "annotation values require String, enum or array constants in this metadata domain")

    def raw_annotation(self):
        token = self.expect("@")
        name = self.qualified()
        args = []
        if self.accept("("):
            if self.peek().text != ")":
                if self.peek(1).text == "=":
                    while True:
                        key = self.identifier().text
                        self.expect("=")
                        args.append((key, self.raw_value()))
                        if not self.accept(","):
                            break
                else:
                    args.append(("value", self.raw_value()))
            self.expect(")")
        return RawUse(token, name, tuple(args))

    def enum_body(self, token, name, scope, public, meta):
        if meta:
            gap(token, "annotated enum declarations require the next metadata domain")
        self.expect("{")
        constants = []
        while self.peek().text not in ("}", ";"):
            child = self.identifier()
            if child.text in constants:
                child.error("duplicate enum constant")
            constants.append(child.text)
            if not self.accept(","):
                break
        self.accept(";")
        if self.peek().text != "}":
            gap(self.peek(), "enum members and constant bodies require a runtime enum domain")
        self.expect("}")
        return DeclarationSyntax(token, name, scope, public, constants=tuple(constants))

    def declarations(self):
        scope = self.header()
        result = []
        while self.peek().text != "<eof>":
            meta = []
            public = False
            while True:
                if self.peek().text == "@" and self.peek(1).text != "interface":
                    meta.append(self.raw_annotation())
                elif self.accept("public"):
                    if public:
                        self.peek().error("duplicate public modifier")
                    public = True
                else:
                    break
            if self.accept("enum"):
                token = self.identifier(type_name=True)
                result.append(self.enum_body(token, joined(scope.package, token.text), scope, public, meta))
                continue
            start = self.peek()
            if not self.accept("@") or not self.accept("interface"):
                gap(start, "metadata units must declare annotation interfaces or element enums")
            token = self.identifier(type_name=True)
            name = joined(scope.package, token.text)
            context = Scope(scope.package, scope.imports, scope.static_imports, name)
            self.expect("{")
            elements = []
            while not self.accept("}"):
                if self.accept("enum"):
                    child = self.identifier(type_name=True)
                    result.append(self.enum_body(child, joined(name, child.text), context, True, ()))
                    continue
                if self.peek().text in PRIMITIVES or self.peek().text in ("Class", "void"):
                    gap(self.peek(), "this metadata stage requires String or enum annotation elements")
                dtype = self.qualified()
                array = bool(self.accept("["))
                if array:
                    self.expect("]")
                field = self.identifier()
                if any(old.token.text == field.text for old in elements):
                    field.error("duplicate annotation element")
                self.expect("(")
                self.expect(")")
                default = self.raw_value() if self.accept("default") else None
                self.expect(";")
                elements.append(ElementSyntax(field, dtype, array, default))
            result.append(DeclarationSyntax(token, name, context, public, tuple(meta), tuple(elements)))
        return tuple(result)


def inputs(sources):
    if not isinstance(sources, dict) or len(sources) > 256:
        raise JavaError("annotation metadata requires a bounded source mapping")
    if any(type(k) is not str or type(v) is not str for k, v in sources.items()):
        raise JavaError("annotation source names and contents must be text")
    if sum(len(value) for value in sources.values()) > 8_388_608:
        raise UnsupportedJava("annotation metadata exceeds the source project budget",
                              code="java.unsupported.project-size-limit")
    return tuple(sorted(sources.items()))


class Registry:
    def __init__(self, declarations, standard_sources):
        import hashlib
        self.raw = {}
        self.elements = {}
        self.annotations = {}
        self.source_hashes = {}
        for standard, sources in ((True, standard_sources), (False, declarations)):
            for filename, text in inputs(sources):
                for decl in Cursor(text, filename).declarations():
                    if standard and decl.name not in STANDARD:
                        gap(decl.token, "not an admitted standard meta-annotation declaration")
                    if not standard and decl.name.startswith("java."):
                        gap(decl.token, "a supplied annotation may not replace standard java.* identities")
                    if decl.name in self.raw:
                        decl.token.annotation_error("duplicate annotation or element enum declaration")
                    self.raw[decl.name] = decl
                    self.source_hashes[decl.name] = hashlib.sha256(text.encode("utf-8")).hexdigest()
        for name, decl in self.raw.items():
            for imported in decl.scope.imports:
                if imported.endswith(".*"):
                    prefix = imported[:-2]
                    if not any(candidate.startswith(prefix + ".") for candidate in self.raw):
                        gap(decl.token, "annotation import requires actual supplied declarations: " + imported)
                elif imported not in self.raw and imported != STRING:
                    gap(decl.token, "annotation import requires the actual supplied declaration: " + imported)
            for imported in decl.scope.static_imports:
                owner, _, member = imported.rpartition(".")
                if owner not in self.raw or self.raw[owner].constants is None:
                    gap(decl.token, "annotation static import requires the actual enum declaration: " + owner)
                if member != "*" and member not in self.raw[owner].constants:
                    decl.token.annotation_error("annotation static import names no enum constant: " + imported)
            if decl.constants is None:
                self.elements[name] = tuple(self.element(decl, item) for item in decl.elements)
        # Only the actual canonical JLS meta-annotation identities have these
        # semantics; user-declared lookalikes cannot supply target/retention.
        for name, dtype, array in ((TARGET, ELEMENT_TYPE, True), (RETENTION, RETENTION_POLICY, False)):
            if name in self.raw:
                elements = self.elements.get(name, ())
                if len(elements) != 1 or elements[0] != Element("value", dtype, array, None):
                    gap(self.raw[name].token, "invalid standard meta-annotation element schema")
        for name, decl in self.raw.items():
            if decl.constants is not None:
                continue
            uses = self.bind_many(decl.meta, decl.scope)
            targets, retention = DEFAULT_TARGETS, "CLASS"
            for use in uses:
                if use.name == TARGET:
                    values = dict(use.arguments)["value"].payload
                    targets = frozenset(value.payload[1] for value in values)
                    if len(targets) != len(values):
                        decl.token.annotation_error("duplicate annotation target")
                if use.name == RETENTION:
                    retention = dict(use.arguments)["value"].payload[1]
            if retention not in ("SOURCE", "CLASS", "RUNTIME"):
                gap(decl.token, "invalid standard annotation retention policy")
            self.annotations[name] = Declaration(name, self.elements[name], targets, retention, uses)
        # Cycles are valid (Documented annotates itself); check actual target
        # applicability only when all declaration metadata is available.
        for annotation in self.annotations.values():
            for use in annotation.meta:
                self.require_target(use, "ANNOTATION_TYPE")

    def accessible(self, name, scope, token):
        if name != STRING:
            decl = self.raw[name]
            if not decl.public and decl.scope.package != scope.package:
                token.annotation_error("annotation or element enum is not accessible: " + name)
            # A nested public enum is not accessible through a hidden owner.
            owner = decl.scope.owner
            if decl.constants is not None and owner and owner != name and owner in self.raw:
                self.accessible(owner, scope, token)
        return name

    def resolve(self, spelling, scope, token):
        if spelling == STRING or spelling in self.raw and "." in spelling:
            return self.accessible(spelling, scope, token)
        head, dot, tail = spelling.partition(".")
        def suffix(name):
            return joined(name, tail) if dot else name
        lexical = scope.owner
        while lexical and lexical != scope.package:
            candidate = suffix(joined(lexical, head))
            if candidate in self.raw:
                return self.accessible(candidate, scope, token)
            lexical = lexical.rpartition(".")[0]
        explicit = {suffix(name) for name in scope.imports
                    if not name.endswith(".*") and name.rsplit(".", 1)[-1] == head}
        if len(explicit) > 1:
            token.annotation_error("ambiguous single-type annotation import: " + head)
        if explicit:
            candidate = next(iter(explicit))
            if candidate in self.raw or candidate == STRING:
                return self.accessible(candidate, scope, token)
            gap(token, "annotation or element type requires the actual supplied declaration: " + candidate)
        local = suffix(joined(scope.package, head))
        if local in self.raw:
            return self.accessible(local, scope, token)
        candidates = {suffix(joined("java.lang", head))}
        candidates.update(suffix(joined(name[:-2], head)) for name in scope.imports if name.endswith(".*"))
        candidates = {name for name in candidates if name == STRING or name in self.raw}
        if len(candidates) > 1:
            token.annotation_error("ambiguous on-demand annotation type: " + spelling)
        if candidates:
            return self.accessible(next(iter(candidates)), scope, token)
        gap(token, "annotation or element type requires the actual supplied declaration: " + spelling)

    def element(self, decl, item):
        dtype = self.resolve(item.type_name, decl.scope, item.token)
        if dtype != STRING and self.raw[dtype].constants is None:
            gap(item.token, "annotation-valued elements require the nested annotation value domain")
        default = None if item.default is None else self.value(item.default, dtype, item.array,
                                                               decl.scope, item.token)
        return Element(item.token.text, dtype, item.array, default)

    def value(self, raw, dtype, array, scope, token):
        if array:
            values = raw.payload if raw.kind == "array" else (raw,)
            return Value("array", tuple(self.value(value, dtype, False, scope, token) for value in values))
        if dtype == STRING:
            if raw.kind != "string":
                token.annotation_error("annotation String element requires a String constant")
            return raw
        if raw.kind != "name":
            token.annotation_error("annotation enum element requires an enum constant")
        owner, dot, constant = raw.payload.rpartition(".")
        if dot:
            enum = self.resolve(owner, scope, token)
        else:
            explicit, demand = set(), set()
            for name in scope.static_imports:
                prefix, _, member = name.rpartition(".")
                if member == constant:
                    explicit.add(prefix)
                elif member == "*" and prefix in self.raw and constant in (self.raw[prefix].constants or ()):
                    demand.add(prefix)
            candidates = explicit or demand
            if len(candidates) != 1:
                token.annotation_error("annotation enum constant requires an unambiguous actual static import")
            enum = next(iter(candidates))
            if enum not in self.raw:
                gap(token, "annotation static import requires the actual enum declaration: " + enum)
            self.accessible(enum, scope, token)
        if enum != dtype or constant not in self.raw[dtype].constants:
            token.annotation_error("annotation enum constant is not a member of " + dtype)
        return Value("enum", (enum, constant))

    def bind(self, raw, scope):
        name = self.resolve(raw.name, scope, raw.token)
        if name not in self.elements:
            raw.token.annotation_error("annotation use requires an annotation interface: " + name)
        args = {}
        elements = {item.name: item for item in self.elements[name]}
        for key, value in raw.arguments:
            if key in args or key not in elements:
                raw.token.annotation_error("duplicate or unknown annotation element: " + key)
            element = elements[key]
            args[key] = self.value(value, element.type_name, element.array, scope, raw.token)
        for element in elements.values():
            if element.name not in args:
                if element.default is None:
                    raw.token.annotation_error("missing annotation element: " + element.name)
                args[element.name] = element.default
        return Use(raw.token, name, tuple(sorted(args.items())))

    def bind_many(self, raw, scope):
        bound = []
        for use in raw:
            item = self.bind(use, scope)
            if any(old.name == item.name for old in bound):
                raw_use_error(item, "annotation interface " + item.name + " is not repeatable")
            bound.append(item)
        return tuple(bound)

    def require_target(self, use, target):
        targets = self.annotations[use.name].targets
        if target not in targets and not (target == "ANNOTATION_TYPE" and "TYPE" in targets):
            raw_use_error(use, "annotation interface " + use.name + " is not applicable to " + target)

    def runtime_annotations(self, uses):
        return tuple(use for use in uses if self.annotations[use.name].retention == "RUNTIME")

    def has_runtime_meta(self, name, expected):
        """Cycle-safe identity query, not a test discoverer or reflection API."""
        seen, todo = set(), [name]
        while todo:
            current = todo.pop()
            if current in seen:
                continue
            seen.add(current)
            declaration = self.annotations[current]
            if declaration.retention != "RUNTIME":
                continue
            if current == expected:
                return True
            todo.extend(use.name for use in declaration.meta)
        return False


def raw_use_error(use, message):
    use.token.annotation_error(message)


class MemberParser(ObjectParser):
    """Collect annotations from actual ordinary class/method syntax, not text matches."""
    qualified = Cursor.qualified
    raw_value = Cursor.raw_value

    def __init__(self, text, filename, registry):
        super().__init__(text, filename)
        self.registry = registry
        self.metadata_scope = Cursor(text, filename).header()
        self.metadata_members = []
        self.metadata_owner = ""

    def annotation(self):
        raw = Cursor.raw_annotation(self)
        unit = self.metadata_scope
        use = self.registry.bind(raw, Scope(unit.package, unit.imports, unit.static_imports, self.metadata_owner))
        return ("Override" if use.name == OVERRIDE else use.name), use

    def check_annotations(self, kind):
        for use in self.annotations.values():
            target = {"a class": "TYPE", "a method": "METHOD", "a constructor": "CONSTRUCTOR",
                      "a field": "FIELD"}.get(kind)
            if target is None:
                use.annotation_error("annotation interface is not applicable to " + kind)
            self.registry.require_target(use, target)
            if target not in ("TYPE", "METHOD", "CONSTRUCTOR"):
                gap(use.token, "this ordinary metadata stage retains only class, method and constructor annotations")

    def retain(self, owner, name, descriptor, target, uses):
        # Retain *all* checked uses, with runtime projection separately available.
        if uses:
            self.metadata_members.append(MemberMetadata(owner, name, descriptor, target, uses))

    def class_declaration(self, mods, package, imports, static_imports, *, enclosing=None, enclosing_names=()):
        uses = tuple(self.annotations.values())
        prior = self.metadata_owner
        self.check_annotations("a class")
        self.metadata_owner = joined(prior or package.replace("/", "."), self.peek(1).text)
        try:
            program = super().class_declaration(mods, package, imports, static_imports,
                                                enclosing=enclosing, enclosing_names=enclosing_names)
        finally:
            self.metadata_owner = prior
        self.retain(program.name, program.token.text, "", "TYPE", uses)
        return program

    def method_rest(self, program, name, result, mods, override, *, constructor=False, type_parameters=()):
        uses = tuple(self.annotations.values())
        self.check_annotations("a constructor" if constructor else "a method")
        method = super().method_rest(program, name, result, mods, override.token if override else None,
                                     constructor=constructor, type_parameters=type_parameters)
        if uses:
            if not isinstance(method.result, str) or method.result not in PRIMITIVES | {"void"} or any(
                    not isinstance(dtype, str) or dtype not in PRIMITIVES for dtype in method.parameter_types):
                gap(uses[0].token, "reference signature metadata requires checked nominal descriptors")
            self.retain(method.owner, "<init>" if constructor else method.token.text, method.descriptor,
                        "CONSTRUCTOR" if constructor else "METHOD", uses)
        return method


def analyze_annotation_metadata(declarations, *, standard_sources, ordinary_sources=None):
    """Source-only checked annotation records with deterministic member keys.

    Standard sources are explicitly supplied declaration bytes, not a host JDK.
    Ordinary sources are parsed by the owned object grammar; ordinary typecheck,
    field metadata, executable emission and reflection remain outside
    this stage. No source is rewritten and the ordinary compiler is unchanged.
    """
    registry = Registry(declarations, standard_sources)
    retained = []
    owners = set()
    for filename, text in inputs({} if ordinary_sources is None else ordinary_sources):
        parser = MemberParser(text, filename, registry)
        todo = list(parser.parse_unit())
        while todo:
            program = todo.pop()
            if program.name in owners:
                program.token.annotation_error("duplicate ordinary metadata declaration")
            owners.add(program.name)
            # Do not resolve annotation uses against an incomplete nominal
            # namespace when ordinary class names could shadow annotation names.
            if any(name.rsplit(".", 1)[-1] == program.simple_name for name in registry.raw):
                gap(program.token, "annotation resolution shadowed by an ordinary type needs the complete nominal project")
            todo.extend(program.member_classes)
        retained.extend(parser.metadata_members)
    keys = [(row.owner, row.name, row.descriptor, row.target) for row in retained]
    if len(keys) != len(set(keys)):
        raise JavaError("duplicate ordinary annotation metadata member")
    return registry, tuple(sorted(retained, key=lambda row: (row.owner, row.name, row.descriptor, row.target)))


class ProductionAnnotationParser(ObjectParser):
    """Retain raw uses on real source declarations, bind only in ObjectProject.

    The normal parser still owns method bodies and explicit capability errors.
    There is no annotation-specific method body, class source rewrite, or
    implicit JUnit declaration.
    """
    qualified = Cursor.qualified
    raw_value = Cursor.raw_value

    def annotation(self):
        occurrence = Cursor.raw_annotation(self)
        return occurrence.name, occurrence

    def check_annotations(self, kind):
        if kind not in ("a class", "a method", "a constructor") and self.annotations:
            gap(next(iter(self.annotations.values())).token,
                "production annotation metadata currently admits only ordinary types, methods and constructors")

    def class_declaration(self, mods, package, imports, static_imports, *, enclosing=None, enclosing_names=()):
        uses = tuple(self.annotations.values())
        self.check_annotations("a class")
        program = super().class_declaration(mods, package, imports, static_imports,
                                            enclosing=enclosing, enclosing_names=enclosing_names)
        program.annotation_uses = uses
        return program

    def method_rest(self, program, name, result, mods, override, *, constructor=False, type_parameters=()):
        uses = tuple(self.annotations.values())
        self.check_annotations("a constructor" if constructor else "a method")
        # An annotation spelled Override is not necessarily java.lang.Override.
        # Only the nominally resolved use in Project sets method.override.
        method = super().method_rest(program, name, result, mods, None, constructor=constructor, type_parameters=type_parameters)
        method.annotation_uses = uses
        return method


def project_scope(program):
    def names(rows):
        return tuple(".".join(token.text for token in row) for row in rows)
    return Scope(program.package.replace("/", "."), names(program.imports),
                 names(program.static_imports), program.source_name.replace("/", "."))


def require_production_standard_sources(sources):
    import hashlib
    if any(hashlib.sha256(text.encode("utf-8")).hexdigest() not in PRODUCTION_STANDARD_SHA256
           for text in sources.values()):
        raise UnsupportedJava("production standard meta-annotations require the pinned actual OpenJDK source definitions",
                              code="java.unsupported.annotations")


def require_closed_namespace(registry, project):
    """No ordinary/metadata nominal identity may be silently shadowed.

    The current integration reserves the supplied annotation simple names
    against ordinary/owned class simple names, conservatively rejecting mixed
    shadowing until the full inherited-member-type annotation lookup is owned.
    Distinct annotation declarations may have the same simple name; normal
    import/qualified resolution and ambiguity checks still apply to them.
    """
    from .object_library import LIBRARY
    ordinary_names = set(project.canonical_classes)
    ordinary_names.update(LIBRARY)
    top_names = {item.name for item in project.top_levels}
    metadata_names = {name.replace(".", "/") for name in registry.raw}
    metadata_top = {name.replace(".", "/") for name, decl in registry.raw.items()
                    if decl.scope.owner == name or not decl.scope.owner}
    for name in ordinary_names & metadata_names:
        raise JavaError("duplicate ordinary/annotation nominal declaration " + name)
    for left in top_names:
        for right in metadata_top:
            if left.startswith(right + "/") or right.startswith(left + "/"):
                raise JavaError("source type/package identity conflicts with annotation declaration")
    reserved = {piece for name in registry.raw for piece in (name.rsplit(".", 1)[-1], name.split(".", 1)[0])}
    overlap = {name.rsplit("/", 1)[-1] for name in ordinary_names} & reserved
    if overlap:
        raise UnsupportedJava("ordinary type shadows an annotation nominal name: " + ", ".join(sorted(overlap)),
                              code="java.unsupported.annotations")


def bind_project_annotations(registry, project):
    """Attach canonical uses to actual classes/methods/constructors before class checks."""
    for program in project.user_programs:
        scope = project_scope(program)
        program.annotations = registry.bind_many(program.annotation_uses, scope)
        for use in program.annotations:
            registry.require_target(use, "TYPE")
        for method in (*program.methods, *program.constructors):
            method.annotations = registry.bind_many(method.annotation_uses, scope)
            for use in method.annotations:
                registry.require_target(use, "CONSTRUCTOR" if method.is_constructor else "METHOD")
                if use.name == OVERRIDE:
                    if "static" in method.modifiers:
                        use.annotation_error("method does not override or implement a method from a supertype")
                    method.override = use.token


def metadata_runtime_gap(token):
    gap(token, "annotation-instance and metadata-only enum runtime values require the reflection/object domain")


def source_annotation_bytes(registry, project, compilation):
    """Deterministic checked declaration/member descriptors, tied to emitted symbols.

    SOURCE occurrences remain on the checked AST but are not serialized.
    CLASS and RUNTIME retention stay distinct in the object payload.
    No metadata record manufactures a class object or a callable test runner.
    """
    import hashlib
    import json
    from .artifact import method_symbol, method_body_symbol
    from .source_object_project import method_key
    from pcc.ir.compat import ir

    def value(item):
        if item.kind == "array":
            return {"kind":"array","values":[value(child) for child in item.payload]}
        return {"kind":item.kind,"value":item.payload}

    def uses(items):
        return [
            {"type":use.name,"retention":registry.annotations[use.name].retention,
             "arguments":[[name,value(item)] for name,item in use.arguments]}
            for use in items if registry.annotations[use.name].retention != "SOURCE"
        ]

    declarations = []
    for name, decl in sorted(registry.annotations.items()):
        declarations.append({"type":name,"source_sha256":registry.source_hashes[name],
                             "retention":decl.retention,"targets":sorted(decl.targets),
                             "elements":[{"name":item.name,"type":item.type_name,"array":item.array,
                                          "default":None if item.default is None else value(item.default)}
                                         for item in decl.elements],
                             "meta":uses(decl.meta)})
    members = []
    actual = set(compilation.emitted_class_methods)
    for program in project.user_programs:
        retained = uses(program.annotations)
        if retained:
            members.append({"owner":program.name,"target":"TYPE","name":program.simple_name,
                            "descriptor":"L"+program.name+";","symbol":None,"body_symbol":None,
                            "modifiers":sorted(program.modifiers),"annotations":retained})
        for method in (*program.methods, *program.constructors):
            retained = uses(method.annotations)
            if not retained:
                continue
            identity = method_key(method)
            symbol, body = None, None
            if method.body is not None:
                symbol, body = method_symbol(*identity), method_body_symbol(*identity)
                if identity not in actual or symbol not in compilation.module.globals or body not in compilation.module.globals:
                    raise AssertionError("retained annotation is not an actual emitted source member")
            members.append({"owner":identity[0],"target":"CONSTRUCTOR" if method.is_constructor else "METHOD",
                            "name":identity[1],
                            "descriptor":identity[2],"symbol":symbol,"body_symbol":body,
                            "modifiers":sorted(method.modifiers),"annotations":retained})
    members.sort(key=lambda row:(row["owner"],row["target"],row["name"],row["descriptor"]))
    enums = [{"type":name,"source_sha256":registry.source_hashes[name],"constants":list(decl.constants)}
             for name,decl in sorted(registry.raw.items()) if decl.constants is not None]
    payload = json.dumps({"schema":"pcc.java.annotation.metadata.v1","declarations":declarations,
                          "enums":enums,"members":members},sort_keys=True,separators=(",",":"),ensure_ascii=True).encode("ascii")
    # Fixed schema prefix/length is carried with the exact immutable payload.
    # A public content-addressed global survives object emission; no runtime
    # loads this table until annotation-object/reflection support exists.
    name = "__pcc_java_annotations_v1_" + hashlib.sha256(payload).hexdigest()
    data = b"PCCJANN1" + len(payload).to_bytes(8,"little") + payload
    shape = ir.ArrayType(ir.IntType(8),len(data))
    storage = ir.GlobalVariable(compilation.module,shape,name)
    storage.global_constant = True
    storage.initializer = ir.Constant(shape,bytearray(data))
    return name, data
