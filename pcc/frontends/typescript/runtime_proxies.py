"""`Proxy`: an object that asks its handler.

    PROXY     target, handler or undefined once it is revoked, OBJECT with the entries of weak collections or undefined

The general operations on objects call these routines under `$proxies()`, so
that a program without the name `Proxy` contains none of them. Each routine
asks the trap of the handler, or does the same to the target. What the trap
says is checked against the target as the specification tells, with the
messages of V8. A target that can be called is refused.
"""

SOURCE = r'''
function make_proxy(target, handler) {
  if (!is_object(target) || !is_object(handler)) type_error("Cannot create proxy with a non-object as target or handler")
  if (is_function_object(target)) unsupported("proxy-function: a Proxy of a function")
  return $make(PROXY, target, handler, undefined)
}

function revoke_proxy(p) {
  p[0] = null
  p[1] = undefined
  return undefined
}

function proxy_trap(p, name) {
  const handler = p[1]
  if (handler === undefined)
    type_error(join4("Cannot perform '", key_name(name), "' on a proxy that has been revoked", ""))
  const trap = get(handler, name)
  if (trap === undefined || trap === null) return undefined
  if (!$is(trap, FUNCTION)) type_error(join4(is_object(trap) ? outline(trap) : join4("'", to_text(trap), "'", ""), concat(" returned for property '", key_name(name)),
    join4("' of object '", outline(handler), "'", ""), " is not a function"))
  return trap
}

function brief_value(value) {
  return is_object(value) ? outline(value) : to_text(value)
}

function shown_key(key) {
  return is_symbol(key) ? key : key_name(key)
}

function trap_returned(name, key, said, text) {
  // "'get' on proxy: trap returned falsish for property 'x' and what is wrong with that".
  type_error(join4("'", key_name(name), concat("' on proxy: trap returned ", said),
    join4(" for property '", key_name(key), "'", text)))
}

function proxy_get(p, key, self) {
  const trap = proxy_trap(p, $key("get"))
  const target = p[0]
  if (trap === undefined) {
    if ($is(target, OBJECT)) return object_get(target, key, self)
    return $is(target, PROXY) ? proxy_get(target, key, self) : get(target, key)
  }
  const found = call3(trap, p[1], target, shown_key(key), self)
  const own = fixed_descriptor(target, key)
  if (own === undefined) return found
  const place = join4("'get' on proxy: property '", key_name(key), "' is a ", "")
  if (own_property(own, $key("get")) !== MISSING) {
    if (get(own, $key("get")) === undefined && found !== undefined) type_error(join4(place,
      "non-configurable accessor property on the proxy target and does not have a getter function, but the trap did not return 'undefined' (got '",
      brief_value(found), "')"))
  } else if (get(own, $key("writable")) === false && !same_value(get(own, $key("value")), found))
    type_error(join4(place,
      "read-only and non-configurable data property on the proxy target but the proxy did not return its actual value (expected '",
      concat(brief_value(get(own, $key("value"))), "' but got '"), concat(brief_value(found), "')")))
  return found
}

function fixed_descriptor(target, key) {
  // The descriptor of an own property that is not configurable, or undefined.
  const own = own_descriptor(target, key)
  return own === undefined || get(own, $key("configurable")) !== false ? undefined : own
}

function proxy_set(p, key, value, self) {
  // Whether the property has the value now.
  const trap = proxy_trap(p, $key("set"))
  const target = p[0]
  if (trap === undefined) return ordinary_set(target, key, value, self)
  if (!truthy(call_packed(trap, p[1], [target, shown_key(key), value, self]))) return 0
  const own = fixed_descriptor(target, key)
  if (own === undefined) return 1
  if (own_property(own, $key("get")) !== MISSING) {
    if (get(own, $key("set")) === undefined) trap_returned($key("set"), key, "truish",
      " which exists in the proxy target as a non-configurable and non-writable accessor property without a setter")
  } else if (get(own, $key("writable")) === false && !same_value(get(own, $key("value")), value))
    trap_returned($key("set"), key, "truish",
      " which exists in the proxy target as a non-configurable and non-writable data property with a different value")
  return 1
}

function proxy_set_strict(p, key, value) {
  if (!proxy_set(p, key, value, p)) trap_returned($key("set"), key, "falsish", "")
  return undefined
}

function proxy_has(p, key) {
  const trap = proxy_trap(p, $key("has"))
  const target = p[0]
  if (trap === undefined) return has_property(target, key)
  if (truthy(call2(trap, p[1], target, shown_key(key)))) return 1
  if (own_property(target, key) !== MISSING) {
    if (fixed_descriptor(target, key) !== undefined) trap_returned($key("has"), key, "falsish",
      " which exists in the proxy target as non-configurable")
    if (object_is_extensible(undefined, target) === false) trap_returned($key("has"), key, "falsish",
      " but the proxy target is not extensible")
  }
  return 0
}

function proxy_delete(p, key) {
  const trap = proxy_trap(p, $key("deleteProperty"))
  const target = p[0]
  if (trap === undefined) return try_delete(target, key)
  if (!truthy(call2(trap, p[1], target, shown_key(key)))) return 0
  if (own_property(target, key) !== MISSING) {
    if (fixed_descriptor(target, key) !== undefined) trap_returned($key("deleteProperty"), key, "truish",
      " which is non-configurable in the proxy target")
    if (object_is_extensible(undefined, target) === false) trap_returned($key("deleteProperty"), key, "truish",
      " but the proxy target is non-extensible")
  }
  return 1
}

function proxy_keys(p) {
  // The keys of the own properties.
  const trap = proxy_trap(p, $key("ownKeys"))
  const target = p[0]
  if (trap === undefined) return own_keys(target)
  const given = call1(trap, p[1], target)
  if (!is_object(given)) type_error("CreateListFromArrayLike called on non-object")
  const list = array_like(given)
  const found = new_list()
  for (let i = 0; i < list[1]; i++) {
    const item = element(list, i)
    if (!$is_text(item) && !is_symbol(item)) type_error(concat(brief_value(item), " is not a valid property name"))
    const key = to_key(item)
    if (has_key(found, key)) type_error("'ownKeys' on proxy: trap returned duplicate entries")
    append(found, key)
  }
  const fixed = object_is_extensible(undefined, target) === false
  const own = own_keys(target)
  for (let i = 0; i < own[1]; i++) {
    const key = own[0][i]
    if (!has_key(found, key)) if (fixed || fixed_descriptor(target, key) !== undefined)
      type_error(join4("'ownKeys' on proxy: trap result did not include '", key_name(key), "'", ""))
  }
  if (fixed && found[1] !== own[1])
    type_error("'ownKeys' on proxy: trap returned extra keys but proxy target is non-extensible")
  return found
}

function has_key(list, key) {
  for (let i = 0; i < list[1]; i++) if (same_value(list[0][i], key)) return 1
  return 0
}

function visit_proxy(p, kind) {
  // `visit_own` of a proxy. The names alone ask for no descriptor.
  const keys = proxy_keys(p)
  const found = new_list()
  for (let i = 0; i < keys[1]; i++) {
    const key = keys[0][i]
    if (is_symbol(key)) continue
    if (kind !== 3) if (!shows(p, key)) continue
    append(found, visited(key, kind === 1 || kind === 2 ? proxy_get(p, key, p) : undefined, kind))
  }
  return found
}

function copy_proxy(target, source, taken, assigns) {
  // Give an object the enumerable own properties, without those that a pattern has taken.
  const keys = proxy_keys(source)
  for (let i = 0; i < keys[1]; i++) {
    const key = keys[0][i]
    let wanted = 1
    if (taken !== undefined) for (let k = 0; k < taken.length; k++) if (same_value(taken[k], key)) wanted = 0
    if (wanted) if (shows(source, key)) {
      const value = proxy_get(source, key, source)
      if (assigns) set(target, key, value)
      else define(target, key, value)
    }
  }
  return undefined
}

function proxy_descriptor(p, key) {
  const trap = proxy_trap(p, $key("getOwnPropertyDescriptor"))
  const target = p[0]
  if (trap === undefined) return own_descriptor(target, key)
  const given = call2(trap, p[1], target, shown_key(key))
  const name = $key("getOwnPropertyDescriptor")
  if (given !== undefined && !is_object(given)) type_error(join4(
    "'getOwnPropertyDescriptor' on proxy: trap returned neither object nor undefined for property '", key_name(key), "'", ""))
  const own = own_descriptor(target, key)
  const open = object_is_extensible(undefined, target)
  if (given === undefined) {
    if (own === undefined) return undefined
    if (get(own, $key("configurable")) === false)
      trap_returned(name, key, "undefined", " which is non-configurable in the proxy target")
    if (!open) trap_returned(name, key, "undefined", " which exists in the non-extensible proxy target")
    return undefined
  }
  const found = new_object(OBJECT_PROTOTYPE)
  if (describes(given, $key("get")) || describes(given, $key("set"))) {
    define(found, $key("get"), described_function(given, $key("get"), undefined, "Getter must be a function: "))
    define(found, $key("set"), described_function(given, $key("set"), undefined, "Setter must be a function: "))
  } else {
    define(found, $key("value"), get(given, $key("value")))
    define(found, $key("writable"), described_flag(given, $key("writable"), 4, 4) ? false : true)
  }
  define(found, $key("enumerable"), described_flag(given, $key("enumerable"), 1, 1) ? false : true)
  define(found, $key("configurable"), described_flag(given, $key("configurable"), 8, 8) ? false : true)
  if (own === undefined ? !open : get(own, $key("configurable")) === false && get(found, $key("configurable")) === true)
    trap_returned(name, key, "descriptor", " that is incompatible with the existing property in the proxy target")
  if (get(found, $key("configurable")) === false)
    if (own === undefined || get(own, $key("configurable")) === true) type_error(join4(
      "'getOwnPropertyDescriptor' on proxy: trap reported non-configurability for property '", key_name(key),
      "' which is either non-existent or configurable in the proxy target", ""))
  return found
}

function proxy_define(p, key, descriptor) {
  // Whether the proxy took the property: the answer of `define_own`.
  const trap = proxy_trap(p, $key("defineProperty"))
  const target = p[0]
  if (trap === undefined) return define_own(target, key, descriptor)
  const given = new_object(OBJECT_PROTOTYPE)
  const names = ["value", "writable", "get", "set", "enumerable", "configurable"]
  for (let i = 0; i < names.length; i++) {
    const name = to_key(names[i])
    if (describes(descriptor, name)) define(given, name, i === 0 || i === 2 || i === 3 ? get(descriptor, name)
      : truthy(get(descriptor, name)) ? true : false)
  }
  if (!truthy(call3(trap, p[1], target, shown_key(key), given))) return 3
  const fixed = describes(given, $key("configurable")) && get(given, $key("configurable")) === false
  const own = own_descriptor(target, key)
  if (own === undefined) {
    if (object_is_extensible(undefined, target) === false)
      trap_returned($key("defineProperty"), key, "truish for adding property", " to the non-extensible proxy target")
    if (fixed) type_error(join4("'defineProperty' on proxy: trap returned truish for defining non-configurable property '",
      key_name(key), "' which is either non-existent or configurable in the proxy target", ""))
  } else if (fixed && get(own, $key("configurable")) === true)
    type_error(join4("'defineProperty' on proxy: trap returned truish for defining non-configurable property '",
      key_name(key), "' which is either non-existent or configurable in the proxy target", ""))
  return 0
}

function proxy_prototype(p) {
  const trap = proxy_trap(p, $key("getPrototypeOf"))
  const target = p[0]
  if (trap === undefined) return object_get_prototype_of(undefined, target)
  const found = call1(trap, p[1], target)
  if (found !== null && !is_object(found))
    type_error("'getPrototypeOf' on proxy: trap returned neither object nor null")
  if (object_is_extensible(undefined, target) === false)
    if (!same_value(found, object_get_prototype_of(undefined, target)))
      type_error("'getPrototypeOf' on proxy: proxy target is non-extensible but the trap did not return its actual prototype")
  return found
}

function proxy_set_prototype(p, prototype) {
  // Whether the proxy took the prototype.
  const trap = proxy_trap(p, $key("setPrototypeOf"))
  const target = p[0]
  if (trap === undefined) {
    object_set_prototype_of(undefined, target, prototype)
    return 1
  }
  if (!truthy(call2(trap, p[1], target, prototype))) return 0
  if (object_is_extensible(undefined, target) === false)
    if (!same_value(prototype, object_get_prototype_of(undefined, target)))
      type_error("'setPrototypeOf' on proxy: trap returned truish for setting a new prototype on the non-extensible proxy target")
  return 1
}

function proxy_extensible(p) {
  const trap = proxy_trap(p, $key("isExtensible"))
  const target = p[0]
  const real = object_is_extensible(undefined, target)
  if (trap === undefined) return real
  const found = truthy(call1(trap, p[1], target)) ? true : false
  if (found !== real) type_error(join4(
    "'isExtensible' on proxy: trap result does not reflect extensibility of proxy target (which is '", to_text(real), "')", ""))
  return found
}

function proxy_prevent(p) {
  // Whether the proxy takes no new properties any more.
  const trap = proxy_trap(p, $key("preventExtensions"))
  const target = p[0]
  if (trap === undefined) {
    object_prevent_extensions(undefined, target)
    return 1
  }
  if (!truthy(call1(trap, p[1], target))) return 0
  if (object_is_extensible(undefined, target) === true)
    type_error("'preventExtensions' on proxy: trap returned truish but the proxy target is extensible")
  return 1
}

function proxy_limit(p, level) {
  // Object.preventExtensions (2), Object.seal (8) and Object.freeze (12), as the specification writes them.
  if (proxy_trap(p, $key("preventExtensions")) === undefined && proxy_trap(p, $key("ownKeys")) === undefined &&
      proxy_trap(p, $key("getOwnPropertyDescriptor")) === undefined && proxy_trap(p, $key("defineProperty")) === undefined) {
    if (level === 2) object_prevent_extensions(undefined, p[0])
    else if (level === 8) object_seal(undefined, p[0])
    else object_freeze(undefined, p[0])
    return p
  }
  if (!proxy_prevent(p)) type_error("'preventExtensions' on proxy: trap returned falsish")
  if (level === 2) return p
  const keys = proxy_keys(p)
  for (let i = 0; i < keys[1]; i++) {
    const own = level === 12 ? proxy_descriptor(p, keys[0][i]) : undefined
    if (level === 12 && own === undefined) continue
    const wanted = new_object(OBJECT_PROTOTYPE)
    define(wanted, $key("configurable"), false)
    if (level === 12) if (own_property(own, $key("get")) === MISSING) define(wanted, $key("writable"), false)
    define_described(p, keys[0][i], wanted)
  }
  return p
}

function proxy_limited(p, level) {
  // Object.isSealed (8) and Object.isFrozen (12).
  if (proxy_extensible(p) === true) return false
  const keys = proxy_keys(p)
  for (let i = 0; i < keys[1]; i++) {
    const own = proxy_descriptor(p, keys[0][i])
    if (own === undefined) continue
    if (get(own, $key("configurable")) === true) return false
    if (level === 12) if (get(own, $key("writable")) === true) return false
  }
  return true
}

function proxy_is_array(p) {
  let value = p
  while ($is(value, PROXY)) {
    if (value[1] === undefined) type_error("Cannot perform 'IsArray' on a proxy that has been revoked")
    value = value[0]
  }
  return $is(value, ARRAY)
}

function proxy_inherits(p, prototype) {
  let holder = proxy_prototype(p)
  while (holder !== null) {
    if ($identical(holder, prototype)) return 1
    holder = object_get_prototype_of(undefined, holder)
  }
  return 0
}

function proxy_class(p) {
  // What a message calls the proxy.
  let value = p
  while ($is(value, PROXY)) value = value[0]
  return value === null ? "#<Object>" : outline(value)
}

function ordinary_set(target, key, value, self) {
  // OrdinarySet: whether the property has the value now.
  if ($is(target, PROXY)) return proxy_set(target, key, value, self)
  let holder = target
  let own = own_descriptor(holder, key)
  while (own === undefined) {
    holder = object_get_prototype_of(undefined, holder)
    if (holder === null) break
    if ($is(holder, PROXY)) return proxy_set(holder, key, value, self)
    own = standard_prototype(holder) ? inherited_setter(key) : own_descriptor(holder, key)
  }
  if (own !== undefined) {
    if (own_property(own, $key("get")) !== MISSING) {
      const setter = get(own, $key("set"))
      if (setter === undefined) return 0
      call1(setter, self, value)
      return 1
    }
    if (get(own, $key("writable")) === false) return 0
  }
  if (!is_object(self)) return 0
  const old = own_descriptor(self, key)
  const wanted = new_object(OBJECT_PROTOTYPE)
  define(wanted, $key("value"), value)
  if (old !== undefined) {
    if (own_property(old, $key("get")) !== MISSING || get(old, $key("writable")) === false) return 0
  } else {
    define(wanted, $key("writable"), true)
    define(wanted, $key("enumerable"), true)
    define(wanted, $key("configurable"), true)
  }
  return define_own(self, key, wanted) === 0
}

function standard_prototype(holder) {
  return $is(holder, OBJECT) ? holder[4] & 64 : 0
}

function inherited_setter(key) {
  // The methods of the standard library are writable, and so they are in nobody's way.
  if (key === $key("__proto__")) unsupported("builtin: __proto__ through Reflect.set or a Proxy")
  return undefined
}

function try_delete(target, key) {
  // Whether the own property is gone.
  if ($is(target, PROXY)) return proxy_delete(target, key)
  if (fixed_descriptor(target, key) !== undefined) return 0
  return delete_property(target, key)
}

function reflect_set(self, values) {
  const target = argument(values, 0)
  reflect_target(target, "set")
  const receiver = values.length < 4 ? target : values[3]
  return ordinary_set(target, to_key(argument(values, 1)), argument(values, 2), receiver) ? true : false
}

function reflect_define(self, target, key, descriptor) {
  reflect_target(target, "defineProperty")
  return define_own(target, to_key(key), descriptor) === 0 ? true : false
}

function reflect_descriptor(self, target, key) {
  reflect_target(target, "getOwnPropertyDescriptor")
  return own_descriptor(target, to_key(key))
}

function reflect_prevent(self, target) {
  reflect_target(target, "preventExtensions")
  if ($proxies()) if ($is(target, PROXY)) return proxy_prevent(target) ? true : false
  object_prevent_extensions(undefined, target)
  return true
}

function reflect_extensible(self, target) {
  reflect_target(target, "isExtensible")
  return object_is_extensible(undefined, target)
}

function reflect_set_prototype(self, target, prototype) {
  reflect_target(target, "setPrototypeOf")
  if (prototype !== null && !is_object(prototype))
    type_error(concat("Object prototype may only be an Object or null: ", to_text(prototype)))
  if ($proxies()) if ($is(target, PROXY)) return proxy_set_prototype(target, prototype) ? true : false
  if (object_is_extensible(undefined, target) === false)
    return same_value(object_get_prototype_of(undefined, target), prototype) ? true : false
  let holder = prototype
  while (is_object(holder)) {
    if ($identical(holder, target)) return false
    holder = object_get_prototype_of(undefined, holder)
  }
  object_set_prototype_of(undefined, target, prototype)
  return true
}
'''

PROXY = r'''
class Proxy {
  constructor(target, handler) { return $make_proxy(target, handler) }
  static revocable(target, handler) {
    const proxy = $make_proxy(target, handler)
    return { proxy, revoke: () => { $revoke_proxy(proxy) } }
  }
}
'''
CLASSES = {"Proxy": PROXY}
