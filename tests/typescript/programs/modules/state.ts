export interface Item { price: number }
export enum Kind { Small, Large }
// An import sees each later value of the variable.
export let total = 0
export function add(item: Item) { total += item.price; return total }
function reset() { total = -1 }
export { reset }
export default "state of " + reset.name
console.log("state runs")
