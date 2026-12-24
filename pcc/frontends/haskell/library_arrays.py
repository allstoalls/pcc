"""Arrays: Data.Array and the interfaces for arrays that change or keep evaluated elements."""
IX = r'''
module Data.Ix (Ix(..)) where
import Pcc.Base
'''

ARRAY = r'''
{-# LANGUAGE MagicHash, BangPatterns #-}
module Pcc.Array where
import Pcc.Base

infixl 9 !, //

-- The bounds, the number of elements and the elements.
data Array i e = Array !i !i !Int !(Array# e)

arrayElement# :: Array# e -> Int -> e
arrayElement# a i = case readArray# a i of Result x -> x
missing# :: e
missing# = throw (UndefinedElement "(Array.!): undefined array element")

listArray :: Ix i => (i, i) -> [e] -> Array i e
listArray (l, u) es = case rangeSize (l, u) of
  !n -> case newArray# n missing# of
    !a -> case fill a n 0 es of !_ -> Array l u n a
  where fill a n i xs = if i >= n then 0 else case xs of { [] -> 0; (x:r) -> case writeArray# a i x of !_ -> fill a n (i + 1) r }
array :: Ix i => (i, i) -> [(i, e)] -> Array i e
array (l, u) ies = case rangeSize (l, u) of
  !n -> case newArray# n missing# of
    !a -> case fill a ies of !_ -> Array l u n a
  where fill _ [] = 0
        fill a ((i, e):r) = case writeArray# a (index (l, u) i) e of !_ -> fill a r
(!) :: Ix i => Array i e -> i -> e
(!) (Array l u _ a) i = arrayElement# a (index (l, u) i)
bounds :: Array i e -> (i, i)
bounds (Array l u _ _) = (l, u)
numElements :: Array i e -> Int
numElements (Array _ _ n _) = n
indices :: Ix i => Array i e -> [i]
indices (Array l u _ _) = range (l, u)
elems :: Array i e -> [e]
elems (Array _ _ n a) = go 0 where go i = if i >= n then [] else arrayElement# a i : go (i + 1)
assocs :: Ix i => Array i e -> [(i, e)]
assocs a = zip (indices a) (elems a)
copyArray# :: Int -> Array# e -> Array# e
copyArray# n a = case newArray# n missing# of
  !b -> let go i = if i >= n then b else case readArray# a i of Result x -> case writeArray# b i x of !_ -> go (i + 1) in go 0
(//) :: Ix i => Array i e -> [(i, e)] -> Array i e
(//) (Array l u n a) ies = case copyArray# n a of
  !b -> let go [] = Array l u n b
            go ((i, e):r) = case writeArray# b (index (l, u) i) e of !_ -> go r
        in go ies
accumArray :: Ix i => (e -> a -> e) -> e -> (i, i) -> [(i, a)] -> Array i e
accumArray f z (l, u) ies = case rangeSize (l, u) of
  !n -> case newArray# n z of !a -> accumulate# f l u n a ies
accum :: Ix i => (e -> a -> e) -> Array i e -> [(i, a)] -> Array i e
accum f (Array l u n a) ies = case copyArray# n a of !b -> accumulate# f l u n b ies
accumulate# :: Ix i => (e -> a -> e) -> i -> i -> Int -> Array# e -> [(i, a)] -> Array i e
accumulate# f l u n a = go where
  go [] = Array l u n a
  go ((i, x):r) = case index (l, u) i of
    !k -> case readArray# a k of Result old -> let !new = f old x in case writeArray# a k new of !_ -> go r
ixmap :: (Ix i, Ix j) => (i, i) -> (i -> j) -> Array j e -> Array i e
ixmap b f a = array b [(i, a ! f i) | i <- range b]
instance Functor (Array i) where
  fmap f (Array l u n a) = case newArray# n missing# of
    !b -> let go i = if i >= n then Array l u n b else case readArray# a i of Result x -> case writeArray# b i (f x) of !_ -> go (i + 1) in go 0
instance Foldable (Array i) where
  foldr f z a = foldr f z (elems a)
  length = numElements
  toList = elems
instance Ix i => Traversable (Array i) where
  traverse f a@(Array l u _ _) = fmap (listArray (l, u)) (traverse f (elems a))
instance (Ix i, Eq e) => Eq (Array i e) where a == b = bounds a == bounds b && elems a == elems b
instance (Ix i, Ord e) => Ord (Array i e) where compare a b = compare (assocs a) (assocs b)
instance (Ix i, Show i, Show e) => Show (Array i e) where
  showsPrec d a = showParen (d > 9) (showString "array " . showsPrec 11 (bounds a) . showChar ' ' . showsPrec 11 (assocs a))

-- Arrays that change. Those called unboxed evaluate an element before it is stored.
newtype STArray s i e = STArray (Array i e)
newtype STUArray s i e = STUArray (Array i e)
newtype IOArray i e = IOArray (Array i e)
newtype IOUArray i e = IOUArray (Array i e)
newtype UArray i e = UArray (Array i e)
instance (Ix i, Show i, Show e) => Show (UArray i e) where showsPrec d (UArray a) = showsPrec d a
instance (Ix i, Eq e) => Eq (UArray i e) where UArray a == UArray b = a == b
instance (Ix i, Ord e) => Ord (UArray i e) where compare (UArray a) (UArray b) = compare a b

class Monad m => World# m where action# :: (World -> Result a) -> m a
instance World# IO where action# = IO
instance World# (ST s) where action# f = ST (coerce# f)
class World# m => MArray a e m where
  wrap# :: Array i e -> m (a i e)
  unwrap# :: a i e -> m (Array i e)
  strict# :: a i e -> m Bool
instance MArray (STArray s) e (ST s) where { wrap# a = return (STArray a); unwrap# (STArray a) = return a; strict# _ = return False }
instance MArray (STUArray s) e (ST s) where { wrap# a = return (STUArray a); unwrap# (STUArray a) = return a; strict# _ = return True }
instance MArray IOArray e IO where { wrap# a = return (IOArray a); unwrap# (IOArray a) = return a; strict# _ = return False }
instance MArray IOUArray e IO where { wrap# a = return (IOUArray a); unwrap# (IOUArray a) = return a; strict# _ = return True }

newArray :: (MArray a e m, Ix i) => (i, i) -> e -> m (a i e)
newArray (l, u) e = action# (\world -> case rangeSize (l, u) of !n -> case newArray# n e of !a -> Result (Array l u n a)) >>= wrap#
newArray_ :: (MArray a e m, Ix i) => (i, i) -> m (a i e)
newArray_ b = newArray b (coerce# (0 :: Int))
unsafeNewArray_ :: (MArray a e m, Ix i) => (i, i) -> m (a i e)
unsafeNewArray_ = newArray_
newListArray :: (MArray a e m, Ix i) => (i, i) -> [e] -> m (a i e)
newListArray b es = action# (\world -> case listArray b es of !a -> Result a) >>= wrap#
newGenArray :: (MArray a e m, Ix i) => (i, i) -> (i -> m e) -> m (a i e)
newGenArray b f = mapM f (range b) >>= newListArray b
unsafeRead :: (MArray a e m, Ix i) => a i e -> Int -> m e
unsafeRead m i = unwrap# m >>= \(Array _ _ _ a) -> action# (\world -> readArray# a i)
unsafeWrite :: (MArray a e m, Ix i) => a i e -> Int -> e -> m ()
unsafeWrite m i e = unwrap# m >>= \(Array _ _ _ a) -> strict# m >>= \s ->
  action# (\world -> if s then e `seq` (case writeArray# a i e of !_ -> Result ()) else case writeArray# a i e of !_ -> Result ())
readArray :: (MArray a e m, Ix i) => a i e -> i -> m e
readArray m i = unwrap# m >>= \(Array l u _ a) -> action# (\world -> case index (l, u) i of !k -> readArray# a k)
writeArray :: (MArray a e m, Ix i) => a i e -> i -> e -> m ()
writeArray m i e = unwrap# m >>= \(Array l u _ _) -> unsafeWrite m (index (l, u) i) e
modifyArray, modifyArray' :: (MArray a e m, Ix i) => a i e -> i -> (e -> e) -> m ()
modifyArray m i f = readArray m i >>= \x -> writeArray m i (f x)
modifyArray' m i f = readArray m i >>= \x -> let y = f x in y `seq` writeArray m i y
getBounds :: (MArray a e m, Ix i) => a i e -> m (i, i)
getBounds m = unwrap# m >>= \a -> return (bounds a)
getNumElements :: (MArray a e m, Ix i) => a i e -> m Int
getNumElements m = unwrap# m >>= \a -> return (numElements a)
getElems :: (MArray a e m, Ix i) => a i e -> m [e]
getElems m = freeze# m >>= \a -> return (elems a)
getAssocs :: (MArray a e m, Ix i) => a i e -> m [(i, e)]
getAssocs m = freeze# m >>= \a -> return (assocs a)
mapArray :: (MArray a x m, MArray a y m, Ix i) => (x -> y) -> a i x -> m (a i y)
mapArray f m = freeze# m >>= \a -> action# (\world -> case fmap f a of !b -> Result b) >>= wrap#
freeze# :: (MArray a e m, Ix i) => a i e -> m (Array i e)
freeze# m = unwrap# m >>= \(Array l u n a) -> action# (\world -> case copyArray# n a of !b -> Result (Array l u n b))

class IArray a e where
  fromBoxed# :: Array i e -> a i e
  toBoxed# :: a i e -> Array i e
instance IArray Array e where { fromBoxed# a = a; toBoxed# a = a }
instance IArray UArray e where { fromBoxed# a = foldr seq (UArray a) (elems a); toBoxed# (UArray a) = a }
freeze :: (Ix i, MArray a e m, IArray b e) => a i e -> m (b i e)
freeze m = freeze# m >>= \a -> return (fromBoxed# a)
unsafeFreeze :: (Ix i, MArray a e m, IArray b e) => a i e -> m (b i e)
unsafeFreeze m = unwrap# m >>= \a -> return (fromBoxed# a)
thaw :: (Ix i, IArray a e, MArray b e m) => a i e -> m (b i e)
thaw a = case toBoxed# a of Array l u n x -> action# (\world -> case copyArray# n x of !b -> Result (Array l u n b)) >>= wrap#
unsafeThaw :: (Ix i, IArray a e, MArray b e m) => a i e -> m (b i e)
unsafeThaw = thaw
runSTArray :: (forall s. ST s (STArray s i e)) -> Array i e
runSTArray m = case runST m of STArray a -> a
runSTUArray :: (forall s. ST s (STUArray s i e)) -> UArray i e
runSTUArray m = case runST m of STUArray a -> UArray a
'''

GENERAL_ARRAY = r'''
{-# LANGUAGE MagicHash #-}
module Pcc.IArray where
import Pcc.Base
import Pcc.Array (Array, UArray, IArray(..))
import qualified Pcc.Array as A
infixl 9 !, //, !?
array :: (IArray a e, Ix i) => (i, i) -> [(i, e)] -> a i e
array b l = fromBoxed# (A.array b l)
listArray :: (IArray a e, Ix i) => (i, i) -> [e] -> a i e
listArray b l = fromBoxed# (A.listArray b l)
genArray :: (IArray a e, Ix i) => (i, i) -> (i -> e) -> a i e
genArray b f = listArray b (map f (range b))
accumArray :: (IArray a e, Ix i) => (e -> x -> e) -> e -> (i, i) -> [(i, x)] -> a i e
accumArray f z b l = fromBoxed# (A.accumArray f z b l)
(!) :: (IArray a e, Ix i) => a i e -> i -> e
a ! i = toBoxed# a A.! i
(!?) :: (IArray a e, Ix i) => a i e -> i -> Maybe e
a !? i = if inRange (bounds a) i then Just (a ! i) else Nothing
unsafeAt :: (IArray a e, Ix i) => a i e -> Int -> e
unsafeAt a i = case toBoxed# a of A.Array _ _ _ x -> A.arrayElement# x i
bounds :: (IArray a e, Ix i) => a i e -> (i, i)
bounds a = A.bounds (toBoxed# a)
numElements :: (IArray a e, Ix i) => a i e -> Int
numElements a = A.numElements (toBoxed# a)
indices :: (IArray a e, Ix i) => a i e -> [i]
indices a = A.indices (toBoxed# a)
elems :: (IArray a e, Ix i) => a i e -> [e]
elems a = A.elems (toBoxed# a)
assocs :: (IArray a e, Ix i) => a i e -> [(i, e)]
assocs a = A.assocs (toBoxed# a)
(//) :: (IArray a e, Ix i) => a i e -> [(i, e)] -> a i e
a // l = fromBoxed# (toBoxed# a A.// l)
accum :: (IArray a e, Ix i) => (e -> x -> e) -> a i e -> [(i, x)] -> a i e
accum f a l = fromBoxed# (A.accum f (toBoxed# a) l)
amap :: (IArray a x, IArray a y, Ix i) => (x -> y) -> a i x -> a i y
amap f a = fromBoxed# (fmap f (toBoxed# a))
ixmap :: (IArray a e, Ix i, Ix j) => (i, i) -> (i -> j) -> a j e -> a i e
ixmap b f a = fromBoxed# (A.ixmap b f (toBoxed# a))
'''
