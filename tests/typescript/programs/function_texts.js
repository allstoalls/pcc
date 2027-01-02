// The text of a function is its source, which the program keeps when something can ask for it.
'use strict'
const show = f => console.log(JSON.stringify(Function.prototype.toString.call(f)))
function  plain ( a , b ) { /* inside */ return a + b } // after
const arrow = async (x) => x * 2, short = y => ({ y })
class Base { }
class Point extends Base { static  async  make () { return 1 } get  x () { return 1 } set x(v) { } * all() { } async  *more(){} 'quoted'() {} [1 + 1]() {} #p() {} static who() { return this.prototype } plain = () => 1
  constructor() { super() } }
const object = { method(a) { return a }, get g() { return 1 }, async *gen() { }, async  later() { }, f: function () { return 1 }, async: 1 }
show(plain); show(arrow); show(short); show(Point); show(Point.make); show(Object.getOwnPropertyDescriptor(Point.prototype, 'x').get); show(Object.getOwnPropertyDescriptor(Point.prototype, 'x').set)
show(Point.prototype.all); show(Point.prototype.more); show(Point.prototype.quoted); show(Point.prototype[2]); show(Point.who); show(new Point().plain)
show(object.method); show(Object.getOwnPropertyDescriptor(object, 'g').get); show(object.gen); show(object.later); show(object.f)
show(Object); show(Object.prototype.hasOwnProperty); show([].map); show(Math.max); show(plain.bind(1)); show(Error); show(Map.prototype.get)
console.log(String(plain) === `${plain}`, plain + '' === plain.toString(), (() => { }).toString())
console.log(RegExp('^' + Function.prototype.toString.call(Object.prototype.hasOwnProperty).replace(/[\\^$.*+?()[\]{}|]/g, '\\$&').replace(/hasOwnProperty|(function).*?(?=\\\()| for .+?(?=\\\])/g, '$1.*?') + '$').test(String(Map.prototype.has)))
try { Function.prototype.toString.call({}) } catch (e) { console.log(e.name, e.message) }
const anonymous = [function () { }, class { }, class { static a = 1 }]; anonymous.forEach(show)
