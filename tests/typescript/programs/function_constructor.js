// Functions made from texts that the compiler knows, apart from names of parameters that it only counts.
const outside = 1
const show = (...v) => console.log(...v)
show(Function('return this')() === globalThis, new Function('a', 'b', 'return a + b')(1, 2), Function('a, b', 'c = 3', 'return [a, b, c]')(1, 2), Function()())
show(typeof Function('return typeof outside')(), new Function('"use strict"; return this')(), Function('return function () { return this }')()() === globalThis)
show(Function('a', 'b', 'return a').toString(), Function('a,b', 'c', `return a // end`).length, Function('return 1').name, Function('x', 'return ' + 'x * 2')(4))
const log = { calls: [], call(self, text) { this.calls.push([self.tag, text]) } }
function wrap(f, count) {
  const list = Array.from({ length: count }, (_, i) => 'arg' + i).join(', ')
  return new Function('fn', 'log', 'self', 'message',
    '"use strict"\n' + 'return function (' + list + ') {' + 'log.call(self, message)\n' + 'return fn.apply(this, arguments)\n' + '}')(f, log, { tag: 'T' }, 'old')
}
const three = wrap(function (a, b, c) { return [this.x, a, b, c] }, 3), none = wrap(() => 5, 0)
show(three.length, three.call({ x: 9 }, 1, 2, 3, 4), none.length, none(), log.calls, three.name)
const bad = list => new Function('fn', 'return function (' + list + ') { return fn }')(7)
show(bad('a,b ,$c').length, bad('')())
{ const Function = () => 'mine'; show(Function('return 1')) }
