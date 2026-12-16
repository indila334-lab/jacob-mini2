"""Use the published phone script and private synthetic fixtures. No network."""
from contextlib import redirect_stdout, redirect_stderr
from copy import deepcopy
import hashlib
import http.client
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import ssl
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from natural import home_setup


SCRIPT = Path(__file__).resolve().parents[1]/'natural/termux/Jacob-Map.py'
spec = importlib.util.spec_from_file_location('jacob_map', SCRIPT)
mapping = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mapping)


class Reply(io.BytesIO):
    def __init__(self, value):
        self.status = value if type(value) is int else 200
        super().__init__(json.dumps(value).encode())


class Connection:
    def __init__(self, responses):
        self.responses = responses
        self.requests = []
        self.closed = False

    def request(self, method, path, body=None, headers=None):
        if (method != 'GET' or path not in self.responses or body is not None or
                headers != {'Authorization': 'Bearer private-token'}):
            raise AssertionError('unexpected network request')
        self.requests.append(path)

    def getresponse(self):
        data = self.responses[self.requests[-1]]
        if isinstance(data, Exception):
            raise data
        return Reply(data)

    def close(self):
        self.closed = True


class LightMap(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = home_setup.home_path(self.root)
        self.inventory = {'status':'ok', 'rooms':[], 'devices':[], 'groups':[]}
        self.responses = {'/v1.0/user/info':self.inventory}
        self.connection = Connection(self.responses)
        self.lights = {}
        self.words = {
            'свет на кухне':'extra1', 'люстру':'extra2', 'свет в коридоре':'extra3',
            'private alias':'backlight', 'private second':'backlight2',
        }
        for role, size, label in [('extra1',3,'Кухня'), ('extra2',3,'Люстра'),
                                  ('extra3',2,'Коридор'), ('backlight',1,'private alias'),
                                  ('backlight2',1,'private \x1b[2Jname')]:
            kind = 'devices.types.light' + ('.strip' if size == 1 else '')
            members = self.lights[role] = []
            group_id = 'private-group-'+role
            for i in range(size):
                ident = f'private-{role}-{i}'
                member = {'type':kind, 'id':ident}
                members.append(member)
                device = dict(member, status='ok', name=label if size==1 else 'private lamp',
                              state='online', groups=[] if size==1 else [group_id], capabilities=[
                                  {'type':'devices.capabilities.range','state':{'value':85}},
                                  {'type':mapping.ON_OFF, 'retrievable':True,
                                   'state':{'instance':'on','value':bool(i)}}])
                self.inventory['devices'].append(deepcopy(device))
                self.responses['/v1.0/devices/'+ident] = device
            if size > 1:
                group = dict(status='ok', name=label, id=group_id, state='online', type=kind,
                             capabilities=[{'type':mapping.ON_OFF}], devices=deepcopy(members[::-1]))
                self.responses['/v1.0/groups/'+group_id] = group
                self.inventory['groups'].append(dict(group,devices=[m['id'] for m in members]))
        self.save()

    def save(self):
        cfg = {'token':'private-token','lights':self.lights,'words':self.words}
        home_setup.store_private(self.path,json.dumps(cfg,ensure_ascii=False).encode())

    def run_map(self, code=0):
        before = {p:(p.read_bytes(),p.stat().st_mtime_ns,p.stat().st_mode)
                  for p in self.root.rglob('*') if p.is_file()}
        text = io.StringIO()
        def connect(host, timeout, context):
            self.assertEqual(host, 'api.iot.yandex.net')
            self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
            self.assertTrue(context.check_hostname)
            return self.connection
        with patch.object(Path,'home',return_value=self.root), \
                patch.object(http.client,'HTTPSConnection',side_effect=connect), \
                patch('subprocess.Popen',side_effect=AssertionError('unexpected subprocess')), \
                redirect_stdout(text),redirect_stderr(text):
            self.assertEqual(mapping.main(),code,text.getvalue())
        after = {p:(p.read_bytes(),p.stat().st_mtime_ns,p.stat().st_mode)
                 for p in self.root.rglob('*') if p.is_file()}
        self.assertEqual(before,after)
        result = text.getvalue()
        for secret in ('private','\x1b','Bearer','Traceback'):
            self.assertNotIn(secret,result)
        return result

    def test_exact_groups_and_two_strips(self):
        text = self.run_map()
        for label in ('Группа 1 · кухня → кухня','Группа 2 · люстра → люстра',
                      'Группа 3 · коридор → коридор','Подсветка 1 → имя совпало',
                      'Подсветка 2 → имя скрыто'):
            self.assertIn(label,text)
        for size, count in ((1,2),(2,1),(3,2)):
            self.assertEqual(text.count(f'в сети {size} из {size}'),count)
        self.assertEqual(len(self.connection.requests),14)
        self.assertEqual(set(self.connection.requests),set(self.responses))
        self.assertTrue(self.connection.closed)

    @unittest.skipUnless(shutil.which('go'), 'Go needed to cross-check the released agent')
    def test_same_fixture_through_published_switch2(self):
        self.check_fixture(SCRIPT.with_name('Jacob-Switch2.zip'),
                           '1d21890c2d369cecef688c16e9867b0c6316bebce710c10e3ccf344806cee183',
                           numbered=False)

    @unittest.skipUnless(shutil.which('go'), 'Go needed to cross-check the released agent')
    def test_same_fixture_through_published_switch3(self):
        release = SCRIPT.with_name('Jacob-Switch3.zip')
        meta = json.loads((release.parents[1]/'switch3-release.json').read_bytes())
        self.check_fixture(release, meta['termux_zip_sha256'], numbered=True)

    def check_fixture(self, release, expected_sha, numbered):
        self.assertEqual(hashlib.sha256(release.read_bytes()).hexdigest(), expected_sha)
        with zipfile.ZipFile(release) as archive:
            for name in ('home.go','switch.go'):
                (self.root/name).write_bytes(archive.read('source/natural/'+name))
        shutil.copyfile(Path(__file__).parent/'light_map/roles_test.go',self.root/'roles_test.go')
        data = {'config':json.loads(self.path.read_bytes()),'responses':self.responses,
                'numbered':numbered}
        (self.root/'fixture.json').write_text(json.dumps(data))
        env = dict(os.environ, GOWORK='off', GOPROXY='off', GOFLAGS='', CGO_ENABLED='0')
        subprocess.run(['go','test','-count=1','home.go','switch.go','roles_test.go'],
                       cwd=self.root, env=env, check=True, timeout=120)

    def test_crossed_groups_offline_lamp_and_group(self):
        self.words.update({'свет в коридоре':'extra2','люстру':'extra3'})
        self.save()
        self.responses['/v1.0/devices/private-extra2-0']['state'] = 'offline'
        self.responses['/v1.0/groups/private-group-extra2']['state'] = 'offline'
        output = self.run_map()
        self.assertIn('Группа 2 · коридор → люстра\n  в сети 2 из 3 · вне сети 1 · вкл 2 из 2 · группа недоступна · сверь название',output)
        self.assertIn('Группа 3 · люстра → коридор\n  в сети 2 из 2',output)

    def test_changed_group_and_manual_pair_and_unreadable_state(self):
        self.responses['/v1.0/groups/private-group-extra1']['devices'][1]['id'] = 'private-other'
        self.responses['/v1.0/devices/private-extra3-1']['groups'] = []
        self.responses['/v1.0/devices/private-backlight-0']['capabilities'][1]['state'] = None
        output = self.run_map()
        self.assertNotIn('Группа 1 · кухня → кухня',output)
        self.assertIn('проверь состав группы',output)
        self.assertIn('по отдельности',output)
        self.assertNotIn('/v1.0/groups/private-group-extra3',self.connection.requests)
        self.assertIn('без статуса вкл/выкл 1',output)

    def test_missing_and_changed_devices_are_distinct_from_offline(self):
        self.inventory['devices'][0]['type'] = 'devices.types.other'
        self.responses['/v1.0/devices/private-backlight-0'] = 404
        output = self.run_map()
        self.assertIn('нет совпадения в доме',output)
        self.assertNotIn('/v1.0/devices/private-extra1-0',self.connection.requests)
        self.assertIn('устройство не найдено',output)
        self.assertNotIn('вне сети',output)

    def test_redirect_denial_limit_and_failures_stop_without_leaks(self):
        for response in (302,401,403,429,503,{'status':'private error'},OSError('private-token'),
                         http.client.BadStatusLine('private')):
            with self.subTest(response=response):
                self.connection.requests.clear()
                self.responses['/v1.0/user/info'] = response
                self.assertIn('Группа 3 · коридор · 2 шт.', self.run_map(1))
                self.assertEqual(self.connection.requests,['/v1.0/user/info'])

    def test_private_alias_stays_private_and_ambiguous_names_stay_hidden(self):
        self.words['private тумбочку'] = 'backlight'
        self.responses['/v1.0/devices/private-backlight-0']['name'] = 'private тумбочка'
        self.save()
        self.assertIn('Подсветка 1 · тумбочка → тумбочка', self.run_map())
        self.assertEqual(mapping.hint({'private тумбочка','private картина'}),'')
        self.assertEqual(mapping.hint({'коридор','кухня'}),'')

    def test_bad_permissions_invalid_ids_alias_or_duplicate_never_go_online(self):
        self.path.chmod(0o644)
        self.run_map(1)
        self.words['private example'] = 'unselected'
        self.save()
        self.run_map(1)
        self.words.pop('private example')
        for invalid in ('private-extra1-0','../private','a?private','private\n'):
            self.lights['extra2'][0]['id'] = invalid
            self.save()
            self.run_map(1)
        self.assertEqual(self.connection.requests,[])

    def test_missing_symlink_and_hardlink_rejected(self):
        backup = self.path.with_name('original')
        self.path.rename(backup)
        self.run_map(1)
        self.path.symlink_to(backup)
        self.run_map(1)
        self.path.unlink()
        os.link(backup,self.path)
        self.run_map(1)
        self.assertEqual(self.connection.requests,[])
