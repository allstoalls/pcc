"""Source-bound invariant for the two private empty singleton casts.

No new managed-root, GC, cast or class-initialization rule is introduced. The
actual parsed owned roster has no reference instance payload (the inherited
modCount is integral); every concrete E-returning list or iterator member
throws. The reviewed inherited methods preserve that invariant: additions
reach the throwing indexed operation, empty iteration visits no values,
remove/retain/clear cannot publish an element. Lock their *actual* sources and
the remaining direct bodies to prevent a future arbitrary retyping. The
native and same-source JDK tests separately verify identity, lifetime and
observable behavior. This is a closed source invariant check, not a proof of
the compiler/backend or of concurrent GC.
"""
from hashlib import sha256

import pytest

from pcc.frontends.java.object_library import LIBRARY
from pcc.frontends.java.source_object_syntax import ObjectParser


COLLECTIONS="java/util/Collections"
# Actual reviewed owned sources, independent of the external JDK edition. The
# AST checks below project the storage and element-return invariant rather
# than relying on the hashes alone. Exact body locks guard unprojected routes.
LOCKS={
    "java/util/Iterator":"98da78e3231af988cd3663512e7277e2738bd4257d26d340c536d8ef2df51c77",
    "java/util/Collection":"b58da86796083dcd23f3ce338a039005aa5ca46e4d081eb46519504c697cfc68",
    "java/util/List":"b60af63013a6f589d184dc5acf59837a5b15de36b781a35edee076103a81a822",
    "java/util/RandomAccess":"7c503c618745e413f5aa214e2d564e32495ff0923f5f42ddcb9b0f755494bbec",
    "java/util/AbstractCollection":"ffe37a6e3e1dedc09c755e9e1e59f8cc5d19f27fbfbe0cef8b8fd27b4e5fc1ac",
    "java/util/AbstractList":"c5f0a47bdbf9e6d93b4db3114bbabe69a0be8e015c0052f3e42212cb4eba55f0",
    COLLECTIONS:"8ac0771f895ce36d56236398b9fcade2fa12bc43394ab1eb59e3e7dc46fb67b7",
    "java/lang/Object":"2cdb3dff3893d7db5a7ae4c955ee063a60737e60d4d2c08ff1317bc434b30015",
    "java/io/Serializable":"b3cf49887aa52a24420732dc8bbbf8c8f7b57778986679afd317a6384bd56095",
    "java/lang/Iterable":"7909850b7c5f036f3c844618b85ddd6f9382e99ca6f97d3eaa70f655263672b5",
}


def require(condition, reason):
    if not condition:
        raise ValueError("Java empty singleton source invariant: "+reason)


def single_body(method, kind):
    body=method.body
    require(body is not None and body.kind=="block" and len(body.children)==1 and body.children[0].kind==kind,
            method.owner+"."+method.token.text+" must have one "+kind)
    return body.children[0]


def method(program, name, count=0):
    items=[m for m in program.methods if m.token.text==name and len(m.parameters)==count]
    require(len(items)==1,program.name+"."+name+" roster")
    return items[0]


def returned_cast(method, dtype, field):
    result=single_body(method,"return")
    require(len(result.children)==1,"single returned value")
    cast=result.children[0]
    require(cast.kind=="cast" and str(cast.value)==dtype and len(cast.children)==1,
            method.owner+"."+method.token.text+" actual nominal cast")
    child=cast.children[0]
    require(child.kind=="name" and child.value==field and not child.children,
            method.owner+"."+method.token.text+" exact private singleton source")



def expression_statement(node):
    require(node.kind=="expression" and len(node.children)==1,"one expression statement")
    return node.children[0]


def name(node,value):
    return node.kind=="name" and node.value==value and not node.children


def typed_new(method, target, argument):
    result=single_body(method,"return").children
    require(len(result)==1 and result[0].kind=="class_new" and str(result[0].value)==target and
            len(result[0].children)==1 and name(result[0].children[0],argument),"fresh nominal element owner")


def singleton_source_invariant(owner,sequence,iterator):
    """A separate reified edge, never retyping either element-free singleton.

    The source constructors store the same typed E once in a final field;
    published element-bearing instances are fresh. Iterator availability is
    a scalar, independent of the immutable element reference. Existing Java
    descriptor/constructor/return ownership lowering is not changed.
    """
    factory=method(owner,"singletonList",1)
    require(factory.modifiers=={"public","static"} and [p.text for p in factory.type_parameters]==["T"] and
            tuple(str(t) for t in factory.parameter_types)==("T",) and str(factory.result)=="List<T>",
            "fresh public typed singleton factory")
    typed_new(factory,"SingletonList<T>","value")
    for item in (sequence,iterator):
        require(item.modifiers=={"private","static","final"} and [p.text for p in item.type_parameters]==["E"] and
                not item.member_classes and not item.instance_initializers and not item.static_initializers,
                "closed separate element owner "+item.name)
        element,*rest=item.fields
        require(element.token.text=="element" and str(element.dtype)=="E" and element.initializer is None and
                element.modifiers=={"private","final"},"one final nominal element edge "+item.name)
        if item is sequence:
            require(not rest,"list has no extra mutable state")
        else:
            require(len(rest)==1 and rest[0].token.text=="available" and str(rest[0].dtype)=="boolean" and
                    rest[0].modifiers=={"private"} and rest[0].initializer.kind=="bool" and rest[0].initializer.value is True,
                    "iterator availability is an independent scalar")
        [ctor]=item.constructors
        require(ctor.modifiers=={"private"} and tuple(str(t) for t in ctor.parameter_types)==("E",),
                "same nominal constructor argument")
        steps=ctor.body.children
        require(ctor.body.kind=="block" and len(steps)==1,"one constructor write")
        write=expression_statement(steps[0])
        require(write.kind=="mutation" and write.value=="=" and len(write.children)==2,"element assignment")
        slot,value=write.children
        require(slot.kind=="field_access" and slot.value=="element" and len(slot.children)==1 and
                slot.children[0].kind=="this" and name(value,"value"),"same element, same final receiver slot")
        for entry in item.methods:
            remaining=[entry.body]
            while remaining:
                node=remaining.pop()
                require(node is not None and node.kind!="cast","no unchecked retyping of an element-bearing owner")
                if node.kind=="mutation":
                    target=node.children[0]
                    require(item is iterator and name(target,"available"),"only iterator scalar can change")
                remaining.extend(node.children)
    require(str(sequence.superclass)=="AbstractList<E>" and {str(t) for t in sequence.interfaces}=={"RandomAccess","Serializable"} and
            iterator.superclass is None and [str(t) for t in iterator.interfaces]==["Iterator<E>"],"nominal list and iterator inheritance")
    typed_new(method(sequence,"iterator"),"SingletonIterator<E>","element")
    for entry in (method(sequence,"get",1),method(iterator,"next")):
        require(str(entry.result)=="E" and entry.body.children[-1].kind=="return" and
                len(entry.body.children[-1].children)==1 and name(entry.body.children[-1].children[0],"element"),
                "return the retained nominal element")
    single_body(method(sequence,"removeIf",1),"throw")
    single_body(method(iterator,"remove"),"throw")
    # The singleton iteration contract is different from the ordinary default
    # iterator: a throwing Consumer must not consume the element first.
    body=method(iterator,"forEachRemaining",1).body
    require(body.kind=="block" and len(body.children)==2 and all(n.kind=="if" for n in body.children),
            "null check and availability branch")
    guard,active=body.children
    require(guard.children[1].kind=="block" and guard.children[1].children[0].kind=="throw" and
            name(active.children[0],"available") and active.children[1].kind=="block","actual scalar availability guard")
    actions=active.children[1].children
    require(len(actions)==2,"one callback then one consumption")
    call,consume=(expression_statement(n) for n in actions)
    require(call.kind=="call" and call.value=="action.accept" and len(call.children)==1 and name(call.children[0],"element") and
            consume.kind=="mutation" and consume.value=="=" and name(consume.children[0],"available") and
            consume.children[1].kind=="bool" and consume.children[1].value is False,"consume only after normal callback")


def project(sources=LIBRARY):
    parsed={}
    for name in LOCKS:
        units=ObjectParser(sources[name],name+".java",trusted=True).parse_unit()
        require(len(units)==1 and units[0].name==name,"nominal owner "+name)
        parsed[name]=units[0]
    owner=parsed[COLLECTIONS]
    children={member.simple_name:member for member in owner.member_classes}
    require(set(children)=={"EmptyList","EmptyIterator","SingletonList","SingletonIterator"},"closed empty and one-element class roster")
    empty,iterator=children["EmptyList"],children["EmptyIterator"]
    require(owner.modifiers=={"public","final"} and not owner.static_initializers,
            "closed class initializer owner")
    for item in (empty,iterator):
        require(item.modifiers=={"private","static","final"} and
                [x.text for x in item.type_parameters]==["E"],"closed nominal parameter owner "+item.name)
        require(not item.fields and not item.member_classes and not item.instance_initializers and
                not item.static_initializers,"element-free singleton storage "+item.name)
        require(len(item.constructors)==1 and not item.constructors[0].parameters and
                item.constructors[0].body.kind=="block" and not item.constructors[0].body.children,
                "empty singleton construction "+item.name)
    require(str(empty.superclass)=="AbstractList<E>" and {str(x) for x in empty.interfaces}=={"RandomAccess","Serializable"},
            "read-only List inheritance")
    require(iterator.superclass is None and [str(x) for x in iterator.interfaces]==["Iterator<E>"],
            "read-only Iterator inheritance")
    fields=owner.fields
    require([f.token.text for f in fields]==["EMPTY_ITERATOR","EMPTY_LIST"],"closed static singleton roster/order")
    declarations=[]
    for f,dtype,target in zip(fields,("Iterator<?>","List<?>"),("EmptyIterator<Object>","EmptyList<Object>")):
        init=f.initializer
        require(f.modifiers=={"private","static","final"} and str(f.dtype)==dtype and
                init is not None and init.kind=="class_new" and str(init.value)==target and not init.children,
                "private one-time singleton root "+f.token.text)
        declarations.append((f.token.text,dtype,target))
    cast=method(owner,"emptyList")
    require(cast.modifiers=={"public","static","final"} and [p.text for p in cast.type_parameters]==["T"] and
            str(cast.result)=="List<T>" and {m.token.text for m in owner.methods}=={"emptyList","singletonList"} and
            len(owner.methods)==2,"closed empty and fresh creation routes")
    returned_cast(cast,"List<T>","EMPTY_LIST")
    returned_cast(method(empty,"iterator"),"Iterator<E>","Collections.EMPTY_ITERATOR")
    singleton_source_invariant(owner,children["SingletonList"],children["SingletonIterator"])
    # The only inherited instance field is an integer. There is no reference
    # payload even when aliases of unrelated nominal E share this object.
    instance_fields=[(owner_name,f.token.text,str(f.dtype)) for owner_name,item in parsed.items() if owner_name!=COLLECTIONS
                     for f in item.fields if "static" not in f.modifiers]
    require(instance_fields==[("java/util/AbstractList","modCount","int")],"closed element-free ancestor storage")
    # Direct/inherited E returns must never produce any reference element.
    concrete=[empty,iterator,parsed["java/util/AbstractList"],parsed["java/util/AbstractCollection"],parsed["java/lang/Object"]]
    reads=[]
    for item in concrete:
        for candidate in item.methods:
            if str(candidate.result)!="E" or candidate.body is None:
                continue
            failure=single_body(candidate,"throw")
            require(len(failure.children)==1 and failure.children[0].kind=="class_new","actual terminal element read")
            reads.append((item.name,candidate.token.text,str(failure.children[0].value)))
    require(set(reads)=={
        (empty.name,"get","IndexOutOfBoundsException"),
        (iterator.name,"next","NoSuchElementException"),
        ("java/util/AbstractList","set","UnsupportedOperationException"),
        ("java/util/AbstractList","remove","UnsupportedOperationException"),
    } and len(reads)==4,"actual concrete element-return roster")
    single_body(method(parsed["java/util/AbstractList"],"add",2),"throw")
    single_body(method(iterator,"remove"),"throw")
    has_next=single_body(method(iterator,"hasNext"),"return").children
    require(len(has_next)==1 and has_next[0].kind=="bool" and has_next[0].value is False,"closed empty iteration")
    for name,digest in LOCKS.items():
        require(sha256(sources[name].encode()).hexdigest()==digest,"unreviewed direct or inherited body "+name)
    return tuple(declarations),tuple(instance_fields),tuple(reads)


def test_actual_empty_singleton_casts_have_no_element_storage_or_return_route():
    roots,fields,reads=project()
    assert len(roots)==2 and len(fields)==1 and len(reads)==4


@pytest.mark.parametrize("owner,old,new",[
    (COLLECTIONS,"private EmptyList() {}","private E retained; private EmptyList() {}"),
    (COLLECTIONS,"private static final List<?> EMPTY_LIST","private static List<?> EMPTY_LIST"),
    (COLLECTIONS,"return (List<T>) EMPTY_LIST;","return (List<T>) EMPTY_ITERATOR;"),
    (COLLECTIONS,"public E next() { throw new NoSuchElementException(); }","public E next() { return null; }"),
    (COLLECTIONS,'throw new IndexOutOfBoundsException("Index: " + index);','return null;'),
    (COLLECTIONS,"public boolean hasNext() { return false; }","public boolean hasNext() { return true; }"),
    ("java/util/AbstractList","public void add(int index, E item) { throw new UnsupportedOperationException(); }",
     "public void add(int index, E item) {}"),
    ("java/util/AbstractCollection","boolean changed = false;\n        for (E item : other) { changed |= add(item); }",
     "boolean changed = true;\n        for (E item : other) { changed |= add(item); }"),
])
def test_mutated_source_never_enters_empty_cast_invariant(owner,old,new):
    # Only inspect the changed source; no mutated object is compiled or run.
    sources=dict(LIBRARY)
    assert sources[owner].count(old)==1
    sources[owner]=sources[owner].replace(old,new)
    with pytest.raises(ValueError,match="Java empty singleton source invariant"):
        project(sources)


@pytest.mark.parametrize("old,new",[
    ("private final E element;\n        private SingletonList", "private E element;\n        private SingletonList"),
    ("return new SingletonList<T>(value);", "return (List<T>) EMPTY_LIST;"),
    ("private SingletonList(E value) { this.element = value; }", "private SingletonList(E value) { this.element = null; }"),
    ("public boolean removeIf(Predicate<? super E> filter) { throw new UnsupportedOperationException(); }",
     "public boolean removeIf(Predicate<? super E> filter) { return false; }"),
    ("action.accept(element);\n                available = false;", "available = false;\n                action.accept(element);"),
])
def test_mutated_element_owner_or_callback_order_never_enters_source_invariant(old,new):
    sources=dict(LIBRARY)
    assert sources[COLLECTIONS].count(old)==1
    sources[COLLECTIONS]=sources[COLLECTIONS].replace(old,new)
    with pytest.raises(ValueError,match="Java empty singleton source invariant"):
        project(sources)
