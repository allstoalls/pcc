-- Actions that repeat themselves keep nothing, also when they are values or mention something that is not used.
import Control.Exception
import Data.IORef
import System.IO

main :: IO ()
main = do
  unused <- newIORef "unused"
  count <- newIORef (0 :: Int)
  let next = do { n <- readIORef count; writeIORef count (n + 1); return n }
      collect = do { n <- next; if n > 5 then return [n] else (n :) `fmap` collect }
  collect >>= print
  let guarded = do
        done <- fmap (> 9) next `catch` \e -> const (return True) (e :: IOException)
        if done then readIORef unused else guarded
  guarded >>= putStrLn
  h <- openFile "/dev/null" ReadMode
  let drain n = do { end <- hIsEOF h; if end then return n else hGetLine h >> drain (n + 1) }
  drain (0 :: Int) >>= print
  let forever' = do { n <- next; if n > 20000 then throwIO (userError "enough") else forever' }
  (forever' :: IO ()) `catch` \e -> print (e :: IOException)
