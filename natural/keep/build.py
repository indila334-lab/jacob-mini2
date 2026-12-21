"""Reproducibly package source code only. Never includes a user configuration."""
from pathlib import Path
import hashlib
import zipfile

root=Path(__file__).resolve().parent
target=root.parent/'termux/Jacob-Keep1b.zip'
with zipfile.ZipFile(target,'w') as archive:
    for dest,src in (('audit.py','audit.py'),('__main__.py','stage.py')):
        text=(root/src).read_text()
        if src=='stage.py':
            line="TEMPLATE = Path(__file__).with_name('restore.sh').read_text()"
            if text.count(line)!=1:
                raise ValueError('template')
            text=text.replace(line,'TEMPLATE = '+repr((root/'restore.sh').read_text()))
        compile(text,dest,'exec')
        archive.writestr(zipfile.ZipInfo(dest),text,compress_type=zipfile.ZIP_DEFLATED)
print(target.name,hashlib.sha256(target.read_bytes()).hexdigest())
