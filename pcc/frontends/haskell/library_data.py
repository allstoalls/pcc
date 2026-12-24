"""Part of the base library: semigroups, functors, monads, containers and lists."""
TEXT = r'''
-- Structures ----------------------------------------------------------------

infixr 5 :|
data NonEmpty a = a :| [a] deriving (Eq, Ord)
class Semigroup a where
  (<>) :: a -> a -> a
  sconcat :: NonEmpty a -> a
  sconcat (x :| xs) = foldr1 (<>) (x : xs)
  stimes :: Integral b => b -> a -> a
  stimes n x
    | n <= 0 = errorWithoutStackTrace "stimes: positive multiplier expected"
    | n == 1 = x
    | even n = let y = stimes (n `quot` 2) x in y <> y
    | otherwise = x <> stimes (n - 1) x
class Semigroup a => Monoid a where
  mempty :: a
  mappend :: a -> a -> a
  mconcat :: [a] -> a
  mappend = (<>)
  mconcat = foldr (<>) mempty
class Functor f where
  fmap :: (a -> b) -> f a -> f b
  (<$) :: a -> f b -> f a
  (<$) x = fmap (const x)
class Functor f => Applicative f where
  pure :: a -> f a
  (<*>) :: f (a -> b) -> f a -> f b
  liftA2 :: (a -> b -> c) -> f a -> f b -> f c
  (*>) :: f a -> f b -> f b
  (<*) :: f a -> f b -> f a
  (<*>) = liftA2 id
  liftA2 f x y = fmap f x <*> y
  a *> b = (id <$ a) <*> b
  a <* b = liftA2 const a b
class Applicative m => Monad m where
  (>>=) :: m a -> (a -> m b) -> m b
  (>>) :: m a -> m b -> m b
  return :: a -> m a
  m >> k = m >>= \_ -> k
  return = pure
class Monad m => MonadFail m where fail :: String -> m a
class Applicative f => Alternative f where
  empty :: f a
  (<|>) :: f a -> f a -> f a
  some, many :: f a -> f [a]
  some v = liftA2 (:) v (many v)
  many v = some v <|> pure []
class (Alternative m, Monad m) => MonadPlus m where
  mzero :: m a
  mplus :: m a -> m a -> m a
  mzero = empty
  mplus = (<|>)
class Foldable t where
  foldMap :: Monoid m => (a -> m) -> t a -> m
  foldr :: (a -> b -> b) -> b -> t a -> b
  foldl, foldl' :: (b -> a -> b) -> b -> t a -> b
  foldr1, foldl1 :: (a -> a -> a) -> t a -> a
  toList :: t a -> [a]
  null :: t a -> Bool
  length :: t a -> Int
  elem :: Eq a => a -> t a -> Bool
  sum, product :: Num a => t a -> a
  maximum, minimum :: Ord a => t a -> a
  foldMap f = foldr (\x r -> f x <> r) mempty
  fold :: Monoid m => t m -> m
  fold = foldMap id
  foldMap' :: Monoid m => (a -> m) -> t a -> m
  foldMap' f = foldl' (\r x -> r <> f x) mempty
  foldr' :: (a -> b -> b) -> b -> t a -> b
  foldr' f z t = foldl (\k x r -> k $! f x r) id t z
  foldr f z t = appEndo (foldMap (\x -> Endo (f x)) t) z
  foldl f z t = foldl f z (toList t)
  foldl' f z t = foldl' f z (toList t)
  foldr1 f t = foldr1 f (toList t)
  foldl1 f t = foldl1 f (toList t)
  toList = foldr (:) []
  null = foldr (\_ _ -> False) True
  length t = length (toList t)
  elem x t = elem x (toList t)
  sum t = sum (toList t)
  product t = product (toList t)
  maximum t = maximum (toList t)
  minimum t = minimum (toList t)
class (Functor t, Foldable t) => Traversable t where
  traverse :: Applicative f => (a -> f b) -> t a -> f (t b)
  sequenceA :: Applicative f => t (f a) -> f (t a)
  mapM :: Monad m => (a -> m b) -> t a -> m (t b)
  sequence :: Monad m => t (m a) -> m (t a)
  traverse f t = sequenceA (fmap f t)
  sequenceA = traverse id
  mapM = traverse
  sequence = sequenceA

fmapDefault :: Traversable t => (a -> b) -> t a -> t b
fmapDefault f t = runIdentity (traverse (\x -> Identity (f x)) t)
foldMapDefault :: (Traversable t, Monoid m) => (a -> m) -> t a -> m
foldMapDefault f t = getConst (traverse (\x -> Const (f x)) t)
class IsString a where fromString :: String -> a
instance IsString [Char] where fromString s = s
class HasCallStack
instance HasCallStack
newtype ZipList a = ZipList { getZipList :: [a] } deriving (Eq, Ord, Show)
instance Functor ZipList where fmap f (ZipList xs) = ZipList (map f xs)
instance Applicative ZipList where
  pure x = ZipList (repeat x)
  ZipList fs <*> ZipList xs = ZipList (zipWith id fs xs)
deriving instance Eq (Proxy t)
deriving instance Ord (Proxy t)
deriving instance Show (Proxy t)
newtype Endo a = Endo { appEndo :: a -> a }
instance Semigroup (Endo a) where Endo f <> Endo g = Endo (f . g)
instance Monoid (Endo a) where mempty = Endo id
newtype Sum a = Sum { getSum :: a } deriving (Eq, Ord, Show)
newtype Product a = Product { getProduct :: a } deriving (Eq, Ord, Show)
newtype Min a = Min { getMin :: a } deriving (Eq, Ord, Show)
newtype Max a = Max { getMax :: a } deriving (Eq, Ord, Show)
newtype First a = First { getFirst :: Maybe a } deriving (Eq, Ord, Show)
newtype Last a = Last { getLast :: Maybe a } deriving (Eq, Ord, Show)
newtype All = All { getAll :: Bool } deriving (Eq, Ord, Show)
newtype Any = Any { getAny :: Bool } deriving (Eq, Ord, Show)
newtype Dual a = Dual { getDual :: a } deriving (Eq, Ord, Show)
instance Num a => Semigroup (Sum a) where Sum a <> Sum b = Sum (a + b)
instance Num a => Monoid (Sum a) where mempty = Sum 0
instance Num a => Semigroup (Product a) where Product a <> Product b = Product (a * b)
instance Num a => Monoid (Product a) where mempty = Product 1
instance Ord a => Semigroup (Min a) where Min a <> Min b = Min (min a b)
instance Ord a => Semigroup (Max a) where Max a <> Max b = Max (max a b)
instance (Ord a, Bounded a) => Monoid (Min a) where mempty = Min maxBound
instance (Ord a, Bounded a) => Monoid (Max a) where mempty = Max minBound
instance Semigroup (First a) where { First Nothing <> b = b; a <> _ = a }
instance Monoid (First a) where mempty = First Nothing
instance Semigroup (Last a) where { a <> Last Nothing = a; _ <> b = b }
instance Monoid (Last a) where mempty = Last Nothing
instance Semigroup All where All a <> All b = All (a && b)
instance Monoid All where mempty = All True
instance Semigroup Any where Any a <> Any b = Any (a || b)
instance Monoid Any where mempty = Any False
instance Semigroup a => Semigroup (Dual a) where Dual a <> Dual b = Dual (b <> a)
instance Monoid a => Monoid (Dual a) where mempty = Dual mempty
instance Semigroup [a] where (<>) = (++)
instance Monoid [a] where { mempty = []; mconcat = concat }
instance Semigroup Ordering where (<>) = thenCompare
instance Monoid Ordering where mempty = EQ
instance Semigroup () where _ <> _ = ()
instance Monoid () where mempty = ()
instance Semigroup b => Semigroup (a -> b) where (f <> g) x = f x <> g x
instance Monoid b => Monoid (a -> b) where mempty _ = mempty
instance (Semigroup a, Semigroup b) => Semigroup (a, b) where (a, b) <> (c, d) = (a <> c, b <> d)
instance (Monoid a, Monoid b) => Monoid (a, b) where mempty = (mempty, mempty)
instance Semigroup a => Semigroup (Maybe a) where { Nothing <> b = b; a <> Nothing = a; Just a <> Just b = Just (a <> b) }
instance Semigroup a => Monoid (Maybe a) where mempty = Nothing

instance Functor [] where fmap = map
instance Applicative [] where
  pure x = [x]
  fs <*> xs = [f x | f <- fs, x <- xs]
  liftA2 f xs ys = [f x y | x <- xs, y <- ys]
  xs *> ys = [y | _ <- xs, y <- ys]
instance Monad [] where xs >>= f = concatMap f xs
instance MonadFail [] where fail _ = []
instance Alternative [] where { empty = []; (<|>) = (++) }
instance MonadPlus []
instance Functor Maybe where { fmap _ Nothing = Nothing; fmap f (Just x) = Just (f x) }
instance Applicative Maybe where { pure = Just; Just f <*> m = fmap f m; Nothing <*> _ = Nothing }
instance Monad Maybe where { Nothing >>= _ = Nothing; Just x >>= f = f x }
instance MonadFail Maybe where fail _ = Nothing
instance Alternative Maybe where { empty = Nothing; Nothing <|> r = r; l <|> _ = l }
instance MonadPlus Maybe
instance Functor (Either e) where { fmap _ (Left e) = Left e; fmap f (Right x) = Right (f x) }
instance Applicative (Either e) where { pure = Right; Left e <*> _ = Left e; Right f <*> r = fmap f r }
instance Monad (Either e) where { Left e >>= _ = Left e; Right x >>= f = f x }
instance Functor ((,) a) where fmap f (a, b) = (a, f b)
instance Monoid a => Applicative ((,) a) where { pure x = (mempty, x); (a, f) <*> (b, x) = (a <> b, f x) }
instance Monoid a => Monad ((,) a) where (a, x) >>= f = case f x of (b, y) -> (a <> b, y)
instance Functor ((->) r) where fmap = (.)
instance Applicative ((->) r) where { pure = const; (f <*> g) x = f x (g x) }
instance Monad ((->) r) where (f >>= k) r = k (f r) r
newtype Identity a = Identity { runIdentity :: a } deriving (Eq, Ord, Show)
instance Functor Identity where fmap f (Identity a) = Identity (f a)
instance Applicative Identity where { pure = Identity; Identity f <*> Identity a = Identity (f a) }
instance Monad Identity where Identity a >>= f = f a
newtype Const a b = Const { getConst :: a } deriving (Eq, Ord, Show)
instance Bifunctor Const where bimap f _ (Const a) = Const (f a)
instance Functor (Const m) where fmap _ (Const v) = Const v
instance Monoid m => Applicative (Const m) where { pure _ = Const mempty; Const f <*> Const v = Const (f <> v) }

instance Foldable [] where
  foldr f z = go where { go [] = z; go (x:xs) = f x (go xs) }
  foldl f z [] = z
  foldl f z (x:xs) = foldl f (f z x) xs
  foldl' f !z [] = z
  foldl' f !z (x:xs) = foldl' f (f z x) xs
  foldr1 f [x] = x
  foldr1 f (x:xs) = f x (foldr1 f xs)
  foldr1 _ [] = emptyList "foldr1"
  foldl1 f (x:xs) = foldl f x xs
  foldl1 _ [] = emptyList "foldl1"
  toList xs = xs
  null [] = True
  null _ = False
  length xs = go 0 xs where { go !n [] = n; go !n (_:ys) = go (plusInt n 1) ys }
  elem _ [] = False
  elem x (y:ys) = x == y || elem x ys
  sum xs = foldl' (+) 0 xs
  product xs = foldl' (*) 1 xs
  maximum [] = emptyList "maximum"
  maximum (x:xs) = foldl' max x xs
  minimum [] = emptyList "minimum"
  minimum (x:xs) = foldl' min x xs
instance Foldable Maybe where { foldr _ z Nothing = z; foldr f z (Just x) = f x z }
instance Foldable (Either e) where { foldr _ z (Left _) = z; foldr f z (Right x) = f x z }
instance Foldable ((,) a) where foldr f z (_, x) = f x z
instance Foldable Identity where foldr f z (Identity x) = f x z
instance Traversable [] where traverse f = foldr (\x r -> liftA2 (:) (f x) r) (pure [])
instance Traversable Maybe where { traverse _ Nothing = pure Nothing; traverse f (Just x) = fmap Just (f x) }
instance Traversable (Either e) where { traverse _ (Left e) = pure (Left e); traverse f (Right x) = fmap Right (f x) }
instance Traversable ((,) a) where traverse f (a, x) = fmap ((,) a) (f x)

flipFoldr :: Foldable t => (a -> b -> b) -> t a -> b -> b
flipFoldr f t z = foldr f z t
ap :: Monad m => m (a -> b) -> m a -> m b
ap mf mx = mf >>= \f -> mx >>= \x -> return (f x)
apply# :: Applicative f => f (a -> b) -> f a -> f b
apply# = (<*>)
(<$>) :: Functor f => (a -> b) -> f a -> f b
(<$>) = fmap
(<**>) :: Applicative f => f a -> f (a -> b) -> f b
(<**>) = liftA2 (\a f -> f a)
(<&>) :: Functor f => f a -> (a -> b) -> f b
x <&> f = fmap f x
($>) :: Functor f => f a -> b -> f b
x $> b = fmap (const b) x
void :: Functor f => f a -> f ()
void = fmap (const ())
(=<<) :: Monad m => (a -> m b) -> m a -> m b
f =<< m = m >>= f
(>=>) :: Monad m => (a -> m b) -> (b -> m c) -> a -> m c
(f >=> g) x = f x >>= g
(<=<) :: Monad m => (b -> m c) -> (a -> m b) -> a -> m c
(g <=< f) x = f x >>= g
join :: Monad m => m (m a) -> m a
join m = m >>= id
when, unless :: Applicative f => Bool -> f () -> f ()
when c a = if c then a else pure ()
unless c a = if c then pure () else a
liftM :: Monad m => (a -> b) -> m a -> m b
liftM f m = m >>= \x -> return (f x)
liftM2 :: Monad m => (a -> b -> c) -> m a -> m b -> m c
liftM2 f a b = a >>= \x -> b >>= \y -> return (f x y)
liftA :: Applicative f => (a -> b) -> f a -> f b
liftA f a = pure f <*> a
liftA3 :: Applicative f => (a -> b -> c -> d) -> f a -> f b -> f c -> f d
liftA3 f a b c = liftA2 f a b <*> c
mapM_, traverse_ :: (Foldable t, Applicative f) => (a -> f b) -> t a -> f ()
mapM_ f = foldr (\x r -> f x *> r) (pure ())
traverse_ = mapM_
forM_, for_ :: (Foldable t, Applicative f) => t a -> (a -> f b) -> f ()
forM_ t f = mapM_ f t
for_ t f = mapM_ f t
forM, for :: (Traversable t, Applicative f) => t a -> (a -> f b) -> f (t b)
forM t f = traverse f t
for t f = traverse f t
sequence_, sequenceA_ :: (Foldable t, Applicative f) => t (f a) -> f ()
sequence_ = foldr (*>) (pure ())
sequenceA_ = sequence_
foldM :: (Foldable t, Monad m) => (b -> a -> m b) -> b -> t a -> m b
foldM f z t = go z (toList t) where { go a [] = return a; go a (x:xs) = f a x >>= \b -> go b xs }
foldM_ :: (Foldable t, Monad m) => (b -> a -> m b) -> b -> t a -> m ()
foldM_ f z t = foldM f z t >> return ()
replicateM :: Applicative m => Int -> m a -> m [a]
replicateM n a = if n <= 0 then pure [] else liftA2 (:) a (replicateM (n - 1) a)
replicateM_ :: Applicative m => Int -> m a -> m ()
replicateM_ n a = if n <= 0 then pure () else a *> replicateM_ (n - 1) a
zipWithM :: Applicative m => (a -> b -> m c) -> [a] -> [b] -> m [c]
zipWithM f xs ys = sequenceA (zipWith f xs ys)
zipWithM_ :: Applicative m => (a -> b -> m c) -> [a] -> [b] -> m ()
zipWithM_ f xs ys = sequence_ (zipWith f xs ys)
filterM :: Applicative m => (a -> m Bool) -> [a] -> m [a]
filterM p = foldr (\x -> liftA2 (\keep -> if keep then (x:) else id) (p x)) (pure [])
forever :: Monad m => m a -> m b
forever a = a >> forever a
guard :: Alternative f => Bool -> f ()
guard b = if b then pure () else empty
msum, asum :: (Foldable t, Alternative f) => t (f a) -> f a
msum = foldr (<|>) empty
asum = msum
mfilter :: MonadPlus m => (a -> Bool) -> m a -> m a
mfilter p m = m >>= \x -> if p x then return x else mzero
optional :: Alternative f => f a -> f (Maybe a)
optional v = fmap Just v <|> pure Nothing
and, or :: Foldable t => t Bool -> Bool
and = foldr (&&) True
or = foldr (||) False
any, all :: Foldable t => (a -> Bool) -> t a -> Bool
any p = foldr (\x r -> p x || r) False
all p = foldr (\x r -> p x && r) True
concat :: Foldable t => t [a] -> [a]
concat = foldr (++) []
concatMap :: Foldable t => (a -> [b]) -> t a -> [b]
concatMap f = foldr (\x r -> f x ++ r) []
notElem :: (Foldable t, Eq a) => a -> t a -> Bool
notElem x t = not (elem x t)
maximumBy, minimumBy :: Foldable t => (a -> a -> Ordering) -> t a -> a
maximumBy c = foldl1 (\x y -> case c x y of { GT -> x; _ -> y })
minimumBy c = foldl1 (\x y -> case c x y of { GT -> y; _ -> x })
find :: Foldable t => (a -> Bool) -> t a -> Maybe a
find p = foldr (\x r -> if p x then Just x else r) Nothing
class Bifunctor p where
  bimap :: (a -> b) -> (c -> d) -> p a c -> p b d
  first :: (a -> b) -> p a c -> p b c
  second :: (b -> c) -> p a b -> p a c
  first f = bimap f id
  second = bimap id
instance Bifunctor (,) where bimap f g (a, b) = (f a, g b)
instance Bifunctor Either where { bimap f _ (Left a) = Left (f a); bimap _ g (Right b) = Right (g b) }
(&&&) :: (a -> b) -> (a -> c) -> a -> (b, c)
(f &&& g) x = (f x, g x)
(***) :: (a -> b) -> (c -> d) -> (a, c) -> (b, d)
(f *** g) (x, y) = (f x, g y)

-- Lists -----------------------------------------------------------------------

map :: (a -> b) -> [a] -> [b]
map f [] = []
map f (x:xs) = f x : map f xs
(++) :: [a] -> [a] -> [a]
[] ++ ys = ys
(x:xs) ++ ys = x : (xs ++ ys)
filter :: (a -> Bool) -> [a] -> [a]
filter p [] = []
filter p (x:xs) = if p x then x : filter p xs else filter p xs
head :: [a] -> a
head (x:_) = x
head [] = emptyList "head"
last :: [a] -> a
last [x] = x
last (_:xs) = last xs
last [] = emptyList "last"
tail, init :: [a] -> [a]
tail (_:xs) = xs
tail [] = emptyList "tail"
init [x] = []
init (x:xs) = x : init xs
init [] = emptyList "init"
uncons :: [a] -> Maybe (a, [a])
uncons [] = Nothing
uncons (x:xs) = Just (x, xs)
unsnoc :: [a] -> Maybe ([a], a)
unsnoc = foldr (\x -> Just . maybe ([], x) (\(a, b) -> (x : a, b))) Nothing
singleton :: a -> [a]
singleton x = [x]
(!!) :: [a] -> Int -> a
xs !! n | n < 0 = error "Prelude.!!: negative index"
        | otherwise = go xs n where
            go [] _ = error "Prelude.!!: index too large"
            go (y:ys) k = if eqInt k 0 then y else go ys (minusInt k 1)
(!?) :: [a] -> Int -> Maybe a
xs !? n = if n < 0 then Nothing else case drop n xs of { [] -> Nothing; (y:_) -> Just y }
reverse :: [a] -> [a]
reverse l = go l [] where { go [] a = a; go (x:xs) a = go xs (x:a) }
scanl :: (b -> a -> b) -> b -> [a] -> [b]
scanl f q ls = q : (case ls of { [] -> []; x:xs -> scanl f (f q x) xs })
scanl' :: (b -> a -> b) -> b -> [a] -> [b]
scanl' f !q ls = q : (case ls of { [] -> []; x:xs -> scanl' f (f q x) xs })
scanl1, scanr1 :: (a -> a -> a) -> [a] -> [a]
scanl1 f (x:xs) = scanl f x xs
scanl1 _ [] = []
scanr :: (a -> b -> b) -> b -> [a] -> [b]
scanr _ q0 [] = [q0]
scanr f q0 (x:xs) = case scanr f q0 xs of qs@(q:_) -> f x q : qs
scanr1 _ [] = []
scanr1 _ [x] = [x]
scanr1 f (x:xs) = case scanr1 f xs of qs@(q:_) -> f x q : qs
iterate :: (a -> a) -> a -> [a]
iterate f x = x : iterate f (f x)
repeat :: a -> [a]
repeat x = let xs = x : xs in xs
replicate :: Int -> a -> [a]
replicate n x = if leInt n 0 then [] else x : replicate (minusInt n 1) x
cycle :: [a] -> [a]
cycle [] = emptyList "cycle"
cycle xs = let ys = xs ++ ys in ys
take, drop :: Int -> [a] -> [a]
take n xs = if leInt n 0 then [] else case xs of { [] -> []; y:ys -> y : take (minusInt n 1) ys }
drop n xs = if leInt n 0 then xs else case xs of { [] -> []; _:ys -> drop (minusInt n 1) ys }
splitAt :: Int -> [a] -> ([a], [a])
splitAt n xs = (take n xs, drop n xs)
takeWhile, dropWhile, dropWhileEnd :: (a -> Bool) -> [a] -> [a]
takeWhile _ [] = []
takeWhile p (x:xs) = if p x then x : takeWhile p xs else []
dropWhile _ [] = []
dropWhile p l@(x:xs) = if p x then dropWhile p xs else l
dropWhileEnd p = foldr (\x xs -> if p x && null xs then [] else x : xs) []
span, break, partition :: (a -> Bool) -> [a] -> ([a], [a])
span _ [] = ([], [])
span p l@(x:xs) = if p x then let (ys, zs) = span p xs in (x:ys, zs) else ([], l)
break p = span (not . p)
partition p xs = foldr (\x ~(a, b) -> if p x then (x:a, b) else (a, x:b)) ([], []) xs
lookup :: Eq a => a -> [(a, b)] -> Maybe b
lookup _ [] = Nothing
lookup k ((a, b):r) = if k == a then Just b else lookup k r
zip :: [a] -> [b] -> [(a, b)]
zip (a:as) (b:bs) = (a, b) : zip as bs
zip _ _ = []
zip3 :: [a] -> [b] -> [c] -> [(a, b, c)]
zip3 (a:as) (b:bs) (c:cs) = (a, b, c) : zip3 as bs cs
zip3 _ _ _ = []
zipWith :: (a -> b -> c) -> [a] -> [b] -> [c]
zipWith f (a:as) (b:bs) = f a b : zipWith f as bs
zipWith _ _ _ = []
zipWith3 :: (a -> b -> c -> d) -> [a] -> [b] -> [c] -> [d]
zipWith3 f (a:as) (b:bs) (c:cs) = f a b c : zipWith3 f as bs cs
zipWith3 _ _ _ _ = []
unzip :: [(a, b)] -> ([a], [b])
unzip = foldr (\(a, b) ~(as, bs) -> (a:as, b:bs)) ([], [])
unzip3 :: [(a, b, c)] -> ([a], [b], [c])
unzip3 = foldr (\(a, b, c) ~(as, bs, cs) -> (a:as, b:bs, c:cs)) ([], [], [])
lines, words :: String -> [String]
lines "" = []
lines s = let (l, r) = break (== '\n') s in l : (case r of { [] -> []; _:t -> lines t })
words s = case dropWhile isSpace s of { "" -> []; t -> let (w, r) = break isSpace t in w : words r }
unlines, unwords :: [String] -> String
unlines = concatMap (++ "\n")
unwords [] = ""
unwords [w] = w
unwords (w:ws) = w ++ ' ' : unwords ws
sort :: Ord a => [a] -> [a]
sort = sortBy compare
sortOn :: Ord b => (a -> b) -> [a] -> [a]
sortOn f = map snd . sortBy (comparing fst) . map (\x -> let y = f x in y `seq` (y, x))
sortBy :: (a -> a -> Ordering) -> [a] -> [a]
sortBy cmp = mergeAll . sequences where
  sequences (a:b:xs) = case cmp a b of { GT -> descending b [a] xs; _ -> ascending b (a:) xs }
  sequences xs = [xs]
  descending a as (b:bs) | isGT (cmp a b) = descending b (a:as) bs
  descending a as bs = (a:as) : sequences bs
  ascending a as (b:bs) | not (isGT (cmp a b)) = ascending b (\ys -> as (a:ys)) bs
  ascending a as bs = let !x = as [a] in x : sequences bs
  mergeAll [x] = x
  mergeAll xs = mergeAll (mergePairs xs)
  mergePairs (a:b:xs) = let !x = merge a b in x : mergePairs xs
  mergePairs xs = xs
  merge as@(a:as') bs@(b:bs') = case cmp a b of { GT -> b : merge as bs'; _ -> a : merge as' bs }
  merge [] bs = bs
  merge as [] = as
  isGT GT = True
  isGT _ = False
insert :: Ord a => a -> [a] -> [a]
insert = insertBy compare
insertBy :: (a -> a -> Ordering) -> a -> [a] -> [a]
insertBy _ x [] = [x]
insertBy c x l@(y:ys) = case c x y of { GT -> y : insertBy c x ys; _ -> x : l }
nub :: Eq a => [a] -> [a]
nub = nubBy (==)
nubBy :: (a -> a -> Bool) -> [a] -> [a]
nubBy eq l = go l [] where
  go [] _ = []
  go (y:ys) seen = if any (\x -> eq x y) seen then go ys seen else y : go ys (y:seen)
delete :: Eq a => a -> [a] -> [a]
delete = deleteBy (==)
deleteBy :: (a -> a -> Bool) -> a -> [a] -> [a]
deleteBy _ _ [] = []
deleteBy eq x (y:ys) = if eq x y then ys else y : deleteBy eq x ys
(\\), union, intersect :: Eq a => [a] -> [a] -> [a]
(\\) = foldl (flip delete)
union xs ys = xs ++ foldl (flip delete) (nub ys) xs
intersect xs ys = [x | x <- xs, x `elem` ys]
group :: Eq a => [a] -> [[a]]
group = groupBy (==)
groupBy :: (a -> a -> Bool) -> [a] -> [[a]]
groupBy _ [] = []
groupBy eq (x:xs) = let (ys, zs) = span (eq x) xs in (x:ys) : groupBy eq zs
intersperse :: a -> [a] -> [a]
intersperse _ [] = []
intersperse s (x:xs) = x : go xs where { go [] = []; go (y:ys) = s : y : go ys }
intercalate :: [a] -> [[a]] -> [a]
intercalate s xs = concat (intersperse s xs)
transpose :: [[a]] -> [[a]]
transpose [] = []
transpose ([]:xss) = transpose xss
transpose ((x:xs):xss) = (x : [h | (h:_) <- xss]) : transpose (xs : [t | (_:t) <- xss])
subsequences :: [a] -> [[a]]
subsequences xs = [] : go xs where { go [] = []; go (y:ys) = [y] : foldr (\z r -> z : (y:z) : r) [] (go ys) }
permutations :: [a] -> [[a]]
permutations xs0 = xs0 : perms xs0 [] where
  perms [] _ = []
  perms (t:ts) is = foldr interleave (perms ts (t:is)) (permutations is) where
    interleave xs r = let (_, zs) = interleave' id xs r in zs
    interleave' _ [] r = (ts, r)
    interleave' f (y:ys) r = let (us, zs) = interleave' (f . (y:)) ys r in (y:us, f (t:y:us) : zs)
isPrefixOf, isSuffixOf, isInfixOf, isSubsequenceOf :: Eq a => [a] -> [a] -> Bool
isPrefixOf [] _ = True
isPrefixOf _ [] = False
isPrefixOf (x:xs) (y:ys) = x == y && isPrefixOf xs ys
isSuffixOf xs ys = isPrefixOf (reverse xs) (reverse ys)
isInfixOf n h = any (isPrefixOf n) (tails h)
isSubsequenceOf [] _ = True
isSubsequenceOf _ [] = False
isSubsequenceOf a@(x:a') (y:b) = if x == y then isSubsequenceOf a' b else isSubsequenceOf a b
stripPrefix :: Eq a => [a] -> [a] -> Maybe [a]
stripPrefix [] ys = Just ys
stripPrefix (x:xs) (y:ys) | x == y = stripPrefix xs ys
stripPrefix _ _ = Nothing
tails, inits :: [a] -> [[a]]
tails l = l : (case l of { [] -> []; _:xs -> tails xs })
inits xs = [] : (case xs of { [] -> []; x:t -> map (x:) (inits t) })
elemIndex :: Eq a => a -> [a] -> Maybe Int
elemIndex x = findIndex (== x)
elemIndices :: Eq a => a -> [a] -> [Int]
elemIndices x = findIndices (== x)
findIndex :: (a -> Bool) -> [a] -> Maybe Int
findIndex p xs = listToMaybe (findIndices p xs)
findIndices :: (a -> Bool) -> [a] -> [Int]
findIndices p xs = [i | (x, i) <- zip xs (enumFrom 0), p x]
unfoldr :: (b -> Maybe (a, b)) -> b -> [a]
unfoldr f b = case f b of { Just (a, c) -> a : unfoldr f c; Nothing -> [] }
newtype StateL# s a = StateL# (s -> (s, a))
instance Functor (StateL# s) where fmap f (StateL# k) = StateL# (\s -> let (s', v) = k s in (s', f v))
instance Applicative (StateL# s) where
  pure x = StateL# (\s -> (s, x))
  StateL# kf <*> StateL# kv = StateL# (\s -> let { (s', f) = kf s; (s'', v) = kv s' } in (s'', f v))
newtype StateR# s a = StateR# (s -> (s, a))
instance Functor (StateR# s) where fmap f (StateR# k) = StateR# (\s -> let (s', v) = k s in (s', f v))
instance Applicative (StateR# s) where
  pure x = StateR# (\s -> (s, x))
  StateR# kf <*> StateR# kv = StateR# (\s -> let { (s', v) = kv s; (s'', f) = kf s' } in (s'', f v))
mapAccumL, mapAccumR :: Traversable t => (s -> a -> (s, b)) -> s -> t a -> (s, t b)
mapAccumL f s t = case traverse (\a -> StateL# (\r -> f r a)) t of StateL# k -> k s
mapAccumR f s t = case traverse (\a -> StateR# (\r -> f r a)) t of StateR# k -> k s
genericLength :: Num i => [a] -> i
genericLength [] = 0
genericLength (_:l) = 1 + genericLength l
genericTake, genericDrop :: Integral i => i -> [a] -> [a]
genericTake n xs = take (fromIntegral n) xs
genericDrop n xs = drop (fromIntegral n) xs
genericReplicate :: Integral i => i -> a -> [a]
genericReplicate n x = replicate (fromIntegral n) x
zip4 :: [a] -> [b] -> [c] -> [d] -> [(a, b, c, d)]
zip4 (a:as) (b:bs) (c:cs) (d:ds) = (a, b, c, d) : zip4 as bs cs ds
zip4 _ _ _ _ = []

fromMaybe :: a -> Maybe a -> a
fromMaybe d Nothing = d
fromMaybe _ (Just x) = x
fromJust :: Maybe a -> a
fromJust (Just x) = x
fromJust Nothing = error "Maybe.fromJust: Nothing"
isJust, isNothing :: Maybe a -> Bool
isJust (Just _) = True
isJust Nothing = False
isNothing m = not (isJust m)
catMaybes :: [Maybe a] -> [a]
catMaybes ms = [x | Just x <- ms]
mapMaybe :: (a -> Maybe b) -> [a] -> [b]
mapMaybe _ [] = []
mapMaybe f (x:xs) = case f x of { Nothing -> mapMaybe f xs; Just y -> y : mapMaybe f xs }
listToMaybe :: [a] -> Maybe a
listToMaybe [] = Nothing
listToMaybe (x:_) = Just x
maybeToList :: Maybe a -> [a]
maybeToList Nothing = []
maybeToList (Just x) = [x]
lefts :: [Either a b] -> [a]
lefts es = [x | Left x <- es]
rights :: [Either a b] -> [b]
rights es = [x | Right x <- es]
partitionEithers :: [Either a b] -> ([a], [b])
partitionEithers = foldr (either (\a ~(l, r) -> (a:l, r)) (\b ~(l, r) -> (l, b:r))) ([], [])
isLeft, isRight :: Either a b -> Bool
isLeft (Left _) = True
isLeft _ = False
isRight e = not (isLeft e)
fromLeft :: a -> Either a b -> a
fromLeft _ (Left a) = a
fromLeft d _ = d
fromRight :: b -> Either a b -> b
fromRight _ (Right b) = b
fromRight d _ = d
'''
