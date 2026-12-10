package handshake

import (
 "context"
 "io"
 "os"
 "strings"
 "testing"
 "time"
)

// Each test creates and owns its two local anonymous pipes.
func exchange(t *testing.T, data string, holdOpen bool, deadline time.Duration) error {
 t.Helper()
 controlRead,controlWrite,e:=os.Pipe()
 if e!=nil{t.Fatal(e)}
 defer controlRead.Close();defer controlWrite.Close()
 receiptRead,receiptWrite,e:=os.Pipe()
 if e!=nil{t.Fatal(e)}
 defer receiptRead.Close();defer receiptWrite.Close()
 ctx,cancel:=context.WithTimeout(context.Background(),deadline)
 defer cancel()
 done:=make(chan error,1)
 go func(){
  var b [1]byte
  _,err:=io.ReadFull(controlRead,b[:])
  if err==nil && b[0]!='S'{err=io.ErrUnexpectedEOF}
  if err==nil{_,err=receiptWrite.Write([]byte(data))}
  if holdOpen{<-ctx.Done()}
  _=receiptWrite.Close()
  done<-err
 }()
 err:=autoRequestSourceRelease(ctx,controlWrite,receiptRead)
 cancel()
 _=controlWrite.Close()
 _=receiptRead.Close()
 select{case <-done:case <-time.After(time.Second):t.Fatal("fixture failed to finish")}
 return err
}
func TestExactReceiptAndEOF(t *testing.T){
 if e:=exchange(t,autoSourceReceipt,false,time.Second);e!=nil{t.Fatal(e)}
}
func TestWrongReceiptRejected(t *testing.T){
 if e:=exchange(t,strings.Repeat("X",len(autoSourceReceipt)),false,time.Second);e==nil{t.Fatal("wrong receipt accepted")}
}
func TestTruncatedReceiptRejected(t *testing.T){
 if e:=exchange(t,autoSourceReceipt[:4],false,time.Second);e==nil{t.Fatal("truncated receipt accepted")}
}
func TestTrailingByteRejected(t *testing.T){
 if e:=exchange(t,autoSourceReceipt+"X",false,time.Second);e==nil{t.Fatal("trailing byte accepted")}
}
func TestOpenReceiptRejected(t *testing.T){
 if e:=exchange(t,autoSourceReceipt,true,200*time.Millisecond);e==nil{t.Fatal("unclosed receipt accepted")}
}
func TestCancelledContext(t *testing.T){
 ctx,cancel:=context.WithCancel(context.Background());cancel()
 if e:=autoRequestSourceRelease(ctx,nil,nil);e!=context.Canceled{t.Fatalf("expected canceled, got %v",e)}
}
