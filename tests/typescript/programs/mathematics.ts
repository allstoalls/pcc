console.log(2 ** 53, 2 ** 64, 2 ** -1074, 2 ** 1023, 2 ** 1024, 2 ** 40 | 0)
console.log(2 ** 10, (-2) ** 3, 2 ** -1, 10 ** 15, 10 ** 22, 0 ** 0, 1.5 ** 2, (-0) ** -1, NaN ** 0)
console.log(1 ** Infinity, 1 ** NaN, (-8) ** 0.5, 9 ** 0.5, 0.5 ** Infinity, (-0) ** 3, (-Infinity) ** 3, 4 ** -0.5)
let x = 7
x **= 2
console.log(x, Math.pow(3, 4), Math.sqrt(2), Math.sqrt(-1), Math.sqrt(-0), Math.sqrt(1e300), Math.fround(0.1))
// Values that have to be exact. The last digit of others depends on the mathematical library.
console.log(Math.exp(0), Math.log(1), Math.sin(0), Math.cos(0), Math.tan(-0), Math.log2(8), Math.log10(1000), Math.cbrt(27))
console.log(Math.atan2(0, -1), Math.atan2(-0, 1), Math.log(0), Math.log(-1), Math.asin(2), Math.tanh(Infinity))
for (const [name, value] of Object.entries({
  pow: 1.1 ** 2.5, exp: Math.exp(1.5), log: Math.log(10), sin: Math.sin(1), cos: Math.cos(1), tan: Math.tan(1),
  asin: Math.asin(0.5), acos: Math.acos(0.5), atan: Math.atan(2), sinh: Math.sinh(1), cosh: Math.cosh(1),
  tanh: Math.tanh(0.5), asinh: Math.asinh(1), acosh: Math.acosh(2), atanh: Math.atanh(0.5), log1p: Math.log1p(0.5),
  expm1: Math.expm1(0.5), log2: Math.log2(10), log10: Math.log10(50), cbrt: Math.cbrt(10), atan2: Math.atan2(1, 2),
})) console.log(name, value.toFixed(12))
export {}
