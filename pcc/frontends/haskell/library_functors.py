"""Modules about functors, monads and folds."""
NONEMPTY = r'''
module Data.List.NonEmpty (module Data.List.NonEmpty, NonEmpty(..)) where
import Pcc.Base (NonEmpty(..))
import Prelude hiding (head, tail, map, last, init, length, reverse, zip, zipWith, filter, take, drop, takeWhile, (!!))
import qualified Data.List as L
deriving instance Show a => Show (NonEmpty a)
deriving instance Read a => Read (NonEmpty a)
deriving instance Functor NonEmpty
deriving instance Foldable NonEmpty
deriving instance Traversable NonEmpty
infixr 5 <|
instance Semigroup (NonEmpty a) where (x :| xs) <> (y :| ys) = x :| (xs ++ y : ys)
instance Applicative NonEmpty where { pure x = x :| []; fs <*> xs = fromList [f x | f <- toList fs, x <- toList xs] }
instance Monad NonEmpty where m >>= f = fromList (concatMap (toList . f) (toList m))
toList :: NonEmpty a -> [a]
toList (x :| xs) = x : xs
fromList :: [a] -> NonEmpty a
fromList (x:xs) = x :| xs
fromList [] = error "NonEmpty.fromList: empty list"
nonEmpty :: [a] -> Maybe (NonEmpty a)
nonEmpty [] = Nothing
nonEmpty (x:xs) = Just (x :| xs)
head, last :: NonEmpty a -> a
head (x :| _) = x
last (x :| xs) = L.last (x : xs)
tail, init :: NonEmpty a -> [a]
tail (_ :| xs) = xs
init (x :| xs) = L.init (x : xs)
length :: NonEmpty a -> Int
length (_ :| xs) = 1 + L.length xs
map :: (a -> b) -> NonEmpty a -> NonEmpty b
map = fmap
(<|), cons :: a -> NonEmpty a -> NonEmpty a
x <| (y :| ys) = x :| y : ys
cons = (<|)
singleton :: a -> NonEmpty a
singleton x = x :| []
reverse :: NonEmpty a -> NonEmpty a
reverse = lift L.reverse
lift :: ([a] -> [b]) -> NonEmpty a -> NonEmpty b
lift f = fromList . f . toList
sort :: Ord a => NonEmpty a -> NonEmpty a
sort = lift L.sort
sortBy :: (a -> a -> Ordering) -> NonEmpty a -> NonEmpty a
sortBy f = lift (L.sortBy f)
sortOn, sortWith :: Ord b => (a -> b) -> NonEmpty a -> NonEmpty a
sortOn f = lift (L.sortOn f)
sortWith f = lift (L.sortBy (\a b -> compare (f a) (f b)))
nub :: Eq a => NonEmpty a -> NonEmpty a
nub = lift L.nub
zip :: NonEmpty a -> NonEmpty b -> NonEmpty (a, b)
zip = zipWith (,)
zipWith :: (a -> b -> c) -> NonEmpty a -> NonEmpty b -> NonEmpty c
zipWith f (x :| xs) (y :| ys) = f x y :| L.zipWith f xs ys
filter, takeWhile :: (a -> Bool) -> NonEmpty a -> [a]
filter p = L.filter p . toList
takeWhile p = L.takeWhile p . toList
take, drop :: Int -> NonEmpty a -> [a]
take n = L.take n . toList
drop n = L.drop n . toList
(!!) :: NonEmpty a -> Int -> a
xs !! n = toList xs L.!! n
group :: Eq a => [a] -> [NonEmpty a]
group = groupBy (==)
groupBy :: (a -> a -> Bool) -> [a] -> [NonEmpty a]
groupBy eq = L.map fromList . L.groupBy eq
groupWith, groupAllWith :: Ord b => (a -> b) -> [a] -> [NonEmpty a]
groupWith f = groupBy (\x y -> f x == f y)
groupAllWith f = groupWith f . L.sortBy (\a b -> compare (f a) (f b))
'''

MONADS = r'''
module Pcc.Monads where
import Pcc.Base
class Monad m => MonadIO m where liftIO :: IO a -> m a
instance MonadIO IO where liftIO = id
class Monad m => MonadFix m where mfix :: (a -> m a) -> m a
instance MonadFix Maybe where
  mfix f = let a = f (unJust a) in a where { unJust (Just x) = x; unJust Nothing = errorWithoutStackTrace "mfix Maybe: Nothing" }
instance MonadFix [] where
  mfix f = case fix (f . head) of { [] -> []; (x:_) -> x : mfix (tail . f) }
instance MonadFix (Either e) where
  mfix f = let a = f (unRight a) in a where { unRight (Right x) = x; unRight _ = errorWithoutStackTrace "mfix Either: Left" }
instance MonadFix ((->) r) where mfix f = \r -> let a = f a r in a
instance MonadFix Identity where mfix f = Identity (fix (runIdentity . f))
instance MonadFix IO where mfix = fixIO
instance MonadFix (ST s) where
  mfix f = newSTRef (errorWithoutStackTrace "cyclic evaluation in fixST") >>= \r ->
    unsafeInterleaveST (readSTRef r) >>= \x -> f x >>= \y -> writeSTRef r y >> return y
class Monad m => MonadZip m where
  mzip :: m a -> m b -> m (a, b)
  mzip = mzipWith (,)
  mzipWith :: (a -> b -> c) -> m a -> m b -> m c
  mzipWith f a b = fmap (uncurry f) (mzip a b)
  munzip :: m (a, b) -> (m a, m b)
  munzip ab = (fmap fst ab, fmap snd ab)
instance MonadZip [] where { mzip = zip; mzipWith = zipWith; munzip = unzip }
instance MonadZip Maybe where mzipWith = liftA2
instance MonadZip Identity where mzipWith = liftA2
'''

CLASSES = r'''
module Data.Functor.Classes where
import Prelude
import Data.List.NonEmpty (NonEmpty(..))
import Data.Functor.Const
import Data.Functor.Identity
class Eq1 f where liftEq :: (a -> b -> Bool) -> f a -> f b -> Bool
class Eq1 f => Ord1 f where liftCompare :: (a -> b -> Ordering) -> f a -> f b -> Ordering
class Show1 f where
  liftShowsPrec :: (Int -> a -> ShowS) -> ([a] -> ShowS) -> Int -> f a -> ShowS
  liftShowList :: (Int -> a -> ShowS) -> ([a] -> ShowS) -> [f a] -> ShowS
  liftShowList sp sl = showListWith (liftShowsPrec sp sl 0)
class Read1 f where
  liftReadsPrec :: (Int -> ReadS a) -> ReadS [a] -> Int -> ReadS (f a)
  liftReadList :: (Int -> ReadS a) -> ReadS [a] -> ReadS [f a]
  liftReadList rp rl = readListWith (liftReadsPrec rp rl 0)
eq1 :: (Eq1 f, Eq a) => f a -> f a -> Bool
eq1 = liftEq (==)
compare1 :: (Ord1 f, Ord a) => f a -> f a -> Ordering
compare1 = liftCompare compare
showsPrec1 :: (Show1 f, Show a) => Int -> f a -> ShowS
showsPrec1 = liftShowsPrec showsPrec showList
readsPrec1 :: (Read1 f, Read a) => Int -> ReadS (f a)
readsPrec1 = liftReadsPrec readsPrec readList
showListWith :: (a -> ShowS) -> [a] -> ShowS
showListWith _ [] s = "[]" ++ s
showListWith f (x:xs) s = '[' : f x (go xs) where { go [] = ']' : s; go (y:ys) = ',' : f y (go ys) }
readListWith :: ReadS a -> ReadS [a]
readListWith rs = readParen False (\r -> [p | ("[", s) <- lex r, p <- first s]) where
  first s = [([], t) | ("]", t) <- lex s] ++ [(x : xs, u) | (x, t) <- rs s, (xs, u) <- more t]
  more s = [([], t) | ("]", t) <- lex s] ++ [(x : xs, v) | (",", t) <- lex s, (x, u) <- rs t, (xs, v) <- more u]
showsUnaryWith :: (Int -> a -> ShowS) -> String -> Int -> a -> ShowS
showsUnaryWith sp name d x = showParen (d > 10) (showString name . showChar ' ' . sp 11 x)
showsBinaryWith :: (Int -> a -> ShowS) -> (Int -> b -> ShowS) -> String -> Int -> a -> b -> ShowS
showsBinaryWith sp1 sp2 name d x y = showParen (d > 10) (showString name . showChar ' ' . sp1 11 x . showChar ' ' . sp2 11 y)
readsData :: (String -> ReadS a) -> Int -> ReadS a
readsData reader d = readParen (d > 10) (\r -> [res | (kw, s) <- lex r, res <- reader kw s])
readsUnaryWith :: (Int -> ReadS a) -> String -> (a -> t) -> String -> ReadS t
readsUnaryWith rp name cons kw s = [(cons x, t) | kw == name, (x, t) <- rp 11 s]
readsBinaryWith :: (Int -> ReadS a) -> (Int -> ReadS b) -> String -> (a -> b -> t) -> String -> ReadS t
readsBinaryWith rp1 rp2 name cons kw s = [(cons x y, u) | kw == name, (x, t) <- rp1 11 s, (y, u) <- rp2 11 t]
instance Eq1 [] where { liftEq _ [] [] = True; liftEq eq (x:xs) (y:ys) = eq x y && liftEq eq xs ys; liftEq _ _ _ = False }
instance Ord1 [] where
  liftCompare _ [] [] = EQ
  liftCompare _ [] _ = LT
  liftCompare _ _ [] = GT
  liftCompare c (x:xs) (y:ys) = c x y <> liftCompare c xs ys
instance Show1 [] where liftShowsPrec _ sl _ = sl
instance Read1 [] where liftReadsPrec _ rl _ = rl
instance Eq1 NonEmpty where liftEq eq (a :| as) (b :| bs) = eq a b && liftEq eq as bs
instance Ord1 NonEmpty where liftCompare cmp (a :| as) (b :| bs) = cmp a b <> liftCompare cmp as bs
instance Show1 NonEmpty where
  liftShowsPrec sp sl d (a :| as) = showParen (d > 5) (sp 6 a . showString " :| " . sl as)
instance Read1 NonEmpty where
  liftReadsPrec rp rl d = readParen (d > 5) (\s -> [(a :| as, u) | (a, r) <- rp 6 s, (":|", t) <- lex r, (as, u) <- rl t])
instance Eq1 Maybe where { liftEq _ Nothing Nothing = True; liftEq eq (Just x) (Just y) = eq x y; liftEq _ _ _ = False }
instance Ord1 Maybe where
  liftCompare _ Nothing Nothing = EQ
  liftCompare _ Nothing _ = LT
  liftCompare _ _ Nothing = GT
  liftCompare c (Just x) (Just y) = c x y
instance Show1 Maybe where { liftShowsPrec _ _ _ Nothing = showString "Nothing"; liftShowsPrec sp _ d (Just x) = showsUnaryWith sp "Just" d x }
instance Read1 Maybe where
  liftReadsPrec rp _ d r = readParen False (\s -> [(Nothing, t) | ("Nothing", t) <- lex s]) r ++ readsData (readsUnaryWith rp "Just" Just) d r
instance Eq a => Eq1 (Either a) where { liftEq _ (Left x) (Left y) = x == y; liftEq eq (Right x) (Right y) = eq x y; liftEq _ _ _ = False }
instance Ord a => Ord1 (Either a) where
  liftCompare _ (Left x) (Left y) = compare x y
  liftCompare _ (Left _) _ = LT
  liftCompare _ _ (Left _) = GT
  liftCompare c (Right x) (Right y) = c x y
instance Show a => Show1 (Either a) where
  liftShowsPrec _ _ d (Left x) = showsUnaryWith showsPrec "Left" d x
  liftShowsPrec sp _ d (Right x) = showsUnaryWith sp "Right" d x
instance Read a => Read1 (Either a) where
  liftReadsPrec rp _ = readsData (\r s -> readsUnaryWith readsPrec "Left" Left r s ++ readsUnaryWith rp "Right" Right r s)
instance Read a => Read1 ((,) a) where
  liftReadsPrec rp _ _ = readParen False (\r -> [((x, y), w) | ("(", s) <- lex r, (x, t) <- readsPrec 0 s, (",", u) <- lex t, (y, v) <- rp 0 u, (")", w) <- lex v])
instance Read a => Read1 (Const a) where liftReadsPrec _ _ = readsData (readsUnaryWith readsPrec "Const" Const)
instance Eq a => Eq1 ((,) a) where liftEq eq (a, x) (b, y) = a == b && eq x y
instance Ord a => Ord1 ((,) a) where liftCompare c (a, x) (b, y) = compare a b <> c x y
instance Show a => Show1 ((,) a) where liftShowsPrec sp _ _ (a, x) = showChar '(' . shows a . showChar ',' . sp 0 x . showChar ')'
instance Eq1 Identity where liftEq eq (Identity x) (Identity y) = eq x y
instance Ord1 Identity where liftCompare c (Identity x) (Identity y) = c x y
instance Show1 Identity where liftShowsPrec sp _ d (Identity x) = showsUnaryWith sp "Identity" d x
instance Read1 Identity where liftReadsPrec rp _ = readsData (readsUnaryWith rp "Identity" Identity)
instance Eq a => Eq1 (Const a) where liftEq _ (Const x) (Const y) = x == y
instance Ord a => Ord1 (Const a) where liftCompare _ (Const x) (Const y) = compare x y
instance Show a => Show1 (Const a) where liftShowsPrec _ _ d (Const x) = showsUnaryWith showsPrec "Const" d x
'''

CLASSES2 = r'''
class (forall a. Eq a => Eq1 (f a)) => Eq2 f where
  liftEq2 :: (a -> b -> Bool) -> (c -> d -> Bool) -> f a c -> f b d -> Bool
class (Eq2 f, forall a. Ord a => Ord1 (f a)) => Ord2 f where
  liftCompare2 :: (a -> b -> Ordering) -> (c -> d -> Ordering) -> f a c -> f b d -> Ordering
class (forall a. Show a => Show1 (f a)) => Show2 f where
  liftShowsPrec2 :: (Int -> a -> ShowS) -> ([a] -> ShowS) -> (Int -> b -> ShowS) -> ([b] -> ShowS) -> Int -> f a b -> ShowS
  liftShowList2 :: (Int -> a -> ShowS) -> ([a] -> ShowS) -> (Int -> b -> ShowS) -> ([b] -> ShowS) -> [f a b] -> ShowS
  liftShowList2 sp1 sl1 sp2 sl2 = showListWith (liftShowsPrec2 sp1 sl1 sp2 sl2 0)
class (forall a. Read a => Read1 (f a)) => Read2 f where
  liftReadsPrec2 :: (Int -> ReadS a) -> ReadS [a] -> (Int -> ReadS b) -> ReadS [b] -> Int -> ReadS (f a b)
  liftReadList2 :: (Int -> ReadS a) -> ReadS [a] -> (Int -> ReadS b) -> ReadS [b] -> ReadS [f a b]
  liftReadList2 rp1 rl1 rp2 rl2 = readListWith (liftReadsPrec2 rp1 rl1 rp2 rl2 0)
eq2 :: (Eq2 f, Eq a, Eq b) => f a b -> f a b -> Bool
eq2 = liftEq2 (==) (==)
compare2 :: (Ord2 f, Ord a, Ord b) => f a b -> f a b -> Ordering
compare2 = liftCompare2 compare compare
showsPrec2 :: (Show2 f, Show a, Show b) => Int -> f a b -> ShowS
showsPrec2 = liftShowsPrec2 showsPrec showList showsPrec showList
instance Eq2 Either where { liftEq2 e _ (Left x) (Left y) = e x y; liftEq2 _ e (Right x) (Right y) = e x y; liftEq2 _ _ _ _ = False }
instance Ord2 Either where
  liftCompare2 c _ (Left x) (Left y) = c x y
  liftCompare2 _ _ (Left _) _ = LT
  liftCompare2 _ _ _ (Left _) = GT
  liftCompare2 _ c (Right x) (Right y) = c x y
instance Show2 Either where
  liftShowsPrec2 sp _ _ _ d (Left x) = showsUnaryWith sp "Left" d x
  liftShowsPrec2 _ _ sp _ d (Right x) = showsUnaryWith sp "Right" d x
instance Read2 Either where
  liftReadsPrec2 rp1 _ rp2 _ = readsData (\r s -> readsUnaryWith rp1 "Left" Left r s ++ readsUnaryWith rp2 "Right" Right r s)
instance Eq2 (,) where liftEq2 e1 e2 (a, x) (b, y) = e1 a b && e2 x y
instance Ord2 (,) where liftCompare2 c1 c2 (a, x) (b, y) = c1 a b <> c2 x y
instance Show2 (,) where liftShowsPrec2 sp1 _ sp2 _ _ (a, x) = showChar '(' . sp1 0 a . showChar ',' . sp2 0 x . showChar ')'
instance Read2 (,) where
  liftReadsPrec2 rp1 _ rp2 _ _ = readParen False (\r -> [((x, y), w) | ("(", s) <- lex r, (x, t) <- rp1 0 s, (",", u) <- lex t, (y, v) <- rp2 0 u, (")", w) <- lex v])
instance Eq2 Const where liftEq2 e _ (Const x) (Const y) = e x y
instance Ord2 Const where liftCompare2 c _ (Const x) (Const y) = c x y
instance Show2 Const where liftShowsPrec2 sp _ _ _ d (Const x) = showsUnaryWith sp "Const" d x
instance Read2 Const where liftReadsPrec2 rp _ _ _ = readsData (readsUnaryWith rp "Const" Const)
'''

FOLDABLE1 = r'''
module Data.Foldable1 where
import Prelude hiding (head, last, maximum, minimum, foldr1, foldl1)
import Data.Functor.Compose
import Data.Functor.Identity
import Data.List.NonEmpty (NonEmpty(..))
import qualified Data.List.NonEmpty as N
class Foldable t => Foldable1 t where
  fold1 :: Semigroup m => t m -> m
  fold1 = foldMap1 id
  foldMap1 :: Semigroup m => (a -> m) -> t a -> m
  foldMap1 f = foldrMap1 f (\a m -> f a <> m)
  foldMap1' :: Semigroup m => (a -> m) -> t a -> m
  foldMap1' f = foldlMap1' f (\m a -> m <> f a)
  foldrMap1' :: (a -> b) -> (a -> b -> b) -> t a -> b
  foldrMap1' f g t = case N.reverse (toNonEmpty t) of x :| xs -> let y = f x in y `seq` foldl' (flip g) y xs
  toNonEmpty :: t a -> NonEmpty a
  toNonEmpty = foldMap1 N.singleton
  maximum, minimum :: Ord a => t a -> a
  maximum = foldr1 max
  minimum = foldr1 min
  head, last :: t a -> a
  head = N.head . toNonEmpty
  last = N.last . toNonEmpty
  foldrMap1 :: (a -> b) -> (a -> b -> b) -> t a -> b
  foldrMap1 f g = go . toNonEmpty where { go (x :| []) = f x; go (x :| (y:ys)) = g x (go (y :| ys)) }
  foldlMap1, foldlMap1' :: (a -> b) -> (b -> a -> b) -> t a -> b
  foldlMap1 f g t = case toNonEmpty t of x :| xs -> foldl g (f x) xs
  foldlMap1' f g t = case toNonEmpty t of x :| xs -> let y = f x in y `seq` foldl' g y xs
foldr1, foldl1, foldl1' :: Foldable1 t => (a -> a -> a) -> t a -> a
foldr1 = foldrMap1 id
foldl1 = foldlMap1 id
foldl1' = foldlMap1' id
intercalate1 :: (Foldable1 t, Semigroup m) => m -> t m -> m
intercalate1 sep = foldr1 (\a b -> a <> sep <> b)
instance Foldable1 NonEmpty where
  foldMap1 f (x :| xs) = go (f x) xs where { go y [] = y; go y (z:zs) = y <> go (f z) zs }
  toNonEmpty = id
instance Foldable1 Identity where foldMap1 f (Identity x) = f x
instance Foldable1 ((,) a) where foldMap1 f (_, x) = f x
instance (Foldable1 f, Foldable1 g) => Foldable1 (Compose f g) where foldMap1 f = foldMap1 (foldMap1 f) . getCompose
'''

BIFOLDABLE = r'''
module Pcc.Bifoldable where
import Prelude
import Data.Bifunctor
import Data.Functor.Const
import Data.Monoid
class Bifoldable p where
  bifold :: Monoid m => p m m -> m
  bifold = bifoldMap id id
  bifoldMap :: Monoid m => (a -> m) -> (b -> m) -> p a b -> m
  bifoldMap f g = bifoldr (mappend . f) (mappend . g) mempty
  bifoldr :: (a -> c -> c) -> (b -> c -> c) -> c -> p a b -> c
  bifoldr f g z t = appEndo (bifoldMap (Endo . f) (Endo . g) t) z
  bifoldl :: (c -> a -> c) -> (c -> b -> c) -> c -> p a b -> c
  bifoldl f g z t = appEndo (getDual (bifoldMap (Dual . Endo . flip f) (Dual . Endo . flip g) t)) z
instance Bifoldable (,) where bifoldMap f g (a, b) = f a <> g b
instance Bifoldable Either where { bifoldMap f _ (Left a) = f a; bifoldMap _ g (Right b) = g b }
instance Bifoldable Const where bifoldMap f _ (Const a) = f a
class (Bifunctor t, Bifoldable t) => Bitraversable t where
  bitraverse :: Applicative f => (a -> f c) -> (b -> f d) -> t a b -> f (t c d)
instance Bitraversable (,) where bitraverse f g (a, b) = (,) <$> f a <*> g b
instance Bitraversable Either where { bitraverse f _ (Left a) = Left <$> f a; bitraverse _ g (Right b) = Right <$> g b }
instance Bitraversable Const where bitraverse f _ (Const a) = Const <$> f a
bitraverse_ :: (Bifoldable t, Applicative f) => (a -> f c) -> (b -> f d) -> t a b -> f ()
bitraverse_ f g = bifoldr ((*>) . f) ((*>) . g) (pure ())
bisequenceA :: (Bitraversable t, Applicative f) => t (f a) (f b) -> f (t a b)
bisequenceA = bitraverse id id
bimapDefault :: Bitraversable t => (a -> b) -> (c -> d) -> t a c -> t b d
bimapDefault f g t = case bitraverse (\a -> Just (f a)) (\b -> Just (g b)) t of Just r -> r
bifoldMapDefault :: (Bitraversable t, Monoid m) => (a -> m) -> (b -> m) -> t a b -> m
bifoldMapDefault f g t = fst (bitraverse (\a -> (f a, ())) (\b -> (g b, ())) t)
biList :: Bifoldable t => t a a -> [a]
biList = bifoldr (:) (:) []
biany, biall :: Bifoldable t => (a -> Bool) -> (b -> Bool) -> t a b -> Bool
biany p q = getAny . bifoldMap (Any . p) (Any . q)
biall p q = getAll . bifoldMap (All . p) (All . q)
'''

CONTRAVARIANT = r'''
module Data.Functor.Contravariant where
import Prelude
infixl 4 >$, >$<, $<
class Contravariant f where
  contramap :: (a' -> a) -> f a -> f a'
  (>$) :: b -> f b -> f a
  (>$) = contramap . const
(>$<) :: Contravariant f => (a -> b) -> f b -> f a
(>$<) = contramap
($<) :: Contravariant f => f b -> b -> f a
($<) = flip (>$)
newtype Predicate a = Predicate { getPredicate :: a -> Bool }
instance Contravariant Predicate where contramap f (Predicate p) = Predicate (p . f)
newtype Comparison a = Comparison { getComparison :: a -> a -> Ordering }
instance Contravariant Comparison where contramap f (Comparison c) = Comparison (\a b -> c (f a) (f b))
newtype Equivalence a = Equivalence { getEquivalence :: a -> a -> Bool }
instance Contravariant Equivalence where contramap f (Equivalence e) = Equivalence (\a b -> e (f a) (f b))
newtype Op a b = Op { getOp :: b -> a }
instance Contravariant (Op a) where contramap f (Op g) = Op (g . f)
'''

COMPOSE = r'''
module Data.Functor.Compose where
import Prelude
import Control.Applicative
infixr 9 `Compose`
newtype Compose f g a = Compose { getCompose :: f (g a) }
deriving instance Eq (f (g a)) => Eq (Compose f g a)
deriving instance Ord (f (g a)) => Ord (Compose f g a)
instance Show (f (g a)) => Show (Compose f g a) where
  showsPrec d (Compose x) = showParen (d > 10) (showString "Compose " . showsPrec 11 x)
instance (Functor f, Functor g) => Functor (Compose f g) where fmap f (Compose x) = Compose (fmap (fmap f) x)
instance (Foldable f, Foldable g) => Foldable (Compose f g) where foldr f z (Compose t) = foldr (\ga acc -> foldr f acc ga) z t
instance (Traversable f, Traversable g) => Traversable (Compose f g) where traverse f (Compose t) = Compose <$> traverse (traverse f) t
instance (Applicative f, Applicative g) => Applicative (Compose f g) where
  pure x = Compose (pure (pure x))
  Compose f <*> Compose x = Compose (liftA2 (<*>) f x)
instance (Alternative f, Applicative g) => Alternative (Compose f g) where
  empty = Compose empty
  Compose a <|> Compose b = Compose (a <|> b)
'''

VOID = r'''
module Data.Void where
import Prelude
data Void
instance Eq Void where _ == _ = True
instance Ord Void where compare _ _ = EQ
instance Show Void where showsPrec _ = absurd
absurd :: Void -> a
absurd v = v `seq` error "Data.Void.absurd"
vacuous :: Functor f => f Void -> f a
vacuous = fmap absurd
'''

DEEPSEQ = r'''
module Control.DeepSeq (NFData(..), NFData1(..), NFData2(..), deepseq, force, ($!!), (<$!!>), rwhnf, rnf1, rnf2) where
import Prelude
import Data.Array (Array, Ix, bounds, elems)
import Data.Functor.Identity
import Data.Int
import Data.List.NonEmpty (NonEmpty(..))
import Data.Void
import Data.Word
infixr 0 $!!, `deepseq`
class NFData a where
  rnf :: a -> ()
  rnf a = a `seq` ()
deepseq :: NFData a => a -> b -> b
deepseq a b = rnf a `seq` b
force :: NFData a => a -> a
force x = x `deepseq` x
($!!) :: NFData a => (a -> b) -> a -> b
f $!! x = x `deepseq` f x
rwhnf :: a -> ()
rwhnf a = a `seq` ()
class NFData1 f where liftRnf :: (a -> ()) -> f a -> ()
class NFData2 p where liftRnf2 :: (a -> ()) -> (b -> ()) -> p a b -> ()
rnf1 :: (NFData1 f, NFData a) => f a -> ()
rnf1 = liftRnf rnf
rnf2 :: (NFData2 p, NFData a, NFData b) => p a b -> ()
rnf2 = liftRnf2 rnf rnf
instance NFData1 [] where { liftRnf _ [] = (); liftRnf r (x:xs) = r x `seq` liftRnf r xs }
instance NFData1 Maybe where { liftRnf _ Nothing = (); liftRnf r (Just x) = r x }
instance NFData1 NonEmpty where liftRnf r (x :| xs) = r x `seq` liftRnf r xs
instance NFData1 Identity where liftRnf r (Identity a) = r a
instance NFData a => NFData1 (Either a) where liftRnf = liftRnf2 rnf
instance NFData a => NFData1 ((,) a) where liftRnf = liftRnf2 rnf
instance NFData2 Either where { liftRnf2 l _ (Left x) = l x; liftRnf2 _ r (Right x) = r x }
instance NFData2 (,) where liftRnf2 r s (a, b) = r a `seq` s b
instance NFData a => NFData (NonEmpty a) where rnf = rnf1
instance NFData a => NFData (Identity a) where rnf = rnf1
instance (Ix i, NFData i, NFData e) => NFData (Array i e) where rnf a = rnf (bounds a) `seq` rnf (elems a)
instance NFData Word
instance NFData Word8
instance NFData Word16
instance NFData Word32
instance NFData Word64
instance NFData Int8
instance NFData Int16
instance NFData Int32
instance NFData Int64
instance NFData Void where rnf = absurd
(<$!!>) :: (Monad m, NFData b) => (a -> b) -> m a -> m b
f <$!!> m = m >>= \x -> return $!! f x
infixl 4 <$!!>
instance NFData Int
instance NFData Integer
instance NFData Double
instance NFData Float
instance NFData Char
instance NFData Bool
instance NFData Ordering
instance NFData ()
instance NFData (a -> b)
instance NFData a => NFData [a] where { rnf [] = (); rnf (x:xs) = rnf x `seq` rnf xs }
instance NFData a => NFData (Maybe a) where { rnf Nothing = (); rnf (Just x) = rnf x }
instance (NFData a, NFData b) => NFData (Either a b) where { rnf (Left x) = rnf x; rnf (Right x) = rnf x }
instance (NFData a, NFData b) => NFData (a, b) where rnf (a, b) = rnf a `seq` rnf b
instance (NFData a, NFData b, NFData c) => NFData (a, b, c) where rnf (a, b, c) = rnf a `seq` rnf b `seq` rnf c
instance (NFData a, NFData b, NFData c, NFData d) => NFData (a, b, c, d) where rnf (a, b, c, d) = rnf a `seq` rnf b `seq` rnf c `seq` rnf d
'''

MONOIDS = r'''
{-# LANGUAGE FlexibleContexts, StandaloneDeriving #-}
module Pcc.Monoids where
import Control.Applicative
newtype Alt f a = Alt { getAlt :: f a } deriving (Functor, Applicative, Monad, Alternative)
deriving instance Eq (f a) => Eq (Alt f a)
deriving instance Ord (f a) => Ord (Alt f a)
deriving instance Show (f a) => Show (Alt f a)
instance Alternative f => Semigroup (Alt f a) where Alt a <> Alt b = Alt (a <|> b)
instance Alternative f => Monoid (Alt f a) where mempty = Alt empty
instance Foldable f => Foldable (Alt f) where foldr f z (Alt a) = foldr f z a
instance Traversable f => Traversable (Alt f) where traverse f (Alt a) = Alt <$> traverse f a
newtype Ap f a = Ap { getAp :: f a } deriving (Functor, Applicative, Monad, Alternative)
deriving instance Eq (f a) => Eq (Ap f a)
deriving instance Ord (f a) => Ord (Ap f a)
deriving instance Show (f a) => Show (Ap f a)
instance (Applicative f, Semigroup a) => Semigroup (Ap f a) where Ap a <> Ap b = Ap (liftA2 (<>) a b)
instance (Applicative f, Monoid a) => Monoid (Ap f a) where mempty = Ap (pure mempty)
instance Foldable f => Foldable (Ap f) where foldr f z (Ap a) = foldr f z a
instance Traversable f => Traversable (Ap f) where traverse f (Ap a) = Ap <$> traverse f a
'''

SEMIGROUP = r'''
module Data.Semigroup (Semigroup(..), Min(..), Max(..), Sum(..), Product(..), All(..), Any(..), Dual(..), Endo(..),
  First(..), Last(..), WrappedMonoid(..), Arg(..), ArgMin, ArgMax, stimesMonoid, stimesIdempotent, stimesIdempotentMonoid,
  mtimesDefault, cycle1, diff) where
import Pcc.Base hiding (First(..), Last(..))
newtype First a = First { getFirst :: a } deriving (Eq, Ord, Show, Bounded)
newtype Last a = Last { getLast :: a } deriving (Eq, Ord, Show, Bounded)
instance Semigroup (First a) where { a <> _ = a; stimes = stimesIdempotent }
instance Semigroup (Last a) where { _ <> b = b; stimes = stimesIdempotent }
instance Functor First where fmap f (First x) = First (f x)
instance Functor Last where fmap f (Last x) = Last (f x)
newtype WrappedMonoid m = WrapMonoid { unwrapMonoid :: m } deriving (Eq, Ord, Show, Bounded)
instance Monoid m => Semigroup (WrappedMonoid m) where WrapMonoid a <> WrapMonoid b = WrapMonoid (a `mappend` b)
instance Monoid m => Monoid (WrappedMonoid m) where mempty = WrapMonoid mempty
data Arg a b = Arg a b deriving (Show, Read)
type ArgMin a b = Min (Arg a b)
type ArgMax a b = Max (Arg a b)
instance Functor (Arg a) where fmap f (Arg x a) = Arg x (f a)
instance Foldable (Arg a) where foldMap f (Arg _ a) = f a
instance Traversable (Arg a) where traverse f (Arg x a) = Arg x <$> f a
instance Bifunctor Arg where bimap f g (Arg a b) = Arg (f a) (g b)
instance Eq a => Eq (Arg a b) where Arg a _ == Arg b _ = a == b
instance Ord a => Ord (Arg a b) where
  Arg a _ `compare` Arg b _ = compare a b
  min x@(Arg a _) y@(Arg b _) = if a <= b then x else y
  max x@(Arg a _) y@(Arg b _) = if a >= b then x else y
stimesIdempotent :: Integral b => b -> a -> a
stimesIdempotent n x = if n <= 0 then errorWithoutStackTrace "stimesIdempotent: positive multiplier expected" else x
stimesIdempotentMonoid :: (Integral b, Monoid a) => b -> a -> a
stimesIdempotentMonoid n x = case compare n 0 of
  LT -> errorWithoutStackTrace "stimesIdempotentMonoid: negative multiplier"
  EQ -> mempty
  GT -> x
stimesMonoid :: (Integral b, Monoid a) => b -> a -> a
stimesMonoid n x = case compare n 0 of
  LT -> errorWithoutStackTrace "stimesMonoid: expected a non-negative multiplier"
  EQ -> mempty
  GT -> stimes n x
mtimesDefault :: (Integral b, Monoid a) => b -> a -> a
mtimesDefault n x = if n == 0 then mempty else stimes n x
cycle1 :: Semigroup m => m -> m
cycle1 xs = xs' where xs' = xs <> xs'
diff :: Semigroup m => m -> Endo m
diff = Endo . (<>)
'''
