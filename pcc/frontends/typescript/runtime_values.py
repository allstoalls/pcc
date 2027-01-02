"""Routines of the runtime: conversions, operators and strings. See `runtime_lowering` for the language.

A float that a routine returns to the program goes through `number`, which
gives integral values in the safe range their integer form.
"""

SOURCE = r'''
function truthy(value) {
  if ($is_integer(value)) return value !== 0
  if ($is_text(value)) return value.length !== 0
  if ($is_float(value)) return $float_equal(value, $float(0)) ? 0 : $float_equal(value, value)
  if ($bigints()) if ($is(value, BIGINT)) return value[0] !== 0
  return value !== undefined && value !== null && value !== false
}

function type_name(value) {
  if ($is_integer(value) || $is_float(value)) return "number"
  if ($is_text(value)) return "string"
  if (value === undefined) return "undefined"
  if (value === true || value === false) return "boolean"
  if (is_symbol(value)) return "symbol"
  if ($bigints()) if ($is(value, BIGINT)) return "bigint"
  const tag = $tag_of(value)
  return tag === FUNCTION || tag === CLASS ? "function" : "object"
}

function is_object(value) {
  const tag = $tag_of(value)
  return tag > 0
}

function number(value) {
  if ($float_less_equal(value, $float(9007199254740991)) && $float_less_equal($float(-9007199254740991), value)) {
    const integer = $integer_of_float(value)
    if ($float_equal($float_of_integer(integer), value))
      if (integer !== 0 || $float_less($float(0), $float_divide($float(1), value))) return integer
  }
  return value
}

function from_integer(value) {
  return value <= SAFE && value >= -SAFE ? value : $float_of_integer(value)
}

function as_float(value) {
  return $is_integer(value) ? $float_of_integer(value) : value
}

function to_number(value) {
  if ($is_integer(value)) return value
  if ($is_text(value)) return text_to_number(value)
  if ($is_float(value)) return value
  if (value === undefined) return NAN
  if (value === null || value === false) return 0
  if (value === true) return 1
  if (is_symbol(value)) type_error("Cannot convert a Symbol value to a number")
  if ($bigints()) if ($is(value, BIGINT)) type_error("Cannot convert a BigInt value to a number")
  return to_number(to_primitive(value, 0))
}

function to_text(value) {
  if ($is_text(value)) return value
  if ($is_integer(value)) return integer_text(value)
  if ($is_float(value)) return float_text(value)
  if (value === undefined) return "undefined"
  if (value === null) return "null"
  if (value === true) return "true"
  if (value === false) return "false"
  if (is_symbol(value)) type_error("Cannot convert a Symbol value to a string")
  if ($bigints()) if ($is(value, BIGINT)) return bigint_text(value, 10)
  return to_text(to_primitive(value, 1))
}

function numeric_operation(a, b, kind) {
  // An operator whose operands are no two numbers.
  const left = to_numeric(a)
  const right = to_numeric(b)
  if ($is(left, BIGINT) || $is(right, BIGINT)) return bigint_operation(left, right, kind)
  if (kind === 0) return add_numbers(left, right)
  if (kind === 1) return subtract(left, right)
  if (kind === 2) return multiply(left, right)
  if (kind === 3) return divide(left, right)
  if (kind === 4) return remainder(left, right)
  if (kind === 5) return power(left, right)
  if (kind === 6) return bit_and(left, right)
  if (kind === 7) return bit_or(left, right)
  if (kind === 8) return bit_xor(left, right)
  if (kind === 9) return shift_left(left, right)
  return kind === 10 ? shift_right(left, right) : shift_right_logical(left, right)
}

function to_primitive(value, text_first) {
  // `text_first` is 1 for a text, 0 for a number, 2 if either will do.
  if (!is_object(value)) return value
  if (text_first === 2) if ($is(value, OBJECT)) if (value[4] & 128) return to_primitive(value, 1)
  if ($mentions(3)) {
    const method = get(value, $symbol(3))
    if (!is_nothing(method)) {
      const made = call1(method, value, text_first === 1 ? "string" : text_first === 0 ? "number" : "default")
      if (is_object(made)) type_error("Cannot convert object to primitive value")
      return made
    }
  }
  const first = primitive_by(value, text_first === 1 ? $key("toString") : $key("valueOf"))
  if (first !== MISSING) return first
  const second = primitive_by(value, text_first === 1 ? $key("valueOf") : $key("toString"))
  if (second === MISSING) type_error("Cannot convert object to primitive value")
  return second
}

function primitive_by(value, key) {
  const method = get(value, key)
  if (!$is(method, FUNCTION)) return MISSING
  const found = call0(method, value)
  return is_object(found) ? MISSING : found
}

function add(a, b) {
  if ($is_integer(a) && $is_integer(b)) return from_integer(a + b)
  if ($is_text(a) && $is_text(b)) return concat(a, b)
  const left = to_primitive(a, 2)
  const right = to_primitive(b, 2)
  if ($is_text(left) || $is_text(right)) return concat(to_text(left), to_text(right))
  if ($bigints()) if (needs_numeric(left, right)) return numeric_operation(left, right, 0)
  return add_numbers(to_number(left), to_number(right))
}

function add_numbers(a, b) {
  if ($is_integer(a) && $is_integer(b)) return from_integer(a + b)
  return number($float_add(as_float(a), as_float(b)))
}

function increment(value) {
  if ($is_integer(value)) return from_integer(value + 1)
  if ($bigints()) {
    const old = to_numeric(value)
    if ($is(old, BIGINT)) return bigint_operation(old, $make(BIGINT, 1), 0)
    return add_numbers(old, 1)
  }
  return add_numbers(to_number(value), 1)
}

function decrement(value) {
  if ($is_integer(value)) return from_integer(value - 1)
  if ($bigints()) {
    const old = to_numeric(value)
    if ($is(old, BIGINT)) return bigint_operation(old, $make(BIGINT, 1), 1)
    return add_numbers(old, -1)
  }
  return add_numbers(to_number(value), -1)
}

function subtract(a, b) {
  if ($is_integer(a) && $is_integer(b)) return from_integer(a - b)
  if ($bigints()) if (needs_numeric(a, b)) return numeric_operation(a, b, 1)
  const left = to_number(a)
  return number($float_subtract(as_float(left), as_float(to_number(b))))
}

function negate(value) {
  if ($is_integer(value)) return value === 0 ? MINUS_ZERO : -value
  if ($bigints()) if (needs_numeric(value, 0)) {
    const old = to_numeric(value)
    return $is(old, BIGINT) ? bigint_operation($make(BIGINT, 0), old, 1) : negate(old)
  }
  const found = to_number(value)
  if ($is_integer(found)) return negate(found)
  return number($float_subtract(MINUS_ZERO, found))
}

function multiply(a, b) {
  if ($is_integer(a) && $is_integer(b)) {
    if (!$product_overflows(a, b)) {
      const found = a * b
      if (found === 0 && (a < 0 || b < 0)) return MINUS_ZERO
      return from_integer(found)
    }
  }
  if ($bigints()) if (needs_numeric(a, b)) return numeric_operation(a, b, 2)
  const left = to_number(a)
  return number($float_multiply(as_float(left), as_float(to_number(b))))
}

function divide(a, b) {
  if ($is_integer(a) && $is_integer(b)) {
    if (b !== 0 && (a !== 0 || b > 0)) {
      const found = a / b
      if (found * b === a) return found
    }
  }
  if ($bigints()) if (needs_numeric(a, b)) return numeric_operation(a, b, 3)
  const left = to_number(a)
  return number($float_divide(as_float(left), as_float(to_number(b))))
}

function remainder(a, b) {
  if ($is_integer(a) && $is_integer(b)) {
    if (b === 0) return NAN
    const found = a % b
    return found === 0 && a < 0 ? MINUS_ZERO : found
  }
  if ($bigints()) if (needs_numeric(a, b)) return numeric_operation(a, b, 4)
  const left = to_number(a)
  return float_remainder(as_float(left), as_float(to_number(b)))
}

function float_remainder(x, y) {
  if (!$float_equal(x, x) || !$float_equal(y, y) || $float_equal(y, $float(0))) return NAN
  const size = float_size(y)
  let rest = float_size(x)
  if ($float_equal(rest, INFINITY)) return NAN
  if ($float_less(rest, size)) return number(x)
  // Every difference below is exact, because the step is never more than twice too small.
  let step = size
  let twice = $float_add(step, step)
  while ($float_less_equal(twice, rest)) {
    step = twice
    twice = $float_add(step, step)
  }
  while (1) {
    if ($float_less_equal(step, rest)) rest = $float_subtract(rest, step)
    if ($float_equal(step, size)) break
    step = $float_multiply(step, $float(0.5))
  }
  return number($float_less(x, $float(0)) ? $float_subtract(MINUS_ZERO, rest) : rest)
}

function float_size(value) {
  if ($float_less(value, $float(0))) return $float_subtract($float(0), value)
  return $float_add(value, $float(0))
}

function power(a, b) {
  if ($bigints()) if (needs_numeric(a, b)) return numeric_operation(a, b, 5)
  const base = to_number(a)
  const exponent = to_number(b)
  if (zero(exponent)) return 1
  if (exponent === 1) return base
  if (not_a_number(base) || not_a_number(exponent)) return NAN
  const size = float_size(as_float(base))
  const rises = !negative(exponent)
  const nothing = $float_equal(size, $float(0))
  const endless = $float_equal(size, INFINITY)
  if (!$is_integer(exponent)) {
    const extent = float_size(exponent)
    const fraction = $float_less(extent, $float(9007199254740992))  // Beyond it a number is even.
    if ($float_equal(size, $float(1)) && !(negative(base) && fraction)) return $float_equal(extent, INFINITY) ? NAN : 1
    if (nothing || endless) return nothing === rises ? 0 : INFINITY
    if ($float_equal(extent, INFINITY)) return $float_less($float(1), size) === rises ? INFINITY : 0
    return negative(base) && fraction ? NAN : number($float_pow(as_float(base), exponent))
  }
  const minus = exponent % 2 !== 0 && negative(base)
  if (nothing && rises || endless && !rises) return minus ? MINUS_ZERO : 0
  if (nothing || endless) return minus ? MINUS_INFINITY : INFINITY
  if (exponent === 2) return multiply(base, base)
  return number($float_pow(as_float(base), as_float(exponent)))
}

function not_a_number(value) {
  return $is_float(value) && !$float_equal(value, value)
}

function negative(value) {
  // Whether a number is less than zero or -0.
  if ($is_integer(value)) return value < 0
  return $float_less(value, $float(0)) || $float_equal(value, $float(0))
}

function scale(value, exponent) {
  let found = value
  let left = exponent
  while (left >= 32) { found = $float_multiply(found, $float(4294967296)); left = left - 32 }
  while (left > 0) { found = $float_multiply(found, $float(2)); left = left - 1 }
  while (left <= -32) { found = $float_divide(found, $float(4294967296)); left = left + 32 }
  while (left < 0) { found = $float_multiply(found, $float(0.5)); left = left + 1 }
  return found
}

function to_int32(value) {
  if ($is_integer(value)) return signed32(value)
  const found = to_number(value)
  if ($is_integer(found)) return signed32(found)
  if (!$float_equal(found, found)) return 0
  if ($float_less(float_size(found), $float(4611686018427387904))) return signed32($integer_of_float(found))
  const units = $float_divide(found, $float(4294967296))
  if (!$float_less(float_size(units), $float(9007199254740992))) return 0
  const whole = $float_of_integer($integer_of_float(units))
  return signed32($integer_of_float($float_subtract(found, $float_multiply(whole, $float(4294967296)))))
}

function signed32(value) {
  return (value + 2147483648 & 4294967295) - 2147483648
}

function bit_and(a, b) {
  if ($bigints()) if (needs_numeric(a, b)) return numeric_operation(a, b, 6)
  const left = to_int32(a)
  return left & to_int32(b)
}

function bit_or(a, b) {
  if ($bigints()) if (needs_numeric(a, b)) return numeric_operation(a, b, 7)
  const left = to_int32(a)
  return left | to_int32(b)
}

function bit_xor(a, b) {
  if ($bigints()) if (needs_numeric(a, b)) return numeric_operation(a, b, 8)
  const left = to_int32(a)
  return left ^ to_int32(b)
}

function bit_not(value) {
  if ($bigints()) if (needs_numeric(value, 0)) {
    const old = to_numeric(value)
    return $is(old, BIGINT) ? bigint_operation($make(BIGINT, -1), old, 1) : ~to_int32(old)
  }
  return ~to_int32(value)
}

function shift_left(a, b) {
  if ($bigints()) if (needs_numeric(a, b)) return numeric_operation(a, b, 9)
  const left = to_int32(a)
  return signed32(left << (to_int32(b) & 31))
}

function shift_right(a, b) {
  if ($bigints()) if (needs_numeric(a, b)) return numeric_operation(a, b, 10)
  const left = to_int32(a)
  return left >> (to_int32(b) & 31)
}

function shift_right_logical(a, b) {
  if ($bigints()) if (needs_numeric(a, b)) return numeric_operation(a, b, 11)
  const left = to_int32(a) & 4294967295
  return left >> (to_int32(b) & 31)
}

function compare(a, b) {
  // -1, 0 or 1, and 2 if one of the numbers is NaN.
  const left = to_primitive(a, 0)
  const right = to_primitive(b, 0)
  if ($is_text(left) && $is_text(right)) return text_compare(left, right)
  if ($bigints()) {
    if ($is(left, BIGINT)) return bigint_order(left, right)
    if ($is(right, BIGINT)) {
      const order = bigint_order(right, left)
      return order === 2 ? 2 : -order
    }
  }
  const x = to_number(left)
  const y = to_number(right)
  if ($is_integer(x) && $is_integer(y)) return x < y ? -1 : x > y
  const p = as_float(x)
  const q = as_float(y)
  if ($float_less(p, q)) return -1
  if ($float_less(q, p)) return 1
  return $float_equal(p, q) ? 0 : 2
}

function less(a, b) {
  if ($is_integer(a) && $is_integer(b)) return a < b
  return compare(a, b) === -1
}

function less_equal(a, b) {
  if ($is_integer(a) && $is_integer(b)) return a <= b
  return compare(a, b) <= 0
}

function greater(a, b) {
  if ($is_integer(a) && $is_integer(b)) return a > b
  return compare(a, b) === 1
}

function greater_equal(a, b) {
  if ($is_integer(a) && $is_integer(b)) return a >= b
  const order = compare(a, b)
  return order === 0 || order === 1
}

function strictly_equal(a, b) {
  if ($is_integer(a)) return a === b
  if ($is_text(a)) return $is_text(b) && text_equal(a, b)
  if ($is_float(a)) return $is_float(b) && $float_equal(a, b)
  if ($bigints()) if ($is(a, BIGINT)) return $is(b, BIGINT) && bigint_equal(a, b)
  return $identical(a, b)
}

function loosely_equal(a, b) {
  if (a === undefined || a === null) return b === undefined || b === null
  if (b === undefined || b === null) return 0
  const left = is_object(a)
  const right = is_object(b)
  if (left && right) return $identical(a, b)
  if (left) return loosely_equal(to_primitive(a, 2), b)
  if (right) return loosely_equal(a, to_primitive(b, 2))
  if ($is_text(a) && $is_text(b)) return text_equal(a, b)
  if (is_symbol(a) || is_symbol(b)) return $identical(a, b)
  if ($bigints()) {
    if ($is(a, BIGINT)) return bigint_order(a, b) === 0
    if ($is(b, BIGINT)) return bigint_order(b, a) === 0
  }
  return strictly_equal(to_number(a), to_number(b))
}

function same_value_zero(a, b) {
  if (strictly_equal(a, b)) return 1
  if ($is_float(a) && $is_float(b)) return !$float_equal(a, a) && !$float_equal(b, b)
  return zero(a) && zero(b)
}

function zero(value) {
  return value === 0 || $is_float(value) && $float_equal(value, $float(0))
}

function same_value(a, b) {
  if ($is_float(a) && $is_float(b)) {
    if (!$float_equal(a, a) && !$float_equal(b, b)) return 1
    return $float_equal(a, b)
  }
  return strictly_equal(a, b)
}

function text_equal(a, b) {
  const size = a.length
  if (size !== b.length) return 0
  for (let i = 0; i < size; i++) if ($text_byte(a, i) !== $text_byte(b, i)) return 0
  return 1
}

function text_compare(a, b) {
  const size = a.length < b.length ? a.length : b.length
  for (let i = 0; i < size; i++) {
    const left = $text_byte(a, i)
    const right = $text_byte(b, i)
    if (left !== right) return left < right ? -1 : 1
  }
  return shorter(a, b)
}

function shorter(a, b) {
  return a.length < b.length ? -1 : a.length > b.length
}

function concat(a, b) {
  const first = a.length
  const second = b.length
  if (first === 0) return b
  if (second === 0) return a
  if (first > 1073741776 - second) range_error("Invalid string length")
  return $concat_text(a, b)
}

function slice_text(text, start, end) {
  // The code units from start up to end, which must be inside of the text.
  if (start === 0 && end * 2 === text.length) return text
  const found = $new_text((end - start) * 2)
  $copy_text(found, 0, text, start * 2, (end - start) * 2)
  return found
}

function unit_at(text, index) {
  return $text_byte(text, index * 2) * 256 + $text_byte(text, index * 2 + 1)
}

function unit_text(unit) {
  const found = $new_text(2)
  $set_text_byte(found, 0, unit >> 8)
  $set_text_byte(found, 1, unit & 255)
  return found
}

function integer_text(value) {
  let rest = value < 0 ? -value : value
  let size = value < 0 ? 2 : 1
  let bound = 10
  while (rest >= bound) { size = size + 1; bound = bound * 10 }
  const found = $new_text(size * 2)
  if (value < 0) $set_text_byte(found, 1, 45)
  let at = size * 2 - 1
  while (1) {
    $set_text_byte(found, at, 48 + rest % 10)
    rest = rest / 10
    at = at - 2
    if (rest === 0) break
  }
  return found
}

function is_high(unit) {
  return unit >= 55296 && unit < 56320
}

function is_low(unit) {
  return unit >= 56320 && unit < 57344
}

function utf8(text) {
  // A surrogate without its partner becomes U+FFFD, as in every output of JavaScript.
  const count = text.length / 2
  const wide = $new_text(count * 3)
  let size = 0
  let i = 0
  while (i < count) {
    let unit = unit_at(text, i)
    i = i + 1
    if (unit < 128) {
      $set_text_byte(wide, size, unit)
      size = size + 1
    } else if (unit < 2048) {
      $set_text_byte(wide, size, 192 | unit >> 6)
      $set_text_byte(wide, size + 1, 128 | unit & 63)
      size = size + 2
    } else {
      let low = 0
      if (is_high(unit) && i < count) low = unit_at(text, i)
      if (is_low(low)) {
        const point = (unit - 55296) * 1024 + low - 56320 + 65536
        i = i + 1
        $set_text_byte(wide, size, 240 | point >> 18)
        $set_text_byte(wide, size + 1, 128 | point >> 12 & 63)
        $set_text_byte(wide, size + 2, 128 | point >> 6 & 63)
        $set_text_byte(wide, size + 3, 128 | point & 63)
        size = size + 4
      } else {
        if (is_high(unit) || is_low(unit)) unit = 65533
        $set_text_byte(wide, size, 224 | unit >> 12)
        $set_text_byte(wide, size + 1, 128 | unit >> 6 & 63)
        $set_text_byte(wide, size + 2, 128 | unit & 63)
        size = size + 3
      }
    }
  }
  const found = $new_text(size)
  $copy_text(found, 0, wide, 0, size)
  return found
}

function type_error(message) {
  if ($catches()) $raise(construct1($error("TypeError"), message))
  report(concat("TypeError: ", message))
}

function range_error(message) {
  if ($catches()) $raise(construct1($error("RangeError"), message))
  report(concat("RangeError: ", message))
}

function reference_error(message) {
  if ($catches()) $raise(construct1($error("ReferenceError"), message))
  report(concat("ReferenceError: ", message))
}

function eval_error(message) {
  if ($catches()) $raise(construct1($error("EvalError"), message))
  report(concat("EvalError: ", message))
}

function syntax_error(message) {
  if ($catches()) $raise(construct1($error("SyntaxError"), message))
  report(concat("SyntaxError: ", message))
}

function uncaught(value) {
  report(to_text(value))
}

function report(message) {
  $write_error(utf8(concat(concat("Uncaught ", message), "\n")))
  $stop("")
}

function not_callable(value, message) {
  if ($is(value, CLASS)) return need_callable_class(value)
  type_error(concat(message, " is not a function"))
}
'''
