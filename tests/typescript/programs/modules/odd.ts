import { isEven, limit } from "./even.ts"
// This file runs first, when the constant of the other one is not ready.
export function isOdd(n) { return n === 0 ? false : isEven(n - 1) }
console.log("odd runs", isOdd(3))
try { console.log((() => limit)()) } catch (e) { console.log(e.name + ": " + e.message) }
