"""Read-only receipt checker. Test inventory data do not denote a new device trial."""
import json
import unittest

from recovery.verify_natural_receipt import NATURAL, compare


class Receipt(unittest.TestCase):
    def setUp(self):
        self.original=NATURAL.parent/'recovery/baselines/voice-5'
        info=json.loads((self.original/'receipt.json').read_text())
        self.fields={'profile':'voice','result':info['result_sha256'],
                     'manifest':info['snapshot_manifest_sha256'],
                     'phone':info['phone_manifest_sha256'],'files':info['phone_files']}

    def test_compare_to_recorded_manifests(self):
        for name,expected in compare(**self.fields).items():
            self.assertEqual(expected,(self.original/name).read_bytes())

    def test_light_owner_copy_matches_both_inventories(self):
        path=self.original.parent/'light-1'
        r=json.loads((path/'receipt.json').read_text())
        self.assertEqual('NAME',r['trigger'])
        self.assertEqual('END_BUTTON',r['first_input_end'])
        for name,expected in compare('light', r['result_sha256'],r['snapshot_manifest_sha256'],
                                     r['phone_manifest_sha256'],r['phone_files']).items():
            self.assertEqual(expected,(path/name).read_bytes())

    def test_pause_owner_copy_and_voice_only_evidence(self):
        path=self.original.parent/'pause-4'
        r=json.loads((path/'receipt.json').read_text())
        self.assertEqual((r['trigger'],r['first_word_probe'],r['first_input_end']),('NAME','PROBE_MATCH','END_PAUSE'))
        self.assertEqual((r['automatic_input_ends'],r['turns'],r['empty_replies']),(7,4,2))
        self.assertEqual(r['stock_restore'],'confirmed')
        self.assertIsNone(r['lights_verified'])
        for name,expected in compare('pause', r['result_sha256'],r['snapshot_manifest_sha256'],
                r['phone_manifest_sha256'],r['phone_files']).items():
            self.assertEqual(expected,(path/name).read_bytes())

    def test_switch2_owner_copy_distinguishes_the_phone_installer(self):
        path=self.original.parent/'switch2-10'
        r=json.loads((path/'receipt.json').read_text())
        self.assertEqual((r['turns'],r['new_sessions'],r['other_ends']),(10,0,0))
        self.assertEqual((r['end'],r['stock_restore']),('FINISH_COMMAND','confirmed'))
        self.assertEqual(r['other_changes'],2)
        self.assertIsNone(r['verified_group_role'])
        self.assertIsNone(r['all_lights_verified'])
        args=(r['result_sha256'],r['snapshot_manifest_sha256'],r['phone_manifest_sha256'],r['phone_files'])
        for name,expected in compare('switch2',*args).items():
            self.assertEqual(expected,(path/name).read_bytes())
        with self.assertRaisesRegex(ValueError,'phone_manifest_or_count'):
            compare('switch',*args)

    def test_cannot_substitute_fit_for_voice_or_a_different_result(self):
        for key,value in [('profile','fit'),('profile','light'),('profile','ready'),('manifest','0'*64),
                          ('phone','0'*64),('result','0'*64),('files',21),('result','wrong')]:
            with self.subTest(key=key),self.assertRaises(ValueError):
                compare(**{**self.fields,key:value})

    def test_fit_layout_with_synthetic_hashes_only(self):
        self.check_compact('fit')

    def test_light_layout_with_synthetic_hashes_only(self):
        self.check_compact('light')

    def test_pause_layout_with_synthetic_hashes_only(self):
        self.check_compact('pause')

    def test_switch_layout_with_synthetic_hashes_only(self):
        self.check_compact('switch')
        self.check_compact('switch2')
        self.check_compact('switch3')

    def check_compact(self,profile):
        import hashlib
        info=json.loads((NATURAL/(profile+'-release.json')).read_text())
        def digest(data):
            return hashlib.sha256(data).hexdigest()
        def roll(entries):
            ctx=hashlib.sha256()
            for name in sorted(entries):
                ctx.update(entries[name].encode()+b'  '+name.encode()+b'\n')
            return ctx.hexdigest()
        dummy=digest(b'offline unit test, no device data')
        hashes=dict(info['sha256'])
        hashes.update({'SHA256SUMS':info['release'],'outcome.json':dummy,
                       'verification':digest(b'mode=trial go=0 stock=confirmed\n')})
        manifest=roll(hashes)
        hashes.update({'MANIFEST.sha256':manifest,'install.py':info['installer_sha256']})
        phone=roll(hashes)
        self.assertEqual(len(hashes)+1,22 if profile in ('switch','switch2','switch3') else 21)
        compared=compare(profile,dummy,manifest,phone,len(hashes)+1)
        other='fit' if profile=='light' else 'light'
        with self.assertRaisesRegex(ValueError,'snapshot_manifest'):
            compare(other,dummy,manifest,phone,21)
        self.assertIn(b'  capture.diff.gz\n',compared['MANIFEST.sha256'])
        self.assertIn(b'  voice-agent.gz\n',compared['PHONE.sha256'])
