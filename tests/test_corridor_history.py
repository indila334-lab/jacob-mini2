"""Offline comparison of the three shipped clients, with no household data."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from zipfile import ZipFile

from natural.fit.build import sha, unpack

RELEASES = {
    '2': '1d21890c2d369cecef688c16e9867b0c6316bebce710c10e3ccf344806cee183',
    '3-RAM': '961ecbf7894000e26be4425984ed801cc059a1f6bd4dc58327abe121d2af1bf9',
    '4-RAM': '0d6a872ffd8c670386cf3fa49f1817036a3a7a688eba3efc446bbf8cea41e9ef',
}
TERMUX = Path(__file__).resolve().parents[1] / 'natural/termux'

# Reuse the same in-memory transport for all three clients. Its error case
# leaves device b off and returns DEVICE_UNREACHABLE only for that device.
IMPORTS = '''package main
import ("bytes"; "encoding/json"; "fmt"; "io"; "net/http"; "strings"; "testing")
'''
PROBE = '''
type recording struct { *switchFixture }

func (s recording) RoundTrip(r *http.Request) (*http.Response, error) {
    if r.Method == "POST" {
        data, err := io.ReadAll(r.Body)
        if err != nil { s.t.Fatal(err) }
        r.Body.Close()
        fmt.Println("WRITE", r.URL.Path, string(data))
        r.Body = io.NopCloser(bytes.NewReader(data))
    }
    return s.switchFixture.RoundTrip(r)
}

func TestCorridor(t *testing.T) {
    for _, mode := range []string{"off", "group", "error"} {
        cfg := &homeConfig{Token:"fixture",
            Lights:map[string][]lightRef{"extra3":{{"a","devices.types.light"},{"b","devices.types.light"}}},
            Words:map[string]string{"свет в коридоре":"extra3"}}
        s := &switchFixture{t:t, mode:mode, allowed:true, on:mode=="off"}
        h := homeClient(cfg, func()bool{return s.allowed})
        h.root = "https://test.invalid"
        h.http = &http.Client{Transport:recording{s}}
        h.observe = func(v string){fmt.Println("TRACE",v)}
        text := "Включи свет в коридоре."
        if s.on {text = "Выключи свет в коридоре."}
        h.control(t.Context(), text, func(v string){fmt.Println("EVENT",v)})
        if s.posts != 1 || s.groupReads != 1 {t.Fatal(mode,s.posts,s.groupReads)}
    }
}
'''


class CorridorHistory(unittest.TestCase):
    @unittest.skipUnless(shutil.which('go'), 'needs the project Go toolchain')
    def test_same_group_write_and_single_lamp_failure(self):
        sources = {}
        stop_steps = set()
        for version, digest in RELEASES.items():
            path = TERMUX / f'Jacob-Switch{version}.zip'
            self.assertEqual(sha(path.read_bytes()), digest)
            with ZipFile(path) as z:
                sources[version] = {f: z.read('source/natural/' + f)
                                    for f in ('home.go', 'switch.go')}
                files, _, _ = unpack(z.read('__main__.py'))
                ctl = files['controller.sh']
                stop = ctl[ctl.index(b'unmuted && stock_up && stock_config || fail changed'):
                           ctl.index(b'memory 30000 || fail low_after_stop')]
                self.assertIn(b'"$q" stop', stop)
                check = next(line for line in files['common.sh'].splitlines()
                             if line.startswith(b'stock_down()'))
                stop_steps.add((stop, check, files['guardian.sh']))
                if version == '4-RAM':
                    src = z.read('source/natural/switch_test.go').decode()
                    fixture = src[src.index('type switchFixture'):src.index('func TestSwitchGroup')]
        self.assertEqual(len(stop_steps), 1)
        bodies = set()
        for version, files in sources.items():
            with self.subTest(version=version), tempfile.TemporaryDirectory() as tmp:
                for name, data in files.items():
                    (Path(tmp) / name).write_bytes(data)
                (Path(tmp) / 'probe_test.go').write_text(IMPORTS + fixture + PROBE)
                run = subprocess.run(['go', 'test', '-v', *files, 'probe_test.go'], cwd=tmp,
                                     text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=90)
                self.assertEqual(run.returncode, 0, run.stdout)
                writes = tuple(l for l in run.stdout.splitlines() if l.startswith('WRITE '))
                self.assertEqual(len(writes), 3)
                bodies.add(writes)
                label = 'OTHER' if version == '2' else 'GROUP3'
                self.assertEqual([l for l in run.stdout.splitlines() if l.startswith('EVENT ')],
                                 [f'EVENT {label}_{x}' for x in ('OFF_VERIFIED', 'ON_VERIFIED', 'ON_PARTIAL')])
                self.assertIn('GROUP,2,2,1,1,0,' + ('OFFLINE' if version == '2' else 'UNREACHABLE'),
                              run.stdout)
        self.assertEqual(len(bodies), 1)
