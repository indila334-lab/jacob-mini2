"""Generate synthetic VAD test files outside the repository. Never uses the microphone."""
import argparse
import hashlib
from pathlib import Path
import struct
import sys
import zipfile

import numpy as np
from scipy import signal

PHRASES = (
    'Сирень. Какое слово я сказала первым?', 'Включи первую подсветку.',
    'Выключи вторую подсветку.', 'Джейкоб, закончили.', 'Громче!', 'Тише.',
    'Сколько сейчас времени?',
    'Добрый вечер. Расскажи, почему за окном иногда идёт дождь, когда на небе светит солнце.',
)


def make_phrases(models, out):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'wake'))
    from synthesize import synthesizer
    out.mkdir(parents=True, exist_ok=True)
    for name in ('irina', 'denis', 'ruslan', 'dmitri'):
        voice = synthesizer(models/f'vits-piper-ru_RU-{name}-medium-int8')
        for i, text in enumerate(PHRASES):
            sound = voice.generate(text, 0, 1.)
            if sound.sample_rate != 22050:
                raise ValueError('sample rate')
            x = signal.resample_poly(np.asarray(sound.samples, np.float32), 320, 441)
            data = np.round(18000*x/np.max(abs(x))).astype('<i2')
            start, end = np.where(abs(data)>50)[0][[0, -1]]
            (out/f'{name}{i}.s16').write_bytes(data[max(start-300, 0):end+160].tobytes())


def make_reference(wheel, samples, dest):
    import onnxruntime as rt
    from pack import MODEL_SHA, WHEEL_SHA
    if hashlib.sha256(wheel.read_bytes()).hexdigest() != WHEEL_SHA:
        raise ValueError('wheel')
    with zipfile.ZipFile(wheel) as z:
        model = z.read('silero_vad/data/silero_vad_16k_op15.onnx')
    if hashlib.sha256(model).hexdigest() != MODEL_SHA:
        raise ValueError('model')
    opt = rt.SessionOptions()
    opt.intra_op_num_threads = opt.inter_op_num_threads = 1
    sess = rt.InferenceSession(model, opt, providers=['CPUExecutionProvider'])
    with dest.open('wb') as out:
        for mode in ('zero', 'hum', 'fan', 'mixed', 'rumble', 'noise'):
            for voice in ('irina', 'denis', 'ruslan', 'dmitri'):
                x = np.fromfile(samples/f'{voice}-neg-004.s16', dtype='<i2').astype(np.float32)
                x = np.pad(x / abs(x).max(), (5760, 25600)).astype(float)
                t = np.arange(len(x))/16000
                noise = np.random.default_rng(5).normal(size=len(t))
                sine = np.sin(2*np.pi*100*t)
                if mode == 'zero':
                    noise.fill(0)
                elif mode == 'hum':
                    noise = sine+.3*np.sin(2*np.pi*200*t)
                elif mode == 'mixed':
                    noise = signal.lfilter([1],[1,-.65],noise) + sine*(1+.25*np.sin(t*3))
                elif mode in ('fan', 'rumble'):
                    noise = signal.lfilter([1],[1,-.8 if mode=='fan' else -.96],noise)
                if mode != 'zero':
                    noise /= noise.std()
                raw = np.round(6000*x+550*noise).clip(-32768,32767).astype('<i2')
                pcm = raw.astype('<f4')/16384
                context = np.zeros(64, np.float32)
                state = np.zeros((2,1,128), np.float32)
                out.write(struct.pack('<I', len(pcm)//512))
                for i in range(0,len(pcm)-511,512):
                    window = np.concatenate([context, pcm[i:i+512]])
                    score, state = sess.run(None, {'input':window[None,:], 'state':state,
                                                    'sr':np.array(16000,dtype=np.int64)})
                    out.write(struct.pack('<f', score.item()))
                    out.write(window[-512:].tobytes())
                    context = window[-64:]


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_subparsers(dest='mode', required=True)
    voice = mode.add_parser('phrases')
    voice.add_argument('models',type=Path)
    voice.add_argument('out',type=Path)
    ref = mode.add_parser('reference')
    ref.add_argument('wheel',type=Path)
    ref.add_argument('samples',type=Path)
    ref.add_argument('dest',type=Path)
    args = parser.parse_args()
    if args.mode == 'phrases':
        make_phrases(args.models, args.out)
    else:
        make_reference(args.wheel, args.samples, args.dest)
