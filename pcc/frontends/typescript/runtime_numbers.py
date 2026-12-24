"""Routines of the runtime: numbers as text and text as numbers, without rounding errors.

A large integer is an array of limbs of 28 bits, the lowest first. All arrays
of one computation have the same length, and the operations change their first
argument in place.
"""

SOURCE = r'''
function big_make(value, exponent, size) {
  // value * 2**exponent
  const found = $new_array(size, 0)
  let at = exponent / 28
  let rest = value << exponent % 28 & 268435455
  let left = value >> 28 - exponent % 28
  while (1) {
    found[at] = rest
    if (left === 0) break
    rest = left & 268435455
    left = left >> 28
    at = at + 1
  }
  return found
}

function big_multiply(a, factor, carry) {
  // a * factor + carry
  const size = a.length
  let rest = carry
  for (let i = 0; i < size; i++) {
    const value = a[i] * factor + rest
    a[i] = value & 268435455
    rest = value >> 28
  }
}

function big_power(a, count) {
  // a * 10**count
  let left = count
  while (left >= 8) { big_multiply(a, 100000000, 0); left = left - 8 }
  while (left > 0) { big_multiply(a, 10, 0); left = left - 1 }
}

function big_shift(a, count) {
  let left = count
  while (left >= 28) { big_multiply(a, 268435456, 0); left = left - 28 }
  if (left > 0) big_multiply(a, 1 << left, 0)
}

function big_halve(a) {
  let carry = 0
  for (let i = a.length - 1; i >= 0; i = i - 1) {
    const value = a[i] + carry
    a[i] = value >> 1
    carry = (value & 1) << 28
  }
}

function big_divide(a, divisor) {
  // Leaves the quotient and gives the remainder.
  let rest = 0
  for (let i = a.length - 1; i >= 0; i = i - 1) {
    const value = (rest << 28) + a[i]
    a[i] = value / divisor
    rest = value % divisor
  }
  return rest
}

function big_subtract(a, b) {
  const size = a.length
  let carry = 0
  for (let i = 0; i < size; i++) {
    const value = a[i] - b[i] + carry
    a[i] = value & 268435455
    carry = value >> 28
  }
}

function big_compare(a, b) {
  for (let i = a.length - 1; i >= 0; i = i - 1) {
    const left = a[i]
    const right = b[i]
    if (left !== right) return left < right ? -1 : 1
  }
  return 0
}

function big_compare_sum(a, b, c) {
  // The sign of a + b - c.
  const size = a.length
  let carry = 0
  let bits = 0
  for (let i = 0; i < size; i++) {
    const value = a[i] + b[i] - c[i] + carry
    carry = value >> 28
    bits = bits | value & 268435455
  }
  if (carry !== 0) return carry < 0 ? -1 : 1
  return bits !== 0
}

function big_bits(a) {
  for (let i = a.length - 1; i >= 0; i = i - 1) if (a[i] !== 0) return i * 28 + bit_length(a[i])
  return 0
}

function bit_length(value) {
  let count = 0
  let rest = value
  while (rest !== 0) { rest = rest >> 1; count = count + 1 }
  return count
}

function big_is_zero(a) {
  for (let i = a.length - 1; i >= 0; i = i - 1) if (a[i] !== 0) return 0
  return 1
}

function decompose(value) {
  // [m, e] with value = m * 2**e, for a positive finite value. m has 53 bits unless e is -1074.
  let fraction = value
  let exponent = 0
  while (!$float_less(fraction, $float(19342813113834066795298816))) {
    fraction = $float_multiply(fraction, $float(2.3283064365386962890625e-10))
    exponent = exponent + 32
  }
  while (!$float_less(fraction, $float(9007199254740992))) {
    fraction = $float_multiply(fraction, $float(0.5))
    exponent = exponent + 1
  }
  while (exponent > -1042 && $float_less(fraction, $float(1048576))) {
    fraction = $float_multiply(fraction, $float(4294967296))
    exponent = exponent - 32
  }
  while (exponent > -1074 && $float_less(fraction, $float(4503599627370496))) {
    fraction = $float_multiply(fraction, $float(2))
    exponent = exponent - 1
  }
  return [$integer_of_float(fraction), exponent]
}

function shortest(value) {
  // [digits, count, point]: value = 0.digits * 10**point, with the fewest digits that read back as the value
  // and among those the nearest. This is the free-format algorithm of Steele, White, Burger and Dybvig.
  const parts = decompose(value)
  const mantissa = parts[0]
  const exponent = parts[1]
  const even = mantissa % 2 === 0
  // The next smaller number is nearer than the next larger one below a power of two.
  const narrow = mantissa === 4503599627370496 && exponent > -1074
  const up = exponent > 0 ? exponent : 0
  const down = exponent > 0 ? 0 : -exponent
  const size = (up + down) / 28 + 8
  const rest = big_make(mantissa, up + 1 + narrow, size)
  const unit = big_make(1, down + 1 + narrow, size)
  const low = big_make(1, up, size)
  const high = big_make(1, up + narrow, size)
  let point = floor_divide((exponent + bit_length(mantissa) - 1) * 30103, 100000)
  if (point > 0) {
    big_power(unit, point)
  } else {
    big_power(rest, -point)
    big_power(low, -point)
    big_power(high, -point)
  }
  while (big_compare_sum(rest, high, unit) >= 1 - even) {
    big_multiply(unit, 10, 0)
    point = point + 1
  }
  const digits = $new_array(20, 0)
  let count = 0
  while (1) {
    big_multiply(rest, 10, 0)
    big_multiply(low, 10, 0)
    big_multiply(high, 10, 0)
    let digit = 0
    while (big_compare(rest, unit) >= 0) {
      big_subtract(rest, unit)
      digit = digit + 1
    }
    const under = big_compare(rest, low) < even
    const over = big_compare_sum(rest, high, unit) >= 1 - even
    if (over) {
      const half = under ? big_compare_sum(rest, rest, unit) : 1
      if (half > 0 || half === 0 && digit % 2 === 1) digit = digit + 1
    }
    digits[count] = digit
    count = count + 1
    if (under || over) break
  }
  return [digits, count, point]
}

function floor_divide(a, b) {
  const found = a / b
  return found * b > a ? found - 1 : found
}

function float_text(value) {
  if (!$float_equal(value, value)) return "NaN"
  if ($float_less(value, $float(0))) return concat("-", float_text($float_subtract($float(0), value)))
  if ($float_equal(value, $float(0))) return "0"
  if ($float_equal(value, INFINITY)) return "Infinity"
  const found = shortest(value)
  const digits = found[0]
  const count = found[1]
  const point = found[2]
  if (point > 21 || point < -5) return exponent_text(digits, count, point - 1)
  if (point <= 0) return concat(concat("0.", zeros(-point)), digits_text(digits, 0, count))
  if (count <= point) return concat(digits_text(digits, 0, count), zeros(point - count))
  return concat(concat(digits_text(digits, 0, point), "."), digits_text(digits, point, count))
}

function exponent_text(digits, count, exponent) {
  const first = digits_text(digits, 0, 1)
  const all = count === 1 ? first : concat(concat(first, "."), digits_text(digits, 1, count))
  return concat(concat(all, exponent < 0 ? "e-" : "e+"), integer_text(exponent < 0 ? -exponent : exponent))
}

function digits_text(digits, start, end) {
  const found = $new_text((end - start) * 2)
  for (let i = start; i < end; i++) $set_text_byte(found, (i - start) * 2 + 1, 48 + digits[i])
  return found
}

function zeros(count) {
  const found = $new_text(count * 2)
  for (let i = 0; i < count; i++) $set_text_byte(found, i * 2 + 1, 48)
  return found
}

function is_space(unit) {
  if (unit === 32 || unit >= 9 && unit <= 13 || unit === 160 || unit === 65279) return 1
  if (unit < 5760) return 0
  return unit === 5760 || unit >= 8192 && unit <= 8202 || unit === 8232 || unit === 8233 || unit === 8239 ||
    unit === 8287 || unit === 12288
}

function skip_space(text, start) {
  const count = text.length / 2
  let at = start
  while (at < count) {
    if (!is_space(unit_at(text, at))) break
    at = at + 1
  }
  return at
}

function space_end(text, start) {
  let end = text.length / 2
  while (end > start) {
    if (!is_space(unit_at(text, end - 1))) break
    end = end - 1
  }
  return end
}

function digit_at(text, at, radix) {
  // The value of a digit in this radix, or -1.
  if (at >= text.length / 2) return -1
  const unit = unit_at(text, at)
  let value = 99
  if (unit >= 48 && unit <= 57) value = unit - 48
  if (unit >= 65 && unit <= 90) value = unit - 55
  if (unit >= 97 && unit <= 122) value = unit - 87
  return value < radix ? value : -1
}

function text_to_number(text) {
  const start = skip_space(text, 0)
  const end = space_end(text, start)
  if (start === end) return 0
  if (end - start > 2 && unit_at(text, start) === 48) {
    const letter = unit_at(text, start + 1) | 32
    const radix = letter === 120 ? 16 : letter === 111 ? 8 : letter === 98 ? 2 : 0
    if (radix !== 0) {
      const found = parse_radix(text, start + 2, radix)
      return found[1] === end ? found[0] : NAN
    }
  }
  const found = parse_decimal(text, start)
  return found[1] === end ? found[0] : NAN
}

function parse_radix(text, start, radix) {
  // [number, end], with an end at the start if there is no digit.
  let value = 0
  let at = start
  while (1) {
    const digit = digit_at(text, at, radix)
    if (digit < 0) break
    if (value > SAFE) return parse_long_radix(text, start, radix)
    value = value * radix + digit
    at = at + 1
  }
  if (value > SAFE) return parse_long_radix(text, start, radix)
  return [at === start ? NAN : value, at]
}

function parse_long_radix(text, start, radix) {
  let end = start
  while (digit_at(text, end, radix) >= 0) end = end + 1
  const number = big_make(0, 0, (end - start) * 6 / 28 + 8)
  for (let i = start; i < end; i++) big_multiply(number, radix, digit_at(text, i, radix))
  return [big_ratio(number, big_make(1, 0, number.length)), end]
}

function parse_decimal(text, start) {
  // [number, end] of the longest decimal number at the start; the end is the start if there is none.
  const count = text.length / 2
  let at = start
  let negative = 0
  if (at < count) {
    const sign = unit_at(text, at)
    if (sign === 45 || sign === 43) { negative = sign === 45; at = at + 1 }
  }
  if (count - at >= 8) if (text_equal(slice_text(text, at, at + 8), "Infinity"))
    return [negative ? MINUS_INFINITY : INFINITY, at + 8]
  const digits = $new_array(800, 0)
  let size = 0       // Digits kept, without zeros in front.
  let seen = 0       // Digits read.
  let exponent = 0   // Of the last digit kept.
  let fraction = 0
  while (1) {
    const digit = digit_at(text, at, 10)
    if (digit < 0) {
      if (fraction || at >= count) break
      if (unit_at(text, at) !== 46) break
      if (seen === 0 && digit_at(text, at + 1, 10) < 0) break
      fraction = 1
      at = at + 1
      continue
    }
    seen = seen + 1
    at = at + 1
    if (fraction) exponent = exponent - 1
    if (size > 0 || digit !== 0) {
      if (size < 799) {
        digits[size] = digit
        size = size + 1
      } else {
        // The digits farther on only matter in being zero or not.
        exponent = exponent + 1
        if (digit !== 0) digits[799] = 1
      }
    }
  }
  if (seen === 0) return [NAN, start]
  if (digits[799] !== 0) { size = 800; exponent = exponent - 1 }
  if (at < count) if ((unit_at(text, at) | 32) === 101) {
    let next = at + 1
    let minus = 0
    if (next < count) {
      const sign = unit_at(text, next)
      if (sign === 45 || sign === 43) { minus = sign === 45; next = next + 1 }
    }
    let power = 0
    const first = next
    while (1) {
      const digit = digit_at(text, next, 10)
      if (digit < 0) break
      if (power < 100000) power = power * 10 + digit
      next = next + 1
    }
    if (next > first) {
      exponent = exponent + (minus ? -power : power)
      at = next
    }
  }
  const value = decimal_number(digits, size, exponent)
  return [negative ? negate(value) : value, at]
}

function decimal_number(digits, count, exponent) {
  // digits * 10**exponent, correctly rounded.
  if (count === 0) return 0
  if (count + exponent > 310) return INFINITY
  if (count + exponent < -330) return 0
  if (count <= 15 && exponent >= -22 && exponent <= 22) {
    // Both factors are exact, so there is one rounding.
    let value = 0
    for (let i = 0; i < count; i++) value = value * 10 + digits[i]
    if (exponent === 0) return value
    let power = $float(1)
    for (let i = exponent < 0 ? -exponent : exponent; i > 0; i = i - 1) power = $float_multiply(power, $float(10))
    const found = $float_of_integer(value)
    return number(exponent < 0 ? $float_divide(found, power) : $float_multiply(found, power))
  }
  const size = (count + (exponent < 0 ? -exponent : exponent)) * 4 / 28 + 8
  const above = big_make(0, 0, size)
  for (let i = 0; i < count; i++) big_multiply(above, 10, digits[i])
  const below = big_make(1, 0, size)
  big_power(exponent < 0 ? below : above, exponent < 0 ? -exponent : exponent)
  return big_ratio(above, below)
}

function big_ratio(above, below) {
  // The number nearest to above / below. A tie goes to the even one.
  const bits = big_bits(above) - big_bits(below)
  let exponent = bits - 53 < -1074 ? -1074 : bits - 53
  if (exponent > 0) big_shift(below, exponent)
  else big_shift(above, -exponent)
  const step = $new_array(below.length, 0)
  for (let i = 0; i < below.length; i++) step[i] = below[i]
  big_shift(step, 53)
  let mantissa = 0
  for (let i = 53; i >= 0; i = i - 1) {
    if (big_compare(above, step) >= 0) {
      big_subtract(above, step)
      mantissa = mantissa | 1 << i
    }
    big_halve(step)
  }
  if (mantissa >= 9007199254740992) {
    const half = mantissa & 1
    mantissa = mantissa >> 1
    exponent = exponent + 1
    if (half && (mantissa % 2 === 1 || !big_is_zero(above))) mantissa = mantissa + 1
  } else {
    const order = big_compare_sum(above, above, below)
    if (order > 0 || order === 0 && mantissa % 2 === 1) mantissa = mantissa + 1
  }
  return number(scale($float_of_integer(mantissa), exponent))
}

function global_parse_float(self, value) {
  const text = to_text(value)
  return parse_decimal(text, skip_space(text, 0))[0]
}

function global_parse_int(self, value, base) {
  const text = to_text(value)
  let radix = to_int32(base)
  let at = skip_space(text, 0)
  let negative = 0
  const count = text.length / 2
  if (at < count) {
    const sign = unit_at(text, at)
    if (sign === 45 || sign === 43) { negative = sign === 45; at = at + 1 }
  }
  if (radix !== 0 && (radix < 2 || radix > 36)) return NAN
  if ((radix === 0 || radix === 16) && at + 1 < count)
    if (unit_at(text, at) === 48 && (unit_at(text, at + 1) | 32) === 120) { at = at + 2; radix = 16 }
  const found = parse_radix(text, at, radix === 0 ? 10 : radix)[0]
  return negative ? negate(found) : found
}

function number_to_fixed(self, places) {
  const value = this_number(self)
  const count = to_integer(places)
  if (!$is_integer(count) || count < 0 || count > 100)
    range_error("toFixed() digits argument must be between 0 and 100")
  const found = as_float(value)
  if (!$float_equal(found, found) || !$float_less(float_size(found), $float(1e21))) return to_text(value)
  const size = float_size(found)
  const text = $float_equal(size, $float(0)) ? fixed_text($new_array(8, 0), count) : fixed_size(size, count)
  return $float_less(found, $float(0)) ? concat("-", text) : text
}

function fixed_size(value, count) {
  const parts = decompose(value)
  const down = parts[1] < 0 ? -parts[1] : 0
  const size = (count * 4 + down + 140) / 28 + 4
  // floor(value * 10**count + 1/2)
  const above = big_make(parts[0], 1 + (parts[1] > 0 ? parts[1] : 0), size)
  big_power(above, count)
  const half = big_make(1, down, size)
  for (let i = 0, carry = 0; i < size; i++) {
    const sum = above[i] + half[i] + carry
    above[i] = sum & 268435455
    carry = sum >> 28
  }
  let left = down + 1
  while (left >= 28) { big_divide(above, 268435456); left = left - 28 }
  big_divide(above, 1 << left)
  return fixed_text(above, count)
}

function fixed_text(value, count) {
  // A large integer with a point before its last digits. The integer is used up.
  let text = ""
  let digits = 0
  while (digits <= count || !big_is_zero(value)) {
    if (digits === count && count > 0) text = concat(".", text)
    text = concat(unit_text(48 + big_divide(value, 10)), text)
    digits = digits + 1
  }
  return text
}

function to_integer(value) {
  // Toward zero, with 0 for NaN. An infinity stays.
  const found = to_number(value)
  if ($is_integer(found)) return found
  if (!$float_equal(found, found)) return 0
  if (!$float_less(float_size(found), $float(9007199254740992))) return found
  return $integer_of_float(found)
}

function this_number(value) {
  if ($is_integer(value) || $is_float(value)) return value
  type_error("Number.prototype method called on incompatible receiver")
}

function number_to_text(self, base) {
  const value = this_number(self)
  const radix = base === undefined ? 10 : to_integer(base)
  if (!$is_integer(radix) || radix < 2 || radix > 36) range_error("toString() radix argument must be between 2 and 36")
  if (radix === 10) return to_text(value)
  if (!$is_integer(value)) {
    if (!$float_equal(value, value) || $float_equal(float_size(value), INFINITY)) return to_text(value)
    if ($float_equal(value, $float(0))) return "0"
    unsupported("number-format: a fraction or large number in this radix")
  }
  let rest = value < 0 ? -value : value
  let text = ""
  while (1) {
    const digit = rest % radix
    text = concat(unit_text(digit < 10 ? 48 + digit : 87 + digit), text)
    rest = rest / radix
    if (rest === 0) break
  }
  return value < 0 ? concat("-", text) : text
}

function number_value_of(self) {
  return this_number(self)
}

'''
