"""Stress the local detector with continuous synthetic speech and coloured noise."""
from pathlib import Path
import numpy as np
from scipy import signal
import torch
from evaluate import read_net
from train import T, extract, normalise, raw
import sys
torch.set_num_threads(2)
net = read_net(Path(sys.argv[1]))
rng = np.random.default_rng(744)
def screen(values,k):
    paired = np.min(np.lib.stride_tricks.sliding_window_view(values,k),axis=1)
    print("  sustained windows",k,"peak",round(max(paired),2),"separate crossings",
          [(threshold, int(np.count_nonzero(np.diff(np.r_[False,paired>threshold].astype(int))==1)))
           for threshold in (2,3,4,5,6)])
def process(x):
    spectrum = extract(torch.tensor(x.astype("float32")))
    v = spectrum.unfold(0,T,3).transpose(1,2)
    values=torch.cat([net(normalise(b).transpose(1,2)).flatten() for b in v.split(128)]).numpy()
    values[v.amax((1,2)).numpy()==0]=-1000
    return values
with torch.inference_mode():
    negatives=[raw(p) for p in sorted(Path('samples').glob('*-neg-*.s16'))
               if p.name.startswith(('irina-','ruslan-','extra8-','extra9-'))]
    for mode in ('noise','talk','mixture'):
        values=[]
        seconds=0
        for i in range(10):
            if mode=='noise':
                x=rng.normal(size=16000*60)
                x=signal.lfilter([1],[1,-.999+.18*i],x)
            else:
                x=np.concatenate([negatives[j] for j in rng.integers(len(negatives),size=90)])
                if mode=='mixture':
                    x=x+.38*np.roll(x,44000)+rng.normal(size=x.size)*x.std()*.18
            values.extend(process(x))
            seconds+=len(x)/16000
        print(mode,len(values),round(seconds,2),"seconds")
        for k in (2,3,4):
            screen(np.asarray(values),k)
