let seed = 99
const next = (n: number) => { seed = (seed * 1103515245 + 12345) % 2147483648; return Math.floor(seed / 65536) % n }
const kinds: any[] = [Int8Array, Uint8Array, Uint8ClampedArray, Int16Array, Uint16Array, Int32Array, Uint32Array, Float32Array, Float64Array]
const special = [NaN, Infinity, -Infinity, -0, 0.5, 1.5, -0.5, 254.5, 255.5, 1e10, -1e10, 1e300, 2 ** 31, 2 ** 32 + 5, 2 ** 53, -(2 ** 40) - 3, "7", null, undefined, true, 1e-45, 3.4e38, 3.5e38]
const value = (): any => next(3) ? (next(2) ? -1 : 1) * next(32768) * [1, 0.25, 1000.125, 1e6][next(4)] : special[next(special.length)]
let sum = 0
for (let round = 0; round < 120; round++) {
  const buffer = new ArrayBuffer(32), Kind = kinds[next(9)], size = Kind.BYTES_PER_ELEMENT, view = new DataView(buffer)
  const array = new Kind(buffer, next(2) * size, next(32 / size))
  for (let i = 0; i < array.length; i++) array[i] = value()
  const names = ["Int8", "Uint8", "Int16", "Uint16", "Int32", "Uint32", "Float32", "Float64"], name = names[next(8)], at = next(24), little = next(2) === 1
  ;(view as any)["set" + name](at, value(), little)
  const Other = kinds[next(9)], copy = new Other(array), first = next(8) - 4, last = next(12) - 4
  copy.set(array.subarray(0, next(3)), 0)
  console.log(array, Array.from(copy), (view as any)["get" + names[next(8)]](at, !little), array.slice(first, last), new Uint8Array(buffer).join(), copy.copyWithin(first, last, next(9)).lastIndexOf(0), copy.sort().reverse())
  sum += array.length
}
console.log(sum)
export {}
