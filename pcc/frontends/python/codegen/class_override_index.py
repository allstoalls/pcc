"""Method overrides in the complete export graph, without IR declarations."""
from __future__ import annotations

from pcc.frontends.python.class_body_statements import run_call_parts
from pcc.frontends.python.private_names import mangle_private_name
from pcc.frontends.python.py_ast import Assign, ClassDef, FuncDef, Name, TupleExpr


def export_class_index(native_exports):
    """``(records, owners, aliases, names)`` of the exported classes: identity
    -> export record and -> module; module -> visible name -> identity; and
    name -> every identity so named."""
    records = {}
    aliases = {}
    names = {}
    owners = {}
    for module_name, exports in native_exports.items():
        module_aliases = {}
        for export_name, info in exports.items():
            if not isinstance(info, dict) or info.get("kind") != "class":
                continue
            owner = info.get("owning_module", module_name) or module_name
            class_name = info.get("class_name", export_name)
            key = owner + "." + class_name
            records[key] = info
            owners[key] = owner
            module_aliases[export_name] = key
            for name in (export_name, class_name):
                candidates = names.setdefault(name, set())
                candidates.add(key)
        aliases[module_name] = module_aliases
    return records, owners, aliases, names


def export_class_parents(records, owners, aliases, names):
    """Identity -> the identities of the bases a class statement may name."""
    parents = {}
    for key, info in records.items():
        owner = owners[key]
        local_aliases = aliases.get(owner, {})
        bases = set()
        for base_name in info.get("base_names", ()):
            resolved = local_aliases.get(base_name)
            if resolved is not None:
                bases.add(resolved)
            elif base_name in records:
                bases.add(base_name)
            else:
                module, separator, export_name = base_name.rpartition(".")
                qualified = aliases.get(module, {}).get(export_name) if separator else None
                if qualified is not None:
                    bases.add(qualified)
                    continue
                # An export can be visible through a re-export before its
                # defining module is present. Keep every compatible alias;
                # ambiguity must not justify a direct base-method call.
                bases.update(names.get(base_name, ()))
                # ``typing.MutableMapping`` is not a class of ``typing``: the
                # class statement gets collections.abc's class of that name.
                if separator:
                    bases.update(names.get(export_name, ()))
        parents[key] = bases
    return parents


def _export_class_graph(native_exports):
    records, owners, aliases, names = export_class_index(native_exports)
    return records, export_class_parents(records, owners, aliases, names)


def build_export_attribute_interceptors(native_exports):
    """Class identities whose instances may inherit a ``__getattribute__``,
    and those whose instances may inherit a ``__setattr__``.

    First propagate hooks to their descendants, then to those descendants'
    possible static base types. Each pass visits a class/edge once; unrelated
    siblings of a hooked subclass remain eligible for declared result types.
    """
    records, parents = _export_class_graph(native_exports)
    return (
        _attribute_interceptors_for_graph(records, parents, "__getattribute__"),
        _attribute_interceptors_for_graph(records, parents, "__setattr__"),
    )


def _attribute_interceptors_for_graph(records, parents, hook):
    children = {}
    intercepted = set()
    pending = []
    for key, info in records.items():
        for base in parents[key]:
            children.setdefault(base, set()).add(key)
        for method in info.get("methods", ()):
            if method.get("name") == hook:
                pending.append(key)
                break
    while pending:
        key = pending.pop()
        if key in intercepted:
            continue
        intercepted.add(key)
        pending.extend(children.get(key, ()))
    pending = list(intercepted)
    compatible = set()
    while pending:
        key = pending.pop()
        if key in compatible:
            continue
        compatible.add(key)
        pending.extend(parents.get(key, ()))
    for key, info in records.items():
        if hook in info.get(INNER_SUBCLASS_NAMES, ()):
            compatible.add(key)
    return compatible


def build_export_moved_fields(native_exports):
    """Per class identity, the fields some descendant stores at another index
    or hides behind a property.

    A method of a class is shared with every subclass instance. A class
    deriving from several bases with fields, or from a mixin with fields
    before the base, places the base's fields after the earlier bases'
    (``class Both(Left, Right)``: Right's ``right`` is slot 0 of a Right and
    slot 1 of a Both). A fixed slot index is only valid for a field that
    every descendant keeps at the class's own index; the others must be read
    and written by name, which the runtime resolves against the instance's
    actual class. A per-module view may omit the modules that define the
    descendants, so the facts recorded on the complete graph are included.
    """
    records, parents = _export_class_graph(native_exports)
    moved = _moved_fields_for_graph(records, parents)
    for key, info in records.items():
        recorded = info.get(DESCENDANT_MOVED_FIELDS, ())
        if recorded:
            moved.setdefault(key, set()).update(recorded)
    return moved


DESCENDANT_MOVED_FIELDS = "descendant_moved_fields"
DESCENDANT_METHODS = "descendant_methods"
ASSIGNED_METHODS = "assigned_methods"
# Among DESCENDANT_METHODS: those that no class replaces, only assignments.
REASSIGNED_METHODS = "reassigned_methods"
CLASS_ATTRIBUTE_NAMES = "attribute_names"
# The text of the class and of its bases alone says how it makes an instance.
PLAIN_CONSTRUCTOR = "plain_constructor"
# The program stores another constructor on the class after its statement.
ASSIGNED_CONSTRUCTOR = "assigned_constructor"
CONSTRUCTOR_NAMES = ("__new__", "__init__")
BASE_MODULES = "base_modules"
# What the subclasses that no module exports bind and move (inner_subclasses).
INNER_SUBCLASS_NAMES = "inner_subclass_names"
INNER_MOVED_FIELDS = "inner_moved_fields"
# Among the names: one of those subclasses may keep any field elsewhere.
FIELDS_MOVE = "."


def class_statement_makes_plain_instances(statement, is_dataclass, binding_counts, module_writes) -> bool:
    """Whether the name of a class always has the class of this statement, and
    nothing that runs after the class body gives that class another
    constructor: no decorator, metaclass or ``__init_subclass__`` hook of its
    own, and no store in this module. ``module_writes`` are the writes to
    attributes of _closed_world_raw_module_attribute_writes."""
    if (statement.keywords or binding_counts.get(statement.name) != 1
            or len(statement.decorators) != (1 if is_dataclass else 0)):
        return False
    for _path, name in module_writes:
        if name in CONSTRUCTOR_NAMES:
            return False
    return not any(isinstance(item, FuncDef) and item.name == "__init_subclass__" for item in statement.body)


def makes_plain_instances(native_exports, owner, name) -> bool:
    """Whether the class ``name`` of the module ``owner`` and all its bases
    are such classes."""
    from pcc.frontends.python.pipeline_closed_world import resolve_class_base_export

    pending = [(owner, name)]
    seen = set()
    while pending:
        found = resolve_class_base_export(native_exports, *pending.pop())
        if found is None or not found[1].get(PLAIN_CONSTRUCTOR, False):
            return False
        module, record = found
        module = record.get("owning_module") or module
        key = (module, record.get("class_name"))
        if key in seen:
            continue
        seen.add(key)
        pending.extend((module, base) for base in record.get("base_names", ()) if base != "object")
    return True


def value_binding_names(stmt):
    """The names one statement of a class body binds, other than by ``def``."""
    if isinstance(stmt, ClassDef):
        return [stmt.name]
    run = run_call_parts(stmt)
    if run is not None:
        return list(run[1])
    names = []
    if isinstance(stmt, Assign) and stmt.has_value:
        pending = list(stmt.targets)
        while pending:
            target = pending.pop()
            if isinstance(target, Name):
                names.append(target.ident)
            elif isinstance(target, TupleExpr):
                pending.extend(target.elems)
    return names


def class_attribute_names(class_name, body):
    """The names whose last binding in a class body is a value: ``b = f``, or
    a ``def b`` whose decorators py_lift applies there. Each hides a method
    ``b`` of a base class."""
    names = {}
    for stmt in body:
        if isinstance(stmt, FuncDef):
            names.pop(mangle_private_name(class_name, stmt.name), None)
        else:
            for name in value_binding_names(stmt):
                names[mangle_private_name(class_name, name)] = True
    return tuple(names)


def _children_for_graph(records, parents):
    children = {}
    for key in records:
        for base in parents[key]:
            children.setdefault(base, set()).add(key)
    return children


def _moved_fields_for_graph(records, parents):
    children = _children_for_graph(records, parents)
    moved = {}
    for key, info in records.items():
        fields = tuple(info.get("field_names", ()))
        if not fields:
            continue
        inner = info.get(INNER_MOVED_FIELDS, ())
        if inner:
            hidden = [name for name in fields if "*" in inner or name in inner]
            if hidden:
                moved.setdefault(key, set()).update(hidden)
        pending = list(children.get(key, ()))
        seen = {key}
        while pending:
            descendant = pending.pop()
            if descendant in seen:
                continue
            seen.add(descendant)
            pending.extend(children.get(descendant, ()))
            layout = tuple(records[descendant].get("field_names", ()))
            hidden = [
                method["name"] for method in records[descendant].get("methods", ())
                if method.get("kind") == "property_getter"
            ]
            for name in fields:
                if name in hidden:
                    moved.setdefault(key, set()).add(name)
            index = 0
            while index < len(fields):
                if index >= len(layout) or layout[index] != fields[index]:
                    moved.setdefault(key, set()).add(fields[index])
                index += 1
    return moved


def annotate_descendant_class_facts(native_exports):
    """Record descendant facts on every class export of a complete table.

    Per-module compiles read a view holding the module's dependencies, not
    the modules that subclass its classes. A method override or a moved field
    slot defined downstream must still reach the base class's own module. Each
    class record (including re-export copies) carries the facts computed here;
    the readers above add them. It also names the modules of its bases, so
    that a view holding the class holds the exports of those modules too.
    """
    records, parents = _export_class_graph(native_exports)
    moved = _moved_fields_for_graph(records, parents)
    reassigned = {}
    overrides = _method_overrides_for_graph(records, parents, reassigned)
    for module_name, exports in native_exports.items():
        for export_name, info in exports.items():
            if not isinstance(info, dict) or info.get("kind") != "class":
                continue
            owner = info.get("owning_module", module_name) or module_name
            key = owner + "." + info.get("class_name", export_name)
            info[REASSIGNED_METHODS] = tuple(sorted(reassigned.get(key, ())))
            info[DESCENDANT_MOVED_FIELDS] = tuple(sorted(moved.get(key, ())))
            info[DESCENDANT_METHODS] = tuple(sorted(overrides.get(key, ())))
            info[BASE_MODULES] = tuple(sorted({
                str(records[base].get("owning_module") or owner) for base in parents.get(key, ())
            } - {owner}))
            # A write may first be seen in this shard or only after the
            # merge. Publish it after the descendant facts in either case,
            # keeping the indexed bytes independent of worker grouping.
            for fact in (ASSIGNED_CONSTRUCTOR, ASSIGNED_METHODS):
                if fact in info:
                    info[fact] = info.pop(fact)


# The class is of pcc's library, whose modules are compiled for any program.
LIBRARY_CLASS = "library_class"
_ANY_SUBCLASS = "*"


def open_library_classes(native_exports, library_modules):
    """Let no fact about a library class depend on the program's subclasses.

    A program that subclasses ``threading.Thread`` or ``json.JSONEncoder``
    would otherwise compile every library module that reads those classes for
    itself. Each library class counts as one that a source the program reads
    when it runs may subclass (inner_subclasses): its methods are called
    directly behind a check of the receiver's own entry, and its fields are
    found by name where an instance keeps them elsewhere.

    Two facts of a subclass still count, for that check does not see them: a
    ``__getattribute__`` or ``__setattr__`` that the library class does not
    have itself, and a field that is moved or hidden. LIBRARY_MOVED_FIELDS has
    those of the library's own subclasses, for programs without them. What
    the program's own classes record is complete by now and stays. Call this
    last.
    """
    from pcc.frontends.python.library_facts import LIBRARY_MOVED_FIELDS

    records, parents = _export_class_graph(native_exports)

    def adds_hook(key, hook):
        pending = [key]
        seen = set()
        while pending:
            member = pending.pop()
            if member in seen:
                continue
            seen.add(member)
            info = records[member]
            if hook in info.get(CLASS_ATTRIBUTE_NAMES, ()):
                return False
            for method in info.get("methods", ()):
                if method["name"] == hook:
                    return False
            pending.extend(parents.get(member, ()))
        return True

    for module_name, exports in native_exports.items():
        for export_name, info in exports.items():
            if not isinstance(info, dict) or info.get("kind") != "class":
                continue
            owner = info.get("owning_module", module_name) or module_name
            if owner not in library_modules:
                continue
            key = owner + "." + info.get("class_name", export_name)
            named = [_ANY_SUBCLASS]
            if ("__getattribute__" in info.get(DESCENDANT_METHODS, ())
                    and adds_hook(key, "__getattribute__")):
                named.append("__getattribute__")
            info[DESCENDANT_METHODS] = tuple(named)
            # The two keys go to the end, wherever another step put them.
            hooks = info.pop(INNER_SUBCLASS_NAMES, ())
            named = [_ANY_SUBCLASS]
            for hook in ("__getattribute__", "__setattr__"):
                if hook in hooks and adds_hook(key, hook):
                    named.append(hook)
            info[INNER_SUBCLASS_NAMES] = tuple(named)
            moved = set(LIBRARY_MOVED_FIELDS.get(key, ()))
            moved.update(info.get(DESCENDANT_MOVED_FIELDS, ()))
            info[DESCENDANT_MOVED_FIELDS] = tuple(sorted(moved))
            info.pop(INNER_MOVED_FIELDS, None)
            info.pop(ASSIGNED_CONSTRUCTOR, None)
            info.pop(ASSIGNED_METHODS, None)
            info.pop(REASSIGNED_METHODS, None)
            info.pop(LIBRARY_CLASS, None)
            info[LIBRARY_CLASS] = True
    for module_name in library_modules:
        if module_name in native_exports:
            native_exports[module_name] = _in_fixed_order(module_name, native_exports[module_name])


def _in_fixed_order(module_name, exports):
    """The names that a module defines in its order, then those it imports:
    the order in which these arrived follows the program's modules. A feature
    of ``__future__`` is not among them: the program may not have that module,
    and no module reads the name of another."""
    ordered = {}
    imported = []
    for name, info in exports.items():
        owner = info.get("owning_module", module_name) if isinstance(info, dict) else ""
        if owner == module_name:
            ordered[name] = info
        elif owner != "__future__":
            imported.append(name)
    for name in sorted(imported):
        ordered[name] = exports[name]
    return ordered


def own_class_descendant_facts(module_exports):
    """Class name -> its annotated record, for one module's own classes."""
    facts = {}
    if isinstance(module_exports, dict):
        for export_name, info in module_exports.items():
            if (isinstance(info, dict) and info.get("kind") == "class"
                    and DESCENDANT_METHODS in info):
                facts[info.get("class_name", export_name)] = info
    return facts


def build_export_method_overrides(native_exports):
    records, parents = _export_class_graph(native_exports)
    overrides = _method_overrides_for_graph(records, parents)
    for key, info in records.items():
        recorded = info.get(DESCENDANT_METHODS, ())
        if recorded:
            overrides.setdefault(key, set()).update(recorded)
    return overrides


def _method_overrides_for_graph(records, parents, reassigned=None):
    """Class -> the names a possible subclass resolves to another definition.

    A subclass's own definitions override those of every ancestor. So does
    what it inherits from a class outside an ancestor's own ancestry, which
    can stand ahead of that ancestor in the subclass's MRO:
    ``class Rep(Base, MutableSequence)`` takes ``__len__`` from ``Base``, and
    ``MutableSequence.append`` must not call ``Sized.__len__`` directly.

    An attribute of an instance hides a method too: ``self.close = f`` in any
    class of the receiver's family, or an assignment elsewhere in the program
    (ASSIGNED_METHODS). ``reassigned`` receives the names that only such an
    assignment hides, by class.
    """
    defined = {}
    lineages = {}
    for key, info in records.items():
        names = set(info.get(CLASS_ATTRIBUTE_NAMES, ()))
        for method in info.get("methods", ()):
            names.add(method["name"])
        defined[key] = names
        lineage = {key}
        pending = list(parents[key])
        while pending:
            base = pending.pop()
            if base in lineage:
                continue
            lineage.add(base)
            pending.extend(parents.get(base, ()))
        lineages[key] = lineage
    resolved = {}

    def resolved_names(key):
        names = resolved.get(key)
        if names is None:
            names = set()
            for member in lineages[key]:
                names.update(defined[member])
            resolved[key] = names
        return names

    overrides = {}
    # A base that only the class statement's execution knows (a call, a name
    # an assignment binds) can be any class. Such a class, and a subclass of
    # one, may stand below every class with all it defines and inherits.
    run_time_based = set()
    for key, lineage in lineages.items():
        for base in lineage:
            if base == key:
                continue
            found = overrides.setdefault(base, set())
            found.update(defined[key])
            outside = lineage - lineages[base]
            outside.discard(key)
            if outside:
                inherited = resolved_names(base)
                for member in outside:
                    found.update(defined[member] & inherited)
        for member in lineage:
            if records[member].get("runtime_layout", False):
                run_time_based.update(resolved_names(key))
                break
    methods = {}
    fields = {}
    for key, info in records.items():
        methods[key] = {method["name"] for method in info.get("methods", ())
                        if method.get("kind") != "property_getter"}
        fields[key] = set(info.get("field_names", ()))
    assigned = {}
    for key, lineage in lineages.items():
        hidden = set()
        names = set()
        for member in lineage:
            names.update(records[member].get(ASSIGNED_METHODS, ()))
            for owner in lineage:
                hidden.update(fields[owner] & methods[member])
        if hidden:
            for member in lineage:
                overrides.setdefault(member, set()).update(hidden)
        if names:
            for member in lineage:
                assigned.setdefault(member, set()).update(names)
    if run_time_based:
        for key in records:
            shadowed = run_time_based & resolved_names(key)
            if shadowed:
                overrides.setdefault(key, set()).update(shadowed)
    # A subclass may inherit its hook from a different branch of a multiple
    # inheritance graph, without declaring the hook in its own method table.
    for key in _attribute_interceptors_for_graph(records, parents, "__getattribute__"):
        overrides.setdefault(key, set()).add("__getattribute__")
    for key, info in records.items():
        inner = info.get(INNER_SUBCLASS_NAMES, ())
        if inner:
            overrides.setdefault(key, set()).update(inner)
    for key, names in assigned.items():
        found = overrides.setdefault(key, set())
        if reassigned is not None:
            reassigned[key] = names - found
        found.update(names)
    return overrides
