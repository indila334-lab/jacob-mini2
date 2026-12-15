"""Termux, offline. Fictitious fixtures only. No account or real IoT actions."""
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from natural import home_setup as h

def item(i,kind='light'):
    return {'id':'fixture-'+str(i),'name':'Example '+str(i),'room':'r',
            'type':'devices.types.'+kind,'capabilities':[
              {'type':'devices.capabilities.on_off','retrievable':True}]}

def inventory():
    return dict(devices=[item(i) for i in range(1,5)]+[item(5,'speaker'),item(6,'switch')],
                rooms=[dict(id='r',name='Test room')],groups=[
                    dict(name='Set',type='devices.types.light',devices=['fixture-1','fixture-2','fixture-3']),
                    dict(name='Forbidden',type='devices.types.light',devices=['fixture-1','fixture-5']),
                    dict(name='Broken',type='devices.types.light',devices=['fixture-1','absent'])])

class TermuxHome(unittest.TestCase):
    def test_group_and_other_name(self):
        with tempfile.TemporaryDirectory() as root:
            out=io.StringIO()
            # primary group, reject overlap, backlight, explicit switch
            with patch('sys.stdout',out),patch.object(h,'authorize_home',return_value='fake-opaque'), \
                 patch.object(h,'fetch_home',return_value=inventory()),patch('builtins.input',side_effect=[
                    '1','комплект','2','5','','','6','СВЕТ','свет у окна']):
                h.setup_home(root)
                config=h.trial_home(root)
            self.assertEqual(len(config['lights']['lamp']),3)
            self.assertEqual(config['words'],{'комплект':'lamp','свет у окна':'extra1'})
            self.assertEqual(config['lights']['backlight'][0]['id'],'fixture-4')
            self.assertEqual(h.home_path(root).stat().st_mode & 0o777,0o600)
            self.assertEqual(h.home_path(root).parent.stat().st_mode & 0o777,0o700)
            self.assertNotIn('fake-opaque',out.getvalue())
            self.assertNotIn('fixture-',out.getvalue())
            self.assertNotIn('Broken',out.getvalue())
            self.assertNotIn('Forbidden',out.getvalue())
            self.assertNotIn('Test room',json.dumps(config))
            h.home_path(root).chmod(0o644)
            with self.assertRaises(ValueError):
                h.trial_home(root)

    def test_no_auto_binding_or_foreign_targets(self):
        self.assertEqual(len(h.choices_for(inventory())),6)
        with patch('builtins.input',side_effect=['','','']),patch('sys.stdout',io.StringIO()):
            self.assertEqual(h.select_lights(inventory()),({},{}))
        with tempfile.TemporaryDirectory() as root:
            path=h.home_path(root)
            path.parent.mkdir(parents=True)
            data={'token':'fixture','lights':{'lamp':[{'id':'../foo','type':'devices.types.light'}]}}
            h.store_private(path,json.dumps(data).encode())
            with self.assertRaises(ValueError):
                h.trial_home(root)

    def test_no_secret_or_redirect(self):
        self.assertIsNone(h.NoHomeRedirect().redirect_request(None))
        self.assertEqual(h.home_token('https://oauth.yandex.ru/verification_code#access_token=example&expires_in=99'),'example')
        for s in ('https://other.invalid/token#access_token=bad','example\r\nAuthorization: fail',''):
            with self.assertRaises(ValueError):
                h.home_token(s)
        with patch('sys.stdin.isatty',return_value=False),self.assertRaises(SystemExit):
            h.private_input('input')

    def test_three_groups_including_manual_pair(self):
        data={'devices':[item(i) for i in range(8)],
              'groups':[dict(name='Group '+str(i),type='devices.types.light',
                        devices=['fixture-'+str(k) for k in range(i,i+3)]) for i in (0,3)]}
        with patch('builtins.input',side_effect=['1','большой набор','2','малый набор','','9 9','9 10','пару']),patch('sys.stdout',io.StringIO()):
            groups,words=h.select_lights(data)
        self.assertEqual([len(g) for g in groups.values()],[3,3,2])
        self.assertEqual(len({d['id'] for g in groups.values() for d in g}),8)
        self.assertEqual(words['пару'],'extra1')

    def test_groups_and_two_strips(self):
        data={'devices':[item(i,'light.strip' if i>7 else 'light') for i in range(10)],
              'groups':[dict(name='Group '+str(i),type='devices.types.light',
                        devices=['fixture-'+str(k) for k in range(i,i+size)]) for i,size in ((0,3),(3,3),(6,2))]}
        with patch('builtins.input',side_effect=['1','большой набор','12','левую ленту, левый свет','13','правую ленту','2','малый набор','3','пару']),patch('sys.stdout',io.StringIO()):
            groups,words=h.select_lights(data)
        self.assertEqual([len(g) for g in groups.values()],[3,1,1,3,2])
        self.assertEqual(words['левый свет'], 'backlight')
        self.assertEqual(words['правую ленту'], 'backlight2')
        self.assertEqual(words['пару'], 'extra2')

    def test_only_read_inventory(self):
        class Fake:
            def open(self,req,timeout):
                if req.full_url!=h.HOME_INFO or req.get_method()!='GET' or req.get_header('Authorization')!='Bearer fake':
                    raise AssertionError('unexpected request')
                return io.BytesIO(b'{"status":"ok","devices":[]}')
        with patch('urllib.request.build_opener',return_value=Fake()):
            self.assertEqual(h.fetch_home('fake')['devices'],[])
