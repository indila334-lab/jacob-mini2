#!/usr/bin/env python3
"""Resume only the most recent Jacob Voice receipt. Read-only on the Mini 2."""
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import zipfile

RELEASE = '19be50484a30bdf831234271e66b19e501e6518f80ea84f7ed7235db1dd4bd1d'
INSTALLER = 'd2e7527f3068892a550bbc027556bee572a3d048a15946282d46446f384ec016'
ZIP = 'b551fd03ae5fe4766cedd44ab3b529f3795d285d929e87a66e12a26f1da32e35'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def require(ok, name):
    if not ok:
        raise ValueError(name)


def load_app(home):
    # The validated original installer is part of the working set. Retain its
    # bytes in the recovered snapshot, even after newer releases appear.
    script = home/'jacob-working/natural/kits'/RELEASE/INSTALLER/'install.py'
    if script.is_file() and not script.is_symlink() and sha(script.read_bytes()) == INSTALLER:
        source = script.read_bytes()
    else:
        archive = home/'Jacob-Voice.zip'
        require(archive.is_file() and not archive.is_symlink(), 'voice_archive_missing')
        raw = archive.read_bytes()
        require(sha(raw) == ZIP, 'voice_zip_hash')
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            source = z.read('__main__.py')
    require(sha(source) == INSTALLER, 'installer_hash')
    app = {'__name__': 'pinned_voice', '__file__': str(script)}
    exec(compile(source, str(script), 'exec'), app)
    require(app['RELEASE'] == RELEASE, 'release')
    app.update(HOME=home, installer_source=lambda: source)
    return app


def recover(app, ssh):
    base = app['BASE']
    run = app['remote'](ssh, f'test -f {base}/active && test ! -L {base}/active && cat {base}/active || :')
    require(re.fullmatch('[a-f0-9]{24}', run), 'run_missing')
    print('RUN='+run, flush=True)
    lines = app['progress'](ssh, run).splitlines()
    if not lines or lines[0] != 'SAVED':
        for s in lines:
            if re.fullmatch(r'(?:ACTIVE|ENDED|MISSING|(?:go-exit|restore|exit|JACOB_ERROR)=[a-zA-Z0-9_-]+)', s):
                print(s)
        raise ValueError('no_verified_snapshot')
    require(len(lines) == 4 and lines[2] == 'mode=trial go=0 stock=confirmed', 'trial_receipt')
    outcome = json.loads(lines[1])
    require(isinstance(outcome, dict) and outcome.get('run') == run and
            outcome.get('release') == app['RELEASE'] and outcome.get('check') == '' and
            outcome.get('end') in ('IDLE', 'FINISH_COMMAND'), 'other_run')
    # No link operation, no retry of a device command, no configuration load.
    # Reuse the exact verifier of the old version and its atomic full-file path.
    publish = app['publish_private']
    app['publish_private'] = lambda dest, items, shared=None: publish(dest, items)
    try:
        folder = app['kit_path']()
        if folder.is_dir():
            player = app['saved_player'](folder)
        else:
            six = app['HOME']/'jacob-working/natural'/('baseline-'+app['SIX']['run'])
            player = app['verified_six'](six)
        files = app['kit'](player)
        app['save_phone'](files, run, lines)
    finally:
        app['publish_private'] = publish
    dest = app['HOME']/'jacob-working/natural'/('baseline-'+run)
    require(app['saved_player'](dest) == player, 'readback')
    require(sha((dest/'MANIFEST.sha256').read_bytes()) == lines[3], 'manifest_readback')
    print('VOICE_COPY_VERIFIED files='+str(len(list(dest.iterdir())))+
          ' result='+sha((dest/'outcome.json').read_bytes()))
    print('PHONE_SHA256='+sha((dest/'PHONE.sha256').read_bytes()))


def main():
    os.umask(0o077)
    app = load_app(Path.home())
    print('LINK_API=' + ('available' if callable(getattr(os, 'link', None)) else 'absent'))
    recover(app, app['connection'](None))


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, TypeError, KeyError, AttributeError, NotImplementedError,
            subprocess.TimeoutExpired, zipfile.BadZipFile) as exc:
        reason = str(exc) if type(exc) is ValueError and re.fullmatch('[a-z0-9_]+',str(exc)) else type(exc).__name__
        sys.exit('VOICE_RECOVERY_ERROR='+reason)
