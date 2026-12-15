"""Measure utterance-level wake decisions, including windows crossing a boundary."""
import argparse
from pathlib import Path
import numpy as np
from scipy import signal
import torch
from torch import nn
from train import T, WIDTH, HOP, N, raw, extract, normalise, model


def read_net(path):
    v = np.fromfile(path, dtype="<f4")
    net = model()
    offset = 0
    for i in [0, 3, 6, 11, 13]:
        if i < 10:
            net[i+1] = nn.Identity()
        for p in (net[i].weight, net[i].bias):
            n = p.numel()
            p.data.copy_(torch.from_numpy(v[offset:offset+n].reshape(tuple(p.shape))))
            offset += n
    if offset != v.size:
        raise ValueError("model layout")
    return net.eval()


def stream(net, x, left=16000):
    audio = torch.from_numpy(np.pad(x, (left, 17600)).astype("float32"))
    spec = extract(audio)
    # First spectrum ends on sample 512, then every 320 samples.
    windows = spec.unfold(0, T, 3).transpose(1,2)
    return net(normalise(windows).transpose(1,2)).flatten().detach().numpy()


def score(values, k):
    return float(np.max(np.min(np.lib.stride_tricks.sliding_window_view(values,k),axis=1)))


def test(net, path, voices, mode, k):
    records = []
    rng = np.random.default_rng(7466)
    for name in voices:
        for label in ["pos", "neg"]:
            pairs = []
            for p in sorted(path.glob(f"{name}-{label}-*.s16")):
                x = raw(p)
                if mode == "room":
                    echo = np.zeros(4200)
                    d = rng.integers(50,len(echo),120)
                    echo[d] = rng.normal(size=len(d)) * np.exp(-d/1800)*.20
                    echo[0] = 1.
                    x = signal.fftconvolve(x,echo)
                    x += rng.normal(scale=x.std()*.16,size=x.shape)
                if mode == "quiet":
                    x = np.rint(x*(60/max(abs(x)))) / 32768
                scores = stream(net, x, 15360+int(rng.integers(960)))
                pairs.append((round(score(scores,k),3),p.stem))
            pairs.sort()
            print(name, label, mode, len(pairs), "min quartiles max",
                  np.round(np.percentile([v for v,_ in pairs],[0,10,50,90,100]),2))
            print("  edge:", *(pairs[:5] if label=="pos" else pairs[-5:]))
            records.extend((label,v) for v,_ in pairs)
    for threshold in [-1,0,1,2,3,4,5,6,7,8]:
        print(mode, threshold, *[sum(v>threshold for t,v in records if t==label)
                                  for label in ("pos","neg")], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default=Path("jacob.f32"), type=Path)
    parser.add_argument("--samples", default=Path("samples"), type=Path)
    parser.add_argument("--voices", nargs="+", default=["irina","ruslan"])
    parser.add_argument("--mode", nargs="+", default=["normal","quiet","room"])
    parser.add_argument("--k", default=2, type=int)
    args = parser.parse_args()
    torch.set_num_threads(1)
    net = read_net(args.model)
    with torch.inference_mode():
        for mode in args.mode:
            test(net, args.samples, args.voices, mode, args.k)
