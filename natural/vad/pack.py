"""Reproduce the 16 kHz Jacob VAD asset offline from the official Silero wheel.

Python 3.12, numpy 2.3.5, onnx 1.19.1. No inference runtime is needed on
the speaker. Model and derived weights are distributed under the included MIT license.
"""
import argparse
import hashlib
from pathlib import Path
import struct
import zipfile

import numpy as np
from onnx import load_model_from_string, numpy_helper

WHEEL_SHA = '4ac390372ab796e13051684f3f61bb87e2ee49ed947626285f4d55a19e6a3b90'
MODEL_SHA = '59892301a48e373121ff29ef512598b4e5ff7ebba1a461e05d490fb3c21b354b'


def verify(data, expected):
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError('unexpected upstream file')
    return data


def pack_layer(out, weights, bias):
    # Output-major row scales, each paired with an unquantized float32 bias.
    for row, b in zip(weights, bias, strict=True):
        scale = np.float32(np.max(np.abs(row)) / 32767) or np.float32(1)
        out.extend(struct.pack('<ff', b, scale))
        out.extend(np.rint(row / scale).clip(-32767, 32767).astype('<i2').tobytes())


def pack(wheel):
    verify(wheel.read_bytes(), WHEEL_SHA)
    with zipfile.ZipFile(wheel) as z:
        model = verify(z.read('silero_vad/data/silero_vad_16k_op15.onnx'), MODEL_SHA)
        if z.read('silero_vad-6.3.dist-info/licenses/LICENSE') != Path(__file__).with_name('LICENSE').read_bytes():
            raise ValueError('license mismatch')
    values = {x.name: numpy_helper.to_array(x) for x in load_model_from_string(model).graph.initializer}
    # The forward basis is a periodic Hann window and real FFT. Recreate it
    # at runtime instead of shipping 258 by 256 constant coefficients.
    basis = values['model.stft.forward_basis_buffer'][:, 0]
    target = np.fft.fft(np.eye(256))[:129] * np.hanning(257)[:-1]
    np.testing.assert_allclose(basis[:129] + 1j * basis[129:], target, atol=1e-6)
    out = bytearray(b'JV16')
    for i in range(4):
        prefix = f'model.encoder.{i}.reparam_conv.'
        w = values[prefix+'weight'].transpose(0, 2, 1)
        if i == 3:
            # At length one, both outer taps of the padded kernel meet zeros.
            w = w[:, 1, :]
        pack_layer(out, w.reshape(len(w), -1), values[prefix+'bias'])
    prefix = 'model.decoder.rnn.'
    pack_layer(out, np.concatenate([values[prefix+'weight_ih'], values[prefix+'weight_hh']], axis=1),
               values[prefix+'bias_ih'] + values[prefix+'bias_hh'])
    prefix = 'model.decoder.decoder.2.'
    pack_layer(out, values[prefix+'weight'][:, :, 0], values[prefix+'bias'])
    return bytes(out)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('wheel', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    data = pack(args.wheel)
    args.output.write_bytes(data)
    print(hashlib.sha256(data).hexdigest(), len(data))
