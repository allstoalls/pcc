import { isOdd } from "./odd.ts"
export const limit = 100
export function isEven(n) { return n === 0 ? true : isOdd(n - 1) }
