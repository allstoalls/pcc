"""Deriving Generic and Generic1: the representation of a data type, and the way there and back."""
import re

from ..inference import Constructed, prune, variables_of
from ..source_tree import SourceError
from .names import ConstructorName
from .types import applied, constant, spine

MODULE = "GHC.Generics"
MARK = "Generic'"  # Before the constructors of that module in derived code.


def _split(items, join, empty):
    """A balanced tree."""
    if len(items) < 2:
        return items[0] if items else empty
    middle = len(items) // 2
    return join(_split(items[:middle], join, empty), _split(items[middle:], join, empty))


def _type(name):
    return constant(f"{MODULE}.{name}")


def _pair(name):
    return lambda left, right: applied(_type(name), left, right)


def _described(kind, inside, *words):
    """`M1 kind description inside`. Only the name of the description's type says something."""
    return applied(_type("M1"), _type(kind), Constructed("'" + "\t".join(map(str, words))), inside)


class _Field:
    """The representation of a field: a type, and how an expression goes in and out of it."""

    def __init__(self, type_, last, node):
        self.wrap, self.unwrap = MARK + "K1 {}", MARK + "unK1 {}"
        self.type = applied(_type("K1"), _type("R"), type_)
        self.mapped = []  # The types that have to be functors.
        type_ = prune(type_)
        if last is None or last not in variables_of(type_):
            return
        if type_ is last:
            self.type, self.wrap, self.unwrap = _type("Par1"), MARK + "Par1 {}", MARK + "unPar1 {}"
            return
        head, arguments = spine(type_)
        outer = applied(head, *arguments[:-1])
        if last in variables_of(outer):
            raise SourceError(node.position, "Generic1 needs the last type parameter as the last argument of a field")
        inner = _Field(arguments[-1], last, node)
        if prune(arguments[-1]) is last:
            self.type, self.wrap, self.unwrap = applied(_type("Rec1"), outer), MARK + "Rec1 {}", MARK + "unRec1 {}"
            return
        self.type = applied(_type(":.:"), outer, inner.type)
        self.mapped = [outer, *inner.mapped]
        self.wrap = f"{MARK}Comp1 (pcc'fmap (\\y -> {inner.wrap.format('y')}) {{}})"
        self.unwrap = f"pcc'fmap (\\y -> {inner.unwrap.format('y')}) ({MARK}unComp1 {{}})"


def _constructor(info, last, node):
    """(type, the pattern of the value, that of its representation, the two expressions, types to map over)."""
    fields, selectors = [_Field(item, last, node) for item in info.parameters], []
    for index, field in enumerate(fields):
        name = info.fields[index] if info.fields else ""
        selectors.append(_described("S", field.type, name, int(bool(info.strict[index]))))
    side, level = info.fixity or ("infixl", 9)
    shown = f"{side} {level}" if info.short.startswith(":") else ""
    type_ = _described("C", _split(selectors, _pair(":*:"), _type("U1")), info.short, shown, int(bool(info.fields)))
    names = [f"g{index}" for index in range(info.arity)]

    def tree(parts):
        return _split(parts, lambda left, right: f"({MARK}Both {left} {right})", MARK + "U1")
    own = f"({info.short})" if info.short.startswith(":") else info.short
    return (type_, " ".join([own, *names]), tree([f"({MARK}M1 {name})" for name in names]),
            tree([f"({MARK}M1 ({field.wrap.format(name)}))" for field, name in zip(fields, names)]),
            " ".join([own, *(f"({field.unwrap.format(name)})" for field, name in zip(fields, names))]),
            [item for field in fields for item in field.mapped])


def _injections(count):
    """The way to each part of a balanced sum."""
    if count < 2:
        return ["{}"] * count
    middle = count // 2
    return [f"({MARK}{side} {way})" for side, size in (("L1", middle), ("R1", count - middle))
            for way in _injections(size)]


def generic(data, higher, node, package="main"):
    """(the representation type, the methods as text, the types that have to be functors)."""
    last = data.parameters[-1] if higher else None
    suffix = "1" if higher else ""
    parts = [_constructor(info, last, node) for info in data.constructors]
    if data.name.startswith("("):
        module, short = "GHC.Tuple", f"Tuple{len(data.name) - 1}" if "," in data.name else "Unit"
    elif data.name == "[]":
        module, short = "GHC.Types", "List"
    else:
        module, short = re.fullmatch(r"((?:[A-Z][\w']*\.)*)(.+)", data.name).groups()
    newtype = int(bool(data.constructors) and data.constructors[0].newtype)
    type_ = _described("D", _split([part[0] for part in parts], _pair(":+:"), _type("V1")),
                       short, module.rstrip("."), package, newtype)
    lines, back = [], []
    for (_, value, pattern, there, again, _), way in zip(parts, _injections(len(parts))):
        lines.append(f"from{suffix} ({value}) = {MARK}M1 {way.format(f'({MARK}M1 {there})')};")
        back.append(f"to{suffix} ({MARK}M1 {way.format(f'({MARK}M1 {pattern})')}) = {again};")
    if not parts:
        lines, back = [f"from{suffix} x = pcc'seq x ({MARK}M1 (pcc'coerce# x));"], [
            f"to{suffix} ({MARK}M1 x) = pcc'seq x (pcc'coerce# x);"]
    return type_, "\n".join(lines + back), [item for part in parts for item in part[-1]]


def marked(module):
    """The names of GHC.Generics for derived code."""
    found = {MARK + name: value for name, value in module.values.items()
             if isinstance(value, ConstructorName) or name.startswith("un")}
    return {**found, MARK + "Both": module.values[":*:"]}


GENERICS = r'''
{-# LANGUAGE MagicHash, TypeFamilies, TypeOperators, StandaloneDeriving, FlexibleContexts, DeriveGeneric, RankNTypes, ScopedTypeVariables #-}
module GHC.Generics where
import Data.Proxy
import Pcc.Base (typeRep#, TypeRep(..), Typeable)
infixr 5 :+:
infixr 6 :*:
infixr 7 :.:
data V1 p
data U1 p = U1
newtype Par1 p = Par1 { unPar1 :: p }
newtype Rec1 f p = Rec1 { unRec1 :: f p }
newtype K1 i c p = K1 { unK1 :: c }
newtype M1 i c f p = M1 { unM1 :: f p }
data (:+:) f g p = L1 (f p) | R1 (g p) deriving (Eq, Ord, Show, Read)
data (:*:) f g p = f p :*: g p deriving (Eq, Ord, Show, Read)
newtype (:.:) f g p = Comp1 { unComp1 :: f (g p) }
data R
data D
data C
data S
type Rec0 = K1 R
type D1 = M1 D
type C1 = M1 C
type S1 = M1 S
class Generic a where
  type Rep a :: * -> *
  from :: a -> Rep a x
  to :: Rep a x -> a
class Generic1 f where
  type Rep1 f :: * -> *
  from1 :: f a -> Rep1 f a
  to1 :: Rep1 f a -> f a
data Fixity = Prefix | Infix Associativity Int deriving (Eq, Show, Ord, Read)
data Associativity = LeftAssociative | RightAssociative | NotAssociative deriving (Eq, Show, Ord, Read, Enum, Bounded)
data SourceUnpackedness = NoSourceUnpackedness | SourceNoUnpack | SourceUnpack deriving (Eq, Show, Ord, Read, Enum, Bounded)
data SourceStrictness = NoSourceStrictness | SourceLazy | SourceStrict deriving (Eq, Show, Ord, Read, Enum, Bounded)
data DecidedStrictness = DecidedLazy | DecidedStrict | DecidedUnpack deriving (Eq, Show, Ord, Read, Enum, Bounded)
prec :: Fixity -> Int
prec Prefix = 10
prec (Infix _ n) = n
-- The word of a description, which is the name of its type.
word# :: forall d t f a. Typeable d => Int -> t d (f :: * -> *) a -> String
word# n _ = case typeRep# (Proxy :: Proxy d) of TypeRep# _ s _ -> go n (drop 1 s)
  where go 0 s = takeWhile (/= '\t') s
        go k s = go (k - 1) (drop 1 (dropWhile (/= '\t') s))
class Datatype d where
  datatypeName, moduleName, packageName :: t d (f :: * -> *) a -> String
  isNewtype :: t d (f :: * -> *) a -> Bool
instance Typeable d => Datatype d where
  datatypeName = word# 0
  moduleName = word# 1
  packageName = word# 2
  isNewtype x = word# 3 x == "1"
class Constructor c where
  conName :: t c (f :: * -> *) a -> String
  conFixity :: t c (f :: * -> *) a -> Fixity
  conIsRecord :: t c (f :: * -> *) a -> Bool
instance Typeable c => Constructor c where
  conName = word# 0
  conFixity x = case words (word# 1 x) of
    [side, n] -> Infix (case side of { "infixl" -> LeftAssociative; "infixr" -> RightAssociative; _ -> NotAssociative }) (read n)
    _ -> Prefix
  conIsRecord x = word# 2 x == "1"
class Selector s where
  selName :: t s (f :: * -> *) a -> String
  selSourceUnpackedness :: t s (f :: * -> *) a -> SourceUnpackedness
  selSourceStrictness :: t s (f :: * -> *) a -> SourceStrictness
  selDecidedStrictness :: t s (f :: * -> *) a -> DecidedStrictness
instance Typeable s => Selector s where
  selName = word# 0
  selSourceUnpackedness _ = NoSourceUnpackedness
  selSourceStrictness x = if word# 1 x == "1" then SourceStrict else NoSourceStrictness
  selDecidedStrictness x = if word# 1 x == "1" then DecidedStrict else DecidedLazy
instance Functor V1 where fmap _ x = x `seq` undefined
instance Functor U1 where fmap _ _ = U1
instance Functor Par1 where fmap f (Par1 a) = Par1 (f a)
instance Functor f => Functor (Rec1 f) where fmap f (Rec1 a) = Rec1 (fmap f a)
instance Functor (K1 i c) where fmap _ (K1 a) = K1 a
instance Functor f => Functor (M1 i c f) where fmap f (M1 a) = M1 (fmap f a)
instance (Functor f, Functor g) => Functor (f :+: g) where
  fmap f (L1 a) = L1 (fmap f a)
  fmap f (R1 a) = R1 (fmap f a)
instance (Functor f, Functor g) => Functor (f :*: g) where fmap f (a :*: b) = fmap f a :*: fmap f b
instance (Functor f, Functor g) => Functor (f :.: g) where fmap f (Comp1 a) = Comp1 (fmap (fmap f) a)
instance Eq (U1 p) where _ == _ = True
instance Ord (U1 p) where compare _ _ = EQ
instance Show (U1 p) where showsPrec _ U1 = showString "U1"
deriving instance Eq p => Eq (Par1 p)
deriving instance Ord p => Ord (Par1 p)
deriving instance Show p => Show (Par1 p)
deriving instance Eq (f p) => Eq (Rec1 f p)
deriving instance Ord (f p) => Ord (Rec1 f p)
deriving instance Show (f p) => Show (Rec1 f p)
deriving instance Eq c => Eq (K1 i c p)
deriving instance Ord c => Ord (K1 i c p)
deriving instance Show c => Show (K1 i c p)
deriving instance Eq (f p) => Eq (M1 i c f p)
deriving instance Ord (f p) => Ord (M1 i c f p)
deriving instance Show (f p) => Show (M1 i c f p)
deriving instance Eq (f (g p)) => Eq ((f :.: g) p)
deriving instance Ord (f (g p)) => Ord ((f :.: g) p)
deriving instance Show (f (g p)) => Show ((f :.: g) p)
instance Semigroup (U1 p) where _ <> _ = U1
instance Monoid (U1 p) where mempty = U1
instance Semigroup c => Semigroup (K1 i c p) where K1 a <> K1 b = K1 (a <> b)
instance Monoid c => Monoid (K1 i c p) where mempty = K1 mempty
instance Semigroup (f p) => Semigroup (M1 i c f p) where M1 a <> M1 b = M1 (a <> b)
instance Monoid (f p) => Monoid (M1 i c f p) where mempty = M1 mempty
instance (Semigroup (f p), Semigroup (g p)) => Semigroup ((f :*: g) p) where (a :*: b) <> (c :*: d) = (a <> c) :*: (b <> d)
instance (Monoid (f p), Monoid (g p)) => Monoid ((f :*: g) p) where mempty = mempty :*: mempty
newtype Generically a = Generically a
instance (Generic a, Semigroup (Rep a ())) => Semigroup (Generically a) where
  Generically a <> Generically b = Generically (to (from a <> from b :: Rep a ()))
instance (Generic a, Monoid (Rep a ())) => Monoid (Generically a) where mempty = Generically (to (mempty :: Rep a ()))
deriving instance Generic [a]
deriving instance Generic (Maybe a)
deriving instance Generic (Either a b)
deriving instance Generic Bool
deriving instance Generic Ordering
deriving instance Generic ()
deriving instance Generic (a, b)
deriving instance Generic (a, b, c)
deriving instance Generic (a, b, c, d)
deriving instance Generic (Proxy t)
deriving instance Generic1 []
deriving instance Generic1 Maybe
deriving instance Generic1 (Either a)
deriving instance Generic1 ((,) a)
deriving instance Generic1 Proxy
'''
