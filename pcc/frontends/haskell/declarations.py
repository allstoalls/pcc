"""Data types, classes and instances of a module."""
import re

from ..inference import Constructed, Variable as TypeVariable, prune, replace, variables_of
from ..source_tree import Node, SourceError
from .core import (
    Abstraction, Apply, Binder, Choice, Deconstruct, Failure, Match, Named, Selection, String, Variable, Wildcard,
)
from .deriving import instance_text
from .evaluation import Expressions, apply
from .families import Families
from .generics import MODULE as GENERICS, generic, marked
from .names import ConstructorName, FieldName, Value
from .solving import size_of
from .types import (
    APPLICATION, Class, ConstructorInfo, DataType, Instance, Polymorphic, Synonym, applied, constant, default_type,
    function, functions, instantiated, is_quantified, spine, unsupported,
)


class Dictionary:
    """An instance's dictionary, for lowering."""

    def __init__(self, instance, parameters, methods, supers):
        self.instance, self.parameters, self.methods, self.supers = instance, parameters, methods, supers


class Declarations(Families, Expressions):
    def declare_types(self, nodes, scope, own):
        """Enter every type and class, then read what they contain."""
        data, classes, synonyms = [], [], []
        for node in nodes:
            if node.kind in ("data", "newtype", "type-synonym", "class"):
                head = next(item for item in node.children if item.kind == "head")
                name = self.module_name + "." + head.value
                kind = next((part.children[0] for part in node.children if part.kind == "kind"), None)
                parameters = tuple(self.outer_variable() for _ in range(len(head.children) + arrows(kind)))
                item = {"class": Class, "type-synonym": lambda *given: Synonym(*given, None)}.get(
                    node.kind, DataType)(name, parameters)
                if head.value in own.types:
                    raise SourceError(node.position, f"{head.value} is defined twice")
                own.types[head.value] = item
                if isinstance(item, DataType):
                    self.solver.data[name] = item
                scope.add("types", head.value, item)
                scope.add("types", self.module_name + "." + head.value, item)
                variables = dict(zip((binder.value for binder in head.children), parameters))
                (classes if node.kind == "class" else synonyms if node.kind == "type-synonym" else data).append(
                    (node, item, variables))
                if node.kind == "class":
                    item.names = tuple(variables)
                    self.associated_families(node, item, scope, own)
            elif node.kind in ("type-family", "data-family"):
                self.declare_family(node, scope, own)
            elif node.kind == "data-instance":
                raise unsupported(node, "a data family", "data-family")
            elif node.kind in ("splice-declaration", "foreign-export"):
                raise unsupported(node, f"the declaration form {node.kind}", node.kind)
        self.read_synonyms(synonyms, scope)
        for node, item, variables in classes:
            self.read_class(node, item, variables, scope, own)
        derived = []
        for node, item, variables in data:
            self.read_data(node, item, variables, scope, own)
            for part in node.children:
                if part.kind == "deriving":
                    via = next((other for other in part.children if other.kind == "via"), None)
                    derived += [(item, klass, part.value or via and "via", via, variables)
                                for klass in part.children if klass is not via]
        for node in nodes:
            if node.kind == "standalone-deriving":
                derived.append(self.standalone(node, scope))
        return derived

    def outer_variable(self):
        self.inference.enter()
        found = self.inference.fresh()
        self.inference.leave()
        return found

    def read_synonyms(self, items, scope):
        """A synonym may use one that is defined later."""
        waiting = {id(item): (node, item, variables) for node, item, variables in items}

        def read(node, item, variables):
            waiting.pop(id(item), None)
            pending = [node.children[-1]]
            while pending:
                part = pending.pop()
                if part.kind in ("con", "operator"):
                    found = scope.find("types", part.value)
                    for other in found if isinstance(found, list) else ():
                        if id(other) in waiting:
                            read(*waiting[id(other)])
                pending.extend(part.children)
            item.type = self.types.read(node.children[-1], scope, variables)
        for entry in items:
            if id(entry[1]) in waiting:
                read(*entry)

    # Data types ----------------------------------------------------------

    def read_data(self, node, data, variables, scope, own):
        self.strict_fields = node.kind == "data" and not self.extensions.isdisjoint(("Strict", "StrictData"))
        result = applied(constant(data.name), *data.parameters)
        fields = {}
        for part in node.children:
            if part.kind == "gadt-constructors":
                found = [info for item in part.children for info in self.read_general(item, data, result, scope)]
            elif part.kind == "constructors":
                found = [self.read_constructor(item, data, variables, result, scope) for item in part.children]
            else:
                continue
            for info in found:
                info.newtype = node.kind == "newtype"
                data.constructors.append(info)
                self.enter_value(own, scope, info.short, ConstructorName(info))
        constants = blocks = 0
        for index, info in enumerate(data.constructors):
            info.index = index
            if info.arity or info.context:
                info.key, blocks = ("tag", blocks), blocks + 1
            else:
                info.key, constants = ("int", constants), constants + 1
            for name, type_ in zip(info.fields, info.parameters):
                fields.setdefault(name, []).append((info, type_))
            if info.arity:
                names = tuple(self.fresh("field") for _ in info.context + info.parameters)
                from .core import Build
                self.define(info.name, Abstraction(names, Build(info, tuple(map(Variable, names)))))
        for name, uses in fields.items():
            self.field_selector(name, uses, data, result, scope, own, node)

    def read_constructor(self, node, data, variables, result, scope):
        existential, context, fields, strict, types, equalities = {}, (), [], [], [], []
        for item in node.children:
            if item.kind == "binders":
                existential = {binder.value: self.outer_variable() for binder in item.children}
        inside = {**variables, **existential}
        for item in node.children:
            if item.kind == "binders":
                continue
            if item.kind == "context":
                context = self.types.constraints(item, scope, inside, equalities)
                continue
            self.read_field(item, scope, inside, types, fields, strict)
        context, types, further = self.settled_fields(context, types, node)
        return ConstructorInfo(self.module_name + "." + node.value, data, 0, None,
                               (*data.parameters, *existential.values(), *further), context, tuple(types), result,
                               tuple(strict), tuple(fields), tuple(equalities), short=node.value,
                               fixity=self.fixities.get(node.value))

    def settled_fields(self, context, types, node):
        """(context, types, new variables) of a constructor whose fields may use type families."""
        further, known = [], []

        def fresh():
            further.append(self.outer_variable())
            return further[-1]
        types = [self.types.settled(item, fresh, known, node) for item in types]
        context = self.types.settled_context(context, fresh, known, node)
        return (*known, *context), types, further

    def read_field(self, item, scope, inside, types, fields, strict):
        names, written = [None], item
        if item.kind == "field-declaration":
            *names, written = item.children
            names = [name.value for name in names]
        for name in names:
            if name is not None:
                fields.append(name)
            types.append(self.types.read(written, scope, inside))
            bare = written
            while bare.kind in ("unpack", "no-unpack", "paren"):
                bare = bare.children[0]
            strict.append(bare.kind == "strict" or bare.kind != "lazy" and self.strict_fields)

    def read_general(self, node, data, result, scope):
        """Constructors with a written type. A result such as `T Int` is an equality of the parameter with Int."""
        *names, written = node.children
        explicit, contexts, body = self.types.opened(written)
        inside = {name: self.outer_variable() for name in explicit or self.types.names(written)}
        equalities, context, fields, strict, types = [], (), [], [], []
        for item in contexts:
            context += self.types.constraints(item, scope, inside, equalities)
        while body.kind == "function":
            item, body = body.children
            for part in item.children if item.kind == "fields" else (item,):
                self.read_field(part, scope, inside, types, fields, strict)
        arguments = spine(self.types.read(body, scope, inside))[1]
        if len(arguments) != len(data.parameters):
            raise SourceError(node.position, "the type of a constructor must be a use of the data type")
        chosen = {}
        for parameter, argument in zip(data.parameters, arguments):
            if isinstance(argument, TypeVariable) and argument not in chosen:
                chosen[argument] = parameter
            else:
                equalities.append((parameter, argument))
        change = lambda item: replace(item, chosen)
        context, types, further = self.settled_fields(context, types, node)
        variables = (*data.parameters, *(item for item in inside.values() if item not in chosen), *further)
        return [ConstructorInfo(
            self.module_name + "." + name.value, data, 0, None, variables,
            tuple((klass, tuple(map(change, given))) for klass, given in context), tuple(map(change, types)), result,
            tuple(strict), tuple(fields), tuple((change(left), change(right)) for left, right in equalities),
            short=name.value, fixity=self.fixities.get(name.value)) for name in names]

    def field_selector(self, name, uses, data, result, scope, own, node):
        subject, rows, variables, context, type_ = self.fresh("record"), [], list(data.parameters), (), uses[0][1]
        if is_quantified(type_):
            def fresh():
                variables.append(self.outer_variable())
                return variables[-1]
            context, type_ = instantiated(type_, fresh)
        dictionaries = tuple(self.fresh("dictionary") for _ in context)
        used = variables_of(type_)
        for klass, types in uses[0][0].context:
            if klass.family is not None and types[-1] in used:  # The field has this type.
                context, dictionaries = (*context, (klass, types)), (*dictionaries, self.fresh("dictionary"))
                variables.append(types[-1])
        passed = dictionaries[:sum(klass.family is None for klass, _ in context)]
        for info, _ in uses:
            found = self.fresh(name)
            patterns = tuple(Binder(found) if other == name else Wildcard() for other in info.fields)
            rows.append(((Deconstruct(info, tuple(self.fresh("dictionary") for _ in info.context), patterns),),
                         apply(Variable(found), tuple(map(Variable, passed)))))
        body = Choice(Match((Variable(subject),), tuple(rows)), Failure(f"No match in record selector {name}"))
        unique = self.module_name + "." + name
        self.define(unique, Abstraction((*dictionaries, subject), body))
        value = FieldName(unique, Polymorphic(tuple(variables), context, function(result, type_)),
                          constructors=tuple(info for info, _ in uses))
        self.enter_value(own, scope, name, value)

    def enter_value(self, own, scope, name, value):
        own.values[name] = value
        value.fixity = self.fixities.get(name)
        scope.add("values", name, value)
        scope.add("values", self.module_name + "." + name, value)

    # Classes -------------------------------------------------------------

    def read_class(self, node, klass, variables, scope, own):
        for part in node.children:
            if part.kind == "context":
                klass.supers = self.types.constraints(part, scope, variables)
                known = []
                self.types.settled_context(klass.supers, self.outer_variable, known, part)
                if known:
                    raise unsupported(part, "a type family in the context of a class", "class-context-family")
            elif part.kind == "dependencies":
                position = {name: index for index, name in enumerate(variables)}
                klass.dependencies = tuple(tuple(tuple(position[item.value] for item in side.children)
                                                 for side in item.children) for item in part.children)
        body = next((part.children for part in node.children if part.kind == "where"), ())
        klass.bodies = [item for item in body if item.kind in ("function", "pattern-binding")]
        for item in body:
            if item.kind == "type-instance":
                head = item.children[0]
                while head.kind in ("apply", "paren"):
                    head = head.children[0]
                family = scope.type(head.value, head)
                if family not in klass.families:
                    raise SourceError(item.position, f"{head.value} is not a type family of the class")
                klass.families[family] = item
        own_constraint = (klass, klass.parameters)
        for item in body:
            if item.kind == "default-signature":
                name, written = item.children
                klass.signatures[name.value] = self.types.signature(written, scope, variables)[0]
            if item.kind != "signature":
                continue
            *names, written = item.children
            for name in names:
                scheme, _ = self.types.signature(written, scope, variables)
                index = len(klass.order)
                klass.order.append(name.value)
                klass.methods[name.value] = index, scheme
                full = Polymorphic((*klass.parameters, *scheme.variables), (own_constraint, *scheme.context), scheme.type)
                self.enter_value(own, scope, name.value, Value(
                    self.module_name + "." + name.value, full, klass=klass, index=index))
        klass.scope = scope

    def class_defaults(self, klass):
        """The default methods, as functions of the dictionary."""
        given = {}
        for node in klass.bodies:
            if node.kind != "function" or node.value not in klass.methods:
                raise SourceError(node.position, "a default definition must define a method of the class")
            given[node.value] = node
        for name, (index, scheme) in klass.methods.items():
            unique = klass.name + " default " + name
            klass.defaults[name] = unique
            if name not in given:
                text = f"No instance nor default method for class operation {name}"
                self.define(unique, Abstraction((self.fresh("dictionary"),), Failure(text)))
                continue
            full = default_type(klass, name)
            self.define(unique, self.signed(given[name], full, {}, klass.scope))

    # Instances -----------------------------------------------------------

    def associated_families(self, node, klass, scope, own):
        for part in node.children:
            for item in part.children if part.kind == "where" else ():
                if item.kind in ("type-family", "data-family"):
                    klass.families[self.declare_family(item, scope, own)] = None

    def read_instance(self, node, scope):
        """Enter an instance declaration; its methods are checked later. Its type families come with it."""
        head = next(item for item in node.children if item.kind not in ("overlap", "where", "warned"))
        body = next((item.children for item in node.children if item.kind == "where"), ())
        klass, variables, context, types, equalities = self.instance_head(head, scope)
        instance = self.new_instance(klass, tuple(variables.values()), context, types, node, equalities)
        self.associated(klass, types, body, scope, node)
        return instance, body, scope, variables

    def instance_head(self, head, scope):
        _, contexts, body = self.types.opened(head)
        whole = Node("context", head.position, None, [*contexts, body])
        variables = {name: self.outer_variable() for name in self.types.names(whole)}
        equalities = []
        context = tuple(item for part in contexts for item in self.types.constraints(part, scope, variables, equalities))
        (klass, types), = self.types.constraints(Node("context", body.position, None, [body]), scope, variables)
        known = []

        def fresh():
            variables[f"family {len(variables)}"] = found = self.outer_variable()
            return found
        context = self.types.settled_context(context, fresh, known, head)
        equalities = [tuple(self.types.settled(item, fresh, known, head) for item in pair) for pair in equalities]
        return klass, variables, (*known, *context), types, tuple(equalities)

    def new_instance(self, klass, variables, context, types, node, equalities=()):
        words = []
        for type_ in types:
            head = spine(type_)[0]
            words.append(head.name if isinstance(head, Constructed) else "any")
        name = self.unique_global(klass.name + " " + " ".join(words))
        instance = Instance(klass, variables, context, types, name, equalities=equalities, position=node.position)
        klass.instances.append(instance)
        return instance

    def describe(self, name):
        """Make the instance of Typeable for a type constructor, unless there is one."""
        klass = self.solver.typeable
        unique = f"{klass.name} {name}"
        if unique in self.used:
            return
        self.used.add(unique)
        module, short = re.fullmatch(r"((?:[A-Z][\w']*\.)*)(.+)", name).groups()
        instance = Instance(klass, (), (), (Constructed(name),), unique, equalities=())
        klass.instances.append(instance)
        method = unique + " typeRep#"
        self.define(method, Abstraction((self.fresh("self"),), Apply(
            Named(self.basis["typeName#"].name), (String(module[:-1]), String(short)))))
        self.dictionaries.append(Dictionary(instance, (), (Named(method),), ()))

    def instance_methods(self, instance, nodes, scope, names):
        """Check the methods of an instance and make its dictionary."""
        klass, solver = instance.klass, self.solver
        given, written = {}, {}
        for node in nodes:
            if node.kind == "signature":
                written.update((item.value, (item, node.children[-1])) for item in node.children[:-1])
            if node.kind not in ("function", "pattern-binding"):
                continue
            if node.kind != "function" or node.value.rsplit(".", 1)[-1] not in klass.methods and \
                    node.value not in klass.methods:
                raise SourceError(node.position, f"{node.value} is not a method of the class")
            given[node.value] = node
        for name, (item, type_) in written.items():
            if name not in given:
                raise SourceError(item.position, f"the signature of {name} has no method")
            given[name] = _with_signature(given[name], type_)
        mapping = dict(zip(klass.parameters, instance.types))
        for name, (index, scheme) in klass.methods.items():
            if name not in given and instance.reuse is None and name in klass.signatures and name in klass.defaults:
                position = instance.position
                given[name] = Node("function", position, name, [Node("clause", position, None, [
                    Node("patterns", position), Node("right-side", position, None, [
                        Node("default-method", position, (klass, name))])])])
            if name not in given and instance.reuse is None:
                instance.methods[index] = klass.defaults[name]
                continue
            mark, revealed = len(solver.givens), len(self.inference.refined)
            skolems = {item: self.skolem(item, names) for item in instance.variables}
            for left, right in instance.equalities:
                self.inference.refine(replace(left, skolems), replace(right, skolems))
            types = tuple(replace(item, skolems) for item in instance.types)
            self_name = self.fresh("dictionary")
            solver.assume(klass, types, Variable(self_name))
            for place, (needed, arguments) in enumerate(instance.context):
                solver.assume(needed, tuple(replace(item, skolems) for item in arguments),
                              Selection(Variable(self_name), instance.context_index(place)))
            unique = instance.methods[index] = instance.name + " " + name
            if instance.reuse is not None:
                self.define(unique, Abstraction((self_name,), self.reused(instance, index, skolems, scope)))
                del solver.givens[mark:]
                continue
            inside = {variable: replace(type_, skolems) for variable, type_ in mapping.items()}
            method = Polymorphic(scheme.variables, tuple(
                (needed, tuple(replace(item, inside) for item in arguments)) for needed, arguments in scheme.context),
                replace(scheme.type, inside))
            inner = scope.child()
            inner.variables = {key: skolems[item] for key, item in names.items()}
            core = self.signed(given[name], method, {}, inner)
            del solver.givens[mark:]
            self.inference.restore(revealed)
            self.define(unique, Abstraction((self_name,), core))
        mark, skolems = len(solver.givens), {item: self.skolem(item, names) for item in instance.variables}
        parameters = solver.assume_context(instance.context, skolems)
        # A superclass comes from a smaller type; one of the same size could be the result itself.
        size = size_of(instance.types)
        every = solver.givens[mark:]
        solver.givens[mark:] = [given for given in every if isinstance(given[2], Variable) or size_of(given[1]) < size]
        outer, solver.wanted = solver.wanted, []
        inside = {variable: replace(type_, skolems) for variable, type_ in mapping.items()}

        def needed():
            solver.wanted = []
            return [solver.need(parent, tuple(replace(item, inside) for item in arguments), instance.position)
                    for parent, arguments in klass.supers], solver.reduce(solver.wanted)
        try:
            supers, rest = needed()
        except SourceError:  # The size of a type family says nothing about that of its result.
            solver.givens[mark:] = every
            supers, rest = needed()
        if rest:
            solver.ambiguous(rest[0])
        solver.wanted = outer
        del solver.givens[mark:]
        self.dictionaries.append(Dictionary(instance, parameters, tuple(
            Named(instance.methods[index]) for index in range(len(klass.order))), tuple(supers)))

    # Derived instances ---------------------------------------------------

    def reused(self, instance, index, skolems, scope):
        """A method of the type that a newtype wraps, which has the same representation."""
        solver, outer = self.solver, self.solver.wanted
        solver.wanted = []
        types = tuple(replace(item, skolems) for item in instance.reuse)
        evidence = solver.need(instance.klass, types, "a derived instance")
        rest = solver.reduce(solver.wanted)
        if rest:
            solver.ambiguous(rest[0])
        solver.wanted = outer
        return apply(Selection(evidence, index), (evidence,))

    def standalone(self, node, scope):
        head = next(item for item in node.children if item.kind not in ("overlap", "via"))
        via = next((item for item in node.children if item.kind == "via"), None)
        _, contexts, body = self.types.opened(head)
        klass, variables, context, types, equalities = self.instance_head(head, scope)
        name = self.head_name(body)
        data = self.tuple_constructor(len(name) - 1).data if name.startswith("(,") else scope.type(name, body)
        return (data, Node("class-object", node.position, klass), node.value or via and "via", via,
                (variables, context, types, equalities))

    @staticmethod
    def head_name(node):
        node = node.children[-1]
        while node.kind in ("paren", "apply"):
            node = node.children[0]
        if node.kind in ("type-operators", "type-operation"):
            return node.children[1].value
        if node.kind == "tuple":
            return "(" + "," * (len(node.children) - 1) + ")"
        return "[]" if node.kind == "list-type" else node.value

    def derive(self, items, scope, own):
        """Enter the derived instances of a module. Their contexts depend on each other."""
        entered = []
        for data, node, strategy, via, rest in items:
            written = rest if isinstance(rest, tuple) else None
            fixed, inside = (), written[0] if written else rest
            klass = node.value if node.kind == "class-object" else None
            while node.kind == "paren":
                node = node.children[0]
            if node.kind == "apply":
                inside = {**{name: self.outer_variable() for name in self.types.names(node, inside)}, **inside}
                fixed = tuple(self.types.read(item, scope, inside) for item in node.children[1:])
                node = node.children[0]
            klass = klass or scope.type(node.value, node)
            if not isinstance(klass, Class):
                raise unsupported(node, "deriving a constraint synonym", "deriving")
            if klass is self.solver.typeable:
                continue  # Every type has it.
            short = klass.name.rsplit(".", 1)[-1]
            higher = arity_of(klass)
            text = instance_text(short, data) if strategy in (None, "stock") and klass.name.startswith(
                ("Prelude.", "Data.Data.")) else None
            wraps = bool(data.constructors) and data.constructors[0].newtype
            reuse, represented, mapped = None, None, []
            if klass.name in (GENERICS + ".Generic", GENERICS + ".Generic1") and strategy in (None, "stock"):
                represented, text, mapped = generic(data, higher, node)
            if text is None and strategy is None and ("DeriveAnyClass" in self.extensions or not klass.methods):
                strategy = "anyclass"
            if strategy in ("newtype", "via") or text is None and wraps and strategy != "anyclass":
                if not wraps:
                    raise SourceError(node.position, "only a newtype can use the instance of the type it wraps")
                reuse = self.types.read(via.children[0], scope, inside) if strategy == "via" \
                    else data.constructors[0].parameters[0]
            elif text is None and (strategy == "anyclass" or klass.bodies):
                text = ""
            elif text is None:
                raise unsupported(node, f"deriving {short}", "deriving")
            if written is None:
                parameters = data.parameters[:len(data.parameters) - higher]
                types = (*fixed, applied(constant(data.name), *parameters))
                if reuse is not None:
                    if strategy != "via":
                        reuse = self.shortened(reuse, data.parameters[len(parameters):], node)
                    needs = [(klass, (*fixed, reuse))]
                else:
                    needs = self.needed(klass, data, higher) if text and represented is None else [
                        (self.base.types["Functor"], (item,)) for item in mapped]
                    if klass.name == "Data.Data.Data":  # Its superclass needs the parameters that no field mentions.
                        needs += [(self.solver.typeable, (item,)) for item in parameters]
                variables = tuple(dict.fromkeys(item for type_ in (*types, *(reuse and (reuse,) or ()))
                                                for item in variables_of(type_)))
                instance = self.new_instance(klass, variables, (), types, node)
            else:
                variables, context, types, equalities = written
                if reuse is not None and strategy != "via":
                    given = spine(types[-1])[1]
                    reuse = self.shortened(reuse, data.parameters[len(given):], node)
                    reuse = replace(reuse, dict(zip(data.parameters, given)))
                instance = self.new_instance(klass, tuple(variables.values()), context, types, node, equalities)
                needs = None
            if reuse is not None:
                instance.reuse = (*instance.types[:-1], reuse)
            inner = scope.child()
            inner.values.update({info.short: ConstructorName(info, info.fixity) for info in data.constructors})
            if represented is not None:
                inner.values.update(marked(self.modules[GENERICS] if GENERICS in self.modules else own))
                given = dict(zip(data.parameters, spine(instance.types[-1])[1]))
                names = {str(index): item for index, item in enumerate(instance.variables)}
                self.enter_equation(next(iter(klass.families)), names, instance.types,
                                    replace(represented, given), node)
            entered.append((instance, needs, text or "", node, inner))
        changed = True
        while changed:
            changed = False
            for instance, needs, _, node, _ in entered:
                if needs is None:
                    continue
                context = self.simplified(needs, node)
                if len(context) != len(instance.context):
                    instance.context, changed = context, True
        return [(instance, self.derived_body(text, node), inner, {}) for instance, _, text, node, inner in entered]

    @staticmethod
    def shortened(type_, parameters, node):
        """The type without its last arguments, which must be the given parameters."""
        for parameter in reversed(parameters):
            type_ = prune(type_)
            if type_.name != APPLICATION or prune(type_.arguments[1]) is not parameter \
                    or parameter in variables_of(type_.arguments[0]):
                raise SourceError(node.position, "the wrapped type does not end with the last type parameter")
            type_ = type_.arguments[0]
        return type_

    @staticmethod
    def needed(klass, data, higher):
        """The constraints on the types of all fields."""
        found = []
        for info in data.constructors:
            for type_ in info.parameters:
                if not higher:
                    found.append((klass, (type_,)))
                    continue
                pending = [type_]
                while pending:
                    head, arguments = spine(pending.pop())
                    if not arguments:
                        continue
                    name = getattr(head, "name", "")
                    if name == "->" or name[:2] == "(,":
                        pending.extend(arguments)
                        continue
                    if data.parameters[-1] in variables_of(arguments[-1]):
                        found.append((klass, (applied(head, *arguments[:-1]),)))
                    pending.append(arguments[-1])
        return found

    def simplified(self, needs, node):
        """The constraints on type variables that are left of the given ones."""
        solver, found = self.solver, []
        saved, solver.wanted = solver.wanted, []
        for klass, types in needs:
            solver.need(klass, types, node.position)
        for item in solver.reduce(solver.wanted):
            if not any(klass is item.klass and all(map(_same, types, item.types)) for klass, types in found):
                found.append((item.klass, item.types))
        solver.wanted = saved
        return tuple(found)

    def derived_body(self, text, node):
        from . import parse_source, resolve_fixities
        text = "instance T where {\n" + text + "\n}"
        tree = resolve_fixities(parse_source(text, "derived.hs", extensions=("MagicHash",)), {})
        instance = next(item for part in tree.children if part.kind == "declarations" for item in part.children)
        return next((part.children for part in instance.children if part.kind == "where"), ())


def _with_signature(node, type_):
    """A method that has the written type inside: `m = let { m' :: type; m' = ... } in m'`."""
    position, hidden = node.position, node.value + " inside"
    body = Node("let", position, None, [
        Node("bindings", position, None, [
            Node("signature", position, None, [Node("var", position, hidden), type_]),
            Node("function", position, hidden, node.children)]),
        Node("var", position, hidden)])
    return Node("function", position, node.value, [Node("clause", position, None, [
        Node("patterns", position), Node("right-side", position, None, [body])])])


def arrows(kind):
    """The number of parameters that a written kind adds."""
    count = 0
    while kind is not None and kind.kind in ("function", "paren"):
        count += kind.kind == "function"
        kind = kind.children[-1]
    return count


def arity_of(klass, seen=()):
    """How many arguments the last type parameter of a class takes: one for Functor, none for Eq."""
    if klass in seen or not klass.parameters:
        return 0
    parameter, pending, most = klass.parameters[-1], [], 0
    for _, scheme in klass.methods.values():
        pending += [scheme.type, *(item for _, types in scheme.context for item in types)]
    while pending:
        head, arguments = spine(pending.pop())
        if head is parameter:
            most = max(most, len(arguments))  # A type family can also have it without arguments.
        pending.extend(arguments)
    return most or max((arity_of(parent, (*seen, klass)) for parent, types in klass.supers
                if types and prune(types[-1]) is parameter), default=0)


def _same(left, right):
    from .types import same
    return same(left, right)


__all__ = ("Declarations", "Dictionary", "functions")
