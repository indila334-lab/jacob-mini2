"""Generate private host-side synthetic fixtures for TestKeywordReference."""
from pathlib import Path
import argparse
import hashlib
import json
import numpy as np
from scipy import signal
import torch
from evaluate import read_net, score
from train import extract, normalise, T, raw


def fixtures(samples, out, model):
    torch.set_num_threads(1)
    net = read_net(model)
    out.mkdir(exist_ok=True, parents=True)
    records = []
    for mode in ("normal", "room", "quiet"):
        rng = np.random.default_rng(7466)
        for name in ("irina", "ruslan", "extra8", "extra9"):
            for label in ("pos", "neg"):
                for p in sorted(samples.glob(f"{name}-{label}-*.s16")):
                    x = raw(p)
                    if mode == "room":
                        echo = np.zeros(4200)
                        d = rng.integers(50, len(echo), 120)
                        echo[d] = rng.normal(size=len(d)) * np.exp(-d/1800)*.20
                        echo[0] = 1.
                        x = signal.fftconvolve(x, echo)
                        x += rng.normal(scale=x.std()*.16, size=x.shape)
                    if mode == "quiet":
                        x = np.rint(x*(60/max(abs(x)))) / 32768
                    left = 15360+int(rng.integers(960))
                    pcm = np.pad(x, (left, 17600))
                    pcm = np.pad(pcm, (0, (-len(pcm))%960))
                    pcm = np.clip(np.rint(pcm*32768), -32768, 32767).astype("<i2")
                    # stream adds an additional tail of zeros, so pass the exact data
                    # through the explicit reference convolution instead.
                    spectrum = extract(torch.tensor(pcm.astype("float32") / 32768))
                    windows = spectrum.unfold(0, T, 3).transpose(1,2)
                    scores = net(normalise(windows).transpose(1,2)).flatten().numpy()
                    scores[windows.amax((1,2)).numpy() == 0] = -1000
                    dst = out / (mode+"-"+p.name)
                    dst.write_bytes(pcm.tobytes())
                    records.append({"name": dst.name, "positive": label=="pos", "mode":mode,
                                    "score":score(scores, 2)})
    body = json.dumps(records,indent=2).encode()
    (out/"reference.json").write_bytes(body)
    print("records",len(records),"SHA-256",hashlib.sha256(body).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default=Path("jacob.f32"), type=Path)
    parser.add_argument("--samples", default=Path("samples"), type=Path)
    parser.add_argument("--out", default=Path("reference"), type=Path)
    args = parser.parse_args()
    with torch.inference_mode():
        fixtures(args.samples, args.out, args.model)
