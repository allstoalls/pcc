class Bytes extends Uint8Array { total() { return this.reduce((x, y) => x + y, 0) } static make(n: number) { return new Bytes(n).fill(2) } }
const own = Bytes.make(3); console.log(own, own.total(), own.subarray(1) instanceof Bytes, own.slice(1).total(), own instanceof Uint8Array, own.map((x) => x + 1))
class Small extends Int16Array { constructor() { super(2); this[0] = 7 } get first() { return this[0] } }
const small = new Small(); console.log(small, small.first, small.length, Small.BYTES_PER_ELEMENT, small.constructor === Small)
console.log(Bytes.from([1, 2]) instanceof Bytes, Bytes.of(3).total(), own.filter((x) => x > 2).length, Object.prototype.toString.call(own))
// The species of a class makes its results.
class Mine extends Uint8Array { static get [Symbol.species]() { return Plain } tag() { return "mine" } }
class Plain extends Uint8Array { tag() { return "plain" } }
class Same extends Uint8Array { tag() { return "same" } }
const mine: any = new Mine([1, 2, 3]), same: any = new Same([4, 5])
console.log(mine.tag(), mine.slice(1).tag(), mine.subarray(1).tag(), mine.map((x: number) => x + 1).tag(), mine.filter(() => true), String(Symbol.species))
console.log(same.slice(1) instanceof Same, same.slice(1).tag(), same.subarray(1))
function Old(this: any) {}
Object.defineProperty(Old, Symbol.species, { get: () => Mine }); Object.defineProperty(Same.prototype, "constructor", { value: Old })
console.log(same.slice(0).tag(), same.constructor === Old)
export {}
