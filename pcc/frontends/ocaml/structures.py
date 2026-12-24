"""Structures, signatures and functors, and the program made of all definitions.

Modules exist only while a program is elaborated. A functor application
elaborates the body again, so its calls are as direct as any other. A
signature hides names and restricts types. It does not hide what an abstract
type stands for, so a program that breaks an abstraction is accepted.
"""
from pcc.frontends.inference import Constructed, Inference, Mismatch, Variable, replace
from pcc.frontends.source_tree import SourceError
from pcc.ir.functional import Global, Int, Lambda, Let, Make, Program, Text, Var
from pcc.ir.functional.matching import Any, Clause, Matching

from . import parse_source
from .evaluation import Expressions
from .externals import OPERATIONS
from .library import INTERNAL, SOURCE
from .types import (
    BOOL, BUILT_IN_TYPES, EXCEPTION, UNIT, Constructor, Functor, Scope, Signature, TypeDeclaration, TypeReader,
    Value, closed, list_of, lookup, path_of, type_name, unsupported,
)


class Elaborator(Expressions):
    exception_type = EXCEPTION

    def __init__(self):
        self.inference = Inference()
        self.types = TypeReader(self.inference)
        self.variables = {}
        self.definitions = []
        self.used = set()  # Names of global definitions.
        self.holes = []
        self.serial = 0
        self.path = ()

    # Names ---------------------------------------------------------------

    def qualified(self, name):
        return ".".join((*self.path, name)).encode()

    def global_name(self, name):
        name = full = ".".join((*self.path[1:], name))
        while full in self.used:
            self.serial += 1
            full = name + "/" + str(self.serial)
        self.used.add(full)
        return full

    def define(self, name, term):
        """The term for a new top-level value. A constant needs no definition."""
        if isinstance(term, (Int, Global)):
            return term
        full = self.global_name(name)
        self.definitions.append((full, term))
        return Global(full)

    # Structures ----------------------------------------------------------

    def structure(self, items, scope):
        """The module made of the items; `scope` holds what they can refer to."""
        visible, module = Scope(scope), Scope()
        for item in items:
            method = getattr(self, "item_" + item.kind, None)
            if method is None:
                raise unsupported(item, f"the item {item.kind.replace('_', ' ')}", item.kind.replace("_", "-"))
            self.variables = {}
            delta = Scope(visible)
            method(item, visible, delta)
            visible.add(delta)
            if item.kind != "open":
                module.add(delta)
        return module

    def item_value(self, node, scope, delta):
        if node.value == "rec":
            group, inner = self.recursive(node.children, scope, lambda name: Global(self.global_name(name)))
            made = [(variable, term) for variable, term in group if isinstance(term, Make)]
            self.definitions.extend((variable.name, term) for variable, term in group if not isinstance(term, Make))
            self.definitions.extend((variable.name, self.untied(term)) for variable, term in made)
            self.definitions.extend((None, step) for step in self.tie(made))
            delta.values.update(inner.values)
            return
        for binding in node.children:
            term, pattern, bound, schemes = self.binding(binding, scope)
            if getattr(pattern, "pattern", None).__class__ is Any:
                (name, _), = bound.found.items()
                if isinstance(term, Lambda):
                    term = Lambda(term.parameters, term.body, name)
                delta.values[name] = Value(schemes[name], self.define(name, term))
                continue
            failure = self.match_failure(binding.children[0])
            if not bound.found:
                # `let () = ...`, the usual main program.
                value = self.fresh("value")
                match = Matching(self.fresh).compile((value,), (Clause((pattern,), Int(0)),), failure)
                self.definitions.append((None, Let(value, term, match)))
                continue
            whole = self.define("value", term)
            for name, (variable, _) in bound.found.items():
                value = self.fresh("value")
                part = Let(value, whole, Matching(self.fresh).compile(
                    (value,), (Clause((pattern,), Var(variable)),), failure))
                delta.values[name] = Value(schemes[name], self.define(name, part))

    def item_eval(self, node, scope, delta):
        self.inference.enter()
        term, _ = self.infer(node.children[0], scope)
        self.inference.leave()
        self.definitions.append((None, term))

    def item_external(self, node, scope, delta):
        type_, name, *others = node.children
        operation = OPERATIONS.get(name.value.decode())
        if operation is None or others:
            raise unsupported(node, f"the external function {name.value.decode()}", "external")
        delta.values[node.value] = Value(closed(self.types.read(type_, scope, self.variables)), operation)

    def item_type(self, node, scope, delta):
        self.types.declare(node, delta)

    def item_exception(self, node, scope, delta):
        declaration = node.children[0]
        if declaration.kind == "constructor_alias":
            name, path = path_of(declaration.children[0])
            found = lookup(scope, "constructors", name, path, declaration, "constructor")[-1]
            delta.constructors[declaration.value] = [found]
            return
        name = declaration.value
        full = self.global_name("exception " + name) if self.path else "exception " + name
        self.definitions.append((full, Text(b"Stdlib.Exit" if full == "exception Exit" else self.qualified(name))))
        self.declare_exception(node, delta, Global(full))

    def declare_exception(self, node, scope, identity):
        declaration = node.children[0]
        if declaration.kind != "constructor_declaration":
            raise unsupported(declaration, "a local alias of an exception", "local-exception")
        arguments = self.types.arguments(declaration, scope, {})
        scope.constructors[declaration.value] = [
            Constructor(declaration.value, (), arguments, EXCEPTION, ("tag", 0), 0, identity)]

    # Modules -------------------------------------------------------------

    def item_open(self, node, scope, delta):
        delta.add(self.plain_module(node.children[0], scope))

    def item_include(self, node, scope, delta):
        delta.add(self.plain_module(node.children[0], scope))

    def item_module(self, node, scope, delta):
        path, self.path = self.path, (*self.path, node.value)
        module = self.module(node.children[0], scope)
        self.path = path
        delta.modules[node.value] = module

    def item_module_type(self, node, scope, delta):
        if not node.children:
            raise unsupported(node, "an abstract module type", "module-type")
        delta.signatures[node.value] = Signature(node.children[0], scope.snapshot())

    def plain_module(self, node, scope):
        module = self.module(node, scope)
        if not isinstance(module, Scope):
            raise SourceError(node.position, "this module is a functor, but a structure was expected")
        return module

    def module(self, node, scope):
        kind = node.kind
        if kind == "structure":
            variables = self.variables
            module = self.structure(node.children, scope)
            self.variables = variables
            return module
        if kind == "module_name":
            name, path = path_of(node)
            return lookup(scope, "modules", name, path, node, "module")
        if kind == "module_constraint":
            return self.restrict(self.plain_module(node.children[0], scope), node.children[1], scope)
        if kind == "functor":
            first, *rest = node.children
            body = rest[0] if len(rest) == 1 else type(node)("functor", node.position, None, rest)
            return Functor(first.value, first.children[0] if first.children else None, body, scope.snapshot(),
                           self.path)
        if kind == "module_apply":
            functor = self.module(node.children[0], scope)
            if not isinstance(functor, Functor) or functor.signature is None:
                raise SourceError(node.position, "this module does not take an argument")
            argument = self.restrict(self.plain_module(node.children[1], scope), functor.signature, functor.scope)
            inner = Scope(functor.scope)
            if functor.parameter is not None:
                inner.modules[functor.parameter] = argument
            return self.module(functor.body, inner)
        raise unsupported(node, f"the module expression {kind.replace('_', ' ')}", kind.replace("_", "-"))

    # Signatures ----------------------------------------------------------

    def signature_items(self, node, scope):
        """(items, the scope they were written in) of a module type."""
        if node.kind == "signature":
            return node.children, scope
        if node.kind == "module_type_name":
            name, path = path_of(node)
            found = lookup(scope, "signatures", name, path, node, "module type")
            return self.signature_items(found.node, found.scope)
        raise unsupported(node, "this module type", node.kind.replace("_", "-"))

    def restrict(self, module, node, scope):
        """The part of the module that the signature shows."""
        equations = ()
        while node.kind == "module_with":
            node, *more = node.children
            equations = (*more, *equations)
        items, written = self.signature_items(node, scope)
        inner, result = Scope(written), Scope()
        for item in items:
            self.restrict_item(item, module, inner, result)
        for item in equations:
            if item.kind != "with_type" or len(item.children) != 2:
                raise unsupported(item, "this constraint", item.kind.replace("_", "-"))
            name, path = path_of(item.children[0])
            declared = lookup(result, "types", name, path, item, "type")
            if declared.parameters:
                raise unsupported(item, "a constraint on a type with parameters", "with-type")
            actual = declared.manifest or Constructed(declared.name)
            self.unify(item, actual, self.types.read(item.children[1], scope, {}))
        return result

    def restrict_item(self, item, module, inner, result):
        missing = lambda what, name: SourceError(item.position, f"the {what} {name} is required but not provided")
        if item.kind == "include":
            items, written = self.signature_items(item.children[0], inner)
            nested = Scope(written)
            for child in items:
                self.restrict_item(child, module, nested, result)
            inner.add(nested)
        elif item.kind == "type":
            for declaration in item.children:
                name = declaration.value
                if name not in module.types:
                    raise missing("type", name)
                parameters = sum(child.kind == "type_param" for child in declaration.children)
                if parameters != len(module.types[name].parameters):
                    raise SourceError(declaration.position, f"the type {name} has another number of parameters")
                for scope in (inner, result):
                    scope.types[name] = module.types[name]
                body = declaration.children[-1] if len(declaration.children) > parameters else None
                table = {"constructors": "constructors", "record_type": "labels"}.get(body and body.kind)
                for child in body.children if table else ():
                    found = [entry for entry in getattr(module, table).get(child.value, ())]
                    if not found:
                        raise missing(table[:-1], child.value)
                    for scope in (inner, result):
                        getattr(scope, table).setdefault(child.value, []).append(found[-1])
        elif item.kind in ("val", "external"):
            if item.value not in module.values:
                raise missing("value", item.value)
            actual = module.values[item.value]
            declared = closed(self.types.read(item.children[0], inner, {}))
            # The declared variables become types of their own, which match nothing else.
            rigid = {variable: Constructed("'" + str(index)) for index, variable in enumerate(declared.variables)}
            try:
                self.inference.unify(self.inference.instantiate(actual.scheme), replace(declared.type, rigid))
            except Mismatch:
                raise SourceError(item.position, f"the value {item.value} has type {type_name(actual.scheme.type)}, "
                                  f"but the signature requires {type_name(declared.type)}") from None
            result.values[item.value] = Value(declared, actual.term)
        elif item.kind == "exception":
            name = item.children[0].value
            if name not in module.constructors:
                raise missing("exception", name)
            result.constructors[name] = inner.constructors[name] = [module.constructors[name][-1]]
        elif item.kind == "module_declaration":
            found = module.modules.get(item.value)
            if not isinstance(found, Scope):
                raise missing("module", item.value)
            result.modules[item.value] = inner.modules[item.value] = self.restrict(found, item.children[0], inner)
        else:
            raise unsupported(item, f"the signature item {item.kind.replace('_', ' ')}", item.kind.replace("_", "-"))


def without_attributes(node):
    """The compiler ignores an attribute that it does not know, and here none changes a result."""
    while node.kind == "attributed":
        node = node.children[0]
    children = [without_attributes(child) for child in node.children if child.kind != "floating_attribute"]
    return type(node)(node.kind, node.position, node.value, children)


def built_in_scope():
    scope, item = Scope(), Variable(-1)
    for name, count in BUILT_IN_TYPES.items():
        scope.types[name] = TypeDeclaration(name, tuple(Variable(-1) for _ in range(count)))
    for name, result, key, total in (("()", UNIT, 0, 1), ("false", BOOL, 0, 2), ("true", BOOL, 1, 2),
                                     ("[]", list_of(item), 0, 2)):
        scope.constructors[name] = [Constructor(name, (item,) if name == "[]" else (), (), result, ("int", key),
                                                total)]
    return scope


def elaborate(text, filename):
    """The program of one implementation file, together with the library it uses."""
    elaborator = Elaborator()
    scope = built_in_scope()
    library = elaborator.structure(parse_source(SOURCE, "stdlib.ml").children, scope)
    scope.add(library)
    for name in INTERNAL:
        scope.values.pop(name, None)
    scope.types.pop("format")
    scope.modules["Stdlib"] = scope.snapshot()
    name = filename.replace("\\", "/").rsplit("/", 1)[-1].split(".")[0]
    elaborator.path = (name[:1].upper() + name[1:],)
    elaborator.structure(without_attributes(parse_source(text, filename)).children, scope)
    elaborator.fill()
    # A program that uses Printexc also reports an uncaught exception with it.
    uncaught = "uncaught" if "Printexc" in text else "uncaught_plainly"
    return Program(tuple(elaborator.definitions), curried=True, uncaught=uncaught)
