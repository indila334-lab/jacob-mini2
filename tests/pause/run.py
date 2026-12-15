"""Offline cross-check of the conversation path in the published Pause sources."""
import argparse
import hashlib
import io
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PIN = 'b196aeadbd6400156752271a9b9d3c1224924588936389d94f2af0ad4393faac'
SCRIPT = ('Джейкоб.', 'Сирень. Какое слово я сказала первым?', 'Включи первую подсветку.',
          'Выключи первую подсветку.', 'Джейкоб, закончили.')


def generate(models, dest):
    """Disable VITS sampling for this repeatable regression only."""
    import numpy as np
    import sherpa_onnx as sh
    from scipy import signal
    dest.mkdir()
    for voice in ('irina', 'denis', 'ruslan', 'dmitri'):
        folder = models / f'vits-piper-ru_RU-{voice}-medium-int8'
        cfg = sh.OfflineTtsVitsModelConfig(
            model=str(next(folder.glob('*.onnx'))), tokens=str(folder / 'tokens.txt'),
            data_dir=str(folder / 'espeak-ng-data'), noise_scale=0., noise_scale_w=0.)
        tts = sh.OfflineTts(sh.OfflineTtsConfig(model=sh.OfflineTtsModelConfig(vits=cfg, num_threads=1)))
        for i, text in enumerate(SCRIPT):
            audio = tts.generate(text, 0, 1.)
            if audio.sample_rate != 22050:
                raise ValueError('sample rate')
            x = signal.resample_poly(np.asarray(audio.samples, np.float32), 320, 441)
            data = np.round(18000*x/np.max(abs(x))).astype('<i2')
            start, end = np.where(abs(data)>50)[0][[0, -1]]
            (dest/f'{voice}{i}.s16').write_bytes(data[max(start-300, 0):end+160].tobytes())


def unpack(out):
    data = (ROOT / 'natural/termux/Jacob-Pause.zip').read_bytes()
    if hashlib.sha256(data).hexdigest() != PIN:
        raise ValueError('unexpected Pause installer')
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for name in archive.namelist():
            if not name.startswith('source/natural/'):
                continue
            path = Path(name.removeprefix('source/natural/'))
            if (len(path.parts) == 1 and path.suffix in ('.go', '.sum', '.mod')) or str(path) in (
                    'wake/jacob.f32', 'vad/silero.q16'):
                (out / path).parent.mkdir(exist_ok=True, parents=True)
                (out / path).write_bytes(archive.read(name))
    shutil.copyfile(HERE / 'pause_path_test.go', out / 'pause_path_test.go')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--models', type=Path, help='directory with four Russian Piper voices')
    source.add_argument('--phrases', type=Path, help='existing synthetic SCRIPT samples')
    parser.add_argument('--qemu', type=Path, help='path to qemu-arm to run a Cortex-A7 build')
    opts = parser.parse_args()
    with tempfile.TemporaryDirectory() as work:
        out = Path(work)
        unpack(out)
        if opts.models:
            generate(opts.models, out / 'phrases')
        phrases = (opts.phrases or out / 'phrases').resolve()
        env = dict(os.environ, GOWORK='off', GOPROXY='off', GOFLAGS='', CGO_ENABLED='0')
        if opts.qemu:
            env.update(GOOS='linux', GOARCH='arm', GOARM='7')
        subprocess.run(['go', 'test', '-mod=readonly', '-trimpath', '-buildvcs=false',
                        '-c', '-o', 'path.test', '.'], check=True, cwd=out, env=env)
        prefix = [opts.qemu.resolve(), '-cpu', 'cortex-a7'] if opts.qemu else []
        env.update(GOMAXPROCS='1', GOMEMLIMIT='24MiB', JACOB_PAUSE_SCRIPT=str(phrases))
        subprocess.run([*prefix, './path.test', '-test.run', '^TestPauseOwnerPath$', '-test.v'],
                       check=True, cwd=out, env=env, timeout=180)


if __name__ == '__main__':
    main()
