"""Generate one independent Russian onset fixture on a host. No recorded voices."""
from pathlib import Path
import numpy as np
from scipy import signal
from synthesize import synthesizer

tts = synthesizer(Path("models/vits-piper-ru_RU-denis-medium-int8"))
audio = tts.generate("Сирень.", 0, 1.)
x = signal.resample_poly(np.asarray(audio.samples, np.float32), 320, 441)
y = (x * (28000 / max(abs(x)))).astype("<i2")
# No leading silence or pre-roll in the fixture. The test starts at sample zero.
nz = np.flatnonzero(y)
Path("first.s16").write_bytes(y[nz[0]:nz[-1]+1].tobytes())
