"""Class alias tracking helpers for Layer-1 codegen."""
from __future__ import annotations

from pcc.frontends.python.py_ast import Assign, Attr, ClassType, DynType, Name, ValueClassType
from pcc.frontends.python.rebound_definitions import REBOUND_NAME_PREFIX


# The class facts about locals follow emission order, not control flow: after
# both arms of an ``if`` they would describe the arm emitted last, and at a loop
# top the value from before the loop. A read there used the other class's slots.
# Statements that branch keep only what holds on every path.


def local_class_facts(host) -> tuple:
    return (
        dict(host.env_class_hint),
        dict(host.env_class_object_hint),
        dict(host.env_list_elem_class_hint),
    )


def restore_local_class_facts(host, facts: tuple) -> None:
    host.env_class_hint = dict(facts[0])
    host.env_class_object_hint = dict(facts[1])
    host.env_list_elem_class_hint = dict(facts[2])


def _common_facts(first: dict, second: dict) -> dict:
    return {name: fact for name, fact in first.items() if second.get(name) == fact}


def join_local_class_facts(host, first: tuple, second: tuple) -> None:
    host.env_class_hint = _common_facts(first[0], second[0])
    host.env_class_object_hint = _common_facts(first[1], second[1])
    host.env_list_elem_class_hint = _common_facts(first[2], second[2])


def forget_local_slot_classes(host, names) -> None:
    """Read these locals' slots as holding any object.

    An object slot keeps the class of the store emitted last. Reads whose
    class holds on every path have it in their own inferred type. A value
    class (``@valueclass`` or ``ValueClassType``) keeps its aggregate slot.
    """
    for name in names:
        entry = host.env.get(name)
        if entry is None:
            continue
        declared = entry[2]
        if (isinstance(declared, ClassType) and not isinstance(declared, ValueClassType)
                and not declared.valueclass):
            host.env[name] = (entry[0], entry[1], DynType(name="dyn"))


def forget_local_class_facts(host, names) -> None:
    forget_local_slot_classes(host, names)
    for name in names:
        host.env_class_hint.pop(name, None)
        host.env_class_object_hint.pop(name, None)
        host.env_list_elem_class_hint.pop(name, None)


class ClassAliasLoweringMixin:
    def _resolve_class_alias(self, name: str) -> str:
        return self._class_aliases.get(name, name)

    def _local_hides_class(self, name: str) -> bool:
        """Whether a parameter or local holds ``name`` here, so that it is not
        the class statement of that name. A class statement in the function
        publishes the class it bound as the local's class object."""
        if self.current_func_def is None or name not in self.env:
            return False
        bound = self.env_class_object_hint.get(name)
        if bound is None:
            return True
        info = self.class_lowering.classes.get(name)
        return info is None or info.name != bound

    def _names_class(self, name: str) -> bool:
        """Whether a bare ``name`` denotes the class statement of that name."""
        return name in self.class_lowering.classes and not self._local_hides_class(name)

    def _emit_class_receiver(self, info):
        """The class object a direct call of a class method binds.

        A class statement in a function binds a local; the module slot in the
        record of such a class stays empty.
        """
        if self.current_func_def is not None and info.name in self.env:
            return self._emit_expr(Name(span=None, ty=DynType(name="dyn"), ident=info.name))
        value = self.builder.load(info.global_var, name=self._fresh(".cls.recv"))
        self._note_global_backed_value(value, info.global_var)
        return value

    def _class_object_hint_for_expr(self, expr) -> str | None:
        if isinstance(expr, Name):
            bound = self.env_class_object_hint.get(expr.ident)
            if bound is not None or self._local_hides_class(expr.ident):
                return bound
            class_name = self._resolve_class_alias(expr.ident)
            if class_name in self.class_lowering.classes:
                return class_name
            return None
        if isinstance(expr, Attr):
            export = self._native_module_expr_export_info(expr.obj, expr.name)
            if export is None:
                return None
            _module_name, info = export
            if info.get("kind") != "class":
                return None
            if isinstance(expr.obj, Name):
                class_info = self._ensure_native_module_alias_class_export(
                    expr.obj.ident,
                    expr.name,
                )
                if class_info is not None:
                    return class_info.name
            return str(info.get("class_name", expr.name))
        return None

    def _maybe_register_class_alias_assign(self, stmt: Assign) -> bool:
        if len(stmt.targets) != 1:
            return False
        target = stmt.targets[0]
        value = stmt.value
        if not isinstance(target, Name) or not isinstance(value, Name):
            return False
        class_name = self._resolve_class_alias(value.ident)
        if class_name not in self.class_lowering.classes:
            return False
        if self.class_lowering.module_binding_counts().get(target.ident, 0) > 1:
            # Another statement may have bound the name when a read runs.
            return False
        if value.ident.startswith(REBOUND_NAME_PREFIX):
            # So may another module of the program (lower_rebound_definitions).
            return False
        self._class_aliases[target.ident] = class_name
        return True
