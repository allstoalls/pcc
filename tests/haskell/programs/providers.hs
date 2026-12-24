{-# LANGUAGE PatternSynonyms, ViewPatterns, GADTs, RankNTypes #-}
import Data.Typeable
data Any' = forall a. (Show a, Typeable a) => Any' a
pattern Shown :: () => (Show a, Typeable a) => a -> Any'
pattern Shown x = Any' x
data Expr t where
  I :: Int -> Expr Int
  B :: Bool -> Expr Bool
  If :: Expr Bool -> Expr t -> Expr t -> Expr t
pattern Num' :: () => (t ~ Int) => Int -> Expr t
pattern Num' n = I n
pattern Yes :: () => (t ~ Bool) => Expr t
pattern Yes = B True
pattern Cast :: Typeable b => b -> Any'
pattern Cast x <- (unany -> Just x)
unany :: Typeable b => Any' -> Maybe b
unany (Any' a) = cast a
eval :: Expr t -> t
eval (Num' n) = n + 1
eval Yes = True
eval (B b) = b
eval (If c a b) = if eval c then eval a else eval b
eval _ = error "none"
main :: IO ()
main = do
  mapM_ (\(Shown x) -> putStrLn (show x ++ " :: " ++ show (typeOf x))) [Shown 'c', Any' [1 :: Int], Shown (Just "s")]
  print (eval (If Yes (Num' 4) (I 0)), eval (B False))
  print [n * 2 :: Int | Cast n <- [Any' (3 :: Int), Any' 'x', Any' (5 :: Int)]] 
