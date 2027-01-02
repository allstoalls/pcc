"""Routines of the runtime: bigint.

    BIGINT    the value as an integer word if it is small, else its bytes in two's complement, the lowest first

Small is what fits in 62 bits, so the sum of two small values is still a word.
The choice is unique, and the bytes are as few as possible. The arithmetic of
large values is that of `freestanding_integers.py`, which all languages share.
Other routines mention bigint under `$bigints()` only, so that a program
without them contains nothing of this.
"""

SOURCE = r'''
function bigint_from(value) {
  if (value >= -2305843009213693952 && value < 2305843009213693952) return $make(BIGINT, value)
  return $make(BIGINT, word_bytes(value))
}

function word_bytes(value) {
  const found = $new_text(8)
  let rest = value
  for (let i = 0; i < 8; i++) {
    $set_text_byte(found, i, rest & 255)
    rest = rest >> 8
  }
  let size = 8
  while (size > 0) {
    const last = $text_byte(found, size - 1)
    const below = size > 1 ? $text_byte(found, size - 2) >> 7 : 0
    if (last !== (below ? 255 : 0)) break
    size = size - 1
  }
  return first_bytes(found, size)
}

function first_bytes(bytes, size) {
  if (size === bytes.length) return bytes
  const found = $new_text(size)
  $copy_text(found, 0, bytes, 0, size)
  return found
}

function bigint_bytes(value) {
  const held = value[0]
  return $is_integer(held) ? word_bytes(held) : held
}

function bigint_of_bytes(bytes, size) {
  // The value of the first bytes, which are as few as possible.
  const top = size === 0 ? 0 : $text_get_i8(bytes, size - 1)
  if (size > 8 || size === 8 && (top < -32 || top >= 32)) return $make(BIGINT, first_bytes(bytes, size))
  let found = top
  for (let i = size - 2; i >= 0; i = i - 1) found = found << 8 | $text_byte(bytes, i)
  return $make(BIGINT, found)
}

function bigint_room(size) {
  // V8 has the same limit of 2**30 bits.
  if (size > 134217744) range_error("Maximum BigInt size exceeded")
  return $new_text(size)
}

function bigint_made(bytes, size) {
  if (size > 134217729) range_error("Maximum BigInt size exceeded")
  return bigint_of_bytes(bytes, size)
}

function to_numeric(value) {
  const found = to_primitive(value, 0)
  return $is(found, BIGINT) ? found : to_number(found)
}

function needs_numeric(a, b) {
  // Whether an operator has to look for bigint values in its operands.
  return $is(a, BIGINT) || $is(b, BIGINT) || is_object(a) || is_object(b)
}

function bigint_operation(a, b, kind) {
  // 0 +, 1 -, 2 *, 3 /, 4 %, 5 **, 6 &, 7 |, 8 ^, 9 <<, 10 >>, 11 >>>. One of the operands is a bigint.
  if (!$is(a, BIGINT) || !$is(b, BIGINT)) type_error("Cannot mix BigInt and other types, use explicit conversions")
  const x = a[0]
  const y = b[0]
  if (kind === 5) return bigint_power(a, b)
  if (kind === 9) return bigint_shift(a, y, 1)
  if (kind === 10) return bigint_shift(a, y, -1)
  if (kind === 11) type_error("BigInts have no unsigned right shift, use >> instead")
  if ($is_integer(x) && $is_integer(y)) {
    if (kind === 0) return bigint_from(x + y)
    if (kind === 1) return bigint_from(x - y)
    if (kind === 2) {
      if (!$product_overflows(x, y)) return bigint_from(x * y)
    } else if (kind < 5) {
      if (y === 0) range_error("Division by zero")
      return bigint_from(kind === 3 ? x / y : x % y)
    } else return $make(BIGINT, kind === 6 ? x & y : kind === 7 ? x | y : x ^ y)
  }
  return bigint_long(bigint_bytes(a), bigint_bytes(b), kind)
}

function bigint_long(p, q, kind) {
  const longer = p.length > q.length ? p.length : q.length
  const out = bigint_room(kind === 2 ? p.length + q.length + 8 : kind === 3 || kind === 4 ? 2 * p.length + q.length + 32
    : longer + 4)
  const room = out.length
  let size = 0
  if (kind === 0)
    size = $c("pcc_integer_add", "text,i64,text,i64,text,i64", "i64", out, room, p, p.length, q, q.length)
  else if (kind === 1)
    size = $c("pcc_integer_subtract", "text,i64,text,i64,text,i64", "i64", out, room, p, p.length, q, q.length)
  else if (kind === 2)
    size = $c("pcc_integer_multiply", "text,i64,text,i64,text,i64", "i64", out, room, p, p.length, q, q.length)
  else if (kind < 5)
    size = $c("pcc_integer_divide", "text,i64,text,i64,text,i64,i64", "i64", out, room, p, p.length, q, q.length, kind - 3)
  else
    size = $c("pcc_integer_bitwise", "text,i64,text,i64,text,i64,i64", "i64", out, room, p, p.length, q, q.length, kind - 6)
  if (size < 0) range_error("Division by zero")
  return bigint_made(out, size)
}

function bigint_shift(value, by, direction) {
  // value * 2**(by * direction), rounded down.
  const x = value[0]
  if (x === 0) return value
  const left = ($is_integer(by) ? by < 0 : $text_get_i8(by, by.length - 1) < 0) === direction < 0
  if (!$is_integer(by) || by > 1073741824 || by < -1073741824) {
    if (left) range_error("Maximum BigInt size exceeded")
    return $make(BIGINT, ($is_integer(x) ? x < 0 : $text_get_i8(x, x.length - 1) < 0) ? -1 : 0)
  }
  const count = by < 0 ? -by : by
  if ($is_integer(x)) {
    if (!left) return $make(BIGINT, count > 62 ? (x < 0 ? -1 : 0) : x >> count)
    if (count + $bit_length(x < 0 ? -x : x) < 62) return $make(BIGINT, x << count)
  }
  const bytes = bigint_bytes(value)
  const out = bigint_room(bytes.length + 8 + (left ? count / 8 : 0))
  return bigint_made(out, $c("pcc_integer_shift", "text,i64,text,i64,i64", "i64", out, out.length, bytes, bytes.length,
    left ? count : -count))
}

function bigint_power(a, b) {
  const x = a[0]
  const y = b[0]
  if ($is_integer(y) ? y < 0 : $text_get_i8(y, y.length - 1) < 0) range_error("undefined must be positive")  // The text of V8 in Node.js 22.
  if (y === 0) return $make(BIGINT, 1)
  if (x === 0 || x === 1) return a
  if (x === -1) return ($is_integer(y) ? y : $text_byte(y, 0)) & 1 ? a : $make(BIGINT, 1)
  if (!$is_integer(y) || y > 1073741824) range_error("Maximum BigInt size exceeded")
  if (x === 2) return bigint_shift($make(BIGINT, 1), y, 1)
  let left = y
  let base = a
  let found = undefined
  while (1) {
    if (left & 1) found = found === undefined ? base : bigint_operation(found, base, 2)
    left = left >> 1
    if (left === 0) return found
    base = bigint_operation(base, base, 2)
  }
}

function bigint_compare(a, b) {
  const x = a[0]
  const y = b[0]
  if ($is_integer(x) && $is_integer(y)) return x < y ? -1 : x > y
  const p = bigint_bytes(a)
  const q = bigint_bytes(b)
  return $c("pcc_integer_compare", "text,i64,text,i64", "i64", p, p.length, q, q.length)
}

function bigint_equal(a, b) {
  const x = a[0]
  const y = b[0]
  if ($is_integer(x)) return x === y
  return !$is_integer(y) && text_equal(x, y)
}

function bigint_order(a, b) {
  // `compare` of a bigint and another primitive value.
  if ($is(b, BIGINT)) return bigint_compare(a, b)
  if ($is_text(b)) {
    const read = bigint_of_text(b)
    return read === undefined ? 2 : bigint_compare(a, read)
  }
  const other = to_number(b)
  if ($is_integer(other)) return bigint_compare(a, bigint_from(other))
  if (!$float_equal(other, other)) return 2
  if ($float_equal(other, INFINITY)) return -1
  if ($float_equal(other, MINUS_INFINITY)) return 1
  if (!$float_less(float_size(other), $float(9007199254740992))) return bigint_compare(a, bigint_of_float(other))
  const whole = $integer_of_float(other)
  const order = bigint_compare(a, $make(BIGINT, whole))
  if (order !== 0) return order
  return $float_less($float_of_integer(whole), other) ? -1 : $float_less(other, $float_of_integer(whole))
}

function bigint_of_float(value) {
  // Undefined if the number is no integer.
  const out = $new_text(136)
  const size = $c("pcc_integer_from_float", "text,i64,f64", "i64", out, 136, value)
  return size < 0 ? undefined : bigint_of_bytes(out, size)
}

function bigint_to_number(value) {
  const held = value[0]
  if ($is_integer(held) && held <= SAFE && held >= -SAFE) return held
  const bytes = bigint_bytes(value)
  return number($c("pcc_integer_to_float", "text,i64", "f64", bytes, bytes.length))
}

function bigint_text(value, radix) {
  const held = value[0]
  if (radix === 10) if ($is_integer(held) && held <= SAFE && held >= -SAFE) return integer_text(held)
  const bytes = bigint_bytes(value)
  const out = $new_text((radix < 10 ? 9 : 4) * bytes.length + 48)
  const size = $c("pcc_integer_to_text", "text,i64,text,i64,i64", "i64", out, out.length, bytes, bytes.length, radix)
  const found = $new_text(size * 2)
  for (let i = 0; i < size; i++) $set_text_byte(found, i * 2 + 1, $text_byte(out, i))
  return found
}

function bigint_of_text(text) {
  // StringToBigInt: undefined if the text means no bigint.
  const plain = text_trim(text)
  const size = plain.length / 2
  if (size === 0) return $make(BIGINT, 0)
  const first = unit_at(plain, 0)
  const second = size > 1 ? unit_at(plain, 1) | 32 : 0
  const radix = first !== 48 ? 10 : second === 120 ? 16 : second === 111 ? 8 : second === 98 ? 2 : 10
  const start = radix !== 10 ? 2 : first === 45 || first === 43 ? 1 : 0
  const count = size - start
  if (count === 0) return undefined
  const digits = $new_text(count)
  for (let i = 0; i < count; i++) {
    const unit = unit_at(plain, start + i)
    $set_text_byte(digits, i, unit < 128 ? unit : 0)
  }
  const out = bigint_room(count + 8)
  const found = $c("pcc_integer_from_text", "text,i64,text,i64,i64", "i64", out, out.length, digits, count, radix)
  if (found < 0) return undefined
  const value = bigint_made(out, found)
  return first === 45 ? bigint_operation($make(BIGINT, 0), value, 1) : value
}

function to_bigint(value) {
  // ToBigInt, which takes no numbers.
  const found = to_primitive(value, 0)
  if ($is(found, BIGINT)) return found
  if (found === true || found === false) return $make(BIGINT, found === true ? 1 : 0)
  if ($is_text(found)) {
    const read = bigint_of_text(found)
    if (read === undefined) syntax_error(join4("Cannot convert ", found, " to a BigInt", ""))
    return read
  }
  type_error(join4("Cannot convert ", is_symbol(found) ? symbol_name(found) : to_text(found), " to a BigInt", ""))
}

function bigint_called(self, value) {
  const found = to_primitive(value, 0)
  if ($is_integer(found)) return bigint_from(found)
  if (!$is_float(found)) return to_bigint(found)
  const made = bigint_of_float(found)
  if (made === undefined)
    range_error(join4("The number ", to_text(found), " cannot be converted to a BigInt because it is not an integer", ""))
  return made
}

function new_bigint(values) {
  type_error("BigInt is not a constructor")
}

function this_bigint(value, name) {
  if ($is(value, BIGINT)) return value
  type_error(join4("BigInt.prototype.", name, " requires that 'this' be a BigInt", ""))
}

function bigint_to_string(self, base) {
  const value = this_bigint(self, "toString")
  const radix = base === undefined ? 10 : to_integer(base)
  if (!$is_integer(radix) || radix < 2 || radix > 36) range_error("toString() radix argument must be between 2 and 36")
  return bigint_text(value, radix)
}

function bigint_value_of(self) {
  return this_bigint(self, "valueOf")
}

function bigint_wrap(bits, value, signed) {
  const count = to_integer(bits)
  if (!$is_integer(count) || count < 0) range_error("Invalid value: not (convertible to) a safe integer")
  const found = to_bigint(value)
  const held = found[0]
  if ($is_integer(held)) if (held >= 0 || signed) if (count > 62) return found
  const bytes = bigint_bytes(found)
  if (bytes.length * 8 <= count) if (signed || $text_get_i8(bytes, bytes.length - 1) >= 0) return found
  if (count > 1073741824) range_error("Maximum BigInt size exceeded")
  const out = bigint_room((bytes.length > count / 8 ? bytes.length : count / 8) + 1)
  return bigint_made(out, $c("pcc_integer_wrap", "text,i64,text,i64,i64,i64", "i64", out, out.length, bytes, bytes.length,
    count, signed))
}

function bigint_as_int(self, bits, value) {
  return bigint_wrap(bits, value, 1)
}

function bigint_as_uint(self, bits, value) {
  return bigint_wrap(bits, value, 0)
}

function read_bigint(bytes, kind, at) {
  // 64 bits with a sign (9) or without (10).
  const found = $new_text(9)
  $copy_text(found, 0, bytes, at, 8)
  $set_text_byte(found, 8, kind === 9 && $text_byte(bytes, at + 7) > 127 ? 255 : 0)
  let size = 9
  while (size > 0) {
    const last = $text_byte(found, size - 1)
    const below = size > 1 ? $text_byte(found, size - 2) >> 7 : 0
    if (last !== (below ? 255 : 0)) break
    size = size - 1
  }
  return bigint_of_bytes(found, size)
}

function write_bigint(bytes, at, value) {
  const given = bigint_bytes(value)
  const size = given.length
  const fill = size > 0 && $text_byte(given, size - 1) > 127 ? 255 : 0
  for (let i = 0; i < 8; i++) $set_text_byte(bytes, at + i, i < size ? $text_byte(given, i) : fill)
  return undefined
}
'''
