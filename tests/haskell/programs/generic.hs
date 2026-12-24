{-# LANGUAGE DeriveGeneric, DeriveAnyClass, DefaultSignatures, FlexibleContexts, TypeOperators, ScopedTypeVariables #-}
import GHC.Generics
data T a = Leaf | Node { left :: T a, val :: !a, right :: T a } | a :+ Int | Pair a [a] | Nest [Maybe a] deriving (Show, Generic, Generic1)
infixr 4 :+
newtype W = W { unW :: Int } deriving (Show, Generic)
data E deriving Generic
data Color = Red | Green | Blue deriving (Show, Eq, Generic, Encode)
class Encode a where
  encode :: a -> [Int]
  default encode :: (Generic a, GEncode (Rep a)) => a -> [Int]
  encode = gencode . from
class GEncode f where gencode :: f p -> [Int]
instance GEncode V1 where gencode _ = []
instance GEncode U1 where gencode U1 = []
instance (GEncode a, GEncode b) => GEncode (a :*: b) where gencode (a :*: b) = gencode a ++ gencode b
instance (GEncode a, GEncode b) => GEncode (a :+: b) where
  gencode (L1 a) = 0 : gencode a
  gencode (R1 a) = 1 : gencode a
instance GEncode a => GEncode (M1 i c a) where gencode (M1 a) = gencode a
instance Encode a => GEncode (K1 i a) where gencode (K1 a) = encode a
instance Encode Int where encode n = [n]
instance Encode a => Encode (T a)
instance Encode a => Encode [a]
instance (Encode a, Encode b) => Encode (a, b)
instance Encode W
instance Encode a => Encode (Maybe a)
class Names f where names :: f p -> [String]
instance Names U1 where names _ = []
instance (Names a, Names b) => Names (a :*: b) where names (a :*: b) = names a ++ names b
instance (Names a, Names b) => Names (a :+: b) where { names (L1 a) = names a; names (R1 a) = names a }
instance (Names a, Datatype d) => Names (D1 d a) where names m@(M1 a) = (datatypeName m ++ "/" ++ moduleName m ++ show (isNewtype m)) : names a
instance (Names a, Constructor c) => Names (C1 c a) where names m@(M1 a) = (conName m ++ " " ++ show (conFixity m) ++ show (conIsRecord m)) : names a
instance (Names a, Selector s) => Names (S1 s a) where names m@(M1 a) = (selName m ++ show (selSourceStrictness m)) : names a
instance Names (K1 i c) where names _ = []
tree :: T Int
tree = Node (3 :+ 4) 7 (Pair 1 [2, 3])
main :: IO ()
main = do
  print (encode tree, encode (W 5), map encode [Red, Green, Blue])
  print (to (from tree) :: T Int)
  print (to1 (from1 tree) :: T Int) >> print (to1 (from1 (Nest [Just True, Nothing])) :: T Bool)
  mapM_ print [names (from tree), names (from (W 1)), names (from (2 :+ 3 :: T Int)), names (from [1 :: Int])]
  print (from (Just 'c'))
  let Compose v = to1 (from1 (Compose (Just [1 :: Int, 2]))) :: Compose Maybe [] Int
  print v
newtype Compose f g a = Compose (f (g a)) deriving Generic1
