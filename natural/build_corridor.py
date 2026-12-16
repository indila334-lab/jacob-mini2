"""Build a deterministic, standalone standard-library Termux comparison."""
from pathlib import Path
from zipfile import ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parent


def build(path):
    with ZipFile(path, 'w') as archive:
        for name, src in [('__main__.py', 'corridor.py'), ('light_map.py', 'termux/Jacob-Map.py')]:
            archive.writestr(ZipInfo(name), (ROOT / src).read_bytes())


if __name__ == '__main__':
    build(ROOT / 'termux/Jacob-Corridor.zip')
