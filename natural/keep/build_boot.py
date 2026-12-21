"""Deterministic phone utility. No executable payload or private files."""
from pathlib import Path
import hashlib
import zipfile

root = Path(__file__).resolve().parent
target = root.parent/'termux/Jacob-DuoBoot.zip'
with zipfile.ZipFile(target,'w') as archive:
    for src in ('audit.py','order.py','boot.py','service.sh','disable.sh'):
        dest = '__main__.py' if src == 'boot.py' else src
        data = (root/src).read_bytes()
        archive.writestr(zipfile.ZipInfo(dest), data, compress_type=zipfile.ZIP_DEFLATED)
print(target.name,hashlib.sha256(target.read_bytes()).hexdigest())
