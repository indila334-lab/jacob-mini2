"""Build two forward-only streams offline. No bsdiff installation on the Mini or phone."""
import gzip
import struct


def encode(old, new):
    # bsdiff may seek backward by megabytes. Keep the highest total match
    # length with disjoint increasing source ranges. Encode the rest literally.
    import bsdiff4.core
    if bsdiff4.__version__ != '1.2.6':
        raise ValueError('use bsdiff4 1.2.6 for reproducibility')
    runs, differences, _ = bsdiff4.core.diff(old, new)
    matches = []
    pos = src = diff = 0
    for size, extra, jump in runs:
        if size and 0 <= src <= len(old)-size:
            matches.append((pos, src, size, diff))
        pos += size + extra
        src += size + jump
        diff += size
    scores = [(0, 0)]
    for i, (_, start, size, _) in enumerate(matches):
        total, previous = max([(0, 0)] + [(scores[j+1][0], j+1)
            for j, (_, p, n, _) in enumerate(matches[:i]) if p + n <= start])
        scores.append((total+size, previous))
    best = max(range(len(scores)), key=lambda i: scores[i][0])
    path = []
    while best:
        path.append(matches[best-1])
        best = scores[best][1]

    data = bytearray(struct.pack('<4sII', b'JFI1', len(old), len(new)))
    src = pos = 0
    for out, start, size, offset in reversed(path):
        data += struct.pack('<III', start-src, out-pos, size)
        data += new[pos:out]
        data += differences[offset:offset+size]
        pos, src = out+size, start+size
    if pos != len(new) or src != len(old):
        data += struct.pack('<III', len(old)-src, len(new)-pos, 0)
        data += new[pos:]
    result = gzip.compress(data, compresslevel=9, mtime=0)
    if decode(old, result) != new:
        raise ValueError('stream differs from the original')
    return result


def decode(old, patch):
    """Independent host decoder, also useful to recover from a saved kit."""
    raw = gzip.decompress(patch)
    magic, n, m = struct.unpack_from('<4sII', raw)
    if magic != b'JFI1' or n != len(old) or not n or not m:
        raise ValueError('header')
    src, pos = 0, 12
    dst = bytearray()
    while pos < len(raw):
        skip, literal, add = struct.unpack_from('<III', raw, pos)
        pos += 12
        if not (skip or literal or add) or src+skip+add > n or pos+literal+add > len(raw):
            raise ValueError('record')
        src += skip
        dst += raw[pos:pos+literal]
        pos += literal
        dst.extend((x+y) & 255 for x,y in zip(old[src:src+add], raw[pos:pos+add]))
        src += add
        pos += add
    if src != n or len(dst) != m:
        raise ValueError('incomplete')
    return bytes(dst)
