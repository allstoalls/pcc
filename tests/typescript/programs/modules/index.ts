export * from "./shapes.ts"
export { add as again } from "./state.ts"
import { total } from "./state.ts"
export var side = 5
export const state = { total: () => total }
console.log("index runs")
