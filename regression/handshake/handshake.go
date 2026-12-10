package handshake

// Original local-pipe functions from the 2026-12-10 V2 connector.
// This extract operates exclusively on caller-supplied files; no device access.
import ("context"; "errors"; "io"; "os"; "time")

func autoPipeReadFull(ctx context.Context,f *os.File,b []byte)(int,error){
 n:=0
 defer f.SetReadDeadline(time.Time{})
 for n<len(b){
  if e:=ctx.Err();e!=nil{return n,e}
  d:=time.Now().Add(50*time.Millisecond)
  if end,ok:=ctx.Deadline();ok&&end.Before(d){d=end}
  if e:=f.SetReadDeadline(d);e!=nil{return n,e}
  k,e:=f.Read(b[n:]);n+=k
  if e2:=ctx.Err();e2!=nil{return n,e2}
  if n==len(b){return n,nil}
  if errors.Is(e,os.ErrDeadlineExceeded){continue}
  if e==io.EOF&&n>0{return n,io.ErrUnexpectedEOF}
  if e!=nil{return n,e}
  if k==0{return n,io.ErrNoProgress}
 }
 return n,nil
}

const autoSourceReceipt="JACOB_SOURCE_RELEASED_V1\n"
func autoRequestSourceRelease(ctx context.Context,control,receipt *os.File)error{
 c,cancel:=context.WithTimeout(ctx,3*time.Second);defer cancel()
 if e:=c.Err();e!=nil{return e}
 deadline,_:=c.Deadline()
 if e:=control.SetWriteDeadline(deadline);e!=nil{return e}
 n,e:=control.Write([]byte{'S'})
 if e!=nil{return e};if n!=1{return io.ErrShortWrite}
 b:=make([]byte,len(autoSourceReceipt))
 if _,e=autoPipeReadFull(c,receipt,b);e!=nil{return e}
 if string(b)!=autoSourceReceipt{return errors.New("source receipt mismatch")}
 // Reject extra bytes; require the source's receipt pipe to be closed.
 var tail [1]byte
 n,e=autoPipeReadFull(c,receipt,tail[:])
 if n!=0||e!=io.EOF{return errors.New("source receipt not finalized")}
 return c.Err()
}
