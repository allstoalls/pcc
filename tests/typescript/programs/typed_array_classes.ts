class Bytes extends Uint8Array { total() { return this.reduce((x, y) => x + y, 0) } static make(n: number) { return new Bytes(n).fill(2) } }
const own = Bytes.make(3); console.log(own, own.total(), own.subarray(1) instanceof Bytes, own.slice(1).total(), own instanceof Uint8Array, own.map((x) => x + 1))
class Small extends Int16Array { constructor() { super(2); this[0] = 7 } get first() { return this[0] } }
const small = new Small(); console.log(small, small.first, small.length, Small.BYTES_PER_ELEMENT, small.constructor === Small)
console.log(Bytes.from([1, 2]) instanceof Bytes, Bytes.of(3).total(), own.filter((x) => x > 2).length, Object.prototype.toString.call(own))
export {}
