"""Names, headers, members and class checks of the native object lane.

Supplied classes are declared eagerly. An owned java.* definition is parsed
when a name first resolves to it, so a program carries only the definitions it
reaches. There is no classpath, class file, reflection or host JDK lookup, and
an unknown java.* name is an explicit gap, never an invented declaration.
"""
from .diagnostics import JavaError, UnsupportedJava
from .object_library import INTRINSICS, LIBRARY
from .source_member_types import StaticMemberTypes
from .source_object_syntax import ObjectParser
from .source_object_types import (
    MemberTable, OBJECT, ObjectHierarchy, STRING, WildcardType, array_of, erased, is_class, is_reference,
)
from .source_syntax import Node, SourceMethod
from .source_types import (
    ArrayType, ClassType, GenericClassType, NamedType, ObjectArrayType, TypeVariable, Wildcard, descriptor,
)


ACCESS_RANK = {"private": 0, "": 1, "protected": 2, "public": 3}


def access(modifiers):
    return next((name for name in ("private", "protected", "public") if name in modifiers), "")


class ObjectProject(ObjectHierarchy, StaticMemberTypes):
    def __init__(self, programs, annotation_registry=None):
        self.annotation_registry = annotation_registry
        self.annotation_imports = {}
        self.headers = {}
        self.tables = {}
        self.imports, self.static_types = {}, {}
        self.demand_imports = {}  # unit -> packages (names) and classes of `import p.*;`
        self.static_imports = {}
        self.library = set()
        self.constants = {}
        self.synthetic = set()    # classes of lambda expressions
        self.initialized = {}     # class -> whether its initialization runs code
        self.analysis = None
        for program in programs:
            if program.name.startswith("java/"):
                program.token.error("a supplied java.* class cannot replace the owned definitions of the object lane",
                                    code="java.unsupported.bootstrap-object")
        self.initialize_member_types(programs)
        self.user_programs = self.programs
        if annotation_registry is not None:
            from .source_annotation_metadata import require_closed_namespace
            require_closed_namespace(annotation_registry, self)
        for program in self.top_levels:
            self.resolve_imports(program)
        if annotation_registry is not None:
            from .source_annotation_metadata import bind_project_annotations
            bind_project_annotations(annotation_registry, self)
        for program in self.user_programs:
            self.resolve_header(program)
        for program in self.user_programs:
            self.members(program)
        for program in self.top_levels:
            self.resolve_static_imports(program)
        for program in self.user_programs:
            self.check_class(program)

    # Class lookup --------------------------------------------------------

    def program_of(self, name):
        program = self.classes.get(name)
        if program is None:
            self.load(name.split("$", 1)[0])
            program = self.classes[name]
        return program

    def load(self, name):
        """Parse and register one owned java.* unit."""
        if name in self.library:
            return
        self.library.add(name)
        for program in ObjectParser(LIBRARY[name], name + ".java", trusted=True).parse_unit():
            self.register_library(program)
            self.resolve_imports(program)

    def register_library(self, program):
        self.classes[program.name] = program
        self.canonical_classes[program.source_name] = program
        self.member_types[program.name] = {member.simple_name: member for member in program.member_classes}
        for member in program.member_classes:
            self.register_library(member)

    def is_library(self, program):
        return program.name.split("$", 1)[0] in self.library

    def find(self, canonical):
        """The class of a canonical name (package/Outer/Inner), or None."""
        program = self.canonical_classes.get(canonical)
        if program is None:
            pieces = canonical.split("/")
            for end in range(len(pieces), 0, -1):
                if "/".join(pieces[:end]) in LIBRARY:
                    self.load("/".join(pieces[:end]))
                    return self.canonical_classes.get(canonical)
        return program

    def resolve_imports(self, program):
        imported = {}
        self.imports[program.name] = imported
        metadata = self.annotation_imports[program.name] = {}
        demand = self.demand_imports[program.name] = []
        for tokens in program.imports:
            if tokens[-1].text == "*":
                demand.append(self.demand_source(program, tokens[:-1]))
                continue
            name = "/".join(token.text for token in tokens)
            simple = tokens[-1].text
            canonical = name.replace("/", ".")
            registry = self.annotation_registry
            if registry is not None and canonical in registry.raw:
                from .source_annotation_metadata import project_scope
                declaration = registry.raw[canonical]
                if not declaration.scope.package:
                    tokens[0].error("cannot import an annotation type from the unnamed package")
                registry.accessible(canonical, project_scope(program), tokens[0])
                if simple in imported or simple in metadata and metadata[simple] != canonical:
                    tokens[-1].error("conflicting single-type annotation import " + simple)
                metadata[simple] = canonical
                continue
            target = self.find(name)
            if target is None:
                raise UnsupportedJava("source-project dependency resolution requires supplied source for "
                                      + name.replace("/", "."), code="java.unsupported.source-dependency")
            if not target.package:
                tokens[0].error("cannot import a type from the unnamed package")
            self.require_class_access(program, target, tokens[0], import_context=True)
            simple = tokens[-1].text
            if (simple in metadata or simple in imported and imported[simple] is not target or
                    simple == program.simple_name and target is not program):
                tokens[-1].error("conflicting single-type import " + simple)
            imported[simple] = target

    def demand_source(self, program, tokens):
        """JLS 7.5.2: the class or the package whose types are imported at use."""
        name = "/".join(token.text for token in tokens)
        target = self.find(name)
        if target is not None:
            if not target.package:
                tokens[0].error("cannot import a type from the unnamed package")
            self.require_class_access(program, target, tokens[0], import_context=True)
            return target
        registry = self.annotation_registry
        if registry is not None:
            canonical = name.replace("/", ".")
            if canonical in registry.raw:
                tokens[0].error("on-demand imports of annotation element member types require the next annotation domain",
                                code="java.unsupported.annotations")
            if any(decl.scope.package == canonical for decl in registry.raw.values()):
                return name
        if not any(item.package == name for item in self.programs) and not any(
                item.rpartition("/")[0] == name for item in LIBRARY):
            tokens[0].error("source-project dependency resolution requires supplied source for package "
                            + name.replace("/", "."), code="java.unsupported.source-dependency")
        return name

    def demand_types(self, unit, name):
        """The accessible types of this simple name that on-demand imports offer."""
        for source in self.demand_imports.get(unit.name, ()):
            if isinstance(source, str):
                found = self.find(source + "/" + name)
                if found is not None and ("public" in found.modifiers or found.package == unit.package):
                    yield found
            else:
                # Declared members only: unlike a static import, not inherited ones.
                found = self.member_types[source.name].get(name)
                if found is not None and self.member_accessible(unit, found, found.modifiers, import_context=True):
                    yield found

    def resolve_static_imports(self, program):
        """JLS 7.5.3/7.5.4: retain the named owner; members are looked up at use."""
        single, demand = {}, []
        for tokens in program.static_imports:
            name = "/".join(token.text for token in tokens[:-1])
            if self.annotation_registry is not None and name.replace("/", ".") in self.annotation_registry.raw:
                tokens[0].error("ordinary static imports of metadata-only annotation/enum types require their runtime domain",
                                code="java.unsupported.annotations")
            target = self.find(name)
            if target is None:
                tokens[0].error("static import requires supplied source for " + name.replace("/", "."),
                                code="java.unsupported.source-dependency")
            if not target.package:
                tokens[0].error("cannot import a static member from the unnamed package")
            self.require_class_access(program, target, tokens[0], import_context=True)
            if tokens[-1].text == "*":
                demand.append(target)
                continue
            simple = tokens[-1].text
            member = self.member_type(target, simple)
            if member is not None and not self.member_accessible(program, member, member.modifiers, import_context=True):
                member = None
            found = self.find_field(ClassType(target.name), simple)
            field = found is not None and self.importable(program, found[0])
            methods = any(self.importable(program, method) for method, _ in self.member_methods(
                ClassType(target.name), simple))
            if member is None and not field and not methods:
                tokens[-1].error("no accessible static member for single-static import "
                                 + target.source_name.replace("/", ".") + "." + simple)
            if member is not None:
                previous = self.imports[program.name].get(simple)
                if previous is not None and previous is not member:
                    tokens[-1].error("conflicting single-static type import " + simple)
                self.imports[program.name][simple] = member
            if not any(target is other for other in single.setdefault(simple, [])):
                single[simple].append(target)
        self.static_imports[program.name] = (single, demand)

    def importable(self, program, member):
        """An import is outside every class body: no private or inherited access."""
        return "static" in member.modifiers and ("public" in member.modifiers or (
            "private" not in member.modifiers and self.program_of(member.owner).package == program.package))

    def member_type(self, owner, name):
        """A declared or inherited member type (JLS 8.5)."""
        found = self.member_types[owner.name].get(name)
        if found is not None:
            return found
        if self.headers.get(owner.name) != "active":
            self.resolve_header(owner)
        for parent in (owner.superclass, *owner.interfaces):
            if is_class(parent):
                found = self.member_type(self.program_of(parent.class_name), name)
                if found is not None and "private" not in found.modifiers:
                    return found
        return None

    def visible_simple_type(self, caller, name, token=None):
        for owner in self.lexical_classes(caller):
            if owner.simple_name == name:
                return owner
            member = self.member_type(owner, name)
            if member is not None:
                return member
        unit = self.nest_root(caller)
        imported = self.imports[unit.name].get(name)
        if imported is not None:
            return imported
        registry = self.annotation_registry
        if registry is not None:
            from .source_annotation_metadata import metadata_runtime_gap
            if name in self.annotation_imports[unit.name]:
                metadata_runtime_gap(token or caller.token)
            local = (unit.package + "/" + name if unit.package else name).replace("/", ".")
            if local in registry.raw:
                metadata_runtime_gap(token or caller.token)
        same_package = self.find(unit.package + "/" + name if unit.package else name)
        if same_package is not None:
            return same_package
        types = []
        for owner in self.static_imports.get(unit.name, ({}, ()))[1]:
            member = self.member_type(owner, name)
            if member is not None and not any(member is other for other in types):
                types.append(member)
        for found in self.demand_types(unit, name):
            if not any(found is other for other in types):
                types.append(found)
        implicit = self.find("java/lang/" + name)
        if implicit is not None and "public" in implicit.modifiers and not any(
                implicit is other for other in types):
            types.append(implicit)
        if registry is not None:
            candidates = ["java.lang." + name]
            candidates.extend(source.replace("/", ".") + "." + name for source in self.demand_imports[unit.name]
                              if isinstance(source, str))
            if any(candidate in registry.raw and registry.raw[candidate].public for candidate in candidates):
                from .source_annotation_metadata import metadata_runtime_gap
                metadata_runtime_gap(token or caller.token)
        if len(types) > 1:
            (token or caller.token).error("ambiguous on-demand imported type " + name)
        return types[0] if types else None

    def type_prefix(self, caller, parts, token):
        """The class named by the longest prefix JLS 6.5.2 gives, and its length."""
        target = self.visible_simple_type(caller, parts[0], token)
        used = 1
        if target is None:
            for end in range(2, len(parts) + 1):
                if self.annotation_registry is not None and ".".join(parts[:end]) in self.annotation_registry.raw:
                    from .source_annotation_metadata import metadata_runtime_gap
                    metadata_runtime_gap(token)
                target = self.find("/".join(parts[:end]))
                if target is not None:
                    used = end
                    break
            else:
                return None, 0
        self.require_class_access(caller, target, token)
        while used < len(parts):
            member = self.member_type(target, parts[used])
            if member is None:
                break
            target = member
            self.require_class_access(caller, target, token)
            used += 1
        return target, used

    # Types ---------------------------------------------------------------

    def resolve_type(self, caller, dtype, *, raw=False, static=False, method=None):
        """Bind one parsed type; `raw` admits an erased name (instanceof, creation)."""
        if isinstance(dtype, (str, ArrayType)):
            return dtype
        if isinstance(dtype, ObjectArrayType):
            component = self.resolve_type(caller, dtype.component, raw=raw, static=static, method=method)
            return array_of(component)
        if isinstance(dtype, Wildcard):
            bound = self.resolve_type(caller, dtype.bound, static=static, method=method) if dtype.bound is not None else None
            return WildcardType(dtype.kind, bound)
        if not isinstance(dtype, NamedType):
            return dtype
        token, parts = dtype.tokens[0], [item.text for item in dtype.tokens]
        if len(parts) == 1:
            # Method variables shadow class variables. A static method may
            # mention its own variables but not those of its enclosing class.
            for variable in method.type_variables if method is not None else ():
                if variable.name == parts[0]:
                    if dtype.arguments:
                        token.error("a type variable cannot have type arguments")
                    return variable
            for variable in self.variables(caller):
                if variable.name == parts[0]:
                    if static:
                        token.error("a static declaration cannot use the class type parameter " + parts[0])
                    if dtype.arguments:
                        token.error("a type variable cannot have type arguments")
                    return variable
        target, used = self.type_prefix(caller, parts, token)
        if target is None:
            token.error("type " + ".".join(parts) + " is neither supplied nor an owned java.* definition",
                        code="java.unsupported.implicit-type-metadata")
        if used != len(parts):
            token.error("unresolved source member type " + parts[used])
        count = len(target.type_parameters)
        if not dtype.arguments:
            if count and not raw:
                token.error("raw type " + str(ClassType(target.name)) + " requires unchecked conversion",
                            code="java.unsupported.generic-declarations")
            return ClassType(target.name)
        if len(dtype.arguments) != count:
            token.error("wrong number of type arguments for " + str(ClassType(target.name)))
        return GenericClassType(target.name, tuple(
            self.resolve_type(caller, item, static=static, method=method) for item in dtype.arguments))

    def resolve_header(self, program):
        """JLS 8.1.4/8.1.5/9.1.3, with cycle detection over the whole hierarchy."""
        state = self.headers.get(program.name)
        if state == "done":
            return
        if state == "active":
            program.token.error("cyclic inheritance involving " + str(ClassType(program.name)))
        self.headers[program.name] = "active"
        # Supertype names resolve in the enclosing scope: this class's own
        # inherited member types are not visible in its header.
        scope = self.classes[program.enclosing_name] if program.enclosing_name else program
        if scope is not program:
            self.resolve_header(scope)
        parsed_super, parsed_interfaces = program.superclass, program.interfaces
        program.superclass, program.interfaces = None, ()

        def bind(dtype):
            for variable in self.variables(program):
                if [token.text for token in dtype.tokens] == [variable.name]:
                    dtype.tokens[0].error("a class cannot extend or implement a type variable")
            return self.resolve_supertype(program, dtype)

        superclass = bind(parsed_super) if parsed_super is not None else None
        interfaces = tuple(bind(item) for item in parsed_interfaces)
        for dtype, parsed, interface in ((superclass, parsed_super, False),
                                         *((item, parsed, True) for item, parsed in zip(interfaces, parsed_interfaces))):
            if dtype is None:
                continue
            target = self.program_of(dtype.class_name)
            if target.is_interface != interface:
                parsed.tokens[0].error(("interface" if interface else "class") + " expected here: " + str(dtype))
            if "final" in target.modifiers:
                parsed.tokens[0].error("cannot inherit from final " + str(dtype))
            if isinstance(dtype, GenericClassType) and any(isinstance(item, WildcardType) for item in dtype.arguments):
                parsed.tokens[0].error("a supertype cannot have wildcard type arguments")
            self.resolve_header(target)
        if len({item.class_name for item in interfaces}) != len(interfaces):
            program.token.error("repeated interface in a class declaration")
        if superclass is None and not program.is_interface and program.name != "java/lang/Object":
            superclass = OBJECT
        program.superclass, program.interfaces = superclass, interfaces
        self.headers[program.name] = "done"

    def resolve_supertype(self, program, dtype):
        # Type arguments may name this class or its parameters.
        return self.resolve_type(program, dtype)

    # Members -------------------------------------------------------------

    def members(self, program):
        table = self.tables.get(program.name)
        if table is not None:
            return table
        table = self.tables[program.name] = MemberTable()
        self.resolve_header(program)
        for field in program.fields:
            name = field.token.text
            if name in table.fields:
                field.token.error("duplicate field name " + name)
            field.dtype = self.resolve_type(program, field.dtype, static="static" in field.modifiers)
            table.fields[name] = field
        for ordinal, method in enumerate(program.methods):
            self.bind_method(program, method, ordinal=ordinal)
            others = table.methods.setdefault(method.token.text, [])
            for other in others:
                if [erased(item) for item in other.parameter_types] == [erased(item) for item in method.parameter_types]:
                    method.token.error("duplicate method signature (return type does not overload)")
            others.append(method)
        if not program.is_interface and not program.constructors:
            block = Node("block", program.token)
            program.constructors = (SourceMethod(
                program.token, "void", (), block, owner=program.name,
                modifiers=frozenset(program.modifiers & {"public", "protected", "private"}),
                is_constructor=True, implicit=True),)
        for constructor in program.constructors:
            self.bind_method(program, constructor)
            if any(other.parameter_types == constructor.parameter_types for other in table.constructors):
                constructor.token.error("duplicate constructor signature")
            table.constructors.append(constructor)
        return table

    def bind_method(self, program, method, *, ordinal=None):
        static = "static" in method.modifiers
        if method.type_parameters:
            if ordinal is None or not static or method.is_constructor:
                method.token.error("generic constructors and instance declarations require their own invocation rules",
                                   code="java.unsupported.generic-declarations")
            # This identity is tied to the declaration roster, before erasure.
            # '#' cannot occur in a Java class name.
            owner = program.name + "#method:" + str(ordinal) + ":" + method.token.text
            method.type_variables = tuple(TypeVariable(token.text, owner) for token in method.type_parameters)
        method.result = self.resolve_type(program, method.result, static=static, method=method)
        method.parameter_types = tuple(self.resolve_type(program, item, static=static, method=method)
                                       for item in method.parameter_types)
        method.throws = tuple(self.resolve_type(program, item, static=static, method=method)
                              for item in method.throws)
        if method.type_variables and method.is_varargs:
            self.check_generic_varargs_declaration(method)
        for dtype in method.throws:
            if not self.subtype(dtype, ClassType("java/lang/Throwable")):
                method.token.error("a throws clause requires Throwable types, got " + str(dtype))

    def constant_of(self, field):
        """The value of a constant variable (JLS 4.12.4), or None.

        String values are tuples of UTF-16 units. A self-referential
        initializer is not a constant expression, so a nested query of the
        field being evaluated answers None.
        """
        if ("final" not in field.modifiers or field.initializer is None
                or not (isinstance(field.dtype, str) or field.dtype == STRING)):
            return None
        key = (field.owner, field.token.text)
        if key not in self.constants:
            from .source_object_sema import constant_shape, probe_constant
            self.constants[key] = None
            if constant_shape(field.initializer):
                self.constants[key] = probe_constant(self, field)
        return self.constants[key]

    # Declaration checks --------------------------------------------------

    def is_checked(self, dtype):
        """JLS 11.1.1 checked exception classes."""
        return not (self.subtype(dtype, ClassType("java/lang/RuntimeException"))
                    or self.subtype(dtype, ClassType("java/lang/Error")))

    def check_class(self, program):
        view = self.own_type(program)
        if program.type_parameters and self.subtype(view, ClassType("java/lang/Throwable")):
            program.token.error("a generic class cannot extend java.lang.Throwable")
        seen = {}
        for owner in self.supertypes(view):
            if is_class(owner) and seen.setdefault(owner.class_name, owner) != owner:
                program.token.error("a class cannot inherit " + str(ClassType(owner.class_name))
                                    + " with different type arguments")
        for method in program.methods:
            self.check_overrides(program, method, view)
        if "abstract" in program.modifiers:
            return
        for owner in self.supertypes(view):
            for methods in self.members(self.program_of(owner.class_name)).methods.values():
                for method in methods:
                    if "abstract" not in method.modifiers:
                        continue
                    body = self.implementation(program, method)
                    if body is None or "abstract" in body.modifiers:
                        program.token.error(str(ClassType(program.name)) + " is not abstract and does not implement "
                                            + str(ClassType(owner.class_name)) + "." + method.token.text)
                    self.check_override(program, body, method, view)

    def check_overrides(self, program, method, view):
        overridden = False
        for owner in self.supertypes(view):
            declaring = self.program_of(owner.class_name)
            if declaring is program:
                continue
            for other in self.members(declaring).methods.get(method.token.text, ()):
                if (method.type_variables or other.type_variables) and self.inheritable(other, program):
                    method.token.error("generic method hiding or overriding requires generic signature adaptation",
                                       code="java.unsupported.generic-declarations")
                if not self.inheritable(other, program) or not self.same_signature(method, other, view):
                    if (self.inheritable(other, program)
                            and [erased(item) for item in method.parameter_types]
                            == [erased(item) for item in other.parameter_types]):
                        method.token.error("name clash: methods have the same erasure without overriding")
                    continue
                if program.is_interface and declaring.name == "java/lang/Object" and "public" not in other.modifiers:
                    continue
                if declaring.is_interface and "static" in other.modifiers:
                    continue
                overridden = True
                if "native" in other.modifiers and method_key(other) not in INTRINSICS:
                    method.token.error("overriding " + str(ClassType(declaring.name)) + "." + method.token.text
                                       + " requires an owned definition of its callers",
                                       code="java.unsupported.implicit-type-metadata")
                self.check_override(program, method, other, view)
        if method.override is not None and not overridden:
            for owner in self.supertypes(view):
                declaring = self.program_of(owner.class_name)
                if declaring is not program and self.is_library(declaring) and declaring.name != "java/lang/Object":
                    method.override.error("the owned definition of " + str(ClassType(declaring.name))
                                          + " does not declare " + method.token.text,
                                          code="java.unsupported.implicit-type-metadata")
            method.override.annotation_error("method does not override or implement a method from a supertype")

    def check_override(self, program, method, other, view):
        """JLS 8.4.8.3 requirements for one overriding or implementing pair."""
        token = method.token if method.owner == program.name else program.token
        where = str(ClassType(other.owner)) + "." + other.token.text
        if ("static" in method.modifiers) != ("static" in other.modifiers):
            token.error("static and instance methods cannot override each other: " + where)
        if "final" in other.modifiers:
            token.error("cannot override the final method " + where)
        if ACCESS_RANK[access(method.modifiers)] < ACCESS_RANK[access(other.modifiers)]:
            token.error("an overriding method cannot have weaker access: " + where)
        mine, theirs = self.applied(method, self.as_super(view, method.owner))[1], \
            self.applied(other, self.as_super(view, other.owner))[1]
        if mine != theirs and not (is_reference(mine) and is_reference(theirs)
                                   and (self.subtype(mine, theirs) or mine == erased(theirs))):
            token.error("incompatible overriding return type for " + where)
        for dtype in method.throws:
            if self.is_checked(dtype) and not any(self.subtype(dtype, item) for item in other.throws):
                token.error("an overriding method cannot throw the new checked exception " + str(dtype))

    def protected_access(self, caller, member):
        owner = self.program_of(member.owner)
        return owner.package == caller.package or any(
            self.subtype(self.own_type(item), ClassType(owner.name)) for item in self.lexical_classes(caller))

    def accessible(self, caller, member):
        owner = self.program_of(member.owner)
        if "private" in member.modifiers:
            return self.same_nest(caller, owner)
        if "public" in member.modifiers:
            return True
        if "protected" in member.modifiers:
            return self.protected_access(caller, member)
        return caller.package == owner.package

    def member_accessible(self, caller, target, modifiers, *, import_context=False):
        if "protected" in modifiers and not import_context and target.enclosing_name is not None:
            enclosing = self.classes[target.enclosing_name]
            if any(self.subtype(self.own_type(item), ClassType(enclosing.name)) for item in self.lexical_classes(caller)):
                return True
        return super().member_accessible(caller, target, modifiers, import_context=import_context)


def method_key(method):
    """(owner, name, erased descriptor), the identity of one emitted body."""
    name = "<init>" if method.is_constructor else method.token.text
    parameters = "".join(descriptor(erased(dtype)) for dtype in method.parameter_types)
    return method.owner, name, "(" + parameters + ")" + descriptor(erased(method.result))


def parse_object_units(sources):
    """Every top-level class of (filename, text) units in the object grammar."""
    programs = [program for name, text in sources for program in ObjectParser(text, name).parse_unit()]
    if not programs:
        raise JavaError("source project declares no class")
    return programs
