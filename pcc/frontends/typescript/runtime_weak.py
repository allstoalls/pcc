"""`WeakMap` and `WeakSet`.

An entry is kept in its key, under a token that only the collection has. So the key does not live on because of
the collection, the value ends with the key, and no table has to be cleaned. A collection is an object whose first
slot, with the private key `DATA`, holds the token.
"""

SOURCE = r'''
function make_weak(object) {
  insert(object, DATA, $make(TUPLE, 0))
  object[4] = object[4] | 32768
  return undefined
}

function weak_token(value, name) {
  if ($is(value, OBJECT)) if (value[4] & 32768) return value[1][1]
  type_error(join4("Method ", name, " called on incompatible receiver ", receiver_text(value)))
}

function weak_holder(key) {
  // The object in which a key keeps its entries, or undefined as long as there is none.
  const tag = $tag_of(key)
  if (tag === OBJECT) return key
  if (tag === ARRAY) return key[2]
  if ($proxies()) if (tag === PROXY) return key[2]
  return tag === FUNCTION || tag === CLASS ? key[3] : undefined
}

function weak_set(self, name, key, value) {
  const token = weak_token(self, name)
  if (!is_object(key)) type_error(concat("Invalid value used ", $is_text(name) && text_equal(name, "WeakSet.prototype.add")
    ? "in weak set" : "as weak map key"))
  if ($is(key, ARRAY) || $proxies() && $is(key, PROXY)) if (key[2] === undefined) key[2] = new_object(null)
  if (is_function_object(key)) properties_of(key)
  const holder = weak_holder(key)
  if (holder === undefined) unsupported("weak-key: a key of this kind in a WeakMap or WeakSet")
  const at = find(holder[1], holder[2] * 2, token)
  if (at < 0) insert(holder, token, value)
  else holder[1][at] = value
  return self
}

function weak_get(self, name, key) {
  // The value, or MISSING.
  const token = weak_token(self, name)
  const holder = weak_holder(key)
  return holder === undefined ? MISSING : own_entry(holder, token)
}

function weak_value(self, key) {
  const found = weak_get(self, "WeakMap.prototype.get", key)
  return found === MISSING ? undefined : found
}

function weak_has(self, name, key) {
  return weak_get(self, name, key) === MISSING ? false : true
}

function weak_delete(self, name, key) {
  const token = weak_token(self, name)
  const holder = weak_holder(key)
  if (holder === undefined) return false
  const at = find(holder[1], holder[2] * 2, token)
  if (at < 0) return false
  remove_entry(holder, token, at)
  return true
}
'''

MAP = r'''
class WeakMap {
  constructor(entries) {
    $make_weak(this)
    if (entries === undefined || entries === null) return
    const add = this.set
    for (const entry of entries) {
      if (typeof entry !== "object" || entry === null)
        throw new TypeError("Iterator value " + String(entry) + " is not an entry object")
      add.call(this, entry[0], entry[1])
    }
  }
  get(key) { return $weak_value(this, key) }
  set(key, value) { return $weak_set(this, "WeakMap.prototype.set", key, value) }
  has(key) { return $weak_has(this, "WeakMap.prototype.has", key) }
  delete(key) { return $weak_delete(this, "WeakMap.prototype.delete", key) }
  get [Symbol.toStringTag]() { return "WeakMap" }
}
'''

SET = r'''
class WeakSet {
  constructor(values) {
    $make_weak(this)
    if (values === undefined || values === null) return
    const add = this.add
    for (const value of values) add.call(this, value)
  }
  add(value) { return $weak_set(this, "WeakSet.prototype.add", value, true) }
  has(value) { return $weak_has(this, "WeakSet.prototype.has", value) }
  delete(value) { return $weak_delete(this, "WeakSet.prototype.delete", value) }
  get [Symbol.toStringTag]() { return "WeakSet" }
}
'''
CLASSES = {"WeakMap": MAP, "WeakSet": SET}
