"""Train a small Russian keyword classifier on synthetic speech only, on a host."""
import argparse
import hashlib
from pathlib import Path
import numpy as np
from scipy import signal
import torch
from torch import nn
import torch.nn.functional as F

# 32 ms window, new spectrum every 20 ms, 48 spectra. No microphone level gate.
N, HOP, T, BANDS = 512, 320, 48, 24
WIDTH = N + HOP * (T - 1)
FLOOR = 1.e-6
SEED = 24128


def filters():
    points = 700 * (np.exp(np.linspace(np.log1p(80/700), np.log1p(7400/700), BANDS+2))-1)
    f = np.arange(N//2+1) * (16000/N)
    def triangle(a, b, c):
        return np.maximum(0, np.minimum((f-a)/(b-a), (c-f)/(c-b)))
    return np.stack([triangle(*points[i:i+3]) for i in range(BANDS)], 1).astype("float32")


WEIGHTS = torch.tensor(filters())
WINDOW = torch.hann_window(N, periodic=False)


def extract(x):
    y = x.unfold(-1, N, HOP)
    y = (y - y.mean(-1, keepdim=True)) * WINDOW
    return (torch.fft.rfft(y).abs().square()) @ WEIGHTS


def normalise(mel):
    # Log energy ratio to the maximum in this *window*. No absolute energy cutoff.
    power = mel.amax((1, 2), keepdim=True).clamp(min=1.e-25)
    return (mel / power).clamp(min=FLOOR, max=1.).log().mul(.25).add(2.)


def model():
    return nn.Sequential(
        nn.Conv1d(BANDS, 24, 5, 2, 2), nn.BatchNorm1d(24), nn.ReLU(),
        nn.Conv1d(24, 32, 5, 2, 2), nn.BatchNorm1d(32), nn.ReLU(),
        nn.Conv1d(32, 32, 3, 2, 1), nn.BatchNorm1d(32), nn.ReLU(),
        nn.Flatten(), nn.Dropout(.18), nn.Linear(6*32, 32), nn.ReLU(), nn.Linear(32, 1))


def raw(path):
    return np.fromfile(path, dtype="<i2").astype("float32") / 32768


def trimmed(path):
    v = raw(path)
    # Trim synthetic training silences. Not part of runtime recognition.
    mask = np.flatnonzero(abs(v) > max(abs(v))*.025)
    return v[max(mask[0]-400, 0):mask[-1]+500]


def augment(folder, copies, rng):
    audio, labels = [], []
    def place(x, pos=False):
        a = rng.uniform(.75, 1.27) if pos else rng.uniform(.63, 1.45)
        if pos:
            a = min(a, (WIDTH-320) / len(x))
        v = np.interp(np.arange(int(len(x)*a))/a, np.arange(len(x)), x)
        # Echoes, attenuation, random filters, additive coloured or white noise.
        if rng.random() < .85:
            taps = np.zeros(4000)
            delays = rng.integers(45, len(taps), 100)
            taps[delays] = rng.standard_normal(len(delays)) * np.exp(-delays/rng.uniform(450, 3200)) * .19
            taps[0] = 1.
            v = signal.fftconvolve(v, taps)[:len(v)+rng.integers(0, 1300)]
        last = WIDTH - len(v)
        if pos:
            start = last - rng.integers(-50, 3500)
        else:
            start = rng.integers(min(0, last)-len(v)//2, max(0, last)+len(v)//2)
        x = np.zeros(WIDTH)
        i, j = max(0, start), min(WIDTH, start+len(v))
        if i < j:
            x[i:j] = v[i-start:j-start]
        noise = rng.standard_normal(WIDTH)
        if rng.random() < .55:
            noise = signal.lfilter([1], [1, rng.uniform(-.998, -.3)], noise)
        snr = rng.uniform(7, 45) if rng.random() < .78 else 180
        if not pos and rng.random() < .2:
            noise[:rng.integers(0, WIDTH)] = 0
        x += noise * (x.std()+.00001) / max(1.e-6, noise.std()) * 10**(-snr/20)
        if rng.random() < .72:
            x = signal.lfilter([1, rng.uniform(-.96, .7)], [1, rng.uniform(-.9, .45)], x)
        return x.astype("float32")
    for mode, mul in (("pos", 3), ("neg", 1)):
        for path in sorted(folder.glob("*-"+mode+"-*.s16")):
            if not path.name.startswith(("denis-", "dmitri-", "synthetic")):
                continue
            v = trimmed(path)
            # Include overlapping fragments which the sliding detector sees near sentence boundaries.
            repeats = 3 if mode == "neg" and not path.name.startswith("synthetic") else 1
            for _ in range(mul*(copies if path.name.startswith("synthetic") else 2*copies)+repeats):
                audio.append(place(v, mode == "pos"))
                labels.append(int(mode == "pos"))
        print(mode, len(labels), flush=True)
    # Include continuous speech windows with no gap.
    corpus = [trimmed(p) for p in sorted(folder.glob("*-neg-*.s16"))
              if p.name.startswith(("denis-", "dmitri-", "synthetic"))]
    for _ in range(copies * 350):
        idx = rng.integers(0, len(corpus), size=3)
        v = np.concatenate([corpus[i] for i in idx])
        audio.append(place(v))
        labels.append(0)
    for i in range(copies * 70):
        # Hum, noise, silence, simple electronic tones.
        v = np.zeros(WIDTH)
        t = np.arange(WIDTH)/16000.
        for _ in range(i % 5):
            f = rng.uniform(70., 2200.)
            v += np.sin(2*np.pi*f*t) * np.sin(np.pi*t*rng.uniform(0., 12.))**2
        audio.append(place(v) if i else v.astype("float32"))
        labels.append(0)
    return torch.cat([extract(torch.from_numpy(np.stack(audio[i:i+128])))
                      for i in range(0, len(audio), 128)]), torch.tensor(labels).float()


def export(net, output):
    net.eval()
    weights = []
    for i in [0, 3, 6, 11, 13]:
        layer = net[i]
        if i < 10:
            layer = torch.nn.utils.fusion.fuse_conv_bn_eval(layer, net[i+1])
        weights += [layer.weight.detach().numpy().ravel(), layer.bias.detach().numpy()]
    data = np.concatenate(weights).astype("<f4").tobytes()
    output.write_bytes(data)
    print("model", len(data), hashlib.sha256(data).hexdigest(), flush=True)


def train(args):
    torch.manual_seed(SEED)
    torch.set_num_threads(3)
    rng = np.random.default_rng(SEED)
    net = model()
    mel, labels = augment(args.samples, args.copies, rng)
    if labels.min() == labels.max():
        raise ValueError("need synthetic positives and negatives")
    opt = torch.optim.AdamW(net.parameters(), lr=.0025, weight_decay=.006)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, args.epochs)
    for epoch in range(args.epochs):
        net.train()
        losses = []
        correct = 0
        for items in torch.randperm(len(labels)).split(128):
            batch = len(items)
            x, y = mel[items], labels[items]
            # Change formant scaling and tempo independently of the fundamental.
            theta = torch.zeros(batch, 2, 3)
            theta[:, 0, 0] = torch.empty(batch).uniform_(.82, 1.24)
            theta[:, 1, 1] = torch.empty(batch).uniform_(.81, 1.2)
            theta[:, 0, 2] = .36 * (theta[:, 0, 0]-1)
            theta[:, 1, 2] = .25 * (1-theta[:, 1, 1])
            grid = F.affine_grid(theta, (batch, 1, T, BANDS), align_corners=True)
            x = F.grid_sample(x[:, None], grid, padding_mode="border", align_corners=True)[:,0]
            x = normalise(x)
            x += F.interpolate(.35*torch.randn(batch,1,6), size=BANDS, mode="linear")
            x += .08 * torch.randn_like(x)
            # Simulate different room noise floors at the edge of a phrase.
            for j in range(2):
                start = torch.randint(BANDS-2, (batch,))
                x[torch.arange(batch),:,start] = x[torch.arange(batch),:,start] * .6
            opt.zero_grad()
            logits = net(x.transpose(1,2)).flatten()
            loss = F.binary_cross_entropy_with_logits(logits, y)
            loss.backward()
            opt.step()
            losses.append(loss.item())
            correct += ((logits>0) == y.bool()).sum().item()
        sched.step()
        if (epoch+1)%6 == 0:
            print(epoch+1, np.mean(losses), correct / len(labels), flush=True)
            export(net, args.out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=Path, default=Path("samples"))
    parser.add_argument("--out", type=Path, default=Path("jacob.f32"))
    parser.add_argument("--epochs", type=int, default=42)
    parser.add_argument("--copies", type=int, default=9)
    train(parser.parse_args())
