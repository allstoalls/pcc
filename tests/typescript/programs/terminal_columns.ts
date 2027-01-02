export {}
// How many columns a table of values gets depends on the width of the texts in a terminal.
console.log(["", "é", "", "", "€", "", "", "😀"])
console.log(["中", "e", "", "", "😀", "", "", "xx\u0301"])
console.log([1, 22, 3, 4, 5, 6, 7, 8888], ["\ufffd", "한글", "ＡＢ", "ไทย", "a", "b", "👍🏽"])
function Kind(this: any) { this.own = true }
Object.defineProperty(Kind, Symbol.hasInstance, {
  value(other: any) { return Function.prototype[Symbol.hasInstance].call(this, other) || other?.kind === "like" } })
console.log(new (Kind as any)() instanceof Kind, { kind: "like" } instanceof (Kind as any), {} instanceof (Kind as any))
console.log(typeof Function.prototype[Symbol.hasInstance], Function.prototype[Symbol.hasInstance] === Kind[Symbol.hasInstance])
