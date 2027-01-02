"""Routines of the runtime: strings, Object, Math, Number, functions and the console.

A routine for a method or function of the standard library takes `this` first.
"""

SOURCE = r'''
function global_string(self, values) {
  if (values.length === 0) return ""
  if ($special_kind(values[0]) === SYMBOL) return symbol_name(values[0])
  return to_text(values[0])
}

function global_number(self, values) {
  return values.length === 0 ? 0 : to_number(values[0])
}

function global_boolean(self, value) {
  return truthy(value) ? true : false
}

function boolean_to_text(self) {
  if (self !== true && self !== false) type_error("Boolean.prototype.toString requires that 'this' be a Boolean")
  return to_text(self)
}

function boolean_value_of(self) {
  if (self !== true && self !== false) type_error("Boolean.prototype.valueOf requires that 'this' be a Boolean")
  return self
}

function is_finite_number(value) {
  if ($is_integer(value)) return 1
  return $is_float(value) && $float_less(float_size(value), INFINITY)
}

function global_is_nan(self, value) {
  return number_is_nan(self, to_number(value))
}

function global_is_finite(self, value) {
  return is_finite_number(to_number(value)) ? true : false
}

function number_is_nan(self, value) {
  return $is_float(value) && !$float_equal(value, value) ? true : false
}

function number_is_finite(self, value) {
  return is_finite_number(value) ? true : false
}

function number_is_integer(self, value) {
  if ($is_integer(value)) return true
  if (!is_finite_number(value)) return false
  // Beyond 2**53 every number is integral.
  return $float_less(float_size(value), $float(9007199254740992)) && !$float_equal(value, $float(0)) ? false : true
}

function number_is_safe_integer(self, value) {
  return $is_integer(value) || $is_float(value) && $float_equal(value, $float(0)) ? true : false
}

function math_floor(self, value) {
  const found = to_number(value)
  if ($is_integer(found) || !$float_less(float_size(found), $float(9007199254740992))) return found
  if ($float_equal(found, $float(0))) return found
  const whole = $integer_of_float(found)
  return $float_less(found, $float_of_integer(whole)) ? whole - 1 : whole
}

function math_ceil(self, value) {
  const found = to_number(value)
  return $is_integer(found) ? found : negate(math_floor(undefined, negate(found)))
}

function math_trunc(self, value) {
  const found = to_number(value)
  if ($is_integer(found)) return found
  return $float_less(found, $float(0)) ? math_ceil(undefined, found) : math_floor(undefined, found)
}

function math_round(self, value) {
  const found = to_number(value)
  if ($is_integer(found) || !$float_less(float_size(found), $float(9007199254740992))) return found
  const low = math_floor(undefined, found)
  if (!$is_integer(low)) return low
  const rounded = $float_less($float_subtract(found, $float_of_integer(low)), $float(0.5)) ? low : low + 1
  return rounded === 0 && $float_less(found, $float(0)) ? MINUS_ZERO : rounded
}

function math_sqrt(self, value) {
  return number($float_sqrt(as_float(to_number(value))))
}

function math_atan2(self, y, x) {
  const height = as_float(to_number(y))
  return number($float_atan2(height, as_float(to_number(x))))
}

function math_abs(self, value) {
  const found = to_number(value)
  if ($is_integer(found)) return found < 0 ? -found : found
  return number(float_size(found))
}

function math_sign(self, value) {
  const found = to_number(value)
  if ($is_integer(found)) return found < 0 ? -1 : found > 0
  if ($float_less($float(0), found)) return 1
  return $float_less(found, $float(0)) ? -1 : found
}

function extreme(values, start, sign) {
  let found = start
  for (let i = 0; i < values.length; i++) {
    const value = to_number(values[i])
    if (number_is_nan(undefined, value) === true) found = value
    if (number_is_nan(undefined, found) === false) {
      const order = compare(value, found)
      if (order === sign) found = value
      // Of two zeros the negative one is smaller.
      if (order === 0) if (sign < 0 ? $is_float(value) : $is_float(found)) found = value
    }
  }
  return found
}

function math_max(self, values) {
  return extreme(values, MINUS_INFINITY, 1)
}

function math_min(self, values) {
  return extreme(values, INFINITY, -1)
}

function math_pow(self, a, b) {
  return power(a, b)
}

function math_imul(self, a, b) {
  const left = to_int32(a)
  return signed32(left * to_int32(b))
}

function math_clz32(self, value) {
  return 32 - bit_length(to_int32(value) & 4294967295)
}

function need_object(value) {
  if (value === undefined || value === null) type_error("Cannot convert undefined or null to object")
  return undefined
}

function enumerable(object, entry) {
  return $is(entry, PROPERTY) ? !(entry[2] & 1) : !(object[4] & 1)
}

function visit_own(value, kind) {
  // The own enumerable properties: 0 their names, 1 their values, 2 pairs, 3 all names.
  need_object(value)
  const found = new_list()
  const tag = $tag_of(value)
  if (tag === ARRAY) {
    for (let i = 0; i < value[1]; i++) if (has_element(value, i)) append(found, visited(i, value[0][i], kind))
    if (kind === 3) append(found, "length")
  }
  if (tag === TEXT) {
    for (let i = 0; i < value.length / 2; i++) append(found, visited(i, slice_text(value, i, i + 1), kind))
    if (kind === 3) append(found, "length")
  }
  const callable = tag === FUNCTION || tag === CLASS
  if (kind === 3 && callable) unsupported("builtin: Object.getOwnPropertyNames of a function")
  const object = tag === OBJECT ? value : tag === ARRAY ? value[2] : callable ? value[3] : undefined
  if (object === undefined) return found
  let i = 0
  while (i < object[2]) {
    const key = object[1][i * 2]
    const entry = object[1][i * 2 + 1]
    if (key === NAME && kind === 3) append(found, "constructor")
    const linked = key === constructor_key && own_entry(object, NAME) !== MISSING
    if ($special_kind(key) < SYMBOL && (kind === 3 ? !linked : enumerable(object, entry)))
      append(found, visited(key, kind === 0 || kind === 3 ? undefined : property_get_plain(entry, value), kind))
    i = i + 1
  }
  return found
}

function visited(key, value, kind) {
  if (kind === 1) return value
  return kind === 2 ? array_of([key_name(key), value]) : key_name(key)
}

function object_keys(self, value) {
  return visit_own(value, 0)
}

function object_values(self, value) {
  return visit_own(value, 1)
}

function object_entries(self, value) {
  return visit_own(value, 2)
}

function object_names(self, value) {
  return visit_own(value, 3)
}

function assign_all(target, source) {
  // The spread in an object literal: own properties, defined in the target.
  if (!is_object(source) && !$is_text(source)) return undefined
  const pairs = visit_own(source, 2)
  for (let i = 0; i < pairs[1]; i++) define(target, key_of_text(pairs[0][i][0][0]), pairs[0][i][0][1])
  return undefined
}

function object_rest(source, taken) {
  const found = new_object(OBJECT_PROTOTYPE)
  assign_all(found, source)
  for (let i = 0; i < taken.length; i++) delete_own(found, taken[i])
  return found
}

function object_assign(self, values) {
  const target = argument(values, 0)
  need_object(target)
  for (let i = 1; i < values.length; i++) {
    const source = values[i]
    if (source !== undefined && source !== null) {
      const names = visit_own(source, 0)
      for (let k = 0; k < names[1]; k++) {
        const key = key_of_text(names[0][k])
        set(target, key, get(source, key))
      }
    }
  }
  return target
}

function object_from_entries(self, source) {
  const found = new_object(OBJECT_PROTOTYPE)
  const items = iterate(source, undefined)
  let i = 0
  while (has_more(items, i)) {
    const item = next_item(items, i)
    if (!is_object(item)) type_error(join4("Iterator value ", to_text(item), " is not an entry object", ""))
    define(found, to_key(get(item, 0)), get(item, 1))
    i = i + 1
  }
  return found
}

function limit_object(value, flags) {
  // Take away the permission to add (2) or also to change (4) the properties.
  if ($is(value, OBJECT)) {
    value[4] = value[4] | flags
    if (flags & 4) for (let i = 0; i < value[2]; i++) {
      const entry = value[1][i * 2 + 1]
      if ($is(entry, PROPERTY)) entry[2] = entry[2] | 4
    }
    return value
  }
  if ($is(value, ARRAY)) {
    value[3] = value[3] | flags
    return value
  }
  if (is_object(value)) unsupported("builtin: Object.freeze of a function, a Map or a Set")
  return value
}

function object_freeze(self, value) {
  return limit_object(value, 6)
}

function object_prevent_extensions(self, value) {
  return limit_object(value, 2)
}

function object_is_frozen(self, value) {
  if ($is(value, OBJECT)) return value[4] & 4 || value[4] & 2 && value[2] === 0 ? true : false
  if ($is(value, ARRAY)) return value[3] & 4 || value[3] & 2 && value[1] === 0 ? true : false
  return is_object(value) ? false : true
}

function object_is_extensible(self, value) {
  if ($is(value, OBJECT)) return value[4] & 2 ? false : true
  if ($is(value, ARRAY)) return value[3] & 2 ? false : true
  return is_object(value) ? true : false
}

function object_create(self, prototype, properties) {
  if (properties !== undefined) unsupported("builtin: Object.create with properties")
  if (prototype !== null && !$is(prototype, OBJECT)) {
    if (is_object(prototype)) unsupported("builtin: Object.create with this kind of prototype")
    type_error(concat("Object prototype may only be an Object or null: ", to_text(prototype)))
  }
  return new_object(prototype)
}

function object_get_prototype_of(self, value) {
  if ($is(value, OBJECT)) if (value[0] !== OBJECT_PROTOTYPE) return value[0]
  unsupported("builtin: the prototype objects of the standard library")
}

function object_is(self, a, b) {
  return same_value(a, b) ? true : false
}

function object_has_own(self, value, key) {
  need_object(value)
  return own_property(value, to_key(key)) !== MISSING ? true : false
}

function object_define_property(self, target, name, descriptor) {
  if (!is_object(target)) type_error("Object.defineProperty called on non-object")
  if (!is_object(descriptor)) type_error(concat("Property description must be an object: ", to_text(descriptor)))
  const key = to_key(name)
  let holder = target
  if (!$is(target, OBJECT)) {
    if (!is_function_object(target) || key === $key("length") || key === $key("prototype"))
      unsupported("builtin: Object.defineProperty of this kind of object")
    holder = properties_of(target)
  }
  if (own_entry(holder, key) !== MISSING) unsupported("builtin: Object.defineProperty of an existing property")
  if (holder[4] & 2) type_error("Cannot define property, object is not extensible")
  const getter = get(descriptor, $key("get"))
  const setter = get(descriptor, $key("set"))
  let flags = truthy(get(descriptor, $key("enumerable"))) ? 0 : 1
  if (getter !== undefined || setter !== undefined) {
    if ($is(target, CLASS)) if (key === $key("name")) rename_class(target, undefined)
    insert(holder, key, $make(PROPERTY, getter, setter, flags | 2))
    return target
  }
  if (!truthy(get(descriptor, $key("writable")))) flags = flags | 4
  const value = get(descriptor, $key("value"))
  if ($is(target, CLASS)) if (key === $key("name")) rename_class(target, value)
  insert(holder, key, $make(PROPERTY, value, undefined, flags))
  return target
}

function object_has_own_property(self, key) {
  const name = to_key(key)
  need_object(self)
  return own_property(self, name) !== MISSING ? true : false
}

function object_property_is_enumerable(self, key) {
  const name = to_key(key)
  const entry = own_property(self, name)
  if (entry === MISSING) return false
  if ($is(self, OBJECT)) return enumerable(self, entry) ? true : false
  return $is_integer(name) ? true : false
}

function object_is_prototype_of(self, value) {
  if (!$is(value, OBJECT)) return false
  let holder = value[0]
  while ($is(holder, OBJECT)) {
    if ($identical(holder, self)) return true
    holder = holder[0]
  }
  return false
}

function object_to_text(self) {
  const tag = $tag_of(self)
  if (self === undefined) return "[object Undefined]"
  if (self === null) return "[object Null]"
  if (tag === ARRAY) return "[object Array]"
  if (tag === OBJECT && self[4] & 8) return "[object Arguments]"
  if (tag === FUNCTION || tag === CLASS) return "[object Function]"
  if (tag === TEXT) return "[object String]"
  if (self === true || self === false) return "[object Boolean]"
  if (tag === 0 || tag === FLOAT) return "[object Number]"
  if (tag === MAP) return self[1] === undefined ? "[object Set]" : "[object Map]"
  if (tag === PROMISE) return "[object Promise]"
  if (tag === ITERATOR) {
    if (self[0] === 8) return "[object Generator]"
    unsupported("builtin: the text of an iterator")
  }
  return is_error(self) ? "[object Error]" : "[object Object]"
}

function object_value_of(self) {
  need_object(self)
  return self
}

function function_to_text(self) {
  unsupported("function-text: the source text of a function")
}

function function_call(self, values) {
  if (!$is(self, FUNCTION)) not_callable(self, "the value")
  return call_packed(self, argument(values, 0), drop_first(values, 1))
}

function drop_first(values, count) {
  if (values.length <= count) return $new_array(0, undefined)
  const found = $new_array(values.length - count, undefined)
  for (let i = count; i < values.length; i++) found[i - count] = values[i]
  return found
}

function function_apply(self, receiver, values) {
  if (!$is(self, FUNCTION)) not_callable(self, "the value")
  if (values === undefined || values === null) return call0(self, receiver)
  if (!$is(values, ARRAY)) {
    if (!is_object(values)) type_error("CreateListFromArrayLike called on non-object")
    return call_packed(self, receiver, exact_elements(array_from(undefined, values, undefined, undefined)))
  }
  return call_packed(self, receiver, exact_elements(values))
}

function function_bind(self, values) {
  if (!$is(self, FUNCTION)) not_callable(self, "the value")
  const receiver = argument(values, 0)
  const first = drop_first(values, 1)
  const code = $code((ignored, more) => {
    const all = $new_array(first.length + more.length, undefined)
    for (let i = 0; i < first.length; i++) all[i] = first[i]
    for (let i = 0; i < more.length; i++) all[i + first.length] = more[i]
    return call_packed(self, receiver, all)
  })
  const length = self[2] % 256 - first.length
  const others = new_object(null)
  define_hidden(others, $key("name"), concat("bound ", function_name(self[2] / 256)))
  return $make(FUNCTION, code, PACKED, length < 0 ? 0 : length, others)
}

function console_log(self, values) {
  $write(utf8(concat(log_text(values), "\n")))
  return undefined
}

function console_error(self, values) {
  $write_error(utf8(concat(log_text(values), "\n")))
  return undefined
}
'''

# These come from the platform's mathematical library.
SOURCE += "".join(f"""
function math_{name}(self, value) {{
  return number($float_{operation}(as_float(to_number(value))))
}}
""" for name, operation in [("fround", "single"), *((name, name) for name in (
    "exp", "expm1", "log", "log1p", "log2", "log10", "cbrt", "sin", "cos", "tan", "asin", "acos", "atan", "sinh", "cosh",
    "tanh", "asinh", "acosh", "atanh"))])
