#!/usr/bin/env python3
"""Synthetic byte-level tests of the exact phone shell fragment owner showed."""
from pathlib import Path
import importlib.util
import unittest

here=Path(__file__).parent
spec=importlib.util.spec_from_file_location("phonepatch",here/"patch_phone_remote_go_receipt.py")
mod=importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

BASE=rb'''#!/data/data/com.termux/files/usr/bin/bash
go_sha=1111111111111111111111111111111111111111111111111111111111111111
old_go_sha=22f826af996329618343679c28e17ba98ca73283123dd465cdfe5ede08e92af5
old_pcm_sha=937407f7d34aadfa35659d7a680fc625e5893b361659918becfe7b57b4a49bf2
check_local_payload(){
  [ -f "$go_file" ] && [ ! -L "$go_file" ] && [ "$(shasum "$go_file")" = "$go_sha" ] || fail go_payload_sha
}
check_remote_diag(){
  remote "set -eu;
  test -d '$bin' && test ! -L '$bin';
  test -f '$ctl' && test ! -L '$ctl' && sh -n '$ctl';
  test -f '$guard' && test ! -L '$guard' && sh -n '$guard';
  for f in jacob_stream_capture jacob_followup_capture launch-one-turn-armhf; do
   test -x '$bin/'\"\$f\" && test ! -L '$bin/'\"\$f\" || exit 1;
  done;
  test \"\$(sha256sum '$bin/jacob-auto-connector-arm' | cut -d ' ' -f 1)\" = '$go_sha';
  test \"\$(sha256sum '$bin/pcm-output-armhf' | cut -d ' ' -f 1)\" = '$pcm_sha';
  grep -Fq 'v2-binaries-r4diag' '$ctl';
  grep -Fq 'v2-dialogue-trial-r4diag' '$ctl';
  grep -Fq 'v2-dialogue-trial-r4diag' '$guard'" || fail remote_diag_integrity
  echo R4DIAG_REMOTE_VERIFIED
}
put(){ echo ok; }
prepare_sources(){
  grep -Fq "verify_binary jacob-auto-connector-arm $old_go_sha" "$src_controller"
  sed -e "s|verify_binary jacob-auto-connector-arm $old_go_sha|verify_binary jacob-auto-connector-arm $go_sha|" "$src_controller"
  put "$go_file" "$bin/jacob-auto-connector-arm" "$go_sha"
}
case "$1" in
  --verify) check_local_payload; check_remote_diag ;;
  --live) echo not-run ;;
esac
'''
class PhoneReceipt(unittest.TestCase):
    def test_exact_owner_escaped_remote_shell_quote(self):
        # The real user sent: test \\"\\$(sha256sum ...)\\" = '$go_sha'
        # This regression would have failed in the prior 11/11 green suite:
        # its fake fixture omitted backslashes before the remote double quotes.
        self.assertIn(mod.OLD_LINE.encode("ascii"),BASE)
        self.assertIn(b'\\\"\\$(sha256sum',BASE)
    def test_updated_script_is_valid_bash(self):
        import subprocess
        result=subprocess.run(["bash","-n"],input=mod.patch_bytes(BASE),
            stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        self.assertEqual(result.returncode,0,result.stderr.decode())
    def test_patch_exact_sole_remote_hash_not_global(self):
        new=mod.patch_bytes(BASE)
        self.assertEqual(new.replace(mod.NEW_LINE.encode(),mod.OLD_LINE.encode(),1),BASE)
        self.assertIn(f"= '{mod.NEW}';".encode(),new)
        self.assertIn(b'go_sha=1111111111111111111111111111111111111111111111111111111111111111',new)
        self.assertIn(b'[ "$(shasum "$go_file")" = "$go_sha" ]',new)
    def test_local_payload_and_original_r4_unchanged(self):
        new=mod.patch_bytes(BASE)
        for anchor in (b'old_go_sha=22f826af996329618343679c28e17ba98ca73283123dd465cdfe5ede08e92af5',
            b'old_pcm_sha=937407f7d34aadfa35659d7a680fc625e5893b361659918becfe7b57b4a49bf2',
            b'grep -Fq "verify_binary jacob-auto-connector-arm $old_go_sha"',
            b'put "$go_file" "$bin/jacob-auto-connector-arm" "$go_sha"',
            b'fail remote_diag_integrity'):
            self.assertIn(anchor,new)
    def test_byte_diff_is_one_sha_receipt_line(self):
        a,b=BASE,mod.patch_bytes(BASE)
        a_lines=a.splitlines(keepends=True)
        b_lines=b.splitlines(keepends=True)
        changed=[i for i,(x,y) in enumerate(zip(a_lines,b_lines)) if x!=y]
        self.assertEqual(changed,[next(i for i,x in enumerate(a_lines) if x.rstrip(b"\n")==mod.OLD_LINE.encode())])
    def test_second_patch_rejected(self):
        with self.assertRaises(ValueError):mod.patch_bytes(mod.patch_bytes(BASE))
    def test_unknown_remote_check_rejected(self):
        with self.assertRaises(ValueError):mod.patch_bytes(BASE.replace(mod.OLD_LINE.encode(),b'unexpected'))
    def test_more_than_one_remote_check_rejected(self):
        with self.assertRaises(ValueError):mod.patch_bytes(BASE.replace(mod.OLD_LINE.encode(),mod.OLD_LINE.encode()+b"\n"+mod.OLD_LINE.encode()))
    def test_moving_check_outside_remote_diag_rejected(self):
        bad=BASE.replace(mod.OLD_LINE.encode()+b"\n",b"").replace(b"prepare_sources(){",b"prepare_sources(){\n"+mod.OLD_LINE.encode())
        with self.assertRaises(ValueError):mod.patch_bytes(bad)
    def test_missing_local_go_protection_rejected(self):
        with self.assertRaises(ValueError):mod.patch_bytes(BASE.replace(b'[ "$(shasum "$go_file")" = "$go_sha" ]',b"true"))
    def test_missing_old_r4_go_protection_rejected(self):
        with self.assertRaises(ValueError):mod.patch_bytes(BASE.replace(b"old_go_sha=22f826af996329618343679c28e17ba98ca73283123dd465cdfe5ede08e92af5",b"old_go_sha=unknown"))
    def test_lf_and_crlf(self):
        self.assertIn(mod.NEW_LINE.encode(),mod.patch_bytes(BASE))
        windows=BASE.replace(b"\n",b"\r\n")
        self.assertIn(mod.NEW_LINE.encode(),mod.patch_bytes(windows))
    def test_preserves_nonascii_prompt_bytes(self):
        data=BASE+b'# \xd0\x92\xd0\xa2\xd0\x9e\xd0\xa0\xd0\x9e\xd0\x99 \xd0\x92\xd0\x9e\xd0\x9f\xd0\xa0\xd0\x9e\xd0\xa1\n'
        out=mod.patch_bytes(data)
        self.assertEqual(out.replace(mod.NEW_LINE.encode(),mod.OLD_LINE.encode(),1),data)

if __name__=="__main__":
    unittest.main()
