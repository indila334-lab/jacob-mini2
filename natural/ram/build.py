"""Build Switch6 RAM using the pinned Switch3 capture, controller and recovery."""
import argparse
import ast
import base64
import gzip
import io
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
NATURAL = HERE.parent
sys.path.insert(0, str(NATURAL.parent))
from natural.fit.build import build_agent, manifest, sha, unpack
from natural.fit.delta import decode

SWITCH3 = '5376056c978efb946a903babacdbee4221b9cb1978a09f10be5939777b9f37f3'
OUTPUT = 'Jacob-Switch3-RAM.zip'


def original():
    data = (NATURAL/'termux'/'Jacob-Switch3.zip').read_bytes()
    if sha(data) != SWITCH3:
        raise ValueError('Switch3 pin')
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        entries = {name:z.read(name) for name in z.namelist()}
    if entries.pop('SHA256SUMS') != manifest(entries):
        raise ValueError('Switch3 inventory')
    files, pins, inventory = unpack(entries['__main__.py'])
    meta = json.loads(entries['release.json'])
    if inventory != entries['DEVICE.sha256'] or pins != meta['sha256']:
        raise ValueError('source inventory')
    prior = decode(gzip.decompress(files['voice-agent.gz']), files['agent.diff.gz'])
    agent = decode(prior, files['switch.diff.gz'])
    capture = decode(files['voice-capture'], files['capture.diff.gz'])
    for name, body in [('agent',agent), ('capture',capture)]:
        if sha(body) != meta['runtime_sha256'][name] or files[name+'.sha256'] != (sha(body)+'\n').encode():
            raise ValueError('runtime '+name)
    return entries, files, agent, capture, pins['pcm-output-armhf']


def helpers(program):
    # Only use the existing, reviewed local config, SSH, display and backup
    # helpers. No legacy install, boot, settings editor or management paths.
    names = set("""
    R5_RELEASE R5_INSTALLER R5_DEVICE PINNED SIX VOICE_RUN PAUSE_RUN
    digest manifest check verify_r5 require regular config connection stream
    HOME_INFO LIGHT_TYPES NoHomeRedirect home_token fetch_home is_light suitable
    home_path sync_dir read_private installer_source verified_six publish_private
    baseline VOICE_PHASES SWITCH_HELP LIGHT_ROLE SWITCH_LINE
    light_title report_voice LIGHT_HELP light_help
    """.split())
    lines = program.splitlines(keepends=True)
    out = []
    for node in ast.parse(program).body:
        if isinstance(node, (ast.ClassDef,ast.FunctionDef)):
            name = node.name
        elif isinstance(node,ast.Assign) and isinstance(node.targets[0],ast.Name):
            name = node.targets[0].id
        else:
            continue
        if name in names:
            out.append(''.join(lines[node.lineno-1:node.end_lineno]))
            names.remove(name)
    if names:
        raise ValueError(names)
    return replace_once('\n'.join(out), "'VERIFIED','ALREADY','PARTIAL'", "'VERIFIED','ALREADY','ACKNOWLEDGED','PARTIAL'")


def replace_once(s, old, new):
    if s.count(old) != 1:
        raise ValueError('unexpected upstream layout: '+old)
    return s.replace(old,new)


def scripts(source, handoff=False):
    common = source['common.sh'].decode()
    common = replace_once(common,'base=/data/opt/jacob-natural\n','')
    common = replace_once(common,'boot=/etc/init.d/S99zzjacob\n','')
    common = replace_once(common,' v=$base/versions/$release\n d=/dev/shm/jacob-natural.$run',
                          ' base=/dev/shm/jacob-ram.$run\n v=$base/kit\n d=$base/work\n'
                          ' [ -d "$base" ] && [ ! -L "$base" ] && [ -d "$d" ] && [ ! -L "$d" ] || fail stage')
    common = replace_once(common, ' rm -f "$d/client.json" "$d/agent" "$d/capture"',
                          ' rm -f "$d/client.json" "$d/agent" "$d/capture"\n discard_payload')
    common += '\n' + (HERE/'helpers.sh').read_text()
    if handoff:
        common = replace_once(common, 'IDLE|FINISH_COMMAND|CHECK_COMPLETE',
                              'IDLE|FINISH_COMMAND|CHECK_COMPLETE|REQUEST_ON|REQUEST_OFF|REQUEST_CANCEL')
    guardian = source['guardian.sh'].decode()
    controller = source['controller.sh'].decode()
    controller = replace_once(controller, 'case "$mode" in trial|serve) ;; *) fail mode;; esac',
                               '[ "$mode" = trial ] || fail mode')
    controller = replace_once(controller, 'trap \'rc=$?; rm -f "$d/client.json"; echo "$rc" > "$d/exit"\' EXIT',
                               'trap \'rc=$?; rm -f "$d/client.json"; discard_payload; echo "$rc" > "$d/exit"\' EXIT')
    controller = replace_once(controller, '   sh "$v/archive.sh" "$release" "$run" trial || rc=9',
                               '   seal_result || rc=9')
    start = controller.index("if grep -q '  expand")
    end = controller.index('ln -s "$v/pcm-output-armhf"',start)
    controller = controller[:start] + ('ln -s "$v/agent" "$d/agent"\n'
                                        'ln -s "$v/capture" "$d/capture"\n') + controller[end:]
    start = controller.index(' if [ "$mode" = serve ]')
    end = controller.index(' sleep 1\ndone',start)
    controller = controller[:start] + ' phone_present || fail phone_lost\n' + controller[end:]
    controller = replace_once(controller, 'pulse=; quiet=0; seq=0',
                               'pulse=; quiet=0; seq=0; last_phone=; phone_quiet=0')
    # Preserve the stock checks and independent guardian. Keep no executable or
    # account data once restoration begins. Retain the small receipt until reboot.
    out = {'controller.sh': controller.encode(), 'guardian.sh': guardian.encode(),
           'common.sh': common.encode(), 'trial.sh': (HERE/'trial.sh').read_bytes()}
    for name,body in out.items():
        subprocess.run(['sh','-n'],input=body,check=True)
        if b'/etc/init.d' in body or b'/data/opt/' in body and name!='trial.sh':
            raise ValueError('persistent path in '+name)
    return out


def make_program(source, files, player_digest):
    pins = {k:sha(v) for k,v in files.items()}
    pins['pcm-output-armhf'] = player_digest
    sums = ''.join(f'{digest}  {name}\n' for name,digest in sorted(pins.items())).encode()
    payload = io.BytesIO()
    with tarfile.open(fileobj=payload, mode='w', format=tarfile.USTAR_FORMAT) as tar:
        for name,data in sorted(files.items()):
            entry = tarfile.TarInfo(name)
            entry.mode = 0o400
            entry.size = len(data)
            tar.addfile(entry,io.BytesIO(data))
    packed = gzip.compress(payload.getvalue(),compresslevel=9,mtime=0)
    text = (HERE/'phone.in').read_text()
    text = replace_once(text,'# PINNED_HELPERS',helpers(source.decode()))
    text = replace_once(text,'# LOCAL_NAMES',(HERE/'bindings.py').read_text())
    text = replace_once(text,'# PACKED_KIT',
        'PINS = '+repr(dict(sorted(pins.items())))+'\nRELEASE = '+repr(sha(sums))+
        '\nPAYLOAD_SHA = '+repr(sha(packed))+'\nPACKED = b"""'+base64.encodebytes(packed).decode()+'"""')
    compile(text,'ram-trial','exec')
    return text.encode(),sums,pins


def build(out):
    original_files, source, agent, capture, player = original()
    with tempfile.TemporaryDirectory() as work:
        agent = build_agent(NATURAL, Path(work)/'agent')
    params = json.loads(source['params.json'])
    params.update(profile='mini2-switch6-ram', derived_from=sha(original_files['DEVICE.sha256']),
                  service_activation='locked', storage='private phone kit and tmpfs trial only')
    files = {**scripts(source,handoff=True),'agent':agent, 'capture':capture,
             'params.json':(json.dumps(params,indent=2,ensure_ascii=False)+'\n').encode()}
    program,sums,pins = make_program(original_files['__main__.py'],files,player)
    sizes = {k:len(v) for k,v in files.items()}
    sizes.update({'SHA256SUMS':len(sums), 'pcm-output-armhf':875164})
    metadata = dict(status='candidate', hardware_verified=False, release=sha(sums),
                    source_zip_sha256=SWITCH3, installer_sha256=sha(program), sha256=pins,
                    file_bytes=sizes, payload_bytes=sum(sizes.values()), flash_kib=0)
    content = {'__main__.py':program, 'DEVICE.sha256':sums,
               'release.json':(json.dumps(metadata,indent=2,sort_keys=True)+'\n').encode()}
    content['handoff.py'] = (HERE/'handoff.py').read_bytes()
    content['light_map.py'] = (NATURAL/'termux'/'Jacob-Map.py').read_bytes()
    # Keep the published two-bulb comparison byte-identical. For this
    # group, report an HTTP-level refusal against every selected member.
    content['group_light.py'] = replace_once((NATURAL/'corridor.py').read_text(),
        'return [error, error]', 'return [error] * len(refs)').encode()
    for k,data in original_files.items():
        if k.startswith(('licenses/','source/natural/')) and (k.startswith('licenses/') or
                k.endswith(('.go','.mod','.sum','.f32','.q16','LICENSE','.rs','Cargo.lock','Cargo.toml','.c'))):
            content[k]=data
    for name in ('build.py','phone.in','helpers.sh','trial.sh','bindings.py'):
        content['source/natural/ram/'+name]=(HERE/name).read_bytes()
    for path in NATURAL.glob('*.go'):
        content['source/natural/'+path.name]=path.read_bytes()
    publish(out, 'Switch6', content, metadata)


def publish(out, version, content, metadata):
    content['SHA256SUMS']=manifest(content)
    out.mkdir(parents=True,exist_ok=True)
    target=out/f'Jacob-{version}-RAM.zip'
    with zipfile.ZipFile(target,'w') as archive:
        for name,data in sorted(content.items()):
            entry=zipfile.ZipInfo(name)
            entry.external_attr=0o100644<<16
            archive.writestr(entry,data,compress_type=zipfile.ZIP_DEFLATED,compresslevel=9)
    with zipfile.ZipFile(target) as z:
        if z.testzip() is not None or any(z.read(k)!=data for k,data in content.items()):
            raise ValueError('mismatch')
    metadata['termux_zip_sha256']=sha(target.read_bytes())
    (out/f'{version.lower()}-ram-release.json').write_text(json.dumps(metadata,indent=2,sort_keys=True)+'\n')
    print(target.name,metadata['termux_zip_sha256'],metadata['release'],metadata['payload_bytes'])


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out',type=Path)
    build(parser.parse_args().out)
