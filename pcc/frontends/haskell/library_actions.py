"""Part of the base library: actions: IO, exceptions and references."""
TEXT = r'''
-- Actions ---------------------------------------------------------------------

-- `Result x` is the pair of a state and x. The state has no place in it.
newtype IO a = IO (World -> Result a)
returnIO :: a -> IO a
returnIO x = IO (\world -> Result x)
bindIO :: IO a -> (a -> IO b) -> IO b
bindIO (IO m) k = IO (\world -> case m world of Result a -> case k a of IO n -> n world)
thenIO :: IO a -> IO b -> IO b
thenIO (IO m) (IO n) = IO (\world -> case m world of Result _ -> n world)
instance Functor IO where fmap f (IO m) = IO (\world -> case m world of Result a -> Result (f a))
instance Applicative IO where
  pure = returnIO
  IO f <*> IO m = IO (\world -> case f world of Result g -> case m world of Result a -> Result (g a))
  liftA2 f (IO a) (IO b) = IO (\world -> case a world of Result x -> case b world of Result y -> Result (f x y))
  (*>) = thenIO
  IO a <* IO b = IO (\world -> case a world of Result x -> case b world of Result _ -> Result x)
instance Monad IO where
  (>>=) = bindIO
  (>>) = thenIO
instance MonadFail IO where fail s = ioError (userError s)
instance Semigroup a => Semigroup (IO a) where (<>) = liftA2 (<>)
instance Monoid a => Monoid (IO a) where mempty = pure mempty
theWorld :: State# s
theWorld = coerce# (0 :: Int)
unsafePerformIO :: IO a -> a
unsafePerformIO (IO m) = case m theWorld of Result a -> a
unsafeInterleaveIO :: IO a -> IO a
unsafeInterleaveIO m = IO (\world -> Result (unsafePerformIO m))
unsafeInterleaveST :: ST s a -> ST s a
unsafeInterleaveST m = ST (\world -> Result (runST# m)) where runST# (ST f) = case f theWorld of Result a -> a

throwIO :: Exception e => e -> IO a
throwIO e = IO (\world -> throw e)
catch :: Exception e => IO a -> (e -> IO a) -> IO a
catch (IO m) h = IO (\world -> catch# m (\e w -> case fromException e of
  Just x -> case h x of IO n -> n w
  Nothing -> raise# e) world)
handle :: Exception e => (e -> IO a) -> IO a -> IO a
handle = flip catch
try :: Exception e => IO a -> IO (Either e a)
try a = catch (fmap Right a) (\e -> return (Left e))
evaluate :: a -> IO a
evaluate x = IO (\world -> x `seq` Result x)
bracket :: IO a -> (a -> IO b) -> (a -> IO c) -> IO c
bracket before after thing = before >>= \a -> (thing a `onException` after a) >>= \r -> after a >> return r
bracket_ :: IO a -> IO b -> IO c -> IO c
bracket_ before after thing = bracket before (const after) (const thing)
finally, onException :: IO a -> IO b -> IO a
finally a after = (a `onException` after) >>= \r -> after >> return r
onException a what = catch a (\e -> what >> throwIO (e :: SomeException))
-- Nothing interrupts a program, so there is nothing to put off.
mask, uninterruptibleMask :: ((forall a. IO a -> IO a) -> IO b) -> IO b
mask f = f id
uninterruptibleMask = mask
mask_, uninterruptibleMask_ :: IO a -> IO a
mask_ m = m
uninterruptibleMask_ m = m
assert :: Bool -> a -> a
assert _ x = x
exitWith :: ExitCode -> IO a
exitWith = throwIO
exitFailure, exitSuccess :: IO a
exitFailure = exitWith (ExitFailure 1)
exitSuccess = exitWith ExitSuccess
die :: String -> IO a
die s = hPutStrLn stderr s >> exitFailure

newtype IORef a = IORef (Array# a)
instance Eq (IORef a) where IORef a == IORef b = same# a b
newIORef :: a -> IO (IORef a)
newIORef x = IO (\world -> case newArray# 1 x of !r -> Result (IORef r))
readIORef :: IORef a -> IO a
readIORef (IORef r) = IO (\world -> readArray# r 0)
writeIORef :: IORef a -> a -> IO ()
writeIORef (IORef r) x = IO (\world -> case writeArray# r 0 x of !_ -> Result ())
modifyIORef, modifyIORef' :: IORef a -> (a -> a) -> IO ()
modifyIORef r f = readIORef r >>= \x -> writeIORef r (f x)
modifyIORef' r f = readIORef r >>= \x -> let y = f x in y `seq` writeIORef r y
atomicModifyIORef, atomicModifyIORef' :: IORef a -> (a -> (a, b)) -> IO b
atomicModifyIORef r f = readIORef r >>= \x -> case f x of (a, b) -> writeIORef r a >> return b
atomicModifyIORef' r f = readIORef r >>= \x -> case f x of (!a, !b) -> writeIORef r a >> return b
atomicWriteIORef :: IORef a -> a -> IO ()
atomicWriteIORef = writeIORef

newtype ST s a = ST (State# s -> (# State# s, a #))
instance Functor (ST s) where fmap f (ST m) = ST (\world -> case m world of Result a -> Result (f a))
instance Applicative (ST s) where
  pure x = ST (\world -> Result x)
  ST f <*> ST m = ST (\world -> case f world of Result g -> case m world of Result a -> Result (g a))
  ST m *> ST n = ST (\world -> case m world of Result _ -> n world)
instance Monad (ST s) where
  ST m >>= k = ST (\world -> case m world of Result a -> case k a of ST n -> n world)
  ST m >> ST n = ST (\world -> case m world of Result _ -> n world)
runST :: ST s a -> a
runST (ST m) = case m theWorld of Result a -> a
stToIO :: ST RealWorld a -> IO a
stToIO (ST m) = IO m
newtype STRef s a = STRef (Array# a)
instance Eq (STRef s a) where STRef a == STRef b = same# a b
newSTRef :: a -> ST s (STRef s a)
newSTRef x = ST (\world -> case newArray# 1 x of !r -> Result (STRef r))
readSTRef :: STRef s a -> ST s a
readSTRef (STRef r) = ST (\world -> readArray# r 0)
writeSTRef :: STRef s a -> a -> ST s ()
writeSTRef (STRef r) x = ST (\world -> case writeArray# r 0 x of !_ -> Result ())
modifySTRef, modifySTRef' :: STRef s a -> (a -> a) -> ST s ()
modifySTRef r f = readSTRef r >>= \x -> writeSTRef r (f x)
modifySTRef' r f = readSTRef r >>= \x -> let y = f x in y `seq` writeSTRef r y

trace :: String -> a -> a
trace s x = case writeAll True (s ++ "\n") of !_ -> x
force :: a -> a
force x = x

-- Runs the program. The status is 1 when an exception is left.
runMain :: IO a -> World -> Int
runMain (IO m) world = case catch# (\w -> case m w of Result _ -> case flush# stdout w of !_ -> Result 0) report world of Result n -> n
report :: SomeException -> World -> Result Int
report e world = case fromException e of
  Just ExitSuccess -> case flush# stdout world of !_ -> Result 0
  Just (ExitFailure n) -> case flush# stdout world of !_ -> case exit# n of !_ -> Result 0
  Nothing -> case writeAll True (unsafePerformIO getProgName ++ ": " ++ displayException e ++ "\n") of !_ -> case exit# 1 of !_ -> Result 1
'''
