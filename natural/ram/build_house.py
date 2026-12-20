"""Shared-input conversation and lighting. Never stage an exclusive capture or stock controller."""
import argparse
import io
import json
from pathlib import Path
import subprocess
import zipfile

from build import HERE, NATURAL, build_agent, make_program, manifest, original, publish, replace_once, sha

SOLO = 'bf85cf9366a68f5da8d296c605098c445890a1699daa930cce12825568a556a8'


def build(out, duo=False):
    base = (NATURAL/'termux/Jacob-Solo-RAM.zip').read_bytes()
    if sha(base) != SOLO:
        raise ValueError('base archive')
    with zipfile.ZipFile(io.BytesIO(base)) as z:
        old = {n:z.read(n) for n in z.namelist()}
    if old.pop('SHA256SUMS') != manifest(old):
        raise ValueError('source inventory')
    prev = json.loads(old['release.json'])
    out.mkdir(parents=True,exist_ok=True)
    shell = (HERE/'house.sh').read_bytes()
    if duo:
        shell = replace_once(shell.decode(), '"$v/agent" home-lights', '"$v/agent" duo').encode()
    subprocess.run(['sh','-n'], input=shell,check=True)
    if any(s in shell for s in (b'/etc/init.d',b'/data/',b'quasar/q',b'killall',b'pkill')):
        raise ValueError('shared mode only')
    files = {'agent':build_agent(NATURAL,out/'agent'), 'house.sh':shell}
    program, sums, pins = make_program(original()[0]['__main__.py'],files,prev['sha256']['pcm-output-armhf'])
    src = program.decode()
    src = src[:src.index('def checked_outcome(')] + (HERE/'house.in').read_text()
    for before,after in [
        ("    if (folder/'MANIFEST.sha256').exists():", "    if (folder/'house.json').exists():\n        names+=['house.json']\n    if (folder/'MANIFEST.sha256').exists():"),
        ('chmod 500 agent capture pcm-output-armhf *.sh','chmod 500 agent pcm-output-armhf *.sh'),
        ('chmod 400 params.json SHA256SUMS','chmod 400 SHA256SUMS'),
        ('[ -x ./agent ] && [ -x ./capture ] &&','[ -x ./agent ] &&'),
        ('"$v/agent" "$v/capture" "$v/pcm-output-armhf"','"$v/agent" "$v/pcm-output-armhf"'),
        ("mode in ('trial','poll','stop')","mode in ('trial','poll','stop','wake')"),
        ('sh "$v/trial.sh"','sh "$v/house.sh"'),
        ('direct_lights=True','direct_lights=False'),
        ("    print('DIRECT_LIGHTS  Для групп — один запрос к выбранным лампам. Выход — «Заверши разговор».')",
         "    print('Яндекс · три группы и две подсветки. Привязки прежние.')"),
        ("('extra1','GROUP1'),('extra3','GROUP3')","('extra3','Коридор'),('extra1','Люстра'),('extra2','Кухня')"),
    ]:
        src = replace_once(src, before, after)
    src=replace_once(src, 'DUO = False', f'DUO = {duo}')
    if duo:
        # A Duo launch has no local home credentials or discovery.
        src=src[:src.index('def owner_file(')] + src[src.index('def remote('):]
    compile(src,'house','exec')
    sizes={k:len(v) for k,v in files.items()}
    sizes.update({'SHA256SUMS':len(sums),'pcm-output-armhf':prev['file_bytes']['pcm-output-armhf']})
    info = dict(status='candidate', hardware_verified=False, release=sha(sums),
                source_zip_sha256=SOLO, installer_sha256=sha(src.encode()), sha256=pins,
                file_bytes=sizes, payload_bytes=sum(sizes.values()), flash_kib=0,
                stock_service='required', audio='vqe_0', dialogue=True, wake_sha256=sha((NATURAL/'wake/house3.f32').read_bytes()), roles=5, devices=10, follow_seconds=30)
    if duo:
        info.update(roles=0,devices=0,profile='duo',firmware='0.369.1.46.4778262943.20261013.299')
    items={'__main__.py':src.encode(),'DEVICE.sha256':sums,
           'release.json':(json.dumps(info,indent=2,sort_keys=True)+'\n').encode()}
    for k,data in old.items():
        if k.startswith('licenses/') or (k.startswith('source/natural/') and
            k.endswith(('.f32','.q16','LICENSE'))):
            items[k]=data
    mod=Path(subprocess.check_output(['go','env','GOMODCACHE'],text=True).strip())
    items['licenses/protobuf-go.txt']=(mod/'google.golang.org/protobuf@v1.36.10/LICENSE').read_bytes()
    for path in [*NATURAL.glob('*.go'), NATURAL/'go.mod', NATURAL/'go.sum',
                 *[HERE/n for n in ('build_house.py','house.sh','house.in','phone.in','bindings.py','build.py')]]:
        items['source/natural/'+str(path.relative_to(NATURAL))]=path.read_bytes()
    for name in ('house3.f32','house_adapt.py','house_stress.py','train.py','synthesize.py','evaluate.py'):
        items['source/natural/wake/'+name]=(NATURAL/'wake'/name).read_bytes()
    if duo:
        items['source/natural/ram/house.sh']=shell
    publish(out,'Duo' if duo else 'House3',items,info)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out',type=Path)
    parser.add_argument('--duo',action='store_true')
    args=parser.parse_args()
    build(args.out,args.duo)
