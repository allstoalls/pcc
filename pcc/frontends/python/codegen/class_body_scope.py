"""A scope nested in a class body does not see the class body's bindings.

The names a class block binds are visible in that block only: a
comprehension, generator expression or lambda written there resolves its
free names in the scope enclosing the class (Language Reference 4.2.2,
"Resolution of names"). Only a comprehension's outermost iterable and a
lambda's defaults are evaluated in the class block itself.

While class_gen emits a class body, the class body binds its attributes,
methods and captures in ``host.env``. It records in ``_class_body_scope``
the function that runs the body, for each name the body binds the binding
the enclosing scope had (or ``missing``), and the class's ``__qualname__``. A
nested scope restores those bindings while it is emitted, and the class
namespace is not read.
"""
from __future__ import annotations


def _active_class_body_scope(host):
    scope = host._class_body_scope
    if scope is None or scope[0] is not host.current_function:
        return None
    return scope


def class_body_hidden_names(host) -> frozenset:
    """The names a nested scope must not resolve in the class body."""
    scope = _active_class_body_scope(host)
    if scope is None:
        return frozenset()
    return frozenset(scope[1])


def class_body_qualname(host) -> str:
    """The ``__qualname__`` of the class whose body is emitted, or ``""``."""
    scope = _active_class_body_scope(host)
    if scope is None:
        return ""
    return scope[3]


def class_nested_scope_env(host):
    """The bindings a nested scope sees, or None outside a class body."""
    scope = _active_class_body_scope(host)
    if scope is None:
        return None
    outer = scope[1]
    missing = scope[2]
    env = dict(host.env)
    for name in outer:
        value = outer[name]
        if value is missing:
            env.pop(name, None)
        else:
            env[name] = value
    return env


def enter_class_nested_scope(host):
    """Hide the class body's bindings; return what leave needs, or None."""
    scope = _active_class_body_scope(host)
    if scope is None:
        return None
    outer = scope[1]
    missing = scope[2]
    saved = {}
    for name in outer:
        saved[name] = host.env.get(name, missing)
        value = outer[name]
        if value is missing:
            host.env.pop(name, None)
        else:
            host.env[name] = value
    token = (scope, host._class_namespace_context, saved)
    host._class_body_scope = None
    host._class_namespace_context = None
    return token


def leave_class_nested_scope(host, token) -> None:
    """Restore the class body's bindings that enter hid."""
    if token is None:
        return
    scope = token[0]
    missing = scope[2]
    saved = token[2]
    for name in saved:
        value = saved[name]
        if value is missing:
            host.env.pop(name, None)
        else:
            host.env[name] = value
    host._class_body_scope = scope
    host._class_namespace_context = token[1]
