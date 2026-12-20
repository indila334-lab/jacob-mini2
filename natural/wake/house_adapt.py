"""Adapt the original keyword model on additional synthetic utterances only.
Run in the offline training directory described in wake/README.md. Never load
a reference/evaluation clip as training material. Write to a separate file.
"""
import argparse
from pathlib import Path
import random

import numpy as np
from scipy import signal
import torch
from torch.nn import functional as F

from synthesize import synthesizer, POS, NEAR, TEST
from train import augment, normalise, BANDS, T
from evaluate import read_net


def extra_clips(folder):
    rng = random.Random(81253)
    for name in ('irina', 'ruslan'):
        tts = synthesizer(Path('models') / f'vits-piper-ru_RU-{name}-medium-int8')
        phrases = [s for s in NEAR if s not in TEST]
        rng.shuffle(phrases)
        for label, words in [('pos', POS * 12), ('neg', phrases[:185])]:
            for i, phrase in enumerate(words):
                target = folder / f'synthetic-{name}-{label}-{i:03}.s16'
                pace = rng.uniform(.72, 1.33)
                if target.exists():
                    continue
                audio = tts.generate(phrase, 0, pace)
                assert audio.sample_rate == 22050
                x = signal.resample_poly(np.asarray(audio.samples, np.float32), 320, 441)
                target.write_bytes((np.clip(x, -.99, .99)*30000).astype('<i2').tobytes())
        print(name, flush=True)


def similar(folder):
    # Synthetic near misses. Some *phrases* also occur in the development
    # corpus. Never train on its actual clips. Report a separate stress test.
    words = ("Дай код", "Дай-ка посмотреть", "Джейк", "Джек", "Жека", "Джейсон", "Дай кофе",
             "Дай-ка", "Чей кот?", "Джип", "Дай карту", "День какой?", "Чайку?", "Женя",
             "Дядька", "Где кот?", "Джей", "Эй, кто там?", "Шейка", "Дай-ка мне")
    rng = random.Random(4652)
    for name in ('irina', 'ruslan'):
        tts = synthesizer(Path('models') / f'vits-piper-ru_RU-{name}-medium-int8')
        for i, phrase in enumerate(words * 4):
            target = folder / f'synthetic-near-{name}-neg-{i:03}.s16'
            pace = rng.uniform(.72, 1.33)
            if target.exists():
                continue
            audio = tts.generate(phrase, 0, pace)
            x = signal.resample_poly(np.asarray(audio.samples, np.float32), 320, 441)
            target.write_bytes((np.clip(x, -.99, .99)*30000).astype('<i2').tobytes())


def fit(base, folder, out):
    torch.manual_seed(81253)
    torch.set_num_threads(3)
    rng = np.random.default_rng(81253)
    net = read_net(base)
    mel, labels = augment(folder, 3, rng)
    # Hard negatives include intact syllables in addition to the clipped
    # fragments in train.augment.
    from train import trimmed, extract, WIDTH
    examples = []
    for path in sorted(folder.glob('synthetic-near-*.s16')):
        signal0 = trimmed(path)
        for _ in range(10):
            n = int(len(signal0) * rng.uniform(.84,1.15))
            v = np.interp(np.linspace(0,len(signal0)-1,n),np.arange(len(signal0)),signal0)
            start = rng.integers(min(WIDTH-n,0), max(WIDTH-n,0)+1)
            wav = np.zeros(WIDTH, np.float32)
            wav[max(0,start):min(WIDTH,start+n)] = v[max(0,-start):min(n,WIDTH-start)]
            wav += rng.normal(size=WIDTH)*wav.std()*rng.uniform(0,.09)
            examples.append(wav)
    mel = torch.cat([mel,extract(torch.tensor(np.stack(examples)))])
    labels = torch.cat([labels,torch.zeros(len(examples))])
    net.train()
    opt = torch.optim.AdamW(net.parameters(), lr=.00043, weight_decay=.003)
    schedule = torch.optim.lr_scheduler.CosineAnnealingLR(opt, 12)
    for epoch in range(12):
        losses = []
        for batch in torch.randperm(len(labels)).split(128):
            n = len(batch)
            theta = torch.zeros(n, 2, 3)
            theta[:,0,0].uniform_(.87,1.14)
            theta[:,1,1].uniform_(.91,1.09)
            theta[:,0,2] = .36 * (theta[:,0,0]-1)
            theta[:,1,2] = .25 * (1-theta[:,1,1])
            grid = F.affine_grid(theta, (n,1,T,BANDS), align_corners=True)
            data = F.grid_sample(mel[batch,None], grid, padding_mode='border', align_corners=True)[:,0]
            x = normalise(data)
            x += F.interpolate(.23*torch.randn(n,1,6), size=BANDS, mode='linear')
            x += .04*torch.randn_like(x)
            opt.zero_grad()
            logits = net(x.transpose(1,2)).flatten()
            loss = F.binary_cross_entropy_with_logits(logits, labels[batch])
            loss.backward()
            opt.step()
            losses.append(loss.item())
        schedule.step()
        print(epoch+1, np.mean(losses), flush=True)
    # read_net loads the already fused convolution biases.
    values = np.concatenate([p.detach().numpy().ravel() for p in net.parameters()])
    assert values.size == 16089 and np.isfinite(values).all()
    out.write_bytes(values.astype('<f4').tobytes())


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('base', type=Path)
    ap.add_argument('out', type=Path)
    opts = ap.parse_args()
    folder = Path('adapt-samples')
    folder.mkdir(exist_ok=True)
    for p in Path('samples').glob('*.s16'):
        if p.name.startswith(('denis-', 'dmitri-', 'synthetic')) and not (folder/p.name).exists():
            (folder/p.name).symlink_to(p.resolve())
    extra_clips(folder)
    similar(folder)
    fit(opts.base, folder, opts.out)
