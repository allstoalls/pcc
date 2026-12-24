"""Input and output beyond text: the modules GHC.IO.*, which show a handle as the buffers that GHC has.

A handle has one block of bytes. `opened` gives it the form of a `Handle__`, runs an action on that, and stores
afterwards how far the action came. Characters that the action read ahead go back when bytes are needed again.
"""

EXCEPTION = """module GHC.IO.Exception (module GHC.IO.Exception, IOException(..), IOError, IOErrorType(..), ExitCode(..),
  ArrayException(..), userError, ioError) where
import Pcc.Base
ioException :: IOException -> IO a
ioException = ioError
"""

ERROR = r'''
module System.IO.Error (module System.IO.Error, IOError, IOErrorType, ioError, userError, ioeGetErrorString, isEOFError,
  isUserError, isDoesNotExistError, catchIOError) where
import Pcc.Base
mkIOError :: IOErrorType -> String -> Maybe Handle -> Maybe FilePath -> IOError
mkIOError t loc h path = IOError h t loc "" Nothing path
isAlreadyExistsError, isAlreadyInUseError, isFullError, isIllegalOperation, isPermissionError, isResourceVanishedError :: IOError -> Bool
isAlreadyExistsError = isAlreadyExistsErrorType . ioeGetErrorType
isAlreadyInUseError = isAlreadyInUseErrorType . ioeGetErrorType
isFullError = isFullErrorType . ioeGetErrorType
isIllegalOperation = isIllegalOperationErrorType . ioeGetErrorType
isPermissionError = isPermissionErrorType . ioeGetErrorType
isResourceVanishedError = (== ResourceVanished) . ioeGetErrorType
alreadyExistsErrorType, doesNotExistErrorType, alreadyInUseErrorType, fullErrorType, eofErrorType, illegalOperationErrorType,
  permissionErrorType, userErrorType :: IOErrorType
alreadyExistsErrorType = AlreadyExists
doesNotExistErrorType = NoSuchThing
alreadyInUseErrorType = ResourceBusy
fullErrorType = ResourceExhausted
eofErrorType = EOF
illegalOperationErrorType = IllegalOperation
permissionErrorType = PermissionDenied
userErrorType = UserError
isAlreadyExistsErrorType, isDoesNotExistErrorType, isAlreadyInUseErrorType, isFullErrorType, isEOFErrorType,
  isIllegalOperationErrorType, isPermissionErrorType, isUserErrorType :: IOErrorType -> Bool
isAlreadyExistsErrorType = (== AlreadyExists)
isDoesNotExistErrorType = (== NoSuchThing)
isAlreadyInUseErrorType = (== ResourceBusy)
isFullErrorType = (== ResourceExhausted)
isEOFErrorType = (== EOF)
isIllegalOperationErrorType = (== IllegalOperation)
isPermissionErrorType = (== PermissionDenied)
isUserErrorType = (== UserError)
ioeGetErrorType :: IOError -> IOErrorType
ioeGetErrorType = ioe_type
ioeGetLocation :: IOError -> String
ioeGetLocation = ioe_location
ioeGetHandle :: IOError -> Maybe Handle
ioeGetHandle = ioe_handle
ioeGetFileName :: IOError -> Maybe FilePath
ioeGetFileName = ioe_filename
ioeSetErrorType :: IOError -> IOErrorType -> IOError
ioeSetErrorType e t = e { ioe_type = t }
ioeSetErrorString, ioeSetLocation :: IOError -> String -> IOError
ioeSetErrorString e s = e { ioe_description = s }
ioeSetLocation e s = e { ioe_location = s }
ioeSetHandle :: IOError -> Handle -> IOError
ioeSetHandle e h = e { ioe_handle = Just h }
ioeSetFileName :: IOError -> FilePath -> IOError
ioeSetFileName e name = e { ioe_filename = Just name }
modifyIOError :: (IOError -> IOError) -> IO a -> IO a
modifyIOError f m = catch m (ioError . f)
annotateIOError :: IOError -> String -> Maybe Handle -> Maybe FilePath -> IOError
annotateIOError e loc h path = e { ioe_handle = first h (ioe_handle e), ioe_location = loc, ioe_filename = first path (ioe_filename e) }
  where { first (Just x) _ = Just x; first Nothing y = y }
tryIOError :: IO a -> IO (Either IOError a)
tryIOError = try
'''

BUFFER = r'''
module GHC.IO.Buffer where
import Data.Word
import Foreign.C.Types
import Foreign.Storable
import GHC.ForeignPtr
import GHC.Ptr
import Pcc.Marshal (moveBytes)
type RawBuffer e = ForeignPtr e
type CharBufElem = Char
type RawCharBuffer = RawBuffer CharBufElem
data BufferState = ReadBuffer | WriteBuffer deriving Eq
data Buffer e = Buffer { bufRaw :: !(RawBuffer e), bufState :: BufferState, bufSize :: !Int, bufOffset :: !Word64, bufL :: !Int, bufR :: !Int }
type CharBuffer = Buffer Char
charSize :: Int
charSize = 4
withBuffer :: Buffer e -> (Ptr e -> IO a) -> IO a
withBuffer = withForeignPtr . bufRaw
withRawBuffer, unsafeWithRawBuffer :: RawBuffer e -> (Ptr e -> IO a) -> IO a
withRawBuffer = withForeignPtr
unsafeWithRawBuffer = withForeignPtr
isEmptyBuffer, isFullBuffer, isFullCharBuffer, isWriteBuffer :: Buffer e -> Bool
isEmptyBuffer b = bufL b == bufR b
isFullBuffer b = bufSize b == bufR b
isFullCharBuffer = isFullBuffer
isWriteBuffer b = bufState b == WriteBuffer
bufferElems, bufferAvailable :: Buffer e -> Int
bufferElems b = bufR b - bufL b
bufferAvailable b = bufSize b - bufR b
bufferRemove, bufferAdjustL, bufferAdd :: Int -> Buffer e -> Buffer e
bufferRemove n b = if bufL b + n == bufR b then b { bufL = 0, bufR = 0 } else b { bufL = bufL b + n }
bufferAdjustL l b = if l == bufR b then b { bufL = 0, bufR = 0 } else b { bufL = l }
bufferAdd n b = b { bufR = bufR b + n }
emptyBuffer :: RawBuffer e -> Int -> BufferState -> Buffer e
emptyBuffer raw n state = Buffer raw state n 0 0 0
newBuffer :: Int -> Int -> BufferState -> IO (Buffer e)
newBuffer bytes n state = fmap (\raw -> emptyBuffer raw n state) (mallocForeignPtrBytes bytes)
newByteBuffer :: Int -> BufferState -> IO (Buffer Word8)
newByteBuffer n = newBuffer n n
newCharBuffer :: Int -> BufferState -> IO CharBuffer
newCharBuffer n = newBuffer (n * charSize) n
readWord8Buf :: RawBuffer Word8 -> Int -> IO Word8
readWord8Buf raw i = withForeignPtr raw (\p -> peekElemOff p i)
writeWord8Buf :: RawBuffer Word8 -> Int -> Word8 -> IO ()
writeWord8Buf raw i x = withForeignPtr raw (\p -> pokeElemOff p i x)
readCharBuf :: RawCharBuffer -> Int -> IO (Char, Int)
readCharBuf raw i = withForeignPtr raw (\p -> peekElemOff p i >>= \c -> return (c, i + 1))
writeCharBuf :: RawCharBuffer -> Int -> Char -> IO Int
writeCharBuf raw i c = withForeignPtr raw (\p -> pokeElemOff p i c) >> return (i + 1)
slideContents :: Buffer Word8 -> IO (Buffer Word8)
slideContents b = withBuffer b (\p -> moveBytes p (plusPtr p (bufL b)) n) >> return b { bufL = 0, bufR = n } where n = bufferElems b
'''

HANDLE = r'''
{-# LANGUAGE MagicHash, UnboxedTuples, RecordWildCards #-}
module Pcc.Handle where
import Data.IORef
import Data.Word
import Foreign.Storable
import GHC.ForeignPtr
import GHC.IO.Buffer
import GHC.Prim
import GHC.Ptr
import Pcc.Base
import Pcc.Marshal (copyBytes)

-- How characters are bytes: as UTF-8, or each as one byte.
data TextEncoding = TextEncoding { textEncodingName :: String, bytes# :: Int }
instance Show TextEncoding where show = textEncodingName
utf8, latin1, char8, localeEncoding :: TextEncoding
utf8 = TextEncoding "UTF-8" 0
latin1 = TextEncoding "ISO-8859-1" 1
char8 = TextEncoding "binary" 1
localeEncoding = utf8
mkTextEncoding :: String -> IO TextEncoding
mkTextEncoding name = case takeWhile (/= '/') name of
  "UTF-8" -> return utf8
  "ISO-8859-1" -> return latin1
  _ -> ioError (IOError Nothing NoSuchThing "mkTextEncoding" ("unknown encoding:" ++ name) Nothing Nothing)

data Newline = LF | CRLF deriving (Eq, Ord, Read, Show)
data NewlineMode = NewlineMode { inputNL :: Newline, outputNL :: Newline } deriving (Eq, Ord, Read, Show)
nativeNewline :: Newline
nativeNewline = LF
universalNewlineMode, nativeNewlineMode, noNewlineTranslation :: NewlineMode
universalNewlineMode = NewlineMode CRLF nativeNewline
nativeNewlineMode = NewlineMode nativeNewline nativeNewline
noNewlineTranslation = NewlineMode LF LF
data HandleType = ClosedHandle | SemiClosedHandle | ReadHandle | WriteHandle | AppendHandle | ReadWriteHandle
instance Show HandleType where
  showsPrec _ t = showString (case t of
    ClosedHandle -> "closed"; SemiClosedHandle -> "semi-closed"; ReadHandle -> "readable"; WriteHandle -> "writable"
    AppendHandle -> "writable (append)"; ReadWriteHandle -> "readable and writable")
data BufferList e = BufferListNil | BufferListCons (RawBuffer e) (BufferList e)
data Handle__ = Handle__ { haDevice :: Handle, haType :: HandleType, haByteBuffer :: !(IORef (Buffer Word8)), haBufferMode :: BufferMode,
  haCharBuffer :: !(IORef CharBuffer), haBuffers :: !(IORef (BufferList Char)), haCodec :: Maybe TextEncoding,
  haInputNL :: Newline, haOutputNL :: Newline }

get# :: Array# Int -> Int -> IO Int
get# state i = IO (\world -> readArray# state i)
set# :: Array# Int -> Int -> Int -> IO ()
set# state i !n = IO (\world -> case writeArray# state i n of !_ -> Result ())
block# :: Handle -> RawBuffer Word8
block# (Handle# _ _ block _) = case (coerce# block :: MutableByteArray# RealWorld) of !a -> ForeignPtr (mutableByteArrayContents# a) (PlainPtr a)

-- The handle as a record, whose bytes are those of the block.
shown :: Handle -> Bool -> IO Handle__
shown h@(Handle# _ state _ view) input = do
  old <- IO (\world -> readArray# view 0)
  Handle__{..} <- case old of
    View# v _ -> return (coerce# v) { haDevice = h }
    NoView# -> do
      bytes <- newIORef (emptyBuffer (block# h) 8192 ReadBuffer)
      chars <- newCharBuffer 2048 ReadBuffer >>= newIORef
      spare <- newIORef BufferListNil
      return (Handle__ h ReadHandle bytes NoBuffering chars spare Nothing LF LF)
  use <- get# state 4
  binary <- get# state 6
  crlfIn <- get# state 7
  crlfOut <- get# state 8
  mode <- hGetBuffering h
  next <- get# state 1
  end <- get# state 2
  used <- get# state 3
  writeIORef haByteBuffer (if input then Buffer (block# h) ReadBuffer 8192 0 next end else Buffer (block# h) WriteBuffer 8192 0 0 used)
  return Handle__ { haType = case use of { 0 -> ClosedHandle; 1 -> SemiClosedHandle; 2 -> ReadHandle; 3 -> WriteHandle; 4 -> AppendHandle
                                         ; _ -> ReadWriteHandle }
                  , haBufferMode = mode, haCodec = if binary == 0 then Just utf8 else Nothing
                  , haInputNL = if crlfIn == 1 then CRLF else LF, haOutputNL = if crlfOut == 1 then CRLF else LF, .. }
-- Store in the handle what the record says now.
stored :: Handle -> Handle__ -> IO ()
stored h@(Handle# _ state _ view) h_@Handle__{..} = do
  b <- readIORef haByteBuffer
  if isWriteBuffer b
    then if bufRaw b == block# h then set# state 3 (bufR b) else do
      withBuffer b (\p -> writeAt# h p (bufL b) (bufferElems b))
      set# state 3 0
    else set# state 1 (bufL b) >> set# state 2 (bufR b)
  !chars <- readIORef haCharBuffer
  let !kept = h_ { haDevice = noDevice# }  -- Otherwise the handle would hold itself.
      back = if isWriteBuffer b || isEmptyBuffer chars then \_ -> return () else taken# kept
  case haType of
    ClosedHandle -> hClose h
    SemiClosedHandle -> set# state 4 1
    _ -> return ()
  let !new = case haType of { ClosedHandle -> NoView#; _ -> View# kept back }
  IO (\world -> case writeArray# view 0 new of !_ -> Result ())
noDevice# :: Handle
noDevice# = errorWithoutStackTrace "haDevice: a view without its handle"
taken# :: Handle__ -> Handle -> IO ()
taken# kept@Handle__{..} (Handle# _ state _ view) = do
  now <- readIORef haByteBuffer >>= putBack kept
  writeIORef haByteBuffer now
  set# state 1 (bufL now) >> set# state 2 (bufR now)
  IO (\world -> case writeArray# view 0 (View# kept (\_ -> return ())) of !_ -> Result ())
-- The bytes without the characters that nobody took.
putBack :: Handle__ -> Buffer Word8 -> IO (Buffer Word8)
putBack Handle__{..} b = do
  chars <- readIORef haCharBuffer
  writeIORef haCharBuffer chars { bufL = 0, bufR = 0 }
  let count i n | i == bufR chars = return n
                | otherwise = readCharBuf (bufRaw chars) i >>= \(c, j) -> count j (n + size haCodec c)
  n <- count (bufL chars) 0
  return b { bufL = bufL b - n }
size :: Maybe TextEncoding -> Char -> Int
size Nothing _ = 1
size _ c | c < '\x80' = 1
         | c < '\x800' = 2
         | c < '\x10000' = 3
         | otherwise = 4

opened :: String -> Handle -> Bool -> (Handle__ -> IO (Handle__, a)) -> IO a
opened what h input act = do
  h_ <- shown h input
  (new, r) <- act h_ `catch` (\e -> stored h h_ >> ioError (augmentIOError e what h))
  stored h new
  return r
withHandle :: String -> Handle -> (Handle__ -> IO (Handle__, a)) -> IO a
withHandle what h act = shown h True >>= \h_ -> opened what h (reads (haType h_)) act
  where reads t = case t of { WriteHandle -> False; AppendHandle -> False; _ -> True }
withHandle_ :: String -> Handle -> (Handle__ -> IO a) -> IO a
withHandle_ what h act = withHandle what h (\h_ -> fmap ((,) h_) (act h_))
wantReadableHandle :: String -> Handle -> (Handle__ -> IO (Handle__, a)) -> IO a
wantReadableHandle what h@(Handle# _ _ _ view) act = do
  before <- IO (\world -> readArray# view 0)
  case before of
    NoView# -> using# True what h
    View# v back -> do  -- Characters that were read ahead stay for this action.
      IO (\world -> case writeArray# view 0 (View# v (\_ -> return ())) of !_ -> Result ())
      using# True what h `onException` IO (\world -> case writeArray# view 0 (View# v back) of !_ -> Result ())
  opened what h True act
wantReadableHandle_, wantWritableHandle :: String -> Handle -> (Handle__ -> IO a) -> IO a
wantReadableHandle_ what h act = wantReadableHandle what h (\h_ -> fmap ((,) h_) (act h_))
wantWritableHandle what h act = do
  using# False what h
  writing# what h
  opened what h False (\h_ -> fmap ((,) h_) (act h_))
augmentIOError :: IOException -> String -> Handle -> IOException
augmentIOError e what h@(Handle# name _ _ _) = e { ioe_handle = Just h, ioe_location = what, ioe_filename = case ioe_filename e of
  Just found -> Just found
  Nothing -> Just name }
ioe_EOF :: IO a
ioe_EOF = ioError (IOError Nothing EOF "" "" Nothing Nothing)

-- Bytes from and to the device.
foreign import prim "read_memory" readMemory# :: Int -> Addr# -> Int -> Int -> Int
foreign import prim "write_memory" writeMemory# :: Int -> Addr# -> Int -> Int -> Int
checked# :: Handle -> String -> (State# RealWorld -> Int) -> IO Int
checked# h@(Handle# name _ _ _) what act = IO (\world -> case act world of
  !n | n < 0 -> throw (systemError# (Just h) what name (negate n))
     | otherwise -> Result n)
readAt# :: Handle -> Ptr a -> Int -> Int -> IO Int
readAt# h@(Handle# _ state _ _) (Ptr p) at n = do
  d <- get# state 0
  if d == 0 then hFlush stdout else return ()
  checked# h "hGetBuf" (\world -> readMemory# d p at n)
writeAt# :: Handle -> Ptr a -> Int -> Int -> IO ()
writeAt# h@(Handle# _ state _ _) (Ptr p) at n = do
  d <- get# state 0
  if d == 2 then hFlush stdout else return ()
  checked# h "hPutBuf" (\world -> writeMemory# d p at n) >> return ()
fillReadBuffer :: Handle -> Buffer Word8 -> IO (Int, Buffer Word8)
fillReadBuffer h b = do
  n <- withBuffer b (\p -> readAt# h p (bufR b) (bufferAvailable b))
  return (n, b { bufR = bufR b + n })
flushWriteBuffer, flushCharReadBuffer :: Handle__ -> IO ()
flushWriteBuffer Handle__{..} = do
  b <- readIORef haByteBuffer
  withBuffer b (\p -> writeAt# haDevice p (bufL b) (bufferElems b))
  writeIORef haByteBuffer b { bufL = 0, bufR = 0 }
flushCharReadBuffer h_@Handle__{..} = readIORef haByteBuffer >>= putBack h_ >>= writeIORef haByteBuffer

-- Characters for a buffer that has none, or only one that began the end of a line.
readTextDevice :: Handle__ -> CharBuffer -> IO CharBuffer
readTextDevice h_@Handle__{..} chars = do
  b <- readIORef haByteBuffer
  if isEmptyBuffer b then more b else decode b
  where
    more b = do  -- The bytes of characters that are in `chars` stay, as those may go back.
      before <- kept (bufL chars) 0
      slid <- slideContents b { bufL = bufL b - before }
      (n, new) <- fillReadBuffer haDevice slid
      if n == 0 then (if isEmptyBuffer new { bufL = before } then writeIORef haByteBuffer new { bufL = before } >> ioe_EOF else wrong new before)
        else decode new { bufL = before }
    kept i n | i == bufR chars = return n
             | otherwise = readCharBuf (bufRaw chars) i >>= \(c, j) -> kept j (n + size haCodec c)
    wrong b at = readWord8Buf (bufRaw b) at >>= \x -> ioError (IOError Nothing InvalidArgument ""
      ("cannot decode byte sequence starting from " ++ show x) Nothing Nothing)
    decode b = do
      (next, count) <- withBuffer b (\p -> withBuffer chars (\q -> go p q (bufL b) (bufR chars)))
      if count > bufR chars then writeIORef haByteBuffer b { bufL = next } >> return chars { bufR = count }
        else if bufR b - next >= 4 then wrong b next else more b { bufL = next }
      where
        go :: Ptr Word8 -> Ptr Char -> Int -> Int -> IO (Int, Int)
        go !p !q !i !j
          | i >= bufR b || j >= bufSize chars = return (i, j)
          | otherwise = peekElemOff p i >>= \x -> let !n = fromIntegral x :: Int in
              if n < 128 then pokeElemOff q j (chr n) >> go p q (i + 1) (j + 1)
              else case haCodec of
                Nothing -> pokeElemOff q j (chr n) >> go p q (i + 1) (j + 1)
                Just _ | n < 194 || n > 244 -> wrong' i j
                       | i + length > bufR b -> return (i, j)
                       | c < 0 -> wrong' i j
                       | otherwise -> pokeElemOff q j (chr c) >> go p q (i + length) (j + 1)
                  where length = if n < 224 then 2 else if n < 240 then 3 else 4
                        !c = case bufRaw b of ForeignPtr a _ -> decodedAt# a i n length
          where wrong' i j = if j > bufR chars then return (i, j) else wrong b i
decodedAt# :: Addr# -> Int -> Int -> Int -> Int
decodedAt# a i n length = check (go 1 (if length == 2 then n - 192 else if length == 3 then n - 224 else n - 240)) where
  go k c | k == length = c
         | otherwise = let !x = fromIntegral (indexWord8OffAddr# a (i + k)) :: Int in if x >= 128 && x < 192 then go (k + 1) (c * 64 + x - 128) else -1
  check c | c < 0 = -1
          | length == 3 = if c < 2048 || c >= 55296 && c < 57344 then -1 else c
          | length == 4 = if c < 65536 || c > 1114111 then -1 else c
          | otherwise = c
hClose_help :: Handle__ -> IO (Handle__, Maybe SomeException)
hClose_help h_ = do
  readIORef (haByteBuffer h_) >>= \b -> writeIORef (haByteBuffer h_) b { bufL = 0, bufR = 0 }
  readIORef (haCharBuffer h_) >>= \b -> writeIORef (haCharBuffer h_) b { bufL = 0, bufR = 0 }
  hClose (haDevice h_)
  return (h_ { haType = ClosedHandle }, Nothing)
-- Write characters, and give their buffer back or keep it for later.
commitBuffer' :: RawCharBuffer -> Int -> Int -> Bool -> Bool -> Handle__ -> IO CharBuffer
commitBuffer' raw sz count flush release h_@Handle__{..} = do
  withRawBuffer raw (\q -> encode q 0)
  if flush || (case haBufferMode of { BlockBuffering _ -> False; _ -> True }) then flushWriteBuffer h_ else return ()
  if release then modifyIORef haBuffers (BufferListCons raw) else return ()
  return (emptyBuffer raw sz WriteBuffer)
  where
    encode :: Ptr Char -> Int -> IO ()
    encode q i | i >= count = return ()
               | otherwise = do
      b <- readIORef haByteBuffer
      b' <- if bufferAvailable b < 4 then flushWriteBuffer h_ >> readIORef haByteBuffer else return b
      (next, end) <- withBuffer b' (\p -> fill p i (bufR b') (bufSize b' - 4))
      writeIORef haByteBuffer b' { bufR = end }
      encode q next
      where
        fill :: Ptr Word8 -> Int -> Int -> Int -> IO (Int, Int)
        fill !p !k !j !limit
          | k >= count || j > limit = return (k, j)
          | otherwise = peekElemOff q k >>= \c -> let !n = ord c in case haCodec of
              Just _ | n >= 65536 -> put j (240 + shiftR n 18) >> low (j + 1) n 12 >> low (j + 2) n 6 >> low (j + 3) n 0 >> fill p (k + 1) (j + 4) limit
                     | n >= 2048 -> put j (224 + shiftR n 12) >> low (j + 1) n 6 >> low (j + 2) n 0 >> fill p (k + 1) (j + 3) limit
                     | n >= 128 -> put j (192 + shiftR n 6) >> low (j + 1) n 0 >> fill p (k + 1) (j + 2) limit
              _ -> put j n >> fill p (k + 1) (j + 1) limit
          where put at x = pokeElemOff p at (fromIntegral (x :: Int))
                low at x s = put at (128 + (shiftR x s .&. 63))

-- Blocks of memory.
hPutBuf :: Handle -> Ptr a -> Int -> IO ()
hPutBuf h@(Handle# _ state _ _) p n = do
  writing# "hPutBuf" h
  mode <- get# state 5
  used <- get# state 3
  if n < 0 then illegal h "hPutBuf" n else return ()
  if used + n < 8192
    then withForeignPtr (block# h) (\b -> copyBytes (plusPtr b used) (castPtr p) n) >> set# state 3 (used + n)
    else hFlush h >> writeAt# h p 0 n
  if mode < 2 then hFlush h else return ()
hPutBufNonBlocking :: Handle -> Ptr a -> Int -> IO Int
hPutBufNonBlocking h p n = hPutBuf h p n >> return n
illegal :: Handle -> String -> Int -> IO a
illegal h what n = ioError (handleError# h InvalidArgument what ("illegal buffer size " ++ showsPrec 9 n ""))
-- All of n bytes, or as many as there are at once.
hGetBuf, hGetBufSome, hGetBufNonBlocking :: Handle -> Ptr a -> Int -> IO Int
hGetBuf h p n = using# True "hGetBuf" h >> if n < 0 then illegal h "hGetBuf" n else taken h p n >>= go where
  go done | done == n = return done
          | otherwise = readAt# h p done (n - done) >>= \k -> if k == 0 then return done else go (done + k)
hGetBufSome h p n = using# True "hGetBufSome" h >> if n < 0 then illegal h "hGetBufSome" n else taken h p n >>= \k ->
  if k > 0 || n == 0 then return k else readAt# h p 0 n
hGetBufNonBlocking = hGetBufSome
-- Bytes that are in the block already.
taken :: Handle -> Ptr a -> Int -> IO Int
taken h@(Handle# _ state _ _) p n = do
  next <- get# state 1
  end <- get# state 2
  let k = min n (end - next)
  if k > 0 then withForeignPtr (block# h) (\b -> copyBytes (castPtr p) (plusPtr b next) k) >> set# state 1 (next + k) else return ()
  return k

-- Places in a file.
data SeekMode = AbsoluteSeek | RelativeSeek | SeekFromEnd deriving (Eq, Ord, Enum, Read, Show)
moved# :: String -> Handle -> Int -> Int -> IO Int
moved# what h@(Handle# _ state _ _) n from = get# state 0 >>= \d -> checked# h what (\world -> seek# d n from)
hSeek :: Handle -> SeekMode -> Integer -> IO ()
hSeek h@(Handle# _ state _ _) mode n = do
  using'# "hSeek" h
  hFlushAll# h
  next <- get# state 1
  end <- get# state 2
  _ <- moved# "hSeek" h (fromInteger n - (if mode == RelativeSeek then end - next else 0)) (fromEnum mode)
  set# state 1 0 >> set# state 2 0
hTell, hFileSize :: Handle -> IO Integer
hTell h@(Handle# _ state _ _) = do
  using'# "hTell" h
  hFlushAll# h
  next <- get# state 1
  end <- get# state 2
  at <- moved# "hTell" h 0 1
  return (toInteger (at - (end - next)))
hFileSize h = do
  using'# "hFileSize" h
  hFlushAll# h
  at <- moved# "hFileSize" h 0 1 `catch` \e -> ioError (e :: IOException) { ioe_type = InappropriateType, ioe_description = "not a regular file" }
  size <- moved# "hFileSize" h 0 2
  _ <- moved# "hFileSize" h at 0
  return (toInteger size)
use :: Handle -> IO Int
use (Handle# _ state _ _) = get# state 4
hIsOpen, hIsClosed, hIsReadable, hIsWritable, hIsSeekable, hIsTerminalDevice, hGetEcho, hReady :: Handle -> IO Bool
hIsOpen h = fmap (> 1) (use h)
hIsClosed h = fmap (== 0) (use h)
hIsReadable h = using'# "hIsReadable" h >> fmap (\n -> n == 2 || n == 5) (use h)
hIsWritable h = using'# "hIsWritable" h >> fmap (> 2) (use h)
hIsSeekable h = using'# "hIsSeekable" h >> fmap (either (const False . (id :: IOException -> IOException)) (const True)) (try (moved# "hIsSeekable" h 0 1))
hIsTerminalDevice _ = return False
hGetEcho _ = return False
hReady h = fmap not (hIsEOF h)
hWaitForInput :: Handle -> Int -> IO Bool
hWaitForInput h _ = hReady h
hShow :: Handle -> IO String
hShow h@(Handle# name _ _ _) = return (show h)
hSetNewlineMode :: Handle -> NewlineMode -> IO ()
hSetNewlineMode h@(Handle# _ state _ _) (NewlineMode i o) = using'# "hSetNewlineMode" h >> set# state 7 (fromEnum (i == CRLF)) >>
  set# state 8 (fromEnum (o == CRLF))
hSetEncoding :: Handle -> TextEncoding -> IO ()
hSetEncoding h@(Handle# _ state _ _) e = using'# "hSetEncoding" h >> hFlushAll# h >> set# state 6 (bytes# e)
hGetEncoding :: Handle -> IO (Maybe TextEncoding)
hGetEncoding h@(Handle# _ state _ _) = using'# "hGetEncoding" h >> fmap (\n -> if n == 0 then Just utf8 else Nothing) (get# state 6)
'''

ENCODED = r'''
{-# LANGUAGE MagicHash #-}
module GHC.Foreign where
import Foreign.C.String (CString, CStringLen)
import qualified Foreign.C.String as C
import Pcc.Handle (TextEncoding(..))
chosen :: TextEncoding -> a -> a -> a
chosen e wide single = if bytes# e == 0 then wide else single
peekCString :: TextEncoding -> CString -> IO String
peekCString e = chosen e C.peekCString C.peekCAString
peekCStringLen :: TextEncoding -> CStringLen -> IO String
peekCStringLen e = chosen e C.peekCStringLen C.peekCAStringLen
newCString :: TextEncoding -> String -> IO CString
newCString e = chosen e C.newCString C.newCAString
newCStringLen :: TextEncoding -> String -> IO CStringLen
newCStringLen e = chosen e C.newCStringLen C.newCAStringLen
withCString :: TextEncoding -> String -> (CString -> IO a) -> IO a
withCString e = chosen e C.withCString C.withCAString
withCStringLen :: TextEncoding -> String -> (CStringLen -> IO a) -> IO a
withCStringLen e = chosen e C.withCStringLen C.withCAStringLen
'''


def _part(name, exports, more=""):
    return f"module {name} ({exports}) where\nimport Pcc.Base\nimport Pcc.Handle\n{more}"


IO_MODULES = {
    "GHC.IO.Exception": EXCEPTION, "System.IO.Error": ERROR, "GHC.IO.Buffer": BUFFER, "Pcc.Handle": HANDLE,
    "GHC.IO.Handle.Types": _part("GHC.IO.Handle.Types", """Handle, Handle__(..), HandleType(..), BufferMode(..), BufferList(..),
  Newline(..), NewlineMode(..), nativeNewline, universalNewlineMode, noNewlineTranslation, nativeNewlineMode"""),
    "GHC.IO.Handle.Internals": _part("GHC.IO.Handle.Internals", """withHandle, withHandle_, wantReadableHandle, wantReadableHandle_,
  wantWritableHandle, flushCharReadBuffer, flushWriteBuffer, readTextDevice, ioe_EOF, augmentIOError, hClose_help"""),
    "GHC.IO.Handle.Text": _part("GHC.IO.Handle.Text", """hGetChar, hGetLine, hGetContents, hGetContents', hPutChar, hPutStr,
  commitBuffer', hGetBuf, hGetBufSome, hGetBufNonBlocking, hPutBuf, hPutBufNonBlocking, hWaitForInput"""),
    "GHC.IO.BufferedIO": _part("GHC.IO.BufferedIO", "fillReadBuffer"),
    "GHC.IO.Encoding": _part("GHC.IO.Encoding", """TextEncoding, textEncodingName, utf8, latin1, char8, mkTextEncoding, getLocaleEncoding,
  getFileSystemEncoding, getForeignEncoding, setLocaleEncoding, setFileSystemEncoding, setForeignEncoding""", """
getLocaleEncoding, getFileSystemEncoding, getForeignEncoding :: IO TextEncoding
getLocaleEncoding = return utf8
getFileSystemEncoding = return utf8
getForeignEncoding = return utf8
setLocaleEncoding, setFileSystemEncoding, setForeignEncoding :: TextEncoding -> IO ()
setLocaleEncoding _ = return ()
setFileSystemEncoding _ = return ()
setForeignEncoding _ = return ()
"""),
    "GHC.Foreign": ENCODED, "GHC.IO.StdHandles": _part("GHC.IO.StdHandles", "stdin, stdout, stderr, openFile, openBinaryFile, withFile, withBinaryFile"),
    "GHC.IO.IOMode": _part("GHC.IO.IOMode", "IOMode(..)"),
    "GHC.IO.Handle": _part("GHC.IO.Handle", """Handle, BufferMode(..), hGetBuffering, hSetBuffering, hSetBinaryMode, hSetEcho,
  hClose, hFlush, hIsEOF, hLookAhead, hGetChar, hGetLine, hGetContents, hGetContents', hPutChar, hPutStr, hGetBuf, hGetBufSome,
  hGetBufNonBlocking, hPutBuf, hPutBufNonBlocking, SeekMode(..), hSeek, hTell, hFileSize, hIsOpen, hIsClosed, hIsReadable,
  hIsWritable, hIsSeekable, hIsTerminalDevice, hGetEcho, hReady, hWaitForInput, hShow, Newline(..), NewlineMode(..),
  hSetNewlineMode, nativeNewline, noNewlineTranslation, universalNewlineMode, nativeNewlineMode, TextEncoding, hSetEncoding,
  hGetEncoding, utf8, latin1, char8, localeEncoding, mkTextEncoding"""),
}
